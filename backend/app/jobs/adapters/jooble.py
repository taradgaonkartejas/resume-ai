"""Jooble adapter — Tier B, keyed, India-weighted (PART-04).

Endpoint: POST https://jooble.org/api/{key} {"keywords": …, "location": "India"}

Key comes from their free request form — owner's onboarding reply
(2026-10-25) sets the default at **500 requests** (period unstated; the
scheduler treats it as daily and keeps a per-source counter — see
scheduler.py). Routing proven live 2026-10-25 (403 without a key ≠ 404).

Response shape is Jooble's documented one: {totalCount, jobs[...]}; rows
are links to the employer's page so apply_kind starts `external` and
resolve_route (one hop) reclassifies ATS landings.

Fixture caveat: keyed tier — CI fixtures are built from the documented
shape at jooble.org/api/about, NOT a recorded capture (test file says so).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import httpx

from app.config import is_placeholder, settings
from app.jobs.normalise import html_to_text, parse_k_salary

if TYPE_CHECKING:
    from app.jobs.adapters.base import RawPosting
    from app.models import JobSearchProfile

logger = logging.getLogger(__name__)

BASE_URL = "https://jooble.org/api"


class JoobleAdapter:
    source = "jooble"
    # Watcher cadence (scheduler.py): 500/day default budget; the
    # scheduler's JOOBLE_SOFT_CAP still has the last word.
    poll_every = timedelta(hours=3)

    def __init__(self, timeout: float = 30) -> None:
        self.timeout = timeout

    def enabled(self) -> bool:
        return not is_placeholder(settings.jooble_api_key)

    def build_body(self, profile: JobSearchProfile) -> dict:
        """keywords+location is all Jooble takes (no years filter anywhere —
        decision 11 owns that post-fetch). One call per search; the daily
        500-request ceiling makes per-title loops a scheduler question, not
        an adapter one."""
        return {
            "keywords": profile.titles[0] if profile.titles else "engineer",
            "location": "India" if not profile.locations else ", ".join(profile.locations[:2]),
        }

    def search(self, profile: JobSearchProfile, cursor: dict | None = None) -> list[RawPosting]:
        resp = httpx.post(
            f"{BASE_URL}/{settings.jooble_api_key}",
            json=self.build_body(profile),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return self.parse(resp.json())

    def parse(self, payload: dict) -> list[RawPosting]:
        from app.jobs.adapters.base import RawPosting  # local: no cycle

        rows = payload.get("jobs") or []
        postings: list[RawPosting] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                updated_raw = row.get("updated") or ""
                posted_at = (
                    datetime.fromisoformat(updated_raw.replace("Z", "+00:00"))
                    if updated_raw
                    else None
                )
            except (ValueError, TypeError):
                posted_at = None
            s_min, s_max, s_cur = parse_k_salary(row.get("salary") or "")
            snippet = row.get("snippet") or ""
            link = row.get("link") or ""
            # Jooble rarely sends a row id; last link path segment is the
            # stable-enough key for dedup's exact pass.
            fallback_id = link.rstrip("/").rsplit("/", 1)[-1][:40] if link else ""
            postings.append(
                RawPosting(
                    source="jooble",
                    source_job_id=str(row.get("id") or fallback_id),
                    url=link,
                    apply_url=link,
                    apply_kind="external",
                    title=str(row.get("title") or "").strip(),
                    company=str(row.get("company") or "").strip(),
                    location=str(row.get("location") or "").strip(),
                    remote_type="remote"
                    if "remote" in str(row.get("location") or "").lower()
                    else "",
                    description_text=html_to_text(snippet),
                    description_html=snippet if "<" in snippet else "",
                    salary_min=s_min,
                    salary_max=s_max,
                    salary_currency=s_cur or "INR",
                    salary_is_predicted=bool(s_min or s_max),  # free text
                    posted_at=posted_at,
                    tags=[str(row.get("type"))] if row.get("type") else [],
                )
            )
        return postings
