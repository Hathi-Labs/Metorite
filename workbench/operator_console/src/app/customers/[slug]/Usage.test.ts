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
  it("🔴 says used AI and never active, and says that AI is a part only", () => {
    expect(words(ok())).toContain("AI is only a part of the use");
    expect(ok()).not.toMatch(/\bactive\b/i);
  });
  it("🔴 puts the count beside each percentage, and keeps a module with automatic work only", () => {
    expect(rows(ok())).toEqual(["CRM 3 75% 40", "Email 0 0% 900", "Unknown 1 25% 2"]);
    expect(rows(ok({ people: 0, modules: [USE.modules[1]] }))).toEqual(["Email 0 0% 900"]);
    expect(ok()).toContain("People who started AI. Automatic work counts in calls only");
    expect(ok()).toContain("Of 4 people.");
  });
  it("shows the figure of a period that is not 7 or 30 days", () => {
    expect(words(ok())).not.toContain("Last 90 days");
    expect(words(ok({}, { range: "90d" }))).toContain("Last 90 days 4");
  });
  it("🔴 an unknown day draws no bar and says Not known, and the figure says since when", () => {
    const html = ok({ knownFrom: "2026-12-28", days: [{ day: "2026-12-27", people: null }, USE.days[1]] });
    expect(html).toContain('data-tip="27 Dec: Not known"');
    expect(html).toContain("height:0%");
    expect(words(html)).toContain("Last 7 days, since 28 Dec 3 Last 30 days, since 28 Dec 5");
  });
  it("🔴 a period that nobody recorded says Not known, and never None or 0", () => {
    const text = words(ok({
      people: null, people7: null, people30: null, knownFrom: "2026-12-29",
      days: [{ day: "2026-12-27", people: 0 }, { day: "2026-12-28", people: null }],
      modules: [{ module: "crm", people: null, calls: 7 }],
    }));
    expect(text).toContain("Last 7 days Not known Last 30 days Not known Used AI per day Not known");
    expect(text).toContain("CRM Not known — 7");
    expect(text).not.toMatch(/None|since| 0 |%/);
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
