# Part 2 — Search profile from the resume

**Status: LANDED 2026-10-25.** Backend 1534 passed / 32 skipped (+13 Part-2
tests over Part 1's 1521); ruff clean; frontend `npm run build` + eslint
clean; contract sync green (JobProfileOut mirrored in types.ts).
Editor mounts standalone at `/resumes/:id/job-profile`; Part 3 re-houses it
at the top of the Workspace jobs tab. The 409-regenerate flow is an inline
two-button confirm, matching TailorModal's dialog cadence.


**Goal.** Open a resume, get a filled-in set of job targets you can edit.
First user-visible value; zero network calls to any job board.

## Files

```
backend/samples/Tejas_Resume.docx           # copied from the owner's upload
backend/app/services/job_profile_service.py # derive from structured_data
backend/app/ai/agents.py                    # + derive_search_profile()
backend/app/ai/prompts.py                   # its prompt
backend/app/api/job_profiles.py             # POST derive / GET / PATCH / POST regenerate
backend/app/schemas.py                      # Pydantic in/out
frontend/src/services/jobProfileService.ts
frontend/src/features/jobs/SearchProfileEditor.tsx
frontend/src/app/routes.tsx, nav.ts         # wiring only
backend/tests/test_job_profile_derivation.py
```

## How derivation works

Titles + seniority from a model call; skills, locations, years from
`structured_data` **deterministically** (already parsed — a model re-reading
them can only add error). Rules produce facts, the model produces language:
the same split the analysis pipeline uses. Rule-based fallback so the
screen still fills with no model key set, like `_rule_drafts`.

## UX

A panel at the top of the Workspace jobs tab (the tab itself lands in
Part 3; house the editor so it mounts standalone until then), collapsed
once a search has run. Every field pre-filled; chip inputs for titles,
skills, locations; one **Find jobs** button. `is_user_edited` flips on
first manual change; `regenerate` returns 409 without `?force=true`.

## Done when

- Deriving from `samples/Tejas_Resume.docx` gives plausible titles, ≥5
  skills, the right experience band — asserted on the sample, not a mock.
- With `NVIDIA_API_KEY`/`GROQ_API_KEY` unset, rules alone still return a
  usable profile.
- 409 on regenerate over a user-edited profile without `?force`.

## Don't

- No job search. This part ends at a saved profile.
- Never let the model invent locations or salary. Locations come from the
  resume or the user; salary starts unset.
