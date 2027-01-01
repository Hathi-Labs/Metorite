import { expect, test, type Page } from "@playwright/test";

import { install, release, startTurn } from "./chat-step-narration-fixture";
import { RETRIED_ANSWER, UNDONE_ANSWER, retried, undone, waits } from "./chat-step-tone-fixture";

/**
 * A failed step in the chat (task 6982). Red means that the work did not get done. No model runs:
 * the page gets the events through a stubbed `/api/agent/chat`, and the real client draws them.
 */
/** The receipt card of a write that failed. */
const CARD = "Task created — didn't work";
const head = (page: Page) => page.locator("[data-trail-head]").first();
const tones = (page: Page) => page.locator("[data-trail-body] [data-failed-tone]");
const toneList = (page: Page) => tones(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-failed-tone")));

test("a failed step that worked on the next try is calm, while the turn runs and after it", async ({ page }) => {
  test.setTimeout(240_000);
  await install(page, retried);
  await startTurn(page, "What is open with Lutz? Add a task to call them.");
  await expect(head(page)).toBeVisible({ timeout: 30_000 });
  await head(page).click();

  // The turn runs: the write failed, and the assistant can still try again.
  await expect.poll(() => toneList(page)).toEqual(["retried", "open"]);
  await expect(page.locator("[data-trail-undone]")).toHaveCount(0);
  await expect(page.getByText(CARD)).toHaveCount(0);

  await release(page);
  await expect(page.locator("p", { hasText: RETRIED_ANSWER })).toBeVisible({ timeout: 30_000 });
  await expect.poll(() => toneList(page)).toEqual(["retried", "retried"]);
  await expect(page.locator("[data-trail-undone]")).toHaveCount(0);
  await expect(page.getByText(CARD)).toHaveCount(0);
});

test("a step that did not get done is red in the row and in the header after the turn", async ({ page }) => {
  test.setTimeout(240_000);
  await install(page, undone);
  await startTurn(page, "Add a task to call Lutz.");
  await release(page);
  await expect(page.locator("p", { hasText: UNDONE_ANSWER })).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("[data-trail-undone]")).toHaveText("1 step didn't work");
  await expect(page.getByText(CARD)).toBeVisible();
  await head(page).click();
  await expect.poll(() => toneList(page)).toEqual(["red"]);
});

test("while a card waits on the member, a failure before it shows", async ({ page }) => {
  test.setTimeout(240_000);
  await install(page, waits);
  await startTurn(page, "Add a task, and then send the mail.");
  await expect(page.locator("[data-confirmation-card]")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("[data-trail-undone]")).toHaveText("1 step didn't work");
  await expect(page.getByText(CARD)).toBeVisible();
});
