/**
 * The data of the spares app: the rows of the door, the form of the page, and the one write of each action.
 * Pure: it imports only `./parts`. The screen passes the door, and the tests pass plain rows.
 *
 * A part is one record of `part`. Each change of its stock is one record of `part_move`. The lines field `moves` of
 * `part` lets ONE write change the stock and add its line, all or none. So the stock and its history never disagree.
 *
 * Two members at once: three things stop a change that rests on an old stock.
 *   1. The screen reads the part again just before each write, and compares it (`changedSince`).
 *   2. Each update names `files`, so the platform refuses an approved card when the part moved after the card
 *      (`record_changed`).
 *   3. Each new line names its `slot`: the part and the place of the line. The store holds one line for each slot. So
 *      of two changes that rest on one stock, the store takes the first one and refuses the second one whole.
 */
import {
  MAX_QUANTITY, MAX_RUPEES, emptyOrder, isDay, isOnOrder, isWhole, isoTime, minus, moveOf, moveStock, numberText, paiseOf, partNumber, quantityOf,
  quantityText, readQuantity, rupeesText, sameTime, signedText, unitOf,
  type MoveKind, type Standing, type Unit,
} from "./parts";

/** The most files of one part: a `many` file field holds at most 20 files. */
export const MAX_FILES = 20;
/** The most characters of a name, a bin, a supplier and a reason. */
export const MAX_SHORT = 200;
/** The most characters of a part number. */
export const MAX_NUMBER = 60;
/** The most characters of the notes: the store keeps 20,000 in a long text. */
export const MAX_LONG = 20_000;

/** One line of the history of a part. `quantity` is the signed difference of the stock. */
export interface Move {
  /** A key for React that stays the same between two renders. */
  key: string;
  id?: string;
  /** The place of the line in the history, from 1. 0 when the store holds none. */
  position: number;
  kind: MoveKind;
  /** The signed difference: +5, -2, and for a count what the shelf held more or less. */
  change: number;
  after: number;
  reason: string;
  author: string;
  authorEmail: string;
  movedAt: string;
}

/**
 * One file. A saved file has its id only: its name shows when the page opens the file. `id` is null for a pick in the
 * draft preview, which uploads nothing, so a save never writes it.
 */
export interface FileItem {
  key: string;
  id: string | null;
  name: string;
  mime: string;
  size: number;
}

/** One part in a list. */
export interface PartRow extends Standing {
  id: string;
  number: string;
  name: string;
  bin: string;
  supplier: string;
  unit: Unit;
  /** The cost of one unit, in paise. */
  unitCost: number | null;
  orderQty: number | null;
  orderedOn: string;
  moveCount: number;
  lastMoveAt: string;
  /** True for a sample of the first open. It is never saved. */
  sample?: boolean;
}

/** One part on its page. `moves` holds the newest lines of the history, and `moveCount` counts all of them. */
export interface PartForm extends Omit<PartRow, "id" | "sample"> {
  id?: string;
  notes: string;
  photo: FileItem | null;
  files: FileItem[];
  addedBy: string;
  addedByEmail: string;
  moves: Move[];
}

/** The boxes of the editor. A quantity and a cost are text, because a member types them. */
export interface EditForm {
  id?: string;
  number: string;
  name: string;
  bin: string;
  supplier: string;
  unit: Unit;
  unitCost: string;
  reorderAt: string;
  orderQty: string;
  /** The stock of a new part. The editor of a saved part never holds it. */
  startStock: string;
  notes: string;
  photo: FileItem | null;
  files: FileItem[];
}

const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const dayOf = (v: unknown): string => (isDay(str(v).slice(0, 10)) ? str(v).slice(0, 10) : "");

let seq = 0;
/** A new key for a line or a file of the page. */
export function newKey(): string {
  seq += 1;
  return `k-${seq}`;
}

/** The saved files of a record, from the stored value of a file field: `{ id }`, or a list of them. */
export function filesOf(value: unknown): FileItem[] {
  const list = Array.isArray(value) ? value : value ? [value] : [];
  return list.map((v) => (v && typeof v === "object" ? (v as { id?: unknown }).id : null))
    .filter((id): id is string => typeof id === "string" && !!id)
    .map((id) => ({ key: newKey(), id, name: "", mime: "", size: 0 }));
}

/** The value of a file field that a write sends: each file with an id. A pick of the preview has none, so it stays out. */
export function filesValue(files: readonly FileItem[]): { id: string }[] {
  return files.filter((f): f is FileItem & { id: string } => !!f.id).map((f) => ({ id: f.id }));
}

const minorOf = (v: unknown): number | null => {
  const minor = v && typeof v === "object" ? (v as { minor?: unknown }).minor : null;
  return typeof minor === "number" && Number.isFinite(minor) ? Math.round(minor) : null;
};

export function partRowOf(row: Record<string, unknown>): PartRow {
  const ordered = quantityOf(row.ordered_qty);
  return {
    id: str(row.id), number: str(row.number), name: str(row.name), bin: str(row.bin), supplier: str(row.supplier), unit: unitOf(row.unit).id,
    unitCost: minorOf(row.unit_cost),
    onHand: Math.max(0, quantityOf(row.on_hand) ?? 0), reorderAt: quantityOf(row.reorder_at), orderQty: quantityOf(row.order_qty),
    orderedQty: ordered && ordered > 0 ? ordered : null, orderedOn: dayOf(row.ordered_on), expectedOn: dayOf(row.expected_on),
    moveCount: Math.max(0, Math.floor(quantityOf(row.move_count) ?? 0)), lastMoveAt: sameTime(row.last_move_at),
  };
}

/** The lines of the history, the newest first. */
export function movesOf(rows: readonly Record<string, unknown>[]): Move[] {
  return [...rows].sort((a, b) => (Number(b.position) || 0) - (Number(a.position) || 0)).map((row) => ({
    key: newKey(),
    id: str(row.id) || undefined,
    position: Math.max(0, Math.floor(quantityOf(row.position) ?? 0)),
    kind: moveOf(row.kind).id,
    change: moveOf(row.kind).id === "out" ? -(quantityOf(row.quantity) ?? 0) : quantityOf(row.quantity) ?? 0,
    after: quantityOf(row.stock_after) ?? 0,
    reason: str(row.reason),
    author: str(row.author),
    authorEmail: str(row.author_email),
    movedAt: sameTime(row.moved_at),
  }));
}

/** The rows of a read with each record once. A record that moves while a long read runs can come on two pages. */
export function distinct<T extends { id?: unknown }>(rows: readonly T[]): T[] {
  return [...new Map(rows.map((r) => [String(r.id), r])).values()];
}

/**
 * How many lines the history holds: the stored count, or the place of the newest line when that is larger. Another door
 * can store a count that is too low. The next place would then be a place that is taken, and no change could ever land.
 */
export function lineCount(part: Pick<PartForm, "moveCount" | "moves">): number {
  return Math.max(part.moveCount, part.moves[0]?.position ?? 0);
}

export function partFormOf(row: Record<string, unknown>, moves: Move[]): PartForm {
  const { id, ...r } = partRowOf(row);
  return {
    ...r, id: id || undefined, notes: str(row.notes), photo: filesOf(row.photo)[0] ?? null, files: filesOf(row.files),
    addedBy: str(row.added_by), addedByEmail: str(row.added_by_email), moves,
  };
}

/** The row of a form, for the list and the sums. */
export function rowOf(form: PartForm, sample = false): PartRow {
  const { notes: _notes, photo: _photo, files: _files, addedBy: _by, addedByEmail: _email, moves: _moves, id, ...row } = form;
  return { ...row, id: id ?? "", ...(sample ? { sample } : {}) };
}

// ── who writes ───────────────────────────────────────────────────────────────

/** Who works the page: the name and the email of the session, never typed by a person. */
export interface Viewer {
  name?: string;
  email?: string;
}

/** Who writes a line, and when. */
export interface Author {
  name: string;
  email: string;
  now: number;
}

/** The words when the session gives the screen no email. Each write needs one, so the app fails closed. */
export const NO_VIEWER = "The app cannot tell who you are, so it cannot write in your name. Open the app again from Metorite.";

/** The lower-case email of the viewer, or "". */
export function viewerEmail(me: Viewer | null | undefined): string {
  return (me?.email ?? "").trim().toLowerCase();
}

// ── the editor ───────────────────────────────────────────────────────────────

/** The boxes of a new part. A scan fills the number. */
export function newPart(number = ""): EditForm {
  return {
    number: partNumber(number), name: "", bin: "", supplier: "", unit: "piece", unitCost: "", reorderAt: "", orderQty: "", startStock: "",
    notes: "", photo: null, files: [],
  };
}

const numberBox = (n: number | null): string => (n === null ? "" : String(n));

/** The boxes of a saved part. It holds no stock, because Receive, Use and Count change it. */
export function editFormOf(p: PartForm): EditForm {
  return {
    id: p.id, number: p.number, name: p.name, bin: p.bin, supplier: p.supplier, unit: p.unit, unitCost: rupeesText(p.unitCost),
    reorderAt: numberBox(p.reorderAt), orderQty: numberBox(p.orderQty), startStock: "", notes: p.notes, photo: p.photo, files: p.files,
  };
}

/** The words of a second part with one number. `name` is the part that holds it. */
export function takenText(name: string): string {
  return [name ? [name, "has"].join(" ") : "Another part has", "this number already. Open that part, or use another number."].join(" ");
}

/** The other part of the list that holds a number, or null. Capital letters and spaces make no difference. */
export function partWithNumber<T extends { id: string; number: string }>(rows: readonly T[], number: string, except?: string): T | null {
  const key = partNumber(number);
  return key ? rows.find((r) => r.id !== except && partNumber(r.number) === key) ?? null : null;
}

/** What stops the part from being saved: a field key to its words. `onHand` and `ordered` are the stock and the open order of a saved part. */
export function editProblems(form: EditForm, onHand = 0, taken: { name: string } | null = null, ordered: number | null = null): Record<string, string> {
  const out: Record<string, string> = {};
  const number = partNumber(form.number);
  if (!number) out.number = "Enter the part number, as it stands on the part or on its label.";
  else if (number.length > MAX_NUMBER) out.number = `Keep the number under ${MAX_NUMBER} characters.`;
  else if (taken) out.number = takenText(taken.name);
  if (!form.name.trim()) out.name = "Enter a name, such as Bearing 6204.";
  for (const key of ["name", "bin", "supplier"] as const) {
    if (form[key].trim().length > MAX_SHORT) out[key] = `Keep it under ${MAX_SHORT} characters.`;
  }
  if (form.unitCost.trim() && paiseOf(form.unitCost) === null) {
    out.unitCost = ["Enter rupees, such as 1,250 or 1250.50, up to", [numberText(MAX_RUPEES), "."].join("")].join(" ");
  }
  for (const [key, zero] of [["reorderAt", true], ["orderQty", false], ["startStock", true]] as const) {
    if (!form[key].trim() || (key === "startStock" && form.id)) continue;
    const problem = readQuantity(form[key], form.unit, zero).problem;
    if (problem) out[key] = problem;
  }
  if (form.id && unitOf(form.unit).whole && !isWhole(onHand)) {
    out.unit = ["The stock is", [numberText(onHand), ","].join(""), "and a", unitOf(form.unit).one, "is whole. Count the part to a whole number first."].join(" ");
  } else if (form.id && unitOf(form.unit).whole && ordered !== null && !isWhole(ordered)) {
    out.unit = ["The order is", [numberText(ordered), ","].join(""), "and a", unitOf(form.unit).one, "is whole. Change the order to a whole number first."].join(" ");
  }
  if (form.notes.length > MAX_LONG) out.notes = `Keep it under ${MAX_LONG} characters.`;
  return out;
}

export interface Plan {
  /** `object:part.create` or `object:part.update`. */
  action: string;
  args: Record<string, unknown>;
}

const orNull = (s: string): string | null => (s.trim() ? s.trim() : null);
const boxValue = (text: string, unit: Unit): number | null => (text.trim() ? readQuantity(text, unit, true).value ?? null : null);

/** The place of the next line. The store holds one line for each slot, so two changes of one stock never both land. */
export function slotOf(id: string, position: number): string {
  return [id, position].join(":");
}

/** The one new line of a change of the stock. `slot` is null for the first line of a new part, which has no id yet. */
function lineOf(kind: MoveKind, change: number, after: number, reason: string, position: number, by: Author, slot: string | null) {
  return {
    data: {
      // A line that goes out holds the quantity that a member typed, and a count holds the signed difference.
      kind, quantity: kind === "out" ? minus(0, change) : change, stock_after: after,
      author: by.name.trim() || viewerEmail(by), author_email: viewerEmail(by), moved_at: isoTime(by.now), position,
      ...(reason.trim() ? { reason: reason.trim() } : {}), ...(slot ? { slot } : {}),
    },
  };
}

/** The words of the first line of a part that starts with a stock. */
export const FIRST_STOCK = "First stock";

/** The stored value of each box and each file of the editor. */
function boxData(form: EditForm): Record<string, unknown> {
  const cost = paiseOf(form.unitCost);
  return {
    number: partNumber(form.number), name: form.name.trim(), bin: orNull(form.bin), supplier: orNull(form.supplier), unit: form.unit,
    unit_cost: cost === null ? null : { minor: cost, currency: "INR" },
    reorder_at: boxValue(form.reorderAt, form.unit), order_qty: boxValue(form.orderQty, form.unit), notes: orNull(form.notes),
    photo: form.photo?.id ? { id: form.photo.id } : null, files: filesValue(form.files),
  };
}

/**
 * The one write of the editor. A create with a stock also writes the first line of the history. An update writes each
 * box and names the files, and never the stock. Null when the session gives no email.
 */
export function savePlan(form: EditForm, by: Author): Plan | null {
  if (!viewerEmail(by)) return null;
  const data = boxData(form);
  if (form.id) return { action: "object:part.update", args: { id: form.id, data } };
  const stock = boxValue(form.startStock, form.unit) ?? 0;
  const at = isoTime(by.now);
  const made: Record<string, unknown> = {
    ...data, on_hand: stock, move_count: stock > 0 ? 1 : 0, last_move_at: stock > 0 ? at : null,
    added_by: orNull(by.name) ?? viewerEmail(by), added_by_email: viewerEmail(by),
    moves: stock > 0 ? [lineOf("count", stock, stock, FIRST_STOCK, 1, by, null)] : null,
  };
  // A create leaves out each empty value, so the store keeps no null.
  return { action: "object:part.create", args: { data: Object.fromEntries(Object.entries(made).filter(([, v]) => v !== null)) } };
}

// ── a change of the stock ────────────────────────────────────────────────────

/** What a receipt does to the open order: it comes off the order, it closes the order, or the order stays as it is. */
export type OrderEffect = "part" | "close" | "leave";

/** The boxes of Receive, Use and Count. */
export interface StockDraft {
  kind: MoveKind;
  quantity: string;
  reason: string;
  order: OrderEffect;
}

/** True when the boxes hold the same change. The choice for the order counts for a receipt only. */
export function sameDraft(a: StockDraft, b: StockDraft): boolean {
  return a.kind === b.kind && a.quantity.trim() === b.quantity.trim() && a.reason.trim() === b.reason.trim() && (a.kind !== "in" || a.order === b.order);
}

/** What stops a change of the stock: the words for each box. Empty means it can go. */
export function stockProblems(part: PartForm, draft: StockDraft): { quantity?: string; reason?: string } {
  const out: { quantity?: string; reason?: string } = {};
  const typed = readQuantity(draft.quantity, part.unit, draft.kind === "count");
  if (typed.problem !== undefined) out.quantity = typed.problem;
  else if (draft.kind === "out" && typed.value > part.onHand) {
    out.quantity = part.onHand === 0 ? "No stock is left, so nothing can go out. Receive the part or count it first."
      : [["Only", quantityText(part.onHand, part.unit)].join(" "), part.onHand === 1 ? "is" : "are", "in stock. Take less, or count the part first."].join(" ");
  } else if (moveStock(draft.kind, part.onHand, typed.value).after > MAX_QUANTITY) out.quantity = "The stock would be too large. Check the quantity.";
  if (draft.kind === "out" && draft.reason.trim().length < 2) out.reason = "Say where it goes: the job or the customer.";
  else if (draft.reason.trim().length > MAX_SHORT) out.reason = `Keep it under ${MAX_SHORT} characters.`;
  return out;
}

/** What stays on order after a receipt. Null means that no order is open after it. */
export function orderLeft(part: Pick<Standing, "orderedQty">, received: number, effect: OrderEffect): number | null {
  if (!isOnOrder(part)) return null;
  const ordered = part.orderedQty ?? 0;
  if (effect === "leave") return ordered;
  const rest = effect === "close" ? 0 : minus(ordered, received);
  return rest > 0 ? rest : null;
}

/**
 * The one write of a change of the stock: the new stock, one new line of the history, the count of lines, and the open
 * order of a receipt. Null when a box has a problem, or when the session gives no email.
 */
export function stockPlan(part: PartForm, draft: StockDraft, by: Author): Plan | null {
  if (!part.id || !viewerEmail(by) || Object.keys(stockProblems(part, draft)).length) return null;
  const quantity = readQuantity(draft.quantity, part.unit, true).value ?? 0;
  const { after, change } = moveStock(draft.kind, part.onHand, quantity);
  const position = lineCount(part) + 1;
  const data: Record<string, unknown> = {
    on_hand: after, move_count: position, last_move_at: isoTime(by.now),
    moves: [lineOf(draft.kind, change, after, draft.reason, position, by, slotOf(part.id, position))],
    files: filesValue(part.files),
  };
  if (draft.kind === "in" && isOnOrder(part) && draft.order !== "leave") {
    const rest = orderLeft(part, quantity, draft.order);
    Object.assign(data, rest === null ? emptyOrder() : { ordered_qty: rest });
  }
  return { action: "object:part.update", args: { id: part.id, data } };
}

/** The one line of the history that a plan adds, or null for an edit or an order. */
function lineIn(plan: Plan): Move | null {
  const line = ((plan.args.data as { moves?: { data: Record<string, unknown> }[] }).moves ?? [])[0]?.data;
  return line ? movesOf([line])[0] : null;
}

/** Whose change the store holds, for a plan whose answer was lost. */
export type Whose = "mine" | "other" | "absent" | "unknown";

/**
 * Whose change stands at the place that a plan wrote, after an answer that was lost. `mine`: the line there is the line of
 * the plan. `other`: another line stands there, so the plan is never stored, because one place holds one line. `absent`: no
 * line stands there, so the plan is not stored YET, and it can still land. `unknown`: the plan has no line, or the place is
 * older than the lines that the page read.
 */
export function whoseChange(plan: Plan, fresh: PartForm): Whose {
  const sent = lineIn(plan);
  if (!sent) return "unknown";
  const there = fresh.moves.find((m) => m.position === sent.position);
  if (there) {
    const same = (["authorEmail", "movedAt", "kind", "change", "after", "reason"] as const).every((k) => there[k] === sent[k]);
    return same ? "mine" : "other";
  }
  const oldest = fresh.moves[fresh.moves.length - 1]?.position ?? lineCount(fresh) + 1;
  return lineCount(fresh) >= sent.position && oldest > sent.position ? "unknown" : "absent";
}

/** What the line of a plan did, in words: "used 2 pieces". Empty for an edit or an order. */
export function lineText(plan: Plan, unit: Unit): string {
  const line = lineIn(plan);
  if (!line) return "";
  if (line.kind === "count") return ["counted", quantityText(line.after, unit)].join(" ");
  return [line.kind === "out" ? "used" : "received", quantityText(Math.abs(line.change), unit)].join(" ");
}

/** The value that the store holds for each box and each file of the editor. A box can refuse a stored value, so no box is asked here. */
function storedData(p: PartForm): Record<string, unknown> {
  return {
    number: p.number, name: p.name, bin: p.bin || null, supplier: p.supplier || null, unit: p.unit,
    unit_cost: p.unitCost === null ? null : { minor: p.unitCost, currency: "INR" }, reorder_at: p.reorderAt, order_qty: p.orderQty, notes: p.notes || null,
    photo: p.photo?.id ? { id: p.photo.id } : null, files: filesValue(p.files),
  };
}

/** True when each stored value of the editor is the same in two reads. An edit of one then never writes over the other. */
export function sameBoxes(a: PartForm, b: PartForm): boolean {
  return JSON.stringify(storedData(a)) === JSON.stringify(storedData(b));
}

/** True when a part holds each value of an edit, of an order or of a cancelled order. A change of the stock is named by its line only. */
export function holdsPlan(part: PartForm, plan: Plan): boolean {
  if (lineIn(plan)) return false;
  const stored: Record<string, unknown> = { ...storedData(part), ordered_qty: part.orderedQty, ordered_on: part.orderedOn || null, expected_on: part.expectedOn || null };
  return Object.entries(plan.args.data as Record<string, unknown>).every(([key, value]) => JSON.stringify(stored[key]) === JSON.stringify(value));
}

/** The words after a change of the stock: what moved, and what the shelf holds now. */
export function stockDone(part: PartForm, plan: Plan, kind: MoveKind): string {
  const data = plan.args.data as { on_hand: number };
  const change = minus(data.on_hand, part.onHand);
  const now = [quantityText(data.on_hand, part.unit), data.on_hand === 1 ? "is" : "are", "in stock now."].join(" ");
  if (kind === "in") return [["Received", quantityText(change, part.unit), "of", part.number].join(" "), ". ", now].join("");
  if (kind === "out") return [["Used", quantityText(-change, part.unit), "of", part.number].join(" "), ". ", now].join("");
  return [part.number, " is counted", change === 0 ? ", and the count is right. " : [", with a difference of ", signedText(change), ". "].join(""), now].join("");
}

// ── the order ────────────────────────────────────────────────────────────────

/** The boxes of an order: how many, and the day that they should arrive. */
export interface OrderDraft {
  quantity: string;
  expected: string;
}

export function orderProblems(part: { unit: Unit }, draft: OrderDraft, today: string): { quantity?: string; expected?: string } {
  const out: { quantity?: string; expected?: string } = {};
  const problem = readQuantity(draft.quantity, part.unit).problem;
  if (problem) out.quantity = problem;
  if (!isDay(draft.expected)) out.expected = "Enter the day that the supplier promised.";
  else if (draft.expected < today) out.expected = "Enter today or a later day.";
  return out;
}

/** The one write of "Mark as ordered", also for a change of the open order. Null when a box has a problem. */
export function orderPlan(part: PartForm, draft: OrderDraft, today: string, by: Author): Plan | null {
  if (!part.id || !viewerEmail(by) || Object.keys(orderProblems(part, draft, today)).length) return null;
  const data = {
    ordered_qty: readQuantity(draft.quantity, part.unit).value, ordered_on: (isOnOrder(part) && part.orderedOn) || today, expected_on: draft.expected,
    files: filesValue(part.files),
  };
  return { action: "object:part.update", args: { id: part.id, data } };
}

/** The one write that takes the open order off. The stock does not change. Null when no order is open. */
export function cancelOrderPlan(part: PartForm, by: Author): Plan | null {
  if (!part.id || !viewerEmail(by) || !isOnOrder(part)) return null;
  return { action: "object:part.update", args: { id: part.id, data: { ...emptyOrder(), files: filesValue(part.files) } } };
}

// ── after a write, and the stale check ───────────────────────────────────────

/** The part after one of the plans above. A sample changes on the page only, so the page makes the change itself. */
export function afterPlan(part: PartForm, plan: Plan): PartForm {
  const data = plan.args.data as Record<string, unknown>;
  const has = (key: string) => Object.prototype.hasOwnProperty.call(data, key);
  const lines = (data.moves as { data: Record<string, unknown> }[] | undefined) ?? [];
  return {
    ...part,
    onHand: has("on_hand") ? data.on_hand as number : part.onHand,
    moveCount: has("move_count") ? data.move_count as number : part.moveCount,
    lastMoveAt: has("last_move_at") ? data.last_move_at as string : part.lastMoveAt,
    orderedQty: has("ordered_qty") ? data.ordered_qty as number | null : part.orderedQty,
    orderedOn: has("ordered_on") ? (data.ordered_on as string | null) ?? "" : part.orderedOn,
    expectedOn: has("expected_on") ? (data.expected_on as string | null) ?? "" : part.expectedOn,
    moves: [...movesOf(lines.map((l) => l.data)), ...part.moves],
  };
}

/**
 * What each write rests on: every field of the part, with its stock, its count of lines, its order and the id of each
 * file. The lines are not part of it, because the count and the time of the last one change with each new line.
 */
function basis(part: PartForm): string {
  const { moves: _moves, photo, files, ...head } = part;
  return JSON.stringify({ head, photo: photo?.id ?? null, files: files.map((f) => f.id) });
}

/**
 * True when the part changed in the store after the page read it. `fresh` is null when the part is gone. The screen
 * reads the part again just before each write, and writes nothing when this is true.
 */
export function changedSince(read: PartForm, fresh: PartForm | null): boolean {
  return !fresh || basis(read) !== basis(fresh);
}

/** The id of a record that a create answered: `{ id }` or `{ record: { id } }`. */
export function createdId(answer: unknown): string | null {
  const a = answer as { id?: unknown; record?: { id?: unknown } } | null;
  const id = a?.id ?? a?.record?.id;
  return typeof id === "string" && id ? id : null;
}

/**
 * True when the store refused a change because the part moved: the slot of the line is taken, or the card is out of
 * date. The first words are the message of the rule `one_change_at_a_time` of the manifest, and a test holds the two equal.
 */
export function movedOn(message: string | undefined): boolean {
  return /at the same time|changed after the card/i.test(message ?? "");
}

// ── the end of a write with no clear answer ──────────────────────────────────

/** The result of the last action. */
export interface Notice {
  tone: "success" | "warning" | "error";
  title: string;
  text?: string;
  /** True when the list itself shows the result, so the page does not move to the notice. */
  quiet?: boolean;
}

/** One write that this page sent. `draft` holds the boxes of a change of the stock. */
export interface Sent {
  plan: Plan;
  draft?: StockDraft;
  /** True for an edit or an order that a read looked for and did not find. It can still land, and no notice names it again. */
  seen?: boolean;
}

/** The open writes of a part, sorted by a read of it. */
export interface Settled {
  mine: Sent[];
  other: Sent[];
  absent: Sent[];
  unknown: Sent[];
  /** The end of the write that this click sent. Null when the click sent none. */
  own: Whose | null;
  /** The writes that stay open: each one that can still land. */
  left: Sent[];
  /** The boxes of the last change that the read found stored. */
  stored: StockDraft | null;
}

/**
 * Sort the open writes of a part by a fresh read of it. `just` is the write that this click sent: its end is told apart
 * from the end of an earlier one. An edit or an order has no line, so it stays open until the part holds its values.
 */
export function settle(writes: readonly Sent[], fresh: PartForm, just: Plan | null): Settled {
  const out: Settled = { mine: [], other: [], absent: [], unknown: [], own: null, left: [], stored: null };
  for (const one of writes) {
    const whose = whoseChange(one.plan, fresh);
    if (one.plan === just) out.own = whose;
    else if (!one.seen) out[whose].push(one);
    if (whose === "mine" && one.draft) out.stored = one.draft;
    if (whose === "absent") out.left.push(one);
    else if (!lineIn(one.plan) && !holdsPlan(fresh, one.plan)) out.left.push({ ...one, seen: true });
  }
  return out;
}

/** True when an open write of this page sent the same edit or the same order before. */
export function sentBefore(writes: readonly Sent[], plan: Plan): boolean {
  return !lineIn(plan) && writes.some((one) => !lineIn(one.plan) && JSON.stringify(one.plan.args) === JSON.stringify(plan.args));
}

/** The words about the earlier writes that a read settled. Empty when there are none. */
export function earlyText({ mine, other }: Pick<Settled, "mine" | "other">, unit: Unit): string {
  // Two tries of one change stand for one place, so a stored one settles the others.
  return mine.length ? ["Your earlier change is stored: ", lineText(mine[0].plan, unit), "."].join("")
    : other.length ? ["Your earlier change is not saved, because another one came first: ", lineText(other[0].plan, unit), "."].join("") : "";
}

/** The words when an order closed while its form held typed text, because the form goes with the order. Else empty. */
export function formGone(before: PartForm, after: PartForm, typed: boolean | undefined): string {
  return typed && isOnOrder(before) && !isOnOrder(after) ? "The order is closed now, so its form is closed too. What you typed in the form is not kept." : "";
}

/** What a refused write says about the typed text: words, or a function of the part as it is now. */
export type Dropped = string | ((fresh: PartForm) => string);

/** The write that a check is about. */
export interface Checked {
  plan: Plan;
  what: string;
  /** The part as the page read it. */
  before: PartForm;
  /** The boxes of a change of the stock. */
  draft?: StockDraft;
  /** True for the write of the editor. */
  editor?: boolean;
  /** True when the order form of the part held typed text at the click. */
  orderTyped?: boolean;
  /** What a stale read keeps and drops, in words. */
  dropped: Dropped;
}

/** The end of a check that found a changed part. */
export interface Stale {
  notice: Notice;
  /** True when the part holds this change already, so its boxes and its form are done. */
  held: boolean;
  /** True when the open editor stays, on the part as it is now. */
  keep: boolean;
  /** True when the boxes of the stock must start empty, because the change can be stored and nobody can tell. */
  clear: boolean;
}

/** The words of a page that shows a part after an answer was lost, when nobody can say whose change it is. */
const SHOWN_NOW = "The connection dropped during your last change. The page now shows what is stored.";
const LOOKS_FIRST = "Try again: the page looks for it first, so it is not stored twice.";
const words = (...parts: string[]): string => parts.filter(Boolean).join(" ");

/**
 * What the page says when a check finds a changed part, and what stays open. `state` is `before` for the check of a click,
 * `unsure` after a lost answer, and `refused` when the store took another change first. `again` is true when an open write
 * of this page sent the same edit or order. Only a write of this page can be "your change".
 */
export function staleNotice(w: Checked, state: "before" | "unsure" | "refused", ends: Settled, fresh: PartForm, again: boolean): Stale {
  const { number } = w.before;
  const stock = ["The stock is", quantityText(fresh.onHand, fresh.unit), "now."].join(" ");
  const gone = formGone(w.before, fresh, w.orderTyped);

  if (ends.own === "mine") {
    return { held: true, keep: false, clear: false, notice: {
      tone: "success", title: ["Your change to part", number, "is stored"].join(" "), text: words("The connection dropped during it.", stock, gone),
    } };
  }
  if (holdsPlan(fresh, w.plan)) {
    const early = earlyText(ends, fresh.unit);
    const order = typeof (w.plan.args.data as Record<string, unknown>).ordered_qty === "number";
    return { held: true, keep: false, clear: false, notice: again
      ? { tone: early ? "error" : "success", title: ["Part", number, "holds your change now"].join(" "),
        // The answer of that write was lost, so an equal order of another member looks the same.
        text: words(order ? "If another member marked it too, check that the order did not go out twice." : "", early, stock) }
      // The page cannot know who saved the values, so it names nobody. A write with no change needs no warning.
      : { tone: early ? "error" : order && !holdsPlan(w.before, w.plan) ? "warning" : "success", title: ["Part", number, "holds these values already"].join(" "),
        text: words("This save changed nothing.", order && !holdsPlan(w.before, w.plan) ? "Check that the order did not go out twice." : "", early, stock) } };
  }

  // An edit writes the boxes only. So it stays open when no box moved, and one more press saves it.
  const keep = !!w.editor && sameBoxes(w.before, fresh);
  const twice = ends.mine.some((one) => one.draft && w.draft && sameDraft(one.draft, w.draft));
  // The place is too old to read. The change can be stored, so its boxes start empty.
  const hidden = [...ends.unknown.map((one) => lineText(one.plan, fresh.unit)), ends.own === "unknown" ? lineText(w.plan, fresh.unit) : ""].find(Boolean);
  const kept = twice ? "The boxes are empty now, so it does not go out twice."
    : hidden && w.draft ? ["The boxes are empty now. Look in the history for this change:", [hidden, "."].join("")].join(" ")
      : keep ? "Your edits are still here, and they are not saved yet. Save them again."
        : words(typeof w.dropped === "string" ? w.dropped : w.dropped(fresh), ends.mine.length && w.draft ? "It is not saved, and it would be one more change." : "");
  const open = ends.own === "absent" || ends.absent.length > 0;
  const why = earlyText({ mine: ends.mine, other: w.draft ? [] : ends.other }, fresh.unit)
    || (w.draft && (state === "refused" || ends.own === "other" || ends.other.length) ? "Another change of the stock came first. Your change is not saved."
      : open ? ["Somebody else changed this part, and the page does not find your", ends.own === "absent" ? "change yet." : ["earlier change yet: ", lineText(ends.absent[0].plan, fresh.unit), "."].join("")].join(" ")
        : ends.unknown.length || ends.own === "unknown" ? SHOWN_NOW
          : "Somebody else changed this part after you opened it. Nothing is saved.");
  return { held: false, keep, clear: !!hidden, notice: {
    tone: "error",
    title: ends.own === "absent" ? [w.what, "may not be saved"].join(" ")
      // "Try again" would ask for a second use of a change that is stored.
      : ends.mine.length ? ["Check part", number].join(" ") : ["Part", number, "changed. Check it, then try again."].join(" "),
    text: words(why, stock, kept, gone, open && w.draft && !ends.mine.length ? LOOKS_FIRST : ""),
  } };
}
