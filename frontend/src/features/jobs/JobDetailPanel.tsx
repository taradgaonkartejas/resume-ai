import { useState } from "react";
import type { DismissedReason, JobMatchOut } from "@/services";
import { usePatchJobMatch } from "@/api/queries";

/**
 * The expanded read on one match: the full cleaned description, WHY it
 * scored (the four breakdown numbers when the rules ran; LLM prose when a
 * key is configured), the gaps, and the status controls.
 *
 * Dismissal REQUIRES a reason selection — dismissals are vocabulary for the
 * next run (wrong_company folds into profile exclusions server-side), so an
 * unexplained dismiss is worth less than none at all.
 */

const DISMISS_REASONS: { value: DismissedReason; label: string }[] = [
  { value: "not_a_fit", label: "Not a fit" },
  { value: "wrong_company", label: "Never this company" },
  { value: "wrong_location", label: "Wrong location" },
  { value: "wrong_level", label: "Wrong level" },
  { value: "other", label: "Other" },
];

const BREAKDOWN_LABELS: Record<string, string> = {
  must_have: "Core skills",
  title: "Title match",
  experience: "Experience fit",
  location: "Location fit",
  nice_to_have: "Bonus skills",
};

export function JobDetailPanel({
  match,
  onTailor,
}: {
  match: JobMatchOut;
  /** "Tailor for this job" — shown only where a caller can start it. */
  onTailor?: () => void;
}) {
  const patch = usePatchJobMatch();
  const [pickingReason, setPickingReason] = useState(false);
  const p = match.posting;
  const breakdown = Object.entries(match.breakdown).filter(([, v]) => v > 0);

  const applyLabel =
    p.apply_kind === "ats_form"
      ? `Apply on ${p.ats_vendor || "the employer's ATS"} ↗`
      : p.apply_kind === "portal"
        ? `Apply on ${p.ats_vendor || "the careers portal"} ↗`
        : "View listing ↗";

  return (
    <div className="jobs-scroll flex min-h-0 flex-1 flex-col overflow-y-auto rounded-lg border border-line-soft bg-surface-1">
      {/* Header — LinkedIn's pattern: identity → one glance of facts →
          actions up TOP, so the right rail answers "can I apply?" before a
          single scroll. Apply is Part 5; today the honest action opens the
          ATS/portal/listing outright, labelled with the route it takes. */}
      <div className="sticky top-0 border-b border-line-soft bg-surface-1 p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-base font-semibold text-content">{p.title}</h3>
            <p className="mt-0.5 text-sm text-content-muted">
              {p.company_name_raw}
              {p.location ? ` · ${p.location}` : ""}
              {match.seniority ? ` · ${match.seniority} level` : ""}
            </p>
            {match.resume_title && (
              <p className="mt-1 text-xs text-content-muted">
                Best match: <span className="font-medium text-content">{match.resume_title}</span>
              </p>
            )}
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-content-muted">
              {p.remote_type ? (
                <span className="rounded-full bg-surface-3 px-2 py-0.5 capitalize">
                  {p.remote_type}
                </span>
              ) : null}
              {currencyLine(p)}
              <span className="rounded bg-surface-3 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide">
                {p.source}
              </span>
              {p.apply_kind && p.apply_kind !== "unknown" ? (
                <span className="text-[10px]">route: {p.apply_kind.replace("_", " ")}</span>
              ) : null}
            </div>
          </div>
        </div>

        <div className="mt-3 flex items-center gap-2">
          <a
            href={p.apply_url || p.url}
            target="_blank"
            rel="noreferrer"
            className="rounded-md bg-brand px-4 py-1.5 text-sm font-medium text-white transition-opacity hover:opacity-90"
          >
            {applyLabel}
          </a>
          {onTailor && (
            <button
              onClick={onTailor}
              className="rounded-md border border-brand-text px-3 py-1.5 text-xs font-medium text-brand-text hover:bg-surface-2"
            >
              Tailor for this job
            </button>
          )}
          {match.status !== "dismissed" && (
            <>
              {match.status !== "shortlisted" ? (
                <button
                  onClick={() =>
                    patch.mutate({ matchId: match.id, body: { status: "shortlisted" } })
                  }
                  disabled={patch.isPending}
                  className="rounded-md border border-line-soft px-3 py-1.5 text-xs font-medium text-content hover:bg-surface-2 disabled:opacity-50"
                >
                  Shortlist
                </button>
              ) : (
                <ShortlistedTag />
              )}
              <button
                onClick={() => setPickingReason((v) => !v)}
                disabled={patch.isPending}
                aria-expanded={pickingReason}
                className="rounded-md px-3 py-1.5 text-xs font-medium text-destructive hover:bg-surface-2 disabled:opacity-50"
              >
                Dismiss
              </button>
            </>
          )}
        </div>

        {/* The reason picker and Undo live HERE, beside the button that
            opens them. They used to sit in a footer below the whole
            description — off-screen on any long posting, so Dismiss looked
            dead (reported 2026-12-27). */}
        {match.status === "dismissed" ? (
          <div className="mt-2 flex items-center gap-2 text-xs text-content-muted">
            <span>
              Dismissed
              {match.dismissed_reason ? ` — ${reasonLabel(match.dismissed_reason)}` : ""}
            </span>
            <button
              onClick={() => patch.mutate({ matchId: match.id, body: { status: "new" } })}
              disabled={patch.isPending}
              className="font-medium text-brand-text hover:underline disabled:opacity-50"
            >
              Undo
            </button>
          </div>
        ) : pickingReason ? (
          <div className="mt-2">
            <p className="mb-1.5 text-xs text-content-muted">
              Why are you dismissing this? It teaches the next run.
            </p>
            <div className="flex flex-wrap gap-1.5">
              {DISMISS_REASONS.map((r) => (
                <button
                  key={r.value}
                  onClick={() =>
                    patch.mutate({
                      matchId: match.id,
                      body: { status: "dismissed", dismissed_reason: r.value },
                    })
                  }
                  disabled={patch.isPending}
                  className="rounded-md border border-line-soft px-2 py-1 text-xs text-content hover:bg-surface-2 disabled:opacity-50"
                >
                  {r.label}
                </button>
              ))}
              <button
                onClick={() => setPickingReason(false)}
                className="px-2 py-1 text-xs text-content-muted hover:text-content"
              >
                Cancel
              </button>
            </div>
          </div>
        ) : null}
        {patch.isError && (
          <p className="mt-2 text-xs text-reject-text" role="alert">
            Couldn't update this job: {patch.error.message}
          </p>
        )}
      </div>

      <div className="space-y-4 p-4">
        {/* Why the score — the breakdown is data, not vibes. */}
        {breakdown.length > 0 && (
          <section>
            <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-content-muted">
              Why {match.score}
            </h4>
            <ul className="space-y-1">
              {breakdown.map(([key, value]) => (
                <li key={key} className="flex justify-between text-xs text-content">
                  <span>{BREAKDOWN_LABELS[key] ?? key}</span>
                  <span className="font-medium tabular-nums">{value}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
        {match.reasoning && (
          <p className="rounded-md bg-surface-2 p-2.5 text-xs leading-relaxed text-content-muted">
            {match.reasoning}
          </p>
        )}

        {match.gap_keywords.length > 0 && (
          <section>
            <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-content-muted">
              Not on your profile
            </h4>
            <div className="flex flex-wrap gap-1.5">
              {match.gap_keywords.map((kw) => (
                <span
                  key={kw}
                  className="rounded-full border border-line-soft px-2 py-0.5 text-[11px] text-content-muted"
                >
                  {kw}
                </span>
              ))}
            </div>
          </section>
        )}

        <section>
          <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-content-muted">
            Description
          </h4>
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-content">
            {p.description_text || "No description provided."}
          </p>
        </section>
      </div>

    </div>
  );
}

function reasonLabel(value: string): string {
  return DISMISS_REASONS.find((r) => r.value === value)?.label ?? value;
}

function ShortlistedTag() {
  return (
    <span className="rounded-md bg-surface-3 px-3 py-1.5 text-xs font-medium text-content">
      ✓ Shortlisted
    </span>
  );
}

/** One honest salary/currency line — predicted numbers get the tilde, and
 * nothing says "per year" the vendor never promised. */
function currencyLine(p: JobMatchOut["posting"]) {
  if (p.salary_min == null && p.salary_max == null) return null;
  const lo = p.salary_min?.toLocaleString("en-IN") ?? "";
  const hi = p.salary_max?.toLocaleString("en-IN") ?? "";
  const range = lo && hi ? `${lo}–${hi}` : lo || hi;
  return (
    <span className="rounded-full bg-surface-3 px-2 py-0.5">
      {p.salary_is_predicted ? "~" : ""}
      {p.salary_currency ? `${p.salary_currency} ` : ""}
      {range}
    </span>
  );
}
