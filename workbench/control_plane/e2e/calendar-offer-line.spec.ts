import { expect, test, type Page, type Route } from "@playwright/test";

import { CONTEXTS } from "./visual/harness";

/**
 * CE-10h (task 5908, owner 2026-12-10): the calendar sync cards leave the
 * mail sidebar. Three mailboxes that can sync their calendar draw ONE line,
 * "Sync your calendars · Later". Later is saved on the server (the member
 * pref `calendar_offer_later`), so it holds after a reload. A mailbox that
 * the member connects after a Later shows the line again. The mailbox menu
 * keeps "Sync its calendar…", also after Later.
 *
 * `CAPTURE_DIR=<dir>` also writes the captures of the line in the five
 * contexts of `visual/harness.ts`.
 */

const acct = (id: string, provider: string, email: string, label: string) => ({
  id, provider, email_address: email, label, avatar_color: "#6366f1",
  unread_count: 0, sync_enabled: true, sync_status: "idle",
});
const ACCOUNTS = [
  acct("a1", "gmail", "ada@example.com", "Personal"),
  acct("a2", "microsoft", "bo@contoso.com", "Work"),
  acct("a3", "microsoft", "cy@contoso.com", "Sales"),
];
const offer = (provider: string, address: string) => ({ provider, address });
const THREE = [offer("google", "ada@example.com"), offer("outlook", "bo@contoso.com"), offer("outlook", "cy@contoso.com")];
const FOLDERS = [{ provider_folder_id: "inbox", name: "Inbox", type: "system", message_count: 3, unread_count: 0 }];

interface Server { offers: { provider: string; address: string }[]; prefs: Record<string, unknown>; puts: unknown[] }

async function install(page: Page, server: Server) {
  const json = (route: Route, body: unknown) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  await page.route("**/api/health", (r) => json(r, { gateway: "up" }));
  await page.route("**/api/email/accounts", (r) => json(r, ACCOUNTS));
  await page.route(/.*\/api\/email\/accounts\/[^/]+\/folders.*/, (r) => json(r, FOLDERS));
  await page.route(/.*\/api\/email\/accounts\/[^/]+\/labels.*/, (r) => json(r, []));
  await page.route(/.*\/api\/email\/messages\/facets.*/, (r) => json(r, { folder: "inbox", total: 0, unread: 0, labels: {} }));
  await page.route(/.*\/api\/email\/(messages|search)\?.*/, (r) => json(r, { emails: [], total: 0, page: 1, page_size: 50 }));
  await page.route("**/api/calendar/connections", (r) => json(r, {
    enabled: true,
    providers: { google: { available: true }, outlook: { available: true } },
    connections: [],
    mailbox_offers: server.offers,
  }));
  // The member's prefs: the server holds them, so a reload reads them again.
  await page.route("**/api/shell/feed/prefs", async (r) => {
    if (r.request().method() === "PUT") {
      const body = r.request().postDataJSON() as { key: string; value: unknown };
      server.puts.push(body);
      server.prefs = { ...server.prefs, [body.key]: body.value };
    }
    return json(r, server.prefs);
  });
}

const line = (page: Page) => page.locator("[data-calendar-offer-line]");

test.describe("the calendar offer line in the mail sidebar (CE-10h)", () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  test.describe.configure({ timeout: 120_000 });

  test("three offers draw one line, Later holds after a reload, a new mailbox shows it again", async ({ page }) => {
    const server: Server = { offers: THREE, prefs: {}, puts: [] };
    await install(page, server);
    await page.goto("/email");
    await expect(line(page)).toHaveCount(1, { timeout: 60_000 });
    await expect(line(page)).toHaveAttribute("data-calendar-offer-line", "3");
    await expect(line(page)).toContainText("Sync your calendars");
    // The sidebar shows all of the words, with no "…".
    expect(await line(page).locator(".truncate").evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    // No card for each mailbox.
    await expect(page.getByText("Also sync its calendar?")).toHaveCount(0);
    await expect(line(page).getByRole("link", { name: "Sync your calendars" })).toHaveAttribute("href", "/calendar?settings=1");

    const out = process.env.CAPTURE_DIR;
    if (out) {
      const side = page.locator("[data-calendar-offer-line]").locator("xpath=ancestor::*[self::aside or self::nav][1]");
      for (const ctx of CONTEXTS) {
        await page.setViewportSize({ width: ctx.width, height: ctx.height });
        if (ctx.apply) await ctx.apply(page);
        await page.waitForTimeout(400);
        const target = (await side.count()) && (await side.first().isVisible()) ? side.first() : page;
        await target.screenshot({ path: `${out}/line-${ctx.name}.png` });
        if (ctx.undo) await ctx.undo(page);
      }
      await page.setViewportSize({ width: 1440, height: 900 });
    }

    // The mailbox menu keeps the item.
    await page.getByRole("button", { name: "Account menu for bo@contoso.com" }).click();
    await expect(page.getByRole("menuitem", { name: "Sync its calendar…" })).toBeVisible();
    await page.keyboard.press("Escape");

    await line(page).getByRole("button", { name: /^Later/ }).click();
    await expect(line(page)).toHaveCount(0);
    await expect.poll(() => server.puts.length).toBe(1);
    expect(server.puts[0]).toEqual({
      key: "calendar_offer_later",
      value: ["google:ada@example.com", "outlook:bo@contoso.com", "outlook:cy@contoso.com"],
    });

    // A reload (or a second browser) reads the server: the line stays away.
    await page.reload();
    await expect(page.getByRole("button", { name: "Account menu for bo@contoso.com" })).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(1500);
    await expect(line(page)).toHaveCount(0);
    // The menu ignores Later.
    await page.getByRole("button", { name: "Account menu for bo@contoso.com" }).click();
    await expect(page.getByRole("menuitem", { name: "Sync its calendar…" })).toBeVisible();
    await page.keyboard.press("Escape");

    // A mailbox connected after the Later shows the line again, for it alone.
    server.offers = [...THREE, offer("google", "di@example.com")];
    await page.reload();
    await expect(line(page)).toHaveCount(1, { timeout: 60_000 });
    await expect(line(page)).toHaveAttribute("data-calendar-offer-line", "1");
    await expect(line(page)).toContainText("Sync your calendar");
  });

  test("Later keeps a stored key that this tab did not read, and a failed read wipes nothing", async ({ page }) => {
    // Mutation: `putOff` writes with no read first -> both parts go red.
    const stored = "google:ada@example.com";
    const server: Server = { offers: THREE, prefs: { calendar_offer_later: [stored] }, puts: [] };
    await install(page, server);
    // Google cannot connect now, so this tab's line does not stand for the stored mailbox.
    await page.route("**/api/calendar/connections", (r) => r.fulfill({
      status: 200, contentType: "application/json",
      body: JSON.stringify({
        enabled: true, providers: { google: { available: false }, outlook: { available: true } },
        connections: [], mailbox_offers: server.offers,
      }),
    }));
    // Only the read fails. A save with no read first reaches the server.
    let down = true;
    await page.route("**/api/shell/feed/prefs", (r) =>
      down && r.request().method() === "GET"
        ? r.fulfill({ status: 503, contentType: "application/json", body: "{}" })
        : r.fallback());
    await page.goto("/email");
    await expect(line(page)).toHaveAttribute("data-calendar-offer-line", "2", { timeout: 60_000 });
    // The read fails: nothing is saved, the member reads why, and the line comes back.
    await line(page).getByRole("button", { name: /^Later/ }).click();
    await expect(page.getByText("That was not saved. Try again.").first()).toBeVisible();
    await expect(line(page)).toHaveCount(1);
    expect(server.puts).toEqual([]);
    // The read works again: the save keeps the key that this tab never saw.
    down = false;
    await line(page).getByRole("button", { name: /^Later/ }).click();
    await expect.poll(() => server.puts.length).toBe(1);
    expect((server.puts[0] as { value: string[] }).value)
      .toEqual([stored, "outlook:bo@contoso.com", "outlook:cy@contoso.com"]);
    await expect(line(page)).toHaveCount(0);
  });

  test("a connect that fails from the mailbox menu says so", async ({ page }) => {
    await install(page, { offers: THREE, prefs: {}, puts: [] });
    await page.route("**/api/calendar/connections/outlook/connect", (r) =>
      r.fulfill({ status: 500, contentType: "application/json", body: "{}" }));
    await page.goto("/email");
    await page.getByRole("button", { name: "Account menu for bo@contoso.com" }).click({ timeout: 60_000 });
    await page.getByRole("menuitem", { name: "Sync its calendar…" }).click();
    await expect(page.locator("[data-toast], [role=alert], [role=status], [role=dialog], [role=alertdialog]").filter({ hasText: /did not work|try again/i }).first()).toBeVisible();
  });

  test("the Calendar page says it in its line of notices, and Later puts it off", async ({ page }) => {
    const server: Server = { offers: THREE, prefs: {}, puts: [] };
    await install(page, server);
    await page.goto("/calendar");
    const notice = page.getByText("Sync your calendars with Calendar.");
    const more = page.getByRole("button", { name: /^[0-9] more$/ });
    await expect(notice.or(more).first()).toBeVisible({ timeout: 90_000 });
    if (await more.isVisible()) await more.click();
    await expect(notice).toBeVisible();
    await page.getByRole("button", { name: "Later", exact: true }).click();
    await expect.poll(() => server.puts.length).toBe(1);
    await expect(notice).toHaveCount(0);
  });

  test("a member with no offer sees nothing", async ({ page }) => {
    await install(page, { offers: [], prefs: {}, puts: [] });
    await page.goto("/email");
    await expect(page.getByRole("button", { name: "Account menu for bo@contoso.com" })).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(1500);
    await expect(line(page)).toHaveCount(0);
  });
});
