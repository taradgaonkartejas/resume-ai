import { NavLink } from "react-router-dom";
import { cn } from "@/lib/utils";

/**
 * The two top-level places: Jobs (what to apply to) and My Resumes (who
 * you are). Lives in each screen's header next to the logo. Applications
 * joins here once there is something to track (Part 6/7).
 */
export function AppNav() {
  const link = ({ isActive }: { isActive: boolean }) =>
    cn(
      "rounded-md px-2.5 py-1 text-sm transition-colors",
      isActive
        ? "bg-surface-2 font-semibold text-content"
        : "text-content-muted hover:text-content",
    );
  return (
    <nav aria-label="Main" className="flex items-center gap-1">
      <NavLink to="/jobs" className={link}>
        Jobs
      </NavLink>
      <NavLink to="/resumes" className={link}>
        My Resumes
      </NavLink>
    </nav>
  );
}
