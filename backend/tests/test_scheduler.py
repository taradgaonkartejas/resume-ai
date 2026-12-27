"""New-job watcher: per-source cadence from the JobRun ledger.

No loop, no network — `watch_tick` and `due_sources` are pure-enough
functions of DB state, and cadences are injected so these tests pin the
ledger rules rather than whatever the adapters declare this week. Runs on
the per-test in-memory database from the `client` fixture, never the real
one.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app import scheduler
from app.jobs.adapters.base import DEFAULT_POLL_EVERY, poll_interval
from app.models import JobRun, JobSearchProfile, Resume, User
from app.scheduler import _jooble_calls_today, due_sources, watch_tick

FAST = timedelta(minutes=30)
SLOW = timedelta(hours=6)
INTERVALS = {"greenhouse": FAST, "lever": FAST, "remotive": SLOW}


@pytest.fixture()
def db(client):
    session = client._session_factory()
    yield session
    session.close()


def _profile(db, active: bool = True) -> JobSearchProfile:
    user = db.scalar(select(User).limit(1))
    assert user is not None
    resume = Resume(user_id=user.id, title="sched-stub", parse_status="parsed")
    db.add(resume)
    db.flush()
    profile = JobSearchProfile(
        user_id=user.id,
        resume_id=resume.id,
        titles=["Engineer"],
        locations=["Pune"],
        experience_years=5,
        is_active=active,
    )
    db.add(profile)
    db.commit()
    return profile


def _run(db, profile, *, at: datetime, status: str = "done", **payload) -> JobRun:
    run = JobRun(
        user_id=profile.user_id,
        kind="search",
        status=status,
        payload={"profile_id": str(profile.id), **payload},
        created_at=at,
    )
    db.add(run)
    db.commit()
    return run


def _queued(db) -> list[JobRun]:
    return list(db.scalars(select(JobRun).where(JobRun.status == "queued")))


def test_never_searched_profile_has_every_source_due(db):
    profile = _profile(db)
    assert sorted(due_sources(db, profile, datetime.now(UTC), INTERVALS)) == sorted(INTERVALS)


def test_manual_full_run_covers_every_source(db):
    """No only_sources in the payload (the "Find jobs" button) = everything."""
    profile = _profile(db)
    now = datetime.now(UTC)
    _run(db, profile, at=now - timedelta(minutes=5))
    assert due_sources(db, profile, now, INTERVALS) == []


def test_fast_sources_come_due_before_slow_ones(db):
    profile = _profile(db)
    now = datetime.now(UTC)
    _run(db, profile, at=now - timedelta(minutes=31))
    assert sorted(due_sources(db, profile, now, INTERVALS)) == ["greenhouse", "lever"]


def test_watch_run_only_covers_the_sources_it_named(db):
    profile = _profile(db)
    now = datetime.now(UTC)
    _run(db, profile, at=now - timedelta(hours=1))
    _run(db, profile, at=now - timedelta(minutes=1), only_sources=["greenhouse", "lever"])
    assert due_sources(db, profile, now, INTERVALS) == []
    later = now + timedelta(minutes=30)
    assert sorted(due_sources(db, profile, later, INTERVALS)) == ["greenhouse", "lever"], (
        "remotive was last covered 90 min before `later` — inside its 6 h cadence"
    )


def test_excluded_source_is_not_counted_as_covered(db):
    profile = _profile(db)
    now = datetime.now(UTC)
    _run(db, profile, at=now - timedelta(minutes=1), exclude_sources=["remotive"])
    assert due_sources(db, profile, now, INTERVALS) == ["remotive"]


def test_failed_run_counts_as_coverage_so_a_crash_is_not_hammered(db):
    profile = _profile(db)
    now = datetime.now(UTC)
    _run(db, profile, at=now - timedelta(minutes=5), status="failed")
    assert due_sources(db, profile, now, INTERVALS) == []


def test_in_flight_run_blocks_even_when_old(db):
    """A stopped worker must not let the queue pile up one run per tick."""
    profile = _profile(db)
    now = datetime.now(UTC)
    _run(db, profile, at=now - timedelta(days=2), status="queued")
    assert due_sources(db, profile, now, INTERVALS) == []


def test_watch_tick_enqueues_due_sources_for_active_profiles_only(db):
    active = _profile(db)
    _profile(db, active=False)
    now = datetime.now(UTC)
    _run(db, active, at=now - timedelta(minutes=31))

    assert watch_tick(db, now=now, intervals=INTERVALS) == 1
    (run,) = _queued(db)
    assert run.payload["profile_id"] == str(active.id)
    assert run.payload["only_sources"] == ["greenhouse", "lever"]
    assert run.payload["trigger"] == "watch"

    assert watch_tick(db, now=now, intervals=INTERVALS) == 0, "already in flight"


def test_watch_tick_drops_jooble_at_soft_cap_but_keeps_the_rest(db, monkeypatch):
    monkeypatch.setattr(scheduler, "JOOBLE_SOFT_CAP", 1)
    profile = _profile(db)
    now = datetime.now(UTC)
    db.add(
        JobRun(
            user_id=profile.user_id,
            kind="search",
            status="done",
            payload={"profile_id": "ghost"},
            counts_per_source={"jooble": 3},
            created_at=now,
        )
    )
    db.commit()

    intervals = {"jooble": timedelta(hours=3), "remotive": SLOW}
    assert watch_tick(db, now=now, intervals=intervals) == 1
    (run,) = _queued(db)
    assert run.payload["only_sources"] == ["remotive"]


def test_jooble_counter_counts_ledger_mentions_only(db):
    profile = _profile(db)
    now = datetime.now(UTC)
    before = _jooble_calls_today(db, now)
    db.add(
        JobRun(
            user_id=profile.user_id,
            kind="search",
            status="done",
            payload={"profile_id": "ghost"},
            counts_per_source={"remotive": 2, "jooble": 4},
            created_at=now,
        )
    )
    db.commit()
    assert _jooble_calls_today(db, now) == before + 1
    # Tomorrow is a new allowance — the counter is a per-day window.
    assert _jooble_calls_today(db, now + timedelta(days=2)) == 0


def test_source_intervals_come_from_enabled_adapters(db):
    from app.jobs.adapters.greenhouse import GreenhouseAdapter
    from app.jobs.adapters.remotive import RemotiveAdapter
    from app.services.company_seed_service import CompanySeedService

    CompanySeedService(db).seed_checked_in_list()
    intervals = scheduler.source_intervals(db)
    assert intervals["remotive"] == RemotiveAdapter.poll_every
    assert intervals["greenhouse"] == GreenhouseAdapter.poll_every == FAST
    assert "adzuna" not in intervals, "placeholder key ⇒ disabled ⇒ never scheduled"


def test_adapter_without_cadence_defaults_to_daily():
    assert poll_interval(object()) == DEFAULT_POLL_EVERY
