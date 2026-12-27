# Part 10 — Polish (deferred, optional)

**Status: NOT scheduled.** Rebalanced 2026-10-25 after Tier-A discovery
moved into Part 4 (user decision): what remains here is breadth + polish
only — additional Tier-A vendors, self-healing, Tier-D prefill.

## Contents

Rollout 6 vs build-plan mapping (updated for the part-4 amendment):

| Rollout 6 item (DESIGN-JOBS) | Where it landed |
| --- | --- |
| Outcome tracking + reply rate | **Part 7** (pulled earlier) |
| Tier-A discovery (companies crawl) | **Part 4** (pulled in 2026-10-25) |
| Workday/Taleo prefill (Tier D) | **HERE — no part owns it** |
| Self-healing playbook proposals | **HERE — no part owns it** |
| Remaining Tier-A vendors (Ashby, Workable, SmartRecruiters, Recruitee) | **HERE — copy-pattern breadth** |

If/when scheduled, each is its own session, smallest first:

1. **Remaining Tier-A vendors** — `adapters/{ashby,workable,smartrecruiters,recruitee}.py`
   implementing the existing SearchAdapter protocol against the public
   board endpoints listed in DESIGN-JOBS §3. Copy-pattern from the Part-4
   greenhouse/lever adapters; zero new plumbing.
2. **Self-healing proposals** — on a required-field resolution failure,
   dump the accessibility tree (not raw HTML), ask a model for a new
   `match` value, write it to `playbooks/_proposed/{site}.yaml`, mark the
   run `blocked`. **Never auto-applied** — one-click diff in the admin UI,
   every attempt an `AgentRun` row (DESIGN-JOBS §6).
3. **Workday/Taleo prefill (Tier D)** — `playbooks/workday.yaml`,
   prefill-only tier: engine fills what the packet has and leaves the
   account-creation + submit to the user. New `apply_kind` value
   (`ats_prefill`), no new submission path.
4. ~~Apply to all shortlisted~~ — **resisted by design** (DESIGN-JOBS §9
   "one thing to resist"). If it is ever built: Tier A only, daily budget
   cap, one approval card per job — never a batch approval.
