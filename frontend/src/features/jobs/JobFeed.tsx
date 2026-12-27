import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { JobMatchOut } from "@/services";
import { cn } from "@/lib/utils";
import { JobCard } from "./JobCard";
import { JobDetailPanel } from "./JobDetailPanel";

/**
 * The scrollable match list + its LinkedIn-style CHIP-ROW (owner choice —
 * "Rail + identity chips" over a search banner, 2026-11-10) — PRESENTATIONAL:
 * the pane owns the one feed fetch (all statuses) and hands rows down, so
 * the detail panel resolves from the same array and switching tabs never
 * refetches.
 *
 * Keyboard flow (owner's "steal keyboard nav first"): ↑/↓ walk the visible
 * list, Enter opens the listing, Esc clears selection. The shortcut carries
 * no dependencies bigger than the pane's filtered `visible` array itself.
 */

type StatusTab = "new" | "shortlisted" | "dismissed";

const SCORE_STEPS = [0, 40, 60, 80] as const;
const REMOTE_OPTS = ["", "remote", "hybrid", "onsite"] as const;

/** Order LinkedIn shows level options; unknown levels append, discovery-free. */
const SENIORITY_ORDER = ["intern", "entry", "junior", "mid", "senior", "lead", "staff", "principal", "director"];

export function JobFeed({
  matches,
  selectedId,
  onSelect,
}: {
  matches: JobMatchOut[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
}) {
  const [tab, setTab] = useState<StatusTab>("new");
  const [minScore, setMinScore] = useState(0);
  const [locationNeedle, setLocationNeedle] = useState("");
  const [companyNeedle, setCompanyNeedle] = useState("");
  const [sourceNeedle, setSourceNeedle] = useState("");
  const [remoteNeedle, setRemoteNeedle] = useState("");
  const [seniorityNeedle, setSeniorityNeedle] = useState("");
  const [sort, setSort] = useState<"relevant" | "recent" | "company">("relevant");
  const listRef = useRef<HTMLDivElement>(null);

  const sources = useMemo(
    () => [...new Set(matches.map((m) => m.posting.source))].sort(),
    [matches],
  );
  const seniorities = useMemo(() => {
    const seen = [...new Set(matches.map((m) => m.seniority).filter(Boolean))];
    seen.sort(
      (a, b) =>
        (SENIORITY_ORDER.indexOf(a) === -1 ? 99 : SENIORITY_ORDER.indexOf(a)) -
        (SENIORITY_ORDER.indexOf(b) === -1 ? 99 : SENIORITY_ORDER.indexOf(b)),
    );
    return seen;
  }, [matches]);

  const tabRows = useMemo(() => matches.filter((m) => m.status === tab), [matches, tab]);
  const visible = useMemo(
    () =>
      tabRows.filter((m) => {
        // Dismissed rows ignore the score floor — "what did I reject" must
        // not hide behind a mistake the user already made.
        if (tab !== "dismissed" && m.score < minScore) return false;
        if (sourceNeedle && m.posting.source !== sourceNeedle) return false;
        if (
          locationNeedle &&
          !m.posting.location.toLowerCase().includes(locationNeedle.toLowerCase())
        )
          return false;
        if (
          companyNeedle &&
          !m.posting.company_name_raw.toLowerCase().includes(companyNeedle.toLowerCase())
        )
          return false;
        if (remoteNeedle && (m.posting.remote_type || "") !== remoteNeedle) return false;
        if (seniorityNeedle && m.seniority !== seniorityNeedle) return false;
        return true;
      }),
    [tabRows, tab, minScore, sourceNeedle, locationNeedle, companyNeedle, remoteNeedle, seniorityNeedle],
  );

  const counts = useMemo(() => {
    const c = { new: 0, shortlisted: 0, dismissed: 0 };
    // queued/applied rows (apply pipeline) have no tab yet; don't NaN a count.
    for (const m of matches) if (m.status in c) c[m.status] += 1;
    return c;
  }, [matches]);

  // Sort rides the filtered list: "relevant" keeps the server's score
  // order; "recent" is posting-age, unknowns last. Copy — never mutate the
  // pane's array by reference.
  const sorted = useMemo(() => {
    if (sort === "relevant") return visible;
    const rows = [...visible];
    if (sort === "recent")
      rows.sort((a, b) => {
        const ta = a.posting.posted_at ? Date.parse(a.posting.posted_at) : 0;
        const tb = b.posting.posted_at ? Date.parse(b.posting.posted_at) : 0;
        return tb - ta;
      });
    else
      rows.sort((a, b) =>
        a.posting.company_name_raw.localeCompare(b.posting.company_name_raw),
      );
    return rows;
  }, [visible, sort]);


  // Selection from outside (the header bell) and late-arriving rows: bring
  // the selected card into view. "nearest" is a no-op when it's visible.
  useEffect(() => {
    listRef.current
      ?.querySelector("[data-selected='true']")
      ?.scrollIntoView({ block: "nearest" });
  }, [selectedId, sorted]);
  // LinkedIn rail muscle memory: arrows walk it, Enter opens the listing,
  // Esc collapses the detail. Inputs/selects swallow their keys first
  // (they're where the focus is), so navigation never fights typing.
  const onKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (!sorted.length) return;
      let i = sorted.findIndex((m) => m.id === selectedId);
      // Scroll follows selection AFTER React paints the reselected card —
      // one rAF, driven by event context (react-purity bans layout reads
      // during render).
      const scrollSelectedIntoView = () =>
        requestAnimationFrame(() => {
          listRef.current
            ?.querySelector("[data-selected='true']")
            ?.scrollIntoView({ block: "nearest" });
        });
      if (e.key === "ArrowDown") {
        e.preventDefault();
        onSelect(sorted[(i + 1 + sorted.length) % sorted.length].id);
        scrollSelectedIntoView();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        i = i <= 0 ? 0 : i - 1;
        onSelect(sorted[i].id);
        scrollSelectedIntoView();
      } else if (e.key === "Enter" && i >= 0) {
        e.preventDefault();
        window.open(sorted[i].posting.apply_url || sorted[i].posting.url, "_blank", "noopener");
      } else if (e.key === "Escape") {
        onSelect(null);
      }
    },
    [sorted, selectedId, onSelect],
  );

  const selectChip =
    "rounded-full border border-line-soft bg-surface-1 px-3 py-1 text-xs text-content";

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      {/* status tabs stay; they own the set the chips filter */}
      <div className="flex rounded-md border border-line-soft">
        {(["new", "shortlisted", "dismissed"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={cn(
              "px-2.5 py-1 text-xs capitalize",
              tab === t
                ? "bg-surface-2 font-semibold text-content"
                : "text-content-muted hover:text-content",
            )}
          >
            {t}
            <span className="ml-1 tabular-nums text-content-muted">({counts[t]})</span>
          </button>
        ))}
      </div>

      {/* LinkedIn's chip row: pill selects, horizontally wrapped, no drawer. */}
      <div className="flex flex-wrap items-center gap-1.5">
        <input
          value={locationNeedle}
          onChange={(e) => setLocationNeedle(e.target.value)}
          placeholder="Location…"
          className="w-28 rounded-full border border-line-soft bg-surface-1 px-3 py-1 text-xs text-content placeholder:text-content-muted"
        />
        <input
          value={companyNeedle}
          onChange={(e) => setCompanyNeedle(e.target.value)}
          placeholder="Company…"
          className="w-28 rounded-full border border-line-soft bg-surface-1 px-3 py-1 text-xs text-content placeholder:text-content-muted"
        />
        {tab !== "dismissed" && (
          <select
            value={minScore}
            onChange={(e) => setMinScore(Number(e.target.value))}
            aria-label="Minimum score"
            className={selectChip}
          >
            {SCORE_STEPS.map((s) => (
              <option key={s} value={s}>
                {s === 0 ? "Score" : `Score ${s}+`}
              </option>
            ))}
          </select>
        )}
        <select
          value={remoteNeedle}
          onChange={(e) => setRemoteNeedle(e.target.value)}
          aria-label="Work mode"
          className={selectChip}
        >
          {REMOTE_OPTS.map((r) => (
            <option key={r} value={r}>
              {r === "" ? "Work mode" : r}
            </option>
          ))}
        </select>
        {seniorities.length > 1 && (
          <select
            value={seniorityNeedle}
            onChange={(e) => setSeniorityNeedle(e.target.value)}
            aria-label="Level"
            className={cn(selectChip, "capitalize")}
          >
            <option value="">Level</option>
            {seniorities.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        )}
        <select
          value={sort}
          onChange={(e) => setSort(e.target.value as typeof sort)}
          aria-label="Sort"
          className={selectChip}
        >
          <option value="relevant">Sort: best match</option>
          <option value="recent">Sort: newest</option>
          <option value="company">Sort: company A–Z</option>
        </select>
        {sources.length > 1 && (
          <select
            value={sourceNeedle}
            onChange={(e) => setSourceNeedle(e.target.value)}
            aria-label="Source"
            className={selectChip}
          >
            <option value="">Any source</option>
            {sources.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        )}
      </div>

      {/* the list — tabIndex so keys land even when focus sits in the rail */}
      <div
        ref={listRef}
        tabIndex={0}
        role="listbox"
        aria-label="Job matches"
        onKeyDown={onKeyDown}
        className="jobs-scroll min-h-0 flex-1 space-y-2 overflow-y-auto outline-none"
      >
        {sorted.length === 0 && (
          <p className="py-6 text-center text-xs text-content-muted">
            {tabRows.length
              ? "No matches pass these filters."
              : tab === "new"
                ? "Nothing yet — run a search above."
                : `Nothing ${tab} yet.`}
          </p>
        )}
        {sorted.map((m) => (
          <JobCard
            key={m.id}
            match={m}
            selected={m.id === selectedId}
            onSelect={() => onSelect(m.id === selectedId ? null : m.id)}
          />
        ))}
      </div>
    </div>
  );
}

/** The selected card expanded — kept as a sibling so the feed keeps its
 *  scroll instead of being replaced. Remount per match so a stale reason
 *  picker can't carry across rows. */
export function JobFeedDetail({
  matches,
  selectedId,
  onTailor,
}: {
  matches: JobMatchOut[];
  selectedId: string | null;
  onTailor?: (match: JobMatchOut) => void;
}) {
  const match = matches.find((m) => m.id === selectedId);
  if (!match) return null;
  return (
    <JobDetailPanel
      key={match.id}
      match={match}
      onTailor={onTailor ? () => onTailor(match) : undefined}
    />
  );
}
