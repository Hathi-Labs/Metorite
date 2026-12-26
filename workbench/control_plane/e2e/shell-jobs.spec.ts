import { expect, test, type Page, type Route } from "@playwright/test";
import { SAFE_EMPTY } from "./visual/harness";

/**
 * NS-2 slice 2, the three jobs, in a browser (`navigation_shell.md` §5.3).
 *
 * A job is a link, `?do=<id>`, and the app opens its form on arrival
 * (`lib/shell/doJob.tsx`). Each case is written so the obvious wrong build
 * fails it:
 *   1. Phone, Projects already cached in the tab: "New space" shows its draft
 *      row. ⚠️ A child's effect runs before its parent's, and the page's own
 *      reset closed the tree sheet in the same commit (verifier, 2026-10-09).
 *   2. Chat with a saved conversation: a plain visit restores it, and the job
 *      opens the new-session picker.
 *   3. An admin's "invite" link opens the invite form. A member never gets it.
 */

const member = (admin: boolean) => ({
  authenticated: true,
  email: "member@example.com",
  is_admin: admin,
  features: ["tasks", "projects", "chat", "people"],
  permissions: admin ? ["admin:members:read"] : [],
  roles: admin ? ["admin"] : ["employee"],
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
});

async function stub(page: Page, admin = false) {
  const json = (r: Route, body: unknown) =>
    r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  await page.route("**/api/**", (r) => json(r, SAFE_EMPTY));
  await page.route("**/api/auth/me", (r) => json(r, member(admin)));
  await page.route(/\/api\/admin\/(members|roles|members\/requests)(\?.*)?$/, (r) => json(r, []));
  await page.route(/\/api\/agent\/list(\?.*)?$/, (r) =>
    json(r, [{ name: "task-manager", description: "My Tasks", tags: ["tasks"], status: "live", agent_runtime: "maf" }]),
  );
  await page.addInitScript(() => {
    localStorage.setItem("cc-shell-bar", "1");
    localStorage.setItem("cc-shell-nav", "1");
  });
}

/** A client-side visit, so the page's cache from an earlier visit is kept. */
const push = (page: Page, url: string) =>
  page.evaluate((u) => (window as unknown as { next: { router: { push(s: string): void } } }).next.router.push(u), url);

test("phone: New space shows its draft row when Projects is already cached", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await stub(page);
  await page.goto("/projects");
  await page.waitForTimeout(4000);
  await push(page, "/tasks");
  await page.waitForURL("**/tasks");
  await push(page, "/projects?do=new-project");
  await expect(page.getByRole("textbox", { name: "New space" })).toBeVisible({ timeout: 15_000 });
  await expect(page).toHaveURL(/\/projects$/);
});

test("chat: a visit restores the conversation, and New chat opens the picker", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page);
  const picker = page.getByText("Choose an agent to chat with");
  await page.goto("/chat");
  await expect(picker).toBeVisible({ timeout: 15_000 });
  await page.getByText("Metorite", { exact: true }).last().click();
  await expect(picker).toBeHidden();
  await page.goto("/chat");
  await page.waitForTimeout(3000);
  await expect(picker).toBeHidden();
  await page.goto("/chat?do=new-chat");
  await expect(picker).toBeVisible({ timeout: 15_000 });
});

test("an admin's invite link opens the invite form", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, true);
  await page.goto("/settings/organization?do=invite");
  await expect(page.getByText("Work email", { exact: true })).toBeVisible({ timeout: 15_000 });
});

// Organisation moved from the account menu to the sidebar (owner,
// 2026-10-09). The job reads the held panes, not the door, so it must still
// reach the form from the command bar.
test("an admin's “invite” in the command bar opens the invite form", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page, true);
  await page.goto("/tasks");
  // The top bar's field is gone (GL-12, 30e72d332), and this frame has no chat
  // flag, so no Ask bar draws. Ctrl+K opens the same command bar. A press
  // before hydration does nothing, so press again until the dialog shows.
  const bar = page.getByRole("dialog", { name: "Search or ask" });
  await expect(async () => {
    if (!(await bar.isVisible())) await page.keyboard.press("Control+k");
    await expect(bar).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 30_000 });
  await bar.getByRole("combobox", { name: "Search or ask anything" }).fill("invite");
  await expect(bar.getByRole("option").first()).toContainText("Invite a member");
  await page.keyboard.press("Enter");
  await page.waitForURL((u) => u.pathname === "/settings/organization");
  await expect(page.getByText("Work email", { exact: true })).toBeVisible({ timeout: 15_000 });
});

test("a member's invite link opens nothing", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, false);
  await page.goto("/settings/organization?do=invite");
  await page.waitForTimeout(4000);
  await expect(page.getByText("Work email", { exact: true })).toHaveCount(0);
});

// OB-5: the chat opens a form that it filled. The person presses the button,
// so an open form must send nothing on its own (D-PM-40).
const writes = (page: Page, path: string) => {
  const seen: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && new URL(r.url()).pathname === path) seen.push(r.postData() ?? "");
  });
  return seen;
};

test("the chat fills one address and a name, and nothing is sent until the admin presses Invite", async ({ page }) => {
  test.setTimeout(120_000);
  const sent = writes(page, "/api/admin/members/invite");
  await stub(page, true);
  await page.goto(`/settings/organization?do=invite&fill.emails=${encodeURIComponent("ann+1@acme.test")}&fill.name=Ann`);
  const form = page.getByTestId("invite-form");
  await expect(form.getByLabel("Work email")).toHaveValue("ann+1@acme.test", { timeout: 15_000 });
  await expect(form.getByLabel("Display name (optional)")).toHaveValue("Ann");
  await expect(page).toHaveURL(/\/settings\/organization$/);
  await page.waitForTimeout(1500);
  expect(sent).toEqual([]);
  await form.getByTestId("invite-form-send").click();
  await expect.poll(() => sent.length).toBe(1);
  expect(JSON.parse(sent[0])).toMatchObject({ email: "ann+1@acme.test", display_name: "Ann", roles: ["member"] });
});

test("two filled addresses each show, the button counts them, and a refusal stays on the form", async ({ page }) => {
  test.setTimeout(120_000);
  await stub(page, true);
  const sent = writes(page, "/api/admin/members/invite");
  let release = () => {};
  const held = new Promise<void>((r) => { release = r; });
  await page.route("**/api/admin/members/invite", async (r) => {
    if ((r.request().postData() ?? "").includes("bo@")) {
      await held;
      return r.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: "No seat is free." }) });
    }
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ email_channel: "sent" }) });
  });
  await page.goto(`/settings/organization?do=invite&fill.emails=${encodeURIComponent("ann@acme.test\n\n\n\n\nbo@acme.test")}`);
  const form = page.getByTestId("invite-form");
  await expect(form.getByLabel("Work emails")).toHaveValue("ann@acme.test\nbo@acme.test", { timeout: 15_000 });
  await expect(form.getByTestId("invite-form-filled")).toContainText("Filled by AI");
  const send = form.getByTestId("invite-form-send");
  await expect(send).toHaveText("Invite 2 people");
  expect(sent).toEqual([]);
  await send.click();
  // The second send waits. A press beside the dialog must not close it.
  await expect.poll(() => sent.length).toBe(2);
  await page.mouse.click(5, 5);
  await expect(form).toBeVisible();
  release();
  await expect(form.getByTestId("invite-form-result")).toContainText("bo@acme.test");
  await expect(form.getByLabel("Work emails")).toHaveValue("bo@acme.test");
  // The next plain Invite starts empty, with no mark.
  await form.getByTestId("invite-form-close").click();
  await expect(form).toHaveCount(0);
  await push(page, "/settings/organization?do=invite");
  await expect(form.getByLabel("Work email")).toHaveValue("", { timeout: 15_000 });
  await expect(form.getByTestId("invite-form-filled")).toHaveCount(0);
});

test("a filled space name takes no focus, and saves on its button only, never on blur", async ({ page }) => {
  test.setTimeout(120_000);
  const made = writes(page, "/api/projects/nodes");
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page);
  await page.goto("/projects?do=new-project&fill.name=Website%20relaunch");
  const name = page.getByRole("textbox", { name: "New space" });
  await expect(name).toHaveValue("Website relaunch", { timeout: 15_000 });
  await expect(name).not.toBeFocused();
  await expect(page.getByText("Filled by AI", { exact: true })).toBeVisible();
  // A stray key, then a press elsewhere: the name changed, and still nothing saves.
  await name.press("End");
  await name.pressSequentially("o");
  await name.blur();
  await page.waitForTimeout(1000);
  await expect(name).toHaveValue("Website relauncho");
  expect(made).toEqual([]);
  await page.getByRole("button", { name: "Save new space" }).click();
  await expect.poll(() => made.length).toBe(1);
  expect(JSON.parse(made[0])).toMatchObject({ name: "Website relauncho" });
});

test("a space that the member names still saves on blur, and a filled one cancels", async ({ page }) => {
  test.setTimeout(120_000);
  const made = writes(page, "/api/projects/nodes");
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page);
  const name = page.getByRole("textbox", { name: "New space" });
  await page.goto("/projects?do=new-project&fill.name=Website");
  await expect(name).toHaveValue("Website", { timeout: 15_000 });
  await page.getByRole("button", { name: "Cancel new space" }).click();
  await expect(name).toHaveCount(0);
  await push(page, "/projects?do=new-project");
  await expect(name).toBeFocused({ timeout: 15_000 });
  await name.fill("Mine");
  await name.blur();
  await expect.poll(() => made.length).toBe(1);
  expect(JSON.parse(made[0])).toMatchObject({ name: "Mine" });
});

test("the chat's link with no name takes no focus and saves nothing on blur, and two presses make one space", async ({ page }) => {
  test.setTimeout(120_000);
  const made = writes(page, "/api/projects/nodes");
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page);
  let release = () => {};
  const held = new Promise<void>((r) => { release = r; });
  await page.route("**/api/projects/nodes", async (r) => {
    if (r.request().method() !== "POST") return r.fallback();
    await held;
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "s1", name: "Mine" }) });
  });
  await page.goto("/projects?do=new-project&fill.by=chat");
  const name = page.getByRole("textbox", { name: "New space" });
  await expect(name).toBeVisible({ timeout: 15_000 });
  await expect(name).not.toBeFocused();
  await expect(page.getByText("Opened by AI", { exact: true })).toBeVisible();
  const save = page.getByRole("button", { name: "Save new space" });
  await expect(save).toBeDisabled();
  await name.fill("Mine");
  await name.blur();
  await page.waitForTimeout(800);
  expect(made).toEqual([]);
  await save.dblclick();
  await page.waitForTimeout(800);
  expect(made).toHaveLength(1);
  // While the create runs, the row stays and says so. A second row cannot open and take its place.
  await expect(page.getByText("Saving…", { exact: true })).toBeVisible();
  await push(page, "/projects?do=new-project&fill.name=Second");
  await name.press("Escape");
  await expect(name).toHaveValue("Mine");
  await expect(name).not.toBeEditable();
  release();
  // The link that waited opens after the answer.
  await expect(name).toHaveValue("Second", { timeout: 15_000 });
  expect(made).toHaveLength(1);
  await page.getByRole("button", { name: "Cancel new space" }).click();
  await expect(name).toHaveCount(0);
});

test("a long filled name shows in full below its field", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page);
  const long = "Website relaunch for the new year";
  await page.goto(`/projects?do=new-project&fill.by=chat&fill.name=${encodeURIComponent(long)}`);
  await expect(page.getByRole("textbox", { name: "New space" })).toHaveValue(long, { timeout: 15_000 });
  await expect(page.getByText(long, { exact: true })).toBeVisible();
});

test("phone: a row that saves says so in the sheet, and a refusal gives the name back", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await stub(page);
  let release = () => {};
  let held = new Promise<void>((r) => { release = r; });
  await page.route("**/api/projects/nodes", async (r) => {
    if (r.request().method() !== "POST") return r.fallback();
    await held;
    return r.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "boom" }) });
  });
  await page.goto("/projects?do=new-project&fill.by=chat&fill.name=Website");
  const name = page.getByRole("textbox", { name: "New space" });
  const save = page.getByRole("button", { name: "Save new space" });
  const saving = page.getByText("Saving…", { exact: true });
  await expect(name).toHaveValue("Website", { timeout: 15_000 });
  await save.click();
  await expect(saving).toBeVisible();
  await expect(name).not.toBeEditable();
  await expect(page.getByRole("button", { name: "Cancel new space" })).toBeDisabled();
  release();
  await expect(saving).toHaveCount(0);
  await expect(name).toBeEditable();
  await expect(name).toHaveValue("Website");
  // The sheet closes during a second try, and opens again. The row does not stay locked.
  held = new Promise<void>((r) => { release = r; });
  await save.click();
  await expect(saving).toBeVisible();
  await page.mouse.click(195, 200);
  await expect(name).toHaveCount(0);
  await page.getByRole("button", { name: "Projects", exact: true }).last().click();
  await expect(saving).toBeVisible();
  release();
  await expect(saving).toHaveCount(0);
  await expect(name).toBeEditable();
  await name.fill("Edited");
  await save.click();
  await expect(name).toBeEditable();
  // The sheet closes after the refusal. The row keeps the refused name for the next look.
  await page.mouse.click(195, 200);
  await expect(name).toHaveCount(0);
  await page.getByRole("button", { name: "Projects", exact: true }).last().click();
  await expect(name).toHaveValue("Edited");
  // With the refused row out of sight, "New project" opens a new row. It never does nothing.
  await page.mouse.click(195, 200);
  await expect(name).toHaveCount(0);
  await push(page, "/projects?do=new-project");
  await expect(name).toHaveValue("", { timeout: 15_000 });
  await expect(name).toBeFocused();
});

// Task 6823: the command bar is a dialog, and it gave the focus back to its opener when it closed. The new row had
// just taken the focus, so it lost it, and an empty row that loses the focus closes itself.
for (const [where, width, height] of [["desktop", 1440, 900], ["phone", 390, 844]] as const) {
  test(`${where}: New space from the command bar on Projects leaves one empty row with the cursor in it`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height });
    await stub(page);
    await page.goto("/projects");
    const name = page.getByRole("textbox", { name: "New space" });
    const field = page.getByRole("dialog", { name: "Search or ask" }).locator("input");
    // The shell binds the key after its first read.
    await expect(async () => {
      if (!(await field.isVisible())) await page.keyboard.press("Control+k");
      await expect(field).toBeVisible({ timeout: 1_500 });
    }).toPass({ timeout: 30_000 });
    await field.fill("new space");
    await expect(page.getByRole("option", { name: /New space/ }).first()).toBeVisible();
    await field.press("Enter");
    await expect(field).toHaveCount(0);
    // Longer than the exit move of the bar: a late return of the focus has its chance.
    await page.waitForTimeout(1_000);
    await expect(name).toHaveCount(1);
    await expect(name).toHaveValue("");
    await expect(name).toBeFocused();
    await page.keyboard.type("Ops");
    await expect(name).toHaveValue("Ops");
  });
}

test("phone: a refused name of the member's own row comes back, and only Enter sends it again", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await stub(page);
  let sent = 0;
  let release = () => {};
  const held = new Promise<void>((r) => { release = r; });
  await page.route("**/api/projects/nodes", async (r) => {
    if (r.request().method() !== "POST") return r.fallback();
    sent += 1;
    await held;
    return r.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "boom" }) });
  });
  await page.goto("/projects?do=new-project");
  const name = page.getByRole("textbox", { name: "New space" });
  await expect(name).toBeFocused({ timeout: 15_000 });
  await name.fill("Ops");
  await name.press("Enter");
  await expect(page.getByText("Saving…", { exact: true })).toBeVisible();
  // The sheet closes and opens again while the create runs. Then the server refuses it.
  await page.mouse.click(195, 200);
  await expect(name).toHaveCount(0);
  await page.getByRole("button", { name: "Projects", exact: true }).last().click();
  await expect(name).toHaveValue("Ops");
  release();
  await expect(name).toBeEditable();
  await expect(name).toHaveValue("Ops");
  expect(sent).toBe(1);
  await name.focus();
  await name.blur();
  await page.waitForTimeout(500);
  expect(sent).toBe(1);
  await expect(name).toHaveValue("Ops");
  await name.press("Enter");
  await expect.poll(() => sent).toBe(2);
});

test("a new press after a refusal starts an empty row, and a blur sends nothing", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page);
  let sent = 0;
  await page.route("**/api/projects/nodes", (r) => {
    if (r.request().method() !== "POST") return r.fallback();
    sent += 1;
    return r.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "boom" }) });
  });
  await page.goto("/projects?do=new-project");
  const name = page.getByRole("textbox", { name: "New space" });
  await expect(name).toBeFocused({ timeout: 15_000 });
  await name.fill("Ops");
  await name.press("Enter");
  await expect.poll(() => sent).toBe(1);
  await expect(name).toBeEditable();
  await expect(name).toHaveValue("Ops");
  await page.getByRole("button", { name: "New space" }).first().click();
  await expect(name).toHaveValue("");
  await expect(name).toBeFocused();
  await name.blur();
  await page.waitForTimeout(500);
  expect(sent).toBe(1);
});

test("Escape in the command bar still gives the focus back to its opener", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await stub(page);
  await page.goto("/projects");
  const opener = page.getByRole("button", { name: "New space" }).first();
  const field = page.getByRole("dialog", { name: "Search or ask" }).locator("input");
  await expect(async () => {
    if (!(await field.isVisible())) {
      await opener.focus();
      await page.keyboard.press("Control+k");
    }
    await expect(field).toBeFocused({ timeout: 1_500 });
  }).toPass({ timeout: 30_000 });
  await field.press("Escape");
  await expect(field).toHaveCount(0);
  await expect(opener).toBeFocused();
});
