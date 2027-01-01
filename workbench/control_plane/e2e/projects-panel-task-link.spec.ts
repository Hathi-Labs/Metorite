import { expect, test, type Page } from "@playwright/test";
import { openAllRows } from "./railOpen";

/**
 * A task link inside the task panel keeps the way back (task 7023).
 *
 * A `#3` pill and a written `/projects?task=` link in the description push the
 * task that the reader leaves, as a subtask row does. A link that opens the
 * page from outside starts with no Back arrow.
 *
 *     npx playwright test e2e/projects-panel-task-link.spec.ts --project=chromium
 *
 * Mutations, each one red: remove `onTaskLink` from `page.tsx`, or the
 * `shouldIntercept` test from the handler in `TaskPanel.tsx`.
 */

const PROJECT = { id: "p2", name: "Bootloader", parent_project_id: "p1", kind: "project", children: [] };
const TREE = [{ id: "p1", name: "Firmware", parent_project_id: null, kind: "project", children: [PROJECT] }];
const STATUSES = [
  { id: "s2", project_id: "p2", name: "To do", color: "blue", position: 20, category: "todo", is_default: true },
];
const task = (n: number, title: string, description = "") => ({
  id: `t${n}`,
  project_id: "p2",
  root_project_id: "p1",
  task_number: n,
  status_id: "s2",
  title,
  description,
  tags: [],
  assignees: [],
  custom_fields: {},
  subtasks: { done: 0, total: 0 },
  blocked_by_count: 0,
});
const TASKS = [
  task(2, "The first task", "It waits for #3 and for [the written link](/projects?task=t4)."),
  task(3, "The task of the pill"),
  task(4, "The task of the written link"),
];
const EMPTY = { rows: [], items: [], total: 0, links: [], subtasks: [], children: [], buckets: [] };

async function stub(page: Page) {
  await page.context().route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const json = (body: object) => route.fulfill({ json: body });
    if (path.includes("auth/me"))
      return json({ email: "you@example.com", name: "You", features: ["projects", "tasks"], is_admin: false });
    if (path.includes("projects/tree")) return json({ rows: TREE, total: 1 });
    if (path.includes("nodes/p2/statuses")) return json({ rows: STATUSES, total: 1 });
    if (path.includes("search/refs"))
      return json({
        rows: [{ id: "t3", task_number: 3, title: TASKS[1].title, status_name: "To do", category: "todo", archived: false }],
      });
    const one = /\/projects\/tasks\/(t\d)$/.exec(path);
    if (one) return json(TASKS.find((t) => t.id === one[1])!);
    if (/\/projects\/tasks$/.test(path)) return json({ rows: TASKS, total: TASKS.length });
    return json(EMPTY);
  });
}

test("a task link inside the panel keeps the Back arrow", async ({ page }) => {
  test.setTimeout(150_000);
  await stub(page);
  await page.goto("/projects");
  await expect(page.locator("[data-rail-row]").first()).toBeVisible({ timeout: 90_000 });
  await openAllRows(page);
  await page.locator("[data-rail-row]").filter({ hasText: "Bootloader" }).last().click();
  await page.getByText("The first task", { exact: true }).first().click();

  const card = (title: string) => page.getByRole("heading", { name: title });
  const back = page.getByRole("button", { name: /^Back to #/ });
  await expect(card("The first task")).toBeVisible();
  await expect(back).toHaveCount(0);

  const pill = page.locator('aside a[href="/projects?task=t3"]').first();
  const link = page.locator('aside a[href="/projects?task=t4"]').first();

  await pill.click();
  await expect(card("The task of the pill")).toBeVisible();
  await expect(back).toHaveAccessibleName("Back to #2 The first task");
  await back.click();
  await expect(card("The first task")).toBeVisible();
  await expect(back).toHaveCount(0);

  await link.click();
  await expect(card("The task of the written link")).toBeVisible();
  await expect(back).toHaveAccessibleName("Back to #2 The first task");
  await back.click();
  await expect(card("The first task")).toBeVisible();

  // From the keyboard too.
  await pill.focus();
  await page.keyboard.press("Enter");
  await expect(card("The task of the pill")).toBeVisible();
  await expect(back).toBeVisible();
  await back.click();

  // A modified click is a new tab, and the panel stays.
  const opened = page.context().waitForEvent("page");
  await pill.click({ modifiers: ["ControlOrMeta"] });
  const tab = await opened;
  await expect(card("The first task")).toBeVisible();

  // That tab came by a link from outside the panel: no way back.
  await expect(tab.getByRole("heading", { name: "The task of the pill" })).toBeVisible({ timeout: 60_000 });
  await expect(tab.getByRole("button", { name: /^Back to #/ })).toHaveCount(0);
});
