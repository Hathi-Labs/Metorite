// The writes of the Models tab.

import { describe, expect, it } from "vitest";

import type { CatalogModel, FeedModel } from "./contract";
import { BOXES, addFromFeed, fillPrices, modelBody, modelDraft, modelErrors, withFeed } from "./modelForm";
import type { Sent } from "./send";

const M: CatalogModel = {
  id: "deepseek/v4", label: "deepseek/v4", provider: "deepseek", kinds: ["chat"],
  contextWindow: 128000, maxOutput: null, inputPer1M: 0.28, outputPer1M: 0.0000003, cachedInputPer1M: null,
  perMinuteUsd: null, perCharacterUsd: null, perImageUsd: null,
  inputOffpeakPer1M: 0.1, outputOffpeakPer1M: null, cachedInputOffpeakPer1M: null,
  offpeakStartUtc: "16:30", offpeakEndUtc: "00:30",
  contextTierThreshold: null, inputLongPer1M: null, outputLongPer1M: null, cachedInputLongPer1M: null,
  description: "", declared: true,
};
const F = {
  id: "deepseek/v4", provider: "deepseek", task: "chat", mode: "chat", invocation: "acompletion", streams: true, contextWindow: 64000, maxOutput: 8000,
  inputPer1M: "0.30", outputPer1M: "0.42", cachedInputPer1M: "0.07", perMinuteUsd: null, perCharacterUsd: null, perImageUsd: null,
  readsImages: true, thinksFirst: false, deprecatedOn: null, profiled: false,
} as unknown as FeedModel;

const OK: Sent<unknown> = { ok: true, status: 200, body: {}, raw: "{}" };
const NO: Sent<unknown> = { ok: false, status: 400, error: "bad unit", raw: "" };

describe("the body of a model", () => {
  it("🔴 blank is null and never 0, and a typed price is its own string", () => {
    const b = modelBody(M.id, { ...modelDraft(M), in: " 0.140 ", cached: "  " });
    expect(b.vendor_input_per_1m_usd).toBe("0.140");
    expect(b.vendor_cached_input_per_1m_usd).toBeNull();
    expect(b.label).toBeNull();
  });

  it("🔴 sends each box: the route replaces the whole row (H-78)", () => {
    const b = modelBody(M.id, modelDraft(M));
    for (const name of [...Object.values(BOXES), "offpeak_start_utc", "offpeak_end_utc", "reads_images", "thinks_first", "description", "label"]) {
      expect(b, name).toHaveProperty(name);
    }
    expect(b).toMatchObject({ vendor_input_offpeak_per_1m_usd: "0.1", offpeak_start_utc: "16:30", context_window: "128000" });
  });

  it("writes a tiny price in plain digits", () => {
    expect(modelDraft(M).out).toBe("0.0000003");
  });
});

describe("withFeed", () => {
  it("🔴 fills the boxes, and leaves the cheaper hours alone", () => {
    const d = withFeed(modelDraft(M), F);
    expect(d).toMatchObject({ in: "0.30", out: "0.42", cached: "0.07", images: true });
    expect(d).toMatchObject({ inOff: "0.1", offStart: "16:30" });
  });
});

describe("modelErrors", () => {
  it("🔴 refuses what is not a number, in each box", () => {
    // "3,50" once became null with no word, and took the price off the model.
    for (const k of Object.keys(BOXES)) {
      expect(modelErrors({ ...modelDraft(M), [k]: "3,50" })).toEqual({ [k]: "Not a number" });
    }
  });

  it("asks for both times, in UTC", () => {
    expect(modelErrors({ ...modelDraft(M), offEnd: "" })).toEqual({ offEnd: "Both times, or none" });
    expect(modelErrors({ ...modelDraft(M), offStart: "4pm" })).toEqual({ offStart: "HH:MM, in UTC" });
    expect(modelErrors(modelDraft(M))).toEqual({});
  });
});

describe("addFromFeed", () => {
  const run = async (f: FeedModel, answer: (p: string) => Sent<unknown>) => {
    const paths: string[] = [];
    const out = await addFromFeed(f, async (p) => {
      paths.push(p.split("/").pop() as string);
      return answer(p);
    });
    return { out, paths };
  };

  it("adds the job, then the facts", async () => {
    expect(await run(F, () => OK)).toEqual({ out: { added: true, problem: null }, paths: ["capabilities", "profiles"] });
  });

  it("🔴 keeps our own facts for a model that we priced before", async () => {
    expect(await run({ ...F, profiled: true }, () => OK)).toEqual({ out: { added: true, problem: null }, paths: ["capabilities"] });
  });

  it("🔴 a half save says what landed", async () => {
    const { out } = await run(F, (p) => (p.endsWith("profiles") ? NO : OK));
    expect(out).toEqual({ added: true, problem: "deepseek/v4 has no price yet. Set it on the model. bad unit" });
  });

  it("writes no facts for a model that was refused", async () => {
    expect(await run(F, () => NO)).toEqual({ out: { added: false, problem: "deepseek/v4 not added. bad unit" }, paths: ["capabilities"] });
  });
});

describe("fillPrices", () => {
  it("counts what landed, and goes on after a refusal", async () => {
    let n = 0;
    const out = await fillPrices([F, F, F], async () => (++n === 2 ? NO : OK));
    expect(out).toEqual({ done: 2, failed: ["deepseek/v4: bad unit"] });
  });
});
