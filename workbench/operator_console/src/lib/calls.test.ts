import { describe, expect, it } from "vitest";

import { backupWords, callFacts, callsHref, callsQuery, filterFrom, readCalls, shareWords, tierWords, type Call } from "./calls";
import { rangeFrom } from "./range";

const NOW = new Date("2026-12-28T06:00:00Z");
const CALL: Call = {
  id: "1", hour: "2026-12-28T04:30:00Z", tier: "tier-fast", model: "vertex_ai/gemini-3.5-flash", task: "chat", rank: 1, backup: false,
  module: "crm", credits: "2.0000", costUsd: "0.0021", costSource: "vendor", byok: false, inputTokens: 1200,
  outputTokens: 40, cachedTokens: 0, quantity: null, unit: null,
};
const facts = (over: Partial<Call> = {}) => Object.fromEntries(callFacts({ ...CALL, ...over }));

describe("one call", () => {
  it("🔴 names the tier, and the whole id of the vendor model", () => {
    expect(facts()).toMatchObject({ Tier: "Fast", "Vendor model": "vertex_ai/gemini-3.5-flash", "Served by": "First model", Job: "Chat", App: "CRM" });
  });
  it("says that a backup served it", () => {
    expect(backupWords({ rank: 3, backup: true })).toBe("Backup 2");
    expect(facts({ rank: 2, backup: true })["Served by"]).toBe("Backup 1");
  });
  it("🔴 an image call that starts at the second model is no backup", () => {
    expect(backupWords({ rank: 2, backup: false })).toBeNull();
    expect(facts({ rank: 2, task: "vision" })).toMatchObject({ "Served by": "Model 2 of the tier", Job: "Reads images" });
  });
  it("🔴 a very small cost is not a free call", () => {
    expect(facts({ costUsd: "0.00001000" })["Our cost"]).toBe("<$0.0001");
  });
  it("🔴 a value that nobody recorded is not a zero and not a guess", () => {
    expect(facts({ tier: null, model: null, rank: null, task: null, costUsd: null })).toMatchObject({
      Tier: "Not recorded", "Vendor model": "Not recorded", "Served by": "Not recorded", Job: "Not recorded", "Our cost": "Not recorded",
    });
    expect(facts({ costUsd: "0" })["Our cost"]).toBe("$0");
  });
  it("marks a cost that we computed, a key of the customer and an amount", () => {
    const f = facts({ costSource: "computed", byok: true, quantity: "3.5000", unit: "minutes", cachedTokens: 1000 });
    expect(f).toMatchObject({ "Our cost": "$0.0021, estimate", Key: "The customer's own", Amount: "3.5 minutes", "Input tokens": "1,200, 1,000 cached" });
    expect(facts({ quantity: "9", unit: "tokens" })).not.toHaveProperty("Amount");
  });
});

describe("the list", () => {
  it("a tier id never reaches the screen as it is", () => {
    expect([tierWords("tier-fast"), tierWords("tier-stt"), tierWords(null)]).toEqual(["Fast", "Speech to text", "Not recorded"]);
  });
  it("a small share is not 0%", () => {
    expect([shareWords(1, 1000), shareWords(0, 10), shareWords(1, 3), shareWords(0, 0)]).toEqual(["<1%", "0%", "33%", "0%"]);
  });
  it("🔴 a filter keeps the period, and it starts at the newest call", () => {
    const custom = rangeFrom({ range: "custom", from: "2026-12-01", to: "2026-12-09" }, NOW);
    expect(callsHref("kite", custom, { tier: "tier-fast", model: "" })).toBe(
      "/customers/kite?tab=calls&range=custom&from=2026-12-01&to=2026-12-09&tier=tier-fast",
    );
    expect(callsHref("kite", rangeFrom({}, NOW), { model: "a/b" })).toBe("/customers/kite?tab=calls&model=a%2Fb");
    // "Show older" stays on when a filter changes.
    expect(callsHref("kite", rangeFrom({ older: "1" }, NOW), { model: "a" })).toBe("/customers/kite?tab=calls&older=1&model=a");
    expect(callsQuery(custom, filterFrom({ model: ["a/b", "c"], cursor: " x " }))).toBe("from=2026-12-01&to=2026-12-09&model=a%2Fb&cursor=x");
  });
  it("refuses an answer of another shape", () => {
    const ok = { tiers: null, models: [{ key: null, calls: 1, credits: "0", costUsd: "0" }], calls: [CALL], nextCursor: null };
    expect(readCalls(ok)).toEqual(ok);
    for (const bad of [null, {}, { ...ok, calls: {} }, { ...ok, tiers: [{}] }, { ...ok, calls: [null] }]) expect(readCalls(bad)).toBeNull();
  });
});
