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
 *
 * OB-15b (task 6902): the link of the chat, `/?do=connect-work`, opens the panel
 * with the card, with a hidden card and with a done step. An org with no step has no
 * panel. The import row needs `NEXT_PUBLIC_PROJECTS_IMPORT`, which this build has off.
 */

const member = (admin: boolean) => ({
  authenticated: true, email: "asha@example.com", name: "Asha Rao", is_active: true, is_admin: admin,
  features: ["tasks", "projects", "email", "chat", "crm"], permissions: [], capabilities: [],
  roles: [admin ? "admin" : "member"], organization: { id: "org1", slug: "acme", display_name: "Acme" },
});
const SESSION = { user: { email: "asha@example.com", name: "Asha Rao" }, expires: "2099-01-01T00:00:00.000Z" };
const KNOWN = ["/tasks", "/calendar", "/email", "/projects", "/chat", "/crm"];
const SURFACES = [
  { id: "mail", who: "you", state: "connected", href: "/email" },
  { id: "calendar", who: "you", state: "attention", href: "/calendar?settings=1" },
  { id: "crm", who: "admin", state: "not_connected", href: null },
  { id: "documents", who: "you", state: "not_connected", href: "/knowledge/sources" },
  { id: "import", who: "you", state: null, href: "/projects?app=settings" },
];

const HIDDEN = { setup: { hidden_at: "2099-01-01T00:00:00Z", done_seen_at: null, skipped: {} } };
const LINK = "/?do=connect-work";

interface Held {
  down: boolean;
  /** The status of the step, or null when the org has no step. */
  step?: "open" | "done" | null;
  prefs?: object;
  /** Hold the read of the prefs this long. */
  prefsDelay?: number;
  /** The read of the steps fails. */
  stepsDown?: boolean;
}

async function stub(page: Page, held: Held) {
  await page.addInitScript(() => {
    for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-my-day", "cc-get-started-card"]) localStorage.setItem(k, "1");
  });
  await page.route("**/api/**", async (route: Route) => {
    const path = new URL(route.request().url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/api/shell/connect") {
      return held.down ? json({ error: "connect_unavailable" }, 502) : json({ surfaces: SURFACES });
    }
    if (path === "/api/shell/setup") {
      if (held.stepsDown) return json({ error: "setup_unavailable" }, 502);
      return json({ steps: [
        ...(held.step === null ? [] : [{ id: "connect_surfaces", app: "settings", status: held.step ?? "open", done_at: null }]),
        { id: "first_project", app: "projects", status: "open", done_at: null },
      ] });
    }
    if (path === "/api/shell/feed/prefs" && held.prefsDelay) await new Promise((done) => setTimeout(done, held.prefsDelay));
    if (path === "/api/shell/feed/prefs") return json(held.prefs ?? {});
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
}

async function setup(page: Page, held: Held = { down: false }) {
  await stub(page, held);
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
    await expect(rows).toHaveCount(4);
    const ids = await rows.evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")));
    expect(ids).toEqual(["mail", "crm", "calendar", "documents"].map((i) => `connect-work-${i}`));
    await expect(rows.nth(0)).toContainText("Connected");
    await expect(rows.nth(0).getByRole("link")).toHaveCount(0);
    await expect(rows.nth(1)).toContainText("Your admin connects this.");
    await expect(rows.nth(1).getByRole("link")).toHaveCount(0);
    await expect(rows.nth(1).getByRole("button")).toHaveCount(0);
    await expect(panel.getByRole("link", { name: "Fix Calendar" })).toHaveAttribute("href", SURFACES[1].href!);
    await expect(panel.getByRole("link", { name: "Connect Google Drive" })).toHaveAttribute("href", SURFACES[3].href!);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await panel.getByRole("button", { name: "Close" }).click();
    await expect(panel).toHaveCount(0);
    await expect(act).toBeFocused();
  });
}

test("a failed read says so, and Try again draws the rows", async ({ page }) => {
  test.setTimeout(120_000);
  const held = { down: true };
  const act = await setup(page, held);
  await act.click();
  const panel = page.getByTestId("connect-work");
  await expect(panel.getByRole("alert")).toContainText("This list did not load.");
  held.down = false;
  await panel.getByRole("button", { name: "Try again" }).click();
  await expect(panel.locator("li")).toHaveCount(4);
  await expect(panel.getByRole("alert")).toHaveCount(0);
});

for (const [where, width, height] of [["desktop", 1440, 900], ["phone", 390, 844]] as const) {
  test(`${where}: the link opens the panel in the card once, and takes itself out of the address`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height });
    await stub(page, { down: false });
    await page.goto(LINK);
    const panel = page.getByTestId("get-started").getByTestId("connect-work");
    await expect(panel.locator("li")).toHaveCount(4, { timeout: 30_000 });
    await expect(panel).toBeInViewport();
    expect(new URL(page.url()).search).toBe("");
    await panel.getByRole("button", { name: "Close" }).click();
    await expect(panel).toHaveCount(0);
    await expect(page.getByTestId("get-started-act-connect_surfaces")).toBeFocused();
  });

  test(`${where}: with a hidden card, the link opens the panel alone, and the card stays hidden`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height });
    await stub(page, { down: false, prefs: HIDDEN });
    const writes: string[] = [];
    page.on("request", (q) => {
      if (q.method() !== "GET") writes.push(new URL(q.url()).pathname);
    });
    await page.goto(LINK);
    const alone = page.getByTestId("connect-work-alone");
    await expect(alone.locator("li")).toHaveCount(4, { timeout: 30_000 });
    await expect(page.getByTestId("get-started")).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await alone.getByRole("button", { name: "Close" }).click();
    await expect(alone).toHaveCount(0);
    await expect(page.getByTestId("get-started")).toHaveCount(0);
    expect(writes).not.toContain("/api/shell/feed/prefs");
  });
}

test("a done step opens the panel again", async ({ page }) => {
  test.setTimeout(120_000);
  const act = await setup(page, { down: false, step: "done" });
  await expect(act).toHaveText("Connect more");
  await act.click();
  await expect(page.getByTestId("get-started").getByTestId("connect-work").locator("li")).toHaveCount(4);
  await act.click();
  await expect(page.getByTestId("connect-work")).toHaveCount(0);
  await expect(act).toBeFocused();
});

test("with no step from the server, the link opens nothing", async ({ page }) => {
  test.setTimeout(120_000);
  const asked: string[] = [];
  page.on("request", (r) => asked.push(new URL(r.url()).pathname));
  await stub(page, { down: false, step: null });
  await page.goto(LINK);
  await expect(page.getByTestId("get-started")).toBeVisible({ timeout: 30_000 });
  await expect.poll(() => new URL(page.url()).search).toBe("");
  await expect(page.getByTestId("connect-work")).toHaveCount(0);
  expect(asked).not.toContain("/api/shell/connect");
});

test("a failed read of the steps says so, and Try again opens the panel", async ({ page }) => {
  test.setTimeout(120_000);
  const held: Held = { down: false, stepsDown: true };
  await stub(page, held);
  await page.goto(LINK);
  await expect(page.getByText("Connect your work did not load.").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("connect-work")).toHaveCount(0);
  held.stepsDown = false;
  // A later focus reads the steps again. It never opens the panel that nobody asks for now.
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByTestId("get-started")).toBeVisible();
  await expect(page.getByTestId("connect-work")).toHaveCount(0);
  // Base UI keeps an error toast out of the role tree until it has focus, so find the act by its text.
  await page.getByText("Try again", { exact: true }).click();
  await expect(page.getByTestId("connect-work").locator("li")).toHaveCount(4);
  await expect(page.getByText("Connect your work did not load.")).toHaveCount(0);
});

test("the failure toast leaves with the page, because its act needs the card", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { down: false, stepsDown: true });
  await page.goto(LINK);
  await expect(page.getByText("Connect your work did not load.").first()).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "Projects", exact: true }).first().click();
  await expect(page).toHaveURL(/\/projects/, { timeout: 60_000 });
  await expect(page.getByText("Connect your work did not load.")).toHaveCount(0);
});

test("the panel waits for the pref, so it never jumps from its own place into the card", async ({ page }) => {
  test.setTimeout(120_000);
  await page.addInitScript(() => {
    new MutationObserver(() => {
      if (document.querySelector('[data-testid="connect-work-alone"]')) document.documentElement.dataset.sawAlone = "1";
    }).observe(document, { childList: true, subtree: true });
  });
  await stub(page, { down: false, prefsDelay: 2_000 });
  await page.goto(LINK);
  await expect(page.getByTestId("get-started").getByTestId("connect-work").locator("li")).toHaveCount(4, { timeout: 30_000 });
  expect(await page.evaluate(() => document.documentElement.dataset.sawAlone)).toBeUndefined();
});

for (const [name, path, opens] of [["Home", "/", true], ["the link", LINK, false]] as const) {
  test(`a chat-first phone: ${name} ${opens ? "opens the chat" : "keeps the chat closed"}`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.addInitScript(() => {
      for (const k of ["cc-shell-chat", "cc-shell-chat-first"]) localStorage.setItem(k, "1");
    });
    await stub(page, { down: false });
    await page.goto(path);
    await expect(page.getByTestId("get-started")).toBeAttached({ timeout: 30_000 });
    const sheet = page.locator('[data-panel-form="sheet"][data-panel-phase="open"]');
    if (opens) return expect(sheet).toHaveCount(1, { timeout: 15_000 });
    await expect(page.getByTestId("connect-work").locator("li")).toHaveCount(4);
    await page.waitForTimeout(3_000);
    await expect(sheet).toHaveCount(0);
  });
}
