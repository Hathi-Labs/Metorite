import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * SGN-3 and SGN-4a (tasks 6616, 6944): "Who can join" on Settings → Organisation → Branding.
 *
 * The gateway is a stub, so this proves the screen only. The owner rule, the
 * flag and the rows are proved in `tests/unit/test_organization_domain_r8.py`.
 */

const STATE = { domain: "acmelabs.com", public: false, join: false, domains: [] as string[], claimed: [] as string[] };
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
      state = { ...STATE, join: body.join, domains: body.join ? ["acmelabs.com"] : [], claimed: ["acmelabs.com"] };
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

const HELD = { ...STATE, join: true, domains: ["acmelabs.com"], claimed: ["acmelabs.com"] };
const CONFIRM = "People with an @acmelabs.com address can no longer find your company";

test("an owner removes the domain by keyboard, after a confirm step", async ({ page }) => {
  const sent: (string | null)[] = [];
  let state = HELD;
  await open(page, async (route) => {
    if (route.request().method() === "DELETE") {
      sent.push(route.request().postData());
      state = STATE;
    }
    await route.fulfill({ json: state });
  });
  const remove = page.getByRole("button", { name: "Remove domain" });
  await remove.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Remove @acmelabs.com?" });
  await expect(dialog).toContainText(CONFIRM);
  // Cancel has the focus, so a second Enter removes nothing.
  await expect(dialog.locator("[data-cancel]")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  await expect(remove).toBeFocused();
  expect(sent).toEqual([]);

  await page.keyboard.press("Enter");
  await expect(dialog.locator("[data-cancel]")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(dialog.locator("[data-confirm]")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Removed @acmelabs.com." })).toBeVisible();
  await expect(remove).toHaveCount(0);
  await expect(page.getByRole("switch", { name: /can join/ })).toHaveAttribute("aria-checked", "false");
  // The button went away. The focus stays in the card and never falls to the page.
  await expect(page.getByRole("heading", { name: "Who can join" })).toBeFocused();
  expect(sent).toEqual([null]);
});

test("a removal that fails keeps the domain and says so", async ({ page }) => {
  await open(page, (route) =>
    route.request().method() === "DELETE"
      ? route.fulfill({ status: 500, json: { detail: "boom" } })
      : route.fulfill({ json: HELD }));
  await page.getByRole("button", { name: "Remove domain" }).click();
  await page.getByRole("dialog").locator("[data-confirm]").click();
  await expect(page.getByRole("alert").filter({ hasText: "Nothing changed. Try again." })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Remove domain" })).toBeFocused();
});

// The browser loses the answer, or the proxy turns a dropped gateway into a 502.
for (const lost of ["abort", "502"]) {
  test(`a removal whose answer is lost shows what the server holds (${lost})`, async ({ page }) => {
    let state = HELD;
    await open(page, async (route) => {
      if (route.request().method() === "DELETE") {
        state = STATE;
        return lost === "abort"
          ? route.abort()
          : route.fulfill({ status: 502, json: { detail: "Gateway unreachable." } });
      }
      await route.fulfill({ json: state });
    });
    await page.getByRole("button", { name: "Remove domain" }).click();
    await page.getByRole("dialog").locator("[data-confirm]").click();
    await expect(page.getByRole("status").filter({ hasText: "Removed @acmelabs.com." })).toBeVisible();
    await expect(page.getByRole("alert").filter({ hasText: /dropped|Nothing changed/ })).toHaveCount(0);
  });
}

test("the question names each domain that the company holds now, also from a stale page", async ({ page }) => {
  let state = HELD;
  await open(page, (route) => route.fulfill({ json: state }));
  const remove = page.getByRole("button", { name: "Remove domain" });
  await expect(remove).toBeVisible();
  // Another owner claims a second domain while this page is open.
  state = { ...HELD, claimed: ["acmelabs.com", "acme.in"] };
  await remove.click();
  await expect(page.getByRole("dialog", { name: "Remove @acmelabs.com and @acme.in?" })).toBeVisible();
});

test("a removal that leaves a claim never says that the domain is gone", async ({ page }) => {
  await open(page, (route) => route.fulfill({ json: HELD }));
  await page.getByRole("button", { name: "Remove domain" }).click();
  await page.getByRole("dialog").locator("[data-confirm]").click();
  await expect(page.getByRole("alert").filter({ hasText: "Somebody else changed this setting too" })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "Removed" })).toHaveCount(0);
});

test("nothing else starts while the page reads before the question", async ({ page }) => {
  const sent: string[] = [];
  let hold: Promise<void> | null = null;
  let free = () => {};
  await open(page, async (route) => {
    sent.push(route.request().method());
    if (hold) await hold;
    await route.fulfill({ json: HELD });
  });
  const remove = page.getByRole("button", { name: "Remove domain" });
  await expect(remove).toBeVisible();
  sent.length = 0;
  hold = new Promise((r) => { free = r; });
  await remove.click();
  await expect(page.getByRole("status").filter({ hasText: "Checking…" })).toBeVisible();
  await remove.click();
  await page.getByRole("switch", { name: /can join/ }).click();
  free();
  const dialog = page.getByRole("dialog", { name: "Remove @acmelabs.com?" });
  await expect(dialog).toBeVisible();
  expect(sent).toEqual(["GET"]);
  await dialog.locator("[data-cancel]").click();
  await expect(dialog).toHaveCount(0);
  // The focus goes back to what had it when the question opened: the switch.
  await expect(page.getByRole("switch", { name: /can join/ })).toBeFocused();
});

test("a domain that somebody else removed says so, and keeps the focus in the card", async ({ page }) => {
  let state = HELD;
  await open(page, (route) => route.fulfill({ json: state }));
  const remove = page.getByRole("button", { name: "Remove domain" });
  await expect(remove).toBeVisible();
  state = STATE;
  await remove.click();
  await expect(page.getByRole("status").filter({ hasText: "Somebody else removed it." })).toBeVisible();
  await expect(remove).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Who can join" })).toBeFocused();
});
