/**
 * The wire of a meeting that Metorite sends (MEET-2, `calendar_events_reminders.md` §8.5).
 *
 * Three calls and the words of each failure. The browser calls the gateway through the
 * `/api/tasks/...` proxy, as `answerMeeting.ts` does. The send flag is a gateway flag
 * (`CALENDAR_SEND_INVITES_ORGS`). A 404 on `send-options` means it is off, so the window then
 * draws no Guests, Call or Send-from part, and Save makes a plain event.
 *
 * ⚠️ An invite reaches a real person. This file never repeats a create. A create whose result is
 * not known says so, and the member checks the calendar. "Try again" calls the route made for it.
 *
 * Fence (R7): `meetingSend.test.ts` beside this file.
 */
import { isConnectionId } from "./calendarIds";
import type { CallKind, InviteState } from "./externalEntries";
import { productName } from "@/lib/brand";

export type CallChoice = CallKind | "none";

export interface SendOptions {
  provider: "google" | "outlook" | null;
  status: string;
  /** `meet` for a Google account, `teams` for an Outlook one that may make a Teams call. */
  calls: Array<"meet" | "teams">;
  /** A Google grant without the send scope. One press connects again. */
  needsPermission: boolean;
  /** An Outlook calendar that allows no Teams call. */
  noTeams: boolean;
}

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** The options of the wire, or null when the body is not one. */
export function parseSendOptions(body: unknown): SendOptions | null {
  if (!isObject(body)) return null;
  const calls = Array.isArray(body.calls) ? body.calls.filter((c): c is "meet" | "teams" => c === "meet" || c === "teams") : [];
  return {
    provider: body.provider === "google" || body.provider === "outlook" ? body.provider : null,
    status: typeof body.status === "string" ? body.status : "connected",
    calls,
    needsPermission: body.needs_permission === true,
    noTeams: body.no_teams === true,
  };
}

/**
 * What an account can send. A 404 gives null: the send flag is off, or the account is not mine.
 * Any other failure throws, so the cache keeps the last good answer.
 */
export async function getSendOptions(connectionId: string, fetchImpl: typeof fetch = fetch): Promise<SendOptions | null> {
  if (!isConnectionId(connectionId)) return null;
  const res = await fetchImpl(`/api/tasks/calendar/connections/${connectionId}/send-options`, { cache: "no-store" });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Send options ${res.status}`);
  const options = parseSendOptions(await res.json().catch(() => null));
  if (!options) throw new Error("Send options: bad answer");
  return options;
}

// ── The words of a failure ───────────────────────────────────────────────────

export const SENDING_LINE = "Sending invites…";
export const SENT_LINE = "Invites sent";
export const SEND_FAILED_LINE = "The invites did not go. The event is saved.";
export const SENDING_STUCK_LINE = "The invites are taking long. The event is saved.";
export const LIMIT_LINE = "You sent 50 meetings today. Save the next one with no guest, or send it tomorrow.";
export const OFFLINE_LINE = "The request did not go through. Check your connection and try again.";
export const UNKNOWN_CREATE_LINE = "We cannot tell if the event was saved. Check your calendar before you try again.";
export const FLAG_OFF_LINE = "Sending invites is not on for your company.";

/** One plain line for each code of `invite_error`. */
const ERROR_LINES: Record<string, string> = {
  needs_permission: `${productName()} may not send invites from this account yet.`,
  no_teams: "This Outlook account cannot make a Teams call.",
  needs_reconnect: "Connect this account again, then try again.",
  rate_limited: "Your calendar asked us to slow down. Try again in a minute.",
  not_connected: "This account is not connected any more.",
  deleted_at_provider: "This event was deleted in your calendar.",
  server_error: "Your calendar had a problem. Try again in a minute.",
  not_configured: "Sending invites is not set up for this account type yet.",
  // MEET-3 (§8.5 rule 16).
  changed_at_provider: "This meeting changed in your calendar. We kept that change.",
  conflict: "This meeting changed in your calendar while we sent. Try again.",
  cancel_at_provider: `Cancel this meeting in Outlook too. ${productName()} could not find it there.`,
};

export const CANCELLING_LINE = "Sending the cancel…";
export const CANCEL_FAILED_LINE = "The cancel did not go. Try again.";
export const CANCELLED_LINE = "Cancelled";

export function inviteErrorLine(code: string | null | undefined): string {
  if (code && Object.hasOwn(ERROR_LINES, code)) return ERROR_LINES[code];
  return SEND_FAILED_LINE;
}

/** The codes after which "Try again" cannot work until the member acts elsewhere. */
export function retryNeedsAction(code: string | null | undefined): "connect" | null {
  return code === "needs_permission" || code === "needs_reconnect" ? "connect" : null;
}

/** The line under a meeting on the grid and in its sheet. */
export function inviteStateLine(state: InviteState, error: string | null, stuck = false, cancelled = false): string {
  if (cancelled && state === "pending") return CANCELLING_LINE;
  if (cancelled && state === "failed") return CANCEL_FAILED_LINE;
  if (cancelled) return CANCELLED_LINE;
  if (state === "sent") return SENT_LINE;
  if (state === "failed") return inviteErrorLine(error);
  return stuck ? SENDING_STUCK_LINE : SENDING_LINE;
}

// ── The create and the retry ─────────────────────────────────────────────────

export interface MeetingBody {
  title: string;
  starts_at?: string;
  ends_at?: string;
  start_date?: string;
  end_date?: string;
  tz: string;
  notes?: string;
  location?: string;
  conference_url?: string;
  guests?: Array<{ email: string; name?: string }>;
  connection_id?: string;
  call?: CallChoice;
}

export type CreateOutcome =
  | { kind: "ok"; entry: Record<string, unknown> }
  | { kind: "error"; message: string; unknown?: boolean };

async function detailOf(res: Response): Promise<string> {
  const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
  return typeof body?.detail === "string" ? body.detail : "";
}

/** `POST /tasks/calendar/entries`. One request, never sent twice by this file. */
export async function createEntry(body: MeetingBody, fetchImpl: typeof fetch = fetch): Promise<CreateOutcome> {
  try {
    const res = await fetchImpl("/api/tasks/calendar/entries", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (res.status === 201 || res.ok) {
      const entry: unknown = await res.json().catch(() => null);
      if (isObject(entry) && typeof entry.id === "string") return { kind: "ok", entry };
      return { kind: "error", message: UNKNOWN_CREATE_LINE, unknown: true };
    }
    if (res.status === 429) return { kind: "error", message: LIMIT_LINE };
    if (res.status === 422 && body.guests) {
      // The send flag is off for this org, or the account is not usable.
      const detail = await detailOf(res);
      return { kind: "error", message: /not on for this organization/i.test(detail) ? FLAG_OFF_LINE : detail || "The event was not saved. Check it and try again." };
    }
    if (res.status === 403) return { kind: "error", message: "This session cannot send invites. Press Send in the app yourself." };
    return { kind: "error", message: res.status >= 500 ? UNKNOWN_CREATE_LINE : "The event was not saved. Check it and try again.", unknown: res.status >= 500 };
  } catch {
    return { kind: "error", message: UNKNOWN_CREATE_LINE, unknown: true };
  }
}

export type RetryOutcome = { kind: "ok"; entry: Record<string, unknown> } | { kind: "error"; message: string };

/** `POST /tasks/calendar/entries/{id}/send`: Try again for a meeting that failed. */
export async function sendAgain(id: string, fetchImpl: typeof fetch = fetch): Promise<RetryOutcome> {
  try {
    const res = await fetchImpl(`/api/tasks/calendar/entries/${encodeURIComponent(id)}/send`, { method: "POST" });
    if (res.ok) {
      const entry: unknown = await res.json().catch(() => null);
      if (isObject(entry)) return { kind: "ok", entry };
    }
    if (res.status === 409) return { kind: "error", message: "This meeting is already sent, or it is on its way." };
    if (res.status === 404) return { kind: "error", message: FLAG_OFF_LINE };
    return { kind: "error", message: "The invites did not go. Try again in a minute." };
  } catch {
    return { kind: "error", message: OFFLINE_LINE };
  }
}

// ── A change or a cancel (MEET-3, §8.5 rules 13 to 19) ──────────────────────

export type ChangeOutcome =
  | { kind: "ok"; entry: Record<string, unknown> | null }
  | { kind: "error"; message: string };

export const CHANGE_UNKNOWN_LINE = "We cannot tell if the change went. Read the meeting before you try again.";

async function changeError(res: Response): Promise<string> {
  if (res.status === 409) {
    const detail = await detailOf(res);
    return detail || "This meeting cannot change now.";
  }
  if (res.status === 404) return "This meeting is not here any more.";
  if (res.status === 403) return "This session cannot change a meeting. Press it in the app yourself.";
  if (res.status === 422) return (await detailOf(res)) || "The change was not saved. Check it and try again.";
  return CHANGE_UNKNOWN_LINE;
}

/** `PATCH /tasks/calendar/entries/{id}`: one change, never sent twice by this file. */
export async function updateEntry(id: string, patch: object, fetchImpl: typeof fetch = fetch): Promise<ChangeOutcome> {
  try {
    const res = await fetchImpl(`/api/tasks/calendar/entries/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    if (res.ok) {
      const entry: unknown = await res.json().catch(() => null);
      return { kind: "ok", entry: isObject(entry) ? entry : null };
    }
    return { kind: "error", message: await changeError(res) };
  } catch {
    return { kind: "error", message: CHANGE_UNKNOWN_LINE };
  }
}

/**
 * `DELETE /tasks/calendar/entries/{id}`: the cancel. 204 means that the cancel went and the row
 * is gone. 200 carries the row, cancelled, while the cancel waits or after it failed.
 */
export async function cancelEntry(id: string, fetchImpl: typeof fetch = fetch): Promise<ChangeOutcome> {
  try {
    const res = await fetchImpl(`/api/tasks/calendar/entries/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (res.status === 204) return { kind: "ok", entry: null };
    if (res.ok) {
      const entry: unknown = await res.json().catch(() => null);
      return { kind: "ok", entry: isObject(entry) ? entry : null };
    }
    return { kind: "error", message: await changeError(res) };
  } catch {
    return { kind: "error", message: CHANGE_UNKNOWN_LINE };
  }
}
