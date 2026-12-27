/**
 * The data of the leave planner: the rows of the door, and the samples of the first open. Pure: it imports only
 * `./leave`.
 *
 * The samples live here, never in the store. The screen shows them only while the app holds no person and no
 * leave of its own, and it keeps each change to a sample on the page.
 */
import { DEFAULT_ALLOWANCE, addDays, isWorkingDay, type Leave, type LeaveKind, type LeaveStatus, type Person } from "./leave";

/** A leave with the words that the list shows. */
export interface LeaveRow extends Leave {
  reason: string;
  decidedBy: string;
}

export interface PersonRow extends Person {
  email: string;
}

const str = (v: unknown): string => (typeof v === "string" ? v : "");
const linkOf = (v: unknown): string =>
  typeof v === "string" ? v : v && typeof v === "object" && typeof (v as { id?: unknown }).id === "string" ? (v as { id: string }).id : "";
const KINDS = new Set(["annual", "casual", "sick", "unpaid"]);
const STATES = new Set(["requested", "approved", "declined", "cancelled"]);

export function personOf(row: Record<string, unknown>): PersonRow {
  return {
    id: str(row.id),
    name: str(row.name),
    team: str(row.team),
    email: str(row.email),
    allowance: typeof row.allowance_days === "number" ? row.allowance_days : null,
  };
}

export function leaveOf(row: Record<string, unknown>): LeaveRow {
  return {
    id: str(row.id),
    person: linkOf(row.teammate),
    kind: (KINDS.has(str(row.kind)) ? row.kind : "annual") as LeaveKind,
    startsOn: str(row.starts_on).slice(0, 10),
    endsOn: str(row.ends_on).slice(0, 10),
    status: (STATES.has(str(row.status)) ? row.status : "requested") as LeaveStatus,
    reason: str(row.reason),
    decidedBy: str(row.decided_by),
  };
}

/** The data of a new request for the store. */
export function requestData(draft: { person: string; kind: LeaveKind; startsOn: string; endsOn: string; reason: string }) {
  const data: Record<string, unknown> = {
    teammate: { id: draft.person }, kind: draft.kind, starts_on: draft.startsOn, ends_on: draft.endsOn, status: "requested",
  };
  if (draft.reason.trim()) data.reason = draft.reason.trim();
  return data;
}

/** Is this leave the one that `data` asked for? `data` is the request of {@link requestData}, or null. */
export function isRequest(leave: LeaveRow, data: Record<string, unknown> | null): boolean {
  return data !== null && leave.status === "requested" && leave.person === (data.teammate as { id: string }).id
    && leave.kind === data.kind && leave.startsOn === data.starts_on && leave.endsOn === data.ends_on;
}

/** The data of a person for the store. An empty value is left out of a create, and cleared on an update. */
export function personData(p: { name: string; team: string; email: string; allowance: string }, update: boolean) {
  const n = Number(p.allowance);
  const data: Record<string, unknown> = {
    name: p.name.trim(),
    team: p.team.trim() || null,
    email: p.email.trim() || null,
    allowance_days: p.allowance.trim() && Number.isFinite(n) ? n : null,
  };
  if (!update) for (const k of Object.keys(data)) if (data[k] === null) delete data[k];
  return data;
}

// ── the samples of the first open ──────────────────────────────────────────────

export const SAMPLE_PREFIX = "sample-";

export function isSample(id: string): boolean {
  return id.startsWith(SAMPLE_PREFIX);
}

export const SAMPLE_PEOPLE: readonly PersonRow[] = [
  { id: "sample-asha", name: "Asha Nair", team: "Support", email: "asha@example.in", allowance: DEFAULT_ALLOWANCE },
  { id: "sample-ravi", name: "Ravi Kulkarni", team: "Support", email: "ravi@example.in", allowance: DEFAULT_ALLOWANCE },
  { id: "sample-meera", name: "Meera Iyer", team: "Sales", email: "meera@example.in", allowance: 21 },
  { id: "sample-imran", name: "Imran Sheikh", team: "Sales", email: "imran@example.in", allowance: 21 },
  { id: "sample-priya", name: "Priya Deshmukh", team: "Operations", email: "priya@example.in", allowance: 15 },
];

/** The first working day on or after `day`. */
function working(day: string): string {
  let d = day;
  while (!isWorkingDay(d)) d = addDays(d, 1);
  return d;
}

/**
 * The sample leave of the month of `today`, placed from its first working day, so the calendar of each month shows
 * a full picture: approved leave, two requests that wait, and one clash of the Support team.
 */
export function sampleLeave(today: string): LeaveRow[] {
  const first = working(`${today.slice(0, 7)}-01`);
  const at = (n: number) => working(addDays(first, n));
  const span = (start: string, days: number) => {
    let end = start;
    for (let left = days - 1; left > 0; left -= 1) end = working(addDays(end, 1));
    return end;
  };
  const row = (id: string, person: string, kind: LeaveKind, start: string, days: number, status: LeaveStatus, reason = "", decidedBy = ""): LeaveRow =>
    ({ id: `sample-${id}`, person: `sample-${person}`, kind, startsOn: start, endsOn: span(start, days), status, reason, decidedBy });
  return [
    row("l1", "asha", "annual", at(7), 3, "approved", "Family wedding in Kochi", "Sunil Rao"),
    row("l2", "ravi", "annual", at(9), 3, "requested", "Trip with the family"),
    row("l3", "meera", "casual", at(2), 1, "approved", "Bank work", "Sunil Rao"),
    row("l4", "imran", "sick", at(4), 2, "approved", "Fever", "Sunil Rao"),
    row("l5", "priya", "annual", at(15), 5, "requested", "Holiday in Goa"),
    row("l6", "meera", "annual", at(17), 2, "approved", "", "Sunil Rao"),
  ];
}
