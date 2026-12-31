// The model table: a vendor over its own models.

import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import type { AiCatalog, CatalogModel, ProviderAccount, Tier, VendorHealth } from "./contract";
import { EMPTY_CATALOG } from "./contract";
import { alertsIn, balanceText, dayText, filterVendors, istWhen, priceAge, vendorFacts, vendorRows } from "./modelTable";

const NOW = new Date("2026-12-28T06:00:00Z");

// A time of this year has no year, and the code reads the real clock. So the
// clock stands still at NOW. Without this, the suite went red in 2027.
beforeAll(() => {
  vi.useFakeTimers({ now: NOW, toFake: ["Date"] });
});
afterAll(() => {
  vi.useRealTimers();
});

const model = (id: string, over: Partial<CatalogModel> = {}): CatalogModel =>
  ({
    id, label: id, provider: id.split("/")[0], kinds: ["chat"], declared: true, description: "",
    contextWindow: null, maxOutput: null, inputPer1M: 1, outputPer1M: 2, cachedInputPer1M: null,
    perMinuteUsd: null, perCharacterUsd: null, perImageUsd: null, offpeakStartUtc: null, ...over,
  }) as CatalogModel;
const key = (provider: string, over: Partial<ProviderAccount> = {}): ProviderAccount =>
  ({ id: provider, provider, label: null, apiBase: null, orgSlug: null, createdAt: "2026-12-01T00:00:00Z", revokedAt: null, ...over }) as ProviderAccount;
const health = (over: Partial<VendorHealth> = {}): VendorHealth =>
  ({
    provider: "deepseek", status: "ok", reason: "", balance: "3.2", currency: "USD", daysLeft: null, threshold: null,
    balanceCheckedAt: "2026-12-28T05:30:00Z", refusals24h: 0, serverErrors24h: 0, lastRefusalStatus: null, lastRefusalAt: null, probeError: null, ...over,
  }) as VendorHealth;
const uses = (m: string): Tier =>
  ({ slug: "tier-fast", label: "Fast", registered: true, customerVisible: true, task: "chat", jobs: [{ tier: "tier-fast", task: "chat", chain: [{ model: m, rank: 1 }] }] }) as Tier;

const view = (cat: Partial<AiCatalog>, keys: ProviderAccount[] = [], h: VendorHealth[] = [], identity: string[] = []) =>
  vendorRows({ ...EMPTY_CATALOG, ...cat }, keys, h, [...keys.map((k) => k.provider), ...identity], identity, NOW);
const of = (v: ReturnType<typeof view>, p: string) => v.shown.find((x) => x.provider === p);

describe("which vendors show", () => {
  it("🔴 a vendor with no key shows when a tier needs it, and it is danger", () => {
    const v = of(view({ tiers: [uses("groq/x")] }), "groq");
    expect(v?.state).toMatchObject({ word: "No key", tone: "danger" });
    expect(v?.alert).toBe(true);
  });

  it("shows a vendor whose model we added, and no alarm when no tier uses it", () => {
    expect(of(view({ models: [model("groq/x")] }), "groq")?.state).toMatchObject({ word: "No key", tone: "off" });
  });

  it("keeps the rest behind Vendor", () => {
    const v = view({}, [key("deepseek")]);
    expect(v.shown.map((x) => x.provider)).toEqual(["deepseek"]);
    expect(v.rest).toContain("anthropic");
    expect(v.rest).not.toContain("deepseek");
  });

  it("🔴 a key that nobody wrote a guide for still shows", () => {
    expect(of(view({}, [key("acme-llm")]), "acme-llm")?.platform).not.toBeNull();
  });
});

describe("the state of a vendor", () => {
  it("🔴 a vendor that signs with our identity never reads No key (AROH-4c)", () => {
    const v = of(view({ tiers: [uses("vertex_ai/g")] }, [], [], ["vertex_ai"]), "vertex_ai");
    expect(v?.identity).toBe(true);
    expect(v?.state).toMatchObject({ word: "No key needed", tone: "neutral" });
  });

  it("🔴 a customer's own key is not a key for the rest", () => {
    const v = of(view({ tiers: [uses("groq/x")] }, [key("groq", { orgSlug: "acme" })]), "groq");
    expect(v?.platform).toBeNull();
    expect(v?.own.map((k) => k.orgSlug)).toEqual(["acme"]);
    expect(v?.state).toMatchObject({ word: "No shared key", tone: "danger" });
  });

  it("a removed key says so, because that was a decision", () => {
    const v = of(view({ models: [model("groq/x")] }, [key("groq", { revokedAt: "2026-12-02T00:00:00Z" })]), "groq");
    expect(v?.state.word).toBe("Key removed");
  });

  it("🔴 a removed key keeps its row when no model and no tier needs it", () => {
    const v = view({}, [key("groq", { revokedAt: "2026-12-02T00:00:00Z" })]);
    expect(of(v, "groq")?.state.word).toBe("Key removed");
    expect(v.rest).not.toContain("groq");
  });

  it("claims no health that nobody measured", () => {
    expect(of(view({}, [key("deepseek")]), "deepseek")?.state).toEqual({ word: "Not checked", tone: "neutral" });
    expect(of(view({}, [key("deepseek")], [health({ status: "unknown", balance: null })]), "deepseek")?.state.word).toBe("Balance hidden");
  });

  it("puts trouble first", () => {
    const v = view({ tiers: [uses("groq/x")], models: [model("mistral/m")] }, [key("deepseek"), key("anthropic")], [health()]);
    expect(v.shown.map((x) => x.provider)).toEqual(["groq", "anthropic", "deepseek", "mistral"]);
  });
});

describe("the balance", () => {
  it("names its currency, and changes nothing", () => {
    expect(balanceText(health())).toBe("$3.20 left");
    expect(balanceText(health({ balance: "-0.05" }))).toBe("-$0.05 left");
    expect(balanceText(health({ currency: "CHF" }))).toBe("3.20 CHF left");
  });

  it("🔴 an unknown balance is no fact, and never 0", () => {
    expect(vendorFacts(health({ balance: null }))).toEqual([]);
  });

  it("holds the days, the refused calls and the time in India", () => {
    const [left, refused] = vendorFacts(health({ status: "low", daysLeft: "2.5", refusals24h: 1, lastRefusalStatus: 402, lastRefusalAt: "2026-12-28T04:00:00Z" }));
    expect(left).toEqual({ text: "$3.20 left, 2.5 days", tone: "warn", tip: "Checked 28 Dec, 11:00" });
    expect(refused).toMatchObject({ text: "1 call refused, 24h", tip: "Code 402, 28 Dec, 09:30" });
  });
});

describe("a model", () => {
  const row = (m: CatalogModel, cat: Partial<AiCatalog> = {}) => of(view({ models: [m], ...cat }, [key(m.provider)]), m.provider)!.models[0];

  it("🔴 an unknown price is Unknown and an alert, never 0", () => {
    const r = row(model("deepseek/x", { inputPer1M: null, outputPer1M: null }));
    expect(r.pay).toMatchObject({ text: "Unknown", tone: "warn" });
    expect(r.alert).toBe(true);
  });

  it("a vendor that states its own cost is no alert", () => {
    const r = row(model("openrouter/x", { inputPer1M: null, outputPer1M: null }));
    expect(r.pay.text).toBe("Per call");
    expect(r.alert).toBe(false);
  });

  it("🔴 a chat model of the AI/ML API needs a price, and a decision model does not", () => {
    const r = (kind: "chat" | "decide") => row(model("aimlapi/x", { kinds: [kind], inputPer1M: null, outputPer1M: null }));
    expect([r("chat").pay.text, r("chat").alert]).toEqual(["Unknown", true]);
    expect([r("decide").pay.text, r("decide").alert]).toEqual(["Per call", false]);
  });

  it("warns when the vendor's price moved", () => {
    const feed = { ...EMPTY_CATALOG.feed, rows: [{ id: "deepseek/x", provider: "deepseek", inputPer1M: "1.5", outputPer1M: "2", cachedInputPer1M: null, perMinuteUsd: null, perCharacterUsd: null, perImageUsd: null, contextWindow: null, maxOutput: null, deprecatedOn: null } as never] };
    const r = row(model("deepseek/x"), { feed });
    expect(r.pay.tone).toBe("warn");
    expect(r.pay.tip).toContain("$1.5, not $1");
  });

  it("names the tiers that use it", () => {
    expect(row(model("deepseek/x"), { tiers: [uses("deepseek/x")] }).uses.map((u) => u.name)).toEqual(["Fast"]);
  });
});

describe("the filter", () => {
  const { shown } = view({ models: [model("deepseek/pro"), model("deepseek/lite", { inputPer1M: null, outputPer1M: null }), model("groq/whisper")] }, [key("deepseek"), key("groq")]);
  const ids = (rows: typeof shown) => rows.map((v) => [v.provider, v.models.map((r) => r.m.id.split("/")[1])]);

  it("a vendor name keeps all its models, and a model name keeps its own", () => {
    expect(ids(filterVendors(shown, "deepseek", false, null))).toEqual([["deepseek", ["pro", "lite"]]]);
    expect(ids(filterVendors(shown, "whisper", false, null))).toEqual([["groq", ["whisper"]]]);
    expect(filterVendors(shown, "nothing", false, null)).toEqual([]);
  });

  it("🔴 Alerts shows as many rows as its number says", () => {
    const rows = filterVendors(shown, "", true, null);
    expect(ids(rows)).toEqual([["deepseek", ["lite"]]]);
    expect(alertsIn(shown)).toBe(1);
  });
});

describe("times and ages", () => {
  it("is India on each machine", () => {
    expect(istWhen("2026-12-27T08:30:00Z")).toBe("27 Dec, 14:00");
    expect(istWhen("2026-12-27T19:00:00Z")).toBe("28 Dec, 00:30");
    expect(istWhen(null)).toBeNull();
    expect(dayText("2027-01-09")).toBe("9 Jan 2027");
    expect(dayText("2026-09-20")).toBe("20 Sep 2026");
  });

  it("warns past a week, and names a list that nobody fetched", () => {
    const feed = (syncedAt: string | null) => ({ ...EMPTY_CATALOG.feed, syncedAt });
    expect(priceAge(feed("2026-12-27T00:00:00Z"), NOW)).toMatchObject({ text: "Prices 1 day old", tone: null });
    expect(priceAge(feed("2026-12-10T00:00:00Z"), NOW).tone).toBe("warn");
    expect(priceAge(feed(null), NOW)).toMatchObject({ text: "Prices never fetched", tone: "warn" });
  });
});
