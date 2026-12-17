/**
 * The rules of team leave. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * A day is a `yyyy-mm-dd` text. Text days compare in date order and carry no time zone, so a leave never moves
 * by a day for a person in another zone.
 *
 * - A leave counts WORKING days: each day from the first day to the last day, both included, that is not a
 *   weekend day. The weekend is Saturday and Sunday (`WEEKEND`).
 * - A balance is for one calendar year. Only the kinds that `counts` marks use the allowance.
 * - A clash is a working day on which two or more people of one team are away, or asked to be.
 */

export type LeaveKind = "annual" | "casual" | "sick" | "unpaid";
export type LeaveStatus = "requested" | "approved" | "declined" | "cancelled";

/** The kinds of leave. `counts` is true for a kind that uses the yearly allowance. */
export const KINDS: readonly { id: LeaveKind; label: string; counts: boolean }[] = [
  { id: "annual", label: "Annual leave", counts: true },
  { id: "casual", label: "Casual leave", counts: true },
  { id: "sick", label: "Sick leave", counts: false },
  { id: "unpaid", label: "Unpaid leave", counts: false },
];

/** The states of a leave. Only a requested or approved leave keeps a person away. */
export const STATUSES: readonly { id: LeaveStatus; label: string; badge: "warning" | "success" | "secondary" | "destructive" }[] = [
  { id: "requested", label: "Waiting for a decision", badge: "warning" },
  { id: "approved", label: "Approved", badge: "success" },
  { id: "declined", label: "Declined", badge: "destructive" },
  { id: "cancelled", label: "Cancelled", badge: "secondary" },
];

/** The days of the week that are not working days: 0 is Sunday, 6 is Saturday. */
export const WEEKEND: readonly number[] = [0, 6];
/** The longest leave that the planner counts, in calendar days. A longer range is a typing mistake. */
export const MAX_SPAN_DAYS = 366;
/** The allowance of a new person, in working days a year. */
export const DEFAULT_ALLOWANCE = 18;

export interface Leave {
  id: string;
  /** The id of the person. */
  person: string;
  kind: LeaveKind;
  startsOn: string;
  endsOn: string;
  status: LeaveStatus;
}

export interface Person {
  id: string;
  name: string;
  team?: string;
  allowance?: number | null;
}

export function kindOf(value: unknown) {
  return KINDS.find((k) => k.id === value) ?? KINDS[0];
}

export function statusOf(value: unknown) {
  return STATUSES.find((s) => s.id === value) ?? STATUSES[0];
}

/** True for a leave that keeps a person away: requested or approved. */
export function isActive(leave: Pick<Leave, "status">): boolean {
  return leave.status === "requested" || leave.status === "approved";
}

const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** True for a real calendar day in the `yyyy-mm-dd` shape. */
export function isDay(value: unknown): value is string {
  if (typeof value !== "string" || !DAY.test(value)) return false;
  const [y, m, d] = value.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  return date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d;
}

function utc(day: string): Date {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

function text(date: Date): string {
  return date.toISOString().slice(0, 10);
}

/** The day `n` days after `day`. */
export function addDays(day: string, n: number): string {
  const date = utc(day);
  date.setUTCDate(date.getUTCDate() + n);
  return text(date);
}

/** The day of the week of `day`: 0 is Sunday. */
export function weekday(day: string): number {
  return utc(day).getUTCDay();
}

export function isWorkingDay(day: string, weekend: readonly number[] = WEEKEND): boolean {
  return !weekend.includes(weekday(day));
}

/** Each day from `start` to `end`, both included. Empty when a day is not real, when `end` is before `start`,
 * or when the span is longer than `MAX_SPAN_DAYS`. */
export function eachDay(start: string, end: string): string[] {
  if (!isDay(start) || !isDay(end) || end < start) return [];
  const out: string[] = [];
  for (let day = start; day <= end && out.length < MAX_SPAN_DAYS + 1; day = addDays(day, 1)) out.push(day);
  return out.length > MAX_SPAN_DAYS ? [] : out;
}

/** The working days from `start` to `end`, both included. */
export function workingDays(start: string, end: string, weekend: readonly number[] = WEEKEND): string[] {
  return eachDay(start, end).filter((d) => isWorkingDay(d, weekend));
}

/** True when two ranges share at least one calendar day. */
export function overlaps(a: { startsOn: string; endsOn: string }, b: { startsOn: string; endsOn: string }): boolean {
  return a.startsOn <= b.endsOn && b.startsOn <= a.endsOn;
}

export interface Balance {
  /** Working days a year. */
  allowance: number;
  /** Approved days up to and including today. */
  taken: number;
  /** Approved days after today. */
  booked: number;
  /** Requested days that wait for a decision. */
  waiting: number;
  /** The allowance less what is taken and booked. Below 0 means over the allowance. */
  left: number;
}

/** The balance of one person for one calendar year. A leave that crosses the new year counts each day in its own year. */
export function balanceOf(person: Person, leaves: readonly Leave[], year: number, today: string): Balance {
  const allowance = Math.max(0, typeof person.allowance === "number" && Number.isFinite(person.allowance) ? person.allowance : 0);
  let taken = 0;
  let booked = 0;
  let waiting = 0;
  for (const leave of leaves) {
    if (leave.person !== person.id || !kindOf(leave.kind).counts || !isActive(leave)) continue;
    for (const day of workingDays(leave.startsOn, leave.endsOn)) {
      if (Number(day.slice(0, 4)) !== year) continue;
      if (leave.status === "requested") waiting += 1;
      else if (day <= today) taken += 1;
      else booked += 1;
    }
  }
  return { allowance, taken, booked, waiting, left: allowance - taken - booked };
}

export interface Clash {
  day: string;
  team: string;
  /** The ids of the people of the team who are away, or asked to be, in the order of `people`. */
  people: string[];
}

/** The team of a person. A person with no team is a team of one, so they never clash with anyone. */
function teamOf(person: Person | undefined): string | null {
  const team = person?.team?.trim();
  return team ? team.toLowerCase() : null;
}

/** Each working day from `from` to `to` on which two or more people of one team are away, or asked to be. */
export function clashes(leaves: readonly Leave[], people: readonly Person[], from: string, to: string): Clash[] {
  const byId = new Map(people.map((p) => [p.id, p]));
  const order = new Map(people.map((p, i) => [p.id, i]));
  const out: Clash[] = [];
  const active = leaves.filter((l) => isActive(l) && overlaps(l, { startsOn: from, endsOn: to }));
  for (const day of workingDays(from, to)) {
    const teams = new Map<string, Set<string>>();
    for (const leave of active) {
      if (day < leave.startsOn || day > leave.endsOn) continue;
      const team = teamOf(byId.get(leave.person));
      if (!team) continue;
      const set = teams.get(team) ?? new Set<string>();
      set.add(leave.person);
      teams.set(team, set);
    }
    for (const [team, ids] of teams) {
      if (ids.size < 2) continue;
      const name = byId.get([...ids][0])?.team?.trim() ?? team;
      out.push({ day, team: name, people: [...ids].sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0)) });
    }
  }
  return out;
}

/** The other people of the same team who are away, or asked to be, on a working day of `leave`. */
export function clashesWith(leave: Leave, leaves: readonly Leave[], people: readonly Person[]): { person: string; days: number }[] {
  const team = teamOf(people.find((p) => p.id === leave.person));
  if (!team) return [];
  const days = new Set(workingDays(leave.startsOn, leave.endsOn));
  const count = new Map<string, number>();
  for (const other of leaves) {
    if (other.id === leave.id || other.person === leave.person || !isActive(other) || !overlaps(other, leave)) continue;
    if (teamOf(people.find((p) => p.id === other.person)) !== team) continue;
    const shared = workingDays(other.startsOn, other.endsOn).filter((d) => days.has(d)).length;
    if (shared > 0) count.set(other.person, Math.max(count.get(other.person) ?? 0, shared));
  }
  return [...count].map(([person, n]) => ({ person, days: n }));
}

/** What stops a request from being sent, in the words the form shows. An empty list means it can go. */
export function requestProblems(
  draft: { person?: string; startsOn?: string; endsOn?: string },
  leaves: readonly Leave[],
): string[] {
  const out: string[] = [];
  if (!draft.person) out.push("Choose the person.");
  if (!isDay(draft.startsOn)) out.push("Choose the first day.");
  if (!isDay(draft.endsOn)) out.push("Choose the last day.");
  if (out.length) return out;
  const start = draft.startsOn as string;
  const end = draft.endsOn as string;
  if (end < start) return ["The last day is before the first day."];
  if (eachDay(start, end).length === 0) return [`A leave is at most ${MAX_SPAN_DAYS} days.`];
  if (workingDays(start, end).length === 0) return ["These dates hold no working day."];
  const own = leaves.find((l) => l.person === draft.person && isActive(l) && overlaps(l, { startsOn: start, endsOn: end }));
  if (own) out.push(`This person already has leave from ${rangeText(own.startsOn, own.endsOn)}.`);
  return out;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** A month and its year: December 2026. `month` is 0 for January. */
export function monthTitle(year: number, month: number): string {
  return `${MONTH_NAMES[month]} ${year}`;
}

/** Each day of a month. `month` is 0 for January. */
export function monthDays(year: number, month: number): string[] {
  const first = text(new Date(Date.UTC(year, month, 1)));
  const last = text(new Date(Date.UTC(year, month + 1, 0)));
  return eachDay(first, last);
}

/** One day as a person reads it in India and in the US alike: 14 Dec 2026. */
export function dayText(day: string): string {
  if (!isDay(day)) return "";
  const [y, m, d] = day.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** A range of days: "14 Dec 2026", "14 to 16 Dec 2026", "30 Dec 2026 to 2 Jan 2027". */
export function rangeText(start: string, end: string): string {
  if (!isDay(start) || !isDay(end)) return "";
  if (start === end) return dayText(start);
  const [y1, m1, d1] = start.split("-").map(Number);
  const [y2, m2] = end.split("-").map(Number);
  if (y1 !== y2) return `${dayText(start)} to ${dayText(end)}`;
  if (m1 !== m2) return `${d1} ${MONTHS[m1 - 1]} to ${dayText(end)}`;
  return `${d1} to ${dayText(end)}`;
}

/** "1 working day", "3 working days". */
export function daysText(n: number): string {
  return `${n} working day${n === 1 ? "" : "s"}`;
}
