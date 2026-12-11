// WS-CAL CE-10c: the pure helpers and the thin fetch layer of the calendar connections.
import { describe, expect, it } from "vitest";

import { safeConsentUrl } from "./calendarIds";
import {
  cleanedHref,
  connectable,
  connectedLine,
  hasSyncError,
  syncFailedLine,
  disconnect,
  disconnectCopy,
  errorCopy,
  getConnections,
  isConnectionId,
  isProvider,
  lastSyncLine,
  parseList,
  reconnectLine,
  relativeTime,
  returnNotice,
  rowState,
  showsPrompt,
  startConnect,
  offerLine,
  parseOffers,
  pushSwitchLabel,
  setPushTasks,
  visibleOffers,
  MAX_OFFERS,
  syncNow,
  syncResultLine,
  wantsSettings,
  type CalendarConnection,
} from "./calendarConnections";

const ID = "3f1c2a9e-1b2d-4c3e-8f4a-5b6c7d8e9f01";
const NOW = Date.parse("2026-11-12T12:00:00Z");

function row(over: Partial<CalendarConnection> = {}): CalendarConnection {
  return {
    id: ID,
    provider: "google",
    account_email: "ada@example.com",
    status: "connected",
    last_sync_at: "2026-11-12T11:55:00Z",
    last_error: null,
    metorite_calendar: true,
    entry_count: 12,
    push_tasks: true,
    calendars: [],
    ...over,
  };
}

const wire = (over: Record<string, unknown> = {}) => ({
  enabled: true,
  providers: { google: { available: true }, outlook: { available: true } },
  connections: [row()],
  ...over,
});

const reply = (status: number, body: unknown) =>
  (async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;

describe("id and provider checks", () => {
  it("accepts a UUID only", () => {
    expect(isConnectionId(ID)).toBe(true);
    for (const bad of ["", "google", "..", `${ID}/x`, `${ID}?a=1`, "1", null, 5]) expect(isConnectionId(bad)).toBe(false);
  });
  it("accepts the two provider words only", () => {
    expect(isProvider("google")).toBe(true);
    expect(isProvider("outlook")).toBe(true);
    for (const bad of ["microsoft", "Google", "", "google/", null]) expect(isProvider(bad)).toBe(false);
  });
});

describe("the state of a row", () => {
  it("reads the three states, and treats an odd value as connected", () => {
    expect(rowState({ status: "connected" })).toBe("connected");
    expect(rowState({ status: "needs_reconnect" })).toBe("needs_reconnect");
    expect(rowState({ status: "disconnected" })).toBe("disconnected");
  });
  it("words a connected row from the wire only", () => {
    expect(connectedLine(row())).toBe(
      "Connected as ada@example.com. Reading your calendars, 12 events so far. Your tasks go to the 'Metorite' calendar.",
    );
    expect(connectedLine(row({ entry_count: 1, metorite_calendar: false }))).toContain("1 event so far");
    expect(connectedLine(row({ metorite_calendar: false }))).toContain("when you schedule one");
  });
  it("words the sign-in again line", () => {
    expect(reconnectLine("google")).toBe("Google needs you to sign in again. Press Reconnect.");
    expect(reconnectLine("outlook")).toBe("Outlook needs you to sign in again. Press Reconnect.");
  });
});

describe("copy for each error code", () => {
  it("words consent_declined, with the admin steps for a work account", () => {
    const g = errorCopy("consent_declined", "google").text;
    const o = errorCopy("consent_declined", "outlook").text;
    expect(g).toContain("cancelled or blocked");
    expect(g).toContain("See How to connect");
    expect(o).toContain("work or school account may need an administrator to approve Metorite");
    expect(o).toContain("See How to connect");
    // The dead codes are aliases of the real one.
    expect(errorCopy("access_denied", "outlook").text).toBe(o);
    expect(errorCopy("needs_admin", "outlook").text).toBe(o);
  });
  it("names the right account page for each provider", () => {
    expect(errorCopy("no_refresh_token", "google").text).toBe(
      "Google did not send a long-lived sign-in. Remove Metorite at myaccount.google.com/permissions, then connect again.",
    );
    const o = errorCopy("no_refresh_token", "outlook").text;
    expect(o).toContain("Remove Metorite at myapps.microsoft.com, then connect again.");
    expect(o).not.toContain("google");
    expect(errorCopy("scope_extra", "outlook").text).not.toContain("google");
  });
  it("covers every real gateway code with a cause and a fix", () => {
    const codes = [
      "scope_missing", "scope_extra", "no_refresh_token", "no_code", "exchange_failed", "forbidden", "service_off",
      "too_many_pages", "no_sync_token", "response_too_large", "delta_incomplete", "delta_paging",
      "rate_limited_429", "graph_503", "token_400", "invalid_grant", "server_error", "bad_request",
      "bad_answer", "bad_reply", "not_found", "no_calendar", "no_calendar_id", "calendar_not_created",
      "event_not_saved", "no_event_id", "identity_missing", "account_unreadable", "needs_reconnect",
    ];
    for (const code of codes) {
      const t = errorCopy(code, "outlook").text;
      expect(t.length, code).toBeGreaterThan(20);
      expect(t, code).not.toContain("google");
    }
    expect(errorCopy("scope_missing").text).toBe(
      "The consent did not include calendar access. Press Connect and allow every box.",
    );
    expect(errorCopy("forbidden", "google").text).toContain("Ask your administrator");
    // Task 5844: the API is off in our own project, so no administrator can help.
    const off = errorCopy("service_off", "google");
    expect(off.text).toBe("Calendar sync is not ready at Metorite yet. We have been told. Try again in an hour.");
    expect(errorCopy("service_off", "google", "sync").text).toBe(off.text);
  });
  it("words transport, guard_refused, rate_limited and unauthorized for each provider", () => {
    expect(errorCopy("transport", "google").text).toBe("Metorite could not reach Google. It will try again in a minute.");
    expect(errorCopy("transport", "outlook").text).toBe("Metorite could not reach Microsoft. It will try again in a minute.");
    expect(errorCopy("guard_refused", "google").text).toBe(
      "Metorite could not reach Google safely. Try again later. If it stays, tell your administrator.",
    );
    expect(errorCopy("rate_limited", "google").text).toBe("Google asked Metorite to slow down. The next sync is in a few minutes.");
    expect(errorCopy("unauthorized", "google").text).toBe("Google no longer accepts the sign-in. Press Reconnect.");
    expect(errorCopy("unauthorized", "outlook").text).toBe("Microsoft no longer accepts the sign-in. Press Reconnect.");
    expect(errorCopy("rate_limited", null).text).toContain("Your calendar provider asked");
  });
  it("gives a short plain line for an unknown code", () => {
    for (const code of ["failed", "invalid_state", "", null, undefined, "<script>"]) {
      expect(errorCopy(code).text).toBe("Connecting did not work. Try again.");
    }
    expect(errorCopy("zzz", "google", "sync").text).toContain("Press Sync now");
  });
  it("words a row with a failed sync", () => {
    const bad = row({ last_error: "forbidden" });
    expect(hasSyncError(bad)).toBe(true);
    expect(hasSyncError(row())).toBe(false);
    expect(hasSyncError(row({ status: "needs_reconnect", last_error: "x" }))).toBe(false);
    expect(syncFailedLine(bad)).toBe(`Last sync failed. ${errorCopy("forbidden", "google", "sync").text}`);
    expect(connectedLine(bad)).not.toContain("Reading your calendars");
    expect(connectedLine(bad)).toContain("Last sync failed.");
  });
});

describe("the consent URL allowlist", () => {
  it("accepts the exact host of the provider only", () => {
    expect(safeConsentUrl("google", "https://accounts.google.com/o/oauth2/v2/auth?state=s")).toContain("accounts.google.com");
    expect(safeConsentUrl("outlook", "https://login.microsoftonline.com/common/oauth2/v2.0/authorize?x=1")).toContain("login.microsoftonline.com");
  });
  it("refuses a look-alike host, a wrong-provider host, http, userinfo and a port", () => {
    for (const bad of [
      "https://accounts.google.com.evil.test/a",
      "https://evilaccounts.google.com/a",
      "https://accounts.google.com@evil.test/a",
      "https://user:pw@accounts.google.com/a",
      "https://accounts.google.com:8443/a",
      "http://accounts.google.com/a",
      "https://login.microsoftonline.com/a",
      "https://example.com/a",
      "javascript:alert(1)",
      "",
      5,
    ]) {
      expect(safeConsentUrl("google", bad), String(bad)).toBeNull();
    }
    expect(safeConsentUrl("outlook", "https://accounts.google.com/a")).toBeNull();
  });
});

describe("disconnect copy", () => {
  it("names the provider", () => {
    expect(disconnectCopy("google").body).toBe(
      "The Google events leave Metorite. Your tasks stay. The Metorite calendar in Google stays until you delete it.",
    );
    expect(disconnectCopy("outlook").body).toBe(
      "The Outlook events leave Metorite. Your tasks stay. The Metorite calendar in Outlook stays until you delete it.",
    );
  });
});

describe("relative time", () => {
  it("reads in seconds, minutes, hours and days", () => {
    const at = (ms: number) => new Date(NOW - ms).toISOString();
    expect(relativeTime(at(10_000), NOW)).toBe("just now");
    expect(relativeTime(at(5 * 60_000), NOW)).toBe("5 min ago");
    expect(relativeTime(at(3 * 3_600_000), NOW)).toBe("3 h ago");
    expect(relativeTime(at(30 * 3_600_000), NOW)).toBe("yesterday");
    expect(relativeTime(at(4 * 86_400_000), NOW)).toBe("4 days ago");
  });
  it("reads never for a missing or bad time, and just now for a future time", () => {
    expect(relativeTime(null, NOW)).toBe("never");
    expect(relativeTime("not a date", NOW)).toBe("never");
    expect(relativeTime(new Date(NOW + 60_000).toISOString(), NOW)).toBe("just now");
  });
  it("words the last sync line", () => {
    expect(lastSyncLine(row(), NOW)).toBe("Last sync 5 min ago");
    expect(lastSyncLine(row({ last_sync_at: null }), NOW)).toBe("Last sync never");
  });
});

describe("the Sync now result", () => {
  it("words the counts and each refusal", () => {
    expect(syncResultLine({ status: "ok", added: 3, updated: 1, removed: 0 })).toBe("Added 3, changed 1, removed 0");
    expect(syncResultLine({ status: "needs_reconnect", added: 0, updated: 0, removed: 0 })).toContain("Reconnect");
    expect(syncResultLine({ status: "busy", added: 0, updated: 0, removed: 0 })).toContain("already running");
    expect(syncResultLine({ status: "error", added: 0, updated: 0, removed: 0 })).toContain("did not work");
  });
});

describe("the return from the consent", () => {
  const q = (s: string) => new URLSearchParams(s);
  it("reads a connect and an error", () => {
    expect(returnNotice(q("calendar_connected=google"))).toEqual({ kind: "connected", provider: "google" });
    expect(returnNotice(q("calendar_connected=outlook"))).toEqual({ kind: "connected", provider: "outlook" });
    expect(returnNotice(q("calendar_error=needs_admin"))).toEqual({ kind: "error", code: "needs_admin", provider: null });
  });
  it("carries the provider the member started", () => {
    expect(returnNotice(q("calendar_error=consent_declined"), "outlook")).toEqual({ kind: "error", code: "consent_declined", provider: "outlook" });
  });
  it("ignores a crafted value", () => {
    expect(returnNotice(q("calendar_connected=evil"))).toBeNull();
    expect(returnNotice(q("calendar_error=<b>x</b>"))).toEqual({ kind: "error", code: "failed", provider: null });
    expect(returnNotice(q("date=2026-11-12"))).toBeNull();
  });
  it("cleans the three keys and keeps the rest", () => {
    expect(cleanedHref("/calendar", q("calendar_connected=google&settings=1"))).toBe("/calendar");
    expect(cleanedHref("/calendar", q("calendar_error=x&date=2026-11-12"))).toBe("/calendar?date=2026-11-12");
  });
  it("sees the settings link", () => {
    expect(wantsSettings(q("settings=1"))).toBe(true);
    expect(wantsSettings(q("settings=0"))).toBe(false);
  });
});

describe("the wire", () => {
  it("parses the list and drops a disconnected row", () => {
    const list = parseList(wire({ connections: [row(), row({ id: "3f1c2a9e-1b2d-4c3e-8f4a-5b6c7d8e9f02", status: "disconnected" })] }));
    expect(list?.connections).toHaveLength(1);
    expect(connectable(list)).toEqual(["google", "outlook"]);
  });
  it("drops a row with a bad id or provider", () => {
    const list = parseList(wire({ connections: [row({ id: "../x" }), row({ provider: "icloud" as never })] }));
    expect(list?.connections).toEqual([]);
  });
  it("offers nothing when disabled or unavailable", () => {
    expect(connectable(parseList(wire({ enabled: false })))).toEqual([]);
    expect(connectable(parseList(wire({ providers: { google: { available: false }, outlook: { available: true } } })))).toEqual(["outlook"]);
    expect(connectable(null)).toEqual([]);
  });
  it("shows the page prompt only when enabled with a button and no row", () => {
    expect(showsPrompt(parseList(wire({ connections: [] })))).toBe(true);
    expect(showsPrompt(parseList(wire()))).toBe(false);
    expect(showsPrompt(parseList(wire({ enabled: false, connections: [] })))).toBe(false);
    expect(showsPrompt(null)).toBe(false);
  });
  it("reads null on a 404 and throws on any other failure", async () => {
    expect(await getConnections(reply(404, { detail: "Not Found" }))).toBeNull();
    await expect(getConnections(reply(500, {}))).rejects.toThrow();
    await expect(getConnections(reply(200, { nope: 1 }))).rejects.toThrow();
    expect((await getConnections(reply(200, wire())))?.connections).toHaveLength(1);
  });
  it("starts a connect, and words each failure", async () => {
    expect(await startConnect("google", reply(200, { url: "https://x.test/a" }))).toEqual({ kind: "ok", url: "https://x.test/a" });
    expect((await startConnect("google", reply(404, {}))).kind).toBe("error");
    expect((await startConnect("google", reply(200, {}))).kind).toBe("error");
    const down = (async () => {
      throw new Error("x");
    }) as unknown as typeof fetch;
    expect(await startConnect("outlook", down)).toMatchObject({ kind: "error" });
  });
  it("syncs and disconnects only a UUID", async () => {
    const seen: string[] = [];
    const spy = (async (url: string) => {
      seen.push(String(url));
      return new Response(JSON.stringify({ status: "ok", added: 2, updated: 0, removed: 1, removed_entries: 4 }));
    }) as unknown as typeof fetch;
    expect(await syncNow(ID, spy)).toEqual({ kind: "ok", result: { status: "ok", added: 2, updated: 0, removed: 1 } });
    expect(await disconnect(ID, spy)).toEqual({ kind: "ok", removed: 4 });
    expect(seen).toEqual([`/api/calendar/connections/${ID}/sync`, `/api/calendar/connections/${ID}`]);
    expect((await syncNow("../x", spy)).kind).toBe("error");
    expect((await disconnect("a/b", spy)).kind).toBe("error");
    expect(seen).toHaveLength(2);
  });
});

// WS-CAL CE-10d: the mailbox offers.
describe("mailbox offers", () => {
  const base = { enabled: true, providers: { google: { available: true }, outlook: { available: true } }, connections: [] };
  it("reads a good list", () => {
    const l = parseList({ ...base, mailbox_offers: [{ provider: "google", address: "a@b.co" }, { provider: "outlook", address: "c@d.com" }] });
    expect(l?.mailbox_offers).toEqual([{ provider: "google", address: "a@b.co" }, { provider: "outlook", address: "c@d.com" }]);
  });
  it("reads a missing or malformed key as empty", () => {
    expect(parseList(base)?.mailbox_offers).toEqual([]);
    for (const bad of [null, 5, "x", {}, [[]], [null, 3, "x"]]) expect(parseOffers(bad)).toEqual([]);
  });
  it("drops an entry with a bad provider or address", () => {
    const bad = [
      { provider: "yahoo", address: "a@b.co" },
      { provider: "google", address: "not an address" },
      { provider: "google", address: `${"a".repeat(250)}@b.co` },
      { provider: "google", address: "a@b" },
      { provider: "google", address: 5 },
      { provider: "google", address: "x<y>@b.co" },
      { provider: "outlook", address: "ok@b.co" },
    ];
    expect(parseOffers(bad)).toEqual([{ provider: "outlook", address: "ok@b.co" }]);
  });
  it("keeps at most ten", () => {
    const many = Array.from({ length: 25 }, (_, i) => ({ provider: "google", address: `u${i}@b.co` }));
    expect(parseOffers(many)).toHaveLength(MAX_OFFERS);
  });
  it("words the offer line", () => {
    expect(offerLine({ address: "a@b.co" })).toBe("Your mailbox a@b.co is connected. Also sync its calendar?");
  });
  it("shows offers only when enabled and the provider can connect", () => {
    const l = parseList({ ...base, providers: { google: { available: false }, outlook: { available: true } }, mailbox_offers: [{ provider: "google", address: "a@b.co" }, { provider: "outlook", address: "c@d.com" }] });
    expect(visibleOffers(l).map((o) => o.provider)).toEqual(["outlook"]);
    expect(visibleOffers(null)).toEqual([]);
  });
  it("sends the hint as the body, and maps unknown_mailbox", async () => {
    const seen: RequestInit[] = [];
    const f = (async (_u: string, init?: RequestInit) => {
      seen.push(init ?? {});
      return new Response(JSON.stringify({ detail: "unknown_mailbox" }), { status: 422 });
    }) as unknown as typeof fetch;
    const r = await startConnect("google", f, "a@b.co");
    expect(JSON.parse(String(seen[0].body))).toEqual({ login_hint: "a@b.co" });
    expect(r).toEqual({ kind: "error", message: "That mailbox is not connected to your account. Reload the page." });
    const g = (async () => new Response(JSON.stringify({ detail: "consent_declined" }), { status: 400 })) as unknown as typeof fetch;
    const d = await startConnect("outlook", g, "a@b.co");
    expect(d.kind === "error" && d.message).toContain("How to connect");
  });
  it("words already_connected the same for both providers", async () => {
    for (const p of ["google", "outlook"] as const) {
      const f = (async () => new Response(JSON.stringify({ detail: "already_connected" }), { status: 409 })) as unknown as typeof fetch;
      expect(await startConnect(p, f, "a@b.co")).toEqual({ kind: "error", message: "This calendar is already connected. Reload the page." });
      expect(errorCopy("already_connected", p).text).toBe("This calendar is already connected. Reload the page.");
    }
  });
  it("sends no body without a hint", async () => {
    let init: RequestInit | undefined;
    const f = (async (_u: string, i?: RequestInit) => {
      init = i;
      return new Response("{}", { status: 200 });
    }) as unknown as typeof fetch;
    await startConnect("google", f);
    expect(init).toEqual({ method: "POST" });
  });
});

describe("the switch of the task write-out (CE-10c follow-up)", () => {
  const ID = "3f1c2a9e-1b2d-4c3e-8f4a-5b6c7d8e9f01";
  const wire = (extra: Record<string, unknown> = {}) => ({
    id: ID, provider: "google", account_email: "a@b.co", status: "connected",
    last_sync_at: null, last_error: null, metorite_calendar: false, entry_count: 0, ...extra,
  });
  const listOf = (extra: Record<string, unknown>) =>
    parseList({ enabled: true, providers: {}, connections: [wire(extra)] })?.connections[0];
  const reply = (status: number, body: unknown = {}) => async () =>
    new Response(JSON.stringify(body), { status }) as Response;

  it("reads a missing or garbage push_tasks as true, and only false as false", () => {
    expect(listOf({})?.push_tasks).toBe(true);
    expect(listOf({ push_tasks: "no" })?.push_tasks).toBe(true);
    expect(listOf({ push_tasks: 0 })?.push_tasks).toBe(true);
    expect(listOf({ push_tasks: null })?.push_tasks).toBe(true);
    expect(listOf({ push_tasks: false })?.push_tasks).toBe(false);
  });

  it("sends a strict boolean to the BFF and returns the row and the note", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    const f = (async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      return new Response(JSON.stringify({ ...wire({ push_tasks: false }), note: "Server note." }), { status: 200 });
    }) as unknown as typeof fetch;
    const r = await setPushTasks(ID, false, f);
    expect(r.kind === "ok" && r.connection.push_tasks).toBe(false);
    expect(r.kind === "ok" && r.note).toBe("Server note.");
    expect(calls[0].url).toBe(`/api/calendar/connections/${ID}`);
    expect(calls[0].init?.method).toBe("PATCH");
    expect(calls[0].init?.body).toBe('{"push_tasks":false}');
  });

  it("returns a null note when the server sends none", async () => {
    const r = await setPushTasks(ID, true, reply(200, wire()) as unknown as typeof fetch);
    expect(r.kind === "ok" && r.note).toBeNull();
  });

  it("maps 404, 422 and a network failure to a short line", async () => {
    const f404 = await setPushTasks(ID, true, reply(404) as unknown as typeof fetch);
    expect(f404).toEqual({ kind: "error", message: "This setting is not available. Reload the page." });
    const f422 = await setPushTasks(ID, true, reply(422) as unknown as typeof fetch);
    expect(f422).toEqual({ kind: "error", message: "Metorite could not save this. Try again." });
    const down = await setPushTasks(ID, true, (async () => { throw new Error("x"); }) as unknown as typeof fetch);
    expect(down).toEqual({ kind: "error", message: "Metorite could not save this. Try again." });
  });

  it("refuses a bad id and sends nothing", async () => {
    let n = 0;
    const f = (async () => { n++; return new Response("{}"); }) as unknown as typeof fetch;
    expect((await setPushTasks("..", true, f)).kind).toBe("error");
    expect(n).toBe(0);
  });

  it("names the provider in the label and changes the row sentence when off", () => {
    expect(pushSwitchLabel("google")).toBe("Show my Metorite tasks in Google Calendar");
    expect(pushSwitchLabel("outlook")).toBe("Show my Metorite tasks in Outlook");
    const row = listOf({ push_tasks: false })!;
    expect(connectedLine(row)).toContain("Your tasks do not go to this calendar.");
    expect(connectedLine(row)).not.toContain("Metorite' calendar");
  });
});

describe("CE-10e: the calendars of a connection", () => {
  it("parses the tick list and drops a bad row", async () => {
    const { parseList } = await import("./calendarConnections");
    const list = parseList({
      enabled: true,
      providers: {},
      connections: [{
        id: "3f1c2a9e-1b2d-4c3e-8f4a-5b6c7d8e9f01", provider: "google", status: "connected",
        calendars: [
          { id: "a@x", name: "A", primary: true, on: true },
          { id: "b", name: "", primary: false, on: false },
          { id: 5, name: "bad" },
          "junk",
        ],
      }],
    });
    expect(list?.connections[0].calendars).toEqual([
      { id: "a@x", name: "A", primary: true, on: true },
      { id: "b", name: "Calendar", primary: false, on: false },
    ]);
  });

  it("an old answer with no calendars gives an empty list", async () => {
    const { parseList } = await import("./calendarConnections");
    const list = parseList({ enabled: true, providers: {}, connections: [
      { id: "3f1c2a9e-1b2d-4c3e-8f4a-5b6c7d8e9f01", provider: "outlook", status: "connected" }] });
    expect(list?.connections[0].calendars).toEqual([]);
  });

  it("setCalendarTick sends one tick and reads the row back", async () => {
    const { setCalendarTick } = await import("./calendarConnections");
    const id = "3f1c2a9e-1b2d-4c3e-8f4a-5b6c7d8e9f01";
    let sent: unknown = null;
    const fetchImpl = (async (_url: string, init?: RequestInit) => {
      sent = JSON.parse(String(init?.body));
      return new Response(JSON.stringify({ id, provider: "google", status: "connected", calendars: [] }), { status: 200 });
    }) as typeof fetch;
    const r = await setCalendarTick(id, "team@group", false, fetchImpl);
    expect(sent).toEqual({ calendars: [{ id: "team@group", on: false }] });
    expect(r.kind).toBe("ok");
    const bad = await setCalendarTick(id, "x", true, (async () => new Response("", { status: 422 })) as typeof fetch);
    expect(bad.kind).toBe("error");
  });
});

describe("CE-10f: admin consent", () => {
  it("shows the block for admin_consent, and for an Outlook decline only", async () => {
    const { showsAdminConsent } = await import("./calendarConnections");
    expect(showsAdminConsent({ kind: "error", code: "admin_consent", provider: null })).toBe(true);
    expect(showsAdminConsent({ kind: "error", code: "consent_declined", provider: "outlook" })).toBe(true);
    expect(showsAdminConsent({ kind: "error", code: "consent_declined", provider: "google" })).toBe(false);
    expect(showsAdminConsent({ kind: "connected", provider: "outlook" })).toBe(false);
    expect(showsAdminConsent(null)).toBe(false);
  });

  it("the note holds the permissions and the link, or the admin center steps", async () => {
    const { adminConsentNote } = await import("./calendarConnections");
    const { ADMIN_NOTE } = await import("./connectGuide");
    const withLink = adminConsentNote("https://login.microsoftonline.com/x", ADMIN_NOTE);
    expect(withLink).toContain("Calendars.ReadWrite, User.Read, offline_access");
    expect(withLink).toContain("https://login.microsoftonline.com/x");
    const without = adminConsentNote(null, ADMIN_NOTE);
    expect(without).toContain("Grant admin consent");
    expect(without).not.toContain("https://");
  });

  it("the return code reads as the company approval sentence", async () => {
    const { errorCopy, returnNotice } = await import("./calendarConnections");
    expect(errorCopy("admin_consent", "outlook").text).toContain("must approve Metorite once");
    expect(returnNotice(new URLSearchParams("calendar_error=admin_consent"))).toEqual({
      kind: "error", code: "admin_consent", provider: null,
    });
  });
});
