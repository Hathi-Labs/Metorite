/**
 * Projects · deleted work, in words (WS-39 LOG-7, task 7219).
 *
 * Spec: `project-docs/specs/project_management_app.md` §3.8a.9 (the shapes) and
 * §3.8a.10 (the screen). `GET /projects/deleted` and `GET /projects/deleted/
 * {kind}/{id}` send the words. This file builds the query and joins the words.
 * Pure: no React and no request.
 *
 * The section shows only while `GET /projects/tree` says `deleted_lookup: true`.
 * With `PROJECTS_DELETED_LOOKUP_ORGS` off the key is absent.
 *
 * Fence: `deletedWork.test.ts`.
 */

import { historyDay, historyName, type HistoryPerson, type HistoryRow, historyTime, viaWords } from "./projectHistory";

export const DELETED_LABEL = "Deleted work";
export const DELETED_HINT = "Entries stay for one year. Private work is never shown here.";
/** The same words as the 403 of the route. */
export const DELETED_ADMIN_ONLY = "Only an admin can look up deleted work.";
export const DELETED_EMPTY = "No deleted projects or tasks.";
export const DELETED_NO_MATCH = "Nothing matches these filters.";
export const DELETED_FAILED = "The deleted work did not load.";

export type DeletedKind = "project" | "task";

export interface DeletedRow {
  kind: DeletedKind;
  id: string;
  name: string;
  /** The human id, "#123". Null for a project. */
  ref: string | null;
  project_name: string | null;
  deleted_at: string;
  deleted_by: HistoryPerson | null;
  /** The person for whom an agent acted. */
  on_behalf_of: HistoryPerson | null;
  /** `app`, or a word that `viaWords` reads. */
  channel: string;
  /** A project: how many tasks of its own went with it. */
  tasks?: number;
  /** A task: the project that went with it. */
  deleted_with?: string | null;
}

export interface DeletedPage {
  rows: DeletedRow[];
  next: string | null;
}

export interface DeletedChange {
  at: string;
  by: HistoryPerson | null;
  on_behalf_of: HistoryPerson | null;
  channel: string;
  text: string;
  changes: HistoryRow["changes"];
}

export interface DeletedItem extends DeletedRow {
  fields: { label: string; value: string }[];
  changes: DeletedChange[];
  next: string | null;
}

export interface DeletedFilters {
  q: string;
  kind: "" | DeletedKind;
  /** The address of the person, or "". */
  by: string;
  /** Days of the reader, `YYYY-MM-DD`. Both are in the range. */
  from: string;
  to: string;
}

export const NO_FILTERS: DeletedFilters = { q: "", kind: "", by: "", from: "", to: "" };

/** The start of a day of the reader, `plus` days later. Null for a half-typed date. */
function dayStart(day: string, plus = 0): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!m) return null;
  const at = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + plus);
  return Number.isNaN(at.getTime()) || Number(m[1]) < 1900 ? null : at.toISOString();
}

/** The query of one page. The route leaves `until` out of the range, so the last
 *  day goes as the start of the day after it. */
export function deletedQuery(filters: DeletedFilters, before?: string | null): string {
  const params = new URLSearchParams();
  const put = (key: string, value: string | null) => {
    if (value) params.set(key, value);
  };
  put("q", filters.q.trim());
  put("kind", filters.kind);
  put("by", filters.by);
  put("since", dayStart(filters.from));
  put("until", dayStart(filters.to, 1));
  put("before", before ?? null);
  const query = params.toString();
  return query ? `?${query}` : "";
}

/** How many filters are on, without the search words. The phone button counts them. */
export function filterCount(filters: DeletedFilters): number {
  return [filters.kind, filters.by, filters.from || filters.to].filter(Boolean).length;
}

/** "Deleted by Priya for Sam · 3 November at 14:05 · by an agent · with 3 tasks". */
export function deletedLine(row: DeletedRow, now: Date = new Date(), timeZone?: string): string {
  const for_ = row.on_behalf_of ? ` for ${historyName(row.on_behalf_of)}` : "";
  const tasks = row.tasks ?? 0;
  return [
    `Deleted by ${historyName(row.deleted_by)}${for_}`,
    historyTime(row.deleted_at, now, timeZone),
    viaWords(row.channel),
    row.kind === "project" && tasks > 0 ? `with ${tasks} ${tasks === 1 ? "task" : "tasks"}` : null,
    row.deleted_with ? "with its project" : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** The labels whose value is a time or a day. The route sends them as the store holds them. */
const TIMES = new Set(["Due date", "Start date", "Completed", "Created"]);

/** One value as a person reads it. Only a field of time changes, so a title that
 *  looks like a date stays as somebody typed it. A day has no hour. */
export function valueWords(label: string, value: string, now: Date = new Date(), timeZone?: string): string {
  if (!TIMES.has(label)) return value;
  // A plain day is the same day for each reader, so the zone of the reader is out.
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return historyDay(value, now, "UTC") ?? value;
  if (Number.isNaN(Date.parse(value))) return value;
  // The due date is a day on each task. The store holds it as noon of that day.
  if (label === "Due date") return historyDay(value, now, timeZone) ?? value;
  return historyTime(value, now, timeZone);
}

/** The name of a row. A name can be empty in an old row. */
export function deletedName(row: Pick<DeletedRow, "name" | "kind">): string {
  return row.name.trim() || `A ${row.kind} with no name`;
}

/** The changes as rows of the history list, so both screens draw one row. */
export function asHistoryRows(changes: readonly DeletedChange[]): HistoryRow[] {
  return changes.map((change, i) => ({
    id: String(i),
    at: change.at,
    by: change.by,
    via: viaWords(change.channel) ? (change.channel as HistoryRow["via"]) : null,
    text: change.on_behalf_of ? `${change.text} for ${historyName(change.on_behalf_of)}` : change.text,
    changes: change.changes.map((c) => ({
      label: c.label,
      old: c.old && valueWords(c.label, c.old),
      new: c.new && valueWords(c.label, c.new),
    })),
  }));
}
