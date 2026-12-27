# Part 1 — Schema and flags

**Status: LANDED 2026-10-25.** Suite 1521 passed / 32 skipped (was 1512 + 9
new guard/migration tests); `ruff check app tests` clean; migration verified
on SQLite (upgrade → downgrade → upgrade → alembic head row) and Postgres
DDL verified via `alembic upgrade head --sql` (offline; the sandbox has no
Postgres — run `migrate deploy` there at next deploy).


**Goal.** Every table from DESIGN-JOBS.md §4 exists, migrates cleanly on
both Postgres and SQLite, and does nothing yet. No service, no router, no
UI. Deliberately inert: the only chance to get the schema right while
nothing depends on it.

## Files

```
backend/app/models.py                       # 8 new models, DESIGN-JOBS §4
backend/migrations/versions/0001_jobs.py    # CREATE the versions dir first —
                                            # alembic.ini script_location=migrations,
                                            # none exists yet (create_all covers dev)
backend/app/config.py                       # settings block below
backend/.env.example                        # parity (test_env_example_parity.py)
backend/app/repositories/job_*.py           # plain CRUD, one per aggregate
backend/tests/test_no_credential_columns.py # WRITE THIS FIRST
backend/tests/test_jobs_migration.py
```

Models: `JobSearchProfile`, `Company`, `JobPosting`, `JobMatch`,
`Application`, `ApplicationEvent`, `AnswerBankEntry`, `SourceAccount` —
fields exactly per DESIGN-JOBS §4 + §7 — **plus `JobRun` (9th)**. The
design counts "eight new tables" in §4 but its own §10 makes durable state
"applications.status and a `job_runs` table", and §8's
`GET /api/job-runs/{run_id}` polls it. Every durable table lands here, in
the only migration — deferring `JobRun` to Part 4 would need a second
migration and defeat this part's purpose. Unique index
`applications(user_id, posting_id)` — double-applying must be structurally
impossible, not a service-layer convention.

Settings (`config.py` + `.env.example`, following `is_placeholder()` so an
unset key disables a source rather than failing):

```
adzuna_app_id / adzuna_app_key / jooble_api_key / rapidapi_key
session_encryption_key          # Fernet, storage_state at rest
browser_ws_endpoint
job_search_enabled = False      # whole feature, off by default
tier_c_enabled = False          # LinkedIn/Naukri, off even for the owner
max_applications_per_day = 25
```

## Done when

- `alembic upgrade head` then `downgrade -1` clean on Postgres **and**
  SQLite (repo supports both; `JSONType`/`EmbeddingType` variants exist
  for this).
- `test_no_credential_columns.py` passes: no column matches
  `password|passwd|secret|credential` in the metadata.
- `test_env_example_parity.py` still green; `scripts/check_env_declares_imports.py` clean.
- Both flags default False; unique index present.
- Backend suite and ruff green; nothing else changed.

## Don't

- No `ON DELETE CASCADE` job_postings → applications. A stale posting must
  never delete the record that you applied to it (same reasoning as
  DESIGN.md §4.2.1 fork-orphaning).
- No adapter/service/router/frontend code. Writing one here means the
  session drifted into Part 3.
