// MEET-2: the New event window in each state. The runner has no DOM, so each state renders to a
// string, and the keyboard test reads the markup (one form, native fields, one submit button).
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ConnectionsList } from "../lib/calendarConnections";
import type { SendOptions } from "../lib/meetingSend";
import {
  checkEvent,
  initialForm,
  pickAccount,
  type EventForm,
  type SendAccount,
} from "../lib/newEvent";
import {
  meetingMode,
  OPTIONS_FAILED_LINE,
  OPTIONS_LOADING_LINE,
  NewEventView,
  NO_ACCOUNT_LINE,
  PERMISSION_BUTTON,
  sendAccounts,
  type MeetingMode,
  type NewEventViewProps,
} from "./NewEventModal";

const ZONE = "UTC";
const noop = () => undefined;
const G: SendAccount = { id: "11111111-1111-4111-8111-111111111111", provider: "google", email: "me@gmail.com" };
const O: SendAccount = { id: "22222222-2222-4222-8222-222222222222", provider: "outlook", email: "me@contoso.com" };
const MEET: SendOptions = { provider: "google", status: "connected", calls: ["meet"], needsPermission: false, noTeams: false };
const TEAMS: SendOptions = { provider: "outlook", status: "connected", calls: ["teams"], needsPermission: false, noTeams: false };

const form = (over: Partial<EventForm> = {}): EventForm => ({
  ...initialForm({ date: "2026-12-14", time: "14:30" }, ZONE, G.id),
  ...over,
});

function draw(over: Partial<NewEventViewProps> = {}): string {
  const props: NewEventViewProps = {
    form: form(),
    zone: ZONE,
    errors: {},
    mode: "ready" as MeetingMode,
    accounts: [G],
    provider: "google",
    options: MEET,
    connectable: ["google", "outlook"],
    known: new Set(),
    clash: null,
    connectError: null,
    connecting: null,
    onChange: noop,
    onKnown: noop,
    onAccount: noop,
    onConnect: noop,
    onSubmit: noop,
    onClose: noop,
    ...over,
  };
  return renderToStaticMarkup(createElement(NewEventView, props));
}

const list = (connections: Array<{ id: string; provider: "google" | "outlook"; status: string; email: string }>, enabled = true): ConnectionsList => ({
  enabled,
  providers: { google: { available: true }, outlook: { available: true } },
  connections: connections.map((c) => ({
    id: c.id,
    provider: c.provider,
    account_email: c.email,
    status: c.status as "connected",
    last_sync_at: null,
    last_error: null,
    metorite_calendar: false,
    entry_count: 0,
    push_tasks: true,
    calendars: [],
  })),
});

describe("the parts of the window", () => {
  it("shows Title, When, Guests, Call, and More, in that order", () => {
    const html = draw();
    const order = ["Title", "When", "Guests", "Call", "More", "Save"].map((w) => html.indexOf(w));
    expect(order.every((i) => i >= 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
  });

  it("shows the date, the start, the end, All day and the time zone in small text", () => {
    const html = draw();
    for (const word of ['aria-label="Date"', 'aria-label="Start"', 'aria-label="End"', 'aria-label="All day"', "Time zone: UTC"]) {
      expect(html).toContain(word);
    }
  });

  it("hides the time fields for an all-day event", () => {
    const html = draw({ form: form({ allDay: true }) });
    expect(html).not.toContain('aria-label="Start"');
    expect(html).toContain('aria-label="Date"');
  });

  it("shows the clash with my own calendar in one line", () => {
    expect(draw({ clash: "You have Standup at 14:30." })).toContain("You have Standup at 14:30.");
    expect(draw()).not.toContain("You have");
  });

  it("shows a refusal under its field", () => {
    const html = draw({ errors: { title: "Add a title.", when: "The end must be after the start." } });
    expect(html).toContain("Add a title.");
    expect(html).toContain("The end must be after the start.");
    expect(html).toContain("aria-invalid");
  });

  it("folds Notes and Place under More", () => {
    const html = draw({ form: form({ notes: "Bring the deck" }) });
    expect(html).toContain("More");
    expect(html).toContain("Bring the deck");
  });
});

describe("the empty states", () => {
  it("with no account says how to connect, and Save still works", () => {
    const html = draw({ mode: "no_account", accounts: [], provider: null, options: null });
    expect(html).toContain(NO_ACCOUNT_LINE);
    expect(html).toContain("Connect Google");
    expect(html).toContain("Connect Outlook");
    expect(html).not.toContain("Guests");
    expect(html).toContain(">Save<");
  });

  it("with no permission yet offers one press: Let Metorite send invites", () => {
    const options = { ...MEET, calls: [], needsPermission: true };
    const html = draw({ mode: "permission", options });
    expect(html).toContain(PERMISSION_BUTTON);
    expect(html).toContain("Metorite may not send invites from this Google account yet.");
    expect(html).not.toContain("Guests");
    expect(html).toContain(">Save<");
  });

  it("with an account that needs to sign in again offers one press", () => {
    const html = draw({ mode: "reconnect" });
    expect(html).toContain("Connect Google again");
  });

  it("with no Teams licence turns the Teams choice off, with the reason", () => {
    const options: SendOptions = { ...TEAMS, calls: [], noTeams: true };
    const html = draw({ accounts: [O], provider: "outlook", options, form: form({ accountId: O.id }) });
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Microsoft Teams<\/button>/);
    expect(html).toContain("Microsoft Teams is off. Your Outlook calendar does not allow Teams calls.");
    expect(html).toContain("My own link");
    expect(html).toContain("No call");
  });

  it("with the send flag off draws a plain event with no Guests, Call or Send from", () => {
    const html = draw({ mode: "off", accounts: [G, O] });
    for (const word of ["Guests", "Call", "Send from", "Connect"]) expect(html).not.toContain(word);
    expect(html).toContain("Title");
    expect(html).toContain(">Save<");
  });
});

describe("the account and the call", () => {
  it("for one Google account offers Google Meet, and no Send from", () => {
    const html = draw();
    expect(html).toContain("Google Meet");
    expect(html).not.toContain("Microsoft Teams");
    expect(html).not.toContain("Send from");
  });

  it("for one Outlook account offers Microsoft Teams", () => {
    const html = draw({ accounts: [O], provider: "outlook", options: TEAMS, form: form({ accountId: O.id }) });
    expect(html).toContain("Microsoft Teams");
    expect(html).not.toContain("Google Meet");
  });

  it("with two accounts shows Send from, with the remembered one chosen", () => {
    const remembered = pickAccount([G, O], O.id);
    expect(remembered).toBe(O.id);
    const html = draw({ accounts: [G, O], provider: "outlook", options: TEAMS, form: form({ accountId: remembered }) });
    expect(html).toContain("Send from");
    // The trigger shows the account that sent last.
    expect(html).toContain("me@contoso.com");
    expect(html).toContain('aria-label="Send from"');
  });

  it("starts the call ON with a guest, and says so with the call pressed", () => {
    const withGuest = draw({ form: form({ guestsText: "ada@x.com" }) });
    expect(withGuest).toMatch(/aria-checked="true"[^>]*>Google Meet/);
    const none = draw();
    expect(none).toMatch(/aria-checked="false"[^>]*>Google Meet/);
    expect(none).toMatch(/aria-checked="true"[^>]*>No call/);
  });

  it("says why the call changed after a change of account", () => {
    const note = "The call is now Microsoft Teams, to match me@contoso.com.";
    const html = draw({ form: form({ callNote: note, guestsText: "ada@x.com" }), accounts: [G, O], provider: "outlook", options: TEAMS });
    expect(html).toContain(note);
  });

  it("holds the call note back when the new account cannot make that call", () => {
    const note = "The call is now Microsoft Teams, to match me@contoso.com.";
    const noTeams: SendOptions = { ...TEAMS, calls: [], noTeams: true };
    const html = draw({ form: form({ callNote: note, guestsText: "ada@x.com" }), accounts: [G, O], provider: "outlook", options: noTeams });
    expect(html).not.toContain(note);
  });

  it("asks for the link with My own link", () => {
    const html = draw({ form: form({ callPick: "link" }), errors: { link: "Paste the link of your call. It starts with https://" } });
    expect(html).toContain('aria-label="Link of your call"');
    expect(html).toContain("Paste the link of your call.");
  });
});

describe("the button", () => {
  it("says Save with no guest", () => {
    const html = draw();
    expect(html).toContain(">Save<");
    expect(html).not.toContain("Send invite");
  });

  it("says Send invite to 1 person, and to 3 people, and never Save beside it", () => {
    const one = draw({ form: form({ guestsText: "ada@x.com" }) });
    expect(one).toContain("Send invite to 1 person");
    expect(one).not.toContain(">Save<");
    const three = draw({ form: form({ guestsText: "a@x.com, b@x.com, c@x.com" }) });
    expect(three).toContain("Send invite to 3 people");
    expect(three).not.toContain(">Save<");
  });

  it("marks a guest address that no lookup knew, and not a known one", () => {
    const html = draw({ form: form({ guestsText: "ada@x.com, new@z.com" }), known: new Set(["ada@x.com"]) });
    expect(html.match(/data-send-row-mark="new"/g)).toHaveLength(1);
    expect(html).toContain("new address — not in your contacts");
  });
});

describe("the mode of the guest part", () => {
  const conn = (id: string, provider: "google" | "outlook", status = "connected") => ({ id, provider, status, email: `${provider}@x.com` });

  it("is off while the list loads, and when sync is not on", () => {
    expect(meetingMode(undefined, [], null)).toBe("off");
    expect(meetingMode(null, [], null)).toBe("off");
    expect(meetingMode(list([], false), [], null)).toBe("off");
  });

  it("is no_account with no row at all, and reconnect with only a broken row", () => {
    expect(meetingMode(list([]), [], null)).toBe("no_account");
    const broken = list([conn(G.id, "google", "needs_reconnect")]);
    expect(meetingMode(broken, sendAccounts(broken), null)).toBe("reconnect");
  });

  it("is off when send-options answers 404 (null), and ready or permission otherwise", () => {
    const one = list([conn(G.id, "google")]);
    const accounts = sendAccounts(one);
    expect(meetingMode(one, accounts, null)).toBe("off");
    expect(meetingMode(one, accounts, MEET)).toBe("ready");
    expect(meetingMode(one, accounts, { ...MEET, calls: [], needsPermission: true })).toBe("permission");
    expect(meetingMode(one, accounts, { ...MEET, status: "needs_reconnect" })).toBe("reconnect");
  });

  it("says it checks while send-options loads, and says so when the read fails (review P2)", () => {
    const one = list([conn(G.id, "google")]);
    const accounts = sendAccounts(one);
    expect(meetingMode(one, accounts, undefined)).toBe("loading");
    expect(meetingMode(one, accounts, undefined, true)).toBe("unknown");
    const loading = draw({ mode: "loading" });
    expect(loading).toContain(OPTIONS_LOADING_LINE);
    expect(loading).toMatch(/type="submit"[^>]*disabled/);
    const failed = draw({ mode: "unknown", onRetryOptions: () => undefined });
    expect(failed).toContain(OPTIONS_FAILED_LINE);
    expect(failed).toContain("Try again");
    expect(failed).toContain(">Save<");
  });

  it("lists only the connected accounts that can send", () => {
    const two = list([conn(G.id, "google"), conn(O.id, "outlook", "needs_reconnect")]);
    expect(sendAccounts(two).map((a) => a.id)).toEqual([G.id]);
  });
});

describe("the keyboard alone makes a meeting", () => {
  it("is one form of native fields, with the cursor in Title first, one submit button, and no tab stop out of order", () => {
    const html = draw({ form: form({ guestsText: "ada@x.com" }) });
    expect(html.startsWith("<form")).toBe(true);
    expect(html.match(/type="submit"/g)).toHaveLength(1);
    expect(html).not.toMatch(/tabindex="[1-9]/i);
    const at = (s: string) => html.indexOf(s);
    const stops = ['placeholder="What is it?"', 'aria-label="Date"', 'aria-label="Start"', 'aria-label="End"', 'aria-label="Guests"', ">Google Meet<", 'type="submit"'].map(at);
    expect(stops.every((i) => i >= 0)).toBe(true);
    expect([...stops].sort((a, b) => a - b)).toEqual(stops);
  });

  it("takes the title, the time and a guest from the keys, and builds the request that Enter sends", () => {
    // Tab and type fill these fields. Enter in a field submits the form.
    const typed = form({ title: "Design review", start: "16:00", end: "17:00", guestsText: "ada@x.com" });
    const c = checkEvent(typed, ZONE, { available: true, provider: "google", options: MEET });
    expect(c.errors).toEqual({});
    expect(c.body).toMatchObject({
      title: "Design review",
      starts_at: "2026-12-14T16:00:00+00:00",
      ends_at: "2026-12-14T17:00:00+00:00",
      guests: [{ email: "ada@x.com" }],
      call: "meet",
      connection_id: G.id,
    });
  });

  it("starts the cursor in Title, and submits on Enter through the form (source fence)", () => {
    const src = readFileSync(new URL("./NewEventModal.tsx", import.meta.url), "utf8");
    expect(src).toContain("initialFocus={titleRef}");
    expect(src).toContain("onSubmit={(e) => {");
    expect(src).toContain("e.preventDefault();");
    expect(src).toContain('type="submit"');
    // No click handler on the submit button: the form submit is the one path.
    expect(src).not.toMatch(/type="submit"[^>]*onClick/);
  });
});

describe("the change of a sent meeting (MEET-3)", () => {
  const edit = { sendFrom: "Sent from me@gmail.com", call: "Call: Google Meet", label: "Send update to 3 people" };

  it("shows the account and the call as plain text, with no choice of either", () => {
    const html = draw({ edit, form: form({ guestsText: "ada@x.com, bo@x.com" }) });
    expect(html).toContain("Sent from me@gmail.com");
    expect(html).toContain("Call: Google Meet");
    expect(html).not.toContain('role="radiogroup"');
    expect(html).not.toContain("Send from</span>");
  });

  it("says who gets the update on the button, and Close in place of Cancel", () => {
    const html = draw({ edit, accounts: [G, O], form: form({ guestsText: "ada@x.com" }) });
    expect(html).toContain("Send update to 3 people");
    expect(html).toContain(">Close<");
    expect(html).not.toContain("Send invite to");
  });
});
