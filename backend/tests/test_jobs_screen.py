"""The top-level Jobs screen API: one feed across all of a user's resumes,
one watch switch, one "refresh now", and job-level decisions.

Offline: the feed tests' recorded Remotive/Greenhouse/Lever fixtures and
the real worker path on an in-memory database.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models import JobMatch, JobSearchProfile
from tests import test_job_search_feed as _feed
from tests.conftest import new_resume

_drain_queue = _feed._drain_queue
fake_ats_boards = _feed.fake_ats_boards
fake_remotive = _feed.fake_remotive
jobs_on = _feed.jobs_on

H = "X-User-Id"


def _resume_data(client, user):
    from app.services import parsing

    raw = parsing.extract_text(_feed.SAMPLE.name, _feed.SAMPLE.read_bytes())
    return parsing.structure_text(raw)


def _search_all(client, user):
    resp = client.post("/api/job-search", headers={H: user})
    assert resp.status_code == 202, resp.text
    return resp.json()


def test_feed_merges_resumes_one_row_per_job_with_its_best_resume(
    client, priya, jobs_on, fake_remotive, fake_ats_boards
):
    data = _resume_data(client, priya)
    new_resume(client, priya, "Variant A", data)
    new_resume(client, priya, "Variant B", data)
    queued = _search_all(client, priya)
    assert queued["run_ids"]
    _drain_queue()

    feed = client.get("/api/job-matches", headers={H: priya}).json()
    postings = [m["posting_id"] for m in feed]
    assert feed and len(postings) == len(set(postings)), "each job exactly once"
    assert all(m["resume_id"] and m["resume_title"] for m in feed)
    scores = [m["score"] for m in feed]
    assert scores == sorted(scores, reverse=True)

    db = client._session_factory()
    try:
        for m in feed:
            best = max(
                r.score
                for r in db.scalars(
                    select(JobMatch).where(JobMatch.posting_id == uuid.UUID(m["posting_id"]))
                )
            )
            assert m["score"] == best, "the feed shows the job through its best resume"
    finally:
        db.close()


def test_a_decision_applies_to_the_job_across_resumes(
    client, priya, jobs_on, fake_remotive, fake_ats_boards
):
    data = _resume_data(client, priya)
    new_resume(client, priya, "Variant A", data)
    new_resume(client, priya, "Variant B", data)
    _search_all(client, priya)
    _drain_queue()
    job = client.get("/api/job-matches", headers={H: priya}).json()[0]

    resp = client.patch(
        f"/api/job-matches/{job['id']}",
        headers={H: priya},
        json={"status": "dismissed", "dismissed_reason": "wrong_location"},
    )
    assert resp.status_code == 200
    db = client._session_factory()
    try:
        rows = list(
            db.scalars(select(JobMatch).where(JobMatch.posting_id == uuid.UUID(job["posting_id"])))
        )
    finally:
        db.close()
    assert len(rows) >= 2, "the job matched through more than one resume"
    assert {(r.status, r.dismissed_reason) for r in rows} == {("dismissed", "wrong_location")}

    new_ids = {
        m["posting_id"]
        for m in client.get("/api/job-matches", headers={H: priya}, params={"status": "new"}).json()
    }
    assert job["posting_id"] not in new_ids

    client.patch(f"/api/job-matches/{job['id']}", headers={H: priya}, json={"status": "new"})
    db = client._session_factory()
    try:
        rows = list(
            db.scalars(select(JobMatch).where(JobMatch.posting_id == uuid.UUID(job["posting_id"])))
        )
    finally:
        db.close()
    assert {(r.status, r.dismissed_reason) for r in rows} == {("new", "")}


def test_watch_switch_covers_every_base_resume(client, priya, jobs_on):
    data = _resume_data(client, priya)
    new_resume(client, priya, "Variant A", data)
    before = client.get("/api/job-watch", headers={H: priya}).json()
    assert before["enabled"] is False

    on = client.put("/api/job-watch", headers={H: priya}, json={"enabled": True}).json()
    assert on["enabled"] is True
    assert on["profiles"] and all(p["is_active"] for p in on["profiles"])
    titles = {p["resume_title"] for p in on["profiles"]}
    assert "Variant A" in titles, "profiles are derived for resumes that had none"

    off = client.put("/api/job-watch", headers={H: priya}, json={"enabled": False}).json()
    assert off["enabled"] is False and not any(p["is_active"] for p in off["profiles"])


def test_tailored_copies_never_get_a_search_profile(client, priya, jobs_on):
    rid = new_resume(client, priya, "Tailored copy", _resume_data(client, priya))
    db = client._session_factory()
    try:
        from app.models import Resume

        db.get(Resume, uuid.UUID(rid)).kind = "tailored"
        db.commit()
    finally:
        db.close()
    client.put("/api/job-watch", headers={H: priya}, json={"enabled": True})
    db = client._session_factory()
    try:
        assert not list(
            db.scalars(select(JobSearchProfile).where(JobSearchProfile.resume_id == uuid.UUID(rid)))
        )
    finally:
        db.close()


def test_refresh_reuses_in_flight_runs_then_throttles(
    client, priya, jobs_on, fake_remotive, fake_ats_boards
):
    new_resume(client, priya, "Variant A", _resume_data(client, priya))
    first = _search_all(client, priya)
    second = _search_all(client, priya)
    assert sorted(first["run_ids"]) == sorted(second["run_ids"]), "in-flight runs reused"
    assert client.get("/api/job-watch", headers={H: priya}).json()["running"] is True

    _drain_queue()
    watch = client.get("/api/job-watch", headers={H: priya}).json()
    assert watch["running"] is False and watch["last_checked_at"]
    resp = client.post("/api/job-search", headers={H: priya})
    assert resp.status_code == 429, "every resume was searched under a minute ago"


def test_jobs_screen_routes_404_when_feature_off(client, priya, monkeypatch):
    monkeypatch.setattr("app.config.settings.job_search_enabled", False, raising=False)
    assert client.get("/api/job-matches", headers={H: priya}).status_code == 404
    assert client.get("/api/job-watch", headers={H: priya}).status_code == 404
    assert client.post("/api/job-search", headers={H: priya}).status_code == 404
