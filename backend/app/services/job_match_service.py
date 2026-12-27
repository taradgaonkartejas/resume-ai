"""Match scoring: posting × profile (PART-03).

Scoring is 100% rules — the same `heuristics.truth` machinery
(text_match.contains / canonical_aliases) the tailor tab uses, so a term
that counts in tailoring counts identically here. The LLM's only write is
`reasoning`, and only for the top 20; the score column is asserted in
tests to never bear an LLM's fingerprint.

Weights (sum 100) — as amended after the owner's Part-3 eyeball (README
decision 11). The first shipped split measured skills/title/location and
NOTHING about experience level, and its location axis was binary ("remote +
pref allows → full marks"), which let Europe-gated roles a Pune-based
profile can't legally take sit at the top of the feed. Owner's words:
"relevant experience, location, skills". New split:

    must_have skills     40    core competency evidence
    title agreement      15    posting title vs profile titles
    experience fit       15    seniority ladder distance (profile years band
                               vs title/description seniority signals)
    location fit         20    geo-eligibility first, remote preference second
    nice_to_have         10    upside

Exclusions are still filters, not scores: an excluded company/keyword drops
the posting BEFORE scoring.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.models import JobPosting, JobSearchProfile
from app.services.job_profile_service import seniority_for_years
from app.services.text_match import canonical_aliases, contains

W_MUST = 40
W_TITLE = 15
W_EXPERIENCE = 15
W_LOCATION = 20
W_NICE = 10


@dataclass
class MatchDecision:
    """Score plus the reason a posting was dropped (empty when kept)."""

    posting: JobPosting
    score: int
    score_breakdown: dict
    matched_keywords: list[str]
    gap_keywords: list[str]
    dropped_reason: str = ""


def _any_contains(text: str, terms: list[str]) -> list[str]:
    """Case-insensitive whole-word/phrase containment WITH alias expansion,
    so a profile's "K8s" matches a posting's "Kubernetes" — same behaviour
    as tailoring keyword matching."""
    return [t for t in terms if any(contains(text, s) for s in canonical_aliases(t))]


def _title_agreement(profile_titles: list[str], posting_title: str) -> float:
    """0..1 — fraction of profile titles sharing a meaningful token with the
    posting title. 'Backend Engineer' vs 'Senior Backend Engineer' must
    count, so we compare TOKEN SETS minus seniority/stop words."""
    stop = {"senior", "junior", "sr", "jr", "lead", "principal", "staff", "the", "a"}
    low = {t for t in posting_title.lower().split() if t not in stop}
    if not low or not profile_titles:
        return 0.0
    best = 0.0
    for pt in profile_titles:
        toks = {t for t in pt.lower().split() if t not in stop}
        if toks:
            best = max(best, len(low & toks) / max(len(toks), 1))
    return best


# Seniority ladder, aligned with the ONLY band rule in the codebase
# (seniority_for_years). A posting's band is READ from its title first, then
# explicit "N+ years" claims in the body; both are text facts, not guesses.
_LADDER = ["junior", "mid", "senior", "staff"]

_TITLE_SIGNALS = [
    ("intern", "junior"),
    ("junior", "junior"),
    ("jr", "junior"),
    ("entry", "junior"),
    ("senior", "senior"),
    ("sr", "senior"),
    ("staff", "staff"),
    ("principal", "staff"),
    ("lead", "staff"),
    ("head of", "staff"),
    ("manager", "staff"),
    ("director", "staff"),
]


def _posting_seniority_signals(title: str, body: str) -> list[str]:
    signals = [band for token, band in _TITLE_SIGNALS if contains(title.lower(), token)]
    for m in re.finditer(r"(\d+)\+?\s*years", body.lower()):
        signals.append(seniority_for_years(float(m.group(1))))
    return signals


def _experience_fit(profile: JobSearchProfile, posting: JobPosting) -> float:
    """0..1 — seniority LADDER distance between the profile's band and every
    signal the posting states. Two or more steps apart ("junior profile,
    staff posting") is a mismatch worth zero; one step is half. A posting
    with no signals at all earns a cautious 0.6 — absence of a seniority
    word is neutral evidence, not innocence."""
    mine = seniority_for_years(profile.experience_years or 0)
    signals = _posting_seniority_signals(posting.title or "", posting.description_text or "")
    if not signals:
        return 0.6
    dist = min(abs(_LADDER.index(mine) - _LADDER.index(s)) for s in signals)
    return {0: 1.0, 1: 0.5}.get(dist, 0.0)


_GEO_WIDE = ("worldwide", "anywhere", "global")
# Home signal: where the user IS. Derivation pins contact.location into
# profile.locations; an empty list means "unknown", never "anywhere".
_HOME_HINTS = ("india", "remote - india")


def _location_fit(profile: JobSearchProfile, posting: JobPosting) -> float:
    """0, 0.4, 0.6 or 1.0 × W_LOCATION. Geo-eligibility dominates preference:
    a remote posting gated to "USA, Canada" is NOT a location fit for a Pune
    profile however much it loves remote work.

    1.0  posting names a profile location, or is Worldwide/Anywhere
    0.6  remote AND names the profile's home country (e.g. India)
    0.4  remote BUT gated to regions the profile isn't part of
    0.0  onsite/hybrid clearing no profile location, or a remote posting on
         an onsite profile (they asked for an office)
    """
    loc = (posting.location or "").lower()
    want = (profile.remote_pref or "any").lower()
    remote_ok = (posting.remote_type or "").lower() == "remote"

    for prof_loc in profile.locations or []:
        if prof_loc and contains(loc, prof_loc.lower()):
            return 1.0
    if any(g in loc for g in _GEO_WIDE):
        # Worldwide respects remote preference: onsite-askers still get zero.
        return 1.0 if want in {"remote", "hybrid", "any"} else 0.0
    if remote_ok:
        if want not in {"remote", "hybrid", "any"}:
            return 0.0
        for prof_loc in profile.locations or []:
            if (
                prof_loc
                and contains(prof_loc.lower(), "india")
                and any(h in loc for h in _HOME_HINTS)
            ):
                return 0.6
        # Remote but clearly gated to regions not the user's.
        return 0.4
    return 0.0


def _dropped_reason(profile: JobSearchProfile, posting: JobPosting) -> str:
    corp = posting.title + " " + (posting.description_text or "")
    if posting.company_name_raw and any(
        contains(posting.company_name_raw, c) for c in profile.exclude_companies or []
    ):
        return "excluded_company"
    hits = _any_contains(corp, [k for k in (profile.exclude_keywords or []) if k])
    if hits:
        return f"excluded_keyword:{hits[0]}"
    return ""


def score(profile: JobSearchProfile, posting: JobPosting) -> MatchDecision:
    drop = _dropped_reason(profile, posting)
    if drop:
        return MatchDecision(posting, 0, {}, [], [], dropped_reason=drop)

    body = f"{posting.title}\n{posting.description_text or ''}"

    must = [k for k in (profile.must_have_skills or []) if k]
    nice = [k for k in (profile.nice_to_have_skills or []) if k]
    must_hit = _any_contains(body, must)
    nice_hit = _any_contains(body, nice)
    must_score = W_MUST * (len(must_hit) / len(must)) if must else 0
    nice_score = W_NICE * (len(nice_hit) / len(nice)) if nice else 0
    title_score = W_TITLE * _title_agreement(profile.titles or [], posting.title or "")
    exp_score = W_EXPERIENCE * _experience_fit(profile, posting)
    loc_score = W_LOCATION * _location_fit(profile, posting)

    total = max(0, min(100, round(must_score + nice_score + title_score + exp_score + loc_score)))
    matched = must_hit + [k for k in nice_hit if k not in must_hit]
    gap = [k for k in must if k not in must_hit] + [k for k in nice if k not in nice_hit]
    return MatchDecision(
        posting,
        total,
        {
            "must_have": round(must_score, 1),
            "title": round(title_score, 1),
            "experience": round(exp_score, 1),
            "location": round(loc_score, 1),
            "nice_to_have": round(nice_score, 1),
        },
        matched,
        gap,
    )


def filter_and_score(profile: JobSearchProfile, postings: list[JobPosting]) -> list[MatchDecision]:
    """Filter-then-score; drops excluded postings entirely. Returns
    survivors only, sorted best-first."""
    decisions = [score(profile, p) for p in postings]
    return sorted(
        (d for d in decisions if not d.dropped_reason),
        key=lambda d: (-d.score, d.posting.title or ""),
    )
