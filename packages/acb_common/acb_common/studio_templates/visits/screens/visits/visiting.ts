/**
 * The rules of a field visit. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * A visit has one status. It goes from planned to on the way, on site and done. An engineer can skip "on the way". A visit
 * that did not happen is missed or cancelled, with a reason, and it can be planned again. The store holds the same order.
 *
 * Each time in the store is one moment in UTC. Each day, week and "today" here is the day of the member who looks.
 */

export type Status = "planned" | "on the way" | "on site" | "done" | "missed" | "cancelled";
/** What one line of the history says. */
export type LineKind = "planned" | "plan changed" | "planned again" | "on the way" | "on site" | "draft saved" | "done" | "missed" | "cancelled" | "report corrected";

/** A variant of the kit `Badge`. */
export type BadgeTone = "default" | "secondary" | "outline" | "destructive" | "success" | "warning";

export const STATUSES: readonly { id: Status; label: string; badge: BadgeTone }[] = [
  { id: "planned", label: "Planned", badge: "secondary" },
  { id: "on the way", label: "On the way", badge: "default" },
  { id: "on site", label: "On site", badge: "default" },
  { id: "done", label: "Done", badge: "success" },
  { id: "missed", label: "Missed", badge: "warning" },
  { id: "cancelled", label: "Cancelled", badge: "outline" },
];

/** Each kind of line: its words, its icon, and its tone in the one status vocabulary of the product. */
export const KINDS: Record<LineKind, { label: string; icon: string; tone: string }> = {
  planned: { label: "Planned", icon: "CalendarPlus", tone: "gray" },
  "plan changed": { label: "Plan changed", icon: "CalendarClock", tone: "blue" },
  "planned again": { label: "Planned again", icon: "RotateCcw", tone: "blue" },
  "on the way": { label: "On the way", icon: "Truck", tone: "blue" },
  "on site": { label: "On site", icon: "MapPin", tone: "blue" },
  "draft saved": { label: "Draft of the report saved", icon: "FileText", tone: "gray" },
  done: { label: "Done", icon: "CircleCheck", tone: "green" },
  missed: { label: "Missed", icon: "TriangleAlert", tone: "amber" },
  cancelled: { label: "Cancelled", icon: "X", tone: "gray" },
  "report corrected": { label: "Report corrected", icon: "Pencil", tone: "gray" },
};

/** The status of a stored value. A missing or unknown value reads as planned, because that claims no work. */
export const statusOf = (value: unknown) => STATUSES.find((s) => s.id === value) ?? STATUSES[0];

/** The kind of a stored line. A missing or unknown value reads as a changed plan. */
export function kindOf(value: unknown): LineKind {
  return typeof value === "string" && Object.prototype.hasOwnProperty.call(KINDS, value) ? value as LineKind : "plan changed";
}

// ── days and times ───────────────────────────────────────────────────────────

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MINUTE = 60_000;
const two = (n: number) => String(n).padStart(2, "0");

/** The day of a time, in local time: `2026-12-21`. */
export function isoDay(ms: number): string {
  const d = new Date(ms);
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

/** True for a real day such as `2026-02-28`. `2026-02-30` is not one. */
export function isDay(text: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  const t = Date.parse(`${text}T00:00:00Z`);
  return Number.isFinite(t) && new Date(t).toISOString().slice(0, 10) === text;
}

/** The day that is `n` days after a day. A day is a name here and not a span of hours, so a change of the clock moves nothing. */
export function addDays(day: string, n: number): string {
  return new Date(Date.parse(`${day}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);
}

/** The Monday of the week of a day. */
export function mondayOf(day: string): string {
  return addDays(day, -((new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7));
}

/** The first moment of a day in local time, in milliseconds. */
export function startOfDay(day: string): number {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d).getTime();
}

/** A day as a person reads it: "21 Dec 2026". Empty for a missing or bad one. */
export function dayText(day: string): string {
  if (!isDay(day)) return "";
  const [y, m, d] = day.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** A day with its weekday: "Mon 21 Dec". */
export function shortDay(day: string): string {
  if (!isDay(day)) return "";
  const [, m, d] = day.split("-").map(Number);
  return [WEEKDAYS[new Date(`${day}T00:00:00Z`).getUTCDay()], d, MONTHS[m - 1]].join(" ");
}

/** A day beside today: "Today", "Tomorrow", "Yesterday" or "Mon 21 Dec 2026". */
export function nearDay(day: string, today: string): string {
  if (!isDay(day)) return "No day";
  if (day === today) return "Today";
  if (day === addDays(today, 1)) return "Tomorrow";
  if (day === addDays(today, -1)) return "Yesterday";
  return [shortDay(day), day.slice(0, 4)].join(" ");
}

/** The time of an ISO text in milliseconds, or null for a missing or bad one. */
export function timeOf(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : null;
}

/** The hour of a time in local time: "14:30". */
export function clockText(ms: number): string {
  const d = new Date(ms);
  return `${two(d.getHours())}:${two(d.getMinutes())}`;
}

/** A time as a person reads it, in local time: "21 Dec 2026, 14:30". Empty for a missing time. */
export function whenText(iso: string | null | undefined): string {
  const t = timeOf(iso);
  return t === null ? "" : [dayText(isoDay(t)), clockText(t)].join(", ");
}

/** A time in milliseconds as the store keeps it: UTC to the second, with a final Z. */
export function isoTime(ms: number): string {
  return new Date(Math.floor(ms / 1000) * 1000).toISOString().replace(".000Z", "Z");
}

/** One stored time in the one form of `isoTime`, so two reads of one value match. Empty for none. */
export function sameTime(iso: unknown): string {
  const t = typeof iso === "string" ? timeOf(iso) : null;
  return t === null ? "" : isoTime(t);
}

/** A time for the box of a day and a time, in local time: `2026-12-21T14:30`. */
export function boxTime(ms: number): string {
  return [isoDay(ms), clockText(ms)].join("T");
}

/** The time that a member typed in the box, in milliseconds. Null for none, and for a day that does not exist. */
export function typedTime(text: string): number | null {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::\d{2})?$/.exec(text);
  if (!m || !isDay(m[1]) || Number(m[2]) > 23 || Number(m[3]) > 59) return null;
  const [y, mo, d] = m[1].split("-").map(Number);
  return new Date(y, mo - 1, d, Number(m[2]), Number(m[3])).getTime();
}

/** A length in words: "45 min", "2 h" or "1 h 30 min". */
export function lengthText(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  return [h ? `${h} h` : "", m || !h ? `${m} min` : ""].filter(Boolean).join(" ");
}

export function plural(n: number, one: string, many: string): string {
  return [n.toLocaleString("en-IN"), n === 1 ? one : many].join(" ");
}

// ── how a visit stands ───────────────────────────────────────────────────────

/** The fields of a visit that say how it stands. */
export interface Standing {
  status: Status;
  /** The start, in UTC. */
  startsAt: string;
  minutes: number;
  /** The email of the engineer, or "". */
  engineer: string;
}

/** What tells if a visit is late. `arrivedAt` is the time of the press "I am on site", or "". */
type Timed = Pick<Standing, "status" | "startsAt" | "minutes"> & { arrivedAt?: string };

/** A visit that nobody finished, missed or cancelled. */
export const isLive = (v: Pick<Standing, "status">): boolean => v.status === "planned" || v.status === "on the way" || v.status === "on site";

/** The minutes after its start in which a visit that did not begin is not late yet. The engineer can be at the door. */
export const LATE_AFTER = 15;

/**
 * Late: the start is more than 15 minutes ago, and nobody is on site. A visit that is still on site is late when its length
 * is over and the day of the member is a later one, because its report is missing. Its start is then the time of arrival. So a
 * night visit is not late in its hours, and neither is an engineer who works longer, or who came a day after the plan.
 */
export function isLate(v: Timed, now: number): boolean {
  const start = (v.status === "on site" ? timeOf(v.arrivedAt) : null) ?? timeOf(v.startsAt);
  if (start === null || !isLive(v)) return false;
  return v.status === "on site" ? now > start + v.minutes * MINUTE && isoDay(start) < isoDay(now) : now > start + LATE_AFTER * MINUTE;
}

/** How late it is, in words: "40 min late", "3 h late", "2 days late" or "Not finished". */
export function lateText(v: Timed, now: number): string {
  if (!isLate(v, now)) return "";
  if (v.status === "on site") return "Not finished";
  const minutes = Math.floor((now - (timeOf(v.startsAt) ?? now)) / MINUTE);
  const span = minutes < 60 ? `${minutes} min` : minutes < 48 * 60 ? `${Math.floor(minutes / 60)} h` : `${Math.floor(minutes / 1440)} days`;
  return [span, "late"].join(" ");
}

/** The day of a visit, in the day of the member. */
export function dayOf(v: Pick<Standing, "startsAt">): string {
  const t = timeOf(v.startsAt);
  return t === null ? "" : isoDay(t);
}

/** The hours of a visit: "14:30 to 16:00". An end on the next day names it. */
export function hoursText(v: Pick<Standing, "startsAt" | "minutes">): string {
  const t = timeOf(v.startsAt);
  if (t === null) return "No time";
  const end = t + v.minutes * MINUTE;
  return [clockText(t), "to", clockText(end), isoDay(end) === isoDay(t) ? "" : "the next day"].filter(Boolean).join(" ");
}

/** The day and the hours beside today: "Today, 14:30 to 16:00". */
export const slotText = (v: Pick<Standing, "startsAt" | "minutes">, today: string): string => [nearDay(dayOf(v), today), hoursText(v)].join(", ");

/** The other visits of one engineer at the same time. A visit that is done, missed or cancelled takes no time. */
export function clashes<T extends Standing & { id: string }>(rows: readonly T[], v: { id?: string; engineer: string; startsAt: string; minutes: number }): T[] {
  const start = timeOf(v.startsAt);
  const who = v.engineer.trim().toLowerCase();
  if (start === null || !who) return [];
  const end = start + v.minutes * MINUTE;
  return rows.filter((r) => {
    const at = timeOf(r.startsAt);
    return r.id !== v.id && isLive(r) && r.engineer.toLowerCase() === who && at !== null && at < end && start < at + r.minutes * MINUTE;
  }).sort((a, b) => a.startsAt.localeCompare(b.startsAt));
}

/** What comes next, in words. `waits` is true for a report whose follow-up has no visit. Empty when nothing is left. */
export function nextStep(v: Standing, waits = false): string {
  if (v.status === "planned") return v.engineer ? "Press the button when you leave for the customer." : "Choose the engineer who goes there.";
  if (v.status === "on the way") return "Press the button when you arrive.";
  if (v.status === "on site") return "Do the work, then write the report.";
  if (v.status === "missed") return "Agree on a new time with the customer, then plan it again.";
  return v.status === "done" && waits ? "Plan the follow-up." : "";
}

const byStart = (a: { startsAt: string }, b: { startsAt: string }) => a.startsAt.localeCompare(b.startsAt);

/** The order of My day: on site, on the way, then the plan by its start, then what is over. */
const place = (v: Standing) => (v.status === "on site" ? 0 : v.status === "on the way" ? 1 : v.status === "planned" ? 2 : 3);

/**
 * My day: the visits of one engineer that need work today, the next one first, and the ones that are over. A visit of an
 * earlier day that nobody finished is in it, because it still needs the engineer, and so is a visit that started before its
 * day. A visit that is done counts on the day of its end, because the engineer can do the work of another day today.
 * `tomorrow` holds the visits of the next day that did not start.
 */
export function myDay<T extends Standing & { closedAt?: string }>(rows: readonly T[], email: string, today: string): { todo: T[]; over: T[]; tomorrow: T[] } {
  const me = email.trim().toLowerCase();
  const mine = me ? rows.filter((r) => r.engineer.toLowerCase() === me) : [];
  const overOn = (r: T) => (r.status === "done" && timeOf(r.closedAt) !== null ? isoDay(timeOf(r.closedAt)!) : dayOf(r));
  const now = (r: T) => isLive(r) && (r.status !== "planned" || dayOf(r) <= today);
  return {
    todo: mine.filter(now).sort((a, b) => place(a) - place(b) || byStart(a, b)),
    over: mine.filter((r) => !isLive(r) && r.status !== "cancelled" && overOn(r) === today).sort(byStart),
    tomorrow: mine.filter((r) => isLive(r) && !now(r) && dayOf(r) === addDays(today, 1)).sort(byStart),
  };
}

/** One row of the week: an engineer, or nobody, with the visits of each day from Monday to Sunday. */
export interface WeekRow<T> {
  /** The email, or "" for the visits with no engineer. */
  engineer: string;
  name: string;
  days: T[][];
}

/** The week of each engineer. The visits with no engineer come first, and a cancelled visit takes no place. */
export function weekOf<T extends Standing & { engineerName: string }>(rows: readonly T[], monday: string): WeekRow<T>[] {
  const out = new Map<string, WeekRow<T>>();
  for (const r of [...rows].sort(byStart)) {
    const at = Array.from({ length: 7 }, (_, i) => addDays(monday, i)).indexOf(dayOf(r));
    if (at < 0 || r.status === "cancelled") continue;
    const key = r.engineer.toLowerCase();
    const row = out.get(key) ?? { engineer: key, name: key ? r.engineerName || r.engineer : "No engineer", days: Array.from({ length: 7 }, () => []) };
    row.days[at].push(r);
    out.set(key, row);
  }
  return [...out.values()].sort((a, b) => (a.engineer ? 1 : 0) - (b.engineer ? 1 : 0) || a.name.localeCompare(b.name));
}

/**
 * What waits for the coordinator. Each visit stands once, in the first list that fits: late, missed, no engineer, and the
 * reports whose follow-up has no visit. `waits` answers for a report.
 */
export function toPlan<T extends Standing>(rows: readonly T[], now: number, waits: (row: T) => boolean): { late: T[]; missed: T[]; free: T[]; follow: T[] } {
  const late = rows.filter((r) => isLate(r, now)).sort(byStart);
  return {
    late, missed: rows.filter((r) => r.status === "missed").sort(byStart),
    free: rows.filter((r) => r.status === "planned" && !r.engineer && !late.includes(r)).sort(byStart),
    follow: rows.filter((r) => r.status === "done" && waits(r)).sort(byStart),
  };
}

// ── codes and emails ─────────────────────────────────────────────────────────

/** The letters and digits of a visit number. No 0, 1, I, L, O or U, so a person reads one aloud with no mistake. */
const LETTERS = "23456789ABCDEFGHJKMNPQRSTVWXYZ";

/** A new visit number, such as `V-7K3QD`. The store refuses one that is taken, and the page then makes another one. */
export function newCode(random: () => number = Math.random): string {
  return ["V", Array.from({ length: 5 }, () => LETTERS[Math.floor(random() * LETTERS.length)]).join("")].join("-");
}

/** A visit number as the store keeps it. A member can leave out the "V-". */
export function codeOf(text: string): string {
  const t = text.trim().toUpperCase().replace(/\s+/g, "");
  return /^[2-9A-Z]{5}$/.test(t) ? ["V", t].join("-") : t;
}

/** The form of an email that the store takes, in lower case. */
const EMAIL = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$/;

/** A lower-case email, or null when the text is no email that the store takes. */
export function emailOf(text: string): string | null {
  const t = text.trim().toLowerCase();
  return t.length <= 254 && EMAIL.test(t) ? t : null;
}

// ── the report for the customer ──────────────────────────────────────────────

/** The fields that the report for the customer reads. It never holds the notes of the team, a reason or an email. */
export interface ForCustomer extends Pick<Standing, "startsAt"> {
  /** The time of the press "I am on site", or "". */
  arrivedAt: string;
  code: string;
  customer: string;
  address: string;
  engineerName: string;
  workDone: string;
  partsUsed: string;
  followUp: string;
  acceptedBy: string;
}

/** The report as plain text. Its day is the day of arrival, and the planned day when no press gave one. The member copies it into a mail or a message. The app sends nothing. */
export function customerReport(v: ForCustomer): string {
  const name = v.engineerName.includes("@") ? "" : v.engineerName.trim();
  const part = (label: string, text: string) => (text.trim() ? [label, text.trim()].join("\n") : "");
  return [
    [["Report of our visit to", v.customer.trim(), "on", dayText(dayOf({ startsAt: v.arrivedAt || v.startsAt }))].join(" "), v.address.trim() ? ["Site:", v.address.trim().replace(/\s*\n\s*/g, ", ")].join(" ") : "",
      name ? ["Engineer:", name].join(" ") : "", ["Visit number:", v.code].join(" ")].filter(Boolean).join("\n"),
    part("What was done:", v.workDone), part("Parts used:", v.partsUsed), part("Still to do:", v.followUp),
    v.acceptedBy.trim() ? ["Accepted by:", v.acceptedBy.trim()].join(" ") : "",
  ].filter(Boolean).join("\n\n");
}
