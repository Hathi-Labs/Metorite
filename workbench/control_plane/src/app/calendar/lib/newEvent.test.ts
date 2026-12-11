// MEET-2: the rules of the New event window. Pure, so no DOM is needed.
import { describe, expect, it } from "vitest";

import { readExternal, type ExternalView } from "./externalEntries";
import type { SendOptions } from "./meetingSend";
import {
  checkEvent,
  chooseAccount,
  callOptions,
  clashLine,
  effectiveCall,
  initialForm,
  newAddressMark,
  parseGuests,
  pickAccount,
  recallSendFrom,
  rememberSendFrom,
  submitLabel,
  type EventForm,
  type SendAccount,
} from "./newEvent";

const ZONE = "UTC";
const G: SendAccount = { id: "11111111-1111-4111-8111-111111111111", provider: "google", email: "me@gmail.com" };
const O: SendAccount = { id: "22222222-2222-4222-8222-222222222222", provider: "outlook", email: "me@contoso.com" };
const MEET: SendOptions = { provider: "google", status: "connected", calls: ["meet"], needsPermission: false, noTeams: false };
const TEAMS: SendOptions = { provider: "outlook", status: "connected", calls: ["teams"], needsPermission: false, noTeams: false };
const NO_TEAMS: SendOptions = { ...TEAMS, calls: [], noTeams: true };

function form(over: Partial<EventForm> = {}): EventForm {
  return { ...initialForm({ date: "2026-12-14", time: "14:30" }, ZONE, G.id), title: "Plan", ...over };
}

describe("the start values", () => {
  it("starts at the pressed slot and lasts one hour", () => {
    const f = initialForm({ date: "2026-12-14", time: "14:30" }, ZONE, null);
    expect(f).toMatchObject({ date: "2026-12-14", start: "14:30", end: "15:30", allDay: false, title: "" });
  });

  it("ends at 23:59 when one hour would cross midnight", () => {
    expect(initialForm({ date: "2026-12-14", time: "23:30" }, ZONE, null).end).toBe("23:59");
  });
});

describe("the account to send from", () => {
  it("takes the remembered account while it still works, else the first", () => {
    expect(pickAccount([G, O], O.id)).toBe(O.id);
    expect(pickAccount([G, O], "gone")).toBe(G.id);
    expect(pickAccount([], O.id)).toBeNull();
  });

  it("remembers the last account in the store, and survives a broken store", () => {
    const data = new Map<string, string>();
    const store = { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) };
    expect(recallSendFrom(store)).toBeNull();
    rememberSendFrom(O.id, store);
    expect(recallSendFrom(store)).toBe(O.id);
    const broken = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("full");
      },
    };
    expect(recallSendFrom(broken)).toBeNull();
    expect(() => rememberSendFrom(G.id, broken)).not.toThrow();
  });
});

describe("the guests", () => {
  it("reads commas, semicolons, names and repeats", () => {
    const r = parseGuests("Ada <ADA@x.com>, bo@y.org; ada@x.com\nnot-an-address");
    expect(r.guests).toEqual([{ email: "ada@x.com", name: "Ada" }, { email: "bo@y.org" }]);
    expect(r.bad).toEqual(["not-an-address"]);
  });

  it("marks an address that no lookup knew with the mark of the email card", () => {
    const known = new Set(["ada@x.com"]);
    expect(newAddressMark("ADA@x.com", known)).toBeNull();
    expect(newAddressMark("new@z.com", known)).toBe("new address — not in your contacts");
  });
});

describe("the button", () => {
  it("says what happens, never both", () => {
    expect(submitLabel(0)).toBe("Save");
    expect(submitLabel(1)).toBe("Send invite to 1 person");
    expect(submitLabel(3)).toBe("Send invite to 3 people");
  });
});

describe("the call", () => {
  it("offers Meet for a Google account, Teams for an Outlook one, and always My own link and No call", () => {
    expect(callOptions("google", MEET).map((c) => c.label)).toEqual(["Google Meet", "My own link", "No call"]);
    expect(callOptions("outlook", TEAMS).map((c) => c.label)).toEqual(["Microsoft Teams", "My own link", "No call"]);
    expect(callOptions(null, null).map((c) => c.label)).toEqual(["My own link", "No call"]);
  });

  it("turns Teams off with the reason when the calendar allows no Teams call", () => {
    const teams = callOptions("outlook", NO_TEAMS)[0];
    expect(teams).toMatchObject({ value: "teams", disabled: true, reason: "Your Outlook calendar does not allow Teams calls." });
  });

  it("starts the call ON with a guest, and OFF with none", () => {
    expect(effectiveCall(form(), "google", MEET)).toBe("none");
    expect(effectiveCall(form({ guestsText: "ada@x.com" }), "google", MEET)).toBe("meet");
    expect(effectiveCall(form({ guestsText: "ada@x.com", accountId: O.id }), "outlook", TEAMS)).toBe("teams");
  });

  it("keeps a pick of the member, also with a guest", () => {
    expect(effectiveCall(form({ guestsText: "ada@x.com", callPick: "none" }), "google", MEET)).toBe("none");
    expect(effectiveCall(form({ callPick: "link" }), "google", MEET)).toBe("link");
  });

  it("falls back to the automatic rule when the account cannot make the picked call", () => {
    expect(effectiveCall(form({ guestsText: "ada@x.com", callPick: "teams" }), "outlook", NO_TEAMS)).toBe("none");
  });

  it("changes the call with the account, and says so", () => {
    const f = form({ guestsText: "ada@x.com" });
    const next = chooseAccount(f, [G, O], O.id, "google", MEET);
    expect(next.accountId).toBe(O.id);
    expect(next.callNote).toBe("The call is now Microsoft Teams, to match me@contoso.com.");
    expect(effectiveCall(next, "outlook", TEAMS)).toBe("teams");
  });

  it("says nothing when the call was off, and keeps a link or No call pick", () => {
    expect(chooseAccount(form(), [G, O], O.id, "google", MEET).callNote).toBeNull();
    const kept = chooseAccount(form({ guestsText: "a@b.co", callPick: "link" }), [G, O], O.id, "google", MEET);
    expect(kept.callPick).toBe("link");
  });
});

describe("the clash line", () => {
  const mine = (over: Record<string, unknown>): ExternalView => {
    const v = readExternal({
      id: "s1",
      kind: "external",
      source: "google",
      title: "Standup",
      all_day: false,
      starts_at: "2026-12-14T14:30:00Z",
      ends_at: "2026-12-14T15:00:00Z",
      status: "confirmed",
      busy: true,
      ...over,
    });
    if (!v) throw new Error("no view");
    return v;
  };
  const start = Date.parse("2026-12-14T14:00:00Z");
  const end = Date.parse("2026-12-14T15:00:00Z");

  it("names the event that meets the time", () => {
    const line = clashLine([mine({})], start, end, ZONE);
    expect(line).toMatch(/^You have Standup at .*2:30.*PM\.$/);
  });

  it("says nothing for a free, declined, all-day or later event", () => {
    expect(clashLine([mine({ busy: false })], start, end, ZONE)).toBeNull();
    expect(clashLine([mine({ my_rsvp: "declined" })], start, end, ZONE)).toBeNull();
    expect(clashLine([mine({ all_day: true, start_date: "2026-12-14" })], start, end, ZONE)).toBeNull();
    expect(clashLine([mine({ starts_at: "2026-12-14T15:00:00Z", ends_at: "2026-12-14T16:00:00Z" })], start, end, ZONE)).toBeNull();
  });

  it("counts the others on one line", () => {
    const two = [mine({}), mine({ id: "s2", title: "Sync" })];
    expect(clashLine(two, start, end, ZONE)).toMatch(/and 1 more\.$/);
  });
});

describe("the body of the request", () => {
  const meeting = (provider: "google" | "outlook", options: SendOptions) => ({ available: true, provider, options });
  const plain = { available: false, provider: null, options: null };

  it("refuses an empty title, a bad time and an end before the start, one line each", () => {
    expect(checkEvent(form({ title: "  " }), ZONE, plain).errors.title).toBe("Add a title.");
    expect(checkEvent(form({ start: "" }), ZONE, plain).errors.when).toBe("Pick a date, a start and an end.");
    expect(checkEvent(form({ end: "14:00" }), ZONE, plain).errors.when).toBe("The end must be after the start.");
  });

  it("makes a plain event with no meeting field when the send is off", () => {
    const c = checkEvent(form({ guestsText: "ada@x.com", notes: " n ", place: "Room 4" }), ZONE, plain);
    expect(c.body).toEqual({
      title: "Plan",
      tz: "UTC",
      starts_at: "2026-12-14T14:30:00+00:00",
      ends_at: "2026-12-14T15:30:00+00:00",
      notes: "n",
      location: "Room 4",
    });
    expect(c.guestCount).toBe(0);
  });

  it("sends an all-day event with an exclusive end date", () => {
    const c = checkEvent(form({ allDay: true }), ZONE, plain);
    expect(c.body).toMatchObject({ start_date: "2026-12-14", end_date: "2026-12-15" });
    expect(c.body).not.toHaveProperty("starts_at");
  });

  it("makes a meeting with guests, the account and the call that follows it", () => {
    const c = checkEvent(form({ guestsText: "ada@x.com, bo@y.org" }), ZONE, meeting("google", MEET));
    expect(c.guestCount).toBe(2);
    expect(c.body).toMatchObject({
      connection_id: G.id,
      call: "meet",
      guests: [{ email: "ada@x.com" }, { email: "bo@y.org" }],
    });
  });

  it("makes a Teams meeting for an Outlook account", () => {
    const c = checkEvent(form({ accountId: O.id, guestsText: "ada@x.com" }), ZONE, meeting("outlook", TEAMS));
    expect(c.body).toMatchObject({ connection_id: O.id, call: "teams" });
  });

  it("saves with no guest and no call as a plain event", () => {
    const c = checkEvent(form(), ZONE, meeting("google", MEET));
    expect(c.body).not.toHaveProperty("connection_id");
    expect(c.body).not.toHaveProperty("call");
  });

  it("sends a guest with No call", () => {
    const c = checkEvent(form({ guestsText: "ada@x.com", callPick: "none" }), ZONE, meeting("google", MEET));
    expect(c.body).toMatchObject({ call: "none", connection_id: G.id });
  });

  it("asks for an https link with My own link, and sends it", () => {
    const bad = checkEvent(form({ guestsText: "ada@x.com", callPick: "link", link: "zoom" }), ZONE, meeting("google", MEET));
    expect(bad.errors.link).toBe("Paste the link of your call. It starts with https://");
    const ok = checkEvent(form({ guestsText: "ada@x.com", callPick: "link", link: "https://zoom.us/j/1" }), ZONE, meeting("google", MEET));
    expect(ok.body).toMatchObject({ call: "link", conference_url: "https://zoom.us/j/1" });
  });

  it("refuses a guest that is no address", () => {
    const c = checkEvent(form({ guestsText: "ada" }), ZONE, meeting("google", MEET));
    expect(c.errors.guests).toBe("This is not an address: ada");
    expect(c.body).toBeNull();
  });
});
