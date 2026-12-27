"""GET /api/job-alerts — the watcher's "new relevant job" feed.

Reuses the feed tests' offline fixtures: recorded Remotive/Greenhouse/Lever
rows, the real worker path, an in-memory database.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from tests import test_job_search_feed as _feed

# Share the feed tests' fixtures by re-binding them at module scope.
_search_and_drain = _feed._search_and_drain
fake_ats_boards = _feed.fake_ats_boards
fake_remotive = _feed.fake_remotive
jobs_on = _feed.jobs_on
profile_id = _feed.profile_id


@pytest.fixture()
def any_score(monkeypatch, client, priya, profile_id):
    """Threshold 0, and a must-have the recorded postings actually mention
    (Remotive's "FastAPI & PostgreSQL", the boards' "Go or Python") — the
    sample resume's derived must-haves share none of them, and alerts need
    at least one must-have hit."""
    monkeypatch.setattr("app.config.settings.job_alert_min_score", 0, raising=False)
    resp = client.patch(
        f"/api/job-profiles/{profile_id}",
        headers={"X-User-Id": priya},
        json={"must_have_skills": ["FastAPI", "PostgreSQL", "Python"]},
    )
    assert resp.status_code == 200, resp.text


def _alerts(client, user, **qs):
    return client.get("/api/job-alerts", headers={"X-User-Id": user}, params=qs)


def _feed(client, user, pid):
    return client.get(f"/api/job-profiles/{pid}/matches", headers={"X-User-Id": user}).json()


def test_alerts_are_skill_matched_new_matches_best_first(
    profile_id, client, priya, fake_remotive, fake_ats_boards, any_score
):
    assert _search_and_drain(client, priya, profile_id)["status"] == "done"
    feed = _feed(client, priya, profile_id)
    skilled = {m["id"] for m in feed if m["breakdown"].get("must_have", 0) > 0}
    assert skilled, "fixture rows must share at least one must-have skill with the sample"

    body = _alerts(client, priya, limit=50).json()
    assert body["min_score"] == 0
    assert {i["match_id"] for i in body["items"]} == skilled
    assert body["count"] == len(skilled)
    scores = [i["score"] for i in body["items"]]
    assert scores == sorted(scores, reverse=True)
    first = body["items"][0]
    assert first["profile_id"] == profile_id
    assert first["resume_id"]
    assert first["title"] and first["url"]
    assert len(first["matched_keywords"]) <= 3

    capped = _alerts(client, priya, limit=1).json()
    assert capped["count"] == len(skilled) and len(capped["items"]) == 1


def test_a_match_with_no_must_have_skill_never_alerts(
    profile_id, client, priya, fake_remotive, fake_ats_boards, any_score
):
    """Location + neutral experience alone reach 35 — a "Freelance
    Copywriter" alerted that way in the 2026-12-27 real-resume eyeball."""
    assert _search_and_drain(client, priya, profile_id)["status"] == "done"
    from sqlalchemy import select

    from app.models import JobMatch

    db = client._session_factory()
    try:
        match = db.scalars(select(JobMatch)).first()
        match.score_breakdown = {**match.score_breakdown, "must_have": 0.0}
        match.score = 99
        db.commit()
        junk_id = str(match.id)
    finally:
        db.close()
    ids = [i["match_id"] for i in _alerts(client, priya, limit=50).json()["items"]]
    assert junk_id not in ids


def test_one_alert_per_posting_across_resume_variants(
    profile_id, client, priya, fake_remotive, fake_ats_boards, any_score
):
    """Two resume variants (two profiles) hitting the same job = one alert."""
    from tests.conftest import new_resume

    resume = client.get(f"/api/job-profiles/{profile_id}", headers={"X-User-Id": priya}).json()
    data = client.get(f"/api/resumes/{resume['resume_id']}", headers={"X-User-Id": priya}).json()[
        "structured_data"
    ]
    rid2 = new_resume(client, priya, "variant", data)
    resp = client.post(f"/api/resumes/{rid2}/job-profile/derive", headers={"X-User-Id": priya})
    pid2 = resp.json()["id"]
    # Same must-haves as `any_score` gave the first profile — otherwise the
    # variant's matches are filtered before dedup is ever exercised.
    resp = client.patch(
        f"/api/job-profiles/{pid2}",
        headers={"X-User-Id": priya},
        json={"must_have_skills": ["FastAPI", "PostgreSQL", "Python"]},
    )
    assert resp.status_code == 200, resp.text

    single = _alerts(client, priya, limit=50).json()["count"]
    assert single == 0, "nothing searched yet"
    assert _search_and_drain(client, priya, profile_id)["status"] == "done"
    once = _alerts(client, priya, limit=50).json()
    assert _search_and_drain(client, priya, pid2)["status"] == "done"
    both = _alerts(client, priya, limit=50).json()

    assert once["count"] > 0
    from sqlalchemy import func, select

    from app.models import JobMatch

    db = client._session_factory()
    try:
        variant_rows = db.scalar(
            select(func.count()).select_from(JobMatch).where(JobMatch.profile_id == uuid.UUID(pid2))
        )
    finally:
        db.close()
    assert variant_rows > 0, "the variant really did match the same postings"
    assert both["count"] == once["count"]
    titles = [(i["title"], i["company"]) for i in both["items"]]
    assert len(titles) == len(set(titles))


def test_alerts_respect_threshold_since_and_dismissals(
    profile_id, client, priya, fake_remotive, fake_ats_boards, any_score, monkeypatch
):
    assert _search_and_drain(client, priya, profile_id)["status"] == "done"
    future = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    assert _alerts(client, priya, since=future).json()["count"] == 0

    monkeypatch.setattr("app.config.settings.job_alert_min_score", 101, raising=False)
    assert _alerts(client, priya).json()["count"] == 0
    monkeypatch.setattr("app.config.settings.job_alert_min_score", 0, raising=False)

    item = _alerts(client, priya).json()["items"][0]
    resp = client.patch(
        f"/api/job-matches/{item['match_id']}",
        headers={"X-User-Id": priya},
        json={"status": "dismissed", "dismissed_reason": "not_a_fit"},
    )
    assert resp.status_code == 200
    ids = [i["match_id"] for i in _alerts(client, priya, limit=50).json()["items"]]
    assert item["match_id"] not in ids


def test_alerts_are_per_user(
    profile_id, client, priya, arjun, fake_remotive, fake_ats_boards, any_score
):
    assert _search_and_drain(client, priya, profile_id)["status"] == "done"
    assert _alerts(client, arjun).json()["count"] == 0


def test_alerts_404_when_feature_off(client, priya, monkeypatch):
    monkeypatch.setattr("app.config.settings.job_search_enabled", False, raising=False)
    assert _alerts(client, priya).status_code == 404
