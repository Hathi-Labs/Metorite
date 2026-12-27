import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * SGN-3 (task 6616): "Who can join" on Settings → Organisation → Branding.
 *
 * The gateway is a stub, so this proves the screen only. The owner rule, the
 * flag and the rows are proved in `tests/unit/test_organization_domain_r8.py`.
 */

const STATE = { domain: "acmelabs.com", public: false, join: false, domains: [] as string[] };
const PATH = "/api/admin/organization/domain-join";

async function open(page: Page, answer: (route: Route) => Promise<void>, roles = ["owner"]) {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === PATH) return answer(route);
    if (path === "/api/auth/me") {
      return route.fulfill({
        json: {
          email: "priya@acmelabs.com", authenticated: true, is_active: true, is_admin: true,
          organization: { slug: "acme", display_name: "Acme Labs" }, roles,
          features: [], features_denied: [], agents: [], permissions: ["*"], capabilities: [], denied: [],
        },
      });
    }
    if (path === "/api/settings/branding") return route.fulfill({ json: { logo: null } });
    return route.fulfill({ json: [] });
  });
  await page.goto("/settings/organization?tab=branding");
  await expect(page.getByRole("heading", { name: "Logo", exact: true })).toBeVisible({ timeout: 40_000 });
}

test("an owner turns the join on, and the switch shows what the server saved", async ({ page }) => {
  const sent: unknown[] = [];
  let state = STATE;
  await open(page, async (route) => {
    if (route.request().method() === "PUT") {
      const body = route.request().postDataJSON() as { join: boolean };
      sent.push(body);
      state = { ...STATE, join: body.join, domains: body.join ? ["acmelabs.com"] : [] };
    }
    await route.fulfill({ json: state });
  });
  const toggle = page.getByRole("switch", { name: "People with an @acmelabs.com address can join" });
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  await toggle.focus();
  await page.keyboard.press("Space");
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  expect(sent).toEqual([{ join: true }, { join: false }]);
});

test("a save that fails keeps the switch and says so", async ({ page }) => {
  await open(page, (route) =>
    route.request().method() === "PUT"
      ? route.fulfill({ status: 500, json: { detail: "boom" } })
      : route.fulfill({ json: STATE }));
  await page.getByRole("switch", { name: /can join/ }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Nothing changed. Try again." })).toBeVisible();
  await expect(page.getByRole("switch", { name: /can join/ })).toHaveAttribute("aria-checked", "false");
});

test("the flag off draws nothing", async ({ page }) => {
  let reads = 0;
  await open(page, (route) => {
    reads += 1;
    return route.fulfill({ status: 404, json: { detail: "Not Found" } });
  });
  await expect.poll(() => reads).toBeGreaterThan(0);
  await expect(page.getByRole("heading", { name: "Who can join" })).toHaveCount(0);
});

test("an admin who is not an owner sees nothing, and no request goes out", async ({ page }) => {
  let reads = 0;
  await open(page, (route) => {
    reads += 1;
    return route.fulfill({ json: STATE });
  }, ["admin"]);
  await page.waitForTimeout(500);
  await expect(page.getByRole("heading", { name: "Who can join" })).toHaveCount(0);
  expect(reads).toBe(0);
});
