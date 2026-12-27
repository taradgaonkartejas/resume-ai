"""Apply-route resolution (PART-04): every posting ends with an `apply_kind`.

Pure classifier first (risk-free, httpx-free): a URL's host+path pattern
alone tells Tier-A forms from portals from external pages — boards.
greenhouse.io jobs pages host the form themselves, lever `/apply` likewise.
Known ATS hosts classify without a network hop; that's most of the feed,
since each adapter now marks its own rows `ats_form` at parse time.

The one-hop follow exists for `<source>_external` rows (Remotive/Adzuna/
Jooble): follow the redirect chain ONE hop and classify the landing
host. Live calls happen in the worker only — tests inject a fake resolver,
and the service default is `resolve_online=False` so CI never touches the
network.

apply_kind precedence (§4): ats_form > portal > easy_apply > external —
the lane that pulls applications off Tier C onto Tier A automatically.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)


@dataclass
class RouteDecision:
    apply_url: str
    apply_kind: str  # ats_form | portal | easy_apply | external | unknown
    ats_vendor: str  # greenhouse | lever | ashby | … | ""
    trusted: bool  # True ⇔ classified from a known ATS host pattern


# Host patterns, checked in order — first match wins. ats_form ONLY where
# the board hosts the application form itself (§5's instant class);
# vendor-agnostic host pages are `portal`; a bare link-out is `external`;
# gateway sites with their own QA step land `easy_apply`.
_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"[./]boards\.greenhouse\.io", re.I), "ats_form", "greenhouse"),
    (re.compile(r"jobs\.ashbyhq\.com", re.I), "ats_form", "ashby"),
    (re.compile(r"jobs\.lever\.co[^/]*(?:/|/apply|/$|$)", re.I), "ats_form", "lever"),
    (re.compile(r"[./]myworkdayjobs\.com", re.I), "portal", "workday"),
    (re.compile(r"[./]workable\.com", re.I), "portal", "workable"),
    (re.compile(r"[./]smartrecruiters\.com", re.I), "portal", "smartrecruiters"),
    (re.compile(r"[./]recruitee\.com", re.I), "portal", "recruitee"),
    (re.compile(r"(linkedin|indeed)\.com", re.I), "easy_apply", ""),
    (
        re.compile(r"(naukri|glassdoor|monster|wellfound|cutshort|instahyre|hirist)\.", re.I),
        "portal",
        "",
    ),
    (re.compile(r"remotive\.com", re.I), "external", ""),
    (re.compile(r"zoho\.(in|com).*recruit", re.I), "ats_form", "zoho"),
]


def classify_url(url: str) -> RouteDecision:
    """Pattern-only classification. Precedence applies globally: Feed sources
    tag their own apply_urls from their schema (ats_form where the board owns
    the form); this classifier is the honest fallback for link-outs, which
    default to external rather than claiming portal confidence they lack."""
    url = (url or "").strip()
    if not url:
        return RouteDecision("", "unknown", "", False)
    host = urlsplit(url).netloc or url
    for pattern, kind, vendor in _PATTERNS:
        if pattern.search(host) or pattern.search(url):
            return RouteDecision(url, kind, vendor, kind in ("ats_form", "portal"))
    return RouteDecision(url, "external", "", False)


def resolve_one_hop(url: str, fetcher=None) -> RouteDecision:
    """Follow ONE redirect hop for external-looking rows: Remotive's listing
    → company's Greenhouse page is the headline merge. One hop only — chains
    from aggregators can be long and ToS-hostile; and any exception degrades
    to the original classification, never the run.

    `fetcher(url) -> final_url` injectable so tests stay offline.
    """
    url = (url or "").strip()
    if not url:
        return RouteDecision("", "unknown", "", False)
    base = classify_url(url)
    if base.trusted or fetcher is None:
        return base
    try:
        final = fetcher(url) or url
    except Exception as exc:  # noqa: BLE001 — URL sick, not the run
        logger.debug("one-hop resolve failed for %s: %s", url, str(exc)[:120])
        return base
    if final and final != url:
        landed = classify_url(final)
        if landed.apply_kind != base.apply_kind or landed.ats_vendor:
            return RouteDecision(final, landed.apply_kind, landed.ats_vendor, landed.trusted)
    return base


def one_hop_http_get(url: str, timeout: float = 12.0) -> str:
    """Worker-only default fetcher: follow redirects once, return the URL we
    landed on. GET (not HEAD): boards that answer HEAD with 200-on-every-
    thing would lie about rewriting; 12s cap so one hung host can't park
    the queue. Never called from tests (they inject fakes)."""
    import httpx  # local import: the classifier must load httpx-free

    with httpx.Client(follow_redirects=True, timeout=timeout, max_redirects=2) as client:
        resp = client.get(url)
        return str(resp.url)
