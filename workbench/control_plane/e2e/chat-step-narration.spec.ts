import { expect, test, type Page } from "@playwright/test";

import {
  ANSWER, LINE_1, LINE_2, ONE_STEP_ANSWER, install, multiStep, oneStep, release, startTurn,
} from "./chat-step-narration-fixture";

/**
 * The step lines of a long chat turn (task 5843, `projects_ai_chat.md`
 * §24.13). No model runs here: the page gets the events of a recorded
 * multi-step run through a stubbed `/api/agent/chat`, and the real client
 * code draws them (the hook, `chatStream`, `stepNarration`, `MessageBubble`).
 *
 * 1. Flag on, a multi-step run: each step line shows in the flow while the
 *    run works. After the answer, the lines leave the flow, sit in the step
 *    trail, and the answer is the one answer block.
 * 2. Flag on, a one-step run: no step line.
 * 3. Flag off (no `step_narration` event): the text draws as before.
 */

// The history sidebar can show the same text, so a page-wide text match can
// find two elements. The answer is markdown, so it draws in a <p>. The
// sidebar row does not (task 6234).
const inChat = (page: Page, text: string) => page.locator("p", { hasText: text });

test("flag on: the step lines show while the run works, then fold into the trail", async ({ page }) => {
  test.setTimeout(240_000);
  await install(page, multiStep(true));
  await startTurn(page, "What price did Lutz quote on the newest PO for S14446?");

  const lines = page.locator("[data-step-lines] li");
  await expect(lines).toHaveCount(2, { timeout: 30_000 });
  await expect(lines.nth(0)).toHaveText(LINE_1);
  await expect(lines.nth(1)).toHaveText(LINE_2);
  // A step line is not answer text: no prose block holds it.
  await expect(inChat(page, "Found 4 purchase orders")).toHaveCount(0);

  await release(page);
  await expect(inChat(page, ANSWER)).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("[data-step-lines]")).toHaveCount(0);
  // The answer is the one answer block, with no step line in it.
  await expect(inChat(page, "Found 4 purchase orders")).toHaveCount(0);

  // The lines stay readable: open the trail.
  await page.locator("[data-trail-head]").first().click();
  const body = page.locator("[data-trail-body]").first();
  await expect(body).toContainText(LINE_1);
  await expect(body).toContainText(LINE_2);
});

test("flag on: a one-step turn shows no step line", async ({ page }) => {
  test.setTimeout(240_000);
  await install(page, oneStep());
  await startTurn(page, "What is due this week?");
  await expect(inChat(page, ONE_STEP_ANSWER)).toBeVisible({ timeout: 30_000 });
  await release(page);
  await expect(page.locator("[data-step-lines]")).toHaveCount(0);
  await expect(inChat(page, ONE_STEP_ANSWER)).toBeVisible();
});

test("flag off: the text between steps draws as before", async ({ page }) => {
  test.setTimeout(240_000);
  await install(page, multiStep(false));
  await startTurn(page, "What price did Lutz quote on the newest PO for S14446?");
  await expect(inChat(page, LINE_2)).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("[data-step-lines]")).toHaveCount(0);
  await release(page);
  await expect(inChat(page, ANSWER)).toBeVisible({ timeout: 30_000 });
  await expect(inChat(page, LINE_1)).toBeVisible();
  await expect(page.locator("[data-step-lines]")).toHaveCount(0);
});
