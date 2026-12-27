# PART-03 eyeball run — 2026-10-25 (decision gate for Part 4)

**Protocol.** `backend/scripts/part3_eyeball.py`: parses `samples/Tejas_Resume.docx`
fresh, derives the search profile via the real service on throwaway SQLite, makes
**one** live Remotive call (their ToS allows ~4/day; this script is that one call,
never a loop), scores with the production `filter_and_score`, prints the top rows.
Zero DB writes persist, zero reimplementation of scoring.

## What the search engine said about the sample resume

Derived (rule-path, no LLM keys in this environment):

```
titles      : ['Full-Stack Software Engineer', 'Software Engineer', 'Animator']
must_have   : JavaScript / TypeScript, Java, Python, React.js, Next.js,
              Three.js, Tailwind CSS, Shadcn UI, state management, custom hooks
remote_pref : any
```

Remotive returned 10 postings for the first title; all 10 survived exclusions
(profile has none yet). Ranked output:

| score | title | company | location | matched keywords |
|------:|-------|---------|----------|------------------|
| 40 | Senior React Full-stack Developer | Lemon.io | Europe, USA, Canada | Java, Python, React.js, Next.js |
| 39 | Senior back-end Engineer | Lemon.io | Europe, USA, UK | Java, Python, Next.js, Node.js |
| 39 | Tech Lead Full-Stack Rails Engineer | Mitre Media | USA, Canada | Tailwind CSS, state management, microservices architecture, MySQL |
| 32 | Software Engineer, AI Coding Tasks | Askable | Worldwide | Java, Python |
| 22 | Tier III Service Desk Engineer | Unio Digital | Worldwide | – |
| 10 | AI Trainer – Video Annotation | iMerit Technology | Worldwide | – |
| 10 | Freelance Copywriter / Writer / Inside Sales / Office Assistant | various | Worldwide | – (location floor only) |

Top-row breakdown: `must_have 20.0 / 50 · title 8.3 / 25 · nice_to_have 1.2 / 15 · location 10 / 10`.

## Owner market direction (stated 2026-10-25, README decision 12)

India-first: Indian companies / MNCs-in-India / startups, India city names,
remote OK when India-eligible. Part 4's sources (Adzuna `country=in`, Jooble,
Tier-A India seed list) are what give the feed India weight; Part 3's lone
Remotive source can only steer it (decision-11 ladder), not cover it.

## Verdict shape (owner eyeballs this file, not the terminal)

- **Plausibly relevant top-5: 4 of 5.** The leading four are real engineering
  roles whose matched keywords are Tejas's actual stack — the scorer is voting
  with evidence, not vibes. #5 is a generic IT role carried by remote-location
  fit alone.
- **Scores are honest, not inflated.** 40/100 for a genuinely relevant role
  reads low only until you notice the ceiling: must_have is 10 skills wide, no
  posting mentions all ten. That is the intended behaviour — the number means
  "how much of YOUR profile the posting touches", and the breakdown says why.
- **"Animator" as third derived title** is truthful (there is an animation
  project on the resume) and editable in the Part-2 editor when it hurts.
  Derivation surfaced it; the human keeps the pen.
- **copywriter/sales/assistant rows pinned at 10** = remote-fit floor. The
  `<40` band from ScoreRing renders these muted; a future `is_active` nightly
  run would prune them only if the owner edits the profile, which is the point
  of the feed over a cron doing it silently.

## Done-when scoreboard

| Done-when | Status |
|---|---|
| Sample-resume search returns jobs; top-5 plausibly relevant | ✅ this file; **owner tested same-day: verdict "mostly" — findings recorded below; "owner eyeball pending" is retired** |
| Adapter tests on recorded JSON, zero network | ✅ `test_remotive_adapter.py` (5) |
| Placeholder key disables source, `resolve_chain`-style | ⚠ N/A for Remotive (keyless) — mechanism exists (`SearchAdapter.enabled()` + per-source error surface in `JobSearchOut.sources`); **first real demo lands with keyed adapters in Part 4** |
| ≤ 1 search / profile / minute | ✅ 429 test in `test_job_search_feed.py` |

Full gates at ship time: backend 1551 passed / 32 skipped · ruff clean ·
frontend `tsc -b` + vite build clean, eslint clean on touched files ·
contract sync 28/28.


---

## Owner test results (2026-10-25, retro entry after testing)

**Verdict: "Mostly, minor issues."** Two findings, both fixed same-day:

| Finding | Root cause | Fix |
|---|---|---|
| **429 never appeared** | Server-side limiter was correct (proven twice: click1=200 → click2=429). The UI swallowed it: the muted toast sat beside a stale "2 new matches" success toast and the feed kept rendering — the limiter read as "nothing happened" | JobsPane now narrates the pause as a visible banner with a paused-state ghost panel; stale success never sits beside a fresh error |
| **Relevance steering — "I want relevant experience, location, skills"** | Landed weights measured nothing about seniority and gave every remote posting full location credit (eyeball top-4 were all Europe/USA-gated) | Weights rebalanced to must 40 / title 15 / **experience 15** / **location 20** / nice 10; location is now geo-eligibility-first (Worldwide or a profile location → 20; remote gated to regions not yours → 8; preference mismatch → 0) and experience is seniority-ladder distance parsed from the posting's own title/"N+ years" text (README decision 11; every tier is test-pinned) |

Rerun on fixture data (`scripts/part3_eyeball_rerun.py`, zero network): mid-level
profile now ranks Junior Web Dev (28) ahead of Staff (23, exp=0) — and the
geo-gated Senior React row drops to the bottom (20). That is the direction
the owner asked for.

## Gate status: CLOSED (2026-10-25)

Owner approved proceeding to Part 4 next session with decision 12 (India-first)
locked and endpoint probes recorded in the PART-04 card.
