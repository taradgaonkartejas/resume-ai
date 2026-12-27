import type { JobMatchOut } from "@/services";
import { cn } from "@/lib/utils";
import { ScoreRing } from "@/features/analysis/ScoreRing";

/**
 * One match in the feed. Everything the PART-03 card promises is here and
 * nothing more: title, company, location, salary (or its honest absence),
 * the score ring, ≤3 matched-keyword badges, and the source chip.
 *
 * Dismissal lives in the detail panel — a card-level dismiss on a narrow
 * feed row loses the "say WHY you're dismissing" step that teaches the
 * next run.
 */

function formatSalary(p: JobMatchOut["posting"]): string {
  if (p.salary_min == null && p.salary_max == null) return "Salary not stated";
  const fmt = (n: number) =>
    p.salary_currency === "INR" && n >= 100000
      ? `₹${(n / 100000).toFixed(1)}L`
      : `${p.salary_currency === "INR" ? "₹" : "$"}${n.toLocaleString()}`;
  const range =
    p.salary_min != null && p.salary_max != null && p.salary_min !== p.salary_max
      ? `${fmt(p.salary_min)}–${fmt(p.salary_max)}`
      : fmt(p.salary_min ?? p.salary_max!);
  // Free-text salary parsed to a number is a guess; the tilde says so.
  return `${p.salary_is_predicted ? "~" : ""}${range}`;
}

function formatPosted(postedAt: string | null): string {
  if (!postedAt) return "";
  const days = Math.floor(
    (Date.now() - new Date(postedAt).getTime()) / 86_400_000,
  );
  if (days <= 0) return "today";
  if (days === 1) return "1d ago";
  if (days < 30) return `${days}d ago`;
  const weeks = Math.round(days / 7);
  return `${weeks}w ago`;
}

export function JobCard({
  match,
  selected,
  onSelect,
}: {
  match: JobMatchOut;
  selected: boolean;
  onSelect: () => void;
}) {
  const p = match.posting;
  const badges = match.matched_keywords.slice(0, 3);
  const overflow = match.matched_keywords.length - badges.length;

  return (
    <button
      onClick={onSelect}
      aria-pressed={selected}
      data-selected={selected || undefined}
      className={cn(
        "flex w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors",
        selected
          ? "border-brand bg-surface-2"
          : "border-line-soft bg-surface-1 hover:bg-surface-2",
      )}
    >
      <ScoreRing score={match.score} size={52} className="mt-0.5" />

      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="truncate text-sm font-medium text-content">{p.title}</p>
            <p className="truncate text-xs text-content-muted">
              {p.company_name_raw}
              {p.location ? ` · ${p.location}` : ""}
            </p>
          </div>
          {/* Source chip: where a posting came from is a fact the user may
              weight differently (Remotive = remote-only, e.g.). */}
          <span className="shrink-0 rounded bg-surface-3 px-1.5 py-0.5 text-[10px] font-medium text-content-muted">
            {p.source}
          </span>
        </div>

        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-content-muted">{formatSalary(p)}</span>
          <span className="text-[10px] text-content-muted">
            {formatPosted(p.posted_at)}
          </span>
          {badges.map((kw) => (
            <span
              key={kw}
              className="rounded-full bg-surface-3 px-2 py-0.5 text-[10px] text-content"
              title={`matches your profile: ${kw}`}
            >
              {kw}
            </span>
          ))}
          {overflow > 0 && (
            <span className="text-[10px] text-content-muted">+{overflow} more</span>
          )}
        </div>
      </div>
    </button>
  );
}
