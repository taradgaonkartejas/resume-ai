"""Adzuna adapter — Tier B, keyed, India locale (PART-04).

Endpoint: GET https://api.adzuna.com/v1/api/jobs/in/search/1
?app_id=…&app_key=…&results_per_page=50&what=<title>&where=<city>

India is a first-class Adzuna locale (decision 12) — routing proven live
2026-10-25 (HTTP 400 without credentials ≠ 404). Keys are free self-serve
(2,500 calls/month, 250/day cap); when either is a placeholder this adapter
disables itself via enabled() instead of failing — the resolve_chain
contract.

apply route: redirect_url bounces through Adzuna to the employer's page —
classed `external` here; resolve_route's one-hop follow decides whether the
landing is an ATS form (ats_form > portal > easy_apply > external).

Fixture caveat: the keyed tier means CI fixtures are built from Adzuna's
documented schema (results[], company.display_name, …), NOT a recorded
capture — the test file says so in its docstring.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import httpx

from app.config import is_placeholder, settings
from app.jobs.normalise import html_to_text

if TYPE_CHECKING:
    from app.jobs.adapters.base import RawPosting
    from app.models import JobSearchProfile

logger = logging.getLogger(__name__)

BASE_URL = "https://api.adzuna.com/v1/api/jobs/in/search"  # /in = India locale
RESULTS_PER_PAGE = 50


class AdzunaAdapter:
    source = "adzuna"
    # Watcher cadence (scheduler.py): free tier is 250 calls/day, so
    # 8/day/profile leaves room for ~30 active profiles.
    poll_every = timedelta(hours=3)

    def __init__(self, timeout: float = 30) -> None:
        self.timeout = timeout

    def enabled(self) -> bool:
        # config.is_placeholder knows "# ..." comment-paste junk too — the
        # 2026-11-09 owner repro: `ADZUNA_APP_ID=  # optional; …` parked the
        # comment INSIDE the value, producing a live 401 against Adzuna
        # instead of the intended crisp "disabled".
        return not is_placeholder(settings.adzuna_app_id) and not is_placeholder(
            settings.adzuna_app_key
        )

    def build_params(self, profile: JobSearchProfile) -> dict:
        """One call per search — Adzuna's 250/day budget makes N-queries-per
        -title waste real. First title + first location carry the profile's
        intent; scoring refines the rest client-side."""
        params = {
            "app_id": settings.adzuna_app_id,
            "app_key": settings.adzuna_app_key,
            "results_per_page": RESULTS_PER_PAGE,
            "what": profile.titles[0] if profile.titles else "software engineer",
        }
        if profile.locations:
            params["where"] = profile.locations[0]
        return params

    def search(self, profile: JobSearchProfile, cursor: dict | None = None) -> list[RawPosting]:
        resp = httpx.get(f"{BASE_URL}/1", params=self.build_params(profile), timeout=self.timeout)
        resp.raise_for_status()
        return self.parse(resp.json())

    def parse(self, payload: dict) -> list[RawPosting]:
        from app.jobs.adapters.base import RawPosting  # local: no cycle

        rows = payload.get("results") or []
        postings: list[RawPosting] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                created_raw = row.get("created") or ""
                posted_at = (
                    datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
                    if created_raw
                    else None
                )
            except (ValueError, TypeError):
                posted_at = None
            company = (row.get("company") or {}).get("display_name") or ""
            location = (row.get("location") or {}).get("display_name") or ""
            desc = row.get("description") or ""  # Adzuna returns plain-ish text
            redirect = row.get("redirect_url") or ""
            sal_min = row.get("salary_min")
            sal_max = row.get("salary_max")
            postings.append(
                RawPosting(
                    source="adzuna",
                    source_job_id=str(row.get("id") or ""),
                    url=redirect,
                    apply_url=redirect,
                    apply_kind="external",  # redirect target unknown until resolve
                    title=str(row.get("title") or "").strip(),
                    company=str(company).strip(),
                    location=str(location).strip(),
                    remote_type="remote" if "remote" in str(location).lower() else "",
                    description_text=html_to_text(desc),
                    description_html=desc if "<" in desc else "",
                    salary_min=int(sal_min) if sal_min else None,
                    salary_max=int(sal_max) if sal_max else None,
                    salary_currency="INR",  # /in locale quotes INR
                    salary_is_predicted=False,  # Adzuna's numbers are structured
                    posted_at=posted_at,
                    tags=[],
                )
            )
        return postings
