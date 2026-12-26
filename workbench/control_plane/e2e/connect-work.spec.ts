import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * OB-15a, "Connect your work" in the Get started card (`onboarding.md` §12.4,
 * task 1356). The gateway is stubbed at the Next routes.
 *
 *   1. The step opens the panel in place. A sales lead reads CRM second.
 *   2. A row of the admin has no button. A row of the member opens the page
 *      that the server names.
 *   3. A failed read says so, and "Try again" draws the rows.
 *   4. Close gives the focus back to the act of the step.
 */

const member = (admin: boolean) => ({
  authenticated: true, email: "asha@example.com", name: "Asha Rao", is_active: true, is_admin: admin,
  features: ["tasks", "projects", "email", "chat", "calendar", "crm"], permissions: [], capabilities: [],
  roles: [admin ? "admin" : "member"], organization: { id: "org1", slug: "acme", display_name: "Acme" },
});
const SESSION = { user: { email: "asha@example.com", name: "Asha Rao" }, expires: "2099-01-01T00:00:00.000Z" };
const KNOWN = ["/tasks", "/calendar", "/email", "/projects", "/chat", "/crm"];
const SURFACES = [
  { id: "mail", who: "you", state: "connected", href: "/email" },
  { id: "calendar", who: "you", state: "not_connected", href: "/calendar?settings=1" },
  { id: "whatsapp", who: "you", state: "attention", href: "/integrations?view=keys&service=whatsapp" },
  { id: "crm", who: "admin", state: "not_connected", href: null },
  { id: "documents", who: "you", state: "unknown", href: "/knowledge/sources" },
];

async function setup(page: Page, opts: { failFirst?: boolean } = {}) {
  let reads = 0;
  await page.addInitScript(() => {
    for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-my-day", "cc-get-started-card"]) localStorage.setItem(k, "1");
  });
  await page.route("**/api/**", async (route: Route) => {
    const path = new URL(route.request().url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/api/shell/connect") {
      reads += 1;
      return opts.failFirst && reads === 1 ? json({ error: "connect_unavailable" }, 502) : json({ surfaces: SURFACES });
    }
    if (path === "/api/shell/setup")
      return json({ steps: [
        { id: "connect_surfaces", app: "settings", status: "open", done_at: null },
        { id: "first_project", app: "projects", status: "open", done_at: null },
      ] });
    if (path === "/api/shell/feed/prefs") return json({});
    if (path === "/api/brief/today") return json({ detail: "No brief." }, 404);
    if (path === "/api/shell/needs") return json({ count: 0, total: 0, items: [], sources: {}, totals: {}, capped: [] });
    if (path === "/api/auth/me/shell")
      return json({ preset: "sales-manager", answered: "answered", pins: KNOWN, known: KNOWN, cardOrder: null, newOrder: null });
    if (path === "/api/auth/me") return json(member(false));
    if (path === "/api/auth/session") return json(SESSION);
    if (path === "/api/health") return json({ gateway: "up" });
    if (path === "/api/accounts") return json({ enabled: false });
    if (path === "/api/settings/branding") return json({ logo: null, updatedBy: "", updatedAt: "" });
    if (path.startsWith("/api/projects/notifications")) return json({ rows: [], total: 0, unread: { total: 0, mentions: 0 } });
    if (/^\/api\/(notes|chat|agent|apps|agents|email\/accounts)\b/.test(path)) return json([]);
    return json({});
  });
  await page.goto("/");
  const act = page.getByTestId("get-started-act-connect_surfaces");
  await expect(act).toBeVisible({ timeout: 30_000 });
  return act;
}

for (const [where, width, height] of [["desktop", 1440, 900], ["phone", 390, 844]] as const) {
  test(`${where}: a sales lead opens the panel, reads each state, and presses only what is theirs`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height });
    const act = await setup(page);
    await act.click();
    const panel = page.getByTestId("connect-work");
    const rows = panel.locator("li");
    await expect(rows).toHaveCount(5);
    const ids = await rows.evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")));
    expect(ids).toEqual(["mail", "crm", "whatsapp", "calendar", "documents"].map((i) => `connect-work-${i}`));
    await expect(rows.nth(0)).toContainText("Connected");
    await expect(rows.nth(0).getByRole("link")).toHaveCount(0);
    await expect(rows.nth(1)).toContainText("Your admin connects this.");
    await expect(rows.nth(1).getByRole("link")).toHaveCount(0);
    await expect(rows.nth(1).getByRole("button")).toHaveCount(0);
    await expect(panel.getByRole("link", { name: "Fix WhatsApp" })).toHaveAttribute("href", SURFACES[2].href!);
    await expect(panel.getByRole("link", { name: "Connect Calendar" })).toHaveAttribute("href", SURFACES[1].href!);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await panel.getByRole("button", { name: "Close" }).click();
    await expect(panel).toHaveCount(0);
    await expect(act).toBeFocused();
  });
}

test("a failed read says so, and Try again draws the rows", async ({ page }) => {
  test.setTimeout(120_000);
  const act = await setup(page, { failFirst: true });
  await act.click();
  const panel = page.getByTestId("connect-work");
  await expect(panel.getByRole("alert")).toContainText("This list did not load.");
  await panel.getByRole("button", { name: "Try again" }).click();
  await expect(panel.locator("li")).toHaveCount(5);
  await expect(panel.getByRole("alert")).toHaveCount(0);
});
