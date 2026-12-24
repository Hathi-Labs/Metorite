/**
 * The data of the shipments app: the rows of the door, the form of the page, and the one write of each action.
 * Pure: it imports only `./shipping`. The screen passes the door, and the tests pass plain rows.
 *
 * A shipment is one record of `shipment`. Each change of its stage, of its problem or of its delivery is one record of
 * `shipment_event`. The lines field `events` of `shipment` lets ONE write make the change and add its line, all or none.
 * So the shipment and its history never disagree.
 *
 * Two members at once: three things stop a change that rests on an old shipment.
 *   1. The screen reads the shipment again just before each write, and compares it (`changedSince`).
 *   2. Each update names `files`, so the platform refuses an approved card when the shipment changed after the card
 *      (`record_changed`).
 *   3. Each new line names its `slot`: the shipment and the place of the line. The store holds one line for each slot. So
 *      of two changes that rest on one shipment, the store takes the first one and refuses the second one whole.
 */
import {
  codeOf, dayText, hasProblem, isDay, isDelivered, isLate, isoTime, kindOf, nextStage, quantityOf, readPackages, readWeight, sameTime, stageOf, timeOf, typedTime, whenText,
  type EventKind, type Stage, type Standing,
} from "./shipping";

/** The most files of one field: a `many` file field holds at most 20 files. */
export const MAX_FILES = 20;
/** The most characters of a customer, a carrier, a place and a receiver. */
export const MAX_SHORT = 200;
/** The most characters of a reference and a tracking number. */
export const MAX_CODE = 60;
/** The most characters of a note of a line, and of a problem. */
export const MAX_NOTE = 500;
/** The most characters of the notes: the store keeps 20,000 in a long text. */
export const MAX_LONG = 20_000;

/** One line of the history of a shipment. `stage` is the stage after it. */
export interface Line {
  /** A key for React that stays the same between two renders. */
  key: string;
  id?: string;
  /** The place of the line in the history, from 1. 0 when the store holds none. */
  position: number;
  kind: EventKind;
  stage: Stage;
  happenedAt: string;
  place: string;
  /** The new delivery day of an update, and the one before it, or "". */
  due: string;
  dueBefore: string;
  receiver: string;
  note: string;
  author: string;
  authorEmail: string;
  savedAt: string;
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

/** One shipment in a list. */
export interface ShipRow extends Standing {
  id: string;
  reference: string;
  customer: string;
  carrier: string;
  tracking: string;
  origin: string;
  destination: string;
  packages: number | null;
  weight: number | null;
  lastPlace: string;
  problemAt: string;
  receiver: string;
  deliveredAt: string;
  eventCount: number;
  lastEventAt: string;
  /** True for a sample of the first open. It is never saved. */
  sample?: boolean;
}

/** One shipment on its page. `lines` holds the newest lines of the history, and `eventCount` counts all of them. */
export interface ShipForm extends Omit<ShipRow, "id" | "sample"> {
  id?: string;
  notes: string;
  /** Each proof of each delivery. A file belongs to one field of the store, so a proof never moves to the documents. */
  proof: FileItem[];
  /** The ids of the proof files that the shipment had before its newest delivery. `proofParts` tells the two apart. */
  earlierProof: readonly string[];
  files: FileItem[];
  addedBy: string;
  addedByEmail: string;
  lines: Line[];
}

/** The boxes of the editor. A number is text, because a member types it. */
export interface EditForm {
  id?: string;
  reference: string;
  customer: string;
  carrier: string;
  tracking: string;
  origin: string;
  destination: string;
  packages: string;
  weight: string;
  due: string;
  notes: string;
  files: FileItem[];
  /** The proof of a delivered shipment. Null when it is not delivered, and the editor then leaves the proof alone. */
  proof: FileItem[] | null;
}

const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const dayOf = (v: unknown): string => (isDay(str(v).slice(0, 10)) ? str(v).slice(0, 10) : "");
const words = (...parts: string[]): string => parts.filter(Boolean).join(" ");

let seq = 0;
/** A new key for a line or a file of the page. */
export function newKey(): string {
  seq += 1;
  return `k-${seq}`;
}

/** The saved files of a record, from the stored value of a file field: a list of `{ id }`. */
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

/** The files of `added` that `held` does not hold. The store takes one id twice, and the page would show one file as two. */
const notHeld = (added: readonly FileItem[], held: readonly FileItem[]) => added.filter((f) => !f.id || !held.some((h) => h.id === f.id));

export function shipRowOf(row: Record<string, unknown>): ShipRow {
  return {
    id: str(row.id), reference: str(row.reference), customer: str(row.customer), carrier: str(row.carrier), tracking: str(row.tracking),
    origin: str(row.origin), destination: str(row.destination), packages: quantityOf(row.packages), weight: quantityOf(row.weight), due: dayOf(row.due),
    stage: stageOf(row.stage).id, lastPlace: str(row.last_place), problem: str(row.problem), problemAt: sameTime(row.problem_at),
    receiver: str(row.receiver), deliveredAt: sameTime(row.delivered_at),
    eventCount: Math.max(0, Math.floor(quantityOf(row.event_count) ?? 0)), lastEventAt: sameTime(row.last_event_at),
  };
}

/** The lines of the history, the newest first. */
export function linesOf(rows: readonly Record<string, unknown>[]): Line[] {
  return [...rows].sort((a, b) => (Number(b.position) || 0) - (Number(a.position) || 0)).map((row) => ({
    key: newKey(), id: str(row.id) || undefined, position: Math.max(0, Math.floor(quantityOf(row.position) ?? 0)),
    kind: kindOf(row.kind), stage: stageOf(row.stage).id, happenedAt: sameTime(row.happened_at), place: str(row.place), due: dayOf(row.due), dueBefore: dayOf(row.due_before), receiver: str(row.receiver), note: str(row.note),
    author: str(row.author), authorEmail: str(row.author_email), savedAt: sameTime(row.saved_at),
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
export function lineCount(form: Pick<ShipForm, "eventCount" | "lines">): number {
  return Math.max(form.eventCount, form.lines[0]?.position ?? 0);
}

export function shipFormOf(row: Record<string, unknown>, lines: Line[]): ShipForm {
  const { id, ...r } = shipRowOf(row);
  return {
    ...r, id: id || undefined, notes: str(row.notes), proof: filesOf(row.proof), earlierProof: str(row.earlier_proof).split(",").filter(Boolean), files: filesOf(row.files),
    addedBy: str(row.added_by), addedByEmail: str(row.added_by_email), lines,
  };
}

/** The row of a form, for the list and the counts. */
export function rowOf(form: ShipForm, sample = false): ShipRow {
  const { notes: _notes, proof: _proof, earlierProof: _earlier, files: _files, addedBy: _by, addedByEmail: _email, lines: _lines, id, ...row } = form;
  return { ...row, id: id ?? "", ...(sample ? { sample } : {}) };
}

/** The proof of this delivery, and the proof of an earlier one. On an open shipment each proof is of an earlier delivery. */
export function proofParts(s: Pick<ShipForm, "stage" | "proof" | "earlierProof">): { now: FileItem[]; earlier: FileItem[] } {
  const old = (f: FileItem) => !isDelivered(s) || (!!f.id && s.earlierProof.includes(f.id));
  return { now: s.proof.filter((f) => !old(f)), earlier: s.proof.filter(old) };
}

/** The name of each proof, in the order of `proof`. The page and the editor both use it, so one file has one number. */
export function proofNames(s: Pick<ShipForm, "stage" | "proof" | "earlierProof">): string[] {
  const { now, earlier } = proofParts(s);
  return s.proof.map((f) => (earlier.includes(f) ? ["Earlier proof", earlier.indexOf(f) + 1] : ["Proof", now.indexOf(f) + 1]).join(" "));
}

/** True when nothing is left to do: delivered, with no open problem. The store computes the same as `work`. */
export function isDone(s: Standing): boolean {
  return isDelivered(s) && !hasProblem(s);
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

/** The boxes of a new shipment. A scan fills the reference. */
export function newShipment(reference = ""): EditForm {
  return {
    reference: codeOf(reference), customer: "", carrier: "", tracking: "", origin: "", destination: "", packages: "1", weight: "", due: "", notes: "", files: [], proof: null,
  };
}

const numberBox = (n: number | null): string => (n === null ? "" : String(n));

/** The boxes of a saved shipment. A save writes no stage, no problem and no due day: its page changes them, with a line of the history. */
export function editFormOf(s: ShipForm): EditForm {
  return {
    id: s.id, reference: s.reference, customer: s.customer, carrier: s.carrier, tracking: s.tracking, origin: s.origin, destination: s.destination,
    packages: numberBox(s.packages), weight: numberBox(s.weight), due: s.due, notes: s.notes, files: s.files, proof: isDelivered(s) ? s.proof : null,
  };
}

/** The words of a second shipment with one reference. `customer` is the customer of the one that holds it. */
export function takenText(customer: string): string {
  return [customer ? ["The shipment for", customer, "has"].join(" ") : "Another shipment has", "this reference already. Open that shipment, or use another reference."].join(" ");
}

/** The other shipment of the list that holds a reference, or null. Capital letters and spaces make no difference. */
export function withReference<T extends { id: string; reference: string }>(rows: readonly T[], reference: string, except?: string): T | null {
  const key = codeOf(reference);
  return key ? rows.find((r) => r.id !== except && codeOf(r.reference) === key) ?? null : null;
}

/** The shipments that a scan names: the one with that reference, or each one with that tracking number. */
export function scanned<T extends { id: string; reference: string; tracking: string }>(rows: readonly T[], text: string): T[] {
  const one = withReference(rows, text);
  const key = codeOf(text);
  return one ? [one] : key ? rows.filter((r) => codeOf(r.tracking) === key) : [];
}

/** What stops a shipment from being saved: a field key to its words. */
export function editProblems(form: EditForm, taken: { customer: string } | null = null): Record<string, string> {
  const out: Record<string, string> = {};
  const reference = codeOf(form.reference);
  if (!reference) out.reference = "Enter the reference, as it stands on the order or on the label.";
  else if (reference.length > MAX_CODE) out.reference = `Keep it under ${MAX_CODE} characters.`;
  else if (taken) out.reference = takenText(taken.customer);
  if (!form.customer.trim()) out.customer = "Enter the customer.";
  if (!form.origin.trim()) out.origin = "Enter where it starts, such as Pune.";
  if (!form.destination.trim()) out.destination = "Enter where it goes, such as Nagpur.";
  for (const key of ["customer", "carrier", "origin", "destination"] as const) {
    if (form[key].trim().length > MAX_SHORT) out[key] = `Keep it under ${MAX_SHORT} characters.`;
  }
  if (codeOf(form.tracking).length > MAX_CODE) out.tracking = `Keep it under ${MAX_CODE} characters.`;
  if (!form.packages.trim()) out.packages = "Enter how many packages it has.";
  else {
    const packages = readPackages(form.packages).problem;
    if (packages) out.packages = packages;
  }
  const weight = form.weight.trim() ? readWeight(form.weight).problem : undefined;
  if (weight) out.weight = weight;
  if (!form.id && !isDay(form.due)) out.due = "Enter the day that you promised.";
  if (form.notes.length > MAX_LONG) out.notes = `Keep it under ${MAX_LONG} characters.`;
  return out;
}

export interface Plan {
  /** `object:shipment.create` or `object:shipment.update`. */
  action: string;
  args: Record<string, unknown>;
}

const orNull = (s: string): string | null => (s.trim() ? s.trim() : null);

/** The place of the next line. The store holds one line for each slot, so two changes of one shipment never both land. */
export function slotOf(id: string, position: number): string {
  return [id, position].join(":");
}

/** One new line of the history. `slot` is null for the first line of a new shipment, which has no id yet. */
function lineOf(kind: EventKind, stage: Stage, happened: number, position: number, by: Author, slot: string | null, more: { place?: string; note?: string; receiver?: string; due?: string; due_before?: string }) {
  const text = Object.fromEntries(Object.entries(more).map(([k, v]) => [k, (v ?? "").trim()]).filter(([, v]) => v));
  return {
    data: {
      kind, stage, happened_at: isoTime(happened), author: by.name.trim() || viewerEmail(by), author_email: viewerEmail(by), saved_at: isoTime(by.now), position,
      ...text, ...(slot ? { slot } : {}),
    },
  };
}

/** The stored value of each box and each file of the editor. Only a new shipment takes its due day here. */
function boxData(form: EditForm): Record<string, unknown> {
  return {
    reference: codeOf(form.reference), customer: orNull(form.customer), carrier: orNull(form.carrier), tracking: orNull(codeOf(form.tracking)),
    origin: orNull(form.origin), destination: orNull(form.destination), packages: readPackages(form.packages).value ?? null,
    weight: form.weight.trim() ? readWeight(form.weight).value ?? null : null, notes: orNull(form.notes),
    ...(form.id ? {} : { due: isDay(form.due) ? form.due : null }),
    files: filesValue(form.files), ...(form.proof ? { proof: filesValue(form.proof) } : {}),
  };
}

/**
 * The one write of the editor. A new shipment starts as booked, with the first line of its history in the same write. An
 * update writes each box and names the files, and never the stage or the due day. Null when the session gives no email.
 */
export function savePlan(form: EditForm, by: Author): Plan | null {
  if (!viewerEmail(by)) return null;
  const data = boxData(form);
  if (form.id) return { action: "object:shipment.update", args: { id: form.id, data } };
  const made: Record<string, unknown> = {
    ...data, stage: "booked", event_count: 1, last_event_at: isoTime(by.now), added_by: orNull(by.name) ?? viewerEmail(by), added_by_email: viewerEmail(by),
    events: [lineOf("booked", "booked", by.now, 1, by, null, {})],
  };
  // A create leaves out each empty value, so the store keeps no null.
  return { action: "object:shipment.create", args: { data: Object.fromEntries(Object.entries(made).filter(([, v]) => v !== null)) } };
}

// ── a change of a shipment ───────────────────────────────────────────────────

/** What a member can do on the page of a shipment. */
export type Action = "move" | "update" | "problem" | "solve" | "deliver" | "reopen";

/** The name of each action, as the page shows it. */
export const ACTIONS: Record<Action, string> = { move: "Move on", update: "Update", problem: "Problem", solve: "Problem", deliver: "Deliver", reopen: "Open again" };

/** The boxes of each action. Each one keeps its own text, so a change of the tab loses nothing. */
export interface Boxes {
  /** `stage` is null while the member did not choose one, so the box follows the shipment. `when` is null for "now". */
  move: { stage: Stage | null; place: string; note: string; when: string | null };
  /** News with no new stage: a place, a new delivery day and a note. */
  update: { place: string; due: string; note: string };
  problem: { note: string };
  solve: { note: string };
  deliver: { receiver: string; note: string; when: string | null; proof: FileItem[] };
  reopen: { stage: Stage; note: string };
}

/** Empty boxes. A delivery by mistake goes back to the stage before it. */
export function noBoxes(): Boxes {
  return {
    move: { stage: null, place: "", note: "", when: null }, update: { place: "", due: "", note: "" }, problem: { note: "" }, solve: { note: "" }, deliver: { receiver: "", note: "", when: null, proof: [] },
    reopen: { stage: "out for delivery", note: "" },
  };
}

/** One change that a member sends: the boxes of its action at the click. */
export interface Draft {
  action: Action;
  stage: Stage;
  place: string;
  /** The new delivery day of an update, or "". */
  due: string;
  note: string;
  receiver: string;
  when: string | null;
  proof: FileItem[];
}

/** True when the shipment can take an action. A delivered one can still have a problem, such as a damaged package. */
export function allows(s: Standing, action: Action): boolean {
  return action === "problem" ? !hasProblem(s) : action === "solve" ? hasProblem(s) : action === "reopen" ? isDelivered(s) : !isDelivered(s);
}

/** The form that the page of a shipment opens with: an open problem, then the news of a late one, then the next stage, then the delivery. */
export function startTab(s: Standing, today: string): Action | null {
  return hasProblem(s) ? "solve" : isDelivered(s) ? null : isLate(s, today) ? "update" : nextStage(s.stage) ? "move" : "deliver";
}

/** The change that the boxes of an action hold. With no next stage, a move stays where it is, and `draftProblems` refuses it. */
export function draftOf(boxes: Boxes, action: Action, s: Standing): Draft {
  const draft: Draft = { action, stage: s.stage, place: "", due: "", note: boxes[action].note, receiver: "", when: null, proof: [] };
  if (action === "move") return { ...draft, stage: boxes.move.stage ?? nextStage(s.stage) ?? s.stage, place: boxes.move.place, when: boxes.move.when };
  if (action === "update") return { ...draft, place: boxes.update.place, due: boxes.update.due };
  if (action === "deliver") return { ...draft, stage: "delivered", receiver: boxes.deliver.receiver, when: boxes.deliver.when, proof: boxes.deliver.proof };
  return action === "reopen" ? { ...draft, stage: boxes.reopen.stage } : draft;
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const draftKey = (d: Draft) => [d.action, d.action === "move" || d.action === "reopen" ? d.stage : "", d.place.trim(), d.due, d.note.trim(), d.receiver.trim(), d.when, d.proof.map((f) => f.key)];

/** True when two drafts hold the same change. */
export function sameDraft(a: Draft, b: Draft): boolean {
  return same(draftKey(a), draftKey(b));
}

/** The boxes with one action empty again. */
export function clearBox(boxes: Boxes, action: Action): Boxes {
  return { ...boxes, [action]: noBoxes()[action] };
}

/**
 * The actions whose boxes hold something that the member typed, chose or added. A chosen stage that the shipment is in
 * already is no text to lose.
 */
export function typedIn(given: Boxes, stage?: Stage): Action[] {
  const empty = noBoxes();
  const boxes = given.move.stage !== null && given.move.stage === stage ? { ...given, move: { ...given.move, stage: null } } : given;
  return (Object.keys(empty) as Action[]).filter((a) => !same(boxes[a], empty[a]));
}

/**
 * The boxes that still fit a shipment: an action that it can no longer take loses its text. `goneText` gives the words for
 * it. A picked proof that the shipment holds already leaves its box: it landed with a write that lost its answer.
 */
export function fitBoxes(boxes: Boxes, s: Standing & { proof?: readonly FileItem[] }): Boxes {
  let out = boxes;
  const fresh = notHeld(boxes.deliver.proof, s.proof ?? []);
  if (fresh.length < boxes.deliver.proof.length) out = { ...out, deliver: { ...out.deliver, proof: fresh } };
  for (const action of typedIn(out)) if (!allows(s, action)) out = clearBox(out, action);
  return out;
}

/** The words about typed text that has no place any more. Empty when nothing is lost. */
export function goneText(boxes: Boxes, s: Standing): string {
  const gone = typedIn(boxes, s.stage).filter((a) => !allows(s, a));
  if (!gone.length) return "";
  const names = [...new Set(gone.map((a) => ACTIONS[a]))];
  return ["What you entered under ", names.join(" and "), " is not kept, because the shipment does not take it any more."].join("");
}

/** What stops a change: the words for each box. Empty means that it can go. */
export function draftProblems(s: ShipForm, d: Draft, now: number): Partial<Record<"stage" | "place" | "due" | "note" | "receiver" | "when" | "proof", string>> {
  const out: ReturnType<typeof draftProblems> = {};
  const note = d.note.trim();
  if (d.action === "move" && d.stage === s.stage) out.stage = "Choose another stage.";
  if (d.action === "update") {
    if (!d.place.trim() && !d.due && !note) out.place = "Enter a place, a new delivery day or a note.";
    if (d.due && !isDay(d.due)) out.due = "Enter a day.";
    else if (d.due && d.due === s.due) out.due = "It is due on this day already. Enter another day, or leave it empty.";
  }
  if (d.place.trim().length > MAX_SHORT) out.place = `Keep it under ${MAX_SHORT} characters.`;
  if (d.action === "deliver" && d.receiver.trim().length < 2) out.receiver = "Enter the name of the person who received it.";
  else if (d.receiver.trim().length > MAX_SHORT) out.receiver = `Keep it under ${MAX_SHORT} characters.`;
  if (d.action === "problem" && note.length < 3) out.note = "Say what is wrong, such as: the truck broke down.";
  if (d.action === "solve" && note.length < 3) out.note = "Say how you solved it.";
  if (d.action === "reopen" && note.length < 3) out.note = "Say why you open it again.";
  if (note.length > MAX_NOTE) out.note = `Keep it under ${MAX_NOTE} characters.`;
  if (d.action === "deliver" && d.proof.length && s.proof.length + d.proof.length > MAX_FILES) {
    out.proof = `A shipment holds at most ${MAX_FILES} files of proof, with the ones of earlier deliveries. Deliver it without a new file, then remove an old one with Edit.`;
  }
  if (d.when !== null) {
    const at = typedTime(d.when);
    if (at === null) out.when = "Enter a day and a time.";
    else if (at > now) out.when = "This time is in the future. Enter the time when it happened.";
  }
  return out;
}

/** A typed time holds no seconds, so it is before a line only when it is in an earlier minute. */
const beforeMinute = (at: number, line: number) => at < Math.floor(line / 60_000) * 60_000;
const newest = (lines: readonly Line[]) => lines.reduce((top, l) => Math.max(top, timeOf(l.happenedAt) ?? 0), 0);

/** True when a move happened before the newest line with ANOTHER place. Its own line keeps its place, and the last place stays. */
function placeIsOld(s: ShipForm, d: Draft): boolean {
  const at = d.when === null ? null : typedTime(d.when);
  const last = s.lastPlace.trim().toLowerCase();
  return d.action === "move" && at !== null && !!d.place.trim() && !!last && d.place.trim().toLowerCase() !== last && beforeMinute(at, newest(s.lines.filter((l) => l.place.trim())));
}

const placeStays = (s: ShipForm) => ["The last place stays ", s.lastPlace.trim(), ", because it is newer."].join("");

/** The words after a move that left the last place as it was. Empty for each other change. */
const placeKept = (s: ShipForm, d: Draft | undefined) => (d && placeIsOld(s, d) ? [placeStays(s), " The history holds ", d.place.trim(), "."].join("") : "");

/** What a time before the newest line does, in words. Empty when the time is not before it. */
export function olderMove(s: ShipForm, d: Draft): string {
  const at = d.when === null ? null : typedTime(d.when);
  const last = newest(s.lines.filter((l) => l.kind !== "problem" && l.kind !== "solved"));
  const place = placeIsOld(s, d) ? placeStays(s) : "";
  if (at === null || !beforeMinute(at, last)) return place;
  return words(["This is before the newest line, of ", whenText(isoTime(last)), "."].join(""),
    d.action === "move" && d.stage !== s.stage ? ["The shipment still moves to ", stageOf(d.stage).label, "."].join("") : "", place);
}

const KIND_OF: Record<Action, EventKind> = { move: "moved", update: "updated", problem: "problem", solve: "solved", deliver: "delivered", reopen: "opened again" };

/**
 * The one write of a change: what changes on the shipment, one new line of the history, and the count of lines. Null when a
 * box has a problem, when the shipment does not take the action, or when the session gives no email.
 */
export function changePlan(s: ShipForm, d: Draft, by: Author): Plan | null {
  if (!s.id || !viewerEmail(by) || !allows(s, d.action) || Object.keys(draftProblems(s, d, by.now)).length) return null;
  const happened = d.when === null ? by.now : typedTime(d.when) ?? by.now;
  const position = lineCount(s) + 1;
  const note = d.note.trim();
  const change: Record<string, unknown> = d.action === "move" ? { stage: d.stage, ...(d.place.trim() && !placeIsOld(s, d) ? { last_place: d.place.trim() } : {}) }
    : d.action === "update" ? { ...(d.place.trim() ? { last_place: d.place.trim() } : {}), ...(d.due ? { due: d.due } : {}) }
    : d.action === "problem" ? { problem: note, problem_at: isoTime(by.now) }
      : d.action === "solve" ? { problem: null, problem_at: null }
        : d.action === "deliver" ? { stage: "delivered", receiver: d.receiver.trim(), delivered_at: isoTime(happened), proof: filesValue([...s.proof, ...notHeld(d.proof, s.proof)]),
          ...(s.proof.length || s.earlierProof.length ? { earlier_proof: filesValue(s.proof).map((f) => f.id).join(",") || null } : {}) }
          : { stage: d.stage, receiver: null, delivered_at: null };
  return {
    action: "object:shipment.update",
    args: { id: s.id, data: {
      ...change, event_count: position, last_event_at: isoTime(by.now), files: filesValue(s.files),
      events: [lineOf(KIND_OF[d.action], d.stage, happened, position, by, slotOf(s.id, position),
        { place: d.place, note, receiver: d.receiver, due: d.due, due_before: d.due ? s.due : "" })],
    } },
  };
}

/** The words after a change: what the shipment is now, and what is left to do. */
export function changeDone(s: ShipForm, plan: Plan, d: Draft): Notice {
  const next = afterPlan(s, plan);
  const { reference } = s;
  const open = hasProblem(next) && d.action !== "problem" ? "The problem is still open." : "";
  if (d.action === "move") return { tone: "success", title: [reference, "is now:", stageOf(next.stage).label].join(" "),
    text: words(placeKept(s, d), open) || undefined };
  if (d.action === "update") {
    const news = words(d.due ? ["The new delivery day is ", dayText(d.due), "."].join("") : "", d.place.trim() ? ["The last place is ", d.place.trim(), "."].join("") : "");
    return { tone: "success", title: [reference, "is updated"].join(" "), text: words(news, news ? "The text for the customer says it too." : "", open) || undefined };
  }
  if (d.action === "problem") return { tone: "success", title: ["The problem of", reference, "is open"].join(" "), text: "The stage stays as it was." };
  if (d.action === "solve") return { tone: "success", title: ["The problem of", reference, "is solved"].join(" ") };
  if (d.action === "deliver") {
    return { tone: "success", title: [reference, "is delivered to", d.receiver.trim()].join(" "), text: words(proofParts(next).now.length ? "" : ["It has no proof", next.proof.length ? "of this delivery yet." : "yet.", "You can add one with Edit."].join(" "), open) || undefined };
  }
  return { tone: "success", title: [reference, "is open again:", stageOf(next.stage).label].join(" "), text: words(s.proof.length ? "Its proof stays, as the proof of an earlier delivery." : "", open) || undefined };
}

// ── after a write, and the stale check ───────────────────────────────────────

/** The shipment after a change. A sample changes on the page only, so the page makes the change itself. */
export function afterPlan(s: ShipForm, plan: Plan): ShipForm {
  const data = plan.args.data as Record<string, unknown>;
  const text = (key: string, old: string) => (key in data ? str(data[key]) : old);
  const lines = (data.events as { data: Record<string, unknown> }[] | undefined) ?? [];
  return {
    ...s, due: "due" in data ? dayOf(data.due) : s.due, stage: "stage" in data ? stageOf(data.stage).id : s.stage, lastPlace: text("last_place", s.lastPlace), problem: text("problem", s.problem),
    problemAt: text("problem_at", s.problemAt), receiver: text("receiver", s.receiver), deliveredAt: text("delivered_at", s.deliveredAt),
    proof: "proof" in data ? filesOf(data.proof) : s.proof,
    earlierProof: "earlier_proof" in data ? str(data.earlier_proof).split(",").filter(Boolean) : s.earlierProof, files: "files" in data ? filesOf(data.files) : s.files,
    eventCount: "event_count" in data ? data.event_count as number : s.eventCount, lastEventAt: text("last_event_at", s.lastEventAt),
    lines: [...linesOf(lines.map((l) => l.data)), ...s.lines],
  };
}

/**
 * What each write rests on: every field of the shipment, with its count of lines and the id of each file. The lines are not
 * part of it, because the count and the time of the last one change with each new line.
 */
function basis(s: ShipForm): string {
  const { lines: _lines, proof, files, ...head } = s;
  return JSON.stringify({ head, proof: proof.map((f) => f.id), files: files.map((f) => f.id) });
}

/**
 * True when the shipment changed in the store after the page read it. `fresh` is null when it is gone. The screen reads the
 * shipment again just before each write, and writes nothing when this is true.
 */
export function changedSince(read: ShipForm, fresh: ShipForm | null): boolean {
  return !fresh || basis(read) !== basis(fresh);
}

/** The id of a record that a create answered: `{ id }` or `{ record: { id } }`. */
export function createdId(answer: unknown): string | null {
  const a = answer as { id?: unknown; record?: { id?: unknown } } | null;
  const id = a?.id ?? a?.record?.id;
  return typeof id === "string" && id ? id : null;
}

/**
 * True when the store refused a change because the shipment moved: the slot of the line is taken, or the card is out of
 * date. The first words are the message of the rule `one_change_at_a_time` of the manifest, and a test holds the two equal.
 */
export function movedOn(message: string | undefined): boolean {
  return /at the same time|changed after the card/i.test(message ?? "");
}

/** The value that the store holds for each box and each file that an edit writes. A box can refuse a stored value, so no box is asked here. */
function storedData(s: ShipForm): Record<string, unknown> {
  return {
    reference: s.reference, customer: s.customer || null, carrier: s.carrier || null, tracking: s.tracking || null, origin: s.origin || null,
    destination: s.destination || null, packages: s.packages, weight: s.weight, notes: s.notes || null,
    files: filesValue(s.files), proof: filesValue(s.proof),
  };
}

/** True when each stored value of the editor is the same in two reads. An edit of one then never writes over the other. */
export function sameStored(a: ShipForm, b: ShipForm): boolean {
  return isDelivered(a) === isDelivered(b) && same(storedData(a), storedData(b));
}

// ── the end of a write with no clear answer ──────────────────────────────────

/** The result of the last action. */
export interface Notice {
  tone: "success" | "warning" | "error";
  title: string;
  text?: string;
}

/** The one line of the history that a plan adds, or null for an edit. */
function lineIn(plan: Plan): Line | null {
  const line = ((plan.args.data as { events?: { data: Record<string, unknown> }[] }).events ?? [])[0]?.data;
  return line ? linesOf([line])[0] : null;
}

/** True when a shipment holds each value of an edit. Any other change is named by its line only. */
export function holdsPlan(s: ShipForm, plan: Plan): boolean {
  if (lineIn(plan)) return false;
  const stored = storedData(s);
  return Object.entries(plan.args.data as Record<string, unknown>).every(([key, value]) => same(stored[key], value));
}

/** Whose change the store holds, for a plan whose answer was lost. */
export type Whose = "mine" | "other" | "absent" | "unknown";

/**
 * Whose change stands at the place that a plan wrote, after an answer that was lost. `mine`: the line there is the line of
 * the plan. `other`: another line stands there, so the plan is never stored, because one place holds one line. `absent`: no
 * line stands there, so the plan is not stored YET, and it can still land. `unknown`: the plan has no line, or the place is
 * older than the lines that the page read.
 */
export function whoseChange(plan: Plan, fresh: ShipForm): Whose {
  const sent = lineIn(plan);
  if (!sent) return "unknown";
  const there = fresh.lines.find((l) => l.position === sent.position);
  if (there) {
    const equal = (["authorEmail", "savedAt", "happenedAt", "kind", "stage", "place", "due", "dueBefore", "receiver", "note"] as const).every((k) => there[k] === sent[k]);
    return equal ? "mine" : "other";
  }
  const oldest = fresh.lines[fresh.lines.length - 1]?.position ?? lineCount(fresh) + 1;
  return lineCount(fresh) >= sent.position && oldest > sent.position ? "unknown" : "absent";
}

/** What the line of a plan did, in words: "moved to In transit". Empty for an edit. */
export function lineText(plan: Plan): string {
  const line = lineIn(plan);
  if (!line) return "";
  if (line.kind === "moved") return ["moved to", stageOf(line.stage).label].join(" ");
  if (line.kind === "delivered") return ["delivered to", line.receiver].join(" ");
  if (line.kind === "updated") {
    const news = [line.due ? ["the delivery day to", dayText(line.due)].join(" ") : "", line.place ? ["the place to", line.place].join(" ") : ""].filter(Boolean).join(" and ");
    return news ? ["updated", news].join(" ") : "wrote an update";
  }
  return { booked: "booked", problem: "reported a problem", solved: "solved the problem", "opened again": "opened it again" }[line.kind];
}

/** One write that this page sent. `draft` holds the boxes of a change. */
export interface Sent {
  plan: Plan;
  draft?: Draft;
  /** True for an edit that a read looked for and did not find. It can still land, and no notice names it again. */
  seen?: boolean;
}

/** The open writes of a shipment, sorted by a read of it. */
export interface Settled {
  mine: Sent[];
  other: Sent[];
  absent: Sent[];
  unknown: Sent[];
  /** The end of the write that this click sent. Null when the click sent none. */
  own: Whose | null;
  /** The writes that stay open: each one that can still land. */
  left: Sent[];
  /** The changes that must leave the boxes: each one that is stored, and each one that can be stored but is out of sight. */
  clear: Draft[];
}

/**
 * Sort the open writes of a shipment by a fresh read of it. `just` is the write that this click sent: its end is told apart
 * from the end of an earlier one. An edit has no line, so it stays open until the shipment holds its values.
 */
export function settle(writes: readonly Sent[], fresh: ShipForm, just: Plan | null): Settled {
  const out: Settled = { mine: [], other: [], absent: [], unknown: [], own: null, left: [], clear: [] };
  for (const one of writes) {
    const whose = whoseChange(one.plan, fresh);
    if (one.plan === just) out.own = whose;
    else if (!one.seen) out[whose].push(one);
    if ((whose === "mine" || whose === "unknown") && one.draft) out.clear.push(one.draft);
    if (whose === "absent") out.left.push(one);
    else if (!lineIn(one.plan) && !holdsPlan(fresh, one.plan)) out.left.push({ ...one, seen: true });
  }
  return out;
}

/**
 * The boxes after a read: a stored change leaves them, and so does the text that has no place any more. `pressed` is a move
 * that did not go. Its stage stays in the box, because the next stage of the changed shipment can be another one, and a
 * second press must never send a move that the member did not read.
 */
export function settledBoxes(boxes: Boxes, before: Standing, fresh: Standing & { proof?: readonly FileItem[] }, clear: readonly Draft[], pressed?: Draft): Boxes {
  let out = boxes;
  for (const draft of clear) if (sameDraft(draftOf(boxes, draft.action, before), draft)) out = clearBox(out, draft.action);
  out = fitBoxes(out, fresh);
  return pressed?.action === "move" && allows(fresh, "move") ? { ...out, move: { ...out.move, stage: pressed.stage } } : out;
}

/** True when an open write of this page sent the same edit before. */
export function sentBefore(writes: readonly Sent[], plan: Plan): boolean {
  return !lineIn(plan) && writes.some((one) => !lineIn(one.plan) && same(one.plan.args, plan.args));
}

/** The words about the earlier writes that a read settled. Empty when there are none. */
export function earlyText({ mine, other }: Pick<Settled, "mine" | "other">): string {
  // Two tries of one change stand for one place, so a stored one settles the others.
  return mine.length ? ["Your earlier change is stored: ", lineText(mine[0].plan), "."].join("")
    : other.length ? ["Your earlier change is not saved, because another one came first: ", lineText(other[0].plan), "."].join("") : "";
}

/** How the shipment stands now, for the notice of a change that did not go. */
export function standsNow(s: ShipForm): string {
  return words(["The stage is", stageOf(s.stage).label, "now."].join(" "), hasProblem(s) ? "A problem is open." : "");
}

/** The words when the shipment is already as the change would make it: two members can report one event. Else empty. */
function doneAlready(d: Draft, s: ShipForm, before: ShipForm): string {
  if (d.action === "update") {
    const due = d.due && s.due === d.due ? "It is due on this day already." : s.due !== before.due && s.due ? ["It is due on ", dayText(s.due), " now."].join("") : "";
    const place = d.place.trim() && s.lastPlace.trim().toLowerCase() === d.place.trim().toLowerCase() ? "It has this last place already, so check before you send it again." : "";
    return words(due, place);
  }
  if (d.action === "move") return d.stage === s.stage ? "It is in this stage already, so check before you move it again." : "";
  if (d.action === "deliver") return isDelivered(s) ? ["It is delivered already", s.receiver ? [", to ", s.receiver].join("") : "", "."].join("") : "";
  if (d.action === "problem") return hasProblem(s) ? ["Somebody reported a problem already: ", s.problem.trim(), /[.!?]$/.test(s.problem.trim()) ? "" : "."].join("") : "";
  if (d.action === "solve") return hasProblem(s) ? "" : "The problem is solved already.";
  return isDelivered(s) ? "" : "It is open again already.";
}

/** The notice of a write whose page change also ended an upload that still ran. */
export function withLostFile(n: Notice, lost: boolean): Notice {
  return !lost ? n : { ...n, tone: n.tone === "error" ? "error" : "warning", text: words(n.text ?? "", "The file that still uploaded is not kept.") };
}

/** The write that a check is about. */
export interface Checked {
  plan: Plan;
  what: string;
  /** The shipment as the page read it. */
  before: ShipForm;
  /** The boxes of a change. An edit has none. */
  draft?: Draft;
  /** All boxes of the page at the click. A change has them, and an edit has none. */
  boxes?: Boxes;
}

/** The end of a check that found a changed shipment. */
export interface Stale {
  notice: Notice;
  /** True when the shipment holds this change already, so its form is done. */
  held: boolean;
  /** True when the open editor stays, on the shipment as it is now. */
  keep: boolean;
}

/** The words of a page that shows a shipment after an answer was lost, when nobody can say whose change it is. */
const SHOWN_NOW = "The connection dropped during your last change. The page now shows what is stored.";
const LOOKS_FIRST = "Try again: the page looks for it first, so it is not stored twice.";
const KEPT = "What you typed is still here.";
const EDITS_GONE = "Your typed edits and the files that you added are not kept. Edit it again if it still needs your change.";

/**
 * What the page says when a check finds a changed shipment, and what stays open. `state` is `before` for the check of a
 * click, `unsure` after a lost answer, and `refused` when the store took another change first. `again` is true when an open
 * write of this page sent the same edit. Only a write of this page can be "your change".
 */
export function staleNotice(w: Checked, state: "before" | "unsure" | "refused", ends: Settled, fresh: ShipForm, again: boolean): Stale {
  const { reference } = w.before;
  const { draft } = w;
  const now = standsNow(fresh);
  const rest = settledBoxes(w.boxes ?? noBoxes(), w.before, { ...w.before, proof: fresh.proof }, ends.clear);
  const gone = goneText(rest, fresh);
  // The place of a stored older move is said only while the shipment still has the place of before it.
  const stored = ends.own === "mine" ? draft : ends.mine[0]?.draft;
  const place = fresh.lastPlace === w.before.lastPlace ? placeKept(w.before, stored) : "";

  if (ends.own === "mine") {
    return { held: true, keep: false, notice: {
      tone: "success", title: ["Your change to", reference, "is stored"].join(" "), text: words("The connection dropped during it.", place, now, gone),
    } };
  }
  if (holdsPlan(fresh, w.plan)) {
    const early = earlyText(ends);
    // The page cannot know who saved the values, so it names nobody.
    return { held: true, keep: false, notice: { tone: early ? "error" : "success", title: [reference, again ? "holds your change now" : "holds these values already"].join(" "),
      text: words(again ? "" : "This save changed nothing.", early, now) } };
  }

  // An edit writes the boxes of the editor only. So it stays open when none of them moved, and one more press saves it.
  const keep = !draft && sameStored(w.before, fresh);
  const twice = !!draft && ends.mine.some((one) => one.draft && sameDraft(one.draft, draft));
  // The place is too old to read. The change can be stored, so its boxes start empty.
  const hidden = [...ends.unknown.map((one) => lineText(one.plan)), ends.own === "unknown" ? lineText(w.plan) : ""].find(Boolean);
  const kept = !draft ? (keep ? "Your edits are still here, and they are not saved yet. Save them again." : EDITS_GONE)
    : twice ? "The boxes are empty now, so it does not go out twice."
      : hidden ? ["The boxes are empty now. Look in the history for this change:", [hidden, "."].join("")].join(" ")
        : !allows(fresh, draft.action) ? "" : words(KEPT, ends.mine.length ? "It is not saved, and it would be one more change." : "");
  const open = ends.own === "absent" || ends.absent.length > 0;
  const why = earlyText({ mine: ends.mine, other: draft ? [] : ends.other })
    || (draft && (state === "refused" || ends.own === "other" || ends.other.length) ? "Another change came first. Your change is not saved."
      : open ? ["Somebody else changed this shipment, and the page does not find your", ends.own === "absent" ? "change yet." : ["earlier change yet: ", lineText(ends.absent[0].plan), "."].join("")].join(" ")
        : ends.unknown.length || ends.own === "unknown" ? SHOWN_NOW
          : "Somebody else changed this shipment after you opened it. Nothing is saved.");
  return { held: false, keep, notice: {
    tone: "error",
    title: ends.own === "absent" ? [w.what, "may not be saved"].join(" ")
      // "Try again" would ask for a second change where one is stored.
      : ends.mine.length ? ["Check", reference].join(" ") : [reference, "changed. Check it, then try again."].join(" "),
    text: words(why, place, now, draft && !twice && !hidden ? doneAlready(draft, fresh, w.before) : "", kept, gone, open && draft && !ends.mine.length ? LOOKS_FIRST : ""),
  } };
}

/** The title of one line of the history. An update names its place and its new day here. */
export function lineTitle(l: Line): string {
  if (l.kind === "updated") {
    const day = l.due ? ["New delivery day: ", dayText(l.due), l.dueBefore ? [", it was ", dayText(l.dueBefore)].join("") : ""].join("") : "";
    return [l.place || !day ? ["Update", l.place].filter(Boolean).join(": ") : "", day].filter(Boolean).join(". ");
  }
  if (l.kind === "problem") return "Problem";
  if (l.kind === "solved") return "Problem solved";
  if (l.kind === "delivered") return l.receiver ? ["Delivered to", l.receiver].join(" ") : "Delivered";
  return l.kind === "opened again" ? ["Opened again:", stageOf(l.stage).label].join(" ") : stageOf(l.stage).label;
}

/** The packages and the weight in words: "3 packages, 12.5 kg". */
export function loadText(s: Pick<ShipRow, "packages" | "weight">, number: (n: number) => string): string {
  return [s.packages === null ? "" : [number(s.packages), s.packages === 1 ? "package" : "packages"].join(" "), s.weight === null ? "" : [number(s.weight), "kg"].join(" ")].filter(Boolean).join(", ");
}

/** The day of a stored day, or the words for none. */
export const dueDay = (day: string): string => dayText(day) || "No due date";
