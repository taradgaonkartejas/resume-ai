"""Answer bank (task A1): the user's saved screening answers, and the rule
that resolves a form's questions against them.

Provenance is the whole point (DESIGN-JOBS §7, README guardrail 2): every
resolved answer comes from the bank, entered and attested by the user. A
question the bank can't answer unambiguously resolves to `missing`,
`ambiguous` or `unknown` — the application then waits on the user
(needs_input); nothing here ever produces a value on its own.

Sensitive entries (CTC) are flagged so the UI masks them and so prompt
builders can refuse them; the values themselves are only ever handed to
the form-fill engine.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from app.jobs.answer_catalog import (
    CATALOG,
    CUSTOM_PREFIX,
    SLOTS,
    custom_key,
    normalize,
    slots_for,
)
from app.models import AnswerBankEntry
from app.repositories.job_answer_repository import AnswerBankRepository
from app.services.exceptions import ProfileNotFound, ValidationError

MAX_VALUE_CHARS = 2000


@dataclass
class Resolution:
    """One form question against the bank."""

    question: str
    status: str  # answered | missing | ambiguous | unknown
    key: str = ""  # the slot or custom key, when one was identified
    label: str = ""  # what to ask the user
    value: str = ""  # only when answered — straight from the bank
    sensitive: bool = False
    candidates: tuple[str, ...] = ()  # ambiguous: the slots it touched

    @property
    def source(self) -> str:
        """Provenance as stored on applications.answers: bank, or nothing."""
        return "bank" if self.status == "answered" else ""


class AnswerService:
    def __init__(self, entries: AnswerBankRepository) -> None:
        self.entries = entries

    # ----------------------------------------------------------- reads ---
    def list(self, user_id: uuid.UUID) -> list[dict]:
        """Every catalog slot (answered or not, so the UI can offer them)
        followed by the user's custom questions."""
        saved = {e.key: e for e in self.entries.list_for_user(user_id)}
        rows = []
        for slot in CATALOG:
            entry = saved.get(slot.key)
            rows.append(
                self._row(slot.key, slot.label, slot.kind, slot.sensitive, slot.hint, entry)
            )
        for key, entry in saved.items():
            if key.startswith(CUSTOM_PREFIX):
                label = (entry.question_patterns or [key])[0]
                rows.append(self._row(key, label, entry.kind, entry.is_sensitive, "", entry))
        return rows

    @staticmethod
    def _row(key, label, kind, sensitive, hint, entry: AnswerBankEntry | None) -> dict:
        return {
            "key": key,
            "label": label,
            "kind": kind,
            "sensitive": bool(sensitive),
            "hint": hint,
            "custom": key.startswith(CUSTOM_PREFIX),
            "value": entry.value if entry else "",
            "has_value": bool(entry and entry.value),
            "attested_at": entry.attested_at.isoformat() if entry and entry.attested_at else None,
        }

    # ---------------------------------------------------------- writes ---
    def save(
        self,
        user_id: uuid.UUID,
        value: str,
        *,
        key: str | None = None,
        question: str | None = None,
    ) -> dict:
        """Save one answer, attested now. A catalog `key`, or a `question`
        outside the catalog (stored verbatim, matched by its exact text)."""
        value = (value or "").strip()
        if not value:
            raise ValidationError("An answer can't be empty — delete it instead.")
        if len(value) > MAX_VALUE_CHARS:
            raise ValidationError(f"Answers are limited to {MAX_VALUE_CHARS} characters.")
        if key is None and question is None:
            raise ValidationError("Say which question this answers.")
        if key is not None and key in SLOTS:
            slot = SLOTS[key]
            patterns, kind, sensitive = [], slot.kind, slot.sensitive
        else:
            question = (question or "").strip()
            if not normalize(question):
                raise ValidationError("Unknown answer key, and no question text given.")
            key = custom_key(question)
            patterns, kind, sensitive = [question], "text", False
        entry = self.entries.get_by_key(user_id, key)
        now = datetime.now(UTC)
        if entry is None:
            entry = self.entries.create(
                user_id,
                key,
                value,
                question_patterns=patterns,
                kind=kind,
                is_sensitive=sensitive,
                attested_at=now,
            )
        else:
            entry.value = value
            entry.attested_at = now
        self.entries.db.commit()
        label = SLOTS[key].label if key in SLOTS else question
        hint = SLOTS[key].hint if key in SLOTS else ""
        return self._row(key, label, kind, sensitive, hint, entry)

    def delete(self, user_id: uuid.UUID, key: str) -> None:
        entry = self.entries.get_by_key(user_id, key)
        if entry is None:
            raise ProfileNotFound("No saved answer for that question")
        self.entries.delete(entry)
        self.entries.db.commit()

    # --------------------------------------------------------- resolve ---
    def resolve(self, user_id: uuid.UUID, questions: list[str]) -> list[Resolution]:
        """Each form question → the user's answer, or why there isn't one."""
        saved = {e.key: e for e in self.entries.list_for_user(user_id)}
        exact = {
            normalize(p): e
            for e in saved.values()
            if e.key.startswith(CUSTOM_PREFIX)
            for p in (e.question_patterns or [])
        }
        out: list[Resolution] = []
        for question in questions:
            custom = exact.get(normalize(question))
            if custom is not None and custom.value:
                out.append(
                    Resolution(
                        question,
                        "answered",
                        key=custom.key,
                        label=question,
                        value=custom.value,
                        sensitive=custom.is_sensitive,
                    )
                )
                continue
            slots = slots_for(question)
            if not slots:
                out.append(
                    Resolution(question, "unknown", key=custom_key(question), label=question)
                )
            elif len(slots) > 1:
                out.append(
                    Resolution(
                        question,
                        "ambiguous",
                        key=custom_key(question),
                        label=question,
                        candidates=tuple(s.key for s in slots),
                    )
                )
            else:
                slot = slots[0]
                entry = saved.get(slot.key)
                if entry is not None and entry.value:
                    out.append(
                        Resolution(
                            question,
                            "answered",
                            key=slot.key,
                            label=slot.label,
                            value=entry.value,
                            sensitive=slot.sensitive,
                        )
                    )
                else:
                    out.append(
                        Resolution(
                            question,
                            "missing",
                            key=slot.key,
                            label=slot.label,
                            sensitive=slot.sensitive,
                        )
                    )
        return out
