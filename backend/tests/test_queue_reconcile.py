"""PART-04 queue semantics: enqueue/claim/reconcile on the DURABLE record.

Runs against whatever backend the suite gets (sqlite fallback today — the
guard-flip claim path asserts its own visible behaviour on that backend).
Dead Redis is the suite's default state, so the nudge's allowed-to-lose
contract is exercised merely by existing.
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.db import SessionLocal
from app.models import JobRun
from app.services.queue_service import RUNNING_TIMEOUT_MINUTES, QueueService


@pytest.fixture()
def db():
    db = SessionLocal()
    yield db
    db.rollback()
    # clean up only what this file created (by kind tag)
    from sqlalchemy import delete as _delete

    db.execute(_delete(JobRun).where(JobRun.kind == "queue-test"))
    db.commit()
    db.close()


@pytest.fixture()
def priya_id(db):
    from sqlalchemy import select

    from app.models import User

    user = db.scalar(select(User).limit(1))
    assert user is not None
    return user.id


def test_enqueue_lands_queued_and_nudge_never_raises(db, priya_id, monkeypatch):
    monkeypatch.setattr("app.config.settings.redis_url", "redis://127.0.0.1:6399/0", raising=False)
    run = QueueService(db).enqueue(priya_id, "queue-test", {"profile_id": "x"})
    assert run.status == "queued" and run.attempt_count == 0

    listed = db.get(JobRun, run.id)
    assert listed is not None and listed.kind == "queue-test"


def test_claim_flips_to_running_and_heartbeats(db, priya_id):
    queue = QueueService(db)
    run = queue.enqueue(priya_id, "queue-test", {"profile_id": "p1"})
    claimed = queue.claim_next("queue-test")
    assert claimed is not None and claimed.id == run.id
    assert claimed.status == "running" and claimed.heartbeat_at is not None
    assert claimed.attempt_count == 1
    # Nothing left to claim now.
    assert queue.claim_next("queue-test") is None


def test_finish_records_counts_and_errors(db, priya_id):
    queue = QueueService(db)
    queue.enqueue(priya_id, "queue-test", {"profile_id": "p2"})
    claimed = queue.claim_next("queue-test")

    class S:
        def __init__(self, source, count=0, error=""):
            self.source, self.count, self.error = source, count, error

    class Outcome:
        sources = [S("remotive", 2), S("jooble", 0, "disabled: no key configured")]

    queue.finish(claimed, Outcome())
    db.refresh(claimed)
    assert claimed.status == "done"
    assert claimed.counts_per_source == {"remotive": 2, "jooble": 0}
    assert claimed.errors == [{"source": "jooble", "error": "disabled: no key configured"}]


def test_reconcile_requeues_stale_running_runs(db, priya_id):
    queue = QueueService(db)
    run = queue.enqueue(priya_id, "queue-test", {"profile_id": "p3"})
    claimed = queue.claim_next("queue-test")
    stale = datetime.now(UTC) - timedelta(minutes=RUNNING_TIMEOUT_MINUTES + 5)
    db.execute(
        __import__("sqlalchemy")
        .update(JobRun)
        .where(JobRun.id == claimed.id)
        .values(heartbeat_at=stale)
    )
    db.commit()
    recovered = queue.reconcile_stuck(kind="queue-test")
    assert recovered == 1
    db.refresh(claimed)
    assert claimed.status == "queued"
    assert any("requeued" in e["error"] for e in claimed.errors)
    # And it's claimable again — limbo is over.
    reclaimed = queue.claim_next("queue-test")
    assert reclaimed is not None and reclaimed.id == run.id


def test_reconcile_leaves_fresh_running_alone(db, priya_id):
    queue = QueueService(db)
    queue.enqueue(priya_id, "queue-test", {"profile_id": "p4"})
    queue.claim_next("queue-test")
    assert queue.reconcile_stuck(kind="queue-test") == 0
