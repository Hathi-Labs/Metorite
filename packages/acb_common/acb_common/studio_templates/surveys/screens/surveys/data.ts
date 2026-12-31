/**
 * The data of the site survey app: the rows of the door, the forms of the page, and the one write of each action. Pure: it
 * imports only `./surveying`. The screen passes the door, and the tests pass plain rows.
 *
 * A survey is one record of `survey`. Its checklist, its measurements and its photos are records of their own, and so is each
 * line of its history. A surveyor works on the page and saves many answers at once (`Work`). One save is ONE update of the
 * survey: the lines fields of `survey` hold each answer, measurement and photo, with one line of the history. The store takes
 * all of it or none, so the survey and its history never disagree, and one save costs one approval at most.
 *
 * Two members at once: three things stop a change that rests on an old survey.
 *   1. The screen reads the survey again just before each write, and compares it (`changedSince`).
 *   2. Each update names `files`, so the platform refuses an approved card when the survey changed after the card
 *      (`record_changed`).
 *   3. Each update adds a line that names its `slot`: the survey and the place of the line. The store holds one line for each
 *      slot. So of two changes that rest on one survey, the store takes the first one and refuses the second one whole.
 */
import {
  ANSWERS, answerLabel, answerOf, boxValue, codeOf, dayText, emailOf, isDay, isLive, isOpen, isoDay, isoTime, kindOf, names, nearDay, newCode, plural, sameTime, sizeText, statusOf,
  typedValue,
  type Answer, type LineKind, type Standing, type Status,
} from "./surveying";

/** The most files of one field: a `many` file field holds at most 20 files. */
export const MAX_FILES = 20;
export const MAX_SHORT = 200;
export const MAX_NOTE = 500;
export const MAX_LONG = 4_000;
/** One save of the store holds 49 lines, and a new survey writes its whole checklist in one. */
export const MAX_ITEMS = 40;
/** The ones that were taken out count too, so that a page reads all of them. */
export const MAX_READINGS = 200;
export const MAX_PHOTOS = 100;
/** The 49 lines of the store, less the line of the history. */
export const MAX_CHANGES = 48;
/** An approval card holds 32 KB. The rest is room for the frame around it. */
export const MAX_BYTES = 28_000;
/** The largest save that surely fits a card. The editor checks it, and a save of work that grew does too. */
const MAX_CARD = 31_000;
/** The store keeps at most 20 files of a member that no save took yet. */
export const MAX_NEW_PHOTOS = 15;

export interface Person {
  email: string;
  name: string;
}

export interface Line {
  key: string;
  id?: string;
  /** The place of the line in the history, from 1. 0 when the store holds none. */
  position: number;
  kind: LineKind;
  status: Status;
  day: string;
  dayBefore: string;
  surveyorName: string;
  note: string;
  before: string;
  author: string;
  authorEmail: string;
  savedAt: string;
}

/** `id` is null for a pick in the draft preview, which uploads nothing. A saved file has its id only. */
export interface FileItem {
  key: string;
  id: string | null;
  name: string;
}

export interface Check {
  id: string;
  position: number;
  label: string;
  answer: Answer;
  note: string;
  by: string;
  byEmail: string;
  at: string;
  solvedNote: string;
  solvedBy: string;
  solvedAt: string;
}

export interface Reading {
  id: string;
  position: number;
  label: string;
  value: number;
  unit: string;
  by: string;
  byEmail: string;
  at: string;
  was: string;
  fixedBy: string;
  fixedAt: string;
}

/** One stored photo. `file` is the id of its file, and `item` the id of its item, or "". */
export interface Photo {
  id: string;
  position: number;
  file: string;
  label: string;
  item: string;
  by: string;
  byEmail: string;
  at: string;
}

export interface SurveyRow extends Standing {
  id: string;
  code: string;
  site: string;
  address: string;
  customer: string;
  contact: string;
  phone: string;
  surveyorName: string;
  reason: string;
  startedAt: string;
  finishedAt: string;
  reviewedAt: string;
  reviewedBy: string;
  lineCount: number;
  lastLineAt: string;
  items: number;
  openItems: number;
  openProblems: number;
  sample?: boolean;
}

/** One survey on its page. `lines` holds the newest lines of the history, and `lineCount` counts all of them. */
export interface SurveyForm extends Omit<SurveyRow, "id" | "sample"> {
  id?: string;
  brief: string;
  notes: string;
  files: FileItem[];
  addedBy: string;
  addedByEmail: string;
  checks: Check[];
  readings: Reading[];
  photos: Photo[];
  /** The last place that the store used in each list, with the rows that a member took out. */
  last: { checks: number; readings: number; photos: number };
  lines: Line[];
}

export const NOBODY: Person = { email: "", name: "" };

const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
/** The parts that are not empty, with a space between them. */
export const words = (...parts: (string | undefined)[]): string => parts.filter(Boolean).join(" ");
const whole = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? Math.max(0, Math.round(v)) : 0);
const linkOf = (v: unknown): string => str(v && typeof v === "object" ? (v as { id?: unknown }).id : v);
const dayOf = (v: unknown): string => (isDay(str(v).slice(0, 10)) ? str(v).slice(0, 10) : "");
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
type RawRow = Record<string, unknown>;
/** A record with no entry of one id. */
export const without = <T,>(all: Record<string, T>, id: string): Record<string, T> => Object.fromEntries(Object.entries(all).filter(([k]) => k !== id));

let seq = 0;
export function newKey(): string {
  seq += 1;
  return `k-${seq}`;
}

/** The saved files of a stored value. An id that stands twice is one file. */
export function filesOf(value: unknown): FileItem[] {
  const list = Array.isArray(value) ? value : value ? [value] : [];
  return [...new Set(list.map(linkOf).filter(Boolean))].map((id) => ({ key: newKey(), id, name: "" }));
}

export function filesValue(files: readonly FileItem[]): { id: string }[] {
  return files.filter((f): f is FileItem & { id: string } => !!f.id).map((f) => ({ id: f.id }));
}

export function surveyRowOf(row: RawRow): SurveyRow {
  return {
    id: str(row.id), code: str(row.code), site: str(row.site), address: str(row.address), customer: str(row.customer), contact: str(row.contact), phone: str(row.phone),
    surveyor: str(row.surveyor).toLowerCase(), surveyorName: str(row.surveyor_name), day: dayOf(row.day), status: statusOf(row.status).id, reason: str(row.reason),
    startedAt: sameTime(row.started_at), finishedAt: sameTime(row.finished_at), reviewedAt: sameTime(row.reviewed_at), reviewedBy: str(row.reviewed_by),
    lineCount: whole(row.line_count), lastLineAt: sameTime(row.last_line_at), items: whole(row.item_count), openItems: whole(row.open_items), openProblems: whole(row.open_problems),
  };
}

const byPosition = (a: { position: number }, b: { position: number }) => a.position - b.position;
const kept = (row: RawRow): boolean => str(row.removed) !== "yes";

export function checkOf(row: RawRow): Check {
  return {
    id: str(row.id), position: whole(row.position), label: str(row.label), answer: answerOf(row.answer), note: str(row.note), by: str(row.answered_by), byEmail: str(row.answered_by_email),
    at: sameTime(row.answered_at), solvedNote: str(row.solved_note), solvedBy: str(row.solved_by), solvedAt: sameTime(row.solved_at),
  };
}

function readingOf(row: RawRow): Reading {
  return {
    id: str(row.id), position: whole(row.position), label: str(row.label), value: Number(row.value) || 0, unit: str(row.unit), by: str(row.author), byEmail: str(row.author_email),
    at: sameTime(row.measured_at), was: str(row.was), fixedBy: str(row.corrected_by), fixedAt: sameTime(row.corrected_at),
  };
}

function photoOf(row: RawRow): Photo {
  return { id: str(row.id), position: whole(row.position), file: linkOf(row.photo), label: str(row.label), item: linkOf(row.item), by: str(row.author), byEmail: str(row.author_email), at: sameTime(row.added_at) };
}

export function linesOf(rows: readonly RawRow[]): Line[] {
  return [...rows].sort((a, b) => whole(b.position) - whole(a.position)).map((row) => ({
    key: newKey(), id: str(row.id) || undefined, position: whole(row.position), kind: kindOf(row.kind), status: statusOf(row.status).id, day: dayOf(row.day), dayBefore: dayOf(row.day_before),
    surveyorName: str(row.surveyor_name), note: str(row.note), before: str(row.before), author: str(row.author), authorEmail: str(row.author_email), savedAt: sameTime(row.saved_at),
  }));
}

export function distinct<T extends { id?: unknown }>(rows: readonly T[]): T[] {
  return [...new Map(rows.map((r) => [String(r.id), r])).values()];
}

/** The stored count, or the place of the newest line when another door stored a count that is too low. A place that is taken stops each change. */
export function lineCount(form: Pick<SurveyForm, "lineCount" | "lines">): number {
  return Math.max(form.lineCount, form.lines[0]?.position ?? 0);
}

export interface SurveyParts {
  checks: readonly RawRow[];
  readings: readonly RawRow[];
  photos: readonly RawRow[];
  lines: readonly RawRow[];
}

export function surveyFormOf(row: RawRow, parts: SurveyParts): SurveyForm {
  const { id, ...r } = surveyRowOf(row);
  const last = (rows: readonly RawRow[]) => rows.reduce((max, x) => Math.max(max, whole(x.position)), 0);
  return {
    ...r, id: id || undefined, brief: str(row.brief), notes: str(row.notes), files: filesOf(row.files), addedBy: str(row.added_by), addedByEmail: str(row.added_by_email),
    checks: parts.checks.filter(kept).map(checkOf).sort(byPosition), readings: parts.readings.filter(kept).map(readingOf).sort(byPosition),
    photos: parts.photos.map(photoOf).filter((p) => p.file).sort(byPosition), last: { checks: last(parts.checks), readings: last(parts.readings), photos: last(parts.photos) },
    lines: linesOf(parts.lines),
  };
}

export function rowOf(form: SurveyForm, sample = false): SurveyRow {
  const { brief: _b, notes: _n, files: _f, addedBy: _by, addedByEmail: _e, checks, readings: _r, photos: _p, last: _t, lines: _l, id, ...row } = form;
  return { ...row, id: id ?? "", ...countsOf(checks), ...(sample ? { sample } : {}) };
}

function countsOf(checks: readonly Check[]) {
  return { items: checks.length, openItems: checks.filter((c) => !!lacks(c)).length, openProblems: checks.filter(isProblem).length };
}

export const lacks = (c: { answer: Answer; note: string }): "" | "no answer" | "needs a note" => (!c.answer ? "no answer" : c.answer === "problem" && !c.note.trim() ? "needs a note" : "");
export const isProblem = (c: { answer: Answer; note: string; solvedNote: string }): boolean => c.answer === "problem" && !(c.note.trim() && c.solvedNote.trim());

export const nameOf = (v: { code: string; site: string }): string => [v.code, v.site.trim()].filter(Boolean).join(", ");

// ── who writes

export interface Viewer {
  name?: string;
  email?: string;
}

export interface Author {
  name: string;
  email: string;
  now: number;
}

/** Each write needs an email, so the app fails closed. */
export const NO_VIEWER = "The app cannot tell who you are, so it cannot write in your name. Open the app again from Metorite.";

export function viewerEmail(me: Viewer | null | undefined): string {
  return (me?.email ?? "").trim().toLowerCase();
}

/** The viewer first, then each member who has a real survey. A sample names a made-up person, so its surveyor is never offered. */
export function surveyorChoices(rows: readonly { surveyor: string; surveyorName: string; sample?: boolean }[], me: Viewer | null): Person[] {
  const mine = viewerEmail(me);
  const out = new Map<string, Person>(mine ? [[mine, { email: mine, name: me?.name || mine }]] : []);
  const rest = rows.filter((r) => r.surveyor && !r.sample).map((r) => ({ email: r.surveyor, name: r.surveyorName || r.surveyor }));
  for (const p of rest.sort((a, b) => a.name.localeCompare(b.name))) if (!out.has(p.email)) out.set(p.email, p);
  return [...out.values()];
}

// ── the editor

/** `locked`: the item has an answer or a photo, so its words stay and it stays on the list. */
export interface ItemBox {
  key: string;
  id?: string;
  label: string;
  locked?: boolean;
}

export interface EditForm {
  id?: string;
  code: string;
  site: string;
  address: string;
  customer: string;
  contact: string;
  phone: string;
  brief: string;
  notes: string;
  files: FileItem[];
  checks: ItemBox[];
  day: string;
  surveyor: Person;
}

export const itemBoxes = (labels: readonly string[]): ItemBox[] => labels.map((label) => ({ key: newKey(), label }));

export function newSurvey(today: string, more: Partial<EditForm> = {}): EditForm {
  return { code: newCode(), site: "", address: "", customer: "", contact: "", phone: "", brief: "", notes: "", files: [], checks: [], day: today, surveyor: NOBODY, ...more };
}

export const copyOf = (v: SurveyForm, today: string): EditForm => newSurvey(today, { brief: v.brief, checks: itemBoxes(v.checks.map((c) => c.label)) });

export function editFormOf(v: SurveyForm): EditForm {
  return {
    id: v.id, code: v.code, site: v.site, address: v.address, customer: v.customer, contact: v.contact, phone: v.phone, brief: v.brief, notes: v.notes, files: v.files,
    checks: v.checks.map((c) => ({ key: c.id, id: c.id, label: c.label, locked: !!c.answer || v.photos.some((p) => p.item === c.id) })), day: v.day, surveyor: { email: v.surveyor, name: v.surveyorName },
  };
}

/** A long name, for the size of a save when nobody sends it yet. */
const ANYONE: Author = { name: "x".repeat(40), email: "x".repeat(40), now: 0 };
const TOO_LONG = (max: number) => `Keep it under ${max.toLocaleString("en-IN")} characters.`;
/** Two items with the same key are the same question: the case and the spaces of a label do not count. */
export const labelKey = (label = "") => label.trim().replace(/\s+/g, " ").toLowerCase();

/** A text that is no whole email. The surveyor box holds it as a name with no email. */
const surveyorProblem = (p: Person): string => (!p.email && p.name ? "Enter a whole email, such as name@company.in, or choose Nobody yet." : "");

export function editProblems(form: EditForm, saved: SurveyForm | null = null): Record<string, string> {
  const out: Record<string, string> = {};
  if (!form.site.trim()) out.site = "Name the site.";
  if (!form.brief.trim()) out.brief = "Say what the surveyor must find out.";
  if (!form.id && !isDay(form.day)) out.day = "Enter a day.";
  if (!form.id && surveyorProblem(form.surveyor)) out.surveyor = surveyorProblem(form.surveyor);
  for (const key of ["site", "customer", "contact", "phone"] as const) if (form[key].trim().length > MAX_SHORT) out[key] = TOO_LONG(MAX_SHORT);
  for (const key of ["address", "brief", "notes"] as const) if (form[key].trim().length > MAX_LONG) out[key] = TOO_LONG(MAX_LONG);
  const seen = new Set<string>();
  for (const c of form.checks) {
    if (!c.label.trim()) out[c.key] = "Enter the item, or remove it.";
    else if (c.label.trim().length > MAX_SHORT) out[c.key] = TOO_LONG(MAX_SHORT);
    else if (seen.has(labelKey(c.label))) out[c.key] = "The list has this item already.";
    seen.add(labelKey(c.label));
  }
  if (!form.checks.length) out.checks = "Add one item or more, or start from a ready checklist.";
  // An answer whose item left comes back as an item of its own, so a saved list can be longer. It never blocks another edit.
  const most = Math.max(MAX_ITEMS, saved?.checks.length ?? 0);
  const extra = form.checks.length - most;
  if (extra > 0) out.checks = most > MAX_ITEMS ? `This checklist takes no more items. Remove ${extra} that you added.` : `A checklist holds at most ${MAX_ITEMS} items. Remove ${extra} of them.`;
  if (form.files.length > MAX_FILES) out.files = `A survey holds at most ${MAX_FILES} drawings and papers. Remove one first.`;
  if (saved && !Object.keys(out).length && !changedDetails(form, saved).length) out.same = "Nothing is different yet.";
  const plan = Object.keys(out).length ? null : savePlan(form, ANYONE, saved);
  if (((plan?.args.data as RawRow)?.checks as unknown[] | undefined ?? []).length > MAX_CHANGES) out.checks = `One save changes at most ${MAX_CHANGES} items. Change fewer of them, save, then go on.`;
  const over = plan ? bytesOf(plan.args) + 400 - MAX_CARD : 0;
  if (over > 0) {
    // The words of the largest text say what to shorten. A letter of Hindi takes three bytes, and a letter of English one.
    const data = plan!.args.data as RawRow;
    const [key] = (["brief", "address", "notes", "checks"] as const).map((k) => [k, bytesOf(data[k] ?? null)] as const).sort((a, b) => b[1] - a[1])[0];
    out[key] = key === "checks" ? "One save cannot take all of this. Use shorter items, or add some of them after the first save."
      : `One save cannot take all of this. Make this text shorter, by about ${Math.min(form[key].length, Math.ceil(over / (bytesOf(form[key]) / form[key].length) / 100) * 100)} characters.`;
  }
  return out;
}

export interface Plan {
  action: string;
  args: Record<string, unknown>;
}

/** The boxes of an open editor over a survey that moved. An item that somebody answered since keeps its words and is on the list again. An item that somebody added on the site joins the list. */
export function relocked(form: EditForm, v: SurveyForm, before: SurveyForm): EditForm {
  const now = editFormOf(v).checks;
  const rest = now.filter((x) => !form.checks.some((c) => c.id === x.id) && (x.locked || !before.checks.some((c) => c.id === x.id)));
  // The same words in the open editor are the same item.
  const twice = (c: ItemBox) => !c.id && rest.some((x) => labelKey(x.label) === labelKey(c.label));
  return { ...form, checks: [...form.checks.filter((c) => !twice(c)).map((c) => now.find((x) => x.id === c.id && x.locked) ?? c), ...rest] };
}

const orNull = (s: string): string | null => (s.trim() ? s.trim() : null);

/** The store holds one line for each slot, so two changes of one survey never both land. */
export function slotOf(id: string, position: number): string {
  return `${id}:${position}`;
}

const nameOfAuthor = (by: Author): string => by.name.trim() || viewerEmail(by);

/** One line of the history. A new survey has no id yet, so its first line has no slot. */
function lineOf(kind: LineKind, status: Status, position: number, by: Author, slot: string | null, more: Record<string, string>) {
  const text = Object.fromEntries(Object.entries(more).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
  return { data: { kind, status, author: nameOfAuthor(by), author_email: viewerEmail(by), saved_at: isoTime(by.now), position, ...text, ...(slot ? { slot } : {}) } };
}

const DETAILS = [["site", "Site"], ["address", "Address"], ["customer", "Customer"], ["contact", "Contact"], ["phone", "Phone"], ["brief", "What to find out"], ["notes", "Notes"]] as const;

function changedDetails(form: EditForm, v: SurveyForm): string[] {
  return [
    ...DETAILS.filter(([k]) => form[k].trim() !== v[k].trim()).map(([, label]) => label),
    ...(same(filesValue(form.files), filesValue(v.files)) ? [] : ["Drawings and papers"]), ...(checkWrites(form, v).length ? ["Checklist"] : []),
  ];
}

/** A new item takes the row of one that left the list, so a whole new checklist fits one save. A row with an answer or a photo never leaves, also when the form is old. */
function checkWrites(form: EditForm, v: SurveyForm): { id?: string; data: Record<string, unknown> }[] {
  const locked = (id: string) => v.checks.some((c) => c.id === id && !!c.answer) || v.photos.some((p) => p.item === id);
  const held = new Set(form.checks.flatMap((c) => (c.id ? [c.id] : [])));
  const free = v.checks.filter((c) => !held.has(c.id) && !locked(c.id)).map((c) => c.id);
  const out: { id?: string; data: Record<string, unknown> }[] = [];
  form.checks.forEach((c, i) => {
    const id = c.id ?? free.shift();
    const old = v.checks.find((x) => x.id === id);
    const data = { label: old && c.id && locked(old.id) ? old.label : c.label.trim(), position: i + 1 };
    if (!id) out.push({ data });
    else if (!old || old.label !== data.label || old.position !== data.position) out.push({ id, data });
  });
  return [...out, ...free.map((id) => ({ id, data: { label: v.checks.find((c) => c.id === id)!.label, removed: "yes" } }))];
}

/** The one write of the editor. An update writes what differs, and never the plan, a step or an answer. Null with no email or no day. */
export function savePlan(form: EditForm, by: Author, saved: SurveyForm | null = null): Plan | null {
  if (!viewerEmail(by)) return null;
  if (form.id && saved) {
    const position = lineCount(saved) + 1;
    const checks = checkWrites(form, saved);
    const details = Object.fromEntries(DETAILS.filter(([k]) => form[k].trim() !== saved[k].trim()).map(([k]) => [k, orNull(form[k])]));
    return { action: "object:survey.update", args: { id: form.id, data: {
      ...details, files: filesValue(form.files), line_count: position, last_line_at: isoTime(by.now), ...(checks.length ? { checks } : {}),
      lines: [lineOf("details changed", saved.status, position, by, slotOf(form.id, position), { note: `Changed: ${changedDetails(form, saved).join(", ")}.` })],
    } } };
  }
  if (form.id || !isDay(form.day)) return null;
  const surveyor = emailOf(form.surveyor.email);
  const made: Record<string, unknown> = {
    code: form.code, ...Object.fromEntries(DETAILS.map(([k]) => [k, orNull(form[k])])), day: form.day, surveyor, surveyor_name: surveyor ? orNull(form.surveyor.name) ?? surveyor : null,
    files: form.files.some((f) => f.id) ? filesValue(form.files) : null, status: "planned", line_count: 1, last_line_at: isoTime(by.now), added_by: nameOfAuthor(by), added_by_email: viewerEmail(by),
    checks: form.checks.map((c, i) => ({ data: { label: c.label.trim(), position: i + 1 } })),
    lines: [lineOf("planned", "planned", 1, by, null, { day: form.day, surveyor_name: surveyor ? form.surveyor.name || surveyor : "" })],
  };
  // A create leaves out each empty value, so the store keeps no null.
  return { action: "object:survey.create", args: { data: Object.fromEntries(Object.entries(made).filter(([, v]) => v !== null)) } };
}

// ── the work of a surveyor, before its save

interface Given {
  answer: Answer;
  note: string;
  /** The time of the press, as the store keeps it. */
  at: string;
}
/**
 * An answer to a stored item. `of` is the item in words, as the member read it. A row of the checklist can carry another
 * question later, because the editor renames rows and uses them again. So an answer belongs to the words, and not to the row.
 */
export interface AnswerBox extends Given {
  of: string;
}
/** `from`: the row that the item had before it left the list. */
export interface NewItem extends Given {
  key: string;
  label: string;
  from?: string;
}
export interface NewReading {
  key: string;
  label: string;
  value: number;
  unit: string;
  at: string;
}
/**
 * The words and the item of a photo. `of` is the item in words, as for an answer. When that item left the list, `was` keeps its
 * words and `from` its row, and the photo waits with no item, or a stored one at its stored item.
 */
export interface ShotBox {
  label: string;
  item: string;
  of: string;
  from?: string;
  was?: string;
}
export interface NewPhoto extends FileItem, ShotBox {
  at: string;
}
export interface ReadingBox {
  label: string;
  value: string;
  unit: string;
}

export interface Work {
  answers: Record<string, AnswerBox>;
  items: NewItem[];
  readings: NewReading[];
  fixes: Record<string, ReadingBox>;
  drops: string[];
  photos: NewPhoto[];
  photoFixes: Record<string, ShotBox>;
  photoDrops: string[];
}

export const noWork = (): Work => ({ answers: {}, items: [], readings: [], fixes: {}, drops: [], photos: [], photoFixes: {}, photoDrops: [] });

/** Each box that a member fills on the page of a survey. A save or a refusal clears only what it stored. */
export interface Boxes {
  work: Work;
  /** The measurement and the item that the member types and did not add yet. The unit stays for the next one. */
  typing: { label: string; value: string; unit: string; item: string };
  plan: { day: string | null; surveyor: Person | null; note: string };
  cancel: { note: string };
  back: { note: string };
  solve: Record<string, string>;
}

export function noBoxes(unit = "m"): Boxes {
  return { work: noWork(), typing: { label: "", value: "", unit, item: "" }, plan: { day: null, surveyor: null, note: "" }, cancel: { note: "" }, back: { note: "" }, solve: {} };
}

/**
 * The work over a survey as it is now: without what the survey holds already, and without a row that left it. Each part of the
 * page reads the work through this function, so the boxes can be out of date and no save is.
 *
 * An answer whose item left or has other words becomes an item of its own, so it never stands under another question. When the
 * old words come back, the answer and the photos go back to them. `waiting`: keep the move of a stored photo to an item that
 * left. Only the boxes of the page hold it.
 */
export function realWork(w: Work, v: SurveyForm, waiting = false): Work {
  const some = <T,>(all: Record<string, T>, keep: (id: string, box: T) => boolean) => Object.fromEntries(Object.entries(all).filter(([id, box]) => keep(id, box)));
  const byWords = (label: string) => v.checks.find((c) => labelKey(c.label) === labelKey(label));
  const stands = (id: string, of: string) => v.checks.some((c) => c.id === id && labelKey(c.label) === labelKey(of));
  const given = (i: Given) => !!i.answer || !!i.note.trim();
  const answers = some(w.answers, (id, a) => stands(id, a.of));
  const left = Object.entries(w.answers).filter(([id, a]) => !stands(id, a.of) && given(a)).map(([id, { of, ...a }]): NewItem => ({ ...a, key: `${id}-${a.at}`, label: of, from: id }));
  const items: NewItem[] = [];
  // Another member added the same item, or a lost save stored it. The answer then goes to the stored one, and no answer changes nothing.
  for (const i of [...left, ...w.items]) {
    const there = byWords(i.label);
    if (!there) items.push(i);
    else if (given(i)) answers[there.id] = { answer: i.answer, note: i.note, at: i.at, of: there.label };
  }
  // `old` is the stored item of a photo. A new photo has none.
  const shot = <T extends ShotBox>(p: T, old = ""): T => {
    if (!p.was && (!p.item || p.item === old || stands(p.item, p.of))) return p;
    const was = p.was || p.of;
    const there = byWords(was);
    return there ? { ...p, item: there.id, of: there.label, from: undefined, was: undefined } : { ...p, item: old, of: v.checks.find((c) => c.id === old)?.label ?? "", from: p.from ?? p.item, was };
  };
  const drops = w.drops.filter((id) => v.readings.some((r) => r.id === id));
  const photoDrops = w.photoDrops.filter((id) => v.photos.some((p) => p.id === id));
  const fixes = Object.fromEntries(Object.entries(w.photoFixes).map(([id, f]) => [id, shot(f, v.photos.find((p) => p.id === id)?.item)]));
  return {
    answers: some(answers, (id, a) => v.checks.some((c) => c.id === id && (c.answer !== a.answer || c.note.trim() !== a.note.trim()))), items, readings: w.readings,
    fixes: some(w.fixes, (id, f) => !drops.includes(id) && v.readings.some((r) => r.id === id && (r.label !== f.label.trim() || r.unit !== f.unit.trim() || typedValue(f.value) !== r.value))),
    drops, photos: w.photos.filter((p) => !p.id || !v.photos.some((x) => x.file === p.id)).map((p) => shot(p)),
    photoFixes: some(fixes, (id, f) => !photoDrops.includes(id) && v.photos.some((p) => p.id === id && ((waiting && !!f.was) || p.label !== f.label.trim() || p.item !== f.item))), photoDrops,
  };
}

/** Put the answer of an item that left on the row that stands in its place now. The photos of the same words go with it. */
export function putOn(w: Work, key: string, c: Check): Work {
  const i = w.items.find((x) => x.key === key);
  const shot = <T extends ShotBox>(p: T): T => (i && p.was && p.from === c.id && labelKey(p.was) === labelKey(i.label) ? { ...p, item: c.id, of: c.label, from: undefined, was: undefined } : p);
  return !i ? w : { ...w, items: w.items.filter((x) => x !== i), answers: { ...w.answers, [c.id]: { answer: i.answer, note: i.note, at: i.at, of: c.label } },
    photos: w.photos.map(shot), photoFixes: Object.fromEntries(Object.entries(w.photoFixes).map(([id, p]) => [id, shot(p)])) };
}

export function workCount(w: Work): number {
  return Object.keys(w.answers).length + w.items.length + w.readings.length + Object.keys(w.fixes).length + w.drops.length + w.photos.length + Object.keys(w.photoFixes).length + w.photoDrops.length;
}

export function workText(w: Work): string {
  const parts = [
    [Object.keys(w.answers).length + w.items.filter((i) => i.answer).length, "answer", "answers"], [w.items.filter((i) => !i.answer).length, "new item", "new items"], [w.readings.length + Object.keys(w.fixes).length + w.drops.length, "measurement", "measurements"],
    [w.photos.length + Object.keys(w.photoFixes).length + w.photoDrops.length, "photo", "photos"],
  ].filter(([n]) => n).map(([n, one, many]) => plural(n as number, one as string, many as string));
  return parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

/** One second or more after each other entry, so each one has a time of its own. */
export function nextAt(w: Work, now: number): string {
  const last = [...w.readings, ...w.photos].reduce((max, x) => Math.max(max, Date.parse(x.at) || 0), 0);
  return isoTime(Math.max(now, last + 1000));
}

export interface ShownCheck {
  id: string;
  label: string;
  answer: Answer;
  note: string;
  stored: Check | null;
  fresh: boolean;
}

/** The checklist as the page shows it: each stored item with the unsaved answer over it, then the new items. */
export function shownChecks(v: SurveyForm, w: Work): ShownCheck[] {
  return [
    ...v.checks.map((c) => ({ id: c.id, label: c.label, answer: w.answers[c.id]?.answer ?? c.answer, note: w.answers[c.id]?.note ?? c.note, stored: c, fresh: !!w.answers[c.id] })),
    ...w.items.map((i) => ({ id: i.key, label: i.label, answer: i.answer, note: i.note, stored: null, fresh: true })),
  ];
}

export const stillOpen = (v: SurveyForm, w: Work): { id: string; label: string; why: string }[] =>
  shownChecks(v, w).filter((c) => lacks(c)).map((c) => ({ id: c.id, label: c.label, why: lacks(c) }));

/** Set the answer of an item of the page. A press on the same answer takes it away. */
export function answered(w: Work, c: ShownCheck, change: { answer?: Answer; note?: string }, now: number): Work {
  const answer = change.answer === undefined ? c.answer : change.answer === c.answer ? "" : change.answer;
  const box: Given = { answer, note: answer ? change.note ?? c.note : "", at: isoTime(now) };
  return c.stored ? { ...w, answers: { ...w.answers, [c.id]: { ...box, of: c.label } } } : { ...w, items: w.items.map((i) => (i.key === c.id ? { ...i, ...box } : i)) };
}

/**
 * The rows of a save of the work, and what the line of the history says of the stored work. It names each answer with its item,
 * so the history says which question somebody answered, also when a row gets other words later. The store takes a long `before`,
 * and a card does not, so its end goes first.
 */
function workData(v: SurveyForm, w: Work, by: Author): { lists: Record<string, unknown>; before: string } {
  const who = { name: nameOfAuthor(by), email: viewerEmail(by) };
  const label = (id: string) => v.checks.find((c) => c.id === id);
  const read = (id: string) => v.readings.find((r) => r.id === id)!;
  const before: string[] = [];
  const answer = (a: Given) => ({ answer: a.answer || null, note: orNull(a.note), answered_by: who.name, answered_by_email: who.email, answered_at: a.at });
  const checks = [
    ...Object.entries(w.answers).map(([id, a]) => {
      const c = label(id)!;
      if (c.answer) before.push(`${c.label}: ${answerLabel(a.answer)}, it was ${answerText(c)}${a.answer !== "problem" && c.solvedNote ? `, solved: ${c.solvedNote}` : ""}`);
      // An answer that is a problem no more has no solution either.
      const solved = c.solvedNote && a.answer !== "problem" ? { solved_note: null, solved_by: null, solved_by_email: null, solved_at: null } : {};
      return { id, data: { label: c.label, ...answer(a), ...solved } };
    }),
    ...w.items.map((i, n) => ({ data: { label: i.label.trim(), position: v.last.checks + n + 1, ...(i.answer ? answer(i) : {}) } })),
  ];
  const readings = [
    ...w.readings.map((r, n) => ({ data: { label: r.label.trim(), value: r.value, ...(r.unit.trim() ? { unit: r.unit.trim() } : {}), author: who.name, author_email: who.email, measured_at: r.at, position: v.last.readings + n + 1 } })),
    ...Object.entries(w.fixes).map(([id, f]) => {
      const old = read(id);
      const next = { value: typedValue(f.value) ?? old.value, unit: f.unit.trim() };
      before.push(`${old.label}: ${sizeText(old)}, now ${f.label.trim() === old.label ? "" : `${f.label.trim()} `}${sizeText(next)}`);
      return { id, data: { label: f.label.trim(), value: next.value, unit: next.unit || null, was: sizeText(old) === sizeText(next) ? orNull(old.was) : sizeText(old), corrected_by: who.name, corrected_by_email: who.email, corrected_at: isoTime(by.now) } };
    }),
    ...w.drops.map((id) => {
      const old = read(id);
      before.push(`${old.label}: ${sizeText(old)}, taken out`);
      return { id, data: { label: old.label, removed: "yes" } };
    }),
  ];
  const shot = (id: string) => v.photos.find((p) => p.id === id)!;
  const photos = [
    ...w.photos.filter((p) => p.id).map((p, n) => ({ data: { photo: { id: p.id }, ...(p.label.trim() ? { label: p.label.trim() } : {}), ...(p.item ? { item: { id: p.item } } : {}), author: who.name, author_email: who.email, added_at: p.at, position: v.last.photos + n + 1 } })),
    ...Object.entries(w.photoFixes).map(([id, f]) => ({ id, data: { label: orNull(f.label), ...(f.item === shot(id).item ? {} : { item: f.item ? { id: f.item } : null }) } })),
    ...w.photoDrops.map((id) => {
      before.push(`Photo${shot(id).label ? ` ${shot(id).label}` : ""}: taken out`);
      return { id, data: { label: orNull(shot(id).label), photo: null } };
    }),
  ];
  const lists = Object.fromEntries(Object.entries({ checks, readings, photos }).filter(([, l]) => l.length));
  const first = [...Object.entries(w.answers).filter(([id]) => !label(id)!.answer).map(([id, a]) => ({ ...a, label: label(id)!.label })), ...w.items];
  for (const a of ANSWERS) {
    const those = first.filter((i) => i.answer === a.id).map((i) => i.label.trim());
    if (those.length) before.push(`${a.label}: ${those.join(", ")}`);
  }
  return { lists, before: before.join("\n") };
}

const bytesOf = (value: unknown): number => new TextEncoder().encode(JSON.stringify(value)).length;
export const answerText = (a: { answer: Answer; note: string }): string => [answerLabel(a.answer), a.note.trim()].filter(Boolean).join(", ");

export function workSize(v: SurveyForm, boxes: Boxes, by: Author): { rows: number; photos: number; bytes: number } {
  const w = realWork(boxes.work, v);
  return { rows: workCount(w), photos: w.photos.length, bytes: bytesOf(workData(v, w, by)) + 1_200 };
}

/** The first characters of a text. It never ends in half of an emoji. */
const cut = (text: string, max: number): string => text.slice(0, max).replace(/[\uD800-\uDBFF]$/, "");

/** The words of the history, cut to the room that the rows of the save leave. */
function fitText(text: string, rows: unknown): string {
  const more = "\nThe rest has no room here.";
  let out = cut(text, 15_000);
  while (out && bytesOf(rows) + bytesOf(out + more) + 1_200 > MAX_BYTES) out = cut(out, Math.floor(out.length * 0.9));
  return out === text ? text : out + more;
}

/** The unsaved work as a text that a member reads and copies, when the survey takes no work any more. */
export function workLines(v: SurveyForm, boxes: Boxes): string[] {
  const w = realWork(boxes.work, v);
  const { label, value, unit, item } = boxes.typing;
  const size = (r: Reading) => `${r.label}: ${sizeText(r)}`;
  const at = (p: ShotBox) => [p.label.trim(), v.checks.find((c) => c.id === p.item)?.label].filter(Boolean).join(", ");
  return [
    ...shownChecks(v, w).filter((c) => c.fresh).map((c) => `${c.label}: ${answerText(c)}`), ...w.readings.map((r) => `${r.label}: ${sizeText(r)}`),
    ...v.readings.flatMap((r) => (w.fixes[r.id] ? [`${size(r)}, corrected to ${w.fixes[r.id].label.trim()} ${w.fixes[r.id].value} ${w.fixes[r.id].unit}`.trim()] : w.drops.includes(r.id) ? [`${size(r)}, to take out`] : [])),
    ...w.photos.map((p) => `New photo: ${at(p) || p.name || "no words"}`),
    ...v.photos.flatMap((p) => (w.photoFixes[p.id] ? [`Photo ${p.label || "with no words"}, changed to: ${at(w.photoFixes[p.id]) || "no words"}`] : w.photoDrops.includes(p.id) ? [`Photo ${p.label || "with no words"}, to take out`] : [])),
    label.trim() || value.trim() ? `Typed, not added: ${words(label.trim(), value.trim(), unit)}` : "", item.trim() ? `Typed, not added: ${item.trim()}` : "",
  ].filter(Boolean);
}

/** True when one save can still hold the work after a change of it. A change that makes the work smaller always goes. `spare`: bytes that must stay free. */
export function hasRoom(v: SurveyForm, old: Boxes, next: Boxes, by: Author, uploads = 0, spare = 0): boolean {
  const a = workSize(v, old, by);
  const b = workSize(v, next, by);
  // A photo that uploads now has its place already, so it is never without one when it comes.
  return (b.rows <= MAX_CHANGES - uploads || b.rows <= a.rows) && (b.photos <= MAX_NEW_PHOTOS || b.photos <= a.photos) && (b.bytes + spare <= MAX_BYTES || (spare ? b.bytes < a.bytes : b.bytes <= a.bytes));
}

/** Why no new photo goes in, or "". */
export const photoLimit = (v: Pick<SurveyForm, "last">, work: Work): string => (v.last.photos + work.photos.length >= MAX_PHOTOS ? `A survey holds at most ${MAX_PHOTOS} photos, with the ones that were taken out.`
  : work.photos.length >= MAX_NEW_PHOTOS ? `One save takes ${MAX_NEW_PHOTOS} new photos. Save now, then add more.` : "");

export const FULL = "This page holds as much as one save can take. Save now, then go on.";

// ── a change of a survey

export type Action = "start" | "save" | "finish" | "take back" | "accept" | "back" | "plan" | "cancel" | "solve" | "open";
export type BoxId = "work" | "plan" | "cancel" | "back" | "solve";

export const boxOf = (action: Action): BoxId | null => (action === "save" || action === "finish" ? "work" : action === "plan" || action === "cancel" || action === "back" || action === "solve" ? action : null);
const BOX_NAMES: Record<BoxId, string> = { work: "the survey", plan: "the plan", cancel: "Cancel", back: "Send it back", solve: "Mark as solved" };

/** One change that a member sends: the boxes of its action at the click. `lost.ts` keeps it until the store shows how it ended. */
export interface Draft {
  action: Action;
  day: string;
  surveyor: Person;
  note: string;
  work: Work;
  item: string;
  /** True when the member typed a measurement or an item and did not press Add. */
  loose: boolean;
}

export function allows(v: Standing, action: Action): boolean {
  if (action === "start") return v.status === "planned";
  if (action === "save" || action === "finish") return isOpen(v);
  if (action === "take back" || action === "accept") return v.status === "in review";
  if (action === "back") return v.status === "in review" || v.status === "accepted";
  if (action === "plan") return isOpen(v) || v.status === "cancelled";
  if (action === "cancel") return isOpen(v);
  return v.status === "in review" || v.status === "accepted";
}

/** True when the editor may change it. A survey in review, or a closed one, keeps what the review reads. */
export const editable = (v: Pick<Standing, "status">): boolean => isLive(v) && v.status !== "in review";
export const takes = (v: Standing, box: BoxId): boolean => allows(v, box === "work" ? "save" : box);

const planDay = (v: Standing): string => (isLive(v) ? v.day : "");
const typesLoose = (b: Boxes): boolean => !!(b.typing.label.trim() || b.typing.value.trim() || b.typing.item.trim());

/** The change that the boxes of an action hold. `item` names the item of a problem. */
export function draftOf(boxes: Boxes, action: Action, v: SurveyForm, item = ""): Draft {
  return {
    action, day: boxes.plan.day ?? planDay(v), surveyor: boxes.plan.surveyor ?? { email: v.surveyor, name: v.surveyorName },
    note: action === "plan" || action === "cancel" || action === "back" ? boxes[action].note : action === "solve" ? boxes.solve[item] ?? "" : "",
    work: boxOf(action) === "work" ? realWork(boxes.work, v) : noWork(), item, loose: boxOf(action) === "work" && typesLoose(boxes),
  };
}

export function clearBox(boxes: Boxes, draft: Pick<Draft, "action" | "item"> | null): Boxes {
  const box = draft && boxOf(draft.action);
  if (!box) return boxes;
  if (box === "solve") return { ...boxes, solve: without(boxes.solve, draft.item) };
  return box === "work" ? { ...boxes, work: noWork(), typing: { ...boxes.typing, label: "", value: "", item: "" } } : { ...boxes, [box]: noBoxes()[box] };
}

/** The boxes that hold something. The page asks before it leaves them. */
export function typedIn(boxes: Boxes, v: SurveyForm): BoxId[] {
  const { plan } = boxes;
  return ([
    ["work", workCount(realWork(boxes.work, v)) > 0 || typesLoose(boxes)],
    ["plan", !!plan.note.trim() || (plan.day !== null && plan.day !== planDay(v)) || (!!plan.surveyor && plan.surveyor.email !== v.surveyor)],
    ["cancel", !!boxes.cancel.note.trim()], ["back", !!boxes.back.note.trim()],
    ["solve", v.checks.some((c) => isProblem(c) && !!boxes.solve[c.id]?.trim())],
  ] as const).filter(([, on]) => on).map(([id]) => id);
}

/** A box that the survey can no longer take loses its text, and `goneText` says it. The work always stays, because it can hold an hour of answers. */
export function fitBoxes(boxes: Boxes, v: SurveyForm): Boxes {
  let out: Boxes = { ...boxes, work: realWork(boxes.work, v, true), solve: Object.fromEntries(Object.entries(boxes.solve).filter(([id]) => v.checks.some((c) => c.id === id && isProblem(c)))) };
  for (const box of ["plan", "cancel", "back"] as const) if (!takes(v, box)) out = { ...out, [box]: noBoxes()[box] };
  return takes(v, "solve") ? out : { ...out, solve: {} };
}

/** What a change of somebody else did to the boxes, in words: each value that a member entered is still on the page, or it is named here. `own`: more items of their own. */
export function goneText(boxes: Boxes, before: SurveyForm, now: SurveyForm, own: readonly NewItem[] = []): string {
  const typed = typedIn(boxes, before).filter((b) => !takes(now, b));
  const gone = typed.filter((b) => b !== "work").map((b) => BOX_NAMES[b]);
  const [work, next] = [realWork(boxes.work, before), realWork(boxes.work, now)];
  const left = [...own, ...next.items.filter((i) => i.from && !work.items.some((x) => x.key === i.key))].map((i) => `${i.label} (${answerLabel(i.answer)})`);
  // The photos that wait for an item that left, by their key and with their words.
  const waits = (v: SurveyForm) => {
    const w = realWork(boxes.work, v, true);
    return [...w.photos.map((p) => [p.key, p] as const), ...Object.entries(w.photoFixes)].flatMap(([key, p]) => (p.was ? [{ key, text: labelKey(p.label) === labelKey(p.was) ? p.was : `${p.label.trim() || "a photo"} (${p.was})` }] : []));
  };
  const old = waits(before).map((p) => p.key);
  const shots = waits(now).filter((p) => !old.includes(p.key)).map((p) => p.text);
  const lost = [
    ...Object.entries(work.fixes).filter(([id]) => !now.readings.some((r) => r.id === id)).map(([, f]) => `${f.label.trim()}, ${f.value} ${f.unit}`.trim()),
    ...Object.entries(work.photoFixes).filter(([id]) => !now.photos.some((p) => p.id === id)).map(([id, f]) => `the photo ${f.label.trim() || before.photos.find((p) => p.id === id)!.label}`.trim()),
  ];
  return words(gone.length ? `What you entered under ${gone.join(" and ")} is not kept, because the survey does not take it any more.` : "",
    !left.length ? "" : left.length === 1 ? `The checklist does not have this item any more, or it has other words now: ${left[0]}. Your answer stays on this page as an item of its own, with its note.`
      : `The checklist does not have these items any more, or they have other words now: ${names(left, 10)}. Your answers stay on this page as items of their own, with their notes.`,
    shots.length ? `${plural(shots.length, "photo", "photos")} lost the item that you chose, because that item left the checklist or has other words: ${names(shots, 10)}.` : "",
    !lost.length ? "" : `${lost.length === 1 ? "Somebody took this out, so your change of it is not kept" : "Somebody took these out, so your changes of them are not kept"}: ${names(lost, 10)}.`,
    typed.includes("work") ? "Your answers, measurements and photos are not saved. They stay on this page under Not saved, and you can save them when the survey is open again." : "");
}

/** What stops a change: the words for each box. Empty means that it can go. */
export function draftProblems(v: SurveyForm, d: Draft, by: Author = ANYONE): Record<string, string> {
  const out: Record<string, string> = {};
  const { work } = d;
  if (boxOf(d.action) === "work") {
    for (const [id, f] of Object.entries(work.fixes)) {
      if (!f.label.trim()) out[`fix-${id}`] = "Say what was measured.";
      else if (typedValue(f.value) === null) out[`fix-${id}`] = "Enter a number, such as 12.5. Use a point for the decimals.";
      else if (f.label.trim().length > MAX_SHORT || f.unit.trim().length > MAX_SHORT) out[`fix-${id}`] = TOO_LONG(MAX_SHORT);
    }
    if (d.loose) out.typing = "You typed something and did not add it. Press Add, or empty the boxes.";
    for (const a of [...Object.entries(work.answers).map(([id, x]) => ({ id, note: x.note })), ...work.items.map((i) => ({ id: i.key, note: i.note }))]) if (a.note.trim().length > MAX_NOTE) out[`note-${a.id}`] = TOO_LONG(MAX_NOTE);
    if ([...work.photos, ...Object.values(work.photoFixes)].some((p) => p.label.trim().length > MAX_SHORT)) out.photos = TOO_LONG(MAX_SHORT);
    if (work.photos.some((p) => !p.id)) out.photos = "This preview does not save a photo. Remove it first.";
    if (d.action === "save" && !workCount(work) && !d.loose) out.same = "Nothing is new yet.";
    // The page refuses work that is too much. Somebody else's change can still make it larger.
    if (workCount(work) > MAX_CHANGES || bytesOf(workData(v, work, by).lists) + 1_600 > MAX_CARD) out.size = "One save cannot take all of this. Undo some of it, save, then add it again.";
    const open = d.action === "finish" ? stillOpen(v, work) : [];
    if (open.length) out.open = `${plural(open.length, "item is", "items are")} still open.`;
  }
  if (d.action === "plan") {
    if (surveyorProblem(d.surveyor)) out.surveyor = surveyorProblem(d.surveyor);
    if (!isDay(d.day)) out.day = isLive(v) ? "Enter a day." : "Enter the new day.";
    else if (isLive(v) && d.day === v.day && !out.surveyor && d.surveyor.email === v.surveyor) out.same = "Nothing is different yet. Change the day or the surveyor.";
    // The store refuses a started survey with no surveyor, so the box says it first.
    if (v.status === "in progress" && !d.surveyor.email && !out.surveyor) out.surveyor = "A survey that started needs a surveyor.";
  }
  if (d.action === "back" && d.note.trim().length < 3) out.note = "Say what the surveyor must do, such as: measure the north side again.";
  if (d.action === "cancel" && d.note.trim().length < 3) out.note = "Say why, such as: the customer chose another site.";
  if (d.action === "solve" && d.note.trim().length < 3) out[`solve-${d.item}`] = "Say how it was solved.";
  if (d.note.trim().length > MAX_NOTE) out[d.action === "solve" ? `solve-${d.item}` : "note"] = TOO_LONG(MAX_NOTE);
  return out;
}

const AFTER: Partial<Record<Action, Status>> = { start: "in progress", finish: "in review", "take back": "in progress", accept: "accepted", back: "sent back", cancel: "cancelled" };
/** The status after an action. The first save of a planned survey starts it. A new plan of a cancelled one makes it planned. */
function statusAfter(v: Standing, action: Action): Status {
  if (action === "save") return v.status === "planned" ? "in progress" : v.status;
  return action === "plan" ? (v.status === "cancelled" ? "planned" : v.status) : AFTER[action] ?? v.status;
}

const NO_REVIEW = { reviewed_at: null, reviewed_by: null, reviewed_by_email: null };

function changeOf(v: SurveyForm, d: Draft, by: Author): { data: Record<string, unknown>; kind: LineKind; more: Record<string, string> } {
  const at = isoTime(by.now);
  if (d.action === "start" || d.action === "save" || d.action === "finish") {
    const { lists, before } = workData(v, d.work, by);
    // The first press on the site is the start, also when its save comes an hour later. A press from before a new plan is not.
    const again = v.lines.find((l) => l.kind === "planned again")?.savedAt ?? "";
    const first = [...Object.values(d.work.answers), ...d.work.items, ...d.work.readings, ...d.work.photos].map((x) => x.at).filter((x) => x > again && x < at).sort()[0] ?? at;
    // A survey with no surveyor becomes the survey of the member who starts it.
    const own = v.surveyor ? {} : { surveyor: viewerEmail(by), surveyor_name: nameOfAuthor(by) };
    return {
      data: { ...lists, ...own, ...(v.startedAt ? {} : { started_at: first }), ...(d.action === "finish" ? { finished_at: at } : {}) },
      kind: d.action === "finish" ? "finished" : v.status === "planned" ? "started" : "work saved",
      more: { note: workCount(d.work) ? `${workText(d.work)}.` : "", before: fitText(before, lists), surveyor_name: v.surveyor ? "" : nameOfAuthor(by) },
    };
  }
  if (d.action === "take back") return { data: { finished_at: null }, kind: "taken back", more: {} };
  if (d.action === "accept") {
    return { data: { reviewed_at: at, reviewed_by: nameOfAuthor(by), reviewed_by_email: viewerEmail(by), ...(v.reason ? { reason: null } : {}) }, kind: "accepted", more: { note: viewerEmail(by) === v.surveyor ? "The surveyor accepted this survey." : "" } };
  }
  if (d.action === "back") return { data: { reason: d.note.trim(), ...(v.reviewedAt ? NO_REVIEW : {}) }, kind: "sent back", more: { note: d.note } };
  if (d.action === "cancel") return { data: { reason: d.note.trim() }, kind: "cancelled", more: { note: d.note } };
  if (d.action === "plan") {
    const email = emailOf(d.surveyor.email) ?? "";
    const name = email ? d.surveyor.name.trim() || email : "";
    // A survey that is planned again starts from new. The history keeps the days of before.
    const past = { ...(v.startedAt ? { started_at: null } : {}), ...(v.finishedAt ? { finished_at: null } : {}), ...(v.reviewedAt ? NO_REVIEW : {}) };
    return {
      // Only what differs goes out, so the approval card names nothing that stays.
      data: { ...(d.day === v.day ? {} : { day: d.day }), ...(email === v.surveyor ? {} : { surveyor: email || null, surveyor_name: name || null }), ...(v.status === "cancelled" ? { reason: null, ...past } : {}) },
      kind: v.status === "cancelled" ? "planned again" : "plan changed",
      more: { note: d.note, ...(d.day === v.day ? {} : { day: d.day, day_before: v.day }), ...(email === v.surveyor ? {} : { surveyor_name: name || "No surveyor" }) },
    };
  }
  const item = v.checks.find((c) => c.id === d.item)!;
  const solve = d.action === "solve";
  return {
    data: { checks: [{ id: item.id, data: { label: item.label, solved_note: solve ? d.note.trim() : null, solved_by: solve ? nameOfAuthor(by) : null, solved_by_email: solve ? viewerEmail(by) : null, solved_at: solve ? at : null } }] },
    kind: solve ? "problem solved" : "problem opened", more: { note: `${item.label}${solve ? `: ${d.note.trim()}` : ""}`, before: solve ? "" : `${item.label}: ${item.solvedNote} before` },
  };
}

/** The one write of a change, with one new line of the history. Null when something stops it, or when the session gives no email. */
export function changePlan(v: SurveyForm, d: Draft, by: Author): Plan | null {
  if (!v.id || !viewerEmail(by) || !allows(v, d.action) || Object.keys(draftProblems(v, d, by)).length) return null;
  const item = v.checks.find((c) => c.id === d.item);
  if ((d.action === "solve" && !(item && isProblem(item))) || (d.action === "open" && !(item && item.answer === "problem" && item.solvedNote))) return null;
  const position = lineCount(v) + 1;
  const status = statusAfter(v, d.action);
  const { data, kind, more } = changeOf(v, d, by);
  return { action: "object:survey.update", args: { id: v.id, data: {
    ...data, ...(status === v.status ? {} : { status }), line_count: position, last_line_at: isoTime(by.now), files: filesValue(v.files),
    lines: [lineOf(kind, status, position, by, slotOf(v.id, position), more)],
  } } };
}

export function changeDone(v: SurveyForm, plan: Plan, d: Draft, by: Author): Notice {
  const next = afterPlan(v, plan);
  const name = nameOf(v);
  const good = (text: string, more?: string): Notice => ({ tone: "success", title: `${name} ${text}`, text: more });
  const today = isoDay(by.now);
  const mine = v.surveyor ? "" : "It had no surveyor, so it is yours now.";
  const open = stillOpen(next, noWork()).length;
  const left = open ? `${plural(open, "item is", "items are")} still open.` : "Each item has its answer. Finish the survey when you are ready.";
  if (d.action === "start") return good("is started", words(mine, "Answer the items, add what you measure, and save."));
  if (d.action === "save") return good(`is saved: ${workText(d.work)}`, words(v.status === "planned" ? "The survey is started." : "", mine, left));
  if (d.action === "finish") return good("is finished", words(mine, "It waits for a review under Needs action. The app tells nobody, so tell the lead yourself."));
  if (d.action === "take back") return good("is yours again", "It left the review. Finish it again when it is right.");
  if (d.action === "accept") return good("is accepted", next.openProblems || rowOf(next).openProblems ? "Its open problems stay under Needs action until somebody solves them." : "Nothing is left to do.");
  if (d.action === "back") return good("is sent back", "The surveyor sees your reason first. The app tells nobody, so tell the surveyor yourself.");
  if (d.action === "cancel") return good("is cancelled", "You can plan it again later.");
  if (d.action === "plan") return good(v.status === "cancelled" ? "is planned again" : "has a new plan", `${nearDay(next.day, today)}${next.surveyorName ? `, with ${next.surveyorName}` : ", with no surveyor yet"}.`);
  const label = v.checks.find((c) => c.id === d.item)?.label ?? "The problem";
  return { tone: "success", title: `${label} ${d.action === "solve" ? "is solved" : "is an open problem again"}`, text: `${name}.` };
}

// ── after a write, and the stale check

/** The survey after a write. A sample changes this way, and `workMoved` leaves out the changes of the member with it. */
export function afterPlan(v: SurveyForm, plan: Plan): SurveyForm {
  const data = plan.args.data as RawRow;
  const text = (key: string, old: string) => (key in data ? str(data[key]) : old);
  const rows = (key: string) => (data[key] as { id?: string; data: RawRow }[] | undefined) ?? [];
  const next = <T extends { id: string }>(old: readonly T[], key: string, raw: (x: T) => RawRow, make: (row: RawRow) => T, gone: (row: RawRow) => boolean): T[] => {
    const all = old.map((x) => ({ ...raw(x), ...rows(key).find((r) => r.id === x.id)?.data } as RawRow));
    const added = rows(key).filter((r) => !r.id).map((r) => ({ id: newKey(), ...r.data } as RawRow));
    return [...all, ...added].filter((r) => !gone(r)).map(make);
  };
  const checks = next(v.checks, "checks", (c) => ({ id: c.id, position: c.position, label: c.label, answer: c.answer, note: c.note, answered_by: c.by, answered_by_email: c.byEmail, answered_at: c.at,
    solved_note: c.solvedNote, solved_by: c.solvedBy, solved_at: c.solvedAt }), checkOf, (r) => !kept(r)).sort(byPosition);
  const readings = next(v.readings, "readings", (r) => ({ id: r.id, position: r.position, label: r.label, value: r.value, unit: r.unit, author: r.by, author_email: r.byEmail, measured_at: r.at,
    was: r.was, corrected_by: r.fixedBy, corrected_at: r.fixedAt }), readingOf, (r) => !kept(r)).sort(byPosition);
  const photos = next(v.photos, "photos", (p) => ({ id: p.id, position: p.position, photo: p.file, label: p.label, item: p.item, author: p.by, author_email: p.byEmail, added_at: p.at }), photoOf, (r) => !linkOf(r.photo)).sort(byPosition);
  const top = (list: readonly { position: number }[], old: number) => list.reduce((max, x) => Math.max(max, x.position), old);
  return {
    ...v, status: "status" in data ? statusOf(data.status).id : v.status, day: text("day", v.day), surveyor: text("surveyor", v.surveyor), surveyorName: text("surveyor_name", v.surveyorName),
    reason: text("reason", v.reason), startedAt: text("started_at", v.startedAt), finishedAt: text("finished_at", v.finishedAt), reviewedAt: text("reviewed_at", v.reviewedAt), reviewedBy: text("reviewed_by", v.reviewedBy),
    files: "files" in data ? filesOf(data.files) : v.files, lineCount: "line_count" in data ? whole(data.line_count) : v.lineCount, lastLineAt: text("last_line_at", v.lastLineAt),
    checks, readings, photos, last: { checks: top(checks, v.last.checks), readings: top(readings, v.last.readings), photos: top(photos, v.last.photos) }, ...countsOf(checks),
    lines: [...linesOf(rows("lines").map((l) => l.data)), ...v.lines],
  };
}

/** What each write rests on. The lines are not part of it, because the count of lines is. */
function basis(v: SurveyForm): string {
  const { lines: _lines, files, ...head } = v;
  return JSON.stringify({ head, files: files.map((f) => f.id) });
}

export function changedSince(read: SurveyForm, fresh: SurveyForm | null): boolean {
  return !fresh || basis(read) !== basis(fresh);
}

export function createdId(answer: unknown): string | null {
  const a = answer as { id?: unknown; record?: { id?: unknown } } | null;
  const id = a?.id ?? a?.record?.id;
  return typeof id === "string" && id ? id : null;
}

/** True when the store refused a change because the survey moved. The first words are the message of `one_change_at_a_time` in the manifest. */
export function movedOn(message: string | undefined): boolean {
  return /at the same time|changed after the card/i.test(message ?? "");
}

/** True when no stored value of the editor differs between two reads. An item that somebody added since is no difference. */
export function sameStored(a: SurveyForm, b: SurveyForm): boolean {
  const stored = (v: SurveyForm) => {
    const e = editFormOf(v);
    return [DETAILS.map(([k]) => e[k]), filesValue(e.files), e.checks.filter((c) => a.checks.some((x) => x.id === c.id)).map((c) => [c.id, c.label])];
  };
  return same(stored(a), stored(b));
}

// ── the end of a write with no clear answer

export interface Notice {
  tone: "success" | "warning" | "error";
  title: string;
  text?: string;
}

function lineIn(plan: Plan): Line {
  return linesOf(((plan.args.data as { lines: { data: RawRow }[] }).lines).slice(0, 1).map((l) => l.data))[0];
}

export type Whose = "mine" | "other" | "absent" | "unknown";

/** Whose line stands at the place that a plan wrote. `absent`: none yet, so the plan can still land. `unknown`: the place is older than the lines of the page. */
export function whoseChange(plan: Plan, fresh: SurveyForm): Whose {
  const sent = lineIn(plan);
  const there = fresh.lines.find((l) => l.position === sent.position);
  if (there) return (["authorEmail", "savedAt", "kind", "status", "day", "surveyorName", "note"] as const).every((k) => there[k] === sent[k]) ? "mine" : "other";
  const oldest = fresh.lines[fresh.lines.length - 1]?.position ?? lineCount(fresh) + 1;
  return lineCount(fresh) >= sent.position && oldest > sent.position ? "unknown" : "absent";
}

/** What the line of a plan did, in words, after "Your earlier change is stored:". */
export const lineText = (plan: Plan): string => lineWords(lineIn(plan));

function lineWords(line: Line): string {
  const note = line.note.replace(/\.$/, "");
  if (line.kind === "plan changed" || line.kind === "planned again") {
    return [line.day ? `the new day is ${dayText(line.day)}` : "", line.surveyorName ? `the surveyor is ${line.surveyorName}` : ""].filter(Boolean).join(" and ") || "the plan";
  }
  if (line.kind === "started" || line.kind === "work saved" || line.kind === "finished") {
    return [{ started: "it is started", "work saved": "", finished: "it is finished" }[line.kind], note ? `with ${note}` : ""].filter(Boolean).join(", ").replace(/^with /, "");
  }
  return { planned: "it is planned", "details changed": "the details", "taken back": "it left the review", "sent back": "it is sent back", accepted: "it is accepted",
    "problem solved": "the problem is solved", "problem opened": "the problem is open again", cancelled: "it is cancelled" }[line.kind];
}

/** Who changed a survey after the page read it. `own`: the lines of this member, the oldest first. `others`: somebody else has a line too, or the page cannot read each new line. */
export interface News {
  own: Line[];
  others: boolean;
}

/** The lines that came after the `count` lines of the page. A page that was loaded again does not know its writes of before, so only the email on a line tells whose it is. `mine`: the writes of this page that are stored, so they are no news. */
export function newsOf(count: number, fresh: SurveyForm, me: string, mine: readonly Sent[] = []): News {
  const known = new Set(mine.map((one) => lineIn(one.plan).position).filter((at) => at > count));
  const all = fresh.lines.filter((l) => l.position > count && !known.has(l.position));
  const own = all.filter((l) => !!me && l.authorEmail.toLowerCase() === me).reverse();
  return { own, others: own.length < all.length || all.length + known.size < lineCount(fresh) - count };
}

/** The own change of the member that a page did not know, with what it holds, or "" when there is none. `before`: the survey as the page read it, or null when it read a row only. */
export function ownText({ own, others }: News, before: SurveyForm | null, fresh: SurveyForm, me: string): string {
  if (!own.length) return "";
  const added = <T extends { id: string; byEmail: string }>(old: readonly T[], now: readonly T[]) => now.filter((x) => x.byEmail.toLowerCase() === me && !old.some((o) => o.id === x.id));
  // The history names each answer, each correction and each row that went out. A new measurement and a new photo stand in their own rows only.
  // Somebody else can change such a row later, and it keeps the name of this member. A corrected measurement and a photo then stay out.
  const holds = !before ? [] : [
    ...added(before.readings, fresh.readings).filter((r) => !others || !r.fixedAt).map((r) => `${r.label} ${sizeText(r)}`), ...own.flatMap((l) => (WORK_KINDS.includes(l.kind) ? l.before.split("\n") : [])),
    ...(others ? [] : added(before.photos, fresh.photos)).map((p) => (p.label ? `photo ${p.label}` : "a photo")),
  ].filter(Boolean).map((t) => cut(t, 80));
  return words(`You changed this survey after this page read it, and that change is stored: ${names(own.map(lineWords))}.`, holds.length ? `It holds: ${names(holds, 6)}.` : "",
    others ? "Somebody else changed it too." : "");
}
const WORK_KINDS: readonly LineKind[] = ["started", "work saved", "finished"];

export interface Sent {
  plan: Plan;
  draft?: Draft;
}

/** The open writes of a survey, sorted by a read of it. */
export interface Settled {
  mine: Sent[];
  other: Sent[];
  absent: Sent[];
  unknown: Sent[];
  /** The end of the write that this click sent. Null when the click sent none. */
  own: Whose | null;
  left: Sent[];
  /** The changes that must leave the boxes: each one that is stored, and each one that can be stored but is out of sight. */
  clear: Draft[];
}

/** Sort each write with no clear answer by a read. `just`: the write of this click. */
export function settle(writes: readonly Sent[], fresh: SurveyForm, just: Plan | null): Settled {
  const out: Settled = { mine: [], other: [], absent: [], unknown: [], own: null, left: [], clear: [] };
  for (const one of writes) {
    const whose = whoseChange(one.plan, fresh);
    if (one.plan === just) out.own = whose;
    else out[whose].push(one);
    if ((whose === "mine" || whose === "unknown") && one.draft) out.clear.push(one.draft);
    if (whose === "absent") out.left.push(one);
  }
  return out;
}

/** The row of an item that left the list, when nobody can say which one it was. */
const LEFT = "left";

/** The work after a read that shows a sent one as stored: what went out leaves, and what the member changed after it stays. */
function settledWork(w: Work, sent: Work, fresh: SurveyForm): Work {
  const gone = <T,>(all: Record<string, T>, old: Record<string, T>, eq: (a: T, b: T) => boolean) => Object.fromEntries(Object.entries(all).filter(([id, box]) => !(old[id] && eq(box, old[id]))));
  const answer = (a: Given, b: Given) => a.answer === b.answer && a.note.trim() === b.note.trim();
  const fixes = { ...w.photoFixes };
  const photos = w.photos.filter((p) => {
    const out = p.id && sent.photos.find((s) => s.id === p.id);
    if (!out) return true;
    // The file is stored, and it never goes out again. New words of the member for it become a change of the stored photo.
    const there = fresh.photos.find((x) => x.file === p.id);
    if (there && (p.label.trim() !== out.label.trim() || p.item !== out.item)) fixes[there.id] = { label: p.label, item: p.item, of: p.of, from: p.from, was: p.was };
    return false;
  });
  const answers = gone(w.answers, sent.answers, answer);
  // An item that went out stands in the list now. A later answer of the member goes to the stored one. When somebody gave the
  // stored one other words since, the later answer stays as an item of its own, because nobody can say which row it is.
  const items = w.items.flatMap((i) => {
    const out = sent.items.find((s) => s.key === i.key);
    if (!out) return [i];
    if (answer(i, out)) return [];
    const there = fresh.checks.find((c) => labelKey(c.label) === labelKey(i.label));
    if (!there) return i.answer ? [{ ...i, from: LEFT }] : [];
    answers[there.id] = { answer: i.answer, note: i.note, at: i.at, of: there.label };
    return [];
  });
  return {
    answers, items, readings: w.readings.filter((r) => !sent.readings.some((s) => s.key === r.key)), fixes: gone(w.fixes, sent.fixes, same), drops: w.drops.filter((id) => !sent.drops.includes(id)),
    photos, photoFixes: gone(fixes, sent.photoFixes, same), photoDrops: w.photoDrops.filter((id) => !sent.photoDrops.includes(id)),
  };
}

/**
 * The boxes after a read: a stored change leaves them, and so does the text that has no place any more. Each read of an open
 * survey goes this way: `settle` finds what is stored, this function takes it out, and `staleNotice` says it. A new kind of
 * work needs a place in `realWork`, `workData`, `settledWork`, `goneText`, `workMoved` and `workLines`.
 */
export function settledBoxes(boxes: Boxes, before: SurveyForm, fresh: SurveyForm, clear: readonly Draft[]): Boxes {
  let out = boxes;
  for (const draft of clear) {
    if (boxOf(draft.action) === "work") out = { ...out, work: settledWork(out.work, draft.work, fresh) };
    else {
      const now = draftOf(out, draft.action, before, draft.item);
      if (now.note.trim() === draft.note.trim() && (draft.action !== "plan" || (now.day === draft.day && now.surveyor.email === draft.surveyor.email))) out = clearBox(out, draft);
    }
  }
  return fitBoxes(out, fresh);
}

export function earlyText({ mine, other }: Pick<Settled, "mine" | "other">): string {
  // Two tries of one change stand for one place, so a stored one settles the others.
  return mine.length ? `Your earlier change is stored: ${lineText(mine[0].plan)}.`
    : other.length ? `Your earlier change is not saved, because another one came first: ${lineText(other[0].plan)}.` : "";
}

export function standsNow(v: SurveyForm): string {
  return [`The status is ${statusOf(v.status).label}`, v.status === "planned" ? `, for ${dayText(v.day)}${v.surveyorName ? ` with ${v.surveyorName}` : ""}` : "", "."].join("");
}

/** The notice of a write whose page change also ended an upload that still ran. */
export function withLostFile(n: Notice, lost: boolean): Notice {
  return !lost ? n : { ...n, tone: n.tone === "error" ? "error" : "warning", text: words(n.text ?? "", "The file that still uploaded is not kept. Pick it again.") };
}

export interface Checked {
  plan: Plan;
  what: string;
  before: SurveyForm;
  /** The boxes of a change. An edit has none. */
  draft?: Draft;
  /** All boxes of the page at the click. A change has them, and an edit has none. */
  boxes?: Boxes;
  /** The email of the member at the page. */
  me: string;
}

export interface Stale {
  notice: Notice;
  /** True when the survey holds this change already, so its form is done. */
  held: boolean;
  /** True when the open editor stays, on the survey as it is now. */
  keep: boolean;
}

/** The words of a page that shows a survey after an answer was lost, when nobody can say whose change it is. */
const SHOWN_NOW = "The connection dropped during your last change. The page now shows what is stored.";
const LOOKS_FIRST = "Try again: the page looks for it first, so it is not stored twice.";
const KEPT = "What you did not save is still here.";
const EDITS_GONE = "Your typed edits are not kept. Edit it again if it still needs your change.";
const NO_EDIT = "It takes no edit now, so your typed edits are not kept.";

/**
 * A save takes the place of the change of another member, so the page names what both changed, with their value. `mine`: the
 * earlier changes of this member that are stored. They are no news, so the page compares with the survey after them. `news`:
 * the page never blames somebody else for a change of this member that it did not know.
 */
export function workMoved(read: SurveyForm, work: Work, fresh: SurveyForm, mine: readonly Sent[] = [], news: News = { own: [], others: true }): string {
  const before = mine.reduce((v, one) => afterPlan(v, one.plan), read);
  // A row that `mine` added has no id of the store in `before`, so its words or its file find it.
  const both = <T extends { id: string }>(ids: readonly string[], old: readonly T[], now: readonly T[], text: (x: T) => string, twin: (a: T, b: T) => boolean = () => false): string[] => ids.flatMap((id) => {
    const b = now.find((x) => x.id === id);
    const a = b && (old.find((x) => x.id === id) ?? old.find((x) => twin(x, b)));
    return b && text(b) !== (a ? text(a) : "") ? [text(b)] : [];
  });
  const check = (c: Check) => `${c.label}, now ${cut(answerText(c), 80)}`;
  const answers = Object.keys(work.answers).filter((id) => {
    const b = fresh.checks.find((c) => c.id === id);
    const a = b && (before.checks.find((c) => c.id === id) ?? before.checks.find((c) => labelKey(c.label) === labelKey(b.label)));
    return b && (a?.answer ?? "") + (a?.note ?? "") !== b.answer + b.note;
  });
  const all = [
    ...both(answers, [], fresh.checks, check),
    ...both([...Object.keys(work.fixes), ...work.drops], before.readings, fresh.readings, (r) => `${r.label}, now ${sizeText(r)}`),
    ...both([...Object.keys(work.photoFixes), ...work.photoDrops], before.photos, fresh.photos, (p) => `a photo, now ${[p.label, fresh.checks.find((c) => c.id === p.item)?.label].filter(Boolean).join(", ") || "with no words"}`, (a, b) => a.file === b.file),
  ];
  if (!all.length) return "";
  const undo = takes(fresh, "work");
  return news.own.length ? `${news.others ? "You or somebody else" : "You"} also changed this: ${names(all, 10)}. What is on this page takes its place when you save.${undo ? " Press Undo to keep the stored one." : ""}`
    : `Somebody else also changed this: ${names(all, 10)}. Yours takes the place of theirs when you save.${undo ? " Press Undo to keep theirs." : ""}`;
}

/** What went out and is stored, and the member took it out of the page before the answer came. And a sent photo that is gone again. */
function storedApart(boxes: Boxes | undefined, fresh: SurveyForm, clear: readonly Draft[]): string {
  if (!boxes) return "";
  const readings = clear.flatMap((d) => d.work.readings).filter((s) => !boxes.work.readings.some((r) => r.key === s.key) && fresh.readings.some((r) => r.at === s.at && r.label === s.label.trim())).map((s) => s.label);
  const sent = clear.flatMap((d) => d.work.photos);
  const photos = sent.filter((s) => !boxes.work.photos.some((p) => p.id === s.id) && fresh.photos.some((p) => p.file === s.id)).map((s) => s.label || "a photo");
  const away = sent.some((s) => boxes.work.photos.some((p) => p.id === s.id) && !fresh.photos.some((p) => p.file === s.id));
  return words(readings.length || photos.length ? `You took this out of the page after it went out, and it is stored: ${names([...readings, ...photos])}. Take it out again if it is wrong.` : "",
    away ? "A photo of your earlier change is not in the survey any more." : "");
}

/** What the page says and keeps when a check finds a changed survey: before a send, after a lost answer, or after a refusal. Only a write of this page can be "your change". */
export function staleNotice(w: Checked, state: "before" | "unsure" | "refused", ends: Settled, fresh: SurveyForm): Stale {
  const name = nameOf(w.before);
  const { draft } = w;
  const now = words(standsNow(fresh), fresh.status === "planned" ? "" : words(fresh.day !== w.before.day ? `The day is now ${dayText(fresh.day)}.` : "", fresh.surveyor !== w.before.surveyor ? `The surveyor is now ${fresh.surveyorName || "nobody"}.` : ""));
  const all = w.boxes ?? noBoxes();
  // What is left after each stored change left the boxes, still with the parts whose row is gone.
  const rest = settledBoxes(all, w.before, w.before, ends.clear);
  const left = settledBoxes(all, w.before, fresh, ends.clear);
  const gone = goneText(rest, w.before, fresh, left.work.items.filter((i) => i.from === LEFT && !all.work.items.some((x) => x.key === i.key && x.from)));
  const apart = storedApart(w.boxes, fresh, ends.clear);
  if (ends.own === "mine") {
    return { held: true, keep: false, notice: { tone: "success", title: `Your change to ${name} is stored`, text: words("The connection dropped during it.", now, apart, gone) } };
  }
  // An edit writes the boxes of the editor only. So it stays open when none of them moved, and one more press saves it.
  const keep = !draft && editable(fresh) && !ends.mine.some((one) => !one.draft) && sameStored(w.before, fresh);
  // The place is too old to read. The change can be stored, so its boxes start empty.
  const hidden = [...ends.unknown.map((one) => lineText(one.plan)), ends.own === "unknown" ? lineText(w.plan) : ""].find(Boolean);
  const typed = typedIn(left, fresh).some((b) => takes(fresh, b));
  // An item that somebody answered while the editor was open keeps its words, so a typed change of it goes away.
  const fixed = ((w.plan.args.data as { checks?: { id?: string; data: RawRow }[] }).checks ?? []).flatMap((r) => editFormOf(fresh).checks.filter((c) => c.locked && c.id === r.id && (r.data.removed || r.data.label !== c.label))).map((c) => c.label);
  const keptText = !draft ? (keep ? words("Your edits are still here, and they are not saved yet.", fixed.length ? `${fixed.length === 1 ? "This item has an answer now, so its words stay" : "These items have an answer now, so their words stay"}: ${names(fixed)}.` : "", "Save them again.") : editable(fresh) ? EDITS_GONE : NO_EDIT)
    : hidden ? `Look in the history for this change: ${hidden}.` : typed ? KEPT : ends.mine.length ? "It does not go out twice." : "";
  const open = ends.own === "absent" || ends.absent.length > 0;
  const already = draft && AFTER[draft.action] === fresh.status && fresh.status !== w.before.status ? "It has this status already." : "";
  const news = newsOf(lineCount(w.before), fresh, w.me, ends.mine);
  const own = ownText(news, w.before, fresh, w.me);
  const why = earlyText({ mine: ends.mine, other: draft ? [] : ends.other })
    || (own && !ends.unknown.length && ends.own !== "unknown" ? words(own, open ? "The page does not find your last change yet." : "This press saved nothing.", draft && typed ? "Look at it first, so you do not save the same thing twice." : "") : "")
    || (draft && (state === "refused" || ends.own === "other" || ends.other.length) ? "Another change came first. Your change is not saved."
      : open ? `Somebody else changed this survey, and the page does not find your ${ends.own === "absent" ? "change yet." : `earlier change yet: ${lineText(ends.absent[0].plan)}.`}`
        : ends.unknown.length || ends.own === "unknown" ? SHOWN_NOW
          : "Somebody else changed this survey after you opened it. Nothing is saved.");
  return { held: false, keep, notice: {
    tone: "error",
    title: ends.own === "absent" ? `${w.what} may not be saved`
      // "Try again" would ask for a second change where one is stored.
      : ends.mine.length || own ? `Check ${name}` : `${name} changed. Check it, then try again.`,
    text: words(why, already || now, keptText, workMoved(w.before, left.work, fresh, ends.mine, news), apart, gone, open && draft && !ends.mine.length ? LOOKS_FIRST : ""),
  } };
}

export function lineDetail(l: Line): string {
  const day = l.day ? (l.kind === "planned" ? `Day: ${dayText(l.day)}` : `New day: ${dayText(l.day)}${l.dayBefore ? `, it was ${dayText(l.dayBefore)}` : ""}`) : "";
  return [day, l.surveyorName ? `Surveyor: ${l.surveyorName}` : "", l.note, l.before].filter(Boolean).join("\n");
}

export function searched<T extends SurveyRow>(rows: readonly T[], text: string): T[] {
  const q = text.trim().toLowerCase();
  return q ? rows.filter((r) => [r.code, r.site, r.address, r.customer, r.contact, r.surveyorName].join("\n").toLowerCase().includes(q)) : [...rows];
}

/** The number that a text names, or "". A word such as a site is no number while the search still finds surveys with it. */
export function askedCode(rows: readonly SurveyRow[], text: string): string {
  const code = codeOf(text);
  return /^S-[2-9A-Z]{5}$/.test(code) && (rows.some((r) => r.code === code) || !searched(rows, text).length) ? code : "";
}

export const readingBox = (r: Reading): ReadingBox => ({ label: r.label, value: boxValue(r.value), unit: r.unit });
