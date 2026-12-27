"""Worker process — the queue's motor (PART-04).

Loop: reconcile → claim → run → heartbeat/finish/fail, on a 5 s poll tick.
Redis listen is an accelerator ONLY: a pub/sub message shortens the wait
from one poll tick to milliseconds, and any broker failure just falls back
to the tick (cache.py's allowed-to-lose contract, applied to job wakeups).

Ordering guarantees: SKIP LOCKED claims (Postgres) mean two workers can
run safely; the demo sqlite fallback claims with a status guard (see
queue_service's comment). `python -m app.worker` both in docker-compose
(the real deployment shape) and in this sandbox.

The reconciler runs on startup AND every tick — a worker killed mid-run
leaves a `running` row without a heartbeat past the timeout, which the next
process re-queues instead of leaving in limbo (§10's whole point).
"""

from __future__ import annotations

import logging
import signal
import time
from typing import Any

from app.config import settings
from app.db import SessionLocal
from app.services.queue_service import QueueService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("app.worker")

POLL_SECONDS = 5.0
STOP = False


def _handle_sigterm(*_: Any) -> None:
    global STOP
    STOP = True


def _search_adapters(db, run=None):
    """All five sources for a run: Remotive (keyless) + Tier-A boards
    (companies table tokens) + Adzuna/Jooble (self-disable on placeholders).
    The scheduler can name an exclusion list in payload (e.g. Jooble on a
    near-cap night) — honoured here, logged by the run's error surface."""
    from app.jobs.adapters.adzuna import AdzunaAdapter
    from app.jobs.adapters.jooble import JoobleAdapter
    from app.jobs.adapters.remotive import RemotiveAdapter
    from app.services.company_seed_service import tier_a_adapters_for_db

    adapters = [RemotiveAdapter(), *tier_a_adapters_for_db(db), AdzunaAdapter(), JoobleAdapter()]
    payload = (run.payload or {}) if run is not None else {}
    # Watch runs (scheduler.py) name only the sources whose cadence is due;
    # manual "Find jobs" runs omit it and hit everything.
    only = set(payload.get("only_sources") or [])
    if only:
        adapters = [a for a in adapters if a.source in only]
    excluded = set(payload.get("exclude_sources") or [])
    if excluded:
        adapters = [a for a in adapters if a.source not in excluded]
    return adapters


def run_search_job(db, run) -> None:
    """One claimed search run → outcome. Heartbeats across the adapter loop
    so a slow board doesn't look stalled to the reconciler."""
    import uuid

    from app.repositories.job_match_repository import JobMatchRepository
    from app.repositories.job_posting_repository import JobPostingRepository
    from app.repositories.job_profile_repository import JobSearchProfileRepository

    # Seed list BEFORE adapter construction: the companies table is the token
    # source for the Tier-A adapters, and a fresh DB starts with zero rows.
    # (Owner repro 2026-11-09: first-ever run saw remotive + broken adzuna
    # only — the scheduler hadn't yet ticked, so no boards ever rang.)
    from app.services.company_seed_service import CompanySeedService
    from app.services.job_search_service import JobSearchService

    CompanySeedService(db).seed_checked_in_list()
    svc = JobSearchService(
        JobSearchProfileRepository(db),
        JobPostingRepository(db),
        JobMatchRepository(db),
        runs=None,  # queue owns the ledger row now (it IS the run row)
    )
    profile_id = uuid.UUID(run.payload["profile_id"])
    queue = QueueService(db)
    outcome = svc.run_search(
        profile_id,
        run.user_id,
        adapters=_search_adapters(db, run),
        heartbeat=lambda: queue.heartbeat(run),
        run=run,
        skip_rate_limit=True,  # scheduler's clock owns nightly economics now
        resolve_online=True,  # the one-hop budget lives here, not the API
    )
    queue.finish(run, outcome)


def main() -> None:
    global STOP
    signal.signal(signal.SIGTERM, _handle_sigterm)
    signal.signal(signal.SIGINT, _handle_sigterm)
    logger.info(
        "worker up — poll=%.1fs kind=search backend=%s", POLL_SECONDS, settings.database_url[:24]
    )
    while not STOP:
        db = SessionLocal()
        try:
            queue = QueueService(db)
            recovered = queue.reconcile_stuck(kind="search")
            if recovered:
                logger.warning("reconciler requeued %d stalled run(s)", recovered)
            run = queue.claim_next("search")
            if run is not None:
                logger.info("claimed run %s (attempt %d)", run.id, run.attempt_count)
                try:
                    run_search_job(db, run)
                    logger.info("run %s done", run.id)
                except Exception as exc:  # noqa: BLE001 — the row carries the truth
                    logger.exception("run %s failed", run.id)
                    queue.fail(run, exc)
            else:
                time.sleep(POLL_SECONDS)
        except Exception:  # noqa: BLE001 — keep the loop alive on DB blips
            logger.exception("worker tick error; retrying in %.1fs", POLL_SECONDS)
            time.sleep(POLL_SECONDS)
        finally:
            db.close()
    logger.info("worker stopped")


if __name__ == "__main__":
    main()
