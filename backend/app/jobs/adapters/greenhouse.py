"""Greenhouse board adapter — Tier A, keyless (PART-04).

Endpoint: GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs
(+ ?content=true for descriptions). Public JSON, no auth — verified live
2026-10-25 (mongodb/gitlab/inmobi responded; fixtures in the tests are cut
from those real responses, never re-fetched in CI).

apply surface: absolute_url IS the board job page with the application
form, so apply_kind is "ats_form" at the source — no resolve hop needed;
resolve_route still confirms classification per posting in the service.

One search() call = one request per company token; the caller fans tokens
out (each company is its own board).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import httpx

from app.jobs.normalise import html_to_text

if TYPE_CHECKING:
    from app.jobs.adapters.base import RawPosting
    from app.models import JobSearchProfile

logger = logging.getLogger(__name__)

BASE_URL = "https://boards-api.greenhouse.io/v1/boards"


class GreenhouseAdapter:
    source = "greenhouse"
    # Watcher cadence (scheduler.py): public board JSON, no key or stated cap: watched closely.
    poll_every = timedelta(minutes=30)

    def __init__(self, tokens: list[str] | None = None, timeout: float = 30) -> None:
        self.tokens = tokens or []
        self.timeout = timeout

    def enabled(self) -> bool:
        # Keyless; disabled only when nobody seeded companies yet.
        return bool(self.tokens)

    def search(self, profile: JobSearchProfile, cursor: dict | None = None) -> list[RawPosting]:
        out: list[RawPosting] = []
        for token in self.tokens:
            resp = httpx.get(
                f"{BASE_URL}/{token}/jobs",
                params={"content": "true"},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            out.extend(self.parse(resp.json(), token))
        return out

    def parse(self, payload: dict, token: str = "") -> list[RawPosting]:
        from app.jobs.adapters.base import RawPosting  # local: no cycle

        rows = payload.get("jobs") or []
        postings: list[RawPosting] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            loc = row.get("location") or {}
            try:
                updated_raw = row.get("updated_at") or ""
                posted_at = (
                    datetime.fromisoformat(updated_raw.replace("Z", "+00:00"))
                    if updated_raw
                    else None
                )
            except (ValueError, TypeError):
                posted_at = None
            html = row.get("content") or ""
            url = row.get("absolute_url") or ""
            postings.append(
                RawPosting(
                    source="greenhouse",
                    source_job_id=str(row.get("id") or ""),
                    url=url,
                    apply_url=url,  # the board page hosts the form itself
                    apply_kind="ats_form",
                    ats_vendor="greenhouse",
                    title=str(row.get("title") or "").strip(),
                    company=token,  # board token == employer, canonicalised later
                    location=str(loc.get("name") or "").strip(),
                    remote_type="remote" if "remote" in str(loc.get("name") or "").lower() else "",
                    description_text=html_to_text(html),
                    description_html=html,
                    salary_min=None,
                    salary_max=None,
                    salary_currency="",
                    salary_is_predicted=False,
                    posted_at=posted_at,
                    tags=[],
                )
            )
        return postings
