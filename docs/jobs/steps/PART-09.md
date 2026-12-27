# Part 9 — Naukri, then LinkedIn

**Goal.** The sources originally asked for, arriving last, on top of eight
parts of proven machinery. **Two sessions, not one** — Naukri ships and
runs for a week before LinkedIn starts.

Naukri first is deliberate: better Indian-market coverage, simpler apply
flow, and the account risked first is the less valuable one.

## Files

```
backend/app/jobs/playbooks/naukri.yaml
backend/app/jobs/adapters/naukri.py        # search via the logged-in session
# second session only:
backend/app/jobs/playbooks/linkedin.yaml
backend/app/jobs/adapters/linkedin.py
backend/tests/test_tier_c_requires_consent.py
backend/tests/test_tier_c_disabled_by_default.py
```

**Everything runs through the Part 8 governor and the Part 6 approval
interrupt.** No new submission path, no new rate logic, no exception
"just for Easy Apply". A Tier C adapter needing something Tier A did not
means the shared path is fixed, not branched.

## UX

Nothing new: additional source chips in the feed, additional cards in
Connected Sources. A user who never enables them sees **no difference
anywhere** — that is the test of whether the flag is real.

## Done when

- `tier_c_enabled=False` ⇒ every Tier C route 404s and every Tier C source
  is invisible in the feed. Asserted.
- No Tier C submission without an approval and a recorded consent,
  asserted at the service layer.
- Ten consecutive Naukri applications over a week: no challenge, no
  restriction, no 429. Any of the three ⇒ stop and lower the governor.
- LinkedIn starts only after that week, and only after re-reading
  DESIGN-JOBS §2 and still wanting it.

## Don't

- No evasion. A challenge means stop — the circuit breaker from Part 5 is
  the correct response.
- No raising the governors for throughput. If ten a day is not enough, the
  bottleneck is match quality — Part 3's problem.
- No shipping this part to anyone but yourself (design open question 1).
