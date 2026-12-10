import { expect, test, type Page } from "@playwright/test";

import {
  ASK, NEXT_STEPS, OLD, OLD_STEPS, OWNER_STEPS, PARK_ASK_STEPS, PARK_STEPS, PLAN, THREE, WORK_STEPS,
  askRow, install, responds, setSrv, srv, startTurn,
} from "./chat-card-order-fixture";

/**
 * ASK-1b (task 5887), owner report of 2026-12-10: "also the approval screens
 * keep appearing like this", with a picture of a Studio build chat. The card
 * "Build <app>?" stood above the green "Answered" row of the questions that
 * the member had answered before it.
 *
 * 1. The order. A card that came first stands above a card that came later,
 *    and an answered row stays where it happened: in the live run, after a
 *    reload, and in a second tab.
 * 2. An approval card that was answered never comes back as waiting. The
 *    server's pending list is the truth, and a failed read settles nothing.
 */

const answeredRow = (page: Page) => page.locator('[data-elicitation-card="answered"]');
const openCard = (page: Page) => page.locator('[data-elicitation-card="open"]');
const approvals = (page: Page) => page.locator("[data-confirmation-card]");
const top = async (l: ReturnType<Page["locator"]>) => (await l.boundingBox())!.y;

/** The answered questions stand above the approval card. */
async function inOrder(page: Page) {
  await expect(answeredRow(page)).toHaveCount(1, { timeout: 20_000 });
  await expect(approvals(page)).toHaveCount(1, { timeout: 20_000 });
  await expect(openCard(page)).toHaveCount(0);
  await expect.poll(async () => (await top(answeredRow(page))) < (await top(approvals(page))), {
    message: "the answered questions stand above the approval card",
  }).toBe(true);
  await afterItsStep(page);
}

/** In the coding trail, the answered row stands after the step that asked, and before the next step. */
async function afterItsStep(page: Page) {
  const trail = page.locator("[data-trail-coding]");
  if ((await trail.count()) === 0) return;
  const at = await top(answeredRow(page));
  expect(at).toBeGreaterThan(await top(trail.locator("[data-trail-body]").getByText("Asked you a question").first()));
  expect(at).toBeLessThan(await top(trail.locator("[data-trail-body]").getByText(/the plan/).first()));
}

async function answerThree(page: Page) {
  const card = openCard(page);
  await expect(card).toContainText("Who approves a quote?", { timeout: 20_000 });
  await card.getByRole("button", { name: "The sales team" }).click();
  await card.getByRole("button", { name: "Email" }).click();
  await card.getByRole("button", { name: "Nobody" }).click();
  await card.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(openCard(page)).toHaveCount(0);
}

test.describe("a Studio build chat keeps its cards in the order of time", () => {
  test.describe.configure({ timeout: 180_000 });

  test("the live run: the answered questions stand above the approval card", async ({ page }) => {
    await install(page, { steps: OWNER_STEPS });
    await startTurn(page);
    await expect(page.locator("[data-trail-coding]")).toBeVisible({ timeout: 20_000 });
    await answerThree(page);
    await inOrder(page);

    // The member approves, and the run goes on. The answered row stays above
    // the line of the approval, and it never moves to the foot.
    await approvals(page).getByRole("button", { name: "Approve", exact: true }).click();
    const line = page.locator("[data-confirmation-receipt]").first();
    await expect(line).toBeVisible({ timeout: 15_000 });
    await expect(approvals(page)).toHaveCount(0);
    expect(await top(answeredRow(page))).toBeLessThan(await top(line));
    await afterItsStep(page);
    expect((await responds(page)).map((r) => r.request_id)).toEqual([ASK, PLAN]);
  });

  for (const saved of [false, true]) {
    test(`after a reload${saved ? ", with the reply already saved" : ""}: the same order`, async ({ page }) => {
      await install(page, { steps: OWNER_STEPS });
      await startTurn(page);
      await answerThree(page);
      await expect(approvals(page)).toHaveCount(1, { timeout: 20_000 });
      await setSrv(page, {
        state: "needs_input", asks: [askRow(PLAN, "run")],
        ...(saved ? { saved: {
          content: "I have a few questions first.",
          toolEvents: [
            { id: "t-ask", name: "ask_questions", args: {}, status: "done", segmentCutoff: 1 },
            { id: "t-plan", name: "studio_plan", args: {}, status: "running", segmentCutoff: 1 },
          ],
          agentState: { segments: [{ id: "m-1", text: "I have a few questions first." }] },
        } } : {}),
      });
      await page.reload();
      await inOrder(page);
      expect(await responds(page)).toEqual([]);
    });
  }

  test("a second tab: the same order", async ({ page, context }) => {
    await install(page, { steps: OWNER_STEPS });
    await startTurn(page);
    await answerThree(page);
    await expect(approvals(page)).toHaveCount(1, { timeout: 20_000 });
    await setSrv(page, { state: "needs_input", asks: [askRow(PLAN, "run")] });
    const second = await context.newPage();
    await install(second, { steps: OWNER_STEPS });
    await second.goto("/chat");
    await inOrder(second);
  });

  test("a chat that is no build thread keeps the order too", async ({ page }) => {
    await install(page, { steps: OWNER_STEPS }, { build: false });
    await startTurn(page);
    await answerThree(page);
    await inOrder(page);
    await approvals(page).getByRole("button", { name: "Approve", exact: true }).click();
    const line = page.locator("[data-confirmation-receipt]").first();
    await expect(line).toBeVisible({ timeout: 15_000 });
    expect(await top(answeredRow(page))).toBeLessThan(await top(line));
  });
});

test.describe("an approval card that was answered never comes back as waiting", () => {
  test.describe.configure({ timeout: 180_000 });

  const oldCard = (page: Page) => approvals(page).filter({ hasText: "Old plan" });

  test("answered on another device: it leaves while the next run still works", async ({ page }) => {
    await install(page, { steps: PARK_STEPS, state: "needs_input", live: true, asks: [askRow(OLD, "new_run", "Old plan")] });
    await startTurn(page);
    await expect(oldCard(page)).toHaveCount(1, { timeout: 20_000 });
    await setSrv(page, { live: false });
    // The app polls the run list. The card stays while the server lists it.
    await page.waitForTimeout(7_000);
    await expect(oldCard(page)).toHaveCount(1);

    // The phone answers. The next run asks for a new plan.
    await setSrv(page, {
      steps: NEXT_STEPS, state: "needs_input", live: true, runId: "run-2",
      replyId: "reply-2", asks: [askRow(PLAN, "run", "New plan")],
    });
    // Two cards in the queue draw one at a time, with a pager.
    await expect(approvals(page)).toContainText("New plan", { timeout: 30_000 });
    await expect(oldCard(page)).toHaveCount(0);
    await expect(page.locator("[data-confirmation-pager]")).toHaveCount(0);
    // It left with no answer sent.
    expect(await responds(page)).toEqual([]);
  });

  test("questions that another device answered leave too, while the next run still works", async ({ page }) => {
    const row = { requestId: ASK, kind: "questions", event: "elicitation_requested",
      payload: { request_id: ASK, questions: THREE }, askedAt: null, answerBy: "new_run" };
    await install(page, { steps: PARK_ASK_STEPS, state: "needs_input", live: true, asks: [row] });
    await startTurn(page);
    await expect(openCard(page)).toHaveCount(1, { timeout: 20_000 });
    await setSrv(page, { live: false });
    await page.waitForTimeout(7_000);
    // The list holds the card, so it stays, and nothing that the member picks is lost.
    await expect(openCard(page)).toHaveCount(1);
    await setSrv(page, { steps: WORK_STEPS, state: "running", live: true, runId: "run-2", replyId: "reply-2", asks: [] });
    await expect(page.getByText("Thanks. I build the app now.").first()).toBeVisible({ timeout: 30_000 });
    await expect(openCard(page)).toHaveCount(0, { timeout: 15_000 });
    expect(await responds(page)).toEqual([]);
  });

  for (const [name, asks, stays] of [
    ["the server does not list it: it leaves", [], false],
    ["the server lists it: it stays", [askRow(OLD, "run", "Old plan")], true],
    ["the read fails: it stays", "fail", true],
  ] as const) {
    test(`a replay after a reload draws it again. ${name}`, async ({ page }) => {
      await install(page, { steps: OLD_STEPS });
      await startTurn(page);
      await expect(oldCard(page)).toHaveCount(1, { timeout: 20_000 });
      await setSrv(page, { answers: ["go"], asks: asks as never });
      await page.reload();
      await expect(page.getByText("I build the app now.").first()).toBeVisible({ timeout: 30_000 });
      // The run list names the run, and the chat attaches and replays it.
      await page.waitForTimeout(9_000);
      await expect(oldCard(page)).toHaveCount(stays ? 1 : 0);
      expect(await responds(page)).toEqual([]);
      expect((await srv(page)).answers).toEqual(["go"]);
    });
  }
});
