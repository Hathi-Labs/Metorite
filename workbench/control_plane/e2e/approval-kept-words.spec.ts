import { expect, test, type Page } from "@playwright/test";

/**
 * Task 6736: the words of an action that ended badly stay on /approvals
 * (`project-docs/specs/waiting_on_me.md` §8, AP-BUG-4).
 *
 * The queue is a stub. An approve takes its row out of the queue, as the server
 * does, so the next read of the page no longer lists it.
 *
 *     npx playwright test e2e/approval-kept-words.spec.ts --project=chromium
 */

const STOPPED =
  "This action stopped with an error. It may have run. Check the result before you do it again.";
const NO_ANSWER =
  "No answer came back in time. The action may still run. Check the result before you do it again.";
const MEMBER = {
  authenticated: true, email: "asha@example.com", name: "Asha Rao", is_active: true, is_admin: true,
  features: ["approvals"], permissions: ["*"], capabilities: [], roles: ["admin"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};
const row = (id: string, summary: string) => ({
  id, actor: "agent:sales", action: "approval.record", target: "zoho", authority: "suggest",
  disposition: "hold", status: "pending", destructive: false, created_at: "2026-12-24T06:00:00Z",
  payload: { kind: "crm", summary, args: { Deal: summary } },
});

interface Answer { status: number; body: unknown; claims: boolean }

async function open(page: Page, answer: Answer) {
  const queue = [row("a1", "Create the deal of Asha Traders"), row("a2", "Send the quote to Kaveri Stores")];
  let reads = 0;
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/me") return route.fulfill({ json: MEMBER });
    if (path === "/api/actions/pending") {
      reads += 1;
      return route.fulfill({ json: queue });
    }
    if (path === "/api/actions/pending/a1/approve") {
      if (answer.claims) queue.splice(0, 1);
      return route.fulfill({ status: answer.status, json: answer.body as object });
    }
    if (path === "/api/agent-questions" || path.startsWith("/api/projects/")) {
      return route.fulfill({ status: 404, json: { detail: "off" } });
    }
    return route.fulfill({ json: {} });
  });
  await page.goto("/approvals");
  await expect(page.getByText("Create the deal of Asha Traders").first()).toBeVisible();
  return { reads: () => reads };
}

const approve = (page: Page) => page.getByRole("button", { name: "Approve & run" }).first().click();
const kept = (page: Page) => page.locator('[data-approval-kept="a1"]');

test("the words of a crash stay after the next reads, until the person closes them", async ({ page }) => {
  const at = await open(page, {
    status: 200, body: { ok: false, status: "failed", error: STOPPED }, claims: true,
  });
  await approve(page);
  await expect(kept(page)).toContainText(STOPPED);
  const before = at.reads();
  await page.getByRole("button", { name: "Refresh" }).click();
  await expect.poll(at.reads).toBeGreaterThan(before);
  await expect(kept(page)).toContainText(STOPPED);
  // The kept row has no way to run the action again. The other row does.
  await expect(kept(page).getByRole("button")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Approve & run" })).toHaveCount(1);

  await kept(page).getByRole("button", { name: /^Close/ }).click();
  await expect(kept(page)).toHaveCount(0);
  await expect(page.getByText(STOPPED)).toHaveCount(0);
});

test("a time-out says that the action may still run", async ({ page }) => {
  await open(page, { status: 504, body: {}, claims: true });
  await approve(page);
  await expect(kept(page)).toContainText(NO_ANSWER);
});

test("a row that still waits keeps its buttons, and shows the words", async ({ page }) => {
  await open(page, { status: 504, body: {}, claims: false });
  await approve(page);
  await expect(page.getByText(NO_ANSWER)).toBeVisible();
  await expect(kept(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Approve & run" })).toHaveCount(2);
});
