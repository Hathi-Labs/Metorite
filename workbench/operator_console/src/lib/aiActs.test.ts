/** Each act of §5 on the AI pages, pressed by the name of its button. The test
 *  reads the path, the method and the body that leave the browser. So a button
 *  that goes away fails here, and a changed request fails here too. */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement as h } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// The kit counts its ids per component, so two fields get one id. Here each
// field has its own, and a label finds its own box.
const ids = vi.hoisted(() => ({ n: 0 }));
vi.mock("react", async (real) => ({ ...(await real<object>()), ...(await import("./draw.testkit")).hooks, useId: () => `f${ids.n++}` }));
const page = vi.hoisted(() => ({ escape: () => {}, refresh: () => {} }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => page.refresh() }) }));
vi.mock("../app/ui/modal", () => ({
  useModal: (f: () => void) => {
    page.escape = f;
    return { current: null };
  },
}));

import AddModels from "@/app/ai/models/AddModels";
import ModelTable from "@/app/ai/models/ModelTable";
import CreditPrice from "@/app/ai/CreditPrice";
import TierTable from "@/app/ai/TierTable";
import type { AiCatalog, CatalogModel, FeedModel, ProviderAccount, Tier, TierRate, VendorHealth } from "./contract";
import { EMPTY_CATALOG } from "./contract";
import { flat, flush, mount, words } from "./draw.testkit";

const model = (id: string, over: Partial<CatalogModel> = {}): CatalogModel => ({
  id, label: id, provider: id.split("/")[0], kinds: ["chat"], declared: true, description: "",
  contextWindow: null, maxOutput: null, inputPer1M: 1, outputPer1M: 2, cachedInputPer1M: 0.5,
  perMinuteUsd: null, perCharacterUsd: null, perImageUsd: null,
  inputOffpeakPer1M: null, outputOffpeakPer1M: null, cachedInputOffpeakPer1M: null, offpeakStartUtc: null, offpeakEndUtc: null,
  contextTierThreshold: null, inputLongPer1M: null, outputLongPer1M: null, cachedInputLongPer1M: null, ...over,
});
const feed = (id: string): FeedModel =>
  ({
    id, provider: id.split("/")[0], mode: "chat", task: "chat", invocation: "acompletion", contextWindow: 128000, maxOutput: 4096,
    inputPer1M: "0.2", outputPer1M: "0.4", cachedInputPer1M: null, perMinuteUsd: null, perCharacterUsd: null, perImageUsd: null,
    readsImages: false, thinksFirst: false, deprecatedOn: null, profiled: false,
  }) as FeedModel;
const tier = (slug: string, label: string, task: string, ...chain: string[]): Tier => ({
  slug, label, blurb: "", registered: true, customerVisible: task === "chat", task,
  jobs: chain.length ? [{ tier: slug, task, chain: chain.map((m, i) => ({ model: m, rank: i + 1 })) }] : [],
});
const rate = (t: string, task: string, over: Partial<TierRate> = {}): TierRate => ({
  tier: t, task, unit: "tokens", mode: "priced", inputPer1m: "300", outputPer1m: "600", cachedInputPer1m: "100", creditsPerUnit: "0", ...over,
});
const CAT: AiCatalog = {
  ...EMPTY_CATALOG,
  tasks: [
    { slug: "chat", label: "Chat", natural_unit: "tokens" },
    { slug: "vision", label: "Read images", natural_unit: "tokens" },
    { slug: "transcribe", label: "Speech to text", natural_unit: "minutes" },
    { slug: "decide", label: "Decisions", natural_unit: "tokens" },
  ],
  models: [model("deepseek/pro"), model("deepseek/lite"), model("groq/old", { inputPer1M: null, outputPer1M: null, cachedInputPer1M: null })],
  tiers: [
    tier("tier-fast", "Fast", "chat", "deepseek/pro", "deepseek/lite"),
    tier("tier-code", "Code", "chat", "deepseek/pro"),
    tier("tier-stt", "stt", "transcribe", "deepseek/pro"),
    tier("tier-vision", "Vision", "vision", "deepseek/pro"),
    tier("tier-decide", "Decide", "decide", "deepseek/pro"),
  ],
  tierRates: [rate("tier-fast", "chat"), rate("tier-code", "chat", { mode: "absorbed", inputPer1m: "0", outputPer1m: "0", cachedInputPer1m: "0" })],
  creditPrice: { inrPerCredit: "1", usdToInr: "100", effectiveFrom: null },
  feed: { ...EMPTY_CATALOG.feed, rows: [feed("groq/old")], available: [feed("groq/new"), feed("groq/next")] },
};
const key = (provider: string, orgSlug: string | null = null): ProviderAccount =>
  ({ id: `${provider}-${orgSlug}`, provider, label: null, apiBase: null, orgSlug, createdAt: "2026-12-01T00:00:00Z", revokedAt: null }) as ProviderAccount;
const KEYS = [key("deepseek"), key("groq"), key("groq", "acme")];

type Req = { path: string; method: string; body: unknown };
let sent: Req[] = [];
/** The answer to one path. The test can hold it back, or refuse it. */
let answer: (path: string) => Promise<{ status: number; body: unknown }>;
beforeEach(() => {
  sent = [];
  answer = async () => ({ status: 200, body: {} });
  page.refresh = vi.fn();
  vi.stubGlobal("document", { activeElement: null, body: null });
  vi.stubGlobal("fetch", async (path: string, init: { method: string; body?: unknown }) => {
    sent.push({ path: path.replace("/api/operator/", ""), method: init.method, body: typeof init.body === "string" ? JSON.parse(init.body) : init.body });
    const a = await answer(path);
    return { ok: a.status < 400, status: a.status, text: async () => JSON.stringify(a.body) };
  });
});
afterEach(() => vi.unstubAllGlobals());

const tiers = () => mount(() => h(TierTable, { catalog: CAT, armed: ["deepseek", "groq"], dead: {} }));
const models = () =>
  mount(() =>
    h(ModelTable, {
      catalog: CAT, accounts: KEYS, accountsKnown: true, identity: [], health: [] as VendorHealth[], armed: ["deepseek", "groq"],
      feed: CAT.feed, start: "", now: "2026-12-28T06:00:00Z",
    }),
  );
const settle = async () => {
  for (let i = 0; i < 6; i++) await flush();
};
type Screen = ReturnType<typeof mount>;
const drawerOpen = (s: Screen) => s.all().some((d) => d.type === "dialog");
const tick = (s: Screen, label: string) => {
  const l = s.all().find((d) => d.type === "label" && words(d.kids).includes(label));
  const box = flat(l?.kids ?? []).find((d) => d.props.type === "checkbox");
  if (!box) throw new Error(`No box ${label}`);
  (box.props.onChange as (e: unknown) => void)({ target: { checked: true } });
};
/** Choose a file in the one file box. */
const pick = (s: Screen, label: string, file: File) =>
  (s.field(label).props.onChange as (e: unknown) => void)({ target: { files: [file] } });

const RATES = "catalog/tier-rates";
const BIND = "catalog/bindings";

describe("the tier drawer", () => {
  it("🔴 orders, adds and removes models in one Save, with the whole chain", async () => {
    const s = tiers();
    await s.press("Fast");
    await s.press("Down, pro");
    await s.press("Remove pro");
    await s.press("Model");
    await s.type("Backup", "groq/old");
    await s.press("Save");
    await settle();
    expect(sent).toEqual([{ path: BIND, method: "POST", body: { tier: "tier-fast", task: "chat", models: ["deepseek/lite", "groq/old"] } }]);
    expect(drawerOpen(s)).toBe(false);
    expect(page.refresh).toHaveBeenCalled();
  });

  it("🔴 turns a tier off with the DELETE, and says it first", async () => {
    const s = tiers();
    await s.press("Read images");
    await s.press("Remove pro");
    expect(s.text()).toContain("Save turns this tier off.");
    await s.press("Save");
    await settle();
    expect(sent).toEqual([{ path: BIND, method: "DELETE", body: { tier: "tier-vision", task: "vision" } }]);
  });

  it("🔴 sets a price and a goal", async () => {
    const s = tiers();
    await s.press("Fast");
    await s.type("In, credits", "310");
    await s.type("Keep, %", "50");
    await s.type("Warn below, %", "40");
    await s.press("Save");
    await settle();
    expect(sent).toEqual([
      { path: RATES, method: "POST", body: { tier: "tier-fast", task: "chat", unit: "tokens", pricing_mode: "priced", input_per_1m: "310", output_per_1m: "600", cached_input_per_1m: "100", credits_per_unit: "0" } },
      { path: "catalog/tier-margins", method: "POST", body: { tier: "tier-fast", margin_multiplier: "2", margin_floor: "0.4" } },
    ]);
  });

  it("🔴 a free tier that becomes Paid opens empty, and a blank box sends nothing", async () => {
    const s = tiers();
    await s.press("Code");
    await s.type("Charge", "priced");
    expect(["In, credits", "Out, credits", "Cached in, credits"].map((l) => s.field(l).props.value)).toEqual(["", "", ""]);
    await s.type("In, credits", "5");
    await s.type("Out, credits", "6");
    await s.press("Save");
    await settle();
    expect(s.text()).toContain("Blank is not zero");
    expect(sent).toEqual([]);
  });

  it("🔴 a paid tier needs a second yes before it is free", async () => {
    for (const [mode, act] of [["absorbed", "Make free"], ["unpriced", "Remove price"]]) {
      sent = [];
      const s = tiers();
      await s.press("Fast");
      await s.type("Charge", mode);
      const said = s.all().find((d) => d.type === "span" && words(d.kids) === "Customers pay nothing for this tier.");
      expect(String(said?.props.className)).toContain("text-danger");
      await s.press("Save");
      await settle();
      expect(sent).toEqual([]);
      const box = s.all().filter((d) => d.type === "dialog").at(-1);
      expect(box?.props["aria-label"]).toBe(`${act}? Fast`);
      await s.press(act);
      await settle();
      expect(sent.map((r) => [r.path, (r.body as { pricing_mode: string }).pricing_mode])).toEqual([[RATES, mode]]);
      expect(drawerOpen(s)).toBe(false);
    }
  });

  it("🔴 a paid price of zero needs the second yes too, and a dropped price is said", async () => {
    sent = [];
    const s = tiers();
    await s.press("Fast");
    for (const l of ["In, credits", "Out, credits", "Cached in, credits"]) await s.type(l, "0");
    await s.press("Save");
    await settle();
    expect(sent).toEqual([]);
    expect(s.all().filter((d) => d.type === "dialog").at(-1)?.props["aria-label"]).toBe("Price at zero? Fast");
    const t = tiers();
    await t.press("Fast");
    await t.type("In, credits", "7");
    await t.press("Remove pro");
    expect(t.text()).not.toContain("is not saved");
    await t.press("Remove lite");
    expect(t.text()).toContain("Save turns this tier off. The new price is not saved.");
  });

  it("🔴 nothing closes the drawer or changes it while a Save runs, and a refusal is on the screen", async () => {
    let free = () => {};
    answer = (path) =>
      path.endsWith("bindings")
        ? new Promise((r) => (free = () => r({ status: 200, body: {} })))
        : Promise.resolve({ status: 403, body: { detail: "needs the admin role" } });
    const s = tiers();
    await s.press("Fast");
    await s.press("Remove lite");
    await s.type("In, credits", "310");
    await s.press("Save");
    s.text();
    page.escape();
    expect(s.has("Discard")).toBe(false);
    await s.press("Close");
    await s.type("In, credits", "999");
    expect(s.field("In, credits").props.value).toBe("310");
    expect(s.all().find((d) => d.type === "fieldset")?.props.disabled).toBe(true);
    await s.press("Save");
    expect(sent).toHaveLength(1);
    free();
    await settle();
    expect(s.text()).toContain("Price not saved. Models saved. needs the admin role");
    expect((sent[1].body as { input_per_1m: string }).input_per_1m).toBe("310");
    expect(drawerOpen(s)).toBe(true);
  });

  it("🔴 a rejected key shows in the table and in the drawer", async () => {
    const s = mount(() => h(TierTable, { catalog: CAT, armed: ["deepseek"], dead: { deepseek: "Key rejected" } }));
    expect(s.text()).toContain("Key rejected");
    expect(s.text()).not.toContain("Ready");
    await s.press("Code");
    const drawer = s.all().find((d) => d.type === "dialog");
    expect(words(drawer?.kids ?? [])).toContain("Key rejected");
    // The page is a server read. It must hand over the health that it read.
    expect(readFileSync(join(process.cwd(), "src/app/ai/page.tsx"), "utf8")).toContain("dead={deadVendors(health.data)}");
  });

  it("🔴 tests a decision, a voice clip and an image", async () => {
    const s = tiers();
    await s.press("Decisions");
    await s.press("Test");
    await s.type("Text", "Late pumps.");
    await s.type("Question", "Is it late?");
    await s.press("Ask");
    const file = new File([new Uint8Array(9)], "a.wav");
    const v = tiers();
    await v.press("Speech to text");
    await v.press("Test");
    pick(v, "Clip", file);
    await v.press("Listen");
    const i = tiers();
    await i.press("Read images");
    await i.press("Test");
    pick(i, "Image", file);
    await i.type("Question", "What is it?");
    await i.press("Ask");
    await settle();
    expect(sent.map((r) => [r.method, r.path])).toEqual([
      ["POST", "catalog/decide/try"],
      ["POST", "catalog/transcribe/try"],
      ["POST", "catalog/vision/try"],
    ]);
    expect(sent[0].body).toEqual({ state: "Late pumps.", questions: { q: { type: "boolean", instructions: "Is it late?", criteria: {} } } });
    expect((sent[1].body as FormData).get("file")).toBeInstanceOf(File);
    expect((sent[2].body as FormData).get("question")).toBe("What is it?");
  });
});

describe("the credit price", () => {
  it("🔴 sends both numbers", async () => {
    const s = mount(() => h(CreditPrice, { price: CAT.creditPrice }));
    await s.press("Edit credit price");
    await s.type("1 credit, ₹", "1.5");
    await s.press("Save");
    expect(sent).toEqual([{ path: "catalog/credit-price", method: "POST", body: { inr_per_credit: "1.5", usd_to_inr: "100" } }]);
  });
});

describe("the models", () => {
  it("🔴 sets a vendor price", async () => {
    const s = models();
    await s.press("Edit pro");
    await s.type("In", "3.5");
    await s.press("Save");
    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatchObject({ path: "catalog/profiles", method: "POST", body: { model: "deepseek/pro", vendor_input_per_1m_usd: "3.5", vendor_output_per_1m_usd: "2" } });
  });

  it("🔴 the model drawer holds still while its Save runs", async () => {
    let end = () => {};
    answer = () => new Promise((r) => (end = () => r({ status: 403, body: { detail: "no" } })));
    const s = models();
    await s.press("Edit pro");
    await s.type("In", "3.5");
    await s.press("Save");
    s.text();
    page.escape();
    expect(s.has("Discard")).toBe(false);
    await s.type("In", "9");
    expect(s.field("In").props.value).toBe("3.5");
    end();
    await settle();
    expect(s.all().some((d) => d.props.role === "alert" && words(d.kids) === "no")).toBe(true);
  });

  it("🔴 adds from the list and by id, one write at a time", async () => {
    let end = () => {};
    const s = mount(() => h(AddModels, { vendor: "groq", catalog: CAT, accounts: KEYS, accountsKnown: true, identity: [], onClose: () => {} }));
    tick(s, "new");
    answer = () => new Promise((r) => (end = () => r({ status: 200, body: {} })));
    await s.press("Add 1");
    s.text();
    page.escape();
    expect(s.has("Discard")).toBe(false);
    expect(s.all().find((d) => d.type === "fieldset")?.props.disabled).toBe(true);
    await s.type("Model id", "groq/x");
    expect(s.field("Model id").props.value).toBe("groq/");
    answer = async () => ({ status: 200, body: {} });
    end();
    await settle();
    expect(sent.map((r) => [r.method, r.path, (r.body as { model: string }).model])).toEqual([
      ["POST", "catalog/capabilities", "groq/new"],
      ["POST", "catalog/profiles", "groq/new"],
    ]);
    sent = [];
    await s.type("Model id", "groq/by-id");
    await s.press("Add by id");
    expect(sent).toEqual([{ path: "catalog/capabilities", method: "POST", body: { model: "groq/by-id", task: "chat", invocation: "acompletion", streams: true } }]);
  });

  it("🔴 a model that landed with no price is counted as added, and says what to do", async () => {
    const shut = vi.fn();
    const s = mount(() => h(AddModels, { vendor: "groq", catalog: CAT, accounts: KEYS, accountsKnown: true, identity: [], onClose: shut }));
    tick(s, "new");
    answer = async (path: string) => (path.includes("profiles") ? { status: 400, body: { detail: "bad unit" } } : { status: 200, body: {} });
    await s.press("Add 1");
    await settle();
    expect(s.text()).toContain("1 added, 0 not. groq/new has no price yet. Set it on the model. bad unit");
    expect(shut).not.toHaveBeenCalled();
    expect(s.control("Add").props.disabled).toBe(true);
  });

  it("the add button of a vendor opens the list of that vendor", async () => {
    const s = models();
    await s.press("Add models Groq");
    expect(s.text()).toContain("next");
  });

  it("🔴 removes a free model after a yes, and refuses one that a tier uses", async () => {
    const s = models();
    await s.press("Remove pro. Used by Code, Decisions, Fast, Read images, Speech to text.");
    expect(drawerOpen(s)).toBe(false);
    await s.press("Remove old");
    expect(sent).toEqual([]);
    await s.press("Remove");
    expect(sent).toEqual([{ path: "catalog/capabilities", method: "DELETE", body: { model: "groq/old" } }]);
  });

  it("🔴 refreshes prices, fills them, and checks the balance", async () => {
    const s = models();
    await s.press("Refresh prices");
    await s.press("Fill 1 price");
    await settle();
    const check = s.all().filter((d) => d.props["aria-label"] === "Check balances");
    expect(check).toHaveLength(2);
    (check[0].props.onClick as (e: unknown) => void)({});
    await settle();
    expect(sent.map((r) => [r.method, r.path])).toEqual([
      ["POST", "catalog/feed"],
      ["POST", "catalog/profiles"],
      ["POST", "providers/health/check"],
    ]);
    expect(sent[1].body).toMatchObject({ model: "groq/old", vendor_input_per_1m_usd: "0.2" });
  });

  it("🔴 adds and replaces a key, and a new choice of vendor clears it", async () => {
    const s = models();
    await s.press("Vendor");
    await s.type("Vendor", "openai");
    for (const f of ["API key", "Label", "API address"]) await s.type(f, "for-openai");
    await s.type("Vendor", "mistral");
    expect(["API key", "Label", "API address"].map((f) => s.field(f).props.value)).toEqual(["", "", ""]);
    await s.type("Vendor", "_other");
    await s.type("Vendor id", "one");
    await s.type("API key", "for-one");
    await s.type("Vendor id", "two");
    expect(s.field("API key").props.value).toBe("");
    await s.type("Vendor", "mistral");
    await s.type("API key", "k ".repeat(9));
    await s.press("Add");
    expect(sent).toEqual([{ path: "providers", method: "POST", body: { provider: "mistral", secret: "k ".repeat(9), api_base: null, label: null, org_slug: null } }]);
    const r = models();
    await r.press("Replace key DeepSeek");
    await r.type("API key", "n ".repeat(9));
    await r.press("Replace");
    expect(sent[1].body).toMatchObject({ provider: "deepseek", org_slug: null });
  });

  it("🔴 removes the shared key and a customer's own key, each after a yes", async () => {
    const s = models();
    await s.press("Remove key DeepSeek");
    expect(s.text()).toContain("AI through this vendor stops for customers.");
    expect(sent).toEqual([]);
    await s.press("Remove");
    await s.press("Remove key acme");
    await s.type("Reason", " leaked ");
    await s.press("Remove");
    expect(sent).toEqual([
      { path: "providers/revoke", method: "POST", body: { provider: "deepseek", org_slug: null } },
      { path: "providers/revoke", method: "POST", body: { provider: "groq", org_slug: "acme", reason: "leaked" } },
    ]);
  });
});
