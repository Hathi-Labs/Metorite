/**
 * Connect Google Calendar and Outlook (WS-CAL CE-10c, task 66).
 *
 * One typed client for the calendar connection routes. The browser calls the BFF under
 * `/api/calendar/...`. The BFF calls the gateway under `/tasks/calendar/...`. Every route answers
 * 404 while the gateway flag is off, and a 404 on the list means "not enabled": the whole Connect
 * UI draws nothing.
 *
 * This module is pure of React. The fetch layer takes an injectable `fetch`, as
 * `src/lib/studio/packageLifetime.ts` does. The helpers (row state, copy for each error code,
 * relative time, id and provider checks) have no side effects.
 *
 * Fence: `calendarConnections.test.ts`.
 */
import { invalidate } from "@/lib/dataCache";

import type { ResultCard } from "../../integrations/lib/apiConnect";
import { connectResultCard, resultCardEnabled } from "../../integrations/lib/connectResult";
import { isPlausibleAddress, type Provider } from "./calendarIds";
export type { Provider };
export type RowStatus = "connected" | "needs_reconnect" | "disconnected";

export interface CalendarConnection {
  id: string;
  provider: Provider;
  account_email: string;
  status: RowStatus;
  last_sync_at: string | null;
  last_error: string | null;
  metorite_calendar: boolean;
  entry_count: number;
  /** Do the task blocks of the member go out to this calendar? Absent on the wire means yes. */
  push_tasks: boolean;
  /** A new consent asks the provider for more than the member gave before (OB-16c). */
  asks_more?: boolean;
  /** CE-10e: the calendars of this account that the sync may read, primary first. Empty until the first sync. */
  calendars: CalendarChoice[];
}

/** One row of the tick list of a connection (CE-10e). */
export interface CalendarChoice {
  id: string;
  name: string;
  primary: boolean;
  on: boolean;
}

/** The title above the tick list. */
export const CALENDARS_TITLE = "Calendars to show";
/** The line under an unticked calendar. */
/** The note under the tick list, for the one calendar the member just unticked. */
export const calendarOffNote = (name: string) => `${name}: its events leave at the next sync.`;
export const CALENDAR_TICK_FAILED_LINE = "The change did not save. Try again.";

function parseChoices(v: unknown): CalendarChoice[] {
  if (!Array.isArray(v)) return [];
  const out: CalendarChoice[] = [];
  for (const c of v) {
    if (!isObject(c) || typeof c.id !== "string" || !c.id || c.id.length > 1024) continue;
    out.push({
      id: c.id,
      name: typeof c.name === "string" && c.name ? c.name : "Calendar",
      primary: c.primary === true,
      on: c.on !== false,
    });
  }
  return out.slice(0, 50);
}

/** A connected mailbox of the member that has no calendar connection yet (CE-10d). */
export interface MailboxOffer {
  provider: Provider;
  address: string;
}

export interface ConnectionsList {
  enabled: boolean;
  providers: Record<Provider, { available: boolean }>;
  connections: CalendarConnection[];
  /** Absent from an old server: read it as an empty list. */
  mailbox_offers?: MailboxOffer[];
  /** CE-10i: may the member connect several accounts of one provider? Absent means no. */
  multi_account?: boolean;
  /** The live accounts that one provider may have. Absent means 1. */
  account_limit?: number;
}

export const MAX_OFFERS = 10;

/** The line of one offer. The button names the provider. */
export function offerLine(offer: Pick<MailboxOffer, "address">): string {
  return `Your mailbox ${offer.address} is connected. Also sync its calendar?`;
}

export const OFFER_BUTTON = "Sync its calendar";

/** The spoken name of the button: it names the provider and the mailbox. */
export function offerButtonLabel(offer: MailboxOffer): string {
  return `Sync the ${PROVIDER_NAME[offer.provider]} calendar of ${offer.address}`;
}
export const ALREADY_CONNECTED_LINE = "This calendar is already connected. Reload the page.";
export const UNKNOWN_MAILBOX_LINE = "That mailbox is not connected to your account. Reload the page.";

/** The offers to draw: the feature is on, and the provider can connect. */
export function visibleOffers(list: ConnectionsList | null | undefined): MailboxOffer[] {
  if (!list || !list.enabled) return [];
  return (list.mailbox_offers ?? []).filter((o) => list.providers[o.provider]?.available);
}

// ── The one-line offer and "Later" (CE-10h, task 5908) ──────────────────────

/** The member pref that holds the offers put off with "Later" (`shell/prefs.py`). */
export const OFFER_LATER_KEY = "calendar_offer_later";
/** The most offers that the pref holds. The gateway refuses more. */
export const OFFER_LATER_MAX = 20;
/** Where the line goes: Calendar settings, at Connected calendars. */
export const OFFER_SETTINGS_HREF = "/calendar?settings=1";
export const LATER_LABEL = "Later";
/** What the member reads when a Later was not saved. The line comes back. */
export const LATER_FAILED = "That was not saved. Try again.";
/** The mailbox menu item. It ignores Later. */
export const MENU_OFFER_LABEL = "Sync its calendar…";
/** Calendar settings says it before the list: the gateway keeps one calendar for each provider (D215 point 5). */
export const ONE_OUTLOOK_LINE = "One Outlook calendar can sync at a time.";

/** The stored key of one offer: `provider:address`, in lower case. */
export function offerKey(o: MailboxOffer): string {
  return `${o.provider}:${o.address.trim().toLowerCase()}`;
}

/** The words of the one line. */
export function nudgeLine(count: number): string {
  return count === 1 ? "Sync your calendar" : "Sync your calendars";
}

/**
 * The offers that the one line stands for: each visible offer that the member did not put off.
 * A mailbox that the member connects after a Later is not in the list, so the line comes back
 * for it alone. `later` null means the pref is not read yet, and the line waits.
 */
export function nudgeOffers(list: ConnectionsList | null | undefined, later: readonly string[] | null): MailboxOffer[] {
  if (later === null) return [];
  const off = new Set(later);
  return visibleOffers(list).filter((o) => !off.has(offerKey(o)));
}

/** The pref after a Later on *offers*: the new keys last, and the oldest drop past the cap. */
export function laterValue(prev: readonly string[], offers: readonly MailboxOffer[]): string[] {
  const next = [...prev.filter((k) => !offers.some((o) => offerKey(o) === k)), ...offers.map(offerKey)];
  return next.slice(-OFFER_LATER_MAX);
}

/**
 * The stored keys that the gateway still offers. A mailbox that left takes its Later with it, so
 * the line shows when it comes back, and dead keys do not fill the cap. No list keeps each key.
 */
export function liveLater(prev: readonly string[], list: ConnectionsList | null | undefined): string[] {
  if (!list?.mailbox_offers) return [...prev];
  const live = new Set(list.mailbox_offers.map(offerKey));
  return prev.filter((k) => live.has(k));
}

/** The pref as the server returns it: a list of strings, else empty. */
export function readLater(prefs: Readonly<Record<string, unknown>> | null): string[] {
  const v = prefs?.[OFFER_LATER_KEY];
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
}

/** The offer of one mailbox, for the mailbox menu, or null. */
export function offerFor(list: ConnectionsList | null | undefined, address: string): MailboxOffer | null {
  const a = address.trim().toLowerCase();
  return visibleOffers(list).find((o) => o.address.trim().toLowerCase() === a) ?? null;
}

/** Read the offers of the wire. Garbage, a missing key and a wrong type give an empty list. */
export function parseOffers(v: unknown): MailboxOffer[] {
  if (!Array.isArray(v)) return [];
  const out: MailboxOffer[] = [];
  for (const o of v) {
    if (out.length >= MAX_OFFERS) break;
    if (!isObject(o) || !isProvider(o.provider) || !isPlausibleAddress(o.address)) continue;
    out.push({ provider: o.provider, address: o.address });
  }
  return out;
}

export interface SyncResult {
  status: "ok" | "needs_reconnect" | "busy" | "error";
  added: number;
  updated: number;
  removed: number;
}

export const CONNECTIONS_KEY = "calendar:connections";
export const PROVIDERS: readonly Provider[] = ["google", "outlook"];

/** Drop the cached list, so the next read asks the gateway. */
export function refreshConnections(): void {
  invalidate(CONNECTIONS_KEY);
}

export { isConnectionId, isProvider } from "./calendarIds";
import { isConnectionId, isProvider } from "./calendarIds";
import { productName } from "@/lib/brand";
import { aProduct } from "@/lib/brandArticle";

// ── Words ───────────────────────────────────────────────────────────────────

export const PROVIDER_NAME: Record<Provider, string> = { google: "Google", outlook: "Outlook" };
export const CONNECT_LABEL: Record<Provider, string> = {
  google: "Connect Google Calendar",
  outlook: "Connect Outlook",
};

/** How a row reads: its state, never a guess. */
export function rowState(row: Pick<CalendarConnection, "status">): RowStatus {
  return row.status === "needs_reconnect" || row.status === "disconnected" ? row.status : "connected";
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** Does the row carry a failed sync? The engine keeps the status `connected` and sets `last_error`. */
export function hasSyncError(row: Pick<CalendarConnection, "last_error" | "status">): boolean {
  return rowState(row) === "connected" && !!row.last_error;
}

/** The line of a row whose last sync failed: the fact, then the cause and fix. */
export function syncFailedLine(row: CalendarConnection): string {
  return `Last sync failed. ${errorCopy(row.last_error, row.provider, "sync").text}`;
}

/** The line of a connected row. The wire gives an event count and no calendar count. */
export function connectedLine(row: CalendarConnection): string {
  if (hasSyncError(row)) return `Connected as ${row.account_email}. ${syncFailedLine(row)}`;
  const reading = `Reading your calendars, ${plural(row.entry_count, "event", "events")} so far.`;
  const tasks = !row.push_tasks
    ? PUSH_OFF_LINE
    : row.metorite_calendar
      ? `Your tasks go to the '${productName()}' calendar.`
      : `Your tasks go to ${aProduct().replace(productName(), `'${productName()}'`)} calendar when you schedule one.`;
  return `Connected as ${row.account_email}. ${reading} ${tasks}`;
}

/** CAL-UX-1: the one status line of an account card, such as "Connected · synced just now · 50 events". */
export function accountStatusLine(row: CalendarConnection, now: number = Date.now()): string {
  if (rowState(row) === "needs_reconnect") return reconnectLine(row.provider);
  if (hasSyncError(row)) return `Sync problem · ${syncFailedLine(row)}`;
  const synced = row.last_sync_at ? `synced ${relativeTime(row.last_sync_at, now)}` : "not synced yet";
  return `Connected · ${synced} · ${plural(row.entry_count, "event", "events")}`;
}

/** CAL-UX-1: the one success line after a connect. Drawn once, in the card of that account. */
export const CONNECTED_LINE = "Connected. Your events appear in about a minute.";

/** CAL-UX-1: the fold of the tick list, such as "Choose calendars (3 of 5)". */
export function chooseCalendarsLabel(row: Pick<CalendarConnection, "calendars">): string {
  return `Choose calendars (${row.calendars.filter((c) => c.on).length} of ${row.calendars.length})`;
}

/** The row line while the switch is off. */
export const PUSH_OFF_LINE = "Your tasks do not go to this calendar.";
/** The note after the member turns the switch off. The server note wins when it sends one. */
export const PUSH_OFF_NOTE = "Your tasks no longer go to this calendar. The events already there stay.";
export const PUSH_NOT_AVAILABLE_LINE = "This setting is not available. Reload the page.";
export const PUSH_FAILED_LINE = `${productName()} could not save this. Try again.`;

/** The label of the switch of a row. It names the provider. */
export function pushSwitchLabel(provider: Provider): string {
  return `Show my ${productName()} tasks in ${provider === "google" ? "Google Calendar" : "Outlook"}`;
}

export function reconnectLine(provider: Provider): string {
  return `${PROVIDER_NAME[provider]} needs you to sign in again. Press Reconnect.`;
}

const ACCOUNT_PAGE: Record<Provider, string> = {
  google: "myaccount.google.com/permissions",
  outlook: "myapps.microsoft.com",
};

/**
 * Cause and fix for a code the gateway sends. The same table serves the redirect
 * (`calendar_error`, `context: "connect"`) and a row's `last_error` (`context: "sync"`).
 * The provider is null when the redirect does not say which one. Real codes: see
 * `calendar_connections.py` (callback) and `calendar_sync/google.py` and `outlook.py`.
 */
export function errorCopy(
  code: string | null | undefined,
  provider: Provider | null = null,
  context: "connect" | "sync" = "connect",
): { text: string } {
  const who = provider ? PROVIDER_NAME[provider] : "Your calendar provider";
  const page = provider ? ACCOUNT_PAGE[provider] : "your Google or Microsoft account page";
  const c = (code ?? "").toLowerCase();
  const text = (t: string) => ({ text: t });
  if (c === "admin_consent") {
    return text(`Your company must approve ${productName()} once. Send the note below to your IT admin. When the admin approves, press Connect Outlook again.`);
  }
  if (c === "consent_declined" || c === "access_denied" || c === "needs_admin") {
    const admin =
      provider === "google"
        ? `A company Google account may need an administrator to allow ${productName()}.`
        : provider === "outlook"
          ? `A work or school account may need an administrator to approve ${productName()}.`
          : `A work or school account may need an administrator to allow ${productName()}.`;
    return text(`The sign-in was cancelled or blocked. ${admin} See How to connect. Then press Connect.`);
  }
  if (c === "already_connected") return text("This calendar is already connected. Reload the page.");
  if (c === "too_many_accounts") {
    return text(`You have the most ${provider ? `${who} ` : ""}calendars that ${productName()} allows. Disconnect one, then add the new one.`);
  }
  if (c === "scope_missing") return text("The consent did not include calendar access. Press Connect and allow every box.");
  if (c === "scope_extra") {
    return text(`${who} gave ${productName()} more access than it asks for. Remove ${productName()} at ${page}, then connect again.`);
  }
  if (c === "no_refresh_token") {
    return text(`${who} did not send a long-lived sign-in. Remove ${productName()} at ${page}, then connect again.`);
  }
  if (c === "needs_reconnect" || c === "invalid_grant" || c === "consent_required" || c === "interaction_required" || /^token_\d+$/.test(c)) {
    return text(`${who} needs you to sign in again. Press Reconnect.`);
  }
  if (c === "forbidden" || c === "unauthorized_client" || c === "invalid_scope") {
    return text(`${who} does not let ${productName()} read this calendar. Ask your administrator to allow ${productName()}. See How to connect.`);
  }
  if (c === "service_off") {
    return text(`Calendar sync is not ready at ${productName()} yet. We have been told. Try again in an hour.`);
  }
  const host = provider === "google" ? "Google" : provider === "outlook" ? "Microsoft" : "Your calendar provider";
  if (c === "transport") return text(`${productName()} could not reach ${host}. It will try again in a minute.`);
  if (c === "guard_refused") return text(`${productName()} could not reach ${host} safely. Try again later. If it stays, tell your administrator.`);
  if (c === "unauthorized") return text(`${host} no longer accepts the sign-in. Press Reconnect.`);
  if (c === "rate_limited") return text(`${host} asked ${productName()} to slow down. The next sync is in a few minutes.`);
  if (/^rate_limited_\d+$/.test(c)) return text(`${who} asks ${productName()} to slow down. The next sync tries again on its own.`);
  if (c === "server_error" || /^graph_\d+$/.test(c) || c === "bad_reply" || c === "bad_answer" || c === "bad_request") {
    return text(`${who} had a problem. The next sync tries again in a minute.`);
  }
  if (["too_many_pages", "response_too_large", "delta_incomplete", "delta_paging", "no_sync_token"].includes(c)) {
    return text("This calendar is too large to read in one pass. Press Sync now. If it repeats, contact support.");
  }
  if (["no_calendar", "no_calendar_id", "calendar_not_created", "event_not_saved", "no_event_id", "not_found"].includes(c)) {
    return text(`${productName()} could not reach the '${productName()}' calendar. Press Sync now. If it repeats, press Reconnect.`);
  }
  if (c === "identity_missing" || c === "account_unreadable") {
    return text(`${productName()} could not read your ${who} account address. Press Connect again.`);
  }
  return text(context === "sync" ? "The last sync did not work. Press Sync now. Try again in a minute." : "Connecting did not work. Try again.");
}

export function disconnectCopy(provider: Provider, address = ""): { title: string; body: string } {
  const name = PROVIDER_NAME[provider];
  return {
    title: address ? `Disconnect ${address}?` : `Disconnect ${name}?`,
    body: `The ${name} events${address ? ` of ${address}` : ""} leave ${productName()}. Your tasks stay. The ${productName()} calendar in ${name} stays until you delete it.`,
  };
}

/** "5 min ago". The clock is a parameter, so a test can fix it. */
export function relativeTime(iso: string | null, now: number = Date.now()): string {
  if (!iso) return "never";
  const at = Date.parse(iso);
  if (Number.isNaN(at)) return "never";
  const secs = Math.max(0, Math.round((now - at) / 1000));
  if (secs < 60) return "just now";
  const mins = Math.floor(secs / 60);
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

export function lastSyncLine(row: CalendarConnection, now: number = Date.now()): string {
  return `Last sync ${relativeTime(row.last_sync_at, now)}`;
}

/** The line under a Sync now press. */
export function syncResultLine(r: SyncResult): string {
  switch (r.status) {
    case "ok":
      return `Added ${r.added}, changed ${r.updated}, removed ${r.removed}`;
    case "needs_reconnect":
      return "The sign-in ended. Press Reconnect.";
    case "busy":
      return "A sync is already running. Try again in a minute.";
    default:
      return "The sync did not work. Try again in a minute.";
  }
}

// ── Microsoft 365 admin consent (CE-10f) ────────────────────────────────────

/**
 * Whether the settings panel shows the admin consent block for a return notice.
 * `admin_consent` always does. An Outlook `consent_declined` does too: on Microsoft's
 * "Need admin approval" screen, "Return to the application" sends a bare `access_denied`
 * with no AADSTS code (the same rule as `adminApprovalHelp` of the mail leg).
 */
export function showsAdminConsent(notice: ReturnNotice | null | undefined): boolean {
  if (notice?.kind !== "error") return false;
  return notice.code === "admin_consent" || (notice.code === "consent_declined" && notice.provider === "outlook");
}

/**
 * The note a member copies to the IT admin of a Microsoft 365 company. `link` is the admin
 * consent link, built from the client id that the gateway sends. With no link, the note says
 * where to approve in the admin center instead.
 */
export function adminConsentNote(link: string | null, adminNote: string): string {
  const how = link
    ? ["Open this link and sign in as a Global Administrator. Then press Accept:", link]
    : [`In the Entra admin center, open Enterprise applications, then ${productName()}, then Permissions. Press Grant admin consent.`];
  return [
    "Hello,",
    "",
    adminNote,
    "",
    ...how,
    "",
    `One approval covers the whole company. Then I press Connect Outlook in ${productName()} again.`,
  ].join("\n");
}

// ── The page the browser returns to ─────────────────────────────────────────

export type ReturnNotice =
  | { kind: "connected"; provider: Provider; reconnect?: string }
  | { kind: "error"; code: string; provider: Provider | null };

const CODE = /^[a-z0-9_]{1,64}$/;

/** Read `calendar_connected` or `calendar_error` from the URL. Anything odd gives null or "failed". */
export function returnNotice(search: URLSearchParams, started: Provider | null = null): ReturnNotice | null {
  const ok = search.get("calendar_connected");
  if (isProvider(ok)) {
    const still = search.get("calendar_reconnect");
    return isPlausibleAddress(still) ? { kind: "connected", provider: ok, reconnect: still } : { kind: "connected", provider: ok };
  }
  const err = search.get("calendar_error");
  if (err !== null) return { kind: "error", code: CODE.test(err) ? err : "failed", provider: started };
  return null;
}

/** The connector-list row of a calendar provider (IN-9d). */
const CARD_ROW: Record<Provider, string> = { google: "google_calendar", outlook: "outlook_calendar" };

/**
 * IN-9d: the result card of a successful calendar return, or null. An error
 * return, a missing notice and the flag off all give null. `env` is for tests.
 */
export function calendarResultCard(
  notice: ReturnNotice | null | undefined,
  env?: Record<string, string | undefined>,
): ResultCard | null {
  if (notice?.kind !== "connected" || !resultCardEnabled(env)) return null;
  return connectResultCard(CARD_ROW[notice.provider]);
}

const RETURN_KEYS = ["calendar_connected", "calendar_error", "calendar_reconnect", "settings"];

/** The path and query that remain once the return keys are gone. */
export function cleanedHref(pathname: string, search: URLSearchParams): string {
  const rest = new URLSearchParams(search);
  for (const k of RETURN_KEYS) rest.delete(k);
  const qs = rest.toString();
  return qs ? `${pathname}?${qs}` : pathname;
}

/** Does the URL ask for the settings sheet? (`/calendar?settings=1`, from the Integrations console.) */
export function wantsSettings(search: URLSearchParams): boolean {
  return search.get("settings") === "1";
}

// ── What the section shows ──────────────────────────────────────────────────

/** The providers that can show a Connect button now. Empty when the feature is off. */
export function connectable(list: ConnectionsList | null | undefined): Provider[] {
  if (!list || !list.enabled) return [];
  return PROVIDERS.filter((p) => list.providers[p]?.available);
}

/** CE-10i-3: the providers that take one more account, each with the words of its menu item. */
export function addable(list: ConnectionsList | null | undefined): { provider: Provider; label: string }[] {
  const limit = list?.account_limit ?? 1;
  return connectable(list).flatMap((p) => {
    const have = list?.connections.filter((r) => r.provider === p).length ?? 0;
    if (have >= limit) return [];
    return [{ provider: p, label: have > 0 ? `Another ${PROVIDER_NAME[p]} calendar` : PROVIDER_NAME[p] }];
  });
}

/**
 * The address that a Reconnect press sends, so the provider opens the account of that row. The
 * server takes it only with several accounts on, so with one account there is none.
 */
export function reconnectHint(list: ConnectionsList, row: Pick<CalendarConnection, "account_email">): string | undefined {
  return list.multi_account && isPlausibleAddress(row.account_email) ? row.account_email : undefined;
}

/**
 * The line after a connect, when another account of the member still needs a sign-in. Anybody can
 * craft the link, so it shows only for an account that the list holds in that state.
 */
export function stillReconnectLine(list: ConnectionsList, notice: ReturnNotice | null): string | null {
  if (notice?.kind !== "connected" || !notice.reconnect) return null;
  const want = notice.reconnect.toLowerCase();
  const row = list.connections.find((r) => rowState(r) === "needs_reconnect" && r.account_email.toLowerCase() === want);
  return row ? `${row.account_email} still needs you to sign in. Press Reconnect in its row.` : null;
}

/** Show the Connect UI at all? */
export function isEnabled(list: ConnectionsList | null | undefined): list is ConnectionsList {
  return !!list && list.enabled === true;
}

/** Show the prompt on the Calendar page: enabled, a button to offer and no live row. */
export function showsPrompt(list: ConnectionsList | null | undefined): boolean {
  return connectable(list).length > 0 && (list?.connections.length ?? 0) === 0;
}

/**
 * The words of the connect notice on the Calendar page (CE-10h), or null for no notice.
 * `offers` are the mailboxes that the line stands for now. When the member put each one off, only
 * a provider with no mailbox offer still shows.
 */
export function connectNoticeWords(list: ConnectionsList | null | undefined, offers: readonly MailboxOffer[]): string | null {
  if (offers.length > 0) return `${nudgeLine(offers.length)}.`;
  const offered = new Set(visibleOffers(list).map((o) => o.provider));
  const rest = connectable(list).filter((p) => !offered.has(p));
  if (rest.length === 0) return null;
  return `Bring your ${rest.map((p) => PROVIDER_NAME[p]).join(" or ")} events into Calendar.`;
}

// ── The wire ────────────────────────────────────────────────────────────────

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);

function parseRow(v: unknown): CalendarConnection | null {
  if (!isObject(v) || !isConnectionId(v.id) || !isProvider(v.provider)) return null;
  const status = v.status;
  if (status !== "connected" && status !== "needs_reconnect" && status !== "disconnected") return null;
  return {
    id: v.id,
    provider: v.provider,
    account_email: typeof v.account_email === "string" ? v.account_email : "",
    status,
    last_sync_at: typeof v.last_sync_at === "string" ? v.last_sync_at : null,
    last_error: typeof v.last_error === "string" ? v.last_error : null,
    metorite_calendar: v.metorite_calendar === true,
    entry_count: typeof v.entry_count === "number" ? v.entry_count : 0,
    push_tasks: v.push_tasks !== false,
    ...(v.asks_more === true ? { asks_more: true } : {}),
    calendars: parseChoices(v.calendars),
  };
}

/** The list of the wire, or null when the body is not one. A disconnected row is dropped. */
export function parseList(body: unknown): ConnectionsList | null {
  if (!isObject(body) || typeof body.enabled !== "boolean") return null;
  const p = isObject(body.providers) ? body.providers : {};
  const avail = (k: string) => isObject(p[k]) && (p[k] as Record<string, unknown>).available === true;
  const rows = Array.isArray(body.connections) ? body.connections : [];
  return {
    enabled: body.enabled,
    providers: { google: { available: avail("google") }, outlook: { available: avail("outlook") } },
    connections: rows.map(parseRow).filter((r): r is CalendarConnection => !!r && r.status !== "disconnected"),
    mailbox_offers: parseOffers(body.mailbox_offers),
    multi_account: body.multi_account === true,
    account_limit: typeof body.account_limit === "number" && body.account_limit >= 1 ? body.account_limit : 1,
  };
}

/**
 * Read the list. A 404 gives null ("not enabled"). Any other failure throws, so the cache keeps
 * the last good list on screen.
 */
export async function getConnections(fetchImpl: typeof fetch = fetch): Promise<ConnectionsList | null> {
  const res = await fetchImpl("/api/calendar/connections", { cache: "no-store" });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Calendar connections ${res.status}`);
  const list = parseList(await res.json().catch(() => null));
  if (!list) throw new Error("Calendar connections: bad answer");
  return list;
}

export type StartResult = { kind: "ok"; url: string } | { kind: "error"; message: string };

export const CONNECT_FAILED_LINE = "Connecting did not work. Try again.";
export const OFFLINE_LINE = "The request did not go through. Check your connection and try again.";
const SYNC_FAILED_LINE = "The sync did not work. Try again in a minute.";
const DISCONNECT_FAILED_LINE = "Disconnect did not work. Try again.";

/**
 * Ask for the consent URL. The caller sends the browser there. A `loginHint` is the address of
 * one of the member's own mailboxes (CE-10d). The gateway refuses any other with `unknown_mailbox`.
 */
export async function startConnect(
  provider: Provider,
  fetchImpl: typeof fetch = fetch,
  loginHint?: string,
): Promise<StartResult> {
  try {
    const init: RequestInit = { method: "POST" };
    if (loginHint !== undefined) {
      init.headers = { "Content-Type": "application/json" };
      init.body = JSON.stringify({ login_hint: loginHint });
    }
    const res = await fetchImpl(`/api/calendar/connections/${provider}/connect`, init);
    if (!res.ok) {
      const err: unknown = await res.json().catch(() => null);
      const code = isObject(err) && typeof err.detail === "string" ? err.detail : "";
      if (code === "already_connected") return { kind: "error", message: ALREADY_CONNECTED_LINE };
      if (code === "unknown_mailbox") return { kind: "error", message: UNKNOWN_MAILBOX_LINE };
      return { kind: "error", message: CODE.test(code) ? errorCopy(code, provider).text : CONNECT_FAILED_LINE };
    }
    const body: unknown = await res.json().catch(() => null);
    const url = isObject(body) && typeof body.url === "string" ? body.url : "";
    return url ? { kind: "ok", url } : { kind: "error", message: CONNECT_FAILED_LINE };
  } catch {
    return { kind: "error", message: OFFLINE_LINE };
  }
}

export type SyncOutcome = { kind: "ok"; result: SyncResult } | { kind: "error"; message: string };

export async function syncNow(id: string, fetchImpl: typeof fetch = fetch): Promise<SyncOutcome> {
  if (!isConnectionId(id)) return { kind: "error", message: SYNC_FAILED_LINE };
  try {
    const res = await fetchImpl(`/api/calendar/connections/${id}/sync`, { method: "POST" });
    const body: unknown = await res.json().catch(() => null);
    if (!res.ok || !isObject(body) || typeof body.status !== "string") {
      return { kind: "error", message: SYNC_FAILED_LINE };
    }
    const n = (k: string) => (typeof body[k] === "number" ? (body[k] as number) : 0);
    return {
      kind: "ok",
      result: {
        status: body.status as SyncResult["status"],
        added: n("added"),
        updated: n("updated"),
        removed: n("removed"),
      },
    };
  } catch {
    return { kind: "error", message: OFFLINE_LINE };
  }
}

export type DisconnectOutcome = { kind: "ok"; removed: number } | { kind: "error"; message: string };

export async function disconnect(id: string, fetchImpl: typeof fetch = fetch): Promise<DisconnectOutcome> {
  if (!isConnectionId(id)) return { kind: "error", message: DISCONNECT_FAILED_LINE };
  try {
    const res = await fetchImpl(`/api/calendar/connections/${id}`, { method: "DELETE" });
    if (!res.ok) return { kind: "error", message: DISCONNECT_FAILED_LINE };
    const body: unknown = await res.json().catch(() => null);
    return { kind: "ok", removed: isObject(body) && typeof body.removed_entries === "number" ? body.removed_entries : 0 };
  } catch {
    return { kind: "error", message: OFFLINE_LINE };
  }
}

export type PushOutcome =
  | { kind: "ok"; connection: CalendarConnection; note: string | null }
  | { kind: "error"; message: string };

/** Turn the task write-out of one connection on or off. Reading the events is not affected. */
export async function setPushTasks(
  id: string,
  value: boolean,
  fetchImpl: typeof fetch = fetch,
): Promise<PushOutcome> {
  if (!isConnectionId(id)) return { kind: "error", message: PUSH_NOT_AVAILABLE_LINE };
  try {
    const res = await fetchImpl(`/api/calendar/connections/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ push_tasks: value }),
    });
    if (res.status === 404) return { kind: "error", message: PUSH_NOT_AVAILABLE_LINE };
    if (!res.ok) return { kind: "error", message: PUSH_FAILED_LINE };
    const body: unknown = await res.json().catch(() => null);
    const connection = parseRow(body);
    if (!connection) return { kind: "error", message: PUSH_FAILED_LINE };
    const note = isObject(body) && typeof body.note === "string" && body.note ? body.note : null;
    return { kind: "ok", connection, note };
  } catch {
    return { kind: "error", message: PUSH_FAILED_LINE };
  }
}

/**
 * CE-10e: tick or untick one calendar of a connection. The answer is the row again. An
 * unticked calendar loses its events at the next sync.
 */
export async function setCalendarTick(
  id: string,
  calendarId: string,
  on: boolean,
  fetchImpl: typeof fetch = fetch,
): Promise<{ kind: "ok"; connection: CalendarConnection } | { kind: "error"; message: string }> {
  if (!isConnectionId(id)) return { kind: "error", message: CALENDAR_TICK_FAILED_LINE };
  try {
    const res = await fetchImpl(`/api/calendar/connections/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ calendars: [{ id: calendarId, on }] }),
    });
    if (!res.ok) return { kind: "error", message: CALENDAR_TICK_FAILED_LINE };
    const connection = parseRow(await res.json().catch(() => null));
    return connection ? { kind: "ok", connection } : { kind: "error", message: CALENDAR_TICK_FAILED_LINE };
  } catch {
    return { kind: "error", message: CALENDAR_TICK_FAILED_LINE };
  }
}

const STARTED_KEY = "calendar:connect-started";

/** Remember which provider the member started, so the return can word its error. */
export function rememberStarted(p: Provider): void {
  try {
    sessionStorage.setItem(STARTED_KEY, p);
  } catch {
    /* private mode: the error text is then provider-neutral */
  }
}

export function recallStarted(): Provider | null {
  try {
    const v = sessionStorage.getItem(STARTED_KEY);
    sessionStorage.removeItem(STARTED_KEY);
    return isProvider(v) ? v : null;
  } catch {
    return null;
  }
}
