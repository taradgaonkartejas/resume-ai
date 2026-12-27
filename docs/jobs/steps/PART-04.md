# Part 4 — Worker, more sources, dedup

**Goal.** The feed fills itself overnight from five adapters (3 Tier-B + 2
Tier-A), with duplicates merged and apply routes resolved. The last part
before anything is submitted anywhere.

**2026-10-25 amendment (user decision): Tier A discovery lands HERE, not
Part 10.** DESIGN-JOBS §3 calls Tier A "the sweet spot … built first", so
this part ships the two keyless board adapters (Greenhouse + Lever) plus
companies-table seeding. Ashby/Workable/SmartRecruiters/Recruitee stay in
Part 10 as copy-pattern breadth.

## Files

```
backend/app/worker.py                      # poll loop, SELECT … FOR UPDATE SKIP LOCKED
backend/app/scheduler.py                   # nightly run per active profile
backend/app/services/queue_service.py      # enqueue, claim, reconcile
backend/app/services/company_seed_service.py   # resume targets + seed list -> companies
backend/app/jobs/adapters/jooble.py        # Tier B
backend/app/jobs/adapters/remotive.py      # Tier B, keyless
backend/app/jobs/adapters/greenhouse.py    # Tier A — boards-api.greenhouse.io, keyless
backend/app/jobs/adapters/lever.py         # Tier A — api.lever.co/v0/postings, keyless
backend/app/jobs/dedup.py                  # three passes, DESIGN-JOBS §4
backend/app/jobs/resolve_route.py          # classify the landing page
backend/app/ai/graphs.py                   # + build_discovery_graph()
docker-compose.yml                         # worker + scheduler services
backend/tests/test_dedup.py
backend/tests/test_queue_reconcile.py
backend/tests/test_resolve_route.py
backend/tests/test_company_seed.py
backend/tests/test_adapters_ats.py         # greenhouse + lever, recorded fixtures ONLY
```

## Tier A discovery (the amendment)

The companies table (Part 1: `Company.ats_vendor` + `ats_token`) is now
populated by `company_seed_service` from, cheapest-truth first:

1. Employers already named on the user's resumes (they are already parsed
   facts — zero model involvement),
2. Employers recurring across Tier-B results,
3. A seeded list of Indian product companies checked into the service file.

> **Endpoint probes, recorded 2026-10-25** (owner direction: India-first —
> decision 12). Read-only, one request each, no keys needed for boards:
> - **Greenhouse board API** `boards-api.greenhouse.io/v1/boards/{token}/jobs`:
>   mongodb → 200, 381 jobs **18 India-named**; gitlab → 200, 239 jobs
>   **27 India/remote-Asia rows**. Token not found: razorpay, postman,
>   amagi, chargebee (they host elsewhere — discovery is the seed service's
>   job, below).
> - **Lever postings API** `api.lever.co/v0/postings/{company}`:
>   zeta (Bengaluru banking-tech) → 200, 27 postings. Not on Lever:
>   chargebee, wingify, plumhq, smallcase (404).
> - **Adzuna India locale** `api.adzuna.com/v1/api/jobs/in/search/1` → routing
>   live (HTTP 400 without app_id/app_key). **Keyed** — 2-min self-serve key,
>   2,500 calls/month, 250/day. Query as
>   `?what=<title>&where=<India city>&results_per_page=50`.
> - **Jooble** POST `https://jooble.org/api/{key}` `{keywords, location:"India"}`
>   → 403 without key (route live). **Keyed** — free via request form, noted
>   as strong India coverage. **Owner onboarding reply received 2026-10-25:
>   default limit is 500 requests; an increase is a reply to their letter
>   away. The period is unstated — treat as a daily allowance and measure
>   before assuming otherwise.**
> - Remotive (Part 3, live-verified) — keyless but global-remote only; geo
>   gate now handled by decision 11's ladder.
>
> **No source takes an experience-years filter** — Adzuna/Jooble queries are
> keyword+location only; GH/Lever boards are plain listings. Years filtering
> is therefore owned by `job_match_service._experience_fit` (decision 11),
> post-fetch — every source inherits it free.
>
> **Second probe sweep (2026-10-25, keyless, one request each) — "other job
> sites for Indian IT jobs":**
> - ✅ **GH/inmobi: 79 jobs, 46 India-named** — Indian adtech unicorn, the
>   sweep's biggest single haul.
> - ✅ **LV/fampay: 17 postings** — Bengaluru fintech, India-native rows.
> - ❌ GH 404: freshworks, phonepe, meesho, swiggy, dream11, zepto,
>   unacademy — not on Greenhouse; vendor discovery is the seed service's job.
> - ❌ LV 404: razorpay, cleartax, jupiter, niyo, sliceit, lenskart,
>   healthifyme. ❌ Ashby 404: cred, groww, upstox, khatabook, coinDCX — token
>   guessing is lossy by design; the seed service detects the vendor from
>   careers-page links instead of slug lotteries.
> - **Remote-JSON APIs judged for India weight:**
>   RemoteOK (99 jobs live, ~5 India mentions — thin), Himalayas (paginated
>   JSON API live, ~1/20 India-ish — thin), Arbeitnow (300 jobs ~7 India —
>   EU-skewed), Jobicy (API live, but `geo=India` is HTTP 400 — the filter
>   effectively doesn't work — unusable for India slicing).
>   Verdict: all four are **optional extras at best**; the keyless India
>   weight lives on Greenhouse/Lever boards (InMobi!, Zeta, FamPay, GitLab,
>   MongoDB) + Remotive's India-eligible remote rows + Adzuna-IN/Jooble once
>   keyed.
> - **No public endpoint (out of scope by architecture, not oversight):**
>   Naukri (Part 9, logged-in), LinkedIn (Tier C), Indeed/Glassdoor,
>   Monster/Foundit, Instahyre/Cutshort/Hirist, Wellfound. No scraping
>   fallback stands (Part 3 card).
>
> **Budget governor added by the letter (2026-10-25):** the Part-4 scheduler
> must treat Jooble as **500 requests/day default** until the user negotiates
> up. You-only scope (decision 1) × a handful of title queries/profile ≈ tens
> of calls — the default is a ceiling we respect, not scrape against. The
> scheduler keeps a per-source daily counter; nearing the cap downgrades
> Jooble to alternate nights rather than hard-failing (per-source degrade
> is already the Part-3 contract).
>
> **Seed-list bias (decision 12):** India product cos (zeta-class) + India
> offices of MNCs (mongodb/gitlab-class) are the zero-key India coverage —
> the probes above are the first verified seed rows.

`greenhouse.py` and `lever.py` implement the same `SearchAdapter` protocol
Part 3 establishes — normalised RawPosting, cursor, no key, no login — so
the scheduler treats source count as config, not code. Both adapters are
plain JSON GETs: no scraping, no auth, no rate-risk beyond ordinary
etiquette.

## The queue

Durable state in Postgres (`JobRun`, created in Part 1); Redis only as a
wake-up nudge (DESIGN-JOBS §10). Celery/RQ is the wrong answer here —
`test_llm_cache.py` runs the suite against an unreachable Redis, and a
Redis broker would silently make it load-bearing. If Redis is down
everything works, just with ≤5 s latency. A reconciler on worker startup
re-queues rows stuck in `submitting`/`preparing` past a timeout.

**The async contract lands here.** Part 3's search was synchronous by
design; with a worker, `POST /api/job-profiles/{id}/search` becomes
**202 + run_id** and `GET /api/job-runs/{run_id}` polls it — counts per
source, errors (DESIGN-JOBS §8). The frontend reuses the same polling
shape as `parse_status` on Resume rather than a new pattern; the run log
surface stays in the existing admin router.

Sandbox note: no Docker here — run `python -m app.worker` /
`python -m app.scheduler` as plain workspace processes for verification;
compose entries ship for real deployments.

## resolve_route matters most

Follow each `apply_url` one hop, classify the landing page into an
`apply_kind` — this is what turns a Naukri listing into a Greenhouse form
you can automate. **Log the distribution and write down the Tier-A
fraction: it is the number that decides whether Parts 8–9 are worth
building at all.**

## UX

Almost none: a "last updated Nh ago" line and a manual refresh on the
feed. Run logs stay in the existing admin router.

## Done when

- Same role from Adzuna + Jooble collapses to one row, keeps the better
  route (`ats_form` > `portal` > `easy_apply` > `external`), lists both in
  `seen_on`.
- A seeded company appears in `companies` with vendor + token, and the
  adapter tests pass against recorded Greenhouse/Lever fixtures — never a
  live board call in CI.
- Killing the worker mid-run leaves nothing stuck.
- Suite passes with `REDIS_URL` pointing at a dead port.
- One adapter raising degrades the run; per-source errors in the run record.
- Tier-A fraction measured and recorded in this card's PR notes.

## Don't

- No retries on a 429 — back off for the day.
- No crawling beyond the documented public JSON endpoints — reaching for
  BeautifulSoup here means the session went wrong.
- No Tier C anything; no JobRun schema changes (Part 1 owns columns).
`greenhouse.py` and `lever.py` implement the same `SearchAdapter` protocol
Part 3 establishes — normalised RawPosting, cursor, no key, no login — so
the scheduler treats source count as config, not code. Both adapters are
plain JSON GETs: no scraping, no auth, no rate-risk beyond ordinary
etiquette.

## The queue

Durable state in Postgres (`JobRun`, created in Part 1); Redis only as a
wake-up nudge (DESIGN-JOBS §10). Celery/RQ is the wrong answer here —
`test_llm_cache.py` runs the suite against an unreachable Redis, and a
Redis broker would silently make it load-bearing. If Redis is down
everything works, just with ≤5 s latency. A reconciler on worker startup
re-queues rows stuck in `submitting`/`preparing` past a timeout.

**The async contract lands here.** Part 3's search was synchronous by
design; with a worker, `POST /api/job-profiles/{id}/search` becomes
**202 + run_id** and `GET /api/job-runs/{run_id}` polls it — counts per
source, errors (DESIGN-JOBS §8). The frontend reuses the same polling
shape as `parse_status` on Resume rather than a new pattern; the run log
surface stays in the existing admin router.

Sandbox note: no Docker here — run `python -m app.worker` /
`python -m app.scheduler` as plain workspace processes for verification;
compose entries ship for real deployments.

## resolve_route matters most

Follow each `apply_url` one hop, classify the landing page into an
`apply_kind` — this is what turns a Naukri listing into a Greenhouse form
you can automate. **Log the distribution and write down the Tier-A
fraction: it is the number that decides whether Parts 8–9 are worth
building at all.**

## UX

Almost none: a "last updated Nh ago" line and a manual refresh on the
feed. Run logs stay in the existing admin router.

## Done when

- Same role from Adzuna + Jooble collapses to one row, keeps the better
  route (`ats_form` > `portal` > `easy_apply` > `external`), lists both in
  `seen_on`.
- A seeded company appears in `companies` with vendor + token, and the
  adapter tests pass against recorded Greenhouse/Lever fixtures — never a
  live board call in CI.
- Killing the worker mid-run leaves nothing stuck.
- Suite passes with `REDIS_URL` pointing at a dead port.
- One adapter raising degrades the run; per-source errors in the run record.
- Tier-A fraction measured and recorded in this card's PR notes.

## Don't

- No retries on a 429 — back off for the day.
- No crawling beyond the documented public JSON endpoints — reaching for
  BeautifulSoup here means the session went wrong.
- No Tier C anything; no JobRun schema changes (Part 1 owns columns).

## Status & PR notes

**LANDED 2026-11-08** — gates at close: backend **1583 passed / 40 skipped**,
ruff clean; frontend `tsc --noEmit` clean, `npm run build` 1.19 s, eslint
clean; `check_contract_sync.py` 28 schemas in sync. Suite ran the whole way
with no Redis broker listening (the dead-broker path is the default in the
sandbox), and the queue tests point REDIS_URL at port 6399 expressly.

**What shipped**

- Adapters: Greenhouse + Lever (Tier A keyless; fixtures cut from the real
  2026-10-25 probes, refreshed live counts verified again 2026-11-08),
  Adzuna (India locale `/in`), Jooble (`location: India`) — keyed pair
  self-disables on placeholder keys; Remotive carried over, one call/search.
- `queue_service` (SKIP LOCKED claim on Postgres, optimistic flip on the
  sqlite fallback), `worker.py`, `scheduler.py` (nightly per active profile;
  Jooble daily counter, near-cap = alternate nights, never hard-fail),
  reconciler requeues `running` rows past the 30-minute heartbeat.
- `jobs/dedup.py` — all three §4 passes (canonical URL → content hash →
  semantic 0.93, same company). Amended on measured evidence: pass 3 now
  gates on title-token overlap ≥ 0.5; without it MiniLM cosine merged
  distinct same-company template roles (Zeta Lever rows) — the "reworded
  titles" clause never meant "boilerplate neighbours".
- `jobs/resolve_route.py` — host-pattern classifier + one-hop redirect
  follow for external rows (25-hop budget per run, worker-only; tests
  inject fakes, never the network).
- `company_seed_service.py` — resume employers + recurring Tier-B names +
  the probe-verified India list (InMobi/GitLab/MongoDB GH; Zeta/FamPay LV).
  404'd guesses from the probe sweep are TESTED to stay out of the list.
- API: `POST /api/job-profiles/{id}/search` → **202 + run_id**;
  `GET /api/job-runs/{id}` (user-scoped poll, per-source counts + errors);
  `GET /api/admin/job-runs` log surface. Frontend polls the run row on the
  same cadence the resume tab polls `parse_status`.
- docker-compose gains `worker` + `scheduler` (micromamba Dockerfile;
  environment.yaml stays the single dependency truth).

**Tier-A fraction — measured live 2026-11-08 on the demo profile**
(Pune/India, 5 yoe; one queue-drained worker run, clean tables):

| Meter | Value |
| --- | --- |
| Raw adapter rows | 759 (remotive 13, GH 701 over inmobi/gitlab/mongodb, lever 45 over zeta/fampay) |
| Postings after dedup | 565 (GH 511, lever 41, remotive 13) |
| **ats_form fraction** | **552/565 = 97.7%** |
| portal / easy_apply / external | 0 / 0 / 13 (the remotive-only tail) |
| keyed adapters | adzuna + jooble degraded to named errors on the run row ("disabled: no key configured") — the poll surface, never silence |
| cross-source seen_on merges this batch | 0 (the seeded boards and remotive's list don't overlap today; pass 1+2 paths are unit-proven) |

**Parts 8–9 stakes (why the fraction matters):** with 97.7% of the seeded
India feed already landing on first-party ATS forms, Parts 8/9's playbook
work targets a *large addressable lane*, not a niche. The external tail is
fully Remotive until keys land (owner actions: Adzuna self-serve key pair;
Jooble key already in the letter thread's possession).

**Known honest gaps:** resolve one-hop upgraded 0/13 remotive rows live
(employer pages aren't pattern-known ATS hosts) — portal/Workday-class rows
will appear as more boards join; fill-time budget ticked 25 hops/run, all
13 spent, nothing upgraded, nothing broken.

**Owner-repro fixes (2026-11-09, live on owner's Windows run):**
- `is_placeholder` now rules the keyed adapters — a comment pasted inside a
  blank value (`ADZUNA_APP_ID=   # optional; …`) disables the adapter instead
  of producing a 401 against a live vendor.
- The Tier-A seed list is planted on EVERY search (run_search + worker), not
  only by the scheduler tick — a fresh DB on a machine without the scheduler
  process previously ran with remotive-only adapters silently.
- Board fixture seam added to the drain tests (greenhouse/lever never ring
  live in CI, even with real tokens in the seeded companies table).
