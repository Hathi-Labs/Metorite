import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * Task 28: "Keep" in the Email Cleaner says what it did.
 *
 * Keep records a decision and moves no mail, so members read the button as
 * broken. The toast says what the decision means for the mail.
 *
 *   1. Keep on a selection sends APPROVED for each sender, and one toast
 *      counts them.
 *   2. Keep on one row names the sender.
 *   3. A Keep that fails shows the error, and no toast says "Kept".
 *   4. Auto-archive keeps its own words, and "Resubscribe" after it never says
 *      that the mail stays in the Inbox: the old mail is in Archive.
 *
 * With `E2E_KEEP_SHOTS` set to a folder, the spec saves captures there: light
 * and dark, at 1440 and at 390 px.
 */

const SHOTS = process.env.E2E_KEEP_SHOTS;
const BOX = {
  id: "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  provider: "microsoft",
  email_address: "me@example.com",
  label: "Work",
  unread_count: 0,
  sync_enabled: true,
  sync_status: "idle",
  initial_sync_done: true,
};

const sender = (name: string, email: string, count: number) => ({
  email, name, count, in_folder: count, unread: 2, archived: 0, read_rate: 0.6,
  last_received: "2026-10-08T09:00:00Z", unsubscribe_link: null,
  status: "UNHANDLED", filter_active: false, category: null, categories: [],
});
const SENDERS = [
  sender("Contoso News", "news@contoso.test", 24),
  sender("Fabrikam Offers", "offers@fabrikam.test", 18),
  sender("Northwind Updates", "updates@northwind.test", 9),
];

async function openCleaner(page: Page, saveStatus = 200, phone = false) {
  const json = (route: Route, body: unknown, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  const saves: { email: string; status: string }[] = [];
  // The fallback first: Playwright tries the LAST route first.
  await page.route("**/api/**", (r) => json(r, {}));
  await page.route("**/api/health", (r) => json(r, { gateway: "up" }));
  await page.route("**/api/email/accounts", (r) => json(r, [BOX]));
  await page.route(/.*\/api\/email\/accounts\/[^/]+\/(folders|labels).*/, (r) => json(r, []));
  await page.route(/.*\/api\/email\/messages\/facets.*/, (r) =>
    json(r, { folder: "inbox", total: 0, unread: 0, labels: {} }));
  await page.route(/.*\/api\/email\/(messages|search)\?.*/, (r) =>
    json(r, { emails: [], total: 0, page: 1, page_size: 50 }));
  await page.route(/.*\/api\/email\/senders\?.*/, (r) =>
    json(r, { senders: SENDERS, total: SENDERS.length }));
  await page.route("**/api/email/newsletters", (r) => {
    saves.push(JSON.parse(r.request().postData() ?? "{}"));
    return json(r, saveStatus === 200 ? { ok: true } : { detail: "The mailbox did not answer" }, saveStatus);
  });
  await page.goto("/email");
  // A phone opens the automation list from the bar at the foot of the page.
  if (phone) {
    await page.getByRole("button", { name: "Automation" }).click({ timeout: 60_000 });
  }
  const entry = page.getByRole("button", { name: "Email Cleaner" }).locator("visible=true").first();
  await expect(entry).toBeVisible({ timeout: 60_000 });
  await entry.click();
  await expect(page.getByText("Contoso News").first()).toBeVisible({ timeout: 30_000 });
  return saves;
}

test.describe("Keep in the Email Cleaner", () => {
  // The first visit compiles the page on a cold `next dev`.
  test.describe.configure({ timeout: 120_000 });

  test("Keep on a selection counts the senders in one toast", async ({ page }) => {
    const saves = await openCleaner(page);
    await page.getByTitle("Select all").click();
    await page.getByTitle("Keep — approve", { exact: true }).click();
    await expect(page.getByText("Kept 3 senders: their mail stays in your Inbox")).toHaveCount(1);
    expect(saves.map((s) => s.status)).toEqual(["APPROVED", "APPROVED", "APPROVED"]);
  });

  test("Keep on one row names the sender", async ({ page }) => {
    const saves = await openCleaner(page);
    await page.getByTitle("Keep — approve this sender").first().click();
    await expect(page.getByText("Kept Contoso News: their mail stays in your Inbox")).toBeVisible();
    expect(saves).toHaveLength(1);
  });

  test("a Keep that fails says so, and never says Kept", async ({ page }) => {
    await openCleaner(page, 500);
    await page.getByTitle("Keep — approve this sender").first().click();
    await expect(page.locator(".text-destructive.bg-destructive\\/10")).toBeVisible();
    await expect(page.getByText(/^Kept /)).toHaveCount(0);
  });

  test("Auto-archive keeps its words, and Resubscribe speaks of new mail only", async ({ page }) => {
    await openCleaner(page);
    await page.getByRole("checkbox").nth(1).click();
    await page.getByTitle("Auto-archive future mail (provider filter)").click();
    await expect(page.getByText("Auto-archiving 1 sender.")).toBeVisible();
    await page.getByTitle("Auto-archive future mail from this sender").first().click();
    await expect(page.getByText(/^Auto-archiving future mail from .+\.$/)).toBeVisible();
    await page.getByRole("button", { name: "Resubscribe" }).first().click();
    await expect(page.getByText(/^Kept .+: their new mail is no longer archived$/)).toBeVisible();
    await expect(page.getByText(/stays in your Inbox$/)).toHaveCount(0);
  });

  test("captures", async ({ page }) => {
    test.skip(!SHOTS, "Set E2E_KEEP_SHOTS to a folder to save the captures.");
    for (const theme of ["dark", "light"]) {
      for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: 844 });
        await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
        await openCleaner(page, 200, width === 390);
        await page.getByTitle("Select all").click();
        if (width === 390) {
          await page.getByRole("button", { name: "Actions" }).first().click();
          await page.getByText("Keep", { exact: true }).last().click();
        } else {
          await page.getByTitle("Keep — approve", { exact: true }).click();
        }
        await expect(page.getByText(/^Kept 3 senders/)).toBeVisible();
        await page.waitForTimeout(400); // the entrance of the toast
        await page.screenshot({ path: `${SHOTS}/keep-${theme}-${width}.png` });
      }
    }
  });
});
