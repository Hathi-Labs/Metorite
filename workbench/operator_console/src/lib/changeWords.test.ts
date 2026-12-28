import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { detailWords } from "./activity";
import { splitChange } from "./changeWords";
import { SRC } from "./walk.testkit";

const NOW = new Date("2026-12-28T06:00:00Z");
const words = (detail: Record<string, unknown>) => detailWords("x", detail, NOW);

describe("a change in words", () => {
  it("says the old and the new price, and each fact once", () => {
    expect(
      words({
        tier: "tier-fast",
        task: "chat",
        pricing_mode: "priced",
        unit: "tokens",
        old: { input_credits_per_1m: "1.200000", pricing_mode: "absorbed" },
        new: { input_credits_per_1m: "1.400000", pricing_mode: "priced" },
        reason: "vendor price went up",
      }),
    ).toBe("Input price 1.2 to 1.4 · Charge absorbed to priced · tier: tier-fast · job: chat · unit: tokens · reason: vendor price went up");
  });
  it("🔴 never cuts a long list of models", () => {
    const chain = Array.from({ length: 6 }, (_, i) => `vendor/a-model-with-a-long-name-${i}`);
    const said = words({ old: { chain: [] }, new: { chain } });
    expect(said).toMatch(/^Models none to a-model-with-a-long-name-0, /);
    expect(said).toContain("a-model-with-a-long-name-5");
    expect(said).not.toMatch(/[{}[\]"…]/);
  });
  it("tells no value from zero, and a time in India", () => {
    expect(words({ old: { credits_per_unit: null }, new: { credits_per_unit: "0" } })).toBe("Price none to 0");
    expect(words({ old: { effective_from: null }, new: { effective_from: "2026-12-27T08:30:00+00:00" } })).toBe("Starts none to 27 Dec, 14:00");
    expect(words({ old: { seats_by_plan: {} }, new: { seats_by_plan: { core: 5 } } })).toBe("Seats by plan none to core 5");
  });
  it("says the status once", () => {
    expect(words({ from: "active", to: "suspended", reason: "unpaid", old: { status: "active" }, new: { status: "suspended" } })).toBe(
      "Status active to suspended · reason: unpaid",
    );
  });
  it("says when nothing changed", () => {
    expect(words({ tier: "tier-fast", old: {}, new: {}, changed: false })).toBe("Nothing changed · tier: tier-fast");
  });
  it("leaves a record with no two sides as it is", () => {
    expect(splitChange({ from: 5, to: 6 })).toEqual({ said: [], rest: { from: 5, to: 6 } });
    expect(words({ old: "a", new: "b" })).toBe("old: a · new: b");
  });
  it("has a word for each price field that the Console records", () => {
    const main = readFileSync(join(SRC, "../../../apps/services/customer_console/customer_console/main.py"), "utf8");
    const own = readFileSync(join(SRC, "lib/changeWords.ts"), "utf8");
    for (const q of ["_TIER_RATE_AT", "_TIER_MARGIN_AT", "_CREDIT_PRICE_AT"]) {
      const sql = new RegExp(`^${q} = text\\(([\\s\\S]*?)FROM`, "m").exec(main)?.[1] ?? "";
      const cols = [...sql.matchAll(/\b[a-z]+(?:_[a-z0-9]+)+\b/g)].map((m) => m[0]);
      expect(cols.length, q).toBeGreaterThan(1);
      for (const c of cols) expect(own, c).toMatch(new RegExp(`^  ${c}:`, "m"));
    }
  });
});
