"""Lever postings adapter — Tier A, keyless (PART-04).

Endpoint: GET https://api.lever.co/v0/postings/{company}?mode=json — public,
no auth. Verified live 2026-10-25 (zeta/fampay responded; fixtures in the
tests are cut from those responses — CI never re-fetches).

Lever gives the apply surface explicitly: `applyUrl` (the hosted app) —
classed ats_form at fetch time. Salary: the row carries `salaryRange`
when the employer fills it; free-floating `salaryDescriptionPlainText` is
parsed by the K-parser when it exists, flagged predicted otherwise.

One search() call = one request per company (like the Greenhouse adapter).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import httpx

from app.jobs.normalise import html_to_text, parse_k_salary

if TYPE_CHECKING:
    from app.jobs.adapters.base import RawPosting
    from app.models import JobSearchProfile

logger = logging.getLogger(__name__)

BASE_URL = "https://api.lever.co/v0/postings"


class LeverAdapter:
    source = "lever"
    # Watcher cadence (scheduler.py): public postings JSON, no key or stated cap: watched closely.
    poll_every = timedelta(minutes=30)

    def __init__(self, companies: list[str] | None = None, timeout: float = 30) -> None:
        self.companies = companies or []
        self.timeout = timeout

    def enabled(self) -> bool:
        return bool(self.companies)

    def search(self, profile: JobSearchProfile, cursor: dict | None = None) -> list[RawPosting]:
        out: list[RawPosting] = []
        for company in self.companies:
            resp = httpx.get(f"{BASE_URL}/{company}", params={"mode": "json"}, timeout=self.timeout)
            resp.raise_for_status()
            out.extend(self.parse(resp.json(), company))
        return out

    def parse(self, payload: list, company: str = "") -> list[RawPosting]:
        from app.jobs.adapters.base import RawPosting  # local: no cycle

        rows = payload if isinstance(payload, list) else []
        postings: list[RawPosting] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            cats = row.get("categories") or {}
            # Lever keeps requirements as [~{"text": heading, "content": HTML}~];
            # fold the list HTML under the body so matching sees it. Plain
            # text prefers descriptionPlain when the vendor provides it.
            lists_html = "".join(
                f"<h4>{(lst or {}).get('text', '')}</h4>{(lst or {}).get('content', '')}"
                for lst in (row.get("lists") or [])
                if isinstance(lst, dict)
            )
            html = (row.get("description") or "") + lists_html
            text = (row.get("descriptionPlain") or "") or html_to_text(html)
            created = row.get("createdAt")
            posted_at = (
                datetime.fromtimestamp(created / 1000, tz=UTC)
                if isinstance(created, (int, float))
                else None
            )
            sal_min = sal_max = None
            sal_cur = ""
            rng = row.get("salaryRange") or {}
            if rng.get("min") or rng.get("max"):
                sal_min, sal_max = rng.get("min"), rng.get("max")
                sal_cur = (rng.get("currency") or "").upper()
                predicted = False
            else:
                sal_min, sal_max, sal_cur = parse_k_salary(
                    row.get("salaryDescriptionPlainText") or ""
                )
                predicted = bool(sal_min or sal_max)
            postings.append(
                RawPosting(
                    source="lever",
                    source_job_id=str(row.get("id") or ""),
                    url=row.get("hostedUrl") or "",
                    apply_url=row.get("applyUrl") or row.get("hostedUrl") or "",
                    apply_kind="ats_form",
                    ats_vendor="lever",
                    title=str(row.get("text") or "").strip(),
                    company=company,
                    location=str(cats.get("location") or "").strip(),
                    remote_type="remote"
                    if "remote" in str(cats.get("location") or "").lower()
                    else "",
                    description_text=text,
                    description_html=html,
                    salary_min=sal_min,
                    salary_max=sal_max,
                    salary_currency=sal_cur,
                    salary_is_predicted=predicted,
                    posted_at=posted_at,
                    tags=[str(cats.get("team") or "")] if cats.get("team") else [],
                )
            )
        return postings
