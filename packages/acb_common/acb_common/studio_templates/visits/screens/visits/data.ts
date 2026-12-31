/**
 * The data of the field visits app: the rows of the door, the forms of the page, and the one write of each action.
 * Pure: it imports only `./visiting`. The screen passes the door, and the tests pass plain rows.
 *
 * A visit is one record of `visit`. Each step, each change of its plan and each save of its report is one record of
 * `visit_line`. The lines field `lines` of `visit` lets ONE write make the change and add its line, all or none. So the
 * visit and its history never disagree.
 *
 * Two members at once: three things stop a change that rests on an old visit.
 *   1. The screen reads the visit again just before each write, and compares it (`changedSince`).
 *   2. Each update names `photos`, so the platform refuses an approved card when the visit changed after the card
 *      (`record_changed`).
 *   3. Each new line names its `slot`: the visit and the place of the line. The store holds one line for each slot. So of
 *      two changes that rest on one visit, the store takes the first one and refuses the second one whole.
 *
 * The follow-up of a report is a visit too. It names the visit that it follows in `follows`. The report never says that its
 * follow-up is planned: the page asks if a visit follows it. So the two can never disagree.
 */
import {
  boxTime, codeOf, emailOf, isLive, isoTime, kindOf, lengthText, newCode, sameTime, slotText, isoDay, statusOf, timeOf, typedTime, whenText,
  type LineKind, type Standing, type Status,
} from "./visiting";

/** The most files of one field: a `many` file field holds at most 20 files. */
export const MAX_FILES = 20;
/** The most characters of a customer, a contact and the name of a person. */
export const MAX_SHORT = 200;
/** The most characters of a note of a line, and of a reason. */
export const MAX_NOTE = 500;
/** The most characters of a long text. The line of a correction keeps the four texts of before, and the store takes 20,000. */
export const MAX_LONG = 4_000;
/** The lengths that the box offers, in minutes. */
export const LENGTHS = [30, 45, 60, 90, 120, 180, 240, 360, 480] as const;

export interface Person {
  email: string;
  name: string;
}

/** One line of the history of a visit. `status` is the status after it. */
export interface Line {
  /** A key for React that stays the same between two renders. */
  key: string;
  id?: string;
  /** The place of the line in the history, from 1. 0 when the store holds none. */
  position: number;
  kind: LineKind;
  status: Status;
  /** The new start of a changed plan and the one before it, or "". */
  startsAt: string;
  startsBefore: string;
  /** The new engineer of a changed plan, or "". */
  engineerName: string;
  note: string;
  /** The words of the report before a correction, or "". */
  before: string;
  author: string;
  authorEmail: string;
  savedAt: string;
}

/**
 * One photo. A saved one has its id only: its name shows when the page opens the file. `id` is null for a pick in the
 * draft preview, which uploads nothing, so a save never writes it.
 */
export interface FileItem {
  key: string;
  id: string | null;
  name: string;
}

/** One visit in a list. */
export interface VisitRow extends Standing {
  id: string;
  code: string;
  customer: string;
  engineerName: string;
  address: string;
  contact: string;
  phone: string;
  job: string;
  why: string;
  workDone: string;
  partsUsed: string;
  followUp: string;
  acceptedBy: string;
  /** The time of the press "I am on site", or "". A new plan clears it. */
  arrivedAt: string;
  closedAt: string;
  /** The id of the visit that this one follows, or "". */
  follows: string;
  lineCount: number;
  lastLineAt: string;
  /** True for a sample of the first open. It is never saved. */
  sample?: boolean;
}

/** One visit on its page. `lines` holds the newest lines of the history, and `lineCount` counts all of them. */
export interface VisitForm extends Omit<VisitRow, "id" | "sample"> {
  id?: string;
  notes: string;
  photos: FileItem[];
  addedBy: string;
  addedByEmail: string;
  lines: Line[];
}

/** The boxes of the editor. A saved visit shows its plan there, and only its page changes it, with a line of the history. */
export interface EditForm {
  id?: string;
  code: string;
  customer: string;
  address: string;
  contact: string;
  phone: string;
  job: string;
  notes: string;
  /** The plan of a new visit. */
  when: string;
  minutes: number;
  engineer: Person;
  /** The id of the visit that a new one follows, or "". */
  follows: string;
}

/** The engineer of a visit that has none. */
export const NOBODY: Person = { email: "", name: "" };

const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const words = (...parts: string[]): string => parts.filter(Boolean).join(" ");
const whole = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? Math.max(0, Math.round(v)) : 0);
const linkOf = (v: unknown): string => str(v && typeof v === "object" ? (v as { id?: unknown }).id : v);

let seq = 0;
/** A new key for a line or a file of the page. */
export function newKey(): string {
  seq += 1;
  return `k-${seq}`;
}

/** The saved files of a record, from the stored value of a file field: a list of `{ id }`. An id that stands twice is one file. */
export function filesOf(value: unknown): FileItem[] {
  const list = Array.isArray(value) ? value : value ? [value] : [];
  const ids = list.map((v) => (v && typeof v === "object" ? (v as { id?: unknown }).id : null)).filter((id): id is string => typeof id === "string" && !!id);
  return [...new Set(ids)].map((id) => ({ key: newKey(), id, name: "" }));
}

/** The value of a file field that a write sends: each file with an id, once. A pick of the preview has no id, so it stays out. */
export function filesValue(files: readonly FileItem[]): { id: string }[] {
  return [...new Set(files.flatMap((f) => f.id ?? []))].map((id) => ({ id }));
}

export function visitRowOf(row: Record<string, unknown>): VisitRow {
  return {
    id: str(row.id), code: str(row.code), customer: str(row.customer), engineer: str(row.engineer).toLowerCase(), engineerName: str(row.engineer_name),
    startsAt: sameTime(row.starts_at), minutes: whole(row.minutes), address: str(row.address), contact: str(row.contact), phone: str(row.phone), job: str(row.job),
    status: statusOf(row.status).id, why: str(row.why), workDone: str(row.work_done), partsUsed: str(row.parts_used), followUp: str(row.follow_up),
    acceptedBy: str(row.accepted_by), arrivedAt: sameTime(row.arrived_at), closedAt: sameTime(row.closed_at), follows: linkOf(row.follows), lineCount: whole(row.line_count), lastLineAt: sameTime(row.last_line_at),
  };
}

/** The lines of the history, the newest first. */
export function linesOf(rows: readonly Record<string, unknown>[]): Line[] {
  return [...rows].sort((a, b) => (Number(b.position) || 0) - (Number(a.position) || 0)).map((row) => ({
    key: newKey(), id: str(row.id) || undefined, position: whole(row.position), kind: kindOf(row.kind), status: statusOf(row.status).id,
    startsAt: sameTime(row.starts_at), startsBefore: sameTime(row.starts_before), engineerName: str(row.engineer_name), note: str(row.note), before: str(row.before),
    author: str(row.author), authorEmail: str(row.author_email), savedAt: sameTime(row.saved_at),
  }));
}

/** The rows of a read with each record once, and the later one of two. A record that moves while a long read runs can come on two pages. */
export function distinct<T extends { id?: unknown }>(rows: readonly T[]): T[] {
  return [...new Map(rows.map((r) => [String(r.id), r])).values()];
}

/**
 * How many lines the history holds: the stored count, or the place of the newest line when that is larger. Another door
 * can store a count that is too low. The next place would then be a place that is taken, and no change could ever land.
 */
export function lineCount(form: Pick<VisitForm, "lineCount" | "lines">): number {
  return Math.max(form.lineCount, form.lines[0]?.position ?? 0);
}

export function visitFormOf(row: Record<string, unknown>, lines: Line[]): VisitForm {
  const { id, ...r } = visitRowOf(row);
  return { ...r, id: id || undefined, notes: str(row.notes), photos: filesOf(row.photos), addedBy: str(row.added_by), addedByEmail: str(row.added_by_email), lines };
}

/** The row of a form, for the list and the counts. */
export function rowOf(form: VisitForm, sample = false): VisitRow {
  const { notes: _notes, photos: _photos, addedBy: _by, addedByEmail: _email, lines: _lines, id, ...row } = form;
  return { ...row, id: id ?? "", ...(sample ? { sample } : {}) };
}

/** How a visit is named in a notice: its number and its customer. */
export const nameOf = (v: { code: string; customer: string }): string => [v.code, v.customer.trim()].filter(Boolean).join(", ");

// ── the follow-up of a report ────────────────────────────────────────────────

/** Each visit that follows another one, by the id of the visit that it follows. */
export function followersOf(rows: readonly VisitRow[]): Map<string, VisitRow> {
  return new Map(rows.filter((r) => r.follows).map((r) => [r.follows, r]));
}

/** True for a report whose follow-up work has no visit that will take place. A cancelled follow-up counts as none. */
export function waitsForVisit(v: { status: Status; followUp: string }, next: Pick<VisitRow, "status"> | undefined): boolean {
  return v.status === "done" && !!v.followUp.trim() && (!next || next.status === "cancelled");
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

/**
 * The members that the engineer box offers: the viewer first, then each member who has a real visit in the list, by name. A
 * sample names a made-up person, so its engineer is never offered: a save would write that person as a real engineer.
 */
export function engineerChoices(rows: readonly { engineer: string; engineerName: string; sample?: boolean }[], me: Viewer | null): Person[] {
  const mine = viewerEmail(me);
  const out = new Map<string, Person>(mine ? [[mine, { email: mine, name: me?.name || mine }]] : []);
  const rest = rows.filter((r) => r.engineer && !r.sample).map((r) => ({ email: r.engineer, name: r.engineerName || r.engineer }));
  for (const p of rest.sort((a, b) => a.name.localeCompare(b.name))) if (!out.has(p.email)) out.set(p.email, p);
  return [...out.values()];
}

// ── the editor ───────────────────────────────────────────────────────────────

/** The boxes of a new visit: the next full hour, for one hour, with no engineer. */
export function newVisit(now: number, more: Partial<EditForm> = {}): EditForm {
  // The hour of the member: a zone such as India is half an hour off the hour of UTC.
  const next = new Date(now);
  next.setHours(next.getHours() + 1, 0, 0, 0);
  return {
    code: newCode(), customer: "", address: "", contact: "", phone: "", job: "", notes: "", when: boxTime(next.getTime()), minutes: 60,
    engineer: NOBODY, follows: "", ...more,
  };
}

/** The boxes of the follow-up of a report. It takes the site, the engineer and the words of the follow-up. The member chooses the time. */
export function followUpOf(v: VisitForm, now: number): EditForm {
  return newVisit(now, {
    customer: v.customer, address: v.address, contact: v.contact, phone: v.phone, job: v.followUp, when: "", engineer: { email: v.engineer, name: v.engineerName }, follows: v.id ?? "",
  });
}

/** The boxes of a saved visit. A save writes no plan, no step and no report: its page changes them, with a line of the history. */
export function editFormOf(v: VisitForm): EditForm {
  return {
    id: v.id, code: v.code, customer: v.customer, address: v.address, contact: v.contact, phone: v.phone, job: v.job, notes: v.notes,
    when: boxTime(timeOf(v.startsAt) ?? 0), minutes: v.minutes, engineer: { email: v.engineer, name: v.engineerName }, follows: v.follows,
  };
}

/** A customer of an earlier visit, with the site and the contact of the newest one. */
export interface KnownSite {
  customer: string;
  address: string;
  contact: string;
  phone: string;
}

/** The customers of earlier visits whose name holds the typed text, at most 4. One site stands once. The newest visit comes first. */
export function knownSites(rows: readonly VisitRow[], text: string): KnownSite[] {
  const typed = text.trim().toLowerCase();
  if (typed.length < 2) return [];
  const out = new Map<string, KnownSite>();
  for (const r of [...rows].sort((a, b) => b.startsAt.localeCompare(a.startsAt))) {
    const key = [r.customer, r.address].join("\n").trim().toLowerCase();
    if (!r.sample && r.address.trim() && r.customer.toLowerCase().includes(typed) && !out.has(key)) out.set(key, { customer: r.customer, address: r.address, contact: r.contact, phone: r.phone });
  }
  return [...out.values()].slice(0, 4);
}

const TOO_LONG = (max: number) => `Keep it under ${max.toLocaleString("en-IN")} characters.`;

/** A text that is no whole email. The engineer box holds it as a name with no email. */
const engineerProblem = (p: Person): string => (!p.email && p.name ? "Enter a whole email, such as name@company.in, or choose Nobody yet." : "");

/** What stops a visit from being saved: a field key to its words. */
export function editProblems(form: EditForm): Record<string, string> {
  const out: Record<string, string> = {};
  if (!form.customer.trim()) out.customer = "Enter the customer.";
  if (!form.job.trim()) out.job = "Say what the engineer does there.";
  if (!form.address.trim()) out.address = "Enter the address of the site.";
  if (!form.id && typedTime(form.when) === null) out.when = "Enter a day and a time.";
  if (!form.id && engineerProblem(form.engineer)) out.engineer = engineerProblem(form.engineer);
  for (const key of ["customer", "contact", "phone"] as const) if (form[key].trim().length > MAX_SHORT) out[key] = TOO_LONG(MAX_SHORT);
  for (const key of ["address", "job", "notes"] as const) if (form[key].trim().length > MAX_LONG) out[key] = TOO_LONG(MAX_LONG);
  return out;
}

export interface Plan {
  /** `object:visit.create` or `object:visit.update`. */
  action: string;
  args: Record<string, unknown>;
}

const orNull = (s: string): string | null => (s.trim() ? s.trim() : null);

/** The place of the next line. The store holds one line for each slot, so two changes of one visit never both land. */
export function slotOf(id: string, position: number): string {
  return [id, position].join(":");
}

/** One new line of the history. `slot` is null for the first line of a new visit, which has no id yet. */
function lineOf(kind: LineKind, status: Status, position: number, by: Author, slot: string | null, more: Record<string, string>) {
  const text = Object.fromEntries(Object.entries(more).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
  return { data: { kind, status, author: by.name.trim() || viewerEmail(by), author_email: viewerEmail(by), saved_at: isoTime(by.now), position, ...text, ...(slot ? { slot } : {}) } };
}

/** The value that the store holds for each box that an edit writes. */
function boxData(form: Pick<EditForm, "customer" | "address" | "contact" | "phone" | "job" | "notes">): Record<string, unknown> {
  return {
    customer: orNull(form.customer), address: orNull(form.address), contact: orNull(form.contact), phone: orNull(form.phone), job: orNull(form.job), notes: orNull(form.notes),
  };
}

/**
 * The one write of the editor. A new visit starts as planned, with the first line of its history in the same write. An
 * update writes each box and names the photos of `saved`, and never the plan, a step or the report. Null when the session
 * gives no email, or when the time of a new visit is missing.
 */
export function savePlan(form: EditForm, by: Author, saved: Pick<VisitForm, "photos"> | null = null): Plan | null {
  if (!viewerEmail(by)) return null;
  if (form.id) return { action: "object:visit.update", args: { id: form.id, data: { ...boxData(form), photos: filesValue(saved?.photos ?? []) } } };
  const start = typedTime(form.when);
  if (start === null) return null;
  const engineer = emailOf(form.engineer.email);
  const made: Record<string, unknown> = {
    code: form.code, ...boxData(form), starts_at: isoTime(start), minutes: form.minutes, engineer, engineer_name: engineer ? orNull(form.engineer.name) ?? engineer : null,
    follows: form.follows ? { id: form.follows } : null, status: "planned", line_count: 1, last_line_at: isoTime(by.now), added_by: orNull(by.name) ?? viewerEmail(by),
    added_by_email: viewerEmail(by),
    lines: [lineOf("planned", "planned", 1, by, null, { starts_at: isoTime(start), engineer_name: engineer ? form.engineer.name || engineer : "" })],
  };
  // A create leaves out each empty value, so the store keeps no null.
  return { action: "object:visit.create", args: { data: Object.fromEntries(Object.entries(made).filter(([, v]) => v !== null)) } };
}

// ── a change of a visit ──────────────────────────────────────────────────────

/** What a member can do on the page of a visit. */
export type Action = "go" | "arrive" | "plan" | "miss" | "cancel" | "draft" | "finish" | "correct";
/** The boxes that a member fills. The three saves of a report share one. */
export type BoxId = "plan" | "miss" | "cancel" | "report";

export const boxOf = (action: Action): BoxId | null => (action === "go" || action === "arrive" ? null : action === "plan" || action === "miss" || action === "cancel" ? action : "report");
const BOX_NAMES: Record<BoxId, string> = { plan: "the plan", miss: "Missed", cancel: "Cancel", report: "the report" };

/** The words of a report. */
export type ReportKey = "work" | "parts" | "followUp" | "acceptedBy";
export const REPORT_KEYS: readonly ReportKey[] = ["work", "parts", "followUp", "acceptedBy"];
/** The field of the page and of the store, and the label of each one. */
const REPORT: Record<ReportKey, { form: "workDone" | "partsUsed" | "followUp" | "acceptedBy"; store: string; label: string }> = {
  work: { form: "workDone", store: "work_done", label: "What was done" }, parts: { form: "partsUsed", store: "parts_used", label: "Parts used" },
  followUp: { form: "followUp", store: "follow_up", label: "Follow-up work" }, acceptedBy: { form: "acceptedBy", store: "accepted_by", label: "Accepted by" },
};
export const reportLabel = (key: ReportKey): string => REPORT[key].label;

/**
 * The boxes of the page. A null means that the member did not touch the box, so it follows the visit. The page keeps the
 * photos as what the member added and took out, so a photo of another member never leaves with a save.
 */
export interface Boxes {
  plan: { when: string | null; minutes: number | null; engineer: Person | null; note: string };
  miss: { note: string };
  cancel: { note: string };
  report: Record<ReportKey, string | null> & { added: FileItem[]; removed: string[] };
}

export function noBoxes(): Boxes {
  return {
    plan: { when: null, minutes: null, engineer: null, note: "" }, miss: { note: "" }, cancel: { note: "" },
    report: { work: null, parts: null, followUp: null, acceptedBy: null, added: [], removed: [] },
  };
}

/** One change that a member sends: the boxes of its action at the click. */
export interface Draft {
  action: Action;
  /** The start in the form of the box. */
  when: string;
  minutes: number;
  engineer: Person;
  note: string;
  report: Record<ReportKey, string>;
  photos: FileItem[];
}

/** True when the visit can take an action. The store holds the same order of the steps. */
export function allows(v: Standing, action: Action): boolean {
  if (action === "go") return v.status === "planned" && !!v.engineer;
  if (action === "arrive") return (v.status === "planned" || v.status === "on the way") && !!v.engineer;
  if (action === "plan") return v.status !== "done";
  if (action === "miss") return isLive(v);
  if (action === "cancel") return isLive(v) || v.status === "missed";
  return action === "correct" ? v.status === "done" : v.status === "on site";
}

/** True when the visit takes the boxes of an id now. */
export function takes(v: Standing, box: BoxId): boolean {
  return box === "report" ? v.status === "on site" || v.status === "done" : allows(v, box);
}

/** The form that the page of a visit opens with. A visit that needs no words opens with none. */
export function startPanel(v: Standing): BoxId | null {
  return v.status === "on site" ? "report" : v.status === "missed" || (v.status === "planned" && !v.engineer) ? "plan" : null;
}

/** The text of the box of a start. A visit that did not take place asks for a new time. */
const planTime = (v: Standing): string => (isLive(v) && timeOf(v.startsAt) !== null ? boxTime(timeOf(v.startsAt)!) : "");
type Filled = Standing & Pick<VisitForm, "engineerName" | "workDone" | "partsUsed" | "followUp" | "acceptedBy" | "photos">;

/** The added photos that the visit does not hold yet. One that landed with a lost answer is a saved photo, so it is out. */
const freshPhotos = (added: readonly FileItem[], v: Pick<VisitForm, "photos">): FileItem[] => added.filter((f) => !f.id || !v.photos.some((p) => p.id === f.id));

/** The change that the boxes of an action hold. */
export function draftOf(boxes: Boxes, action: Action, v: Filled): Draft {
  const { plan, report } = boxes;
  return {
    action, when: plan.when ?? planTime(v), minutes: plan.minutes ?? v.minutes, engineer: plan.engineer ?? { email: v.engineer, name: v.engineerName },
    note: action === "plan" || action === "miss" || action === "cancel" ? boxes[action].note : "",
    report: Object.fromEntries(REPORT_KEYS.map((k) => [k, report[k] ?? v[REPORT[k].form]])) as Draft["report"],
    photos: [...v.photos.filter((f) => !f.id || !report.removed.includes(f.id)), ...freshPhotos(report.added, v)],
  };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** True when two drafts hold the same change. */
export function sameDraft(a: Draft, b: Draft): boolean {
  if (a.action !== b.action) return false;
  const box = boxOf(a.action);
  return box === null || (box === "report" ? same([a.report, filesValue(a.photos)], [b.report, filesValue(b.photos)])
    : box === "plan" ? same([a.when, a.minutes, a.engineer.email, a.note.trim()], [b.when, b.minutes, b.engineer.email, b.note.trim()]) : a.note.trim() === b.note.trim());
}

/** The boxes with one of them empty again. */
export function clearBox(boxes: Boxes, box: BoxId | null): Boxes {
  return box ? { ...boxes, [box]: noBoxes()[box] } : boxes;
}

/** The boxes that hold something that the member typed, chose or added, and that the visit does not hold already. */
export function typedIn(boxes: Boxes, v: Filled): BoxId[] {
  const { plan, report } = boxes;
  const out: BoxId[] = [];
  if (plan.note.trim() || (plan.when !== null && plan.when !== planTime(v)) || (plan.minutes !== null && plan.minutes !== v.minutes) || (plan.engineer && plan.engineer.email !== v.engineer)) out.push("plan");
  if (boxes.miss.note.trim()) out.push("miss");
  if (boxes.cancel.note.trim()) out.push("cancel");
  if (reportTyped(report, v)) out.push("report");
  return out;
}

function reportTyped(report: Boxes["report"], v: Filled): boolean {
  return freshPhotos(report.added, v).length > 0 || v.photos.some((f) => !!f.id && report.removed.includes(f.id)) || REPORT_KEYS.some((k) => report[k] !== null && report[k]!.trim() !== v[REPORT[k].form].trim());
}

/**
 * The boxes that still fit a visit: one that the visit can no longer take loses its text, and `goneText` says it. The words
 * of a report always stay, because an engineer can write them for an hour. `goneText` says where they are. A photo that the
 * visit holds now leaves the added ones.
 */
export function fitBoxes(boxes: Boxes, v: Filled): Boxes {
  let out: Boxes = { ...boxes, report: { ...boxes.report, added: freshPhotos(boxes.report.added, v) } };
  for (const box of ["plan", "miss", "cancel"] as const) if (!takes(v, box)) out = clearBox(out, box);
  return out;
}

/** True when the store keeps a report for a visit that is not on site and not done. Its page does not show the report then. */
export function holdsDraft(v: VisitForm): boolean {
  return v.status !== "on site" && v.status !== "done" && (v.photos.length > 0 || REPORT_KEYS.some((k) => !!v[REPORT[k].form].trim()));
}

/** The words about typed text that the visit does not take now. Empty when there is none. */
export function goneText(boxes: Boxes, before: Filled, now: Standing): string {
  const typed = typedIn(boxes, before).filter((b) => !takes(now, b));
  const gone = typed.filter((b) => b !== "report").map((b) => BOX_NAMES[b]);
  return words(gone.length ? ["What you entered under ", gone.join(" and "), " is not kept, because the visit does not take it any more."].join("") : "",
    typed.includes("report") ? "Your report is not saved. Its words stay on this page, and they show again when the visit is on site." : "");
}

/** The parts of a report that a draft changes, as their labels. */
function changedParts(v: Filled, d: Draft): string[] {
  const parts = REPORT_KEYS.filter((k) => d.report[k].trim() !== v[REPORT[k].form].trim()).map((k) => REPORT[k].label);
  return same(filesValue(v.photos), filesValue(d.photos)) ? parts : [...parts, "Photos"];
}

/** The new start of a plan in milliseconds, or null when it stays. A stored start can hold seconds, and the box holds none. */
function movedTo(v: Standing, d: Draft): number | null {
  const start = timeOf(v.startsAt);
  return start !== null && d.when === boxTime(start) ? null : typedTime(d.when);
}

/** What stops a change: the words for each box. Empty means that it can go. */
export function draftProblems(v: VisitForm, d: Draft): Partial<Record<"when" | "engineer" | "note" | "photos" | "same" | ReportKey, string>> {
  const out: ReturnType<typeof draftProblems> = {};
  const box = boxOf(d.action);
  if (box === "plan") {
    if (engineerProblem(d.engineer)) out.engineer = engineerProblem(d.engineer);
    if (typedTime(d.when) === null) out.when = isLive(v) ? "Enter a day and a time." : "Enter the new day and time.";
    else if (v.status === "planned" && movedTo(v, d) === null && d.minutes === v.minutes && !out.engineer && d.engineer.email === v.engineer) out.same = "Nothing is different yet. Change the time, the length or the engineer.";
  }
  if (d.action === "miss" && d.note.trim().length < 3) out.note = "Say why, such as: nobody was at the site.";
  if (d.action === "cancel" && d.note.trim().length < 3) out.note = "Say why, such as: the customer fixed it.";
  if (d.note.trim().length > MAX_NOTE) out.note = TOO_LONG(MAX_NOTE);
  if (box === "report") {
    if (d.action !== "draft" && d.report.work.trim().length < 3) out.work = "Say what you did. A visit that is done needs it.";
    for (const k of ["work", "parts", "followUp"] as const) if (d.report[k].trim().length > MAX_LONG) out[k] = TOO_LONG(MAX_LONG);
    if (d.report.acceptedBy.trim().length > MAX_SHORT) out.acceptedBy = TOO_LONG(MAX_SHORT);
    if (d.photos.length > MAX_FILES) out.photos = `A visit holds at most ${MAX_FILES} photos. Remove one first.`;
    if (d.action !== "finish" && !changedParts(v, d).length) out.same = d.action === "draft" ? "The app holds this draft already." : "Nothing is different yet. Change the report first.";
  }
  return out;
}

const AFTER: Record<Action, Status | null> = { go: "on the way", arrive: "on site", plan: "planned", miss: "missed", cancel: "cancelled", draft: null, finish: "done", correct: null };

/** What a change writes on the visit, and the kind and the words of its line. */
function changeOf(v: VisitForm, d: Draft, by: Author): { data: Record<string, unknown>; kind: LineKind; more: Record<string, string> } {
  if (d.action === "go") return { data: {}, kind: "on the way", more: {} };
  if (d.action === "arrive") return { data: { arrived_at: isoTime(by.now) }, kind: "on site", more: {} };
  if (d.action === "plan") {
    const start = movedTo(v, d);
    const engineer = emailOf(d.engineer.email);
    const name = engineer ? d.engineer.name.trim() || engineer : "";
    return {
      // Only what differs goes out, so the approval card names nothing that stays.
      data: {
        ...(start === null ? {} : { starts_at: isoTime(start) }), ...(d.minutes === v.minutes ? {} : { minutes: d.minutes }),
        ...((engineer ?? "") === v.engineer ? {} : { engineer, engineer_name: name || null }), ...(v.why ? { why: null } : {}), ...(v.closedAt ? { closed_at: null } : {}),
        ...(v.arrivedAt ? { arrived_at: null } : {}),
      },
      kind: v.status === "planned" ? "plan changed" : "planned again",
      more: {
        note: [d.minutes === v.minutes ? "" : ["Length: ", lengthText(d.minutes), "."].join(""), d.note.trim()].filter(Boolean).join(" "), ...(start === null ? {} : { starts_at: isoTime(start), starts_before: v.startsAt }),
        ...((engineer ?? "") === v.engineer ? {} : { engineer_name: name || "No engineer" }),
      },
    };
  }
  if (d.action === "miss" || d.action === "cancel") {
    return { data: { why: d.note.trim(), closed_at: d.action === "cancel" ? isoTime(by.now) : null }, kind: d.action === "miss" ? "missed" : "cancelled", more: { note: d.note } };
  }
  const report = Object.fromEntries(REPORT_KEYS.map((k) => [REPORT[k].store, orNull(d.report[k])]));
  if (d.action === "finish") return { data: { ...report, closed_at: isoTime(by.now) }, kind: "done", more: {} };
  if (d.action === "draft") return { data: report, kind: "draft saved", more: {} };
  const old = REPORT_KEYS.filter((k) => d.report[k].trim() !== v[REPORT[k].form].trim());
  return { data: report, kind: "report corrected", more: {
    note: ["Changed:", changedParts(v, d).join(", ")].join(" "),
    before: old.map((k) => [REPORT[k].label, ": ", v[REPORT[k].form].trim() || "empty"].join("")).join("\n"),
  } };
}

/**
 * The one write of a change: what changes on the visit, one new line of the history, and the count of lines. Null when a
 * box has a problem, when the visit does not take the action, or when the session gives no email.
 */
export function changePlan(v: VisitForm, d: Draft, by: Author): Plan | null {
  if (!v.id || !viewerEmail(by) || !allows(v, d.action) || Object.keys(draftProblems(v, d)).length) return null;
  const position = lineCount(v) + 1;
  const status = AFTER[d.action] ?? v.status;
  const { data, kind, more } = changeOf(v, d, by);
  return {
    action: "object:visit.update",
    args: { id: v.id, data: {
      ...data, ...(status === v.status ? {} : { status }), line_count: position, last_line_at: isoTime(by.now),
      photos: filesValue(boxOf(d.action) === "report" ? d.photos : v.photos), lines: [lineOf(kind, status, position, by, slotOf(v.id, position), more)],
    } },
  };
}

/** The words after a change: what the visit is now, and what is left to do. */
export function changeDone(v: VisitForm, plan: Plan, d: Draft, today: string): Notice {
  const next = afterPlan(v, plan);
  const name = nameOf(v);
  const title = (text: string): string => [name, text].join(" ");
  if (d.action === "go") return { tone: "success", title: title("is on the way"), text: "Press again when you arrive." };
  if (d.action === "arrive") return { tone: "success", title: title("is on site"), text: "Write the report below when the work is done." };
  if (d.action === "plan") return { tone: "success", title: title(v.status === "planned" ? "has a new plan" : "is planned again"),
    text: [slotText(next, today), next.engineerName ? [", with ", next.engineerName].join("") : ", with no engineer yet", "."].join("") };
  if (d.action === "miss") return { tone: "success", title: title("is missed"), text: "It waits under To plan until it has a new time." };
  if (d.action === "cancel") return { tone: "success", title: title("is cancelled"), text: "You can plan it again later." };
  if (d.action === "draft") return { tone: "success", title: ["The draft of the report of", name, "is saved"].join(" "), text: "The visit is still on site. Finish it when the report is ready." };
  if (d.action === "correct") return { tone: "success", title: ["The report of", name, "is corrected"].join(" "), text: "The history keeps the words of before." };
  return { tone: "success", title: title("is done"), text: next.followUp.trim() ? "Plan the follow-up now, or leave it for the coordinator under To plan." : undefined };
}

// ── after a write, and the stale check ───────────────────────────────────────

/** The visit after a change. A sample changes on the page only, so the page makes the change itself. */
export function afterPlan(v: VisitForm, plan: Plan): VisitForm {
  const data = plan.args.data as Record<string, unknown>;
  const text = (key: string, old: string) => (key in data ? str(data[key]) : old);
  const lines = (data.lines as { data: Record<string, unknown> }[] | undefined) ?? [];
  return {
    ...v, status: "status" in data ? statusOf(data.status).id : v.status, startsAt: text("starts_at", v.startsAt), minutes: "minutes" in data ? whole(data.minutes) : v.minutes,
    engineer: text("engineer", v.engineer), engineerName: text("engineer_name", v.engineerName), why: text("why", v.why), workDone: text("work_done", v.workDone),
    partsUsed: text("parts_used", v.partsUsed), followUp: text("follow_up", v.followUp), acceptedBy: text("accepted_by", v.acceptedBy), arrivedAt: text("arrived_at", v.arrivedAt), closedAt: text("closed_at", v.closedAt),
    photos: "photos" in data ? filesOf(data.photos) : v.photos, lineCount: "line_count" in data ? whole(data.line_count) : v.lineCount, lastLineAt: text("last_line_at", v.lastLineAt),
    lines: [...linesOf(lines.map((l) => l.data)), ...v.lines],
  };
}

/**
 * What each write rests on: every field of the visit, with its count of lines and the id of each photo. The lines are not
 * part of it, because the count and the time of the last one change with each new line.
 */
function basis(v: VisitForm): string {
  const { lines: _lines, photos, ...head } = v;
  return JSON.stringify({ head, photos: photos.map((f) => f.id) });
}

/**
 * True when the visit changed in the store after the page read it. `fresh` is null when it is gone. The screen reads the
 * visit again just before each write, and writes nothing when this is true.
 */
export function changedSince(read: VisitForm, fresh: VisitForm | null): boolean {
  return !fresh || basis(read) !== basis(fresh);
}

/** The id of a record that a create answered: `{ id }` or `{ record: { id } }`. */
export function createdId(answer: unknown): string | null {
  const a = answer as { id?: unknown; record?: { id?: unknown } } | null;
  const id = a?.id ?? a?.record?.id;
  return typeof id === "string" && id ? id : null;
}

/**
 * True when the store refused a change because the visit moved: the slot of the line is taken, or the card is out of date.
 * The first words are the message of the rule `one_change_at_a_time` of the manifest, and a test holds the two equal.
 */
export function movedOn(message: string | undefined): boolean {
  return /at the same time|changed after the card/i.test(message ?? "");
}

const storedData = (v: VisitForm): Record<string, unknown> => ({ ...boxData(v), photos: filesValue(v.photos) });

/** True when each stored value of the editor is the same in two reads. An edit of one then never writes over the other. */
export function sameStored(a: VisitForm, b: VisitForm): boolean {
  return same(storedData(a), storedData(b));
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
  const line = ((plan.args.data as { lines?: { data: Record<string, unknown> }[] }).lines ?? [])[0]?.data;
  return line ? linesOf([line])[0] : null;
}

/** True when a visit holds each value of an edit. Any other change is named by its line only. */
export function holdsPlan(v: VisitForm, plan: Plan): boolean {
  if (lineIn(plan)) return false;
  const stored = storedData(v);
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
export function whoseChange(plan: Plan, fresh: VisitForm): Whose {
  const sent = lineIn(plan);
  if (!sent) return "unknown";
  const there = fresh.lines.find((l) => l.position === sent.position);
  if (there) return (["authorEmail", "savedAt", "kind", "status", "startsAt", "engineerName", "note"] as const).every((k) => there[k] === sent[k]) ? "mine" : "other";
  const oldest = fresh.lines[fresh.lines.length - 1]?.position ?? lineCount(fresh) + 1;
  return lineCount(fresh) >= sent.position && oldest > sent.position ? "unknown" : "absent";
}

/** What the line of a plan did, in words, after "Your earlier change is stored:". Empty for an edit. */
export function lineText(plan: Plan): string {
  const line = lineIn(plan);
  return line ? lineWords(line) : "";
}

function lineWords(line: Line): string {
  if (line.kind === "plan changed" || line.kind === "planned again") {
    const news = [line.startsAt ? ["the new time is", whenText(line.startsAt)].join(" ") : "", line.engineerName ? ["the engineer is", line.engineerName].join(" ") : ""].filter(Boolean).join(" and ");
    return news || (line.kind === "plan changed" ? "the plan" : "it is planned again");
  }
  return { planned: "it is planned", "on the way": "it is on the way", "on site": "it is on site", "draft saved": "the draft of the report", done: "it is done", missed: "it is missed",
    cancelled: "it is cancelled", "report corrected": "the corrected report" }[line.kind];
}

/**
 * Who changed a visit after the page read it. `own`: the lines of this member, the oldest first. `others`: somebody else has a
 * line too, or the page cannot read each new line. An edit of the customer, the place or the job has no line, so nobody can say whose it is.
 */
export interface News {
  own: Line[];
  others: boolean;
}

/**
 * The lines that came after the `count` lines of the page. A page that was loaded again does not know its writes of before, so
 * only the email on a line tells whose it is. `mine` holds the writes of this page that are stored, so they are no news.
 */
export function newsOf(count: number, fresh: VisitForm, me: string, mine: readonly Sent[] = []): News {
  const known = new Set(mine.map((one) => lineIn(one.plan)?.position ?? 0).filter((at) => at > count));
  const all = fresh.lines.filter((l) => l.position > count && !known.has(l.position));
  const own = all.filter((l) => !!me && l.authorEmail.toLowerCase() === me).reverse();
  return { own, others: own.length < all.length || all.length + known.size < lineCount(fresh) - count };
}

const REPORT_KINDS: readonly LineKind[] = ["draft saved", "done", "report corrected"];

/**
 * The own change of the member that a page did not know, with what it holds, or "" when there is none. `before` is the visit as
 * the page read it, or null when it read a row only. With a line of somebody else too, nobody can say whose words the report holds.
 */
export function ownText({ own, others }: News, before: VisitForm | null, fresh: VisitForm): string {
  if (!own.length) return "";
  const report = !!before && !others && own.some((l) => REPORT_KINDS.includes(l.kind));
  const parts = !report ? [] : REPORT_KEYS.filter((k) => fresh[REPORT[k].form] !== before[REPORT[k].form])
    .map((k) => [REPORT[k].label, ": ", shortText(fresh[REPORT[k].form].trim()) || "empty"].join(""));
  const photos = report && !same(filesValue(before.photos), filesValue(fresh.photos)) ? ["Photos"] : [];
  const holds = [...parts, ...photos].join(", ").replace(/\.$/, "");
  return words("You changed this visit after this page read it, and that change is stored:", [own.map(lineWords).join(", "), "."].join(""), holds ? ["It holds: ", holds, "."].join("") : "",
    others ? "Somebody else changed it too." : "", before && !same(boxData(before), boxData(fresh)) ? "The details of the visit changed too, by you in another place or by somebody else." : "");
}
/** The start of a long text of the report. It never ends in half of an emoji. */
const shortText = (text: string): string => (text.length <= 80 ? text : [text.slice(0, 80).replace(/[\uD800-\uDBFF]$/, ""), "…"].join(""));

/** One write that this page sent. `draft` holds the boxes of a change. */
export interface Sent {
  plan: Plan;
  draft?: Draft;
  /** True for an edit that a read looked for and did not find. It can still land, and no notice names it again. */
  seen?: boolean;
}

/** The open writes of a visit, sorted by a read of it. */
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
 * Sort the open writes of a visit by a fresh read of it. `just` is the write that this click sent: its end is told apart
 * from the end of an earlier one. An edit has no line, so it stays open until the visit holds its values.
 */
export function settle(writes: readonly Sent[], fresh: VisitForm, just: Plan | null): Settled {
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

/** The photos that a change of the report added to a visit, by id. */
const photosOf = (draft: Draft, before: Pick<VisitForm, "photos">): string[] => (boxOf(draft.action) !== "report" ? []
  : draft.photos.flatMap((f) => (f.id && !before.photos.some((p) => p.id === f.id) ? [f.id] : [])));

/**
 * The boxes after a read: a stored change leaves them, and so does the text that has no place any more. A photo of a stored
 * change leaves them also when the visit does not hold it now: another member removed it, and the store takes it no more.
 */
export function settledBoxes(boxes: Boxes, before: Filled, fresh: Filled, clear: readonly Draft[]): Boxes {
  let out = boxes;
  for (const draft of clear) if (sameDraft(draftOf(boxes, draft.action, before), draft)) out = clearBox(out, boxOf(draft.action));
  const sent = new Set(clear.flatMap((draft) => photosOf(draft, before)));
  if (out.report.added.some((f) => f.id && sent.has(f.id))) out = { ...out, report: { ...out.report, added: out.report.added.filter((f) => !f.id || !sent.has(f.id)) } };
  return fitBoxes(out, fresh);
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

/** How the visit stands now, for the notice of a change that did not go. */
export function standsNow(v: VisitForm): string {
  return [["The status is", statusOf(v.status).label].join(" "), v.status === "planned" ? [", for ", whenText(v.startsAt), v.engineerName ? [" with ", v.engineerName].join("") : ""].join("") : "", "."].join("");
}

/** The notice of a write whose page change also ended an upload that still ran. */
export function withLostFile(n: Notice, lost: boolean): Notice {
  return !lost ? n : { ...n, tone: n.tone === "error" ? "error" : "warning", text: words(n.text ?? "", "The photo that still uploaded is not kept.") };
}

/** The write that a check is about. */
export interface Checked {
  plan: Plan;
  what: string;
  /** The visit as the page read it. */
  before: VisitForm;
  /** The boxes of a change. An edit has none. */
  draft?: Draft;
  /** All boxes of the page at the click. A change has them, and an edit has none. */
  boxes?: Boxes;
  /** The email of the member at the page. */
  me: string;
}

/** The end of a check that found a changed visit. */
export interface Stale {
  notice: Notice;
  /** True when the visit holds this change already, so its form is done. */
  held: boolean;
  /** True when the open editor stays, on the visit as it is now. */
  keep: boolean;
}

/** The words of a page that shows a visit after an answer was lost, when nobody can say whose change it is. */
const SHOWN_NOW = "The connection dropped during your last change. The page now shows what is stored.";
const LOOKS_FIRST = "Try again: the page looks for it first, so it is not stored twice.";
const KEPT = "What you typed is still here.";
const EDITS_GONE = "Your typed edits are not kept. Edit it again if it still needs your change.";

/**
 * The words when another member saved the report that this member writes. A save then takes the place of those words. `ours`
 * holds the changes of this page that are stored, or that can be: their words are never the words of somebody else. `news` holds
 * the changes of this member that the page did not know.
 */
function reportMoved(w: Checked, fresh: VisitForm, ours: readonly Sent[], news: News): string {
  const typed = w.boxes?.report;
  const own = (k: ReportKey) => ours.some(({ draft }) => !!draft && boxOf(draft.action) === "report" && draft.report[k].trim() === fresh[REPORT[k].form].trim());
  const both = typed ? REPORT_KEYS.filter((k) => typed[k] !== null && !own(k) && fresh[REPORT[k].form] !== w.before[REPORT[k].form] && typed[k]!.trim() !== fresh[REPORT[k].form].trim()) : [];
  if (!both.length) return "";
  const parts = both.map((k) => REPORT[k].label).join(", ");
  return news.own.length ? [news.others ? "You or somebody else" : "You", " also changed this part of the report: ", parts, ". The words on this page take the place of the stored ones when you save."].join("")
    : ["Somebody else also changed this part of the report: ", parts, ". Your words take the place of theirs when you save."].join("");
}

/**
 * The words when the photos are not the ones that the member left on the page. A photo of a stored change can be gone, because
 * another member removed it. Or it stands in the report again, because the member took it out of the box after the save.
 */
function photosMoved(w: Checked, fresh: VisitForm, clear: readonly Draft[]): string {
  const sent = clear.flatMap((draft) => photosOf(draft, w.before));
  const stands = (id: string) => fresh.photos.some((f) => f.id === id);
  const inBox = (id: string) => !!w.boxes?.report.added.some((f) => f.id === id);
  return words(sent.some((id) => inBox(id) && !stands(id)) ? "A photo of your earlier change is not in the report any more." : "",
    w.boxes && sent.some((id) => !inBox(id) && stands(id)) ? "Check the photos." : "");
}

/**
 * What the page says when a check finds a changed visit, and what stays open. `state` is `before` for the check of a click,
 * `unsure` after a lost answer, and `refused` when the store took another change first. `again` is true when an open write of
 * this page sent the same edit. Only a write of this page can be "your change".
 */
export function staleNotice(w: Checked, state: "before" | "unsure" | "refused", ends: Settled, fresh: VisitForm, again: boolean): Stale {
  const name = nameOf(w.before);
  const { draft } = w;
  const now = standsNow(fresh);
  const rest = settledBoxes(w.boxes ?? noBoxes(), w.before, w.before, ends.clear);
  const gone = goneText(rest, { ...w.before, photos: fresh.photos }, fresh);

  if (ends.own === "mine") {
    return { held: true, keep: false, notice: { tone: "success", title: ["Your change to", name, "is stored"].join(" "), text: words("The connection dropped during it.", now, photosMoved(w, fresh, ends.clear), gone) } };
  }
  if (holdsPlan(fresh, w.plan)) {
    const early = earlyText(ends);
    // The page cannot know who saved the values, so it names nobody.
    return { held: true, keep: false, notice: { tone: early ? "error" : "success", title: [name, again ? "holds your change now" : "holds these values already"].join(" "),
      text: words(again ? "" : "This save changed nothing.", early, now) } };
  }

  // An edit writes the boxes of the editor only. So it stays open when none of them moved, and one more press saves it.
  const keep = !draft && sameStored(w.before, fresh);
  const box = draft ? boxOf(draft.action) : null;
  const twice = !!draft && !!box && ends.mine.some((one) => one.draft && sameDraft(one.draft, draft));
  // The place is too old to read. The change can be stored, so its boxes start empty.
  const hidden = [...ends.unknown.map((one) => lineText(one.plan)), ends.own === "unknown" ? lineText(w.plan) : ""].find(Boolean);
  const typed = typedIn(rest, { ...w.before, photos: fresh.photos }).some((b) => takes(fresh, b));
  const kept = !draft ? (keep ? "Your edits are still here, and they are not saved yet. Save them again." : EDITS_GONE)
    : twice ? "The boxes are empty now, so it does not go out twice."
      : hidden ? ["Look in the history for this change: ", hidden, "."].join("") : typed ? KEPT : "";
  const open = ends.own === "absent" || ends.absent.length > 0;
  // A visit that is planned again has a plan to read, so the notice names it (`now`).
  const already = draft && draft.action !== "plan" && AFTER[draft.action] === fresh.status && fresh.status !== w.before.status ? "It has this status already." : "";
  const news = newsOf(lineCount(w.before), fresh, w.me, ends.mine);
  const own = ownText(news, w.before, fresh);
  // With no new line, only an edit can have moved the visit. It carries no name, and it can be of this member.
  const edited = lineCount(fresh) === lineCount(w.before);
  const why = earlyText({ mine: ends.mine, other: draft ? [] : ends.other })
    || (own && !ends.unknown.length && ends.own !== "unknown" ? words(own, open ? "The page does not find your last change yet." : "This press saved nothing.", draft && typed ? "Look at it first, so you do not save the same thing twice." : "") : "")
    || (draft && (state === "refused" || ends.own === "other" || ends.other.length) ? "Another change came first. Your change is not saved."
      : open ? [edited ? "The details of this visit changed, by you in another place or by somebody else, and the page" : "Somebody else changed this visit, and the page", "does not find your", ends.own === "absent" ? "change yet." : ["earlier change yet: ", lineText(ends.absent[0].plan), "."].join("")].join(" ")
        : ends.unknown.length || ends.own === "unknown" ? SHOWN_NOW
          : edited ? "The details of this visit changed after you opened it, by you in another place or by somebody else. Nothing is saved."
            : "Somebody else changed this visit after you opened it. Nothing is saved.");
  return { held: false, keep, notice: {
    tone: "error",
    title: ends.own === "absent" ? [w.what, "may not be saved"].join(" ")
      // "Try again" would ask for a second change where one is stored.
      : ends.mine.length || own ? ["Check", name].join(" ") : [name, "changed. Check it, then try again."].join(" "),
    text: words(why, already || now, kept, reportMoved(w, fresh, [...ends.mine, ...ends.unknown], news), photosMoved(w, fresh, ends.clear), gone, open && draft && !ends.mine.length ? LOOKS_FIRST : ""),
  } };
}

/** The words under a line of the history: the new time, the new engineer and the note. */
export function lineDetail(l: Line): string {
  const time = l.startsAt && l.kind !== "planned" ? [["New time:", whenText(l.startsAt)].join(" "), l.startsBefore ? [", it was ", whenText(l.startsBefore)].join("") : ""].join("") : l.startsAt ? ["Time:", whenText(l.startsAt)].join(" ") : "";
  return [time, l.engineerName ? ["Engineer:", l.engineerName].join(" ") : "", l.note, l.before ? ["Before:", l.before].join("\n") : ""].filter(Boolean).join("\n");
}

/** The visits that a typed text finds: in the number, the customer, the engineer, the address, the contact or the job. */
export function searched<T extends VisitRow>(rows: readonly T[], text: string): T[] {
  const q = text.trim().toLowerCase();
  return q ? rows.filter((r) => [r.code, r.customer, r.engineerName, r.address, r.contact, r.job].join("\n").toLowerCase().includes(q)) : [...rows];
}

/** The number that a text names, or "". A word such as a customer is no number while the search still finds visits with it. */
export function askedCode(rows: readonly VisitRow[], text: string): string {
  const code = codeOf(text);
  return /^V-[2-9A-Z]{5}$/.test(code) && (rows.some((r) => r.code === code) || !searched(rows, text).length) ? code : "";
}

/** Today for the notices of a visit, in the day of the member. */
export const todayOf = (now: number): string => isoDay(now);
