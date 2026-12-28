// The tier table: names, groups, states and money.
//
// 🔴 A state is what a person acts on. So each case here is a table that would
// lie: a dead tier that reads Ready, or a price that nobody set that reads as
// one.

import { describe, expect, it } from "vitest";

import type { AiCatalog, CatalogModel, Tier, TierMargin, TierRate, VendorHealth } from "./contract";
import { EMPTY_CATALOG } from "./contract";
import { chainNodes, chargeOf, deadVendors, marginOf, needsLook, payText, shortModel, tierName, tierRows, usedBy } from "./tierTable";

const CREDIT = { inrPerCredit: "1", usdToInr: "100", effectiveFrom: null };

const model = (id: string, over: Partial<CatalogModel> = {}): CatalogModel =>
  ({
    id,
    label: id,
    provider: id.split("/")[0],
    kinds: ["chat"],
    declared: true,
    description: "",
    contextWindow: null,
    maxOutput: null,
    inputPer1M: 10,
    outputPer1M: 20,
    cachedInputPer1M: 5,
    perMinuteUsd: null,
    perCharacterUsd: null,
    perImageUsd: null,
    ...over,
  }) as CatalogModel;

const tier = (over: Partial<Tier> & { chain?: string[] } = {}): Tier => {
  const { chain = ["deepseek/v4", "openai/gpt"], ...rest } = over;
  const slug = rest.slug ?? "tier-fast";
  const task = rest.task === undefined ? "chat" : rest.task;
  return {
    slug,
    label: "Fast",
    blurb: "",
    registered: true,
    customerVisible: true,
    task,
    jobs: chain.length > 0 ? [{ tier: slug, task: task ?? "chat", chain: chain.map((m, i) => ({ model: m, rank: i + 1 })) }] : [],
    ...rest,
  } as Tier;
};

const RATE = { tier: "tier-fast", task: "chat", unit: "tokens", mode: "priced", inputPer1m: "2000", outputPer1m: "4000", cachedInputPer1m: "1000", creditsPerUnit: "0" } as TierRate;
const cat = (over: Partial<AiCatalog> = {}): AiCatalog => ({
  ...EMPTY_CATALOG,
  tasks: [
    { slug: "chat", label: "Chat", natural_unit: "tokens" },
    { slug: "transcribe", label: "Speech to text", natural_unit: "minutes" },
    { slug: "image", label: "Make images", natural_unit: "images" },
  ],
  models: [model("deepseek/v4"), model("deepseek/v3"), model("openai/gpt")],
  tiers: [tier()],
  tierRates: [RATE],
  creditPrice: CREDIT,
  ...over,
});
const ARMED = ["deepseek", "openai"];
const words = (c: AiCatalog, armed = ARMED) => tierRows(c, armed)[0].rows[0].states.map((s) => s.word);

describe("the rows", () => {
  it("🔴 a tier with no model still has its row, so its drawer opens (D68)", () => {
    const rows = tierRows(cat({ tiers: [tier({ chain: [] })] }), ARMED)[0].rows;
    expect(rows).toHaveLength(1);
    expect(rows[0].job.chain).toEqual([]);
  });

  it("puts each job in its group, and an unknown tier in the last one", () => {
    const c = cat({
      tiers: [
        tier({ slug: "test-x", registered: false }),
        tier({ slug: "tier-embed", task: "embed", chain: [] }),
        tier({ slug: "tier-stt", task: "transcribe", chain: [] }),
        tier({ slug: "tier-image", task: "image", chain: [] }),
        tier(),
      ],
    });
    expect(tierRows(c, ARMED).map((g) => g.group)).toEqual(["Chat", "Voice", "Images", "Behind the scenes", "Not registered"]);
  });

  it("gives no price to a tier that the Console refuses to price", () => {
    const loose = tierRows(cat({ tiers: [tier({ registered: false })] }), ARMED)[0].rows[0];
    expect(loose.price).toBeNull();
    const none = tierRows(cat({ tiers: [tier({ task: null })] }), ARMED)[0].rows[0];
    expect(none.price).toBeNull();
    expect(none.group).toBe("Not registered");
  });

  it("shows no tier id and no vendor id", () => {
    expect(tierName({ slug: "tier-stt", label: "stt" })).toBe("Speech to text");
    expect(tierName({ slug: "tier-new_thing", label: "" })).toBe("New thing");
    expect(shortModel("deepseek/v4")).toBe("v4");
    expect(shortModel("assemblyai/universal-3-5-pro/hi,en")).toBe("universal-3-5-pro/hi,en");
  });
});

describe("the state", () => {
  it("is Ready with two vendors and a price", () => {
    expect(words(cat())).toEqual(["Ready"]);
  });

  it("🔴 a model with no key is worst, and its own node is bad", () => {
    expect(words(cat(), ["openai"])[0]).toBe("No key");
    const nodes = chainNodes(tier().jobs[0], { models: cat().models, armed: ["openai"] });
    expect(nodes).toEqual([
      { label: "v4", bad: "No key" },
      { label: "gpt", bad: null },
    ]);
  });

  const dead = (status: string, machineIdentity = false) =>
    deadVendors([{ provider: "deepseek", status, machineIdentity }, { provider: "openai", status: "low" }] as VendorHealth[]);

  it("🔴 an empty account and a rejected key both stop the model, with a live key or not", () => {
    for (const [status, word] of [["out", "No credit"], ["refusing", "Key rejected"]]) {
      const row = tierRows(cat({ tiers: [tier({ chain: ["deepseek/v4"] })] }), ARMED, dead(status))[0].rows[0];
      expect(row.states[0]).toMatchObject({ word, tone: "danger" });
      expect(row.nodes[0].bad).toBe(word);
    }
    expect(dead("low")).toEqual({});
    expect(dead("refusing", true)).toEqual({ deepseek: "No identity token" });
  });

  it("🔴 a backup of another vendor that still answers makes it a warning", () => {
    const of = (...chain: string[]) => tierRows(cat({ tiers: [tier({ chain })] }), ARMED, dead("out"))[0].rows[0].states[0];
    expect(of("deepseek/v4", "openai/gpt")).toMatchObject({ word: "No credit", tone: "warn" });
    expect(of("deepseek/v4", "openai/gpt").tip).toContain("The backup answers.");
    expect(of("openai/gpt", "deepseek/v4").tip).toContain("The first model answers.");
    expect(of("deepseek/v4", "deepseek/v3").tone).toBe("danger");
    // The backup has no key, so nothing answers.
    const none = tierRows(cat(), ["deepseek"], dead("out"))[0].rows[0].states.find((s) => s.word === "No credit");
    expect(none?.tone).toBe("danger");
  });

  it("🔴 a chat model of the AI/ML API with no price is Unknown", () => {
    const c = cat({ tiers: [tier({ chain: ["aimlapi/x"] })], models: [model("aimlapi/x", { inputPer1M: null, outputPer1M: null })] });
    expect(tierRows(c, ["aimlapi"])[0].rows[0].pay.text).toBe("Unknown");
  });

  it("🔴 backups from one vendor are no backup", () => {
    expect(words(cat({ tiers: [tier({ chain: ["deepseek/v4", "deepseek/v3"] })] }))).toEqual(["One vendor"]);
    expect(words(cat({ tiers: [tier({ chain: ["deepseek/v4"] })] }))).toEqual(["No backup"]);
  });

  it("🔴 a tier that answers with no price says so, before a missing backup", () => {
    expect(words(cat({ tierRates: [], tiers: [tier({ chain: ["deepseek/v4"] })] }))).toEqual(["No price", "No backup"]);
  });

  it("does not count a tier with no model as one that bills nothing", () => {
    expect(words(cat({ tierRates: [], tiers: [tier({ chain: [] })] }))).toEqual(["No model"]);
    const off = tier({ slug: "tier-stt", task: "transcribe", chain: [], customerVisible: false });
    expect(words(cat({ tierRates: [], tiers: [off] }))).toEqual(["Off"]);
  });

  it("free on purpose is a decision, so it is no alarm", () => {
    expect(words(cat({ tierRates: [{ ...RATE, mode: "absorbed" }] }))).toEqual(["Ready"]);
  });

  it("🔴 earning under the limit is worst, and an unknown side is no alarm", () => {
    const m = (realisedMargin: string | null, marginFloor: string | null) =>
      words(cat({ tierMargins: [{ tier: "tier-fast", realisedMargin, marginFloor } as TierMargin] }));
    expect(m("0.2", "0.5")).toEqual(["Earns 20.0%"]);
    expect(m("0.01", null)).toEqual(["Ready"]);
    expect(m(null, "0.5")).toEqual(["Ready"]);
  });

  it("🔴 catches the cached price in both directions (2026-10-09)", () => {
    expect(words(cat({ tierRates: [{ ...RATE, cachedInputPer1m: "5000" }] }))).toEqual(["Cached price"]);
    expect(words(cat({ tierRates: [{ ...RATE, cachedInputPer1m: "0" }] }))).toEqual(["Cached is free"]);
  });

  it("Off needs no look, and a warning does", () => {
    const row = (word: string, tone: "off" | "warn" | "danger" | "ok") => ({ states: [{ word, tone, tip: "" }] });
    expect(needsLook(row("Off", "off"))).toBe(false);
    expect(needsLook(row("Ready", "ok"))).toBe(false);
    expect(needsLook(row("No price", "warn"))).toBe(true);
    expect(needsLook(row("No key", "danger"))).toBe(true);
  });
});

describe("the money", () => {
  const row = (c: AiCatalog) => tierRows(c, ARMED)[0].rows[0];

  it("reads per million tokens, in rupees", () => {
    const r = row(cat());
    expect(r.pay.text).toBe("₹1,000 / ₹2,000");
    expect(r.charge.text).toBe("₹2,000 / ₹4,000");
    expect(r.margin.text).toBe("50%");
  });

  it("🔴 an unknown cost is Unknown, never zero, and so is its margin", () => {
    const blind = row(cat({ models: [model("deepseek/v4", { inputPer1M: null, outputPer1M: null, cachedInputPer1M: null }), model("openai/gpt")] }));
    expect(blind.pay).toMatchObject({ text: "Unknown", tone: "warn" });
    expect(blind.margin).toMatchObject({ text: "Unknown", tone: "muted" });
  });

  it("a vendor that states its own cost is not unknown", () => {
    const c = cat({ tiers: [tier({ chain: ["openrouter/x"] })], models: [model("openrouter/x", { inputPer1M: null, outputPer1M: null })] });
    expect(row(c).pay.text).toBe("Per call");
  });

  it("🔴 no price and free are two different words", () => {
    expect(row(cat({ tierRates: [] })).charge).toMatchObject({ text: "None", tone: "warn" });
    expect(row(cat({ tierRates: [{ ...RATE, mode: "absorbed" }] })).charge.text).toBe("Free");
  });

  it("with no credit price it shows dollars and credits, and no rupee", () => {
    const r = row(cat({ creditPrice: null }));
    expect(r.pay.text).toBe("$10 / $20");
    expect(r.charge.text).toBe("2,000 / 4,000 credits");
    expect(r.margin.text).toBe("Unknown");
  });

  it("names the unit of a voice price", () => {
    const m = model("groq/whisper", { inputPer1M: null, outputPer1M: null, perMinuteUsd: 0.0006 });
    expect(payText(m, "transcribe", "minutes", CREDIT)).toBe("₹0.06 / min");
    expect(payText(m, "transcribe", "minutes", null)).toBe("$0.0006 / min");
  });

  it("a loss reads as danger", () => {
    const r = row(cat({ tierRates: [{ ...RATE, inputPer1m: "500" }] }));
    expect(marginOf(r.price!, CREDIT).tone).toBe("danger");
    expect(chargeOf(r.price!, CREDIT).tone).toBeNull();
  });
});

describe("usedBy", () => {
  it("finds each tier, first choices first, and one time each", () => {
    const tiers = [
      tier({ slug: "tier-a", label: "Alpha", chain: ["openai/gpt", "deepseek/v4"] }),
      tier({ slug: "tier-z", label: "Zed", chain: ["deepseek/v4"] }),
    ];
    expect(usedBy("deepseek/v4", tiers)).toEqual([
      { slug: "tier-z", name: "Zed", rank: 1 },
      { slug: "tier-a", name: "Alpha", rank: 2 },
    ]);
    expect(usedBy("groq/none", tiers)).toEqual([]);
  });
});
