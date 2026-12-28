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
  people: 4, people7: 3, people30: 5, unprovedCalls: 12,
  days: [{ day: "2026-12-27", people: 1, unprovedCalls: 0 }, { day: "2026-12-28", people: 4, unprovedCalls: 12 }],
  modules: [{ module: "crm", people: 3, calls: 40 }, { module: null, people: 1, calls: 2 }],
};
const draw = (use: Got<PeopleUse>) =>
  renderToStaticMarkup(createElement(Usage, { slug: "kite", use, range: rangeFrom({}, NOW), now: NOW }));
const words = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const ok = (over: Partial<PeopleUse> = {}) => draw({ value: { ...USE, ...over }, error: null });

describe("the Usage tab", () => {
  it("🔴 says used AI and never active, and says that AI is a part only", () => {
    expect(words(ok())).toContain("AI is only a part of the use");
    expect(ok()).not.toMatch(/\bactive\b/i);
  });
  it("🔴 puts the count beside each percentage, and Not proved in its own row", () => {
    const rows = ok().match(/<tr[\s\S]*?<\/tr>/g)!.map((r) => words(r).trim());
    expect(rows.slice(1)).toEqual(["CRM 3 75% 40", "Unknown 1 25% 2", "Not proved — — 12"]);
    expect(ok()).toContain("Of 4 people.");
  });
  it("🔴 an empty answer says None, and a failed read says so", () => {
    const empty = words(ok({ people: 0, people7: 0, people30: 0, unprovedCalls: 0, days: [], modules: [] }));
    expect(empty).toContain("None");
    expect(empty).not.toMatch(/did not load|%/);
    const failed = words(draw({ value: null, error: "The Console answered 500." }));
    expect(failed).toContain("The use did not load. The Console answered 500.");
    expect(failed).not.toContain("None");
  });
  it("keeps the tab when the period changes", () => {
    expect(ok()).toContain("/customers/kite?tab=usage&amp;range=7d");
  });
});
