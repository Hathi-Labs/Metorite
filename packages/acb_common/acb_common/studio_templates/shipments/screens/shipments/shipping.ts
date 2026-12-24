/**
 * The rules of a shipment. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * A shipment has one stage. It moves along booked, picked up, in transit, out for delivery and delivered. Customs is a
 * stage too, but not on each route, so the page never offers it as the next one. A member can choose any stage.
 *
 * An open problem stands beside the stage. It never changes the stage, and a shipment with a problem can still move.
 *
 * A shipment is MOVING until it is delivered. It is LATE when its due day is before today and it is moving. "Today" is the
 * day of the member, so the page never says "late" on the due day itself.
 */

export type Stage = "booked" | "picked up" | "in transit" | "customs" | "out for delivery" | "delivered";
/** What one line of the history says. */
export type EventKind = "booked" | "moved" | "updated" | "problem" | "solved" | "delivered" | "opened again";

/** A variant of the kit `Badge`. */
export type BadgeTone = "default" | "secondary" | "outline" | "destructive" | "success" | "warning";

/** Each stage, in the order of a route. `next` is what the dispatcher does while the shipment is in it. */
export const STAGES: readonly { id: Stage; label: string; badge: BadgeTone; next: string }[] = [
  { id: "booked", label: "Booked", badge: "secondary", next: "Get it picked up." },
  { id: "picked up", label: "Picked up", badge: "default", next: "Check that it left." },
  { id: "in transit", label: "In transit", badge: "default", next: "Ask the carrier where it is." },
  { id: "customs", label: "Customs", badge: "default", next: "Check the customs papers." },
  { id: "out for delivery", label: "Out for delivery", badge: "default", next: "Confirm the delivery, then mark it delivered." },
  { id: "delivered", label: "Delivered", badge: "success", next: "" },
];

/** The stages that a shipment can move to. "Delivered" has its own form, because it needs a receiver. */
export const MOVING_STAGES = STAGES.filter((s) => s.id !== "delivered");

/** Each kind of line: its icon, and its tone in the one status vocabulary of the product. */
export const KINDS: Record<EventKind, { icon: string; tone: string }> = {
  booked: { icon: "FileText", tone: "gray" },
  moved: { icon: "Truck", tone: "blue" },
  updated: { icon: "MapPin", tone: "blue" },
  problem: { icon: "TriangleAlert", tone: "amber" },
  solved: { icon: "Check", tone: "blue" },
  delivered: { icon: "CircleCheck", tone: "green" },
  "opened again": { icon: "RotateCcw", tone: "gray" },
};

/** The stage of a stored value. A missing or unknown value reads as booked, because that claims no movement. */
export function stageOf(value: unknown) {
  return STAGES.find((s) => s.id === value) ?? STAGES[0];
}

/** The kind of a stored line. A missing or unknown value reads as a move. */
export function kindOf(value: unknown): EventKind {
  return typeof value === "string" && Object.prototype.hasOwnProperty.call(KINDS, value) ? value as EventKind : "moved";
}

/** The stage that the page offers first, or null when the next step is the delivery, or nothing. */
export function nextStage(stage: Stage): Stage | null {
  return stage === "booked" ? "picked up" : stage === "picked up" ? "in transit" : stage === "in transit" || stage === "customs" ? "out for delivery" : null;
}

// ── days and times ───────────────────────────────────────────────────────────

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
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

/** A day as a person reads it: "21 Dec 2026". Empty for a missing or bad one. */
export function dayText(day: string): string {
  if (!isDay(day)) return "";
  const [y, m, d] = day.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** The whole days from one day to another. */
export function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);
}

/** The time of an ISO text in milliseconds, or null for a missing or bad one. */
export function timeOf(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : null;
}

/** A time as a person reads it, in local time: "21 Dec 2026, 14:30". Empty for a missing time. */
export function whenText(iso: string | null | undefined): string {
  const t = timeOf(iso);
  if (t === null) return "";
  const d = new Date(t);
  return `${dayText(isoDay(t))}, ${two(d.getHours())}:${two(d.getMinutes())}`;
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
  const d = new Date(ms);
  return `${isoDay(ms)}T${two(d.getHours())}:${two(d.getMinutes())}`;
}

/** The time that a member typed in the box, in milliseconds. Null for none, and for a day that does not exist. */
export function typedTime(text: string): number | null {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::\d{2})?$/.exec(text);
  if (!m || !isDay(m[1]) || Number(m[2]) > 23 || Number(m[3]) > 59) return null;
  const [y, mo, d] = m[1].split("-").map(Number);
  return new Date(y, mo - 1, d, Number(m[2]), Number(m[3])).getTime();
}

// ── how a shipment stands ────────────────────────────────────────────────────

/** The fields of a shipment that say how it stands. */
export interface Standing {
  stage: Stage;
  /** The due day, or "". */
  due: string;
  /** The words of the open problem, or "". */
  problem: string;
}

export const isDelivered = (s: Pick<Standing, "stage">): boolean => s.stage === "delivered";
export const hasProblem = (s: Pick<Standing, "problem">): boolean => !!s.problem.trim();

/** Late: the due day is before today, and it is not delivered. A shipment with no due day is never late. */
export function isLate(s: Pick<Standing, "stage" | "due">, today: string): boolean {
  return !isDelivered(s) && isDay(s.due) && s.due < today;
}

/** Due today, and not delivered. */
export function isDueToday(s: Pick<Standing, "stage" | "due">, today: string): boolean {
  return !isDelivered(s) && s.due === today;
}

export function plural(n: number, one: string, many: string): string {
  return [numberText(n), n === 1 ? one : many].join(" ");
}

/** The due day in words: "3 days late", "Due today", "Due tomorrow" or "Due 3 Jan 2027". */
export function dueText(s: Pick<Standing, "stage" | "due">, today: string): string {
  if (!isDay(s.due)) return "No due date";
  if (isDelivered(s)) return ["Due", dayText(s.due)].join(" ");
  const days = daysBetween(today, s.due);
  return days < 0 ? [plural(-days, "day", "days"), "late"].join(" ") : days === 0 ? "Due today" : days === 1 ? "Due tomorrow" : ["Due", dayText(s.due)].join(" ");
}

/** What the dispatcher does next. An open problem comes first. Empty when nothing is left to do. */
export function nextStep(s: Standing & { carrier: string }, today: string): string {
  if (hasProblem(s)) return ["Solve the problem: ", s.problem.trim(), /[.!?]$/.test(s.problem.trim()) ? "" : "."].join("");
  if (isDelivered(s)) return "";
  if (isLate(s, today)) {
    const carrier = s.carrier || "the carrier";
    // Each late shipment ends at Update, which is the tab that its page opens with (`startTab` of `data.ts`).
    if (s.stage === "booked") return ["Call ", carrier, ", because nobody picked it up yet. Then enter the new delivery day under Update."].join("");
    if (s.stage === "customs") return "Check the customs papers, then enter the new delivery day under Update.";
    if (s.stage === "out for delivery") return ["Ask ", carrier, " if it arrived. If not, enter the new delivery day under Update."].join("");
    return ["Call ", carrier, ", then enter the new delivery day under Update."].join("");
  }
  return stageOf(s.stage).next;
}

/** The order of "Needs action first": late, problem, due today, moving, delivered. */
export function urgency(s: Standing, today: string): number {
  return isLate(s, today) ? 0 : hasProblem(s) ? 1 : isDueToday(s, today) ? 2 : isDelivered(s) ? 4 : 3;
}

/**
 * The Today page: late first, then the problems, then what is due today. Each shipment stands once, in the first list that
 * fits. The oldest due day comes first.
 */
export function todayLists<T extends Standing & { reference: string }>(rows: readonly T[], today: string): { late: T[]; problem: T[]; due: T[] } {
  const at = (n: number) => rows.filter((r) => urgency(r, today) === n)
    .sort((a, b) => (a.due || "9999").localeCompare(b.due || "9999") || a.reference.localeCompare(b.reference));
  return { late: at(0), problem: at(1), due: at(2) };
}

/** The counts of the tiles and the filters. A shipment can count in more than one, such as late with a problem. */
export function summaryOf(rows: readonly Standing[], today: string) {
  return {
    moving: rows.filter((r) => !isDelivered(r)).length,
    late: rows.filter((r) => isLate(r, today)).length,
    problem: rows.filter(hasProblem).length,
    today: rows.filter((r) => isDueToday(r, today)).length,
    delivered: rows.filter(isDelivered).length,
    // What the Today page holds. A late shipment with a problem counts once.
    act: rows.filter((r) => urgency(r, today) < 3).length,
  };
}

/** One step of the stage track. `day` is the day that the history gives for it, or "". */
export interface Step {
  id: Stage;
  label: string;
  day: string;
}

/**
 * The track of a shipment. Customs shows only when the shipment is in it, or was in it. `lines` is the history, the newest
 * first, so each stage takes the newest day. A stage after the present one shows no day: the shipment went back.
 */
export function trackOf(stage: Stage, lines: readonly { kind: EventKind; stage: Stage; happenedAt: string }[]): { steps: Step[]; at: number } {
  // An update, a problem and a solve keep the stage, so their day is not the day of a stage.
  const moves = lines.filter((l) => l.kind !== "updated" && l.kind !== "problem" && l.kind !== "solved");
  const customs = stage === "customs" || (moves.some((l) => l.stage === "customs") && STAGES.findIndex((s) => s.id === stage) > 3);
  const shown = STAGES.filter((s) => s.id !== "customs" || customs);
  const at = shown.findIndex((s) => s.id === stage);
  const dayOf = (id: Stage) => {
    const t = timeOf(moves.find((l) => l.stage === id)?.happenedAt);
    return t === null ? "" : dayText(isoDay(t));
  };
  return { steps: shown.map((s, i) => ({ id: s.id, label: s.label, day: i <= at ? dayOf(s.id) : "" })), at };
}

// ── numbers ──────────────────────────────────────────────────────────────────

/** The most packages of one shipment, and the highest weight in kg, that the app takes. */
export const MAX_PACKAGES = 99_999;
export const MAX_WEIGHT = 9_999_999;

const milli = (n: number): number => Math.round(n * 1000);

/** A stored number with at most 3 decimals. A missing or bad one gives null. */
export function quantityOf(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? milli(value) / 1000 : null;
}

/** A number as a person reads it: "1,250" or "2.5". */
export function numberText(n: number): string {
  return (milli(n) / 1000).toLocaleString("en-IN", { maximumFractionDigits: 3 });
}

/** What a typed number is: its value, or the words of its problem. */
export type Typed = { value: number; problem?: undefined } | { value?: undefined; problem: string };

/**
 * Digits, with an optional dot. A comma must stand where a group of digits ends, so "1,5" is no number here. The first
 * group before a comma starts with no 0, because "0,500" is a half to a person who writes a comma for the dot.
 */
const NUMBER = /^(?:\d+|[1-9]\d{0,2}(?:,\d{2,3})*,\d{3})(?:\.(\d*))?$|^\.(\d+)$/;

/** Read a number above 0 that a member typed. `whole` takes no decimals. */
function readNumber(text: string, max: number, whole: boolean): Typed {
  const clean = text.trim();
  const m = NUMBER.exec(clean);
  if (!m) return { problem: whole ? "Enter a whole number, such as 3." : "Enter a number, such as 12 or 12.5." };
  const decimals = (m[1] ?? m[2] ?? "").replace(/0+$/, "");
  if (whole && decimals) return { problem: "Enter a whole number, such as 3." };
  if (decimals.length > 3) return { problem: "Use at most 3 decimals." };
  const value = milli(Number(clean.replace(/,/g, ""))) / 1000;
  if (value > max) return { problem: ["Enter", numberText(max), "or less."].join(" ") };
  if (value === 0) return { problem: whole ? "A shipment holds 1 package or more." : "Enter a weight above 0, or leave it empty." };
  return { value };
}

export const readPackages = (text: string): Typed => readNumber(text, MAX_PACKAGES, true);
export const readWeight = (text: string): Typed => readNumber(text, MAX_WEIGHT, false);

/**
 * A reference or a tracking number in the one form that the app stores: capital letters, and one space where a member typed
 * many. A scanner and a member then name one shipment, also when one of them uses small letters.
 */
export function codeOf(text: string): string {
  return text.trim().replace(/\s+/g, " ").toUpperCase();
}

// ── the text for the customer ────────────────────────────────────────────────

/** The fields that the text for the customer reads. It never holds the open problem, the notes or the name of a member. */
export interface ForCustomer extends Pick<Standing, "stage" | "due"> {
  reference: string;
  origin: string;
  destination: string;
  carrier: string;
  tracking: string;
  lastPlace: string;
  receiver: string;
  deliveredAt: string;
}

/** One to three plain sentences on where a shipment is and when it is due. The member copies it. The app sends nothing. */
export function customerText(s: ForCustomer, today: string): string {
  const from = s.origin ? [" from", s.origin].join(" ") : "";
  const what = ["Your shipment ", s.reference, s.destination ? [" to", s.destination].join(" ") : ""].join("");
  const track = s.tracking && s.stage !== "booked" ? [" (", s.carrier ? [s.carrier, "tracking number"].join(" ") : "tracking number", " ", s.tracking, ")"].join("") : "";
  if (isDelivered(s)) {
    const t = timeOf(s.deliveredAt);
    return [what, " was delivered", t === null ? "" : [" on", dayText(isoDay(t))].join(" "), s.receiver ? [". ", s.receiver, " received it."].join("") : "."].join("");
  }
  const place = s.lastPlace.trim();
  const near = place ? [", and its last known place is ", place].join("") : "";
  const where = s.stage === "booked" ? [" is booked, and it waits for its pickup", from, place ? [". Its last known place is", place].join(" ") : ""].join("")
    : s.stage === "picked up" ? [" is picked up", from, near].join("")
      : s.stage === "in transit" ? [" is on its way", near].join("")
        : s.stage === "customs" ? [" is at customs", near].join("") : [" is out for delivery", near].join("");
  const due = !isDay(s.due) ? "" : isLate(s, today) ? [" It was due on ", dayText(s.due), ", so it is late."].join("")
    : isDueToday(s, today) ? " It is due today." : [" It is due on ", dayText(s.due), "."].join("");
  return [what, track, where, ".", due].join("");
}
