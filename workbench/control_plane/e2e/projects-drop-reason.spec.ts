import { expect, test, type Page } from "@playwright/test";
import { openAllRows } from "./railOpen";

/**
 * A drag on a project board, after the drop (task 6789).
 *
 * 1. A drop whose save fails gives its reason on the page. The reload after
 *    the failure used to clear the words before they drew.
 * 2. An Undo of a drag reads the board and the calendar on screen. It used to
 *    read only the hidden board.
 *
 *     npx playwright test e2e/projects-drop-reason.spec.ts --project=ci
 */

const lane = (id: string, name: string, category: string, position: number) => ({
  id, project_id: "p2", name, color: "gray", position, category, is_default: id === "s2",
});
const LANES = [lane("s2", "To do", "todo", 20), lane("s3", "Doing", "in_progress", 30)];

const TREE = [
  {
    id: "p1", name: "Firmware", parent_project_id: null, kind: "project",
    children: [{ id: "p2", name: "Bootloader", parent_project_id: "p1", kind: "project", children: [] }],
  },
];

const REASON = "Only an editor of this project can move a task.";
const EMPTY = { rows: [], items: [], total: 0, links: [], subtasks: [], children: [], buckets: [] };

/** The app with one card in To do. `refuse` makes each task write fail. */
async function open(page: Page, refuse: boolean) {
  const reads = { board: 0, month: 0 };
  const patches: unknown[] = [];
  let status = "s2";
  const task = () => ({
    id: "t1", task_number: 1, title: "Check the boot order", project_id: "p2", root_project_id: "p1",
    status_id: status, due_at: null, tags: [], assignees: [], custom_fields: {},
    subtasks: { done: 0, total: 0 }, blocked_by_count: 0, updated_at: "2026-12-01T09:00:00Z",
  });
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^\/api\//, "");
    if (request.method() === "PATCH" && path === "projects/tasks/t1") {
      if (refuse) return route.fulfill({ status: 403, json: { detail: REASON } });
      const body = request.postDataJSON();
      patches.push(body);
      status = body.status_id ?? status;
      return route.fulfill({ json: task() });
    }
    if (request.method() !== "GET") return route.fulfill({ json: {} });
    if (path === "projects/tasks/t1") return route.fulfill({ json: task() });
    if (path === "projects/tasks") {
      reads.board += 1;
      return route.fulfill({ json: { rows: [task()], total: 1 } });
    }
    if (path.startsWith("projects/calendar")) {
      reads.month += 1;
      return route.fulfill({ json: { rows: [], links: [], undated: 0, unscheduled: [], truncated: false } });
    }
    if (path.includes("nodes/p2/statuses")) return route.fulfill({ json: { rows: LANES, total: 2 } });
    if (path.includes("projects/tree")) return route.fulfill({ json: { rows: TREE, total: 1 } });
    if (path.includes("auth/me")) {
      return route.fulfill({ json: { email: "you@example.com", name: "You" } });
    }
    return route.fulfill({ json: EMPTY });
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/projects");
  await openAllRows(page);
  await page.getByText("Bootloader", { exact: true }).first().click();
  await expect(card(page, "To do")).toBeVisible({ timeout: 30_000 });
  return { reads, patches };
}

const card = (page: Page, name: string) =>
  page.getByRole("group", { name }).getByText("Check the boot order", { exact: true });

const drag = (page: Page) => card(page, "To do").dragTo(page.getByRole("group", { name: "Doing" }));

test("a drop that the server refuses says why, and the words stay", async ({ page }) => {
  test.setTimeout(120_000);
  await open(page, true);
  const refused = page.waitForResponse((r) => r.request().method() === "PATCH" && r.status() === 403);
  await drag(page);
  await refused;
  // The reload puts the card back. It can come from the page cache, with no
  // request, so the card is the sign that it ran.
  await expect(card(page, "To do")).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(500);
  await expect(page.getByText(REASON)).toBeVisible();
  if (process.env.CAPTURE_DIR) {
    await page.screenshot({ path: `${process.env.CAPTURE_DIR}/refused-light.png` });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${process.env.CAPTURE_DIR}/refused-390.png` });
  }
});

test("an Undo on the calendar reads the calendar and the board", async ({ page }) => {
  test.setTimeout(120_000);
  const { reads, patches } = await open(page, false);
  await drag(page);
  await expect(card(page, "Doing")).toBeVisible({ timeout: 15_000 });
  await page.getByRole("tab", { name: "Calendar" }).or(page.getByRole("button", { name: "Calendar", exact: true })).first().click();
  await expect.poll(() => reads.month, { timeout: 15_000 }).toBeGreaterThan(0);
  await page.waitForTimeout(500);
  const before = { ...reads };
  await page.keyboard.press("Control+z");
  await expect.poll(() => patches.length, { timeout: 15_000 }).toBe(2);
  await expect.poll(() => reads.month, { timeout: 15_000 }).toBeGreaterThan(before.month);
  await expect.poll(() => reads.board, { timeout: 15_000 }).toBeGreaterThan(before.board);
  // Back on the board, the card is in the lane it came from.
  await page.getByRole("tab", { name: "Board" }).or(page.getByRole("button", { name: "Board", exact: true })).first().click();
  await expect(card(page, "To do")).toBeVisible({ timeout: 15_000 });
});
