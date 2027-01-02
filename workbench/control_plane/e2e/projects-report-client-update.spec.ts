import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * WS-39 EM-13e: the client update (`projects_reports.md` §6.13).
 *
 * The rules are in `clientUpdate.test.ts`. These tests hold what only a browser can
 * show: the texts that a person types go to the preview, and "Copy text" puts only
 * the page of the client on the clipboard.
 */

// A cold server compiles `/projects` inside the first test.
test.describe.configure({ timeout: 120_000 });

const BODY = JSON.parse(
  readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_client_update.json"), "utf-8"),
);
const SPACE = {
  id: BODY.report.project_id, name: "Clinic fit-out", parent_project_id: null, kind: "space",
  status: "active", key: "CF", icon: null, color: null, depth: 0, children: [], sections: [],
  sort_order: 1, visibility: "org",
};
const SAVED = { ...BODY.report, can_edit: true, mine: true, schedule: null };
const TEMPLATES = { templates: [
  { key: "stakeholder_update", name: "Client update", question: "What can I tell the client?",
    scope_kinds: ["project"], available: true, sections: ["client_update"], weeks: 2, skip_current_week: false },
] };

async function open(page: Page) {
  const asked: { sections: string[]; client_note?: string; client_ask?: string }[] = [];
  await stubApi(page, {
    "auth/me": {
      authenticated: true, email: "asha@example.test", name: "Asha Rao", is_admin: true,
      features: ["projects", "projects.app"], permissions: [], capabilities: [], roles: ["owner"],
      organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
    },
    health: { gateway: "up" },
    "projects/tree": { rows: [SPACE], total: 1, personal: [] },
    types: { rows: [{ id: "t1", key: "epic", label: "Milestone", name: "Epic", is_epic: true, is_system: true }] },
    "projects/reports/subjects": { everyone: true, me: "asha@example.test", people: [], teams: [] },
    "projects/reports": { reports: [SAVED] },
  });
  await page.route("**/api/projects/reports/templates*", (route) => route.fulfill({ json: TEMPLATES }));
  await page.route(`**/api/projects/reports/${SAVED.id}/render*`, (route) => route.fulfill({ json: BODY }));
  await page.route("**/api/projects/reports/preview*", (route) => {
    const { config, name } = route.request().postDataJSON();
    asked.push(config);
    const update = { ...BODY.sections.client_update, note: config.client_note ?? "", ask: config.client_ask ?? "" };
    return route.fulfill({ json: {
      ...BODY, report: { ...BODY.report, id: null, name },
      sections: config.sections.includes("client_update") ? { client_update: update } : {},
    } });
  });
  await page.goto("/projects?app=reports");
  await expect.poll(() => asked.length, { timeout: 60_000 }).toBeGreaterThan(0);
  await page.waitForTimeout(1500);
  return asked;
}

test("the question asks for a project and two texts, and the preview gets them", async ({ page }) => {
  const asked = await open(page);
  await page.getByRole("button", { name: "New report" }).click();
  await page.getByRole("radio", { name: /What can I tell the client/ }).click();
  await expect(page.getByText("What do you want to tell the client?")).toBeVisible();
  // The update stands alone, so there are no parts to choose.
  await expect(page.getByText("Choose the parts yourself")).toBeHidden();
  await page.getByRole("button", { name: /Which work/ }).click();
  await page.getByRole("treeitem", { name: "Clinic fit-out" }).click();
  const paper = page.getByRole("article", { name: "What the client reads" });
  await expect(paper).toBeVisible();

  await page.getByLabel("Your note").fill("The walls start on Monday.");
  await page.getByLabel("What you need from them").fill("Confirm the colours.");
  await expect.poll(() => asked.at(-1)).toMatchObject({
    sections: ["client_update"], client_note: "The walls start on Monday.", client_ask: "Confirm the colours.",
  });
  await expect(paper.getByText("The walls start on Monday.")).toBeVisible();
  await expect(paper.getByText("Confirm the colours.")).toBeVisible();

  // One click never loses what a person wrote.
  await page.getByRole("button", { name: "Cancel" }).click();
  const dialog = page.getByRole("dialog", { name: "Discard what you wrote?" });
  await dialog.getByText("Keep writing").click();
  await expect(page.getByLabel("Your note")).toHaveValue("The walls start on Monday.");
  await page.getByRole("button", { name: "Cancel" }).click();
  await dialog.getByRole("button", { name: "Discard" }).click();
  await expect(page.getByLabel("Your note")).toBeHidden();
});

test("Copy text holds the page of the client, and no line of the author", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await open(page);
  await page.getByRole("button", { name: new RegExp(SAVED.name) }).first().click();
  const aside = page.getByRole("complementary", { name: "For you only" });
  await expect(aside.getByText(/is at risk/)).toBeVisible();
  await page.getByRole("button", { name: "Copy text" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Copied" })).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  for (const line of ["Clinic fit-out", "Design: 9 Dec", "The plan is approved.", "Confirm the paint colours by Friday."]) {
    expect(copied).toContain(line);
  }
  expect(copied).not.toMatch(/at risk|moved|For you|asha/i);
});
