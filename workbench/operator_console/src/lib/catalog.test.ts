// WS-31 CP-10 slice 3b — the operator's model catalog surface.
//
// Spec: `specs/customer_console.md` §6A · §6A.9 · D60 · D61.
//
// ⚠️ **This surface RELOCATES a capability across the tenancy boundary.** A
// complete three-tab model console already exists in the CUSTOMER product at
// `settings/models/page.tsx`, hidden only by D49's `preview`. Model operations
// are an operator concern — the keys are ours, the rate card is ours, and a
// customer must never see a model at all (D32.7).

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { entry } from "./nav";

import {  singular, type ModelRate } from "./catalog";

const SRC = join(__dirname, "..");
const read = (p: string) => readFileSync(join(SRC, p), "utf8");
const TABLE = read("app/ai/models/ModelTable.tsx");
const ADD = read("app/ai/models/AddModels.tsx");
const PAGE = read("app/ai/models/page.tsx");

/** ⚠️ Strip comments before scanning. A file that EXPLAINS why it does not do
 *  something must not fail the fence that checks it does not. Seven times in
 *  this repo, and counting. */
const code = (t: string) =>
  t.replace(/\/\*[\s\S]*?\*\//g, " ").replace(/^\s*\/\/.*$/gm, " ");

const CARD = (over: Partial<ModelRate> = {}): ModelRate => ({
  model: "m",
  task: "chat",
  unit: "tokens",
  mode: "priced",
  inputPer1k: "2",
  outputPer1k: "6",
  cachedInputPer1k: "0.5",
  creditsPerUnit: "0",
  ...over,
});

describe("unit names read as English", () => {
  it("singularises the units we actually use", () => {
    expect(singular("minutes")).toBe("minute");
    expect(singular("images")).toBe("image");
    expect(singular("characters")).toBe("character");
  });

  it("leaves a unit that is already singular alone", () => {
    expect(singular("token")).toBe("token");
  });
});

describe("the surface", () => {
  it("🔴 the catalog runs NO fetch of its own", () => {
    // The list is read by the server component with the caller's own token. A
    // client fetch would put a cross-tenant read on a path the browser can
    // replay, and would reach the Console as `breakglass`.
    expect(code(TABLE)).not.toContain("fetch(");
    expect(PAGE).not.toContain("use client");
    expect(PAGE).toContain("readAiCatalog");
  });

  it("shows a refusal word for word, on each surface that writes", () => {
    // The Console is the authority on a refusal. It knows the unit rule, the
    // capability rule and the pricing rule.
    for (const f of [TABLE, ADD, read("app/ai/models/ModelDrawer.tsx"), read("app/ai/models/VendorKey.tsx"), read("app/ai/CreditPrice.tsx")]) {
      expect(code(f)).toContain("r.error");
    }
  });

  it("is reachable from the sidebar, and so are its neighbours", () => {
    // Tiers and Models are the two tabs of the one AI entry (OPC-1).
    expect(entry("ai").tabs.map((t) => [t.label, t.href])).toEqual([
      ["Tiers", "/ai"],
      ["Models", "/ai/models"],
    ]);
  });

  it("offers no way to EDIT a binding or a rate", () => {
    // §6A.5: both are INSERT-only. A past invoice must stay readable against
    // what it was actually charged on, so there is no PATCH and no PUT.
    //
    // 📌 **`DELETE` was on this list until 2026-09-24 (H-178), and the verb
    // was standing in for the invariant.** The invariant is *no row is
    // destroyed*. The tiers board now issues `DELETE /catalog/bindings` to
    // take a job OFF THE AIR, and the Console answers it by APPENDING a
    // tombstone — the superseded binding stays readable exactly as §6A.5
    // requires. Keeping the verb banned would have banned the fix for a
    // broken tier while changing nothing about what is destroyed.
    //
    // ⚠️ So the invariant is asserted where it is TRUE, in the test below,
    // rather than inferred from a verb here.
    for (const f of [TABLE, ADD, read("lib/tierSave.ts"), read("lib/modelForm.ts"), read("app/ai/TierDrawer.tsx")]) {
      expect(code(f)).not.toMatch(/"PATCH"|"PUT"/);
    }
  });

  it("🔴 the unbind APPENDS a tombstone and destroys no row", () => {
    // The invariant the verb used to stand for. Asserted against the Console
    // route itself, because that is the only place it can be true or false.
    const { readFileSync } = require("node:fs") as typeof import("node:fs");
    const { join } = require("node:path") as typeof import("node:path");
    const main = readFileSync(
      join(
        __dirname, "..", "..", "..", "..",
        "apps/services/customer_console/customer_console/main.py",
      ),
      "utf8",
    );
    const route = main.slice(main.indexOf("def unbind_tier("));
    const body = route.slice(0, route.indexOf("@app."));
    expect(body).toContain("INSERT INTO tier_binding");
    expect(body).not.toContain("DELETE FROM tier_binding");
    expect(body).not.toContain("UPDATE tier_binding");
  });
});
