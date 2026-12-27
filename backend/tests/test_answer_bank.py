"""Answer bank (task A1): deterministic question → saved-answer resolution.

The provenance rule under test: a value only ever comes from what the user
saved. Ambiguous and unknown questions are ASKED, never guessed.
"""

from __future__ import annotations

import pytest

from app.jobs.answer_catalog import SLOTS, custom_key, slots_for

H = "X-User-Id"


@pytest.fixture()
def jobs_on(monkeypatch):
    monkeypatch.setattr("app.config.settings.job_search_enabled", True, raising=False)


@pytest.mark.parametrize(
    ("question", "slot"),
    [
        ("What is your notice period?", "notice_period"),
        ("How soon can you join us?", "notice_period"),
        ("Expected CTC (in LPA)", "expected_ctc"),
        ("What are your salary expectations?", "expected_ctc"),
        ("Current CTC", "current_ctc"),
        ("Are you legally authorized to work in India?", "work_authorization"),
        ("Will you now or in the future require visa sponsorship?", "needs_sponsorship"),
        ("Are you willing to relocate to Bengaluru?", "willing_to_relocate"),
        ("How many years of experience do you have with Python?", "years_experience"),
        ("How did you hear about this job?", "heard_about"),
    ],
)
def test_catalog_recognises_common_phrasings(question, slot):
    assert [s.key for s in slots_for(question)] == [slot]


def test_phrases_match_on_word_boundaries_only():
    assert slots_for("Have you relocated before?") == []


def test_compound_question_touches_two_slots():
    q = "Are you authorized to work in the US, and will you require sponsorship?"
    assert {s.key for s in slots_for(q)} == {"work_authorization", "needs_sponsorship"}


def test_ctc_slots_are_sensitive():
    assert SLOTS["current_ctc"].sensitive and SLOTS["expected_ctc"].sensitive
    assert not SLOTS["notice_period"].sensitive


def _resolve(client, user, questions):
    resp = client.post("/api/answers/resolve", headers={H: user}, json={"questions": questions})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_resolve_never_answers_what_the_user_has_not_saved(client, priya, jobs_on):
    rows = _resolve(
        client,
        priya,
        [
            "What is your notice period?",
            "Are you authorized to work here and do you need sponsorship?",
            "What is your favourite colour?",
        ],
    )
    assert [r["status"] for r in rows] == ["missing", "ambiguous", "unknown"]
    assert all(r["value"] == "" and r["source"] == "" for r in rows)
    assert rows[0]["key"] == "notice_period" and rows[0]["label"] == "Notice period"
    assert set(rows[1]["candidates"]) == {"work_authorization", "needs_sponsorship"}


def test_saved_answer_resolves_with_bank_provenance(client, priya, jobs_on):
    resp = client.put("/api/answers/notice_period", headers={H: priya}, json={"value": "30 days"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["attested_at"]

    (row,) = _resolve(client, priya, ["How soon can you start?"])
    assert row["status"] == "answered"
    assert row["value"] == "30 days" and row["source"] == "bank"


def test_custom_question_is_remembered_by_its_exact_text(client, priya, jobs_on):
    question = "Do you have experience with Kafka in production?"
    resp = client.put(
        "/api/answers/ignored",
        headers={H: priya},
        json={"value": "Yes, 2 years", "question": question},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["key"] == custom_key(question) and resp.json()["custom"]

    same, other = _resolve(
        client, priya, ["do you have experience with KAFKA in production", "Kafka?"]
    )
    assert same["status"] == "answered" and same["value"] == "Yes, 2 years"
    assert other["status"] == "unknown", "only the exact question, never a near neighbour"


def test_answering_an_ambiguous_question_stores_it_as_its_own_entry(client, priya, jobs_on):
    q = "Are you authorized to work in India and will you require sponsorship?"
    (before,) = _resolve(client, priya, [q])
    client.put(
        f"/api/answers/{before['key']}",
        headers={H: priya},
        json={"value": "Yes / No", "question": q},
    )
    (after,) = _resolve(client, priya, [q])
    assert after["status"] == "answered" and after["value"] == "Yes / No"


def test_list_offers_every_catalog_slot_then_custom_entries(client, priya, jobs_on):
    client.put("/api/answers/expected_ctc", headers={H: priya}, json={"value": "18 LPA"})
    client.put("/api/answers/x", headers={H: priya}, json={"value": "No", "question": "Own a car?"})
    rows = client.get("/api/answers", headers={H: priya}).json()
    keys = [r["key"] for r in rows]
    assert keys[: len(SLOTS)] == list(SLOTS)
    ctc = next(r for r in rows if r["key"] == "expected_ctc")
    assert ctc["sensitive"] and ctc["has_value"] and ctc["value"] == "18 LPA"
    assert rows[-1]["custom"] and rows[-1]["label"] == "Own a car?"


def test_empty_answer_is_rejected_and_delete_removes(client, priya, jobs_on):
    resp = client.put("/api/answers/notice_period", headers={H: priya}, json={"value": "  "})
    assert resp.status_code == 422
    client.put("/api/answers/notice_period", headers={H: priya}, json={"value": "Immediate"})
    assert client.delete("/api/answers/notice_period", headers={H: priya}).status_code == 204
    (row,) = _resolve(client, priya, ["Notice period"])
    assert row["status"] == "missing"
    assert client.delete("/api/answers/notice_period", headers={H: priya}).status_code == 404


def test_answers_are_per_user(client, priya, arjun, jobs_on):
    client.put("/api/answers/notice_period", headers={H: priya}, json={"value": "60 days"})
    (row,) = _resolve(client, arjun, ["What is your notice period?"])
    assert row["status"] == "missing"


def test_answer_routes_404_when_feature_off(client, priya, monkeypatch):
    monkeypatch.setattr("app.config.settings.job_search_enabled", False, raising=False)
    assert client.get("/api/answers", headers={H: priya}).status_code == 404
