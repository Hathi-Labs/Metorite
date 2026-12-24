/**
 * The page keeps its state when the window crosses the phone width (task 4807).
 *
 * `AppShell` draws one frame for a desktop and another for a phone. Until this
 * fix it returned two different trees, so React mounted every page again when
 * the window crossed 768 px, and each page lost its state. A box token shows
 * once: the member who turned a tablet lost it, and only a rotation got a new
 * one.
 *
 * Now the page renders through ONE portal, at the same place in the React tree
 * in both layouts. Only the frame around it changes.
 *
 * A vitest test cannot see this: the runner has no DOM (D-PM-21). So this
 * spec opens the box token dialog, crosses the phone width and back, and
 * asserts two facts:
 *   1. the dialog still shows the same token;
 *   2. a DOM node of the page is the SAME node. React makes a new node when it
 *      mounts a page again, so a mark on the old node is gone after a remount.
 *
 * Red on a shell with two trees: both facts fail at the first crossing.
 */
import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

const MEMBER = {
  authenticated: true,
  name: "Priya Rao",
  email: "priya@acme.example",
  is_active: true,
  is_admin: false,
  features: [],
  features_denied: [],
  permissions: [],
  capabilities: [],
  roles: ["member"],
  agents: [],
  denied: [],
  organization: { id: "org-1", slug: "acme", display_name: "Acme Works" },
};

const TOKEN = "mbx_once_4807_aaaaaaaaaaaaaaaaaaaaaaaa";
const DESKTOP = { width: 1280, height: 800 };
const PHONE = { width: 390, height: 844 };

async function setup(page: Page) {
  await stubApi(page, { "auth/me": MEMBER, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent\/|apps|agents)\b/ });
  await page.route("**/api/auth/me/shell", (r) => r.fulfill({ json: {} }));
  await page.route("**/api/agent-access/connections**", (r) => r.fulfill({ json: { connections: [] } }));
  await page.route("**/api/integrations/agent-connections**", (r) => r.fulfill({ json: { connections: [] } }));
  // The check answers a ticket (a 404 would mean "off"), and the mint answers the token once.
  await page.route("**/api/agent-access/box-tokens**", (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path.endsWith("/check")) return r.fulfill({ json: { ticket: "t-1" } });
    return r.fulfill({
      json: {
        token: TOKEN,
        connection_id: "33333333-0000-4000-8000-000000000001",
        name: "build-server",
        scopes: ["projects:read"],
        expires_at: "2027-03-01T00:00:00+00:00",
      },
    });
  });
}

/** Put a mark on the page's connect card. A remount makes a new node with no mark. */
async function markCard(page: Page) {
  await page.getByTestId("agents-connect-card").evaluate((el) => {
    (el as HTMLElement & { __mark4807?: boolean }).__mark4807 = true;
  });
}

async function cardKeptMark(page: Page): Promise<boolean> {
  return page.evaluate(() => {
    const el = document.querySelector('[data-testid="agents-connect-card"]') as (HTMLElement & { __mark4807?: boolean }) | null;
    return el?.__mark4807 === true;
  });
}

async function toPhone(page: Page) {
  await page.setViewportSize(PHONE);
  await expect(page.locator("[data-phone-nav-bar]")).toBeVisible();
}

async function toDesktop(page: Page) {
  await page.setViewportSize(DESKTOP);
  await expect(page.locator("[data-phone-nav-bar]")).toHaveCount(0);
}

test("the box token stays on screen, and the page is not mounted again, across the phone width", async ({ page }) => {
  await page.setViewportSize(DESKTOP);
  await setup(page);
  await page.goto("/integrations?view=agents");
  await expect(page.getByTestId("agents-connect-card")).toBeVisible();

  await page.getByRole("button", { name: "Connect a box" }).click();
  await page.getByPlaceholder("build-server").fill("build-server");
  await page.getByTestId("box-form").evaluate((form) => (form as HTMLFormElement).requestSubmit());
  await expect(page.getByTestId("box-token-value")).toHaveValue(TOKEN);
  await markCard(page);

  await toPhone(page);
  await expect(page.getByTestId("box-token-panel")).toBeVisible();
  await expect(page.getByTestId("box-token-value")).toHaveValue(TOKEN);
  expect(await cardKeptMark(page)).toBe(true);

  await toDesktop(page);
  await expect(page.getByTestId("box-token-panel")).toBeVisible();
  await expect(page.getByTestId("box-token-value")).toHaveValue(TOKEN);
  expect(await cardKeptMark(page)).toBe(true);
});

test("full frame with chat on: the box token stays on screen, and the page is not mounted again, across the phone width", async ({ page }) => {
  await page.addInitScript(() => {
    for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-shell-chat"]) localStorage.setItem(k, "1");
  });
  await page.setViewportSize(DESKTOP);
  await setup(page);
  await page.goto("/integrations?view=agents");
  await expect(page.getByTestId("agents-connect-card")).toBeVisible();

  await page.getByRole("button", { name: "Connect a box" }).click();
  await page.getByPlaceholder("build-server").fill("build-server");
  await page.getByTestId("box-form").evaluate((form) => (form as HTMLFormElement).requestSubmit());
  await expect(page.getByTestId("box-token-value")).toHaveValue(TOKEN);
  await markCard(page);

  await toPhone(page);
  await expect(page.getByTestId("box-token-panel")).toBeVisible();
  await expect(page.getByTestId("box-token-value")).toHaveValue(TOKEN);
  expect(await cardKeptMark(page)).toBe(true);

  await toDesktop(page);
  await expect(page.getByTestId("box-token-panel")).toBeVisible();
  await expect(page.getByTestId("box-token-value")).toHaveValue(TOKEN);
  expect(await cardKeptMark(page)).toBe(true);
});

test("the page sits in the shell's one page host, in both layouts", async ({ page }) => {
  await page.setViewportSize(DESKTOP);
  await setup(page);
  await page.goto("/integrations?view=agents");
  const card = page.locator("main > [data-shell-page] [data-testid='agents-connect-card']");
  await expect(card).toBeVisible();
  await toPhone(page);
  await expect(card).toBeVisible();
  // The host draws no box of its own, so the layout of the page is as before.
  expect(await page.locator("[data-shell-page]").evaluate((el) => getComputedStyle(el).display)).toBe("contents");
  expect(await page.locator("[data-shell-page]").count()).toBe(1);
});
