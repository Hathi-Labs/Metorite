/**
 * USG-2 (task 7035): each path of `operator_usage_analytics.md` §4.1 gives its
 * key, and no slug is sent.
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { CUSTOM_APP, USAGE_KEYS, usageKey } from "./usageKey";

const COMMON = join(process.cwd(), "../../packages/acb_common/acb_common");
const MANIFESTS: string[] = readdirSync(join(COMMON, "app_manifests/shell"))
  .filter((f) => f.endsWith(".json"))
  .map((f) => (JSON.parse(readFileSync(join(COMMON, "app_manifests/shell", f), "utf8")) as { id: string }).id);
const APP = "8b0f7f1e-5a0e-4a53-9d5b-0d7a1f6c2e11";

describe("the closed list", () => {
  it("equals the shell manifests, plus the custom app", () => {
    expect(MANIFESTS.length).toBeGreaterThan(20);
    expect([...USAGE_KEYS].sort()).toEqual([...MANIFESTS, CUSTOM_APP].sort());
  });

  it("equals MODULE_KEYS of the gateway", () => {
    const py = readFileSync(join(COMMON, "usage_keys.py"), "utf8");
    const block = py.split("MODULE_KEYS: frozenset[str] = frozenset({")[1].split("})")[0];
    const keys = [...block.replace("CUSTOM_APP", `"${CUSTOM_APP}"`).matchAll(/"([a-z-]+)"/g)].map((m) => m[1]);
    expect(keys.sort()).toEqual([...USAGE_KEYS].sort());
  });
});

describe("the path table of §4.1", () => {
  it.each([
    ["/", "", { module: "home" }],
    ["/studio/package-preview", `?pkg=${APP}`, { module: CUSTOM_APP, app_id: APP }],
    ["/studio/package-preview", `?object=lead&pkg=${APP}&view=x`, { module: CUSTOM_APP, app_id: APP }],
    ["/studio/package-preview", "?pkg=acme-payroll", { module: CUSTOM_APP }],
    ["/studio/package-preview", `?pkg=${APP}x`, { module: CUSTOM_APP }],
    ["/studio/package-preview", "", { module: CUSTOM_APP }],
    ["/build/apps/acme-payroll", "", { module: CUSTOM_APP }],
    ["/build/apps/acme-payroll/", "", { module: CUSTOM_APP }],
    ["/build/apps/acme-payroll/edit", "", { module: "studio" }],
    ["/build/apps/edit", "", { module: CUSTOM_APP }],
    ["/build/apps", "", { module: "studio" }],
    ["/build/agents", "", { module: "studio" }],
    ["/studio/workflows", "", { module: "workflows" }],
    ["/studio/workflows/w1", "", { module: "workflows" }],
    ["/workflows", "", { module: "workflows" }],
    ["/studio", "", { module: "studio" }],
    ["/studio/build", `?pkg=${APP}`, { module: "studio" }],
    ["/studio/approvals", "", { module: "studio" }],
    ["/settings/appearance", "", { module: "appearance" }],
    ["/settings", "", { module: "organization" }],
    ["/settings/organization", "", { module: "organization" }],
    ["/settings/usage", "", { module: "organization" }],
    ["/crm/deals/42", "?q=acme", { module: "crm" }],
    ["/people/me", "", { module: "people" }],
  ])("%s%s", (path, search, key) => {
    expect(usageKey(path, search)).toEqual(key);
  });

  it("gives /<id> its own id", () => {
    const named = ["home", "studio", "workflows", "appearance", "organization"];
    for (const id of MANIFESTS.filter((m) => !named.includes(m))) {
      expect(usageKey(`/${id}`)).toEqual({ module: id });
    }
  });

  it.each([
    "/inbox", "/foreman", "/centers", "/centers/sales", "/access", "/connect",
    "/machine-health", "/apps", "/apps/acme-payroll", "/signin", "/crm-old", "/nobody",
    "/custom-app", "/home",
  ])("%s sends nothing", (path) => {
    expect(usageKey(path)).toBeNull();
  });

  it("never sends a slug, a query or a part of a path", () => {
    for (const path of [
      "/build/apps/zz-secret", "/build/apps/zz-secret/edit", "/build/apps/zz-secret/zz-secret",
      "/studio/zz-secret", "/crm/zz-secret", "/zz-secret", "/apps/zz-secret",
      "/studio/package-preview", "/settings/zz-secret", "/projects/zz-secret",
    ]) {
      const sent = JSON.stringify(usageKey(path, "?q=zz-secret&pkg=zz-secret"));
      expect(sent).not.toContain("zz-secret");
    }
  });
});
