import { expect, test, type Page } from "@playwright/test";

import { createFormsStub, seedForms } from "../src/app/crm/lib/forms/__fixtures__/formsStub";

/**
 * Click the page (CRM-M10 WF-3b, task 6090). The editor may READ the frame of the form page, and that page
 * must still run nothing. So this spec draws the worst page that a fault of the server could send: the
 * texts of the form as real markup, with no CSP tag. No script, handler, link, post or reload of it may work.
 *
 * It also proves the pick itself, Escape, and the privacy field after a refused publish (PR 4393).
 * No gateway runs under this suite: `formsStub.ts` answers.
 */

const ID = "form-draft";
const BAD = `<img src=x onerror="parent.__ran=(parent.__ran||0)+1;top.__ran=1">`;
/** Each way that markup can start code or leave the page. */
const WORST = `<!doctype html><html><head><meta http-equiv="refresh" content="1;url=/evil-refresh"><base target="_top">
<script>parent.__ran = 1; top.__ran = 1;</script></head><body onload="parent.__ran=1"><main>
<img class="logo" src="x" onerror="parent.__ran=1" style="display:block;width:80px;height:30px">
<h1>Hello ${BAD}<svg onload="parent.__ran=1"></svg></h1>
<p class="intro" onpointerdown="parent.__ran=1">Intro ${BAD}</p>
<p><a id="js" href="javascript:parent.__ran=1">A script link</a></p>
<p><a id="away" href="/evil-link" target="_top">A link</a> <a id="here" href="/evil-here" target="_self">A link in the frame</a></p>
<iframe srcdoc="<script>top.__ran=1;parent.parent.__ran=1</script>" width="10" height="10"></iframe>
<form id="form" action="/evil-post" method="post">
<div class="f"><label for="f_FIELD">Name <b onclick="parent.__ran=1">bold</b></label><input id="f_FIELD" autofocus onfocus="parent.__ran=1"></div>
<p class="notice" id="notice">Notice</p>
<button type="submit" id="post">Post</button> <button type="submit" id="send" disabled>Send</button></form></main></body></html>`;

type Win = { __ran?: number };

async function open(page: Page, html: string | null, search = "", over: { status?: number; id?: string } = {}) {
  const stub = createFormsStub();
  const asked: string[] = [];
  let n = 0;
  page.on("request", (r) => {
    if (/evil/.test(r.url())) asked.push(r.url());
  });
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const p = url.pathname.replace(/^\/api\//, "");
    const json = (body: unknown) => route.fulfill({ json: body as object });
    if (p === "auth/me") return json({ authenticated: true, email: "you@example.com", name: "Asha Rao", is_admin: true, features: ["crm", "chat"], permissions: [], capabilities: ["admin:access:manage"], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" } });
    if (p === "crm/mode") return json({ mode: "native", forms: true, form_studio: true, form_landing: true, labels: {}, entities: {} });
    if (p === "crm/settings") return json({ mode: "native", access: "everyone" });
    if (p === "crm/connection") return json({ connected: false, mode: "native", scopes: [] });
    // Each answer is a new page, as the one of the server is after an edit.
    if (p === "crm/forms/preview" && html !== null) return route.fulfill({ contentType: "text/html", body: `${html}<!-- ${n++} -->` });
    if (p.endsWith("/publish") && over.status) return route.fulfill({ status: over.status, json: { detail: { code: "privacy_contact_required" } } });
    if (/^crm\/(forms|owners|pipelines)/.test(p)) {
      const out = stub.handle(req.method(), url.pathname + url.search, req.postData()?.startsWith("{") ? req.postDataJSON() : undefined);
      // The paused form of the stub reads as a draft here: it has what a publish needs, but the privacy contact.
      const body = out.body.replaceAll('"status":"paused"', '"status":"draft"');
      return route.fulfill({ status: out.status, contentType: out.contentType, body });
    }
    return /^(notes|chat|agent|apps|crm\/modules)/.test(p) ? json([]) : json({ rows: [], items: [], total: 0, links: [], children: [], buckets: [] });
  });
  await page.goto(over.id === "list" ? "/crm?tab=forms" : `/crm?tab=forms&form=${over.id ?? ID}${search}`);
  await expect(page.locator(over.id === "list" ? "[data-forms-row]" : "[data-forms-editor]").first()).toBeVisible({ timeout: 30_000 });
  return { asked, stub };
}

const frame = (page: Page) => page.frameLocator('iframe[title="Form preview"]');
const key = seedForms().find((f) => f.id === ID)!.fields[0].key;
const worst = () => WORST.replaceAll("f_FIELD", `f_${key}`);
const ran = (page: Page) => page.evaluate(() => (window as unknown as Win).__ran ?? null);
const wide = async (page: Page) => page.setViewportSize({ width: 1600, height: 900 });

test("a hostile page runs nothing, and it can send the member nowhere", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  const { asked } = await open(page, worst());
  await expect(page.locator('iframe[title="Form preview"]')).toHaveAttribute("sandbox", "allow-same-origin");
  const f = frame(page);
  await expect(f.locator("h1")).toBeVisible();
  // Every part of it, with a real pointer.
  for (const at of ["h1", ".intro", "#js", "#away", "#here", "b", `#f_${key}`, "#post", ".logo"]) {
    const box = (await f.locator(at).boundingBox())!;
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    await page.waitForTimeout(100);
  }
  // The keyboard too: a link and a button inside the page.
  await f.locator("#away").focus();
  await page.keyboard.press("Enter");
  await f.locator("#here").focus();
  await page.keyboard.press("Enter");
  await f.locator("#post").focus();
  await page.keyboard.press("Enter");
  await page.waitForTimeout(2500);
  expect(await ran(page)).toBeNull();
  expect(asked).toEqual([]);
  expect(new URL(page.url()).pathname).toBe("/crm");
  await expect(f.locator("h1")).toBeVisible();
  // No part of the hostile markup is in the document of the app.
  expect(await page.evaluate(() => document.querySelectorAll('img[src="x"], svg[onload], [onerror]').length)).toBe(0);
});

test("a hostile label of the form shows as plain letters in its settings", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  await open(page, worst());
  await page.locator(`[data-forms-question="${key}"] button`).first().click();
  const label = page.locator('[data-pick-focus="label"]');
  await expect(label).toBeFocused();
  await label.fill(BAD);
  await page.keyboard.press("Escape");
  await expect(page.locator(`[data-forms-question="${key}"]`)).toContainText(BAD);
  expect(await ran(page)).toBeNull();
  expect(await page.evaluate(() => document.querySelectorAll('img[src="x"]').length)).toBe(0);
});

test("a click on each kind of part opens its settings, and Escape shows the list", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  await open(page, worst());
  const f = frame(page);
  const click = async (at: string) => {
    const box = (await f.locator(at).boundingBox())!;
    await page.mouse.click(box.x + box.width / 2, box.y + Math.min(10, box.height / 2));
  };
  const open_ = page.locator("[data-forms-pick]");
  await expect(f.locator("h1")).toBeVisible();
  for (const [at, kind, focus] of [
    [`label[for="f_${key}"]`, "question", "label"],
    ["h1", "words", "headline"],
    [".intro", "words", "intro"],
    ["#send", "words", "button"],
    [".notice", "consent", null],
    [".logo", "look", null],
  ] as const) {
    // The page may load again under the first click, so the click tries again.
    await expect(async () => {
      await click(at);
      await expect(open_).toHaveAttribute("data-forms-pick", kind, { timeout: 1500 });
    }).toPass({ timeout: 15_000 });
    if (focus) await expect(page.locator(`[data-pick-focus="${focus}"]`)).toBeFocused();
    else await expect(page.locator("[data-pick-title]")).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(open_).toHaveCount(0);
    await expect(page.getByRole("list", { name: "The questions, in order" })).toBeVisible();
  }
  // The question takes the focus back, so the keyboard goes on from there.
  await click(`label[for="f_${key}"]`);
  await expect(page.locator("[data-forms-picked]")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator(`[data-forms-question="${key}"] button`).first()).toBeFocused();
});

test("the page keeps its scroll and its pick when it loads again", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  const tall = worst().replace("<main>", '<main><div style="height:1500px">Tall</div>');
  await open(page, tall.replace("</main>", '<div style="height:1500px">Tall</div></main>').replace(/<meta[^>]*refresh[^>]*>/, ""));
  const f = frame(page);
  const top = () => f.locator("html").evaluate((el) => el.ownerDocument.defaultView!.scrollY);
  await page.locator(`[data-forms-question="${key}"] button`).first().click();
  // A pick from the list brings the part into view.
  await expect.poll(top).toBeGreaterThan(900);
  const was = await top();
  const again = page.waitForResponse("**/api/crm/forms/preview");
  await page.locator('[data-pick-focus="label"]').fill("A new label");
  await again;
  await page.waitForTimeout(600);
  expect(Math.abs((await top()) - was)).toBeLessThan(5);
  await expect(page.locator("[data-forms-pick]")).toHaveAttribute("data-forms-pick", "question");
  await expect(page.locator('[data-pick-focus="label"]')).toBeFocused();
  await expect(page.locator("[data-forms-picked]")).toBeVisible();
});

for (const width of [1600, 390]) {
  test(`a refused publish puts the privacy field in view with the focus, at ${width} px`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height: 844 });
    await page.addInitScript(() => localStorage.removeItem("crm:forms:live-ack"));
    await open(page, worst(), "", { status: 422, id: "form-paused" });
    await page.getByRole("button", { name: "Publish", exact: true }).click();
    await page.getByRole("button", { name: "Go live", exact: true }).click();
    const field = page.locator('input[id$="-privacy"]');
    await expect(field).toBeFocused({ timeout: 10_000 });
    await expect(field).toBeInViewport({ ratio: 1 });
    await expect(page).toHaveURL(/ftab=answers/);
  });
}

test("a publish from the list that is refused opens the privacy field in view with the focus", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  await open(page, worst(), "", { status: 422, id: "list" });
  await page.getByRole("button", { name: "More for Newsletter sign-up" }).click();
  await page.getByRole("menuitem", { name: "Publish" }).click();
  await page.getByRole("button", { name: "Go live", exact: true }).click();
  const field = page.locator('input[id$="-privacy"]');
  await expect(field).toBeFocused({ timeout: 10_000 });
  await expect(field).toBeInViewport({ ratio: 1 });
});

test("Back during a publish is not undone when the publish ends", async ({ page }) => {
  test.setTimeout(120_000);
  await wide(page);
  await open(page, worst(), "", { id: "form-paused" });
  let go = () => {};
  const held = new Promise<void>((done) => (go = done));
  await page.route("**/api/crm/forms/form-paused/publish", async (route) => {
    await held;
    await route.fallback();
  });
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await page.getByRole("button", { name: "Go live", exact: true }).click();
  await page.getByRole("button", { name: "Back to forms" }).click();
  await expect(page.locator("[data-forms-editor]")).toHaveCount(0);
  go();
  await page.waitForTimeout(1500);
  await expect(page.locator("[data-forms-editor]")).toHaveCount(0);
  await expect(page).toHaveURL(/tab=forms$/);
});
