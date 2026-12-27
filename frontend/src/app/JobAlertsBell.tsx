import { useEffect, useRef, useState } from "react";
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
import type { JobAlertItemOut } from "@/services";

/**
 * Header bell for the new-job watcher (backend scheduler.py).
 *
 * "Seen" is a per-user cursor in localStorage: the server's `checked_at`
 * at the moment the user pressed "Mark all as seen". The API returns only
 * matches found after it, so the bell counts what is genuinely new. Desktop
 * notifications are opt-in and fire only when the count rises while the
 * app is open — the first load never pops one.
 */

const SEEN_KEY_PREFIX = "resumeai.jobAlertsSeen.";

function readSeen(userId: string | null): string | null {
  if (!userId) return null;
  try {
    return localStorage.getItem(SEEN_KEY_PREFIX + userId);
  } catch {
    return null;
  }
}

function writeSeen(userId: string, iso: string): void {
  try {
    localStorage.setItem(SEEN_KEY_PREFIX + userId, iso);
  } catch {
    /* private mode / blocked storage: the bell just won't remember */
  }
}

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
  // Cursor per user, seeded lazily from storage so a persona switch never
  // needs a setState-in-effect.
  const [seenByUser, setSeenByUser] = useState<Record<string, string | null>>({});
  const since =
    activeUserId && activeUserId in seenByUser
      ? seenByUser[activeUserId]
      : readSeen(activeUserId);
  const { data, error } = useJobAlerts(activeUserId, since);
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

  const count = data?.count ?? 0;
  const items = data?.items ?? [];

  function markSeen() {
    if (!activeUserId || !data) return;
    writeSeen(activeUserId, data.checked_at);
    setSeenByUser((m) => ({ ...m, [activeUserId]: data.checked_at }));
  }

  function enableDesktopAlerts() {
    if (!notificationsSupported()) return;
    void Notification.requestPermission().then(setPermission);
  }

  function open(item: JobAlertItemOut) {
    if (item.resume_id) nav.workspace(item.resume_id, "jobs");
    else window.open(item.url, "_blank", "noopener");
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
