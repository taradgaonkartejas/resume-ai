/**
 * What the header bell treats as already seen, per user, in localStorage.
 *
 *  - cursor: the server's `checked_at` when the user pressed "Mark all as
 *    seen"; the API only returns matches found after it.
 *  - opened: match ids the user opened since then (from the bell or the
 *    feed); the bell hides them and lowers its count.
 *
 * Pure module, no React. Writers bump a version and fire an event so every
 * mounted bell re-reads (useSyncExternalStore), and the `storage` event
 * carries changes from other tabs.
 */

const CURSOR_PREFIX = "resumeai.jobAlertsSeen.";
const OPENED_PREFIX = "resumeai.jobAlertsOpened.";
const CHANGED = "resumeai:job-alerts-seen";
const MAX_OPENED = 500;

let version = 0;

function bump(): void {
  version += 1;
  window.dispatchEvent(new Event(CHANGED));
}

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // private mode / blocked storage: nothing remembered
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    /* blocked storage: the bell just won't remember */
  }
}

export function readSeenCursor(userId: string | null): string | null {
  return userId ? read(CURSOR_PREFIX + userId) : null;
}

export function readOpened(userId: string | null): string[] {
  if (!userId) return [];
  try {
    const parsed: unknown = JSON.parse(read(OPENED_PREFIX + userId) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

/** "Mark all as seen": move the cursor; opened ids before it are moot. */
export function markAllSeen(userId: string, checkedAt: string): void {
  write(CURSOR_PREFIX + userId, checkedAt);
  write(OPENED_PREFIX + userId, null);
  bump();
}

export function markOpened(userId: string, matchId: string): void {
  const opened = readOpened(userId);
  if (opened.includes(matchId)) return;
  write(OPENED_PREFIX + userId, JSON.stringify([...opened, matchId].slice(-MAX_OPENED)));
  bump();
}

export function subscribeSeen(onChange: () => void): () => void {
  const onStorage = (e: StorageEvent) => {
    if (e.key?.startsWith(CURSOR_PREFIX) || e.key?.startsWith(OPENED_PREFIX)) {
      version += 1;
      onChange();
    }
  };
  window.addEventListener(CHANGED, onChange);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(CHANGED, onChange);
    window.removeEventListener("storage", onStorage);
  };
}

export function seenVersion(): number {
  return version;
}
