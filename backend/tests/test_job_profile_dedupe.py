"""One search profile per resume: derive() heals its own check-then-insert
race, and dedupe_profiles() collapses duplicates already in a database
without losing a single shortlist/dismiss decision."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.models import JobMatch, JobPosting, JobSearchProfile, Resume, User
from app.repositories.job_profile_repository import JobSearchProfileRepository
from app.repositories.resume_repository import ResumeRepository
from app.services.job_profile_service import JobProfileService, dedupe_profiles


@pytest.fixture()
def db(client):
    session = client._session_factory()
    yield session
    session.close()


def _resume(db) -> Resume:
    user = db.scalar(select(User).limit(1))
    resume = Resume(
        user_id=user.id,
        title="dedupe",
        parse_status="ready",
        structured_data={"skills": [{"name": "Python"}], "experience": []},
    )
    db.add(resume)
    db.commit()
    return resume


def _profiles(db, resume) -> list[JobSearchProfile]:
    return list(db.scalars(select(JobSearchProfile).where(JobSearchProfile.resume_id == resume.id)))


def test_derive_loser_of_a_race_removes_its_own_row(db, monkeypatch):
    resume = _resume(db)
    repo = JobSearchProfileRepository(db)
    svc = JobProfileService(repo, ResumeRepository(db))
    first = svc.derive(resume.id, resume.user_id)

    # Simulate the race: this call's existence check ran before `first`
    # committed, so it sees nothing and inserts its own row.
    real = repo.get_for_resume
    calls = {"n": 0}

    def racing(user_id, resume_id):
        calls["n"] += 1
        return None if calls["n"] == 1 else real(user_id, resume_id)

    monkeypatch.setattr(repo, "get_for_resume", racing)
    again = svc.derive(resume.id, resume.user_id)

    assert again.id == first.id
    assert [p.id for p in _profiles(db, resume)] == [first.id]


def test_lookup_is_deterministic_when_duplicates_exist(db):
    resume = _resume(db)
    rows = [JobSearchProfile(user_id=resume.user_id, resume_id=resume.id) for _ in range(3)]
    for row in rows:
        db.add(row)
        db.commit()
    repo = JobSearchProfileRepository(db)
    picks = {repo.get_for_resume(resume.user_id, resume.id).id for _ in range(5)}
    assert picks == {repo.list_for_resume(resume.user_id, resume.id)[0].id}


def _posting(db, n: int) -> JobPosting:
    posting = JobPosting(
        source="test", source_job_id=f"p{n}", url=f"https://x/{n}", title=f"Job {n}"
    )
    db.add(posting)
    db.flush()
    return posting


def _match(db, profile, posting, status="new", reason="") -> None:
    db.add(
        JobMatch(
            user_id=profile.user_id,
            profile_id=profile.id,
            posting_id=posting.id,
            score=40,
            status=status,
            dismissed_reason=reason,
        )
    )


def test_dedupe_keeps_every_decision_and_one_profile(db):
    resume = _resume(db)
    a = JobSearchProfile(user_id=resume.user_id, resume_id=resume.id)
    db.add(a)
    db.commit()
    b = JobSearchProfile(user_id=resume.user_id, resume_id=resume.id, exclude_companies=["Acme"])
    db.add(b)
    db.commit()
    c = JobSearchProfile(
        user_id=resume.user_id, resume_id=resume.id, is_active=True, exclude_companies=["Initech"]
    )
    db.add(c)
    db.commit()
    p1, p2, p3 = (_posting(db, n) for n in (1, 2, 3))
    _match(db, a, p1)  # untouched duplicate of b's shortlist
    _match(db, a, p2, "dismissed", "wrong_location")  # only a has p2
    _match(db, b, p1, "shortlisted")
    _match(db, b, p3, "shortlisted")
    db.commit()

    dry = dedupe_profiles(db, apply=False)
    assert len(dry) == 1 and dry[0]["keeper"] == str(b.id)  # most decisions
    assert len(_profiles(db, resume)) == 3, "dry run changes nothing"

    (row,) = dedupe_profiles(db, apply=True)
    assert row["decisions"] == 3
    db.expire_all()
    (keeper,) = _profiles(db, resume)
    assert keeper.id == b.id
    assert keeper.is_active, "watched if any duplicate was watched"
    assert keeper.exclude_companies == ["Acme", "Initech"]
    statuses = {
        m.posting_id: (m.status, m.dismissed_reason)
        for m in db.scalars(select(JobMatch).where(JobMatch.profile_id == keeper.id))
    }
    assert statuses == {
        p1.id: ("shortlisted", ""),
        p2.id: ("dismissed", "wrong_location"),
        p3.id: ("shortlisted", ""),
    }
    orphans = db.scalar(
        select(func.count()).select_from(JobMatch).where(JobMatch.profile_id.in_([a.id, c.id]))
    )
    assert orphans == 0
    assert dedupe_profiles(db, apply=True) == [], "idempotent"
