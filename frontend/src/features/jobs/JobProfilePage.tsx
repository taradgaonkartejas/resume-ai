import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/app/ThemeToggle";
import { JobAlertsBell } from "@/app/JobAlertsBell";
import { UserSwitcher } from "@/app/UserSwitcher";
import { useNav, useResumeIdParam } from "@/app/nav";
import { SearchProfileEditor } from "@/features/jobs/SearchProfileEditor";

/**
 * Standalone host for the search-profile editor (PART-02).
 *
 * Part 3 mounts the same editor at the top of the Workspace jobs tab; this
 * page exists so the editor is reachable and reviewable now, without paying
 * the full workspace load, and it stays afterwards as the library-card
 * deep link.
 */
export function JobProfilePage() {
  const resumeId = useResumeIdParam();
  const nav = useNav();

  if (!resumeId) return null;

  return (
    <div className="flex min-h-screen flex-col bg-surface-1">
      <header className="flex items-center gap-3 border-b border-border px-4 py-3 sm:px-6">
        <Button variant="ghost" size="sm" onClick={() => nav.workspace(resumeId)}>
          <ArrowLeft className="size-4" aria-hidden /> Back to resume
        </Button>
        <div className="flex-1" />
        <JobAlertsBell />
        <ThemeToggle />
        <UserSwitcher />
      </header>
      <main className="mx-auto w-full max-w-3xl flex-1 p-4 sm:p-6">
        <SearchProfileEditor resumeId={resumeId} />
      </main>
    </div>
  );
}
