"""PART-02: the search profile derives from a REAL resume and stays truthful.

Rules produce facts; the model produces language. The split is enforced at
the schema boundary: the LLM's output schema has NO location or salary
fields at all, so a hallucinated one cannot be merged even by accident.

Fixed sample: backend/samples/Tejas_Resume.docx — the owner's own resume,
copied from the uploads. Derivation is asserted on THIS file, not a mock.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.ai import schemas as ai_schemas
from app.ai.agents import derive_search_profile
from app.services import parsing
from app.services.job_profile_service import (
    clean_skill,
    derive_facts,
    seniority_for_years,
    years_of_experience,
)

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "Tejas_Resume.docx"


@pytest.fixture(scope="module")
def sample_data() -> dict:
    raw = parsing.extract_text(SAMPLE.name, SAMPLE.read_bytes())
    return parsing.structure_text(raw)


# ------------------------------------------------------------- rules side ---


def test_sample_file_exists():
    assert SAMPLE.is_file(), (
        f"{SAMPLE} missing — Part 2 pins derivation to the owner's real resume"
    )


def test_facts_come_from_structured_data(sample_data):
    facts = derive_facts(sample_data)
    assert len(facts["skills"]) >= 5, facts["skills"]
    # The parser's known docx noise — "state management (useReducer",
    # "custom hooks)" — must not survive into search targets.
    for skill in facts["skills"]:
        assert "(" not in skill and ")" not in skill, skill
    assert "Full-Stack Software Engineer" in facts["headline"]
    assert any("Ceinsys" in role_or_company for role_or_company in facts["companies"])


def test_years_of_experience_in_a_sane_band(sample_data):
    years = years_of_experience(sample_data["experience"])
    # Apr 2024 start, so 2–4 years for anything written in 2026; assert the
    # BAND, not a fragile exact float that drifts monthly.
    assert 1.5 <= years <= 4.5, years


def test_seniority_bands_are_documented_steps():
    assert seniority_for_years(1.0) == "junior"
    assert seniority_for_years(3.0) == "mid"
    assert seniority_for_years(6.0) == "senior"
    assert seniority_for_years(10.0) == "staff"


def test_clean_skill_repairs_known_parser_shapes():
    assert clean_skill(" state management (useReducer ") == "state management"
    assert clean_skill("custom hooks)") == "custom hooks"
    assert clean_skill("React.js") == "React.js"
    assert clean_skill("Astro (islands)") == "Astro"  # unbalanced or not, trim


# ---------------------------------------------------------- the LLM fence ---


def test_llm_output_schema_has_no_location_or_salary_fields():
    """Locations and salary come from the resume or the user — never the
    model. The cheapest enforcer is that the model's schema CANNOT CARRY
    one, so a merge bug cannot leak a hallucination through."""
    forbidden = {"location", "locations", "salary", "min_salary", "ctc", "compensation"}
    fields = set(ai_schemas.SearchProfileDraft.model_fields)
    assert fields.isdisjoint(forbidden), fields & forbidden


def test_rules_fallback_works_with_no_llm(sample_data, monkeypatch):
    """Unset NVIDIA/GROQ/etc: the screen must still fill (PART-02 done-when)."""
    monkeypatch.setattr("app.ai.llm.is_configured", lambda: False)
    outcome = derive_search_profile(derive_facts(sample_data))
    assert outcome.used_llm is False
    assert outcome.value["titles"], "rule fallback must still produce titles"
    assert outcome.value["seniority"] in {"junior", "mid", "senior", "staff"}
    # The fallback's titles are real: headline or actual roles, not invented.
    joined = " ".join(outcome.value["titles"]).lower()
    assert "engineer" in joined or "developer" in joined


def test_llm_titles_are_cleaned_too(monkeypatch, sample_data):
    """A model echoing noise or empty strings must not reach the profile."""

    class FakeCall:
        model = "test:model"
        latency_ms = 1
        tokens_in = 1
        tokens_out = 1

    draft = ai_schemas.SearchProfileDraft(
        titles=["", "Backend Engineer", "Backend Engineer", "Gardener"],
        seniority="mid",
    )
    monkeypatch.setattr("app.ai.llm.is_configured", lambda: True)
    monkeypatch.setattr("app.ai.llm.structured", lambda **kw: (draft, FakeCall()))
    outcome = derive_search_profile(derive_facts(sample_data))
    assert outcome.used_llm is True
    assert outcome.value["titles"].count("Backend Engineer") == 1
    assert "" not in outcome.value["titles"]


# -------------------------------------------------------------- API level ---
#
# The suite's autouse fixture clears every provider key, so these exercise
# the RULE path — the same path a no-key deployment ships with.

import uuid as _uuid  # noqa: E402  router tests import lazily, below the pure ones

from tests.conftest import new_resume  # noqa: E402


@pytest.fixture()
def jobs_on(monkeypatch):
    monkeypatch.setattr("app.config.settings.job_search_enabled", True, raising=False)


@pytest.fixture()
def resume_id(client, priya, sample_data):
    return new_resume(client, priya, "Tejas sample", sample_data)


def test_routes_404_while_flag_off(client, priya, resume_id):
    resp = client.get(
        f"/api/resumes/{resume_id}/job-profile", headers={"X-User-Id": priya}
    )
    assert resp.status_code == 404


def test_derive_then_get_round_trip(client, priya, resume_id, jobs_on):
    resp = client.get(
        f"/api/resumes/{resume_id}/job-profile", headers={"X-User-Id": priya}
    )
    assert resp.status_code == 404  # nothing derived yet: offer Derive, not errors

    resp = client.post(
        f"/api/resumes/{resume_id}/job-profile/derive", headers={"X-User-Id": priya}
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert len(body["must_have_skills"]) >= 5
    assert body["titles"], "rule fallback must still title the profile"
    assert body["seniority"] in {"junior", "mid", "senior", "staff"}
    assert body["is_user_edited"] is False
    assert body["min_salary"] is None  # never derived (PART-02 don't)

    # Idempotent derive: a second click returns the SAME profile.
    again = client.post(
        f"/api/resumes/{resume_id}/job-profile/derive", headers={"X-User-Id": priya}
    )
    assert again.json()["id"] == body["id"]


def test_patch_flips_is_user_edited(client, priya, resume_id, jobs_on):
    body = client.post(
        f"/api/resumes/{resume_id}/job-profile/derive", headers={"X-User-Id": priya}
    ).json()
    resp = client.patch(
        f"/api/job-profiles/{body['id']}",
        json={"locations": ["Pune"]},
        headers={"X-User-Id": priya},
    )
    assert resp.status_code == 200, resp.text
    after = resp.json()
    assert after["is_user_edited"] is True
    assert after["locations"] == ["Pune"]
    # Fields the UI can't edit must survive a PATCH untouched.
    assert after["must_have_skills"] == body["must_have_skills"]


def test_regenerate_409_over_edits_without_force(client, priya, resume_id, jobs_on):
    body = client.post(
        f"/api/resumes/{resume_id}/job-profile/derive", headers={"X-User-Id": priya}
    ).json()
    client.patch(
        f"/api/job-profiles/{body['id']}",
        json={"titles": ["Platform Engineer"]},
        headers={"X-User-Id": priya},
    )
    resp = client.post(
        f"/api/job-profiles/{body['id']}/regenerate", headers={"X-User-Id": priya}
    )
    assert resp.status_code == 409, resp.status_code
    # The profile is not silently overwritten: the edit survives the refusal.
    kept = client.get(
        f"/api/resumes/{resume_id}/job-profile", headers={"X-User-Id": priya}
    ).json()
    assert kept["titles"] == ["Platform Engineer"]

    forced = client.post(
        f"/api/job-profiles/{body['id']}/regenerate?force=true",
        headers={"X-User-Id": priya},
    )
    assert forced.status_code == 200
    assert forced.json()["is_user_edited"] is False


def test_profiles_are_user_scoped(client, priya, arjun, resume_id, jobs_on):
    body = client.post(
        f"/api/resumes/{resume_id}/job-profile/derive", headers={"X-User-Id": priya}
    ).json()
    resp = client.get(
        f"/api/resumes/{resume_id}/job-profile", headers={"X-User-Id": arjun}
    )
    assert resp.status_code == 404
    resp = client.patch(
        f"/api/job-profiles/{body['id']}",
        json={"titles": ["X"]},
        headers={"X-User-Id": arjun},
    )
    assert resp.status_code == 404, "another user's profile is 404, not 403"

    # And a profile id that doesn't exist at all is also 404.
    resp = client.patch(
        f"/api/job-profiles/{_uuid.uuid4()}",
        json={"titles": ["X"]},
        headers={"X-User-Id": priya},
    )
    assert resp.status_code == 404
