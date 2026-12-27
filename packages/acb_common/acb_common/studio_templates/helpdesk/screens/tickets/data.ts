/**
 * The data of the support desk: the rows of the door, the form of the editor, and the one write of each action.
 * Pure: it imports only `./desk`. The screen passes the door, and the tests pass plain rows.
 *
 * A ticket is one record of `ticket`. Its replies and notes are records of `ticket_reply`. The lines field
 * `replies` of `ticket` lets ONE write save the ticket and a new reply together, all or none. Its files are the
 * `many` file field `files` of the ticket. A screen write waits for the member to approve it, one card for each
 * write, so one save is one card, and each one-step change of the owner, the priority or the status is one card.
 *
 * Each update names `files`, also with no change. The platform then keeps the time of the ticket that the card
 * read, and refuses the write when the ticket changed before Approve (`record_changed`).
 *
 * Each new reply names its `slot`: the ticket and the place of the reply. The store holds one reply for each slot, so
 * a reply whose answer was lost and its second try never both land.
 */
import {
  channelOf, emailOf, isoTime, kindOf, nextNumber, priorityOf, samePerson, sameTime, statusOf,
  type Channel, type Priority, type ReplyKind, type TicketStatus,
} from "./desk";

/** The most files of one ticket: a `many` file field holds at most 20 files. */
export const MAX_FILES = 20;
/** The most characters of a subject, a customer name and other short text. */
export const MAX_SHORT = 200;
/** The most characters of a reply, a note or the question of the customer: the store keeps 20,000 in a long text. */
export const MAX_LONG = 20_000;

/** One reply, one note, or one message of the customer, on the page of a ticket. */
export interface ReplyForm {
  /** A key for React that stays the same between two renders. */
  key: string;
  /** The record id. A reply of this page that is not saved yet has none. */
  id?: string;
  kind: ReplyKind;
  body: string;
  author: string;
  authorEmail: string;
  writtenAt: string;
  /** Its place in the ticket, from 1. */
  position: number;
}

/**
 * One file of a ticket. A saved file has its id only: its name shows when the page opens the file. A file that the
 * member picked on this page also has its name, its type and its size. `id` is null for a pick in the draft
 * preview, which uploads nothing, so a save never writes it.
 */
export interface FileItem {
  key: string;
  id: string | null;
  name: string;
  mime: string;
  size: number;
}

/** One ticket in the editor and on its page. */
export interface TicketForm {
  id?: string;
  number: string;
  subject: string;
  customer: string;
  contactEmail: string;
  channel: Channel | "";
  priority: Priority;
  /** The lower-case email of the owner, a member, or "" for nobody. */
  owner: string;
  ownerName: string;
  /** The due time, an ISO text in UTC, or "". */
  due: string;
  status: TicketStatus;
  description: string;
  openedBy: string;
  openedByEmail: string;
  openedAt: string;
  solvedAt: string;
  /** The count of replies as the store keeps it. A reply writes it, so the stale check compares it. */
  storedReplyCount: number;
  lastReplyAt: string;
  replies: ReplyForm[];
  files: FileItem[];
}

/** One ticket in a list: the fields of the record, with its stored count of replies. */
export interface TicketRow {
  id: string;
  number: string;
  subject: string;
  customer: string;
  contactEmail: string;
  channel: Channel | "";
  priority: Priority;
  owner: string;
  ownerName: string;
  due: string;
  status: TicketStatus;
  openedAt: string;
  solvedAt: string;
  replyCount: number;
  lastReplyAt: string;
  /** True for a sample of the first open. It is never saved. */
  sample?: boolean;
}

const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const countOf = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const statusText = (v: unknown): TicketStatus => statusOf(v).id;
const replyKind = (v: unknown): ReplyKind => kindOf(v).id;

/** The file ids of a stored value of `files`: a list of `{ id }`. */
export function fileIds(value: unknown): string[] {
  const list = Array.isArray(value) ? value : value ? [value] : [];
  return list.map((v) => (v && typeof v === "object" ? (v as { id?: unknown }).id : null)).filter((id): id is string => typeof id === "string" && !!id);
}

let seq = 0;
/** A new key for a reply or a file of the page. */
export function newKey(): string {
  seq += 1;
  return `k-${seq}`;
}

export function ticketRowOf(row: Record<string, unknown>): TicketRow {
  return {
    id: str(row.id),
    number: str(row.number),
    subject: str(row.subject),
    customer: str(row.customer),
    contactEmail: str(row.contact_email),
    channel: channelOf(row.channel) ?? "",
    priority: priorityOf(row.priority).id,
    owner: str(row.owner).toLowerCase(),
    ownerName: str(row.owner_name),
    due: sameTime(row.due),
    status: statusText(row.status),
    openedAt: sameTime(row.opened_at),
    solvedAt: sameTime(row.solved_at),
    replyCount: countOf(row.reply_count),
    lastReplyAt: sameTime(row.last_reply_at),
  };
}

const byPosition = (a: Record<string, unknown>, b: Record<string, unknown>) => (Number(a.position) || 0) - (Number(b.position) || 0);

/** The replies of one ticket, in the order they were written. */
export function repliesOf(rows: readonly Record<string, unknown>[]): ReplyForm[] {
  return [...rows].sort(byPosition).map((row) => ({
    key: newKey(),
    id: str(row.id) || undefined,
    kind: replyKind(row.kind),
    body: str(row.body),
    author: str(row.author),
    authorEmail: str(row.author_email),
    writtenAt: sameTime(row.written_at),
    position: Math.max(0, Math.floor(Number(row.position) || 0)),
  }));
}

/** The saved files of a ticket, from the stored value of `files`. */
export function filesOf(value: unknown): FileItem[] {
  return fileIds(value).map((id) => ({ key: newKey(), id, name: "", mime: "", size: 0 }));
}

export function ticketFormOf(row: Record<string, unknown>, replies: ReplyForm[]): TicketForm {
  const r = ticketRowOf(row);
  return {
    id: r.id || undefined,
    number: r.number, subject: r.subject, customer: r.customer, contactEmail: r.contactEmail, channel: r.channel, priority: r.priority,
    owner: r.owner, ownerName: r.ownerName, due: r.due, status: r.status,
    description: str(row.description),
    openedBy: str(row.opened_by),
    openedByEmail: str(row.opened_by_email),
    openedAt: r.openedAt, solvedAt: r.solvedAt,
    storedReplyCount: r.replyCount, lastReplyAt: r.lastReplyAt,
    replies,
    files: filesOf(row.files),
  };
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

/** A new ticket: the next number of the year, owned by the member, due in one day. */
export function newTicket(existing: readonly string[], now: number, me: Viewer | null): TicketForm {
  const email = viewerEmail(me);
  const year = new Date(now).getFullYear();
  return {
    number: nextNumber(existing, year),
    subject: "", customer: "", contactEmail: "", channel: "mail", priority: "normal",
    owner: email, ownerName: email ? me?.name || email : "",
    due: isoTime(Math.ceil((now + 24 * 3_600_000) / 3_600_000) * 3_600_000),
    status: "new", description: "",
    openedBy: me?.name || email, openedByEmail: email, openedAt: "", solvedAt: "",
    storedReplyCount: 0, lastReplyAt: "", replies: [], files: [],
  };
}

/** What stops the ticket from being saved: a field key to its words. Empty means it can go. */
export function formProblems(form: TicketForm): Record<string, string> {
  const out: Record<string, string> = {};
  if (!form.subject.trim()) out.subject = "Give the ticket a short subject, such as Invoice shows the wrong GST number.";
  else if (form.subject.trim().length > MAX_SHORT) out.subject = `Keep the subject under ${MAX_SHORT} characters.`;
  if (!form.customer.trim()) out.customer = "Enter the customer, a company or a person.";
  else if (form.customer.trim().length > MAX_SHORT) out.customer = `Keep the customer under ${MAX_SHORT} characters.`;
  if (form.contactEmail.trim() && !emailOf(form.contactEmail)) out.contactEmail = "Enter an email such as name@company.in, or leave it empty.";
  if (!form.channel) out.channel = "Choose the channel that the customer wrote on.";
  if (!form.number.trim()) out.number = "Give the ticket a number.";
  if (form.description.length > MAX_LONG) out.description = `Keep it under ${MAX_LONG} characters. Add the rest as a note.`;
  return out;
}

/** What stops a reply or a note: the text. Null when it can go. */
export function replyProblem(body: string): string | null {
  if (body.trim().length < 2) return "Write the text first.";
  if (body.length > MAX_LONG) return `Keep it under ${MAX_LONG} characters. Split it in two.`;
  return null;
}

const orNull = (s: string): string | null => (s.trim() ? s.trim() : null);
const noNulls = (d: Record<string, unknown>) => Object.fromEntries(Object.entries(d).filter(([, v]) => v !== null));

/** The value of `files` that a write sends: each file with an id, once. A pick of the preview has no id, so it stays out. */
export function filesValue(files: readonly FileItem[]): { id: string }[] {
  return [...new Set(files.flatMap((f) => f.id ?? []))].map((id) => ({ id }));
}

export interface Plan {
  /** `object:ticket.create` or `object:ticket.update`. */
  action: string;
  args: Record<string, unknown>;
}

/**
 * The one write of the editor. A create writes the ticket, new, with the member who opened it and when. An update
 * writes each field of the editor and names `files`. Neither writes the status: a status change is one step of
 * its own, so a save never writes over the status with an old value.
 */
export function savePlan(form: TicketForm, now: number): Plan {
  const data: Record<string, unknown> = {
    number: form.number.trim(),
    subject: form.subject.trim(),
    customer: form.customer.trim(),
    contact_email: emailOf(form.contactEmail),
    channel: form.channel || null,
    priority: form.priority,
    due: form.due || null,
    description: orNull(form.description),
  };
  if (!form.id) {
    // A create leaves out each empty value, so the store keeps no null.
    return {
      action: "object:ticket.create",
      args: {
        data: noNulls({
          ...data, status: "new", owner: form.owner || null, owner_name: form.owner ? orNull(form.ownerName) : null,
          opened_by: orNull(form.openedBy), opened_by_email: orNull(form.openedByEmail), opened_at: isoTime(now), reply_count: 0,
        }),
      },
    };
  }
  return { action: "object:ticket.update", args: { id: form.id, data: { ...data, files: filesValue(form.files) } } };
}

/** One member who can own a ticket. */
export interface Person {
  email: string;
  name: string;
}

/** The one write of a change of owner, or null when nothing changes. `to` null takes the owner off. */
export function ownerPlan(form: TicketForm, to: Person | null): Plan | null {
  const email = to ? emailOf(to.email) : null;
  if (!form.id || (to && !email)) return null;
  if ((email ?? "") === form.owner) return null;
  return {
    action: "object:ticket.update",
    args: { id: form.id, data: { owner: email, owner_name: email ? orNull(to?.name ?? "") ?? email : null, files: filesValue(form.files) } },
  };
}

/** The one write of a change of priority, or null when nothing changes. */
export function priorityPlan(form: TicketForm, to: Priority): Plan | null {
  if (!form.id || to === form.priority) return null;
  return { action: "object:ticket.update", args: { id: form.id, data: { priority: to, files: filesValue(form.files) } } };
}

/** The one write of a change of status, or null when nothing changes. Solved keeps the time, and a reopen clears it. */
export function statusPlan(form: TicketForm, to: TicketStatus, now: number): Plan | null {
  if (!form.id || to === form.status) return null;
  return {
    action: "object:ticket.update",
    args: { id: form.id, data: { status: to, solved_at: to === "solved" ? isoTime(now) : null, files: filesValue(form.files) } },
  };
}

/**
 * The status after one new entry. A reply to a new ticket opens it. A message of the customer opens a ticket that
 * waits on the customer, or that was solved. A note changes nothing.
 */
export function statusAfter(status: TicketStatus, kind: ReplyKind): TicketStatus {
  if (kind === "reply" && status === "new") return "open";
  if (kind === "customer" && (status === "waiting" || status === "solved")) return "open";
  return status;
}

/** Who writes the reply, and when. The name and the email come from the session. */
export interface Author {
  name: string;
  email: string;
  now: number;
}

/** The place of the next reply. It goes past the last place and the stored count, so a reply that this page cannot read keeps its place. */
export function nextPlace(form: TicketForm): number {
  return Math.max(form.storedReplyCount, form.replies.length, ...form.replies.map((r) => r.position)) + 1;
}

/**
 * The one write of a new reply, a note or a message of the customer: the reply as a new line, the count of
 * replies, the time of the last one, the files with the new ones, and the status only when it changes.
 * Null when the text is not ready, or when the session gives no email.
 */
export function replyPlan(form: TicketForm, kind: ReplyKind, body: string, by: Author, added: readonly FileItem[] = []): Plan | null {
  if (!form.id || replyProblem(body) || !viewerEmail(by)) return null;
  const files = [...form.files, ...added];
  if (filesValue(files).length > MAX_FILES) return null;
  const at = isoTime(by.now);
  const position = nextPlace(form);
  const data: Record<string, unknown> = {
    replies: [{ data: { kind, body: body.trim(), author: orNull(by.name) ?? viewerEmail(by), author_email: viewerEmail(by), written_at: at, position, slot: [form.id, position].join(":") } }],
    reply_count: position,
    last_reply_at: at,
    files: filesValue(files),
  };
  const next = statusAfter(form.status, kind);
  if (next !== form.status) {
    data.status = next;
    data.solved_at = null;
  }
  return { action: "object:ticket.update", args: { id: form.id, data } };
}

/** The reply that `plan` sent, or null for another change of the ticket. */
function lineIn(plan: Plan): Record<string, unknown> | null {
  const [line] = ((plan.args.data as Record<string, unknown>).replies ?? []) as { data: Record<string, unknown> }[];
  return line?.data ?? null;
}

/** True when the ticket holds the reply that `plan` sent: the same place, writer, time and text. */
export function holdsReply(form: TicketForm, plan: Plan): boolean {
  const line = lineIn(plan);
  return !!line && form.replies.some((r) => r.position === line.position && r.authorEmail === line.author_email
    && r.writtenAt === sameTime(line.written_at) && r.body === line.body);
}

/**
 * Sort the tries of a reply whose answer was lost by a fresh read of the ticket. `landed`: one of them is stored. `left`:
 * the tries that can still land, because their place is free. Each try has its own time, so the page keeps every one.
 */
export function settleReplies(form: TicketForm, tries: readonly Plan[]): { landed: boolean; left: Plan[] } {
  const next = nextPlace(form);
  return { landed: tries.some((plan) => holdsReply(form, plan)), left: tries.filter((plan) => Number(lineIn(plan)?.position) >= next) };
}

/**
 * True when `after` holds an entry of this member that `before` did not. A page that was loaded again does not know the
 * tries of before, so it only tells the member to look: the entry can also come from another tab.
 */
export function ownSince(before: TicketForm, after: TicketForm, email: string): boolean {
  const seen = new Set(before.replies.map((r) => r.id));
  return !!email && after.replies.some((r) => r.authorEmail === email && !seen.has(r.id));
}

/** True when the store refused a reply because its place is taken. The words are the message of the rule in the manifest. */
export function placeTaken(message: string | undefined): boolean {
  return /at the same time/i.test(message ?? "");
}

/**
 * The members that the owner box offers: the viewer first, then each member who owns a real ticket of the list, by
 * name. A sample row is left out. A viewer with no email is not offered, because the store takes only an email of a member.
 */
export function ownerChoices(rows: readonly { owner: string; ownerName: string; sample?: boolean }[], me: Viewer | null): Person[] {
  const out = new Map<string, Person>();
  const mine = viewerEmail(me);
  if (mine) out.set(mine, { email: mine, name: me?.name || mine });
  // A sample names a made-up person, so its owner is never offered: a save would write that person as a real owner.
  const rest = rows.filter((r) => r.owner && !r.sample && !out.has(r.owner)).map((r) => ({ email: r.owner, name: r.ownerName || r.owner }));
  rest.sort((a, b) => a.name.localeCompare(b.name));
  for (const p of rest) if (!out.has(p.email)) out.set(p.email, p);
  return [...out.values()];
}

/** True when the viewer owns the ticket. It fails closed: a viewer with no email owns nothing. */
export function isMine(t: { owner: string }, me: Viewer | null): boolean {
  return samePerson(t.owner, viewerEmail(me));
}

/** The row of a form, for the list and the summary. */
export function rowOf(form: TicketForm, sample = false): TicketRow {
  return {
    id: form.id ?? "", number: form.number, subject: form.subject, customer: form.customer, contactEmail: form.contactEmail,
    channel: form.channel, priority: form.priority, owner: form.owner, ownerName: form.ownerName, due: form.due, status: form.status,
    openedAt: form.openedAt, solvedAt: form.solvedAt, replyCount: form.replies.length, lastReplyAt: form.lastReplyAt,
    ...(sample ? { sample } : {}),
  };
}

/**
 * What each write rests on: every field of the ticket, its stored count of replies, each reply with every field,
 * by record id, and the id of each file. A write names the files, and the editor writes each head field, so a
 * change to any of them makes the read stale. The React keys and the name of a file are not part of it, so two
 * reads of one record match.
 */
function basis(form: TicketForm): string {
  const { replies, files, ...head } = form;
  return JSON.stringify({
    head: { ...head, owner: head.owner.toLowerCase(), contactEmail: head.contactEmail.toLowerCase() },
    replies: replies.map(({ key: _key, ...rest }) => rest),
    files: files.map((f) => f.id),
  });
}

/**
 * True when the ticket changed in the store after the page read it: a field, the owner, the priority, the status, a
 * reply or the files. Another member did it, or a write of this page whose answer was lost. `fresh` is null when the ticket is gone. The
 * screen reads the ticket again just before each write, and writes nothing when this is true.
 */
export function changedSince(read: TicketForm, fresh: TicketForm | null): boolean {
  return !fresh || basis(read) !== basis(fresh);
}

/** The id of a record that a create answered: `{ id }` or `{ record: { id } }`. */
export function createdId(answer: unknown): string | null {
  const a = answer as { id?: unknown; record?: { id?: unknown } } | null;
  const id = a?.id ?? a?.record?.id;
  return typeof id === "string" && id ? id : null;
}
