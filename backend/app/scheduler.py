"""Scheduler — the new-job watcher (PART-04, cadence reworked 2026-12-27).

Every tick, for each ACTIVE profile ("Watch for new jobs" in the profile
editor), work out which sources are due and enqueue ONE search run limited
to them (`payload.only_sources`). Each adapter declares its own cadence via
`poll_every` (adapters/base.py `poll_interval`): Greenhouse/Lever boards
every 30 min so a fresh posting lands in the feed within the hour; keyed
aggregators every few hours inside their daily quotas; any adapter that
declares nothing is polled daily. Adding a job site = one adapter file.

The clock is the JobRun ledger, exactly as before — no stamped columns: a
run covers `payload.only_sources` (or every source when absent, e.g. the
manual "Find jobs" button), minus `exclude_sources`. Failed runs count as
coverage too, so a source that crashes is retried on its cadence, never
hammered every tick. A profile with a queued/running search gets nothing
new, so a stopped worker never piles up a backlog.

Jooble's 500-request budget (letter, 2026-10-25) is a DAILY counter here,
not a failure: near the soft cap Jooble is simply left out until tomorrow.
The scheduler stays the single place that thinks about per-source budget:
adapters don't know calendars.

Runs on its own container/process; Redis-free design: it composes the
same QueueService the API uses, so a dead broker costs one poll interval,
nothing else.
"""

from __future__ import annotations

import logging
import signal
import time
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.jobs.adapters.base import poll_interval
from app.models import JobRun, JobSearchProfile
from app.services.company_seed_service import CompanySeedService
from app.services.queue_service import QueueService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("app.scheduler")

STOP = False
JOOBLE_SOFT_CAP = 450  # 500 daily ceiling, minus headroom for any ad-hoc use
# Two-minute ticks: a 30-minute source is never more than ~2 min late, and an
# idle tick is a handful of indexed reads.
TICK_SECONDS = 120.0
_IN_FLIGHT = ("queued", "running")
_jooble_warned_on: date | None = None


def _handle_sigterm(*_: object) -> None:
    global STOP
    STOP = True


def _aware(dt: datetime) -> datetime:
    """SQLite hands back naive datetimes for timezone=True columns."""
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def source_intervals(db) -> dict[str, timedelta]:
    """{source: cadence} for every adapter that would actually run right now.
    Disabled adapters (placeholder key, no board tokens) are left out: a run
    that only touches disabled sources is noise in the ledger."""
    from app.services.job_search_service import default_adapters

    out: dict[str, timedelta] = {}
    for adapter in default_adapters(db):
        try:
            enabled = adapter.enabled()
        except Exception:  # noqa: BLE001 — a broken enabled() is a disabled source
            enabled = False
        if enabled:
            out[adapter.source] = poll_interval(adapter)
    return out


def _profile_runs(profile_id):
    return select(JobRun).where(
        JobRun.kind == "search",
        JobRun.payload["profile_id"].as_string() == str(profile_id),
    )


def due_sources(
    db, profile: JobSearchProfile, now: datetime, intervals: dict[str, timedelta]
) -> list[str]:
    """Sources whose last coverage for this profile is older than their
    cadence. Empty when a search for the profile is already queued/running."""
    if not intervals:
        return []
    in_flight = db.scalar(_profile_runs(profile.id).where(JobRun.status.in_(_IN_FLIGHT)).limit(1))
    if in_flight is not None:
        return []
    lookback = now - max(intervals.values()) - timedelta(hours=1)
    runs = db.scalars(
        _profile_runs(profile.id)
        .where(JobRun.created_at >= lookback)
        .order_by(JobRun.created_at.desc())
    )
    last: dict[str, datetime] = {}
    for run in runs:  # newest first: the first sighting of a source wins
        payload = run.payload or {}
        covered = payload.get("only_sources") or list(intervals)
        excluded = set(payload.get("exclude_sources") or [])
        for source in covered:
            if source not in excluded:
                last.setdefault(source, _aware(run.created_at))
    return [s for s, every in intervals.items() if s not in last or now - last[s] >= every]


def _due_profiles(db, now: datetime) -> list[JobSearchProfile]:
    """Active profiles with at least one due source."""
    intervals = source_intervals(db)
    rows = db.scalars(select(JobSearchProfile).where(JobSearchProfile.is_active.is_(True)))
    return [p for p in rows if due_sources(db, p, now, intervals)]


def _jooble_calls_today(db, now: datetime) -> int:
    """Today's JobRun rows whose counts named the Jooble source × 1 call/run
    = one loopless count. The ledger again — never a side channel."""
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    runs = list(
        db.scalars(select(JobRun).where(JobRun.kind == "search", JobRun.created_at >= midnight))
    )
    return sum(1 for run in runs if (run.counts_per_source or {}).get("jooble") is not None)


def watch_tick(
    db, now: datetime | None = None, intervals: dict[str, timedelta] | None = None
) -> int:
    """One scheduler tick. Returns the number of runs enqueued. `intervals`
    is injectable so tests can pin cadences without real adapters."""
    global _jooble_warned_on
    now = now or datetime.now(UTC)
    try:
        # Idempotent; the Tier-A boards read their tokens from this table.
        CompanySeedService(db).seed_checked_in_list()
    except Exception:  # noqa: BLE001 — seeding aids, never blocks a tick
        logger.exception("company seed list failed to apply; tick continues")
    if intervals is None:
        intervals = source_intervals(db)
    queue = QueueService(db)
    jooble_left = JOOBLE_SOFT_CAP - _jooble_calls_today(db, now)
    enqueued = 0
    for profile in db.scalars(
        select(JobSearchProfile).where(JobSearchProfile.is_active.is_(True))
    ).all():
        due = due_sources(db, profile, now, intervals)
        if "jooble" in due:
            if jooble_left > 0:
                jooble_left -= 1
            else:
                due.remove("jooble")
                if _jooble_warned_on != now.date():
                    _jooble_warned_on = now.date()
                    logger.warning(
                        "Jooble daily counter at soft cap (%d) — source paused until "
                        "tomorrow. Budget grows via their support reply, never by "
                        "hammering the route.",
                        JOOBLE_SOFT_CAP,
                    )
        if not due:
            continue
        queue.enqueue(
            profile.user_id,
            "search",
            {"profile_id": str(profile.id), "only_sources": sorted(due), "trigger": "watch"},
        )
        enqueued += 1
    return enqueued


def main() -> None:
    signal.signal(signal.SIGTERM, _handle_sigterm)
    signal.signal(signal.SIGINT, _handle_sigterm)
    logger.info("job watcher up — tick=%.0fs", TICK_SECONDS)
    while not STOP:
        db = SessionLocal()
        try:
            enqueued = watch_tick(db)
            if enqueued:
                logger.info("enqueued %d watch run(s)", enqueued)
        except Exception:  # noqa: BLE001 — the next tick is the recovery path
            logger.exception("scheduler tick failed; next tick retries")
        finally:
            db.close()
        time.sleep(TICK_SECONDS)


if __name__ == "__main__":
    main()
