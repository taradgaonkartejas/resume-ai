"""Plain CRUD for JobRun — the durable queue + poll record (PART-01).

Claiming happens with SELECT ... FOR UPDATE SKIP LOCKED in the Part-4 queue
service; that method is deliberately NOT here yet so the schema ships inert.
"""

import uuid

from sqlalchemy import select

from app.models import JobRun
from app.repositories.base import BaseRepository


class JobRunRepository(BaseRepository):
    def get(self, run_id: uuid.UUID) -> JobRun | None:
        return self.db.get(JobRun, run_id)

    def list_for_user(self, user_id: uuid.UUID, limit: int = 50) -> list[JobRun]:
        return list(
            self.db.scalars(
                select(JobRun)
                .where(JobRun.user_id == user_id)
                .order_by(JobRun.created_at.desc())
                .limit(limit)
            )
        )

    def record_finished_search(self, user_id: uuid.UUID, profile_id: uuid.UUID) -> JobRun:
        """The Part-3 sync search never sits in the queue — this writes the
        terminal row directly so it doubles as the rate-limit ledger."""
        run = JobRun(
            user_id=user_id,
            kind="search",
            payload={"profile_id": str(profile_id)},
            status="done",
        )
        self.db.add(run)
        self.db.flush()
        return run

    def latest_search_finished_at(self, profile_id: uuid.UUID):
        """The rate-limit clock for Part 3's sync search — ledger, not a
        timestamp glued to the profile (derive/patch would poison that)."""
        from sqlalchemy import select as _select

        return self.db.scalar(
            _select(JobRun.created_at)
            .where(
                JobRun.kind == "search",
                JobRun.status == "done",
                JobRun.payload["profile_id"].as_string() == str(profile_id),
            )
            .order_by(JobRun.created_at.desc())
            .limit(1)
        )

    def list_stale_running(self, heartbeat_before) -> list[JobRun]:
        """Reconciler input: running but heartbeat too old (Part 4)."""
        return list(
            self.db.scalars(
                select(JobRun).where(
                    JobRun.status == "running",
                    JobRun.heartbeat_at < heartbeat_before,
                )
            )
        )

    def enqueue(self, user_id: uuid.UUID, kind: str, payload: dict) -> JobRun:
        run = JobRun(user_id=user_id, kind=kind, payload=payload)
        self.db.add(run)
        self.db.flush()
        return run
