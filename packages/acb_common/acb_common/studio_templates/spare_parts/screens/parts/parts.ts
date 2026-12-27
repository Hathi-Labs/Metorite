/**
 * The rules of a spare part. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * A part has one stock. Three actions change it, and each one adds a line to the history of the part:
 *
 *   in    (Receive)  the stock grows by the quantity
 *   out   (Use)      the stock falls by the quantity, and never below 0
 *   count (Count)    the stock becomes the number that the member counted
 *
 * A part is LOW when its stock is at or under its reorder level, and only when it has one. It is OUT when its stock
 * is 0. So a part with a reorder level can be both. A part is ON ORDER while a quantity is ordered, and the order is
 * LATE when the expected day is before today.
 *
 * Each quantity has at most 3 decimals. The sums run on whole thousandths, so 0.1 + 0.2 is 0.3 and never
 * 0.30000000000000004. Each amount of money is in paise.
 */

export type Unit = "piece" | "metre" | "litre" | "kg" | "set" | "box";
export type MoveKind = "in" | "out" | "count";

/** A variant of the kit `Badge`. */
export type BadgeTone = "default" | "secondary" | "outline" | "destructive" | "success" | "warning";

/** Each unit. A `whole` unit takes no decimals: nobody uses half a piece. */
export const UNITS: readonly { id: Unit; label: string; one: string; many: string; whole: boolean }[] = [
  { id: "piece", label: "Piece", one: "piece", many: "pieces", whole: true },
  { id: "metre", label: "Metre", one: "metre", many: "metres", whole: false },
  { id: "litre", label: "Litre", one: "litre", many: "litres", whole: false },
  { id: "kg", label: "Kilogram", one: "kg", many: "kg", whole: false },
  { id: "set", label: "Set", one: "set", many: "sets", whole: true },
  { id: "box", label: "Box", one: "box", many: "boxes", whole: true },
];

/** Each change of a stock. `label` names the tab, and `done` names the line in the history. */
export const MOVES: readonly { id: MoveKind; label: string; done: string; verb: string; badge: BadgeTone }[] = [
  { id: "out", label: "Use", done: "Used", verb: "Take from the stock", badge: "secondary" },
  { id: "in", label: "Receive", done: "Received", verb: "Add to the stock", badge: "success" },
  { id: "count", label: "Count", done: "Counted", verb: "Save the count", badge: "outline" },
];

/** The unit of a stored value. A missing or unknown value reads as a piece. */
export function unitOf(value: unknown) {
  return UNITS.find((u) => u.id === value) ?? UNITS[0];
}

/** The kind of a stored line. A missing or unknown value reads as a count, because a count claims no movement. */
export function moveOf(value: unknown) {
  return MOVES.find((m) => m.id === value) ?? MOVES[2];
}

// ── quantities ───────────────────────────────────────────────────────────────

/** The largest quantity that a member can type, and the largest stock. */
export const MAX_QUANTITY = 9_999_999;

const milli = (n: number): number => Math.round(n * 1000);

/** A stored number as a quantity: at most 3 decimals. A missing or bad one gives null. */
export function quantityOf(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? milli(value) / 1000 : null;
}

/** The exact sum of two quantities. */
export function plus(a: number, b: number): number {
  return (milli(a) + milli(b)) / 1000;
}

/** The exact difference of two quantities. */
export function minus(a: number, b: number): number {
  return (milli(a) - milli(b)) / 1000;
}

export const isWhole = (n: number): boolean => milli(n) % 1000 === 0;

/** A quantity as a person reads it: "1,250" or "2.5". */
export function numberText(n: number): string {
  return (milli(n) / 1000).toLocaleString("en-IN", { maximumFractionDigits: 3 });
}

/** A quantity with its unit: "1 piece", "7 pieces", "2.5 metres". */
export function quantityText(n: number, unit: Unit): string {
  const u = unitOf(unit);
  return [numberText(n), n === 1 ? u.one : u.many].join(" ");
}

/** A quantity with its sign, for a line of the history: "+5", "-2", "0". */
export function signedText(n: number): string {
  return n > 0 ? ["+", numberText(n)].join("") : n < 0 ? ["-", numberText(-n)].join("") : "0";
}

/** What a typed quantity is: its value, or the words of its problem. */
export type Typed = { value: number; problem?: undefined } | { value?: undefined; problem: string };

/**
 * Digits, with an optional dot. A comma must stand where a group of digits ends, so "1,5" is no number here. The first
 * group before a comma starts with no 0, because "0,500" is a half to a person who writes a comma for the dot.
 */
const NUMBER = /^(?:\d+|[1-9]\d{0,2}(?:,\d{2,3})*,\d{3})(?:\.(\d*))?$|^\.(\d+)$/;

/** Read a quantity that a member typed. `zero` allows 0, for a count. */
export function readQuantity(text: string, unit: Unit, zero = false): Typed {
  const clean = text.trim();
  if (!clean) return { problem: "Enter a quantity." };
  const m = NUMBER.exec(clean);
  if (!m) return { problem: "Enter a number, such as 2 or 1.5." };
  const u = unitOf(unit);
  const decimals = (m[1] ?? m[2] ?? "").replace(/0+$/, "");
  if (u.whole && decimals) return { problem: ["A", u.one, "is whole, so enter a number with no decimals."].join(" ") };
  if (decimals.length > 3) return { problem: "Use at most 3 decimals." };
  const value = milli(Number(clean.replace(/,/g, ""))) / 1000;
  if (value > MAX_QUANTITY) return { problem: ["Enter", numberText(MAX_QUANTITY), "or less."].join(" ") };
  if (value === 0 && !zero) return { problem: "Enter a quantity above 0." };
  return { value };
}

// ── the stock ────────────────────────────────────────────────────────────────

/** What a change of the stock does: the stock after it, and the signed difference. */
export function moveStock(kind: MoveKind, onHand: number, quantity: number): { after: number; change: number } {
  const after = kind === "in" ? plus(onHand, quantity) : kind === "out" ? minus(onHand, quantity) : quantity;
  return { after, change: minus(after, onHand) };
}

/** The fields of a part that say how it stands. */
export interface Standing {
  onHand: number;
  reorderAt: number | null;
  orderedQty: number | null;
  expectedOn: string;
}

export function isOut(p: Pick<Standing, "onHand">): boolean {
  return p.onHand <= 0;
}

/** Low: the stock is at or under the reorder level, when the part has one. */
export function isLow(p: Pick<Standing, "onHand" | "reorderAt">): boolean {
  return p.reorderAt !== null && p.onHand <= p.reorderAt;
}

export function isOnOrder(p: Pick<Standing, "orderedQty">): boolean {
  return p.orderedQty !== null && p.orderedQty > 0;
}

/** Late: the part is on order, and the expected day is before today. An order with no day is never late. */
export function isLate(p: Pick<Standing, "orderedQty" | "expectedOn">, today: string): boolean {
  return isOnOrder(p) && isDay(p.expectedOn) && p.expectedOn < today;
}

/** True when the part belongs on the reorder list: low or out, and nothing is on order. */
export function toReorder(p: Standing): boolean {
  return (isLow(p) || isOut(p)) && !isOnOrder(p);
}

/** The badge of the stock: out first, then low, then in stock. */
export function stockBadge(p: Pick<Standing, "onHand" | "reorderAt">): { label: string; badge: BadgeTone } {
  if (isOut(p)) return { label: "Out", badge: "destructive" };
  if (isLow(p)) return { label: "Low", badge: "warning" };
  return { label: "In stock", badge: "success" };
}

/** The stored fields of a part with no open order. */
export function emptyOrder(): Record<"ordered_qty" | "ordered_on" | "expected_on", null> {
  return { ordered_qty: null, ordered_on: null, expected_on: null };
}

/** The words of an open order: "20 pieces, expected 3 Jan 2027" or "20 pieces, 4 days late". Empty when none is open. */
export function orderText(p: Standing & { unit: Unit }, today: string): string {
  if (!isOnOrder(p)) return "";
  const what = quantityText(p.orderedQty ?? 0, p.unit);
  if (!isDay(p.expectedOn)) return [what, "with no expected day"].join(", ");
  if (p.expectedOn === today) return [what, "expected today"].join(", ");
  if (!isLate(p, today)) return [what, ["expected", dayText(p.expectedOn)].join(" ")].join(", ");
  const days = daysBetween(p.expectedOn, today);
  return [what, [days, days === 1 ? "day" : "days", "late"].join(" ")].join(", ");
}

/**
 * The quantity to order: the usual quantity, or with none, what brings the stock one above the reorder level. A part
 * at its level is still low, so a smaller order would leave it on the list.
 */
export function orderQuantity(p: { onHand: number; reorderAt: number | null; orderQty: number | null; unit: Unit }): number {
  if (p.orderQty !== null && p.orderQty > 0) return p.orderQty;
  const gap = Math.max(plus(minus(p.reorderAt ?? 0, p.onHand), 1), 1);
  return unitOf(p.unit).whole ? Math.ceil(gap) : gap;
}

// ── money ────────────────────────────────────────────────────────────────────

/** The highest cost of one unit that the app takes, in rupees. */
export const MAX_RUPEES = 10_000_000;

/** The paise of a rupee amount that a person typed, such as "1,250.50". A comma follows the rule of a quantity, so "185,50" is no amount. Null when it is none. */
export function paiseOf(text: string): number | null {
  const clean = text.replace(/[\s₹]/g, "");
  if (!NUMBER.test(clean) || !/^[\d,]+(\.\d{1,2})?$/.test(clean)) return null;
  const n = Number(clean.replace(/,/g, ""));
  return n <= MAX_RUPEES ? Math.round(n * 100) : null;
}

/** The text of an amount in paise for an input box: "1250.5" for 125050. */
export function rupeesText(paise: number | null): string {
  return paise === null ? "" : String(paise / 100);
}

/** The cost of a quantity, in whole paise. Null when the part has no cost. */
export function costOf(unitCost: number | null, quantity: number): number | null {
  return unitCost === null ? null : Math.round((unitCost * milli(quantity)) / 1000);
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
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}, ${two(d.getHours())}:${two(d.getMinutes())}`;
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

// ── numbers, lists and sums ──────────────────────────────────────────────────

/**
 * A part number in the one form that the app stores: capital letters, and one space where a member typed many. A
 * scanner and a member then name one part, also when one of them uses small letters.
 */
export function partNumber(text: string): string {
  return text.trim().replace(/\s+/g, " ").toUpperCase();
}

/** The tiles and the counts of the filters. The value leaves out each part with no cost, and `noCost` counts them. */
export function summaryOf(rows: readonly (Standing & { unitCost: number | null })[], today: string) {
  return {
    all: rows.length,
    low: rows.filter(isLow).length,
    out: rows.filter(isOut).length,
    lowOrOut: rows.filter((r) => isLow(r) || isOut(r)).length,
    onOrder: rows.filter(isOnOrder).length,
    late: rows.filter((r) => isLate(r, today)).length,
    reorder: rows.filter(toReorder).length,
    value: rows.reduce((sum, r) => sum + (costOf(r.unitCost, r.onHand) ?? 0), 0),
    noCost: rows.filter((r) => r.unitCost === null && r.onHand > 0).length,
  };
}

/** One part on the reorder list. */
export interface ReorderInput extends Standing {
  number: string;
  supplier: string;
  unit: Unit;
  unitCost: number | null;
  orderQty: number | null;
}

/** The parts of one supplier that need an order. `cost` leaves out each part with no cost, and `noCost` counts them. */
export interface ReorderGroup<T> {
  supplier: string;
  parts: { part: T; quantity: number; cost: number | null }[];
  cost: number;
  noCost: number;
}

/**
 * The reorder list: each part that is low or out and not on order, by supplier. Two spellings of one supplier that
 * differ in capital letters or spaces are one group. The parts with no supplier come last.
 */
export function reorderGroups<T extends ReorderInput>(rows: readonly T[]): ReorderGroup<T>[] {
  const groups = new Map<string, ReorderGroup<T>>();
  for (const part of [...rows].filter(toReorder).sort((a, b) => a.number.localeCompare(b.number))) {
    const name = part.supplier.trim().replace(/\s+/g, " ");
    const group = groups.get(name.toLowerCase()) ?? { supplier: name, parts: [], cost: 0, noCost: 0 };
    const quantity = orderQuantity(part);
    const cost = costOf(part.unitCost, quantity);
    group.parts.push({ part, quantity, cost });
    group.cost += cost ?? 0;
    if (cost === null) group.noCost += 1;
    groups.set(name.toLowerCase(), group);
  }
  return [...groups.values()].sort((a, b) => (a.supplier ? 0 : 1) - (b.supplier ? 0 : 1) || a.supplier.localeCompare(b.supplier));
}

/** The order of "Needs action first": out, low, late, on order, then the rest. */
export function urgency(p: Standing, today: string): number {
  if (isLate(p, today)) return isOut(p) ? 0 : 1;
  if (toReorder(p)) return isOut(p) ? 0 : 2;
  return isOnOrder(p) ? 3 : 4;
}
