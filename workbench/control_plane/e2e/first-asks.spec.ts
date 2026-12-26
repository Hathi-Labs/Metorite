import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * OB-10, the three first asks of a new member (`onboarding.md` §12.2, task
 * 1345). The gateway is stubbed at the Next routes. The table and the show
 * rule have their cases in `src/lib/shell/firstAsks.test.ts`.
 */

const MEMBER = {
  authenticated: true,
  email: "asha@example.com",
  name: "Asha Rao",
  is_active: true,
  is_admin: false,
  features: ["tasks", "projects", "chat", "crm"],
  permissions: [],
  capabilities: [],
  roles: ["member"],
  agents: ["orchestrator"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};
const KNOWN = ["/tasks", "/projects", "/chat"];
const LAYOUT = {
  preset: "sales-manager", answered: "answered", pins: KNOWN, known: KNOWN, cardOrder: null, newOrder: null,
  chat_first_message_at: null,
};
const SALES = ["Which deals went quiet this week?", "Plan my customer calls", "Write a follow-up to a customer"];
const NEW_HIRE = ["What should I do first?", "Show my open tasks", "What can you do for me?"];
const FIXED = ["What can you help me with?", "Summarize recent activity across the company", "Create a task in Projects"];

interface Options {
  layout?: Record<string, unknown>;
  card?: boolean;
  chats?: unknown[];
  /** The layout read fails, so nobody knows whether the member answered. */
  failLayout?: boolean;
}

async function setup(page: Page, opts: Options = {}) {
  const sent: string[] = [];
  let layout: Record<string, unknown> = { ...LAYOUT, ...opts.layout };
  await page.addInitScript((card) => {
    for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-shell-chat", "cc-shell-chat-first", "cc-my-day"])
      localStorage.setItem(k, "1");
    if (card) localStorage.setItem("cc-get-started-card", "1");
  }, opts.card !== false);
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/api/agent/chat") {
      const body = req.postDataJSON() as { message?: string; reconnect?: boolean };
      if (body.reconnect) return json({}, 404);
      sent.push(body.message ?? "");
      const lines = [
        { type: "message_start", messageId: "m-1" },
        { type: "delta", content: "You have no deals yet. Shall I add the first one?", messageId: "m-1" },
        { type: "message_end", messageId: "m-1" },
        { type: "done" },
      ];
      return route.fulfill({
        status: 200, contentType: "text/event-stream",
        body: lines.map((l) => `data: ${JSON.stringify(l)}\n\n`).join(""),
      });
    }
    if (path === "/api/auth/me/shell") {
      if (opts.failLayout) return json({ detail: "down" }, 500);
      if (req.method() !== "GET") layout = { ...layout, ...(req.postDataJSON() as object) };
      return json(layout);
    }
    if (path === "/api/auth/me/assistant-profile") return json({ enabled: false });
    if (path === "/api/auth/me") return json(MEMBER);
    if (path === "/api/auth/session")
      return json({ user: { email: MEMBER.email, name: MEMBER.name }, expires: "2099-01-01T00:00:00.000Z" });
    if (path === "/api/shell/setup") return json({ steps: [] });
    if (path === "/api/shell/feed/prefs") return json({});
    if (path === "/api/shell/feed")
      return json({ cards: [], groups: [], handled: [], handled_ok: true, needs: null, sources: { tasks: "ok" }, capped: [] });
    if (path === "/api/shell/needs")
      return json({ count: 0, total: 0, items: [], sources: { tasks: "ok" }, totals: {}, capped: [] });
    if (path === "/api/brief/today") return json({ detail: "No brief." }, 404);
    if (path === "/api/health") return json({ gateway: "up" });
    if (path === "/api/models/all") return json({ models: [], source: "mock" });
    if (path === "/api/chat/suggestions") return json({ suggestions: [] });
    if (path === "/api/chat/sessions" && req.method() === "GET") return json(opts.chats ?? []);
    if (path.startsWith("/api/projects/notifications")) return json({ rows: [], total: 0, unread: { total: 0, mentions: 0 } });
    if (/^\/api\/(notes|chat|agent|apps|agents|memory|integrations|email\/accounts)\b/.test(path)) return json([]);
    return json({ rows: [], items: [], total: 0 });
  });
  return { sent, mark: () => layout.chat_first_message_at };
}

/**
 * Proves an absence. A count of zero passes at once, before the page had the
 * time to draw, so this waits for the page and then gives the asks 2 seconds.
 */
async function expectNoAsks(page: Page) {
  await expect(page.getByTestId("my-day-summary")).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(2_000);
  await expect(page.getByTestId("first-asks")).toHaveCount(0);
}

const asks = (page: Page) => page.getByTestId("first-asks").getByRole("button");
const panel = (page: Page) => page.locator("section[data-assistant]");
const panelPills = (page: Page) =>
  panel(page).getByText("Try asking", { exact: true }).locator("xpath=following-sibling::div[1]//button");

async function openPanel(page: Page) {
  const toggle = page.getByRole("button", { name: "Open the chat beside the page" });
  await expect(toggle).toBeVisible({ timeout: 60_000 });
  await expect(async () => {
    if (await toggle.isVisible()) await toggle.click();
    await expect(panel(page)).toHaveAttribute("data-panel-phase", "open", { timeout: 4_000 });
  }).toPass({ timeout: 60_000 });
}

test.describe("the three first asks (OB-10)", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("My Day shows the asks of the welcome answer. A click sends one, and they leave for good", async ({ page }) => {
    // The first page of a cold server is slow, and the waits below need more than the 45 s default.
    test.setTimeout(120_000);
    const { sent, mark } = await setup(page);
    await page.goto("/");
    await expect(asks(page)).toHaveText(SALES, { timeout: 60_000 });
    await asks(page).nth(0).click();
    await expect.poll(() => sent, { timeout: 30_000 }).toEqual([
      "Which of my deals went quiet this week? If I have no deals yet, help me add the first one.",
    ]);
    await expect(panel(page).getByText("You have no deals yet.").first()).toBeVisible();
    await expect(page.getByTestId("first-asks")).toHaveCount(0);
    // The server holds the mark, so they stay away after a reload.
    await expect.poll(mark, { timeout: 15_000 }).toBeTruthy();
    await page.reload();
    await expectNoAsks(page);
  });

  test("the empty chat shows the same asks, and a click sends one", async ({ page }) => {
    const { sent } = await setup(page);
    await page.goto("/");
    await expect(asks(page)).toHaveText(SALES, { timeout: 60_000 });
    await openPanel(page);
    await expect(panelPills(page)).toHaveText(SALES, { timeout: 30_000 });
    // The page does not repeat what the open chat shows.
    await expect(page.getByTestId("first-asks")).toHaveCount(0);
    await panelPills(page).nth(1).click();
    await expect.poll(() => sent, { timeout: 30_000 }).toEqual([
      "Help me plan my customer calls for this week. Ask me who I must talk to and why.",
    ]);
  });

  test("a member who skipped the question gets the asks of the role, less the app they do not hold", async ({ page }) => {
    await setup(page, { layout: { preset: null, answered: "skipped", pins: null, known: null } });
    await page.goto("/");
    await expect(asks(page)).toHaveText(NEW_HIRE, { timeout: 60_000 });
  });

  test("a new member answers the question, and the asks of that answer show", async ({ page }) => {
    await setup(page, { layout: { preset: null, answered: null, pins: null, known: null } });
    await page.goto("/");
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("first-asks")).toHaveCount(0);
    await dialog.getByRole("button", { name: "Plan campaigns and content" }).click();
    // One dialog (OB-4): the answer closes it, and My Day shows the asks.
    await expect(dialog).toHaveCount(0);
    await expect(asks(page)).toHaveText(["Plan a campaign with me", "Give me ten content ideas", "Draft a launch announcement"]);
  });

  test("a layout that does not load gives the fixed list, never the asks of a guess", async ({ page }) => {
    await setup(page, { failLayout: true });
    await page.goto("/");
    await openPanel(page);
    await expect(panelPills(page)).toHaveText(FIXED, { timeout: 30_000 });
    await expect(page.getByTestId("first-asks")).toHaveCount(0);
  });

  test("a member with an older chat sees no asks on My Day", async ({ page }) => {
    const { mark } = await setup(page, {
      chats: [{ id: "old-1", title: "Old", agentName: "orchestrator", createdAt: 1, updatedAt: 1, messageCount: 2, hasUserMessage: true }],
    });
    await page.goto("/");
    // The list says that the member wrote, so the page stamps the mark.
    await expect.poll(mark, { timeout: 60_000 }).toBeTruthy();
    await expectNoAsks(page);
  });

  test("with the flag off, My Day shows no asks and the chat keeps its fixed list", async ({ page }) => {
    await setup(page, { card: false });
    await page.goto("/");
    await openPanel(page);
    await expect(panelPills(page)).toHaveText(FIXED, { timeout: 30_000 });
    await expect(page.getByTestId("first-asks")).toHaveCount(0);
  });
});
