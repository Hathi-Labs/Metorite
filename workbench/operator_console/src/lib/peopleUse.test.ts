// The counts of the Usage tab (operator_usage_analytics.md, USG-1). The failure
// modes: a failed read that hides the tab, an unknown count that reads as 0, and
// a module with no name.

import { describe, expect, it } from "vitest";

import { moduleWords, notServed, peopleFigures, peopleWords, readPeopleUse, type PeopleUse } from "./peopleUse";
import { rangeFrom } from "./range";

const USE: PeopleUse = {
  people: 2, people7: 2, people30: 3, knownFrom: null,
  days: [{ day: "2026-12-28", people: 2 }],
  modules: [{ module: "crm", people: 1, calls: 5 }, { module: null, people: 0, calls: 1 }],
};
const say = (status: number, body: unknown) => ({ status, body: typeof body === "string" ? body : JSON.stringify(body) });

describe("whether the Console serves the read", () => {
  it("off, or a Console from before the route, is not served", () => {
    expect(notServed(say(404, { detail: "usage_off" }))).toBe(true);
    expect(notServed(say(404, { detail: "Not Found" }))).toBe(true);
  });
  it("🔴 each other failure is a failed read, and the tab stays", () => {
    for (const res of [
      say(404, { detail: "no organization 'acme'" }), say(404, "<html>404</html>"), say(404, "null"),
      say(500, { detail: "usage_off" }), say(403, { detail: "forbidden" }), say(200, USE),
    ]) expect(notServed(res), `${res.status} ${res.body}`).toBe(false);
  });
});

describe("the answer", () => {
  it("reads a full answer, an empty one, and one with unknown counts", () => {
    expect(readPeopleUse(USE)).toEqual(USE);
    expect(readPeopleUse({ ...USE, people: 0, days: [], modules: [] })).not.toBeNull();
    const unknown = { ...USE, people: null, knownFrom: "2026-12-26", days: [{ day: "2026-12-25", people: null }] };
    expect(readPeopleUse(unknown)).toEqual(unknown);
  });
  it("🔴 a missing or a wrong count is no answer, and never a 0", () => {
    for (const over of [
      { people: undefined }, { people7: "2" }, { people30: -1 }, { knownFrom: undefined }, { days: undefined },
      { modules: {} }, { days: [{ day: "2026-12-28" }] }, { modules: [null] }, { modules: [{ module: "crm", people: 1 }] },
      { modules: [{ module: "crm", people: 1, calls: null }] },
    ]) expect(readPeopleUse({ ...USE, ...over }), JSON.stringify(over)).toBeNull();
    for (const body of [null, [], "x", {}]) expect(readPeopleUse(body)).toBeNull();
  });
});

describe("the figures", () => {
  const NOW = new Date("2026-12-28T06:00:00Z");
  const figures = (over: Partial<PeopleUse>, range = "30d", more = {}) =>
    peopleFigures({ ...USE, ...over }, rangeFrom({ range, ...more }, NOW), "2026-12-28");

  it("shows the period only when it is not 7 or 30 days", () => {
    expect(figures({}).map((f) => f.label)).toEqual(["Last 7 days", "Last 30 days"]);
    expect(figures({}, "7d")).toHaveLength(2);
    expect(figures({ people: 9 }, "90d")[2]).toEqual({ label: "Last 90 days", people: 9, since: null });
  });
  it("🔴 says since when, only for a window that holds an unknown day", () => {
    const since = (knownFrom: string) => figures({ knownFrom }).map((f) => f.since);
    expect(since("2026-12-26")).toEqual(["2026-12-26", "2026-12-26"]);
    // The last 7 days start on 22 Dec, so all of them are known.
    expect(since("2026-12-22")).toEqual([null, "2026-12-22"]);
    expect(since("2026-12-23")).toEqual(["2026-12-23", "2026-12-23"]);
  });
  it("🔴 reads the unknown days of an old period from its own days", () => {
    const days = [{ day: "2026-11-01", people: null }, { day: "2026-11-02", people: 0 }, { day: "2026-11-03", people: 1 }];
    const custom = { from: "2026-11-01", to: "2026-11-03" };
    expect(figures({ people: 1, days }, "custom", custom)[2]).toMatchObject({ people: 1, since: "2026-11-02" });
    expect(figures({ people: null, days: days.slice(0, 1) }, "custom", custom)[2]).toMatchObject({ people: null, since: null });
  });
});

describe("the words", () => {
  it("names a module as the product does, and a gap as Unknown", () => {
    expect(["crm", "custom-app", "team-chats", null].map(moduleWords)).toEqual(["CRM", "Custom apps", "Team chats", "Unknown"]);
    expect([peopleWords(1), peopleWords(0), peopleWords(4), peopleWords(null)]).toEqual(["1 person", "0 people", "4 people", "Not known"]);
  });
});
