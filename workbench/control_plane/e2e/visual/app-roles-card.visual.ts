import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

import { install, startTurn, type Step } from "../chat-card-order-fixture";
import { captureContexts } from "./harness";

/**
 * The captures of the card that gives or takes a role in a Studio app (SHARE-1c-3b, task 6698).
 *
 *     UX_OUT=/some/folder npx playwright test e2e/visual/app-roles-card.visual.ts --project=visual
 *
 * The text is the one of `tests/fixtures/studio_people_cards.json`. `test_studio_people_tool.py`
 * holds that file equal to the text that the tool sends.
 */
const OUT = process.env.UX_OUT || "ux-shots/app-roles-card";
const CARDS = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../../tests/fixtures/studio_people_cards.json"), "utf8"),
) as Record<string, { title: string; detail: string; context: string }>;

const steps = (name: string): Step[] => [
  { ev: { type: "message_start", messageId: "m-1" } },
  { ev: { type: "delta", content: "I checked the role. Please look at the card.", messageId: "m-1" } },
  { ev: { type: "message_end", messageId: "m-1" } },
  { ev: { type: "tool_start", id: "t-role", name: "studio_app_people",
    args: { act: name.startsWith("take") ? "take_role" : "give_role" } } },
  { ev: { type: "custom", name: "confirmation_requested",
    value: { request_id: "e".repeat(32), fenced: true, ...CARDS[name] } } },
  { wait: "never" },
];

test.describe("the card of a role in an app", () => {
  test.setTimeout(240_000);

  for (const name of ["give_role", "give_role_team", "take_role"]) {
    test(name, async ({ page }) => {
      await page.setViewportSize({ width: 1440, height: 1000 });
      await install(page, { steps: steps(name) }, { build: false });
      await startTurn(page);
      const card = page.locator("[data-confirmation-card]");
      // The card draws the marks « and » as type, and not as characters.
      await expect(card).toContainText(CARDS[name].title.replace(/[«»]/g, ""), { timeout: 60_000 });
      await page.mouse.move(4, 4);
      await captureContexts(page, `app-role-${name}`, { out: OUT });
    });
  }
});
