// The setup steps above the tier table — five, judged from the catalog, honestly.
//
// 🔴 The rail is the answer to "the system is confusing", so the thing to
// fence is that it never lies in either direction: a green it cannot verify,
// or a red on a state that is actually fine.

import { describe, expect, it } from "vitest";

import type { AiCatalog, CatalogModel, ProviderAccount } from "./contract";
import { EMPTY_CATALOG } from "./contract";
import type { OrgRow } from "./format";
import { customersWithoutKeys, goLiveSteps, isOpen, railSummary } from "./golive";

const ACCOUNT = (over: Partial<ProviderAccount> = {}): ProviderAccount => ({
  id: "a1", provider: "deepseek", label: null, apiBase: null, orgSlug: null,
  createdAt: null, revokedAt: null, health: "unknown", lastCheckedAt: null,
  healthNote: null, ...over,
});

const MODEL = (over: Partial<CatalogModel> = {}): CatalogModel => ({
  id: "deepseek/chat", label: "DeepSeek", provider: "deepseek",
  kinds: ["chat"], contextWindow: null, maxOutput: null,
  inputPer1M: null, outputPer1M: null, cachedInputPer1M: null,
  perMinuteUsd: null, perCharacterUsd: null, perImageUsd: null,
  // 023 — the window and the context tier. Null everywhere: these
  // fixtures predate the columns and no case here depends on them.
  inputOffpeakPer1M: null, outputOffpeakPer1M: null,
  cachedInputOffpeakPer1M: null,
  offpeakStartUtc: null, offpeakEndUtc: null,
  contextTierThreshold: null, inputLongPer1M: null,
  outputLongPer1M: null, cachedInputLongPer1M: null,
  description: "", declared: true, ...over,
});

const CAT = (over: Partial<AiCatalog> = {}): AiCatalog => ({
  ...EMPTY_CATALOG,
  tasks: [{ slug: "chat", label: "Chat", natural_unit: "tokens" }],
  ...over,
});

const step = (cat: AiCatalog, key: string) =>
  goLiveSteps(cat).find((s) => s.key === key)!;

describe("the five steps, on an empty console", () => {
  const steps = goLiveSteps(CAT());

  it("orders them the way the work goes", () => {
    expect(steps.map((s) => s.key)).toEqual(
      ["keys", "models", "tiers", "prices", "customer"],
    );
  });

  it("🔴 marks the buildable steps TODO and says what fails", () => {
    expect(step(CAT(), "keys").state).toBe("todo");
    expect(step(CAT(), "keys").detail).toContain("every AI call fails");
    expect(step(CAT(), "models").state).toBe("todo");
    expect(step(CAT(), "tiers").state).toBe("todo");
  });

  it("each step opens a thing, and never the bare page that it is on", () => {
    // The steps are on /ai. A link to /ai there does nothing.
    const cat = CAT({ tiers: [{ slug: "tier-fast", label: "Fast", blurb: "", registered: true, customerVisible: true, task: "chat", jobs: [] }] });
    for (const s of goLiveSteps(cat)) expect(s.href, s.key).not.toBe("/ai");
    expect(step(cat, "tiers").href).toBe("/ai?tier=tier-fast");
    expect(step(cat, "prices").href).toBe("/ai?edit=credit");
  });

  it("no step holds a word of our code, and each title is one short line", () => {
    for (const s of steps) {
      expect(`${s.title} ${s.detail}`).not.toMatch(/[A-Z]+_[A-Z]+|litellm|Router|BYOK|Pricing page|Tiers page/);
      expect(s.title.split(" ").length, s.title).toBeLessThanOrEqual(6);
    }
  });

  it("leaves the customer step at info when no org list is supplied", () => {
    // ⚠️ It became derivable on 2026-09-21, and only WITH the orgs. A caller
    // that passes none must get what it always got, never a red step.
    expect(step(CAT(), "customer").state).toBe("info");
  });
});

describe("step 1 — keys", () => {
  it("is done once a live PLATFORM key exists, and names the vendors", () => {
    const s = step(CAT({ accounts: [ACCOUNT()] }), "keys");
    expect(s.state).toBe("done");
    expect(s.detail).toContain("deepseek");
  });

  it("🔴 does not count a revoked or BYOK key", () => {
    const dead = CAT({ accounts: [ACCOUNT({ revokedAt: "2026-08-01T00:00:00Z" })] });
    const byok = CAT({ accounts: [ACCOUNT({ orgSlug: "acme" })] });
    expect(step(dead, "keys").state).toBe("todo");
    expect(step(byok, "keys").state).toBe("todo");
  });
});

describe("step 2 — models", () => {
  it("is PARTIAL while any declared model has no vendor price", () => {
    const s = step(CAT({ models: [MODEL()] }), "models");
    expect(s.state).toBe("partial");
    // The consequence in words: those calls cannot be costed.
    expect(s.detail.toLowerCase()).toContain("cost");
  });

  it("is done when every declared model carries the vendor's price", () => {
    expect(step(CAT({ models: [MODEL({ inputPer1M: 3 })] }), "models").state)
      .toBe("done");
  });

  it("ignores an undeclared research row", () => {
    expect(step(CAT({ models: [MODEL({ declared: false })] }), "models").state)
      .toBe("todo");
  });

  // ── Migration 031: a vendor that reports its own cost ─────────────────────
  //
  // 🔴 The rail used to demand a recorded price for EVERY model, because
  // nothing else could cost a call. OpenRouter states what it charged, so
  // asking an operator to type that price is asking for work that changes
  // nothing — and a rail that assigns pointless work stops being read.

  it("is DONE for an unpriced model when the vendor reports its own cost", () => {
    const s = step(
      CAT({ models: [MODEL({ provider: "openrouter", inputPer1M: null })] }),
      "models",
    );
    expect(s.state).toBe("done");
    expect(s.detail).toContain("each with a cost");
  });

  it("🔴 demands a price for a chat model of the AI/ML API, and not for a decision model", () => {
    const s = (kind: "chat" | "decide") => step(CAT({ models: [MODEL({ provider: "aimlapi", kinds: [kind], inputPer1M: null })] }), "models").state;
    expect([s("chat"), s("decide")]).toEqual(["partial", "done"]);
  });

  it("still demands a price from a vendor that reports nothing", () => {
    const s = step(
      CAT({ models: [MODEL({ provider: "deepseek", inputPer1M: null })] }),
      "models",
    );
    expect(s.state).toBe("partial");
  });

  it("a MIXED slate is judged by the models that actually need a price", () => {
    const s = step(
      CAT({
        models: [
          MODEL({ id: "openrouter/a", provider: "openrouter", inputPer1M: null }),
          MODEL({ id: "deepseek/b", provider: "deepseek", inputPer1M: null }),
        ],
      }),
      "models",
    );
    expect(s.state).toBe("partial");
    expect(s.title).toBe("Enter 1 vendor price");
  });

});

describe("step 4 — prices", () => {
  const BOUND = CAT({
    accounts: [ACCOUNT()],
    models: [MODEL({ inputPer1M: 3 })],
    tiers: [{
      slug: "fast", label: "Fast", blurb: "", registered: true, customerVisible: true,
      jobs: [{ tier: "fast", task: "chat",
        chain: [{ model: "deepseek/chat", rank: 1 }] }],
    }],
  });

  it("🔴 names the bound tier jobs that would bill NOTHING", () => {
    // D67: the customer buys the TIER. The title counts them, and the link
    // opens the one that is not priced.
    const s = step(BOUND, "prices");
    expect(s.state).toBe("todo");
    expect(s.title).toBe("Price 1 tier");
    expect(s.detail).toBe("It answers and bills nothing.");
    expect(s.href).toBe("/ai?tier=fast");
  });

  const DECIDED = {
    ...BOUND,
    tierRates: [{
      tier: "fast", task: "chat", unit: "tokens",
      mode: "absorbed" as const, inputPer1k: "0", outputPer1k: "0",
      // 024 — the same zero at the per-million scale. An absorbed tier is
      // free on purpose (D19.2), so zero here is a PRICE and not an absence.
      inputPer1m: "0", outputPer1m: "0", cachedInputPer1m: "0",
      creditsPerUnit: "0",
    }],
  };

  it("counts ABSORBED as decided — free on purpose is a decision", () => {
    const s = step(
      {
        ...DECIDED,
        creditPrice: {
          inrPerCredit: "1", usdToInr: "88", effectiveFrom: null,
        },
      },
      "prices",
    );
    expect(s.state).toBe("done");
  });

  it("🔴 stays PARTIAL while the credit itself has no rupee price", () => {
    // Both halves of H-42: the tier rates say how many credits a call
    // burns, and `credit_price` says what a credit sells for. With only
    // the first, a bank transfer has no official conversion — the rail
    // must not read green.
    const s = step(DECIDED, "prices");
    expect(s.state).toBe("partial");
    expect(s.title).toBe("Set the credit price");
    expect(s.detail).toContain("no rupee price");
  });

  it("waits quietly while nothing is bound yet", () => {
    expect(step(CAT(), "prices").state).toBe("info");
  });
});

describe("the summary line", () => {
  it("stays null while anything derivable needs doing", () => {
    expect(railSummary(goLiveSteps(CAT()))).toBeNull();
  });

  it("appears only when every derivable step is green", () => {
    const done = goLiveSteps(CAT()).map((s) =>
      s.state === "info" ? s : { ...s, state: "done" as const });
    expect(railSummary(done)).toBe("Setup is done.");
  });
});

describe("an open step", () => {
  it("is one that needs work. Info is not known, so it is not open", () => {
    const of = (state: "done" | "partial" | "todo" | "info") => isOpen({ ...goLiveSteps(CAT())[0], state });
    expect([of("todo"), of("partial"), of("done"), of("info")]).toEqual([true, true, false, false]);
  });
});

describe("an unreadable credential list", () => {
  it("🔴 says UNKNOWN — never 'every AI call fails' from absent evidence", () => {
    const step = goLiveSteps({ ...EMPTY_CATALOG, accountsKnown: false })
      .find((s) => s.key === "keys");
    expect(step?.state).toBe("todo");
    expect(step?.detail).toContain("not known");
    expect(step?.detail).not.toContain("every AI call fails");
  });
});

// ── Step 5 — can each customer actually be served? ────────────────────────
//
// 🔴 **This step was `info` forever and could not go green OR red.** Its own
// comment said "the catalog read does not carry balances or keys". A customer
// with no `cc_live_` key cannot be served at all — their deployment presents
// that key to the Router on every call — and `hathi-labs-llp` ran for weeks
// with zero keys while nothing anywhere said so. Measured 2026-09-21.

const ORG = (over: Partial<OrgRow> = {}): OrgRow => ({
  slug: "acme",
  name: "Acme",
  status: "active",
  subscription_status: "active",
  provider: null,
  trial_ends_at: null,
  current_period_end: null,
  export_until: null,
  credit_balance: "0",
  mrr_paise: 0,
  live_keys: 1,
  seats: [],
  ...over,
});

describe("customersWithoutKeys", () => {
  it("is UNKNOWN when no orgs are supplied", () => {
    expect(customersWithoutKeys(undefined).known).toBe(false);
    expect(customersWithoutKeys([]).known).toBe(false);
  });

  it("is UNKNOWN when any live org omits the field", () => {
    // 🔴 A Console predating the field sends nothing. Reading that as "no
    // key" would put a red step on a customer who may well have one — and a
    // partial read must not read as a whole one.
    const out = customersWithoutKeys([
      ORG({ slug: "a" }),
      ORG({ slug: "b", live_keys: undefined }),
    ]);
    expect(out.known).toBe(false);
    expect(out.missing).toEqual([]);
  });

  it("names the live customers holding no key", () => {
    const out = customersWithoutKeys([
      ORG({ slug: "armed", live_keys: 2 }),
      ORG({ slug: "bare", live_keys: 0 }),
    ]);
    expect(out.known).toBe(true);
    expect(out.missing).toEqual(["bare"]);
    expect(out.live).toBe(2);
  });

  it("ignores an org that is NOT active", () => {
    // ⚠️ A suspended or cancelled customer needs no key, and nagging for one
    // sends an operator to do work that changes nothing.
    const out = customersWithoutKeys([
      ORG({ slug: "gone", status: "cancelled", live_keys: 0 }),
      ORG({ slug: "live", live_keys: 1 }),
    ]);
    expect(out.missing).toEqual([]);
    expect(out.live).toBe(1);
  });
});

describe("step 5 — arm a customer", () => {
  const s5 = (orgs?: OrgRow[]) =>
    goLiveSteps(CAT(), orgs).find((x) => x.key === "customer")!;

  it("goes DONE when every active customer holds a key", () => {
    const st = s5([ORG({ live_keys: 1 })]);
    expect(st.state).toBe("done");
    expect(st.detail).toContain("Every active customer has a key");
  });

  it("counts the ones with NO key, and not all of them", () => {
    const two = s5([
      ORG({ slug: "a", live_keys: 0 }),
      ORG({ slug: "b", live_keys: 0 }),
      ORG({ slug: "c", live_keys: 1 }),
    ]);
    expect(two.title).toBe("Issue 2 customer keys");
    expect(two.detail).toBe("No AI for a, b.");
    const one = s5([ORG({ slug: "a", live_keys: 0 }), ORG({ slug: "b" })]);
    expect(one.title).toBe("Issue a key for a");
    expect(one.href).toBe("/customers/a");
  });

  it("goes TODO and NAMES them when one does not", () => {
    const st = s5([ORG({ slug: "bare", live_keys: 0 })]);
    expect(st.state).toBe("todo");
    expect(st.detail).toContain("bare");
  });

  it("stays INFO when the Console did not send the count", () => {
    expect(s5([ORG({ live_keys: undefined })]).state).toBe("info");
  });
});
