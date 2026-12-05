import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * Task 5280: a member deletes a workflow and an app from the library with two
 * clicks, the "…" menu item and the confirm. The API is stubbed.
 */
const ADMIN = {
  authenticated: true, email: "admin@example.com", name: "Asha Rao", is_admin: true,
  features: ["studio", "workflows", "build.apps"], permissions: [], capabilities: [], roles: ["owner"],
  organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};
const PKG = "11111111-2222-3333-4444-555555555555";
const WF = { id: "wf1", name: "Lead intake", description: "Route new leads", status: "draft", owner_email: "admin@example.com", trigger_count: 1 };

async function open(page: Page, refuse = false) {
  const deletes: string[] = [];
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" }, "studio/skills": { skills: [] } },
    { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  await page.route(/\/api\/workflows(\/wf1)?(\?.*)?$/, (route) => {
    if (route.request().method() !== "DELETE") return route.fulfill({ json: [WF] });
    deletes.push(new URL(route.request().url()).pathname);
    return refuse
      ? route.fulfill({ status: 403, json: { detail: "You may not delete workflows." } })
      : route.fulfill({ status: 204, body: "" });
  });
  await page.route(/\/api\/studio\/packages(\/[^?]*)?(\?.*)?$/, (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/delete-preview")) {
      return route.fulfill({ json: { confirm: "t1", package: { name: "Shop floor" }, objects: [], totals: { records: 3, versions: 1 } } });
    }
    if (route.request().method() === "DELETE") {
      deletes.push(path);
      return route.fulfill({ json: { deleted: true, records_removed: 3 } });
    }
    return route.fulfill({ json: { admin: false, packages: [{ id: PKG, name: "Shop floor", status: "draft", live_version: null, updated_at: null }] } });
  });
  await page.goto("/studio");
  return deletes;
}

test.describe.configure({ timeout: 150_000 });

test("a workflow is deleted from its card with two clicks", async ({ page }) => {
  const deletes = await open(page);
  const more = page.getByRole("button", { name: "More for Lead intake" });
  await expect(more).toBeVisible({ timeout: 90_000 });
  await more.click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await expect(page).toHaveURL(/\/studio$/);
  await page.getByRole("button", { name: "Delete workflow" }).click();
  await expect(more).toHaveCount(0);
  expect(deletes).toEqual(["/api/workflows/wf1"]);
});

test("an app is deleted from its card with two clicks", async ({ page }) => {
  const deletes = await open(page);
  const more = page.getByRole("button", { name: "More for Shop floor" });
  await expect(more).toBeVisible({ timeout: 90_000 });
  await more.click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await expect(page.getByRole("dialog")).toContainText("3 records");
  await page.getByRole("button", { name: "Delete app" }).click();
  await expect(more).toHaveCount(0);
  expect(deletes).toEqual([`/api/studio/packages/${PKG}`]);
});

test("the keyboard opens the menu, Escape closes it, and the card stays shut", async ({ page }) => {
  const deletes = await open(page);
  const more = page.getByRole("button", { name: "More for Lead intake" });
  await expect(more).toBeVisible({ timeout: 90_000 });
  await more.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("menuitem", { name: "Open" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("menu")).toHaveCount(0);
  await expect(more).toBeFocused();
  await expect(page).toHaveURL(/\/studio$/);
  expect(deletes).toEqual([]);
});

test("a refused delete keeps the dialog and shows the reason of the server", async ({ page }) => {
  await open(page, true);
  const more = page.getByRole("button", { name: "More for Lead intake" });
  await expect(more).toBeVisible({ timeout: 90_000 });
  await more.click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Delete workflow" }).click();
  await expect(page.getByRole("dialog")).toContainText("You may not delete workflows.");
  // The open dialog hides the page from the roles, so read the card by its mark.
  await expect(page.locator('[data-workflow-card="wf1"]')).toHaveCount(1);
});

/**
 * The widest footer of a Workshop card: a template, a usage figure, the
 * Archived label and both links. Nothing may leave its card, and each control
 * must be on top at its own centre. Mutation: take `flex-wrap` off the footer.
 */
const WORST = ["one", "two", "three", "four"].map((n) => ({
  slug: `loans-${n}`, name: `Demo unit loans ${n}`, icon: "L", description: "Track loans", status: "archived",
  visibility: "org", live_version: 12, owner_email: "admin@example.com", updated_at: "2026-12-01T10:00:00Z",
  role: "own", pinned: true, is_template: true, month_calls: 40, month_cost_usd: 123.45,
}));

for (const width of [1280, 1440, 390]) {
  test(`the worst-case app card fits at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page);
    const pins: string[] = [];
    await page.route(/\/api\/apps(\/[^?]*)?(\?.*)?$/, (route) => {
      if (route.request().url().endsWith("/pin")) {
        pins.push(route.request().method());
        return route.fulfill({ json: {} });
      }
      return route.fulfill({ json: WORST });
    });
    await page.reload();
    const first = page.getByRole("button", { name: "More for Demo unit loans one" });
    await expect(first).toBeVisible({ timeout: 90_000 });

    for (const app of WORST) {
      const bad = await page.locator(`[data-app-card="${app.slug}"]`).evaluate((root) => {
        const box = root.getBoundingClientRect();
        const out: string[] = [];
        for (const el of root.querySelectorAll<HTMLElement>("*")) {
          const r = el.getBoundingClientRect();
          // The `sr-only` text is 1 px wide and out of the flow.
          if (r.width > 1 && (r.right > box.right + 0.5 || r.left < box.left - 0.5)) {
            out.push(`outside: ${el.textContent?.trim()} by ${Math.round(r.right - box.right)}`);
          }
        }
        for (const el of root.querySelectorAll<HTMLElement>('button, [role="link"], [role="button"]')) {
          el.scrollIntoView({ block: "center" });
          const r = el.getBoundingClientRect();
          // The card is a button with controls on it, so read a point near its left edge.
          const x = el.querySelector("[data-card-footer]") ? r.left + 6 : r.left + r.width / 2;
          const hit = document.elementFromPoint(x, r.top + r.height / 2);
          if (!hit || !el.contains(hit)) out.push(`covered: ${el.getAttribute("aria-label") ?? el.textContent?.trim()}`);
        }
        return out;
      });
      expect(bad, app.slug).toEqual([]);
    }

    await first.scrollIntoViewIfNeeded();
    await first.click();
    await expect(page.getByRole("menuitem", { name: "Remove from templates" })).toBeVisible();
    await page.getByRole("menuitem", { name: "Unpin" }).click();
    await expect.poll(() => pins).toEqual(["DELETE"]);
  });
}
