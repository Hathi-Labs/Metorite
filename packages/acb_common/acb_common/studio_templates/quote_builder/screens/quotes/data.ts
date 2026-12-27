/**
 * The data of the quote builder: the rows of the door, the form of the editor, and the one write of a save.
 * Pure: it imports only `./quote`. The screen passes the door, and the tests pass plain rows.
 *
 * A quote is one record of `quote` and its lines, records of `quote_line`. The lines field of `quote` lets ONE
 * write save the quote and each new, changed or removed line together, all or none. A screen write waits for the
 * member to approve it, one card for each write, so one save is one card.
 *
 * A removed line keeps its record, marked `removed`, because a delete is a write of its own. The list of lines
 * leaves out each removed line. The quote keeps its `total`, so the list of quotes reads no line.
 */
import {
  DEFAULT_GST, MAX_LINES, VALID_DAYS, addDays, lineProblem, nextQuoteNumber, paiseOf, quoteTotals, rupeesText, type QuoteStatus,
} from "./quote";

/** A money value as the store keeps it: whole paise and a currency code. */
export interface Money {
  minor: number;
  currency: string;
}

/** One line in the editor. The number boxes keep the text that the person typed. */
export interface LineForm {
  /** A key for React that stays the same while the line is edited. */
  key: string;
  /** The record id. A new line has none. */
  id?: string;
  item: string;
  detail: string;
  unit: string;
  quantity: string;
  price: string;
  discount: string;
}

/** One quote in the editor. */
export interface QuoteForm {
  id?: string;
  number: string;
  customer: string;
  company: string;
  email: string;
  phone: string;
  address: string;
  issuedOn: string;
  validUntil: string;
  status: QuoteStatus;
  discount: string;
  tax: string;
  terms: string;
  lines: LineForm[];
}

/** One quote in the list: the fields of the record, with its stored total. */
export interface QuoteRow {
  id: string;
  number: string;
  customer: string;
  company: string;
  email: string;
  issuedOn: string;
  validUntil: string;
  status: QuoteStatus;
  total: number;
  /** True for a sample of the first open. It is never saved. */
  sample?: boolean;
}

const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const numText = (v: unknown): string => (typeof v === "number" && Number.isFinite(v) ? String(v) : "");
const minorOf = (v: unknown): number =>
  v && typeof v === "object" && typeof (v as Money).minor === "number" ? Math.round((v as Money).minor) : 0;
const statusText = (v: unknown): QuoteStatus =>
  v === "sent" || v === "accepted" || v === "declined" ? v : "draft";

/** The id of a relation value: `{ id }`, or a bare id. */
export function linkOf(v: unknown): string {
  if (typeof v === "string") return v;
  if (v && typeof v === "object" && typeof (v as { id?: unknown }).id === "string") return (v as { id: string }).id;
  return "";
}

export function quoteRowOf(row: Record<string, unknown>): QuoteRow {
  return {
    id: str(row.id),
    number: str(row.number),
    customer: str(row.customer),
    company: str(row.company),
    email: str(row.email),
    issuedOn: str(row.issued_on).slice(0, 10),
    validUntil: str(row.valid_until).slice(0, 10),
    status: statusText(row.status),
    total: minorOf(row.total),
  };
}

let seq = 0;
/** A new key for a line of the editor. */
export function newKey(): string {
  seq += 1;
  return `line-${seq}`;
}

export function lineFormOf(row: Record<string, unknown>): LineForm {
  const price = minorOf(row.unit_price);
  return {
    key: newKey(),
    id: str(row.id) || undefined,
    item: str(row.item),
    detail: str(row.detail),
    unit: str(row.unit),
    quantity: numText(row.quantity),
    price: row.unit_price ? rupeesText(price) : "",
    discount: numText(row.discount_percent),
  };
}

/** The lines of one quote, in their saved order, less each removed line. */
export function linesOf(rows: readonly Record<string, unknown>[]): LineForm[] {
  return rows
    .filter((r) => r.removed !== true)
    .sort((a, b) => (Number(a.position) || 0) - (Number(b.position) || 0))
    .map(lineFormOf);
}

export function quoteFormOf(row: Record<string, unknown>, lines: LineForm[]): QuoteForm {
  return {
    id: str(row.id) || undefined,
    number: str(row.number),
    customer: str(row.customer),
    company: str(row.company),
    email: str(row.email),
    phone: str(row.phone),
    address: str(row.address),
    issuedOn: str(row.issued_on).slice(0, 10),
    validUntil: str(row.valid_until).slice(0, 10),
    status: statusText(row.status),
    discount: numText(row.discount_percent),
    tax: typeof row.tax_percent === "number" ? String(row.tax_percent) : String(DEFAULT_GST),
    terms: str(row.terms),
    lines,
  };
}

export function emptyLine(): LineForm {
  return { key: newKey(), item: "", detail: "", unit: "", quantity: "1", price: "", discount: "" };
}

/** A new quote: the next number of the year, issued today and valid for `VALID_DAYS` days. */
export function newQuote(existing: readonly string[], today: string): QuoteForm {
  return {
    number: nextQuoteNumber(existing, Number(today.slice(0, 4))),
    customer: "", company: "", email: "", phone: "", address: "",
    issuedOn: today, validUntil: addDays(today, VALID_DAYS), status: "draft",
    discount: "", tax: String(DEFAULT_GST),
    terms: "Prices are valid until the date above. Payment is due in 30 days from the invoice.",
    lines: [emptyLine()],
  };
}

/** A number that a person typed, or null for an empty box. Text that is no number reads as NaN. */
export function numberOf(text: string): number | null {
  const clean = text.replace(/[,\s%]/g, "");
  if (clean === "") return null;
  const n = Number(clean);
  return Number.isFinite(n) ? n : Number.NaN;
}

/** The arithmetic input of a line of the form. */
export function lineInput(line: LineForm) {
  const price = paiseOf(line.price);
  return { item: line.item, quantity: numberOf(line.quantity), unitPrice: price, discountPercent: numberOf(line.discount) ?? 0 };
}

/** The totals of the form, in paise. */
export function formTotals(form: QuoteForm) {
  return quoteTotals(form.lines.map(lineInput), numberOf(form.discount) ?? 0, numberOf(form.tax) ?? 0);
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/**
 * What stops the quote from being saved: a field key, or `line:<key>`, to its words. Empty means it can go.
 * `before` is the quote as it was read: one save writes at most `MAX_LINES` new, changed or removed lines.
 */
export function formProblems(form: QuoteForm, before?: QuoteForm): Record<string, string> {
  const out: Record<string, string> = {};
  if (!form.number.trim()) out.number = "Give the quote a number.";
  if (!form.customer.trim()) out.customer = "Name the customer.";
  if (form.email.trim() && !EMAIL.test(form.email.trim())) out.email = "Enter an email such as name@company.in.";
  const discount = numberOf(form.discount);
  if (discount !== null && !(discount >= 0 && discount <= 100)) out.discount = "A discount is 0 to 100%.";
  const tax = numberOf(form.tax);
  if (tax === null || !(tax >= 0 && tax <= 100)) out.tax = "Choose a GST rate.";
  if (form.validUntil && form.issuedOn && form.validUntil < form.issuedOn) out.validUntil = "The quote must be valid on the day it is issued.";
  for (const line of form.lines) {
    const input = lineInput(line);
    const problem = Number.isNaN(input.quantity) || Number.isNaN(input.discountPercent)
      ? "Enter numbers only."
      : line.price.trim() && input.unitPrice === null
        ? "Enter a unit price in rupees, such as 1250.50."
        : lineProblem({ ...input, unitPrice: input.unitPrice });
    if (problem) out[`line:${line.key}`] = problem;
  }
  if (form.lines.length === 0 && form.status !== "draft") out.lines = "Add at least one line before you send the quote.";
  else if (lineWrites(form, before).length > MAX_LINES) {
    out.lines = `One save changes at most ${MAX_LINES} lines. Save the changes you have, then make the rest.`;
  }
  return out;
}

const INR = (minor: number): Money => ({ minor, currency: "INR" });
const orNull = (s: string): string | null => (s.trim() ? s.trim() : null);

/** The data of one line for the store. */
function lineData(line: LineForm, position: number): Record<string, unknown> {
  const input = lineInput(line);
  return {
    item: line.item.trim(),
    detail: orNull(line.detail),
    unit: orNull(line.unit),
    quantity: input.quantity,
    unit_price: INR(input.unitPrice ?? 0),
    discount_percent: input.discountPercent || null,
    position,
  };
}

const sameData = (a: Record<string, unknown>, b: Record<string, unknown>) => JSON.stringify(a) === JSON.stringify(b);

export interface SavePlan {
  /** `object:quote.create` or `object:quote.update`. */
  action: string;
  args: Record<string, unknown>;
}

/**
 * The lines that one save writes. A new quote sends every line as new. A saved quote sends each new line, each
 * changed line, and each line that the person took out, marked `removed`. An unchanged line is not sent.
 */
export function lineWrites(form: QuoteForm, before?: QuoteForm): Record<string, unknown>[] {
  const old = new Map((before?.lines ?? []).map((l, i) => [l.id, lineData(l, i + 1)]));
  const out: Record<string, unknown>[] = [];
  form.lines.forEach((line, i) => {
    const next = lineData(line, i + 1);
    // A new line leaves out each empty value, as a new quote does, so the store keeps no null.
    if (!form.id || !line.id) out.push({ data: Object.fromEntries(Object.entries(next).filter(([, v]) => v !== null)) });
    else if (!old.has(line.id) || !sameData(old.get(line.id) as Record<string, unknown>, next)) out.push({ id: line.id, data: next });
  });
  if (form.id) {
    const kept = new Set(form.lines.map((l) => l.id).filter(Boolean));
    for (const l of before?.lines ?? []) if (l.id && !kept.has(l.id)) out.push({ id: l.id, data: { removed: true } });
  }
  return out;
}

/**
 * The one write of a save: the quote, its total and `lineWrites`. `before` is the quote as it was read.
 */
export function savePlan(form: QuoteForm, before?: QuoteForm): SavePlan {
  const totals = formTotals(form);
  const data: Record<string, unknown> = {
    number: form.number.trim(),
    customer: form.customer.trim(),
    company: orNull(form.company),
    email: orNull(form.email),
    phone: orNull(form.phone),
    address: orNull(form.address),
    issued_on: form.issuedOn || null,
    valid_until: form.validUntil || null,
    status: form.status,
    discount_percent: numberOf(form.discount) || null,
    tax_percent: numberOf(form.tax) ?? 0,
    terms: orNull(form.terms),
    total: INR(totals.total),
  };
  const lines = lineWrites(form, before);
  if (!form.id) {
    // A create leaves out each empty value, so the store keeps no null.
    for (const k of Object.keys(data)) if (data[k] === null) delete data[k];
    return { action: "object:quote.create", args: { data: { ...data, lines } } };
  }
  return { action: "object:quote.update", args: { id: form.id, data: lines.length ? { ...data, lines } : data } };
}

/** True when two reads of one quote hold the same values. Each read gives a line a new `key`, so the key does not count. */
export function sameStored(a: QuoteForm, b: QuoteForm): boolean {
  const text = (f: QuoteForm) => JSON.stringify(f, (k, v: unknown) => (k === "key" ? undefined : v));
  return text(a) === text(b);
}

/** The id of a record that a create answered: `{ id }` or `{ record: { id } }`. */
export function createdId(answer: unknown): string | null {
  const a = answer as { id?: unknown; record?: { id?: unknown } } | null;
  const id = a?.id ?? a?.record?.id;
  return typeof id === "string" && id ? id : null;
}
