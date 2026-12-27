import { http } from "@/api/client";
import type { JobProfileOut, JobProfilePatchIn } from "./types";

/** Mirrors backend/app/api/job_profiles.py — 4 routes (PART-02).
 *
 * The profile is derived from the resume but owned by the user: derive is
 * idempotent (second click returns the same row), regenerate is the
 * deliberate rebuild that 409s over hand edits without ?force=true.
 */
export const jobProfileService = {
  /** POST /api/resumes/{id}/job-profile/derive — 404 while the resume is
   *  someone else's; the "no profile yet" state is a 404 on the GET. */
  derive: (resumeId: string) =>
    http.post<JobProfileOut>(`/resumes/${resumeId}/job-profile/derive`),

  /** GET /api/resumes/{id}/job-profile — 404 means "not derived yet". */
  getForResume: (resumeId: string) =>
    http.get<JobProfileOut>(`/resumes/${resumeId}/job-profile`),

  /** PATCH /api/job-profiles/{id} — any key omitted stays as-is. Every
   *  patch flips is_user_edited server-side. */
  patch: (profileId: string, body: JobProfilePatchIn) =>
    http.patch<JobProfileOut>(`/job-profiles/${profileId}`, body),

  /** POST /api/job-profiles/{id}/regenerate[?force=true].
   *  409 (ProfileEditedConflict) when the profile has hand edits and force
   *  is false — the caller confirms with the user and retries with true. */
  regenerate: (profileId: string, force = false) =>
    http.post<JobProfileOut>(
      `/job-profiles/${profileId}/regenerate${force ? "?force=true" : ""}`,
    ),
};
