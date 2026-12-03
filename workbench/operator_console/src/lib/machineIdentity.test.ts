// AROH-4c (task 4812) — Vertex signs with the platform's own Google identity.
//
// Vertex on aroh holds no `provider_credential` row. So the console read it as
// a vendor with no key: a Vertex step on /tiers said "no key installed", and
// the declare form warned. The Console now sends `machine_identity_vendors` on
// `GET /catalog/models` while its setting is on, and it omits the key while
// the setting is off.
//
// The subject is the case where this is wrong:
//   1. The off state changes. Metorite sets nothing, so it must read the same.
//   2. A Vertex step still reads "no key installed" with the setting on.
//   3. A Vertex outage at the token step never reaches the health banner.

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type { ProviderAccount, TierJob } from "./contract";
import { chainProblems } from "./fallback";
import { availableByVendor } from "./feed";
import { goLiveSteps } from "./golive";
import { healthAlert, healthFromWire, healthLabel } from "./providerHealth";
import { coverageClass, coverageLine, identityLabel, servingProviders } from "./providers";
import { catalogFromWire, identityVendorsFromWire } from "./read";
import { vendorWarning } from "./readiness";

const VERTEX = "vertex_ai/gemini-2.5-flash";

const feedRow = (model: string, provider: string) => ({
  model, provider, mode: "chat", task: "chat", invocation: "acompletion",
  context_window: 1048576, max_output: 65535,
  vendor_input_per_1m_usd: "0.300000", vendor_output_per_1m_usd: "2.500000",
  vendor_cached_input_per_1m_usd: null, reads_images: true, thinks_first: true,
  deprecated_on: null, profiled: false,
});

const WIRE = (over: Record<string, unknown> = {}) =>
  ({
    tasks: [{ slug: "chat", label: "Answer questions", natural_unit: "1k tokens" }],
    capabilities: [
      { model: VERTEX, task: "chat" },
      { model: "deepseek/deepseek-chat", task: "chat" },
    ],
    bindings: [],
    rates: [],
    feed: {
      synced_at: "2026-12-01T00:00:00+00:00", source: "github", models: 2,
      rows: [], available: [feedRow("vertex_ai/gemini-3.5-flash", "vertex_ai")],
    },
    ...over,
  }) as never;

const account = (provider: string, over: Partial<ProviderAccount> = {}): ProviderAccount => ({
  id: provider, provider, label: "platform", apiBase: null, orgSlug: null,
  createdAt: "2026-11-01T00:00:00Z", revokedAt: null,
  health: "unknown", lastCheckedAt: null, healthNote: null,
  ...over,
}) as ProviderAccount;

const ACCOUNTS = [
  account("openai"),
  account("deepseek"),
  account("anthropic", { revokedAt: "2026-11-02T00:00:00Z" }),
  account("openai", { orgSlug: "acme" }),
];

const job = (...models: string[]): TierJob => ({
  tier: "fast", task: "chat",
  chain: models.map((model, i) => ({ model, rank: i + 1 })),
});

const labels = (armed: string[], ...models: string[]) =>
  chainProblems(job(...models), {
    models: catalogFromWire(WIRE()).models,
    armed,
  }).map((p) => p.label);

describe("the off state reads the same as before", () => {
  it("🔴 builds no new field from a Console that sends no key", () => {
    const cat = catalogFromWire(WIRE());
    expect("machineIdentityVendors" in cat).toBe(false);
  });

  it("🔴 keeps the old armed list, in the old order", () => {
    // The two pages built this inline before AROH-4c. The same expression,
    // kept here, is the reference.
    const before = [
      ...new Set(ACCOUNTS.filter((a) => !a.revokedAt && !a.orgSlug).map((a) => a.provider)),
    ];
    expect(servingProviders(ACCOUNTS)).toEqual(before);
    expect(servingProviders(ACCOUNTS, undefined)).toEqual(["openai", "deepseek"]);
  });

  it("still says no key installed on a Vertex step", () => {
    expect(labels(servingProviders(ACCOUNTS), VERTEX)).toContain("no key installed");
  });

  it("still warns on a Vertex declare", () => {
    expect(vendorWarning(VERTEX, ACCOUNTS)).not.toBeNull();
  });

  it("🔴 both pages build the armed list through the one helper", () => {
    for (const page of ["tiers", "models"]) {
      const src = readFileSync(join(__dirname, "..", "app", page, "page.tsx"), "utf8");
      expect(src).toContain("servingProviders(");
      expect(src).toContain("catalog.data.machineIdentityVendors");
      expect(src).not.toMatch(/\.filter\(\(a\) => !a\.revokedAt && !a\.orgSlug\)/);
    }
  });
});

describe("with the setting on, Vertex is armed with no key row", () => {
  const on = catalogFromWire(WIRE({ machine_identity_vendors: ["vertex_ai"] }));

  it("reads the vendors from the wire", () => {
    expect(on.machineIdentityVendors).toEqual(["vertex_ai"]);
  });

  it("🔴 a Vertex step on the Tiers page is not 'no key installed'", () => {
    const armed = servingProviders(ACCOUNTS, on.machineIdentityVendors);
    expect(armed).toEqual(["openai", "deepseek", "vertex_ai"]);
    expect(labels(armed, VERTEX, "deepseek/deepseek-chat")).toEqual([]);
  });

  it("the declare form does not warn for a Vertex model", () => {
    expect(vendorWarning(VERTEX, ACCOUNTS, on.machineIdentityVendors)).toBeNull();
    // Another keyless vendor still warns.
    expect(vendorWarning("mistral/large", ACCOUNTS, on.machineIdentityVendors)).not.toBeNull();
  });

  it("the picker offers the Vertex Gemini rows the Console sent", () => {
    const groups = availableByVendor(on.feed, "");
    expect(groups.get("vertex_ai")?.map((r) => r.id)).toEqual(["vertex_ai/gemini-3.5-flash"]);
  });

  it("a Vertex row on the wire is not duplicated by an account row too", () => {
    expect(servingProviders([...ACCOUNTS, account("vertex_ai")], ["vertex_ai"]))
      .toEqual(["openai", "deepseek", "vertex_ai"]);
  });
});

const healthRow = (over: Record<string, unknown> = {}) => ({
  provider: "vertex_ai", status: "refusing", cause: "key",
  reason:
    "The platform's Google identity got no token, or Google refused it, on " +
    "recent calls. Check the service account of the machine and its role.",
  last_success_at: null, balance: null, currency: null, available: null,
  balance_checked_at: null, probe_status: null, probe_error: null,
  probe_attempted_at: null, balance_exposed: false, threshold: null,
  days_left: null, cost_7d_usd: null, last_refusal_status: 401,
  last_refusal_at: "2026-12-02T10:00:00+00:00", refusals_24h: 1,
  server_errors_24h: 0, machine_identity: true,
  ...over,
});

describe("a Vertex outage reaches the health banner", () => {
  it("🔴 a failed token step reads as a failing vendor", () => {
    const rows = healthFromWire({ providers: [healthRow()] });
    expect(rows.map((r) => r.provider)).toEqual(["vertex_ai"]);
    const alert = healthAlert(rows);
    expect(alert?.tone).toBe("danger");
    expect(alert?.providers).toEqual(["vertex_ai"]);
  });

  it("🔴 says the Google identity gets no token, names the next step, and no key", () => {
    const alert = healthAlert(healthFromWire({ providers: [healthRow()] }));
    expect(alert?.headline).toBe("No Google identity token.");
    expect(alert?.text).toContain("Vertex gets no token from the platform's Google identity");
    expect(alert?.text).toContain("service account");
    expect(alert?.text).toContain("roles/aiplatform.user");
    expect(alert?.text).not.toMatch(/key/i);
    expect(alert?.text).not.toContain("vertex_ai");
  });

  it("the panel chip says the identity has no token, and a key row is unchanged", () => {
    const [vx] = healthFromWire({ providers: [healthRow()] });
    expect(healthLabel(vx.status, vx.machineIdentity)).toBe("No identity token");
    expect(healthLabel("refusing")).toBe("Key rejected");
  });

  it("a key row beside it keeps its own sentence, and the headline says both", () => {
    const alert = healthAlert(healthFromWire({
      providers: [healthRow(), { ...healthRow(), provider: "openai", machine_identity: undefined }],
    }));
    expect(alert?.headline).toBe("AI is failing.");
    expect(alert?.text).toContain("openai is rejecting our key.");
  });

  it("🔴 off: a row without the flag reads as before", () => {
    const rows = healthFromWire({
      providers: [{ ...healthRow(), provider: "openai", machine_identity: undefined }],
    });
    expect("machineIdentity" in rows[0]).toBe(false);
    const alert = healthAlert(rows);
    expect(alert?.headline).toBe("Key rejected.");
    expect(alert?.text).toBe(
      "openai is rejecting our key. Every AI call through it fails until the key is fixed.",
    );
  });
});

describe("the Providers page and the go-live rail (review P1)", () => {
  it("the credential list carries the identity vendors only when sent", () => {
    expect(identityVendorsFromWire({ credentials: [] })).toEqual([]);
    expect(identityVendorsFromWire({ credentials: [], machine_identity_vendors: ["vertex_ai"] }))
      .toEqual(["vertex_ai"]);
  });

  it("names Vertex by its product name, not its slug", () => {
    expect(identityLabel("vertex_ai")).toBe("Vertex");
    expect(identityLabel("somevendor")).toBe("somevendor");
  });

  it("🔴 off: the coverage line is unchanged", () => {
    expect(coverageLine(ACCOUNTS)).toBe("Platform account armed for: deepseek, openai.");
    expect(coverageLine([])).toBe(
      "No platform credential is installed, so every AI call fails. Install one below.",
    );
  });

  it("on: the coverage line names the identity, with keys or without", () => {
    expect(coverageLine([], ["vertex_ai"])).toBe(
      "Vertex signs with the platform's Google identity, so it needs no key.",
    );
    expect(coverageLine(ACCOUNTS, ["vertex_ai"])).toBe(
      "Platform account armed for: deepseek, openai. " +
        "Vertex signs with the platform's Google identity, so it needs no key.",
    );
  });

  const railCatalog = (over: Record<string, unknown> = {}) => ({
    ...catalogFromWire(WIRE({
      bindings: [{ tier: "fast", task: "chat", model: VERTEX, rank: 1 }],
      ...over,
    })),
    accounts: ACCOUNTS,
  });

  it("🔴 off: the rail still says a Vertex chain will fail", () => {
    const steps = goLiveSteps(railCatalog());
    const tiers = steps.find((x) => x.key === "tiers");
    expect(JSON.stringify(tiers)).toContain("no live vertex_ai account");
    const keys = steps.find((x) => x.key === "keys");
    expect(keys?.detail).toBe(
      "Armed for deepseek, openai. Every customer without their own key runs on these accounts.",
    );
  });

  it("on: the rail arms Vertex and names the identity", () => {
    const steps = goLiveSteps(railCatalog({ machine_identity_vendors: ["vertex_ai"] }));
    const tiers = steps.find((x) => x.key === "tiers");
    expect(JSON.stringify(tiers)).not.toContain("no live vertex_ai account");
    const keys = steps.find((x) => x.key === "keys");
    expect(keys?.state).toBe("done");
    expect(keys?.detail).toContain("Armed for deepseek, openai, Vertex.");
    expect(keys?.detail).toContain("Vertex signs with the platform's Google identity");
  });

  it("the coverage line is danger only when nothing can serve", () => {
    // Off: the class is the same as before.
    expect(coverageClass([])).toBe("banner danger");
    expect(coverageClass(ACCOUNTS)).toBe("note");
    // On with no key row: Vertex still serves, so the line is a plain note.
    expect(coverageClass([], ["vertex_ai"])).toBe("note");
  });

  it("the rail names Vertex, not its slug", () => {
    const cat = { ...railCatalog({ machine_identity_vendors: ["vertex_ai"] }), accounts: [] };
    const detail = goLiveSteps(cat).find((x) => x.key === "keys")?.detail ?? "";
    expect(detail).toContain("Armed for Vertex.");
    expect(detail).not.toContain("vertex_ai");
  });

  it("on with no key row at all: the keys step is done", () => {
    const cat = { ...railCatalog({ machine_identity_vendors: ["vertex_ai"] }), accounts: [] };
    expect(goLiveSteps(cat).find((x) => x.key === "keys")?.state).toBe("done");
  });
});
