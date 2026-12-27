"""The answer bank's vocabulary (task A1): the standard screening questions,
and the deterministic rule that maps a form's question onto one of them.

There is deliberately NO model in this file. A screening answer is a
statement the user makes to an employer under their own name, so the rule
is: a question that clearly means exactly one known slot gets the user's
saved answer; anything ambiguous or unknown is ASKED (needs_input), never
guessed. A model may later help *phrase* a selected answer for a field's
type — it never picks or invents one.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class AnswerSlot:
    key: str
    label: str  # what the UI asks the user
    patterns: tuple[str, ...]  # normalized phrases; one inside a question = this slot
    kind: str = "text"  # text | yes_no | number
    sensitive: bool = False  # masked in the UI, never placed in an LLM prompt
    hint: str = ""


CATALOG: tuple[AnswerSlot, ...] = (
    AnswerSlot(
        "notice_period",
        "Notice period",
        (
            "notice period",
            "how soon can you join",
            "how soon can you start",
            "when can you start",
            "when can you join",
            "earliest start date",
            "earliest joining date",
            "available to start",
        ),
        hint="e.g. 30 days, Immediate",
    ),
    AnswerSlot(
        "current_ctc",
        "Current CTC",
        ("current ctc", "current salary", "current compensation", "current annual ctc"),
        sensitive=True,
        hint="e.g. 12 LPA",
    ),
    AnswerSlot(
        "expected_ctc",
        "Expected CTC",
        (
            "expected ctc",
            "expected salary",
            "expected compensation",
            "salary expectation",
            "salary expectations",
            "desired salary",
            "desired compensation",
            "compensation expectation",
            "compensation expectations",
        ),
        sensitive=True,
        hint="e.g. 18 LPA",
    ),
    AnswerSlot(
        "work_authorization",
        "Legally authorized to work where the job is?",
        (
            "authorized to work",
            "authorised to work",
            "legally authorized",
            "legally authorised",
            "work authorization",
            "work authorisation",
            "eligible to work",
            "right to work",
        ),
        kind="yes_no",
    ),
    AnswerSlot(
        "needs_sponsorship",
        "Need visa sponsorship?",
        (
            "require sponsorship",
            "need sponsorship",
            "visa sponsorship",
            "require visa sponsorship",
            "require a visa",
            "need a visa",
        ),
        kind="yes_no",
    ),
    AnswerSlot(
        "willing_to_relocate",
        "Willing to relocate?",
        ("willing to relocate", "open to relocation", "open to relocating", "able to relocate"),
        kind="yes_no",
    ),
    AnswerSlot(
        "years_experience",
        "Total years of professional experience",
        (
            "years of experience",
            "years of professional experience",
            "years of relevant experience",
            "years of work experience",
        ),
        kind="number",
    ),
    AnswerSlot(
        "current_location",
        "Current city",
        ("current location", "current city", "where are you located", "where are you based"),
    ),
    AnswerSlot(
        "heard_about",
        "How did you hear about the role?",
        (
            "how did you hear",
            "where did you hear",
            "how did you find",
            "where did you find this",
            "referral source",
        ),
        hint="e.g. Company careers page",
    ),
)

SLOTS: dict[str, AnswerSlot] = {s.key: s for s in CATALOG}
CUSTOM_PREFIX = "q:"


def normalize(text: str) -> str:
    """Lowercase, letters/digits/spaces only, single spaces."""
    text = re.sub(r"[^a-z0-9]+", " ", (text or "").lower())
    return re.sub(r"\s+", " ", text).strip()


def custom_key(question: str) -> str:
    """Stable bank key for a question outside the catalog, from its text."""
    return CUSTOM_PREFIX + hashlib.sha1(normalize(question).encode()).hexdigest()[:12]


def slots_for(question: str) -> list[AnswerSlot]:
    """Every catalog slot whose phrasing appears in the question, matched on
    word boundaries ("relocate" never fires inside "relocated")."""
    q = f" {normalize(question)} "
    return [s for s in CATALOG if any(f" {p} " in q for p in s.patterns)]
