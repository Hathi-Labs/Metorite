// The counts of the Usage tab (operator_usage_analytics.md, USG-1). The failure
// modes: a failed read that hides the tab, an unknown count that reads as 0, and
// a module with no name.

import { describe, expect, it } from "vitest";

import { figures, knownSince, moduleIcon, moduleWords, notServed, peopleWords, readPeopleUse, totals, totalsBefore, type PeopleUse } from "./peopleUse";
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
  const TODAY = "2026-12-28";
  const range = (key: string, more = {}) => rangeFrom({ range: key, ...more }, NOW);
  const DAYS = [{ day: "2026-12-26", people: 1 }, { day: "2026-12-27", people: 4 }, { day: "2026-12-28", people: 2 }];
  const FULL: PeopleUse = { ...USE, people: 14, days: DAYS, modules: [{ module: "crm", people: 3, calls: 5000 }, { module: null, people: 0, calls: 160 }] };

  it("gives the people, the average day and the calls of the period", () => {
    expect(figures(FULL, range("30d"), TODAY).map((f) => [f.label, f.value])).toEqual([
      ["People who used AI", "14"], ["People per day", "2.3"], ["AI calls", "5,160"],
    ]);
  });
  it("🔴 a change holds the count of before, and today is not over", () => {
    const got = figures({ ...FULL, before: { people: 11, perDay: 2.31, calls: 6000 } }, range("30d"), TODAY).map((f) => f.change);
    expect(got.map((c) => [c!.way, c!.words])).toEqual([["up", "was 11"], ["same", "Same as before"], ["down", "was 6,000"]]);
    expect(got[0]!.tip).toBe("The 30 days before: 11. Today is not over");
  });
  it("🔴 a period that is over does not say that today is not over", () => {
    const before = { people: 11, perDay: 2, calls: 6000 };
    const tip = (r: ReturnType<typeof range>) => figures({ ...FULL, before }, r, TODAY)[0].change!.tip;
    expect(tip(range("last-month"))).toBe("The 30 days before: 11");
    expect(tip(range("custom", { from: "2026-12-01", to: "2026-12-27" }))).toBe("The 27 days before: 11");
    expect(tip(range("month"))).toContain("Today is not over");
  });
  it("🔴 a day that has not come yet does not lower the average", () => {
    const days = [...DAYS, { day: "2026-12-29", people: 0 }, { day: "2026-12-30", people: 0 }];
    expect(figures({ ...FULL, days }, range("custom", { from: "2026-12-26", to: "2026-12-30" }), TODAY)[1].value).toBe("2.3");
  });
  it("🔴 shows no change when a day of the window before is not known", () => {
    expect(figures(FULL, range("30d"), TODAY).every((f) => f.change === null)).toBe(true);
    expect(totalsBefore(null, "2026-10-30", TODAY)).toBeNull();
    expect(totalsBefore({ ...FULL, knownFrom: "2026-10-31" }, "2026-10-30", TODAY)).toBeNull();
    expect(totalsBefore({ ...FULL, people: null }, "2026-10-30", TODAY)).toBeNull();
    expect(totalsBefore({ ...FULL, knownFrom: "2026-10-30" }, "2026-10-30", TODAY)).toEqual({ people: 14, perDay: 7 / 3, calls: 5160 });
  });
  it("🔴 a window that the start date cuts gives no change, and older records give it back", () => {
    const cut = (countsFrom: string | null) => totalsBefore({ ...FULL, countsFrom }, "2026-10-30", TODAY);
    expect(cut("2026-10-31")).toBeNull();
    expect(cut("2026-12-29")).toBeNull();
    expect(cut("2026-10-30")).toMatchObject({ people: 14 });
    expect(cut(null)).toMatchObject({ people: 14 });
  });
  it("🔴 the average holds the days from the start date only", () => {
    const days = [{ day: "2026-12-26", people: 0 }, { day: "2026-12-27", people: 0 }, { day: "2026-12-28", people: 5 }];
    const perDay = (countsFrom?: string | null) => totals({ ...USE, days, countsFrom }, "2026-12-28")!.perDay;
    expect([perDay("2026-12-28"), perDay("2026-12-27")]).toEqual([5, 2.5]);
    expect(perDay(null)).toBe(perDay());
    expect(perDay()).toBeCloseTo(5 / 3);
    // A start date after today: no counted day yet.
    expect(perDay("2026-12-29")).toBe(0);
  });
  it("🔴 a period with no known day says Not known, and never 0", () => {
    const none = { ...USE, people: null, days: [], modules: [], before: { people: 1, perDay: 1, calls: 1 } };
    for (const f of figures(none, range("30d"), TODAY)) expect(f).toMatchObject({ value: "Not known", change: null });
    expect(knownSince({ ...none, knownFrom: "2026-12-29" }, range("90d"), "2026-12-28")).toBeNull();
    // Last month ends before the first known day.
    expect(knownSince({ ...none, knownFrom: "2026-12-27" }, range("last-month"), "2026-12-28")).toBeNull();
  });
  it("an empty period is 0, and it can fall from a count", () => {
    const f = figures({ ...USE, people: 0, days: [], modules: [], before: { people: 3, perDay: 1, calls: 9 } }, range("7d"), TODAY);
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
