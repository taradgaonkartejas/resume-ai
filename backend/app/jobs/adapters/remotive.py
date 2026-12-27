"""Remotive adapter — keyless, remote-only. PART-03's first source.

Chosen when ADZUNA keys are unset (README decision 3): free, no signup, and
the response carries full descriptions, which is exactly what matching
needs. ToS, read live 2026-10-25 while recording the test fixture:

  * roughly 4 calls/day maximum, data delayed 24h on their side anyway,
  * link back to remotive.com and name them as the source (we do: the feed
    card's source chip links `url`, which is a remotive.com listing).

The daily cap is enforced by the scheduler in Part 4; the interactive
search button is covered by the per-profile rate limit in
job_search_service (≤1 search/minute/profile). This adapter itself is a
pure HTTP GET plus parser so recorded fixtures prove parsing without a
network hop in CI.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import httpx

from app.jobs.normalise import html_to_text, parse_k_salary

if TYPE_CHECKING:
    from app.jobs.adapters.base import RawPosting
    from app.models import JobSearchProfile

logger = logging.getLogger(__name__)

BASE_URL = "https://remotive.com/api/remote-jobs"


class RemotiveAdapter:
    source = "remotive"
    # Watcher cadence (scheduler.py): their ToS asks for ~4 requests/day.
    poll_every = timedelta(hours=6)

    def enabled(self) -> bool:
        # Keyless: always available. `enabled()` exists so Part 4's keyed
        # adapters can disqualify themselves the same way.
        return True

    def build_params(self, profile: JobSearchProfile, limit: int = 100) -> dict:
        """One query per search call — titles drive the feed; skills refine
        client-side in scoring (they'd over-constrain a keyword search).
        ToS-safe: the 4/day cap dwarfs any interactive click cadence."""
        query = profile.titles[0] if profile.titles else "engineer"
        return {"search": query, "limit": limit}

    def search(self, profile: JobSearchProfile, cursor: dict | None = None) -> list[RawPosting]:
        resp = httpx.get(BASE_URL, params=self.build_params(profile), timeout=30)
        resp.raise_for_status()
        return self.parse(resp.json())

    def parse(self, payload: dict) -> list[RawPosting]:
        """Payload → RawPosting rows, tolerating the vendor's missing
        fields (PART-03 test: a malformed row degrades rather than raising)."""
        from app.jobs.adapters.base import RawPosting  # local: no cycle

        rows = payload.get("jobs") or []
        postings: list[RawPosting] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                posted_raw = row.get("publication_date") or ""
                posted_at = (
                    datetime.fromisoformat(posted_raw.replace("Z", "+00:00"))
                    if posted_raw
                    else None
                )
            except (ValueError, TypeError):
                posted_at = None
            s_min, s_max, s_cur = parse_k_salary(row.get("salary") or "")
            html = row.get("description") or ""
            postings.append(
                RawPosting(
                    source="remotive",
                    source_job_id=str(row.get("id") or ""),
                    url=row.get("url") or "",
                    # Remotive's listing page is the apply surface; the real
                    # destination is behind a redirect — resolve_route (Part
                    # 4) will follow it. Honest "external" for now.
                    apply_url=row.get("url") or "",
                    apply_kind="external",
                    title=str(row.get("title") or "").strip(),
                    company=str(row.get("company_name") or "").strip(),
                    location=str(row.get("candidate_required_location") or "").strip(),
                    remote_type="remote",  # remotive.com only lists remote roles
                    description_text=html_to_text(html),
                    description_html=html,
                    salary_min=s_min,
                    salary_max=s_max,
                    salary_currency=s_cur,
                    salary_is_predicted=True,  # salary text is free-form
                    posted_at=posted_at,
                    tags=[str(t) for t in (row.get("tags") or []) if t],
                )
            )
        return postings
