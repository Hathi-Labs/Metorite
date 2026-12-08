import { expect, test, type Page } from "@playwright/test";

/**
 * SW-121b (task 5038) — Who answers for me (`agent_coordination.md`, "The two
 * surfaces"). The routes of `answer_stand_ins.py` are mocked through
 * `page.route`.
 *
 * 1. A person adds a stand-in (picker, confirm), sees the row, and removes it.
 * 2. The empty state, the error-and-Retry state, the cap message and the
 *    flag-off state each draw.
 * 3. The card action shows to the addressee only, and sends `via` `card`.
 *
 *     npx playwright test e2e/answer-stand-ins.spec.ts --project=chromium
 */

const ME = "you@example.com";
const BASE = "projects/answer-stand-ins";
const EMPTY = { rows: [], items: [], total: 0, links: [], subtasks: [], children: [], buckets: [] };

function question(why: string) {
  return {
    run_id: "r1",
    activity_id: "a1",
    task_id: "t1",
    task_number: 7,
    task_title: "Pick a database",
    agent_name: "Claude Code",
    client_via: "mcp:claude-code",
    asked_at: "2026-11-11T09:00:00Z",
    run_started_at: "2026-11-11T08:30:00Z",
    project_path: [{ id: "p1", name: "Metorite" }],
    question: {
      kind: "question",
      body: "Which database?",
      options: [{ id: "pg", label: "Postgres" }],
      allow_multiple: false,
    },
    can_answer: true,
    why,
  };
}

function record(over: Record<string, unknown> = {}) {
  return {
    id: "s1",
    giver: ME,
    stand_in: "ada@example.com",
    created_at: "2026-12-06T09:00:00Z",
    created_via: "settings",
    expires_at: null,
    revoked_at: null,
    display_name: "Ada Admin",
    holds_role: true,
    ...over,
  };
}

async function stub(
  page: Page,
  opts: {
    off?: boolean;
    failRead?: boolean;
    cap?: boolean;
    refuse?: boolean;
    mine?: Record<string, unknown>[];
    for_others?: Record<string, unknown>[];
    why?: string;
    url?: string;
    slowRead?: number;
  } = {},
) {
  const posts: Record<string, unknown>[] = [];
  const deletes: string[] = [];
  let mine = opts.mine ?? [];
  let failRead = Boolean(opts.failRead);

  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api\//, "");
    const method = request.method();

    if (path === `${BASE}/candidates`) {
      return route.fulfill({ json: { rows: [{ email: "ada@example.com", display_name: "Ada Admin" }] } });
    }
    if (path === BASE && method === "GET") {
      if (opts.slowRead) await new Promise((done) => setTimeout(done, opts.slowRead));
      if (opts.off) return route.fulfill({ status: 404, json: { detail: "Not Found" } });
      if (failRead) return route.fulfill({ status: 500, body: "Internal Server Error" });
      return route.fulfill({ json: { mine, for_others: opts.for_others ?? [] } });
    }
    if (path === BASE && method === "POST") {
      posts.push(request.postDataJSON() as Record<string, unknown>);
      if (opts.cap) {
        return route.fulfill({
          status: 409,
          json: { detail: { error: "stand_in_cap", message: "You can have at most 5. Remove one first." } },
        });
      }
      if (opts.refuse) {
        return route.fulfill({
          status: 422,
          json: { detail: { error: "stand_in_refused", message: "A stand-in must be another active admin." } },
        });
      }
      mine = [record()];
      return route.fulfill({ status: 201, json: record() });
    }
    if (path.startsWith(`${BASE}/`) && method === "DELETE") {
      deletes.push(path.slice(BASE.length + 1));
      mine = [];
      return route.fulfill({ json: record({ revoked_at: "2026-12-06T10:00:00Z" }) });
    }
    if (path === "projects/agent-questions") {
      const rows = opts.why ? [question(opts.why)] : [];
      return route.fulfill({
        json: { rows, counts: { mine: rows.length, everyone: null }, total: rows.length, offset: 0, limit: 100, capped: false },
      });
    }
    if (method !== "GET") return route.fulfill({ json: EMPTY });
    if (path.includes("projects/tree")) return route.fulfill({ json: { rows: [], total: 0 } });
    if (path.includes("auth/me")) return route.fulfill({ json: { email: ME, name: "You" } });
    return route.fulfill({ json: EMPTY });
  });

  await page.goto(opts.url ?? "/projects?app=questions");
  await page.waitForLoadState("domcontentloaded");
  return {
    posts,
    deletes,
    heal: () => {
      failRead = false;
    },
  };
}

const panel = (page: Page) => page.locator("[data-stand-ins-panel]");

test("a person adds a stand-in, sees the row, and removes it", async ({ page }) => {
  test.setTimeout(120_000);
  const { posts, deletes } = await stub(page);
  await page.locator("[data-stand-ins-door]").click({ timeout: 30_000 });
  await expect(panel(page).locator("[data-stand-ins-empty]")).toHaveText(
    "Only you can answer the questions that agents address to you.",
  );

  await panel(page).getByRole("combobox").click();
  await page.getByRole("option", { name: /Ada Admin/ }).click();
  await panel(page).getByRole("button", { name: "Add", exact: true }).click();
  // Only the confirm writes.
  expect(posts).toHaveLength(0);
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Let Ada Admin answer agent questions for you? Each answer shows both names.");
  await dialog.getByRole("button", { name: "Add stand-in" }).click();

  const row = panel(page).locator("[data-stand-in-row]");
  await expect(row).toContainText("Ada Admin");
  await expect(row).toContainText("since 6 Dec 2026");
  await expect(row).toContainText("No end date");
  expect(posts).toHaveLength(1);
  expect(posts[0]).toMatchObject({ stand_in: "ada@example.com", via: "settings", expires_at: null });
  expect(JSON.stringify(posts[0])).not.toContain("giver");

  await row.getByRole("button", { name: "Remove" }).click();
  await expect(panel(page).locator("[data-stand-in-row]")).toHaveCount(0);
  expect(deletes).toEqual(["s1"]);
  await expect(panel(page).locator("[data-stand-ins-empty]")).toBeVisible();
});

test("the link opens the panel, and a lost role reads as one line", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, {
    url: "/projects?app=questions&panel=stand-ins",
    mine: [record({ holds_role: false, expires_at: "2026-12-20T12:00:00Z" })],
    for_others: [record({ id: "s2", giver: "boss@example.com", stand_in: ME, display_name: "Boss" })],
  });
  await expect(panel(page)).toBeVisible({ timeout: 30_000 });
  await expect(panel(page).locator("[data-stand-in-role]")).toHaveText("No longer an admin. They cannot answer.");
  await expect(panel(page)).toContainText("Until 20 Dec 2026");
  await expect(panel(page).getByRole("button", { name: "Stop" })).toBeVisible();
});

test("a failed read shows one line and Retry, never an empty list", async ({ page }) => {
  test.setTimeout(120_000);
  const { heal } = await stub(page, { failRead: true });
  await page.locator("[data-stand-ins-door]").click({ timeout: 30_000 });
  await expect(panel(page).locator("[data-stand-ins-error]")).toContainText("Could not read who answers for you.");
  await expect(panel(page).locator("[data-stand-ins-empty]")).toHaveCount(0);
  heal();
  await panel(page).getByRole("button", { name: "Retry" }).click();
  await expect(panel(page).locator("[data-stand-ins-empty]")).toBeVisible();
});

test("a sixth record says the cap line, and a refusal shows its message", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { cap: true });
  await page.locator("[data-stand-ins-door]").click({ timeout: 30_000 });
  await panel(page).getByRole("combobox").click();
  await page.getByRole("option", { name: /Ada Admin/ }).click();
  await panel(page).getByRole("button", { name: "Add", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Add stand-in" }).click();
  await expect(panel(page).locator("[data-stand-in-add-error]")).toHaveText(
    "You can have at most 5. Remove one first.",
  );
});

test("a 422 shows its message under the picker", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { refuse: true });
  await page.locator("[data-stand-ins-door]").click({ timeout: 30_000 });
  await panel(page).getByRole("combobox").click();
  await page.getByRole("option", { name: /Ada Admin/ }).click();
  await panel(page).getByRole("button", { name: "Add", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Add stand-in" }).click();
  await expect(panel(page).locator("[data-stand-in-add-error]")).toHaveText(
    "A stand-in must be another active admin.",
  );
});

test("with the flag off, the button, the panel and the card action are absent", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { off: true, why: "asked_you", url: "/projects?app=questions&panel=stand-ins" });
  await expect(page.locator('[data-question-row="question"]')).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("[data-stand-ins-door]")).toHaveCount(0);
  await expect(panel(page)).toHaveCount(0);
  await expect(page.locator("[data-stand-in-card-action]")).toHaveCount(0);
});

test("the card action shows to the addressee only, and sends via card", async ({ page }) => {
  test.setTimeout(120_000);
  const { posts } = await stub(page, { why: "asked_you" });
  const action = page.locator("[data-stand-in-card-action]");
  await expect(action).toHaveText("Let an admin answer for me", { timeout: 30_000 });
  await action.click();
  await panel(page).getByRole("combobox").click();
  await page.getByRole("option", { name: /Ada Admin/ }).click();
  await panel(page).getByRole("button", { name: "Add", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Add stand-in" }).click();
  await expect(panel(page).locator("[data-stand-in-row]")).toBeVisible();
  expect(posts[0]).toMatchObject({ via: "card" });
});

test("a reader who is not the addressee sees no card action", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { why: "created" });
  await expect(page.locator('[data-question-row="question"]')).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("[data-stand-ins-door]")).toBeVisible();
  await expect(page.locator("[data-stand-in-card-action]")).toHaveCount(0);
});

test("at compact density the panel stays inside the window", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page, {
    url: "/projects?app=questions&panel=stand-ins",
    mine: [record({ display_name: "Bartholomew Featherstonehaugh-Smythe III" }), record({ id: "s3", holds_role: false })],
  });
  await expect(panel(page)).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".side-panel[data-panel-phase=open]")).toBeVisible();
  // Compact density, set while the panel is open.
  await page.evaluate(() => document.documentElement.style.setProperty("--ui-scale", "0.875"));
  await page.waitForTimeout(300);
  for (const control of [
    panel(page).getByRole("button", { name: "Remove" }).first(),
    panel(page).getByRole("combobox"),
    panel(page).locator('input[type="date"]'),
    panel(page).getByRole("button", { name: "Close" }),
  ]) {
    const right = await control.evaluate((el) => el.getBoundingClientRect().right);
    expect(right).toBeLessThanOrEqual(1440);
  }
});

for (const width of [768, 1024]) {
  test(`at ${width} px the panel stands over the page, inside the window`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height: 900 });
    await stub(page, { url: "/projects?app=questions&panel=stand-ins", mine: [record()] });
    await expect(panel(page)).toBeVisible({ timeout: 30_000 });
    await expect(panel(page)).toHaveCSS("position", "fixed");
    const box = (await panel(page).boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(width);
    // Nothing paints over the panel: Close takes the click.
    await panel(page).getByRole("button", { name: "Close" }).click();
    await expect(panel(page)).toHaveCount(0);
  });
}

test("a late stand-in read keeps the answer that the member types", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { why: "asked_you", slowRead: 6000 });
  const answer = page.getByPlaceholder("Or type your own answer");
  await answer.fill("my half written answer", { timeout: 30_000 });
  await expect(page.locator("[data-stand-in-card-action]")).toHaveCount(0);
  await expect(page.locator("[data-stand-in-card-action]")).toBeVisible({ timeout: 30_000 });
  await expect(answer).toHaveValue("my half written answer");
});

test("a failed read draws no card action", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { why: "asked_you", failRead: true });
  await expect(page.locator("[data-stand-ins-door]")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("[data-stand-in-card-action]")).toHaveCount(0);
});

test("Escape closes the panel and gives the focus back to the door", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page);
  const door = page.locator("[data-stand-ins-door]");
  await door.click({ timeout: 30_000 });
  await expect(panel(page)).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
  await expect(door).toBeFocused();
});

test("a person who already answers is not added again, and the empty line holds", async ({ page }) => {
  test.setTimeout(120_000);
  const { posts } = await stub(page, {
    mine: [record()],
    url: "/projects?app=questions&panel=stand-ins",
  });
  await panel(page).getByRole("combobox").click({ timeout: 30_000 });
  await page.getByRole("option", { name: /Ada Admin/ }).click();
  await panel(page).getByRole("button", { name: "Add", exact: true }).click();
  await expect(panel(page).locator("[data-stand-in-add-error]")).toContainText("already answers for you");
  expect(posts).toHaveLength(0);
  await panel(page).getByRole("button", { name: "Remove" }).click();
  await expect(panel(page).locator("[data-stand-ins-empty]")).toBeVisible();
});

test("with the assistant beside the page, a narrow view puts the panel over it", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page, { url: "/projects?app=questions&panel=stand-ins", mine: [record()] });
  await expect(panel(page)).toBeVisible({ timeout: 30_000 });
  await expect(panel(page)).toHaveCSS("position", "static");
  // The room goes, as it does when the assistant opens. The window stays 1440.
  await page.locator("[data-questions]").evaluate((el) => {
    (el.parentElement as HTMLElement).style.maxWidth = "500px";
  });
  await expect(panel(page)).toHaveCSS("position", "fixed");
});

test("Escape after Remove still closes the panel", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { url: "/projects?app=questions&panel=stand-ins", mine: [record()] });
  await panel(page).getByRole("button", { name: "Remove" }).click({ timeout: 30_000 });
  await expect(panel(page).locator("[data-stand-ins-empty]")).toBeVisible();
  await expect(panel(page)).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
});

test("one Escape closes one surface: the dialog, then the panel, and no host above it", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { url: "/projects?app=questions&panel=stand-ins" });
  await panel(page).getByRole("combobox").click({ timeout: 30_000 });
  await page.getByRole("option", { name: /Ada Admin/ }).click();
  await panel(page).getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(panel(page)).toBeVisible();
  // A host above the panel (the My Day card) must not see the panel's Escape.
  await page.evaluate(() => {
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") document.body.dataset.escaped = "yes";
    });
  });
  await panel(page).locator('input[type="date"]').focus();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
  await expect(page.locator("body[data-escaped]")).toHaveCount(0);
});

test("over the page, the panel ends at the page column and sits under the assistant", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page, { url: "/projects?app=questions&panel=stand-ins", mine: [record()] });
  await expect(panel(page)).toBeVisible({ timeout: 30_000 });
  // The column gives room away, as it does for a docked assistant. The shell
  // and Projects each draw a <main>, and the view reads the nearest one.
  const main = page.locator("main", { has: page.locator("[data-questions]") }).last();
  await main.evaluate((el) => {
    (el as HTMLElement).style.maxWidth = "700px";
  });
  await expect(panel(page)).toHaveCSS("position", "fixed");
  await expect(panel(page)).toHaveCSS("z-index", "15");
  await expect
    .poll(async () => {
      const column = (await main.boundingBox())!;
      const box = (await panel(page).boundingBox())!;
      return Math.round(column.x + column.width - (box.x + box.width));
    })
    .toBe(0);
});

test("the card action gives an open panel the keyboard", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { why: "asked_you" });
  await page.locator("[data-stand-ins-door]").click({ timeout: 30_000 });
  await expect(panel(page)).toBeFocused();
  const action = page.locator("[data-stand-in-card-action]");
  await action.click();
  await expect(panel(page)).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
  await expect(action).toBeFocused();
});

test("a link opens the panel with no focus ring, and Escape closes it", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, { url: "/projects?app=questions&panel=stand-ins" });
  await expect(panel(page)).toBeFocused({ timeout: 30_000 });
  expect(await panel(page).evaluate((el) => el.matches(":focus-visible"))).toBe(false);
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
});
