"""Durable job queue on Postgres (PART-04 / DESIGN-JOBS §10).

The invariant is written on ai/cache.py's face: Redis here is allowed to
lose data. So state lives in JobRun rows; claim runs SELECT ... FOR UPDATE
SKIP LOCKED on Postgres so two workers can never take the same run; and
Redis is ONLY a wake-up nudge — publish "queued" so a worker picks a row up
in milliseconds instead of the next poll tick. Dead Redis: nudge fails,
worker polls anyway, full-test-suite-with-dead-redis is the receipt.

SQLite honesty: SKIP LOCKED is a Postgres construct. The demo/test fallback
(`sqlite_fallback`) claims without the lock — acceptable for the one-worker
demo; the console log says which branch ran. No fake SKIP LOCKED emulation.

The reconciler requeues anything stuck in `running` past the heartbeat
timeout — a worker killed mid-run must never hold a run in limbo.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, update

from app.config import settings
from app.db import DB_BACKEND
from app.models import JobRun
from app.repositories.job_run_repository import JobRunRepository

logger = logging.getLogger(__name__)

RUNNING_TIMEOUT_MINUTES = 30  # a search touching every adapter never runs this long
_NUDGE_CHANNEL = "resumeai:job_runs:queued"


class QueueService:
    def __init__(self, db) -> None:
        self.db = db
        self.runs = JobRunRepository(db)

    # -------------------------------------------------------------- write ---
    def enqueue(self, user_id: UUID, kind: str, payload: dict) -> JobRun:
        """One row in the durable queue + a cheat-mode nudge. The nudge goes
        first so a listener starts work before the commit — claim re-reads
        status, so a nudge racing the transaction is harmless."""
        run = JobRun(user_id=user_id, kind=kind, payload=payload, status="queued")
        self.db.add(run)
        self.db.flush()
        self.db.commit()
        self._nudge(run)
        return run

    def _nudge(self, run: JobRun) -> None:
        """Redis pub/sub wake-up, swallowing every failure by design — the
        suite runs against a dead REDIS_URL and must pass. A nudge loss just
        means up to one poll interval of latency."""
        try:
            import redis

            client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=0.5)
            client.publish(_NUDGE_CHANNEL, str(run.id))
            client.close()
        except Exception as exc:  # noqa: BLE001 — allowed-to-lose contract
            logger.debug("redis nudge skipped (dead broker is fine): %s", str(exc)[:100])

    # --------------------------------------------------------------- read ---
    def get_checked(self, run_id: UUID, user_id: UUID) -> JobRun | None:
        run = self.runs.get(run_id)
        return run if run is not None and run.user_id == user_id else None

    def in_flight_search(self, profile_id: UUID) -> JobRun | None:
        """The newest queued/running search for a profile, if any."""
        return self.db.scalar(
            select(JobRun)
            .where(
                JobRun.kind == "search",
                JobRun.status.in_(("queued", "running")),
                JobRun.payload["profile_id"].as_string() == str(profile_id),
            )
            .order_by(JobRun.created_at.desc())
            .limit(1)
        )

    # --------------------------------------------------------------- lease ---
    def claim_next(self, kind: str) -> JobRun | None:
        """Take the oldest queued run FOR UPDATE SKIP LOCKED (Postgres) or
        a straight status flip (sqlite fallback). Diesel of the worker
        loop. Heartbeat starts here — the reconciler's watch is on this."""
        stmt = (
            select(JobRun)
            .where(JobRun.kind == kind, JobRun.status == "queued")
            .order_by(JobRun.created_at.asc())
            .limit(1)
        )
        if DB_BACKEND != "sqlite":  # SKIP LOCKED only exists on Postgres
            stmt = stmt.with_for_update(skip_locked=True)
        run = self.db.scalar(stmt)
        if run is None:
            return None
        if DB_BACKEND == "sqlite":
            # Optimistic guard so the fallback isn't a lie: only claim if the
            # row is still queued at update time (single-worker demo shape).
            touched = self.db.execute(
                update(JobRun)
                .where(JobRun.id == run.id, JobRun.status == "queued")
                .values(
                    status="running",
                    heartbeat_at=datetime.now(UTC),
                    attempt_count=JobRun.attempt_count + 1,
                )
            ).rowcount
            if not touched:
                self.db.rollback()
                return None
            self.db.refresh(run)
        else:
            run.status = "running"
            run.heartbeat_at = datetime.now(UTC)
            run.attempt_count += 1
        self.db.commit()
        return run

    def heartbeat(self, run: JobRun) -> None:
        run.heartbeat_at = datetime.now(UTC)
        self.db.commit()

    def finish(self, run: JobRun, outcome: Any) -> None:
        """`outcome` is a SearchOutcome (or None for failures handled via
        fail()). Counts per source + error strings land on the run row —
        the frontend poll surface is exactly these columns."""
        if outcome is not None:
            run.counts_per_source = {s.source: s.count for s in outcome.sources}
            run.errors = [
                {"source": s.source, "error": s.error} for s in outcome.sources if s.error
            ]
        run.status = "done"
        self.db.commit()

    def fail(self, run: JobRun, error: str | Exception) -> None:
        run.status = "failed"
        run.errors = [*run.errors, {"source": "worker", "error": str(error)[:300]}]
        self.db.commit()

    # ---------------------------------------------------------- reconcile ---
    def reconcile_stuck(self, kind: str | None = None) -> int:
        """Runs stuck in `running` whose heartbeat aged out → back to queued.
        Worker startup + every poll tick calls this; a crashed worker's run
        re-runs rather than hanging forever (§10 reconciler)."""
        cutoff = datetime.now(UTC) - timedelta(minutes=RUNNING_TIMEOUT_MINUTES)
        stmt = select(JobRun).where(
            JobRun.status == "running",
            (JobRun.heartbeat_at.is_(None)) | (JobRun.heartbeat_at < cutoff),
        )
        if kind:
            stmt = stmt.where(JobRun.kind == kind)
        stuck = list(self.db.scalars(stmt))
        for run in stuck:
            run.status = "queued"
            run.errors = [
                *run.errors,
                {
                    "source": "reconciler",
                    "error": f"requeued after {RUNNING_TIMEOUT_MINUTES}m stall",
                },
            ]
        if stuck:
            self.db.commit()
        return len(stuck)
