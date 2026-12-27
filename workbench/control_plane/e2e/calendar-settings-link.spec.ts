import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * OB-16b: `/calendar?settings=1` is the Reconnect link of the bell. It opens the settings sheet on
 * each click, also on a Calendar page that is open. Before, it worked once for each visit.
 */

const DEAD = {
  id: "7c9e6679-7425-40de-944b-e07fc1f90ae7", provider: "google", account_email: "asha@example.com",
  status: "needs_reconnect", last_sync_at: null, last_error: null, metorite_calendar: false, entry_count: 0,
  push_tasks: true, calendars: [],
};

async function install(page: Page) {
  const json = (route: Route, body: unknown) => route.fulfill({ status: 200, json: body });
  await page.route("**/api/health", (r) => json(r, { gateway: "up" }));
  await page.route("**/api/calendar/connections", (r) => json(r, {
    enabled: true,
    providers: { google: { available: true }, outlook: { available: true } },
    connections: [DEAD],
    mailbox_offers: [],
  }));
}

const push = (page: Page, href: string) =>
  page.evaluate((h) => {
    (window as unknown as { next: { router: { push: (x: string) => void } } }).next.router.push(h);
  }, href);

test("the Reconnect link opens the sheet again after the member closed it", async ({ page }) => {
  test.setTimeout(300_000);
  await install(page);
  await page.goto("/calendar");
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible({ timeout: 90_000 });
  const sheet = page.getByRole("dialog");
  for (const round of [1, 2, 3]) {
    await push(page, "/calendar?settings=1");
    // A cold dev server compiles the route on the first push, so the wait is long.
    await expect(sheet, `click ${round}`).toBeVisible({ timeout: 60_000 });
    await expect(sheet.getByRole("button", { name: /reconnect/i }).first()).toBeVisible();
    await expect(page).toHaveURL(/\/calendar$/, { timeout: 60_000 });
    await page.keyboard.press("Escape");
    await expect(sheet).toHaveCount(0);
  }
});
