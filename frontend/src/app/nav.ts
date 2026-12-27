import { useCallback } from "react";
import { useNavigate, useParams } from "react-router-dom";

/**
 * Navigation helpers, kept OUT of routes.tsx.
 *
 * Exporting hooks alongside the <AppRoutes> component trips
 * react-refresh/only-export-components: a file that exports both a component
 * and non-components breaks Fast Refresh. Same reason lib/score.ts exists.
 *
 * Centralising the path strings means route shapes are defined once --
 * a typo'd literal would silently fall through to the catch-all redirect.
 */

export type LeftTabParam = "analysis" | "tailor" | "jobs";

/** Router state that tells the Jobs screen to open one job (header bell).
 *  postingId is the stable key: the screen shows each job once, through
 *  whichever resume matches it best, which may not be the alert's row. */
export interface OpenMatchHandoff {
  matchId: string;
  postingId?: string;
  resumeId?: string;
}

/** The resume id from the path, or null on routes that have none. */
export function useResumeIdParam(): string | null {
  const { resumeId } = useParams<{ resumeId: string }>();
  return resumeId ?? null;
}

export function useNav() {
  const navigate = useNavigate();

  return {
    library: useCallback(() => navigate("/resumes"), [navigate]),

    /** The Jobs screen: every resume's matches in one feed. */
    jobs: useCallback(
      (opts?: { state?: { openMatch?: OpenMatchHandoff } }) =>
        navigate("/jobs", opts?.state ? { state: opts.state } : undefined),
      [navigate],
    ),

    templateStep: useCallback(
      (resumeId: string) => navigate(`/resumes/${resumeId}/template`),
      [navigate],
    ),

    /**
     * `replace` matters after the template step: the wizard is one-way, and
     * leaving it in history means Back returns the user to a choice they
     * already made.
     */
    workspace: useCallback(
      (
        resumeId: string,
        tab?: LeftTabParam,
        opts?: {
          replace?: boolean;
          state?: { jobRunId?: string; openMatch?: OpenMatchHandoff };
        },
      ) =>
        navigate(
          tab ? `/resumes/${resumeId}?tab=${tab}` : `/resumes/${resumeId}`,
          { replace: opts?.replace ?? false, ...(opts?.state ? { state: opts.state } : {}) },
        ),
      [navigate],
    ),

    /** Standalone search-profile editor (PART-02). Part 3 moves it into the
     *  Workspace jobs tab; this route stays for deep-linking from a resume
     *  card without paying the whole workspace load. */
    jobProfile: useCallback(
      (resumeId: string) => navigate(`/resumes/${resumeId}/job-profile`),
      [navigate],
    ),
  };
}
