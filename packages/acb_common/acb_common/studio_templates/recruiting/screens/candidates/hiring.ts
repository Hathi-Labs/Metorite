/**
 * The rules of hiring. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * A candidate moves:
 *
 *   applied -> screen -> interview -> offer (an amount and a joining date) -> hired (takes a seat of the opening)
 *   each stage -> rejected (with a reason) -> back to applied, screen or interview
 *
 * An opening has seats. Each hired candidate takes one. The page says when an opening is full, and a member closes it.
 *
 * Each time is an ISO text in UTC (`2026-12-21T09:30:00Z`), each day is `2026-12-21`, and `now` is a time in
 * milliseconds, so a test gives the clock. Every amount is in paise, a whole number.
 */

export type Stage = "applied" | "screen" | "interview" | "offer" | "hired" | "rejected";
export type OpeningStatus = "open" | "on hold" | "closed";
export type Source = "referral" | "job board" | "website" | "agency" | "walk-in" | "other";
export type Recommendation = "strong yes" | "yes" | "no" | "strong no";
export type NoteKind = "interview" | "offer" | "rejection";

/** A variant of the kit `Badge`. */
export type BadgeTone = "default" | "secondary" | "outline" | "destructive" | "success" | "warning";

/**
 * Each stage, in the order a candidate moves. `tone` names the hue of the board lane. `limit` is the most days in the
 * stage before the candidate stands out, or null for a stage that ends the work.
 */
export const STAGES: readonly { id: Stage; label: string; badge: BadgeTone; tone: string; limit: number | null }[] = [
  { id: "applied", label: "Applied", badge: "secondary", tone: "gray", limit: 5 },
  { id: "screen", label: "Screening", badge: "secondary", tone: "blue", limit: 5 },
  { id: "interview", label: "Interview", badge: "default", tone: "violet", limit: 10 },
  { id: "offer", label: "Offer", badge: "warning", tone: "amber", limit: 7 },
  { id: "hired", label: "Hired", badge: "success", tone: "green", limit: null },
  { id: "rejected", label: "Rejected", badge: "outline", tone: "red", limit: null },
];

export const OPENING_STATUSES: readonly { id: OpeningStatus; label: string; badge: BadgeTone }[] = [
  { id: "open", label: "Open", badge: "success" },
  { id: "on hold", label: "On hold", badge: "warning" },
  { id: "closed", label: "Closed", badge: "secondary" },
];

export const SOURCES: readonly { id: Source; label: string }[] = [
  { id: "referral", label: "Referral" },
  { id: "job board", label: "Job board" },
  { id: "website", label: "Website" },
  { id: "agency", label: "Agency" },
  { id: "walk-in", label: "Walk-in" },
  { id: "other", label: "Other" },
];

export const RECOMMENDATIONS: readonly { id: Recommendation; label: string; badge: BadgeTone }[] = [
  { id: "strong yes", label: "Strong yes", badge: "success" },
  { id: "yes", label: "Yes", badge: "success" },
  { id: "no", label: "No", badge: "warning" },
  { id: "strong no", label: "Strong no", badge: "destructive" },
];

/** Each score of an interview, the best first, with its words. */
export const SCORES: readonly { id: number; label: string }[] = [
  { id: 5, label: "5, excellent" },
  { id: 4, label: "4, good" },
  { id: 3, label: "3, enough" },
  { id: 2, label: "2, weak" },
  { id: 1, label: "1, not suitable" },
];

/** The stage of a stored value. A missing or unknown value reads as applied. */
export function stageOf(value: unknown) {
  return STAGES.find((s) => s.id === value) ?? STAGES[0];
}

/** The status of an opening. A missing or unknown value reads as open. */
export function openingStatusOf(value: unknown) {
  return OPENING_STATUSES.find((s) => s.id === value) ?? OPENING_STATUSES[0];
}

/** The source of a stored value, or null. */
export function sourceOf(value: unknown): Source | null {
  return SOURCES.find((s) => s.id === value)?.id ?? null;
}

export function sourceLabel(value: unknown): string {
  return SOURCES.find((s) => s.id === value)?.label ?? "";
}

export function recommendationOf(value: unknown) {
  return RECOMMENDATIONS.find((r) => r.id === value) ?? null;
}

/** A score of 1 to 5, a whole number, or null for a missing or bad one. */
export function scoreOf(value: unknown): number | null {
  return typeof value === "number" && Number.isInteger(value) && value >= 1 && value <= 5 ? value : null;
}

/** True while the work on a candidate goes on: each stage but hired and rejected. */
export function isActive(stage: Stage): boolean {
  return stage !== "hired" && stage !== "rejected";
}

/** The next stage of a candidate, or null after hired and rejected. */
export function nextStage(stage: Stage): Stage | null {
  if (!isActive(stage)) return null;
  return STAGES[STAGES.findIndex((s) => s.id === stage) + 1].id;
}

/**
 * How a candidate gets to a stage. `step` is one write with no more words. `offer` and `reject` need their form first.
 * `blocked` is not possible: a hire needs an offer first, so the seat has a joining date.
 */
export function moveKind(from: Stage, to: Stage): "none" | "step" | "offer" | "reject" | "blocked" {
  if (from === to) return "none";
  if (to === "offer") return "offer";
  if (to === "rejected") return "reject";
  if (to === "hired") return from === "offer" ? "step" : "blocked";
  return "step";
}

/**
 * True when the two are one person: the same email, in any case. It fails closed: an empty email on either side is
 * never a match, so a viewer with no email owns no candidate.
 */
export function samePerson(a: string | null | undefined, b: string | null | undefined): boolean {
  const x = (a ?? "").trim().toLowerCase();
  const y = (b ?? "").trim().toLowerCase();
  return !!x && !!y && x === y;
}

const DAY = 24 * 3_600_000;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const two = (n: number) => String(n).padStart(2, "0");

/** The time of an ISO text in milliseconds, or null for a missing or bad one. */
export function timeOf(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : null;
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

/** A day as a person reads it: "21 Dec 2026". Empty for a missing or bad one. */
export function dayText(day: string): string {
  if (!isDay(day)) return "";
  const [y, m, d] = day.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** The whole days that a candidate is in the stage. Null with no time, and never below 0. */
export function daysInStage(since: string, now: number): number | null {
  const t = timeOf(since);
  return t === null ? null : Math.max(0, Math.floor((now - t) / DAY));
}

/** True when the candidate is in the stage for more days than its limit. Hired and rejected never are. */
export function isStuck(c: { stage: Stage; stageSince: string }, now: number): boolean {
  const limit = stageOf(c.stage).limit;
  const days = daysInStage(c.stageSince, now);
  return limit !== null && days !== null && days > limit;
}

export const daysText = (n: number) => `${n} ${n === 1 ? "day" : "days"}`;

/** The time in the stage in words: "Since today", "8 days in this stage", or "" with no time. */
export function stageText(c: { stageSince: string }, now: number): string {
  const days = daysInStage(c.stageSince, now);
  if (days === null) return "";
  return days === 0 ? "Since today" : `${daysText(days)} in this stage`;
}

/** The average of the scores, to one place, or null with no score. */
export function averageScore(notes: readonly { score: number | null }[]): number | null {
  const scores = notes.map((n) => n.score).filter((s): s is number => scoreOf(s) !== null);
  if (!scores.length) return null;
  return Math.round((scores.reduce((sum, s) => sum + s, 0) / scores.length) * 10) / 10;
}

/** The seats of one opening: how many are taken, what is left, and if it is full. */
export function seatsOf(opening: { id: string; seats: number }, candidates: readonly { opening: string; stage: Stage }[]) {
  const mine = candidates.filter((c) => !!opening.id && c.opening === opening.id);
  const hired = mine.filter((c) => c.stage === "hired").length;
  return { hired, active: mine.filter((c) => isActive(c.stage)).length, left: Math.max(0, opening.seats - hired), full: opening.seats > 0 && hired >= opening.seats };
}

/** The seats in words: "1 of 3 filled". */
export function seatsText(seats: number, hired: number): string {
  return seats > 0 ? `${hired} of ${seats} filled` : `${hired} hired`;
}

/** The tiles of the pipeline. `seats` and `filled` count the openings that are open. */
export function summaryOf(
  candidates: readonly { opening: string; stage: Stage; stageSince: string }[],
  openings: readonly { id: string; status: OpeningStatus; seats: number }[],
  now: number,
) {
  const active = candidates.filter((c) => isActive(c.stage));
  const live = openings.filter((o) => o.status === "open");
  return {
    active: active.length,
    openings: live.length,
    fresh: active.filter((c) => c.stage === "applied").length,
    stuck: active.filter((c) => isStuck(c, now)).length,
    offers: active.filter((c) => c.stage === "offer").length,
    seats: live.reduce((sum, o) => sum + o.seats, 0),
    filled: live.reduce((sum, o) => sum + Math.min(o.seats, seatsOf(o, candidates).hired), 0),
  };
}

/** The order of a stage: the longest in the stage first, then by name. A candidate with no time comes last. */
export function longestFirst(a: { stageSince: string; name: string }, b: { stageSince: string; name: string }): number {
  const x = timeOf(a.stageSince) ?? Number.POSITIVE_INFINITY;
  const y = timeOf(b.stageSince) ?? Number.POSITIVE_INFINITY;
  return x !== y ? (x < y ? -1 : 1) : a.name.localeCompare(b.name);
}

/** The form of an email that the store takes (`studio_fields._EMAIL_RE`), in lower case. */
const EMAIL = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$/;

/** A lower-case email, or null when the text is no email that the store takes. */
export function emailOf(text: string): string | null {
  const t = text.trim().toLowerCase();
  return t.length <= 254 && EMAIL.test(t) ? t : null;
}

/**
 * A phone number as the store takes it: `+` then 8 to 15 digits. Ten digits, or eleven with a 0 first, read as an
 * Indian number. Null when the text is no phone number.
 */
export function phoneOf(text: string): string | null {
  const clean = text.replace(/[\s().-]/g, "");
  if (/^0?[6-9]\d{9}$/.test(clean)) return `+91${clean.slice(-10)}`;
  return /^\+[1-9]\d{7,14}$/.test(clean) ? clean : null;
}

/** The largest amount that the page takes: 100 crore rupees. */
const MAX_RUPEES = 1_000_000_000;

/** The paise of a rupee amount that a person typed, such as "12,50,000". Not an amount above 0 gives null. */
export function paiseOf(text: string): number | null {
  const clean = text.replace(/[,\s₹]/g, "");
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
  const n = Number(clean);
  return n > 0 && n <= MAX_RUPEES ? Math.round(n * 100) : null;
}

/** The text of an amount in paise for an input box: "1250.5" for 125050. */
export function rupeesText(paise: number | null): string {
  return paise === null ? "" : String(paise / 100);
}
