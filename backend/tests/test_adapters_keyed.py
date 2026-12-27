"""PART-04: Adzuna + Jooble parse fixtures + placeholder-disable behaviour.

Unlike the Tier-A fixtures (recorded from live probes), these keyed-tier
fixtures are built from each vendor's DOCUMENTED response shape — Adzuna's
`results[]` schema and Jooble's `{totalCount, jobs[]}` from
jooble.org/api/about. Routing was proven live 2026-10-25 (400/403 without
keys ≠ 404); a real capture lands the day the owner's keys exist. Fixture
docstrings are the honesty wall: nothing here claims to be a recording.
"""

import pytest

from app.jobs.adapters.adzuna import AdzunaAdapter
from app.jobs.adapters.jooble import JoobleAdapter

DOCUMENTED_ADZUNA = {
    "results": [
        {
            "id": "5101b",
            "title": "Python Backend Developer",
            "company": {"display_name": "FinEdge Systems"},
            "location": {"display_name": "Pune, Maharashtra"},
            "description": "Build FastAPI services for lending platforms.",
            "redirect_url": "https://in.adzuna.com/details/5101b?utm_source=api",
            "created": "2026-10-24T10:30:00Z",
            "salary_min": 900000,
            "salary_max": 1400000,
        },
        {
            "id": "5102c",
            "title": "React Developer",
            "company": {"display_name": "OrbitLytics"},
            "location": {"display_name": "Remote"},
            "description": "<p>Own a Next.js storefront.</p>",
            "redirect_url": "https://in.adzuna.com/details/5102c?utm_source=api",
            "created": "2026-10-22T08:00:00Z",
        },
    ],
    "count": 2,
}

DOCUMENTED_JOOBLE = {
    "totalCount": 2140,
    "jobs": [
        {
            "id": "91235",
            "title": "Senior MERN Developer",
            "location": "Bengaluru",
            "snippet": "<p>Node.js, React, MongoDB for a fintech scale-up.</p>",
            "salary": "18K-25K",
            "source": "naukri.com",
            "company": "VelvetHire",
            "link": "https://jooble.org/jdp/91235",
            "updated": "2026-10-25T09:12:00Z",
            "type": "Full-time",
        },
        {
            "id": "91236",
            "title": "Graduate Engineer Trainee",
            "snippet": "Rotational program.",
            "company": "CoreForge",
            "link": "https://jooble.org/jdp/91236",
            "updated": "junk-not-a-date",
        },
    ],
}


def test_adzuna_parse_documented_shape():
    postings = AdzunaAdapter().parse(DOCUMENTED_ADZUNA)
    assert len(postings) == 2
    first = postings[0]
    assert first.source == "adzuna"
    assert first.company == "FinEdge Systems"
    assert first.location == "Pune, Maharashtra"
    assert first.salary_currency == "INR"  # /in locale
    assert first.salary_is_predicted is False  # structured salary fields
    assert first.apply_kind == "external"  # redirect unhop'd at parse time
    assert "utm_source=api" in first.url
    second = postings[1]
    assert second.remote_type == "remote"
    assert "Next.js" in second.description_text


def test_jooble_parse_documented_shape():
    postings = JoobleAdapter().parse(DOCUMENTED_JOOBLE)
    assert len(postings) == 2
    first = postings[0]
    assert first.source == "jooble"
    assert first.company == "VelvetHire"
    assert first.salary_is_predicted is True  # salary text is free-form
    assert first.tags == ["Full-time"]
    assert first.posted_at is not None and first.posted_at.year == 2026
    # Malformed date degrades to None, never raises.
    assert postings[1].posted_at is None
    # missing id falls back to a link-tail, not "".
    second = JoobleAdapter().parse({"jobs": [{"title": "X", "link": "https://x/abc123"}]})[0]
    assert second.source_job_id == "abc123"


def test_placeholder_keys_disable_keyed_sources(monkeypatch):
    monkeypatch.setattr("app.config.settings.adzuna_app_id", "your_app_id_here", raising=False)
    monkeypatch.setattr("app.config.settings.adzuna_app_key", "", raising=False)
    monkeypatch.setattr("app.config.settings.jooble_api_key", "xxx", raising=False)
    assert not AdzunaAdapter().enabled()
    assert not JoobleAdapter().enabled()


def test_env_comment_junk_disables_too(monkeypatch):
    """2026-11-09 owner repro: `ADZUNA_APP_ID=    # optional; …` parked the
    comment text inside the value and a live 401 happened instead of a clean
    disable. Placeholder detection must see '#'-leading junk."""
    monkeypatch.setattr(
        "app.config.settings.adzuna_app_id", "# optional; without it errors say", raising=False
    )
    monkeypatch.setattr("app.config.settings.adzuna_app_key", "# comment", raising=False)
    monkeypatch.setattr(
        "app.config.settings.jooble_api_key", "# letter-thread paste", raising=False
    )
    assert not AdzunaAdapter().enabled()
    assert not JoobleAdapter().enabled()


def test_real_keys_enable_keyed_sources(monkeypatch):
    monkeypatch.setattr("app.config.settings.adzuna_app_id", "abc123", raising=False)
    monkeypatch.setattr("app.config.settings.adzuna_app_key", "deadbeef", raising=False)
    monkeypatch.setattr("app.config.settings.jooble_api_key", "k-123", raising=False)
    assert AdzunaAdapter().enabled()
    assert JoobleAdapter().enabled()


@pytest.mark.parametrize("adapter_cls", [AdzunaAdapter, JoobleAdapter])
def test_keyed_adapters_degrade_malformed_rows(adapter_cls):
    assert adapter_cls().parse({}) == []
    assert len(adapter_cls().parse({"jobs": ["string-not-dict"], "results": ["also"]})) <= 2
