/**
 * The rules of a purchase request. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * Every amount is in paise, a whole number, so a sum never drifts by a fraction of a rupee. A request moves:
 *
 *   draft -> submitted (waits for approval) -> approved (gets a PO number) -> received
 *                                           -> rejected (with a reason) -> draft or submitted again
 *
 * A request holds its items with an estimated price, and the quotes of each vendor. The approver compares the
 * quotes side by side, chooses one, and approves. The approval gives the request the next PO number of the year.
 */

/** The most vendor quotes on one request. More than six do not fit side by side. */
export const MAX_QUOTES = 6;
/** The most item lines on one request. */
export const MAX_ITEMS = 40;
/** The most line writes in one save: the Studio door saves a record and up to 49 lines in one write. */
export const MAX_WRITES = 49;
/** The days ahead that count as "due soon". */
export const DUE_SOON_DAYS = 7;

export type RequestStatus = "draft" | "submitted" | "approved" | "rejected" | "received";

/** Each status of a request, in the order a request moves through them. `badge` is a variant of the kit `Badge`. A
 * request that waits for approval takes the colour of waiting. */
export const STATUSES: readonly { id: RequestStatus; label: string; badge: "secondary" | "warning" | "success" | "destructive" | "default" }[] = [
  { id: "draft", label: "Draft", badge: "secondary" },
  { id: "submitted", label: "Waiting for approval", badge: "warning" },
  { id: "approved", label: "Approved", badge: "success" },
  { id: "rejected", label: "Rejected", badge: "destructive" },
  { id: "received", label: "Received", badge: "default" },
];

/** The status of a stored value. A missing or unknown value reads as a draft. */
export function statusOf(value: unknown) {
  return STATUSES.find((s) => s.id === value) ?? STATUSES[0];
}

/** True when a person may still change the items and the quotes. An approved request has a PO, so it is closed. */
export function isEditable(status: RequestStatus): boolean {
  return status === "draft" || status === "submitted" || status === "rejected";
}

/** A finite number, or 0. */
function num(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** The estimated cost of one item: quantity x unit price, in paise. A negative value counts as 0. */
export function itemAmount(quantity: unknown, unitPrice: unknown): number {
  return Math.round(Math.max(0, num(quantity)) * Math.max(0, num(unitPrice)));
}

/** The estimated cost of a request: the sum of its items. */
export function estimateOf(items: readonly { quantity?: number | null; unitPrice?: number | null }[]): number {
  return items.reduce((sum, i) => sum + itemAmount(i.quantity, i.unitPrice), 0);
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

/** One vendor quote, as the comparison reads it. `total` is in paise, with GST. */
export interface QuoteInput {
  key: string;
  vendor: string;
  total: number;
  deliveryDays?: number | null;
  validUntil?: string;
}

/** One quote of the comparison, with what makes it stand out. */
export interface QuoteCompared {
  key: string;
  /** The amount above the lowest quote that is still valid. 0 for the lowest. */
  aboveLowest: number;
  lowest: boolean;
  fastest: boolean;
  /** The quote passed its last valid day. */
  expired: boolean;
}

/**
 * The quotes of a request, compared. The lowest and the fastest come from the quotes that are still valid. When
 * each quote has expired, the comparison reads all of them, so the page still names a lowest one.
 */
export function compareQuotes(quotes: readonly QuoteInput[], today: string): QuoteCompared[] {
  const expired = (q: QuoteInput) => !!q.validUntil && q.validUntil < today;
  const priced = quotes.filter((q) => q.total > 0);
  const live = priced.filter((q) => !expired(q));
  const pool = live.length ? live : priced;
  const low = pool.length ? Math.min(...pool.map((q) => q.total)) : 0;
  const days = pool.map((q) => q.deliveryDays).filter((d): d is number => typeof d === "number" && d >= 0);
  const fast = days.length > 1 ? Math.min(...days) : null;
  return quotes.map((q) => ({
    key: q.key,
    aboveLowest: pool.includes(q) ? q.total - low : Math.max(0, q.total - low),
    lowest: pool.length > 1 && pool.includes(q) && q.total === low,
    fastest: fast !== null && pool.includes(q) && q.deliveryDays === fast && days.filter((d) => d === fast).length < days.length,
    expired: expired(q),
  }));
}

/** The key of the quote that the approver sees chosen first: the lowest valid quote, or the first one. */
export function suggestedQuote(quotes: readonly QuoteInput[], today: string): string | null {
  const compared = compareQuotes(quotes, today);
  const priced = quotes.filter((q) => q.total > 0);
  if (!priced.length) return null;
  const valid = priced.filter((q) => !compared.find((c) => c.key === q.key)?.expired);
  const pool = valid.length ? valid : priced;
  return pool.reduce((best, q) => (q.total < best.total ? q : best), pool[0]).key;
}

/**
 * The next number of a year for a prefix: `PR-2026-0001`, then one more than the highest number of that year. A
 * number that a person typed in another shape is left out, so it never breaks the count.
 */
export function nextNumber(prefix: "PR" | "PO", existing: readonly (string | null | undefined)[], year: number): string {
  const head = `${prefix}-${year}-`;
  let highest = 0;
  for (const n of existing) {
    if (typeof n !== "string" || !n.startsWith(head)) continue;
    const tail = n.slice(head.length);
    if (/^\d+$/.test(tail)) highest = Math.max(highest, Number(tail));
  }
  return `${head}${String(highest + 1).padStart(4, "0")}`;
}

/** One request, as the summary reads it. */
export interface SummaryInput {
  status: RequestStatus;
  /** The approved amount, in paise. */
  amount: number;
  /** The lowest quote, in paise. 0 when the request has no quote. */
  lowestQuote: number;
  estimate: number;
  neededBy: string;
  decidedOn: string;
}

/** What a request is likely to cost: the approved amount, else the lowest quote, else the estimate. */
export function expectedSpend(r: Pick<SummaryInput, "status" | "amount" | "lowestQuote" | "estimate">): number {
  if ((r.status === "approved" || r.status === "received") && r.amount > 0) return r.amount;
  return r.lowestQuote > 0 ? r.lowestQuote : r.estimate;
}

/** True when a request is not received yet and is needed within `DUE_SOON_DAYS`, or is late. */
export function isDueSoon(r: Pick<SummaryInput, "status" | "neededBy">, today: string): boolean {
  if (r.status === "received" || r.status === "rejected" || !r.neededBy) return false;
  return r.neededBy <= addDays(today, DUE_SOON_DAYS);
}

/** The small summary of the list: what waits, what was approved this month, what is due, and the drafts. */
export function summaryOf(rows: readonly SummaryInput[], today: string) {
  const month = today.slice(0, 7);
  const waiting = rows.filter((r) => r.status === "submitted");
  const approved = rows.filter((r) => (r.status === "approved" || r.status === "received") && r.decidedOn.slice(0, 7) === month);
  return {
    waitingCount: waiting.length,
    waitingSpend: waiting.reduce((s, r) => s + expectedSpend(r), 0),
    approvedCount: approved.length,
    approvedSpend: approved.reduce((s, r) => s + expectedSpend(r), 0),
    dueSoon: rows.filter((r) => isDueSoon(r, today)).length,
    late: rows.filter((r) => isDueSoon(r, today) && r.neededBy < today).length,
    drafts: rows.filter((r) => r.status === "draft").length,
  };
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

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** A date as a person reads it in India and in the US alike: 14 Dec 2026. */
export function dayText(day: string | null | undefined): string {
  if (!day || !/^\d{4}-\d{2}-\d{2}/.test(day)) return "";
  const [y, m, d] = day.slice(0, 10).split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** The name of the month of a day: "December". */
export function monthName(day: string): string {
  const names = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  return names[Number(day.slice(5, 7)) - 1] ?? "";
}

/** When an open request is needed, in words: "Needed by 14 Dec 2026", "Due today", "3 days late". */
export function neededText(neededBy: string, status: RequestStatus, today: string): string {
  if (!neededBy) return "No date";
  if (status === "received" || status === "rejected") return `Needed by ${dayText(neededBy)}`;
  if (neededBy === today) return "Needed today";
  if (neededBy < today) {
    const late = Math.round((Date.parse(today) - Date.parse(neededBy)) / 86_400_000);
    return late === 1 ? "1 day late" : `${late} days late`;
  }
  return `Needed by ${dayText(neededBy)}`;
}
