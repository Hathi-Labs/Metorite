import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * OB-1b, the Get started card of My Day (`onboarding.md` §6, task 1342).
 *
 * The flags are build-time values, so a dev build lets one browser turn them
 * on for itself through `localStorage`, as `e2e/brief-card.spec.ts` does. The
 * gateway is stubbed at the Next routes: `/api/shell/setup` holds the steps,
 * and `/api/shell/feed/prefs` keeps what the card saves, as the server does.
 *
 * Three claims:
 *   1. The card lists the open steps in the founder's order, with the count.
 *   2. "Hide this list" hides the card at once, shows one toast, and the card
 *      is still hidden after a reload (the pref reached the server).
 *   3. A slow save does not hold the card open, and "Skip" takes one step off.
 */

const MEMBER = {
  authenticated: true,
  email: "asha@example.com",
  name: "Asha Rao",
  is_active: true,
  is_admin: true,
  features: ["tasks", "projects", "email", "chat", "calendar", "people"],
  permissions: [],
  capabilities: [],
  roles: ["admin"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};
const SESSION = { user: { email: "asha@example.com", name: "Asha Rao" }, expires: "2099-01-01T00:00:00.000Z" };
const KNOWN = ["/tasks", "/calendar", "/email", "/projects", "/people", "/chat"];
const LAYOUT = { preset: "engineer", answered: "answered", pins: KNOWN, known: KNOWN, cardOrder: null, newOrder: null };

const STEPS = [
  { id: "first_project", app: "projects", status: "open", done_at: null },
  { id: "invite_team", app: "admin", status: "open", done_at: null },
  { id: "connect_email", app: "email", status: "open", done_at: null },
  { id: "ask_assistant", app: "chat", status: "done", done_at: "2026-11-02T10:00:00+00:00" },
];

/** What the server holds for `my_day_prefs`. It lives as long as the test, so a reload reads it back. */
type Held = { prefs: Record<string, unknown>; puts: unknown[] };

async function setup(page: Page, held: Held, opts: { slowPut?: boolean } = {}) {
  await page.addInitScript(() => {
    localStorage.setItem("cc-shell-bar", "1");
    localStorage.setItem("cc-shell-nav", "1");
    localStorage.setItem("cc-my-day", "1");
    localStorage.setItem("cc-get-started-card", "1");
    localStorage.removeItem("cc-sidebar-collapsed");
  });
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/api/shell/setup") return json({ steps: STEPS });
    if (path === "/api/shell/feed/prefs") {
      if (req.method() === "PUT") {
        const body = req.postDataJSON() as { key: string; value: unknown };
        held.puts.push(body);
        if (opts.slowPut) await new Promise((r) => setTimeout(r, 3_000));
        held.prefs = { ...held.prefs, [body.key]: body.value };
      }
      return json(held.prefs);
    }
    if (path === "/api/brief/today") return json({ detail: "No brief." }, 404);
    if (path === "/api/shell/needs")
      return json({ count: 0, total: 0, items: [], sources: { tasks: "ok", projects: "ok", email: "ok" }, totals: {}, capped: [] });
    if (path === "/api/auth/me/shell") return json(LAYOUT);
    if (path === "/api/auth/me") return json(MEMBER);
    if (path === "/api/auth/session") return json(SESSION);
    if (path === "/api/health") return json({ gateway: "up" });
    if (path === "/api/accounts") return json({ enabled: false });
    if (path === "/api/settings/branding") return json({ logo: null, updatedBy: "", updatedAt: "" });
    if (path.startsWith("/api/projects/notifications")) return json({ rows: [], total: 0, unread: { total: 0, mentions: 0 } });
    if (path === "/api/chat/active-sessions") return json([]);
    if (/^\/api\/(notes|chat|agent|apps|agents|email\/accounts)\b/.test(path)) return json([]);
    return json({ rows: [], items: [], total: 0 });
  });
}

const card = (page: Page) => page.getByTestId("get-started");

test.describe("The My Day Get started card (OB-1b)", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("lists the open steps in the founder's order, with the count and the done step at the foot", async ({ page }) => {
    await setup(page, { prefs: {}, puts: [] });
    await page.goto("/");
    await expect(card(page)).toBeVisible();
    await expect(card(page).getByRole("heading", { name: "Get started" })).toBeVisible();
    await expect(page.getByTestId("get-started-count")).toHaveText("1 of 4");
    const rows = card(page).locator("[data-testid^='get-started-step-']");
    await expect(rows).toHaveCount(3);
    await expect(rows.nth(0)).toContainText("Connect your email");
    await expect(rows.nth(1)).toContainText("Invite your team");
    await expect(rows.nth(2)).toContainText("Start your first project");
    await expect(page.getByTestId("get-started-done-ask_assistant")).toBeVisible();
    await expect(page.getByTestId("get-started-act-invite_team")).toHaveAttribute("href", "/settings/organization");
  });

  test("Hide this list hides at once, shows one toast, and stays hidden after a reload", async ({ page }) => {
    const held: Held = { prefs: {}, puts: [] };
    await setup(page, held, { slowPut: true });
    await page.goto("/");
    await expect(card(page)).toBeVisible();
    await card(page).getByRole("button", { name: "More for Get started" }).click();
    await page.getByRole("menuitem", { name: "Hide this list" }).click();
    // The save takes 3 seconds. The card goes before it ends.
    await expect(card(page)).toHaveCount(0, { timeout: 1_500 });
    await expect(page.getByText("Help, then Get started opens it again.")).toHaveCount(1);
    await expect.poll(() => held.puts.length).toBe(1);
    await expect.poll(() => (held.prefs.setup as { hidden_at?: string } | undefined)?.hidden_at ?? null, { timeout: 8_000 }).not.toBeNull();
    await page.reload();
    await expect(page.getByTestId("my-day")).toBeVisible();
    await expect(card(page)).toHaveCount(0);
  });

  test("Skip takes one step off, and the count follows", async ({ page }) => {
    const held: Held = { prefs: {}, puts: [] };
    await setup(page, held);
    await page.goto("/");
    await card(page).getByRole("button", { name: "More for Invite your team" }).click();
    await page.getByRole("menuitem", { name: "Skip" }).click();
    await expect(page.getByTestId("get-started-step-invite_team")).toHaveCount(0);
    await expect(page.getByTestId("get-started-count")).toHaveText("1 of 3");
    await expect.poll(() => Object.keys(((held.prefs.setup as { skipped?: object } | undefined)?.skipped) ?? {})).toEqual(["invite_team"]);
  });
});
