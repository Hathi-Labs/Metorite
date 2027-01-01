/**
 * Projects · the history of one project, in words (WS-39 LOG-1, task 7213).
 *
 * Spec: `project-docs/specs/project_management_app.md` §3.8a.9 (the shape) and
 * §3.8a.10 (the screen). `GET /projects/nodes/{id}/history` sends the words of
 * each row, so this file only joins them: the person, the words, the channel
 * and the time. Pure: no React and no request.
 *
 * The page draws the line and the menu entry only while `GET /projects/tree`
 * says `history: true`. With `PROJECTS_HISTORY_ORGS` off the key is absent.
 *
 * Fence: `projectHistory.test.ts`.
 */

import { personDisplayName } from "@/lib/personName";

/** The one label of the history, on the line and in the row menu. */
export const HISTORY_LABEL = "History";
export const HISTORY_EMPTY = "No changes yet.";
export const HISTORY_FAILED = "The history did not load.";
export const NO_LEAD = "No lead";

/** The person of a row. `address` is an email, `agent:<name>` or `system`. */
export interface HistoryPerson {
  address: string;
  name: string | null;
}

/** Through what the person acted. Null is the app, and it says nothing. */
export type HistoryVia = "chat" | "agent" | "import" | "automation" | "direct";

export interface HistoryChange {
  label: string;
  old: string | null;
  new: string | null;
}

export interface HistoryRow {
  id: string;
  at: string;
  by: HistoryPerson | null;
  via: HistoryVia | null;
  text: string;
  changes: HistoryChange[];
}

export interface ProjectHistory {
  created_by: HistoryPerson | null;
  created_at: string | null;
  lead: HistoryPerson | null;
  rows: HistoryRow[];
  /** The `before` of the next page, or null on the last one. */
  next: string | null;
}

const VIA_WORDS: Record<HistoryVia, string> = {
  chat: "in chat",
  agent: "by an agent",
  import: "by an import",
  automation: "automatically",
  // Only the change log says it: a change with no server of ours (LOG-7).
  direct: "directly in the database",
};

/** The channel in words, or null for the app and for a word of a newer server. */
export function viaWords(via: string | null | undefined): string | null {
  return via && Object.hasOwn(VIA_WORDS, via) ? VIA_WORDS[via as HistoryVia] : null;
}

/** How a person reads: the name, else the left half of the address. */
export function historyName(person: HistoryPerson | null | undefined): string {
  if (!person) return "Someone";
  return personDisplayName(person.name, person.address.replace(/^agent:/, ""));
}

/** The words after the person: "Renamed the project" → "renamed the project". */
export function didWhat(text: string): string {
  return text ? text[0].toLowerCase() + text.slice(1) : "changed the project";
}

/** One side of a change. An empty side says so, because a gap reads as a fault. */
export function sideWords(value: string | null | undefined): string {
  return value ? value : "Empty";
}

function format(
  iso: string | null | undefined,
  now: Date,
  options: Intl.DateTimeFormatOptions,
  timeZone?: string,
): string | null {
  const at = iso ? new Date(iso) : null;
  if (!at || Number.isNaN(at.getTime())) return null;
  const zone = timeZone ? { timeZone } : {};
  const year = (d: Date) => new Intl.DateTimeFormat("en-GB", { year: "numeric", ...zone }).format(d);
  return new Intl.DateTimeFormat("en-GB", {
    ...options,
    ...(year(at) === year(now) ? {} : { year: "numeric" }),
    ...zone,
  }).format(at);
}

/** "3 November", or "3 November 2025" for another year. The reader's own day. */
export function historyDay(
  iso: string | null | undefined, now: Date = new Date(), timeZone?: string,
): string | null {
  return format(iso, now, { day: "numeric", month: "long" }, timeZone);
}

/** "3 November at 14:05", with the year when it is another one. */
export function historyTime(
  iso: string | null | undefined, now: Date = new Date(), timeZone?: string,
): string {
  const day = historyDay(iso, now, timeZone);
  if (!iso || !day) return "—";
  const clock = new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit", minute: "2-digit", ...(timeZone ? { timeZone } : {}),
  }).format(new Date(iso));
  return `${day} at ${clock}`;
}

/** The pages after the first one, and the cursor that they follow. */
export interface MorePages {
  after: string | null;
  rows: HistoryRow[];
  next: string | null;
}

/**
 * The rows on the screen, and the cursor of the next page.
 *
 * A new first page can hold newer rows. The older pages then no longer follow
 * it, and a row between them would be missing. So they go, and the reader
 * asks for them again.
 */
export function shownPages(
  first: ProjectHistory, more: MorePages | null,
): { rows: HistoryRow[]; next: string | null } {
  if (!more || more.after !== first.next) return { rows: first.rows, next: first.next };
  return { rows: [...first.rows, ...more.rows], next: more.next };
}
