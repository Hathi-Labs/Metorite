import { expect, test, type Page } from "@playwright/test";

import { ASK, OWNER_STEPS, THREE, install, responds, startTurn, type Step } from "./chat-card-order-fixture";

/**
 * ASK-2 (task 5888), owner, 2026-12-10, with a picture of a Studio build chat:
 * "when you're asking me questions about the application that is being built,
 * also allow free text entry, not just multiple choice."
 *
 * Each question of a card has "Something else…" as its last option, also on a
 * card of several questions. It opens one text line in place. What the member
 * types there is the answer of THAT question. A CRM question keeps its picks
 * only, because its pick saves a rule.
 */

const card = (page: Page) => page.locator('[data-elicitation-card="open"]');
const question = (page: Page, i: number) => card(page).getByRole("group").nth(i);
const other = (page: Page, i: number) => question(page, i).getByRole("button", { name: "Something else…" });
const line = (page: Page, i: number) => question(page, i).getByRole("textbox", { name: "Your own answer" });
const submit = (page: Page) => card(page).getByRole("button", { name: "Submit", exact: true });

async function open(page: Page, steps: Step[] = OWNER_STEPS) {
  await install(page, { steps });
  await startTurn(page);
  await expect(card(page)).toContainText("Who approves a quote?", { timeout: 20_000 });
}

/** The one answer that the card sent. */
async function sent(page: Page): Promise<string> {
  await expect.poll(async () => (await responds(page)).length).toBe(1);
  const [body] = await responds(page);
  expect(body.request_id).toBe(ASK);
  return String(body.answer);
}

test.describe("every question takes a typed answer", () => {
  test.describe.configure({ timeout: 120_000 });

  test("three questions in a Studio build chat: one typed answer among the picks", async ({ page }) => {
    await open(page);
    await expect(page.locator("[data-trail-coding]")).toBeVisible();
    await expect(card(page).getByRole("button", { name: "Something else…" })).toHaveCount(3);
    await expect(card(page).getByRole("textbox")).toHaveCount(0);

    await question(page, 0).getByRole("button", { name: "The sales team" }).click();
    await question(page, 1).getByRole("button", { name: "Email" }).click();
    // The typed answer takes the place of the pick of the same question.
    await other(page, 1).click();
    await expect(line(page, 1)).toBeFocused();
    await expect(question(page, 1).locator('[data-elicitation-option][aria-pressed="true"]')).toHaveCount(0);
    await line(page, 1).fill("Our old quote book, scanned");
    await question(page, 2).getByRole("button", { name: "Nobody" }).click();
    await submit(page).click();

    expect(await sent(page)).toBe(
      "[Audience]\nSelected: The sales team\n\n[Source]\nAnswer: Our old quote book, scanned\n\n[Approval]\nSelected: Nobody");
    await expect(page.locator('[data-elicitation-card="answered"]')).toContainText("Our old quote book, scanned");
  });

  test("all three answers typed, with no pick at all", async ({ page }) => {
    await open(page);
    for (const [i, words] of ["The office", "A phone call", "Asha"].entries()) {
      await other(page, i).click();
      await line(page, i).fill(words);
    }
    await submit(page).click();
    expect(await sent(page)).toBe("[Audience]\nAnswer: The office\n\n[Source]\nAnswer: A phone call\n\n[Approval]\nAnswer: Asha");
  });

  test("with the keyboard alone: Enter goes to the question that is still open, and the last Enter sends", async ({ page }) => {
    await open(page);
    await other(page, 2).focus();
    await page.keyboard.press("Enter");
    await expect(line(page, 2)).toBeFocused();
    await page.keyboard.type("Asha, after Rahul");
    // Two questions are open, so Enter sends nothing and goes to the first one.
    await page.keyboard.press("Enter");
    const first = question(page, 0).getByRole("button", { name: "The sales team" });
    await expect(first).toBeFocused();
    expect(await responds(page)).toEqual([]);
    await page.keyboard.press("Space");
    await expect(first).toHaveAttribute("aria-pressed", "true");
    // Down to "Something else…" of the second question, its line, then Enter.
    await other(page, 1).focus();
    await page.keyboard.press("Enter");
    await page.keyboard.type("By phone");
    await page.keyboard.press("Enter");
    expect(await sent(page)).toContain("[Source]\nAnswer: By phone");
    expect((await responds(page))[0].answer).toContain("[Approval]\nAnswer: Asha, after Rahul");
  });

  test("a closed line answers nothing, so words that the member cannot see never go", async ({ page }) => {
    await open(page);
    await question(page, 0).getByRole("button", { name: "Customers" }).click();
    await question(page, 2).getByRole("button", { name: "Nobody" }).click();
    await other(page, 1).click();
    await line(page, 1).fill("half a thought");
    await expect(submit(page)).toBeEnabled();
    await other(page, 1).click();
    await expect(line(page, 1)).toHaveCount(0);
    await expect(submit(page)).toBeDisabled();
    await question(page, 1).getByRole("button", { name: "Email" }).click();
    await submit(page).click();
    expect(await sent(page)).not.toContain("half a thought");
  });

  // Review of PR 4282, P1-3: the ticks were lost as soon as the member typed.
  for (const where of ["the card", "the message box"] as const) {
    test(`one question with several choices: the ticks and the words of ${where} both go`, async ({ page }) => {
      const topics = { header: "Topics", question: "Which topics? Who approves a quote?", multiSelect: true, allowFreeformInput: true,
        options: [{ label: "Prices" }, { label: "Dates" }, { label: "Staff" }] };
      await open(page, OWNER_STEPS.map((s) => ("ev" in s && s.ev.name === "elicitation_requested"
        ? { ev: { ...s.ev, value: { request_id: ASK, questions: [topics] } } } : s)));
      await question(page, 0).getByRole("button", { name: "Prices" }).click();
      await question(page, 0).getByRole("button", { name: "Staff" }).click();
      if (where === "the card") {
        await other(page, 0).click();
        await line(page, 0).fill("the new office hours");
        await submit(page).click();
      } else {
        await page.getByRole("textbox", { name: /^Message / }).fill("the new office hours");
        await page.getByRole("button", { name: "Answer", exact: true }).click();
      }
      expect(await sent(page)).toBe("[Topics]\nSelected: Prices, Staff\nAnswer: the new office hours");
      await expect(page.locator('[data-elicitation-card="answered"]')).toContainText("Prices, Staff, the new office hours");
    });
  }

  test("a CRM question keeps its picks only, beside a question that takes words", async ({ page }) => {
    const crm = { ...THREE[0], crm_question: "lead_source", allowFreeformInput: false };
    const steps = OWNER_STEPS.map((s) => ("ev" in s && s.ev.name === "elicitation_requested"
      ? { ev: { ...s.ev, value: { request_id: ASK, questions: [crm, THREE[1], THREE[2]] } } } : s));
    await open(page, steps);
    await expect(other(page, 0)).toHaveCount(0);
    await expect(other(page, 1)).toHaveCount(1);
    await expect(other(page, 2)).toHaveCount(1);
  });

  test.describe("on a phone", () => {
    test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

    test("a tap opens the line, the line fits, and the answer goes", async ({ page }) => {
      await open(page);
      await question(page, 0).getByRole("button", { name: "Customers" }).tap();
      await other(page, 1).tap();
      await expect(line(page, 1)).toBeFocused();
      const box = (await line(page, 1).boundingBox())!;
      // A finger can hit it, it stays on the screen, and iOS does not zoom (16 px).
      expect(box.height).toBeGreaterThanOrEqual(40);
      expect(box.x + box.width).toBeLessThanOrEqual(390);
      expect(await line(page, 1).evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(16);
      expect((await other(page, 1).boundingBox())!.height).toBeGreaterThanOrEqual(40);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
      await line(page, 1).fill("A paper form");
      await question(page, 2).getByRole("button", { name: "The sales manager" }).tap();
      await submit(page).tap();
      expect(await sent(page)).toContain("[Source]\nAnswer: A paper form");
    });
  });
});
