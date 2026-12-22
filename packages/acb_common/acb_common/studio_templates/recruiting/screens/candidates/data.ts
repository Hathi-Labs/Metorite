/**
 * The data of the hiring app: the rows of the door, the forms of the page, and the one write of each action.
 * Pure: it imports only `./hiring`. The screen passes the door, and the tests pass plain rows.
 *
 * A candidate is one record of `candidate`. The interview notes, each offer and each rejection are records of
 * `candidate_note`. The lines field `notes` of `candidate` lets ONE write save the candidate and a new note together,
 * all or none. A screen write waits for the member to approve it, one card for each write.
 *
 * ⚠️ Hiring data is personal. The score, the amount of an offer and the reason of a rejection are on `candidate_note`
 * only, and never on `candidate`. So a list, a search and the chat answer that reads candidates holds none of them.
 * The page reads the notes of one candidate, when a member opens that candidate.
 *
 * Each update names the file field (`resume`, or `files` of an opening), also with no change. The platform then keeps
 * the time of the record that the card read, and refuses the write when the record changed before Approve
 * (`record_changed`).
 */
import {
  averageScore, dayText, emailOf, isDay, isoTime, moveKind, openingStatusOf, paiseOf, phoneOf, recommendationOf, rupeesText, samePerson,
  sameTime, scoreOf, sourceOf, stageOf,
  type NoteKind, type OpeningStatus, type Recommendation, type Source, type Stage,
} from "./hiring";

/** The most files of one record: a `many` file field holds at most 20 files. */
export const MAX_FILES = 20;
/** The most characters of a name, a title and other short text. */
export const MAX_SHORT = 200;
/** The most characters of a note or a reason: the store keeps 20,000 in a long text. */
export const MAX_LONG = 20_000;
/** The most seats of one opening. */
export const MAX_SEATS = 999;

/** One interview note, one offer or one rejection, on the page of a candidate. */
export interface Note {
  /** A key for React that stays the same between two renders. */
  key: string;
  id?: string;
  kind: NoteKind;
  day: string;
  interviewer: string;
  score: number | null;
  recommendation: Recommendation | "";
  /** The offer amount for a year, in paise. */
  amount: number | null;
  joiningDate: string;
  body: string;
  author: string;
  authorEmail: string;
  writtenAt: string;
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

/** One candidate in the editor and on its page. */
export interface CandidateForm {
  id?: string;
  name: string;
  email: string;
  phone: string;
  /** The record id of the opening, or "". */
  opening: string;
  source: Source | "";
  /** The lower-case email of the owner, a member, or "" for nobody. */
  owner: string;
  ownerName: string;
  /** The email in the open box of another owner, not taken yet. No box is open when it is undefined. Never a stored field. */
  ownerTyped?: string;
  stage: Stage;
  stageSince: string;
  joiningDate: string;
  addedBy: string;
  addedByEmail: string;
  addedAt: string;
  notes: Note[];
  files: FileItem[];
}

/** One candidate in a list or on the board. It holds no score, no offer amount and no reason. */
export interface CandidateRow {
  id: string;
  name: string;
  email: string;
  phone: string;
  opening: string;
  source: Source | "";
  owner: string;
  ownerName: string;
  stage: Stage;
  stageSince: string;
  joiningDate: string;
  addedAt: string;
  /** True for a sample of the first open. It is never saved. */
  sample?: boolean;
}

/** One opening in the editor, on its page and in a list. `seats` is the text of the box. */
export interface OpeningForm {
  id?: string;
  title: string;
  team: string;
  location: string;
  status: OpeningStatus;
  seats: string;
  targetDate: string;
  files: FileItem[];
}

export interface OpeningRow {
  id: string;
  title: string;
  team: string;
  location: string;
  status: OpeningStatus;
  seats: number;
  targetDate: string;
  sample?: boolean;
}

const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const dayOf = (v: unknown): string => (isDay(str(v).slice(0, 10)) ? str(v).slice(0, 10) : "");
/** The record id of a relation value: the id, or a record with an id. */
const relationId = (v: unknown): string => str(v && typeof v === "object" ? (v as { id?: unknown }).id : v);
const KINDS: readonly NoteKind[] = ["interview", "offer", "rejection"];

let seq = 0;
/** A new key for a note or a file of the page. */
export function newKey(): string {
  seq += 1;
  return `k-${seq}`;
}

/** The saved files of a record, from the stored value of its file field: a list of `{ id }`. */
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

export function candidateRowOf(row: Record<string, unknown>): CandidateRow {
  return {
    id: str(row.id), name: str(row.name), email: str(row.email), phone: str(row.phone),
    opening: relationId(row.opening), source: sourceOf(row.source) ?? "",
    owner: str(row.owner).toLowerCase(), ownerName: str(row.owner_name),
    stage: stageOf(row.stage).id, stageSince: sameTime(row.stage_since), joiningDate: dayOf(row.joining_date), addedAt: sameTime(row.added_at),
  };
}

const minorOf = (v: unknown): number | null => {
  const minor = v && typeof v === "object" ? (v as { minor?: unknown }).minor : null;
  return typeof minor === "number" && Number.isFinite(minor) ? Math.round(minor) : null;
};

/** The notes of one candidate, in the order they were written. */
export function notesOf(rows: readonly Record<string, unknown>[]): Note[] {
  return [...rows].sort((a, b) => (Number(a.position) || 0) - (Number(b.position) || 0)).map((row) => ({
    key: newKey(),
    id: str(row.id) || undefined,
    kind: KINDS.find((k) => k === row.kind) ?? "interview",
    day: dayOf(row.day),
    interviewer: str(row.interviewer),
    score: scoreOf(row.score),
    recommendation: recommendationOf(row.recommendation)?.id ?? "",
    amount: minorOf(row.amount),
    joiningDate: dayOf(row.joining_date),
    body: str(row.body),
    author: str(row.author),
    authorEmail: str(row.author_email),
    writtenAt: sameTime(row.written_at),
  }));
}

export function candidateFormOf(row: Record<string, unknown>, notes: Note[]): CandidateForm {
  const { id, ...r } = candidateRowOf(row);
  return { ...r, id: id || undefined, addedBy: str(row.added_by), addedByEmail: str(row.added_by_email), notes, files: filesOf(row.resume) };
}

export function openingRowOf(row: Record<string, unknown>): OpeningRow {
  const seats = Number(row.seats);
  return {
    id: str(row.id), title: str(row.title), team: str(row.team), location: str(row.location), status: openingStatusOf(row.status).id,
    seats: Number.isFinite(seats) && seats > 0 ? seats : 0, targetDate: dayOf(row.target_date),
  };
}

export function openingFormOf(row: Record<string, unknown>): OpeningForm {
  const { id, seats, ...r } = openingRowOf(row);
  return { ...r, id: id || undefined, seats: seats ? String(seats) : "", files: filesOf(row.files) };
}

/** The row of a form, for the list, the board and the seats of a sample. */
export function rowOf(form: CandidateForm, sample = false): CandidateRow {
  const { id, notes: _notes, files: _files, addedBy: _by, addedByEmail: _email, ...rest } = form;
  return { ...rest, id: id ?? "", ...(sample ? { sample } : {}) };
}

export function openingRowOfForm(form: OpeningForm, sample = false): OpeningRow {
  const { id, files: _files, seats, ...rest } = form;
  return { ...rest, id: id ?? "", seats: Number(seats) || 0, ...(sample ? { sample } : {}) };
}

/** Who works the page: the name and the email of the session, never typed by a person. */
export interface Viewer {
  name?: string;
  email?: string;
}

/** The words when the session gives the screen no email. Each write needs one, so the app fails closed. */
export const NO_VIEWER = "The app cannot tell who you are, so it cannot write in your name. Open the app again from Metorite.";

/** The lower-case email of the viewer, or "". */
export function viewerEmail(me: Viewer | null | undefined): string {
  return (me?.email ?? "").trim().toLowerCase();
}

/** True when the viewer owns the candidate. It fails closed: a viewer with no email owns nobody. */
export function isMine(c: { owner: string }, me: Viewer | null): boolean {
  return samePerson(c.owner, viewerEmail(me));
}

/** A new candidate, owned by the member. */
export function newCandidate(me: Viewer | null, opening = ""): CandidateForm {
  const email = viewerEmail(me);
  return {
    name: "", email: "", phone: "", opening, source: "", owner: email, ownerName: email ? me?.name || email : "",
    stage: "applied", stageSince: "", joiningDate: "", addedBy: me?.name || email, addedByEmail: email, addedAt: "", notes: [], files: [],
  };
}

export function newOpening(): OpeningForm {
  return { title: "", team: "", location: "", status: "open", seats: "1", targetDate: "", files: [] };
}

/** The words of an owner email that is not whole. */
export const OWNER_EMAIL_PROBLEM = "Enter a whole email, such as name@company.in, or choose another owner in the list.";

/** What stops a candidate from being saved: a field key to its words. Empty means it can go. */
export function candidateProblems(form: CandidateForm): Record<string, string> {
  const out: Record<string, string> = {};
  if (!form.name.trim()) out.name = "Enter the name of the candidate.";
  else if (form.name.trim().length > MAX_SHORT) out.name = `Keep the name under ${MAX_SHORT} characters.`;
  if (form.email.trim() && !emailOf(form.email)) out.email = "Enter an email such as name@company.in, or leave it empty.";
  if (form.phone.trim() && !phoneOf(form.phone)) out.phone = "Enter ten digits, or a number that starts with + and the country code.";
  if (!form.opening) out.opening = "Choose the opening.";
  if (form.ownerTyped !== undefined && !emailOf(form.ownerTyped)) out.owner = OWNER_EMAIL_PROBLEM;
  return out;
}

/** The whole number of seats that a person typed, 1 or more, or null. */
export function seatsNumber(text: string): number | null {
  const n = /^\d+$/.test(text.trim()) ? Number(text.trim()) : 0;
  return n >= 1 && n <= MAX_SEATS ? n : null;
}

/** What stops an opening from being saved. */
export function openingProblems(form: OpeningForm): Record<string, string> {
  const out: Record<string, string> = {};
  if (!form.title.trim()) out.title = "Enter the job title, such as Sales executive.";
  for (const key of ["title", "team", "location"] as const) {
    if (form[key].trim().length > MAX_SHORT) out[key] = `Keep it under ${MAX_SHORT} characters.`;
  }
  if (seatsNumber(form.seats) === null) out.seats = `Enter a whole number from 1 to ${MAX_SEATS}.`;
  if (form.targetDate && !isDay(form.targetDate)) out.targetDate = "Enter a real day, or leave it empty.";
  return out;
}

const orNull = (s: string): string | null => (s.trim() ? s.trim() : null);
/** A create leaves out each empty value, so the store keeps no null and no empty list. */
const filled = (d: Record<string, unknown>) =>
  Object.fromEntries(Object.entries(d).filter(([, v]) => v !== null && !(Array.isArray(v) && !v.length)));

export interface Plan {
  /** Such as `object:candidate.create`. */
  action: string;
  args: Record<string, unknown>;
}

/**
 * The one write of the candidate editor. A create writes a candidate in Applied, with the member who added it. An
 * update writes each field of the editor and the resume. It never writes the stage or the owner: each of them is one
 * step of its own, so a save never writes over them with an old value.
 */
export function candidatePlan(form: CandidateForm, now: number): Plan {
  const data: Record<string, unknown> = {
    name: form.name.trim(), email: emailOf(form.email), phone: phoneOf(form.phone),
    // The store takes a relation as `{ id }`, not as the bare id.
    opening: form.opening ? { id: form.opening } : null,
    source: form.source || null, resume: filesValue(form.files),
  };
  if (form.id) return { action: "object:candidate.update", args: { id: form.id, data } };
  // A whole email in the open box is the owner that the member wants, also with no press on "Use this email".
  const typed = emailOf(form.ownerTyped ?? "");
  const owner = typed ?? form.owner;
  return {
    action: "object:candidate.create",
    args: {
      data: filled({
        ...data, owner: owner || null, owner_name: owner ? (typed ?? orNull(form.ownerName)) : null, stage: "applied",
        stage_since: isoTime(now), added_by: orNull(form.addedBy), added_by_email: orNull(form.addedByEmail), added_at: isoTime(now),
      }),
    },
  };
}

/** The one write of the opening editor. The status is one step of its own after the first save. */
export function openingPlan(form: OpeningForm): Plan {
  const data: Record<string, unknown> = {
    title: form.title.trim(), team: orNull(form.team), location: orNull(form.location), seats: seatsNumber(form.seats),
    target_date: form.targetDate || null, files: filesValue(form.files),
  };
  return form.id
    ? { action: "object:opening.update", args: { id: form.id, data } }
    : { action: "object:opening.create", args: { data: filled({ ...data, status: form.status }) } };
}

/** The one write of a change of the status of an opening, or null when nothing changes. */
export function openingStatusPlan(form: OpeningForm, to: OpeningStatus): Plan | null {
  if (!form.id || to === form.status) return null;
  return { action: "object:opening.update", args: { id: form.id, data: { status: to, files: filesValue(form.files) } } };
}

/** One member who can own a candidate. */
export interface Person {
  email: string;
  name: string;
}

/** The one write of a change of owner, or null when nothing changes. `to` null takes the owner off. */
export function ownerPlan(form: CandidateForm, to: Person | null): Plan | null {
  const email = to ? emailOf(to.email) : null;
  if (!form.id || (to && !email) || (email ?? "") === form.owner) return null;
  return {
    action: "object:candidate.update",
    args: { id: form.id, data: { owner: email, owner_name: email ? orNull(to?.name ?? "") ?? email : null, resume: filesValue(form.files) } },
  };
}

/**
 * The one write of a step to another stage, or null when the step needs a form or is not possible (`moveKind`). A
 * candidate who goes back before the offer has no joining date any more.
 */
export function movePlan(form: CandidateForm, to: Stage, now: number): Plan | null {
  if (!form.id || moveKind(form.stage, to) !== "step") return null;
  return {
    action: "object:candidate.update",
    args: { id: form.id, data: { stage: to, stage_since: isoTime(now), ...(to === "hired" ? {} : { joining_date: null }), resume: filesValue(form.files) } },
  };
}

/** Who writes, and when. The name and the email come from the session. */
export interface Author {
  name: string;
  email: string;
  now: number;
}

/** What a member types for one interview note. */
export interface NoteDraft {
  day: string;
  interviewer: string;
  score: number | null;
  recommendation: Recommendation | "";
  body: string;
}

export const emptyNote = (today: string, interviewer: string): NoteDraft => ({ day: today, interviewer, score: null, recommendation: "", body: "" });

/** What stops an interview note. The day is today or before, because an interview note tells what happened. */
export function noteProblems(d: NoteDraft, today: string): Record<string, string> {
  const out: Record<string, string> = {};
  if (!isDay(d.day)) out.day = "Enter the day of the interview.";
  else if (d.day > today) out.day = "The day is after today. Add the note after the interview.";
  if (!d.interviewer.trim()) out.interviewer = "Enter who held the interview.";
  else if (d.interviewer.trim().length > MAX_SHORT) out.interviewer = `Keep the name under ${MAX_SHORT} characters.`;
  if (scoreOf(d.score) === null) out.score = "Choose a score from 1 to 5.";
  if (!recommendationOf(d.recommendation)) out.recommendation = "Choose a recommendation.";
  if (d.body.trim().length < 2) out.body = "Write what you learned.";
  else if (d.body.length > MAX_LONG) out.body = `Keep it under ${MAX_LONG} characters. Split it in two notes.`;
  return out;
}

/** What a member types for an offer. */
export interface OfferDraft {
  amount: string;
  joiningDate: string;
  note: string;
}

/** What stops an offer: an amount and a joining date, today or later. */
export function offerProblems(d: OfferDraft, today: string): Record<string, string> {
  const out: Record<string, string> = {};
  if (paiseOf(d.amount) === null) out.amount = "Enter the amount for a year in rupees, such as 6,00,000.";
  if (!isDay(d.joiningDate)) out.joiningDate = "Enter the joining date.";
  else if (d.joiningDate < today) out.joiningDate = "The joining date is before today. Enter today or a later day.";
  if (d.note.length > MAX_LONG) out.note = `Keep it under ${MAX_LONG} characters.`;
  return out;
}

/** What stops a rejection: the reason. Null when it can go. */
export function reasonProblem(reason: string): string | null {
  if (reason.trim().length < 3) return "Write the reason, so the team knows it later.";
  return reason.length > MAX_LONG ? `Keep it under ${MAX_LONG} characters.` : null;
}

const lineOf = (form: CandidateForm, by: Author, data: Record<string, unknown>) => [{
  data: filled({ ...data, author: orNull(by.name) ?? viewerEmail(by), author_email: viewerEmail(by), written_at: isoTime(by.now), position: form.notes.length + 1 }),
}];

/** The one write of an interview note: the new line, and the resume with no change. It changes no stage. */
export function notePlan(form: CandidateForm, d: NoteDraft, today: string, by: Author): Plan | null {
  if (!form.id || !viewerEmail(by) || Object.keys(noteProblems(d, today)).length) return null;
  return {
    action: "object:candidate.update",
    args: {
      id: form.id,
      data: {
        notes: lineOf(form, by, { kind: "interview", day: d.day, interviewer: d.interviewer.trim(), score: d.score, recommendation: d.recommendation, body: d.body.trim() }),
        resume: filesValue(form.files),
      },
    },
  };
}

/** The one write of an offer: the stage, the joining date, and a new line with the amount. A new offer in Offer keeps the time of the stage. */
export function offerPlan(form: CandidateForm, d: OfferDraft, today: string, by: Author): Plan | null {
  if (!form.id || !viewerEmail(by) || Object.keys(offerProblems(d, today)).length) return null;
  return {
    action: "object:candidate.update",
    args: {
      id: form.id,
      data: {
        ...(form.stage === "offer" ? {} : { stage: "offer", stage_since: isoTime(by.now) }),
        joining_date: d.joiningDate,
        notes: lineOf(form, by, { kind: "offer", day: today, amount: { minor: paiseOf(d.amount), currency: "INR" }, joining_date: d.joiningDate, body: orNull(d.note) }),
        resume: filesValue(form.files),
      },
    },
  };
}

/** The one write of a rejection: the stage, and a new line with the reason. The joining date of an offer goes. */
export function rejectPlan(form: CandidateForm, reason: string, today: string, by: Author): Plan | null {
  if (!form.id || form.stage === "rejected" || !viewerEmail(by) || reasonProblem(reason)) return null;
  return {
    action: "object:candidate.update",
    args: {
      id: form.id,
      data: {
        stage: "rejected", stage_since: isoTime(by.now), joining_date: null,
        notes: lineOf(form, by, { kind: "rejection", day: today, body: reason.trim() }), resume: filesValue(form.files),
      },
    },
  };
}

/** The candidate after a plan, for a sample: the page applies the plan, and saves nothing. */
export function afterPlan(form: CandidateForm, plan: Plan): CandidateForm {
  const data = plan.args.data as Record<string, unknown>;
  const lines = Array.isArray(data.notes) ? (data.notes as { data: Record<string, unknown> }[]).map((l) => l.data) : [];
  return {
    ...form,
    ...("stage" in data ? { stage: stageOf(data.stage).id, stageSince: sameTime(data.stage_since) } : {}),
    ...("joining_date" in data ? { joiningDate: dayOf(data.joining_date) } : {}),
    ...("owner" in data ? { owner: str(data.owner), ownerName: str(data.owner_name) } : {}),
    notes: [...form.notes, ...notesOf(lines)],
  };
}

export const interviewsOf = (form: CandidateForm) => form.notes.filter((n) => n.kind === "interview");
export const averageOf = (form: CandidateForm) => averageScore(interviewsOf(form));
const lastOf = (form: CandidateForm, kind: NoteKind) => form.notes.filter((n) => n.kind === kind).pop() ?? null;
/** The newest offer, or null. */
export const offerOf = (form: CandidateForm) => lastOf(form, "offer");
/** The reason that a rejected candidate shows, or null for a candidate who is not rejected. */
export const rejectionOf = (form: CandidateForm) => (form.stage === "rejected" ? lastOf(form, "rejection") : null);

/** The first values of the offer form: the offer that holds now, or empty. */
export function offerDraftOf(form: CandidateForm): OfferDraft {
  const last = form.stage === "offer" ? offerOf(form) : null;
  return { amount: rupeesText(last?.amount ?? null), joiningDate: last?.joiningDate ?? "", note: "" };
}

/**
 * The members that the owner box offers: the viewer first, then each owner of a real candidate, by name. A sample row
 * is left out, because it names a made-up person. A viewer with no email is not offered.
 */
export function ownerChoices(rows: readonly { owner: string; ownerName: string; sample?: boolean }[], me: Viewer | null): Person[] {
  const out = new Map<string, Person>();
  const mine = viewerEmail(me);
  if (mine) out.set(mine, { email: mine, name: me?.name || mine });
  const rest = rows.filter((r) => r.owner && !r.sample && !out.has(r.owner)).map((r) => ({ email: r.owner, name: r.ownerName || r.owner }));
  rest.sort((a, b) => a.name.localeCompare(b.name));
  for (const p of rest) if (!out.has(p.email)) out.set(p.email, p);
  return [...out.values()];
}

/** The words of an opening in a box: the title, the place, and the status when it is not open. */
export function openingName(o: OpeningRow): string {
  return [[o.title || "No title", o.location].filter(Boolean).join(", "), o.status === "open" ? "" : `(${openingStatusOf(o.status).label.toLowerCase()})`].filter(Boolean).join(" ");
}

/** The openings that a candidate can take: each one that is not closed, and the one that the candidate has. By title. */
export function openingChoices(openings: readonly OpeningRow[], current: string): OpeningRow[] {
  return openings.filter((o) => !o.sample && (o.status !== "closed" || o.id === current)).sort((a, b) => a.title.localeCompare(b.title));
}

/** The words that say what a list shows of a candidate's joining day. */
export const joiningText = (c: { stage: Stage; joiningDate: string }) =>
  (c.stage === "offer" || c.stage === "hired") && c.joiningDate ? `Joins ${dayText(c.joiningDate)}` : "";

/**
 * What each write rests on: every field of the record, each note with every field, by record id, and the id of each
 * file. The React keys and the name of a file are not part of it, so two reads of one record match.
 */
function basis(form: CandidateForm | OpeningForm): string {
  const { files, ...head } = form;
  const notes = "notes" in form ? form.notes.map(({ key: _key, ...rest }) => rest) : null;
  return JSON.stringify({ head: { ...head, notes }, files: files.map((f) => f.id) });
}

/**
 * True when the record changed in the store after the page read it. `fresh` is null when the record is gone. The
 * screen reads the record again just before each write, and writes nothing when this is true.
 */
export function changedSince<T extends CandidateForm | OpeningForm>(read: T, fresh: T | null): boolean {
  return !fresh || basis(read) !== basis(fresh);
}

/** A part of the candidate page that holds typed text. */
export type Part = "note" | "offer" | "reject" | "owner";
const PART_WORDS: Record<Part, string> = { note: "the interview note", offer: "the offer", reject: "the reason", owner: "the owner email" };

/** The words that name each typed text that a page drops, or "" when it drops none. */
export function notKept(parts: readonly Part[]): string {
  const names = parts.map((p) => PART_WORDS[p]);
  if (!names.length) return "";
  const list = names.length === 1 ? names[0] : [names.slice(0, -1).join(", "), names[names.length - 1]].join(" and ");
  return [list.charAt(0).toUpperCase(), list.slice(1), " that you typed ", names.length === 1 ? "is" : "are", " not kept."].join("");
}

/** The id of a record that a create answered: `{ id }` or `{ record: { id } }`. */
export function createdId(answer: unknown): string | null {
  const a = answer as { id?: unknown; record?: { id?: unknown } } | null;
  const id = a?.id ?? a?.record?.id;
  return typeof id === "string" && id ? id : null;
}
