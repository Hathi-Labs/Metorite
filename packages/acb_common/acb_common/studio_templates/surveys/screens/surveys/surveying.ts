/**
 * The rules of a site survey. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * A survey has one status. It goes from planned to in progress, in review and accepted. A lead can send it back with a
 * reason, and it can be cancelled. The store holds the same order.
 *
 * A survey has a day and no hour. Each time in the store is one moment in UTC. Each "today" here is the day of the member who
 * looks.
 */

export type Status = "planned" | "in progress" | "in review" | "sent back" | "accepted" | "cancelled";
/** What one line of the history says. */
export type LineKind = "planned" | "details changed" | "plan changed" | "planned again" | "started" | "work saved" | "finished" | "taken back" | "sent back" | "accepted"
  | "problem solved" | "problem opened" | "cancelled";
/** The answer to one item of the checklist. "" is no answer yet. */
export type Answer = "ok" | "problem" | "not applicable" | "";

/** A variant of the kit `Badge`. */
export type BadgeTone = "default" | "secondary" | "outline" | "destructive" | "success" | "warning";

export const STATUSES: readonly { id: Status; label: string; badge: BadgeTone }[] = [
  { id: "planned", label: "Planned", badge: "secondary" },
  { id: "in progress", label: "In progress", badge: "default" },
  { id: "in review", label: "In review", badge: "default" },
  { id: "sent back", label: "Sent back", badge: "warning" },
  { id: "accepted", label: "Accepted", badge: "success" },
  { id: "cancelled", label: "Cancelled", badge: "outline" },
];

export const ANSWERS: readonly { id: Exclude<Answer, "">; label: string; icon: string }[] = [
  { id: "ok", label: "OK", icon: "Check" },
  { id: "problem", label: "Problem", icon: "TriangleAlert" },
  { id: "not applicable", label: "Not applicable", icon: "Minus" },
];

export const KINDS: Record<LineKind, { label: string; icon: string; tone: string }> = {
  planned: { label: "Planned", icon: "CalendarPlus", tone: "gray" },
  "details changed": { label: "Details changed", icon: "Pencil", tone: "gray" },
  "plan changed": { label: "Plan changed", icon: "CalendarClock", tone: "blue" },
  "planned again": { label: "Planned again", icon: "RotateCcw", tone: "blue" },
  started: { label: "Started", icon: "MapPin", tone: "blue" },
  "work saved": { label: "Work saved", icon: "Save", tone: "gray" },
  finished: { label: "Finished", icon: "ClipboardCheck", tone: "blue" },
  "taken back": { label: "Taken back from the review", icon: "RotateCcw", tone: "gray" },
  "sent back": { label: "Sent back", icon: "TriangleAlert", tone: "amber" },
  accepted: { label: "Accepted", icon: "CircleCheck", tone: "green" },
  "problem solved": { label: "Problem solved", icon: "Wrench", tone: "green" },
  "problem opened": { label: "Problem opened again", icon: "TriangleAlert", tone: "amber" },
  cancelled: { label: "Cancelled", icon: "X", tone: "gray" },
};

/** The status of a stored value. A missing or unknown value reads as planned, because that claims no work. */
export const statusOf = (value: unknown) => STATUSES.find((s) => s.id === value) ?? STATUSES[0];
/** The answer of a stored value. An unknown value reads as no answer. */
export const answerOf = (value: unknown): Answer => ANSWERS.find((a) => a.id === value)?.id ?? "";
export const answerLabel = (answer: Answer): string => ANSWERS.find((a) => a.id === answer)?.label ?? "No answer yet";

/** The kind of a stored line. A missing or unknown value reads as changed details. */
export function kindOf(value: unknown): LineKind {
  return typeof value === "string" && Object.prototype.hasOwnProperty.call(KINDS, value) ? value as LineKind : "details changed";
}

// ── the ready checklists ─────────────────────────────────────────────────────

/** The checklists that start a new survey. The member changes each line after that. */
export const CHECKLISTS: readonly { id: string; label: string; items: readonly string[] }[] = [
  { id: "general", label: "General site", items: [
    "Access for a truck", "Space for material and tools", "Power on the site", "Water on the site", "Condition of the floor", "Condition of the walls and the roof",
    "Cables and pipes in the way", "Safety risks on the site", "Working hours and permits",
  ] },
  { id: "solar", label: "Solar roof", items: [
    "Type and condition of the roof", "Free area of the roof", "Shade from trees and buildings", "Way up to the roof", "Strength of the structure", "Place for the inverter",
    "Cable way to the main board", "Main board and spare breaker", "Earthing", "Meter and sanctioned load",
  ] },
  { id: "telecom", label: "Telecom tower", items: [
    "Access road", "Condition of the tower", "Free height on the tower", "Space in the shelter", "Power and backup", "Earthing and lightning protection", "Cable way",
    "Fence and lock", "Neighbours and noise", "Permit of the owner",
  ] },
  { id: "fitout", label: "Shop or office", items: [
    "Entry and lift for material", "Ceiling height", "Condition of the floor", "Damp on the walls", "Power load and sockets", "Water and drain", "Air conditioning",
    "Fire exit and extinguishers", "Working hours of the building",
  ] },
];

/** The units that the box offers. A member can type another one. */
export const UNITS = ["m", "cm", "mm", "ft", "sq m", "V", "A", "kW", "ohm", "degrees", "%"] as const;

// ── days and times ───────────────────────────────────────────────────────────

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const two = (n: number) => String(n).padStart(2, "0");

/** The day of a time, in local time: `2026-12-24`. */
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

/** A day is a name here and not a span of hours, so a change of the clock moves nothing. */
export function addDays(day: string, n: number): string {
  return new Date(Date.parse(`${day}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);
}

/** The days from one day to another. */
export function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);
}

/** A day as a person reads it: "24 Dec 2026". Empty for a missing or bad one. */
export function dayText(day: string): string {
  if (!isDay(day)) return "";
  const [y, m, d] = day.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** A day beside today: "Today", "Tomorrow", "Yesterday" or "Thu 24 Dec 2026". */
export function nearDay(day: string, today: string): string {
  if (!isDay(day)) return "No day";
  if (day === today) return "Today";
  if (day === addDays(today, 1)) return "Tomorrow";
  if (day === addDays(today, -1)) return "Yesterday";
  return `${WEEKDAYS[new Date(`${day}T00:00:00Z`).getUTCDay()]} ${dayText(day)}`;
}

/** The time of an ISO text in milliseconds, or null for a missing or bad one. */
export function timeOf(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : null;
}

export function whenText(iso: string | null | undefined): string {
  const t = timeOf(iso);
  if (t === null) return "";
  const d = new Date(t);
  return `${dayText(isoDay(t))}, ${`${two(d.getHours())}:${two(d.getMinutes())}`}`;
}

/** A time in milliseconds as the store keeps it: UTC to the second, with a final Z. */
export function isoTime(ms: number): string {
  return new Date(Math.floor(ms / 1000) * 1000).toISOString().replace(".000Z", "Z");
}

/** One form for each stored time, so two reads of one value match. */
export function sameTime(iso: unknown): string {
  const t = typeof iso === "string" ? timeOf(iso) : null;
  return t === null ? "" : isoTime(t);
}

export function plural(n: number, one: string, many: string): string {
  return `${n.toLocaleString("en-IN")} ${n === 1 ? one : many}`;
}

/** Some names in a sentence: "A, B and 3 more". */
export function names(list: readonly string[], most = 3): string {
  return list.length <= most ? list.join(", ") : `${list.slice(0, most).join(", ")} and ${list.length - most} more`;
}

// ── how a survey stands ──────────────────────────────────────────────────────

/** The fields of a survey that say how it stands. */
export interface Standing {
  status: Status;
  /** The day of the survey, such as `2026-12-24`. */
  day: string;
  /** The email of the surveyor, or "". */
  surveyor: string;
}

/** True while the surveyor can answer, measure and add photos. */
export const isOpen = (v: Pick<Standing, "status">): boolean => v.status === "planned" || v.status === "in progress" || v.status === "sent back";
/** True for a survey that nobody accepted or cancelled. */
export const isLive = (v: Pick<Standing, "status">): boolean => v.status !== "accepted" && v.status !== "cancelled";

/** Late: the day is over for the member, and nobody finished the survey. One that was sent back has no new day, so it is not late. */
export function isLate(v: Standing, today: string): boolean {
  return (v.status === "planned" || v.status === "in progress") && isDay(v.day) && v.day < today;
}

/** How late it is, in words: "1 day late". Empty when it is not. */
export function lateText(v: Standing, today: string): string {
  return isLate(v, today) ? `${plural(daysBetween(v.day, today), "day", "days")} late` : "";
}

/** What comes next, in words. Empty when nothing is left. */
export function nextStep(v: Standing & { openProblems?: number }): string {
  if (v.status === "planned") return v.surveyor ? "Start the survey at the site." : "Choose the surveyor who goes there.";
  if (v.status === "in progress") return "Answer each item, then finish the survey.";
  if (v.status === "in review") return "Check the work, then accept it or send it back.";
  if (v.status === "sent back") return "The surveyor does what the reason says, then finishes it again.";
  return v.status === "accepted" && v.openProblems ? "Solve the problems that are open." : "";
}

const byDay = <T extends { day: string; code?: string }>(a: T, b: T) => a.day.localeCompare(b.day) || (a.code ?? "").localeCompare(b.code ?? "");
/** The order of My surveys: sent back, in progress, then the plan by its day. */
const place = (v: Standing) => (v.status === "sent back" ? 0 : v.status === "in progress" ? 1 : 2);

/**
 * The surveys of one member. `todo` needs work today: each one that was sent back or started, and each planned one of today or of
 * an earlier day. `coming` is planned for a later day. `waiting` is finished and waits for a review.
 */
export function mySurveys<T extends Standing & { code?: string }>(rows: readonly T[], email: string, today: string): { todo: T[]; coming: T[]; waiting: T[] } {
  const me = email.trim().toLowerCase();
  const mine = me ? rows.filter((r) => r.surveyor.toLowerCase() === me) : [];
  const now = (r: T) => isOpen(r) && (r.status !== "planned" || r.day <= today);
  return {
    todo: mine.filter(now).sort((a, b) => place(a) - place(b) || byDay(a, b)),
    coming: mine.filter((r) => isOpen(r) && !now(r)).sort(byDay),
    waiting: mine.filter((r) => r.status === "in review").sort(byDay),
  };
}

/** What waits for the lead. Each survey stands once, in the first list that fits: a review, late, no surveyor, and sent back. */
export function needsAction<T extends Standing & { code?: string }>(rows: readonly T[], today: string): { review: T[]; late: T[]; free: T[]; back: T[] } {
  const of = (test: (r: T) => boolean) => rows.filter(test).sort(byDay);
  return {
    review: of((r) => r.status === "in review"), late: of((r) => isLate(r, today)),
    free: of((r) => isOpen(r) && !r.surveyor && !isLate(r, today)), back: of((r) => r.status === "sent back" && !!r.surveyor),
  };
}

// ── codes, emails and numbers ────────────────────────────────────────────────

/** The letters and digits of a survey number. No 0, 1, I, L, O or U, so a person reads one aloud with no mistake. */
const LETTERS = "23456789ABCDEFGHJKMNPQRSTVWXYZ";

export function newCode(random: () => number = Math.random): string {
  return `S-${Array.from({ length: 5 }, () => LETTERS[Math.floor(random() * LETTERS.length)]).join("")}`;
}

/** A survey number as the store keeps it. A member can leave out the "S-". */
export function codeOf(text: string): string {
  const t = text.trim().toUpperCase().replace(/\s+/g, "");
  return /^[2-9A-Z]{5}$/.test(t) ? `S-${t}` : t;
}

/** The form of an email that the store takes, in lower case. */
const EMAIL = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$/;

/** A lower-case email, or null when the text is no email that the store takes. */
export function emailOf(text: string): string | null {
  const t = text.trim().toLowerCase();
  return t.length <= 254 && EMAIL.test(t) ? t : null;
}

/** The largest size of a measurement. */
const MAX_VALUE = 1_000_000_000;

/** A typed number, or null. A point for the decimals, at most 4, and commas between groups of digits, such as "1,20,000". A "12,5" is not clear, so it is null. */
export function typedValue(text: string): number | null {
  const t = text.trim();
  if (!/^-?(\d+|\d{1,3}(,\d{2,3})*,\d{3})?(\.\d{1,4})?$/.test(t) || !/\d/.test(t)) return null;
  const n = Number(t.replace(/,/g, ""));
  return Number.isFinite(n) && Math.abs(n) <= MAX_VALUE ? (n === 0 ? 0 : n) : null;
}

/** A number for its box, with no comma, so the box reads it again. */
export const boxValue = (n: number): string => String(Math.round(n * 10_000) / 10_000);

/** A measurement in words: "12.5 m". */
export function sizeText(v: { value: number; unit: string }): string {
  return [v.value.toLocaleString("en-IN", { maximumFractionDigits: 4 }), v.unit.trim()].filter(Boolean).join(" ");
}

// ── the report ───────────────────────────────────────────────────────────────

/** The fields that the report reads. It never holds the notes of the team, a reason of the review or an email. */
export interface ForReport extends Standing {
  code: string;
  site: string;
  address: string;
  customer: string;
  surveyorName: string;
  brief: string;
  startedAt: string;
  checks: readonly { label: string; answer: Answer; note: string; solvedNote: string }[];
  readings: readonly { label: string; value: number; unit: string }[];
  photos: readonly { label: string }[];
}

/** The report as plain text. Its day is the day of the start, or the planned day. */
export function surveyReport(v: ForReport): string {
  const name = v.surveyorName.includes("@") ? "" : v.surveyorName.trim();
  const flat = (text: string) => text.trim().replace(/\s*\n\s*/g, ", ");
  const started = timeOf(v.startedAt);
  const part = (title: string, lines: readonly string[]) => (lines.length ? [title, ...lines].join("\n") : "");
  const problems = v.checks.filter((c) => c.answer === "problem");
  const open = problems.filter((c) => !c.solvedNote.trim());
  return [
    [`Site survey ${v.code}`, `Site: ${v.site.trim()}`, v.address.trim() ? `Address: ${flat(v.address)}` : "", v.customer.trim() ? `Customer: ${v.customer.trim()}` : "",
      `Day: ${dayText(started === null ? v.day : isoDay(started))}`, name ? `Surveyor: ${name}` : "", v.status === "accepted" ? "" : "This survey is not accepted yet."].filter(Boolean).join("\n"),
    v.brief.trim() ? `What to find out:\n${v.brief.trim()}` : "",
    part(open.length ? `Problems (${open.length} open):` : "Problems:", problems.length ? problems.map((c) => `- ${c.label}: ${c.note.trim() || "no note"}${c.solvedNote.trim() ? `. Solved: ${c.solvedNote.trim()}` : ""}`) : ["None."]),
    part("Checklist:", v.checks.map((c) => `- ${c.label}: ${answerLabel(c.answer)}${c.answer !== "problem" && c.note.trim() ? `, ${c.note.trim()}` : ""}`)),
    part("Measurements:", v.readings.map((r) => `- ${r.label}: ${sizeText(r)}`)),
    v.photos.length ? `${plural(v.photos.length, "photo is", "photos are")} in the app, and not in this text.` : "",
  ].filter(Boolean).join("\n\n");
}
