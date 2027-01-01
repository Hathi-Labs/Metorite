import { expect, test, type Browser, type Page } from "@playwright/test";

import {
  ASK, FIRST_PLAN, LONG_PIECES, LONG_STEPS, NEXT_STEPS, OLD, OLD_STEPS, OWNER_STEPS, PARK_ASK_STEPS, PARK_STEPS, PLAN, PUBLISH, THREE, WORK_STEPS,
  askRow, bothWait, install, responds, sends, setSrv, srv, startTurn, withPlan,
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
 * 2. An approval card that was answered never comes back as waiting. It goes
 *    only when the server PROVES that its row is answered or closed. A card
 *    that no list names, and a failed read, prove nothing.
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

/** Count the matches of one selector from now on: the fewest and the most at one time. */
async function watchCount(page: Page, selector: string) {
  await page.evaluate((sel) => {
    const w = window as unknown as { __counts: number[] };
    w.__counts = [document.querySelectorAll(sel).length];
    new MutationObserver(() => w.__counts.push(document.querySelectorAll(sel).length))
      .observe(document.body, { childList: true, subtree: true, attributes: true });
  }, selector);
}
const counts = (page: Page) => page.evaluate(() => (window as unknown as { __counts: number[] }).__counts);
const fewest = async (page: Page) => Math.min(...(await counts(page)));
const most = async (page: Page) => Math.max(...(await counts(page)));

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
      replyId: "reply-2", asks: [askRow(PLAN, "run", "New plan")], settled: [OLD],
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
    await setSrv(page, { steps: WORK_STEPS, state: "running", live: true, runId: "run-2", replyId: "reply-2", asks: [], settled: [ASK] });
    await expect(page.getByText("Thanks. I build the app now.").first()).toBeVisible({ timeout: 30_000 });
    await expect(openCard(page)).toHaveCount(0, { timeout: 15_000 });
    expect(await responds(page)).toEqual([]);
  });

  for (const [name, asks, settled, stays] of [
    ["the server proves that it is answered: it leaves", [], [OLD], false],
    // Review of PR 4282, P1-2: the insert of its row failed, or is slow.
    ["no list names it, and nothing proves it: it stays", [], [], true],
    ["the server lists it: it stays", [askRow(OLD, "run", "Old plan")], [], true],
    ["the read fails: it stays", "fail", [OLD], true],
  ] as const) {
    test(`a replay after a reload draws it again. ${name}`, async ({ page }) => {
      await install(page, { steps: OLD_STEPS });
      await startTurn(page);
      await expect(oldCard(page)).toHaveCount(1, { timeout: 20_000 });
      await setSrv(page, { answers: ["go"], asks: asks as never, settled: [...settled] });
      await page.reload();
      await expect(page.getByText("I build the app now.").first()).toBeVisible({ timeout: 30_000 });
      // The run list names the run, and the chat attaches and replays it.
      await page.waitForTimeout(9_000);
      await expect(oldCard(page)).toHaveCount(stays ? 1 : 0);
      expect(await responds(page)).toEqual([]);
      expect((await srv(page)).answers).toEqual(["go"]);
    });
  }

  // Review of PR 4282, P1-2. The thread waits (another row of it is listed),
  // and the row of THIS card never reached the database. The card waits live.
  test("a live approval card whose row was never written stays, however long the run waits", async ({ page }) => {
    await install(page, { steps: OWNER_STEPS, state: "needs_input", asks: [askRow(OLD, "run", "Another card")] });
    await startTurn(page);
    await answerThree(page);
    await expect(approvals(page)).toHaveCount(1, { timeout: 20_000 });
    await watchCount(page, "[data-confirmation-card]");
    await expect.poll(async () => (await srv(page)).proofs, { timeout: 30_000 }).toBeGreaterThan(0);
    await page.waitForTimeout(6_000);
    expect(await fewest(page)).toBe(1);
    await expect(approvals(page)).toContainText("Quote Tracker");
  });

  // Review of PR 4282, P2: the run list said "waits", and the pending list did
  // not. The check took the card away, and the chat drew it again, every 4 s.
  for (const proven of [false, true]) {
    test(`a run list that disagrees with the pending list never makes a question flicker${proven ? ", not even one that is proven answered" : ""}`, async ({ page }) => {
      await install(page, { steps: PARK_ASK_STEPS.slice(0, -1).concat({ wait: "never" }), state: "needs_input", live: true, asks: [] });
      await startTurn(page);
      await expect(openCard(page)).toHaveCount(1, { timeout: 20_000 });
      if (!proven) {
        await watchCount(page, '[data-elicitation-card="open"]');
        await page.waitForTimeout(16_000);
        expect(await fewest(page)).toBe(1);
        return;
      }
      // The proof comes with the next run, and the run list still says "waits".
      await setSrv(page, { settled: [ASK], runId: "run-2" });
      await expect(openCard(page)).toHaveCount(0, { timeout: 25_000 });
      await watchCount(page, '[data-elicitation-card="open"]');
      await page.waitForTimeout(12_000);
      expect(await most(page)).toBe(0);
    });
  }
});

// Review of PR 4282: the cards of PR 4257, and two cards that wait at once.
test.describe("the order holds for every card of a Studio build", () => {
  test.describe.configure({ timeout: 180_000 });

  for (const [name, plan, button] of [
    ["the short plan card", FIRST_PLAN, "Build it"],
    ["the publish card", PUBLISH, "Publish"],
  ] as const) {
    test(`${name} stands below the answered questions, and typed words never approve it`, async ({ page, context }) => {
      await install(page, { steps: withPlan(plan) });
      await startTurn(page);
      await answerThree(page);
      await inOrder(page);
      const press = approvals(page).getByRole("button", { name: button, exact: true });
      await expect(press).toBeVisible();

      await page.getByRole("textbox", { name: /^Message / }).fill("yes, go on");
      await page.locator('[data-chat-primary="send"]').click();
      await expect.poll(async () => (await sends(page)).length).toBe(2);
      // The words went as a message. Nothing approved the card.
      expect((await responds(page)).map((r) => r.request_id)).toEqual([ASK]);
      await expect(press).toBeVisible();

      const second = await context.newPage();
      await install(second, { steps: withPlan(plan) });
      await second.goto("/chat");
      await setSrv(second, { state: "needs_input", asks: [askRow(PLAN, "run")] });
      await inOrder(second);

      await press.click();
      await expect.poll(async () => (await responds(page)).at(-1)).toMatchObject({ request_id: PLAN, answer: "APPROVE" });
    });
  }

  for (const first of ["approval", "question"] as const) {
    test(`an approval and a question wait at once, the ${first} came first: it stands above, in a second tab too`, async ({ page, context }) => {
      const rightOrder = async (p: Page) => {
        await expect(openCard(p)).toHaveCount(1, { timeout: 25_000 });
        await expect(approvals(p)).toHaveCount(1, { timeout: 25_000 });
        await expect.poll(async () => {
          const [a, q] = [await top(approvals(p)), await top(openCard(p))];
          return first === "approval" ? a < q : q < a;
        }).toBe(true);
        // The approval that came first is inside the step trail. The question stands outside it.
        expect(await p.locator("[data-trail-waiting] [data-confirmation-card]").count()).toBe(first === "approval" ? 1 : 0);
        expect(await p.locator('[data-trail-coding] [data-elicitation-card="open"]').count()).toBe(0);
      };
      await install(page, { steps: bothWait(first) });
      await startTurn(page);
      await rightOrder(page);
      await setSrv(page, { state: "needs_input", asks: [askRow(PLAN, "run")] });
      const second = await context.newPage();
      await install(second, { steps: bothWait(first) });
      await second.goto("/chat");
      await rightOrder(second);
      await page.reload();
      await rightOrder(page);
    });
  }
});

/**
 * Task 6032: a member closed the browser while an approval card waited on a
 * long run. The page that opened the chat again replayed each event of the run
 * and drew the whole reply again for each one. It froze, it said "running",
 * and it showed no card. The test counts the redraws and never the seconds, so
 * a slow machine does not change the result.
 */
test.describe("a long run that waits on an approval card (task 6032)", () => {
  test.describe.configure({ timeout: 180_000 });

  /** Count, from the load of the page on, each length that the reply text had on the screen. */
  async function countRedraws(page: Page) {
    await page.addInitScript(() => {
      const seen = new Set<number>();
      (window as unknown as { __lengths: Set<number> }).__lengths = seen;
      new MutationObserver(() => {
        const text = document.querySelector("main")?.textContent ?? "";
        if (text.includes("piece0")) seen.add(text.lastIndexOf("piece"));
      }).observe(document, { subtree: true, childList: true, characterData: true });
    });
  }
  const redraws = (page: Page) => page.evaluate(() => (window as unknown as { __lengths: Set<number> }).__lengths.size);

  /** The first browser starts the run, and it closes while the card waits. */
  async function closeWhileItWaits(page: Page) {
    await install(page, { steps: LONG_STEPS }, { build: false });
    await startTurn(page);
    await expect.poll(async () => (await srv(page)).threadId, { timeout: 30_000 }).toBeTruthy();
    await setSrv(page, { state: "needs_input", listed: true });
    const now = await srv(page);
    await page.context().close();
    return now;
  }

  async function openInNewBrowser(browser: Browser, now: Awaited<ReturnType<typeof srv>>) {
    const page = await (await browser.newContext()).newPage();
    await install(page, now, { build: false });
    await countRedraws(page);
    await page.goto("/chat");
    // A new browser holds no chat, so the member picks it from the list.
    const row = page.getByText("Quote Tracker", { exact: true }).first();
    const group = page.getByRole("button", { name: /orchestrator/ }).first();
    await expect(group).toBeVisible({ timeout: 60_000 });
    await page.getByRole("button", { name: "✕" }).click();
    if (!(await row.isVisible())) await group.click();
    await row.click();
    await expect(approvals(page)).toHaveCount(1, { timeout: 90_000 });
    return page;
  }

  test("a new browser shows the card, and it does not draw the reply for each event", async ({ page, browser }) => {
    const second = await openInNewBrowser(browser, await closeWhileItWaits(page));
    await expect(second.getByText(`piece${LONG_PIECES - 1}`)).toBeVisible();
    expect(await redraws(second)).toBeLessThan(LONG_PIECES / 5);

    // A reload shows it again.
    await second.reload();
    await expect(approvals(second)).toHaveCount(1, { timeout: 90_000 });
    expect(await redraws(second)).toBeLessThan(LONG_PIECES / 5);

    // A message that the member sends now waits beside a card that they see.
    const box = second.getByRole("textbox", { name: /^(Message|Add to) / });
    await box.fill("Make it blue");
    await box.press("Enter");
    await expect(second.getByText("Make it blue").first()).toBeVisible();
    await expect(approvals(second)).toHaveCount(1);

    await approvals(second).getByRole("button", { name: "Approve", exact: true }).click();
    await expect(approvals(second)).toHaveCount(0);
    await expect(second.getByRole("paragraph").filter({ hasText: "The run went on." })).toBeVisible({ timeout: 20_000 });
    await expect.poll(async () => (await responds(second)).map((r) => r.request_id)).toEqual([PLAN]);
    await second.context().close();
  });

  // Task 7386: the page that sent the message reads the live stream of the same run.
  test("the open page does not draw a long live reply for each event", async ({ page }) => {
    await install(page, { steps: LONG_STEPS }, { build: false });
    await countRedraws(page);
    await startTurn(page);
    await expect(approvals(page)).toHaveCount(1, { timeout: 90_000 });
    await expect(page.getByText(`piece${LONG_PIECES - 1}`)).toBeVisible();
    expect(await redraws(page)).toBeLessThan(LONG_PIECES / 5);
    await approvals(page).getByRole("button", { name: "Approve", exact: true }).click();
    await expect(page.getByRole("paragraph").filter({ hasText: "The run went on." })).toBeVisible({ timeout: 20_000 });
  });

  test("Reject works on the card in a new browser", async ({ page, browser }) => {
    const second = await openInNewBrowser(browser, await closeWhileItWaits(page));
    await approvals(second).getByRole("button", { name: "Reject", exact: true }).click();
    await expect(approvals(second)).toHaveCount(0);
    // The chat holds a Reject for 5 s, so that Undo works (`REJECT_HOLD_MS`).
    // The default wait of a poll is also 5 s, so this one waits longer.
    await expect
      .poll(async () => (await responds(second)).map((r) => r.request_id), { timeout: 20_000 })
      .toEqual([PLAN]);
    expect(JSON.stringify((await responds(second))[0])).toContain("REJECT");
    await second.context().close();
  });
});
