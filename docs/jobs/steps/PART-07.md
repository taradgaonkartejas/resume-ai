# Part 7 — The board and outcomes

**Goal.** See what you sent, what stalled, what replied. Small part; the
one that makes the product measurable (reply rate, not application count).

## Files

```
backend/app/services/application_service.py   # list, filter, outcome patch
backend/app/api/applications.py               # + outcome, evidence
frontend/src/features/applications/ApplicationBoard.tsx
frontend/src/features/applications/ApplicationCard.tsx
frontend/src/features/applications/NeedsYouColumn.tsx
backend/tests/test_application_outcomes.py
```

## UX

Kanban by status. **Needs you** sorts leftmost: `awaiting_review`,
`needs_input`, `blocked` — the three states stopped on a human. Those
cards say what's needed in one line ("3 questions unanswered", "Naukri
session expired"), not a status code. Everything right of it is read-only
history plus a one-tap outcome: **Replied / Rejected / Interviewing /
Ghosted**.

Evidence opens from the card via presigned MinIO URL. The
`resumeai-evidence` bucket is **not** anonymous-download — do not copy the
`mc anonymous set download` line used for `resumeai-exports`
(docker-compose:83).

## Done when

- A blocked application explains itself in plain language and offers the
  one action that unblocks it.
- Reply rate computable: submitted + replied per week, visible somewhere.
- No evidence object reachable without a presigned URL (test it).

## Don't

- No email parsing to auto-detect replies. Manual logging first; see
  whether it's even used.
