# Part 5 — Playbook engine, dry-run only

**Goal.** Open a Greenhouse or Lever form, locate every field, fill it from
a packet, and produce a screenshot of the completed form — **without ever
pressing submit.** Dry-run/real submission are split so fifty fills can be
watched before anything is irreversible, and Part 6's diff stays readable.

## Files

```
backend/app/jobs/playbooks/base.py         # schema + loader + validation
backend/app/jobs/playbooks/greenhouse.yaml
backend/app/jobs/playbooks/lever.yaml
backend/app/jobs/engine.py                 # generic Playwright filler
backend/app/jobs/packet.py                 # ApplicationPacket
backend/app/jobs/circuit.py                # abort_on detection
docker-compose.yml                         # browser service (design §10 note
                                           # applies — timebox VNC plumbing)
backend/tests/test_playbook_schema.py
backend/tests/test_engine_dryrun.py        # saved HTML fixtures
backend/tests/test_captcha_aborts.py
```

Playbook shape per DESIGN-JOBS §6: `detect`, `fields` (semantic name →
strategy/match), `questions`, `submit`, `abort_on`. Per-site knowledge is
YAML **data**, so adding a site is a file, never a code change.

## Field resolution order — implement in exactly this order

`getByLabel` → `getByRole` → `getByPlaceholder` → raw CSS. Accessible names
outlive class names by years. A playbook needing raw CSS for a **required**
field logs a warning at load time.

## The dry-run contract

`engine.fill(playbook, packet, submit=False)` returns a `FillReport`:
fields resolved, fields unresolved, screening questions found, full-page
screenshot. **`submit=True` does not exist yet — not as a parameter, not
as dead code.** Added in Part 6.

## UX

Developer-facing page under the existing admin router: paste a job URL,
see the fill report and screenshot. Not in user navigation.

## Done when

- Five real Greenhouse + five real Lever URLs fill every required field —
  owner verifies by reading the screenshots.
- Fixture page with a CAPTCHA marker aborts, and the test asserts **zero
  further page interactions**, not just `blocked` status.
- Playbook with an unknown key fails loudly at load.
- Removing `greenhouse.yaml` degrades those postings to
  `apply_kind: unknown` — discovery never crashes.

## Don't

- No submit in any form, no "just to test it" override.
- No LinkedIn/Naukri playbook (needs sessions — Part 8).
- No proxies, UA spoofing, mouse paths.
