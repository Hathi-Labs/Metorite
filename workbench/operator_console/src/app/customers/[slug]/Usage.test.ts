// What the Usage tab says (operator_usage_analytics.md, USG-1).

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { PeopleUse } from "@/lib/peopleUse";
import { rangeFrom } from "@/lib/range";
import type { Got } from "./load";
import Usage from "./Usage";

const NOW = new Date("2026-12-28T06:00:00Z");
const USE: PeopleUse = {
  people: 4, people7: 3, people30: 5, knownFrom: null,
  days: [{ day: "2026-12-27", people: 1 }, { day: "2026-12-28", people: 4 }],
  modules: [{ module: "crm", people: 3, calls: 40 }, { module: "email", people: 0, calls: 900 }, { module: null, people: 1, calls: 2 }],
};
const draw = (use: Got<PeopleUse>, range = {}) =>
  renderToStaticMarkup(createElement(Usage, { slug: "kite", use, range: rangeFrom(range, NOW), now: NOW }));
const words = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const ok = (over: Partial<PeopleUse> = {}, range = {}) => draw({ value: { ...USE, ...over }, error: null }, range);
const rows = (html: string) => html.match(/<tr[\s\S]*?<\/tr>/g)!.slice(1).map((r) => words(r).trim());

describe("the Usage tab", () => {
  it("🔴 says used AI and never active, and says that the number is an estimate", () => {
    expect(words(ok())).toContain("People who used AI Estimate");
    expect(ok()).toContain('data-tip="Some automatic work and some AI buttons can count wrongly"');
    expect(ok()).not.toMatch(/\bactive\b/i);
  });
  it("🔴 puts the count beside each percentage, and keeps a module with automatic work only", () => {
    expect(rows(ok())).toEqual(["CRM 3 75% 40", "Email 0 0% 900", "Unknown 1 25% 2"]);
    expect(rows(ok({ people: 0, modules: [USE.modules[1]] }))).toEqual(["Email 0 0% 900"]);
    expect(ok()).toContain('data-tip="People who started AI"');
    expect(ok()).toContain('data-tip="By people and automatic"');
    expect(ok()).toContain("Of 4 people.");
  });
  it("shows the figure of a period that is not 7 or 30 days", () => {
    expect(words(ok())).not.toContain("Last 90 days");
    expect(words(ok({}, { range: "90d" }))).toContain("Last 90 days 4");
  });
  it("🔴 each figure and each title says since when, and no bar is from before", () => {
    const html = ok({ knownFrom: "2026-12-27" }, { range: "90d" });
    const text = words(html);
    expect(text).toContain("Last 7 days, since 27 Dec 3 Last 30 days, since 27 Dec 5 Last 90 days, since 27 Dec 4");
    expect(text).toContain("Used AI per day, since 27 Dec");
    expect(text).toContain("AI use by module, since 27 Dec");
    expect(html.match(/data-tip="\d+ Dec: /g)).toHaveLength(2);
    // Each day of the last 7 is known, so these titles say no date.
    expect(words(ok({ knownFrom: "2026-12-10" }, { range: "7d" }))).toContain("Used AI per day 5");
  });
  it.each(["7d", "30d", "90d", "last-month"])("🔴 a period (%s) with no known day says Not known, and no date", (key) => {
    const text = words(ok({
      people: null, people7: null, people30: null, knownFrom: "2026-12-29", days: [], modules: [],
    }, { range: key }));
    expect(text).toContain("Last 7 days Not known Last 30 days Not known");
    expect(text).toContain("Used AI per day Not known AI use by module");
    expect(text.trim()).toMatch(/AI calls Not known$/);
    expect(text).not.toMatch(/None|since|%|29 Dec/);
  });
  it("🔴 an empty answer says None, and a failed read says so", () => {
    const empty = words(ok({ people: 0, people7: 0, people30: 0, days: [], modules: [] }));
    expect(empty).toContain("None");
    expect(empty).not.toMatch(/did not load|%|Not known/);
    const failed = words(draw({ value: null, error: "The Console answered 500." }));
    expect(failed).toContain("The use did not load. The Console answered 500.");
    expect(failed).not.toContain("None");
  });
  it("keeps the tab when the period changes", () => {
    expect(ok()).toContain("/customers/kite?tab=usage&amp;range=7d");
  });
});
