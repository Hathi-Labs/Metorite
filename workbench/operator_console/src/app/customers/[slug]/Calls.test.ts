// What the Calls tab says (task 156).

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { Call, CallFilter, Calls } from "@/lib/calls";
import { rangeFrom } from "@/lib/range";
import CallsTab from "./Calls";
import type { Got } from "./load";

const NOW = new Date("2026-12-28T06:00:00Z");
const call = (over: Partial<Call> = {}): Call => ({
  id: "1", hour: "2026-12-28T04:30:00Z", tier: "tier-fast", model: "gemini/gemini-3.5-flash", task: "chat", rank: 1, backup: false,
  module: "crm", credits: "2", costUsd: "0.02", costSource: "vendor", byok: false, inputTokens: 1, outputTokens: 1,
  cachedTokens: 0, quantity: null, unit: null, ...over,
});
const total = (key: string | null, calls: number) => ({ key, calls, credits: String(calls * 2), costUsd: "0.5" });
const SHOWN: Calls = {
  tiers: [total("tier-fast", 3), total(null, 1)],
  models: [total("gemini/gemini-3.5-flash", 2), total("vertex_ai/gemini-3.5-flash", 1), total(null, 1)],
  calls: [call(), call({ id: "2", model: "vertex_ai/gemini-3.5-flash", rank: 2, backup: true, module: null, costUsd: null })],
  nextCursor: null,
};
const NONE: CallFilter = { tier: "", model: "", cursor: "" };
const draw = (over: Partial<Calls> = {}, filter: Partial<CallFilter> = {}, got?: Got<Calls>) =>
  renderToStaticMarkup(createElement(CallsTab, {
    slug: "kite", got: got ?? { value: { ...SHOWN, ...over }, error: null }, range: rangeFrom({}, NOW), filter: { ...NONE, ...filter }, now: NOW,
  }));
const words = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const rows = (html: string) => html.match(/<tr[\s\S]*?<\/tr>/g)!.map((r) => words(r).trim()).filter((r) => !/^(Tier|Vendor model|Hour) /.test(r));

describe("the Calls tab", () => {
  it("🔴 counts each tier and each vendor model, and keeps the calls with none", () => {
    expect(rows(draw()).slice(0, 5)).toEqual([
      "Fast 3 75% 6 $0.50", "Not recorded 1 25% 2 $0.50",
      "gemini/gemini-3.5-flash 2 50% 4 $0.50", "vertex_ai/gemini-3.5-flash 1 25% 2 $0.50", "Not recorded 1 25% 2 $0.50",
    ]);
  });
  it("🔴 each call names its tier, its model and the backup", () => {
    expect(rows(draw()).slice(5)).toEqual([
      "28 Dec, 10:00 2 Fast gemini/gemini-3.5-flash CRM $0.02",
      "28 Dec, 10:00 2 Fast Backup 1 vertex_ai/gemini-3.5-flash Unknown —",
    ]);
  });
  it("a total opens its calls, and a second filter stays", () => {
    const html = draw({}, { model: "a/b" });
    expect(html).toContain("/customers/kite?tab=calls&amp;tier=tier-fast&amp;model=a%2Fb");
    expect(words(html)).toContain("a/b");
  });
  it("Older keeps the filter, and a later page has no totals", () => {
    expect(draw({ nextCursor: "n2" }, { tier: "tier-fast" })).toContain("tab=calls&amp;tier=tier-fast&amp;cursor=n2");
    const later = draw({ tiers: null, models: null }, { cursor: "n2" });
    expect(words(later)).toContain("Newest");
    expect(words(later)).not.toMatch(/Older|Calls per/);
    expect(words(draw())).not.toMatch(/Newest|Older/);
  });
  it("🔴 an empty period says None, and a failed read says so", () => {
    expect(rows(draw({ tiers: [], models: [], calls: [] }))).toEqual(["None", "None", "None"]);
    const failed = words(draw({}, {}, { value: null, error: "The Console answered 500." }));
    expect(failed).toContain("The calls did not load. The Console answered 500.");
    expect(failed).not.toContain("None");
  });
});
