/**
 * The rules of the New event window (MEET-2, `calendar_events_reminders.md` §6.1 and §8.5).
 *
 * Pure. `components/NewEventModal.tsx` draws the form and holds the hooks, and this file holds
 * every decision: the start values, the guests, which call the window offers and which one it
 * picks, the words of the button, the clash line and the body that goes to the gateway.
 *
 * **The call.** `callPick` is null while the member has not chosen. The call then follows the
 * guests: ON (the call of the account) with a guest, OFF with none. A pick of the member stays.
 * A pick of Meet or Teams that the account cannot make falls back to the automatic rule.
 *
 * **The words.** Plain: "Send invite to 3 people" with guests, "Save" with none. Never both.
 *
 * Fence (R7): `newEvent.test.ts` beside this file.
 */
import { NEW_MARK } from "@/lib/sendCard";
import { addDateDays, type ExternalView } from "./externalEntries";
import { clockText, wallInputs, zonedToIso } from "@/lib/reminderClock";

import { isPlausibleAddress, type Provider } from "./calendarIds";
import type { CallChoice, MeetingBody, SendOptions } from "./meetingSend";
import { productName } from "@/lib/brand";

export const TITLE_MAX = 200;
export const MAX_GUESTS = 100;
export const DEFAULT_MINUTES = 60;

/** One connected account that can send. */
export interface SendAccount {
  id: string;
  provider: Provider;
  email: string;
}

export interface EventForm {
  title: string;
  date: string;
  start: string;
  end: string;
  allDay: boolean;
  guestsText: string;
  accountId: string | null;
  /** The call that the member chose, or null while the guests decide. */
  callPick: CallChoice | null;
  /** The https link of "My own link". */
  link: string;
  notes: string;
  place: string;
  /** One line that says why the call changed, after a change of account. */
  callNote: string | null;
}

export const CALL_NAME: Record<"meet" | "teams", string> = { meet: "Google Meet", teams: "Microsoft Teams" };
export const PROVIDER_CALL: Record<Provider, "meet" | "teams"> = { google: "meet", outlook: "teams" };
export const PROVIDER_LABEL: Record<Provider, string> = { google: "Google", outlook: "Outlook" };

// ── The start values ─────────────────────────────────────────────────────────

/** A new form. `at` is the wall date and time of a pressed slot. */
export function initialForm(at: { date: string; time: string }, zone: string, accountId: string | null): EventForm {
  const start = zonedToIso(at.date, at.time, zone);
  const end = start ? wallInputs(start.ms + DEFAULT_MINUTES * 60_000, zone) : { date: at.date, time: at.time };
  return {
    title: "",
    date: at.date,
    start: at.time,
    end: end.date === at.date ? end.time : "23:59",
    allDay: false,
    guestsText: "",
    accountId,
    callPick: null,
    link: "",
    notes: "",
    place: "",
    callNote: null,
  };
}

const REMEMBER_KEY = "cc-calendar-send-from";

/** The account that sent last, or null. A broken store gives null. */
export function recallSendFrom(store: Pick<Storage, "getItem"> | null = safeStore()): string | null {
  try {
    return store?.getItem(REMEMBER_KEY) || null;
  } catch {
    return null;
  }
}

export function rememberSendFrom(id: string, store: Pick<Storage, "setItem"> | null = safeStore()): void {
  try {
    store?.setItem(REMEMBER_KEY, id);
  } catch {
    // A full or blocked store: the window picks the first account next time.
  }
}

function safeStore(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/** The account to send from: the remembered one when it still works, else the first. */
export function pickAccount(accounts: readonly SendAccount[], remembered: string | null): string | null {
  return accounts.find((a) => a.id === remembered)?.id ?? accounts[0]?.id ?? null;
}

// ── The guests ───────────────────────────────────────────────────────────────

export interface Guests {
  guests: Array<{ email: string; name?: string }>;
  /** The pieces that are no address. */
  bad: string[];
}

/** Read the guest field: a comma, a semicolon or a new line parts the guests. `Ada <ada@x.com>` is fine. */
export function parseGuests(text: string): Guests {
  const guests: Guests["guests"] = [];
  const bad: string[] = [];
  const seen = new Set<string>();
  for (const raw of text.split(/[,;\n]+/)) {
    const piece = raw.trim();
    if (!piece) continue;
    const named = /^(.*?)\s*<([^<>]+)>$/.exec(piece);
    const email = (named ? named[2] : piece).trim().toLowerCase();
    if (!isPlausibleAddress(email)) {
      bad.push(piece);
      continue;
    }
    if (seen.has(email)) continue;
    seen.add(email);
    const name = named?.[1].replace(/^"|"$/g, "").trim();
    guests.push(name ? { email, name } : { email });
  }
  return { guests, bad };
}

/** The mark of an address that no lookup knew: the one of the email card. */
export function newAddressMark(email: string, known: ReadonlySet<string>): string | null {
  return known.has(email.toLowerCase()) ? null : NEW_MARK;
}

// ── The call ─────────────────────────────────────────────────────────────────

export interface CallOption {
  value: CallChoice;
  label: string;
  /** Off, with the reason. */
  disabled?: boolean;
  reason?: string;
}

/** What the account can offer. With no answer yet (`options` null) the call of the provider is off. */
export function callOptions(provider: Provider | null, options: SendOptions | null): CallOption[] {
  const out: CallOption[] = [];
  if (provider) {
    const kind = PROVIDER_CALL[provider];
    const can = !!options?.calls.includes(kind);
    const reason = can
      ? undefined
      : provider === "google"
        ? `${productName()} may not send invites from this Google account yet.`
        : options?.noTeams
          ? "Your Outlook calendar does not allow Teams calls."
          : "This account cannot make a Teams call.";
    out.push({ value: kind, label: CALL_NAME[kind], ...(can ? {} : { disabled: true, reason }) });
  }
  out.push({ value: "link", label: "My own link" }, { value: "none", label: "No call" });
  return out;
}

/** The call that the window uses: the pick, or the automatic one. */
export function effectiveCall(form: EventForm, provider: Provider | null, options: SendOptions | null): CallChoice {
  const guests = parseGuests(form.guestsText).guests.length;
  const available = (kind: "meet" | "teams") => !!options?.calls.includes(kind) && !!provider && PROVIDER_CALL[provider] === kind;
  const auto: CallChoice = guests > 0 && provider && available(PROVIDER_CALL[provider]) ? PROVIDER_CALL[provider] : "none";
  const pick = form.callPick;
  if (pick === null) return auto;
  if ((pick === "meet" || pick === "teams") && !available(pick)) return auto;
  return pick;
}

/** The form after the member changes the account. It says so when the call changes. */
export function chooseAccount(
  form: EventForm,
  accounts: readonly SendAccount[],
  id: string,
  provider: Provider | null,
  options: SendOptions | null,
): EventForm {
  const next = accounts.find((a) => a.id === id);
  if (!next) return form;
  const before = effectiveCall(form, provider, options);
  const changed = before === "meet" || before === "teams";
  const sameProvider = accounts.find((a) => a.id === form.accountId)?.provider === next.provider;
  const note = changed && !sameProvider
    ? `The call is now ${CALL_NAME[PROVIDER_CALL[next.provider]]}, to match ${next.email}.`
    : null;
  // A pick of the old provider's call no longer fits. A pick of a link or of no call stays.
  const keep = form.callPick === "link" || form.callPick === "none" ? form.callPick : null;
  return { ...form, accountId: id, callPick: sameProvider ? form.callPick : keep, callNote: note };
}

// ── The button ───────────────────────────────────────────────────────────────

/** "Send invite to 3 people" with guests, "Save" with none. Never both. */
export function submitLabel(guestCount: number): string {
  if (guestCount <= 0) return "Save";
  return guestCount === 1 ? "Send invite to 1 person" : `Send invite to ${guestCount} people`;
}

// ── The clash ────────────────────────────────────────────────────────────────

/** One line when the time meets an event of my own calendar: "You have Standup at 14:30." */
export function clashLine(views: readonly ExternalView[], startMs: number, endMs: number, zone: string): string | null {
  const end = Math.max(endMs, startMs + 1);
  const hits = views
    .filter((v) => !v.allDay && !v.free && !v.declined && !v.cancelled && v.startMs < end && startMs < Math.max(v.endMs, v.startMs + 1))
    .sort((a, b) => a.startMs - b.startMs);
  if (hits.length === 0) return null;
  const first = `You have ${hits[0].title} at ${clockText(hits[0].startMs, zone)}`;
  return hits.length === 1 ? `${first}.` : `${first} and ${hits.length - 1} more.`;
}

// ── The check and the body ───────────────────────────────────────────────────

export interface EventErrors {
  title?: string;
  when?: string;
  guests?: string;
  link?: string;
}

export interface MeetingPart {
  /** The window offers Guests, Call and Send from. */
  available: boolean;
  provider: Provider | null;
  options: SendOptions | null;
}

export interface EventCheck {
  errors: EventErrors;
  body: MeetingBody | null;
  guestCount: number;
}

/** The start and the end of the form as instants, or null while a field is wrong. */
export function whenOf(form: EventForm, zone: string): { startMs: number; endMs: number } | null {
  if (form.allDay) return null;
  const s = zonedToIso(form.date, form.start, zone);
  const e = zonedToIso(form.date, form.end, zone);
  return s && e ? { startMs: s.ms, endMs: e.ms } : null;
}

const HTTPS = /^https:\/\/[^\s/]+\.[^\s/]+\S*$/i;

export function checkEvent(form: EventForm, zone: string, meeting: MeetingPart): EventCheck {
  const errors: EventErrors = {};
  const title = form.title.trim();
  if (!title) errors.title = "Add a title.";
  else if (title.length > TITLE_MAX) errors.title = `Keep the title under ${TITLE_MAX} characters.`;
  const parsed = meeting.available ? parseGuests(form.guestsText) : { guests: [], bad: [] };
  if (parsed.bad.length) errors.guests = `This is not an address: ${parsed.bad[0]}`;
  else if (parsed.guests.length > MAX_GUESTS) errors.guests = `Invite at most ${MAX_GUESTS} people.`;
  const body: MeetingBody = { title, tz: zone };
  if (form.allDay) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(form.date)) errors.when = "Pick a date.";
    else {
      body.start_date = form.date;
      body.end_date = addDateDays(form.date, 1);
    }
  } else {
    const s = zonedToIso(form.date, form.start, zone);
    const e = zonedToIso(form.date, form.end, zone);
    if (!s || !e) errors.when = "Pick a date, a start and an end.";
    else if (e.ms <= s.ms) errors.when = "The end must be after the start.";
    else {
      body.starts_at = s.iso;
      body.ends_at = e.iso;
    }
  }
  const notes = form.notes.trim();
  const place = form.place.trim();
  if (notes) body.notes = notes;
  if (place) body.location = place;
  let guestCount = 0;
  if (meeting.available && form.accountId) {
    const call = effectiveCall(form, meeting.provider, meeting.options);
    guestCount = parsed.guests.length;
    if (call === "link") {
      if (!HTTPS.test(form.link.trim())) errors.link = "Paste the link of your call. It starts with https://";
      else body.conference_url = form.link.trim();
    }
    if (guestCount > 0 || call !== "none") {
      body.connection_id = form.accountId;
      body.call = call;
      if (guestCount > 0) body.guests = parsed.guests;
    }
  }
  const failed = Object.keys(errors).length > 0;
  return { errors, body: failed ? null : body, guestCount };
}
