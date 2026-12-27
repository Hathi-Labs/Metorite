import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * Send stays on the screen of a phone, also with a long mailbox address.
 *
 * Task 6593. The footer of the New Message window names the sending mailbox
 * beside the buttons. That text could not shrink, so at 390 px a long address
 * pushed Send out of the window, and the window does not scroll sideways.
 *
 * Task 6602. The From row of a member with two mailboxes had the same fault:
 * the dropdown of the sending mailbox ended outside the window. Task 6613: so
 * did the button in the warning below it, and the address in the open list
 * left no room for the name.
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

const SECOND = {
  ...ACCOUNT,
  id: "0f8fad5b-d9cb-469f-a165-70867728950e",
  email_address: "asha.raghunathan.support@contoso.example.com",
  label: "asha.raghunathan.support@contoso.example.com",
};

async function installMocks(page: Page, accounts: unknown[] = [ACCOUNT]) {
  const json = (route: Route, body: unknown) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  // The fallback first: Playwright tries the LAST route first.
  await page.route("**/api/**", (r) => json(r, {}));
  await page.route("**/api/health", (r) => json(r, { gateway: "up" }));
  await page.route("**/api/email/accounts", (r) => json(r, accounts));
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

    test(`the dropdown of the sending mailbox is in the window at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await installMocks(page, [ACCOUNT, SECOND]);
      await page.goto("/email");
      await page.getByRole("button", { name: "Write" }).last().click({ timeout: 60_000 });
      const dropdown = page.getByRole("button", { name: /^Send from/ });
      await expect(dropdown).toBeVisible();
      const box = await dropdown.evaluate((el) => {
        // The window is the nearest box that clips.
        let win = el.parentElement as HTMLElement;
        while (getComputedStyle(win).overflowX === "visible") win = win.parentElement as HTMLElement;
        const own = el.getBoundingClientRect();
        const outer = win.getBoundingClientRect();
        return { left: own.left - outer.left, right: outer.right - own.right, width: own.width };
      });
      expect(box.left).toBeGreaterThanOrEqual(0);
      expect(box.right).toBeGreaterThanOrEqual(0);
      // It still shows a readable part of the label, not only its arrow.
      expect(box.width).toBeGreaterThan(150);

      await dropdown.click();
      await expect(page.getByRole("option").filter({ hasText: SECOND.label })).toBeVisible();
    });

    test(`the warning and the list name each mailbox at ${width} px`, async ({ page }) => {
      const label = "Contoso support";
      await page.setViewportSize({ width, height: 844 });
      await installMocks(page, [
        ACCOUNT,
        { ...SECOND, work_domain: "contoso.example.com" },
        { ...SECOND, id: "6fa459ea-ee8a-4ca4-894e-db77e160355e", display_label: label, label },
      ]);
      await page.goto("/email");
      await page.getByRole("button", { name: "Write" }).last().click({ timeout: 60_000 });
      await page.getByPlaceholder("Email address...").fill("ravi@contoso.example.com");

      // The warning offers the mailbox of that domain, and its button wraps.
      const button = page.getByRole("button", { name: `Send from ${SECOND.label}`, exact: true });
      await expect(button).toBeVisible();
      const over = await button.evaluate((el) => {
        const box = (el.parentElement as HTMLElement).getBoundingClientRect();
        return el.getBoundingClientRect().right - box.right;
      });
      expect(over).toBeLessThanOrEqual(0);

      // The whole name of a mailbox is readable beside a long address.
      await page.getByRole("button", { name: /^Send from/ }).first().click();
      const name = page.getByRole("option").getByText(label, { exact: true });
      await expect(name).toBeVisible();
      expect(await name.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
    });

    test(`the warning text stays readable beside each length of name at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      const home = { ...ACCOUNT, email_address: "asha@example.net", label: "asha@example.net" };
      const work = { ...SECOND, email_address: "sales@contoso.example.com", work_domain: "contoso.example.com" };
      for (const label of ["Work", "Contoso sales", "sales@contoso.example.com", "asha.sales.team@contoso.example.com"]) {
        await page.unrouteAll({ behavior: "ignoreErrors" });
        await installMocks(page, [home, { ...work, display_label: label, label }]);
        await page.goto("/email");
        await page.getByRole("button", { name: "Write" }).last().click({ timeout: 60_000 });
        await page.getByPlaceholder("Email address...").fill("ravi@contoso.example.com");
        const text = page.getByText("You are writing to a contoso.example.com address");
        await expect(text).toBeVisible();
        const box = await text.evaluate((el) => ({ width: el.clientWidth || el.getBoundingClientRect().width,
          over: el.scrollWidth - el.clientWidth }));
        expect(box.width, label).toBeGreaterThan(150);
        expect(box.over, label).toBeLessThanOrEqual(0);

        // No line of the open list is wider than the list.
        await page.getByRole("button", { name: /^Send from/ }).first().click();
        const list = page.getByRole("listbox", { name: "Send from" });
        await expect(list).toBeVisible();
        expect(await list.evaluate((el) => el.scrollWidth - el.clientWidth), label).toBeLessThanOrEqual(0);
      }
    });
  }
});
