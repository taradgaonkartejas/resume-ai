"""Dedup: one posting, many sources — the three passes of DESIGN-JOBS §4.

| Pass | Rule                                    | Catches                            |
| 1    | Same canonical apply_url                | Aggregators pointing at one ATS    |
| 2    | Same content_hash (title+company+loc)   | Same job listed on two boards      |
| 3    | cosine > 0.93 on description embedding  | Reworded titles for the same role  |

Merge rule (§4): keep the row whose apply_kind ranks best
(ats_form > portal > easy_apply > external > unknown) and append the
loser's source to seen_on. The winner also absorbs the loser's better
fields (longer description, real salary) — evidence, not averages.

This module is pure functions over one row-cluster; the DB pulling is the
caller's (the service) concern, so tests need no session for passes 1-2 and
a plain list for pass 3. sqlite-safe: cosine is computed in Python; pgvector
only matters when a real embedding column path exists.
"""

from __future__ import annotations

import hashlib
import math
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Order IS the feature: it pulls applications off Tier C onto Tier A.
ROUTE_RANK = {"ats_form": 3, "portal": 2, "easy_apply": 1, "external": 0, "unknown": -1}
SEMANTIC_THRESHOLD = 0.93
TITLE_OVERLAP_MIN = 0.5  # pass-3 title gate; see title_overlap docstring

# Tracking params get stripped before comparison — utm_* et al are about the
# click, not the job. gh_src is Greenhouse's own click-source marker (the
# job itself is in the path or gh_jid). Fragments likewise never reach an
# ATS route. IDENTITY params (gh_jid, leversource is SOURCE...) are kept.
_TRACKING_RE = re.compile(
    r"^(utm_|fbclid|gclid|_ga|_gl|mc_cid|mc_eid|igshid|gh_src$|gh_src_|source$|ref$|lever-source)"
)
_WS_RE = re.compile(r"\s+")
_NONALNUM_RE = re.compile(r"[^a-z0-9 ]")


def normalize_text(s: str) -> str:
    """Lowercase, alnum+space, whitespace-collapsed — hash ingredients get
    the same treatment as match scoring's normalisation."""
    return _WS_RE.sub(" ", _NONALNUM_RE.sub(" ", (s or "").lower())).strip()


def content_hash(title: str, company: str, location: str) -> str:
    """sha256 of normalised title|company|location — §4 pass-2 key. The
    recipe is here, not in the service, so both hash AND callers test it."""
    return hashlib.sha256(
        f"{normalize_text(title)}|{normalize_text(company)}|{normalize_text(location)}".encode()
    ).hexdigest()


def canonical_apply_url(url: str) -> str:
    """Tracking params + fragment stripped, host lowercased, trailing slash
    normalised — so /jobs/7084391?utm_source=x and /jobs/7084391 compare
    equal. Returns "" for empty URLs (stderr surface, honest)."""
    url = (url or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    qs = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in qs if not _TRACKING_RE.match(k.lower())]
    path = parts.path.rstrip("/") or parts.path
    return urlunsplit(
        (
            parts.scheme.lower() or "https",
            parts.netloc.lower(),
            path,
            urlencode(kept, doseq=True),
            "",
        )
    )


def route_rank(kind: str) -> int:
    return ROUTE_RANK.get((kind or "").lower(), -1)


def better_route(a_kind: str, b_kind: str) -> str:
    """ats_form beats portal beats easy_apply beats external beats unknown."""
    return a_kind if route_rank(a_kind) >= route_rank(b_kind) else b_kind


def title_overlap(a: str, b: str) -> float:
    """Jaccard on normalised title tokens. Pass-3 guard: §4 means *reworded*
    titles for the same role ('Senior Software Engineer, Database' vs
    'Sr SWE — Database'), not any two templated same-company postings —
    a MiniLM 0.93 on Vendor's boilerplate otherwise merges distinct roles."""
    ta = {t for t in normalize_text(a).split() if len(t) > 2}
    tb = {t for t in normalize_text(b).split() if len(t) > 2}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Python cosine — pgvector is a Postgres luxury; sqlite test paths and
    the demo fallback both need pass 3 to work without it."""
    if not a or not b or len(a) != len(b):
        return -1.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return -1.0
    return dot / (na * nb)


def merge_fields(winner: dict, loser: dict) -> dict:
    """Absorb the loser's better evidence into the winner's field set.

    - seen_on: union, loser source appended (§4 provenance).
    - route fields (apply_url/apply_kind/ats_vendor): the better-ranked wins.
    - description: the longer body wins (more evidence for scoring);
      short snippets from aggregators never displace an ATS body.
    - salary: real (not-predicted) numbers win; else keep whatever exists.
    Work on plain dicts so both RawPosting and ORM rows can feed it.
    """
    out = dict(winner)
    seen = list(dict.fromkeys([*(winner.get("seen_on") or []), *(loser.get("seen_on") or [])]))
    out["seen_on"] = seen
    if route_rank(loser.get("apply_kind") or "") > route_rank(winner.get("apply_kind") or ""):
        out["apply_kind"] = loser["apply_kind"]
        if loser.get("apply_url"):
            out["apply_url"] = loser["apply_url"]
        if loser.get("ats_vendor"):
            out["ats_vendor"] = loser["ats_vendor"]
    for field in ("description_text", "description_html"):
        if len(loser.get(field) or "") > len(winner.get(field) or ""):
            out[field] = loser[field]
    for field in ("salary_min", "salary_max", "salary_currency"):
        if out.get(field) in (None, "") and loser.get(field) not in (None, ""):
            out[field] = loser[field]
    if winner.get("salary_is_predicted") and not loser.get("salary_is_predicted"):
        for field in ("salary_min", "salary_max", "salary_currency"):
            if loser.get(field) not in (None, ""):
                out[field] = loser[field]
        out["salary_is_predicted"] = False
    if out.get("posted_at") is None:
        out["posted_at"] = loser.get("posted_at")
    return out


class DedupIndex:
    """In-run index so one search's hundreds of rows merge without N DB
    hits: built once per run from the repo's existing rows + accreting
    in-run rows. Not shared across runs — per-run is PART-04's shape."""

    def __init__(self) -> None:
        self.by_apply_url: dict[str, int] = {}
        self.by_hash: dict[str, int] = {}
        self.rows: list[dict] = []

    def add(self, key: int, row: dict) -> None:
        row = dict(row)
        row["_idx"] = key
        self.rows.append(row)
        canon = canonical_apply_url(row.get("apply_url") or "")
        h = row.get("content_hash") or ""
        cur = self.by_apply_url.get(canon)
        if canon and (
            cur is None
            or route_rank(row.get("apply_kind", ""))
            > route_rank(self.rows[cur].get("apply_kind", ""))
        ):
            self.by_apply_url[canon] = key
        cur_h = self.by_hash.get(h)
        if h and (
            cur_h is None
            or route_rank(row.get("apply_kind", ""))
            > route_rank(self.rows[cur_h].get("apply_kind", ""))
        ):
            self.by_hash[h] = key

    def find_dup(
        self,
        row: dict,
        embeddings: dict[str, list[float]] | None = None,
    ) -> tuple[int | None, str]:
        """Return (winner_idx, pass_label) or (None, ''). Pass order is the
        cheap-first discipline of §4: URL → hash → semantic (same company
        only, and only when both sides have vectors)."""
        canon = canonical_apply_url(row.get("apply_url") or "")
        if canon and canon in self.by_apply_url:
            return self.by_apply_url[canon], "apply_url"
        h = row.get("content_hash") or ""
        if h and h in self.by_hash:
            return self.by_hash[h], "content_hash"
        if embeddings:
            mine = embeddings.get(row.get("_emb_key") or "")
            if mine:
                company = normalize_text(row.get("company") or row.get("company_name_raw") or "")
                for idx, other in enumerate(self.rows):
                    other_company = normalize_text(
                        other.get("company") or other.get("company_name_raw") or ""
                    )
                    if other_company != company:
                        continue  # §4: semantic pass needs same company
                    # Renamed roles merge; same-company template neighbours
                    # ('Analyst II - SecOps' vs 'Backend Engineer' at one co)
                    # must NOT. The overlap gate is fail-closed: blank titles
                    # can't be argued INTO a merge.
                    overlap = title_overlap(row.get("title") or "", other.get("title") or "")
                    if overlap < TITLE_OVERLAP_MIN:
                        continue
                    theirs = embeddings.get(other.get("_emb_key") or "")
                    if theirs and cosine_similarity(mine, theirs) > SEMANTIC_THRESHOLD:
                        return idx, "semantic"
        return None, ""
