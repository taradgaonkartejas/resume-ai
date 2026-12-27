# Part 6 — Apply graph and real submission

**Goal.** From the feed: card → Tailor & Apply → Send. Three clicks, one
real application to a real Greenhouse/Lever job. This is the product — and
the likeliest part to overrun. **If it does, split at the marked line:**
6a = fully populated Apply Drawer whose Send still calls the dry run;
6b = flips Send to real.

## Files

```
backend/app/ai/graphs.py               # + build_apply_graph(), the interrupt
backend/app/ai/agents.py               # + write_cover_letter(), map_answers()
backend/app/services/answer_service.py # the bank, matching, attestation
backend/app/services/application_service.py
backend/app/api/applications.py        # 202 apply / GET / approve / answer / cancel
backend/app/api/answers.py             # GET/PUT/DELETE answer bank
frontend/src/services/applicationService.ts
frontend/src/features/apply/ApplyDrawer.tsx
frontend/src/features/apply/{ResumeStep,LetterStep,QuestionsStep,SendStep}.tsx
frontend/src/features/settings/AnswerBank.tsx

# existing files — surgical edits only:
frontend/src/features/tailor/TailorModal.tsx    # second tab: pick a matched job
frontend/src/features/resumes/MyResumes.tsx     # conditional primary action
                                                # + hide application forks
backend/app/services/tailoring_service.py       # accept job_posting_id, force fork

backend/tests/test_apply_graph.py
backend/tests/test_answer_provenance.py
backend/tests/test_apply_interrupt_survives_restart.py
backend/tests/test_apply_always_forks.py
```

## Rules that carry the weight

- **Thin nodes, prompting in `agents.py`** — same convention as the tailor
  graph. The tailor node **invokes the existing tailor graph as a
  subgraph**; it does not reimplement tailoring. Grounded, critic-approved
  suggestions auto-accept; the rest surface in the drawer (review-forced
  where `revisions > 1`, README decision 4).
- **Fork, never in place.** `applications.resume_id` points at an artifact
  never edited after `submitted`; job #2 must not inherit job #1's keyword
  stuffing. Cousin rule (DESIGN-JOBS §9 "the library will swamp", decided
  here as required): a fork that has an Application is **hidden from the
  library by default**, reached through its application card, with a "show
  application copies" toggle on the Tailored tab. The base resume stays
  the thing the user manages.
- **Answer provenance.** Every answer carries `source: bank | user` —
  never `model`. No bank match → `needs_input` interrupt (the existing
  Suggestion clarifying flow), ask, store with `attested=True`, recompose.
  Sensitive (`is_sensitive`, CTC) entries: form-fill engine only, never a
  prompt, masked in UI (README decision 5). Critic gates the cover letter
  too, not just bullets.

**—— split here if needed: everything above is 6a ——**

## Real submission (6b)

`engine.fill(..., submit=True)` reachable only from
`POST /applications/{id}/approve`, which **re-checks at call time**: daily
budget, critic verdict, and that no answer has `source: model`. Re-check,
don't trust days-old composition. On success: screenshot + submitted PDF
to the `resumeai-evidence` bucket (**not** anonymous-download — presigned
URLs only), `confirmation_ref` from the page's confirm marker, status
`submitted`.

## UX

The four-step drawer (DESIGN-JOBS §9): everything pre-filled; Send disabled
while any question is unanswered, with the reason inline via
`ValidationError.reason` — never a Submit that looks enabled and then 422s.

## Done when

- Owner has personally sent one real application and received the
  employer's confirmation email.
- Application left in `awaiting_review`, process restarted, resumes
  correctly (mirror the tailor-graph checkpoint test).
- `test_answer_provenance.py`: `source: model` anywhere ⇒ cannot reach
  `submitted`, asserted at the service layer.
- Double-apply → 409 from the unique index.
- With `tier_c_enabled=False` nothing here touches LinkedIn/Naukri.

## Don't

- No batch approve, no auto-approve flag.
- No cover-letter claim absent from resume + bank — the critic must
  actually run on the letter.
