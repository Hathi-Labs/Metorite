// What the Usage tab says (operator_usage_analytics.md, USG-1).

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { PeopleUse } from "@/lib/peopleUse";
import { rangeFrom } from "@/lib/range";
import type { Got } from "./load";
import Usage from "./Usage";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => {} }) }));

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
    expect(words(ok())).toMatch(/Estimate People who used AI 4 /);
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
  it("shows the count of the period before, and nothing when it is not known", () => {
    expect(words(ok())).not.toMatch(/\bwas\b|Same as before/);
    const html = ok({ before: { people: 3, perDay: 2.5, calls: 1000 } });
    expect(words(html)).toContain("People who used AI 4 was 3 People per day 2.5 Same as before AI calls 942 was 1,000");
    expect(html).toContain('data-way="up" data-tip="The 30 days before: 3. Today is not over"');
    expect(html).toContain('data-way="down"');
  });
  it("🔴 each figure and each title says since when, and no bar is from before", () => {
    const html = ok({ knownFrom: "2026-12-27" }, { range: "90d" });
    const text = words(html);
    expect(text).toContain("People who used AI, since 27 Dec 4 People per day, since 27 Dec 2.5 AI calls, since 27 Dec 942");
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
    expect(text).toContain("People who used AI Not known People per day Not known AI calls Not known");
    expect(text).toContain("Used AI per day Not known AI use by module");
    expect(text.trim()).toMatch(/AI calls Not known$/);
    expect(text).not.toMatch(/None|since|%|29 Dec/);
  });
  it("🔴 an empty answer says None, and a failed read says so", () => {
    const empty = words(ok({ people: 0, people7: 0, people30: 0, days: [], modules: [] }));
    expect(empty).toContain("None");
    expect(empty).not.toMatch(/did not load|%|Not known/);
    const failed = words(draw({ value: null, error: "The Console answered 500." }));
    expect(failed).toContain("AI use did not load. Try again");
    expect(failed).not.toContain("None");
  });
  it("🔴 the AI use stays under the real use, with its own mark, and it says which read failed", () => {
    const both = words(renderToStaticMarkup(createElement(Usage, {
      slug: "kite", use: { value: null, error: "Late." }, active: { value: null, error: "Lost." }, range: rangeFrom({}, NOW), now: NOW,
    })));
    expect(both).toContain("Real use Real use did not load. Try again AI use Estimate AI use did not load. Try again");
    expect(words(ok())).not.toMatch(/Real use|AI use Estimate/);
  });
  it("says it when more people used AI than were active, and when a call has no person", () => {
    const real = (people: number) => ({
      windowDays: 30, tracking: "on" as const, since: "2026-10-01", lastDay: "2026-12-28", unmeasuredDays: 0, minutes: 0,
      active: [1, 7, 30].map((days) => ({ days, people, before: people, unmeasured: 0, atLeast: false })), days: [], modules: [], acts: [],
    });
    const with_ = (people: number) => words(renderToStaticMarkup(createElement(Usage, {
      slug: "kite", use: { value: USE, error: null }, active: { value: real(people), error: null }, range: rangeFrom({}, NOW), now: NOW,
    })));
    expect(with_(0)).toContain("people used AI and 0 were active. AI use is an estimate, and real use can be an hour late.");
    expect(with_(9)).not.toContain("were active");
    expect(words(ok())).toContain("Some AI calls run with no person, or the person is not known.");
    expect(words(ok({ modules: [USE.modules[0]] }))).not.toContain("Some AI calls");
  });
  it("keeps the tab when the period changes", () => {
    expect(ok()).toContain("/customers/kite?tab=usage&amp;range=7d");
  });
});
