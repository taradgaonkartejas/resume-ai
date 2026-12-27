# Build plan

## Nine parts, each one agent session

## Running this with an agent

One part per session, one part per PR. The parts are sized so an agent can finish one with the test suite green and the app still runnable — which is the only acceptance criterion that matters, because a half-finished part is worse than an unstarted one.

**Never let a session span two parts.** The agent will offer to "also just add" the next one. That is how you get a 4,000-line diff touching the schema, the graph and the UI at once, which neither you nor it can review.

### Prompt template

Paste this at the top of each session, filling the two blanks:

```text
Repo: resume-ai. Read DESIGN.md and DESIGN-JOBS.md first, then the
files the part names. Follow the conventions already in the repo --
repositories under app/repositories, services under app/services,
routers under app/api, one frontend service per router.

You are implementing PART <n> ONLY: <title>.

Do not start any later part. Do not refactor code outside the files
this part names. If you believe a later part's work is required to
make this one work, stop and tell me instead of doing it.

When the part is done:
  cd backend && make test   -> must pass
  cd frontend && npm run build && npm run lint -> must pass
  docker compose up -> app loads, existing resume flows still work

Then summarise: files added, files changed, anything you had to
decide that the spec did not cover.
```

The last line matters more than it looks. The spec will be wrong somewhere, and the decisions an agent made silently are the ones that bite in part 6.

### Standing guardrails — repeat these every session

These are the things an agent will do by default that you must not let it:

1. **Never add a column storing a third-party password, token or secret.** Not encrypted, not "temporarily", not named `credential`. Part 8 covers sessions properly. `test_no_credential_columns.py` from Part 1 enforces this, so write that test first and it polices every later session for you.
2. **Never let a model originate a factual answer about the user.** Years of experience, notice period, CTC, visa status, availability. Select from the answer bank or interrupt and ask. If the bank has no match, the correct behaviour is to stop.
3. **Never add CAPTCHA solving, proxy rotation, user-agent spoofing or "human-like" mouse jitter.** An agent reaching for these is a signal the approach is wrong, not that it needs better evasion. Circuit-break instead.
4. **Never make Redis load-bearing.** Durable state is Postgres. `test_llm_cache.py` already runs against an unreachable Redis; keep that true.
5. **Never bypass the approval interrupt**, including with a "dry run" flag that quietly submits, or a batch-approve that covers many jobs with one click.
6. **Never widen scope to "while I was in there".** Existing resume, analysis and tailoring behaviour must be untouched by every part except where a part names the file.

### Reviewing a part

Three questions, in this order. If the answer to the first is no, nothing else matters:

- Does `make test` pass, and do the **existing** resume flows still work end to end?
- Does the diff touch only files this part named?
- Is there anything in the diff that stores, sends or invents user data that this part did not ask for?

## The user flow

&#91;embedded content: user flow · 5 screens, 1 decision point, 1 optional setup\]

The whole product is five screens, and four of them are read-only. That is the bar to hold: **the user makes exactly one real decision per job, and it is the last one.**

The happy path, in the words a user would use:

1. **Open a resume I already have.** From the library, exactly as today. Uploading happens once, when the resume first enters the app — never again, and no part of this feature asks for a file.
2. **Check what I'm looking for.** A panel, not a wizard step, already filled in with titles, skills, locations and experience from that resume. Usually the user edits one field and moves on. It must never open empty.
3. **Look at matched jobs.** A ranked feed, in the Workspace beside Analysis and Tailor for this resume, or at `/jobs` across all of them. Each card answers one question: *why is this here?* — the match ring and two or three matched keywords. Thumbs-down removes it and improves the next run.
4. **Review and send.** The one screen that asks for anything. Opens with the tailored resume, cover letter and answers already filled. The user skims, maybe edits a line, and presses send.
5. **Track replies.** A board. Nothing to do here except log an outcome when one arrives.

### The one-time setup, kept off the critical path

The answer bank (notice period, expected CTC, visa status) is the only thing a user must fill in that is not on their resume. Two rules about it:

- **Never block the first job search on it.** It is needed at step 4, not step 2. Asking for CTC before showing a single job is how people close the tab.
- **Fill it by interruption, then remember.** The first application asks three questions inline in the drawer; the fourth application asks none. A settings screen exists for editing, but nobody should have to visit it first.

Connecting LinkedIn or Naukri is not in this flow at all, because for most users it should never happen — Tier A covers the applications that matter (see §3 of the design). It lives in settings, behind a flag, and the product works completely without it.

## UX rules

Simple is a budget, not a preference. Four numbers to hold the agent to, because every part will try to spend past them:

| Budget | Limit | Why |
| --- | --- | --- |
| New top-level screens | **4** | `/jobs`, `/applications`, and two settings pages. Everything else is a tab or a panel inside a screen that already exists |
| Times a resume is uploaded | **1, ever** | Jobs attach to resumes already in the library. No entry point in this feature asks for a file |
| Decisions per job | **1** | The send confirm. Everything upstream is pre-filled with a sensible default |
| Fields the user must type before seeing a job | **0** | The profile is derived; nothing is required before the first search |
| Clicks from feed to sent | **3** | Card → Tailor & Apply → Send |

### Rules that follow from the budget

**Every screen opens full.** The search profile opens pre-filled from the resume. The apply drawer opens with the resume tailored, the letter written and the answers filled. An empty state the user must populate is a failure in this product — the whole premise is that the resume already said enough.

**Defaults are chosen, not blank.** Remote preference defaults to `any`, salary to unset rather than zero, locations to the resume's own city plus Remote. A dropdown whose default is "Select…" is one the agent should have picked for you.

**One primary action per screen.** Feed → open a job. Job detail → Tailor & Apply. Drawer → Send. Board → nothing. Secondary actions go in an overflow menu, exactly as `MyResumes` already does.

**Never show a number the user can't act on.** The match ring, yes — it reorders their attention. "Scraped 412 postings, deduped to 180" is engineering pride, not information; it belongs in the run log.

**Reuse, don't invent.** `ScoreRing`, `SuggestionCard`, the tabs and badge components all exist and already mean something to a user who has used the resume side. A second visual language for jobs doubles the learning cost for zero gain.

### Where it is allowed to get complicated

Two places, both opt-in and both behind a disclosure:

- **The full tailor diff** inside the apply drawer. Collapsed by default to a one-line summary; expandable into the existing `TailorPane`. Power users want it, nobody should be forced through it.
- **Connected sources.** Inherently fiddly (login, sessions, expiry, budgets). It is in settings, most users never open it, and the product is complete without it.

### The thing that will quietly ruin it

Progressive disclosure applied to the *send* step. There will be a temptation to collapse the screening answers behind "Advanced" so the drawer looks cleaner. Don't. Those answers are statements the user is making to an employer under their own name, and hiding them to reduce visual noise is the one simplification that makes the product dishonest rather than easy.

## Part 1 — Schema and flags

**Goal.** Every table from §4 of the design exists, migrates cleanly on both Postgres and SQLite, and does nothing yet. No service, no router, no UI.

This part is deliberately inert. It is the only chance to get the schema right while nothing depends on it, and a schema mistake found in Part 6 costs a day.

**Files**

```
backend/app/models.py                      # 8 new models, §4
backend/migrations/versions/xxxx_jobs.py   # one migration, reversible
backend/app/config.py                      # the new settings block
backend/.env.example                       # parity, enforced by your own test
backend/app/repositories/job_*.py          # plain CRUD, one per aggregate
backend/tests/test_no_credential_columns.py
backend/tests/test_jobs_migration.py
```

**Done when**

- `alembic upgrade head` then `downgrade -1` is clean on Postgres **and** SQLite. The repo supports both and the `JSONType` / `EmbeddingType` variants exist precisely for this — a migration that only works on one is a broken migration.
- `test_no_credential_columns.py` passes: no column name matches `password|passwd|secret|credential` anywhere in the metadata.
- `test_env_example_parity.py` still passes with the new settings.
- The unique index on `applications(user_id, posting_id)` exists. This is what makes double-applying structurally impossible rather than a service-layer check someone forgets.
- `job_search_enabled` and `tier_c_enabled` both default **False**.

**Don't**

- No `ON DELETE CASCADE` from `job_postings` to `applications`. A posting going stale must never delete the record that you applied to it — same reasoning as the fork-orphaning decision already in `DESIGN.md` §4.2.1.
- No service layer, no routers, no frontend. If the agent writes an adapter here, it has started Part 3.

## Part 2 — Search profile from the resume

**Goal.** Open a resume, get a filled-in set of job targets you can edit. First user-visible value, and no network calls to any job board yet.

**Files**

```
backend/app/services/job_profile_service.py   # derive from structured_data
backend/app/ai/agents.py                      # + derive_search_profile()
backend/app/ai/prompts.py                     # its prompt
backend/app/api/job_profiles.py
backend/app/schemas.py                        # Pydantic in/out
frontend/src/services/jobProfileService.ts
frontend/src/features/jobs/SearchProfileEditor.tsx
frontend/src/app/routes.tsx, nav.ts
backend/tests/test_job_profile_derivation.py
```

**How derivation works.** Titles and seniority come from a model call; skills, locations and years come from `structured_data` **deterministically**, because they are already parsed and a model re-reading them can only introduce error. Same split the analysis pipeline already uses — rules produce facts, the model produces language.

Follow `agents.py` conventions: a rule-based fallback so the screen still fills when no model key is set, like `_rule_drafts` does today.

**UX.** A panel, not a screen and not a wizard step. It lives at the top of the Workspace's new jobs tab, collapsed once a search has run. Every field pre-filled. Chip inputs for titles, skills and locations. A single **Find jobs** button. `is_user_edited` flips on first manual change, and `regenerate` then asks before overwriting.

**Done when**

- Deriving from `samples/Tejas_Resume.docx` produces plausible titles, at least five skills, and the right experience band — assert on the sample, not a mock.
- With `NVIDIA_API_KEY` and `GROQ_API_KEY` unset, derivation still returns a usable profile from rules alone.
- Regenerating over a user-edited profile returns 409 without `?force=true`.

**Don't**

- No job search. This part ends at a saved profile.
- Don't let the model invent locations or a salary expectation. Locations come from the resume or the user; salary starts unset.

## Part 3 — Adzuna and the job feed

**Goal.** Press a button, see real jobs from your real resume, ranked. The first slice that is worth showing anyone — and the one that tells you whether the match scoring is good enough to build the rest on.

Still synchronous. One source with a 30-second timeout does not need a worker, and adding one here would hide whether the scoring works behind infrastructure debugging.

**Files**

```
backend/app/jobs/__init__.py
backend/app/jobs/adapters/base.py        # SearchAdapter protocol, §3
backend/app/jobs/adapters/adzuna.py
backend/app/jobs/normalise.py            # vendor JSON -> JobPosting
backend/app/services/job_search_service.py
backend/app/services/job_match_service.py # scoring, reusing heuristics
backend/app/api/jobs.py
frontend/src/services/jobService.ts
frontend/src/features/jobs/JobFeed.tsx    # ONE component, param'd by profile_id
frontend/src/features/jobs/JobCard.tsx
frontend/src/features/jobs/JobDetailPanel.tsx  # expands in place, not a route
frontend/src/features/jobs/JobsPane.tsx   # the Workspace tab's contents

# existing files this part touches -- small, surgical edits only
frontend/src/lib/AppState.tsx            # LeftTab += "jobs"
frontend/src/features/workspace/Workspace.tsx  # third left tab
frontend/src/app/nav.ts                  # the ?tab= fallback branch
frontend/src/app/routes.tsx              # /jobs only

backend/tests/test_adzuna_adapter.py      # recorded fixtures, no live calls
backend/tests/test_match_scoring.py
```

**Scoring.** Reuse `heuristics.match_keywords` — the same function the tailor graph runs — against the profile's skills. The rule engine sets the 0–100; a batched model call writes `reasoning` for the top 20 only. Do not score with a model. Do not invent a second scoring scale.

**UX.** Feed of cards: title, company, location, salary if present, `ScoreRing`, two or three matched-keyword badges, source chip. Filters for minimum score, location and source. Dismiss asks a one-click reason and writes to the profile's `exclude_*`. Empty state links to the profile editor.

**Done when**

- A search from the sample resume returns jobs, and spot-checking the top five shows they are plausibly relevant. This is a judgement call and you should make it personally before Part 4.
- Adapter tests run against recorded JSON fixtures with no network. Budget is 250 calls a day; a test suite must not spend it.
- A missing or placeholder `ADZUNA_APP_ID` disables the source with a clear message rather than raising — same pattern as `llm.resolve_chain()`.
- Rate-limit headroom is respected: at most one search per profile per minute.

**Don't**

- No apply button yet. Job detail links out to the original posting.
- No scraping fallback when the API returns nothing. An empty result is a result.

## Part 4 — Worker, more sources, dedup

**Goal.** The feed fills itself overnight from three sources, with duplicates merged and apply routes resolved. The last part before anything is submitted anywhere.

**Files**

```
backend/app/worker.py                     # poll loop, FOR UPDATE SKIP LOCKED
backend/app/scheduler.py                  # nightly run per active profile
backend/app/services/queue_service.py     # enqueue, claim, reconcile
backend/app/jobs/adapters/jooble.py
backend/app/jobs/adapters/remotive.py
backend/app/jobs/dedup.py                 # the three passes, §4
backend/app/jobs/resolve_route.py         # classify the landing page
backend/app/ai/graphs.py                  # + build_discovery_graph()
docker-compose.yml                        # worker + scheduler services
backend/tests/test_dedup.py
backend/tests/test_queue_reconcile.py
backend/tests/test_resolve_route.py
```

**The queue.** Durable state in Postgres, Redis only as a wake-up nudge (design §10). The agent will suggest Celery; it is the wrong answer here and `test_llm_cache.py` is the reason — Redis in this repo is explicitly allowed to lose data.

**`resolve_route` matters more than it sounds.** It follows each `apply_url` one hop and classifies the landing page, which is what turns a Naukri listing into a Greenhouse form you can actually automate. Log the resulting distribution: **what fraction of your matches land on Tier A is the single number that decides whether Parts 8 and 9 are worth building at all.**

**UX.** Almost none, deliberately. A "last updated 6 hours ago" line on the feed and a manual refresh. The run log lives in the existing admin router, not in the user's way.

**Done when**

- The same role posted on Adzuna and Jooble collapses to one row, keeps the better apply route, and lists both in `seen_on`.
- Killing the worker mid-run leaves no row stuck: the reconciler re-queues on startup.
- The suite passes with `REDIS_URL` pointing at a dead port.
- One adapter raising does not fail the run; it degrades it, and the error surfaces per-source in the run record.
- You have the Tier A fraction written down.

**Don't**

- No retries against a source that returned 429. Back off for the day.
- No crawling anything. These are three documented APIs; if the agent reaches for BeautifulSoup in this part, it has gone wrong.

## Part 5 — Playbook engine, dry-run only

**Goal.** The engine can open a Greenhouse or Lever form, locate every field, fill it from a packet, and produce a screenshot of a completed form — **without ever pressing submit.**

Splitting dry-run from real submission is the most valuable boundary in this plan. It lets you watch the engine fill fifty forms and build confidence before anything is irreversible, and it means the Part 6 diff is small enough to read properly.

**Files**

```
backend/app/jobs/playbooks/base.py          # schema + loader + validation
backend/app/jobs/playbooks/greenhouse.yaml
backend/app/jobs/playbooks/lever.yaml
backend/app/jobs/engine.py                  # generic Playwright filler
backend/app/jobs/packet.py                  # ApplicationPacket
backend/app/jobs/circuit.py                 # abort_on detection
docker-compose.yml                          # browser service
backend/tests/test_playbook_schema.py
backend/tests/test_engine_dryrun.py         # against saved HTML fixtures
backend/tests/test_captcha_aborts.py
```

**Field resolution order**, and the agent must implement it in this order: `getByLabel` → `getByRole` → `getByPlaceholder` → raw CSS. Accessible names outlive class names by years. A playbook that needs raw CSS for a required field should log a warning at load time.

**The dry-run contract.** `engine.fill(playbook, packet, submit=False)` returns a `FillReport`: every field it resolved, every field it could not, the screening questions it found, and a full-page screenshot. `submit=True` does not exist yet — not as a parameter, not as dead code. Add it in Part 6.

**UX.** A developer-facing page under the existing admin router: paste a job URL, see the fill report and screenshot. Not in the user's navigation.

**Done when**

- Five real Greenhouse URLs and five real Lever URLs fill every required field. Verify by looking at the screenshots yourself.
- A fixture page containing a CAPTCHA marker aborts, and the test asserts **zero further page interactions** — not just that the status is `blocked`.
- A playbook with an unknown key fails loudly at load, not silently at run.
- Removing `greenhouse.yaml` degrades those postings to `apply_kind: unknown` rather than crashing discovery.

**Don't**

- No submit, no `submit=True`, no "just to test it" manual override.
- No LinkedIn or Naukri playbook in this part. Those need sessions, which is Part 8.
- No proxies, no user-agent spoofing, no randomised mouse paths.

## Part 6 — Apply graph and real submission

**Goal.** From the feed, three clicks sends a tailored application to a real Greenhouse or Lever job. This is the product.

It is also the biggest part here, and the one most likely to overrun. **If it does, split at the marked line** — 6a ends with a fully populated Apply Drawer whose Send button still calls the dry run, and 6b flips it to real. That boundary is clean and 6a is independently reviewable.

**Files**

```
backend/app/ai/graphs.py               # + build_apply_graph(), the interrupt
backend/app/ai/agents.py               # + write_cover_letter(), map_answers()
backend/app/services/answer_service.py # the bank, matching, attestation
backend/app/services/application_service.py
backend/app/api/applications.py
backend/app/api/answers.py
frontend/src/services/applicationService.ts
frontend/src/features/apply/ApplyDrawer.tsx
frontend/src/features/apply/{ResumeStep,LetterStep,QuestionsStep,SendStep}.tsx
frontend/src/features/settings/AnswerBank.tsx

# existing files this part touches
frontend/src/features/tailor/TailorModal.tsx   # second tab: pick a matched job
frontend/src/features/resumes/MyResumes.tsx    # conditional primary action,
                                               # and hide application forks
backend/app/services/tailoring_service.py      # accept job_posting_id, force fork

backend/tests/test_apply_graph.py
backend/tests/test_answer_provenance.py
backend/tests/test_apply_interrupt_survives_restart.py
backend/tests/test_apply_always_forks.py
```

**The graph** is the one drawn in §5 of the design. Nodes stay thin and all prompting lives in `agents.py`, matching the tailor graph exactly. The `tailor` node **invokes the existing tailor graph as a subgraph** — it does not reimplement tailoring. Grounded, critic-approved suggestions auto-accept; anything else surfaces in the drawer.

**Answer provenance is the rule to get right.** Every entry in `applications.answers` carries `source`: `bank`, `user`, or nothing. A model may select and reformat a bank value. It may never originate one. No bank match means the graph interrupts with `needs_input` and asks — reusing the `Suggestion` clarifying flow, not a new mechanism.

**—— split here if needed: everything above is 6a ——**

**Real submission.** `engine.fill(..., submit=True)` becomes reachable, only from `POST /applications/{id}/approve`. That route re-checks, at call time, three things that may have changed since the packet was composed: the daily budget, the critic verdict, and that no answer has `source: model`. Re-check, don't trust the composition.

On success: screenshot and submitted PDF to the `resumeai-evidence` bucket, `confirmation_ref` from the page's confirm marker, status `submitted`.

**UX.** The four-step drawer from the design §9. Opens with everything filled. Send is disabled while any question is unanswered, with the reason shown inline — use `ValidationError.reason` to say *which* question rather than offering a generic retry.

**Done when**

- You have personally sent one real application through it and received the employer's confirmation email.
- An application left in `awaiting_review`, then `docker compose restart backend`, resumes correctly — mirror the existing tailor-graph checkpoint test.
- `test_answer_provenance.py`: an application with any `source: model` answer cannot reach `submitted`, asserted at the service layer.
- Applying twice to one posting returns 409 from the unique index, not a second submission.
- With `tier_c_enabled=False` (the default), nothing in this part touches LinkedIn or Naukri.

**Don't**

- No batch approve. One approval, one job, always.
- No auto-approve flag, however tempting, however well-hidden.
- Don't let the cover letter assert anything not in the resume or the bank. The critic gates it; make sure it actually runs on the letter and not only on resume bullets.

## Part 7 — The board and outcomes

**Goal.** See what you sent, what stalled, and what replied. Small part, and the one that finally makes the product measurable.

**Files**

```
backend/app/services/application_service.py   # list, filter, outcome patch
backend/app/api/applications.py               # + outcome, evidence
frontend/src/features/applications/ApplicationBoard.tsx
frontend/src/features/applications/ApplicationCard.tsx
frontend/src/features/applications/NeedsYouColumn.tsx
backend/tests/test_application_outcomes.py
```

**UX.** Kanban by status, with **Needs you** sorted leftmost — it holds `awaiting_review`, `needs_input` and `blocked`, the three states where the pipeline has stopped and is waiting on a human. Those cards say what is needed in one line ("3 questions unanswered", "LinkedIn session expired"), not a status code.

Everything right of that column is history and read-only, except a small outcome control: **Replied / Rejected / Interviewing / Ghosted**. One tap.

Evidence (the submitted PDF, the confirmation screenshot) opens from the card via a presigned MinIO URL. That bucket is not anonymous-download, unlike `resumeai-exports` — make sure the agent does not copy that line from `minio-init`.

**Done when**

- A blocked application explains itself in plain language and offers the one action that unblocks it.
- Reply rate is computable: submitted count and replied count per week, visible somewhere.
- No evidence object is reachable without a presigned URL.

**Don't**

- No email parsing to auto-detect replies. Tempting, large, and a different product. Manual outcome logging first; see whether you even use it.

## Part 8 — Browser sessions

**Goal.** Log into a portal from the ResumeAI UI, in a browser you can see, without the app ever handling your password. Ships no user-facing feature — it is the foundation Part 9 stands on, and it is its own part precisely because it is the risky one and should land with nothing else competing for review attention.

**Before starting this part, re-read the Tier A fraction you measured in Part 4.** If most of your matches already resolve to Greenhouse and Lever, Parts 8 and 9 buy you less than they cost. Deciding to stop here is a legitimate outcome.

**Files**

```
backend/app/jobs/session_manager.py     # persistent contexts, per user+source
backend/app/jobs/crypto.py              # Fernet wrap of storage_state
backend/app/services/source_service.py  # connect, verify, disconnect
backend/app/jobs/governor.py            # token bucket in Postgres
backend/app/api/sources.py
docker-compose.yml                      # browser service + noVNC
frontend/src/features/settings/ConnectedSources.tsx
frontend/src/features/settings/ConnectPane.tsx   # the noVNC embed
backend/tests/test_rate_governor.py
backend/tests/test_session_encryption.py
```

**The connect flow.** Launch a headful persistent context, stream it to the UI over noVNC, let the user type their own credentials and clear their own 2FA into the real page. On success, encrypt `context.storage_state()` with `SESSION_ENCRYPTION_KEY` and store it in MinIO. The backend reads cookies, never keystrokes.

**The governor** enforces the §7 table: 30 page views an hour, 10 applications a day, 45–180 second jitter, the user's local 09:00–22:00, and strictly one concurrent session per account. In Postgres, not Redis — a budget that resets when a cache restarts is not a budget.

**UX.** One card per source in settings: status, session expiry, today's budget used, and Connect / Reconnect / Disconnect. Tier C cards carry a permanent, non-dismissable line about account risk. The consent dialog from §7 appears once, before the first connect, and its acceptance is stored with a timestamp.

**Done when**

- You can connect an account and `grep -ri password` across the new code and the database finds nothing.
- Disconnect genuinely deletes the stored state from MinIO, not just the row.
- The 11th application in a day raises `QuotaExceeded` → 429, and the budget resets at the user's local midnight, not UTC.
- A deliberately expired session sets `expired` and **pauses** queued work rather than failing it.
- The Playwright container survives a restart with the profile volume intact.

**Don't**

- No password field anywhere, including a "convenience" one that forwards without storing.
- No headless mode for the connect flow. The user must be able to see what they are typing into.
- If noVNC fights you for more than a day, stop and switch to the local-agent fallback in design §10 rather than sinking a week into Docker display plumbing.

## Part 9 — Naukri, then LinkedIn

**Goal.** The sources you originally asked for, arriving last, on top of eight parts of proven machinery. Two sessions, not one — Naukri ships and runs for a week before LinkedIn starts.

Naukri first is deliberate: better coverage for the Indian market, a simpler apply flow, and if it goes wrong the account you risk is the less valuable of the two.

**Files**

```
backend/app/jobs/playbooks/naukri.yaml
backend/app/jobs/adapters/naukri.py        # search via the logged-in session
backend/app/jobs/playbooks/linkedin.yaml   # second session only
backend/app/jobs/adapters/linkedin.py      # second session only
backend/tests/test_tier_c_requires_consent.py
backend/tests/test_tier_c_disabled_by_default.py
```

**Everything here runs through the Part 8 governor and the Part 6 approval interrupt.** No new submission path, no new rate logic, no exception "just for Easy Apply". If a Tier C adapter needs anything the Tier A path did not, that is a signal to fix the shared path rather than branch it.

**UX.** None that is new. These appear as additional source chips in the feed and additional cards in Connected Sources. A user who never enables them should see no difference anywhere in the product — that is the test of whether the flag is real.

**Done when**

- `tier_c_enabled=False` makes every Tier C route return 404 and every Tier C source invisible in the feed. Assert it.
- No application submits on Tier C without an approval and a recorded consent, asserted at the service layer.
- Ten consecutive Naukri applications over a week produce no challenge, no restriction, and no 429. If any of those three happens, stop and lower the governor rather than tuning around it.
- LinkedIn starts only after that week, and only once you have re-read §2 of the design and still want to.

**Don't**

- No evasion. A challenge means stop, by design — the circuit breaker from Part 5 is the correct response, not a problem to engineer past.
- No raising the governors to get more throughput. If ten a day is not enough, the bottleneck is the quality of the matches, which is Part 3's problem, not this one's.
- No shipping this part to anyone but yourself. See open question 1 in the design tab.
