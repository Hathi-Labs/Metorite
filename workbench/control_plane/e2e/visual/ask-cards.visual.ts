import { expect, test, type Page } from "@playwright/test";

import { OWNER_STEPS, install, startTurn } from "../chat-card-order-fixture";
import { capture, captureContexts, CONTEXTS } from "./harness";

/**
 * The captures of the question cards (ASK-1b and ASK-2, tasks 5887 and 5888).
 * It asserts nothing. The picture is the owner's of 2026-12-10: a Studio build
 * chat with a card of three questions, then an approval card.
 *
 *     UX_OUT=/some/folder npx playwright test e2e/visual/ask-cards.visual.ts --project=visual
 *
 * The dock test needs the flags of the Studio IDE:
 *
 *     NEXT_PUBLIC_STUDIO_ONE_IDE=1 NEXT_PUBLIC_STUDIO_FILES=1 NEXT_PUBLIC_STUDIO_IDE_APP=1 \
 *     NEXT_PUBLIC_SHELL_CHAT=1 NEXT_PUBLIC_SHELL_BAR=1 NEXT_PUBLIC_SHELL_NAV=1
 */
const OUT = process.env.UX_OUT || "ux-shots/ask-cards";
const DOCK = process.env.NEXT_PUBLIC_STUDIO_ONE_IDE === "1";
const PKG = "11111111-2222-3333-4444-555555555555";
const DESKTOP = ["dark-1440", "light-1440", "compact-1440", "accent-violet-1440"];

const card = (page: Page) => page.locator('[data-elicitation-card="open"]');

/** A pick, a typed answer, and a question that is still open. */
async function half(page: Page) {
  await expect(card(page)).toContainText("Who approves a quote?", { timeout: 60_000 });
  await card(page).getByRole("button", { name: "The sales team" }).click();
  await card(page).getByRole("button", { name: "Something else…" }).nth(1).click();
  await card(page).getByRole("textbox", { name: "Your own answer" }).fill("Our old quote book, scanned");
  await card(page).getByRole("textbox", { name: "Your own answer" }).blur();
  // Off the row, so its selected look shows and not its hover look.
  await page.mouse.move(4, 4);
}
async function finish(page: Page) {
  await card(page).getByRole("button", { name: "Nobody" }).click();
  await card(page).getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page.locator("[data-confirmation-card]")).toHaveCount(1, { timeout: 20_000 });
  await page.waitForTimeout(1_200);
}

async function phone(page: Page, name: string) {
  const light = CONTEXTS.find((c) => c.name === "light-1440")!;
  await page.waitForTimeout(600);
  await capture(page, `${name}--dark-390`, OUT);
  await light.apply?.(page);
  await capture(page, `${name}--light-390`, OUT);
  await light.undo?.(page);
}

test.describe("the question cards", () => {
  test.setTimeout(240_000);

  test("the chat", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await install(page, { steps: OWNER_STEPS });
    await startTurn(page);
    await half(page);
    await captureContexts(page, "chat-three-questions", { out: OUT, only: DESKTOP });
    await finish(page);
    await captureContexts(page, "chat-order", { out: OUT, only: DESKTOP });
  });

  test.describe("a phone", () => {
    test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

    test("the chat", async ({ page }) => {
      await install(page, { steps: OWNER_STEPS });
      await startTurn(page);
      await half(page);
      await phone(page, "chat-three-questions");
      await finish(page);
      await phone(page, "chat-order");
    });
  });

  test("the Studio dock", async ({ page }) => {
    test.skip(!DOCK, "set the flags of the Studio IDE");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.route("**/api/**", (r) => r.fulfill({ json: { rows: [], items: [], total: 0 } }));
    await page.route(`**/api/studio/packages/${PKG}`, (r) => r.fulfill({ json: {
      package: { name: "Quote Tracker", access: "owner", live_version: null, manifest_hash: "m1", manifest: {
        studio: 1, id: "quote-tracker", name: "Quote Tracker", purpose: "Track each quote", objects: [], actions: [], views: [], workflows: [],
      } }, objects: [],
    } }));
    await page.route(`**/api/studio/packages/${PKG}/connections*`, (r) => r.fulfill({ json: { connections: [] } }));
    await page.route(`**/api/studio/packages/${PKG}/revisions*`, (r) => r.fulfill({ json: { revisions: [] } }));
    await page.route(`**/api/studio/packages/${PKG}/files*`, (r) =>
      r.fulfill({ json: { files: {}, draft_files_sha256: null, writable: true, refusal: null } }));
    await install(page, { steps: OWNER_STEPS }, { build: "dock" });
    // The one-time hint of a folded sidebar would cover the bar.
    await page.addInitScript(() => localStorage.setItem("cc-sidebar-fold-hints", "99"));
    await page.goto(`/studio/build?pkg=${PKG}`);
    await page.locator("[data-one-ide]").waitFor({ timeout: 120_000 });
    await page.waitForTimeout(3_000);
    const composer = page.locator("textarea").last();
    await composer.fill("Build a quote tracker");
    await composer.press("Enter");
    await half(page);
    await captureContexts(page, "dock-three-questions", { out: OUT, only: DESKTOP });
    await finish(page);
    await captureContexts(page, "dock-order", { out: OUT, only: DESKTOP });
  });
});
