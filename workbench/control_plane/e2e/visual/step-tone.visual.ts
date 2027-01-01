import { expect, test, type Page } from "@playwright/test";

import { install, release, startTurn } from "../chat-step-narration-fixture";
import { RETRIED_ANSWER, UNDONE_ANSWER, retried, undone, waits } from "../chat-step-tone-fixture";
import { captureContexts } from "./harness";

/**
 * The captures of a failed step in the chat (task 6982): a try that a later call replaced, a
 * failure while the turn runs, and work that did not get done. Each state is open and closed.
 *
 *     UX_OUT=/some/folder npx playwright test e2e/visual/step-tone.visual.ts --project=visual
 */
const OUT = process.env.UX_OUT || "ux-shots/step-tone";
const WIDE = ["dark-1440", "light-1440", "compact-1440", "accent-violet-1440", "mobile-390"];

async function shoot(page: Page, name: string) {
  await page.mouse.move(4, 4);
  await captureContexts(page, name, { out: OUT, only: WIDE });
  // The harness has no light phone, so the light class goes on by hand.
  await page.evaluate(() => document.documentElement.classList.add("light"));
  await captureContexts(page, `${name}--light`, { out: OUT, only: ["mobile-390"] });
  await page.evaluate(() => document.documentElement.classList.remove("light"));
}
const head = (page: Page) => page.locator("[data-trail-head]").first();

test.describe("a failed step", () => {
  test.setTimeout(400_000);

  test("retried", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await install(page, retried);
    await startTurn(page, "What is open with Lutz? Add a task to call them.");
    await head(page).click();
    await expect(page.locator('[data-failed-tone="open"]')).toBeVisible({ timeout: 30_000 });
    await shoot(page, "running-open");
    await release(page);
    await expect(page.locator("p", { hasText: RETRIED_ANSWER })).toBeVisible({ timeout: 30_000 });
    await shoot(page, "retried-open");
    await head(page).click();
    await shoot(page, "retried-closed");
  });

  test("undone", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await install(page, undone);
    await startTurn(page, "Add a task to call Lutz.");
    await release(page);
    await expect(page.locator("p", { hasText: UNDONE_ANSWER })).toBeVisible({ timeout: 30_000 });
    await shoot(page, "undone-closed");
    await head(page).click();
    await shoot(page, "undone-open");
  });

  test("waits", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await install(page, waits);
    await startTurn(page, "Add a task, and then send the mail.");
    await expect(page.locator("[data-confirmation-card]")).toBeVisible({ timeout: 30_000 });
    await shoot(page, "card-waits");
  });
});
