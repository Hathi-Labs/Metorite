import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * The chrome hosts keep their state when the window crosses the phone width
 * (task 5205, the follow-up of task 4807).
 *
 * `AppShell` draws one layout for a desktop and one for a phone. Task 4807 put
 * the PAGE in one portal. The hosts outside the page (the focus room, the
 * docks, the dialogs, the guide) still drew once in each layout, so a turn of
 * a tablet mounted a new copy and the old copy lost its state. Now they draw
 * once, in one list after the page, and the command bar's state sits in one
 * store outside `ShellFrame`.
 *
 * This spec starts a focus session, marks the focus dock's DOM node, opens
 * the command bar, crosses the phone width and back, and asserts:
 *   1. the dock is the SAME node (a remount makes a new node with no mark);
 *   2. the timer did not restart (a remount resets the room's clock);
 *   3. the command bar is still open (its open state is held; the words typed
 *      into its field are its own and start again).
 * `src/components/appShellHosts.test.ts` reads the source for every host,
 * including the recording dock. The recording dock is a view of a module-level
 * store (`recordingStore`), so a remount never stopped the capture itself.
 *
 * Red on a shell with two host lists: the mark is gone after the first crossing.
 */

const SESSION = { user: { email: "asha@example.com", name: "Asha Rao" }, expires: "2099-01-01T00:00:00.000Z" };
const MEMBER = {
  authenticated: true,
  email: "asha@example.com",
  name: "Asha Rao",
  is_active: true,
  is_admin: false,
  features: ["tasks", "projects", "email", "chat", "people", "calendar"],
  permissions: [],
  capabilities: [],
  roles: ["member"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
};
const KNOWN = ["/tasks", "/calendar", "/email", "/projects", "/people", "/chat"];
const LAYOUT = { preset: "engineer", answered: "answered", pins: KNOWN, known: KNOWN, cardOrder: null, newOrder: null };

const at = (mins: number) => new Date(Date.now() + mins * 60_000).toISOString();

/** A task row as `/projects/my/tasks/{id}` and `/projects/my/calendar` send it. */
const raw = (id: string, title: string, startMin: number, over: Record<string, unknown> = {}) => ({
  id,
  title,
  disposition: "NEXT",
  project_id: "p2",
  root_project_id: "p1",
  project_name: "Fracktal",
  status_id: "s-todo",
  status_category: "todo",
  workflow_stage: "To do",
  scheduled_start: at(startMin),
  scheduled_end: at(startMin + 30),
  is_mine: true,
  created_at: at(-1000),
  updated_at: at(-500),
  ...over,
});

const STATUSES = [
  { id: "s-todo", project_id: "p2", name: "To do", color: "blue", position: 20, category: "todo", is_default: false },
  { id: "s-prog", project_id: "p2", name: "In progress", color: "amber", position: 30, category: "in_progress", is_default: false },
  { id: "s-done", project_id: "p2", name: "Done", color: "green", position: 40, category: "done", is_default: false },
];

interface Calls {
  /** Each PATCH to a task, with its body. */
  taskPatches: { id: string; body: Record<string, unknown> }[];
  /** Each PATCH to the personal overlay, with its body. */
  personalPatches: { id: string; body: Record<string, unknown> }[];
  /** Each POST to `/complete`. */
  completes: string[];
}

async function setup(page: Page, tasks: Record<string, ReturnType<typeof raw>>): Promise<Calls> {
  const calls: Calls = { taskPatches: [], personalPatches: [], completes: [] };
  await page.addInitScript(() => {
    localStorage.setItem("cc-shell-bar", "1");
    localStorage.setItem("cc-shell-nav", "1");
    localStorage.setItem("cc-shell-dock", "1");
    localStorage.setItem("cc-my-day", "1");
    localStorage.setItem("cc-my-day-feed", "1");
    localStorage.removeItem("cc-sidebar-collapsed");
  });
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.replace(/^\/api\//, "");
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "shell/feed") return json({ cards: [], groups: [], needs: { count: 0, total: 0, items: [], sources: {}, totals: {}, capped: [] }, sources: {}, capped: [] });
    if (path === "shell/needs") return json({ count: 0, total: 0, items: [], sources: {}, totals: {}, capped: [] });
    if (path === "auth/me/shell") return json(LAYOUT);
    if (path === "auth/me") return json(MEMBER);
    if (path === "auth/session") return json(SESSION);
    if (path === "health") return json({ gateway: "up" });
    if (path === "accounts") return json({ enabled: false });
    if (path === "settings/branding") return json({ logo: null, updatedBy: "", updatedAt: "" });
    if (path === "projects/my/calendar") return json({ rows: Object.values(tasks), total: Object.keys(tasks).length });
    if (path === "projects/my/inbox") return json({ rows: [], total: 0 });
    if (path === "projects/nodes/p2/statuses") return json({ rows: STATUSES, total: 3, counts: {}, owner_id: "p1" });
    if (path === "projects/tree") return json({ rows: [{ id: "p1", name: "Hathi Labs", parent_project_id: null, kind: "project", children: [{ id: "p2", name: "Fracktal", parent_project_id: "p1", kind: "project", children: [] }] }], total: 1 });
    let m = path.match(/^projects\/tasks\/([^/]+)\/personal$/);
    if (m && req.method() === "PATCH") {
      const body = req.postDataJSON() as Record<string, unknown>;
      calls.personalPatches.push({ id: m[1], body });
      // The server keeps the stamps, so a later read of the row shows them.
      if (tasks[m[1]]) Object.assign(tasks[m[1]], body);
      return json(tasks[m[1]] ?? {});
    }
    m = path.match(/^projects\/tasks\/([^/]+)\/complete$/);
    if (m && req.method() === "POST") {
      calls.completes.push(m[1]);
      return json(tasks[m[1]] ?? {});
    }
    m = path.match(/^projects\/tasks\/([^/]+)$/);
    if (m && req.method() === "PATCH") {
      const body = req.postDataJSON() as Record<string, unknown>;
      calls.taskPatches.push({ id: m[1], body });
      // The server keeps the new stage, so a later read of the row shows it.
      const lane = STATUSES.find((s) => s.id === body.status_id);
      if (lane && tasks[m[1]]) {
        Object.assign(tasks[m[1]], { status_id: lane.id, status_category: lane.category, workflow_stage: lane.name });
      }
      return json(tasks[m[1]] ?? {});
    }
    if (m && req.method() === "GET") return json({ ...tasks[m[1]], tags: [], assignees: [], custom_fields: {}, subtasks: { done: 0, total: 0 }, blocked_by_count: 0 });
    m = path.match(/^projects\/my\/tasks\/([^/]+)$/);
    if (m && tasks[m[1]]) return json(tasks[m[1]]);
    if (path.startsWith("projects/notifications")) return json({ rows: [], total: 0, unread: { total: 0, mentions: 0 } });
    if (path === "chat/active-sessions") return json([]);
    return json({ rows: [], items: [], total: 0, links: [], subtasks: [], children: [], buckets: [] });
  });
  return calls;
}


/** The dock's body: the task title and the clock. */
const dock = (page: Page) => page.locator('button[title="Expand focus mode"]');
const DESKTOP = { width: 1280, height: 800 };
const PHONE = { width: 390, height: 844 };

async function toPhone(page: Page) {
  await page.setViewportSize(PHONE);
  await expect(page.locator("[data-phone-nav-bar]")).toBeVisible();
}
async function toDesktop(page: Page) {
  await page.setViewportSize(DESKTOP);
  await expect(page.locator("[data-phone-nav-bar]")).toHaveCount(0);
}

test("a running focus session is the same dock, and its clock goes on, across the phone width", async ({ page }) => {
  await page.setViewportSize(DESKTOP);
  await setup(page, { t1: raw("t1", "Send the quote", -5, { status_id: "s-prog", status_category: "in_progress" }) });
  await page.goto("/");
  await page.getByTestId("now-start").click();
  await expect(dock(page)).toContainText("Send the quote");
  await dock(page).evaluate((el) => {
    (el as HTMLElement & { __mark5205?: boolean }).__mark5205 = true;
  });
  const clock = async () => {
    const t = (await dock(page).innerText()).match(/(\d+):(\d\d)/);
    return t ? Number(t[1]) * 60 + Number(t[2]) : -1;
  };
  // Let the clock pass a few seconds, so a reset to 0:00 shows.
  await page.waitForTimeout(3_500);
  const before = await clock();
  expect(before).toBeGreaterThanOrEqual(3);

  for (const to of [toPhone, toDesktop]) {
    await to(page);
    await expect(dock(page)).toContainText("Send the quote");
    expect(await dock(page).evaluate((el) => (el as HTMLElement & { __mark5205?: boolean }).__mark5205 === true)).toBe(true);
    expect(await clock()).toBeGreaterThanOrEqual(before);
  }
});

test("a frame in the page keeps its document across the phone width and back (task 5566)", async ({ page }) => {
  // The shell moves the host of the page between the <main> of the two layouts (task 4807). A plain move reloads each
  // frame in it, and a custom screen then read the reload as an escape. With `moveBefore`, and the host parked in
  // <body> while React swaps the layouts (`lib/shell/pageHost.ts`), the frame keeps its document. Red on the ref of
  // main before task 5566: the frame loads again at the first crossing.
  await page.setViewportSize(DESKTOP);
  await setup(page, {});
  await page.goto("/");
  await expect(page.locator("[data-app-shell]")).toBeVisible();
  const host = page.locator("[data-shell-page]");
  await expect(host).toHaveCount(1);
  await host.evaluate((el) => {
    const w = window as unknown as { __loads5566: number };
    w.__loads5566 = 0;
    const f = document.createElement("iframe");
    f.setAttribute("data-probe-5566", "");
    f.setAttribute("sandbox", "allow-scripts");
    f.srcdoc = "<!doctype html><p>probe</p>";
    f.addEventListener("load", () => { w.__loads5566 += 1; });
    el.appendChild(f);
  });
  await expect.poll(() => page.evaluate(() => (window as unknown as { __loads5566: number }).__loads5566)).toBe(1);
  for (const to of [toPhone, toDesktop]) {
    await to(page);
    await page.waitForTimeout(500);
    await expect(page.locator("[data-shell-page] iframe[data-probe-5566]")).toHaveCount(1);
    expect(await page.evaluate(() => (window as unknown as { __loads5566: number }).__loads5566)).toBe(1);
  }
});

test("an open command bar stays open across the phone width, and Escape closes it", async ({ page }) => {
  await page.setViewportSize(DESKTOP);
  await setup(page, {});
  await page.goto("/");
  await expect(page.locator("[data-app-shell]")).toBeVisible();
  // The key listener mounts with the shell bar, a moment after the first paint.
  await page.waitForTimeout(2_000);
  await page.keyboard.press(`${process.platform === "darwin" ? "Meta" : "Control"}+k`);
  const bar = page.getByRole("dialog", { name: "Search or ask" });
  await expect(bar).toBeVisible();
  await toPhone(page);
  await expect(bar).toBeVisible();
  await toDesktop(page);
  await expect(bar).toBeVisible();
  // The words typed into the field are the bar's own state, and they start
  // again with the new frame. Only the open state is held (task 5205).
  await page.keyboard.press("Escape");
  await expect(bar).toHaveCount(0);
});

test("with the chat bar on, a bar that the phone opened does not draw its modal on the desktop (D102)", async ({ page }) => {
  await page.addInitScript(() => {
    for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-shell-chat"]) localStorage.setItem(k, "1");
  });
  await page.setViewportSize(PHONE);
  await setup(page, {});
  await page.goto("/");
  await expect(page.locator("[data-phone-nav-bar]")).toBeVisible();
  await page.waitForTimeout(2_000);
  // The phone has no field in a row, so the key opens the modal.
  await page.keyboard.press(`${process.platform === "darwin" ? "Meta" : "Control"}+k`);
  const bar = page.getByRole("dialog", { name: "Search or ask" });
  await expect(bar).toBeVisible();
  await toDesktop(page);
  await expect(bar).toHaveCount(0);
});
