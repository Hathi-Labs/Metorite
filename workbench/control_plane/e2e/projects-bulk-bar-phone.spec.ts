import { expect, test } from "@playwright/test";
import { openAllRows } from "./railOpen";

/**
 * Each button of the bulk bar is reachable on a phone (task 7501).
 *
 * The last group of the bar (Apply, Merge, Archive, Restore, Delete, Clear) is
 * wider than 390 px. With no wrap the page cut it at the right edge. At a wide
 * screen the group stays on one line, at the right edge of the bar.
 *
 *     npx playwright test e2e/projects-bulk-bar-phone.spec.ts --project=chromium
 *
 * Mutations, each one red: remove `flex-wrap` from the last group of
 * `BulkBar.tsx`, or from a pair of fields. Remove `overflow-y-auto` from the bar.
 */

const PROJECT = { id: "p2", name: "Bar project", parent_project_id: "p1", kind: "project", children: [] };
const TREE = [
  { id: "p1", name: "Hathi Labs Projects", parent_project_id: null, kind: "project", children: [PROJECT] },
];
const STATUSES = [
  { id: "s2", project_id: "p2", name: "To do", color: "blue", position: 20, category: "todo", is_default: true },
];
const TASKS = ["First task of the bar", "Second task of the bar"].map((title, i) => ({
  id: `t${i}`,
  project_id: "p2",
  root_project_id: "p1",
  task_number: i + 1,
  status_id: "s2",
  title,
  tags: [],
  assignees: [],
  custom_fields: {},
  subtasks: { done: 0, total: 0 },
  blocked_by_count: 0,
}));

const EMPTY = { rows: [], items: [], total: 0, links: [], subtasks: [], children: [], buckets: [] };
const FIXTURES: Record<string, unknown> = {
  "auth/me": { email: "you@example.com", name: "You", features: ["projects", "tasks"], is_admin: false },
  "projects/tree": { rows: TREE, total: 1 },
  "nodes/p2/statuses": { rows: STATUSES, total: 1 },
  "projects/tasks": { rows: TASKS, total: TASKS.length },
};

const LAST_GROUP = [/^Apply to/, /^Merge/, /^Archive$/, /^Restore$/, /^Delete$/, /^Clear$/];

test("the bulk bar shows each button at 390 px, scrolls on a small screen, and has one line at 1440 px", async ({ page }) => {
  test.setTimeout(120_000);
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname.replace(/^\/api\//, "");
    const hit = Object.keys(FIXTURES).find((key) => path.includes(key));
    return route.fulfill({ json: hit ? (FIXTURES[hit] as object) : EMPTY });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/projects");
  await expect(page.locator("[data-rail-row]").first()).toBeVisible({ timeout: 60_000 });
  await openAllRows(page);
  await page.locator("[data-rail-row]").filter({ hasText: "Bar project" }).last().click();
  for (const { title } of TASKS) {
    const row = page.locator("li").filter({ hasText: title }).last();
    await row.hover();
    await row.getByRole("button", { name: "Select", exact: true }).click();
  }

  const clear = page.getByRole("button", { name: "Clear", exact: true });
  const group = clear.locator("xpath=..");
  const boxes = async () =>
    Promise.all(
      LAST_GROUP.map(async (name) => {
        const button = group.getByRole("button", { name });
        await expect(button).toBeVisible();
        return (await button.boundingBox())!;
      }),
    );

  const wide = await boxes();
  expect(new Set(wide.map((b) => Math.round(b.y))).size, "one line on a wide screen").toBe(1);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(clear).toBeVisible();
  await expect(async () => {
    for (const [i, box] of (await boxes()).entries()) {
      expect(box.x, `${LAST_GROUP[i]} starts in the page`).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width, `${LAST_GROUP[i]} ends in the page`).toBeLessThanOrEqual(390);
    }
  }).toPass({ timeout: 10_000 });
  // Here the bar is taller than the room that is left, so it scrolls inside
  // itself. The wheel and the mouse do what a member does: `click()` of
  // Playwright would also scroll an area that no member can scroll.
  for (const size of [{ width: 768, height: 1024 }, { width: 360, height: 640 }]) {
    await page.setViewportSize(size);
    const bar = page.locator("[data-bulk-bar]");
    const at = `${size.width} px`;
    await expect(async () => {
      const box = (await bar.boundingBox())!;
      expect(box.y + box.height, `the bar ends in the page at ${at}`).toBeLessThanOrEqual(size.height);
      const room = await bar.evaluate((el) => [el.scrollHeight - el.clientHeight, el.scrollWidth - el.clientWidth]);
      expect(room[0], `the bar scrolls at ${at}`).toBeGreaterThan(0);
      expect(room[1], `nothing is cut at the right at ${at}`).toBeLessThanOrEqual(0);
    }).toPass({ timeout: 10_000 });
    const box = (await bar.boundingBox())!;
    await page.mouse.move(box.x + 4, box.y + box.height / 2);
    await page.mouse.wheel(0, 2000);
    await expect(clear, `Clear comes into view at ${at}`).toBeInViewport({ ratio: 1 });
  }
  const last = (await clear.boundingBox())!;
  await page.mouse.click(last.x + last.width / 2, last.y + last.height / 2);
  await expect(clear).toBeHidden();
});
