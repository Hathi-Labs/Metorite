import { expect, test, type Page, type Route } from "@playwright/test";

import { busyPages, setupHome } from "./knowledgeHomeMock";

/**
 * OB-16c: a plain panel comes before the page of Google or Microsoft. It says what we read, what we
 * never do, and how to stop. Nothing starts before Continue, and a Reconnect stays one click.
 */

const ROW = {
  id: "7c9e6679-7425-40de-944b-e07fc1f90ae7", provider: "google", account_email: "asha@example.com",
  status: "needs_reconnect", last_sync_at: null, last_error: null, metorite_calendar: false, entry_count: 0,
  push_tasks: true, calendars: [],
};

/** Returns the connects that started. The page never leaves: the provider page is a stub. */
async function install(page: Page, opts: { on?: boolean; rows?: object[] } = {}) {
  const started: string[] = [];
  const json = (route: Route, body: unknown) => route.fulfill({ status: 200, json: body });
  if (opts.on !== false) await page.addInitScript(() => localStorage.setItem("cc-consent-panel", "1"));
  await page.route("**/api/health", (r) => json(r, { gateway: "up" }));
  await page.route("**/api/calendar/connections", (r) => json(r, {
    enabled: true,
    providers: { google: { available: true }, outlook: { available: true } },
    connections: opts.rows ?? [],
    mailbox_offers: [],
  }));
  await page.route("**/api/calendar/connections/*/connect", (r) => {
    started.push(new URL(r.request().url()).pathname.split("/").at(-2)!);
    const host = started.at(-1) === "outlook" ? "login.microsoftonline.com/common/oauth2" : "accounts.google.com/o/oauth2";
    return json(r, { url: `https://${host}/authorize?state=s` });
  });
  for (const host of ["accounts.google.com", "login.microsoftonline.com"]) {
    await page.route(`https://${host}/**`, (r) => r.fulfill({ status: 200, contentType: "text/html", body: `<h1>${host}</h1>` }));
  }
  return started;
}

const panel = (page: Page) => page.getByRole("dialog", { name: /^Before you connect/ });

async function openMenu(page: Page) {
  await page.goto("/calendar?settings=1");
  const add = page.getByRole("button", { name: /add (a |another )?calendar|connect a calendar/i }).first();
  await expect(add).toBeVisible({ timeout: 90_000 });
  await add.click();
}

for (const width of [1440, 390]) {
  test(`the panel comes first, Not now starts nothing, and Continue goes on (${width})`, async ({ page }) => {
    test.setTimeout(300_000);
    await page.setViewportSize({ width, height: 844 });
    const started = await install(page);
    await openMenu(page);
    const google = page.getByRole("menuitem", { name: /google/i });
    // A double click must not answer the question that its first press opened.
    await google.dblclick();
    await expect(panel(page)).toBeVisible();
    await expect(panel(page).getByTestId("consent-points").locator("dt")).toHaveText([
      "What Metorite reads", "What Metorite writes", "What it never does without you", "How to stop",
    ]);
    const box = (await panel(page).boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(width);
    expect(started).toEqual([]);
    await panel(page).getByRole("button", { name: "Not now" }).first().click();
    await expect(panel(page)).toHaveCount(0);
    expect(started).toEqual([]);

    // The settings sheet stays under the panel, so the member can try the other one.
    await page.getByRole("button", { name: /add (a |another )?calendar|connect a calendar/i }).first().click();
    await page.getByRole("menuitem", { name: /outlook/i }).click();
    await panel(page).getByRole("button", { name: "Continue to Microsoft" }).click();
    await expect(page.getByRole("heading", { name: "login.microsoftonline.com" })).toBeVisible();
    expect(started).toEqual(["outlook"]);
  });
}

test("a Reconnect asks nothing", async ({ page }) => {
  test.setTimeout(300_000);
  const started = await install(page, { rows: [ROW] });
  await page.goto("/calendar?settings=1");
  await page.getByRole("dialog").getByRole("button", { name: /reconnect/i }).first().click({ timeout: 90_000 });
  await expect(page.getByRole("heading", { name: "accounts.google.com" })).toBeVisible();
  expect(started).toEqual(["google"]);
});

test("a Reconnect that asks for more shows the panel, and a low screen keeps its buttons", async ({ page }) => {
  test.setTimeout(300_000);
  await page.setViewportSize({ width: 667, height: 375 });
  const started = await install(page, { rows: [{ ...ROW, asks_more: true }] });
  await page.goto("/calendar?settings=1");
  await page.getByRole("dialog").getByRole("button", { name: /reconnect/i }).first().click({ timeout: 90_000 });
  const go = panel(page).getByRole("button", { name: "Continue to Google" });
  await expect(go).toBeInViewport({ ratio: 1 });
  await panel(page).getByRole("button", { name: "Not now" }).last().click();
  await expect(panel(page)).toHaveCount(0);
  expect(started).toEqual([]);
  await page.getByRole("dialog").getByRole("button", { name: /reconnect/i }).first().click();
  await go.click();
  await expect(page.getByRole("heading", { name: "accounts.google.com" })).toBeVisible();
  expect(started).toEqual(["google"]);
});

test("a Reconnect of one account asks nothing for the sake of another account", async ({ page }) => {
  test.setTimeout(300_000);
  const other = { ...ROW, id: "7c9e6679-7425-40de-944b-e07fc1f90ae8", account_email: "asha@other.example", status: "connected", asks_more: true };
  const started = await install(page, { rows: [ROW, other] });
  await page.goto("/calendar?settings=1");
  await expect(page.getByRole("dialog").getByText("asha@other.example").first()).toBeVisible({ timeout: 90_000 });
  await page.getByRole("dialog").getByRole("button", { name: /reconnect/i }).first().click();
  await expect(page.getByRole("heading", { name: "accounts.google.com" })).toBeVisible();
  expect(started).toEqual(["google"]);
});

test("New event names the account that needs a sign-in, and that Reconnect asks nothing", async ({ page }) => {
  test.setTimeout(300_000);
  const started = await install(page, { rows: [{ ...ROW, provider: "outlook" }] });
  await page.addInitScript(() => localStorage.setItem("cc-calendar-events", "1"));
  await page.route("**/api/projects/my/calendar**", (r) => r.fulfill({ status: 200, json: { rows: [], entries: [] } }));
  await page.goto("/calendar");
  await page.getByRole("button", { name: "New", exact: true }).click({ timeout: 90_000 });
  await page.getByRole("menuitem", { name: /Event or meeting/ }).click();
  const form = page.getByRole("dialog", { name: "New event" });
  await expect(form.getByRole("button", { name: "Connect Google again" })).toHaveCount(0);
  await form.getByRole("button", { name: "Connect Outlook again" }).click();
  await expect(page.getByRole("heading", { name: "login.microsoftonline.com" })).toBeVisible();
  expect(started).toEqual(["outlook"]);
});

test("Back ends the question, and nothing starts", async ({ page }) => {
  test.setTimeout(300_000);
  const started = await install(page);
  await page.goto("/tasks");
  await expect(page.getByRole("navigation").first()).toBeVisible({ timeout: 90_000 });
  // A client navigation, so Back does not load a new document.
  await page.waitForFunction(() => Boolean((window as { next?: { router?: unknown } }).next?.router));
  await page.evaluate(() => (window as unknown as { next: { router: { push: (h: string) => void } } }).next.router.push("/calendar?settings=1"));
  await page.getByRole("button", { name: /add (a |another )?calendar|connect a calendar/i }).first().click({ timeout: 90_000 });
  await page.getByRole("menuitem", { name: /google/i }).click();
  await expect(panel(page)).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(/\/tasks/);
  await expect(panel(page)).toHaveCount(0);
  expect(started).toEqual([]);
});

test("with the flag off, a connect goes to the provider at once", async ({ page }) => {
  test.setTimeout(300_000);
  const started = await install(page, { on: false });
  await openMenu(page);
  await page.getByRole("menuitem", { name: /google/i }).click();
  await expect(page.getByRole("heading", { name: "accounts.google.com" })).toBeVisible();
  expect(started).toEqual(["google"]);
});

test("Google Drive asks first too, and its Reconnect does not", async ({ page }) => {
  test.setTimeout(300_000);
  await install(page);
  await setupHome(page, { level: "write", pages: busyPages() });
  let connects = 0;
  let sources: object[] = [];
  await page.route("**/api/knowledge/sources**", (r) => {
    if (r.request().method() !== "POST") return r.fulfill({ status: 200, json: { sources } });
    connects += 1;
    return r.fulfill({ status: 200, json: { url: "https://accounts.google.com/o/oauth2/authorize?state=s" } });
  });
  const gone = page.getByRole("heading", { name: "accounts.google.com" });

  await page.goto("/knowledge/sources");
  await page.getByRole("button", { name: "Connect Google Drive" }).first().click({ timeout: 90_000 });
  await expect(panel(page).getByTestId("consent-points").locator("dt")).toHaveText([
    "What Metorite reads", "What it never does", "How to stop",
  ]);
  expect(connects).toBe(0);
  await panel(page).getByRole("button", { name: "Continue to Google" }).click();
  await expect(gone).toBeVisible();
  expect(connects).toBe(1);

  sources = [{
    id: "s-1", provider: "google_drive", kind: "drive", owner_email: "asha@example.com", state: "needs_reconnect",
    account_email: "asha@example.com", node_count: 3, discovered_at: null, last_error: null, created_at: null, updated_at: null,
  }];
  await page.goto("/knowledge/sources");
  await page.getByRole("button", { name: "Reconnect" }).first().click({ timeout: 90_000 });
  await expect(gone).toBeVisible();
  expect(connects).toBe(2);
});
