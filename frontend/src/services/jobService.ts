import { http } from "@/api/client";
import { env } from "@/lib/env";
import type {
  JobAlertsOut,
  JobSearchAllQueued,
  JobWatchOut,
  JobMatchOut,
  JobMatchPatchIn,
  JobProfileOut,
  JobRunOut,
  JobSearchQueued,
} from "./types";

/** PART-05 dry-run report — mirrors app/services/dryrun_service's dict. */
export interface DryRunReport {
  playbook_id: string;
  url: string;
  status: "filled" | "partial" | "aborted";
  resolved: string[];
  unresolved: string[];
  questions: { text: string; input_type: string; filled: boolean }[];
  warnings: string[];
  screenshot_name: string;
  interactions: string[];
  abort: { marker: string; evidence: string } | null;
  site: string;
}

/** Mirrors backend/app/api/jobs.py + the Part-3 by-id profile read.
 *
 * PART-04 queue contract: search returns 202 + run_id; GET /job-runs/{id}
 * is the poll (same cadence Resume.parse_status already uses), and per-source
 * counts/errors surface on the run row while it works and after it lands.
 */
export const jobService = {
  /** GET /api/job-profiles/{id} — 404 means "unknown or not yours". */
  getProfile: (profileId: string) =>
    http.get<JobProfileOut>(`/job-profiles/${profileId}`),

  /** POST /api/job-profiles/{id}/search → 202 + run_id (429 within a minute
   *  of the last run — the ledger is the queue row itself). The button is a
   *  manual nudge, not the coverage mechanism. */
  search: (profileId: string) =>
    http.post<JobSearchQueued>(`/job-profiles/${profileId}/search`),

  /** GET /api/job-alerts[?since=ISO] — relevant matches the watcher found
   *  after `since` (server default: last 24 h). 404 = feature disabled. */
  alerts: (since: string | null, limit = 10) =>
    http.get<JobAlertsOut>(`/job-alerts`, {
      query: since ? { since, limit: String(limit) } : { limit: String(limit) },
    }),

  /** GET /api/job-matches[?status=a,b] — the Jobs screen: every resume's
   *  matches as one feed, each job once via its best resume. */
  allMatches: (status?: string[]) =>
    http.get<JobMatchOut[]>(`/job-matches`, {
      query: status?.length ? { status: status.join(",") } : undefined,
    }),

  /** GET /api/job-watch — watch switch state, last finished search, running. */
  getWatch: () => http.get<JobWatchOut>(`/job-watch`),

  /** PUT /api/job-watch — on/off for every base resume (derives missing
   *  search profiles first). */
  setWatch: (enabled: boolean) => http.put<JobWatchOut>(`/job-watch`, { enabled }),

  /** POST /api/job-search — "Refresh now" for every resume. 429 only when
   *  every resume was searched under a minute ago. */
  searchAll: () => http.post<JobSearchAllQueued>(`/job-search`),

  /** GET /api/job-runs/{id} — polled while queued/running; done carries the
   *  final per-source counts + any source-level degradations. */
  getRun: (runId: string) => http.get<JobRunOut>(`/job-runs/${runId}`),

  /** GET /api/job-profiles/{id}/matches[?status=a,b&min_score=n]. */
  matches: (
    profileId: string,
    opts: { status?: string[]; minScore?: number } = {},
  ) => {
    const params = new URLSearchParams();
    if (opts.status?.length) params.set("status", opts.status.join(","));
    if (opts.minScore) params.set("min_score", String(opts.minScore));
    const suffix = params.toString();
    return http.get<JobMatchOut[]>(
      `/job-profiles/${profileId}/matches${suffix ? `?${suffix}` : ""}`,
    );
  },

  /** PATCH /api/job-matches/{id} — status transitions only. A dismissal
   *  with a reason is teaching, not deleting: wrong_company folds into the
   *  profile's exclude_companies server-side. */
  patchMatch: (matchId: string, body: JobMatchPatchIn) =>
    http.patch<JobMatchOut>(`/job-matches/${matchId}`, body),

  /** PART-05 dry-run workbench: GET /admin/jobs/dry-run?url= — one real
   *  Greenhouse/Lever board URL, filled from the user's resume packet, never
   *  submitted. Response shape is FillReport + site + screenshot_name. */
  dryRun: (url: string) =>
    http.get<DryRunReport>(`/admin/jobs/dry-run`, {
      query: { url },
      // Chromium boot + page load + fills take tens of seconds; the default
      // client timeout would read a slow Tier-A page as a crash.
      timeoutMs: 90_000,
    }),

  /** Screenshot URL for a dry-run report (admin route, filename-scoped).
   *  Uses the env-locked base URL — same valve every other call does. */
  dryRunShotUrl: (name: string) =>
    `${env.apiBaseUrl}/admin/jobs/dry-run-shots/${encodeURIComponent(name)}`,
};
