# Jobs Discovery & Apply — step plan index

Master documents (landed verbatim, 2026-10-25):

- `DESIGN-JOBS.md` (repo root) — the design & workflow spec. `DESIGN.md`'s
  non-goals table points here.
- `docs/jobs/BUILD-PLAN.md` — the nine-part build plan with guardrails.

This folder turns the build plan into one executable card per step
(`steps/PART-0N.md`). Each card is one agent session and one PR, exactly as
the build plan requires: **never let a session span two parts.**

**Verification pass, 2026-10-25** — every card was re-read against both
masters before any implementation. Findings and amendments:

1. **`JobRun` was missing from Part 1.** DESIGN-JOBS §10 makes durable
   state "applications.status and a `job_runs` table" and §8 polls
   `GET /api/job-runs/{run_id}`, but the build plan's schema part only
   named the §4 eight tables. Part 1 now ships **9** models — every
   durable table in the one migration, so Part 4 needs none.
2. **Part 4 now carries the async contract** (`POST search` → 202 + run_id,
   `GET /api/job-runs/{run_id}` polling mirroring `parse_status`). Part 3
   stays synchronous as the masters specify; the transition is explicit
   instead of implied.
3. **Part 6 now states the library-swamp ruling in full** (forks with an
   Application hidden from the library by default, "show application
   copies" toggle) — DESIGN-JOBS §9 says "decide this before Part 6", so
   it is decided there, in writing.
4. **Added PART-10 (deferred, optional).** DESIGN-JOBS rollout item 6
   ("Polish") names four items; the build plan folded two into Parts 7–9
   and dropped Workday/Taleo prefill, self-healing playbook proposals, and
   the company registry crawl. They are parked in Part 10 with an explicit
   "default answer is no" instead of being silently lost.
5. Verified consistent, no change needed: the six "tests worth writing
   early" map 1:1 onto Parts 1/4/5/6/8; the four-route UX budget maps onto
   Parts 3/6/7/8; all nine config keys from DESIGN-JOBS §10 are in Part 1;
   dedup three-pass (incl. pgvector cosine 0.93), governor table numbers,
   consent flow, answer provenance and the four-number UX budget all match
   the masters.

## The flow, once built

1. Open a resume (already in the library — uploading happens once, ever).
2. Jobs tab (third Workspace tab): search profile opens **pre-filled** from
   the resume; usually one edit, then **Find jobs**.
3. Ranked feed per resume (and roll-up at `/jobs`): match ring, matched
   keywords, source chips; dismiss improves the next run.
4. **Tailor & Apply** → Apply Drawer: tailored resume, cover letter and
   answers pre-filled; user skims and presses **Send** — the one decision
   per job, always the last click. (Tier C sources, if ever enabled, never
   submit without this confirm either.)
5. `/applications` board: Needs-you column leftmost; log outcomes, watch
   reply rate.

## Decisions adopted (planning defaults, 2026-10-25)

Recorded here because the kickoff questions were left open — change any of
these before the part they gate starts:

| # | Decision | Chosen default |
| --- | --- | --- |
| 1 | Scope (design §12, open Q1) | You-only product. Tier A/B fully built; `tier_c_enabled` defaults **False**; Tier C is re-decided at Part 8 using the measured Tier-A fraction from Part 4. |
| 2 | Market (open Q2) | India-first for source mix, but global-remote sources (Remotive et al.) ship early because they are keyless. Naukri before LinkedIn in Part 9 either way. |
| 3 | First search source | Part 3 builds the Adzuna adapter per spec. **If `ADZUNA_APP_ID/ADZUNA_APP_KEY` are still unset when Part 3 starts, the first working source is Remotive (keyless) instead**, and Adzuna lands with the Part 4 adapters. The `SearchAdapter` protocol means this swaps freely. |
| 4 | Tailoring review depth (open Q4) | Auto-accept grounded, critic-approved suggestions; require review where `Suggestion.revisions > 1`. Revisited at Part 6. |
| 5 | CTC to LLM (open Q5) | `is_sensitive` answer-bank entries (CTC et al.) are handled by the form-fill engine only and **never enter a prompt**. |
| 6 | Sample resume fixture | Part 2 copies `/home/user/uploads/Tejas_Resume.docx` → `backend/samples/Tejas_Resume.docx` (owner's own resume, uploaded for reference) and asserts derivation on the sample, not a mock. |
| 7 | Tier A discovery timing (ruled 2026-10-25, after the §3 strategy question) | **Part 4** ships `greenhouse.py` + `lever.py` keyless board adapters and `company_seed_service`; Part 10 keeps Ashby/Workable/SmartRecruiters/Recruitee as copy-pattern breadth. Tier B searches first in dev order (Part 3) purely because it needs no companies table yet — discovery ORDER inside Part 4 is source-agnostic. |
| 8 | Dismiss-reason → `exclude_*` mapping (ruled at Part-3 ship, 2026-10-25) | Only `wrong_company` auto-folds into `exclude_companies` — a company name is a fact the user just attested to. `wrong_location`/`wrong_level` record `dismissed_reason` but do NOT auto-exclude: one bad Bengaluru posting must not erase the city the user lives in; keyword-level exclusions that would nuke whole markets (a location string appearing in any description) are exactly the silent-feed-sabotage §7 warns against. Every dismissal reason row persists for Part 4's nightly scorer to read. |
| 9 | Placeholder-key done-when vs Remotive-first (ruled at Part-3 ship, 2026-10-25) | Decision 3 picked the keyless Remotive as the first source, leaving PART-03's "placeholder-key disables the source" done-when with nothing keyed to demo against. The mechanism shipped (`SearchAdapter.enabled()` + per-source `SourceStatusOut.error` in the 200 response, mirroring `llm.resolve_chain()`); its first real demonstration lands with keyed adapters in Part 4. |
| 10 | Durable rate-limit ledger shape (ruled at Part-3 build, 2026-10-25) | The 1-search/minute clock lives in `JobRun` rows (`kind="search"`, terminal `done` written synchronously), NOT on `profile.updated_at` — derive/patch traffic would otherwise lock the search button, and a clock a profile PATCH can poison is not a clock. Redis stays uninvolved (guardrail 4). |
| 11 | Scoring weights rebalanced after owner eyeball (part-3 scope, same day) | Owner eyeball: "I want relevant experience, location, skills." The landed split (must 50/title 25/nice 15/location 10) measured nothing about seniority and treated every remote posting as a perfect location fit — Europe-gated roles outranked eligible ones. **New split: must 40 / title 15 / experience 15 / location 20 / nice 10.** Location is geo-eligibility first (1.0 profile-loc or Worldwide · 0.6 remote+home-country hint · 0.4 remote geo-gated elsewhere · 0 preference-mismatch); experience is seniority-ladder distance (signals parsed from title/"N+ years" body; no signal → cautious 0.6 neutral; two ladder steps apart → 0). Both axes documented in `job_match_service.py`; tests pin every tier. |
| 12 | Owner's market direction locked (stated 2026-10-25): India-first feed, remote welcome | Indian companies, MNCs with India offices, and Indian startups; India-named cities; remote allowed **when India-eligible**. Consequences: (a) Part 4's Adzuna adapter queries `country=in` (its 1 of 16 locales), Jooble POSTs `location=India`; (b) Part 4's Tier-A company seed list = Indian product companies + India offices of MNCs (per decision 7/DESIGN §3); (c) Remotive stays for Worldwide/India-named remote rows only — its Europe/USA-gated rows now correctly sink via decision-11's geo ladder; (d) Naukri (Part 9) remains the coverage crown for India — unchanged; (e) decision-11 experience ladder IS the "filter on my years" instrument — honest seniority steering without inventing posting facts. Demo profile patched: locations=[Pune, India], remote_pref=any. | Endpoint probes recorded same-day in the PART-04 card (mongodb/gitlab/zeta keyless boards live with India rows; Adzuna-IN + Jooble routes live, keyed). **Owner action before Part 4: grab the free Adzuna self-serve key — Jooble replied 2026-10-25 with a 500-request default limit (increase = reply to their letter; period unstated, plan treats it as daily). Without keys the keyed adapters run disabled (decision 3 mechanism). Endpoint sweep 2 recorded in PART-04: keyless India wins = GH/inmobi (46 India rows), LV/zeta (27), LV/fampay (17), GH/gitlab (27 India/remote-Asia), GH/mongodb (18 India); RemoteOK/Himalayas/Arbeitnow/Jobicy probed and judged thin-for-India extras, not core.** |
| 14 | Owner direction, 2026-12-27 (supersedes guardrails 1 and 5 where they conflict, on the schedule below) | **Staged auto-submit:** one-tap Send first; after ~20 verified submissions an opt-in auto-send for fully answered, critic-passed applications under the daily cap (task D1). **Job-site logins via an encrypted password vault** (owner's choice over cookie-only sessions, after being told about OTP and LinkedIn/Naukri ToS risk) — `test_no_credential_columns.py` is revised deliberately in task E1, never deleted. **Hybrid apply engine:** YAML playbooks for known ATSs, an LLM browser agent only for unknown career pages (E4); the agent never originates a fact about the user. |
| 15 | New-job watcher + Jobs screen (shipped 2026-12-27) | Adapters declare `poll_every`; the scheduler polls due sources every 2 min (Greenhouse/Lever 30 min). `/jobs` is the top-level screen: one feed across all base resumes, each posting once via its best resume, one watch switch, decisions apply to the job across resumes, "Tailor for this job" forks a copy. One search profile per resume (`jobs dedupe-profiles`). Alerts need ≥ 1 must-have hit. |
| 13 | Apply-route resolver one-hop budget + pass-3 title gate (measured live 2026-11-08) | One-hop follow is worker-only with a 25-hop/run budget (a hung employer page must not park the queue); §4's semantic pass gates on title-token overlap ≥ 0.5 because MiniLM cosine alone merged distinct same-company template roles (live misfire measured on Zeta Lever rows). The 0.93 threshold is §4-pinned; the title gate is the "reworded, not neighbouring" clause made executable. | Tier-A instant fraction measured on the demo profile at 97.7% (552/565) — Parts 8-9 playbooks target the large lane, not the niche (PART-04 PR notes carry the table). |

## Re-plan, 2026-12-27 (current task order)

| Task | Scope | Status |
| --- | --- | --- |
| A1 | Answer bank: catalog of standard questions, deterministic matching, `/api/answers`, Saved answers dialog on /jobs | done 2026-12-27 |
| A2 | Application prep on the worker: tailored fork, critic-checked cover letter, screening questions read off the real form, answers from the bank, `needs_input` for the rest | next |
| A3 | Apply drawer (Resume / Letter / Questions / Send); Send = dry-run fill + screenshot | |
| A4 | Real submission for Greenhouse/Lever from `POST /applications/{id}/approve` with call-time re-checks; evidence; 409 on double apply | |
| B1 | Applications board (Part 7) in the top nav | |
| C1–C3 | Score recalibration + dedup performance; Adzuna/Jooble keys (owner); Ashby/Workable/SmartRecruiters adapters + India seed list | |
| D1–D2 | Staged auto-submit (decision 14); phone notifications | |
| E1–E5 | Password vault + sessions + consent; Naukri; LinkedIn; LLM agent for unknown career pages; Turing et al. | |

A deliberate deviation from Part 6's card: application state is a durable
DB state machine (`applications.status` + worker runs of kind `apply`)
rather than a LangGraph interrupt — the restart-survival requirement is
met by Postgres, and the tailor graph is still reused as-is for the fork.

## Standing guardrails (repeat in every session)

1. **No credential columns.** No password/token/secret-anything about a
   third-party portal. `test_no_credential_columns.py` (Part 1) written
   FIRST polices every later session.
2. **The model never originates a fact about the user** — it selects from
   the answer bank or interrupts and asks (`needs_input`).
3. **No CAPTCHA solving, proxies, UA spoofing, mouse jitter.** Circuit-break
   (`abort_on` → `blocked`), never evade.
4. **Redis is never load-bearing.** Durable state is Postgres;
   `test_llm_cache.py` keeps running against an unreachable Redis.
5. **No approval-interrupt bypass** — no dry-run flag that submits, no
   batch approve. One approval, one job, always.
6. **No scope creep.** Existing resume/analysis/tailor behaviour untouched
   except where a part card names the file.

## Review checklist for each part (in order)

1. `cd backend && python -m pytest -q` green, ruff clean; **and the
   existing resume flows still work end to end.**
2. `cd frontend && npm run build` (tsc -b is the real gate — solution-style
   root tsconfig makes bare `tsc --noEmit` vacuous) and
   `npx eslint . --max-warnings 0` green.
3. Diff touches only files the part card names; nothing stores, sends or
   invents user data beyond what the card asked for.

## Sandbox notes for this workspace

- Backend suite anchor: 85 test files, 1512 passed / 32 skipped at the time
  this plan landed. Docker is absent here — worker/scheduler processes are
  run directly in this workspace during Parts 4+; the compose files the
  cards ship are for real deployments.
- Frontend root `tsconfig.json` is solution-style (`files: []`): the real
  typecheck gate is `npm run build` (tsc -b), never bare `tsc --noEmit`.
- External job-API calls from the sandbox are fine for manual verification;
  tests must still use recorded fixtures only.

## Steps at a glance

| Card | Ships | Account risk |
| --- | --- | --- |
| PART-01 Schema + flags | 9 tables, migration, config; inert | none |
| PART-02 Search profile | derived editable profile from a resume | LANDED 2026-10-25 |
| PART-03 First source + feed | ranked job feed from a real resume | LANDED 2026-10-25 |
| PART-04 Worker + sources + dedup | feed fills overnight from 5 adapters incl. Tier-A boards; Tier-A fraction measured | LANDED 2026-11-08 |
| PART-05 Playbook engine (dry-run) | fills Greenhouse/Lever forms; never submits | none |
| PART-06 Apply graph + submit | 3 clicks → real Tier-A application | none (public forms) |
| PART-07 Board + outcomes | kanban, reply rate | none |
| PART-08 Browser sessions | noVNC login, encrypted session, governors | the risky part — decision point |
| PART-09 Naukri, then LinkedIn | Tier C sources, consent-gated | your accounts — hence last |
| PART-10 Polish (deferred) | remaining Tier-A vendors / self-heal / Tier D — default: no | n/a until scheduled |

## Session kickoff template

```text
Repo: resumeai. Read DESIGN.md and DESIGN-JOBS.md first, then the files
this part names. Follow existing conventions: repositories under
app/repositories, services under app/services, routers under app/api,
one frontend service per router.

You are implementing docs/jobs/steps/PART-0N.md ONLY. Do not start any
later part. If a later part's work seems required, stop and tell me.

When done: backend pytest + ruff green; frontend npm run build + eslint
green; existing resume flows still work. Summarise files added/changed
and every decision you made that the spec did not cover.
```
