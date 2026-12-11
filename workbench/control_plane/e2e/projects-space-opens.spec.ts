import { expect, test, type Page } from "@playwright/test";

import { RAIL_TREE } from "./rail-rows-fixture";
import { SAFE_EMPTY } from "./visual/harness";

/**
 * Task 5923 (owner, 2026-12-10): the ACTIVE space opens in the Projects
 * sidebar and shows its projects. Every other space starts closed. A close
 * by the member wins.
 */

const SPACE = RAIL_TREE.rows[0];
const OTHER = RAIL_TREE.rows[1];
const CHILD = SPACE.children[0].name;

async function setup(page: Page, path: string) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/**", (route) => route.fulfill({ json: SAFE_EMPTY }));
  await page.route("**/api/projects/tree", (route) => route.fulfill({ json: RAIL_TREE }));
  await page.goto(path);
  await expect(page.getByText(SPACE.name).first()).toBeVisible({ timeout: 20_000 });
}

const rail = (page: Page) => page.locator("[data-rail-row]");
const toggle = (page: Page, name: string) =>
  page.locator(`[data-rail-row] button[aria-label$=" ${name}"]`).first();

test("a click on a space shows its projects in the sidebar", async ({ page }) => {
  // The page lands on the first space, which is active, so it is open.
  await setup(page, "/projects");
  await expect(rail(page).getByText(CHILD, { exact: true }).first()).toBeVisible();
  // Every other space starts closed, until the member picks it.
  const first = OTHER.children[0].name;
  await expect(rail(page).getByText(first, { exact: true })).toHaveCount(0);
  // The label's name carries the open count, so find the row by its text.
  await rail(page)
    .filter({ has: page.getByText(OTHER.name, { exact: true }) })
    .first()
    .locator("[data-rail-label]")
    .click();
  await expect(rail(page).getByText(first, { exact: true }).first()).toBeVisible();
  await expect(toggle(page, OTHER.name)).toHaveAttribute("aria-expanded", "true");
});

test("a space with projects shows its chevron at rest", async ({ page }) => {
  await setup(page, "/projects");
  await page.mouse.move(1200, 600);
  const t = toggle(page, OTHER.name);
  await expect(t).toBeVisible();
  expect(await t.evaluate((el) => Number(getComputedStyle(el).opacity))).toBe(1);
});

test("landing on a space by its address shows its projects", async ({ page }) => {
  await setup(page, `/projects?project=${SPACE.id}`);
  await expect(rail(page).getByText(CHILD, { exact: true }).first()).toBeVisible();
  await expect(toggle(page, SPACE.name)).toHaveAttribute("aria-expanded", "true");
  await expect(rail(page).getByText(OTHER.children[0].name, { exact: true })).toHaveCount(0);
});

test("a close by the member wins, and the keyboard opens it again", async ({ page }) => {
  await setup(page, `/projects?project=${SPACE.id}`);
  const t = toggle(page, SPACE.name);
  await expect(t).toHaveAttribute("aria-expanded", "true");
  await t.focus();
  await page.keyboard.press("Enter");
  await expect(t).toHaveAttribute("aria-expanded", "false");
  await expect(rail(page).getByText(CHILD, { exact: true })).toHaveCount(0);
  await page.keyboard.press("Enter");
  await expect(t).toHaveAttribute("aria-expanded", "true");
});
