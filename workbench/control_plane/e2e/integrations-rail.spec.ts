/**
 * The rail of /integrations opens each view, also after a reload (NAV-1, task 5237).
 *
 * On 2026-12-05 the rows stopped opening views for a while. Three things could do
 * that, and each has a test here:
 * - the rail of the catalog replaces the old rail after the shell read, under a click;
 * - the address of a provider return stays, and holds the page on Connected;
 * - a release removed the code file that a tab from before it asks for.
 *
 * The BFF is mocked, so no gateway runs.
 */
import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

const ADMIN = {
  authenticated: true,
  email: "asha@acme.example",
  name: "Asha Rao",
  is_active: true,
  is_admin: true,
  features: ["integrations"],
  features_denied: [],
  permissions: ["admin:members:read", "integrations:manage"],
  capabilities: ["admin:members:read", "integrations:manage"],
  roles: ["owner"],
  agents: [],
  denied: [],
  organization: { id: "org-1", slug: "acme", display_name: "Acme Works" },
};

/** The rows of each rail, with the view that the address then names. */
const OLD_RAIL = [
  ["API keys", "keys"],
  ["AI agents", "agents"],
  ["Connections", null],
] as const;
const CATALOG_RAIL = [
  ["Connected", "connections"],
  ["AI agents", "agents"],
  ["Browse", "browse"],
] as const;

/** A whole layout: the page drops an answer that is not one. */
const SHELL = { preset: "engineer", answered: "answered", pins: [], known: [], cardOrder: null, newOrder: null };

async function setup(page: Page, catalog: boolean, shellDelayMs = 0) {
  // The shell bar reads the layout, and a build of the suite starts with the bar off.
  if (catalog) await page.addInitScript(() => localStorage.setItem("cc-shell-nav", "1"));
  await stubApi(
    page,
    { "auth/me": ADMIN, health: { gateway: "up" }, "integrations/connections": { connections: [] } },
    { arrayPaths: /^(notes|chat|agent\/|apps|agents)\b/ },
  );
  await page.route("**/api/auth/me/shell", async (r) => {
    if (shellDelayMs) await new Promise((done) => setTimeout(done, shellDelayMs));
    await r.fulfill({ json: { ...SHELL, integrations_catalog: catalog } });
  });
}

async function openEachRow(page: Page, rows: readonly (readonly [string, string | null])[]) {
  const rail = page.getByRole("navigation", { name: "Integrations views" });
  for (const [label, view] of rows) {
    const row = rail.getByRole("button", { name: label, exact: true });
    await row.click();
    await expect.poll(() => new URL(page.url()).searchParams.get("view")).toBe(view);
    await expect(row).toHaveAttribute("aria-current", "page");
  }
}

for (const [name, catalog, rows] of [
  ["the old rail", false, OLD_RAIL],
  ["the catalog rail", true, CATALOG_RAIL],
] as const) {
  test(`${name}: each row opens its view after a reload of each view`, async ({ page }) => {
    test.setTimeout(120_000);
    await setup(page, catalog);
    for (const [, view] of rows) {
      await page.goto(view ? `/integrations?view=${view}` : "/integrations");
      await page.reload();
      await openEachRow(page, rows);
    }
  });
}

test("a slow shell read: the first click already meets the catalog rail", async ({ page }) => {
  await setup(page, true, 1500);
  await page.goto("/integrations?view=agents");
  await page.reload();
  // Playwright clicks as soon as a row is there. An old rail before the read has no "Browse".
  const rail = page.getByRole("navigation", { name: "Integrations views" });
  await rail.getByRole("button").first().click();
  await expect(page).toHaveURL(/view=browse$/);
  await expect(rail.getByRole("button", { name: "API keys" })).toHaveCount(0);
  await openEachRow(page, CATALOG_RAIL);
});

for (const query of ["api_connected=zoho-books", "api_pick=zoho-books", "mcp_connected=acme"]) {
  test(`an address with ${query} does not hold the page on Connected`, async ({ page }) => {
    await setup(page, true);
    await page.goto(`/integrations?${query}`);
    await page.reload();
    await openEachRow(page, CATALOG_RAIL);
  });
}

test("a code file that a release removed reloads the page one time, and the rows work", async ({ page }) => {
  await setup(page, true);
  await page.goto("/integrations?view=agents");
  await openEachRow(page, CATALOG_RAIL);
  const mark = () => page.evaluate(() => (window as { __mark?: boolean }).__mark === true);
  const staleFile = () =>
    page.evaluate(() => {
      (window as { __mark?: boolean }).__mark = true;
      void Promise.reject(Object.assign(new Error("Failed to load chunk /_next/static/chunks/old.js"), { name: "ChunkLoadError" }));
    });

  await staleFile();
  await expect.poll(() => mark().catch(() => true)).toBe(false);
  await openEachRow(page, CATALOG_RAIL);

  // A second fault inside the guard time asks the member, so nothing loops.
  await staleFile();
  await expect(page.getByRole("button", { name: "Reload" })).toBeVisible();
  expect(await mark()).toBe(true);
});
