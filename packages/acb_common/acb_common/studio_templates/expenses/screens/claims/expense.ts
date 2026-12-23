/**
 * The rules of an expense claim. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * Every amount is in paise, a whole number, so a sum never drifts by a fraction of a rupee. A claim moves:
 *
 *   draft -> submitted (waits for approval) -> approved (waits for payment) -> paid (with a date and a reference)
 *                                           -> rejected (with a reason) -> draft or submitted again
 *
 * A claim holds its expense lines: the day, the category, the amount and the reason of each one. Its receipts are
 * files of the claim itself. Another person approves it, and finance marks it paid.
 */

/** The most expense lines on one claim. */
export const MAX_LINES = 30;
/** The most line writes in one save: the Studio door saves a record and up to 49 lines in one write. */
export const MAX_WRITES = 49;
/** The most receipts of one claim: a `many` file field holds at most 20 files. */
export const MAX_RECEIPTS = 20;
/** The types of a receipt that the store takes: a photo or a PDF. */
export const RECEIPT_TYPES = "image/*,.pdf";

export type ClaimStatus = "draft" | "submitted" | "approved" | "rejected" | "paid";

/** Each status of a claim, in the order a claim moves through them. `badge` is a variant of the kit `Badge`. */
export const STATUSES: readonly { id: ClaimStatus; label: string; badge: "secondary" | "warning" | "success" | "destructive" | "default" }[] = [
  { id: "draft", label: "Draft", badge: "secondary" },
  { id: "submitted", label: "Waiting for approval", badge: "warning" },
  { id: "approved", label: "Approved, to pay", badge: "success" },
  { id: "rejected", label: "Rejected", badge: "destructive" },
  { id: "paid", label: "Paid", badge: "default" },
];

/** The status of a stored value. A missing or unknown value reads as a draft. */
export function statusOf(value: unknown) {
  return STATUSES.find((s) => s.id === value) ?? STATUSES[0];
}

/** True when the person who filed the claim may still change it. An approved claim waits for payment, so it is closed. */
export function isEditable(status: ClaimStatus): boolean {
  return status === "draft" || status === "submitted" || status === "rejected";
}

export type Category = "travel" | "local" | "meals" | "lodging" | "fuel" | "phone" | "supplies" | "other";

/** The categories of an expense, with the words a member reads. */
export const CATEGORIES: readonly { id: Category; label: string }[] = [
  { id: "travel", label: "Travel" },
  { id: "local", label: "Local travel" },
  { id: "meals", label: "Meals" },
  { id: "lodging", label: "Hotel" },
  { id: "fuel", label: "Fuel" },
  { id: "phone", label: "Phone and internet" },
  { id: "supplies", label: "Office supplies" },
  { id: "other", label: "Other" },
];

/** The category of a stored value, or null for a missing or unknown one. */
export function categoryOf(value: unknown): Category | null {
  return CATEGORIES.find((c) => c.id === value)?.id ?? null;
}

/** The words of a category. */
export function categoryLabel(value: unknown): string {
  return CATEGORIES.find((c) => c.id === value)?.label ?? "No category";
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

/** The sum of the amounts of some lines, in paise. A line with no amount counts as 0. */
export function totalOf(lines: readonly { amount: number | null }[]): number {
  return lines.reduce((sum, l) => sum + (l.amount !== null && Number.isFinite(l.amount) && l.amount > 0 ? Math.round(l.amount) : 0), 0);
}

/** The amount of each category of some lines, the largest first. A category with nothing spent is left out. */
export function byCategory(lines: readonly { category: Category | "" | null; amount: number | null }[]): { category: Category; amount: number }[] {
  const sums = new Map<Category, number>();
  for (const l of lines) {
    if (!l.category || l.amount === null || !(l.amount > 0)) continue;
    sums.set(l.category, (sums.get(l.category) ?? 0) + Math.round(l.amount));
  }
  return [...sums.entries()].map(([category, amount]) => ({ category, amount })).sort((a, b) => b.amount - a.amount);
}

/**
 * The next number of a year: `CLM-2026-0001`, then one more than the highest number of that year. A number that a
 * person typed in another shape is left out, so it never breaks the count.
 */
export function nextNumber(existing: readonly (string | null | undefined)[], year: number): string {
  const head = `CLM-${year}-`;
  let highest = 0;
  for (const n of existing) {
    if (typeof n !== "string" || !n.startsWith(head)) continue;
    const tail = n.slice(head.length);
    if (/^\d+$/.test(tail)) highest = Math.max(highest, Number(tail));
  }
  return `${head}${String(highest + 1).padStart(4, "0")}`;
}

/** One claim, as the summary reads it. */
export interface SummaryInput {
  status: ClaimStatus;
  /** The total of the claim, in paise. */
  total: number;
  paidOn: string;
}

/** The small summary of a list: the drafts, what waits for approval, what waits for payment, and what was paid this month. */
export function summaryOf(rows: readonly SummaryInput[], today: string) {
  const month = today.slice(0, 7);
  const of = (s: ClaimStatus) => rows.filter((r) => r.status === s);
  const sum = (list: readonly SummaryInput[]) => list.reduce((s, r) => s + r.total, 0);
  const paid = of("paid").filter((r) => r.paidOn.slice(0, 7) === month);
  return {
    drafts: of("draft").length,
    waitingCount: of("submitted").length,
    waitingAmount: sum(of("submitted")),
    toPayCount: of("approved").length,
    toPayAmount: sum(of("approved")),
    paidCount: paid.length,
    paidAmount: sum(paid),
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

/** The days of some expenses, in words: "3 Dec 2026", or "3 Dec 2026 to 18 Dec 2026". Empty with no day. */
export function spanText(days: readonly string[]): string {
  const known = days.filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d)).sort();
  if (!known.length) return "";
  const first = known[0];
  const last = known[known.length - 1];
  return first === last ? dayText(first) : `${dayText(first)} to ${dayText(last)}`;
}
