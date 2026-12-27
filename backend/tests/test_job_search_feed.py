"""PART-04: search → queue → worker → scored feed → dismiss-as-vocabulary,
all over HTTP.

The Remotive adapter's HTTP call is monkeypatched to the RECORDED fixture —
CI never touches the network. Everything else is real: enqueue → claim →
dedup → scoring → per-source counts on the run row. The queue is drained
synchronously in the test process via `app.worker.run_search_job` on a
claimed row — same code the docker'd worker runs, no special test seam.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.jobs.adapters.remotive import RemotiveAdapter
from tests.conftest import new_resume
from tests.test_remotive_adapter import RECORDED

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "Tejas_Resume.docx"


@pytest.fixture()
def jobs_on(monkeypatch):
    monkeypatch.setattr("app.config.settings.job_search_enabled", True, raising=False)


@pytest.fixture()
def fake_remotive(monkeypatch):
    """The one seam the card allows in tests: fixture in, never network."""

    def _search(self, profile, cursor=None):
        return self.parse(RECORDED)

    monkeypatch.setattr(RemotiveAdapter, "search", _search)
    # Resolve-PII: no live one-hop in tests — worker's resolve_online=False
    # comes along for free because the test claims inline, offline.
    monkeypatch.setattr(
        "app.services.job_search_service.resolve_route.one_hop_http_get",
        lambda url, timeout=12.0: url,
    )


@pytest.fixture()
def fake_ats_boards(monkeypatch):
    """GH/LV must never ring live in CI either — same fixture seam as Remotive.
    The drain now seeds 5 companies on first search (fresh-DB fix), so these
    adapters arrive with real tokens; fixture parse replaces the HTTP leg."""
    from app.jobs.adapters.greenhouse import GreenhouseAdapter
    from app.jobs.adapters.lever import LeverAdapter
    from tests.test_adapters_ats import RECORDED_GH, RECORDED_LV

    def _gh_search(self, profile, cursor=None):
        out = []
        for token in self.tokens:
            out.extend(self.parse(RECORDED_GH, token))
        return out

    def _lv_search(self, profile, cursor=None):
        out = []
        for company in self.companies:
            out.extend(self.parse(RECORDED_LV, company))
        return out

    monkeypatch.setattr(GreenhouseAdapter, "search", _gh_search)
    monkeypatch.setattr(LeverAdapter, "search", _lv_search)


@pytest.fixture()
def profile_id(client, priya, jobs_on):
    from app.services import parsing

    raw = parsing.extract_text(SAMPLE.name, SAMPLE.read_bytes())
    data = parsing.structure_text(raw)
    rid = new_resume(client, priya, "Tejas sample", data)

    resp = client.post(f"/api/resumes/{rid}/job-profile/derive", headers={"X-User-Id": priya})
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


def _drain_queue():
    """The test's stand-in for `python -m app.worker`: claim every queued
    row and run it through the real worker path — same SessionLocal, same
    services. The suite runs with a dead REDIS_URL too (conftest fixture),
    so drain-by-poll IS the fallback behaviour, exercised to the letter."""
    from app.db import SessionLocal
    from app.services.queue_service import QueueService
    from app.worker import run_search_job

    db = SessionLocal()
    try:
        queue = QueueService(db)
        while (run := queue.claim_next("search")) is not None:
            try:
                run_search_job(db, run)
            except Exception as exc:  # noqa: BLE001 — parity with worker.main
                queue.fail(run, exc)
            finally:
                db.rollback() if False else None
    finally:
        db.close()


def _search_and_drain(client, priya, pid):
    resp = client.post(f"/api/job-profiles/{pid}/search", headers={"X-User-Id": priya})
    assert resp.status_code == 202, resp.text
    run_id = resp.json()["run_id"]
    _drain_queue()
    return client.get(f"/api/job-runs/{run_id}", headers={"X-User-Id": priya}).json()


def _feed(client, priya, pid, **qs):
    from urllib.parse import urlencode

    suffix = f"?{urlencode(qs)}" if qs else ""
    return client.get(f"/api/job-profiles/{pid}/matches{suffix}", headers={"X-User-Id": priya})


def test_search_202_then_run_done_with_counts(
    profile_id, client, priya, fake_remotive, fake_ats_boards
):
    run = _search_and_drain(client, priya, profile_id)
    assert run["status"] == "done", run["errors"]
    assert run["kind"] == "search"
    assert run["counts_per_source"]["remotive"] == 2

    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Company

    with SessionLocal() as db:
        companies = list(db.scalars(select(Company).where(Company.ats_vendor != "")))
    assert len(companies) >= 5, (
        "a search on a fresh DB must PLANT the Tier-A seed list — else the "
        "big lane silently depends on the scheduler having ticked first"
    )
    # Whole board fixture fan-out is WHAT the counts report: raw rows per
    # token/company, before dedup eats the repeats (upsert refresh pass).
    assert run["counts_per_source"]["greenhouse"] == 6  # 3 tokens × 2 fixtured rows
    assert run["counts_per_source"]["lever"] == 4  # 2 companies × 2 fixtured rows

    feed = _feed(client, priya, profile_id)
    assert feed.status_code == 200
    matches = feed.json()
    # 2 remotive + 2 greenhouse + 2 lever unique postings (same-row repeats
    # across tokens/companies re-claim pass 0 — refresh, not new rows).
    assert len(matches) == 6

    scores = [m["score"] for m in matches]
    assert scores == sorted(scores, reverse=True)
    assert all(0 <= s <= 100 for s in scores)
    assert matches[0]["score"] >= 20, (
        "owner-resume (FastAPI, PostgreSQL in nice_to_have) vs. the fixture's "
        "FastAPI/PostgreSQL row must agree SOMEWHERE"
    )
    assert any(m["posting"]["apply_kind"] == "ats_form" for m in matches), (
        "Tier-A boards present ⇒ at least one ats_form card lands in the feed"
    )
    assert matches[0]["matched_keywords"] or matches[0]["breakdown"]["title"] > 0
    assert set(matches[0]["breakdown"]) == {
        "must_have",
        "title",
        "experience",
        "location",
        "nice_to_have",
    }

    acme = next(m for m in matches if m["posting"]["company_name_raw"] == "Acme Labs")
    assert acme["posting"]["salary_min"] == 70000
    assert acme["posting"]["salary_is_predicted"] is True
    assert acme["posting"]["source"] == "remotive"
    assert acme["posting"]["apply_kind"] in {"external", "ats_form", "portal"}

    filtered = _feed(client, priya, profile_id, min_score=matches[0]["score"])
    assert [m["score"] for m in filtered.json()] == [matches[0]["score"]]


def test_search_while_one_is_in_flight_returns_the_same_run(profile_id, client, priya):
    """No drain between clicks: the second POST must hand back the queued
    run, not stack a duplicate behind it."""
    first = client.post(f"/api/job-profiles/{profile_id}/search", headers={"X-User-Id": priya})
    second = client.post(f"/api/job-profiles/{profile_id}/search", headers={"X-User-Id": priya})
    assert first.status_code == second.status_code == 202
    assert first.json()["run_id"] == second.json()["run_id"]

    from sqlalchemy import func, select

    from app.models import JobRun

    db = client._session_factory()
    try:
        queued = db.scalar(
            select(func.count()).select_from(JobRun).where(JobRun.status == "queued")
        )
    finally:
        db.close()
    assert queued == 1


def test_second_search_within_a_minute_is_429(
    profile_id, client, priya, fake_remotive, fake_ats_boards
):
    assert _search_and_drain(client, priya, profile_id)["status"] == "done"
    resp = client.post(f"/api/job-profiles/{profile_id}/search", headers={"X-User-Id": priya})
    assert resp.status_code == 429
    assert "Nightly coverage" in resp.json()["detail"]


def test_dismiss_wrong_company_folds_into_profile(
    profile_id, client, priya, fake_remotive, fake_ats_boards, monkeypatch
):
    assert _search_and_drain(client, priya, profile_id)["status"] == "done"
    match = _feed(client, priya, profile_id).json()[0]
    company = match["posting"]["company_name_raw"]

    resp = client.patch(
        f"/api/job-matches/{match['id']}",
        headers={"X-User-Id": priya},
        json={"status": "dismissed", "dismissed_reason": "wrong_company"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "dismissed"

    profile = client.get(f"/api/job-profiles/{profile_id}", headers={"X-User-Id": priya}).json()
    assert company in profile["exclude_companies"]

    monkeypatch.setattr("app.services.job_search_service.RATE_LIMIT_SECONDS", 0, raising=False)
    assert _search_and_drain(client, priya, profile_id)["status"] == "done"
    feed = _feed(client, priya, profile_id, status="new")
    assert all(m["posting"]["company_name_raw"] != company for m in feed.json()), (
        "an excluded company must not resurface as a fresh match"
    )


def test_search_is_user_scoped(profile_id, client, arjun, fake_remotive):
    resp = client.post(f"/api/job-profiles/{profile_id}/search", headers={"X-User-Id": arjun})
    assert resp.status_code == 404


def test_routes_404_while_flag_off(client, priya):
    resp = client.post(
        "/api/job-profiles/00000000-0000-0000-0000-000000000000/search",
        headers={"X-User-Id": priya},
    )
    assert resp.status_code == 404


def test_job_run_is_user_scoped(profile_id, client, priya, arjun, fake_remotive, fake_ats_boards):
    resp = client.post(f"/api/job-profiles/{profile_id}/search", headers={"X-User-Id": priya})
    run_id = resp.json()["run_id"]
    assert client.get(f"/api/job-runs/{run_id}", headers={"X-User-Id": arjun}).status_code == 404
    _drain_queue()
