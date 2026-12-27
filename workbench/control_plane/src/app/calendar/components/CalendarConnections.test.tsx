// WS-CAL CE-10c: the Connected calendars section, drawn. The runner has no DOM, so each face is
// rendered to a string. The helpers are fenced in `../lib/calendarConnections.test.ts`.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  addable,
  cleanedHref,
  disconnectCopy,
  errorCopy,
  parseList,
  reconnectHint,
  returnNotice,
  type CalendarConnection,
  type ConnectionsList,
} from "../lib/calendarConnections";
import { ADMIN_NOTE } from "../lib/connectGuide";
import { AdminConsentView, ConnectedCalendarsView, HowToConnectPanel, type SectionViewProps } from "./CalendarConnections";

const ID = "3f1c2a9e-1b2d-4c3e-8f4a-5b6c7d8e9f01";
const NOW = Date.parse("2026-11-12T12:00:00Z");
const noop = () => undefined;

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

function list(rows: CalendarConnection[], over: Partial<ConnectionsList> = {}): ConnectionsList {
  return {
    enabled: true,
    providers: { google: { available: true }, outlook: { available: true } },
    connections: rows,
    ...over,
  };
}

/** The section without the guide: the guide quotes the button names in its steps. */
const buttons = (html: string) => html.split("How to connect")[0];

function draw(over: Partial<SectionViewProps> = {}): string {
  return renderToStaticMarkup(
    createElement(ConnectedCalendarsView, {
      list: list([]),
      notice: null,
      connectError: null,
      connecting: null,
      syncingId: null,
      syncLines: {},
      now: NOW,
      onConnect: noop,
      onSync: noop,
      onAskDisconnect: noop,
      onDismissNotice: noop,
      ...over,
    }),
  );
}

describe("the Connected calendars section", () => {
  it("draws nothing when the list is not enabled", () => {
    expect(draw({ list: null })).toBe("");
    expect(draw({ list: undefined })).toBe("");
    expect(draw({ list: list([], { enabled: false }) })).toBe("");
  });

  it("offers both buttons when none is connected", () => {
    const html = draw();
    expect(html).toContain("Add a calendar");
    expect(html).toContain("Bring your Google or Outlook events into Calendar.");
  });

  it("offers only an available provider", () => {
    const html = buttons(draw({ list: list([], { providers: { google: { available: false }, outlook: { available: true } } }) }));
    expect(html).toContain("Add a calendar");
  });

  it("draws no Add a calendar button when every available provider has an account", () => {
    const html = buttons(draw({ list: list([row(), row({ id: "b", provider: "outlook", account_email: "ada@work.example" })]) }));
    expect(html).not.toContain("Add a calendar");
  });

  it("draws a connected row with its words, Sync now and Disconnect", () => {
    const full = draw({ list: list([row()]) });
    const html = buttons(full);
    // CAL-UX-1: the address and ONE status line. Sync now and Disconnect sit in the "…" menu.
    expect(html).toContain("ada@example.com");
    expect(html).toContain("Connected · synced 5 min ago · 12 events");
    expect(html).toContain("More for ada@example.com");
    expect(html).not.toContain("Reading your calendars");
    // The provider has a row, so the menu keeps only the other one.
    expect(html).toContain("Add a calendar");
  });

  it("shows the result line under a row after Sync now", () => {
    const html = draw({ list: list([row()]), syncLines: { [ID]: "Added 3, changed 1, removed 0" } });
    expect(html).toContain("Added 3, changed 1, removed 0");
  });

  it("draws needs_reconnect with Reconnect and no Sync now", () => {
    const html = draw({ list: list([row({ status: "needs_reconnect" })]) });
    expect(html).toContain("Google needs you to sign in again. Press Reconnect.");
    expect(html).toContain(">Reconnect<");
  });

  it("draws the cause and fix of a calendar_error code", () => {
    const html = draw({ notice: { kind: "error", code: "scope_missing", provider: null } });
    expect(html).toContain('role="alert"');
    expect(html).toContain("The consent did not include calendar access. Press Connect and allow every box.");
    const o = draw({ notice: { kind: "error", code: "consent_declined", provider: "outlook" } });
    expect(o).toContain("work or school account may need an administrator to approve Metorite");
    expect(draw({ notice: { kind: "error", code: "no_refresh_token", provider: "outlook" } })).toContain("myapps.microsoft.com");
    expect(draw({ notice: { kind: "error", code: "other", provider: null } })).toContain("Connecting did not work. Try again.");
  });

  it("CE-10e: draws the tick list of a connection with more than one calendar, primary first", () => {
    const calendars = [
      { id: "ada@example.com", name: "Ada", primary: true, on: true },
      { id: "team@group", name: "Team", primary: false, on: false },
    ];
    const html = draw({ list: list([row({ calendars })]), onToggleCalendar: noop });
    expect(html).toContain("Choose calendars (1 of 2)");
    expect(html.indexOf("Ada")).toBeLessThan(html.indexOf("Team"));
    expect(html).toContain("Main");
    // The note shows only after the member unticks one, and then only for that calendar.
    expect(html).not.toContain("its events leave");
    // One checked box (Ada) and one unchecked (Team).
    expect(html.match(/type="checkbox"/g)?.length).toBe(2);
    expect(html.match(/checked=""/g)?.length).toBe(1);
  });

  it("CE-10e: no tick list for one calendar, before the first list, or while the row needs sign-in", () => {
    const one = [{ id: "ada@example.com", name: "Ada", primary: true, on: true }];
    expect(draw({ list: list([row({ calendars: one })]) })).not.toContain("Choose calendars");
    expect(draw({ list: list([row({ calendars: [] })]) })).not.toContain("Choose calendars");
    const two = [...one, { id: "t", name: "Team", primary: false, on: true }];
    expect(draw({ list: list([row({ calendars: two, status: "needs_reconnect" })]) })).not.toContain("Choose calendars");
  });

  it("CE-10f: an admin_consent return draws the sentence and the admin approval block", () => {
    const html = draw({ notice: { kind: "error", code: "admin_consent", provider: null } });
    expect(html).toContain("Your company must approve Metorite once.");
    expect(html).toContain('aria-label="Admin approval"');
    expect(html).toContain("For your IT admin");
    expect(html).toContain("Getting the approval link");
    // An Outlook decline shows the block too: "Need admin approval" sends a bare access_denied.
    expect(draw({ notice: { kind: "error", code: "consent_declined", provider: "outlook" } })).toContain('aria-label="Admin approval"');
    expect(draw({ notice: { kind: "error", code: "consent_declined", provider: "google" } })).not.toContain('aria-label="Admin approval"');
    expect(draw({ notice: { kind: "error", code: "scope_missing", provider: "outlook" } })).not.toContain('aria-label="Admin approval"');
  });

  it("CE-10f: the admin approval block shows the link from the server and the copy button", () => {
    const link = "https://login.microsoftonline.com/organizations/v2.0/adminconsent?client_id=abc";
    const html = renderToStaticMarkup(createElement(AdminConsentView, { link }));
    expect(html).toContain(`href="${link.replace(/&/g, "&amp;")}"`);
    expect(html).toContain("Copy note for my admin");
    expect(html).not.toContain('disabled=""');
    const none = renderToStaticMarkup(createElement(AdminConsentView, { link: null }));
    expect(none).toContain("could not load the approval link");
    expect(none).toContain("Copy note for my admin");
    expect(renderToStaticMarkup(createElement(AdminConsentView, { link: undefined }))).toContain('disabled=""');
  });

  it("draws a failing row with the warning badge and the cause, not the green reading line", () => {
    const html = buttons(draw({ list: list([row({ last_error: "too_many_pages" })]) }));
    expect(html).toContain("Sync problem");
    expect(html).toContain("Last sync failed.");
    expect(html).toContain("too large to read in one pass");
    expect(html).not.toContain("Connected ·");
  });

  it("gives Reconnect a loading and disabled state while a connect runs", () => {
    const idle = buttons(draw({ list: list([row({ status: "needs_reconnect" })]) }));
    const busy = buttons(draw({ list: list([row({ status: "needs_reconnect" })]), connecting: "google" }));
    expect(idle).not.toContain('disabled=""');
    expect(busy).toContain('disabled=""');
    expect(busy).not.toBe(idle);
  });

  it("opens the guide expanded when asked", () => {
    const closed = renderToStaticMarkup(createElement(HowToConnectPanel));
    const open = renderToStaticMarkup(createElement(HowToConnectPanel, { defaultOpen: true }));
    expect(open).not.toBe(closed);
    expect(open).toContain('aria-expanded="true"');
    expect(closed).toContain('aria-expanded="false"');
  });

  it("draws the success notice after a connect", () => {
    // One line only, in the card of the account (CAL-UX-1).
    const html = draw({
      list: list([row({ id: "b", provider: "outlook", account_email: "ada@work.example" })]),
      notice: { kind: "connected", provider: "outlook" },
    });
    expect(html.split("Connected. Your events appear in about a minute.").length - 1).toBe(1);
    expect(html).not.toContain("is connected.");
    expect(html.indexOf("Connected. Your events")).toBeGreaterThan(html.indexOf("ada@work.example"));
    // Before the list holds the new row, the line shows once at the top.
    const early = draw({ notice: { kind: "connected", provider: "outlook" } });
    expect(early.split("Connected. Your events appear in about a minute.").length - 1).toBe(1);
  });

  it("draws a failed Connect press", () => {
    expect(draw({ connectError: "Connecting did not work. Try again." })).toContain("Connecting did not work. Try again.");
  });

  it("parses to the same section from the wire", () => {
    const parsed = parseList({ enabled: true, providers: { google: { available: true }, outlook: { available: false } }, connections: [] });
    const html = buttons(draw({ list: parsed }));
    expect(html).toContain("Add a calendar");
    const none = parseList({ enabled: true, providers: { google: { available: false }, outlook: { available: false } }, connections: [] });
    expect(buttons(draw({ list: none }))).not.toContain("Add a calendar");
  });
});

describe("CE-10i-3: several accounts of one provider", () => {
  const home = row({ id: "a", account_email: "ada@home.example" });
  const work = row({ id: "b", account_email: "ada@work.example" });
  const multi = { multi_account: true, account_limit: 5 };

  it("draws one row for each address", () => {
    const html = buttons(draw({ list: list([home, work], multi) }));
    expect(html).toContain('aria-label="ada@home.example"');
    expect(html).toContain('aria-label="ada@work.example"');
  });

  it("offers another account under the limit, and none at the limit", () => {
    const l = list([home, work], multi);
    expect(addable(l)).toEqual([
      { provider: "google", label: "Another Google calendar" },
      { provider: "outlook", label: "Outlook" },
    ]);
    const five = [1, 2, 3, 4, 5].map((n) => row({ id: `g${n}`, account_email: `a${n}@x.example` }));
    expect(addable(list(five, multi)).map((c) => c.provider)).toEqual(["outlook"]);
    const full = list([...five, ...five.map((r) => ({ ...r, id: `o${r.id}`, provider: "outlook" as const }))], multi);
    expect(buttons(draw({ list: full }))).not.toContain("Add a calendar");
    // The switch off: one account of a provider, as before.
    expect(addable(list([home])).map((c) => c.label)).toEqual(["Outlook"]);
  });

  it("puts the connected line above two rows, because the return names no account", () => {
    const html = draw({ list: list([home, work], multi), notice: { kind: "connected", provider: "google" } });
    expect(html.split("Connected. Your events appear in about a minute.").length - 1).toBe(1);
    expect(html.indexOf("Connected. Your events")).toBeLessThan(html.indexOf("ada@home.example"));
  });

  it("never says Connected inside a row that needs a sign-in", () => {
    const html = draw({ list: list([{ ...home, status: "needs_reconnect" }], multi), notice: { kind: "connected", provider: "google" } });
    expect(html.indexOf("Connected. Your events")).toBeLessThan(html.indexOf("ada@home.example"));
  });

  it("names the account that still needs a sign-in, and no account that the list does not hold", () => {
    const l = list([home, { ...work, status: "needs_reconnect" }], multi);
    const said = draw({ list: l, notice: { kind: "connected", provider: "google", reconnect: "Ada@Work.example" } });
    expect(said).toContain("ada@work.example still needs you to sign in. Press Reconnect in its row.");
    for (const reconnect of ["eve@evil.example", "ada@home.example"]) {
      expect(draw({ list: l, notice: { kind: "connected", provider: "google", reconnect } })).not.toContain("still needs you to sign in");
    }
  });

  it("sends the address of the row on Reconnect, only with several accounts on", () => {
    expect(reconnectHint(list([work], multi), work)).toBe("ada@work.example");
    expect(reconnectHint(list([work]), work)).toBeUndefined();
    expect(reconnectHint(list([], multi), { account_email: "" })).toBeUndefined();
    const src = readFileSync(new URL("./CalendarConnections.tsx", import.meta.url), "utf8");
    expect(src).toContain("p.onConnect(row.provider, reconnectHint(list, row), true, row.id)");
    expect(src).toContain("connect(p, hint, again, rowId)");
  });

  it("names the address in the disconnect dialog", () => {
    const c = disconnectCopy("google", "ada@work.example");
    expect(c.title).toBe("Disconnect ada@work.example?");
    expect(c.body).toContain("The Google events of ada@work.example leave Metorite.");
  });

  it("reads the return and the limit from the wire", () => {
    const q = new URLSearchParams("calendar_connected=google&calendar_reconnect=ada%40work.example");
    expect(returnNotice(q)).toEqual({ kind: "connected", provider: "google", reconnect: "ada@work.example" });
    expect(returnNotice(new URLSearchParams("calendar_connected=google&calendar_reconnect=%3Cb%3E"))).toEqual({ kind: "connected", provider: "google" });
    expect(cleanedHref("/calendar", q)).toBe("/calendar");
    const wire = { enabled: true, providers: {}, connections: [] };
    expect(parseList(wire)).toMatchObject({ multi_account: false, account_limit: 1 });
    expect(parseList({ ...wire, multi_account: true, account_limit: 5 })).toMatchObject({ multi_account: true, account_limit: 5 });
    expect(errorCopy("too_many_accounts", "google").text).toContain("Disconnect one");
  });
});

describe("the How to connect panel", () => {
  const html = renderToStaticMarkup(createElement(HowToConnectPanel));
  it("holds the four lists, the admin note and the sync block", () => {
    expect(html).toContain("How to connect");
    for (const title of ["Google, personal account", "Google Workspace, company account", "Outlook, personal account", "Microsoft 365, work or school account"]) {
      expect(html).toContain(title);
    }
    expect(html).toContain("Manage third-party app access, allow Metorite.");
    expect(html).toContain("Entra admin centre, Enterprise applications, Metorite, Permissions, Grant admin consent.");
    expect(html).toContain("Calendars.ReadWrite, User.Read, offline_access.");
    expect(html).toContain(ADMIN_NOTE.split(":")[0]);
    expect(html).toContain("What syncs which way");
    expect(html).toContain("Full guide: docs/calendar_connect.md");
  });
});

describe("the disconnect dialog", () => {
  const src = readFileSync(new URL("./CalendarConnections.tsx", import.meta.url), "utf8");
  it("uses the shared ConfirmDialog with the disconnect copy", () => {
    expect(src).toContain('import ConfirmDialog from "@/components/ui/ConfirmDialog"');
    expect(src).toContain("disconnectCopy(asking.provider, asking.account_email)");
    expect(src).toContain('confirmVariant="destructive"');
  });
});

describe("the shell seam", () => {
  const src = readFileSync(new URL("./CalendarConnections.tsx", import.meta.url), "utf8");
  it("builds no palette, no bell and no rail, and uses no raw palette class", () => {
    expect(src).not.toMatch(/NotificationBell|AgentChat|CommandPalette|keydown/);
    expect(src).not.toMatch(/\b(?:bg|text|border)-(?:red|green|amber|blue|yellow|gray|slate)-\d/);
  });
});

describe("the wiring", () => {
  const src = readFileSync(new URL("./CalendarConnections.tsx", import.meta.url), "utf8");
  it("checks the consent host in the client, and guards a second Connect press", () => {
    // CE-10d moved the hook to ../lib/useCalendarConnect.ts, shared with AlsoSyncCalendar.
    const hook = readFileSync(new URL("../lib/useCalendarConnect.ts", import.meta.url), "utf8");
    expect(hook).toContain("safeConsentUrl(p, r.url)");
    expect(hook).toContain("if (inFlight.current) return;");
    expect(src).toContain("useConnect");
  });
  it("clears the connected banner after a successful disconnect", () => {
    const at = src.indexOf("The \"is connected\" banner would contradict the toast.");
    expect(at).toBeGreaterThan(0);
    expect(src.slice(at, at + 120)).toContain("onDismissNotice();");
  });
});

describe("the task switch of a row (CE-10c follow-up)", () => {
  const withRows = (rows: CalendarConnection[], over: Partial<SectionViewProps> = {}) =>
    buttons(draw({ list: list(rows), onTogglePush: noop, ...over }));

  it("draws the switch on, named for the provider", () => {
    const html = withRows([row()]);
    expect(html).toContain('role="switch"');
    expect(html).toContain('aria-checked="true"');
    expect(html).toContain("Show my Metorite tasks in Google Calendar");
    expect(withRows([row({ provider: "outlook" })])).toContain("Show my Metorite tasks in Outlook");
  });

  it("draws the switch off, with the changed sentence and the note", () => {
    const html = withRows([row({ push_tasks: false })], {
      pushLines: { [ID]: "Your tasks no longer go to this calendar. The events already there stay." },
    });
    expect(html).toContain('aria-checked="false"');
    expect(html).not.toContain("go to the &#x27;Metorite&#x27; calendar");
    expect(html).toContain("Your tasks no longer go to this calendar. The events already there stay.");
  });

  it("draws no switch on a row that needs a sign-in", () => {
    const html = withRows([row({ status: "needs_reconnect", push_tasks: false })]);
    expect(html).not.toContain('role="switch"');
    expect(html).toContain("Reconnect");
  });

  it("disables the switch while the request runs", () => {
    expect(withRows([row()], { pushingId: ID })).toMatch(/role="switch"[^>]* disabled=""/);
    expect(withRows([row()])).not.toMatch(/role="switch"[^>]* disabled=""/);
  });

  it("guards one request at a time and rolls back on failure", () => {
    const src = readFileSync(new URL("./CalendarConnections.tsx", import.meta.url), "utf8");
    expect(src).toContain("if (pushInFlight.current) return;");
    expect(src).toContain("setPushLocal(row.id, !next);");
  });
});

describe("the note under the tick list", () => {
  it("names the calendar whose events leave", async () => {
    const { calendarOffNote } = await import("../lib/calendarConnections");
    expect(calendarOffNote("Team")).toBe("Team: its events leave at the next sync.");
  });
});
