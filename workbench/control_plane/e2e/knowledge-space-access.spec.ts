import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * Who can see a space (WS-61 KB-2r1, task 836, `knowledge_base.md` §5.1).
 *
 * The BFF at `/api/knowledge/**` is a mock that keeps state. A Knowledge
 * admin opens Space settings of "HR policies", reads "Everyone in Acme Works
 * can read.", removes Everyone, ticks the HR team and saves. The save asks
 * first, because it removes Everyone. A space manager without
 * `knowledge:manage` gets no Everyone control, and a refused save shows the
 * gateway's words.
 *
 * The real gateway half is `tests/unit/test_kb_space_grants_r8.py`.
 */

const SPACE_ID = "ks-hr";

function member(capabilities: string[]) {
  return {
    authenticated: true,
    email: "asha@example.com",
    name: "Asha Rao",
    is_admin: false,
    features: ["knowledge"],
    permissions: [],
    capabilities,
    roles: ["member"],
    organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
  };
}

type Grant = { subject: string; level: string; known?: boolean };

/** A stateful mock of the space routes and the grants. Returns the log of each write. */
async function mockAccess(page: Page, opts: { canChangeOrg: boolean; refuse?: string }) {
  const writes: Array<{ method: string; path: string; body: Record<string, unknown> }> = [];
  const now = new Date().toISOString();
  const spaces = [
    { id: SPACE_ID, slug: "team-hr-policies", name: "HR policies", purpose: "Leave and pay.", icon: "Users",
      kind: "team", owner_email: null, archived_at: null, created_at: now, level: "manage", page_count: 0 },
  ];
  let grants: Grant[] = [{ subject: "org", level: "read", known: true }];
  const json = (status: number, body: unknown) => ({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
  await page.route("**/api/knowledge/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.replace(/^\/api\/knowledge\//, "");
    const method = req.method();
    const body = req.postData() ? JSON.parse(req.postData() as string) : {};
    if (method !== "GET") writes.push({ method, path, body });
    if (path === "spaces" && method === "GET") return route.fulfill(json(200, { spaces }));
    if (path === `spaces/${SPACE_ID}/grants` && method === "GET") {
      return route.fulfill(json(200, {
        space_id: SPACE_ID,
        grants,
        groups: [{ slug: "hr", display_name: "HR" }, { slug: "sales", display_name: "Sales" }],
        members: [{ email: "ravi@example.com", display_name: "Ravi Kumar" }],
        org_name: "Acme Works",
        owner_email: null,
        can_change_org: opts.canChangeOrg,
      }));
    }
    if (path === `spaces/${SPACE_ID}/grants` && method === "PUT") {
      if (opts.refuse) return route.fulfill(json(422, { detail: opts.refuse }));
      grants = (body.grants as Grant[]).map((g) => ({ ...g, known: true }));
      return route.fulfill(json(200, { space_id: SPACE_ID, grants }));
    }
    if (path === "pages") return route.fulfill(json(200, { pages: [] }));
    return route.fulfill(json(404, { detail: "Not found" }));
  });
  return { writes };
}

async function openSettings(page: Page, capabilities: string[]) {
  await page.addInitScript(() => {
    localStorage.setItem("cc-shell-bar", "1");
    localStorage.setItem("cc-shell-nav", "1");
  });
  await stubApi(page, { "auth/me": member(capabilities) });
}

async function openPanel(page: Page) {
  const rail = page.getByRole("navigation", { name: "Knowledge spaces" });
  await page.goto("/knowledge");
  await expect(page.getByRole("heading", { level: 1, name: "Knowledge" })).toBeVisible({ timeout: 30_000 });
  await rail.getByRole("button", { name: /HR policies/ }).click();
  await page.getByRole("button", { name: "Space actions" }).click();
  await page.getByRole("menuitem", { name: "Space settings" }).click();
  const dialog = page.getByRole("dialog", { name: "Space settings" });
  await expect(dialog.getByRole("heading", { name: "Who can see" })).toBeVisible({ timeout: 15_000 });
  return dialog;
}

test.describe("Knowledge spaces: who can see", () => {
  test("a Knowledge admin limits HR policies to the HR team", async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width: 1440, height: 900 });
    await openSettings(page, ["knowledge:manage"]);
    const kb = await mockAccess(page, { canChangeOrg: true });
    const dialog = await openPanel(page);
    const summary = dialog.locator("[data-access-summary]");

    await expect(summary).toHaveText("Everyone in Acme Works can read.");
    await expect(dialog.getByRole("button", { name: "Save access" })).toBeDisabled();

    await dialog.getByRole("button", { name: "Access for Everyone in Acme Works" }).click();
    await page.getByRole("option", { name: "No access" }).click();
    await dialog.getByRole("checkbox", { name: /^HR/ }).check();
    await expect(summary).toHaveText("HR can read.");
    await dialog.getByRole("button", { name: "Level for hr" }).click();
    await page.getByRole("option", { name: "Can edit" }).click();
    await expect(summary).toHaveText("HR can edit.");

    // Removing Everyone asks first, and Cancel sends nothing.
    await dialog.getByRole("button", { name: "Save access" }).click();
    const ask = page.getByRole("alertdialog", { name: "Remove access for everyone?" })
      .or(page.getByRole("dialog", { name: "Remove access for everyone?" }));
    await expect(ask).toBeVisible();
    await ask.getByRole("button", { name: "Cancel" }).click();
    expect(kb.writes).toEqual([]);

    await dialog.getByRole("button", { name: "Save access" }).click();
    await ask.getByRole("button", { name: "Remove access for everyone" }).click();
    await expect(dialog.getByText("Saved. The new access applies now.")).toBeVisible({ timeout: 15_000 });
    expect(kb.writes).toEqual([
      { method: "PUT", path: `spaces/${SPACE_ID}/grants`, body: { grants: [{ subject: "group:hr", level: "write" }] } },
    ]);
    await expect(summary).toHaveText("HR can edit.");
  });

  test("a space manager without knowledge:manage gets no Everyone control", async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width: 390, height: 844 });
    await openSettings(page, []);
    const refusal = "ravi@example.com is not an active member of this organization.";
    const kb = await mockAccess(page, { canChangeOrg: false, refuse: refusal });
    const dialog = await openPanel(page);

    await expect(dialog.getByText("Only a Knowledge admin can change access for everyone.")).toBeVisible();
    await expect(dialog.getByRole("button", { name: /Access for Everyone/ })).toHaveCount(0);

    await dialog.getByRole("checkbox", { name: /Ravi Kumar/ }).check();
    await expect(dialog.locator("[data-access-summary]")).toHaveText(
      "Everyone in Acme Works can read. Ravi Kumar can read.",
    );
    // No Everyone change, so the save does not ask.
    await dialog.getByRole("button", { name: "Save access" }).click();
    await expect(dialog.getByRole("alert").filter({ hasText: refusal })).toBeVisible({ timeout: 15_000 });
    expect(kb.writes).toHaveLength(1);
    expect(kb.writes[0].body).toEqual({
      grants: [{ subject: "org", level: "read" }, { subject: "ravi@example.com", level: "read" }],
    });
    // The choice stays after the refusal.
    await expect(dialog.getByRole("checkbox", { name: /Ravi Kumar/ })).toBeChecked();
  });
});
