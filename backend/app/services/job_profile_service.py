"""Search-profile derivation and lifecycle (PART-02; DESIGN-JOBS §4 profile).

The split that carries the weight (PART-02 card):

    RULES produce facts  — skills, locations, years; already parsed by the
                           resume pipeline, a model re-reading them can only
                           add error.
    MODEL produces language — titles and seniority only, fenced by the
                           SearchProfileDraft schema (no location/salary
                           fields exist to hallucinate into).

Rules-alone must still fill the screen with no model key — the same
contract `_rule_drafts` keeps for suggestions.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime

from app.ai import agents
from app.config import settings
from app.models import JobSearchProfile
from app.repositories.job_profile_repository import JobSearchProfileRepository
from app.repositories.resume_repository import ResumeRepository
from app.services.exceptions import (
    ProfileEditedConflict,
    ProfileNotFound,
    ResumeNotFound,
)

logger = logging.getLogger(__name__)

#: Skills carried onto a search beyond this count dilute the match signal
#: more than they add recall (Part 3 scores against these verbatim).
MAX_MUST_HAVE = 10
MAX_NICE_TO_HAVE = 12
MAX_TITLES = 5

_MONTH_YEAR = re.compile(r"^(?P<mon>[A-Za-z]{3,9})[.\s]+(?P<year>(19|20)\d{2})")


def clean_skill(raw: str) -> str:
    """Normalize one skills-chip into a searchable keyword.

    The docx parser's parents-split noise is a known shape: a labelled
    group item can be clipped mid-parenthesis (``"state management
    (useReducer"`` / ``"custom hooks)"`` in the pinned sample). A keyword
    with dangling punctuation never matches an Adzuna query, so the repair
    happens once, HERE, rather than in every consumer.
    """
    text = " ".join(str(raw).split())
    # Unbalanced opens: drop the whole trailing parenthesis.
    if text.count("(") > text.count(")"):
        text = text[: text.index("(")]
    # Unbalanced closes (the split leftover): drop from the first stray ")".
    elif ")" in text and "(" not in text:
        text = text[: text.index(")")]
    elif "(" in text:
        # Balanced parenthetical detail ("Astro (islands)") duplicates the
        # bare skill for search purposes; search engines key on the name.
        text = text[: text.index("(")]
    return text.strip(" .,;-")


def seniority_for_years(years: float) -> str:
    """Documented bands; the ONLY seniority rule in the codebase (the agent
    fallback imports this rather than copying it)."""
    if years < 2:
        return "junior"
    if years < 5:
        return "mid"
    if years < 8:
        return "senior"
    return "staff"


def _parse_month_year(value: str) -> datetime | None:
    m = _MONTH_YEAR.match(str(value).strip())
    if not m:
        return None
    try:
        return datetime.strptime(f"{m['mon'][:3]} {m['year']}", "%b %Y")
    except ValueError:
        return None


def years_of_experience(experience: list[dict]) -> float:
    """Earliest start_date to now (current roles) or the latest end_date.

    Reads the parser's own start/end split; unparseable dates are skipped
    rather than guessed — a missing year estimate is free, a wrong one
    silently mis-grades every match score built on it.
    """
    starts: list[datetime] = []
    ends: list[datetime] = []
    for entry in experience or []:
        start = _parse_month_year(entry.get("start_date") or "")
        if start:
            starts.append(start)
        end = _parse_month_year(entry.get("end_date") or "")
        if end:
            ends.append(end)
    if not starts:
        return 0.0
    now = datetime.now()
    return max(0.0, (now - min(starts)).days / 365.25)


def derive_facts(structured_data: dict) -> dict:
    """Deterministic extraction from an ALREADY-PARSED resume.

    Everything the model is allowed to see originates here — which is also
    the truthfulness fence: if a fact isn't in this dict, the prompt cannot
    mention it.
    """
    contact = structured_data.get("contact") or {}
    experience = structured_data.get("experience") or []

    skills: list[str] = []
    for group in structured_data.get("skills") or []:
        for item in group.get("items") or []:
            cleaned = clean_skill(item)
            if cleaned and cleaned.lower() not in {s.lower() for s in skills}:
                skills.append(cleaned)

    return {
        "headline": contact.get("headline", "") or "",
        "roles": [e.get("role", "") for e in experience if (e.get("role") or "").strip()],
        "companies": [e.get("company", "") for e in experience if (e.get("company") or "").strip()],
        "skills": skills,
        "years": round(years_of_experience(experience), 1),
        # locations is resume-contact only; empty means the user fills it in.
        "locations": [contact["location"]] if contact.get("location") else [],
        # Nothing salary-related is DERIVED, ever (PART-02 don't).
    }


class JobProfileService:
    def __init__(
        self,
        profiles: JobSearchProfileRepository,
        resumes: ResumeRepository,
    ) -> None:
        self.profiles = profiles
        self.resumes = resumes

    # ------------------------------------------------------------ reads ---
    def get_for_resume(self, resume_id: uuid.UUID, user_id: uuid.UUID) -> JobSearchProfile:
        profile = self.profiles.get_for_resume(user_id, resume_id)
        if profile is None:
            raise ProfileNotFound("No search profile for this resume yet")
        return profile

    def get(self, profile_id: uuid.UUID, user_id: uuid.UUID) -> JobSearchProfile:
        profile = self.profiles.get(profile_id)
        if profile is None or profile.user_id != user_id:
            raise ProfileNotFound("Search profile not found")
        return profile

    # ------------------------------------------------------------ derive ---
    def derive(self, resume_id: uuid.UUID, user_id: uuid.UUID) -> JobSearchProfile:
        """Idempotent: an existing profile is returned, not re-derived — the
        user's edits ("the search you want is not the resume you have") must
        survive a second click on Derive."""
        existing = self.profiles.get_for_resume(user_id, resume_id)
        if existing is not None:
            return existing
        created = self._build(resume_id, user_id)
        # Check-then-insert races (a double-mounted effect, a double click)
        # each see "none yet" and each insert — one resume once had 7
        # profiles. There's no unique index to lean on, so the loser of the
        # race removes its own fresh, match-less row and returns the winner.
        winner = self.profiles.get_for_resume(user_id, resume_id)
        if winner is not None and winner.id != created.id:
            self.profiles.db.delete(created)
            self.profiles.db.commit()
            return winner
        return created

    def regenerate(
        self, profile_id: uuid.UUID, user_id: uuid.UUID, force: bool = False
    ) -> JobSearchProfile:
        profile = self.get(profile_id, user_id)
        if profile.is_user_edited and not force:
            raise ProfileEditedConflict(
                "Search profile was hand-edited; regenerate with force=true to discard"
            )
        resume_id = profile.resume_id
        if resume_id is None:
            raise ProfileEditedConflict(
                "Resume was deleted; regenerate is impossible — edit the profile"
            )
        fresh = self._build(resume_id, user_id, existing=profile)
        return fresh

    def _build(
        self,
        resume_id: uuid.UUID,
        user_id: uuid.UUID,
        existing: JobSearchProfile | None = None,
    ) -> JobSearchProfile:
        # Ownership is resolved in the query (get_owned), like every other
        # service: the 404-and-403-are-one-answer rule is not re-litigated here.
        resume = self.resumes.get_owned(resume_id, user_id)
        if resume is None:
            raise ResumeNotFound("Resume not found")
        facts = derive_facts(resume.structured_data or {})
        outcome = agents.derive_search_profile(facts)

        # Seniority in the profile OUT is deterministic
        # (seniority_for_years(stored years)) — experience years are the
        # fact, and a fact is not overridable by prose. The model's band is
        # used only as a disagreement signal in the logs, which is where a
        # "why did my titles skew senior?" question gets answered.
        llm_seniority = outcome.value.get("seniority", "")
        rule_seniority = seniority_for_years(facts["years"])
        if llm_seniority and llm_seniority != rule_seniority:
            logger.info(
                "seniority disagreement on profile derive: rules=%s llm=%s — rules win",
                rule_seniority, llm_seniority,
            )

        titles = outcome.value["titles"][:MAX_TITLES]
        skills = facts["skills"]
        fields = dict(
            titles=titles,
            must_have_skills=skills[:MAX_MUST_HAVE],
            nice_to_have_skills=skills[MAX_MUST_HAVE : MAX_MUST_HAVE + MAX_NICE_TO_HAVE],
            locations=facts["locations"],
            remote_pref="any",
            min_salary=None,  # never derived; the user sets it or it stays empty
            currency="INR",
            experience_years=facts["years"],
            exclude_companies=[],
            exclude_keywords=[],
            is_user_edited=False,
        )
        if existing is None:
            profile = self.profiles.create(user_id=user_id, resume_id=resume_id, **fields)
        else:
            profile = existing
            for key, value in fields.items():
                setattr(profile, key, value)
        # Services own the transaction — repositories flush only. Each
        # mutation here is one logical unit, so one commit each.
        self.profiles.db.commit()
        return profile

    # -------------------------------------------------------------- edit ---
    _EDITABLE = {
        "titles",
        "must_have_skills",
        "nice_to_have_skills",
        "locations",
        "remote_pref",
        "min_salary",
        "currency",
        "experience_years",
        "exclude_companies",
        "exclude_keywords",
        "is_active",
    }

    def patch(self, profile_id: uuid.UUID, user_id: uuid.UUID, changes: dict) -> JobSearchProfile:
        profile = self.get(profile_id, user_id)
        for key, value in changes.items():
            if key in self._EDITABLE:
                setattr(profile, key, value)
        # Any manual change — even toggling is_active — marks the profile as
        # user-owned so a regenerate round trips through the 409 first.
        profile.is_user_edited = True
        self.profiles.flush()
        self.profiles.db.commit()
        return profile


def feature_enabled() -> None:
    """DESIGN-JOBS §10: the whole feature is off unless JOB_SEARCH_ENABLED=
    true. Surfaced as 404 (ProfileNotFound), matching how Tier C routes
    behave with tier_c_enabled=False — disabled features are invisible, not
    merely refused, so probing cannot fingerprint the deployment."""
    if not settings.job_search_enabled:
        raise ProfileNotFound("Job search is disabled on this deployment")


# ------------------------------------------------------------- cleanup ---
def dedupe_profiles(db, apply: bool = False) -> list[dict]:
    """Collapse duplicate profiles (same user + resume) left by the derive
    race into one. Dry run unless `apply`.

    Keeper, per group: the profile holding the most user decisions
    (shortlisted/dismissed matches), then hand-edited, then watched, then
    the most matches, then the oldest. Nothing the user decided is lost:
      * a loser's non-`new` match moves onto the keeper — copied onto the
        keeper's row for the same posting if that row is still `new`,
        re-parented if the keeper has no row for it;
      * exclude_companies / exclude_keywords are unioned;
      * the keeper is watched if any duplicate was.
    Then the losers' remaining (untouched, re-derivable) matches go, and
    the losers themselves.
    """
    from collections import defaultdict

    from sqlalchemy import delete, select

    from app.models import JobMatch

    groups: dict[tuple, list[JobSearchProfile]] = defaultdict(list)
    for p in db.scalars(
        select(JobSearchProfile)
        .where(JobSearchProfile.resume_id.is_not(None))
        .order_by(JobSearchProfile.created_at.asc(), JobSearchProfile.id.asc())
    ):
        groups[(p.user_id, p.resume_id)].append(p)

    report: list[dict] = []
    for (user_id, resume_id), profiles in groups.items():
        if len(profiles) < 2:
            continue
        matches = {
            p.id: list(db.scalars(select(JobMatch).where(JobMatch.profile_id == p.id)))
            for p in profiles
        }

        def rank(p: JobSearchProfile, _m=matches) -> tuple:
            decided = sum(1 for m in _m[p.id] if m.status != "new")
            return (decided, p.is_user_edited, p.is_active, len(_m[p.id]))

        best = max(rank(p) for p in profiles)
        keeper = next(p for p in profiles if rank(p) == best)  # oldest among ties
        decisions = sum(1 for p in profiles for m in matches[p.id] if m.status != "new")
        losers = [p for p in profiles if p.id != keeper.id]
        moved = 0
        if apply:
            keep_by_posting = {m.posting_id: m for m in matches[keeper.id]}
            for loser in losers:
                for m in matches[loser.id]:
                    if m.status == "new":
                        continue
                    target = keep_by_posting.get(m.posting_id)
                    if target is None:
                        m.profile_id = keeper.id
                        keep_by_posting[m.posting_id] = m
                        moved += 1
                    elif target.status == "new":
                        target.status = m.status
                        target.dismissed_reason = m.dismissed_reason
                        moved += 1
                for field in ("exclude_companies", "exclude_keywords"):
                    merged = list(dict.fromkeys([*getattr(keeper, field), *getattr(loser, field)]))
                    setattr(keeper, field, merged)
                keeper.is_active = keeper.is_active or loser.is_active
            db.flush()
            loser_ids = [p.id for p in losers]
            db.execute(delete(JobMatch).where(JobMatch.profile_id.in_(loser_ids)))
            db.execute(delete(JobSearchProfile).where(JobSearchProfile.id.in_(loser_ids)))
            db.commit()
        report.append(
            {
                "user_id": str(user_id),
                "resume_id": str(resume_id),
                "keeper": str(keeper.id),
                "removed": [str(p.id) for p in losers],
                "decisions": decisions,
                "moved": moved,
            }
        )
    return report
