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
  "No answer came back. The action may still run. Check the result before you do it again.";
/** A link takes only a UUID. */
const A1 = "0f8fad5b-d9cb-469f-a165-70867728950e";
const MEMBER = {
  authenticated: true, email: "asha@example.com", name: "Asha Rao", is_active: true, is_admin: true,
  features: ["approvals"], permissions: ["*"], capabilities: [], roles: ["admin"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};
const row = (id: string, summary: string, minute = 0) => ({
  id, actor: "agent:sales", action: "approval.record", target: "zoho", authority: "suggest",
  disposition: "hold", status: "pending", destructive: false, created_at: `2026-12-24T06:${String(minute).padStart(2, "0")}:00Z`,
  payload: { kind: "crm", summary, args: { Deal: summary } },
});

interface Answer { status: number; body: unknown; claims: boolean; wait?: Promise<void>; others?: number; then?: { status: number; body: unknown } }

async function open(page: Page, answer: Answer, query = "") {
  // Newest first. `others` puts that many newer rows above the first one.
  const queue = [
    ...Array.from({ length: answer.others ?? 0 }, (_, i) => row(`n${i}`, `Deal ${i}`, 59 - i)),
    row(A1, "Create the deal of Asha Traders", 2),
    row("a2", "Send the quote to Kaveri Stores", 1),
  ];
  let reads = 0;
  let presses = 0;
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/me") return route.fulfill({ json: MEMBER });
    if (path === "/api/actions/pending") {
      reads += 1;
      return route.fulfill({ json: queue });
    }
    if (path === `/api/actions/pending/${A1}/approve`) {
      if (answer.claims) queue.splice(queue.findIndex((r) => r.id === A1), 1);
      await answer.wait;
      presses += 1;
      const now = presses > 1 && answer.then ? answer.then : answer;
      return route.fulfill({ status: now.status, json: now.body as object });
    }
    if (path === "/api/agent-questions" || path.startsWith("/api/projects/")) {
      return route.fulfill({ status: 404, json: { detail: "off" } });
    }
    return route.fulfill({ json: {} });
  });
  await page.goto(`/approvals${query}`);
  await expect(page.getByText("Create the deal of Asha Traders").first()).toBeVisible();
  const readAgain = async () => {
    const before = reads;
    await page.getByRole("button", { name: "Refresh" }).click();
    await expect.poll(() => reads).toBeGreaterThan(before);
  };
  /** The server takes the first row out of the queue. */
  const take = () => { queue.splice(queue.findIndex((r) => r.id === A1), 1); };
  return { readAgain, take };
}

const approve = (page: Page) => page.getByRole("button", { name: "Approve & run" }).first().click();
const kept = (page: Page) => page.locator(`[data-approval-kept="${A1}"]`);

test("the words of a crash stay after the next reads, until the person closes them", async ({ page }) => {
  const at = await open(page, {
    status: 200, body: { ok: false, status: "failed", error: STOPPED }, claims: true,
  });
  await approve(page);
  await expect(kept(page)).toContainText(STOPPED);
  await at.readAgain();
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
  // The card shows until the next read lists the row again.
  await expect(kept(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Approve & run" })).toHaveCount(2);
  await expect(page.getByText(NO_ANSWER)).toBeVisible();
});

test("in a long queue the words show where the person pressed", async ({ page }) => {
  const at = await open(page, {
    status: 200, body: { ok: false, status: "failed", error: STOPPED }, claims: true, others: 14,
  });
  await page.getByRole("button", { name: "Approve & run" }).nth(14).click();
  await expect(kept(page)).toContainText(STOPPED);
  await expect(kept(page)).toBeInViewport();
  await expect(kept(page)).toBeFocused();
  await at.readAgain();
  await expect(kept(page)).toBeInViewport();
});

test("a slow action stays on the page while it runs", async ({ page }) => {
  let end = () => {};
  const wait = new Promise<void>((done) => { end = done; });
  const at = await open(page, { status: 200, body: { ok: true }, claims: true, wait });
  await approve(page);
  await at.readAgain();
  await expect(page.getByRole("button", { name: "Applying…" })).toBeVisible();
  end();
  await expect(page.getByText("Create the deal of Asha Traders")).toHaveCount(0);
});

test("the last kept row holds the empty line back, and a link to it says no more", async ({ page }) => {
  await open(page, { status: 200, body: { ok: false, status: "failed", error: STOPPED }, claims: true }, `?action=${A1}`);
  await page.route("**/api/actions/pending", (route) => route.fulfill({ json: [] }));
  await approve(page);
  await expect(kept(page)).toContainText(STOPPED);
  await expect(page.getByRole("button", { name: "Approve & run" })).toHaveCount(0);
  await expect(page.getByText("Nothing awaiting approval.")).toHaveCount(0);
  await expect(page.getByText("no longer waiting for you")).toHaveCount(0);
  await kept(page).getByRole("button", { name: /^Close/ }).click();
  await expect(page.getByText("Nothing awaiting approval.")).toBeVisible();
});

const TAKEN =
  "This action is already decided, or it could not be saved. This request did nothing. Refresh and look again.";

for (const [name, then] of [
  ["did nothing", { status: 200, body: { ok: false, error: TAKEN } }],
  ["was refused", { status: 503, body: { detail: "The database is busy. Try again in a moment." } }],
] as const) {
  test(`the caution of a lost answer stays when the second try ${name}`, async ({ page }) => {
    const at = await open(page, { status: 504, body: {}, claims: false, then });
    await approve(page);
    await expect(kept(page)).toHaveCount(0);
    await expect(page.getByText(NO_ANSWER)).toBeVisible();
    await approve(page);
    await expect(page.getByRole("button", { name: "Applying…" })).toHaveCount(0);
    // The first request takes the row late.
    at.take();
    await at.readAgain();
    await expect(kept(page)).toContainText(NO_ANSWER);
  });
}

test("Close on a failed action brings no buttons back after an old read", async ({ page }) => {
  // The queue still lists the row, as a read that started before the approve does.
  await open(page, { status: 200, body: { ok: false, status: "failed", error: STOPPED }, claims: false });
  await approve(page);
  await expect(kept(page)).toContainText(STOPPED);
  await page.route("**/api/actions/pending", () => new Promise(() => {}));
  await kept(page).getByRole("button", { name: /^Close/ }).click();
  await expect(page.getByText("Create the deal of Asha Traders")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Approve & run" })).toHaveCount(1);
});
