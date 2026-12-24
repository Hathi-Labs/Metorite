/**
 * The rules of a support ticket. Pure: no import, no React, no door. The screen and the tests read it.
 *
 * A ticket moves:
 *
 *   new (nobody worked it yet) -> open (a member works it) -> waiting (on the customer) -> solved
 *                                                          <- a reply of the customer opens it again
 *
 * A ticket has one owner, a member of the workspace, or none. It holds the replies to the customer and the
 * notes of the team, in the order they were written. The app sends no mail: a member sends each reply from
 * the mail or the WhatsApp of the team, and records it here.
 *
 * Each time is an ISO text in UTC (`2026-12-21T09:30:00Z`), and `now` is a time in milliseconds, so a test
 * gives the clock.
 */

export type TicketStatus = "new" | "open" | "waiting" | "solved";
export type Priority = "low" | "normal" | "high" | "urgent";
export type Channel = "mail" | "whatsapp" | "phone" | "web";
export type ReplyKind = "customer" | "reply" | "note";

/**
 * Each kind of entry on a ticket. `customer` is a later message of the customer, that a member copies in. `reply`
 * is the answer of the team, that a member sent from the mail or the WhatsApp of the team. `note` is for the team only.
 */
/** `short` names the tab of the reply box, so three tabs fit a phone. */
export const KINDS: readonly { id: ReplyKind; label: string; short: string; verb: string; badge: BadgeTone }[] = [
  { id: "reply", label: "Reply to the customer", short: "Reply", verb: "Add the reply", badge: "default" },
  { id: "note", label: "Note for the team", short: "Note", verb: "Add the note", badge: "secondary" },
  { id: "customer", label: "Message from the customer", short: "Customer wrote", verb: "Add the message", badge: "outline" },
];

export function kindOf(value: unknown) {
  return KINDS.find((k) => k.id === value) ?? KINDS[0];
}

/** A variant of the kit `Badge`. */
export type BadgeTone = "default" | "secondary" | "outline" | "destructive" | "success" | "warning";

/** Each status of a ticket, in the order a ticket moves through them. */
export const STATUSES: readonly { id: TicketStatus; label: string; badge: BadgeTone }[] = [
  { id: "new", label: "New", badge: "warning" },
  { id: "open", label: "Open", badge: "default" },
  { id: "waiting", label: "Waiting", badge: "secondary" },
  { id: "solved", label: "Solved", badge: "success" },
];

/** Each priority, the most pressing first. */
export const PRIORITIES: readonly { id: Priority; label: string; badge: BadgeTone; rank: number }[] = [
  { id: "urgent", label: "Urgent", badge: "destructive", rank: 0 },
  { id: "high", label: "High", badge: "warning", rank: 1 },
  { id: "normal", label: "Normal", badge: "secondary", rank: 2 },
  { id: "low", label: "Low", badge: "outline", rank: 3 },
];

/** Each channel that a customer can write on. */
export const CHANNELS: readonly { id: Channel; label: string }[] = [
  { id: "mail", label: "Mail" },
  { id: "whatsapp", label: "WhatsApp" },
  { id: "phone", label: "Phone" },
  { id: "web", label: "Web form" },
];

/** The status of a stored value. A missing or unknown value reads as new. */
export function statusOf(value: unknown) {
  return STATUSES.find((s) => s.id === value) ?? STATUSES[0];
}

/** The priority of a stored value. A missing or unknown value reads as normal. */
export function priorityOf(value: unknown) {
  return PRIORITIES.find((p) => p.id === value) ?? PRIORITIES[2];
}

/** The channel of a stored value, or null. */
export function channelOf(value: unknown): Channel | null {
  return CHANNELS.find((c) => c.id === value)?.id ?? null;
}

export function channelLabel(value: unknown): string {
  return CHANNELS.find((c) => c.id === value)?.label ?? "No channel";
}

/** True while the ticket still needs work: each status but solved. */
export function isOpenWork(status: TicketStatus): boolean {
  return status !== "solved";
}

/**
 * True when the two are one person: the same email, in any case. It fails closed: an empty email on either
 * side is never a match, so a viewer with no email owns no ticket, and an unowned ticket is nobody's.
 */
export function samePerson(a: string | null | undefined, b: string | null | undefined): boolean {
  const x = (a ?? "").trim().toLowerCase();
  const y = (b ?? "").trim().toLowerCase();
  return !!x && !!y && x === y;
}

/** The time of an ISO text in milliseconds, or null for a missing or bad one. */
export function timeOf(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : null;
}

/** True when the ticket is past its due time and not solved. A ticket with no due time is never overdue. */
export function isOverdue(t: { status: TicketStatus; due: string }, now: number): boolean {
  const due = timeOf(t.due);
  return isOpenWork(t.status) && due !== null && due < now;
}

const HOUR = 3_600_000;
const DAY = 24 * HOUR;

/** A span as a person reads it: "40 min", "3 h", "2 days". */
export function spanText(ms: number): string {
  const abs = Math.abs(ms);
  if (abs < HOUR) return `${Math.max(1, Math.round(abs / 60_000))} min`;
  if (abs < DAY) return `${Math.round(abs / HOUR)} h`;
  const days = Math.round(abs / DAY);
  return `${days} ${days === 1 ? "day" : "days"}`;
}

/** The due time in words: "Due in 3 h", "Overdue by 2 days", "No due time", or "Solved". */
export function dueText(t: { status: TicketStatus; due: string }, now: number): string {
  if (!isOpenWork(t.status)) return "Solved";
  const due = timeOf(t.due);
  if (due === null) return "No due time";
  return due < now ? `Overdue by ${spanText(now - due)}` : `Due in ${spanText(due - now)}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const two = (n: number) => String(n).padStart(2, "0");

/** A time as a person reads it, in local time: "21 Dec 2026, 14:30". Empty for a missing time. */
export function whenText(iso: string | null | undefined): string {
  const t = timeOf(iso);
  if (t === null) return "";
  const d = new Date(t);
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}, ${two(d.getHours())}:${two(d.getMinutes())}`;
}

/** The value of a `datetime-local` box for an ISO time, in local time: `2026-12-21T14:30`. */
export function localInput(iso: string | null | undefined): string {
  const t = timeOf(iso);
  if (t === null) return "";
  const d = new Date(t);
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}

/** The ISO time in UTC of a `datetime-local` value, or "" for an empty or bad one. A second is dropped. */
export function isoOfLocal(local: string): string {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(local)) return "";
  const t = new Date(local.slice(0, 16)).getTime();
  return Number.isFinite(t) ? isoTime(t) : "";
}

/** A time in milliseconds as the store keeps it: UTC to the second, with a final Z. */
export function isoTime(ms: number): string {
  return new Date(Math.floor(ms / 1000) * 1000).toISOString().replace(".000Z", "Z");
}

/** One stored time in the one form of `isoTime`, so two reads of one value match. Empty for none. */
export function sameTime(iso: unknown): string {
  const t = typeof iso === "string" ? timeOf(iso) : null;
  return t === null ? "" : isoTime(t);
}

/**
 * The next number of a year: `TKT-2026-0001`, then one more than the highest number of that year. A number that a
 * person typed in another shape is left out, so it never breaks the count.
 */
export function nextNumber(existing: readonly (string | null | undefined)[], year: number): string {
  const head = `TKT-${year}-`;
  let highest = 0;
  for (const n of existing) {
    if (typeof n !== "string" || !n.startsWith(head)) continue;
    const tail = n.slice(head.length);
    if (/^\d+$/.test(tail)) highest = Math.max(highest, Number(tail));
  }
  return `${head}${String(highest + 1).padStart(4, "0")}`;
}

/** One ticket, as the summary reads it. */
export interface SummaryInput {
  status: TicketStatus;
  due: string;
  owner: string;
  solvedAt: string;
}

/** The tiles of the queue: what is open, what is overdue, what nobody owns, and what was solved in the last 7 days. */
export function summaryOf(rows: readonly SummaryInput[], now: number) {
  const open = rows.filter((r) => isOpenWork(r.status));
  const weekAgo = now - 7 * DAY;
  return {
    open: open.length,
    fresh: open.filter((r) => r.status === "new").length,
    overdue: open.filter((r) => isOverdue(r, now)).length,
    unowned: open.filter((r) => !r.owner.trim()).length,
    waiting: open.filter((r) => r.status === "waiting").length,
    solvedWeek: rows.filter((r) => r.status === "solved" && (timeOf(r.solvedAt) ?? 0) >= weekAgo).length,
  };
}

/** The order of the queue: overdue first, then the nearest due time, then the most pressing, then the newest. */
export function queueOrder(a: { due: string; priority: Priority; number: string }, b: { due: string; priority: Priority; number: string }): number {
  const da = timeOf(a.due) ?? Number.POSITIVE_INFINITY;
  const db = timeOf(b.due) ?? Number.POSITIVE_INFINITY;
  if (da !== db) return da < db ? -1 : 1;
  const pa = priorityOf(a.priority).rank;
  const pb = priorityOf(b.priority).rank;
  if (pa !== pb) return pa - pb;
  return b.number.localeCompare(a.number);
}

/** The form of an email that the store takes (`studio_fields._EMAIL_RE`), in lower case. */
const EMAIL = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$/;

/** A lower-case email, or null when the text is no email that the store takes. */
export function emailOf(text: string): string | null {
  const t = text.trim().toLowerCase();
  return t.length <= 254 && EMAIL.test(t) ? t : null;
}
