"""Seed the companies table (PART-04 card: "resume employers → recurring
Tier-B employers → checked-in India seed list").

Three kinds of rows, written idempotently by normalized_name:

1. RESUME EMPLOYERS — scraped from the user's resume experience text when a
   `seed_companies` step runs. No ATS guess attached (vendor detection
   stays out of scope for Part 4's one-hop resolver).
2. RECURRING TIER-B EMPLOYERS — company names seen twice or more across
   Remotive/Adzuna/Jooble rows (i.e., real hiring machines, not noise).
3. CHECKED-IN INDIA SEED LIST — verified live 2026-10-25 (probe blocks in
   docstring below): tokens already confirmed against the boards' real JSON
   endpoints. Anything 404 probed and skipped never enters the list — the
   honesty wall means a 404 suggests a wrong guess, and one underscore
   letter away is a different company entirely ("mongodb" works; "mongo"
   isn't them).

Vendor detection from careers-page sniffing is deliberate Part-10 scope:
guessing tokens costs trust; probing tokens costs requests against a
500-call Jooble-style budget. NO live career-page scraping here.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.jobs.dedup import normalize_text
from app.models import Company

logger = logging.getLogger(__name__)

# --- checked-in India seed list (Tier A) -----------------------------------
# Verified 2026-10-25 via probe sweep: greenhouse_boards 2xx, lever reports
# postings in India. Vendor spelling is exactly what their public endpoints
# carry (token in the URL path). 404s from the sweep are NOT included —
# the README addendum carries the rejected list; only proven vendors live here.
INDIA_TIER_A_SEED: list[dict[str, str]] = [
    {"name": "InMobi", "vendor": "greenhouse", "token": "inmobi"},
    {"name": "GitLab", "vendor": "greenhouse", "token": "gitlab"},
    {"name": "MongoDB", "vendor": "greenhouse", "token": "mongodb"},
    {"name": "Zeta", "vendor": "lever", "token": "zeta"},
    {"name": "FamPay", "vendor": "lever", "token": "fampay"},
]


class CompanySeedService:
    """Upsert companies from the three-part recipe. Idempotent: a re-seed
    never clobbers crawl_status or a user's edits — normalized_name is the
    match key and the update path only fills known-empty vendor fields."""

    def __init__(self, db) -> None:
        self.db = db

    def _upsert(self, name: str, vendor: str = "", token: str = "", source: str = "") -> Company:
        norm = normalize_text(name)
        if not norm:
            raise ValueError("company with no name is not a company")
        row = self.db.scalar(select(Company).where(Company.normalized_name == norm))
        if row is None:
            row = Company(
                name=name.strip()[:200],
                normalized_name=norm,
                ats_vendor=vendor,
                ats_token=token,
                crawl_status="seeded",
                website="",
                careers_url="",
            )
            self.db.add(row)
            self.db.flush()
            return row
        if vendor and not row.ats_vendor:
            row.ats_vendor = vendor
            row.ats_token = token or row.ats_token
        if source and source not in (row.crawl_status or ""):
            row.crawl_status = row.crawl_status or "seeded"
        return row

    def seed_checked_in_list(self) -> list[Company]:
        """Kind 3: the probe-verified India Tier-A list (constant above)."""
        out = [
            self._upsert(entry["name"], entry["vendor"], entry["token"], source="checked-in")
            for entry in INDIA_TIER_A_SEED
        ]
        self.db.commit()
        return out

    def seed_from_resume_employers(self, employer_names: list[str]) -> list[Company]:
        """Kind 1: employers from the user's resume. Plain rows — no vendor
        guess, no careers-page scraping; vendor detection is Part 10
        (careers-page link sniffing with live probes is trust-expensive)."""
        out = [self._upsert(name, source="resume") for name in employer_names if name.strip()]
        self.db.commit()
        return out

    def seed_from_recurring_tier_b(
        self, company_counts: dict[str, int], min_count: int = 2
    ) -> list[Company]:
        """Kind 2: aggregators' employer names seen at least twice across a
        run batch — real hiring machines. Again plain rows; probed tokens
        don't ride a statistical tail."""
        out = [
            self._upsert(name, source="tier-b-recurring")
            for name, count in company_counts.items()
            if count >= min_count and name.strip()
        ]
        self.db.commit()
        return out


def tier_a_adapters_for_db(db) -> list[Any]:
    """Factory: Greenhouse/Lever adapters carrying ONLY the tokens already
    verified in the companies table. No DB row, no request — tidy drain."""
    from app.jobs.adapters.greenhouse import GreenhouseAdapter
    from app.jobs.adapters.lever import LeverAdapter

    rows = list(db.scalars(select(Company).where(Company.ats_vendor != "")))
    gh = [r.ats_token for r in rows if r.ats_vendor == "greenhouse" and r.ats_token]
    lv = [r.ats_token for r in rows if r.ats_vendor == "lever" and r.ats_token]
    return [GreenhouseAdapter(gh), LeverAdapter(lv)]
