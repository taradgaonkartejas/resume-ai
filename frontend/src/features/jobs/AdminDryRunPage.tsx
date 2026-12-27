import { useState } from "react";
import { jobService, type DryRunReport } from "@/services/jobService";

/**
 * PART-05 dry-run workbench. Developer-facing (NOT in user navigation):
 * paste a Greenhouse/Lever board URL, get the FillReport — what WOULD be
 * filled from the current user's resume packet — plus the full-page
 * screenshot. There is no submit anywhere in this surface: Part 6 owns it.
 */

const STATUS_STYLE: Record<string, string> = {
  filled: "bg-accept/15 text-accept",
  partial: "bg-surface-3 text-content-muted",
  aborted: "bg-destructive/15 text-destructive",
};

export function AdminDryRunPage() {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<DryRunReport | null>(null);
  const [error, setError] = useState("");

  const run = async () => {
    setBusy(true);
    setError("");
    setReport(null);
    try {
      const d = await jobService.dryRun(url);
      setReport(d);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-4 p-6">
      <div>
        <h1 className="text-lg font-semibold text-content">Dry-run workbench</h1>
        <p className="text-xs text-content-muted">
          PART-05: fills a Greenhouse/Lever form from YOUR resume packet and returns the report +
          screenshot. Never submits — the word does not exist in the fill API. Not linked in nav.
        </p>
      </div>

      <div className="flex gap-2">
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://job-boards.greenhouse.io/inmobi/jobs/6476254"
          className="flex-1 rounded-md border border-line-soft bg-surface-1 px-3 py-1.5 text-sm text-content"
          onKeyDown={(e) => {
            if (e.key === "Enter") void run();
          }}
        />
        <button
          onClick={() => void run()}
          disabled={busy || !url.trim()}
          className="rounded-md bg-brand px-4 py-1.5 text-sm font-medium text-white hover:opacity-90 disabled:opacity-50"
        >
          {busy ? "Filling dry…" : "Dry-run"}
        </button>
      </div>

      {error && <p className="rounded-md bg-destructive/10 p-3 text-xs text-destructive">{error}</p>}

      {report && (
        <div className="space-y-3 rounded-lg border border-line-soft bg-surface-1 p-4">
          <div className="flex items-center gap-2">
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${STATUS_STYLE[report.status]}`}
            >
              {report.status}
            </span>
            <span className="text-xs text-content-muted">
              {report.site} · {report.resolved.length} filled · {report.unresolved.length} unresolved
            </span>
          </div>

          {report.abort && (
            <p className="text-xs text-destructive">
              abort: {report.abort.marker} — <code>{report.abort.evidence}</code>
            </p>
          )}

          {report.resolved.length > 0 && (
            <div>
              <p className="mb-1 text-xs font-medium text-content">Would fill</p>
              <p className="text-xs text-content-muted">{report.resolved.join(" · ")}</p>
            </div>
          )}
          {report.unresolved.length > 0 && (
            <div>
              <p className="mb-1 text-xs font-medium text-content">Unresolved</p>
              <p className="text-xs text-content-muted">{report.unresolved.join(" · ")}</p>
            </div>
          )}
          {report.questions.length > 0 && (
            <div>
              <p className="mb-1 text-xs font-medium text-content">
                Screening questions (bank-matched only; rest reported, never guessed)
              </p>
              <ul className="space-y-0.5 text-xs text-content-muted">
                {report.questions.map((q, i) => (
                  <li key={i}>
                    {q.filled ? "✓" : "·"} {q.text.slice(0, 90)}{" "}
                    <span className="text-[10px]">({q.input_type})</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {report.warnings.length > 0 && (
            <ul className="space-y-0.5 text-[11px] text-content-muted">
              {report.warnings.map((w, i) => (
                <li key={i}>⚠ {w}</li>
              ))}
            </ul>
          )}

          {report.screenshot_name && (
            <img
              src={jobService.dryRunShotUrl(report.screenshot_name)}
              alt="Filled form (dry-run)"
              className="w-full rounded-md border border-line-soft"
            />
          )}

          <details className="text-[10px] text-content-muted">
            <summary>interaction trail ({report.interactions.length})</summary>
            <p className="mt-1 break-all">{report.interactions.join(" → ")}</p>
          </details>
        </div>
      )}
    </div>
  );
}
