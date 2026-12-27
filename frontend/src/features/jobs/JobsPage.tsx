import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { FileText, ListChecks, RefreshCw } from "lucide-react";
import { ApiError } from "@/api/client";
import {
  useAllJobMatches,
  useJobWatch,
  useResumes,
  useSearchAllJobs,
  useSetJobWatch,
} from "@/api/queries";
import { AppNav } from "@/app/AppNav";
import { JobAlertsBell } from "@/app/JobAlertsBell";
import { useNav, type OpenMatchHandoff } from "@/app/nav";
import { ThemeToggle } from "@/app/ThemeToggle";
import { UserSwitcher } from "@/app/UserSwitcher";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { useAppState } from "@/lib/AppState";
import { markOpened } from "@/lib/jobAlertsSeen";
import { TailorModal } from "@/features/tailor/TailorModal";
import type { JobMatchOut } from "@/services";
import { AnswerBankDialog } from "./AnswerBankDialog";
import { JobFeed, JobFeedDetail } from "./JobFeed";

/** What the tailor dialog was opened for: one job, or a pasted JD. */
type TailorTarget = { kind: "job"; match: JobMatchOut } | { kind: "paste" };

/** Plain function so the clock read stays out of the component body. */
function checkedAgo(iso: string | null): string {
  if (!iso) return "Not searched yet";
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60_000));
  if (Number.isNaN(mins)) return "";
  if (mins < 1) return "Checked just now";
  if (mins < 60) return `Checked ${mins} min ago`;
  const hours = Math.round(mins / 60);
  return hours < 24 ? `Checked ${hours} h ago` : `Checked ${Math.round(hours / 24)} d ago`;
}

/**
 * The Jobs screen (/jobs): "what should I apply to", across ALL resumes.
 *
 * One feed — each job once, through the resume that matches it best — one
 * watch switch for every resume, one "Refresh now". The resume is chosen
 * by the match, not by the user up front; per-resume search settings stay
 * in each resume's profile editor.
 */
export function JobsPage() {
  const { activeUserId } = useAppState();
  const nav = useNav();
  const qc = useQueryClient();
  const { data: resumes, isLoading: resumesLoading } = useResumes(activeUserId);
  const { data: matches = [], isLoading, error } = useAllJobMatches(activeUserId);
  const { data: watch } = useJobWatch(activeUserId);
  const setWatch = useSetJobWatch();
  const searchAll = useSearchAllJobs();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [tailorTarget, setTailorTarget] = useState<TailorTarget | null>(null);
  const [answersOpen, setAnswersOpen] = useState(false);

  // A search finishing (running → not running) is when new rows land:
  // refresh the feed and the bell then, not on a timer.
  const wasRunning = useRef(false);
  useEffect(() => {
    const running = Boolean(watch?.running);
    if (wasRunning.current && !running) {
      void qc.invalidateQueries({ queryKey: ["job-matches"] });
      void qc.invalidateQueries({ queryKey: ["job-alerts"] });
    }
    wasRunning.current = running;
  }, [watch?.running, qc]);

  // Header-bell handoff: open one job once per navigation. Matched by
  // posting — the feed shows each job through its best resume, which may
  // be a different row than the alert's. Sanctioned render-time adjustment.
  const location = useLocation();
  const handed =
    (location.state as { openMatch?: OpenMatchHandoff } | null)?.openMatch ?? null;
  const [handoffKey, setHandoffKey] = useState<string | null>(null);
  if (handed && handoffKey !== location.key && matches.length) {
    setHandoffKey(location.key);
    const hit =
      matches.find((m) => m.posting_id === handed.postingId) ??
      matches.find((m) => m.id === handed.matchId);
    if (hit) setSelectedId(hit.id);
  }

  const selectMatch = (id: string | null) => {
    setSelectedId(id);
    if (id && activeUserId) markOpened(activeUserId, id);
  };

  const running = Boolean(watch?.running) || searchAll.isPending;
  const throttled = searchAll.error instanceof ApiError && searchAll.error.status === 429;
  const disabled = error instanceof ApiError && error.status === 404;
  const baseResumes = (resumes ?? []).filter((r) => r.kind !== "tailored");

  return (
    <div className="flex h-dvh flex-col bg-canvas text-content">
      <header className="flex shrink-0 items-center gap-3 border-b border-line-soft bg-surface-1 px-6 py-3">
        <span className="rounded-md bg-brand-gradient px-2 py-1 text-xs font-bold text-white">
          ResumeAI
        </span>
        <AppNav />
        <div className="ml-auto flex items-center gap-1">
          <JobAlertsBell />
          <ThemeToggle />
          <UserSwitcher />
        </div>
      </header>

      <main className="flex min-h-0 flex-1 flex-col gap-3 px-6 py-4">
        {disabled ? (
          <Hint
            title="Job search is turned off."
            body="Set JOB_SEARCH_ENABLED=true in backend/.env and restart the API."
          />
        ) : !resumesLoading && baseResumes.length === 0 ? (
          <Hint
            title="Jobs are found from your resume."
            body="Upload a resume first — its titles, skills and experience become your search."
            actionLabel="Go to My Resumes"
            onAction={() => nav.library()}
          />
        ) : (
          <>
            {/* ---- toolbar: what's being watched, and the manual nudge ---- */}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <div className="min-w-0">
                <h1 className="text-lg font-semibold">Jobs for you</h1>
                <p className="text-xs text-content-muted">
                  Matched against {baseResumes.length} resume
                  {baseResumes.length === 1 ? "" : "s"} · each job shown once, with the
                  resume that fits it best
                </p>
              </div>
              <div className="ml-auto flex flex-wrap items-center gap-3">
                <label className="flex items-center gap-2 text-sm">
                  <Switch
                    checked={Boolean(watch?.enabled)}
                    disabled={setWatch.isPending || !watch}
                    onCheckedChange={(on) => setWatch.mutate(on)}
                    aria-label="Watch for new jobs"
                  />
                  <span>
                    Watch for new jobs
                    <span className="block text-[11px] text-content-muted">
                      {running
                        ? "Searching now…"
                        : watch?.enabled
                          ? `${checkedAgo(watch.last_checked_at)} · every ~30 min`
                          : checkedAgo(watch?.last_checked_at ?? null)}
                    </span>
                  </span>
                </label>
                <Button variant="outline" onClick={() => setAnswersOpen(true)}>
                  <ListChecks className="size-4" aria-hidden />
                  Saved answers
                </Button>
                <Button variant="outline" onClick={() => setTailorTarget({ kind: "paste" })}>
                  <FileText className="size-4" aria-hidden />
                  Tailor for a job description
                </Button>
                <Button
                  variant="outline"
                  disabled={running}
                  onClick={() => searchAll.mutate()}
                >
                  <RefreshCw className={running ? "size-4 animate-spin" : "size-4"} aria-hidden />
                  {running ? "Searching…" : "Refresh now"}
                </Button>
              </div>
            </div>
            {throttled && (
              <p className="text-xs text-content-muted" role="status">
                Every resume was searched under a minute ago — try again shortly.
              </p>
            )}
            {searchAll.isError && !throttled && (
              <p className="text-xs text-reject-text" role="alert">
                Couldn't start a search: {searchAll.error.message}
              </p>
            )}

            {/* ---- feed + detail ---- */}
            {isLoading ? (
              <p className="py-8 text-center text-xs text-content-muted">Loading…</p>
            ) : matches.length === 0 ? (
              <Hint
                title={running ? "Searching your first batch of jobs…" : "No jobs yet."}
                body={
                  running
                    ? "This takes a couple of minutes; results appear here as soon as the search finishes."
                    : "Run a search across your resumes. Turn on “Watch for new jobs” to keep this list fresh automatically."
                }
                actionLabel={running ? undefined : "Find jobs"}
                onAction={() => searchAll.mutate()}
              />
            ) : (
              <div
                className="grid min-h-0 w-full flex-1 gap-3 xl:mx-auto xl:max-w-[1250px]
                  lg:grid-cols-[minmax(340px,420px)_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)]"
              >
                <JobFeed matches={matches} selectedId={selectedId} onSelect={selectMatch} />
                {selectedId ? (
                  <JobFeedDetail
                    matches={matches}
                    selectedId={selectedId}
                    onTailor={(match) => setTailorTarget({ kind: "job", match })}
                  />
                ) : (
                  <div className="hidden items-center justify-center rounded-lg border border-dashed border-line-soft bg-surface-1 p-8 text-center lg:flex">
                    <p className="max-w-56 text-xs leading-relaxed text-content-muted">
                      Select a job to read the full description, why it scored, and which
                      resume fits it best.
                    </p>
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </main>

      <AnswerBankDialog open={answersOpen} onOpenChange={setAnswersOpen} />

      {/* Tailoring from here always makes a COPY: tailoring for job A must
          never change the resume you send to job B. Remounted per target
          (key) so the pre-fill is fresh each time. */}
      {tailorTarget && (
        <TailorModal
          key={tailorTarget.kind === "job" ? tailorTarget.match.id : "paste"}
          open
          onOpenChange={(open) => !open && setTailorTarget(null)}
          fork
          {...(tailorTarget.kind === "job"
            ? {
                resumeId: tailorTarget.match.resume_id ?? null,
                resumeTitle: tailorTarget.match.resume_title ?? "",
                initialTitle: `${tailorTarget.match.posting.title} at ${tailorTarget.match.posting.company_name_raw}`,
                initialContent: tailorTarget.match.posting.description_text,
              }
            : {
                resumeId: baseResumes[0]?.id ?? null,
                resumeTitle: baseResumes[0]?.title ?? "",
                resumeOptions: baseResumes.map((r) => ({ id: r.id, title: r.title })),
              })}
          onStarted={(childId) => {
            setTailorTarget(null);
            nav.workspace(childId, "tailor");
          }}
        />
      )}
    </div>
  );
}

function Hint({
  title,
  body,
  actionLabel,
  onAction,
}: {
  title: string;
  body: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <div className="mx-auto mt-8 max-w-md rounded-lg border border-dashed border-line-soft bg-surface-1 p-6 text-center">
      <p className="text-sm font-medium text-content">{title}</p>
      <p className="mt-1 text-xs leading-relaxed text-content-muted">{body}</p>
      {actionLabel && onAction && (
        <Button className="mt-3" onClick={onAction}>
          {actionLabel}
        </Button>
      )}
    </div>
  );
}
