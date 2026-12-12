import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

/**
 * The popup and the side tab of a web form on a website (CRM-M10 WF-3e, task 6094).
 *
 * The website is made up, and its rules are strict: no inline style, no eval and Trusted Types.
 * The form is the page that the server draws: `tests/fixtures/crm_form_layout_popup.html`.
 */

const read = (p: string) => readFileSync(path.resolve(__dirname, p), "utf-8");
const EMBED = read("../public/embed/form.js");
const FORM = read("../../../tests/fixtures/crm_form_layout_popup.html");
const FORM_CSP = "default-src 'none'; style-src 'nonce-n0nce'; base-uri 'none'; form-action 'none'; img-src data:; script-src 'nonce-n0nce'; connect-src 'self'; frame-ancestors *";
const SITE_CSP = "default-src 'none'; script-src https://forms.test; frame-src https://forms.test; style-src 'self'; base-uri 'none'; require-trusted-types-for 'script'";
// Rules of a website that would break a button of ours, if they reached it.
const HOSTILE = `*{box-sizing:content-box!important;color:red!important;background:yellow!important;font:40px cursive!important;margin:30px!important;padding:60px!important;transform:rotate(3deg)!important;visibility:hidden!important;text-transform:uppercase!important}
button,dialog,iframe,form-popup,form-tab{display:none!important;opacity:0!important;width:3px!important}html,body{visibility:visible!important;margin:0!important;padding:0!important;transform:none!important}`;

const line = (token: string, show: string, more = "") => `<script src="https://forms.test/f/embed.js" data-form="${token}" data-show="${show}" ${more} async></script>`;

async function website(page: Page, lines: string, { css = "", tall = true } = {}) {
  const errors: string[] = [];
  const asked: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (/Content Security Policy|Trusted/i.test(m.text())) errors.push(m.text()); });
  await page.route("https://shop.test/**", (route) => route.request().url().endsWith(".css")
    ? route.fulfill({ contentType: "text/css", body: `main{height:${tall ? 4000 : 10}px}${css}` })
    : route.fulfill({ contentType: "text/html", headers: { "Content-Security-Policy": SITE_CSP }, body: `<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width"><link rel="stylesheet" href="/site.css"></head><body><main><h1>Our shop</h1>${lines}<p>More words</p></main></body></html>` }));
  await page.route("https://forms.test/**", (route) => {
    const url = new URL(route.request().url());
    asked.push(route.request().method() + " " + url.pathname + url.search);
    if (url.pathname === "/f/embed.js") return route.fulfill({ contentType: "text/javascript", body: EMBED });
    if (route.request().method() === "POST") return route.fulfill({ json: { ok: true, message: "Thanks" } });
    return route.fulfill({ contentType: "text/html; charset=utf-8", headers: { "Content-Security-Policy": FORM_CSP }, body: FORM });
  });
  await page.goto("https://shop.test/contact");
  return { errors, asked: () => asked.filter((a) => !a.endsWith("embed.js")) };
}
const opener = (page: Page, name = "Ask us") => page.getByRole("button", { name });
const dialog = (page: Page) => page.getByRole("dialog");
const scrolls = async (page: Page) => {
  const before = await page.evaluate(() => scrollY);
  await page.mouse.move(40, 300);
  await page.mouse.wheel(0, 400);
  await page.waitForTimeout(250);
  return (await page.evaluate(() => scrollY)) !== before;
};

for (const show of ["popup", "tab"]) {
  test(`${show}: nothing opens or loads by itself, then a click opens a dialog and Close gives the focus back`, async ({ page }) => {
    const { errors, asked } = await website(page, line("TOKEN_AAAA", show, 'data-title="Ask us"'));
    await expect(opener(page)).toBeVisible();
    await page.waitForTimeout(400);
    expect(asked()).toEqual([]);
    await expect(dialog(page)).toBeHidden();
    expect(await scrolls(page)).toBe(true);
    await page.evaluate(() => scrollTo(0, 0));
    await opener(page).focus();
    await page.keyboard.press("Enter");
    await expect(dialog(page)).toHaveAccessibleName("Ask us");
    await expect(page.getByRole("button", { name: "Close" })).toBeFocused();
    const form = page.frameLocator('iframe[title="Ask us"]');
    await expect(form.getByLabel(/^Email/)).toBeVisible();
    expect(asked()).toHaveLength(1);
    expect(asked()[0]).toContain("embed=1&popup=1");
    await expect.poll(() => scrolls(page)).toBe(false);
    // The page behind is out of reach.
    await page.keyboard.press("Tab");
    await expect(form.getByLabel(/^Name/)).toBeFocused();
    await page.getByRole("button", { name: "Close" }).click();
    await expect(dialog(page)).toBeHidden();
    await expect(opener(page)).toBeFocused();
    await expect.poll(() => scrolls(page)).toBe(true);
    expect(errors).toEqual([]);
  });
}

test("Escape closes it, on the button and inside the form, and the answers stay", async ({ page }) => {
  await website(page, line("TOKEN_AAAA", "popup", 'data-title="Ask us"'));
  await opener(page).click();
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toBeHidden();
  await expect(opener(page)).toBeFocused();
  await opener(page).click();
  const form = page.frameLocator("iframe");
  await form.getByLabel(/^Name/).fill("Ana");
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toBeHidden();
  await expect(opener(page)).toBeFocused();
  await opener(page).click();
  await expect(form.getByLabel(/^Name/)).toHaveValue("Ana");
});

test("an answer goes through, and only the person closes the thank-you", async ({ page }) => {
  const { asked } = await website(page, line("TOKEN_AAAA", "tab", 'data-title="Ask us"'));
  await opener(page).click();
  const form = page.frameLocator("iframe");
  await form.getByLabel(/^Name/).fill("Ana");
  await form.getByLabel(/^Email/).fill("ana@shop.test");
  await form.getByRole("button", { name: "Send" }).click();
  await expect(form.getByText("Thanks")).toBeVisible();
  await page.waitForTimeout(600);
  await expect(dialog(page)).toBeVisible();
  expect(asked().filter((a) => a.startsWith("POST"))).toHaveLength(1);
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toBeHidden();
});

// A single-page website: `#app` holds the line, and a router puts another page there.
for (const show of ["popup", "tab"]) {
  for (const way of ["Back", "a move with no popstate"]) {
    test(`${show} on a single-page website: ${way} while it is open leaves no locked page`, async ({ page }) => {
      await website(page, `<div id="app">${line("TOKEN_AAAA", show, 'data-title="Ask us"')}</div>`);
      await expect(opener(page)).toBeVisible();
      await page.evaluate(() => {
        const go = () => document.getElementById("app")!.replaceChildren("Another page");
        addEventListener("popstate", go);
        history.pushState({}, "", "/two");
        Object.assign(window, { go: () => { history.pushState({}, "", "/three"); go(); } });
      });
      await opener(page).click();
      await expect(dialog(page)).toBeVisible();
      await expect.poll(() => page.evaluate(() => document.documentElement.style.cssText)).toContain("hidden");
      if (way === "Back") await page.goBack();
      else await page.evaluate(() => (window as unknown as { go: () => void }).go());
      await expect(page.getByText("Another page")).toBeAttached();
      // The tab is no part of the block, so a move of the website alone leaves its form open.
      if (show === "tab" && way !== "Back") {
        await expect(dialog(page)).toBeVisible();
        await page.keyboard.press("Escape");
      }
      await expect(dialog(page)).toBeHidden();
      await expect.poll(() => page.evaluate(() => document.documentElement.style.cssText)).toBe("");
      await expect.poll(() => scrolls(page)).toBe(true);
      // The visitor opens a form again, on the same page that the router kept.
      if (show === "tab") {
        await opener(page).click();
        await page.keyboard.press("Escape");
        await expect.poll(() => page.evaluate(() => document.documentElement.style.cssText)).toBe("");
      }
    });
  }
}

test("two forms on one page, each in its own dialog", async ({ page }) => {
  await website(page, line("TOKEN_AAAA", "tab", 'data-title="Ask us"') + line("TOKEN_BBBB", "tab", 'data-title="Book a visit"') + line("TOKEN_CCCC", "popup", 'data-title="Prices"'));
  const [a, b] = await Promise.all(["Ask us", "Book a visit"].map(async (n) => (await opener(page, n).boundingBox())!));
  expect(b.y).toBeGreaterThanOrEqual(a.y + a.height);
  for (const name of ["Book a visit", "Prices", "Ask us"]) {
    await opener(page, name).click();
    await expect(dialog(page)).toHaveAccessibleName(name);
    await page.keyboard.press("Escape");
    await expect(opener(page, name)).toBeFocused();
  }
});

test("the rules of the website do not reach it, and it changes nothing of the website", async ({ page }) => {
  const at = async () => page.locator("h1").evaluate((e) => JSON.stringify([getComputedStyle(e).fontSize, e.getBoundingClientRect().y]));
  const { errors } = await website(page, "<div></div>", { css: HOSTILE });
  const alone = await at();
  await page.unrouteAll();
  await website(page, "<div></div>" + line("TOKEN_AAAA", "popup", 'data-title="Ask us" data-color="#8a3b1f" data-ink="#ffffff"') + line("TOKEN_BBBB", "tab", 'data-title="Prices"'), { css: HOSTILE });
  await expect(opener(page)).toBeVisible();
  expect(await at()).toBe(alone);
  for (const name of ["Ask us", "Prices"]) {
    const look = await opener(page, name).evaluate((b) => { const c = getComputedStyle(b); return [c.fontSize, c.color, c.textTransform, c.visibility]; });
    expect(look).toEqual(["16px", "rgb(255, 255, 255)", "none", "visible"]);
    const box = (await opener(page, name).boundingBox())!;
    expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44);
    expect(Math.max(box.width, box.height)).toBeLessThan(170);
  }
  await opener(page).click();
  await expect(page.frameLocator('iframe[title="Ask us"]').getByLabel(/^Email/)).toBeVisible();
  expect(errors).toEqual([]);
});

for (const width of [320, 390, 1280]) {
  test(`at ${width} px the dialog fits, and each control is big enough`, async ({ page }) => {
    await page.setViewportSize({ width, height: 500 });
    await website(page, line("TOKEN_AAAA", "popup", 'data-title="Ask us"') + line("TOKEN_BBBB", "tab", 'data-title="A question about our prices"'));
    for (const name of ["Ask us", "A question about our prices"]) {
      const box = (await opener(page, name).boundingBox())!;
      expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44);
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
      expect(box.y + box.height).toBeLessThanOrEqual(500);
    }
    await opener(page).click();
    const form = page.frameLocator('iframe[title="Ask us"]');
    await expect(form.getByLabel(/^Email/)).toBeVisible();
    await page.waitForTimeout(300);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
    const d = (await dialog(page).boundingBox())!;
    expect([d.x, d.y, d.width, d.height]).toEqual([0, 0, await page.evaluate(() => document.documentElement.clientWidth), 500]);
    const f = (await page.locator('iframe[title="Ask us"]').boundingBox())!;
    expect(f.x).toBeGreaterThanOrEqual(0);
    expect(f.x + f.width).toBeLessThanOrEqual(width);
    expect(f.width).toBeLessThanOrEqual(720);
    const x = (await page.getByRole("button", { name: "Close" }).boundingBox())!;
    expect([x.width, x.height]).toEqual([48, 48]);
    // A form that is higher than the screen scrolls, and Close stays.
    await page.setViewportSize({ width, height: 220 });
    expect(await dialog(page).evaluate((e) => { e.scrollTop = 999; return e.scrollTop; })).toBeGreaterThan(20);
    await expect(page.getByRole("button", { name: "Close" })).toBeInViewport({ ratio: 1 });
  });
}
