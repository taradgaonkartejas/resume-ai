"""Job search orchestration (PART-03, now PART-04): run adapters, dedupe,
score, persist.

The route is 202 + run_id (PART-04): the API only enqueues; the worker
drives this service per run row. The rule matches the rest of the app: the
service owns the transaction; repositories never commit.

Ring-fences:
  * `touched_at` rate limit — one search per profile per minute (PART-03
    done-when), enforced with `QuotaExceeded`, already 429-mapped.
  * An adapter that raises degrades the run; per-source errors land on the
    result, they never kill it (PART-03 / Part-4 done-when preview).
  * The LLM writes `reasoning` for the TOP 20 only and never the score —
    the batched call happens once, after rules, against rule-decided
    ordering.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from app.ai import agents
from app.jobs import dedup as dedup_lib
from app.jobs import resolve_route
from app.models import JobMatch, JobPosting, JobSearchProfile
from app.repositories.job_match_repository import JobMatchRepository
from app.repositories.job_posting_repository import JobPostingRepository
from app.repositories.job_profile_repository import JobSearchProfileRepository
from app.services import job_match_service
from app.services.exceptions import ProfileNotFound, QuotaExceeded

logger = logging.getLogger(__name__)

RATE_LIMIT_SECONDS = 60
LLM_REASONING_TOP_N = 20


def default_adapters(db=None) -> list:
    """Sources for THIS run, built from config + companies table at call time.

    Remotive is keyless and always present. Tier-A boards (Greenhouse/Lever)
    ride the verified tokens in the companies table (db arg); adapters with
    no tokens self-disable. Keyed aggregators (Adzuna/Jooble) introspect
    placeholder keys — unset disables the source rather than failing
    (the llm.resolve_chain contract). Test paths may build this list
    without a db and get just the keyless+keyed subset behavior.
    """
    from app.jobs.adapters.adzuna import AdzunaAdapter
    from app.jobs.adapters.jooble import JoobleAdapter
    from app.jobs.adapters.remotive import RemotiveAdapter
    from app.services.company_seed_service import tier_a_adapters_for_db

    adapters = [RemotiveAdapter()]
    if db is not None:
        adapters.extend(tier_a_adapters_for_db(db))
    adapters.extend([AdzunaAdapter(), JoobleAdapter()])
    return adapters


class SourceResult:
    """Per-source outcome — ok rows, and errors the UI shows without drama."""

    def __init__(self, source: str) -> None:
        self.source = source
        self.count = 0
        self.error = ""


class SearchOutcome:
    def __init__(self, profile_id: uuid.UUID) -> None:
        self.profile_id = profile_id
        self.postings_fetched = 0
        self.matches_created = 0
        self.matches_updated = 0
        self.merged = 0  # dedup merges across sources (the Part-4 star metric)
        self.sources: list[SourceResult] = []
        self.searched_at = datetime.now(UTC)

    def _flush_counts_to(self, run) -> None:
        """Live progress onto the run row so the poller isn't blind mid-run."""
        run.counts_per_source = {s.source: s.count for s in self.sources}
        run.errors = [{"source": s.source, "error": s.error} for s in self.sources if s.error]


class JobSearchService:
    def __init__(
        self,
        profiles: JobSearchProfileRepository,
        postings: JobPostingRepository,
        matches: JobMatchRepository,
        runs=None,  # JobRunRepository; optional so Part-3 tests stay small
    ) -> None:
        self.profiles = profiles
        self.postings = postings
        self.matches = matches
        self.runs = runs

    # ------------------------------------------------------------- search ---
    def get_profile_checked(self, profile_id: uuid.UUID, user_id: uuid.UUID) -> JobSearchProfile:
        """list_matches' ownership check, next to run_search's so the
        404-vs-403 rule stays written in ONE place."""
        profile = self.profiles.get(profile_id)
        if profile is None or profile.user_id != user_id:
            raise ProfileNotFound("Search profile not found")
        return profile

    def run_search(
        self,
        profile_id: uuid.UUID,
        user_id: uuid.UUID,
        adapters: list | None = None,
        heartbeat=None,  # callable; worker passes queue.heartbeat(run)
        run=None,  # the JobRun row this search serves (queue mode)
        skip_rate_limit: bool = False,  # worker path: queue ledger already gates
        resolve_online: bool = False,  # worker-only one-hop; tests stay offline
    ) -> SearchOutcome:
        profile = self.profiles.get(profile_id)
        if profile is None or profile.user_id != user_id:
            raise ProfileNotFound("Search profile not found")
        if not skip_rate_limit:
            self._enforce_rate_limit(profile)
        # The Tier-A seed list plants itself on EVERY search, not only on the
        # scheduler's daily_batch: an owner who never starts the scheduler
        # still gets the big lane (reported 2026-11-09 — a fresh Postgres had
        # zero companies and the first run silently used remotive alone).
        # Idempotent upserts; a seed-store hiccup must never cancel a search.
        try:
            from app.services.company_seed_service import CompanySeedService

            CompanySeedService(self.profiles.db).seed_checked_in_list()
        except Exception:  # noqa: BLE001 — seeding aids, never blocks
            logger.exception("company seed list failed to apply; search continues")
        if adapters is None:
            adapters = default_adapters(self.profiles.db)

        outcome = SearchOutcome(profile.id)
        resolve_budget = 25 if resolve_online else 0  # ONE hop cap per run
        for adapter in adapters:
            result = SourceResult(adapter.source)
            outcome.sources.append(result)
            if not adapter.enabled():
                result.error = "disabled: no key configured"
                continue
            try:
                raw = adapter.search(profile, None)
                result.count = len(raw)
                outcome.postings_fetched += len(raw)
            except Exception as exc:  # noqa: BLE001 — per-source degradation
                logger.warning("adapter %s failed: %s", adapter.source, exc)
                result.error = str(exc)[:300]
                continue
            for posting_data in raw:
                kept, resolve_budget, merged_here = self._upsert_posting(
                    posting_data,
                    resolve_budget=resolve_budget,
                    fetcher=(resolve_route.one_hop_http_get if resolve_online else None),
                )
                outcome.merged += merged_here
                decision = job_match_service.filter_and_score(profile, [kept])
                if not decision:
                    continue  # excluded — dropped before scoring, by design
                d = decision[0]
                self._upsert_match(profile, kept, d, outcome)
                if run is not None and heartbeat is not None:
                    outcome._flush_counts_to(run)
                    heartbeat()

        self._maybe_llm_reasoning(profile, user_id)

        if self.runs is not None and run is None:  # sync-ledger fallback (tests)
            self.runs.record_finished_search(profile.user_id, profile.id)

        self.profiles.db.commit()
        return outcome

    def _enforce_rate_limit(self, profile: JobSearchProfile) -> None:
        """One search per profile per minute (PART-03 done-when) — read from
        the JobRun ledger so profile PATCH traffic never locks the button,
        and searches survive restarts (durable by construction)."""
        if self.runs is None:
            return
        last = self.runs.latest_search_finished_at(profile.id)
        if last is None:
            return
        delta = datetime.now(UTC) - last.replace(tzinfo=UTC)
        if delta < timedelta(seconds=RATE_LIMIT_SECONDS):
            raise QuotaExceeded(
                f"One search per profile per minute — try again in "
                f"{RATE_LIMIT_SECONDS - int(delta.total_seconds())}s. Nightly "
                "coverage is the scheduler's job (Part 4), not a faster button."
            )

    # ------------------------------------------------------------ upserts ---
    def _upsert_posting(
        self, raw, resolve_budget: int = 0, fetcher=None
    ) -> tuple[JobPosting, int, int]:
        """Dedup driver — DESIGN-JOBS §4's three passes, cheapest first.

        Returns (posting, remaining_resolve_budget, merged_count). Pass order:
          0. same source + source_job_id → refresh (not dedup, just revisit)
          1. canonical apply_url           → merge into existing row
          2. content_hash match            → merge into existing row
          3. semantic: same normalized company AND cosine > 0.93 (§4)
        Unfound rows are created, apply-route classified, and — worker mode
        only, budget-capped — one-hop resolved when still `external`.
        """
        existing = (
            self.postings.get_by_source_id(raw.source, raw.source_job_id)
            if raw.source_job_id
            else None
        )
        if existing is not None:
            existing.last_seen_at = datetime.now(UTC)
            existing.is_stale = False
            if raw.source not in (existing.seen_on or []):
                existing.seen_on = [*existing.seen_on, raw.source]
            return existing, resolve_budget, 0

        canon = dedup_lib.canonical_apply_url(raw.apply_url)
        h = dedup_lib.content_hash(raw.title, raw.company, raw.location)

        # Pass 1: exact canonical apply_url (tracking params stripped).
        dup = None
        if canon:
            for row in self.postings.list_by_apply_url(canon):
                if row.source != raw.source:
                    dup = row
                    break
        # Pass 2: content_hash — fails over tracking-param variance too.
        if dup is None:
            for row in self.postings.list_by_content_hash(h):
                if row.source != raw.source:
                    dup = row
                    break
        # Pass 3: semantic — only when the existing row has a vector filled,
        # same company per §4, cosine strictly above the 0.93 bar.
        raw_embedding = None
        if dup is None:
            raw_embedding = self._maybe_embed(raw.description_text)
            if raw_embedding:
                dup = self._semantic_dup(raw, h, canon, raw_embedding)

        if dup is not None:
            self._absorb(dup, raw, h, canon)
            return dup, resolve_budget, 1

        decision = resolve_route.classify_url(canon or raw.apply_url)
        if raw.apply_kind != "external":
            # adapter already tagged a form/portal with vendor knowledge;
            # the classifier only upgrades `external` rows.
            kind, vendor = raw.apply_kind, getattr(raw, "ats_vendor", "")
        else:
            kind, vendor = (decision.apply_kind, decision.ats_vendor)
            if kind == "external" and resolve_budget > 0 and fetcher is not None and canon:
                one_hop = resolve_route.resolve_one_hop(raw.apply_url, fetcher=fetcher)
                resolve_budget -= 1
                kind, vendor = one_hop.apply_kind, one_hop.ats_vendor

        posting = self.postings.create(
            source=raw.source,
            source_job_id=raw.source_job_id,
            url=raw.url,
            apply_url=(decision.apply_url if decision.apply_url else canon) or raw.apply_url[:600],
            apply_kind=kind if kind != "unknown" else "external",
            ats_vendor=vendor,
            title=raw.title[:240],
            company_name_raw=raw.company[:240],
            location=raw.location[:200],
            remote_type=raw.remote_type,
            description_text=(raw.description_text or "")[:40000],
            description_html=(raw.description_html or "")[:60000],
            salary_min=raw.salary_min,
            salary_max=raw.salary_max,
            salary_currency=raw.salary_currency,
            salary_is_predicted=raw.salary_is_predicted,
            posted_at=raw.posted_at,
            content_hash=h,
            seen_on=[raw.source],
            description_embedding=raw_embedding,
        )
        return posting, resolve_budget, 0

    def _maybe_embed(self, text: str) -> list[float] | None:
        """Description embedding for pass-3 dedup, hogging nothing: the
        hashed local fallback costs microseconds and never phones home. A
        blank description earns None rather than a zero vector that would
        hash-match every other blank row."""
        text = (text or "").strip()
        if not text:
            return None
        try:
            from app.ai import embeddings

            return embeddings.embed(text[:4000])
        except Exception:  # noqa: BLE001 — embeddings are dedup aid, not load-bearing
            return None

    def _semantic_dup(
        self, raw, h: str, canon: str, raw_embedding: list[float]
    ) -> JobPosting | None:
        """Pass 3's living room: same-company rows with vectors, cosine. The
        SQL filter on company keeps the Python loop small; on sqlite the
        vectors are JSON lists (EmbeddingType variant) so no extension
        questions reach the test suite."""
        norm_company = dedup_lib.normalize_text(raw.company)
        if not norm_company:
            return None
        from sqlalchemy import select

        candidates = list(
            self.postings.db.scalars(
                select(JobPosting).where(JobPosting.description_embedding.is_not(None))
            )
        )
        for row in candidates:
            if row.source == raw.source and row.source_job_id == raw.source_job_id:
                continue  # same row arriving twice — pass 0's jurisdiction
            row_company = dedup_lib.normalize_text(row.company_name_raw)
            if row_company != norm_company:
                continue
            # Template guard: a 0.93 cosine on the same vendor's boilerplate
            # must not merge two distinct roles (measured live 2026-11-08:
            # Zeta's Lever rows near-collapsed without the title gate).
            if dedup_lib.title_overlap(raw.title, row.title) < dedup_lib.TITLE_OVERLAP_MIN:
                continue
            vec = row.description_embedding
            similarity = dedup_lib.cosine_similarity(vec, raw_embedding)
            if vec and similarity > dedup_lib.SEMANTIC_THRESHOLD:
                return row
        return None

    def _absorb(self, winner: JobPosting, raw, h: str, canon: str) -> None:
        """THE merge: seen_on + better route + longer description; losers
        fold into the winner (§4). The incoming raw row never becomes its
        own posting — the winner row represents both sightings."""
        winner_dict = {
            "seen_on": winner.seen_on or [],
            "apply_kind": winner.apply_kind,
            "apply_url": winner.apply_url,
            "ats_vendor": winner.ats_vendor,
            "description_text": winner.description_text,
            "description_html": winner.description_html,
            "salary_min": winner.salary_min,
            "salary_max": winner.salary_max,
            "salary_currency": winner.salary_currency,
            "salary_is_predicted": winner.salary_is_predicted,
            "posted_at": winner.posted_at,
        }
        loser_dict = {
            "seen_on": [raw.source],
            "apply_kind": raw.apply_kind,
            "apply_url": canon or raw.apply_url,
            "ats_vendor": getattr(raw, "ats_vendor", ""),
            "description_text": raw.description_text,
            "description_html": raw.description_html,
            "salary_min": raw.salary_min,
            "salary_max": raw.salary_max,
            "salary_currency": raw.salary_currency,
            "salary_is_predicted": raw.salary_is_predicted,
            "posted_at": raw.posted_at,
        }
        merged = dedup_lib.merge_fields(winner_dict, loser_dict)
        for field, value in merged.items():
            setattr(winner, field, value)
        if not winner.content_hash:
            winner.content_hash = h
        winner.last_seen_at = datetime.now(UTC)
        winner.is_stale = False
        self.postings.db.flush()
        # One merge per absorbed sighting is how the PR-notes metric counts
        # Tier-A pulls — recorded by the caller via outcome.merged.
        logger.info(
            "dedup merge: '%s' absorbed %s sighting via %s", winner.title, raw.source, h[:8]
        )

    def _upsert_match(self, profile, posting, decision, outcome) -> JobMatch:
        existing = self.matches.get_for_posting(profile.id, posting.id)
        if existing is not None:
            # Re-scoring updates the numbers; a user's status (shortlisted,
            # dismissed...) and dismissed_reason are theirs and never reset
            # by a bot pass.
            existing.score = decision.score
            existing.score_breakdown = decision.score_breakdown
            existing.matched_keywords = decision.matched_keywords
            existing.gap_keywords = decision.gap_keywords
            outcome.matches_updated += 1
            return existing
        self.matches.create(
            user_id=profile.user_id,
            profile_id=profile.id,
            posting_id=posting.id,
            score=decision.score,
            score_breakdown=decision.score_breakdown,
            matched_keywords=decision.matched_keywords,
            gap_keywords=decision.gap_keywords,
            status="new",
        )
        outcome.matches_created += 1

    # --------------------------------------------------------- feed reads ---
    def matches_for(
        self,
        profile_id: uuid.UUID,
        statuses: list[str] | None = None,
        min_score: int = 0,
    ) -> list[JobMatch]:
        rows = self.matches.list_for_profile(profile_id, statuses=statuses)
        return [m for m in rows if m.score >= min_score]

    def new_relevant_matches(
        self,
        user_id: uuid.UUID,
        since: datetime,
        min_score: int,
        limit: int = 20,
    ) -> tuple[int, list[tuple[JobMatch, JobSearchProfile]]]:
        """The watcher's alert feed: matches first created after `since`,
        still untouched (`status == "new"`), at or above `min_score`, on a
        live posting. Returns (total, best-first page of `limit`).

        Two rules on top of the score, both from the 2026-12-27 eyeball on
        the owner's real resumes:
          * at least one MUST-HAVE skill matched — location (20) + neutral
            experience (15) alone reach 35, which alerted a "Freelance
            Copywriter" with zero skill overlap;
          * one alert per posting — two profiles (resume variants) matching
            the same job is one job, shown at its best score.
        Filtering happens in Python because both read JSON fields; the
        `since` window keeps the candidate set small.
        """
        from sqlalchemy import select

        db = self.matches.db
        rows = db.execute(
            select(JobMatch, JobSearchProfile)
            .join(JobSearchProfile, JobMatch.profile_id == JobSearchProfile.id)
            .join(JobPosting, JobMatch.posting_id == JobPosting.id)
            .where(
                JobMatch.user_id == user_id,
                JobMatch.status == "new",
                JobMatch.score >= min_score,
                JobMatch.created_at > since,
                JobPosting.is_stale.is_(False),
            )
            .order_by(JobMatch.score.desc(), JobMatch.created_at.desc())
        ).all()
        seen: set[uuid.UUID] = set()
        relevant: list[tuple[JobMatch, JobSearchProfile]] = []
        for match, profile in rows:
            if match.posting_id in seen:
                continue
            if not (match.score_breakdown or {}).get("must_have", 0) > 0:
                continue
            seen.add(match.posting_id)
            relevant.append((match, profile))
        return len(relevant), relevant[:limit]

    # --------------------------------------------------------- feed writes --
    def patch_match(
        self, match_id: uuid.UUID, user_id: uuid.UUID, body
    ) -> tuple[JobMatch, JobSearchProfile]:
        """shortlist/dismiss/undo.

        Dismiss-with-reason is how the feed teaches the next run — but ONLY
        `wrong_company` folds into exclude_companies automatically: a company
        name is a fact the user just attested to not wanting. Locations and
        levels are NOT auto-excluded: one bad Bengaluru posting must not
        erase the city the user still lives in. The reason is recorded either
        way, so Part 4's nightly scorer can read it.
        """
        from sqlalchemy import select

        match = self.matches.get(match_id)
        if match is None or match.user_id != user_id:
            raise ProfileNotFound("Match not found")
        profile = self.profiles.get(match.profile_id)
        if profile is None:
            raise ProfileNotFound("Search profile not found")
        # A decision is about the JOB, not one resume's view of it: the same
        # posting matched through the user's other resumes gets the same
        # status, or a dismissed job would resurface via another resume in
        # the cross-resume feed and the bell.
        siblings = list(
            self.matches.db.scalars(
                select(JobMatch).where(
                    JobMatch.user_id == user_id,
                    JobMatch.posting_id == match.posting_id,
                    JobMatch.id != match.id,
                )
            )
        )
        reason = ""
        if body.status == "dismissed" and body.dismissed_reason:
            reason = body.dismissed_reason
            if body.dismissed_reason == "wrong_company" and match.posting.company_name_raw:
                name = match.posting.company_name_raw
                touched = [profile, *(self.profiles.get(s.profile_id) for s in siblings)]
                for p in touched:
                    if p is not None and name not in (p.exclude_companies or []):
                        p.exclude_companies = [*p.exclude_companies, name]
                        p.is_user_edited = True
        for m in (match, *siblings):
            # A reason-less dismiss keeps whatever reason was recorded.
            if body.status != "dismissed" or body.dismissed_reason:
                m.dismissed_reason = reason
            m.status = body.status
        self.matches.flush()
        self.matches.db.commit()
        return match, profile

    # ------------------------------------------------- cross-resume feed ---
    def feed_for_user(
        self, user_id: uuid.UUID, statuses: list[str] | None = None, limit: int = 400
    ) -> list[tuple[JobMatch, JobSearchProfile, str]]:
        """Every resume's matches as ONE feed: each posting once, through the
        resume that scores it best, tagged with that resume's title.
        Returns (match, profile, resume_title), best score first."""
        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        from app.models import Resume

        rows = self.matches.db.execute(
            select(JobMatch, JobSearchProfile, Resume.title)
            .join(JobSearchProfile, JobMatch.profile_id == JobSearchProfile.id)
            .outerjoin(Resume, Resume.id == JobSearchProfile.resume_id)
            .where(JobMatch.user_id == user_id)
            .options(selectinload(JobMatch.posting))
            .order_by(JobMatch.score.desc(), JobMatch.created_at.desc())
        ).all()
        seen: set[uuid.UUID] = set()
        out: list[tuple[JobMatch, JobSearchProfile, str]] = []
        for match, profile, title in rows:
            if match.posting_id in seen:
                continue
            seen.add(match.posting_id)
            if statuses and match.status not in statuses:
                continue
            out.append((match, profile, title or ""))
            if len(out) >= limit:
                break
        return out

    # ------------------------------------------------------------ watch ---
    def watch_state(self, user_id: uuid.UUID) -> dict:
        """What the Jobs screen header shows: which resumes are watched, when
        a search last finished, whether one is running now."""
        from sqlalchemy import func, select

        from app.models import JobRun, Resume

        rows = self.matches.db.execute(
            select(JobSearchProfile, Resume.title)
            .outerjoin(Resume, Resume.id == JobSearchProfile.resume_id)
            .where(JobSearchProfile.user_id == user_id, JobSearchProfile.resume_id.is_not(None))
            .order_by(JobSearchProfile.created_at.asc())
        ).all()
        db = self.matches.db
        last = db.scalar(
            select(func.max(JobRun.updated_at)).where(
                JobRun.user_id == user_id, JobRun.kind == "search", JobRun.status == "done"
            )
        )
        running = db.scalar(
            select(func.count())
            .select_from(JobRun)
            .where(
                JobRun.user_id == user_id,
                JobRun.kind == "search",
                JobRun.status.in_(("queued", "running")),
            )
        )
        profiles = [
            {
                "profile_id": str(p.id),
                "resume_id": str(p.resume_id),
                "resume_title": title or "",
                "is_active": bool(p.is_active),
            }
            for p, title in rows
        ]
        return {
            "enabled": bool(profiles) and all(p["is_active"] for p in profiles),
            "profiles": profiles,
            "last_checked_at": last.replace(tzinfo=last.tzinfo or UTC).isoformat()
            if last
            else None,
            "running": bool(running),
        }

    def set_watch(self, user_id: uuid.UUID, enabled: bool) -> None:
        for profile in self.profiles.list_for_user(user_id):
            if profile.resume_id is not None:
                profile.is_active = enabled
        self.profiles.db.commit()

    # ------------------------------------------------------ LLM reasoning ---
    def _maybe_llm_reasoning(self, profile: JobSearchProfile, user_id: uuid.UUID) -> None:
        """One BATCHED call for the top N matches, rules-score order.

        The prompt is shown the numbers; it may only explain them. The
        match row keeps the rule score regardless of what prose comes back.
        """
        from app.ai import llm

        if not llm.is_configured():
            return
        top = [
            m
            for m in self.matches.list_for_profile(profile.id, limit=LLM_REASONING_TOP_N)
            if not m.reasoning
        ][:LLM_REASONING_TOP_N]
        if not top:
            return
        payload = [
            {
                "match_id": str(m.id),
                "score": m.score,
                "title": m.posting.title,
                "company": m.posting.company_name_raw,
                "location": m.posting.location,
                "matched": m.matched_keywords,
                "gaps": m.gap_keywords[:5],
            }
            for m in top
        ]
        outcome = agents.explain_matches(facts={"profile_titles": profile.titles}, top=payload)
        reasons = outcome.value if isinstance(outcome.value, dict) else {}
        for m in top:
            reason = (reasons.get(str(m.id)) or "").strip()
            if reason:
                m.reasoning = reason[:600]
        self.matches.flush()
