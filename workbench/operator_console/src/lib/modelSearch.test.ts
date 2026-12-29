// Finding a model in a catalog of hundreds.
//
// ⚠️ **The subject is the number ON the chip.** A filter that returns the wrong
// rows is noticed in a second. A facet count that promises fourteen results and
// delivers none is believed, and it is the one people plan around.

import { describe, expect, it } from "vitest";

import { MODEL_KINDS, type CatalogModel, type ModelKind } from "./contract";
import {
  
  
  
  
  
  formatTokens,
  
  
  
  matchesQuery,
  
  
  retirementOf,
  
  
  
  sortModels,
  statusOf,
  
} from "./modelSearch";

const m = (
  id: string,
  kinds: CatalogModel["kinds"],
  over: Partial<CatalogModel> = {},
): CatalogModel => ({
  id,
  label: id.split("/")[1] ?? id,
  provider: id.split("/")[0],
  kinds,
  contextWindow: null,
  maxOutput: null,
  inputPer1M: null,
  outputPer1M: null,
  cachedInputPer1M: null,
  // 023 — the window and the context tier. Null everywhere: these
  // fixtures predate the columns and no case here depends on them.
  inputOffpeakPer1M: null,
  outputOffpeakPer1M: null,
  cachedInputOffpeakPer1M: null,
  offpeakStartUtc: null,
  offpeakEndUtc: null,
  contextTierThreshold: null,
  inputLongPer1M: null,
  outputLongPer1M: null,
  cachedInputLongPer1M: null,
  perMinuteUsd: null,
  perCharacterUsd: null,
  perImageUsd: null,
  description: "",
  declared: true,
  ...over,
});

const CATALOG = [
  m("anthropic/sonnet", ["chat", "vision", "reasoning"], {
    contextWindow: 200000,
    inputPer1M: 3,
    description: "the everyday workhorse",
  }),
  m("anthropic/haiku", ["chat", "vision"], {
    contextWindow: 200000,
    inputPer1M: 0.8,
    description: "cheap and quick",
  }),
  m("openai/o3-mini", ["chat", "reasoning"], {
    contextWindow: 200000,
    inputPer1M: 1.1,
  }),
  m("openai/whisper", ["transcribe"], {}),
  m("groq/llama", ["chat"], { declared: false, inputPer1M: 0.59 }),
];

describe("free text", () => {
  it("matches the id, the label and the provider", () => {
    expect(matchesQuery(CATALOG[0], "sonnet")).toBe(true);
    expect(matchesQuery(CATALOG[0], "anthropic")).toBe(true);
  });

  it("🔴 searches the DESCRIPTION too", () => {
    // An operator looking for a cheap model types "cheap", not a model id.
    // Restricting the match to the id makes the box useless for the query it
    // is actually used for.
    expect(matchesQuery(CATALOG[1], "cheap")).toBe(true);
  });

  it("⚠️ requires EVERY word, not any of them", () => {
    // "anthropic cheap" should find one model. An OR returns every Anthropic
    // model plus everything described as cheap, which is most of the list.
    expect(matchesQuery(CATALOG[1], "anthropic cheap")).toBe(true);
    expect(matchesQuery(CATALOG[0], "anthropic cheap")).toBe(false);
  });

  it("matches everything when the box is empty or blank", () => {
    expect(matchesQuery(CATALOG[0], "   ")).toBe(true);
  });
});

describe("status", () => {
  // Every provider in the fixture holds a key, except where a test says so.
  const ARMED = ["anthropic", "openai", "groq"];

  it("🔴 says NOT CONNECTED before it says COSTS BLIND", () => {
    // Same order as readiness.ts. Nothing can be costed before it can be
    // served — and since D67 the SELLING state lives on the tier board, so
    // this page only judges supply: declared, keyed, and do we know what
    // we pay.
    expect(statusOf(CATALOG[4], ARMED)).toBe("undeclared");
    expect(statusOf(CATALOG[3], ARMED)).toBe("costblind");
    expect(statusOf(CATALOG[0], ARMED)).toBe("costed");
  });

  it("🔴 a declared model of a KEYLESS vendor says NO KEY, in red", () => {
    // The seed proved the state real: it ships tier-stt on a groq model,
    // so groq/whisper is DECLARED on every fresh install — and with no
    // groq key it read as merely "costs blind", underselling "every call
    // fails" (owner report, 2026-08-30).
    expect(statusOf(CATALOG[3], ["anthropic"])).toBe("nokey");
    // Undeclared still outranks it: nothing can be called before it exists.
    expect(statusOf(CATALOG[4], [])).toBe("undeclared");
  });

  
});

describe("sorting", () => {
  it("🔴 puts an unknown number LAST, cheapest-first included", () => {
    // "We do not know the price" is not "the price is zero". Sorting nulls to
    // the top of a cheapest-first list recommends them.
    const sorted = sortModels(CATALOG, "cheapest");
    expect(sorted[0].inputPer1M).toBe(0.59);
    // ⚠️ Assert the PROPERTY, not a row id. Naming a row pins whichever
    // tiebreak the sort happens to produce, and the test then fails on an
    // unrelated catalog edit rather than on a broken sort.
    expect(sorted[sorted.length - 1].inputPer1M).toBeNull();
  });

  it("puts the biggest window first, unknowns last", () => {
    const sorted = sortModels(CATALOG, "context");
    expect(sorted[0].contextWindow).toBe(200000);
    expect(sorted[sorted.length - 1].contextWindow).toBeNull();
  });

  it("does not mutate the array it was given", () => {
    const before = CATALOG.map((x) => x.id);
    sortModels(CATALOG, "name");
    expect(CATALOG.map((x) => x.id)).toEqual(before);
  });
});

describe("display", () => {
  it("shortens a token count without inventing precision", () => {
    expect(formatTokens(200000)).toBe("200K");
    expect(formatTokens(1048576)).toBe("1.0M");
    expect(formatTokens(8191)).toBe("8.2K");
    expect(formatTokens(512)).toBe("512");
  });

  it("🔴 renders an unknown window as a dash, never as zero", () => {
    // "0 tokens" reads as a broken model. The truth is a missing column.
    expect(formatTokens(null)).toBe("—");
    expect(formatTokens(Number.NaN)).toBe("—");
  });

  
});

// ── The filter rows the owner could not read ───────────────────────────────
//
// 🔴 Three rows, about forty-five controls, above the first model. Measured
// 2026-09-19: five of seven capability chips had nothing behind them on any
// install, and each of thirty vendor chips returned one or two rows of
// forty-three. These are the judgements that replaced them.

describe("search reaches capability, so the Can row does not have to", () => {
  const vision = m("anthropic/claude", ["chat", "vision"]);

  it("matches the LABEL an operator would type", () => {
    // "reads images", not "vision" — the words that are on the screen.
    expect(matchesQuery(vision, "reads images")).toBe(true);
  });

  it("matches the SLUG an engineer would type", () => {
    expect(matchesQuery(vision, "vision")).toBe(true);
  });

  it("still ANDs the words across every field", () => {
    expect(matchesQuery(vision, "anthropic reads images")).toBe(true);
    expect(matchesQuery(vision, "openai reads images")).toBe(false);
  });

  it("does not match a capability the model lacks", () => {
    expect(matchesQuery(m("p/plain", ["chat"]), "reads images")).toBe(false);
  });
});

// ── The two questions a card could not answer ──────────────────────────────

describe("retirementOf", () => {
  // Fixed "today" — a test that reads the clock fails on one day a year.
  const TODAY = new Date(Date.UTC(2026, 8, 19)); // 2026-09-19

  it("🔴 a date ALREADY PAST is danger, in the past tense", () => {
    // Measured 2026-09-19: 337 models in the live feed are past their date.
    // The model may already be refusing calls — this is not a forecast.
    const r = retirementOf("2026-02-19", TODAY);
    expect(r?.tone).toBe("danger");
    expect(r?.label).toBe("retired 2026-02-19");
    expect(r?.days).toBeLessThan(0);
  });

  it("an imminent date warns and counts the days", () => {
    const r = retirementOf("2026-10-19", TODAY);
    expect(r?.tone).toBe("warn");
    expect(r?.label).toBe("retires in 30 days");
  });

  it("today itself says so, rather than 'in 0 days'", () => {
    expect(retirementOf("2026-09-19", TODAY)?.label).toBe("retires today");
  });

  it("🔴 is SILENT past ninety days, so the card does not cry wolf", () => {
    // A 2027 date is a fact nobody can act on today, and a card that warns
    // about everything trains an operator to read none of it.
    expect(retirementOf("2027-06-01", TODAY)).toBeNull();
  });

  it("the ninety-day edge is inclusive", () => {
    expect(retirementOf("2026-12-18", TODAY)?.tone).toBe("warn");
    expect(retirementOf("2026-12-19", TODAY)).toBeNull();
  });

  it("no date and a malformed date are both silent", () => {
    expect(retirementOf(null, TODAY)).toBeNull();
    expect(retirementOf("not-a-date", TODAY)).toBeNull();
  });
});

