/**
 * The rules of a change or a cancel of a meeting that Metorite sent (MEET-3,
 * `calendar_events_reminders.md` §8.5 rules 13 to 21).
 *
 * Pure. The window, the sheet and the grid draw these words, and the server sends the mail.
 *
 * **Who gets mail.** The number counts the guests before and after the change, each once. A
 * removed guest gets the cancel, and a new guest gets the invite, so both count.
 *
 * **The words.** A change of the time only asks "Tell 3 people about the new time?". Any other
 * change asks "Tell 3 people about the change?". The buttons are "Send update" and "Keep as it
 * was". A cancel says "Cancel and tell 3 people".
 *
 * **The body.** A change sends only the fields that changed. `guests` goes only when the set of
 * addresses changed, and it is then the whole new list (rule 13).
 *
 * Fence (R7): `meetingChange.test.ts` beside this file.
 */
import { wallInputs, zonedToIso } from "@/lib/reminderClock";

import { addDateDays, type ExternalView } from "./externalEntries";
import { parseGuests, type EventForm } from "./newEvent";

export const SEND_UPDATE = "Send update";
export const KEEP_AS_IT_WAS = "Keep as it was";
/** The drag type of a meeting block on the grid. A task and a reminder have their own. */
export const MEETING_DRAG_TYPE = "application/x-cc-meeting";

/** The fields of a change, as the gateway takes them (`PATCH /tasks/calendar/entries/{id}`). */
export interface MeetingPatch {
  title?: string;
  starts_at?: string;
  ends_at?: string;
  start_date?: string;
  end_date?: string;
  tz?: string;
  notes?: string | null;
  location?: string | null;
  conference_url?: string;
  guests?: Array<{ email: string; name?: string }>;
}

/** The people who get mail: the guests before and after, each once. */
export function peopleToTell(before: readonly string[], after: readonly string[]): number {
  const all = new Set<string>();
  for (const e of [...before, ...after]) {
    const clean = e.trim().toLowerCase();
    if (clean) all.add(clean);
  }
  return all.size;
}

export function peopleText(n: number): string {
  return n === 1 ? "1 person" : `${n} people`;
}

/** The button of the change window. With nobody to tell, the change still goes to the calendar. */
export function updateLabel(n: number): string {
  return n > 0 ? `Send update to ${peopleText(n)}` : "Save the change";
}

/** The question of the confirm. */
export function changeQuestion(n: number, timeOnly: boolean): string {
  const what = timeOnly ? "the new time" : "the change";
  return n > 0 ? `Tell ${peopleText(n)} about ${what}?` : `Save ${what} in your calendar?`;
}

/** The confirm button of a cancel. */
export function cancelLabel(n: number): string {
  return n > 0 ? `Cancel and tell ${peopleText(n)}` : "Cancel the meeting";
}

/** The body of the cancel confirm. It says what really happens. */
export function cancelBody(n: number, sendFrom: string | null): string {
  const from = sendFrom ? ` from ${sendFrom}` : "";
  return n > 0
    ? `Your calendar sends the cancel to ${peopleText(n)}${from}, and the meeting leaves your calendar.`
    : "The meeting leaves your calendar.";
}

/** The words of the account and the call, as plain text in the change window. */
export function sendFromLine(view: ExternalView): string {
  return view.meeting?.sendFrom ? `Sent from ${view.meeting.sendFrom}` : "Sent from your calendar account";
}

const CALL_LINE: Record<string, string> = { meet: "Google Meet", teams: "Microsoft Teams", link: "Your own link" };

export function callLine(view: ExternalView): string {
  const call = view.meeting?.call;
  return `Call: ${call ? CALL_LINE[call] : "No call"}`;
}

/** The change window starts with the values of the meeting. */
export function formFromView(view: ExternalView, zone: string): EventForm {
  const guests = view.meeting?.guests ?? [];
  const base = {
    title: view.title,
    guestsText: guests.join(", "),
    accountId: null,
    callPick: view.meeting?.call ?? "none",
    link: view.meeting?.call === "link" ? view.conferenceUrl ?? "" : "",
    notes: view.notes ?? "",
    place: view.location ?? "",
    callNote: null,
  } as const;
  if (view.allDay) {
    return { ...base, date: view.startDate, start: "09:00", end: "10:00", allDay: true };
  }
  const start = wallInputs(view.startMs, zone);
  const end = wallInputs(view.endMs, zone);
  return {
    ...base,
    date: start.date,
    start: start.time,
    // A meeting that ends on a later day keeps its length: the form holds one date.
    end: end.date === start.date ? end.time : "23:59",
    allDay: false,
  };
}

function guestSet(text: string): string[] {
  return parseGuests(text)
    .guests.map((g) => g.email)
    .sort();
}

/** The body of the change, or null when nothing changed or a field is wrong. */
export function patchOf(before: EventForm, after: EventForm, zone: string): MeetingPatch | null {
  const patch: MeetingPatch = {};
  if (after.title.trim() !== before.title.trim()) patch.title = after.title.trim();
  const when = (f: EventForm) => `${f.allDay}|${f.date}|${f.allDay ? "" : `${f.start}|${f.end}`}`;
  if (when(after) !== when(before)) {
    if (after.allDay) {
      patch.start_date = after.date;
      patch.end_date = addDateDays(after.date, 1);
    } else {
      const s = zonedToIso(after.date, after.start, zone);
      const e = zonedToIso(after.date, after.end, zone);
      if (!s || !e || e.ms <= s.ms) return null;
      patch.starts_at = s.iso;
      patch.ends_at = e.iso;
    }
    patch.tz = zone;
  }
  if (after.notes.trim() !== before.notes.trim()) patch.notes = after.notes.trim() || null;
  if (after.place.trim() !== before.place.trim()) patch.location = after.place.trim() || null;
  if (after.callPick === "link" && after.link.trim() !== before.link.trim()) patch.conference_url = after.link.trim();
  const was = guestSet(before.guestsText);
  const now = guestSet(after.guestsText);
  if (was.join(",") !== now.join(",")) patch.guests = parseGuests(after.guestsText).guests;
  return Object.keys(patch).length > 0 ? patch : null;
}

const TIME_KEYS = new Set(["starts_at", "ends_at", "start_date", "end_date", "tz"]);

/** True when the change moves the meeting and changes nothing else. */
export function isTimeOnly(patch: MeetingPatch): boolean {
  const keys = Object.keys(patch);
  return keys.length > 0 && keys.every((k) => TIME_KEYS.has(k));
}

/** The guests after a change: the new list when the change names one, else the old one. */
export function guestsAfter(view: ExternalView, patch: MeetingPatch | null): string[] {
  return patch?.guests ? patch.guests.map((g) => g.email) : [...(view.meeting?.guests ?? [])];
}

/** A drag on the grid: the same length, at a new start. */
export function movePatch(view: ExternalView, startMs: number, startIso: string, zone: string): MeetingPatch | null {
  if (view.allDay || startMs === view.startMs) return null;
  const length = Math.max(0, view.endMs - view.startMs);
  return { starts_at: startIso, ends_at: new Date(startMs + length).toISOString(), tz: zone };
}

/** The view as the grid draws it while the confirm of a drag waits, and after the send. */
export function movedView(view: ExternalView, patch: MeetingPatch): ExternalView {
  if (!patch.starts_at || !patch.ends_at) return view;
  return { ...view, startMs: Date.parse(patch.starts_at), endMs: Date.parse(patch.ends_at) };
}

/** The codes of a send that failed before any request: the provider holds no meeting. */
const NOTHING_SENT = new Set(["needs_permission", "not_connected", "not_configured", "no_teams"]);

/**
 * True when the member may change this meeting from Metorite: it went, or the provider's
 * change won. A send in flight finds a change at its write-back, but the window waits for it.
 */
export function canChange(view: ExternalView): boolean {
  const m = view.meeting;
  if (!m || view.cancelled) return false;
  return m.state === "sent" || (m.state === "failed" && m.error === "changed_at_provider");
}

/**
 * True when a cancel tells the guests: the meeting reached the provider. The
 * server makes the same check: a NOTHING_SENT failure of a meeting with a
 * provider id (`atProvider`) still sends its cancel.
 */
export function canCancel(view: ExternalView): boolean {
  const m = view.meeting;
  if (!m || view.cancelled) return false;
  if (m.state === "sent" || m.atProvider === true) return m.state !== "pending";
  return m.state === "failed" && !NOTHING_SENT.has(m.error ?? "");
}

/** The words of one confirm, for `ConfirmDialog`. */
export interface ConfirmWords {
  title: string;
  subject: string;
  body: string;
  confirmLabel: string;
  cancelLabel: string;
}

/** The confirm of a change: the window's Send and a drag on the grid ask the same. */
export function changeConfirm(view: ExternalView, patch: MeetingPatch): ConfirmWords {
  const n = peopleToTell(view.meeting?.guests ?? [], guestsAfter(view, patch));
  const from = view.meeting?.sendFrom;
  return {
    title: changeQuestion(n, isTimeOnly(patch)),
    subject: patch.title ?? view.title,
    body:
      n > 0
        ? `Your calendar sends the update${from ? ` from ${from}` : ""}. A guest you removed gets a cancel.`
        : "The change goes to your calendar. Nobody gets mail.",
    confirmLabel: SEND_UPDATE,
    cancelLabel: KEEP_AS_IT_WAS,
  };
}

/** The confirm of a cancel. */
export function cancelConfirm(view: ExternalView): ConfirmWords {
  const n = peopleToTell(view.meeting?.guests ?? [], []);
  return {
    title: "Cancel this meeting?",
    subject: view.title,
    body: cancelBody(n, view.meeting?.sendFrom ?? null),
    confirmLabel: cancelLabel(n),
    cancelLabel: KEEP_AS_IT_WAS,
  };
}
