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

/** One save of the card: one field, or one item of `skipped` (SH-12a). */
type SetupPut = { key: string; change: { field: string; item?: string; value: string | null } };

/** The merge of the gateway (`routes/shell/prefs.py`): one change, and each other field stays. */
function merged(setup: unknown, { field, item, value }: SetupPut["change"]): Record<string, unknown> {
  const held = { ...(setup as Record<string, unknown> | undefined) };
  if (!item) return { ...held, [field]: value };
  const map = { ...(held[field] as Record<string, unknown> | undefined) };
  if (value === null) delete map[item];
  else map[item] = value;
  return { ...held, [field]: map };
}

/** What the server holds for `my_day_prefs`. It lives as long as the test, so a reload reads it back. */
type Held = { prefs: Record<string, unknown>; puts: unknown[] };

async function setup(
  page: Page,
  held: Held,
  opts: { slowPut?: boolean; slowFirstPut?: boolean; holdGets?: () => Promise<void> | null; failPut?: boolean; steps?: typeof STEPS } = {},
) {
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
    if (path === "/api/shell/setup") return json({ steps: opts.steps ?? STEPS });
    if (path === "/api/shell/feed/prefs") {
      if (req.method() === "PUT") {
        const body = req.postDataJSON() as SetupPut;
        held.puts.push(body);
        if (opts.failPut) return json({ detail: "down" }, 500);
        // Only the first save is slow: a save that is not queued would arrive last.
        if (opts.slowFirstPut && held.puts.length === 1) await new Promise((r) => setTimeout(r, 2_500));
        if (opts.slowPut) await new Promise((r) => setTimeout(r, 3_000));
        held.prefs = { ...held.prefs, setup: merged(held.prefs.setup, body.change) };
      } else {
        // A held read answers late, with what the server held when it came.
        const then = held.prefs;
        await opts.holdGets?.();
        return json(then);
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
    // The invite act is a button that opens the form in the card (OB-1c). It is no link.
    await expect(page.getByTestId("get-started-act-invite_team")).toHaveAttribute("aria-expanded", "false");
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
    await expect(page.getByText("Get started list hidden.")).toHaveCount(1);
    await expect.poll(() => held.puts.length).toBe(1);
    await expect.poll(() => (held.prefs.setup as { hidden_at?: string } | undefined)?.hidden_at ?? null, { timeout: 8_000 }).not.toBeNull();
    await page.reload();
    await expect(page.getByTestId("my-day")).toBeVisible();
    await expect(card(page)).toHaveCount(0);
  });

  /** Hidden, and the member once read "You're set up". */
  const HIDDEN = { hidden_at: "2026-11-02T10:00:00Z", done_seen_at: "2026-11-02T10:00:00Z", skipped: {} };
  const pressHelp = async (page: Page) => {
    await page.locator("[data-account-trigger]").click();
    await page.getByRole("button", { name: "Get started", exact: true }).click();
  };

  const heldHidden = (held: Held) => (held.prefs.setup as { hidden_at: string | null }).hidden_at;

  test("Help → Get started on My Day brings a hidden card back, and it stays after a reload (HLP-1)", async ({ page }) => {
    const held: Held = { prefs: { setup: HIDDEN }, puts: [] };
    await setup(page, held);
    await page.goto("/");
    await expect(page.getByTestId("my-day")).toBeVisible();
    await expect(card(page)).toHaveCount(0);
    await pressHelp(page);
    await expect(card(page)).toBeVisible();
    await expect(card(page).getByRole("heading", { name: "Get started" })).toBeFocused();
    await expect.poll(() => heldHidden(held)).toBeNull();
    await page.reload();
    await expect(card(page)).toBeVisible();
  });

  test("Help → Get started from another page opens My Day with the card (HLP-1)", async ({ page }) => {
    const held: Held = { prefs: { setup: HIDDEN }, puts: [] };
    await setup(page, held);
    await page.goto("/people/me");
    await pressHelp(page);
    await expect(page).toHaveURL(/\/$/);
    await expect(card(page)).toBeVisible();
    await expect.poll(() => heldHidden(held)).toBeNull();
  });

  test("a failed read says so, and the list stays hidden (HLP-1)", async ({ page }) => {
    const held: Held = { prefs: { setup: HIDDEN }, puts: [] };
    await setup(page, held);
    await page.route("**/api/shell/setup", (route) => route.fulfill({ status: 500, body: "{}" }));
    await page.goto("/");
    await expect(page.getByTestId("my-day")).toBeVisible();
    await pressHelp(page);
    await expect(page.locator("h2", { hasText: "The Get started list did not load. Try again." })).toBeVisible();
    await expect(card(page)).toHaveCount(0);
    expect(held.puts).toEqual([]);
  });

  test("a first read that answers last does not hide the card that Help opened (HLP-1)", async ({ page }) => {
    const held: Held = { prefs: { setup: HIDDEN }, puts: [] };
    // Each read before the press waits. The dev server mounts twice, so the
    // first read alone is not the read of the live card.
    let hold = true;
    let waiting = 0;
    let release = () => {};
    const gate = new Promise<void>((r) => (release = r));
    await setup(page, held, {
      holdGets: () => {
        if (!hold) return null;
        waiting += 1;
        return gate;
      },
    });
    await page.goto("/");
    await expect(page.getByTestId("my-day")).toBeVisible();
    await expect.poll(() => waiting).toBeGreaterThan(0);
    hold = false;
    await pressHelp(page);
    // A step is open, so the list shows and not "You're set up".
    await expect(card(page)).toBeVisible();
    // Help clears two marks, and each one is its own save.
    await expect.poll(() => held.puts.length).toBe(2);
    release();
    await page.waitForTimeout(700);
    await expect(card(page)).toBeVisible();
    await expect(page.getByTestId("get-started-set-up")).toHaveCount(0);
  });

  test("the card that Help opened stays when its save fails and the member comes back to the tab (HLP-1)", async ({ page }) => {
    const held: Held = { prefs: { setup: HIDDEN }, puts: [] };
    await setup(page, held, { failPut: true });
    await page.goto("/");
    await expect(page.getByTestId("my-day")).toBeVisible();
    await pressHelp(page);
    await expect(card(page)).toBeVisible();
    // Help clears two marks, and each one is its own save.
    await expect.poll(() => held.puts.length).toBe(2);
    const read = page.waitForResponse((r) => r.url().includes("/api/shell/feed/prefs") && r.request().method() === "GET");
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await read;
    await page.waitForTimeout(300);
    await expect(card(page)).toBeVisible();

    // Another device skips a step and hides the list later. That word still joins.
    held.prefs = { setup: { hidden_at: "2099-01-01T00:00:00Z", done_seen_at: null, skipped: { invite_team: "2099-01-01T00:00:00Z" } } };
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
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

  test("a quick Skip then Hide, with a slow first save, is still hidden after a reload", async ({ page }) => {
    const held: Held = { prefs: {}, puts: [] };
    await setup(page, held, { slowFirstPut: true });
    await page.goto("/");
    await card(page).getByRole("button", { name: "More for Invite your team" }).click();
    await page.getByRole("menuitem", { name: "Skip" }).click();
    await card(page).getByRole("button", { name: "More for Get started" }).click();
    await page.getByRole("menuitem", { name: "Hide this list" }).click();
    await expect(card(page)).toHaveCount(0, { timeout: 1_500 });
    await expect.poll(() => held.puts.length, { timeout: 8_000 }).toBe(2);
    const last = held.prefs.setup as { hidden_at: string | null; skipped: Record<string, string> };
    await expect.poll(() => (held.prefs.setup as { hidden_at?: string | null }).hidden_at ?? null, { timeout: 8_000 }).not.toBeNull();
    expect(Object.keys(last.skipped)).toEqual(["invite_team"]);
    await page.reload();
    await expect(page.getByTestId("my-day")).toBeVisible();
    await expect(card(page)).toHaveCount(0);
  });

  test("More steps opens the rest of the list", async ({ page }) => {
    const more = ["connect_email", "invite_team", "first_project", "ask_assistant", "org_profile", "know_me"].map(
      (id) => ({ id, app: "x", status: "open", done_at: null }),
    );
    await setup(page, { prefs: {}, puts: [] }, { steps: more });
    await page.goto("/");
    await expect(card(page).locator("[data-testid^='get-started-step-']")).toHaveCount(4);
    await page.getByTestId("get-started-more").click();
    await expect(card(page).locator("[data-testid^='get-started-step-']")).toHaveCount(6);
    await expect(page.getByTestId("get-started-more")).toHaveCount(0);
  });

  test("the last step done says You're set up once, saves once, and is gone after a reload", async ({ page }) => {
    const held: Held = { prefs: {}, puts: [] };
    const done = STEPS.map((s) => ({ ...s, status: "done", done_at: "2026-11-02T10:00:00+00:00" }));
    await setup(page, held, { steps: done });
    await page.goto("/");
    await expect(page.getByTestId("get-started-set-up")).toContainText("You're set up");
    await expect.poll(() => held.puts.length).toBe(1);
    const put = held.puts[0] as SetupPut;
    expect(put.key).toBe("setup");
    expect(put.change.field).toBe("done_seen_at");
    expect(put.change.value).not.toBeNull();
    // A second write would show here (React StrictMode runs an effect twice in dev).
    await page.waitForTimeout(1_000);
    expect(held.puts).toHaveLength(1);
    await page.reload();
    await expect(page.getByTestId("my-day")).toBeVisible();
    await expect(page.getByTestId("get-started-set-up")).toHaveCount(0);
    await expect(card(page)).toHaveCount(0);
  });

  test("Undo on the hide toast brings the card back, and it stays after a reload", async ({ page }) => {
    const held: Held = { prefs: {}, puts: [] };
    await setup(page, held);
    await page.goto("/");
    await card(page).getByRole("button", { name: "More for Get started" }).click();
    await page.getByRole("menuitem", { name: "Hide this list" }).click();
    await expect(card(page)).toHaveCount(0);
    await page.getByRole("button", { name: "Undo" }).click();
    await expect(card(page)).toBeVisible();
    await expect.poll(() => held.puts.length).toBe(2);
    await expect.poll(() => (held.prefs.setup as { hidden_at?: string | null }).hidden_at ?? "unset").toBe("unset");
    await page.reload();
    await expect(card(page)).toBeVisible();
  });

  test("focus lands on the next act after Skip, and on the capture box after Hide", async ({ page }) => {
    await setup(page, { prefs: {}, puts: [] });
    await page.goto("/");
    await card(page).getByRole("button", { name: "More for Connect your email" }).click();
    await page.getByRole("menuitem", { name: "Skip" }).click();
    await expect(page.getByTestId("get-started-act-invite_team")).toBeFocused();
    await card(page).getByRole("button", { name: "More for Invite your team" }).click();
    await page.getByRole("menuitem", { name: "Skip" }).click();
    await expect(page.getByTestId("get-started-act-first_project")).toBeFocused();
    await card(page).getByRole("button", { name: "More for Start your first project" }).click();
    await page.getByRole("menuitem", { name: "Skip" }).click();
    // No open row is left, so the card says "You're set up", and focus goes to its Close button.
    await expect(page.getByTestId("get-started-set-up-close")).toBeFocused();
  });

  test("Hide this list moves focus to the capture box", async ({ page }) => {
    await setup(page, { prefs: {}, puts: [] });
    await page.goto("/");
    await card(page).getByRole("button", { name: "More for Get started" }).click();
    await page.getByRole("menuitem", { name: "Hide this list" }).click();
    await expect(card(page)).toHaveCount(0);
    await expect(page.getByTestId("my-day-capture").locator("input, textarea").first()).toBeFocused();
  });

  test("skipping the last open step with no done step leaves no stale focus", async ({ page }) => {
    const held: Held = { prefs: {}, puts: [] };
    const open = [{ id: "connect_email", app: "email", status: "open", done_at: null }];
    await setup(page, held, { steps: open });
    await page.goto("/");
    await card(page).getByRole("button", { name: "More for Connect your email" }).click();
    await page.getByRole("menuitem", { name: "Skip" }).click();
    await expect(card(page)).toHaveCount(0);
    // The member goes on to type in the capture box. A later focus read must not steal focus.
    const input = page.getByTestId("my-day-capture").locator("input, textarea").first();
    await input.click();
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await page.waitForTimeout(500);
    await expect(input).toBeFocused();
  });
  test("the invite step sends from the card, one call for each address, and the step ticks (OB-1c)", async ({ page }) => {
    await setup(page, { prefs: {}, puts: [] });
    const sent: { email?: string; roles?: string[] }[] = [];
    let ticked = false;
    // Later routes win. The send is STUBBED: no real mail leaves this test.
    await page.route("**/api/admin/members/invite", async (route) => {
      sent.push(route.request().postDataJSON());
      ticked = true;
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ email_channel: "disabled" }) });
    });
    await page.route("**/api/admin/roles", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([{ slug: "member", display_name: "Member", description: "", is_system: true, rank: 1, permissions: [], member_count: 1 }]),
      }),
    );
    await page.route("**/api/shell/setup", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          steps: STEPS.map((s) => (s.id === "invite_team" && ticked ? { ...s, status: "done", done_at: "2026-12-04T10:00:00+00:00" } : s)),
        }),
      }),
    );
    await page.goto("/");
    await page.getByTestId("get-started-act-invite_team").click();
    const form = page.getByTestId("get-started-invite-form");
    await expect(form).toBeVisible();
    await form.getByLabel("Work emails").fill("a@example.com, b@example.com\na@example.com");
    await form.getByTestId("invite-form-send").click();
    // The step ticks and leaves the open list. The repeat address made no third call.
    await expect(page.getByTestId("get-started-done-invite_team")).toBeVisible();
    await expect(page.getByTestId("get-started-step-invite_team")).toHaveCount(0);
    expect(sent.map((b) => b.email)).toEqual(["a@example.com", "b@example.com"]);
    expect(sent.every((b) => b.roles?.[0] === "member")).toBe(true);
    // Focus rests on the heading, a place that the card keeps.
    await expect(card(page).getByRole("heading", { name: "Get started" })).toBeFocused();
  });

  test("Close on the invite form closes it at once and returns focus to the act", async ({ page }) => {
    await setup(page, { prefs: {}, puts: [] });
    await page.goto("/");
    await page.getByTestId("get-started-act-invite_team").click();
    await expect(page.getByTestId("get-started-invite-form")).toBeVisible();
    await page.getByTestId("invite-form-close").click();
    await expect(page.getByTestId("get-started-invite-form")).toHaveCount(0);
    await expect(page.getByTestId("get-started-act-invite_team")).toBeFocused();
  });
  test("a refusal and a failed mail stay on the card after the step ticks (OB-1c)", async ({ page }) => {
    await setup(page, { prefs: {}, puts: [] });
    let ticked = false;
    await page.route("**/api/admin/members/invite", async (route) => {
      const email = (route.request().postDataJSON() as { email: string }).email;
      const json = (status: number, body: unknown) =>
        route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
      if (email === "bad@example.com") return json(409, { detail: "Seat limit reached." });
      ticked = true;
      return json(200, { email_channel: email === "mail@example.com" ? "failed" : "disabled" });
    });
    await page.route("**/api/admin/roles", (route) => route.fulfill({ status: 200, contentType: "application/json", body: "[]" }));
    await page.route("**/api/shell/setup", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          steps: STEPS.map((s) => (s.id === "invite_team" && ticked ? { ...s, status: "done", done_at: "2026-12-04T10:00:00+00:00" } : s)),
        }),
      }),
    );
    await page.goto("/");
    await page.getByTestId("get-started-act-invite_team").click();
    const form = page.getByTestId("get-started-invite-form");
    await form.getByLabel("Work emails").fill("ok@example.com bad@example.com mail@example.com");
    await form.getByTestId("invite-form-send").click();
    // The step ticks, and the form with its result stays.
    await expect(page.getByTestId("get-started-done-invite_team")).toBeVisible();
    const result = form.getByTestId("invite-form-result");
    await expect(result).toContainText("bad@example.com: Seat limit reached.");
    await expect(result).toContainText("did NOT go out");
    // Three tones: a clean member is success, a failed mail is warning, a refusal is destructive.
    await expect(result.locator("p[data-tone]")).toHaveCount(3);
    await expect(result.locator("p", { hasText: "ok@example.com is now a member" })).toHaveAttribute("data-tone", "success");
    await expect(result.locator("p", { hasText: "ok@example.com is now a member" })).not.toHaveClass(/destructive/);
    await expect(result.locator("p", { hasText: "did NOT go out" })).toHaveAttribute("data-tone", "warning");
    await expect(result.locator("p", { hasText: "bad@example.com: Seat limit reached." })).toHaveAttribute("data-tone", "destructive");
    // One full stop at the end of the sign-in sentence.
    expect(await result.innerText()).not.toContain("..");
    // Only the refused address stays in the field, so a retry sends no repeat.
    await expect(form.getByLabel("Work emails")).toHaveValue("bad@example.com");
    await expect(result).toBeFocused();
    await form.getByTestId("invite-form-close").click();
    await expect(form).toHaveCount(0);
    await expect(card(page).getByRole("heading", { name: "Get started" })).toBeFocused();
  });

  test("Close and Escape wait while a send runs (OB-1c)", async ({ page }) => {
    await setup(page, { prefs: {}, puts: [] });
    await page.route("**/api/admin/members/invite", async (route) => {
      await new Promise((r) => setTimeout(r, 1_500));
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ email_channel: "disabled" }) });
    });
    await page.goto("/");
    await page.getByTestId("get-started-act-invite_team").click();
    const form = page.getByTestId("get-started-invite-form");
    await form.getByLabel("Work emails").fill("a@example.com");
    await form.getByTestId("invite-form-send").click();
    await expect(form.getByTestId("invite-form-close")).toBeDisabled();
    await page.keyboard.press("Escape");
    await expect(form).toBeVisible();
  });
  test("Hide this list with the invite form open hides the card at once, and Undo brings it back with no form (OB-1c)", async ({ page }) => {
    await setup(page, { prefs: {}, puts: [] });
    await page.route("**/api/admin/roles", (route) => route.fulfill({ status: 200, contentType: "application/json", body: "[]" }));
    await page.goto("/");
    await page.getByTestId("get-started-act-invite_team").click();
    await expect(page.getByTestId("get-started-invite-form")).toBeVisible();
    await card(page).getByRole("button", { name: "More for Get started" }).click();
    await page.getByRole("menuitem", { name: "Hide this list" }).click();
    await expect(card(page)).toHaveCount(0);
    await expect(page.getByTestId("get-started-invite-form")).toHaveCount(0);
    await expect(page.getByText("Get started list hidden.")).toBeVisible();
    await page.getByRole("button", { name: "Undo" }).click();
    await expect(card(page)).toBeVisible();
    await expect(page.getByTestId("get-started-invite-form")).toHaveCount(0);
  });
});
