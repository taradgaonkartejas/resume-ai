import { useRef } from "react";
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
} from "@tanstack/react-query";
import {
  analysisService,
  answerService,
  chatService,
  jobService,
  resumeService,
  suggestionService,
  tailorService,
  templateService,
  userService,
  versionService,
  type ChatHistoryOut,
  type ChatMessageOut,
  type JobMatchPatchIn,
  type ResumeOut,
  type StructuredData,
  type TailorIn,
  type TailorSessionOut,
} from "@/services";
import { ApiError } from "@/api/client";
import { useAppDispatch } from "@/lib/AppState";

/**
 * React Query bindings.
 *
 * This layer owns caching and invalidation ONLY. Endpoint paths and payload
 * shapes live in services/ — nothing here builds a URL.
 */

export const keys = {
  users: ["users"] as const,
  templates: ["templates"] as const,
  resumes: ["resumes"] as const,
  resume: (id: string) => ["resume", id] as const,
  parseStatus: (id: string) => ["parse-status", id] as const,
  analysis: (id: string) => ["analysis", id] as const,
  analysisSteps: (id: string) => ["analysis", id, "steps"] as const,
  tailor: (id: string) => ["tailor", id] as const,
  suggestions: (sessionId: string) => ["suggestions", sessionId] as const,
  chat: (id: string) => ["chat", id] as const,
  versions: (id: string) => ["versions", id] as const,
  jobMatches: (profileId: string, status: string, minScore: number) =>
    ["job-matches", profileId, status, minScore] as const,
  jobProfile: (profileId: string) => ["job-profile", profileId] as const,
};

/* ---------- reads ---------- */

export function useUsers() {
  return useQuery({
    queryKey: keys.users,
    queryFn: userService.list,
    staleTime: Infinity,
  });
}

export function useTemplates() {
  return useQuery({
    queryKey: keys.templates,
    queryFn: templateService.list,
    staleTime: Infinity,
  });
}

/** activeUserId is part of the key so switching user refetches instead of
 *  showing the previous user's list from cache. */
export function useResumes(activeUserId: string | null) {
  return useQuery({
    queryKey: [...keys.resumes, activeUserId],
    queryFn: resumeService.list,
    enabled: Boolean(activeUserId),
  });
}

export function useResume(resumeId: string | null) {
  return useQuery({
    queryKey: keys.resume(resumeId ?? ""),
    queryFn: () => resumeService.get(resumeId!),
    enabled: Boolean(resumeId),
  });
}

/**
 * Upload parses inline, so the happy path never polls. This covers the
 * stranded-"pending" case and stops as soon as the status is terminal.
 */
export function useParseStatus(resumeId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: keys.parseStatus(resumeId ?? ""),
    queryFn: () => resumeService.parseStatus(resumeId!),
    enabled: Boolean(resumeId) && enabled,
    refetchInterval: (query) => {
      const status = query.state.data?.parse_status;
      return status === "ready" || status === "failed" ? false : 1200;
    },
  });
}

/* ---------- writes ---------- */

type UploadVars = { file: File; title: string };
type ForkVars = { resumeId: string; title?: string; tailoredFor?: string };
type StartTailorVars = { resumeId: string; jd: TailorIn };
type SuggestionActionVars = {
  id: string;
  action: "accept" | "reject" | "edit";
  editedText?: string;
};

export function useUploadResume(
  options?: UseMutationOptions<ResumeOut, Error, UploadVars>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, title }: UploadVars) => resumeService.upload(file, title),
    ...options,
    // v5.103 signature: (data, variables, onMutateResult, context).
    onSuccess: (resume, vars, onMutateResult, context) => {
      qc.setQueryData(keys.resume(resume.id), resume);
      qc.invalidateQueries({ queryKey: keys.resumes });
      options?.onSuccess?.(resume, vars, onMutateResult, context);
    },
  });
}

export function useApplyTemplate(resumeId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (templateKey: string) =>
      resumeService.applyTemplate(resumeId!, templateKey),
    onSuccess: (resume) => {
      qc.setQueryData(keys.resume(resume.id), resume);
      qc.invalidateQueries({ queryKey: keys.resumes });
    },
  });
}

/**
 * Fork a resume. Returns the CHILD, so callers should navigate to it.
 * The list is invalidated because a new card now exists.
 */
export function useForkResume(
  options?: UseMutationOptions<ResumeOut, Error, ForkVars>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ resumeId, title, tailoredFor }: ForkVars) =>
      resumeService.fork(resumeId, title, tailoredFor),
    ...options,
    onSuccess: (resume, vars, onMutateResult, context) => {
      qc.setQueryData(keys.resume(resume.id), resume);
      qc.invalidateQueries({ queryKey: keys.resumes });
      options?.onSuccess?.(resume, vars, onMutateResult, context);
    },
  });
}

export function useRenameResume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ resumeId, title }: { resumeId: string; title: string }) =>
      resumeService.rename(resumeId, title),
    onSuccess: (resume) => {
      qc.setQueryData(keys.resume(resume.id), resume);
      qc.invalidateQueries({ queryKey: keys.resumes });
    },
  });
}

export function useCreateResume(
  options?: UseMutationOptions<ResumeOut, Error, string | undefined>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (title?: string) => resumeService.create(title),
    ...options,
    onSuccess: (resume, vars, onMutateResult, context) => {
      qc.setQueryData(keys.resume(resume.id), resume);
      qc.invalidateQueries({ queryKey: keys.resumes });
      options?.onSuccess?.(resume, vars, onMutateResult, context);
    },
  });
}

export function useDeleteResume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (resumeId: string) => resumeService.remove(resumeId),
    onSuccess: (_result, resumeId) => {
      qc.removeQueries({ queryKey: keys.resume(resumeId) });
      // Forks of this resume are orphaned server-side, so their rows changed
      // too -- refetch the whole list rather than patching one entry.
      qc.invalidateQueries({ queryKey: keys.resumes });
    },
  });
}

export function useUpdateResumeData(resumeId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (structuredData: StructuredData) =>
      resumeService.updateData(resumeId!, structuredData),
    onSuccess: (resume) => {
      qc.setQueryData(keys.resume(resume.id), resume);
      // Content changed: the score and the version list are both stale.
      // analysisSteps nests under keys.analysis, so prefix matching
      // invalidates the guided-editor steps too — that is what makes a fixed
      // recommendation disappear right after autosave.
      qc.invalidateQueries({ queryKey: keys.analysis(resume.id) });
      qc.invalidateQueries({ queryKey: keys.versions(resume.id) });
    },
  });
}

/* ---------- analysis ---------- */

/**
 * The latest stored analysis. 404 means "never analysed", which is a normal
 * state and not an error — retrying it would just burn requests on a resume
 * that has no report yet.
 */
export function useAnalysis(resumeId: string | null) {
  return useQuery({
    queryKey: keys.analysis(resumeId ?? "none"),
    queryFn: () => analysisService.latest(resumeId!),
    enabled: Boolean(resumeId),
    retry: (failureCount, error) =>
      error instanceof ApiError && error.isNotFound ? false : failureCount < 2,
  });
}

export function useRunAnalysis(resumeId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => analysisService.run(resumeId!),
    onSuccess: (analysis) => {
      qc.setQueryData(keys.analysis(analysis.resume_id), analysis);
      // The library card shows overall_score, so its row is now stale.
      qc.invalidateQueries({ queryKey: keys.resumes });
    },
  });
}

/**
 * Guided-editor steps. Recomputed server-side from structured_data, so it is
 * invalidated by every content mutation rather than only by re-analysing.
 */
export function useAnalysisSteps(resumeId: string | null) {
  return useQuery({
    queryKey: keys.analysisSteps(resumeId ?? "none"),
    queryFn: () => analysisService.steps(resumeId!),
    enabled: Boolean(resumeId),
  });
}

/* ---------- tailoring ---------- */

export function useTailorSessions(resumeId: string | null) {
  return useQuery({
    queryKey: keys.tailor(resumeId ?? "none"),
    queryFn: () => tailorService.listSessions(resumeId!),
    enabled: Boolean(resumeId),
  });
}

export function useSuggestions(resumeId: string | null, sessionId: string | null) {
  return useQuery({
    queryKey: keys.suggestions(sessionId ?? "none"),
    queryFn: () => tailorService.suggestions(resumeId!, sessionId!),
    enabled: Boolean(resumeId && sessionId),
  });
}

/**
 * Start a tailoring session.
 *
 * In place by default; with `fork: true` the session's resume_id is a NEW
 * resume. Callers navigate to session.resume_id either way rather than
 * assuming the id they passed in.
 */
export function useStartTailoring(
  options?: UseMutationOptions<TailorSessionOut, Error, StartTailorVars>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ resumeId, jd }: StartTailorVars) => tailorService.start(resumeId, jd),
    ...options,
    onSuccess: (session, vars, onMutateResult, context) => {
      qc.invalidateQueries({ queryKey: keys.resumes });
      qc.invalidateQueries({ queryKey: keys.tailor(session.resume_id) });
      qc.invalidateQueries({ queryKey: keys.resume(session.resume_id) });
      options?.onSuccess?.(session, vars, onMutateResult, context);
    },
  });
}

/**
 * Accept / reject / edit one suggestion.
 *
 * Accepting is a five-step server transaction that rewrites the resume, so
 * everything downstream of the content is invalidated: the resume itself,
 * its score, its versions, and the session's keyword match.
 */
export function useSuggestionAction(resumeId: string | null, sessionId: string | null) {
  const qc = useQueryClient();
  const dispatch = useAppDispatch();
  return useMutation({
    mutationFn: ({ id, action, editedText }: SuggestionActionVars) => {
      if (action === "accept") return suggestionService.accept(id);
      if (action === "reject") return suggestionService.reject(id);
      return suggestionService.edit(id, editedText ?? "");
    },
    // Read BEFORE the request. By onSuccess the resume query may already
    // have been refetched, and the cursor we need is the one from before
    // this accept -- that is what Decline All restores to.
    onMutate: () => {
      if (!resumeId) return { baseline: null };
      const cached = qc.getQueryData<ResumeOut>(keys.resume(resumeId));
      return { baseline: cached?.version_cursor ?? null };
    },
    onSuccess: (updated, vars, ctx) => {
      // Only `accept` writes to structured_data -- `edit` stores edited_text
      // and `reject` only moves status, so neither changes the preview.
      //
      // The ref comes off the SERVER's response rather than being
      // reconstructed here. The preview matches on exact string, and the
      // one bug this class of code has already produced was a hand-built
      // ref the resolver did not recognise.
      //
      // This lives in the hook, not at the call sites, for the same reason
      // the invalidation set does: SuggestionCard is shared by the analysis
      // and tailor panes and the chat pane uses it too, and three copies of
      // this rule would drift.
      if (vars.action === "accept" && updated?.target_ref) {
        dispatch({
          type: "markChanged",
          refs: [updated.target_ref],
          baseline: ctx?.baseline ?? null,
        });
      }
      if (sessionId) qc.invalidateQueries({ queryKey: keys.suggestions(sessionId) });
      if (resumeId) {
        qc.invalidateQueries({ queryKey: keys.resume(resumeId) });
        qc.invalidateQueries({ queryKey: keys.analysis(resumeId) });
        qc.invalidateQueries({ queryKey: keys.versions(resumeId) });
        qc.invalidateQueries({ queryKey: keys.tailor(resumeId) });
        // The server mirrors this edit into the transcript, so the chat is
        // stale too. Without this the panes disagree: the preview and the
        // score update while the conversation still ends at the last thing
        // the user typed.
        qc.invalidateQueries({ queryKey: keys.chat(resumeId) });
      }
      qc.invalidateQueries({ queryKey: keys.resumes });
    },
  });
}

/**
 * Document-level Accept All.
 *
 * The whole batch is one version on the server, so the undo that follows is
 * a single press. `undo_to_version` comes back from the response rather
 * than being inferred here — the client should never have to guess which
 * version "before" was.
 */
export function useAcceptAll(resumeId: string | null, sessionId: string | null) {
  const qc = useQueryClient();
  const dispatch = useAppDispatch();
  return useMutation({
    mutationFn: () => {
      if (!resumeId) throw new Error("no resume");
      return suggestionService.acceptAll(resumeId, sessionId);
    },
    onSuccess: (result) => {
      if (result.applied.length) {
        dispatch({
          type: "markChanged",
          refs: result.applied,
          baseline: result.undo_to_version,
        });
      }
      if (sessionId) qc.invalidateQueries({ queryKey: keys.suggestions(sessionId) });
      if (resumeId) {
        qc.invalidateQueries({ queryKey: keys.resume(resumeId) });
        qc.invalidateQueries({ queryKey: keys.analysis(resumeId) });
        qc.invalidateQueries({ queryKey: keys.versions(resumeId) });
        qc.invalidateQueries({ queryKey: keys.tailor(resumeId) });
        // The server mirrors this edit into the transcript, so the chat is
        // stale too. Without this the panes disagree: the preview and the
        // score update while the conversation still ends at the last thing
        // the user typed.
        qc.invalidateQueries({ queryKey: keys.chat(resumeId) });
      }
      qc.invalidateQueries({ queryKey: keys.resumes });
    },
  });
}

/**
 * Document-level Decline All — restore the cursor to the sitting's baseline.
 *
 * Deliberately the same cursor undo uses. The highlights are cleared on
 * success because the changes they point at no longer exist.
 */
export function useRestoreVersion(resumeId: string | null) {
  const qc = useQueryClient();
  const dispatch = useAppDispatch();
  return useMutation({
    mutationFn: (seq: number) => {
      if (!resumeId) throw new Error("no resume");
      return versionService.restore(resumeId, seq);
    },
    onSuccess: () => {
      dispatch({ type: "clearChanges" });
      if (resumeId) {
        qc.invalidateQueries({ queryKey: keys.resume(resumeId) });
        qc.invalidateQueries({ queryKey: keys.analysis(resumeId) });
        qc.invalidateQueries({ queryKey: keys.versions(resumeId) });
        qc.invalidateQueries({ queryKey: keys.tailor(resumeId) });
        // The server mirrors this edit into the transcript, so the chat is
        // stale too. Without this the panes disagree: the preview and the
        // score update while the conversation still ends at the last thing
        // the user typed.
        qc.invalidateQueries({ queryKey: keys.chat(resumeId) });
      }
      qc.invalidateQueries({ queryKey: keys.resumes });
    },
  });
}

/**
 * Single-step undo / redo for the preview toolbar.
 *
 * These move the SAME cursor as Decline Changes (`useRestoreVersion`) — the
 * server keeps one history, not one per control, so an undo after a decline
 * continues walking backwards instead of disagreeing with it.
 *
 * Unlike restore, neither clears `changedRefs`. An undo steps back one
 * version and the user can step straight forward again with redo; dropping
 * the highlights would make the change invisible while it is still, from the
 * user's point of view, part of this sitting. Decline is the control that
 * ends a sitting, and only it clears them.
 */
function useVersionStep(
  resumeId: string | null,
  step: (id: string) => Promise<unknown>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => {
      if (!resumeId) throw new Error("no resume");
      return step(resumeId);
    },
    onSuccess: () => {
      if (resumeId) {
        qc.invalidateQueries({ queryKey: keys.resume(resumeId) });
        qc.invalidateQueries({ queryKey: keys.analysis(resumeId) });
        qc.invalidateQueries({ queryKey: keys.versions(resumeId) });
        qc.invalidateQueries({ queryKey: keys.tailor(resumeId) });
        // The server mirrors this edit into the transcript, so the chat is
        // stale too. Without this the panes disagree: the preview and the
        // score update while the conversation still ends at the last thing
        // the user typed.
        qc.invalidateQueries({ queryKey: keys.chat(resumeId) });
      }
      qc.invalidateQueries({ queryKey: keys.resumes });
    },
  });
}

export function useUndo(resumeId: string | null) {
  return useVersionStep(resumeId, versionService.undo);
}

export function useRedo(resumeId: string | null) {
  return useVersionStep(resumeId, versionService.redo);
}

/**
 * Answering a clarifying question.
 *
 * Shares the invalidation set with useSuggestionAction rather than defining
 * its own: an answer can move the card to `pending` OR to `rejected`, and
 * both change the same lists the accept path changes. Two hooks with
 * drifting invalidation sets is how a card ends up stale in one tab only.
 */
/**
 * One suggestion by id.
 *
 * Only the chat needs this: a message stores a `suggestion_id`, not the card,
 * so after a reload it cannot tell a draft from a question card. Status is
 * live state and must not be snapshotted into the transcript.
 */
export function useSuggestion(suggestionId: string | null) {
  return useQuery({
    queryKey: ["suggestion", suggestionId],
    queryFn: () => suggestionService.get(suggestionId as string),
    enabled: !!suggestionId,
  });
}

export function useAnswerQuestion(resumeId: string | null, sessionId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      answer,
      confirmed,
    }: {
      id: string;
      answer?: string;
      confirmed?: boolean;
    }) => suggestionService.answer(id, { answer, confirmed }),
    onSuccess: () => {
      if (sessionId) qc.invalidateQueries({ queryKey: keys.suggestions(sessionId) });
      if (resumeId) {
        qc.invalidateQueries({ queryKey: keys.resume(resumeId) });
        qc.invalidateQueries({ queryKey: keys.analysis(resumeId) });
        qc.invalidateQueries({ queryKey: keys.versions(resumeId) });
        qc.invalidateQueries({ queryKey: keys.tailor(resumeId) });
        // The server mirrors this edit into the transcript, so the chat is
        // stale too. Without this the panes disagree: the preview and the
        // score update while the conversation still ends at the last thing
        // the user typed.
        qc.invalidateQueries({ queryKey: keys.chat(resumeId) });
      }
      qc.invalidateQueries({ queryKey: keys.resumes });
    },
  });
}

/**
 * "Rewrite with AI" on a recommendation.
 *
 * Deliberately NOT optimistic: the server runs the critic before it persists,
 * so there is nothing truthful to show until it answers. Faking a draft and
 * then retracting it on a 422 would be worse than the wait.
 */
export function useRewriteSection(resumeId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      targetRef,
      findingId,
      regenerate,
    }: {
      targetRef: string;
      findingId?: string;
      regenerate?: boolean;
    }) => {
      if (!resumeId) throw new Error("No resume selected");
      return suggestionService.rewrite(resumeId, targetRef, { findingId, regenerate });
    },
    onSuccess: () => {
      // The draft is pending, so no score has moved yet. Only the suggestion
      // lists need refreshing; invalidating analysis here would re-render the
      // whole stepper under the user mid-read.
      if (resumeId) qc.invalidateQueries({ queryKey: keys.tailor(resumeId) });
    },
  });
}

/**
 * Reorder a section. Unlike a rewrite this lands in the resume immediately,
 * so -- unlike useRewriteSection -- the analysis DOES need invalidating: the
 * score has actually moved and the finding is gone.
 */
export function useRerankSection(resumeId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (targetRef: string) => {
      if (!resumeId) throw new Error("No resume selected");
      return resumeService.rerankSection(resumeId, targetRef);
    },
    onSuccess: () => {
      if (!resumeId) return;
      qc.invalidateQueries({ queryKey: keys.resume(resumeId) });
      qc.invalidateQueries({ queryKey: keys.analysisSteps(resumeId) });
      qc.invalidateQueries({ queryKey: keys.versions(resumeId) });
    },
  });
}

/* ---------------------------------------------------------------- chat --- */

/**
 * Chat history + backend-owned quick actions + remaining message budget.
 *
 * The quick_actions strings are rendered verbatim as chips; the backend owns
 * that copy so the list can change without a frontend release.
 */
export function useChat(resumeId: string | null) {
  return useQuery({
    queryKey: keys.chat(resumeId ?? "none"),
    queryFn: () => chatService.history(resumeId as string),
    enabled: Boolean(resumeId),
  });
}

/**
 * Send a message.
 *
 * Optimistic: the user's own line appears immediately, because waiting on a
 * multi-agent round trip before echoing what they typed feels broken. The
 * assistant reply is not faked -- only the user turn is, and it rolls back if
 * the POST fails.
 *
 * A reply may carry a `suggestion`, which is the Epic 5 contract: chat never
 * edits the resume directly, it emits a Suggestion that goes through the same
 * Accept/Reject/Edit review as tailoring. Invalidating the resume here would
 * be wrong -- nothing has been applied yet.
 */
export function useSendMessage(resumeId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (content: string) =>
      chatService.send(resumeId as string, content),
    onMutate: async (content: string) => {
      const key = keys.chat(resumeId ?? "none");
      await qc.cancelQueries({ queryKey: key });
      const previous = qc.getQueryData<ChatHistoryOut>(key);
      if (previous) {
        const optimistic: ChatMessageOut = {
          id: `optimistic-${Date.now()}`,
          resume_id: resumeId as string,
          role: "user",
          content,
          suggestion_id: null,
          created_at: new Date().toISOString(),
        };
        qc.setQueryData<ChatHistoryOut>(key, {
          ...previous,
          messages: [...previous.messages, optimistic],
        });
      }
      return { previous };
    },
    onError: (_err, _content, ctx) => {
      // Put the history back exactly as it was; a half-sent message left on
      // screen would imply the assistant is thinking about it.
      const restore = (ctx as { previous?: ChatHistoryOut } | undefined)?.previous;
      if (restore) qc.setQueryData(keys.chat(resumeId ?? "none"), restore);
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: keys.chat(resumeId ?? "none") });
    },
  });
}

/* ---------- jobs: search + feed (PART-03) ---------- */

/** Feed read. Filters ride in the key so two filter states never share a
 *  cache entry; the server applies the same filters. */
export function useJobMatches(
  profileId: string | null,
  status: string[] | null,
  minScore: number,
) {
  const statusKey = (status ?? []).join(",");
  return useQuery({
    queryKey: keys.jobMatches(profileId ?? "none", statusKey, minScore),
    queryFn: () =>
      jobService.matches(profileId!, { status: status ?? undefined, minScore }),
    enabled: Boolean(profileId),
  });
}

/** Manual search nudge → 202 + run_id (PART-04). The 429 rate-limit is a
 *  FEATURE, not an error to hide — the caller renders the detail verbatim
 *  (it explains the nightly scheduler owns coverage). The pane tracks the
 *  returned run_id and polls useJobRun until the worker lands the feed. */
export function useJobSearch(profileId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => jobService.search(profileId!),
    onSuccess: (data) => qc.setQueryData(["job-run", data.run_id], {
      run_id: data.run_id,
      status: "queued",
      counts_per_source: {},
      errors: [],
    }),
  });
}

/** Poll the durable run row — mirrors the Resume.parse_status cadence so
 *  there is exactly ONE polling convention in the app. Stops itself the
 *  moment the run leaves queued/running, then hands the feed back. */
export function useJobRun(runId: string | null, onDone?: () => void) {
  const doneRef = useRef<string | null>(null);
  return useQuery({
    queryKey: ["job-run", runId],
    queryFn: async () => {
      const run = await jobService.getRun(runId!);
      if (
        (run.status === "done" || run.status === "failed") &&
        doneRef.current !== run.run_id
      ) {
        doneRef.current = run.run_id;
        onDone?.();
      }
      return run;
    },
    enabled: Boolean(runId),
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      return status === "queued" || status === "running" ? 1200 : false;
    },
    placeholderData: (prev) => prev,
    staleTime: 0,
  });
}

/** shortlist/dismiss/undo. On success the feed row is replaced in place —
 *  a full refetch loses scroll; server truth lands on settle anyway. */
export function usePatchJobMatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ matchId, body }: { matchId: string; body: JobMatchPatchIn }) =>
      jobService.patchMatch(matchId, body),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["job-matches"] });
      // Dismiss-with-reason folds into exclude_* — the profile the editor
      // shows just changed under it.
      qc.invalidateQueries({ queryKey: ["job-profile"] });
      // A dismissed job leaves the header bell now, not on its next poll.
      qc.invalidateQueries({ queryKey: ["job-alerts"] });
    },
  });
}

/** The watcher's alert feed for the header bell. Polls once a minute (the
 *  scheduler ticks every two), keyed by user + cursor so switching persona
 *  or marking alerts seen refetches immediately. A 404 means the jobs
 *  feature is off on this deployment: stop polling and render nothing. */
export function useJobAlerts(userId: string | null, since: string | null, limit = 10) {
  return useQuery({
    queryKey: ["job-alerts", userId, since, limit],
    queryFn: () => jobService.alerts(since, limit),
    enabled: Boolean(userId),
    refetchInterval: (q) =>
      q.state.error instanceof ApiError && q.state.error.status === 404 ? false : 60_000,
    refetchIntervalInBackground: true,
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
    placeholderData: (prev) => prev,
  });
}

/** The Jobs screen feed: every resume's matches, each job once. Shares the
 *  "job-matches" prefix so dismiss/shortlist invalidation refreshes it. */
export function useAllJobMatches(userId: string | null) {
  return useQuery({
    queryKey: ["job-matches", "all", userId],
    queryFn: () => jobService.allMatches(),
    enabled: Boolean(userId),
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
  });
}

/** Watch state for the Jobs header. Polls every 3 s while a search runs (so
 *  the feed refreshes the moment it lands), otherwise once a minute so the
 *  "checked N min ago" line follows the background watcher. */
export function useJobWatch(userId: string | null) {
  return useQuery({
    queryKey: ["job-watch", userId],
    queryFn: jobService.getWatch,
    enabled: Boolean(userId),
    refetchInterval: (q) => (q.state.data?.running ? 3_000 : 60_000),
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
  });
}

export function useSetJobWatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (enabled: boolean) => jobService.setWatch(enabled),
    onSuccess: (data) => {
      qc.setQueriesData({ queryKey: ["job-watch"] }, data);
      qc.invalidateQueries({ queryKey: ["job-profile"] });
    },
  });
}

/** "Refresh now": one run per resume; the watch poll then tracks them. */
export function useSearchAllJobs() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: jobService.searchAll,
    onSettled: () => qc.invalidateQueries({ queryKey: ["job-watch"] }),
  });
}

/** The answer bank (task A1). */
export function useAnswers(userId: string | null) {
  return useQuery({
    queryKey: ["answers", userId],
    queryFn: answerService.list,
    enabled: Boolean(userId),
  });
}

export function useSaveAnswer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { key: string; value: string; question?: string }) =>
      answerService.save(v.key, v.value, v.question),
    onSettled: () => qc.invalidateQueries({ queryKey: ["answers"] }),
  });
}

export function useDeleteAnswer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (key: string) => answerService.remove(key),
    onSettled: () => qc.invalidateQueries({ queryKey: ["answers"] }),
  });
}
