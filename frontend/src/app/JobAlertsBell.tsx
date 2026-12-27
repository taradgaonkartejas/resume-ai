import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Bell, BellRing, CheckCheck } from "lucide-react";
import { ApiError } from "@/api/client";
import { useJobAlerts } from "@/api/queries";
import { useNav } from "@/app/nav";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useAppState } from "@/lib/AppState";
import {
  markAllSeen,
  markOpened,
  readOpened,
  readSeenCursor,
  seenVersion,
  subscribeSeen,
} from "@/lib/jobAlertsSeen";
import type { JobAlertItemOut } from "@/services";

/**
 * Header bell for the new-job watcher (backend scheduler.py).
 *
 * Seen-state lives in lib/jobAlertsSeen: a "Mark all as seen" cursor (the
 * API only returns matches found after it) plus the ids the user has opened
 * since, from here or from the feed — those drop out of the list and the
 * count. Desktop notifications are opt-in and fire only when the server
 * count rises while the app is open — the first load never pops one.
 */

/** Fetched to hide opened ones and still have a full list to show. */
const FETCH_LIMIT = 50;
const SHOW = 10;

/** Plain function so the clock read stays out of the component body. */
function timeAgo(iso: string): string {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60_000));
  if (Number.isNaN(mins)) return "";
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.round(mins / 60);
  return hours < 24 ? `${hours}h ago` : `${Math.round(hours / 24)}d ago`;
}

function notificationsSupported(): boolean {
  return typeof window !== "undefined" && "Notification" in window;
}

export function JobAlertsBell() {
  const { activeUserId } = useAppState();
  const nav = useNav();
  // Re-render whenever seen-state changes (here, the feed, another tab);
  // the reads below are cheap localStorage gets.
  useSyncExternalStore(subscribeSeen, seenVersion);
  const since = readSeenCursor(activeUserId);
  const opened = new Set(readOpened(activeUserId));
  const { data, error } = useJobAlerts(activeUserId, since, FETCH_LIMIT);
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">(() =>
    notificationsSupported() ? Notification.permission : "unsupported",
  );

  const last = useRef<{ user: string | null; count: number } | null>(null);
  useEffect(() => {
    if (!data) return;
    const prev = last.current;
    last.current = { user: activeUserId, count: data.count };
    if (!prev || prev.user !== activeUserId || data.count <= prev.count) return;
    if (!notificationsSupported() || Notification.permission !== "granted") return;
    const fresh = data.count - prev.count;
    const top = data.items[0];
    new Notification(`${fresh} new matching job${fresh === 1 ? "" : "s"}`, {
      body: top ? `${top.title} · ${top.company} (score ${top.score})` : undefined,
      tag: "resumeai-job-alerts",
    });
  }, [data, activeUserId]);

  // Feature disabled on this deployment → the bell does not exist.
  if (error instanceof ApiError && error.status === 404) return null;

  const fetched = data?.items ?? [];
  const unopened = fetched.filter((i) => !opened.has(i.match_id));
  // Opened ones can only be among what was fetched (the bell shows a subset
  // of it), so subtracting them from the server total is exact.
  const count = Math.max(0, (data?.count ?? 0) - (fetched.length - unopened.length));
  const items = unopened.slice(0, SHOW);

  function markSeen() {
    if (!activeUserId || !data) return;
    markAllSeen(activeUserId, data.checked_at);
  }

  function enableDesktopAlerts() {
    if (!notificationsSupported()) return;
    void Notification.requestPermission().then(setPermission);
  }

  function open(item: JobAlertItemOut) {
    if (activeUserId) markOpened(activeUserId, item.match_id);
    // The Jobs screen opens it by posting (it shows each job once, through
    // its best resume); the URL alone can't select a job.
    nav.jobs({ state: { openMatch: { matchId: item.match_id, postingId: item.posting_id } } });
  }

  const label = count
    ? `${count} new matching job${count === 1 ? "" : "s"}`
    : "No new matching jobs";

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={label}
        title={label}
        className="relative grid size-9 place-items-center rounded-md text-content hover:bg-surface-2"
      >
        {count ? (
          <BellRing className="size-4" aria-hidden />
        ) : (
          <Bell className="size-4" aria-hidden />
        )}
        {count > 0 && (
          <span className="absolute right-0.5 top-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-brand px-1 text-[10px] font-bold leading-none text-on-brand">
            {count > 99 ? "99+" : count}
          </span>
        )}
      </DropdownMenuTrigger>

      <DropdownMenuContent align="end" className="w-80">
        <DropdownMenuGroup>
          <DropdownMenuLabel>
            New matching jobs{data ? ` · score ≥ ${data.min_score}` : ""}
          </DropdownMenuLabel>
          {items.length === 0 && (
            <p className="px-1.5 pb-2 pt-1 text-xs text-content-muted">
              Nothing new yet. Profiles with “Watch for new jobs” on are checked about every
              30 minutes.
            </p>
          )}
          {items.map((item) => (
            <DropdownMenuItem
              key={item.match_id}
              onClick={() => open(item)}
              className="flex-col items-start gap-0.5 py-1.5"
            >
              <span className="flex w-full items-center gap-2">
                <span className="truncate font-medium">{item.title}</span>
                <span className="ml-auto shrink-0 text-xs font-semibold tabular-nums text-brand-text">
                  {item.score}
                </span>
              </span>
              <span className="w-full truncate text-xs text-content-muted">
                {item.company}
                {item.location ? ` · ${item.location}` : ""} · {timeAgo(item.found_at)}
              </span>
            </DropdownMenuItem>
          ))}
          {count > items.length && (
            <p className="px-1.5 py-1 text-xs text-content-muted">
              +{count - items.length} more in the Jobs tab
            </p>
          )}
        </DropdownMenuGroup>

        {(count > 0 || permission === "default") && <DropdownMenuSeparator />}
        {count > 0 && (
          <DropdownMenuItem onClick={markSeen}>
            <CheckCheck aria-hidden /> Mark all as seen
          </DropdownMenuItem>
        )}
        {permission === "default" && (
          <DropdownMenuItem onClick={enableDesktopAlerts}>
            <BellRing aria-hidden /> Enable desktop notifications
          </DropdownMenuItem>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
