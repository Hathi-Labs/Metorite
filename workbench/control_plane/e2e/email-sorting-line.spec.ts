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
  job: { phase: string; processed: number; total: number } | null;
  status: Record<string, unknown>;
}

const RULES_JOB = { phase: "processing", processed: 340, total: 900 };

const SINCE = "2026-12-23T10:42:00+00:00";

/** One History row of mail of 2024, which a sweep labelled. */
const OLD_ROW = {
  id: "h-old",
  rule_id: null,
  rule_name: "Cleaner · Receipt",
  subject: "An invoice of 2024",
  from: "billing@contoso.example",
  status: "APPLIED",
  automated: true,
  actions: ["LABEL"],
  created_at: "2026-12-23T10:45:00+00:00",
  received_at: "2024-03-01T09:00:00+00:00",
};

async function open(page: Page, job: World["job"] = RULES_JOB, row = "340 of 900 emails", field = "rules_job"): Promise<World> {
  const world: World = { job, status: { status: "idle" } };
  await installEmailMocks(page, [IDS.text]);
  const json = (route: Route, body: unknown) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  await page.route("**/api/email/accounts", (r) =>
    json(r, [{ ...ACCOUNT, ...(world.job ? { [field]: world.job } : {}) }]),
  );
  await page.route(/.*\/api\/email\/rules\/process-past\/status.*/, (r) => json(r, world.status));
  await page.route(/.*\/api\/email\/cleanup\/status.*/, (r) => json(r, world.status));
  // The plain list does not hold the old mail. The filtered list does.
  await page.route(/.*\/api\/email\/rules\/history\?.*/, (r) =>
    json(r, { history: new URL(r.request().url()).searchParams.get("since") === SINCE ? [OLD_ROW] : [] }),
  );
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
    world.status = { status: "done", processed: 900, total: 900, applied: 312, started_at: SINCE };
    world.job = null;
    const line = page.locator('[data-sort-end="done"]');
    await expect(line).toContainText("Sorted 900 emails. Your rules matched 312.", { timeout: 30_000 });
    await expect(page.locator("[data-sync-row]")).toHaveCount(0);
    await line.getByRole("button", { name: "See what changed" }).click();
    // The History tab, not the Rules tab that AI settings opens on.
    await expect(page.locator("[data-history-since]")).toContainText("Showing the changes since", { timeout: 60_000 });
    await expect(page.getByText("An invoice of 2024")).toBeVisible();
  });

  test("a stopped run draws its line, and the member closes it", async ({ page }) => {
    const world = await open(page);
    world.job = null;
    const line = page.locator('[data-sort-end="stopped"]');
    await expect(line).toContainText("Sorting stopped at 340 of 900.", { timeout: 30_000 });
    await line.getByRole("button", { name: `Dismiss the sorting line, ${ACCOUNT.email_address}` }).click();
    await expect(page.locator("[data-sort-end]")).toHaveCount(0);
  });

  test("a sweep draws its row and its end line, and the link shows its old mail", async ({ page }) => {
    const sweep = { phase: "processing", processed: 120, total: 0 };
    const world = await open(page, sweep, "120 emails labelled", "sweep_job");
    await expect(page.locator(`[data-sync-row="${ACCOUNT.id}"]`)).toContainText("Cleaning up old mail");
    world.status = { status: "done", categorized: 312, failed: 0, no_evidence: 0, started_at: SINCE };
    world.job = null;
    const line = page.locator('[data-sort-end="swept"]');
    await expect(line).toContainText("Cleaning finished. Labelled 312 emails.", { timeout: 30_000 });
    await expect(page.locator("[data-sync-row]")).toHaveCount(0);
    await line.getByRole("button", { name: "See what changed" }).click();
    await expect(page.getByText("An invoice of 2024")).toBeVisible({ timeout: 60_000 });
    await expect(page.locator("[data-history-since]")).toContainText("Showing the changes since");
    await page.getByRole("button", { name: "Show all" }).click();
    await expect(page.getByText("No emails have been processed yet.")).toBeVisible();
    await expect(page.locator("[data-history-since]")).toHaveCount(0);
  });
});
