/**
 * The data of the purchase requests: the rows of the door, the form of the editor, and the one write of each action.
 * Pure: it imports only `./purchase`. The screen passes the door, and the tests pass plain rows.
 *
 * A request is one record of `request`. Its items are records of `request_item`, and its vendor quotes are records
 * of `vendor_quote`. The two lines fields of `request` let ONE write save the request, its items and its quotes
 * together, all or none. A screen write waits for the member to approve it, one card for each write, so one save is
 * one card, and one approval is one card.
 *
 * A removed item or quote keeps its record, marked `removed`, because a delete is a write of its own. The lists
 * leave out each removed record. The request keeps its estimate, its lowest quote and its quote count, so the list
 * of requests reads no item and no quote.
 */
import {
  MAX_ITEMS, MAX_QUOTES, MAX_WRITES, compareQuotes, estimateOf, itemAmount, nextNumber, paiseOf, rupeesText, suggestedQuote,
  type QuoteInput, type RequestStatus,
} from "./purchase";

/** A money value as the store keeps it: whole paise and a currency code. */
export interface Money {
  minor: number;
  currency: string;
}

/** One item line in the editor. The number boxes keep the text that the person typed. */
export interface ItemForm {
  /** A key for React that stays the same while the line is edited. */
  key: string;
  /** The record id. A new line has none. */
  id?: string;
  item: string;
  detail: string;
  unit: string;
  quantity: string;
  price: string;
}

/** One vendor quote in the editor. */
export interface QuoteForm {
  key: string;
  id?: string;
  vendor: string;
  contact: string;
  total: string;
  deliveryDays: string;
  terms: string;
  validUntil: string;
  note: string;
  chosen: boolean;
}

/** One request in the editor and on its page. */
export interface RequestForm {
  id?: string;
  number: string;
  title: string;
  team: string;
  requestedBy: string;
  requesterEmail: string;
  neededBy: string;
  reason: string;
  status: RequestStatus;
  submittedOn: string;
  vendor: string;
  amount: number;
  poNumber: string;
  decidedBy: string;
  decidedOn: string;
  rejectionReason: string;
  receivedOn: string;
  items: ItemForm[];
  quotes: QuoteForm[];
}

/** One request in the list: the fields of the record, with its stored sums. */
export interface RequestRow {
  id: string;
  number: string;
  title: string;
  team: string;
  requestedBy: string;
  requesterEmail: string;
  neededBy: string;
  status: RequestStatus;
  submittedOn: string;
  vendor: string;
  amount: number;
  estimate: number;
  lowestQuote: number;
  quoteCount: number;
  poNumber: string;
  decidedOn: string;
  /** True for a sample of the first open. It is never saved. */
  sample?: boolean;
}

const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const numText = (v: unknown): string => (typeof v === "number" && Number.isFinite(v) ? String(v) : "");
const day = (v: unknown): string => str(v).slice(0, 10);
const minorOf = (v: unknown): number =>
  v && typeof v === "object" && typeof (v as Money).minor === "number" ? Math.round((v as Money).minor) : 0;
const statusText = (v: unknown): RequestStatus =>
  v === "submitted" || v === "approved" || v === "rejected" || v === "received" ? v : "draft";

export function requestRowOf(row: Record<string, unknown>): RequestRow {
  return {
    id: str(row.id),
    number: str(row.number),
    title: str(row.title),
    team: str(row.team),
    requestedBy: str(row.requested_by),
    requesterEmail: str(row.requester_email),
    neededBy: day(row.needed_by),
    status: statusText(row.status),
    submittedOn: day(row.submitted_on),
    vendor: str(row.vendor),
    amount: minorOf(row.amount),
    estimate: minorOf(row.estimate),
    lowestQuote: minorOf(row.lowest_quote),
    quoteCount: typeof row.quote_count === "number" ? row.quote_count : 0,
    poNumber: str(row.po_number),
    decidedOn: day(row.decided_on),
  };
}

let seq = 0;
/** A new key for a line of the editor. */
export function newKey(): string {
  seq += 1;
  return `line-${seq}`;
}

const notRemoved = (r: Record<string, unknown>) => r.removed !== true;
const byPosition = (a: Record<string, unknown>, b: Record<string, unknown>) => (Number(a.position) || 0) - (Number(b.position) || 0);

/** The items of one request, in their saved order, less each removed item. */
export function itemsOf(rows: readonly Record<string, unknown>[]): ItemForm[] {
  return rows.filter(notRemoved).sort(byPosition).map((row) => ({
    key: newKey(),
    id: str(row.id) || undefined,
    item: str(row.item),
    detail: str(row.detail),
    unit: str(row.unit),
    quantity: numText(row.quantity),
    price: row.unit_price ? rupeesText(minorOf(row.unit_price)) : "",
  }));
}

/** The vendor quotes of one request, in their saved order, less each removed quote. */
export function quotesOf(rows: readonly Record<string, unknown>[]): QuoteForm[] {
  return rows.filter(notRemoved).sort(byPosition).map((row) => ({
    key: newKey(),
    id: str(row.id) || undefined,
    vendor: str(row.vendor),
    contact: str(row.contact),
    total: row.total ? rupeesText(minorOf(row.total)) : "",
    deliveryDays: numText(row.delivery_days),
    terms: str(row.payment_terms),
    validUntil: day(row.valid_until),
    note: str(row.note),
    chosen: row.chosen === true,
  }));
}

export function requestFormOf(row: Record<string, unknown>, items: ItemForm[], quotes: QuoteForm[]): RequestForm {
  return {
    id: str(row.id) || undefined,
    number: str(row.number),
    title: str(row.title),
    team: str(row.team),
    requestedBy: str(row.requested_by),
    requesterEmail: str(row.requester_email),
    neededBy: day(row.needed_by),
    reason: str(row.reason),
    status: statusText(row.status),
    submittedOn: day(row.submitted_on),
    vendor: str(row.vendor),
    amount: minorOf(row.amount),
    poNumber: str(row.po_number),
    decidedBy: str(row.decided_by),
    decidedOn: day(row.decided_on),
    rejectionReason: str(row.rejection_reason),
    receivedOn: day(row.received_on),
    items,
    quotes,
  };
}

export function emptyItem(): ItemForm {
  return { key: newKey(), item: "", detail: "", unit: "", quantity: "1", price: "" };
}

export function emptyQuote(): QuoteForm {
  return { key: newKey(), vendor: "", contact: "", total: "", deliveryDays: "", terms: "", validUntil: "", note: "", chosen: false };
}

/** A new request: the next number of the year, in the name of the member, with one empty item. */
export function newRequest(existing: readonly string[], today: string, me: { name?: string; email?: string } | null): RequestForm {
  return {
    number: nextNumber("PR", existing, Number(today.slice(0, 4))),
    title: "", team: "", requestedBy: me?.name || me?.email || "", requesterEmail: me?.email || "",
    neededBy: "", reason: "", status: "draft", submittedOn: "", vendor: "", amount: 0, poNumber: "",
    decidedBy: "", decidedOn: "", rejectionReason: "", receivedOn: "",
    items: [emptyItem()], quotes: [],
  };
}

/** A number that a person typed, or null for an empty box. Text that is no number reads as NaN. */
export function numberOf(text: string): number | null {
  const clean = text.replace(/[,\s]/g, "");
  if (clean === "") return null;
  const n = Number(clean);
  return Number.isFinite(n) ? n : Number.NaN;
}

/** The estimated cost of the items of a form, in paise. */
export function formEstimate(form: Pick<RequestForm, "items">): number {
  return estimateOf(form.items.map((i) => ({ quantity: numberOf(i.quantity), unitPrice: paiseOf(i.price) })));
}

/** The estimated cost of one item of a form, in paise. */
export function itemTotal(item: ItemForm): number {
  return itemAmount(numberOf(item.quantity), paiseOf(item.price));
}

/** The quotes of a form, as the comparison reads them. */
export function quoteInputs(form: Pick<RequestForm, "quotes">): QuoteInput[] {
  return form.quotes.map((q) => {
    const days = numberOf(q.deliveryDays);
    return { key: q.key, vendor: q.vendor, total: paiseOf(q.total) ?? 0, deliveryDays: days !== null && !Number.isNaN(days) ? days : null, validUntil: q.validUntil };
  });
}

/** The lowest priced quote of a form, in paise, or 0. Expired quotes count only when every quote has expired. */
export function lowestQuote(form: Pick<RequestForm, "quotes">, today: string): number {
  const inputs = quoteInputs(form);
  const key = suggestedQuote(inputs, today);
  return inputs.find((q) => q.key === key)?.total ?? 0;
}

const vendorKey = (s: string) => s.trim().toLowerCase();

/**
 * What stops the request from being saved: a field key, `item:<key>` or `quote:<key>`, to its words. Empty means it
 * can go. With `send`, the request must also hold an item and a quote, because the approver needs both.
 * `before` is the request as it was read: one save writes at most `MAX_WRITES` new, changed or removed lines.
 */
export function formProblems(form: RequestForm, send: boolean, before?: RequestForm): Record<string, string> {
  const out: Record<string, string> = {};
  if (!form.title.trim()) out.title = "Say what you want to buy.";
  if (!form.number.trim()) out.number = "Give the request a number.";
  for (const item of form.items) {
    const qty = numberOf(item.quantity);
    const problem = !item.item.trim()
      ? "Name the item."
      : qty === null || Number.isNaN(qty) || !(qty > 0)
        ? "Enter a quantity above 0."
        : item.price.trim() && paiseOf(item.price) === null
          ? "Enter a price in rupees, such as 1250.50."
          : null;
    if (problem) out[`item:${item.key}`] = problem;
  }
  const seen = new Set<string>();
  for (const q of form.quotes) {
    const days = numberOf(q.deliveryDays);
    const vendor = vendorKey(q.vendor);
    const problem = !vendor
      ? "Name the vendor."
      : seen.has(vendor)
        ? "This vendor already has a quote here. Change that quote instead."
        : !(paiseOf(q.total) ?? 0)
          ? "Enter the total that the vendor quoted, in rupees."
          : days !== null && (Number.isNaN(days) || days < 0)
            ? "Enter the delivery time as a number of days."
            : null;
    if (vendor) seen.add(vendor);
    if (problem) out[`quote:${q.key}`] = problem;
  }
  if (form.items.length > MAX_ITEMS) out.items = `A request holds up to ${MAX_ITEMS} items.`;
  else if (send && form.items.length === 0) out.items = "Add at least one item before you send the request.";
  if (form.quotes.length > MAX_QUOTES) out.quotes = `A request holds up to ${MAX_QUOTES} quotes.`;
  else if (send && form.quotes.length === 0) out.quotes = "Add at least one vendor quote. The approver chooses from the quotes.";
  if (!out.items && !out.quotes && lineWrites(form, before).length > MAX_WRITES) {
    out.items = `One save changes at most ${MAX_WRITES} items and quotes. Save the changes you have, then make the rest.`;
  }
  return out;
}

const INR = (minor: number): Money => ({ minor, currency: "INR" });
const orNull = (s: string): string | null => (s.trim() ? s.trim() : null);

function itemData(item: ItemForm, position: number): Record<string, unknown> {
  const price = paiseOf(item.price);
  return {
    item: item.item.trim(),
    detail: orNull(item.detail),
    unit: orNull(item.unit),
    quantity: numberOf(item.quantity),
    unit_price: price === null ? null : INR(price),
    position,
  };
}

function quoteData(q: QuoteForm, position: number): Record<string, unknown> {
  const days = numberOf(q.deliveryDays);
  return {
    vendor: q.vendor.trim(),
    contact: orNull(q.contact),
    total: INR(paiseOf(q.total) ?? 0),
    delivery_days: days === null || Number.isNaN(days) ? null : days,
    payment_terms: orNull(q.terms),
    valid_until: q.validUntil || null,
    note: orNull(q.note),
    position,
  };
}

const sameData = (a: Record<string, unknown>, b: Record<string, unknown>) => JSON.stringify(a) === JSON.stringify(b);
const noNulls = (d: Record<string, unknown>) => Object.fromEntries(Object.entries(d).filter(([, v]) => v !== null));

/** The writes of one lines field: each new line, each changed line, and each line taken out, marked `removed`. */
function linesFor<T extends { id?: string }>(
  now: readonly T[], was: readonly T[] | undefined, isNew: boolean, data: (line: T, position: number) => Record<string, unknown>,
): Record<string, unknown>[] {
  const old = new Map((was ?? []).map((l, i) => [l.id, data(l, i + 1)]));
  const out: Record<string, unknown>[] = [];
  now.forEach((line, i) => {
    const next = data(line, i + 1);
    // A new line leaves out each empty value, as a new request does, so the store keeps no null.
    if (isNew || !line.id) out.push({ data: noNulls(next) });
    else if (!old.has(line.id) || !sameData(old.get(line.id) as Record<string, unknown>, next)) out.push({ id: line.id, data: next });
  });
  if (!isNew) {
    const kept = new Set(now.map((l) => l.id).filter(Boolean));
    for (const l of was ?? []) if (l.id && !kept.has(l.id)) out.push({ id: l.id, data: { removed: true } });
  }
  return out;
}

/** Each line write of one save, of the items and the quotes together. The count of one write is the sum. */
export function lineWrites(form: RequestForm, before?: RequestForm): Record<string, unknown>[] {
  const isNew = !form.id;
  return [...linesFor(form.items, before?.items, isNew, itemData), ...linesFor(form.quotes, before?.quotes, isNew, quoteData)];
}

export interface Plan {
  /** `object:request.create` or `object:request.update`. */
  action: string;
  args: Record<string, unknown>;
}

/**
 * The one write of a save: the request, its sums, its items and its quotes. With `send` the request goes for
 * approval. A rejected request that is saved goes back to a draft, and a send clears the old decision and its
 * reason. An update writes `status` only when it changes, so a save never writes over a decision with an old status.
 */
export function savePlan(form: RequestForm, send: boolean, today: string, before?: RequestForm): Plan {
  const status: RequestStatus = send ? "submitted" : form.status === "rejected" ? "draft" : form.status;
  const data: Record<string, unknown> = {
    number: form.number.trim(),
    title: form.title.trim(),
    team: orNull(form.team),
    requested_by: orNull(form.requestedBy),
    requester_email: orNull(form.requesterEmail),
    needed_by: form.neededBy || null,
    reason: orNull(form.reason),
    estimate: INR(formEstimate(form)),
    lowest_quote: INR(lowestQuote(form, today)),
    quote_count: form.quotes.length,
  };
  if (!form.id || status !== form.status) data.status = status;
  if (send && form.status !== "submitted") data.submitted_on = today;
  if (form.status === "rejected") {
    data.decided_by = null;
    data.decided_on = null;
    if (send) data.rejection_reason = null;
  }
  const items = linesFor(form.items, before?.items, !form.id, itemData);
  const quotes = linesFor(form.quotes, before?.quotes, !form.id, quoteData);
  if (!form.id) {
    // A create leaves out each empty value, so the store keeps no null.
    return { action: "object:request.create", args: { data: { ...noNulls(data), items, quotes } } };
  }
  return {
    action: "object:request.update",
    args: { id: form.id, data: { ...data, ...(items.length ? { items } : {}), ...(quotes.length ? { quotes } : {}) } },
  };
}

/** Who decides, and on which day. */
export interface Decider {
  name: string;
  today: string;
}

/**
 * The one write of an approval: the status, the PO number, the chosen vendor and its total, who approved and when,
 * and the chosen mark on the quotes. Each quote whose mark changes is one line of the same write.
 */
export function approvePlan(form: RequestForm, chosenKey: string, poNumber: string, by: Decider): Plan | null {
  const chosen = form.quotes.find((q) => q.key === chosenKey);
  if (!form.id || !chosen) return null;
  const quotes = form.quotes
    .filter((q) => q.id && q.chosen !== (q.key === chosenKey))
    .map((q) => ({ id: q.id, data: { chosen: q.key === chosenKey } }));
  return {
    action: "object:request.update",
    args: {
      id: form.id,
      data: {
        status: "approved", po_number: poNumber, vendor: chosen.vendor.trim(), amount: INR(paiseOf(chosen.total) ?? 0),
        decided_by: by.name || null, decided_on: by.today, rejection_reason: null,
        ...(quotes.length ? { quotes } : {}),
      },
    },
  };
}

/** What stops a rejection: the requester needs a reason to act on. Null when it can go. */
export function rejectProblem(reason: string): string | null {
  return reason.trim().length < 5 ? "Say why, so the requester knows what to change." : null;
}

/** The one write of a rejection, with its reason. */
export function rejectPlan(form: RequestForm, reason: string, by: Decider): Plan | null {
  if (!form.id || rejectProblem(reason)) return null;
  return {
    action: "object:request.update",
    args: { id: form.id, data: { status: "rejected", rejection_reason: reason.trim(), decided_by: by.name || null, decided_on: by.today } },
  };
}

/** The one write that marks the goods of an approved request as received. */
export function receivedPlan(form: RequestForm, today: string): Plan | null {
  if (!form.id || form.status !== "approved") return null;
  return { action: "object:request.update", args: { id: form.id, data: { status: "received", received_on: today } } };
}

/** The next PO number of the year, from the PO numbers that the requests hold. */
export function nextPo(rows: readonly { poNumber: string }[], today: string): string {
  return nextNumber("PO", rows.map((r) => r.poNumber), Number(today.slice(0, 4)));
}

/** The row of a form, for the list and the summary. */
export function rowOf(form: RequestForm, today: string, sample = false): RequestRow {
  return {
    id: form.id ?? "", number: form.number, title: form.title, team: form.team, requestedBy: form.requestedBy,
    requesterEmail: form.requesterEmail, neededBy: form.neededBy, status: form.status, submittedOn: form.submittedOn,
    vendor: form.vendor, amount: form.amount, estimate: formEstimate(form), lowestQuote: lowestQuote(form, today),
    quoteCount: form.quotes.length, poNumber: form.poNumber, decidedOn: form.decidedOn, ...(sample ? { sample } : {}),
  };
}

/** The quote that the comparison opens with: the chosen one, else the lowest valid one. */
export function firstChoice(form: RequestForm, today: string): string | null {
  return form.quotes.find((q) => q.chosen)?.key ?? suggestedQuote(quoteInputs(form), today);
}

/** The comparison of the quotes of a form, by key. */
export function comparisonOf(form: RequestForm, today: string) {
  return new Map(compareQuotes(quoteInputs(form), today).map((c) => [c.key, c]));
}

/**
 * What a decision and a save rest on: the status, the decision, and each item and quote by record id, with the
 * values that make the sums. The React keys of the editor are not part of it, so two reads of one record match.
 */
function basis(form: RequestForm): string {
  return JSON.stringify({
    status: form.status, po: form.poNumber, vendor: form.vendor, amount: form.amount, decidedOn: form.decidedOn,
    items: form.items.map((i) => [i.id ?? "", i.item, i.quantity, i.price]),
    quotes: form.quotes.map((q) => [q.id ?? "", q.vendor, q.total, q.deliveryDays, q.validUntil, q.chosen]),
  });
}

/**
 * True when the request changed in the store after the page read it: another member decided it, or changed its
 * items, its quotes or its sums. `fresh` is null when the request is gone. The screen reads the request again just
 * before each save and each decision, and writes nothing when this is true. The approval card of the write still
 * leaves a short window: the platform has no stale check for a screen write.
 */
export function changedSince(read: RequestForm, fresh: RequestForm | null): boolean {
  return !fresh || basis(read) !== basis(fresh);
}

/** The id of a record that a create answered: `{ id }` or `{ record: { id } }`. */
export function createdId(answer: unknown): string | null {
  const a = answer as { id?: unknown; record?: { id?: unknown } } | null;
  const id = a?.id ?? a?.record?.id;
  return typeof id === "string" && id ? id : null;
}
