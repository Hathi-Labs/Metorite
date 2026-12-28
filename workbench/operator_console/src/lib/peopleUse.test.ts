// The counts of the Usage tab (operator_usage_analytics.md, USG-1). The failure
// modes: a failed read that hides the tab, an unknown count that reads as 0, and
// a module with no name.

import { describe, expect, it } from "vitest";

import { knownSince, moduleWords, notServed, peopleFigures, peopleWords, readPeopleUse, type PeopleUse } from "./peopleUse";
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
    const unknown = { ...USE, people: null, knownFrom: "2026-12-26", days: [], modules: [] };
    expect(readPeopleUse(unknown)).toEqual(unknown);
  });
  it("🔴 a missing or a wrong count is no answer, and never a 0", () => {
    for (const over of [
      { people: undefined }, { people7: "2" }, { people30: -1 }, { knownFrom: undefined }, { days: undefined },
      { modules: {} }, { days: [{ day: "2026-12-28" }] }, { days: [{ day: "2026-12-28", people: null }] },
      { modules: [{ module: "crm", people: null, calls: 1 }] }, { modules: [null] }, { modules: [{ module: "crm", people: 1 }] },
      { modules: [{ module: "crm", people: 1, calls: null }] },
    ]) expect(readPeopleUse({ ...USE, ...over }), JSON.stringify(over)).toBeNull();
    for (const body of [null, [], "x", {}]) expect(readPeopleUse(body)).toBeNull();
  });
});

describe("the figures", () => {
  const NOW = new Date("2026-12-28T06:00:00Z");
  const range = (key: string, more = {}) => rangeFrom({ range: key, ...more }, NOW);
  const figures = (over: Partial<PeopleUse>, key = "30d", more = {}) =>
    peopleFigures({ ...USE, ...over }, range(key, more), "2026-12-28");

  it("shows the period only when it is not 7 or 30 days", () => {
    expect(figures({}).map((f) => f.label)).toEqual(["Last 7 days", "Last 30 days"]);
    expect(figures({}, "7d")).toHaveLength(2);
    expect(figures({ people: 9 }, "90d")[2]).toEqual({ label: "Last 90 days", people: 9, since: null });
  });
  it("🔴 says since when, only for a window that starts before that day", () => {
    const since = (knownFrom: string) => figures({ knownFrom }, "90d").map((f) => f.since);
    expect(since("2026-12-27")).toEqual(["2026-12-27", "2026-12-27", "2026-12-27"]);
    // The last 7 days start on 22 Dec, so all of them are known.
    expect(since("2026-12-22")).toEqual([null, "2026-12-22", "2026-12-22"]);
    expect(since("2026-09-01")).toEqual([null, null, null]);
  });
  it("🔴 never says since a day that has no count", () => {
    for (const key of ["7d", "30d", "90d"]) {
      const none = { people: null, people7: null, people30: null, knownFrom: "2026-12-29" };
      expect(figures(none, key).every((f) => f.people === null && f.since === null), key).toBe(true);
      expect(knownSince({ ...USE, ...none }, range(key), "2026-12-28")).toBeNull();
    }
    // Last month ends before the first known day. The two other figures are known.
    const old = figures({ people: null, knownFrom: "2026-12-27" }, "last-month");
    expect(old.map((f) => f.since)).toEqual(["2026-12-27", "2026-12-27", null]);
  });
  it("gives the tables and the chart the same day", () => {
    const since = (key: string, more = {}) => knownSince({ ...USE, knownFrom: "2026-12-10" }, range(key, more), "2026-12-28");
    expect([since("7d"), since("30d"), since("month")]).toEqual([null, "2026-12-10", "2026-12-10"]);
    expect(since("custom", { from: "2026-12-10", to: "2026-12-12" })).toBeNull();
  });
});

describe("the words", () => {
  it("names a module as the product does, and a gap as Unknown", () => {
    expect(["crm", "custom-app", "team-chats", null].map(moduleWords)).toEqual(["CRM", "Custom apps", "Team chats", "Unknown"]);
    expect([peopleWords(1), peopleWords(0), peopleWords(4)]).toEqual(["1 person", "0 people", "4 people"]);
  });
});
