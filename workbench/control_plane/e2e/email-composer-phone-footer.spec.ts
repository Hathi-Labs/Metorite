import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * Send stays on the screen of a phone, also with a long mailbox address.
 *
 * Task 6593. The footer of the New Message window names the sending mailbox
 * beside the buttons. That text could not shrink, so at 390 px a long address
 * pushed Send out of the window, and the window does not scroll sideways.
 */

const ACCOUNT = {
  id: "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  provider: "gmail",
  email_address: "asha.raghunathan.sales@contoso.example.com",
  label: "asha.raghunathan.sales@contoso.example.com",
  unread_count: 0,
  sync_enabled: true,
  sync_status: "idle",
  initial_sync_done: true,
};

async function installMocks(page: Page) {
  const json = (route: Route, body: unknown) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  // The fallback first: Playwright tries the LAST route first.
  await page.route("**/api/**", (r) => json(r, {}));
  await page.route("**/api/health", (r) => json(r, { gateway: "up" }));
  await page.route("**/api/email/accounts", (r) => json(r, [ACCOUNT]));
  await page.route(/.*\/api\/email\/accounts\/[^/]+\/folders.*/, (r) =>
    json(r, [{ provider_folder_id: "inbox", name: "Inbox", type: "system", message_count: 0, unread_count: 0 }]));
  await page.route(/.*\/api\/email\/accounts\/[^/]+\/labels.*/, (r) => json(r, []));
  await page.route(/.*\/api\/email\/messages\/facets.*/, (r) =>
    json(r, { folder: "inbox", total: 0, unread: 0, labels: {} }));
  await page.route(/.*\/api\/email\/(messages|search)\?.*/, (r) =>
    json(r, { emails: [], total: 0, page: 1, page_size: 50 }));
  await page.route(/.*\/api\/email\/contacts\/suggest.*/, (r) => json(r, []));
}

test.describe("The footer of the New Message window", () => {
  // The first visit compiles the page on a cold `next dev`.
  test.describe.configure({ timeout: 120_000 });

  for (const width of [390, 320]) {
    test(`each button is on the screen at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await installMocks(page);
      await page.goto("/email");
      await page.getByRole("button", { name: "Write" }).last().click({ timeout: 60_000 });
      const footer = page.getByText(`From ${ACCOUNT.label}`).locator("xpath=../..");
      await expect(footer).toBeVisible();

      const buttons = footer.getByRole("button");
      await expect(buttons.filter({ hasText: "Send" })).toBeVisible();
      await expect(buttons.filter({ hasText: "Discard" })).toBeVisible();
      for (const box of await buttons.evaluateAll((els) =>
        els.map((el) => ({ name: el.textContent, ...el.getBoundingClientRect().toJSON() })))) {
        expect(box.left, `${box.name} left`).toBeGreaterThanOrEqual(0);
        expect(box.right, `${box.name} right`).toBeLessThanOrEqual(width);
      }
      // The window clips its overflow, so a footer that is wider hides a button.
      expect(await footer.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
    });
  }
});
