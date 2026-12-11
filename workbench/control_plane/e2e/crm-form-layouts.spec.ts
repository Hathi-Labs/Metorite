import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Frame, type Page } from "@playwright/test";

/**
 * The picture look, one line and one question at a time on the public page (CRM-M10 WF-3e, task 6094).
 *
 * The pages are the ones that the server draws: `tests/fixtures/crm_form_layout_*.html`, and
 * `test_crm_form_layout.py` fails when the two differ. `test_crm_form_kit_r8.py` proves what the server keeps.
 */

const html = (name: string) => readFileSync(path.resolve(__dirname, `../../../tests/fixtures/crm_form_layout_${name}.html`), "utf-8");
const EMBED = readFileSync(path.resolve(__dirname, "../public/embed/form.js"), "utf-8");
const CSP = "default-src 'none'; style-src 'nonce-n0nce'; base-uri 'none'; form-action 'none'; img-src data:; script-src 'nonce-n0nce'; connect-src 'self'; frame-ancestors *";

type Answer = { status: number; body: unknown };
type Sent = { fields: Record<string, unknown>; consent: { marketing: boolean }; hp: string };
const OK: Answer = { status: 200, body: { ok: true, message: "Thanks" } };

async function visit(page: Page, name: string, answers: Answer[] = [OK], at = "/f/TOKEN_AAAA") {
  const sent: Sent[] = [];
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (/Content Security Policy/i.test(m.text())) errors.push(m.text()); });
  await page.route("**/f/TOKEN_AAAA**", async (route) => {
    const req = route.request();
    if (req.method() === "GET") return route.fulfill({ contentType: "text/html; charset=utf-8", headers: { "Content-Security-Policy": CSP }, body: html(name) });
    sent.push(req.postDataJSON() as Sent);
    const out = answers[Math.min(sent.length, answers.length) - 1];
    return route.fulfill({ status: out.status, json: out.body as object });
  });
  if (at) await page.goto(at);
  return { sent, errors };
}

type Place = Page | Frame;
const next = (p: Place) => p.getByRole("button", { name: "Next" });
const back = (p: Place) => p.getByRole("button", { name: "Back" });
const send = (p: Place) => p.getByRole("button", { name: "Send" });
const email = (p: Place) => p.getByLabel(/^Email/);
const need = (p: Place) => p.getByLabel(/What do you need/);
const size = (p: Place) => p.getByLabel(/How many people/);
/** The bar over the question: the part of the form that is behind the visitor. */
const place = (p: Place) => p.locator("#step i");
const part = (n: number, of: number) => new RegExp(`width: ${Math.floor((n / of) * 100)}(\\.|%)`);

// ── One question at a time ─────────────────────────────────────────────────

test("a visitor answers one question at a time, and the form sends them all", async ({ page }) => {
  const { sent, errors } = await visit(page, "steps");
  await expect(email(page)).toBeVisible();
  await expect(email(page)).not.toBeFocused(); // A page that loads takes no focus, so a website with a form does not jump.
  for (const part of [need(page), send(page), back(page), page.locator("#notice"), page.locator("#mk")]) await expect(part).toBeHidden();
  // A rule hides two of the five, so they are no step.
  await expect(place(page)).toHaveAttribute("style", part(1, 3));
  await email(page).fill("ana@shop.test");
  await next(page).click();
  await expect(need(page)).toBeFocused();
  await expect(email(page)).toBeHidden();
  await need(page).selectOption("A demo");
  await expect(place(page)).toHaveAttribute("style", part(2, 4));
  await next(page).click();
  await page.getByLabel("Sales, CRM").check();
  await page.getByLabel("Tasks").check();
  await expect(place(page)).toHaveAttribute("style", part(3, 5));
  await next(page).click();
  await size(page).fill("12");
  await next(page).click();
  // The last one has the consent texts, as the whole form has.
  for (const part of [send(page), page.locator("#notice"), page.locator("#mk")]) await expect(part).toBeVisible();
  await expect(next(page)).toBeHidden();
  await page.locator("#mk").check();
  await page.getByLabel("4", { exact: true }).check();
  await send(page).click();
  await expect(page.getByText("Thanks")).toBeVisible();
  for (const it of [send(page), back(page), place(page)]) await expect(it).toBeHidden();
  expect(sent).toHaveLength(1);
  expect(sent[0].fields).toEqual({ email: "ana@shop.test", need: "A demo", which: ["Sales, CRM", "Tasks"], size: "12", stars: "4" });
  expect(sent[0].consent.marketing).toBe(true);
  expect(sent[0].hp).toBe("");
  expect(errors).toEqual([]);
});

test("Next asks for a required answer, and says so to a screen reader", async ({ page }) => {
  const { sent } = await visit(page, "steps");
  await next(page).click();
  await expect(page.locator("#e_email")).toHaveText("Fill in this field.");
  await expect(page.locator("#e_email")).toHaveAttribute("role", "alert");
  await expect(email(page)).toBeFocused();
  await expect(email(page)).toHaveAttribute("aria-invalid", "true");
  await email(page).fill("   ");
  await next(page).click();
  await expect(place(page)).toHaveAttribute("style", part(1, 3));
  await email(page).fill("ana@shop.test");
  await next(page).click();
  await expect(email(page)).not.toHaveAttribute("aria-invalid", "true");
  await next(page).click();
  await expect(page.locator("#e_need")).toHaveText("Fill in this field.");
  await need(page).selectOption("A demo");
  await next(page).click();
  await next(page).click(); // A choose-many question with no choice.
  await expect(page.locator("#e_which")).toHaveText("Fill in this field.");
  await expect(page.getByLabel("Sales, CRM")).toBeFocused();
  expect(sent).toEqual([]);
});

test("Back keeps the answers, and another answer takes a question away", async ({ page }) => {
  const { sent } = await visit(page, "steps");
  await email(page).fill("ana@shop.test");
  await next(page).click();
  await need(page).selectOption("A demo");
  await next(page).click();
  await page.getByRole("checkbox", { name: "Mail" }).check();
  await back(page).click();
  await expect(need(page)).toBeFocused();
  await expect(need(page)).toHaveValue("A demo");
  await need(page).selectOption("Help");
  await expect(place(page)).toHaveAttribute("style", part(2, 3));
  await back(page).click();
  await expect(email(page)).toHaveValue("ana@shop.test");
  await expect(back(page)).toBeHidden();
  await next(page).click();
  await next(page).click();
  await send(page).click();
  await expect(page.getByText("Thanks")).toBeVisible();
  expect(sent[0].fields).toEqual({ email: "ana@shop.test", need: "Help", stars: "" });
});

test("a form with no rule says its number, and a form with one shows the bar alone", async ({ page }) => {
  await visit(page, "steps_plain");
  await expect(page.locator("#step p")).toHaveText("Question 1 of 2");
  await page.getByLabel(/^Name/).fill("Ana");
  await next(page).click();
  await expect(page.locator("#step p")).toHaveText("Question 2 of 2");
  await page.unrouteAll();
  await visit(page, "steps");
  await expect(page.locator("#step p")).toBeHidden();
  await expect(place(page)).toBeVisible();
});

test("the keyboard alone goes through, and Enter is Next until the last question", async ({ page }) => {
  const { sent } = await visit(page, "steps");
  await email(page).focus();
  await page.keyboard.type("ana@shop.test");
  await page.keyboard.press("Enter");
  await expect(need(page)).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown"); // Help
  await page.keyboard.press("Tab");
  await expect(back(page)).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(next(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("1", { exact: true })).toBeFocused();
  expect(sent).toEqual([]);
  await page.keyboard.press("Space");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Thanks")).toBeVisible();
  expect(sent[0].fields).toEqual({ email: "ana@shop.test", need: "Help", stars: "2" });
});

test("a refused post goes to the question that the server marks", async ({ page }) => {
  const { sent } = await visit(page, "steps", [
    { status: 400, body: { error: "invalid", fields: { email: "Enter an email address." } } },
    // The form is newer than the page: the server asks for a question that the page hides.
    { status: 400, body: { error: "invalid", fields: { which: "Fill in this field." } } },
    OK,
  ]);
  await email(page).fill("ana@shop");
  await next(page).click();
  await need(page).selectOption("Help");
  await next(page).click();
  await send(page).click();
  await expect(email(page)).toBeFocused();
  await expect(page.locator("#e_email")).toHaveText("Enter an email address.");
  await expect(page.getByText("Check the marked fields.")).toBeVisible();
  await email(page).fill("ana@shop.test");
  await next(page).click();
  await next(page).click();
  await send(page).click();
  await expect(page.getByLabel("Sales, CRM")).toBeFocused();
  await page.getByLabel("Sales, CRM").check();
  await next(page).click();
  await send(page).click();
  await expect(page.getByText("Thanks")).toBeVisible();
  expect(sent[2].fields).toEqual({ email: "ana@shop.test", need: "Help", which: ["Sales, CRM"], stars: "" });
});

test("a post that does not arrive keeps the last question and the answers", async ({ page }) => {
  const { sent } = await visit(page, "steps", [{ status: 429, body: { error: "too_fast", message: "Wait a moment." } }, OK]);
  await email(page).fill("ana@shop.test");
  await next(page).click();
  await need(page).selectOption("Help");
  await next(page).click();
  await send(page).click();
  await expect(page.getByText("Wait a moment.")).toBeVisible();
  await expect(send(page)).toBeEnabled();
  await send(page).click();
  await expect(page.getByText("Thanks")).toBeVisible();
  expect(sent).toHaveLength(2);
  expect(sent[1].fields).toEqual(sent[0].fields);
});

test("in a frame of a website, the old line of the embed still works, and no focus moves at the start", async ({ page }) => {
  const { sent, errors } = await visit(page, "steps_embed", [OK], "");
  const host = '<!doctype html><body><p>Our shop</p><input aria-label="Search"><script src="https://forms.test/f/embed.js" data-form="TOKEN_AAAA" async></script></body>';
  await page.route("https://shop.test/**", (route) => route.fulfill({ contentType: "text/html", body: host }));
  await page.route("https://forms.test/f/embed.js", (route) => route.fulfill({ contentType: "text/javascript", body: EMBED }));
  await page.route("https://forms.test/f/TOKEN_AAAA**", (route) => route.fallback());
  await page.goto("https://shop.test/contact");
  await page.getByLabel("Search").focus();
  const frame = page.locator("iframe");
  await expect(frame).toBeVisible();
  const inside = (await (await frame.elementHandle())!.contentFrame())!;
  await expect(email(inside)).toBeVisible();
  await expect(page.getByLabel("Search")).toBeFocused();
  // The frame follows the height of the question.
  const high = async () => (await frame.boundingBox())!.height;
  await expect.poll(high).not.toBe(420);
  const one = await high();
  expect(await inside.evaluate(() => document.documentElement.scrollHeight - window.innerHeight), "no more than the empty margin of every page").toBeLessThanOrEqual(16);
  await email(inside).fill("ana@shop.test");
  await next(inside).click();
  await need(inside).selectOption("A demo");
  await next(inside).click();
  await expect.poll(high).toBeGreaterThan(one);
  await page.waitForTimeout(400); // A height that feeds itself would still grow.
  const many = await high();
  await page.waitForTimeout(400);
  expect(await high()).toBe(many);
  await inside.getByRole("checkbox", { name: "Mail" }).check();
  await next(inside).click();
  await send(inside).click();
  await expect(inside.getByText("Thanks")).toBeVisible();
  expect(sent).toHaveLength(1);
  expect(errors).toEqual([]);
});

// ── One line, and the picture ──────────────────────────────────────────────

test("one line: the questions and the button in one row, and the consent under it", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const { sent, errors } = await visit(page, "line");
  const boxes = await Promise.all([page.getByLabel(/^Name/), email(page), send(page), page.locator("#notice")].map(async (l) => (await l.boundingBox())!));
  expect(Math.abs(boxes[0].y - boxes[1].y)).toBeLessThan(2);
  expect(Math.abs(boxes[1].y - boxes[2].y)).toBeLessThan(2);
  expect(boxes[0].x).toBeLessThan(boxes[1].x);
  expect(boxes[1].x).toBeLessThan(boxes[2].x);
  expect(boxes[3].y).toBeGreaterThan(boxes[2].y + boxes[2].height);
  await page.getByLabel(/^Name/).focus();
  await page.keyboard.type("Ana");
  await page.keyboard.press("Tab");
  await page.keyboard.type("ana@shop.test");
  await page.keyboard.press("Tab");
  await expect(page.locator("#mk")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(send(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Thanks")).toBeVisible();
  await expect(send(page)).toBeHidden();
  expect(sent[0].fields).toEqual({ name: "Ana", email: "ana@shop.test" });
  expect(errors).toEqual([]);
});

test("one line on a phone: the consent stands before Send", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await visit(page, "line");
  const [box, note, button] = await Promise.all([page.locator("#mk"), page.locator("#notice"), send(page)].map(async (l) => (await l.boundingBox())!));
  expect(note.y).toBeGreaterThan(box.y);
  expect(button.y).toBeGreaterThan(note.y + note.height);
});

test("the picture is beside the form on a wide page, and over it on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const { errors } = await visit(page, "picture");
  const photo = page.getByRole("img", { name: "Our printer" });
  const at = async () => [(await photo.boundingBox())!, (await page.getByLabel(/^Name/).boundingBox())!] as const;
  expect(await photo.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBe(64);
  let [img, box] = await at();
  expect(img.x + img.width).toBeLessThanOrEqual(box.x);
  expect(img.height).toBe(800);
  await page.setViewportSize({ width: 320, height: 800 });
  [img, box] = await at();
  expect(img.y + img.height).toBeLessThanOrEqual(box.y);
  expect(errors).toEqual([]);
});

for (const name of ["steps", "line", "picture"]) {
  for (const width of [320, 390]) {
    test(`${name} at ${width} px: nothing is cut, and each control is big enough for a finger`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await visit(page, name);
      if (name === "steps") {
        await email(page).fill("ana@shop.test");
        await next(page).click();
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      for (const control of await page.locator("button:visible, input[type=text]:not(#hp):visible, input[type=email]:visible, select:visible").all()) {
        const box = (await control.boundingBox())!;
        expect(box.height).toBeGreaterThanOrEqual(44);
        expect(box.x).toBeGreaterThanOrEqual(0);
        expect(box.x + box.width).toBeLessThanOrEqual(width);
      }
    });
  }
}

test.describe("with no script", () => {
  test.use({ javaScriptEnabled: false });
  for (const name of ["steps", "line", "picture"]) {
    test(`${name} shows the whole form`, async ({ page }) => {
      await visit(page, name);
      const labels = name === "steps" ? [/^Email/, /What do you need/, /How many people/] : [/^Name/, /^Email/];
      for (const label of labels) await expect(page.getByLabel(label)).toBeVisible();
      await expect(send(page)).toBeVisible();
      await expect(page.locator("#notice")).toBeVisible();
      await expect(page.locator("#step")).toHaveCount(0);
    });
  }
});
