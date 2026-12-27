import { useEffect, useState } from "react";
import { Loader2, RefreshCw, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/api/client";
import { useNav } from "@/app/nav";
import { useJobSearch } from "@/api/queries";
import { jobProfileService } from "@/services/jobProfileService";
import type { JobProfileOut } from "@/services/types";

/**
 * Search profile editor (PART-02).
 *
 * A panel, not a wizard: every field pre-filled by the derive call, edited
 * in place, saved with one PATCH. Part 3 will mount this at the top of the
 * Workspace jobs tab; until then it renders standalone at
 * /resumes/:resumeId/job-profile.
 *
 * Editing rules, deliberately:
 *   - chips for titles / skills / locations / exclusions
 *   - min salary and remote pref are inputs because the model NEVER fills
 *     them (PART-02 don't)
 *   - "Find jobs" fires the REAL queue (PART-04): 202 + run_id, then the
 *     Workspace jobs tab picks the run up and polls it to completion.
 *     (This was a disabled stub until Part 4 — reported by the owner
 *     eyeballing the editor 2026-11-08.)
 */

type ChipListProps = {
  label: string;
  items: string[];
  placeholder: string;
  onChange: (next: string[]) => void;
  testId?: string;
};

function ChipList({ label, items, placeholder, onChange, testId }: ChipListProps) {
  const [draft, setDraft] = useState("");

  const add = () => {
    const value = draft.trim();
    if (!value) return;
    if (!items.some((i) => i.toLowerCase() === value.toLowerCase())) {
      onChange([...items, value]);
    }
    setDraft("");
  };

  return (
    <div className="space-y-1.5" data-testid={testId}>
      <div className="text-xs font-medium text-content-muted">{label}</div>
      <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-border bg-surface-2 px-2 py-1.5">
        {items.map((item, idx) => (
          <span
            key={`${item}-${idx}`}
            className="inline-flex items-center gap-1 rounded-full bg-surface-3 px-2 py-0.5 text-xs text-content"
          >
            {item}
            <button
              type="button"
              aria-label={`Remove ${item}`}
              onClick={() => onChange(items.filter((_, i) => i !== idx))}
              className="-mr-0.5 rounded-full px-1 text-content-muted hover:text-reject-text focus-visible:outline-2 focus-visible:outline-brand"
            >
              ×
            </button>
          </span>
        ))}
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
            // Backspace on empty input pops the last chip — the affordance
            // chip UIs converge on, and it costs one branch.
            if (e.key === "Backspace" && !draft && items.length) {
              onChange(items.slice(0, -1));
            }
          }}
          placeholder={items.length === 0 ? placeholder : "Add…"}
          aria-label={`${label} — add`}
          className="min-w-24 flex-1 rounded-full bg-transparent px-2 py-0.5 text-xs outline-none placeholder:text-content-muted focus-visible:bg-surface-3"
        />
      </div>
    </div>
  );
}

const REMOTE_OPTIONS = [
  { value: "any", label: "Any" },
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" },
] as const;

export function SearchProfileEditor({
  resumeId,
  onSaved,
}: {
  resumeId: string;
  onSaved?: (profile: JobProfileOut) => void;
}) {
  const [profile, setProfile] = useState<JobProfileOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [regenNeedsConfirm, setRegenNeedsConfirm] = useState(false);
  const nav = useNav();
  const search = useJobSearch(profile?.id ?? null);

  // Every setState below happens AFTER an await, so none is a synchronous
  // set-state-in-effect — react-hooks/set-state-in-effect stays quiet and
  // the component stays cancellation-safe on unmount.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        let value: JobProfileOut;
        try {
          value = await jobProfileService.getForResume(resumeId);
        } catch (e) {
          // 404 = "not derived yet" — derive it. Anything else is a real error.
          if (e instanceof ApiError && e.status === 404) {
            value = await jobProfileService.derive(resumeId);
          } else {
            throw e;
          }
        }
        if (!cancelled) setProfile(value);
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof ApiError ? e.message || String(e.status) : String(e));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [resumeId]);

  const patch = async (body: Partial<JobProfileOut>) => {
    if (!profile || busy) return;
    setBusy(true);
    try {
      const next = await jobProfileService.patch(profile.id, body);
      setProfile(next);
      onSaved?.(next);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const regenerate = async (force: boolean) => {
    if (!profile || busy) return;
    setBusy(true);
    try {
      const next = await jobProfileService.regenerate(profile.id, force);
      setProfile(next);
      setRegenNeedsConfirm(false);
      onSaved?.(next);
    } catch (e) {
      // The 409 is the product: edits exist, regeneration discards them —
      // that deserves a confirm, not silent data loss (PART-02).
      if (e instanceof ApiError && e.status === 409) {
        setRegenNeedsConfirm(true);
      } else {
        setError(e instanceof ApiError ? e.message : String(e));
      }
    } finally {
      setBusy(false);
    }
  };

  if (loading && !profile) {
    return (
      <div className="flex items-center gap-2 p-4 text-sm text-content-muted">
        <Loader2 className="size-4 animate-spin" aria-hidden />
        Reading your resume…
      </div>
    );
  }
  if (error && !profile) {
    return (
      <div className="p-4 text-sm text-reject-text" role="alert">
        {error}
      </div>
    );
  }
  if (!profile) return null;

  return (
    <div className="space-y-4 rounded-xl border border-border bg-surface-1 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-content">Find jobs for this resume</h2>
          <p className="text-xs text-content-muted">
            Derived from the resume; every chip below is yours to edit.
            {profile.is_user_edited && (
              <span className="ml-1 text-content-muted">(edited)</span>
            )}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {profile.seniority && (
            <span className="rounded-full bg-surface-3 px-2 py-0.5 text-xs capitalize text-content-muted">
              {profile.seniority}
            </span>
          )}
          {regenNeedsConfirm ? (
            <>
              <span className="text-xs text-content-muted">Discard your edits?</span>
              <Button size="sm" variant="destructive" disabled={busy} onClick={() => regenerate(true)}>
                Discard &amp; regenerate
              </Button>
              <Button size="sm" variant="secondary" disabled={busy} onClick={() => setRegenNeedsConfirm(false)}>
                Keep edits
              </Button>
            </>
          ) : (
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => regenerate(false)}>
              <RefreshCw className="size-3.5" aria-hidden /> Regenerate
            </Button>
          )}
        </div>
      </div>

      <ChipList
        label="Target titles"
        items={profile.titles}
        placeholder="Backend Engineer…"
        onChange={(titles) => void patch({ titles })}
        testId="profile-titles"
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <ChipList
          label="Must-have skills"
          items={profile.must_have_skills}
          placeholder="PostgreSQL…"
          onChange={(must_have_skills) => void patch({ must_have_skills })}
          testId="profile-must-skills"
        />
        <ChipList
          label="Nice-to-have"
          items={profile.nice_to_have_skills}
          placeholder="Kubernetes…"
          onChange={(nice_to_have_skills) => void patch({ nice_to_have_skills })}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <ChipList
          label="Locations"
          items={profile.locations}
          placeholder="Pune, Bengaluru, Remote…"
          onChange={(locations) => void patch({ locations })}
          testId="profile-locations"
        />
        <div className="space-y-1.5">
          <div className="text-xs font-medium text-content-muted">Work style</div>
          <select
            value={profile.remote_pref}
            onChange={(e) =>
              void patch({ remote_pref: e.target.value as JobProfileOut["remote_pref"] })
            }
            aria-label="Work style"
            className="w-full rounded-lg border border-border bg-surface-2 px-2 py-1.5 text-sm text-content outline-none focus-visible:border-brand"
          >
            {REMOTE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <div className="grid grid-cols-[1fr_5.5rem] gap-2 pt-1">
            <input
              type="number"
              inputMode="numeric"
              min={0}
              placeholder="Min salary"
              aria-label="Minimum salary"
              value={profile.min_salary ?? ""}
              onChange={(e) =>
                void patch({
                  min_salary: e.target.value === "" ? null : Number(e.target.value),
                })
              }
              className="w-full rounded-lg border border-border bg-surface-2 px-2 py-1.5 text-sm text-content outline-none focus-visible:border-brand"
            />
            <input
              aria-label="Currency"
              value={profile.currency}
              onChange={(e) => void patch({ currency: e.target.value })}
              className="w-full rounded-lg border border-border bg-surface-2 px-2 py-1.5 text-sm uppercase text-content outline-none focus-visible:border-brand"
            />
          </div>
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <ChipList
          label="Exclude companies"
          items={profile.exclude_companies}
          placeholder="Your current employer…"
          onChange={(exclude_companies) => void patch({ exclude_companies })}
        />
        <ChipList
          label="Exclude keywords"
          items={profile.exclude_keywords}
          placeholder="sales, intern…"
          onChange={(exclude_keywords) => void patch({ exclude_keywords })}
        />
      </div>

      {error && (
        <div className="text-sm text-reject-text" role="alert">
          {error}
        </div>
      )}

      <div className="flex items-center justify-between border-t border-border pt-3">
        <label className="flex items-center gap-2 text-xs text-content-muted">
          <input
            type="checkbox"
            checked={profile.is_active}
            onChange={(e) => void patch({ is_active: e.target.checked })}
            className="accent-brand"
          />
          Watch for new jobs (checked about every 30 min)
        </label>
        <div className="flex flex-col items-end gap-1">
          <Button
            disabled={busy || search.isPending}
            onClick={() =>
              search.mutate(undefined, {
                // 202 + run_id: the Jobs tab treats the returned run as its
                // live source of truth (queue contract, PART-04).
                onSuccess: (d) => nav.workspace(resumeId, "jobs", { state: { jobRunId: d.run_id } }),
              })
            }
          >
            <Search className="size-3.5" aria-hidden /> Find jobs
          </Button>
          {search.isError && (
            <p className="max-w-72 text-right text-[11px] text-destructive">
              {search.error instanceof ApiError && search.error.status === 429
                ? "One search a minute per profile — the nightly scheduler owns coverage."
                : (search.error as Error).message}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
