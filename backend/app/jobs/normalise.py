"""Shared normalisers for vendor payloads (PART-03).

Salary text is the most lied-with field in any job API: "70K-80K" means
something, "Competitive" means nothing, and currency is often a symbol we
must not assert. `parse_k_salary` returns `(min, max, currency)` and flags
its own guesswork via the model's salary_is_predicted column.
"""

from __future__ import annotations

import re

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_ENTITY_RE = re.compile(r"&(?:amp|lt|gt|quot|#39);")
_ENTITIES = {
    "&amp;": "&",
    "&lt;": "<",
    "&gt;": ">",
    "&quot;": '"',
    "&#39;": "'",
}

# 70K-80K / $90k – $110k / ₹12L-₹15L / 90000-110000. Range first; a single
# number ("80K+") parses as a min with no max.
_RANGE_RE = re.compile(
    r"(?P<cur>[$₹€£])?\s*(?P<lo>\d+(?:\.\d+)?)\s*(?P<lo_u>[kKlL])?"
    r"(?:\s*[-–—]\s*(?P<cur2>[$₹€£])?\s*(?P<hi>\d+(?:\.\d+)?)\s*(?P<hi_u>[kKlL])?)?"
)
_CURRENCIES = {"$": "USD", "₹": "INR", "€": "EUR", "£": "GBP"}
_UNIT = {"k": 1_000, "l": 100_000}


def html_to_text(html: str) -> str:
    """Tags out, entities in, whitespace collapsed. Deterministic — this text
    feeds scoring and the tailor graph, so it must not depend on a parser's
    mood."""
    if not html:
        return ""

    def entity(match: re.Match[str]) -> str:
        return _ENTITIES.get(match.group(0), match.group(0))

    return _WS_RE.sub(" ", _ENTITY_RE.sub(entity, _TAG_RE.sub(" ", html))).strip()


def parse_k_salary(text: str) -> tuple[int | None, int | None, str]:
    """Free-text salary → (min, max, iso-currency). Honest about absence:

    "Competitive" or "" → (None, None, ""). A malformed range never raises;
    the caller just shows no salary — a missing salary is free, an invented
    one mis-sorts the feed the user is making decisions from.
    """
    if not text or not text.strip():
        return None, None, ""
    m = _RANGE_RE.search(text)
    if not m:
        return None, None, ""
    cur = _CURRENCIES.get(m["cur"] or m["cur2"] or "", "")

    def scale(value: str | None, unit: str | None) -> int | None:
        if value is None:
            return None
        return int(float(value) * (_UNIT.get((unit or "").lower(), 1)))

    return scale(m["lo"], m["lo_u"]), scale(m["hi"], m["hi_u"]), cur
