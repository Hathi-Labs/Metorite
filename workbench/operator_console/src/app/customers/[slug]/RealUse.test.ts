// What the real-use cards say (operator_usage_analytics.md, USG-3).

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { ActiveUse } from "@/lib/activeUse";
import { rangeFrom } from "@/lib/range";
import { aiAboveWords } from "@/lib/realUse";
import RealUse from "./RealUse";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => {} }) }));

const NOW = new Date("2026-12-28T06:00:00Z");
const USE: ActiveUse = {
  windowDays: 30, tracking: "on", since: "2026-10-01", lastDay: "2026-12-28", unmeasuredDays: 0, minutes: 120,
  active: [{ days: 1, people: 4, before: 6, unmeasured: 0, atLeast: false }, { days: 7, people: 9, before: 7, unmeasured: 0, atLeast: false }, { days: 30, people: 12, before: 12, unmeasured: 0, atLeast: false }],
  days: [{ day: "2026-12-27", people: 0 }, { day: "2026-12-28", people: 4 }],
  modules: [{ module: "chat", people: 4, minutes: 119, visits: 30, share: 0.9917, atLeast: false }, { module: "crm", people: null, minutes: 1, visits: 1, share: 0.0083, atLeast: false }],
  acts: [{ act: "app_made", people: 2, count: 5, atLeast: false }],
};
const NONE: Partial<ActiveUse> = {
  since: null, lastDay: null, unmeasuredDays: null, minutes: null, days: [], modules: [], acts: [],
  active: [1, 7, 30].map((days) => ({ days, people: null, before: null, unmeasured: null, atLeast: false })),
};
const draw = (use: { value: ActiveUse; error: null } | { value: null; error: string }, countsFrom: string | null = null, range = {}) =>
  renderToStaticMarkup(createElement(RealUse, { use, range: rangeFrom(range, NOW), now: NOW, countsFrom }));
const words = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
const ok = (over: Partial<ActiveUse> = {}, countsFrom: string | null = null, range = {}) =>
  draw({ value: { ...USE, ...over }, error: null }, countsFrom, range);

describe("the real-use cards", () => {
  it("say the people, the time, the modules and the acts, with each count beside its share", () => {
    const text = words(ok());
    expect(text).toContain("Active today 4 So far today Active in 7 days 9 was 7 Active in 30 days 12 Same as before");
    expect(text).toContain("about 2 h in total");
    expect(text).toContain("Module People Share of time Time, about Chat 4 99% 2 h CRM Not known &lt; 1% 1 min");
    expect(text).toContain("What people did Act Times People Apps made 5 2");
    expect(ok()).toContain('data-tip="The 7 days before: 7. Today is not over"');
  });
  it("🔴 a customer that nobody measures has one line, and no 0", () => {
    expect(words(ok({ ...NONE, tracking: "never" }))).toBe("Real use Not measured");
    expect(words(ok({ ...NONE, tracking: "stopped" }))).toBe("Real use Not measured");
  });
  it("🔴 a count that did not start yet says when it starts, and no 0", () => {
    expect(words(ok(NONE, "2027-01-02T00:00:00+05:30"))).toBe("Real use Counts start on 2 Jan");
    expect(words(ok(NONE))).toBe("Real use No counts yet");
  });
  it("🔴 a day with no record is a gap and says so, and a day with nobody is a 0", () => {
    const lost = (...days: number[]) => days.map((d) => ({ day: `2026-12-${d}`, people: null }));
    const html = ok({ unmeasuredDays: 1, days: [...lost(26), ...USE.days] });
    expect(html).toContain('data-tip="26 Dec: Not measured"');
    expect(html).toContain('data-tip="27 Dec: 0 people"');
    expect(html.match(/<i [^>]*style="height/g)).toHaveLength(2);
    // The words of the band are the words of a screen reader too.
    expect(html).toContain('3 days. Highest 28 Dec: 4 people. Not measured: 26 Dec"');
    expect(words(html)).toMatch(/^Real use 1 day not measured /);
    const band = ok({ unmeasuredDays: 3, days: [{ day: "2026-12-22", people: 1 }, ...lost(23, 24), { day: "2026-12-25", people: 1 }, ...lost(26), ...USE.days] });
    expect(band.match(/data-tip="23 Dec to 24 Dec: Not measured" data-tip-of="23 Dec to 24 Dec"/g)).toHaveLength(2);
    expect(band).toContain('Not measured: 23 Dec to 24 Dec, 26 Dec"');
    // With nobody on each other day, the gap must still show.
    const zero = ok({ unmeasuredDays: 1, days: [...lost(26), USE.days[0]] });
    expect(zero).toContain('2 days. None. Not measured: 26 Dec"');
    expect(ok()).not.toMatch(/not measured/i);
  });
  it("🔴 a count that stopped says since when, and a figure with no record is no 0", () => {
    const text = words(ok({
      tracking: "stopped", lastDay: "2026-12-20", unmeasuredDays: 8,
      active: [{ days: 1, people: null, before: null, unmeasured: 1, atLeast: false }, { days: 7, people: null, before: null, unmeasured: 7, atLeast: false }, { days: 30, people: 12, before: null, unmeasured: 8, atLeast: false }],
    }));
    expect(text).toContain("Real use Not measured since 20 Dec");
    expect(text).toContain("Active today Not measured Active in 7 days Not measured Active in 30 days 12 8 days not measured Active people per day 8 days not measured");
  });
  it("🔴 a period with no record says Not measured, and a quiet one says None", () => {
    const past = words(ok({ minutes: null, days: [], modules: [], acts: [] }, null, { range: "last-month" }));
    expect(past.match(/Not measured/g)).toHaveLength(3);
    expect(past).not.toMatch(/None|in total/);
    const quiet = words(ok({ minutes: 0, modules: [], acts: [], days: USE.days.map((d) => ({ ...d, people: 0 })) }));
    expect(quiet.match(/None/g)).toHaveLength(3);
    expect(quiet).not.toMatch(/Not measured|in total/);
  });
  it("🔴 each count of a part of its time says from which date", () => {
    const text = words(ok({ since: "2026-12-10" }));
    expect(text).toContain("Active in 7 days 9");
    expect(text).toContain("Active in 30 days, since 10 Dec 12");
    for (const title of ["Active people per day", "Use by module", "What people did"]) expect(text).toContain(`${title}, since 10 Dec`);
    expect(words(ok({ since: "2026-12-10" }, null, { range: "7d" }))).toContain("Active people per day 5");
  });
  it("🔴 a failed read says so, and it does not look like an empty one", () => {
    expect(words(draw({ value: null, error: "The Console answered 500." }))).toBe("Real use Real use did not load. Try again");
  });
  it("🔴 a day that is not over has no change", () => {
    const today = (before: number | null) => words(ok({ active: [{ days: 1, people: 4, before, unmeasured: 0, atLeast: false }, ...USE.active.slice(1)] })).split("Active in 7")[0];
    expect(today(9)).toBe("Real use Active today 4 So far today ");
    expect(today(null)).toBe(today(9));
  });
  it("🔴 a figure says how many of its days are not measured, for each period", () => {
    const [one, , month] = USE.active;
    // The box sent nothing for 20 days. The last 7 days hold no gap.
    const active = [one, { days: 7, people: 9, before: null, unmeasured: 0, atLeast: false }, { ...month, people: 5, before: null, unmeasured: 20, atLeast: false }];
    const week = words(ok({ active }, null, { range: "7d" }));
    expect(week).toContain("Active in 7 days 9 Active in 30 days 5 20 days not measured");
    expect(week).toMatch(/^Real use Active today/);
    // Each card of a period with a gap has the words over it, once.
    const all = words(ok({ active, unmeasuredDays: 20 }));
    expect(all).toMatch(/^Real use 20 days not measured Active today/);
    expect(all.match(/not measured/g)).toHaveLength(2);
  });
  it("does not warn for today alone, before its first report", () => {
    const night = {
      unmeasuredDays: 1, days: [{ day: "2026-12-27", people: 3 }, { day: "2026-12-28", people: null }],
      active: [{ days: 1, people: null, before: null, unmeasured: 1, atLeast: false }, ...[7, 30].map((days) => ({ days, people: 9, before: null, unmeasured: 1, atLeast: false }))],
    };
    expect(words(ok(night))).toContain("Real use Active today Not measured Active in 7 days 9 Active in 30 days 9 Active people");
    // A lost day of a month that ended is a gap, also just after midnight.
    const month = { ...night, days: [{ day: "2026-11-12", people: null }, { day: "2026-11-30", people: 3 }] };
    expect(words(ok(month, null, { range: "last-month" }))).toMatch(/^Real use 1 day not measured Active/);
    // Also when the lost day is the last one of that month.
    const end = { ...night, days: [{ day: "2026-11-29", people: 3 }, { day: "2026-11-30", people: null }] };
    expect(words(ok(end, null, { range: "last-month" }))).toMatch(/^Real use 1 day not measured Active/);
    // A count that stopped gets no report later, so its one lost day shows.
    const stopped = words(ok({ ...night, tracking: "stopped", lastDay: "2026-12-27" }));
    expect(stopped).toContain("Active in 7 days 9 1 day not measured");
    expect(stopped).toMatch(/Active people per day 1 day not measured/);
    // One lost day before today, and today too.
    expect(words(ok({ ...night, active: night.active.map((a) => ({ ...a, unmeasured: a.days === 1 ? 1 : 2, atLeast: false })) }))).toContain("Active in 7 days 9 2 days not measured");
    // One lost day, and today has its report.
    expect(words(ok({ active: [USE.active[0], { days: 7, people: 9, before: null, unmeasured: 1, atLeast: false }, USE.active[2]] }))).toContain("Active in 7 days 9 1 day not measured");
  });
  it("🔴 says that the figures end today, when the period does not", () => {
    expect(words(ok({}, null, { range: "last-month" }))).toContain("Active in 7 days to today 9");
    expect(words(ok())).not.toContain("to today");
    expect(words(ok({}, null, { range: "month" }))).not.toContain("to today");
    // The full colour is for today alone, and not for the last bar of a past month.
    expect(ok().match(/<i class="[^"]*now/g)).toHaveLength(1);
    expect(ok({ days: [{ day: "2026-11-30", people: 3 }] }, null, { range: "last-month" })).not.toMatch(/<i class="[^"]*now/);
  });
  it("🔴 the line of more AI than real use names its window and both counts, and a gap never makes it", () => {
    const ai = (people7: number | null, people30: number | null) => ({ people: 1, people7, people30, knownFrom: null, days: [], modules: [] });
    const real = (people: number | null, unmeasured: number | null, since = "2026-10-01") => ({
      ...USE, since, active: [USE.active[0], { days: 7, people, before: null, unmeasured, atLeast: false }, { days: 30, people: 12, before: 12, unmeasured: 0, atLeast: false }],
    });
    const line = (use: ActiveUse, a: ReturnType<typeof ai>) => aiAboveWords(use, a, NOW);
    const tail = " AI use is an estimate, and real use can be an hour late.";
    expect(line(real(9, 0), ai(10, 12))).toBe(`In the last 7 days, 10 people used AI and 9 were active.${tail}`);
    expect(line(real(1, 0), ai(2, 12))).toBe(`In the last 7 days, 2 people used AI and 1 was active.${tail}`);
    expect(line(real(0, 0), ai(1, 12))).toBe(`In the last 7 days, 1 person used AI and 0 were active.${tail}`);
    expect(line(real(3, 0), ai(3, 13))).toBe(`In the last 30 days, 13 people used AI and 12 were active.${tail}`);
    expect(line(real(3, 0), ai(3, 12))).toBeNull();
    expect(line(real(0, 1), ai(3, 3))).toBeNull();
    expect(line(real(null, null), ai(3, 3))).toBeNull();
    expect(line(real(0, 0, "2026-12-24"), ai(3, 30))).toBeNull();
    // The first measured day is a part of a day, so it must be before the window.
    expect(line(real(0, 0, "2026-12-22"), ai(3, 12))).toBeNull();
    expect(line(real(0, 0, "2026-12-21"), ai(3, 12))).not.toBeNull();
    expect(line(real(0, 0), ai(null, null))).toBeNull();
  });
});
