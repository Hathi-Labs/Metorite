// What Save sends from the tier drawer, and what it says about a half save.

import { describe, expect, it } from "vitest";

import type { Tier, TierMargin, TierRate } from "./contract";
import type { TierPriceRow } from "./priceRows";
import type { Sent } from "./send";
import { type TierDraft, draftErrors, draftOf, landed, runPlan, savePlan } from "./tierSave";

const row = (over: Partial<TierPriceRow> = {}): TierPriceRow => ({
  tier: { slug: "tier-fast", label: "Fast" } as Tier,
  task: "chat",
  unit: "tokens",
  tokenPriced: true,
  primary: null,
  primaryId: "deepseek/v4",
  rate: null,
  margin: null,
  ...over,
});
const was = draftOf(["deepseek/v4"], row());
const plan = (d: Partial<TierDraft>, r: TierPriceRow | null = row(), from = was) => savePlan("tier-fast", "chat", { ...from, ...d }, from, r);
const PRICED = { mode: "priced", input: "10", output: "20", cached: "1" } as const;

describe("draftOf", () => {
  it("🔴 a tier that nobody priced opens as No price, with empty boxes", () => {
    expect(was).toMatchObject({ mode: "unpriced", input: "", output: "", cached: "" });
  });

  it("🔴 free and no price open with empty boxes, so Paid needs a typed number", () => {
    for (const mode of ["absorbed", "unpriced"]) {
      const saved = row({ rate: { mode, inputPer1m: "0", outputPer1m: "0", cachedInputPer1m: "0", creditsPerUnit: "0" } as TierRate });
      const d = draftOf(["a/b"], saved);
      expect(d).toMatchObject({ input: "", output: "", cached: "", perUnit: "" });
      expect(Object.keys(draftErrors({ ...d, mode: "priced" }, d, saved))).toEqual(["input", "output", "cached"]);
    }
  });

  it("reads the goal in percent", () => {
    const d = draftOf([], row({ margin: { marginMultiplier: "2.5", marginFloor: "0.4" } as TierMargin }));
    expect(d).toMatchObject({ keep: "60", floor: "40" });
  });
});

describe("savePlan", () => {
  it("sends nothing when nothing changed", () => {
    expect(plan({})).toEqual([]);
  });

  it("🔴 posts the WHOLE chain, never the first model alone", () => {
    expect(plan({ chain: ["openai/gpt", "deepseek/v4"] })).toEqual([
      { part: "Models", path: "/api/operator/catalog/bindings", method: "POST", body: { tier: "tier-fast", task: "chat", models: ["openai/gpt", "deepseek/v4"] } },
    ]);
  });

  it("🔴 an empty chain is the DELETE, and it sends no price (H-178)", () => {
    expect(plan({ chain: [], ...PRICED })).toEqual([
      { part: "Models", path: "/api/operator/catalog/bindings", method: "DELETE", body: { tier: "tier-fast", task: "chat" } },
    ]);
  });

  it("🔴 sends a price per million, and never both scales", () => {
    const [s] = plan(PRICED);
    expect(s).toEqual({
      part: "Price",
      path: "/api/operator/catalog/tier-rates",
      method: "POST",
      body: { tier: "tier-fast", task: "chat", unit: "tokens", pricing_mode: "priced", input_per_1m: "10", output_per_1m: "20", cached_input_per_1m: "1", credits_per_unit: "0" },
    });
    expect(JSON.stringify(s)).not.toContain("1k");
  });

  it("sends a voice price per unit, with zero for each token box", () => {
    const [s] = plan({ mode: "priced", perUnit: "3", input: "9" }, row({ tokenPriced: false, unit: "minutes" }));
    expect(s.body).toMatchObject({ credits_per_unit: "3", input_per_1m: "0", output_per_1m: "0", cached_input_per_1m: "0" });
  });

  it("free sends zeros, because the Console refuses a number beside it", () => {
    const from = { ...was, ...PRICED };
    expect(plan({ mode: "absorbed" }, row(), from)[0].body).toMatchObject({ pricing_mode: "absorbed", input_per_1m: "0", cached_input_per_1m: "0" });
  });

  it("🔴 a blank goal goes up as null, never 0", () => {
    const from = { ...was, keep: "60", floor: "40" };
    expect(plan({ keep: "", floor: "" }, row(), from)).toEqual([
      { part: "Goal", path: "/api/operator/catalog/tier-margins", method: "POST", body: { tier: "tier-fast", margin_multiplier: null, margin_floor: null } },
    ]);
  });

  it("the models go first, then the price, then the goal", () => {
    expect(plan({ chain: ["openai/gpt"], ...PRICED, keep: "50" }).map((s) => s.part)).toEqual(["Models", "Price", "Goal"]);
  });

  it("sends no price for a tier that cannot have one", () => {
    expect(plan(PRICED, null)).toEqual([]);
  });
});

describe("draftErrors", () => {
  const errors = (d: Partial<TierDraft>, r = row(), from = was) => draftErrors({ ...from, ...d }, from, r);

  it("🔴 refuses a blank box. 0 is typed, never assumed", () => {
    // A skipped cached box once billed each cached token at nothing.
    expect(errors({ ...PRICED, cached: " " })).toEqual({ cached: "Blank is not zero" });
    expect(errors({ ...PRICED, cached: "0" })).toEqual({});
  });

  it("refuses a word and a negative price", () => {
    expect(errors({ ...PRICED, input: "3,50", output: "-1" })).toEqual({ input: "Not a number", output: "Not a number" });
  });

  it("asks only for the one box of a voice tier", () => {
    expect(errors({ mode: "priced" }, row({ tokenPriced: false, unit: "minutes" }))).toEqual({ perUnit: "Blank is not zero" });
  });

  it("an old price never blocks a new model", () => {
    const from = draftOf(["a/b"], row({ rate: { mode: "priced", inputPer1m: "1", outputPer1m: "1", cachedInputPer1m: "" } as TierRate }));
    expect(errors({ chain: ["c/d"] }, row(), from)).toEqual({});
  });

  it("a goal of 100 asks for an infinite price", () => {
    expect(errors({ keep: "100", floor: "x" })).toEqual({ keep: "0 to 99", floor: "0 to 99" });
  });
});

describe("runPlan", () => {
  const steps = plan({ chain: ["openai/gpt"], ...PRICED, keep: "50" });
  const no: Sent<unknown> = { ok: false, status: 403, error: "needs admin", raw: "" };

  it("🔴 names the part that failed and the part that landed, and stops", async () => {
    const seen: string[] = [];
    const out = await runPlan(steps, async (path) => {
      seen.push(path);
      return path.endsWith("tier-rates") ? no : { ok: true, status: 200, body: {}, raw: "{}" };
    });
    expect(out).toEqual({ saved: ["Models"], error: "Price not saved. Models saved. needs admin" });
    expect(seen).toHaveLength(2);
  });

  it("claims nothing when the first write fails", async () => {
    expect(await runPlan(steps, async () => no)).toEqual({ saved: [], error: "Models not saved. needs admin" });
  });

  it("🔴 does not say \"not saved\" when no answer came", async () => {
    const lost: Sent<unknown> = { ok: false, status: 0, error: "No answer. Reload to see if it was saved.", raw: "" };
    expect((await runPlan(steps, async () => lost)).error).toBe("Models not known. No answer. Reload to see if it was saved.");
  });

  it("the next Save sends only the rest", () => {
    const d: TierDraft = { ...was, chain: ["openai/gpt"], ...PRICED };
    expect(savePlan("tier-fast", "chat", d, landed(was, d, ["Models"]), row()).map((s) => s.part)).toEqual(["Price"]);
  });
});
