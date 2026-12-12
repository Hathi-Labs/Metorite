import { expect, test, type Page } from "@playwright/test";

import { createFormsStub } from "../src/app/crm/lib/forms/__fixtures__/formsStub";

/**
 * A live form keeps a draft (CRM-M10 WF-3c, task 6092): the whole loop in a browser. A member edits a live form
 * and saves. Visitors see the old page. Update makes the change live, and History brings the old page back.
 * No gateway runs under this suite: `formsStub.ts` answers. `test_crm_form_versions_r8.py` proves the public
 * bytes against the real server.
 */

const OLD = "Website contact form";

async function open(page: Page, over: { drafts?: boolean; search?: string } = {}) {
  const drafts = over.drafts ?? true;
  const stub = createFormsStub({ drafts });
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const p = url.pathname.replace(/^\/api\//, "");
    const json = (body: unknown) => route.fulfill({ json: body as object });
    if (p === "auth/me") return json({ authenticated: true, email: "you@example.com", name: "Asha Rao", is_admin: true, features: ["crm", "chat"], permissions: [], capabilities: ["admin:access:manage"], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" } });
    if (p === "crm/mode") return json({ mode: "native", forms: true, form_studio: true, form_landing: true, ...(drafts ? { form_draft: true } : {}), labels: {}, entities: {} });
    if (p === "crm/settings") return json({ mode: "native", access: "everyone" });
    if (p === "crm/connection") return json({ connected: false, mode: "native", scopes: [] });
    if (/^crm\/(forms|owners|pipelines)/.test(p)) {
      const out = stub.handle(req.method(), url.pathname + url.search, req.postData()?.startsWith("{") ? req.postDataJSON() : undefined);
      return route.fulfill({ status: out.status, contentType: out.contentType, body: out.body });
    }
    return /^(notes|chat|agent|apps|crm\/modules)/.test(p) ? json([]) : json({ rows: [], items: [], total: 0, links: [], children: [], buckets: [] });
  });
  await page.goto(`/crm?tab=forms${over.search ?? "&form=form-live"}`);
  await expect(page.locator(over.search === "" ? "[data-forms-row]" : "[data-forms-editor]").first()).toBeVisible({ timeout: 30_000 });
  /** What a visitor gets: the live values, as the public door reads them. */
  const form = () => stub.forms.find((f) => f.id === "form-live")!;
  const visitor = () => JSON.stringify([form().name, form().fields, form().design, form().thank_you, form().status]);
  return { stub, form, visitor };
}

const bar = (page: Page) => page.locator("[data-forms-draft]");
const head = (page: Page) => page.locator("[data-forms-status]");
const button = (page: Page, name: string) => head(page).getByRole("button", { name, exact: true });
/** A question of the app. A toast is a dialog too, and it is not modal. */
const dialog = (page: Page) => page.locator(`[role="dialog"][aria-modal="true"]`);
const nameBox = (page: Page) => page.getByLabel("Form name");
async function saveName(page: Page, name: string) {
  await nameBox(page).fill(name);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(bar(page)).toContainText("Saved by");
}
const wide = (page: Page) => page.setViewportSize({ width: 1440, height: 900 });

test("edit a live form, save, update, and go back", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  const { visitor, form, stub } = await open(page);
  const before = visitor();
  await expect(bar(page)).toHaveCount(0);
  await expect(button(page, "Update")).toHaveCount(0);

  // Save: the editor holds it, and a visitor sees the old page.
  await saveName(page, "Talk to us");
  await expect(bar(page)).toContainText("Live, with changes not published");
  expect(visitor()).toBe(before);
  await expect(nameBox(page)).toHaveValue("Talk to us");
  // It is there after a reload too, and the list marks the form.
  await page.reload();
  await expect(nameBox(page)).toHaveValue("Talk to us");
  await expect(bar(page)).toBeVisible();
  expect(visitor()).toBe(before);

  // What changes, in words, then the same words on the question of Update.
  await bar(page).getByRole("button", { name: "What changes" }).click();
  await expect(bar(page)).toContainText(`“${OLD}” becomes “Talk to us”.`);
  await button(page, "Update").click();
  const ask = dialog(page);
  await expect(ask).toContainText("Update the live form?");
  await expect(ask).toContainText(`“${OLD}” becomes “Talk to us”.`);
  await ask.getByRole("button", { name: "Cancel" }).first().click();
  expect(visitor()).toBe(before);
  await button(page, "Update").click();
  await dialog(page).getByRole("button", { name: "Update", exact: true }).click();
  await expect(bar(page)).toHaveCount(0);
  await expect(page.getByText("Your changes are live")).toBeVisible();
  expect(form().name).toBe("Talk to us");

  // History: look at the old page, go back, and the live form moves at Update only.
  const after = visitor();
  await button(page, "History").click();
  await expect(page.locator("[data-forms-version]")).toHaveCount(2);
  await expect(page.locator('[data-forms-version="2"]')).toContainText("Live now");
  await page.locator('[data-forms-version="1"]').click();
  await expect(page.locator('[data-forms-version-page="1"]')).toContainText(`“Talk to us” becomes “${OLD}”.`);
  const old = page.locator('[data-forms-version-page="1"] iframe[title="Form preview"]');
  await expect(old).toBeVisible();
  // A second press on the version on screen keeps it.
  await page.locator('[data-forms-version="1"]').click();
  await expect(old).toBeVisible();
  await page.getByRole("button", { name: "Go back to this" }).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.locator("[data-forms-restored]")).toContainText("press Update");
  await expect(nameBox(page)).toHaveValue(OLD);
  expect(visitor()).toBe(after);
  await button(page, "Update").click();
  await dialog(page).getByRole("button", { name: "Update", exact: true }).click();
  await expect(bar(page)).toHaveCount(0);
  expect(visitor()).toBe(before);
  // No save of the live form went to the old route.
  expect(stub.calls.filter((c) => c.method === "PATCH")).toEqual([]);
});

test("Update saves the edits first, and Discard brings the live form back", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  const { visitor, form } = await open(page);
  const before = visitor();
  await nameBox(page).fill("Not saved");
  await expect(bar(page)).toBeVisible();
  await button(page, "Update").click();
  await expect(dialog(page)).toContainText("becomes “Not saved”");
  await expect(dialog(page)).toContainText("Saved by Asha Rao");
  await dialog(page).getByRole("button", { name: "Cancel" }).first().click();
  expect(visitor()).toBe(before);

  await bar(page).getByRole("button", { name: "Discard changes" }).click();
  await dialog(page).getByRole("button", { name: "Keep them" }).first().click();
  await expect(nameBox(page)).toHaveValue("Not saved");
  await bar(page).getByRole("button", { name: "Discard changes" }).click();
  await dialog(page).getByRole("button", { name: "Discard changes" }).click();
  await expect(bar(page)).toHaveCount(0);
  await expect(nameBox(page)).toHaveValue(OLD);
  expect(visitor()).toBe(before);

  // Edits that end where the live form is leave nothing to update.
  await nameBox(page).fill("Again");
  await nameBox(page).fill(OLD);
  await expect(button(page, "Update")).toHaveCount(0);
  expect(form().name).toBe(OLD);
});

test("the list marks the form, and a paused form keeps Resume", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  const { stub } = await open(page);
  await saveName(page, "Talk to us");
  await page.getByRole("button", { name: "Back to forms" }).click();
  const row = page.locator('[data-forms-row="form-live"]');
  await expect(row.locator("[data-forms-pending]")).toBeVisible();
  await expect(page.locator("[data-forms-pending]")).toHaveCount(1);
  await expect(row).toContainText(OLD);
  await row.click({ position: { x: 20, y: 10 } });
  await button(page, "Pause").click();
  await expect(bar(page)).toContainText("Paused, with changes not published");
  await button(page, "Resume").click();
  await expect(dialog(page)).toContainText("do not go live with this");
  await dialog(page).getByRole("button", { name: "Go live" }).click();
  await expect(bar(page)).toContainText("Live, with changes not published");
  expect(stub.forms.find((f) => f.id === "form-live")!.name).toBe(OLD);
});

for (const mine of [false, true]) {
  test(`the live form changed: ${mine ? "use my change" : "keep the live value"}`, async ({ page }) => {
    test.setTimeout(120_000);
    await wide(page);
    const { form, stub } = await open(page);
    await saveName(page, "Mine");
    // Someone changed the live form while the flag was off, so the draft began from an older value.
    Object.assign(form(), { name: "Theirs", daily_cap: 77 });
    await page.reload();
    await button(page, "Update").click();
    await dialog(page).getByRole("button", { name: "Update", exact: true }).click();
    const clash = page.locator("[data-forms-clash]");
    await expect(clash).toContainText("“Theirs” becomes “Mine”.");
    expect(form().name).toBe("Theirs");
    await clash.getByRole("button", { name: mine ? "Use my change of Form name" : "Keep the live value of Form name" }).click();
    await expect(clash).toHaveCount(0);
    if (mine) await expect(button(page, "Update")).toBeFocused();
    // One request for a choice, so a request that fails loses no change.
    expect(stub.calls.filter((c) => c.method === "PUT")).toHaveLength(2);
    if (!mine) {
      await expect(nameBox(page)).toHaveValue("Theirs");
      await expect(bar(page)).toHaveCount(0);
      return;
    }
    await button(page, "Update").click();
    await dialog(page).getByRole("button", { name: "Update", exact: true }).click();
    await expect(bar(page)).toHaveCount(0);
    expect([form().name, form().daily_cap]).toEqual(["Mine", 77]);
  });
}

test("a version that does not load can be read again", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  await open(page);
  await saveName(page, "First");
  await button(page, "Update").click();
  await dialog(page).getByRole("button", { name: "Update", exact: true }).click();
  await expect(bar(page)).toHaveCount(0);
  await button(page, "History").click();
  let fails = 1;
  await page.route("**/versions/1", (route) => (fails-- > 0 ? route.fulfill({ status: 500, json: { detail: "no" } }) : route.fallback()));
  await page.locator('[data-forms-version="1"]').click();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.locator('[data-forms-version-page="1"] iframe[title="Form preview"]')).toBeVisible();
});

test("Go back asks before it takes the place of changes", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  await open(page);
  await saveName(page, "First");
  await button(page, "Update").click();
  await dialog(page).getByRole("button", { name: "Update", exact: true }).click();
  await expect(bar(page)).toHaveCount(0);
  await nameBox(page).fill("Unsaved");
  await button(page, "History").click();
  await page.locator('[data-forms-version="1"]').click();
  await page.getByRole("button", { name: "Go back to this" }).click();
  const ask = page.getByRole("dialog", { name: "Go back to this version?" });
  await expect(ask).toContainText("replaces your changes");
  await ask.getByRole("button", { name: "Cancel" }).first().click();
  await page.getByRole("dialog", { name: "History" }).getByRole("button", { name: "Close" }).click();
  await expect(nameBox(page)).toHaveValue("Unsaved");
});

test("at 390 px the state, Update and History work with a finger", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 844 });
  const { form } = await open(page);
  await saveName(page, "Talk to us");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  for (const b of [button(page, "Update"), button(page, "History"), bar(page).getByRole("button", { name: "Discard changes" })]) await expect(b).toBeInViewport();
  await button(page, "Update").click();
  await dialog(page).getByRole("button", { name: "Update", exact: true }).click();
  await expect(bar(page)).toHaveCount(0);
  expect(form().name).toBe("Talk to us");
  await button(page, "History").click();
  await page.locator('[data-forms-version="1"]').click();
  await expect(page.locator('[data-forms-version="2"]')).toBeHidden();
  await page.getByRole("button", { name: "All versions" }).click();
  await expect(page.locator('[data-forms-version="2"]')).toBeVisible();
});

test("with the flag off, a save of a live form is live at once, as before", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  const { form, stub } = await open(page, { drafts: false });
  await nameBox(page).fill("At once");
  await expect(bar(page)).toHaveCount(0);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Form saved")).toBeVisible();
  expect(form().name).toBe("At once");
  // Pause, Close, and the History of the steps editor (task 5671). No Update.
  await expect(head(page).getByRole("button")).toHaveText(["Pause", "Close", "History"]);
  expect(stub.calls.some((c) => /pending|versions|update$/.test(c.path))).toBe(false);
});
