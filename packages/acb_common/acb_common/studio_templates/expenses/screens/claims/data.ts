/**
 * The data of the expense claims: the rows of the door, the form of the editor, and the one write of each action.
 * Pure: it imports only `./expense`. The screen passes the door, and the tests pass plain rows.
 *
 * A claim is one record of `claim`. Its expenses are records of `expense_line`. The lines field of `claim` lets ONE
 * write save the claim and its expenses together, all or none. Its receipts are the `many` file field `receipts` of
 * the claim. The parent page uploads each receipt, and the save claims it, in the same one write. A screen write
 * waits for the member to approve it, one card for each write, so one save is one card, and one decision is one card.
 *
 * A removed expense keeps its record, marked `removed`, because a delete is a write of its own. The lists leave out
 * each removed record. The claim keeps its total and its count of expenses, so the list of claims reads no line.
 */
import {
  MAX_LINES, MAX_RECEIPTS, MAX_WRITES, categoryOf, isEditable, nextNumber, paiseOf, rupeesText, totalOf, type Category, type ClaimStatus,
} from "./expense";

/** A money value as the store keeps it: whole paise and a currency code. */
export interface Money {
  minor: number;
  currency: string;
}

/** One expense in the editor. The amount box keeps the text that the person typed. */
export interface LineForm {
  /** A key for React that stays the same while the line is edited. */
  key: string;
  /** The record id. A new line has none. */
  id?: string;
  spentOn: string;
  category: Category | "";
  amount: string;
  reason: string;
}

/**
 * One receipt of a claim. A saved receipt has its id only: its name shows when the page opens the file. A receipt
 * that the member picked on this page also has its name, its type and its size. `id` is null for a pick in the
 * draft preview, which uploads nothing, so a save never writes it.
 */
export interface Receipt {
  key: string;
  id: string | null;
  name: string;
  mime: string;
  size: number;
}

/** One claim in the editor and on its page. */
export interface ClaimForm {
  id?: string;
  number: string;
  title: string;
  claimant: string;
  claimantEmail: string;
  team: string;
  note: string;
  status: ClaimStatus;
  submittedOn: string;
  decidedBy: string;
  decidedByEmail: string;
  decidedOn: string;
  rejectionReason: string;
  paidOn: string;
  paymentRef: string;
  paidBy: string;
  /** The total of the claim as the store keeps it, in paise. A save writes it, so the stale check compares it. */
  storedTotal: number;
  /** The count of expenses as the store keeps it. A save writes it, so the stale check compares it. */
  storedLineCount: number;
  lines: LineForm[];
  receipts: Receipt[];
}

/** One claim in a list: the fields of the record, with its stored sums. */
export interface ClaimRow {
  id: string;
  number: string;
  title: string;
  claimant: string;
  claimantEmail: string;
  team: string;
  status: ClaimStatus;
  submittedOn: string;
  total: number;
  lineCount: number;
  receiptCount: number;
  decidedOn: string;
  paidOn: string;
  paymentRef: string;
  /** True for a sample of the first open. It is never saved. */
  sample?: boolean;
}

const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const day = (v: unknown): string => str(v).slice(0, 10);
const minorOf = (v: unknown): number =>
  v && typeof v === "object" && typeof (v as Money).minor === "number" ? Math.round((v as Money).minor) : 0;
const countOf = (v: unknown): number => (typeof v === "number" ? v : 0);
const statusText = (v: unknown): ClaimStatus =>
  v === "submitted" || v === "approved" || v === "rejected" || v === "paid" ? v : "draft";

/** The file ids of a stored value of `receipts`: a list of `{ id }`. */
export function receiptIds(value: unknown): string[] {
  const list = Array.isArray(value) ? value : value ? [value] : [];
  return list.map((v) => (v && typeof v === "object" ? (v as { id?: unknown }).id : null)).filter((id): id is string => typeof id === "string" && !!id);
}

export function claimRowOf(row: Record<string, unknown>): ClaimRow {
  return {
    id: str(row.id),
    number: str(row.number),
    title: str(row.title),
    claimant: str(row.claimant),
    claimantEmail: str(row.claimant_email),
    team: str(row.team),
    status: statusText(row.status),
    submittedOn: day(row.submitted_on),
    total: minorOf(row.total),
    lineCount: countOf(row.line_count),
    receiptCount: receiptIds(row.receipts).length,
    decidedOn: day(row.decided_on),
    paidOn: day(row.paid_on),
    paymentRef: str(row.payment_ref),
  };
}

let seq = 0;
/** A new key for a line or a receipt of the editor. */
export function newKey(): string {
  seq += 1;
  return `line-${seq}`;
}

const notRemoved = (r: Record<string, unknown>) => r.removed !== true;
const byPosition = (a: Record<string, unknown>, b: Record<string, unknown>) => (Number(a.position) || 0) - (Number(b.position) || 0);

/** The expenses of one claim, in their saved order, less each removed one. */
export function linesOf(rows: readonly Record<string, unknown>[]): LineForm[] {
  return rows.filter(notRemoved).sort(byPosition).map((row) => ({
    key: newKey(),
    id: str(row.id) || undefined,
    spentOn: day(row.spent_on),
    category: categoryOf(row.category) ?? "",
    amount: row.amount ? rupeesText(minorOf(row.amount)) : "",
    reason: str(row.reason),
  }));
}

/** The saved receipts of a claim, from the stored value of `receipts`. */
export function receiptsOf(value: unknown): Receipt[] {
  return receiptIds(value).map((id) => ({ key: newKey(), id, name: "", mime: "", size: 0 }));
}

export function claimFormOf(row: Record<string, unknown>, lines: LineForm[]): ClaimForm {
  return {
    id: str(row.id) || undefined,
    number: str(row.number),
    title: str(row.title),
    claimant: str(row.claimant),
    claimantEmail: str(row.claimant_email),
    team: str(row.team),
    note: str(row.note),
    status: statusText(row.status),
    submittedOn: day(row.submitted_on),
    decidedBy: str(row.decided_by),
    decidedByEmail: str(row.decided_by_email),
    decidedOn: day(row.decided_on),
    rejectionReason: str(row.rejection_reason),
    paidOn: day(row.paid_on),
    paymentRef: str(row.payment_ref),
    paidBy: str(row.paid_by),
    storedTotal: minorOf(row.total),
    storedLineCount: countOf(row.line_count),
    lines,
    receipts: receiptsOf(row.receipts),
  };
}

export function emptyLine(today: string): LineForm {
  return { key: newKey(), spentOn: today, category: "", amount: "", reason: "" };
}

/** Who views the page: the name and the email of the session, never typed by a person. */
export interface Viewer {
  name?: string;
  email?: string;
}

/** A new claim: the next number of the year, in the name of the member, with one empty expense of today. */
export function newClaim(existing: readonly string[], today: string, me: Viewer | null): ClaimForm {
  return {
    number: nextNumber(existing, Number(today.slice(0, 4))),
    title: "", claimant: me?.name || me?.email || "", claimantEmail: me?.email || "", team: "", note: "", status: "draft",
    submittedOn: "", decidedBy: "", decidedByEmail: "", decidedOn: "", rejectionReason: "", paidOn: "", paymentRef: "", paidBy: "",
    storedTotal: 0, storedLineCount: 0, lines: [emptyLine(today)], receipts: [],
  };
}

/** The total of the expenses of a form, in paise. */
export function formTotal(form: Pick<ClaimForm, "lines">): number {
  return totalOf(form.lines.map((l) => ({ amount: paiseOf(l.amount) })));
}

/** The amount of one expense of a form, in paise, or 0. */
export function lineAmount(line: LineForm): number {
  return paiseOf(line.amount) ?? 0;
}

/**
 * What stops the claim from being saved: a field key or `line:<key>`, to its words. Empty means it can go. With
 * `send`, the claim must also hold an expense. `before` is the claim as it was read: one save writes at most
 * `MAX_WRITES` new, changed or removed expenses.
 */
export function formProblems(form: ClaimForm, send: boolean, today: string, before?: ClaimForm): Record<string, string> {
  const out: Record<string, string> = {};
  if (!form.title.trim()) out.title = "Give the claim a short title, such as Client visit to Pune.";
  if (!form.number.trim()) out.number = "Give the claim a number.";
  for (const line of form.lines) {
    const amount = paiseOf(line.amount);
    const problem = !line.spentOn
      ? "Enter the day of the expense."
      : line.spentOn > today
        ? "The day of an expense cannot be after today."
        : !line.category
          ? "Choose a category."
          : amount === null || !(amount > 0)
            ? "Enter the amount in rupees, such as 1250.50."
            : !line.reason.trim()
              ? "Say what the expense was for."
              : null;
    if (problem) out[`line:${line.key}`] = problem;
  }
  if (form.lines.length > MAX_LINES) out.lines = `A claim holds up to ${MAX_LINES} expenses. Make a second claim for the rest.`;
  else if (send && form.lines.length === 0) out.lines = "Add at least one expense before you send the claim.";
  if (form.receipts.length > MAX_RECEIPTS) out.receipts = `A claim holds up to ${MAX_RECEIPTS} receipts.`;
  if (!out.lines && lineWrites(form, before).length > MAX_WRITES) {
    out.lines = `One save changes at most ${MAX_WRITES} expenses. Save the changes you have, then make the rest.`;
  }
  return out;
}

const INR = (minor: number): Money => ({ minor, currency: "INR" });
const orNull = (s: string): string | null => (s.trim() ? s.trim() : null);

function lineData(line: LineForm, position: number): Record<string, unknown> {
  const amount = paiseOf(line.amount);
  return {
    spent_on: line.spentOn || null,
    category: line.category || null,
    amount: amount === null ? null : INR(amount),
    reason: line.reason.trim(),
    position,
  };
}

const sameData = (a: Record<string, unknown>, b: Record<string, unknown>) => JSON.stringify(a) === JSON.stringify(b);
const noNulls = (d: Record<string, unknown>) => Object.fromEntries(Object.entries(d).filter(([, v]) => v !== null));

/** The writes of the lines field: each new expense, each changed one, and each one taken out, marked `removed`. */
export function lineWrites(form: Pick<ClaimForm, "id" | "lines">, before?: Pick<ClaimForm, "lines">): Record<string, unknown>[] {
  const isNew = !form.id;
  const old = new Map((before?.lines ?? []).map((l, i) => [l.id, lineData(l, i + 1)]));
  const out: Record<string, unknown>[] = [];
  form.lines.forEach((line, i) => {
    const next = lineData(line, i + 1);
    // A new line leaves out each empty value, as a new claim does, so the store keeps no null.
    if (isNew || !line.id) out.push({ data: noNulls(next) });
    else if (!old.has(line.id) || !sameData(old.get(line.id) as Record<string, unknown>, next)) out.push({ id: line.id, data: next });
  });
  if (!isNew) {
    const kept = new Set(form.lines.map((l) => l.id).filter(Boolean));
    for (const l of before?.lines ?? []) if (l.id && !kept.has(l.id)) out.push({ id: l.id, data: { removed: true } });
  }
  return out;
}

/** The value of `receipts` that a write sends: each receipt with an id. A pick of the preview has none, so it stays out. */
export function receiptsValue(form: Pick<ClaimForm, "receipts">): { id: string }[] {
  return form.receipts.filter((r): r is Receipt & { id: string } => !!r.id).map((r) => ({ id: r.id }));
}

export interface Plan {
  /** `object:claim.create` or `object:claim.update`. */
  action: string;
  args: Record<string, unknown>;
}

/**
 * The one write of a save: the claim, its total, its expenses and its receipts. With `send` the claim goes for
 * approval. A rejected claim that is saved goes back to a draft, and keeps the reason so that the member can act on it.
 * A send clears each old decision and its reason, also when an earlier save made the claim a draft.
 * An update writes `status` only when it changes, so a save never writes over a decision with an old status.
 *
 * An update always names `receipts`, also with no change. The platform then keeps the time of the claim that the
 * card read, and refuses the write when the claim changed before Approve (`record_changed`).
 */
export function savePlan(form: ClaimForm, send: boolean, today: string, before?: ClaimForm): Plan {
  const status: ClaimStatus = send ? "submitted" : form.status === "rejected" ? "draft" : form.status;
  const data: Record<string, unknown> = {
    number: form.number.trim(),
    title: form.title.trim(),
    claimant: orNull(form.claimant),
    claimant_email: orNull(form.claimantEmail),
    team: orNull(form.team),
    note: orNull(form.note),
    total: INR(formTotal(form)),
    line_count: form.lines.length,
  };
  if (!form.id || status !== form.status) data.status = status;
  if (send && form.status !== "submitted") data.submitted_on = today;
  if (send || form.status === "rejected") {
    data.decided_by = null;
    data.decided_by_email = null;
    data.decided_on = null;
  }
  if (send) data.rejection_reason = null;
  const lines = lineWrites(form, before);
  const receipts = receiptsValue(form);
  if (!form.id) {
    // A create leaves out each empty value, so the store keeps no null.
    return { action: "object:claim.create", args: { data: { ...noNulls(data), ...(receipts.length ? { receipts } : {}), lines } } };
  }
  return {
    action: "object:claim.update",
    args: { id: form.id, data: { ...data, receipts, ...(lines.length ? { lines } : {}) } },
  };
}

/** Who decides, and on which day. The name and the email come from the session. */
export interface Decider {
  name: string;
  email: string;
  today: string;
}

/** The words when the session gives the screen no email. */
export const NO_VIEWER = "The app cannot tell who you are, so it cannot take your decision. Open the app again from Metorite.";
/** The words for a claim that names no person who filed it. */
export const NO_CLAIMANT =
  "This claim does not name the person who filed it, so the app cannot check that you did not file it. Ask an admin to correct the claim.";
/** The words when a viewer with no email tries to file or change a claim. */
export const NO_VIEWER_EDIT = "The app cannot tell who you are, so it cannot file a claim in your name. Open the app again from Metorite.";

/**
 * Why the viewer may not approve, reject or pay this claim in the screen, or null when the viewer may. It fails closed:
 * with no viewer email, or with no claimant email, it refuses, because it cannot prove that the two are different.
 */
export function decisionBlock(form: Pick<ClaimForm, "claimantEmail">, viewerEmail: string): string | null {
  const me = viewerEmail.trim().toLowerCase();
  if (!me) return NO_VIEWER;
  const claimant = form.claimantEmail.trim().toLowerCase();
  if (!claimant) return NO_CLAIMANT;
  if (claimant === me) return "You filed this claim, so another person decides it.";
  return null;
}

/**
 * True when the viewer may change the claim: it is still open, and the viewer filed it. A viewer with no email
 * changes no claim, and nobody changes a claim that names no person.
 */
export function mayEdit(form: Pick<ClaimForm, "claimantEmail" | "status">, viewerEmail: string): boolean {
  const me = viewerEmail.trim().toLowerCase();
  return isEditable(form.status) && !!me && form.claimantEmail.trim().toLowerCase() === me;
}

/** The one write of an approval: the status, who approved and when. It names `receipts`, as each update does. */
export function approvePlan(form: ClaimForm, by: Decider): Plan | null {
  if (!form.id || form.status !== "submitted" || decisionBlock(form, by.email)) return null;
  return {
    action: "object:claim.update",
    args: {
      id: form.id,
      data: {
        status: "approved", decided_by: by.name || null, decided_by_email: by.email, decided_on: by.today, rejection_reason: null,
        receipts: receiptsValue(form),
      },
    },
  };
}

/** What stops a rejection: the claimant needs a reason to act on. Null when it can go. */
export function rejectProblem(reason: string): string | null {
  return reason.trim().length < 5 ? "Say why, so the person who filed it knows what to change." : null;
}

/** The one write of a rejection, with its reason. */
export function rejectPlan(form: ClaimForm, reason: string, by: Decider): Plan | null {
  if (!form.id || form.status !== "submitted" || rejectProblem(reason) || decisionBlock(form, by.email)) return null;
  return {
    action: "object:claim.update",
    args: {
      id: form.id,
      data: {
        status: "rejected", rejection_reason: reason.trim(), decided_by: by.name || null, decided_by_email: by.email, decided_on: by.today,
        receipts: receiptsValue(form),
      },
    },
  };
}

/** What stops a payment mark: the day and the reference, by field. Empty means it can go. */
export function paidProblems(form: Pick<ClaimForm, "decidedOn">, paidOn: string, reference: string, today: string): Record<string, string> {
  const out: Record<string, string> = {};
  // Each day is the local day of the person who acts. An approver in a time zone ahead can approve on the tomorrow
  // of finance, so the earliest day is never later than today.
  const first = form.decidedOn && form.decidedOn > today ? today : form.decidedOn;
  if (!paidOn) out.paidOn = "Enter the day of the payment.";
  else if (paidOn > today) out.paidOn = "The day of the payment cannot be after today.";
  else if (first && paidOn < first) out.paidOn = "The day of the payment cannot be before the approval.";
  if (reference.trim().length < 3) out.reference = "Enter the payment reference, such as the UTR number of the transfer.";
  return out;
}

/** The one write that marks an approved claim paid, with the day and the reference of the payment. */
export function paidPlan(form: ClaimForm, paidOn: string, reference: string, by: Decider): Plan | null {
  if (!form.id || form.status !== "approved" || decisionBlock(form, by.email)) return null;
  if (Object.keys(paidProblems(form, paidOn, reference, by.today)).length) return null;
  return {
    action: "object:claim.update",
    args: { id: form.id, data: { status: "paid", paid_on: paidOn, payment_ref: reference.trim(), paid_by: by.name || null, receipts: receiptsValue(form) } },
  };
}

/** The row of a form, for the list and the summary. */
export function rowOf(form: ClaimForm, sample = false): ClaimRow {
  return {
    id: form.id ?? "", number: form.number, title: form.title, claimant: form.claimant, claimantEmail: form.claimantEmail,
    team: form.team, status: form.status, submittedOn: form.submittedOn, total: formTotal(form), lineCount: form.lines.length,
    receiptCount: form.receipts.length, decidedOn: form.decidedOn, paidOn: form.paidOn, paymentRef: form.paymentRef,
    ...(sample ? { sample } : {}),
  };
}

/**
 * What a decision and a save rest on: every field of the claim, with its stored total and count of expenses, each
 * expense with every field, by record id, and the id of each receipt. A save writes each of them, so a change to any of them makes the read stale. The React keys
 * of the editor and the name of a receipt are not part of it, so two reads of one record match.
 */
function basis(form: ClaimForm): string {
  const { lines, receipts, ...head } = form;
  return JSON.stringify({
    head,
    lines: lines.map(({ key: _key, ...rest }) => rest),
    receipts: receipts.map((r) => r.id),
  });
}

/**
 * True when the claim changed in the store after the page read it: another member decided it, or changed any field
 * of it, of an expense or of its receipts. `fresh` is null when the claim is gone. The screen reads the claim again
 * just before each save and each decision, and writes nothing when this is true.
 */
export function changedSince(read: ClaimForm, fresh: ClaimForm | null): boolean {
  return !fresh || basis(read) !== basis(fresh);
}

/** The id of a record that a create answered: `{ id }` or `{ record: { id } }`. */
export function createdId(answer: unknown): string | null {
  const a = answer as { id?: unknown; record?: { id?: unknown } } | null;
  const id = a?.id ?? a?.record?.id;
  return typeof id === "string" && id ? id : null;
}
