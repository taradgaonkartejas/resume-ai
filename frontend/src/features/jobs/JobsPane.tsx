import { useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { useJobRun, useJobSearch, useResumes, useJobMatches } from "@/api/queries";
import { jobProfileService, type JobProfileOut } from "@/services";
import { useQueryClient } from "@tanstack/react-query";

/** Same helper-scope discipline as JobCard.formatPosted / MyResumes.timeAgo:
 *  the clock lives in a plain function, not the component body (react-hooks
 *  purity rule). A run queued this long means there is no worker claiming. */
function queuedChieflyForever(createdAt: string): boolean {
  const created = new Date(createdAt).getTime();
  if (Number.isNaN(created)) return false;
  return Date.now() - created > 60_000;
}
import { ApiError } from "@/api/client";
import { useNav, type OpenMatchHandoff } from "@/app/nav";
import { useAppState } from "@/lib/AppState";
import { markOpened } from "@/lib/jobAlertsSeen";
import { useQuery } from "@tanstack/react-query";
import { JobFeed, JobFeedDetail } from "./JobFeed";

/**
 * The third Workspace tab: pick a resume → its derived search profile →
 * manual search → scored feed → detail panel.
 *
 * State machine, top to bottom:
 *   no resumes            → "upload first" (the profile derives FROM one)
 *   resume, no profile    → derive CTA (idempotent; rules even without keys)
 *   profile               → search button + feed
 *
 * The pane fetches the WHOLE feed (all statuses) and JobFeed does the
 * tab/score/location/source filtering client-side — one request, and the
 * detail panel survives tab switches.
 */
export function JobsPane() {
  const { activeUserId } = useAppState();
  const nav = useNav();
  const { data: resumes, isLoading } = useResumes(activeUserId);

  // One search profile per resume (PART-02 model). Multiple resumes → the
  // user picks which career story to hunt with; default is the freshest.
  const [pickedResumeId, setPickedResumeId] = useState<string | null>(null);
  const resumeId = pickedResumeId ?? resumes?.[0]?.id ?? null;

  const {
    data: profile,
    isLoading: profileLoading,
    refetch: refetchProfile,
  } = useQuery<JobProfileOut | null>({
    queryKey: ["job-profile-by-resume", resumeId],
    enabled: Boolean(resumeId),
    retry: false,
    queryFn: async () => {
      try {
        return await jobProfileService.getForResume(resumeId!);
      } catch (err) {
        // 404 = "not derived yet", a STATE, not a failure.
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }
    },
  });

  const { data: matches = [], isLoading: matchesLoading } = useJobMatches(
    profile?.id ?? null,
    null, // all statuses — JobFeed filters
    0,
  );

  // PART-04 queue contract: clicking Search returns a run_id instantly; a
  // poll watches the durable row until the worker reports done/failed, then
  // the feed (and its counts) refreshes — one polling convention app-wide.
  // The profile editor can hand its freshly-enqueued run across via router
  // state, so a click on "Find jobs" there shows live progress here.
  const location = useLocation();
  const handedRunId =
    (location.state as { jobRunId?: string } | null)?.jobRunId ?? null;
  const [runId, setRunId] = useState<string | null>(handedRunId);
  const [seenHandoff, setSeenHandoff] = useState<string | null>(handedRunId);
  if (handedRunId && handedRunId !== seenHandoff) {
    // Sanctioned render-time adjustment (no effect → no lint, no waterfall):
    // adopt the run the editor just enqueued while letting the user clear it.
    setSeenHandoff(handedRunId);
    setRunId(handedRunId);
  }
  const qc = useQueryClient();
  const search = useJobSearch(profile?.id ?? null);
  const run = useJobRun(runId, () => {
    qc.invalidateQueries({ queryKey: ["job-matches"] });
    qc.invalidateQueries({ queryKey: ["job-profile"] });
  });
  const runActive = Boolean(runId) && (run.data?.status === "queued" || run.data?.status === "running");
  // LinkedIn-style "N new matches landed" pulse: track the feed length at
  // run start vs at run end. Render-time STATE ADJUSTMENT (sanctioned — the
  // seenHandoff pattern above): no effects, no layout reads; the setter
  // writes only when the guard changes value.
  const [feedSeen, setFeedSeen] = useState<Record<string, { base: number; fin: number | null }>>({});
  if (runId) {
    const seen = feedSeen[runId];
    if (runActive && !seen)
      setFeedSeen({ ...feedSeen, [runId]: { base: matches.length, fin: null } });
    else if (!runActive && seen && seen.fin === null && run.data?.status === "done")
      setFeedSeen({ ...feedSeen, [runId]: { base: seen.base, fin: matches.length } });
  }
  const feedDelta = runId ? feedSeen[runId] : undefined;
  const newMatchesLanded =
    !runActive && feedDelta?.fin != null ? Math.max(0, feedDelta.fin - feedDelta.base) : null;
  const [landedDismissedFor, setLandedDismissedFor] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  // Header-bell handoff: open one match (switching to its resume) once per
  // navigation — location.key changes on every click, even for the same job.
  // Same sanctioned render-time adjustment as the run handoff above.
  const handedMatch =
    (location.state as { openMatch?: OpenMatchHandoff } | null)?.openMatch ?? null;
  const [matchHandoffKey, setMatchHandoffKey] = useState<string | null>(null);
  if (handedMatch && location.key !== matchHandoffKey) {
    setMatchHandoffKey(location.key);
    setPickedResumeId(handedMatch.resumeId);
    setSelectedId(handedMatch.matchId);
  }
  // Opening a job counts as seeing it: it leaves the bell.
  const selectMatch = (id: string | null) => {
    setSelectedId(id);
    if (id && activeUserId) markOpened(activeUserId, id);
  };

  const searchError = search.error;
  const throttled = searchError instanceof ApiError && searchError.status === 429;

  const derivedFrom = useMemo(
    () => resumes?.find((r) => r.id === resumeId),
    [resumes, resumeId],
  );

  if (isLoading || profileLoading) {
    return <p className="px-1 py-8 text-center text-xs text-content-muted">Loading…</p>;
  }

  if (!resumes?.length) {
    return (
      <EmptyHint
        title="Jobs needs a resume first."
        body="Your search profile derives from a resume — the same facts, the same words. Upload one from the library, then come back here."
        actionLabel="Go to library"
        onAction={() => nav.library()}
      />
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      {/* which career story + the manual nudge */}
      <div className="flex flex-wrap items-center gap-2">
        {resumes.length > 1 && (
          <select
            value={resumeId ?? ""}
            onChange={(e) => {
              setPickedResumeId(e.target.value);
              setSelectedId(null);
            }}
            aria-label="Resume to search with"
            className="max-w-56 truncate rounded-md border border-line-soft bg-surface-1 px-2 py-1.5 text-xs text-content"
          >
            {resumes.map((r) => (
              <option key={r.id} value={r.id}>
                {r.title}
              </option>
            ))}
          </select>
        )}

        {profile && (
          <button
            onClick={() =>
              search.mutate(undefined, { onSuccess: (d) => setRunId(d.run_id) })
            }
            disabled={search.isPending || runActive}
            className="rounded-md bg-brand px-3 py-1.5 text-xs font-medium text-white hover:opacity-90 disabled:opacity-50"
          >
            {search.isPending
              ? "Queueing…"
              : runActive
                ? "Worker filling feed…"
                : "Find matching jobs"}
          </button>
        )}

        {profile && (
          <button
            onClick={() => resumeId && nav.jobProfile(resumeId)}
            className="rounded-md border border-line-soft px-3 py-1.5 text-xs text-content-muted hover:text-content"
          >
            Edit search profile
          </button>
        )}
      </div>

      {/* what the last search said — including its failures. The error block
          REPLACES the success block while an attempt is in flight or failed:
          showing "2 new matches" next to a red 429 was the Part-3 eyeball
          confusion — stale success must never dress up as fresh truth. */}
      {searchError && (
        <div
          role="alert"
          className={
            "rounded-md border p-2.5 text-xs " +
            (throttled
              ? // Self-inflicted rate limit is guidance, not a failure.
                "border-line-soft bg-surface-2 text-content"
              : "border-destructive/40 bg-surface-2 text-destructive")
          }
        >
          <p className="font-medium">
            {throttled ? "Search pauses — good." : "Search failed"}
          </p>
          <p className="mt-0.5 text-content-muted">
            {(searchError as Error).message}
          </p>
          {throttled && <RateLimitCountdown />}
          {!search.isPending && (
            <button
              onClick={() => search.reset()}
              className="mt-1.5 font-medium text-accent hover:underline"
            >
              Dismiss
            </button>
          )}
        </div>
      )}
      {/* The run row IS the report surface (queue contract): per-source
          counts as they land, errors named next to their source, and one
          line after done. Showing "2 new matches" next to a hidden failure
          is what terrifies the eyeball — degrade loudly instead. */}
      {!searchError && runId && run.data && (
        <div className="rounded-md bg-surface-2 p-2 text-xs text-content-muted">
          {runActive || run.data.status === "queued" || run.data.status === "running" ? (
            <>
              <span className="inline-flex items-center gap-2">
                <span
                  className="size-3 animate-spin rounded-full border-2 border-line-soft border-t-brand"
                  aria-hidden
                />
                {run.data.status === "queued" ? "Queued — worker next tick…" : "Running…"}
                {Object.entries(run.data.counts_per_source ?? {})
                  .map(([source, count]) => `${source}: ${count}`)
                  .join(" · ")}
              </span>
              {/* Worker-missing diagnosis: a run queued for >60s means nobody
                  is claiming rows — the most local of problems, named plainly. */}
              {run.data.status === "queued" && queuedChieflyForever(run.data.created_at) && (
                  <p className="mt-1 block text-[11px] text-content-muted">
                    Still queued after a minute — no worker is running. Start one:
                    <code className="mx-1 rounded bg-surface-3 px-1">python -m app.worker</code>
                    (or{" "}
                    <code className="mx-1 rounded bg-surface-3 px-1">
                      docker compose up -d worker
                    </code>
                    ). The row is durable — nothing is lost by leaving it.
                  </p>
                )}
            </>
          ) : run.data.status === "done" ? (
            <>
              {newMatchesLanded !== null && landedDismissedFor !== runId && (
                <span className="mr-2 inline-flex items-center gap-1 rounded-full bg-accept/15 px-2 py-0.5 text-[11px] font-medium text-accept">
                  {newMatchesLanded > 0
                    ? `${newMatchesLanded} new match${newMatchesLanded === 1 ? "" : "es"} landed`
                    : "Run complete — feed refreshed"}
                  <button
                    aria-label="Dismiss"
                    onClick={() => runId && setLandedDismissedFor(runId)}
                    className="ml-0.5 leading-none hover:text-content"
                  >
                    ×
                  </button>
                </span>
              )}
              {Object.values(run.data.counts_per_source ?? {}).reduce((a, b) => a + b, 0)} postings
              fetched ·{" "}
              {Object.entries(run.data.counts_per_source ?? {})
                .map(([source, count]) => `${source} ${count}`)
                .join(", ")}
              {(run.data.errors ?? []).length > 0 && (
                <span className="ml-1 text-destructive">
                  · {run.data.errors.map((e) => `${e.source}: ${e.error}`).join("; ")}
                </span>
              )}
            </>
          ) : (
            <span className="text-destructive">
              Run failed —{" "}
              {(run.data.errors ?? []).map((e) => `${e.source}: ${e.error}`).join("; ")}
            </span>
          )}
          {" · "}
          <button onClick={() => setRunId(null)} className="underline hover:text-content">
            clear
          </button>
        </div>
      )}

      {!profile ? (
        <EmptyHint
          title="No search profile for this resume yet."
          body={`Derive one from “${derivedFrom?.title ?? "this resume"}” — the rules read your titles, skills and experience years. A model only phrases them, and only if a key is configured.`}
          actionLabel="Derive search profile"
          onAction={async () => {
            if (!resumeId) return;
            await jobProfileService.derive(resumeId);
            void refetchProfile();
          }}
        />
      ) : (
        <>
          {matchesLoading ? (
            <p className="py-6 text-center text-xs text-content-muted">Loading…</p>
          ) : matches.length === 0 && !search.isPending && !runActive ? (
            <EmptyHint
              title="No matches yet."
              body="Run a search above. If results look wrong, the fix is upstream: review the titles, skills and exclusions on your search profile."
              actionLabel="Review search profile"
              onAction={() => resumeId && nav.jobProfile(resumeId)}
            />
          ) : (
            /* LinkedIn-style split (owner request 2026-11-09): the rail keeps
               the list; the detail read lives BESIDE it, sticky, scrolling
               on its own — never "at the bottom of the list". On small
               screens it stacks back (list above detail) gracefully. */
            <div className="grid w-full min-h-0 flex-1 gap-3 xl:mx-auto xl:max-w-[1150px]
              lg:grid-cols-[minmax(340px,400px)_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)]">
              <JobFeed matches={matches} selectedId={selectedId} onSelect={selectMatch} />
              {/* A search in flight or failed swaps the detail for the
                  spinner: stale detail next to fresh errors reads as "the
                  app didn't notice". */}
              {search.isPending || runActive || Boolean(searchError) ? (
                <div className="flex items-center gap-2 rounded-lg border border-line-soft bg-surface-1 p-4 text-xs text-content-muted">
                  <span
                    className="size-3 animate-spin rounded-full border-2 border-line-soft border-t-brand"
                    aria-hidden
                  />
                  {runActive
                    ? "The worker is filling the feed — counts land per source above."
                    : search.isPending
                      ? "Enqueueing the run…"
                      : "Feed paused until the message above is dismissed."}
                </div>
              ) : selectedId ? (
                <JobFeedDetail matches={matches} selectedId={selectedId} />
              ) : (
                <div className="hidden items-center justify-center rounded-lg border border-dashed border-line-soft bg-surface-1 p-8 text-center lg:flex">
                  <p className="max-w-52 text-xs leading-relaxed text-content-muted">
                    Select a job from the list to read the full description and why it scored.
                  </p>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** Countdown to un-blocked search, so the limiter READS as a limiter rather
 *  than an error. Renders "try again in Ns" from the server's sentence. */
function RateLimitCountdown() {
  return (
    <p className="mt-1 text-[11px] text-content-muted">
      Idle for a minute, then search again — this guard is what keeps one keyless
      source inside its API budget.
    </p>
  );
}

function EmptyHint({
  title,
  body,
  actionLabel,
  onAction,
}: {
  title: string;
  body: string;
  actionLabel: string;
  onAction: () => void | Promise<void>;
}) {
  // Async actions (derive) disable the button until they settle: repeated
  // clicks each POSTed, and that race once left 7 profiles on one resume.
  const [busy, setBusy] = useState(false);
  return (
    <div className="rounded-lg border border-dashed border-line-soft bg-surface-1 p-4 text-center">
      <p className="text-sm font-medium text-content">{title}</p>
      <p className="mx-auto mt-1 max-w-xs text-xs leading-relaxed text-content-muted">{body}</p>
      <button
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await onAction();
          } finally {
            setBusy(false);
          }
        }}
        className="mt-3 rounded-md bg-brand px-3 py-1.5 text-xs font-medium text-white hover:opacity-90 disabled:opacity-50"
      >
        {actionLabel}
      </button>
    </div>
  );
}
