import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { createFormsStub } from "../src/app/crm/lib/forms/__fixtures__/formsStub";

/**
 * Choose many, a rating, and "show only if" of a web form (CRM-M10 WF-3d, task 6093).
 *
 * The public page is the one that the server draws: `tests/fixtures/crm_form_kit_page.html`, and
 * `test_crm_form_kit.py` fails when the two differ. `test_crm_form_kit_r8.py` proves what the server keeps.
 */

const HTML = readFileSync(path.resolve(__dirname, "../../../tests/fixtures/crm_form_kit_page.html"), "utf-8");
const CSP = "default-src 'none'; style-src 'nonce-n0nce'; base-uri 'none'; form-action 'none'; script-src 'nonce-n0nce'; connect-src 'self'; frame-ancestors *";

type Answer = { status: number; body: unknown };

/** The public page, with its real CSP. `sent` holds the answers of each post. */
async function visit(page: Page, answers: Answer[] = [{ status: 200, body: { ok: true, message: "Thanks" } }]) {
  const sent: Record<string, unknown>[] = [];
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.route("**/f/TOKEN_A**", async (route) => {
    const req = route.request();
    if (req.method() === "GET") return route.fulfill({ contentType: "text/html; charset=utf-8", headers: { "Content-Security-Policy": CSP }, body: HTML });
    sent.push((req.postDataJSON() as { fields: Record<string, unknown> }).fields);
    const out = answers[Math.min(sent.length, answers.length) - 1];
    return route.fulfill({ status: out.status, json: out.body as object });
  });
  await page.goto("/f/TOKEN_A");
  return { sent, errors };
}

const group = (page: Page, name: RegExp) => page.locator("fieldset").filter({ hasText: name });
const which = (page: Page) => group(page, /Which parts/);
const size = (page: Page) => page.getByLabel(/How many people/);
const send = (page: Page) => page.getByRole("button", { name: "Send" });

test("a question shows for its answer only, and a hidden one sends nothing", async ({ page }) => {
  const { sent, errors } = await visit(page);
  await page.getByLabel(/^Email/).fill("ana@shop.test");
  await expect(which(page)).toBeHidden();
  await expect(size(page)).toBeHidden();

  await page.getByLabel(/What do you need/).selectOption("A demo");
  await expect(which(page)).toBeVisible();
  await expect(size(page)).toBeHidden();
  await page.getByLabel("Tasks").check();
  await page.getByLabel("Sales, CRM").check();
  await size(page).fill("12");
  await page.getByLabel("4", { exact: true }).check();

  // Another answer hides both, also the one that waits for a hidden one. Nothing of them goes.
  await page.getByLabel(/What do you need/).selectOption("Help");
  await expect(which(page)).toBeHidden();
  await expect(size(page)).toBeHidden();
  await send(page).click();
  await expect(page.getByText("Thanks")).toBeVisible();
  expect(sent).toEqual([{ email: "ana@shop.test", need: "Help", stars: "4" }]);
  expect(errors).toEqual([]);
});

test("the keyboard alone answers each question", async ({ page }) => {
  const { sent } = await visit(page);
  await page.getByLabel(/^Email/).focus();
  await page.keyboard.type("ana@shop.test");
  await page.keyboard.press("Tab");
  await page.keyboard.press("ArrowDown"); // A demo
  await page.keyboard.press("Tab");
  await page.keyboard.press("Space"); // Sales, CRM
  await page.keyboard.press("Tab");
  await page.keyboard.press("Space"); // Tasks, so the next question shows
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await page.keyboard.type("12");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Space"); // 1
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight"); // 3
  await page.keyboard.press("Tab");
  await expect(send(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Thanks")).toBeVisible();
  expect(sent).toEqual([{ email: "ana@shop.test", need: "A demo", which: ["Sales, CRM", "Tasks"], size: "12", stars: "3" }]);
});

test("a question that the server marks shows, and takes the focus", async ({ page }) => {
  // The form is newer than the page: the server asks for a question that the page hides.
  const { sent } = await visit(page, [
    { status: 400, body: { error: "invalid", fields: { which: "Fill in this field." } } },
    { status: 200, body: { ok: true, message: "Thanks" } },
  ]);
  await page.getByLabel(/^Email/).fill("ana@shop.test");
  await page.getByLabel(/What do you need/).selectOption("Help");
  await send(page).click();
  await expect(which(page)).toBeVisible();
  await expect(page.locator("#e_which")).toHaveText("Fill in this field.");
  await expect(page.getByLabel("Sales, CRM")).toBeFocused();
  await expect(which(page)).toHaveAttribute("aria-invalid", "true");

  // It stays while the visitor types, and its answer goes. The rule of this page is too old.
  await page.getByLabel("Sales, CRM").check();
  await page.getByLabel(/^Email/).fill("ana.rao@shop.test");
  await expect(which(page)).toBeVisible();
  await send(page).click();
  await expect(page.getByText("Thanks")).toBeVisible();
  expect(sent[1]).toEqual({ email: "ana.rao@shop.test", need: "Help", which: ["Sales, CRM"], stars: "" });
});

test("the words of a hidden question stay for when it shows again", async ({ page }) => {
  await visit(page);
  await page.getByLabel(/What do you need/).selectOption("A demo");
  await page.getByRole("checkbox", { name: "Mail" }).check();
  await page.getByLabel(/What do you need/).selectOption("Help");
  await page.getByLabel(/What do you need/).selectOption("A demo");
  await expect(page.getByRole("checkbox", { name: "Mail" })).toBeChecked();
});

for (const width of [320, 390]) {
  test(`at ${width} px nothing is cut, and each choice is big enough for a finger`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await visit(page);
    await page.getByLabel(/What do you need/).selectOption("A demo");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    for (const label of await page.locator("fieldset label").all()) {
      const box = (await label.boundingBox())!;
      expect(box.height).toBeGreaterThanOrEqual(44);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
    }
  });
}

test.describe("with no script", () => {
  test.use({ javaScriptEnabled: false });
  test("each question shows", async ({ page }) => {
    await visit(page);
    for (const part of [page.getByLabel(/^Email/), page.getByLabel(/What do you need/), which(page), size(page), group(page, /How do you like us/)]) {
      await expect(part).toBeVisible();
    }
  });
});

// ── The editor ─────────────────────────────────────────────────────────────

async function editor(page: Page, kit: boolean) {
  const stub = createFormsStub();
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const p = url.pathname.replace(/^\/api\//, "");
    const json = (body: unknown) => route.fulfill({ json: body as object });
    if (p === "auth/me") return json({ authenticated: true, email: "you@example.com", name: "Asha Rao", is_admin: true, features: ["crm", "chat"], permissions: [], capabilities: ["admin:access:manage"], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" } });
    if (p === "crm/mode") return json({ mode: "native", forms: true, ...(kit ? { form_kit: true } : {}), labels: {}, entities: {} });
    if (p === "crm/settings") return json({ mode: "native", access: "everyone" });
    if (p === "crm/connection") return json({ connected: false, mode: "native", scopes: [] });
    if (/^crm\/(forms|owners|pipelines)/.test(p)) {
      const out = stub.handle(req.method(), url.pathname + url.search, req.postData()?.startsWith("{") ? req.postDataJSON() : undefined);
      return route.fulfill({ status: out.status, contentType: out.contentType, body: out.body });
    }
    return /^(notes|chat|agent|apps|crm\/modules)/.test(p) ? json([]) : json({ rows: [], items: [], total: 0, links: [], children: [], buckets: [] });
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/crm?tab=forms&form=form-draft");
  await expect(page.locator("[data-forms-editor]").first()).toBeVisible({ timeout: 30_000 });
  return stub;
}

const row = (page: Page, key: string) => page.locator(`[data-forms-field="${key}"]`);
async function pick(page: Page, key: string, label: string, option: string) {
  await row(page, key).getByRole("button", { name: new RegExp(`^${label}`) }).or(row(page, key).getByRole("combobox", { name: new RegExp(`^${label}`) })).first().click();
  await page.getByRole("option", { name: option, exact: true }).click();
}

test("a member makes a question of the kit and a rule, and saves both", async ({ page }) => {
  test.setTimeout(120_000);
  const stub = await editor(page, true);
  await page.getByRole("button", { name: "Add field" }).click();
  await page.getByRole("button", { name: "Add field" }).click();
  const keys = await page.locator("[data-forms-field]").evaluateAll((all) => all.map((e) => e.getAttribute("data-forms-field")!));
  const [many, stars] = keys.slice(-2);
  await row(page, many).getByLabel("Label").fill("Which parts?");
  await pick(page, many, "Type", "Choose many");
  await row(page, many).getByLabel(/^Options/).fill("Tasks\nMail");
  await row(page, stars).getByLabel("Label").fill("How do you like it?");
  await pick(page, stars, "Type", "Rating (1 to 5)");
  await pick(page, stars, "Show this question", 'Only if "Which parts?" is…');
  await pick(page, stars, "When the answer is", "Mail");
  // A word of the choice changes, and the rule goes with it.
  await row(page, many).getByLabel(/^Options/).fill("Tasks\nMails");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect.poll(() => stub.forms.find((x) => x.id === "form-draft")?.fields.slice(-2)).toMatchObject([
    { label: "Which parts?", type: "multiselect", options: ["Tasks", "Mails"] },
    { label: "How do you like it?", type: "rating", show_if: { key: many, is: "Mails" } },
  ]);
  // The question that it waits for goes: the editor says so, and holds the save.
  await row(page, many).getByRole("button", { name: /^Remove/ }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(row(page, stars).getByRole("alert")).toContainText("waits for a question that is gone");
});

test("with the flag off, the editor offers none of it", async ({ page }) => {
  await editor(page, false);
  const first = page.locator("[data-forms-field]").last();
  await expect(page.getByText("Show this question")).toHaveCount(0);
  await first.getByLabel("Type").first().click();
  await expect(page.getByRole("option", { name: "Date" })).toBeVisible();
  await expect(page.getByRole("option", { name: "Choose many" })).toHaveCount(0);
});
