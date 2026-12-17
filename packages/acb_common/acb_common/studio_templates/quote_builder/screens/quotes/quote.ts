/**
 * The arithmetic of a quote. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * Every amount is in paise, a whole number, so a total never drifts by a fraction of a rupee. The order of a
 * total is the order of a printed Indian quote:
 *
 *   1. Each line: quantity x unit price, less the line discount. Each line rounds to the paisa.
 *   2. The quote discount comes off the sum of the lines.
 *   3. GST is a percent of what is left (the taxable value).
 *   4. The total is the taxable value plus GST.
 */

/** The common GST rates of a quote, in percent. Verify a rate on gst.gov.in before you quote it. */
export const GST_RATES = [0, 5, 12, 18, 28, 40] as const;
/** The GST rate of a new quote. */
export const DEFAULT_GST = 18;
/** The most line items in one quote: the Studio door saves a record and up to 49 lines in one write. */
export const MAX_LINES = 49;
/** The days that a new quote stays valid. */
export const VALID_DAYS = 30;

export type QuoteStatus = "draft" | "sent" | "accepted" | "declined";

/** Each status of a quote, in the order a quote moves through them. `badge` is a variant of the kit `Badge`. A sent
 * quote waits for the customer, so it takes the colour of waiting. */
export const STATUSES: readonly { id: QuoteStatus; label: string; badge: "secondary" | "warning" | "success" | "destructive" }[] = [
  { id: "draft", label: "Draft", badge: "secondary" },
  { id: "sent", label: "Sent", badge: "warning" },
  { id: "accepted", label: "Accepted", badge: "success" },
  { id: "declined", label: "Declined", badge: "destructive" },
];

/** The status of a stored value. A missing or unknown value reads as a draft. */
export function statusOf(value: unknown) {
  return STATUSES.find((s) => s.id === value) ?? STATUSES[0];
}

/** One line as the editor holds it. `unitPrice` is in paise. */
export interface LineInput {
  quantity?: number | null;
  unitPrice?: number | null;
  discountPercent?: number | null;
}

export interface LineAmounts {
  /** Quantity x unit price. */
  gross: number;
  /** The line discount. */
  discount: number;
  /** Gross less the discount. */
  net: number;
}

export interface QuoteTotals {
  /** The sum of the gross of each line. */
  subtotal: number;
  /** The sum of the line discounts. */
  lineDiscounts: number;
  /** The quote discount, taken off the lines after their own discounts. */
  quoteDiscount: number;
  /** What GST applies to. */
  taxable: number;
  tax: number;
  total: number;
}

/** A finite number, or 0. */
function num(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** A percent from 0 to 100. A value outside that range reads as its nearest end. */
export function clampPercent(value: unknown): number {
  return Math.min(100, Math.max(0, num(value)));
}

/** A share of an amount in paise, rounded half up to the paisa. */
export function percentOf(amount: number, percent: number): number {
  return Math.round((amount * clampPercent(percent)) / 100);
}

/** The amounts of one line. A negative quantity or price counts as 0, so a line never adds a credit. */
export function lineAmounts(line: LineInput): LineAmounts {
  const gross = Math.round(Math.max(0, num(line.quantity)) * Math.max(0, num(line.unitPrice)));
  const discount = percentOf(gross, num(line.discountPercent));
  return { gross, discount, net: gross - discount };
}

/** The totals of a quote: its lines, the quote discount and the GST rate, both in percent. */
export function quoteTotals(lines: readonly LineInput[], discountPercent?: number | null, taxPercent?: number | null): QuoteTotals {
  let subtotal = 0;
  let lineDiscounts = 0;
  for (const line of lines) {
    const a = lineAmounts(line);
    subtotal += a.gross;
    lineDiscounts += a.discount;
  }
  const afterLines = subtotal - lineDiscounts;
  const quoteDiscount = percentOf(afterLines, num(discountPercent));
  const taxable = afterLines - quoteDiscount;
  const tax = percentOf(taxable, num(taxPercent));
  return { subtotal, lineDiscounts, quoteDiscount, taxable, tax, total: taxable + tax };
}

/** The paise of a rupee amount that a person typed, such as "1,250.50". Not a number gives null. */
export function paiseOf(text: string): number | null {
  const clean = text.replace(/[,\s₹]/g, "");
  if (clean === "") return null;
  const n = Number(clean);
  return Number.isFinite(n) && n >= 0 ? Math.round(n * 100) : null;
}

/** The text of an amount in paise for an input box: "1250.5" for 125050. */
export function rupeesText(paise: number | null | undefined): string {
  if (paise === null || paise === undefined || !Number.isFinite(paise)) return "";
  return String(Math.round(paise) / 100);
}

/** What stops a line from being saved, in the words the line shows, or null when the line is good. */
export function lineProblem(line: { item?: string } & LineInput): string | null {
  if (!line.item || !line.item.trim()) return "Name the item.";
  if (!(num(line.quantity) > 0)) return "Enter a quantity above 0.";
  if (line.unitPrice === null || line.unitPrice === undefined || num(line.unitPrice) < 0) return "Enter a unit price.";
  const d = num(line.discountPercent);
  if (d < 0 || d > 100) return "A discount is 0 to 100%.";
  return null;
}

/**
 * The next quote number of a year: `Q-2026-0001`, then one more than the highest number of that year. A number
 * that a person typed in another shape is left out, so it never breaks the count.
 */
export function nextQuoteNumber(existing: readonly (string | null | undefined)[], year: number): string {
  const prefix = `Q-${year}-`;
  let highest = 0;
  for (const n of existing) {
    if (typeof n !== "string" || !n.startsWith(prefix)) continue;
    const tail = n.slice(prefix.length);
    if (/^\d+$/.test(tail)) highest = Math.max(highest, Number(tail));
  }
  return `${prefix}${String(highest + 1).padStart(4, "0")}`;
}

/** A date as `yyyy-mm-dd`, in local time. */
export function isoDay(date: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${p(date.getMonth() + 1)}-${p(date.getDate())}`;
}

/** The day `days` after `day` (`yyyy-mm-dd`). */
export function addDays(day: string, days: number): string {
  const [y, m, d] = day.split("-").map(Number);
  return isoDay(new Date(y, m - 1, d + days));
}

/** True when a quote that is still open has passed its last valid day. */
export function isExpired(status: unknown, validUntil: string | null | undefined, today: string): boolean {
  const s = statusOf(status).id;
  return (s === "draft" || s === "sent") && !!validUntil && validUntil < today;
}

/** A date as a person reads it in India and in the US alike: 14 Dec 2026. */
export function dayText(day: string | null | undefined): string {
  if (!day || !/^\d{4}-\d{2}-\d{2}/.test(day)) return "";
  const [y, m, d] = day.slice(0, 10).split("-").map(Number);
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${d} ${months[m - 1]} ${y}`;
}
