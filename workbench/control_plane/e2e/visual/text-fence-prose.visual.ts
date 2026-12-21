import { expect, test } from "@playwright/test";

import { install, startTurn, type Step } from "../chat-card-order-fixture";
import { captureContexts } from "./harness";

/**
 * The captures of a reply draft in a "text" fence (task 6389, Aroh).
 *
 *     BRAND=aroh UX_OUT=/some/folder npx playwright test e2e/visual/text-fence-prose.visual.ts --project=visual
 *     BRAND=aroh NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE=1 UX_OUT=... (the same)
 *
 * The first command draws the code block of before. The second draws the
 * fence as prose, with its Copy action. Next reads the flag when the dev
 * server starts, so each form needs its own run.
 */
const OUT = process.env.UX_OUT || "ux-shots/text-fence-prose";
const ON = process.env.NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE === "1";

const ANSWER =
  "Here is a reply that you can use:\n\n```text\nHi Ravi,\n\nThank you for the quote for the " +
  "200 valve bodies. We accept the price and the delivery date of 9 January.\n\nPlease send " +
  "the pro forma invoice, so we can release the advance.\n\nRegards,\nAsha\n```\n\n" +
  "Tap Send on the card when you want to send it.";

const STEPS: Step[] = [
  { ev: { type: "message_start", messageId: "m-1" } },
  { ev: { type: "delta", content: ANSWER, messageId: "m-1" } },
  { ev: { type: "message_end", messageId: "m-1" } },
  { ev: { type: "done" } },
];

test.describe("a text fence in a chat answer", () => {
  test.setTimeout(240_000);

  test(ON ? "after" : "before", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await install(page, { steps: STEPS }, { build: false });
    await startTurn(page);
    await expect(page.getByText("Tap Send on the card", { exact: false }).first()).toBeVisible({ timeout: 60_000 });
    const prose = page.locator("[data-prose-fence]");
    await expect(prose).toHaveCount(ON ? 1 : 0);
    await page.mouse.move(4, 4);
    await captureContexts(page, `text-fence-${ON ? "after" : "before"}`, {
      out: OUT, only: ["mobile-390", "light-1440"],
    });
  });
});
