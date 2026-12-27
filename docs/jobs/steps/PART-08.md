# Part 8 — Browser sessions

**Goal.** Log into a portal from the ResumeAI UI, in a browser you can see,
without the app ever handling your password. Ships no user-facing feature
— it is the foundation Part 9 stands on, and it stands alone because it is
the risky part and deserves undivided review.

**Before starting: re-read the Tier-A fraction measured in Part 4.** If
most matches already resolve to Greenhouse/Lever, Parts 8–9 buy less than
they cost and stopping here is a legitimate outcome. Record the decision.

## Files

```
backend/app/jobs/session_manager.py     # persistent contexts, per user+source
backend/app/jobs/crypto.py              # Fernet wrap of storage_state
backend/app/services/source_service.py  # connect, verify, disconnect
backend/app/jobs/governor.py            # token bucket in Postgres
backend/app/api/sources.py              # status / connect(vnc_url) / verify / delete / consent
docker-compose.yml                      # browser service + noVNC
frontend/src/features/settings/ConnectedSources.tsx
frontend/src/features/settings/ConnectPane.tsx   # noVNC embed
backend/tests/test_rate_governor.py
backend/tests/test_session_encryption.py
```

## The connect flow

Headful persistent context streamed over noVNC; the user types their own
credentials and clears their own 2FA into the real page. Backend observes
only the resulting cookie jar. On success encrypt
`context.storage_state()` with `SESSION_ENCRYPTION_KEY`, store in MinIO,
`status = connected`. On expiry: `expired`, and queued Tier C work
**pauses**, never fails. If noVNC fights for >1 day, switch to the
local-agent fallback (DESIGN-JOBS §10) instead of sinking a week into
Docker display plumbing.

## The governor (Postgres token bucket — §7 table)

Tier C: 30 page views/hour, **10 applications/day hard cap**, 45–180 s
jitter, user's local 09:00–22:00, strictly 1 concurrent session/account.
A budget that resets when a cache restarts is not a budget.

## UX

One card per source: status, session expiry, today's budget, Connect /
Reconnect / Disconnect. Tier C cards carry a permanent, non-dismissable
account-risk line. The §7 consent dialog appears once before the first
connect; acceptance stored with a timestamp.

## Done when

- Connect works; `grep -ri password` across new code + DB finds nothing.
- Disconnect deletes stored state from MinIO, not just the row.
- 11th application in a day → `QuotaExceeded` → 429; budget resets at the
  user's local midnight, not UTC.
- Expired session pauses queued work rather than failing it.
- Playwright container survives restart with the profile volume intact.

## Don't

- No password field anywhere, including a "convenience" forwarder.
- No headless connect flow — the user must see what they type into.
