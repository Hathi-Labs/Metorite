import { expect, test, type Page, type Route } from "@playwright/test";

import { ACCOUNT, IDS, installEmailMocks } from "./email-message-fixtures";

/**
 * The run of the rules over older mail, from its row to its end line (WS-17
 * EM-S11, `email_app_master_plan.md` §14.4.6b).
 *
 * vitest here runs in node, so it cannot click. This spec holds the wiring of
 * the page: the watcher, the end line, its close button, and "See what
 * changed" that opens the History of AI settings.
 *
 * EM-S11b: the same row for a sweep of the Email Cleaner.
 */

interface World {
  job: { kind?: string; phase: string; processed: number; total: number } | null;
  status: Record<string, unknown>;
}

const RULES_JOB = { phase: "processing", processed: 340, total: 900 };

async function open(page: Page, job: World["job"] = RULES_JOB, row = "340 of 900 emails"): Promise<World> {
  const world: World = { job, status: { status: "idle" } };
  await installEmailMocks(page, [IDS.text]);
  const json = (route: Route, body: unknown) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  await page.route("**/api/email/accounts", (r) =>
    json(r, [{ ...ACCOUNT, ...(world.job ? { rules_job: world.job } : {}) }]),
  );
  await page.route(/.*\/api\/email\/rules\/process-past\/status.*/, (r) => json(r, world.status));
  await page.route(/.*\/api\/email\/cleanup\/status.*/, (r) => json(r, world.status));
  await page.route(/.*\/api\/email\/rules\?.*/, (r) => json(r, { rules: [] }));
  await page.goto("/email");
  await expect(page.locator(`[data-sync-row="${ACCOUNT.id}"]`)).toContainText(row, {
    timeout: 90_000,
  });
  return world;
}

test.describe("the end of a run of the rules", () => {
  test.describe.configure({ timeout: 150_000 });

  test("a done run draws its line, and the link opens History", async ({ page }) => {
    const world = await open(page);
    world.status = { status: "done", processed: 900, total: 900, applied: 312 };
    world.job = null;
    const line = page.locator('[data-sort-end="done"]');
    await expect(line).toContainText("Sorted 900 emails. Your rules matched 312.", { timeout: 30_000 });
    await expect(page.locator("[data-sync-row]")).toHaveCount(0);
    await line.getByRole("button", { name: "See what changed" }).click();
    // The History tab, not the Rules tab that AI settings opens on.
    await expect(page.getByText("No emails have been processed yet.")).toBeVisible({ timeout: 60_000 });
  });

  test("a stopped run draws its line, and the member closes it", async ({ page }) => {
    const world = await open(page);
    world.job = null;
    const line = page.locator('[data-sort-end="stopped"]');
    await expect(line).toContainText("Sorting stopped at 340 of 900.", { timeout: 30_000 });
    await line.getByRole("button", { name: `Dismiss, ${ACCOUNT.email_address}` }).click();
    await expect(page.locator("[data-sort-end]")).toHaveCount(0);
  });

  test("a sweep draws its row, and then its own end line", async ({ page }) => {
    const sweep = { kind: "sweep", phase: "processing", processed: 120, total: 0 };
    const world = await open(page, sweep, "120 emails labelled");
    await expect(page.locator(`[data-sync-row="${ACCOUNT.id}"]`)).toContainText("Cleaning up old mail");
    world.status = { status: "done", categorized: 312, failed: 0, no_evidence: 0 };
    world.job = null;
    const line = page.locator('[data-sort-end="swept"]');
    await expect(line).toContainText("Cleaning finished. Labelled 312 emails.", { timeout: 30_000 });
    await expect(line.getByRole("button", { name: "See what changed" })).toBeVisible();
    await expect(page.locator("[data-sync-row]")).toHaveCount(0);
  });
});
