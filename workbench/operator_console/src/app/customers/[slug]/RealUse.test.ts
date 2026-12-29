// What the real-use cards say (operator_usage_analytics.md, USG-3).

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { ActiveUse } from "@/lib/activeUse";
import { rangeFrom } from "@/lib/range";
import { aiIsAbove } from "@/lib/realUse";
import RealUse from "./RealUse";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => {} }) }));

const NOW = new Date("2026-12-28T06:00:00Z");
const USE: ActiveUse = {
  windowDays: 30, tracking: "on", since: "2026-10-01", lastDay: "2026-12-28", unmeasuredDays: 0, minutes: 120,
  active: [{ days: 1, people: 4, before: 6 }, { days: 7, people: 9, before: 7 }, { days: 30, people: 12, before: 12 }],
  days: [{ day: "2026-12-27", people: 0 }, { day: "2026-12-28", people: 4 }],
  modules: [{ module: "chat", people: 4, minutes: 119, visits: 30, share: 0.9917 }, { module: "crm", people: null, minutes: 1, visits: 1, share: 0.0083 }],
  acts: [{ act: "app_made", people: 2, count: 5 }],
};
const NONE: Partial<ActiveUse> = {
  since: null, lastDay: null, unmeasuredDays: null, minutes: null, days: [], modules: [], acts: [],
  active: [1, 7, 30].map((days) => ({ days, people: null, before: null })),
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
    expect(html.match(/<i style="height/g)).toHaveLength(2);
    // The words of the band are the words of a screen reader too.
    expect(html).toContain('3 days. Highest 28 Dec: 4 people. Not measured: 26 Dec"');
    expect(words(html)).toContain("Active people per day 1 day not measured");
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
      active: [{ days: 1, people: null, before: null }, { days: 7, people: null, before: null }, { days: 30, people: 12, before: null }],
    }));
    expect(text).toContain("Real use Not measured since 20 Dec");
    expect(text).toContain("Active today Not measured Active in 7 days Not measured Active in 30 days 12 Active");
    expect(text).toContain("8 days not measured");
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
    const today = (before: number | null) => words(ok({ active: [{ days: 1, people: 4, before }, ...USE.active.slice(1)] })).split("Active in 7")[0];
    expect(today(9)).toBe("Real use Active today 4 So far today ");
    expect(today(null)).toBe(today(9));
  });
  it("🔴 the two uses disagree only when real use is known for the whole window", () => {
    const ai = (people7: number | null, people30: number | null) => ({ people: 1, people7, people30, knownFrom: null, days: [], modules: [] });
    const real = (people: number | null, before: number | null) => ({ ...USE, active: [{ days: 1, people: 0, before: 0 }, { days: 7, people, before }, { days: 30, people: 12, before: 12 }] });
    expect(aiIsAbove(real(0, 5), ai(3, 3))).toBe(true);
    expect(aiIsAbove(real(3, 5), ai(3, 12))).toBe(false);
    expect(aiIsAbove(real(3, 5), ai(3, 13))).toBe(true);
    expect(aiIsAbove(real(0, null), ai(3, 3))).toBe(false);
    expect(aiIsAbove(real(null, null), ai(3, 3))).toBe(false);
    expect(aiIsAbove(real(0, 5), ai(null, null))).toBe(false);
  });
});
