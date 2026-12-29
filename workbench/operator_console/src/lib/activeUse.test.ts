// The read of the use of the platform (operator_usage_analytics.md, USG-3). The
// failure modes: an unknown count that reads as 0, a change with nothing to
// compare with, and an act with no name.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { activeUsePath, actWords, changeOf, hasRecord, minutesWords, readActiveUse, shareWords, type ActiveUse } from "./activeUse";
import { rangeFrom } from "./range";

const USE: ActiveUse = {
  windowDays: 30, tracking: "on", since: "2026-11-23", lastDay: "2026-12-28", unmeasuredDays: 1, minutes: 100,
  active: [{ days: 1, people: 1, before: 2, unmeasured: 0 }, { days: 7, people: 2, before: 1, unmeasured: 0 },
    { days: 30, people: 3, before: null, unmeasured: 1 }],
  days: [{ day: "2026-12-27", people: null }, { day: "2026-12-28", people: 1 }],
  modules: [{ module: "crm", people: 2, minutes: 90, visits: 4, share: 0.9 },
    { module: "chat", people: null, minutes: 10, visits: 1, share: null }],
  acts: [{ act: "app_made", people: 1, count: 3 }],
};
const NONE: ActiveUse = {
  windowDays: 30, tracking: "never", since: null, lastDay: null, unmeasuredDays: null, minutes: null,
  active: [1, 7, 30].map((days) => ({ days, people: null, before: null, unmeasured: null })), days: [], modules: [], acts: [],
};

describe("the call", () => {
  const now = new Date("2026-12-28T06:00:00Z");
  it("carries the period, and the older records only when the page asked for them", () => {
    expect(activeUsePath("acme", rangeFrom({}, now))).toBe("/admin/usage/active?days=30&org_slug=acme");
    expect(activeUsePath("a&b", rangeFrom({ range: "7d", older: "1" }, now)))
      .toBe("/admin/usage/active?days=7&older=true&org_slug=a%26b");
  });
});

describe("the answer", () => {
  it("is taken as it is, also with no record", () => {
    expect(readActiveUse(USE)).toBe(USE);
    expect(readActiveUse(NONE)).toBe(NONE);
    expect([hasRecord(USE), hasRecord(NONE)]).toEqual([true, false]);
  });
  it("🔴 a wrong or missing count is no answer, and never a 0", () => {
    const wrong: unknown[] = [
      null, "x", {}, { ...USE, minutes: undefined }, { ...USE, since: undefined }, { ...USE, since: "today" },
      { ...USE, active: USE.active.slice(1) }, { ...USE, active: [USE.active[1], USE.active[0], USE.active[2]] },
      { ...USE, active: USE.active.map((a) => ({ days: a.days, people: a.people })) },
      { ...USE, days: [{ day: "2026-12-28" }] }, { ...USE, tracking: "off" }, { ...USE, tracking: undefined },
      { ...USE, unmeasuredDays: undefined }, { ...USE, active: USE.active.map(({ unmeasured: _, ...a }) => a) }, { ...USE, days: [null] }, { ...USE, days: null },
      { ...USE, modules: [{ ...USE.modules[0], minutes: "90" }] }, { ...USE, modules: [{ ...USE.modules[0], share: 1.2 }] },
      { ...USE, acts: [{ act: "app_made", people: 1 }] }, { ...USE, acts: [{ people: 1, count: 1 }] },
    ];
    for (const body of wrong) expect(readActiveUse(body), JSON.stringify(body)).toBeNull();
  });
});

describe("the words", () => {
  it("a change needs both counts", () => {
    expect(USE.active.map(changeOf)).toEqual(["down", "up", null]);
    expect(changeOf({ people: 0, before: 0 })).toBe("same");
    expect(changeOf({ people: null, before: 4 })).toBeNull();
  });
  it("minutes are an estimate", () => {
    expect([0, 1, 59, 60, 90, 600, 75_000].map(minutesWords)).toEqual([
      "under 1 min", "about 1 min", "about 59 min", "about 1 h", "about 1.5 h", "about 10 h", "about 1,250 h"]);
  });
  it("a small share is not 0", () => {
    expect([null, 0, 0.004, 0.344, 1].map(shareWords)).toEqual(["Not known", "0%", "under 1%", "34%", "100%"]);
  });
  it("🔴 each act of the closed list of the Console has a name", () => {
    const file = join(process.cwd(), "../../apps/services/customer_console/customer_console/usage_keys.py");
    const list = readFileSync(file, "utf8").match(/^ACT_KEYS = frozenset\(\{([^}]*)\}\)/m)?.[1] ?? "";
    const keys = [...list.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
    expect(keys).toHaveLength(8);
    for (const key of keys) expect(actWords(key), key).toMatch(/^[A-Z]/);
    expect(actWords("a_new_act")).toBe("a new act");
  });
});
