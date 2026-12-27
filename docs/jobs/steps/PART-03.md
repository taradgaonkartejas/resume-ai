# Part 3 — First source and the job feed

**Goal.** Press a button, see real jobs from your real resume, ranked. The
first slice worth showing anyone — and the one that proves match scoring
before the rest is built on it. Still synchronous: one source with a
30-second timeout needs no worker.

**Keyless-first ruling (README decision 3):** if Adzuna keys aren't set
when this starts, implement the adapter protocol plus the **Remotive**
adapter (free, no key) and land Adzuna in Part 4. Same interfaces, same
feed.

## Files

```
backend/app/jobs/__init__.py
backend/app/jobs/adapters/base.py          # SearchAdapter protocol, DESIGN-JOBS §3
backend/app/jobs/adapters/adzuna.py        # (or remotive.py first — ruling above)
backend/app/jobs/normalise.py              # vendor JSON -> JobPosting
backend/app/services/job_search_service.py
backend/app/services/job_match_service.py  # scoring, reusing heuristics
backend/app/api/jobs.py                    # POST search (sync, 30 s) / GET matches / PATCH match
frontend/src/services/jobService.ts
frontend/src/features/jobs/JobFeed.tsx     # ONE component, param'd by profile_id
frontend/src/features/jobs/JobCard.tsx
frontend/src/features/jobs/JobDetailPanel.tsx  # expands in place — not a route
frontend/src/features/jobs/JobsPane.tsx    # the Workspace tab's contents

# existing files — small, surgical edits only:
frontend/src/lib/AppState.tsx              # LeftTab += "jobs"
frontend/src/features/workspace/Workspace.tsx  # third left tab
frontend/src/app/nav.ts                    # ?tab= fallback branch
frontend/src/app/routes.tsx                # /jobs only

backend/tests/test_adzuna_adapter.py       # recorded fixtures, never live
backend/tests/test_match_scoring.py
```

> **Status: LANDED 2026-10-25.** Gates at re-ship: backend 1554 passed /
> 32 skipped, ruff clean · frontend `tsc -b` + vite build clean, eslint clean
> · contract sync 28/28.
>
> **Owner eyeball (same day): "mostly plausible" → two findings landed:**
> (1) 429 rate-limit surface was real but too subtle in the fed-state — the
> JobsPane now narrates it (visible banner + paused-feed spinner). Verified
> end-to-end twice: click1 200, click2 429 with 58s countdown. (2) Relevance
> steering — the shipped 50/25/15/10 weights measured NOTHING about
> seniority, and every remote posting got full location credit, so
> Europe-gated "Senior React" roles outranked eligible ones. Rebalanced to
> must 40 / title 15 / experience 15 / location 20 / nice 10 (README
> decision 11); the §Scoring weight prose below is historical context.
>
> Landed scope additions: GET `/job-profiles/{id}` (Part 2 shipped only the
> resume-keyed read; the feed needs by-id), `breakdown` on the match wire
> shape. Amendments: dismiss mapping (decision 8) and placeholder-key
> done-when deferred to keyed adapters (decision 9) — both in the README
> table. Eyeball evidence: `docs/jobs/patches/p03-eyeball.md` (+ decision-11
> rerun); rerun scripts in `backend/scripts/part3_eyeball*.py` — the live
> one is the day's ONE Remotive call, never in tests.
>
> **Gate (done-when #1) closed 2026-10-25:** owner tested, verdict "mostly
> plausible" — the two findings (429 visibility, relevance steering) shipped
> same-day as decision 11 + JobsPane fixes. Owner approved: **Part 4 starts
> next session.**

## Scoring

Reuse `heuristics.match_keywords` against the profile's skills. Rule engine
sets the 0–100; one batched model call writes `reasoning` for the top 20
only. Never score with a model; no second scoring scale — reuse
`ScoreRing` and the existing <60 / 60–79 / 80+ bands.

## UX

Cards: title, company, location, salary if present, ScoreRing, 2–3 matched
keyword badges, source chip. Filters: min score, location, source. Dismiss
asks a one-click reason and writes to the profile's `exclude_*`. Empty
state links to the profile editor.

## Done when

- A search from the sample resume returns jobs; the top five are plausibly
  relevant — owner eyeballs this personally before Part 4 starts.
- Adapter tests run on recorded JSON with zero network.
- Missing/placeholder key disables the source with a clear message, like
  `llm.resolve_chain()`.
- ≤ 1 search per profile per minute.

## Don't

- No apply button — job detail links out to the original posting.
- No scraping fallback. An empty result is a result.
