import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * The first-run tour's entries (WS-OB GD-5a, `assistant_guide.md` §4.1, §7).
 *
 *   a. A founder presses "Show me around" in the welcome step. The dialog
 *      closes at once, the tour runs to "5 of 5", the last stop offers the
 *      apps, and a chip ends the tour and opens its app. One key-only write
 *      stamps `tour_seen_at`.
 *   b. A member opens the account menu and presses "Take the tour". The menu
 *      closes, the tour runs to the end, and End ends it. A reload starts
 *      nothing.
 *   c. A founder who presses "Explore on my own first" gets no tour.
 *   e. Where the first visit has ONE dialog (OB-4), a founder and an invited
 *      member press "Show me around" beside "Skip for now" (GD-5b). The dialog
 *      stores the skip, and the tour runs.
 *   f. The tour runs from the Help group and from the chat (GD-5b).
 *   d. With `guide` false, or not in the answer, no entry shows, and
 *      `?guide=home.tour` starts nothing.
 *
 * No gateway runs here. `/api/auth/me/shell` is an in-memory store that
 * merges a key-only write, as `routes/admin/me.py` does, and answers `guide`
 * as the gateway's `GUIDE_ORGS` would.
 */

const SESSION = {
  user: { email: "priya@example.com", name: "Priya Shah" },
  expires: "2099-01-01T00:00:00.000Z",
};

const MEMBER = {
  authenticated: true,
  email: "priya@example.com",
  is_active: true,
  is_admin: false,
  features: ["tasks", "projects", "email", "chat", "people", "approvals"],
  permissions: [],
  capabilities: [],
  roles: ["member"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};
const FOUNDER = { ...MEMBER, is_admin: true, roles: ["owner"] };

const SKIPPED = {
  preset: null,
  answered: "skipped",
  pins: null,
  known: null,
  cardOrder: null,
  newOrder: null,
  chat_first_message_at: null,
  tour_seen_at: null,
  // These members were greeted already (WS-BUD BUD-1). This spec is about the
  // tour's entries, so no hello opens the panel over them. `buddy-hello.spec.ts`
  // owns the hello.
  buddy_hello_at: "2026-11-01T12:00:00.000Z",
};
const SERVER_TIME = "2026-11-02T12:00:00.000Z";

interface Store {
  puts: Record<string, unknown>[];
}

async function stub(
  page: Page,
  opts: { me?: unknown; guide?: boolean | "missing"; neverAsked?: boolean; setup?: "open" | "done"; greeted?: boolean } = {},
): Promise<Store> {
  const store: Store = { puts: [] };
  // `neverAsked`: the server holds no answer, so the welcome picker opens.
  let layout: Record<string, unknown> = { ...SKIPPED, ...(opts.neverAsked ? { answered: null } : {}) };
  // `greeted: false`: a new member. The landing then waits for the chat list before it decides.
  if (opts.greeted === false) layout = { ...layout, buddy_hello_at: null };
  const guide = opts.guide ?? true;
  // `setup`: the Get started card is on, with this status for its one step.
  if (opts.setup) await page.addInitScript(() => localStorage.setItem("cc-get-started-card", "1"));
  await page.addInitScript(() => {
    localStorage.setItem("cc-shell-bar", "1");
    localStorage.setItem("cc-shell-nav", "1");
    localStorage.setItem("cc-shell-chat", "1");
    localStorage.setItem("cc-shell-chat-first", "1");
    localStorage.setItem("cc-my-day", "1");
    localStorage.removeItem("cc-sidebar-collapsed");
  });
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/api/auth/me/shell") {
      if (req.method() === "PUT") {
        const body = (req.postDataJSON() ?? {}) as Record<string, unknown>;
        store.puts.push(body);
        // The gateway merges marks alone, and stamps the tour with its own time.
        layout = { ...layout, ...body, ...(body.tour_seen_at ? { tour_seen_at: SERVER_TIME } : {}) };
      }
      return json(guide === "missing" ? layout : { ...layout, guide });
    }
    if (path === "/api/auth/me") return json(opts.me ?? MEMBER);
    if (path === "/api/auth/session") return json(SESSION);
    if (path === "/api/health") return json({ gateway: "up" });
    if (path === "/api/accounts") return json({ enabled: false });
    if (path === "/api/settings/branding") return json({ logo: null, updatedBy: "", updatedAt: "" });
    if (path === "/api/shell/setup" && opts.setup)
      return json({ steps: [{ id: "connect_email", app: "email", status: opts.setup, done_at: null }] });
    if (path === "/api/shell/feed/prefs") return json({});
    if (path === "/api/shell/needs") return json({ count: 0, total: 0, items: [], sources: {} });
    if (path.startsWith("/api/projects/my/")) return json({ rows: [], total: 0 });
    return json([]);
  });
  return store;
}

const ring = (page: Page) => page.locator("[data-guide-ring]");
const card = (page: Page) => page.locator("[data-guide-card]");
const stored = (page: Page) => page.evaluate(() => sessionStorage.getItem("metorite.guide.v1"));
const welcome = (page: Page) => page.getByRole("dialog", { name: "Your organization is ready" });
const aside = (page: Page) => page.locator("aside[data-collapsed]");
const accountTrigger = (page: Page) => aside(page).getByRole("button", { name: /^Account and settings: / });
const accountMenu = (page: Page) => page.getByRole("dialog", { name: "Account and settings" });
const tourPuts = (store: Store) => store.puts.filter((p) => "tour_seen_at" in p);

/**
 * The three welcome buttons stand in one column of equal width: no row wraps,
 * so none stands alone (desktop and 390 px).
 */
async function expectCleanButtons(page: Page): Promise<void> {
  const names = ["Explore on my own first", "Show me around", "Invite my team"];
  const boxes = [];
  for (const name of names) boxes.push((await welcome(page).getByRole("button", { name }).boundingBox())!);
  for (let i = 1; i < boxes.length; i++) {
    expect(boxes[i].y).toBeGreaterThan(boxes[i - 1].y + boxes[i - 1].height - 1);
    expect(Math.abs(boxes[i].x - boxes[0].x)).toBeLessThan(2);
    expect(Math.abs(boxes[i].width - boxes[0].width)).toBeLessThan(2);
  }
}

/**
 * Next through the stops, from `from` to 5 of 5. ONE tour card carries every
 * stop, in the guide's top layer, outside the chat. The last stop's card also
 * carries the chips.
 */
async function nextTo5(page: Page, from: number): Promise<void> {
  for (let i = from; i < 5; i++) {
    await expect(card(page)).toHaveCount(1);
    await expect(card(page)).toContainText(`${i} of 5`);
    // A plain click, as a member makes it.
    await card(page).getByRole("button", { name: "Next" }).click();
  }
  await expect(card(page)).toContainText("5 of 5");
  await expect(ring(page)).toBeVisible();
  // The chat draws nothing for the tour.
  await expect(page.locator("[data-assistant] [data-guide-card]")).toHaveCount(0);
}

test.use({ viewport: { width: 1280, height: 860 } });

test("a founder: Show me around closes the welcome, runs to 5 of 5, and a chip opens its app", async ({ page }) => {
  const store = await stub(page, { me: FOUNDER });
  await page.goto("/?welcome=new-org");
  await expect(welcome(page)).toBeVisible();
  // Nothing starts before the founder presses the button (D-GD-1).
  await expect(ring(page)).toHaveCount(0);
  await expectCleanButtons(page);
  await welcome(page).getByRole("button", { name: "Show me around" }).click();

  // The dialog closes at once, by the path of "Explore on my own first".
  await expect(page.getByRole("dialog", { name: "Your organization is ready" })).toHaveCount(0, { timeout: 1_000 });
  await expect(page).toHaveURL(/localhost:\d+\/$/);
  await expect(ring(page)).toBeVisible();
  await expect(card(page)).toContainText("Your apps live here");

  await nextTo5(page, 1);
  // The last stop: the tour card offers the member's apps.
  const chips = card(page).locator("[data-guide-chips]");
  await expect(chips).toBeVisible();
  // Every chip is in the window and on top: nothing covers it.
  for (const b of await chips.getByRole("button").all()) {
    const box = await b.boundingBox();
    expect(box).not.toBeNull();
    const top = await page.evaluate(
      ([x, y]) => document.elementFromPoint(x, y)?.closest("[data-guide-chips]") !== null,
      [box!.x + box!.width / 2, box!.y + box!.height / 2],
    );
    expect(top).toBe(true);
  }
  const labels = await chips.getByRole("button").allTextContents();
  expect(labels.length).toBeGreaterThan(0);
  expect(labels.length).toBeLessThanOrEqual(6);
  expect(labels).toContain("Projects");
  // A preview pane, and a pane the member does not hold, give no chip.
  expect(labels).not.toContain("CRM");

  // The tour started once, so one key-only write stamped it.
  expect(tourPuts(store)).toHaveLength(1);
  expect(Object.keys(tourPuts(store)[0])).toEqual(["tour_seen_at"]);

  await chips.getByRole("button", { name: "Projects" }).click();
  // A cold dev server compiles /projects on this first visit.
  await expect(page).toHaveURL(/\/projects$/, { timeout: 30_000 });
  await expect(ring(page)).toHaveCount(0);
  await expect(card(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
});

test("a member on another page: Take the tour goes to / and stop 4 rings My Day", async ({ page }) => {
  await stub(page);
  await page.goto("/projects");
  await expect(aside(page)).toBeVisible();
  await accountTrigger(page).click();
  await accountMenu(page).getByRole("button", { name: "Take the tour" }).click();
  await expect(accountMenu(page)).toHaveCount(0);
  // The row navigates to the guide link and does not start the tour in place.
  await expect(page).toHaveURL(/localhost:\d+\/$/);
  await expect(card(page)).toContainText("1 of 5");

  // Stop 4 rings My Day, which lives on `/`. The tour used to miss it from here.
  await card(page).getByRole("button", { name: "Next" }).click();
  await card(page).getByRole("button", { name: "Next" }).click();
  await expect(card(page)).toContainText("3 of 5");
  await card(page).getByRole("button", { name: "Next" }).click();
  await expect(card(page)).toContainText("4 of 5");
  await expect(card(page)).not.toContainText("can't point");
  const target = page.locator('[data-guide="home.my-day"]');
  await expect(target).toBeVisible();
  await expect(ring(page)).toBeVisible();
  // The ring is on My Day (its box, held inside the window). The panel opens under a
  // transition, so the two boxes agree once it settles.
  await expect
    .poll(async () => {
      const rr = (await ring(page).boundingBox())!;
      const tt = (await target.boundingBox())!;
      return Math.abs(rr.x - Math.max(4, tt.x - 4));
    })
    .toBeLessThan(3);
  const r = (await ring(page).boundingBox())!;
  const vp = page.viewportSize()!;
  expect(r.x).toBeGreaterThanOrEqual(0);
  expect(r.y).toBeGreaterThanOrEqual(0);
  expect(r.x + r.width).toBeLessThanOrEqual(vp.width);
  expect(r.y + r.height).toBeLessThanOrEqual(vp.height);
});

// GD-5b: stop 4 names the setup steps only while My Day lists one.
const STEPS_LINE = "The card lists the setup steps left.";
const live = (page: Page) => page.locator("[data-guide-live]");
async function toStop4(page: Page) {
  await page.goto("/?guide=home.tour");
  await expect(card(page)).toContainText("1 of 5");
  for (let i = 0; i < 3; i++) await card(page).getByRole("button", { name: "Next" }).click();
  await expect(card(page)).toContainText("4 of 5");
  await expect(card(page)).toContainText("Your day starts here.");
  await expect(ring(page)).toBeVisible();
}

test("stop 4 names the Get started steps while the card lists one, and drops the line when the list goes", async ({ page }) => {
  await stub(page, { setup: "open" });
  await toStop4(page);
  await expect(page.locator('[data-guide="home.get-started"]')).toBeVisible();
  await expect(card(page)).toContainText(`Your day starts here. ${STEPS_LINE}`);
  await expect(live(page)).toHaveText(`Your day starts here. ${STEPS_LINE}`);
  // The next stop has its own words only.
  await card(page).getByRole("button", { name: "Next" }).click();
  await expect(card(page)).toContainText("5 of 5");
  await expect(card(page)).not.toContainText(STEPS_LINE);
  await card(page).getByRole("button", { name: "Back" }).click();
  await expect(card(page)).toContainText(STEPS_LINE);
  // The list leaves the page while the stop is up.
  await page.getByTestId("get-started").evaluate((el) => ((el as HTMLElement).style.display = "none"));
  await expect(card(page)).not.toContainText(STEPS_LINE);
  await expect(card(page)).toContainText("Your day starts here.");
});

for (const [name, setup] of [["is off", undefined], ["says You're set up", "done"]] as const) {
  test(`stop 4 says nothing of steps when the Get started card ${name}`, async ({ page }) => {
    await stub(page, { setup });
    await toStop4(page);
    // The state under test is on the page: no card, or the card with no open step.
    if (setup) await expect(page.getByTestId("get-started-set-up")).toBeVisible();
    else await expect(page.getByTestId("get-started")).toHaveCount(0);
    // Longer than the poll of `useAnchorShown`.
    await page.waitForTimeout(700);
    await expect(card(page)).not.toContainText(STEPS_LINE);
    await expect(live(page)).toHaveText("Your day starts here.");
  });
}

test("a setup list that arrives while stop 4 is up adds its line, and leaves the first sentence alone", async ({ page }) => {
  await stub(page, { setup: "open" });
  let release = () => {};
  const held = new Promise<void>((r) => (release = r));
  await page.route("**/api/shell/setup", async (route) => {
    await held;
    await route.fallback();
  });
  await toStop4(page);
  await expect(live(page)).toHaveText("Your day starts here.");
  // Not atomic, and the first sentence keeps its own node: a screen reader reads only the new one.
  await expect(live(page)).toHaveAttribute("aria-atomic", "false");
  const first = (await live(page).locator("span").first().elementHandle())!;
  release();
  await expect(card(page)).toContainText(`Your day starts here. ${STEPS_LINE}`);
  await expect(live(page)).toHaveText(`Your day starts here. ${STEPS_LINE}`);
  expect(await first.evaluate((el) => el.isConnected && el.textContent)).toBe("Your day starts here.");
});

// ── GD-5b: the one welcome dialog of OB-4 ───────────────────────────────────

const oneDialog = (page: Page) => page.getByRole("dialog", { name: "Welcome to Acme" });

for (const [who, me, address] of [
  ["a founder", FOUNDER, "/?welcome=new-org"],
  ["an invited member", MEMBER, "/"],
] as const) {
  test(`${who}: Show me around in the one dialog stores the skip, and the tour runs to the end`, async ({ page }) => {
    const store = await stub(page, { me, neverAsked: true, setup: "open" });
    await page.goto(address);
    await expect(oneDialog(page).getByRole("button", { name: "Skip for now" })).toBeVisible();
    // The dialog holds the tour back until the member asks for it.
    await expect(card(page)).toHaveCount(0);
    await oneDialog(page).getByRole("button", { name: "Show me around" }).click();
    await expect(page.getByRole("dialog", { name: /^Welcome to/ })).toHaveCount(0, { timeout: 1_000 });
    await expect(page).toHaveURL(/localhost:\d+\/$/);
    await nextTo5(page, 1);
    await card(page).getByRole("button", { name: "Done" }).click();
    await expect(card(page)).toHaveCount(0);
    expect(tourPuts(store)).toHaveLength(1);
    const layouts = store.puts.filter((p) => "answered" in p);
    expect(layouts).toHaveLength(1);
    expect(layouts[0]).toMatchObject({ answered: "skipped", preset: null });
    // The two writes keep each other: nothing asks again, and nothing starts again.
    await page.reload();
    await expect(page.getByTestId("get-started")).toBeVisible();
    await page.waitForTimeout(800);
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(card(page)).toHaveCount(0);
  });
}

test("the one dialog on a deep link: Show me around goes to / and stop 4 rings My Day", async ({ page }) => {
  const store = await stub(page, { neverAsked: true, setup: "open" });
  await page.goto("/projects");
  await oneDialog(page).getByRole("button", { name: "Show me around" }).click();
  await expect(page).toHaveURL(/localhost:\d+\/$/);
  await expect(card(page)).toContainText("1 of 5");
  for (const stop of ["2 of 5", "3 of 5", "4 of 5"]) {
    await card(page).getByRole("button", { name: "Next" }).click();
    await expect(card(page)).toContainText(stop);
  }
  await expect(card(page)).not.toContainText("can't point");
  await expect(ring(page)).toBeVisible();
  expect(store.puts.filter((p) => "answered" in p)).toHaveLength(1);
});

test("the one dialog has no Show me around with the guide off, nor when a member changes the layout", async ({ page }) => {
  await stub(page, { neverAsked: true, setup: "open", guide: false });
  await page.goto("/");
  await expect(oneDialog(page).getByRole("button", { name: "Skip for now" })).toBeVisible();
  await expect(oneDialog(page).getByRole("button", { name: "Show me around" })).toHaveCount(0);
  const again = await page.context().newPage();
  await stub(again, { setup: "open" });
  await again.goto("/");
  await accountTrigger(again).click();
  await accountMenu(again).getByRole("button", { name: "Change my layout" }).click();
  await expect(again.getByRole("button", { name: "Keep my layout" })).toBeVisible();
  await expect(again.getByRole("button", { name: "Show me around" })).toHaveCount(0);
});

test("Take the tour in the Help group runs to the end (HLP-1)", async ({ page }) => {
  const store = await stub(page, { setup: "open" });
  await page.goto("/");
  await accountTrigger(page).click();
  // The Get started row proves that the menu has its Help group.
  await expect(accountMenu(page).getByRole("button", { name: "Get started", exact: true })).toBeVisible();
  await accountMenu(page).getByRole("button", { name: "Take the tour" }).click();
  await expect(accountMenu(page)).toHaveCount(0);
  await nextTo5(page, 1);
  await card(page).getByRole("button", { name: "Done" }).click();
  await expect(card(page)).toHaveCount(0);
  expect(tourPuts(store)).toHaveLength(1);
});

test("a chat answer that names the tour runs it to the end (GD-7)", async ({ page }) => {
  test.setTimeout(120_000);
  const store = await stub(page);
  await page.route("**/api/agent/chat", (route) => {
    const body = JSON.parse(route.request().postData() ?? "{}");
    if (body.reconnect) return route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
    const events = [
      { type: "message_start", messageId: "m-1" },
      { type: "custom", name: "guide", value: { guide_id: "home.tour" } },
      { type: "delta", content: "I will show you.", messageId: "m-1" },
      { type: "message_end", messageId: "m-1" },
      { type: "done" },
    ];
    return route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      body: events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Open the chat beside the page" }).click();
  const field = page.locator('[data-guide="chat.panel"]').getByRole("textbox", { name: /^Message / });
  // A cold dev server can drop the first Enter.
  await expect(async () => {
    await field.fill("Give me a tour");
    await field.press("Enter");
    await expect(card(page)).toContainText("1 of 5", { timeout: 10_000 });
  }).toPass({ timeout: 90_000 });
  await nextTo5(page, 1);
  await card(page).getByRole("button", { name: "Done" }).click();
  await expect(card(page)).toHaveCount(0);
  expect(tourPuts(store)).toHaveLength(1);
});

test("a member: Take the tour in the account menu runs to the end, and a reload starts nothing", async ({ page }) => {
  const store = await stub(page);
  await page.goto("/");
  await expect(page.locator('[data-guide="home.app-list"]')).toBeVisible();
  await accountTrigger(page).click();
  await accountMenu(page).getByRole("button", { name: "Take the tour" }).click();

  // The menu closes, then the tour starts.
  await expect(accountMenu(page)).toHaveCount(0);
  await expect(ring(page)).toBeVisible();
  await nextTo5(page, 1);
  await card(page).getByRole("button", { name: "End tour" }).click();
  await expect(ring(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
  expect(tourPuts(store)).toHaveLength(1);

  // A second visit: nothing starts by itself.
  await page.reload();
  await expect(page.locator('[data-guide="home.app-list"]')).toBeVisible();
  await page.waitForTimeout(800);
  await expect(ring(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
  // The row stays: the member may take the tour again.
  await accountTrigger(page).click();
  await expect(accountMenu(page).getByRole("button", { name: "Take the tour" })).toBeVisible();
});

test("a founder who explores on their own first gets no tour", async ({ page }) => {
  const store = await stub(page, { me: FOUNDER });
  await page.goto("/?welcome=new-org");
  await expect(welcome(page).getByRole("button", { name: "Show me around" })).toBeVisible();
  await welcome(page).getByRole("button", { name: "Explore on my own first" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0, { timeout: 1_000 });
  await page.waitForTimeout(800);
  await expect(ring(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
  expect(tourPuts(store)).toHaveLength(0);
});

for (const guide of [false, "missing"] as const) {
  test(`with guide ${guide === false ? "false" : "not in the answer"}: no button, no row, and ?guide= starts nothing`, async ({ page }) => {
    const store = await stub(page, { me: FOUNDER, guide });
    await page.goto("/?welcome=new-org");
    await expect(welcome(page)).toBeVisible();
    await expect(welcome(page).getByRole("button", { name: "Explore on my own first" })).toBeVisible();
    await expect(welcome(page).getByRole("button", { name: "Show me around" })).toHaveCount(0);
    await welcome(page).getByRole("button", { name: "Explore on my own first" }).click();

    await accountTrigger(page).click();
    await expect(accountMenu(page).getByRole("button", { name: "Change my layout" })).toBeVisible();
    await expect(accountMenu(page).getByRole("button", { name: "Take the tour" })).toHaveCount(0);
    await page.keyboard.press("Escape");

    await page.goto("/?guide=home.tour");
    await expect(page.locator('[data-guide="home.app-list"]')).toBeVisible();
    await page.waitForTimeout(800);
    await expect(ring(page)).toHaveCount(0);
    // The parameter still leaves the address, a moment after the host loads.
    await expect.poll(() => new URL(page.url()).search).toBe("");
    expect(await stored(page)).toBeNull();
    expect(tourPuts(store)).toHaveLength(0);
  });
}

test("End, then Take the tour again on / with no reload starts it, and Back then Reload does not", async ({ page }) => {
  await stub(page);
  await page.goto("/?guide=home.tour");
  await expect(card(page)).toContainText("1 of 5");
  // The router drops the parameter, so its own copy of the address changes too.
  await expect.poll(() => new URL(page.url()).search).toBe("");
  await card(page).getByRole("button", { name: "End tour" }).click();
  await expect(ring(page)).toHaveCount(0);

  // Same page, no reload: the account menu's row goes to /?guide=home.tour again.
  await accountTrigger(page).click();
  await accountMenu(page).getByRole("button", { name: "Take the tour" }).click();
  await expect(card(page)).toContainText("1 of 5");
  await expect.poll(() => new URL(page.url()).search).toBe("");
  await card(page).getByRole("button", { name: "End tour" }).click();
  await expect(ring(page)).toHaveCount(0);

  // Back and Reload do not bring the ended tour back.
  await page.goBack();
  await page.waitForTimeout(800);
  await expect(ring(page)).toHaveCount(0);
  expect(new URL(page.url()).search).toBe("");
  await page.reload();
  await expect(page.locator('[data-guide="home.app-list"]')).toBeVisible();
  await page.waitForTimeout(800);
  await expect(ring(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
});

test("the welcome picker holds ?guide=home.tour until it closes, then stop 1 rings", async ({ page }) => {
  await stub(page, { neverAsked: true });
  await page.goto("/?guide=home.tour");
  const picker = page.getByRole("dialog", { name: "What will you do most here?" });
  await expect(picker).toBeVisible();
  await page.waitForTimeout(1200);
  await expect(ring(page)).toHaveCount(0);
  await expect(card(page)).toHaveCount(0);
  await picker.getByRole("button", { name: "Skip for now" }).click();
  await expect(picker).toHaveCount(0);
  await expect(ring(page)).toBeVisible();
  await expect(card(page)).toContainText("1 of 5");
});

test("the last stop says Done and Done ends the tour", async ({ page }) => {
  await stub(page);
  await page.goto("/?guide=home.tour");
  await expect(card(page)).toContainText("1 of 5");
  await nextTo5(page, 1);
  await expect(card(page).getByRole("button", { name: "Next" })).toHaveCount(0);
  await card(page).getByRole("button", { name: "Done" }).click();
  await expect(ring(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
});

test("an anchor inside a dialog still gets the card above it, and the live region survives a Modal", async ({ page }) => {
  await stub(page);
  await page.goto("/?guide=home.tour");
  await nextTo5(page, 1);
  await expect(card(page)).toBeVisible();
  // Put the ringed field in a dialog: the card sits above it.
  await page.evaluate(() => {
    document.querySelector('[data-guide="chat.message-field"]')?.closest("div")?.setAttribute("role", "dialog");
    window.dispatchEvent(new Event("resize"));
  });
  await expect(card(page)).toHaveCount(1);
  // The card sits above a dialog (z-90), and its element is on top at its centre.
  const onTop = await page.evaluate(() => {
    const el = document.querySelector("[data-guide-card]") as HTMLElement;
    const r = el.getBoundingClientRect();
    return document.elementFromPoint(r.x + r.width / 2, r.y + 8)?.closest("[data-guide-card]") !== null;
  });
  expect(onTop).toBe(true);

  // A real Modal: "Change my layout" opens the welcome picker while the tour runs.
  await page.evaluate(() => document.querySelector('[data-guide="chat.message-field"]')?.closest("div")?.removeAttribute("role"));
  // The dev tools badge sits over the account avatar in a dev build, so the click is sent to the element.
  await accountTrigger(page).dispatchEvent("click");
  await accountMenu(page).getByRole("button", { name: "Change my layout" }).click();
  await expect(page.getByRole("dialog", { name: "What will you do most here?" })).toBeVisible();
  const hidden = await page.evaluate(() => {
    const live = document.querySelector("[data-guide-live]");
    for (let n: Element | null = live; n; n = n.parentElement) if (n.getAttribute("aria-hidden") === "true") return true;
    return live === null;
  });
  expect(hidden).toBe(false);
});

test.describe("phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test("a founder on a phone runs to 5 of 5, and a chip opens its app with the sheet out of the way", async ({ page }) => {
    await stub(page, { me: FOUNDER });
    await page.goto("/?welcome=new-org");
    await expectCleanButtons(page);
    await welcome(page).getByRole("button", { name: "Show me around" }).click();
    await expect(page.getByRole("dialog", { name: "Your organization is ready" })).toHaveCount(0, { timeout: 1_000 });
    // ONE card carries every stop on a phone too.
    for (let i = 0; i < 4; i++) {
      await expect(card(page)).toContainText(`${i + 1} of 5`);
      await card(page).getByRole("button", { name: "Next" }).click();
    }
    await expect(card(page)).toContainText("5 of 5");
    const chips = card(page).locator("[data-guide-chips]");
    await expect(chips).toBeVisible();
    // The card sits inside the window with its chips.
    const vp = page.viewportSize()!;
    const cb = (await card(page).boundingBox())!;
    expect(cb.x).toBeGreaterThanOrEqual(0);
    expect(cb.x + cb.width).toBeLessThanOrEqual(vp.width);
    expect(cb.y).toBeGreaterThanOrEqual(0);
    expect(cb.y + cb.height).toBeLessThanOrEqual(vp.height);
    await chips.getByRole("button", { name: "Projects" }).click();
    // A cold dev server compiles /projects on this first visit.
    await expect(page).toHaveURL(/\/projects$/, { timeout: 30_000 });
    await expect(ring(page)).toHaveCount(0);
    expect(await page.evaluate(() => document.querySelector('[data-assistant="full"]') === null)).toBe(true);
  });

  // GD-5c: these pages run with the chat-first flag on. The landing opens the assistant as a full sheet, and it
  // used to open over stop 1. For a new member it waits for the chat list, so it can come after the start.
  const sheet = (page: Page) => page.locator('[data-assistant="full"]');
  const slowChats = (page: Page) =>
    page.route("**/api/chat/sessions*", async (route) => {
      await new Promise((r) => setTimeout(r, 1_500));
      await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    });

  for (const [name, neverAsked, address] of [
    ["Show me around in the one dialog", true, "/"],
    ["a link to the tour", false, "/?guide=home.tour"],
  ] as const) {
    for (const greeted of [true, false]) {
      test(`${name}, ${greeted ? "a greeted member" : "a new member with a slow chat list"}: the chat-first sheet stays off stop 1`, async ({ page }) => {
        test.setTimeout(120_000);
        await stub(page, { neverAsked, greeted, setup: "open" });
        if (!greeted) await slowChats(page);
        await page.goto(address);
        if (neverAsked) await oneDialog(page).getByRole("button", { name: "Show me around" }).click();
        await expect(card(page)).toContainText("1 of 5", { timeout: 20_000 });
        // Longer than the slow list: a late landing open has its chance.
        await page.waitForTimeout(2_500);
        await expect(sheet(page)).toHaveCount(0);
        await expect(ring(page)).toBeVisible();
        // A reload in the middle of the tour resumes it, and the sheet stays away.
        await page.reload();
        await expect(card(page)).toContainText("1 of 5", { timeout: 20_000 });
        await page.waitForTimeout(2_500);
        await expect(sheet(page)).toHaveCount(0);
        await nextTo5(page, 1);
        await card(page).getByRole("button", { name: "Done" }).click();
        await expect(card(page)).toHaveCount(0);
      });
    }
  }

  test("with no tour, the chat-first sheet still opens on the landing", async ({ page }) => {
    await stub(page);
    await page.goto("/");
    await expect(sheet(page)).toHaveCount(1);
    await expect(card(page)).toHaveCount(0);
  });
});
