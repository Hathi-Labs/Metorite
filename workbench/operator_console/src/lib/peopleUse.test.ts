// The counts of the Usage tab (operator_usage_analytics.md, USG-1). The failure
// modes: a failed read that hides the tab, an unknown count that reads as 0, and
// a module with no name.

import { describe, expect, it } from "vitest";

import { figures, knownSince, moduleIcon, moduleWords, notServed, peopleWords, readPeopleUse, totalsBefore, type PeopleUse } from "./peopleUse";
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
  const DAYS = [{ day: "2026-12-26", people: 1 }, { day: "2026-12-27", people: 4 }, { day: "2026-12-28", people: 2 }];
  const FULL: PeopleUse = { ...USE, people: 14, days: DAYS, modules: [{ module: "crm", people: 3, calls: 5000 }, { module: null, people: 0, calls: 160 }] };

  it("gives the people, the average day and the calls of the period", () => {
    expect(figures(FULL, 30).map((f) => [f.label, f.value])).toEqual([
      ["People who used AI", "14"], ["People per day", "2.3"], ["AI calls", "5,160"],
    ]);
  });
  it("🔴 a change holds the count of before, and today is not over", () => {
    const got = figures({ ...FULL, before: { people: 11, perDay: 2.31, calls: 6000 } }, 30).map((f) => f.change);
    expect(got.map((c) => [c!.way, c!.words])).toEqual([["up", "was 11"], ["same", "Same as before"], ["down", "was 6,000"]]);
    expect(got[0]!.tip).toBe("The 30 days before: 11. Today is not over");
  });
  it("🔴 shows no change when a day of the window before is not known", () => {
    expect(figures(FULL, 30).every((f) => f.change === null)).toBe(true);
    expect(totalsBefore(null, "2026-10-30")).toBeNull();
    expect(totalsBefore({ ...FULL, knownFrom: "2026-10-31" }, "2026-10-30")).toBeNull();
    expect(totalsBefore({ ...FULL, people: null }, "2026-10-30")).toBeNull();
    expect(totalsBefore({ ...FULL, knownFrom: "2026-10-30" }, "2026-10-30")).toEqual({ people: 14, perDay: 7 / 3, calls: 5160 });
  });
  it("🔴 a period with no known day says Not known, and never 0", () => {
    const none = { ...USE, people: null, days: [], modules: [], before: { people: 1, perDay: 1, calls: 1 } };
    for (const f of figures(none, 30)) expect(f).toMatchObject({ value: "Not known", change: null });
    expect(knownSince({ ...none, knownFrom: "2026-12-29" }, range("90d"), "2026-12-28")).toBeNull();
  });
  it("an empty period is 0, and it can fall from a count", () => {
    const f = figures({ ...USE, people: 0, days: [], modules: [], before: { people: 3, perDay: 1, calls: 9 } }, 7);
    expect(f.map((x) => [x.value, x.change!.way])).toEqual([["0", "down"], ["0", "down"], ["0", "down"]]);
  });
  it("gives the figures, the table and the chart the same day", () => {
    const since = (key: string, more = {}) => knownSince({ ...USE, knownFrom: "2026-12-10" }, range(key, more), "2026-12-28");
    expect([since("7d"), since("30d"), since("month")]).toEqual([null, "2026-12-10", "2026-12-10"]);
    expect(since("custom", { from: "2026-12-10", to: "2026-12-12" })).toBeNull();
  });
});

describe("the words", () => {
  it("names a module as the product does, and a gap as Unknown", () => {
    expect(["crm", "custom-app", "team-chats", null].map(moduleWords)).toEqual(["CRM", "Custom apps", "Team chats", "Unknown"]);
    expect(["crm", "custom-app", null, "constructor"].map(moduleIcon)).toEqual(["crm", "apps", "other", "other"]);
    expect([peopleWords(1), peopleWords(0), peopleWords(4)]).toEqual(["1 person", "0 people", "4 people"]);
  });
});
