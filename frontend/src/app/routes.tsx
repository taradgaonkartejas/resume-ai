import { Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { AdminDryRunPage } from "@/features/jobs/AdminDryRunPage";
import { JobProfilePage } from "@/features/jobs/JobProfilePage";
import { JobsPage } from "@/features/jobs/JobsPage";
import { MyResumes } from "@/features/resumes/MyResumes";
import { ChooseTemplate } from "@/features/templates/ChooseTemplate";
import { Workspace } from "@/features/workspace/Workspace";

/**
 * Route table.
 *
 * Navigation moved OUT of the AppState reducer and into the URL. The earlier
 * "no router, it's local-only" call was made when there were three flat views
 * and no nested state; adding chat gave the workspace a resume id AND a tab,
 * at which point a refresh losing your place stops being acceptable and a bug
 * report stops being reproducible.
 *
 * Navigation helpers live in app/nav.ts -- see the note there on why.
 */
export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/resumes" replace />} />
      <Route path="/jobs" element={<JobsPage />} />
      <Route path="/resumes" element={<MyResumes />} />
      <Route path="/resumes/:resumeId/template" element={<ChooseTemplate />} />
      <Route path="/resumes/:resumeId/job-profile" element={<JobProfilePage />} />
      {/* PART-05: developer-facing dry-run workbench. Deliberately NOWHERE in
          user navigation — reachable by URL only (the card's "admin page"). */}
      <Route path="/admin/dry-run" element={<AdminDryRunPage />} />
      <Route path="/resumes/:resumeId" element={<WorkspaceRoute />} />
      {/* Unknown URL: back to the library rather than a blank screen. */}
      <Route path="*" element={<Navigate to="/resumes" replace />} />
    </Routes>
  );
}

/** Jobs moved out of the per-resume workspace to /jobs (one feed across
 *  all resumes). Old ?tab=jobs links and the tab button land there. */
function WorkspaceRoute() {
  const [params] = useSearchParams();
  if (params.get("tab") === "jobs") return <Navigate to="/jobs" replace />;
  return <Workspace />;
}
