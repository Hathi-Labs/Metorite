// Small presentation helpers for the My Tasks UI.

import { isOverdue as overdue } from "@/lib/taskCard";

import { Disposition, Energy, MyTask, ProviderKind, Source } from "./types";
import { DISPOSITION_ACTS, DISPOSITION_WORDS, type TaskPlace, VIEW_TITLES, dispositionWord } from "./viewTitles";

// `relativeTime`, `durationLabel` and `initials` now live in `@/lib/taskCard`,
// which /projects draws its cards from too (WS-27s) — one definition of "2d
// ago" and one of what an avatar's letters are, so the two surfaces a member
// moves between hour to hour cannot describe the same task differently.
// Re-exported rather than moved at every call site: seventeen files import
// them from here, and a rename that touches seventeen files to change nothing
// is a diff nobody can review.
export { dueLabel, durationLabel, initials, relativeTime } from "@/lib/taskCard";

/** True if a hard-date item is overdue. */
export function isOverdue(item: MyTask, nowMs = Date.now()): boolean {
  return overdue(item.dueAt, item.completedAt, nowMs);
}

/** Milliseconds elapsed since an ISO timestamp (wall-clock now). */
export function msSince(iso: string, nowMs = Date.now()): number {
  return nowMs - new Date(iso).getTime();
}

function startOfDay(ms: number): number {
  const d = new Date(ms);
  d.setHours(0, 0, 0, 0);
  return d.getTime();
}

export type DateBucketKey = "today" | "yesterday" | "week" | "older";

/** Which capture-date bucket an item falls into (for date filtering/grouping). */
export function dateBucket(
  iso: string,
  nowMs = Date.now(),
): { key: DateBucketKey; label: string } {
  const days = Math.round(
    (startOfDay(nowMs) - startOfDay(new Date(iso).getTime())) / 86_400_000,
  );
  if (days <= 0) return { key: "today", label: "Today" };
  if (days === 1) return { key: "yesterday", label: "Yesterday" };
  if (days < 7) return { key: "week", label: "Earlier this week" };
  return { key: "older", label: "Older" };
}

/** True if an item belongs in the Calendar view (date-specific actions). */
export function isCalendarItem(item: MyTask): boolean {
  return !!item.isHardDate && !!item.dueAt;
}

/** The state of a task, for a chip or a label. */
export const DISPOSITION_LABEL: Record<Disposition, string> = {
  INBOX: DISPOSITION_WORDS.INBOX,
  NEXT: DISPOSITION_WORDS.NEXT,
  WAITING: DISPOSITION_WORDS.WAITING,
  SOMEDAY: DISPOSITION_WORDS.SOMEDAY,
  PROJECT: "Project",
  REFERENCE: DISPOSITION_WORDS.REFERENCE,
  DONE: "Done",
  TRASH: DISPOSITION_WORDS.TRASH,
};

/** The same lists as acts, for a menu that the member picks from. */
export const DISPOSITION_ACT_LABEL: Record<Disposition, string> = {
  ...DISPOSITION_LABEL,
  ...DISPOSITION_ACTS,
};

/**
 * The task detail's header chip (D79). The chip is MY list for this task, not
 * the task's status: the status is the Status control in the body, and it is
 * shared with the board. "My list: Next action" says which is which, where a
 * bare "NEXT ACTION" beside a Status of "In review" read as a second status.
 */
export function myListLabel(disposition: Disposition, place: TaskPlace = "unknown"): string {
  const word = disposition === "TRASH" ? dispositionWord(disposition, place) : DISPOSITION_LABEL[disposition];
  return `My list: ${word}`;
}

export const ENERGY_LABEL: Record<Energy, string> = {
  low: "Low energy",
  medium: "Medium energy",
  high: "High energy",
};

/** A short, capability-free label + dot-tone for the source/provider badge. */
export function sourceBadge(source: Source, provider?: ProviderKind): {
  label: string;
  tone: "local" | "synced";
} {
  if (source === "LOCAL") return { label: "Local", tone: "local" };
  const label =
    provider && provider !== "local"
      ? provider.charAt(0).toUpperCase() + provider.slice(1)
      : "Synced";
  return { label, tone: "synced" };
}

/** ClickUp's API returns status names lower-cased ("to do", "in progress");
 *  its UI shows them title-cased. Present them the way the tool does — capitalize
 *  each word's first letter, leaving the rest untouched (so an already-cased or
 *  ALL-CAPS acronym is preserved). Display only; the raw value is kept for
 *  matching and back-sync. */
export function formatStatus(status?: string): string {
  if (!status) return "";
  return status.replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Quick snooze/defer targets for the tickler, relative to now. */
export function snoozeOptions(nowMs = Date.now()): { label: string; iso: string }[] {
  const at = (d: Date, h = 9) => {
    d.setHours(h, 0, 0, 0);
    return d.toISOString();
  };
  const tomorrow = new Date(nowMs);
  tomorrow.setDate(tomorrow.getDate() + 1);
  const weekend = new Date(nowMs);
  weekend.setDate(weekend.getDate() + ((6 - weekend.getDay() + 7) % 7 || 7)); // next Saturday
  const nextWeek = new Date(nowMs);
  nextWeek.setDate(nextWeek.getDate() + 7);
  return [
    { label: "Tomorrow", iso: at(tomorrow) },
    { label: "This weekend", iso: at(weekend) },
    { label: "Next week", iso: at(nextWeek) },
  ];
}

/** The calendar date ("YYYY-MM-DD") of an instant in an IANA zone, or in
 *  this browser's own zone when none is given. F5: the gateway computes the
 *  same date from the zone the member stores (`personal.local_date`). */
export function localDate(nowMs: number, timeZone?: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date(nowMs));
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}

/** The member's own IANA zone, as this browser knows it. Stored in
 *  `user_settings.timezone` so the gateway reads "today" the same way. */
export function browserTimeZone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}

/** True if a deferred item is still tickled (resurface date in the future).
 *
 *  D77 — the work's shared START date tickles it too, the same way the
 *  gateway's `DEFERRED_CLAUSE` does: the task waits for the later of my own
 *  `deferUntil` and the team's `startDate`. `startDate` is a DATE, so it
 *  opens on that day in the member's zone — a task starting today is in
 *  today's list. F5: the gateway binds the same member date as `:today`.
 *  `timeZone` is for tests; the app uses the browser's own zone. */
export function isTickled(
  item: { deferUntil?: string; startDate?: string },
  nowMs = Date.now(),
  timeZone?: string,
): boolean {
  if (item.deferUntil && new Date(item.deferUntil).getTime() > nowMs) return true;
  if (item.startDate) {
    const start = item.startDate.slice(0, 10);
    if (/^\d{4}-\d{2}-\d{2}$/.test(start) && start > localDate(nowMs, timeZone)) return true;
  }
  return false;
}

/** When a tickled item comes back: the LATER of my defer and the shared
 *  start date (D77), as an ISO instant. `undefined` when neither is set. */
export function resurfacesAt(item: { deferUntil?: string; startDate?: string }): string | undefined {
  const times: number[] = [];
  if (item.deferUntil) times.push(new Date(item.deferUntil).getTime());
  if (item.startDate) {
    const [y, m, d] = item.startDate.slice(0, 10).split("-").map(Number);
    if (y && m && d) times.push(new Date(y, m - 1, d).getTime());
  }
  const valid = times.filter((t) => !Number.isNaN(t));
  return valid.length ? new Date(Math.max(...valid)).toISOString() : undefined;
}

/** A short "where it already lives" label for a duplicate/similar match — the
 *  feedback the user needs to decide keep/create/skip. Combines WHAT the match
 *  is (its GTD disposition) with WHERE it lives (local vs a PM tool / ClickUp).
 *  e.g. "a Next action on ClickUp", "in To sort". */
export function matchWhere(disposition?: string, source?: string): string {
  const onClickUp = !!source && source !== "LOCAL";
  const kind =
    disposition === "INBOX" ? `in ${VIEW_TITLES.inbox}`
      : disposition === "NEXT" ? "a Next action"
      : disposition === "WAITING" ? `in ${VIEW_TITLES.waiting}`
      : disposition === "SOMEDAY" ? `in ${VIEW_TITLES.someday}`
      : disposition === "PROJECT" ? "a Project"
      : disposition === "REFERENCE" ? "kept as a note"
      : "in your list";
  // "in To sort" already reads oddly with "on ClickUp"; only append the
  // location for the disposition phrases that take it cleanly.
  if (!onClickUp) return kind;
  return kind.startsWith("in ") ? `${kind} (on ClickUp)` : `${kind} on ClickUp`;
}

/** A lightweight, local date-phrase detector — the seam where an AI capture
 *  parser will later suggest a defer/due date. Suggestion only; never acts. */
export function detectDateHint(title: string): string | null {
  const t = title.toLowerCase();
  const words = [
    "today",
    "tomorrow",
    "tonight",
    "this weekend",
    "next week",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
  ];
  const hit = words.find((w) => t.includes(w));
  return hit ?? null;
}

/** Deep link to the source email of an email-origin item (the email app
 *  reads ?account= at hydrate and ?email= on mount). */
export function originEmailHref(origin?: {
  kind: string;
  accountId?: string;
  emailId?: string;
}): string | null {
  if (!origin || origin.kind !== "email" || !origin.emailId) return null;
  const params = new URLSearchParams();
  if (origin.accountId) params.set("account", origin.accountId);
  params.set("email", origin.emailId);
  return `/email?${params.toString()}`;
}

/**
 * "2:05 PM" — the product's one clock format.
 *
 * ⚠️ Promoted here 2026-08-24 (D54, board WS-39 S2). It lived in the calendar's
 * `shared.ts`, and `FocusMode` — which `AppShell` mounts GLOBALLY, so it is not
 * a Tasks-only component — imported it across the app boundary. When Calendar
 * became its own app that import pointed the wrong way: Tasks may not depend on
 * Calendar (`calendarBoundary.test.ts` is the fence).
 *
 * It lands in `tasks/lib` rather than a new `src/lib` module because this is
 * already the shared formatter module both surfaces consume (`durationLabel` is
 * right above). When S3a re-points the store, this whole directory moves with
 * it — one move, not two.
 */
export const fmtClock = (d: Date) =>
  d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
