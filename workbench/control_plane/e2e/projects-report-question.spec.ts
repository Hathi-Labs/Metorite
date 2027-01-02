import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * WS-39 EM-13c: "New report" starts from a question (`projects_reports.md` §6.11).
 *
 * The rules of a choice are in `reportQuestions.test.ts`. These tests hold what only
 * a click can show: which button opens the question step, when the page asks for a
 * preview, and what a late answer of the server changes.
 */

// A cold server compiles `/projects` inside the first test.
test.describe.configure({ timeout: 120_000 });

const ME = {
  authenticated: true, email: "a@example.com", name: "Asha Rao", is_admin: true,
  features: ["projects", "projects.app"], permissions: [], capabilities: [], roles: ["owner"],
  organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};
const TEMPLATES = { templates: [
  { key: "weekly_delivery", name: "Weekly delivery", question: "What did we finish last week, and how fast?",
    scope_kinds: ["project", "org"], available: true, sections: ["finished"], weeks: 1, skip_current_week: true },
  { key: "data_hygiene", name: "Data hygiene", question: "Which tasks make every other report wrong?",
    scope_kinds: ["project", "org"], available: true, sections: ["hygiene"], weeks: 1, skip_current_week: false },
] };
const REPORT = {
  id: "d0000000-0000-4000-8000-000000000001", project_id: null, scope: "portfolio", name: "Mine",
  config: { weeks: 1, skip_current_week: true, include_subtree: true, sections: ["finished"] },
  created_by: "a@example.com", created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z",
  schedule: null, can_edit: true,
};
const BODY = {
  report: REPORT, period_start: "2026-12-07", period_end: "2026-12-13",
  sections: { finished: { projects: [], total_completed: 0, total_cancelled: 0 } },
};
// The page reads the flag from the types of this space (`milestoneProbe.ts`).
const SPACE = {
  id: "c0000000-0000-4000-8000-000000000001", name: "Work", parent_project_id: null, kind: "space",
  status: "active", key: "AB", icon: null, color: null, depth: 0, children: [], sections: [],
  sort_order: 1, visibility: "org",
};
const QUESTION = "What do you want to know?";
const PROMPT = "Choose a question to see the report.";

/** Opens Reports. `asked` holds the parts of each preview that the builder asks for. */
async function open(page: Page, { flag = true, late }: { flag?: boolean; late?: Promise<void> } = {}) {
  const asked: string[][] = [];
  await stubApi(page, {
    "auth/me": ME,
    health: { gateway: "up" },
    "projects/tree": { rows: [SPACE], total: 1, personal: [] },
    types: { rows: [{ id: "t1", key: "epic", label: flag ? "Milestone" : "Epic", name: "Epic", is_epic: true, is_system: true }] },
    "projects/reports/subjects": { everyone: true, me: "a@example.com", people: [], teams: [] },
    "projects/reports": { reports: [REPORT] },
  });
  await page.route("**/api/projects/reports/templates*", async (route) => {
    await late;
    await route.fulfill({ json: TEMPLATES });
  });
  await page.route("**/api/projects/reports/preview*", (route) => {
    asked.push(route.request().postDataJSON().config.sections);
    return route.fulfill({ json: BODY });
  });
  await page.goto("/projects?app=reports");
  await expect.poll(() => asked.length, { timeout: 60_000 }).toBeGreaterThan(0);
  return { asked, start: async () => {
    // Overview may ask once more when the flag arrives. The builder starts after that.
    await page.waitForTimeout(1500);
    asked.length = 0;
    await page.getByRole("button", { name: "New report" }).click();
  } };
}
const question = (page: Page, name: RegExp) => page.getByRole("radio", { name });
const fold = (page: Page) => page.getByRole("button", { name: /Choose the parts yourself/ });

test("New report asks for a question first, and for the preview only after it", async ({ page }) => {
  const { asked, start } = await open(page);
  await start();
  await expect(page.getByText(QUESTION)).toBeVisible();
  await expect(page.getByText(PROMPT)).toBeVisible();
  await page.waitForTimeout(1000);
  expect(asked).toEqual([]);

  await question(page, /Which tasks make/).click();
  await expect.poll(() => asked).toEqual([["hygiene"]]);
  await expect(page.getByText(PROMPT)).toBeHidden();
  await expect(fold(page)).toHaveAttribute("aria-expanded", "false");
});

test("the arrow keys pass a question, and Space chooses it", async ({ page }) => {
  const { asked, start } = await open(page);
  await start();
  await question(page, /What did we finish/).focus();
  await page.keyboard.press("ArrowDown");
  await expect(question(page, /Which tasks make/)).toBeFocused();
  await expect(page.getByText(PROMPT)).toBeVisible();
  expect(asked).toEqual([]);
  await page.keyboard.press("Space");
  await expect(question(page, /Which tasks make/)).toBeChecked();
  await expect.poll(() => asked).toEqual([["hygiene"]]);
});

test("an opened fold is a choice, with the default parts", async ({ page }) => {
  const { asked, start } = await open(page);
  await start();
  await fold(page).click();
  await expect.poll(() => asked.length).toBe(1);
  expect(asked[0]).toContain("finished");
  await expect(page.getByRole("radio")).toHaveCount(2);
  await expect(page.getByRole("radio", { checked: true })).toHaveCount(0);
});

test("questions that come late: a started report keeps its builder, and a new one asks", async ({ page }) => {
  let answer = () => {};
  const { start } = await open(page, { late: new Promise<void>((done) => (answer = done)) });
  await start();
  await expect(page.getByText("What to include")).toBeVisible();
  await expect(page.getByText(QUESTION)).toBeHidden();
  const tile = page.getByRole("button", { name: /How long it took/ }).first();
  await tile.click();
  answer();
  await page.waitForTimeout(1500);
  await expect(page.getByText(QUESTION)).toBeHidden();
  await expect(tile).toBeVisible();
});

test("questions that come late reach a report that nobody changed", async ({ page }) => {
  let answer = () => {};
  const { start } = await open(page, { late: new Promise<void>((done) => (answer = done)) });
  await start();
  await expect(page.getByText("What to include")).toBeVisible();
  answer();
  await expect(page.getByText(QUESTION)).toBeVisible();
  await expect(page.getByText(PROMPT)).toBeVisible();
});

test("with the flag off, New report is the builder of before", async ({ page }) => {
  const { asked, start } = await open(page, { flag: false });
  await start();
  await expect(page.getByText("What to include")).toBeVisible();
  await expect(page.getByText(QUESTION)).toBeHidden();
  await expect.poll(() => asked.length).toBe(1);
});
