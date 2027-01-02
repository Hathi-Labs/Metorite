import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * NDG-4 (task 7006, `proactive_reach.md` §19.1): "Open chat" of a "Needs you"
 * item, and one item on two surfaces.
 *
 *   1. The chat opens beside My Day, with the item under its first message.
 *      Mutation: drop `<ItemChatCard>` from `AgentChat.tsx`.
 *   2. An act in the chat closes the card on My Day, and the reverse.
 *      Mutation: give the chat a store of its own (`marked={new Set()}`).
 *   3. On a phone, the act is in the "···" menu, and the chat covers the page.
 *      Mutation: drop `onOpenChat` from `PhoneRowMenu`.
 *   4. A row of the new-chat list opens the chat of the item (NDG-1).
 *      Mutation: return the `href` for an item with `openChat`.
 *   5. With the marks off, My Day has no such act.
 *
 * No gateway runs here. The page answers each read, and it writes nothing.
 * The rules are in `src/lib/shell/itemChat.test.tsx`.
 */

const CHAT = "c0000000-0000-4000-8000-000000000001";
const ROW = `item-${"a".repeat(32)}`;
const TITLE = "Kim asked you about the venue";
const KNOWN = ["/tasks", "/calendar", "/email", "/projects", "/people", "/chat"];
const CARD = {
  signal_id: "tasks:t-1", app: "projects", kind: "notification", folded: [], group: "needs_you", score: 9,
  title: TITLE, why: "Can you confirm the venue by Friday?", at: null, href: "/projects?task=t-1", state: "seen",
  state_fp: "00c0ffee", facts: {},
  acts: [{ id: "read", label: "Mark read", way: "tap", act: "read", act_ref: "n-1", href: null }],
};

interface Store {
  opened: unknown[];
  read: number;
}

async function setup(page: Page, marks = true): Promise<Store> {
  const store: Store = { opened: [], read: 0 };
  await page.addInitScript(() => {
    for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-shell-chat", "cc-shell-chat-first", "cc-shell-dock", "cc-my-day", "cc-my-day-feed"]) {
      localStorage.setItem(k, "1");
    }
    // A phone starts in the chat. These tests start on My Day.
    sessionStorage.setItem("cc-shell-chat-landed", "1");
  });
  const now = new Date().toISOString();
  await page.route("**/api/**", async (route: Route) => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/api/shell/feed/open-chat") {
      store.opened.push(route.request().postDataJSON());
      return json({ session_id: CHAT, href: `/chat?do=open-chat&fill.session=${CHAT}`, created: true, closed: false });
    }
    if (path === "/api/shell/feed") {
      const cards = store.read ? [] : [marks ? { ...CARD, open_chat: true, chat_row: ROW } : CARD];
      return json({ cards, groups: cards.length ? [{ id: "needs_you", count: 1 }] : [], needs: null, sources: { projects: "ok" }, capped: [], handled: [], handled_ok: true });
    }
    if (path === "/api/shell/needs") return json({ count: 0, total: 0, items: [], sources: {}, totals: {}, capped: [] });
    if (path.startsWith("/api/projects/notifications")) {
      if (method === "POST") store.read += 1;
      return json({ rows: [], total: 0, unread: { total: 0, mentions: 0 }, updated: 1 });
    }
    if (path === `/api/chat/sessions/${CHAT}/messages`) {
      return json([{ id: ROW, role: "assistant", content: `This needs you: «${TITLE}»\n\nWhat do you want to do?`, timestamp: Date.now() }]);
    }
    if (path === "/api/chat/sessions" && method === "GET") {
      return json([{ id: CHAT, agentName: "orchestrator", title: TITLE, messageCount: 1, createdAt: now, updatedAt: now, isOwner: true, participantCount: 1, isItemChat: true, hasUserMessage: false }]);
    }
    if (path === "/api/chat/active-sessions" || path === "/api/agent/list") return json([]);
    if (path === "/api/auth/me/shell") return json({ preset: "engineer", answered: "answered", pins: KNOWN, known: KNOWN, new_chat_items: true, cardOrder: null, newOrder: null });
    if (path === "/api/auth/me") {
      return json({
        authenticated: true, email: "asha@example.com", name: "Asha Rao", is_active: true, is_admin: false,
        features: ["tasks", "projects", "email", "chat", "people"], permissions: [], capabilities: [], roles: ["member"],
        agents: ["orchestrator"], organization: { id: "org1", slug: "acme", display_name: "Acme" },
      });
    }
    if (path === "/api/auth/session") return json({ user: { email: "asha@example.com", name: "Asha Rao" }, expires: "2099-01-01T00:00:00.000Z" });
    if (path === "/api/health") return json({ gateway: "up" });
    if (path === "/api/accounts") return json({ enabled: false });
    if (path === "/api/models/all") return json({ models: [], source: "mock" });
    return json({ detail: "Not Found" }, 404);
  });
  await page.goto("/");
  await expect(page.getByTestId("my-day-feed").getByText(TITLE)).toBeVisible({ timeout: 60_000 });
  return store;
}

/** A picture for a person, only when `ITEM_CHAT_SHOTS` names a folder. */
const shot = async (page: Page, name: string) => {
  if (process.env.ITEM_CHAT_SHOTS) await page.screenshot({ path: `${process.env.ITEM_CHAT_SHOTS}/${name}.png`, animations: "disabled" });
};

const day = (page: Page) => page.getByTestId("my-day-feed");
const inChat = (page: Page) => page.locator("[data-item-chat-card]");

test("the chat opens beside My Day, and an act in it closes the card", async ({ page }) => {
  const store = await setup(page);
  await day(page).getByRole("button", { name: `Open chat: ${TITLE}` }).click();
  await expect(inChat(page).getByRole("button", { name: `Mark read: ${TITLE}` })).toBeVisible();
  expect(store.opened).toEqual([{ signal_id: "tasks:t-1" }]);
  await expect(day(page).getByText(TITLE)).toBeVisible();
  await shot(page, "desktop-open");
  // By key, so the focus must go to the line that takes the place of the card.
  await inChat(page).getByRole("button", { name: `Mark read: ${TITLE}` }).press("Enter");
  await expect(day(page).getByText(TITLE)).toHaveCount(0);
  await expect(page.locator("[data-item-chat-closed]")).toBeFocused();
  await shot(page, "desktop-closed");
  expect(store.read).toBe(1);
});

test("an act on My Day closes the item in the chat", async ({ page }) => {
  await setup(page);
  await day(page).getByRole("button", { name: `Open chat: ${TITLE}` }).click();
  await expect(inChat(page)).toBeVisible();
  await day(page).getByRole("button", { name: `Mark read: ${TITLE}` }).click();
  await expect(page.locator("[data-item-chat-closed]")).toBeVisible();
  await expect(inChat(page)).toHaveCount(0);
});

test("a phone has the act in the menu, and the chat covers the page", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await setup(page);
  await day(page).getByRole("button", { name: `More for ${TITLE}` }).click();
  await shot(page, "phone-menu");
  await page.getByRole("menuitem", { name: "Open chat" }).click();
  await expect(inChat(page)).toBeInViewport();
  await shot(page, "phone-open");
  // The sheet covers My Day: a press at the card reaches the chat.
  expect(await page.evaluate(() => document.elementFromPoint(195, 300)?.closest("[data-assistant]") !== null)).toBe(true);
});

test("a row of a new chat opens the chat of the item", async ({ page }) => {
  const store = await setup(page);
  await page.evaluate(() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "j", ctrlKey: true })));
  await page.locator("[data-new-chat-open-item]").click();
  await expect(inChat(page)).toBeVisible();
  expect(store.opened).toEqual([{ signal_id: "tasks:t-1" }]);
});

test("with the marks off, My Day has no such act", async ({ page }) => {
  await setup(page, false);
  await expect(day(page).getByRole("button", { name: /^Open chat/ })).toHaveCount(0);
});
