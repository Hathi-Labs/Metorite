// The counts of the Usage tab (operator_usage_analytics.md, USG-1). The failure
// modes: a failed read that hides the tab, a missing count that reads as 0, and
// a module with no name.

import { describe, expect, it } from "vitest";

import { moduleWords, notServed, peopleWords, readPeopleUse } from "./peopleUse";

const USE = {
  windowDays: 7, people: 2, people7: 2, people30: 3, unprovedCalls: 4,
  days: [{ day: "2026-12-28", people: 2, unprovedCalls: 4 }],
  modules: [{ module: "crm", people: 1, calls: 5 }, { module: null, people: 1, calls: 1 }],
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
  it("reads a full answer, and an empty one", () => {
    expect(readPeopleUse(USE)).toMatchObject({ people: 2, people30: 3 });
    expect(readPeopleUse({ ...USE, people: 0, days: [], modules: [] })).not.toBeNull();
  });
  it("🔴 a missing or a wrong count is no answer, and never a 0", () => {
    for (const over of [
      { people: undefined }, { people7: "2" }, { people30: null }, { unprovedCalls: -1 }, { days: undefined },
      { modules: {} }, { days: [{ day: "2026-12-28" }] }, { modules: [null] }, { modules: [{ module: "crm", people: 1 }] },
    ]) expect(readPeopleUse({ ...USE, ...over }), JSON.stringify(over)).toBeNull();
    for (const body of [null, [], "x", {}]) expect(readPeopleUse(body)).toBeNull();
  });
});

describe("the words", () => {
  it("names a module as the product does, and a gap as Unknown", () => {
    expect(["crm", "custom-app", "team-chats", null].map(moduleWords)).toEqual(["CRM", "Custom apps", "Team chats", "Unknown"]);
    expect([peopleWords(1), peopleWords(0), peopleWords(4)]).toEqual(["1 person", "0 people", "4 people"]);
  });
});
