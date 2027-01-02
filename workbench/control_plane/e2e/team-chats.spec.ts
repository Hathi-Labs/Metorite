import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * Team chats, in a real browser (TC-4, task 6038, `team_chats.md` §7.5).
 *
 * vitest has no DOM here, so only a browser can see what a key does in a form,
 * and what stands on the screen after a click. Each case is a fault that the
 * review of TC-4 found, and each one fails with the fix taken out:
 *
 *   1. Enter in a field took the first person off the list.
 *   2. The last person could not leave the list of a group.
 *   3. A newer file sent the zone of the browser, and a new group did not say
 *      which zone it used.
 *   4. A person taken off the list kept the messages on an idle screen.
 *   5. "Show all" on the newest message jumped past it.
 *   6. A shorter time to keep erased messages with no question.
 *
 * The tab "What happened" (TC-5b, task 6077, §7.7) has its cases at the end.
 */

const ME = {
  email: "asha@acme.example",
  name: "Asha Rao",
  authenticated: true,
  is_active: true,
  is_admin: true,
  features: ["chat", "projects", "email"],
  permissions: ["admin:access:manage"],
  capabilities: ["admin:access:manage"],
  roles: ["owner"],
  organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

const ID = "3f2a9c1e-0000-4000-8000-000000000001";
const reader = (email: string, name: string) => ({ email, name, active: true });
const ARUN = reader("arun@acme.example", "Arun Nair");
const MEENA = reader("meena@acme.example", "Meena Iyer");

const CHAT = {
  id: ID,
  title: "Dispatch",
  kind: "whatsapp_group",
  message_count: 40,
  first_at: "2026-01-03T04:00:00Z",
  last_at: "2026-12-09T04:40:00Z",
  can_read: true,
  keep_days: 365 as number | null,
  readers: [ARUN, MEENA],
};

const messages = (last: string) =>
  Array.from({ length: 40 }, (_, i) => ({
    id: `00000000-0000-4000-8000-${String(i).padStart(12, "0")}`,
    sent_at: new Date(Date.UTC(2026, 11, 9, 4, i)).toISOString(),
    kind: "text",
    sender: i % 2 ? "Arun" : "Meena",
    body: i === 39 ? last : `message ${i}`,
    media_name: null,
    edited: false,
  }));

const insight = (n: number, over: object) => ({
  id: `i${n}`,
  kind: "promise",
  label: "Will send the revised quote",
  due_on: null,
  sure: true,
  state: "open",
  message_id: `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`,
  sent_at: "2026-12-09T04:03:00Z",
  sender: "Arun",
  body: "kal subah bhej dunga",
  ...over,
});

interface Sent {
  method: string;
  path: string;
  body: string;
}

interface World {
  sent: Sent[];
  /** The answer of the list. A test changes it while the page is open. */
  list: { status: number; body: unknown };
  /** The answer of What happened. */
  insights: { status: number; body: unknown };
}

async function openTeamChats(page: Page, newest = "the newest message"): Promise<World> {
  const world: World = {
    sent: [],
    list: { status: 200, body: { chats: [CHAT], can_manage: true } },
    insights: {
      status: 200,
      body: { insights: [insight(3, {}), insight(2, { kind: "problem", label: "A pallet broke", sure: false, sender: "Meena" })] },
    },
  };
  await stubApi(page, {
    "auth/me": ME,
    "chat/directory": { people: [{ subject: ME.email, displayName: ME.name, kind: "person" }], groups: [] },
  });
  await page.route("**/api/team-chats**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace("/api/team-chats", "");
    const method = request.method();
    if (method !== "GET") world.sent.push({ method, path, body: request.postData() ?? "" });
    if (method === "PATCH") return route.fulfill({ json: { chat: CHAT } });
    if (method === "POST") {
      const counts = { added: 1, skipped: 0, too_old: 0, first_at: null, last_at: null };
      return route.fulfill({ status: path === "" ? 201 : 200, json: { chat: CHAT, counts } });
    }
    return route.fulfill({ status: world.list.status, json: world.list.body as object });
  });
  await page.route("**/api/team-chats/*/messages**", (route) =>
    route.fulfill({ json: { chat: {}, messages: messages(newest), has_older: false, has_newer: false } }),
  );
  await page.route("**/api/team-chats/*/insights", (route) =>
    route.fulfill({ status: world.insights.status, json: world.insights.body as object }),
  );
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/team-chats");
  await expect(page.getByRole("region", { name: "Messages of Dispatch" })).toBeVisible({ timeout: 30_000 });
  return world;
}

async function act(page: Page, name: string) {
  await page.getByRole("button", { name: "Change this group" }).click();
  await page.getByRole("menuitem", { name }).click();
}

async function pickFile(page: Page) {
  await page.locator('input[type="file"]').setInputFiles({
    name: "WhatsApp Chat with Sales.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("09/12/26, 4:12 pm - Arun: hello"),
  });
}

test.describe("team chats", () => {
  test.setTimeout(90_000);

  test("Enter in a field takes nobody off the list", async ({ page }) => {
    const world = await openTeamChats(page);
    await act(page, "Change who can read it");
    const dialog = page.getByRole("dialog");
    await dialog.getByPlaceholder("Add a person").click();
    await page.keyboard.type("zz");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(400);
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Take Arun Nair off the list" })).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Take Meena Iyer off the list" })).toBeVisible();
    expect(world.sent).toEqual([]);
    await dialog.getByRole("button", { name: "Cancel" }).click();

    // The name of a new group: Enter adds the group, with the person still on the list.
    await page.getByRole("button", { name: "Add a group" }).first().click();
    await pickFile(page);
    const add = page.getByRole("dialog");
    await expect(add.getByRole("button", { name: "Take Asha Rao off the list" })).toBeVisible();
    await add.getByRole("textbox", { name: "Name" }).press("Enter");
    await expect(add.getByText("1 message brought in")).toBeVisible();
    expect(world.sent.map((s) => `${s.method} ${s.path}`)).toEqual(["POST "]);
    expect(world.sent[0].body).toContain(ME.email);
  });

  test("the last person may leave the list of a group", async ({ page }) => {
    const world = await openTeamChats(page);
    await act(page, "Change who can read it");
    // By its name: the toast of the save has the role of a dialog too.
    const dialog = page.getByRole("dialog", { name: "Who can read this group" });
    await dialog.getByRole("button", { name: "Take Arun Nair off the list" }).click();
    await dialog.getByRole("button", { name: "Take Meena Iyer off the list" }).click();
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toBeHidden();
    expect(world.sent.map((s) => JSON.parse(s.body))).toEqual([
      { remove_readers: [ARUN.email, MEENA.email] },
    ]);
  });

  test("a new group says which zone it uses, and a newer file sends none", async ({ page }) => {
    const world = await openTeamChats(page);
    await page.getByRole("button", { name: "Add a group" }).first().click();
    await pickFile(page);
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText(/^The times in the file are in .+\. Change$/)).toBeVisible();
    await dialog.getByRole("button", { name: "Change the time zone" }).click();
    await page.getByPlaceholder("Type to filter").fill("Gulf time");
    await page.getByRole("option", { name: /Asia\/Dubai/ }).click();
    await expect(dialog.getByText("The times in the file are in Gulf time. Change")).toBeVisible();
    await dialog.getByRole("button", { name: "Add group" }).click();
    await expect(dialog.getByText("1 message brought in")).toBeVisible();
    expect(world.sent[0].body).toMatch(/name="tz"\s+Asia\/Dubai/);
    await dialog.getByRole("button", { name: "Done" }).click();

    await act(page, "Bring in a newer file");
    await pickFile(page);
    await page.getByRole("button", { name: "Bring in", exact: true }).click();
    await expect(page.getByText("1 new message brought in.")).toBeVisible();
    expect(world.sent[1].path).toBe(`/${ID}/import`);
    expect(world.sent[1].body).not.toContain('name="tz"');
  });

  for (const [why, status, body] of [
    ["is not on the list any more", 200, { chats: [], can_manage: false }],
    ["may not open the page any more", 403, { detail: { code: "not_allowed", message: "x" } }],
    ["is signed out", 401, { error: "x" }],
  ] as const) {
    test(`the messages leave an idle screen when the person ${why}`, async ({ page }) => {
      const world = await openTeamChats(page);
      await expect(page.getByText("the newest message")).toBeVisible();
      world.list = { status, body };
      // The tab comes back. Nothing else happens: no click, no scroll.
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
      await expect(page.getByText("the newest message")).toBeHidden({ timeout: 5_000 });
      await expect(page.getByText("message 38")).toBeHidden();
    });
  }

  test("Show all on the newest message keeps the place", async ({ page }) => {
    await openTeamChats(page, `${"A long line of a long message. ".repeat(220)} the very end`);
    const box = page.getByRole("region", { name: "Messages of Dispatch" });
    await page.waitForTimeout(800); // The room for the Ask bar comes a moment later.
    const before = await box.evaluate((e) => e.scrollTop);
    await page.getByRole("button", { name: "Show all" }).click();
    await page.waitForTimeout(600);
    await expect(page.getByRole("button", { name: "Show less" })).toBeAttached();
    expect(Math.abs((await box.evaluate((e) => e.scrollTop)) - before)).toBeLessThanOrEqual(2);
  });

  test("a shorter time to keep asks first, and a longer one does not", async ({ page }) => {
    const world = await openTeamChats(page);
    const choose = async (label: string) => {
      await act(page, "Keep messages for...");
      await page.getByRole("dialog").getByRole("button", { name: /Keep messages for/ }).click();
      await page.getByRole("option", { name: label }).click();
      await page.getByRole("dialog").getByRole("button", { name: "Save" }).click();
    };
    await choose("30 days");
    const question = page.getByRole("dialog").filter({ hasText: "cannot be undone" });
    await expect(question).toContainText(/erases the messages before \d+ \w{3}/);
    expect(world.sent).toEqual([]);
    await question.getByRole("button", { name: "Cancel" }).last().click();
    // Back in the dialog, with the choice still there.
    await page.getByRole("dialog").getByRole("button", { name: "Save" }).click();
    await page.getByRole("button", { name: "Erase them" }).click();
    await expect.poll(() => world.sent.map((s) => JSON.parse(s.body))).toEqual([{ keep_days: 30 }]);

    await choose("Until I remove it");
    await expect.poll(() => world.sent.length).toBe(2);
    expect(JSON.parse(world.sent[1].body)).toEqual({ keep_days: null });

    // No message is that old, so there is nothing to ask.
    world.list = {
      status: 200,
      body: { chats: [{ ...CHAT, first_at: new Date(Date.now() - 86_400_000).toISOString() }], can_manage: true },
    };
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await page.waitForTimeout(600);
    await choose("90 days");
    await expect.poll(() => world.sent.length).toBe(3);
    expect(JSON.parse(world.sent[2].body)).toEqual({ keep_days: 90 });
  });

  test("an item of What happened opens its message, and Back comes back to the items", async ({ page }) => {
    await openTeamChats(page);
    await expect(page.getByRole("tab", { name: "Messages" })).toHaveAttribute("aria-selected", "true");
    await page.getByRole("tab", { name: "What happened" }).click();
    // The dev server compiles the route of one group now, and that can take long.
    await expect(page).toHaveURL(new RegExp(`/team-chats/${ID}\\?view=happened$`), { timeout: 30_000 });
    const items = page.getByRole("tabpanel").getByRole("listitem");
    await expect(items).toHaveCount(2);
    await expect(items.nth(0)).toContainText("Promised");
    await expect(items.nth(0)).not.toContainText("Maybe");
    await expect(items.nth(1)).toContainText("Maybe");
    await expect(page.getByText("the newest message")).toBeHidden();

    await items.nth(0).getByRole("link").click();
    await expect(page).toHaveURL(/\?message=00000000-0000-4000-8000-000000000003$/);
    await expect(page.getByRole("tab", { name: "Messages" })).toHaveAttribute("aria-selected", "true");
    await expect(page.getByText("message 3", { exact: true })).toBeInViewport();
    await page.goBack();
    await expect(items).toHaveCount(2);
    await expect(items.nth(0)).toBeVisible();

    // The messages kept their place under the items.
    await page.getByRole("tab", { name: "Messages" }).click();
    await expect(page.getByText("message 3", { exact: true })).toBeInViewport();
  });

  test("a link to a message opens the messages, and a group with no item says one sentence", async ({ page }) => {
    const world = await openTeamChats(page);
    world.insights.body = { insights: [] };
    await page.goto(`/team-chats/${ID}?view=happened&message=00000000-0000-4000-8000-000000000003`);
    await expect(page.getByText("message 3", { exact: true })).toBeInViewport({ timeout: 30_000 });
    await page.getByRole("tab", { name: "What happened" }).click();
    await expect(page.getByText("Nothing to show from the last 30 days.")).toBeVisible();
  });

  test("a person who may not read the group sees what an unknown group shows", async ({ page }) => {
    const world = await openTeamChats(page);
    await page.goto("/team-chats/3f2a9c1e-0000-4000-8000-00000000dead");
    const main = page.locator("body");
    await expect(page.getByText("You cannot read this group.")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("tab")).toHaveCount(0);
    const unknown = await main.innerText();

    world.insights = { status: 404, body: { detail: { code: "no_chat", message: "x" } } };
    await page.goto(`/team-chats/${ID}?view=happened`);
    await expect(page.getByText("You cannot read this group.")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("tab")).toHaveCount(0);
    expect(await main.innerText()).toBe(unknown);
  });
});

/**
 * A file from the Android share sheet (TC-L7, §7.14). A form with a file sends
 * the same POST as the share sheet. The real worker `share-worker.js` answers
 * it here, so this is the one test of the whole path in a browser.
 */
test.describe("a file from the share sheet", () => {
  test.setTimeout(90_000);

  /** The installed app. `isStandalone` reads this flag, and Playwright has no display mode. */
  const installed = (page: Page) =>
    page.addInitScript(() => Object.defineProperty(navigator, "standalone", { value: true }));

  const hasWorker = (page: Page) =>
    page.evaluate(async () => {
      const found = await navigator.serviceWorker.getRegistration("/team-chats/share");
      return found?.active?.state === "activated" && found.scope.endsWith("/team-chats/share");
    });

  async function shareFile(page: Page, name: string) {
    await page.evaluate((fileName) => {
      const form = document.createElement("form");
      form.method = "POST";
      form.enctype = "multipart/form-data";
      form.action = "/team-chats/share";
      const input = document.createElement("input");
      input.type = "file";
      input.name = "file";
      const files = new DataTransfer();
      files.items.add(new File(["09/12/26, 4:12 pm - Arun: hello"], fileName, { type: "text/plain" }));
      input.files = files.files;
      form.append(input);
      document.body.append(form);
      form.submit();
    }, name);
  }

  test("opens the dialog with the file, and sends nothing before the admin does", async ({ page }) => {
    await installed(page);
    const world = await openTeamChats(page);
    await expect.poll(() => hasWorker(page)).toBe(true);
    await shareFile(page, "WhatsApp Chat with Sales.txt");
    const dialog = page.getByRole("dialog", { name: "Add a group" });
    await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue("Sales", { timeout: 30_000 });
    await expect(page).toHaveURL(/\/team-chats$/);
    expect(world.sent).toEqual([]);
    await dialog.getByRole("textbox", { name: "Name" }).press("Enter");
    await expect(dialog.getByText("1 message brought in")).toBeVisible();
    expect(world.sent.map((s) => `${s.method} ${s.path}`)).toEqual(["POST "]);
    expect(world.sent[0].body).toContain("Arun: hello");

    // The file is gone: the same address opens no file again.
    await page.goto("/team-chats?shared=file");
    await expect(page.getByText("The file did not arrive.")).toBeVisible({ timeout: 30_000 });
  });

  test("goes to the group that has the name of the file", async ({ page }) => {
    await installed(page);
    await openTeamChats(page);
    await expect.poll(() => hasWorker(page)).toBe(true);
    await shareFile(page, "WhatsApp Chat with Dispatch.txt");
    await expect(page.getByRole("dialog", { name: "Bring in a newer file for Dispatch" })).toBeVisible({
      timeout: 30_000,
    });
  });

  test("asks for the share again when the phone has no worker yet", async ({ page }) => {
    const world = await openTeamChats(page);
    expect(await hasWorker(page)).toBe(false);
    await shareFile(page, "WhatsApp Chat with Sales.txt");
    await expect(page.getByText("The file did not arrive.")).toBeVisible({ timeout: 30_000 });
    expect(world.sent).toEqual([]);
  });

  test("a tab takes no file, so a form on another site cannot fill the dialog", async ({ page, context }) => {
    const app = await context.newPage();
    await installed(app);
    await openTeamChats(app);
    await expect.poll(() => hasWorker(app)).toBe(true);
    await app.close();

    await openTeamChats(page);
    await shareFile(page, "WhatsApp Chat with Dispatch.txt");
    await expect(page.getByText("The file did not arrive.")).toBeVisible({ timeout: 30_000 });
    expect(await page.evaluate(() => caches.has("shared-file"))).toBe(false);
  });

  test("a file that nobody took goes when the page opens again", async ({ page }) => {
    await installed(page);
    await openTeamChats(page);
    await page.evaluate(async () => (await caches.open("shared-file")).put("/shared-file", new Response("x")));
    await page.reload();
    await expect.poll(() => page.evaluate(() => caches.has("shared-file")), { timeout: 30_000 }).toBe(false);
  });

  test("tells a member who is no admin, and opens no dialog", async ({ page }) => {
    await installed(page);
    const world = await openTeamChats(page);
    await expect.poll(() => hasWorker(page)).toBe(true);
    world.list = { status: 200, body: { chats: [CHAT], can_manage: false } };
    await shareFile(page, "WhatsApp Chat with Sales.txt");
    await expect(page.getByText("Only an admin can do this.").first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("dialog", { name: "Add a group" })).toBeHidden();
    expect(await page.evaluate(() => caches.has("shared-file"))).toBe(false);
  });
});

/** Link a group that was here before (TC-WA-3, §7.12.6 item 4, task 6470). */
test.describe("a WhatsApp group that goes on", () => {
  test.setTimeout(90_000);

  test("the notice names the readers who stay, and a new reader takes the tick off", async ({ page }) => {
    const world = await openTeamChats(page);
    await page.route("**/api/team-chats/whatsapp", (route) =>
      route.fulfill({
        json: {
          state: "connected", name: "Shop front", last_message_at: null, risk_read: true,
          holes: { count: 0, oldest_from: null, shown: [] },
        },
      }),
    );
    await page.route("**/api/team-chats/whatsapp/groups", (route) =>
      route.fulfill({
        json: {
          groups: [
            { id: "g1@g.us", title: "Dispatch", size: 6, linked: false, file_channel_id: null, kept_channel_id: ID },
          ],
        },
      }),
    );
    await page.reload();
    await page.getByRole("button", { name: /WhatsApp/ }).first().click();
    await page.getByRole("button", { name: "Pick Dispatch" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByPlaceholder("Add a person").click();
    await page.keyboard.type("Asha");
    await page.getByRole("option", { name: /Asha Rao/ }).click();
    await expect(dialog.getByText("These people can look it up: Arun Nair, Meena Iyer and Asha Rao.")).toBeVisible();
    const tick = dialog.getByRole("checkbox", { name: "I posted this notice in the group" });
    const link = dialog.getByRole("button", { name: "Link group" });
    await tick.click();
    await expect(link).toBeEnabled();

    // Another admin adds Ravi. The list reads again, so the words are not the posted ones.
    const RAVI = reader("ravi@acme.example", "Ravi Shah");
    world.list = { status: 200, body: { chats: [{ ...CHAT, readers: [ARUN, MEENA, RAVI] }], can_manage: true } };
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect(dialog.getByText("Arun Nair, Meena Iyer, Ravi Shah and Asha Rao.")).toBeVisible();
    await expect(tick).not.toBeChecked();
    await expect(link).toBeDisabled();

    // The company gets the photos and files too (FILES-6b). The notice says so, and the tick is off again.
    await tick.click();
    await expect(link).toBeEnabled();
    world.list = { status: 200, body: { chats: [{ ...CHAT, readers: [ARUN, MEENA, RAVI] }], can_manage: true, files_on: true } };
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect(
      dialog.getByText("We keep the messages, the photos and the files. These people can look them up: Arun Nair, Meena Iyer, Ravi Shah and Asha Rao."),
    ).toBeVisible();
    await expect(tick).not.toBeChecked();
    await expect(link).toBeDisabled();
    expect(world.sent).toEqual([]);
  });
});

/** The words of the files (FILES-6b, §7.15.9, task 6840), on the flag and off it. */
test.describe("the words on the photos and files", () => {
  test.setTimeout(90_000);

  for (const on of [false, true]) {
    test(`the notice and Disconnect ${on ? "name the files" : "say what they say today"}`, async ({ page }) => {
      const world = await openTeamChats(page);
      if (on) world.list = { status: 200, body: { chats: [CHAT], can_manage: true, files_on: true } };
      await page.route("**/api/team-chats/whatsapp", (route) =>
        route.fulfill({
          json: {
            state: "connected", name: "Shop front", last_message_at: null, risk_read: true,
            holes: { count: 0, oldest_from: null, shown: [] },
          },
        }),
      );
      await page.route("**/api/team-chats/whatsapp/groups", (route) =>
        route.fulfill({
          json: { groups: [{ id: "g1@g.us", title: "Dispatch", size: 6, linked: true, file_channel_id: null }] },
        }),
      );
      await page.reload();

      await page.getByRole("button", { name: "Add a group" }).first().click();
      await pickFile(page);
      const add = page.getByRole("dialog");
      await add.getByRole("button", { name: "Add group" }).click();
      await expect(add.getByText(on ? "We keep the messages, the photos and the files. These people can look them up:" : "These people can look it up:")).toBeVisible();
      await add.getByRole("button", { name: "Done" }).click();

      await page.getByRole("button", { name: /WhatsApp/ }).first().click();
      await expect(page.getByText(/^Unlink stops new messages\./)).toHaveText(
        "Unlink stops new messages. The messages that are here stay until you remove the group.",
      );
      await page.getByRole("button", { name: "Disconnect" }).click();
      await expect(page.getByText(/^The number stops bringing in new messages\./)).toHaveText(
        "The number stops bringing in new messages. The messages that are here stay. " +
          (on
            ? "The photos and files that the number brought in are deleted. The ones from an exported file stay. " +
              "Copies of files that a person saved stay with that person. "
            : "") +
          "You can connect again later.",
      );
      expect(world.sent.map((s) => `${s.method} ${s.path}`)).toEqual(["POST "]);
    });
  }
});

/** An Unlink deletes the photos and files that the number brought, so it asks first (task 7317, §7.12.6). */
test.describe("an Unlink that deletes photos and files", () => {
  test.setTimeout(90_000);

  type Row = { id: string; title: string; linked: boolean; live_files?: number; answers_on?: boolean; left?: boolean };
  const ASKS = /^New messages stop coming in\./;

  /** The dialog of the number. `rows` is the list now, and `calls` holds each request of the number. */
  async function openNumber(page: Page, on: boolean, rows: Row[]) {
    const world = await openTeamChats(page);
    if (on) world.list = { status: 200, body: { chats: [CHAT], can_manage: true, files_on: true } };
    const number = {
      rows,
      /** The flag, as `/groups` answers it. */
      on,
      broken: false,
      calls: [] as string[],
      /** The groups of each POST. */
      unlinked: [] as string[],
      /** The next GET of this path waits for `go`, and then it answers as the number is at that time. */
      slow: null as { path: string; wait: Promise<void> } | null,
      hold(path: string) {
        let go = () => {};
        number.slow = { path, wait: new Promise<void>((done) => (go = done)) };
        return go;
      },
    };
    await page.route("**/api/team-chats/whatsapp**", async (route) => {
      const request = route.request();
      const path = new URL(request.url()).pathname.replace("/api/team-chats/whatsapp", "");
      number.calls.push(`${request.method()} ${path}`);
      if (request.method() === "GET" && number.slow?.path === path) {
        const { wait } = number.slow;
        number.slow = null;
        await wait;
      }
      const total = number.rows.reduce((sum, r) => sum + (r.live_files ?? 0), 0);
      const status = {
        state: "connected", name: "Shop front", last_message_at: null, pairing_by_other: false,
        holes: { count: 0, oldest_from: null, shown: [] }, ...(total ? { live_files: total } : {}),
      };
      if (path === "/groups") {
        if (number.broken) return route.fulfill({ status: 503, json: { detail: { code: "wa_unavailable", message: "x" } } });
        const groups = number.rows.map((r) => ({ size: 6, file_channel_id: null, kept_channel_id: null, ...r }));
        return route.fulfill({ json: { groups, ...(number.on ? { files_on: true } : {}) } });
      }
      if (path === "/unlink") {
        const { group_id } = JSON.parse(request.postData() ?? "{}") as { group_id: string };
        number.unlinked.push(group_id);
        // The server drops a group that the number left. Nothing holds it in the list after its link.
        number.rows = number.rows
          .filter((r) => !(r.id === group_id && r.left))
          .map((r) => (r.id === group_id ? { id: r.id, title: r.title, linked: false } : r));
        return route.fulfill({ json: { status: "unlinked" } });
      }
      return route.fulfill({ json: status });
    });
    await page.reload();
    await page.getByRole("button", { name: /WhatsApp/ }).first().click();
    await expect(page.getByRole("button", { name: `Unlink ${rows[0].title}` })).toBeVisible();
    number.calls.length = 0;
    return number;
  }

  const DISPATCH: Row = { id: "g1@g.us", title: "Dispatch", linked: true };
  const SALES: Row = { id: "g2@g.us", title: "Sales", linked: true };

  for (const on of [true, false]) {
    test(`asks with the count, and Cancel sends nothing, ${on ? "on the flag" : "for a company that left the flag"}`, async ({ page }) => {
      const number = await openNumber(page, on, [{ ...DISPATCH, live_files: 3 }, SALES]);
      const press = page.getByRole("button", { name: "Unlink Dispatch" });
      await press.click();
      const ask = page.getByRole("dialog", { name: "Unlink this group?" });
      await expect(ask.getByText("Dispatch")).toBeVisible();
      await expect(ask.getByText(ASKS)).toHaveText(
        "New messages stop coming in. The messages that are here stay. " +
          "The 3 photos and files that the number brought to the group are deleted. The ones from an exported file stay. " +
          "Copies of files that a person saved stay with that person. A new link does not bring back a deleted file.",
      );
      await expect(ask.getByRole("button", { name: "Cancel" }).last()).toBeFocused();
      // Enter means Cancel, and the focus goes back to the button.
      await page.keyboard.press("Enter");
      await expect(ask).toHaveCount(0);
      await expect(press).toBeFocused();
      expect(number.calls).toEqual(["GET /groups"]);

      await press.click();
      await ask.getByRole("button", { name: "Unlink and delete 3 files" }).click();
      await expect(page.getByRole("button", { name: "Pick Dispatch" })).toBeVisible();
      await expect(ask).toHaveCount(0);
      expect(number.calls.filter((c) => c.startsWith("POST"))).toEqual(["POST /unlink"]);
      // The other group has no file, so it asks nothing.
      number.calls.length = 0;
      await page.getByRole("button", { name: "Unlink Sales" }).click();
      await expect(page.getByRole("button", { name: "Pick Sales" })).toBeVisible();
      expect(number.calls).toEqual([...(on ? ["GET /groups"] : []), "POST /unlink", "GET /groups"]);
    });
  }

  test("counts a file that came in after the list, and unlinks nothing with no answer", async ({ page }) => {
    const number = await openNumber(page, true, [DISPATCH]);
    number.broken = true;
    await page.getByRole("button", { name: "Unlink Dispatch" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "We cannot reach WhatsApp" })).toBeVisible();
    number.broken = false;
    number.rows = [{ ...DISPATCH, live_files: 1 }];
    await page.getByRole("button", { name: "Unlink Dispatch" }).click();
    await expect(page.getByText(ASKS)).toContainText("The photo or file that the number brought to the group is deleted.");
    await expect(page.getByRole("button", { name: "Unlink and delete 1 file" })).toBeVisible();
    // Each linked group asks now, so the line under the list goes.
    await expect(page.getByText(/^Unlink stops new messages\./)).toHaveCount(0);
    expect(number.calls.filter((c) => c.startsWith("POST"))).toEqual([]);
  });

  test("the Disconnect question holds the count of the whole number, also off the flag", async ({ page }) => {
    const number = await openNumber(page, false, [{ ...DISPATCH, live_files: 3 }, { ...SALES, live_files: 9 }]);
    // An Unlink takes 3 of the 12, and the question knows it.
    await page.getByRole("button", { name: "Unlink Dispatch" }).click();
    await page.getByRole("button", { name: "Unlink and delete 3 files" }).click();
    await expect(page.getByRole("button", { name: "Pick Dispatch" })).toBeVisible();
    await page.getByRole("button", { name: "Disconnect" }).click();
    await expect(page.getByText(/^The number stops bringing in new messages\./)).toContainText(
      "The 9 photos and files that the number brought in are deleted. The ones from an exported file stay.",
    );
    await page.getByRole("dialog", { name: "Disconnect WhatsApp?" }).getByRole("button", { name: "Cancel" }).last().click();
    await expect(page.getByRole("button", { name: "Disconnect" })).toBeFocused();
    expect(number.calls.filter((c) => c.includes("disconnect"))).toEqual([]);
  });

  const question = (page: Page) => page.getByRole("dialog", { name: "Unlink this group?" });
  const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

  /** Presses on more than one button in one moment, before the page can draw a button as off. */
  async function pressAtOnce(page: Page, ...labels: string[]) {
    await page.evaluate((all) => {
      const buttons = Array.from(document.querySelectorAll<HTMLButtonElement>("button"));
      for (const b of all.map((l) => buttons.find((x) => (x.getAttribute("aria-label") ?? x.textContent) === l))) b?.click();
    }, labels);
  }

  test("two presses give one question, for the first group, and one request", async ({ page }) => {
    const number = await openNumber(page, true, [{ ...DISPATCH, live_files: 3 }, { ...SALES, live_files: 9 }]);
    const go = number.hold("/groups");
    await pressAtOnce(page, "Unlink Dispatch", "Unlink Sales", "Disconnect");
    for (const name of ["Unlink Sales", "Disconnect"]) await expect(button(page, name)).toBeDisabled();
    go();
    await expect(question(page).getByText(ASKS)).toContainText("The 3 photos and files");
    await expect(question(page).getByText("Dispatch")).toBeVisible();
    await expect(page.getByRole("dialog", { name: "Disconnect WhatsApp?" })).toHaveCount(0);
    expect(number.calls).toEqual(["GET /groups"]);
    await question(page).getByRole("button", { name: "Unlink and delete 3 files" }).click();
    await expect(button(page, "Pick Dispatch")).toBeEnabled();
    await expect(question(page)).toHaveCount(0);
    expect(number.unlinked).toEqual([DISPATCH.id]);
    await expect(button(page, "Unlink Sales")).toBeEnabled();
  });

  test("a list that comes later changes no open question", async ({ page }) => {
    const number = await openNumber(page, true, [SALES, { ...DISPATCH, live_files: 3 }]);
    await button(page, "Unlink Sales").click();
    // The list after that request is slow. Its answer comes when the next question is open.
    const late: Row[] = [{ ...DISPATCH, live_files: 77 }, { id: "g3@g.us", title: "New group", linked: false }];
    await expect.poll(() => number.unlinked.length).toBe(1);
    await expect(button(page, "Pick Sales")).toBeVisible();
    number.broken = true;
    await button(page, "Unlink Dispatch").click();
    await expect(page.getByRole("alert").filter({ hasText: "We cannot reach WhatsApp" })).toBeVisible();
    number.broken = false;
    const go = number.hold("/groups");
    await page.getByRole("button", { name: "Try again" }).click();
    await expect.poll(() => number.slow).toBeNull();
    await button(page, "Unlink Dispatch").click();
    await expect(question(page).getByText(ASKS)).toContainText("The 3 photos and files");
    number.rows = late;
    go();
    await expect(page.getByText("New group")).toBeVisible();
    await expect(question(page).getByText(ASKS)).toContainText("The 3 photos and files");
    await question(page).getByRole("button", { name: "Unlink and delete 3 files" }).click();
    await expect.poll(() => number.unlinked).toEqual([SALES.id, DISPATCH.id]);
  });

  test("Disconnect and then Unlink or Pick gives the Disconnect question only", async ({ page }) => {
    const PURCHASE: Row = { id: "g4@g.us", title: "Purchase", linked: false };
    const number = await openNumber(page, true, [{ ...DISPATCH, live_files: 3 }, PURCHASE]);
    const go = number.hold("");
    await pressAtOnce(page, "Disconnect", "Unlink Dispatch", "Pick Purchase");
    for (const name of ["Unlink Dispatch", "Pick Purchase"]) await expect(button(page, name)).toBeDisabled();
    go();
    const ask = page.getByRole("dialog", { name: "Disconnect WhatsApp?" });
    await expect(ask).toBeVisible();
    await expect(question(page)).toHaveCount(0);
    expect(number.calls).toEqual(["GET "]);
    await page.keyboard.press("Escape");
    await expect(ask).toHaveCount(0);
    await expect(button(page, "Disconnect")).toBeFocused();
    // Escape ends the act, so each button works again. A Pick opens its form.
    await button(page, "Unlink Dispatch").click();
    await expect(question(page)).toBeVisible();
    await page.keyboard.press("Escape");
    await button(page, "Pick Purchase").click();
    await expect(page.getByRole("button", { name: "Link group" })).toBeVisible();
    expect(number.unlinked).toEqual([]);
  });

  test("a failed read and a failed request give the buttons back", async ({ page }) => {
    const number = await openNumber(page, true, [{ ...DISPATCH, live_files: 3 }, SALES]);
    const names = ["Unlink Dispatch", "Unlink Sales", "Disconnect"];
    number.broken = true;
    await button(page, "Unlink Dispatch").click();
    await expect(page.getByRole("alert").filter({ hasText: "We cannot reach WhatsApp" })).toBeVisible();
    for (const name of names) await expect(button(page, name)).toBeEnabled();
    expect(number.unlinked).toEqual([]);
    number.broken = false;
    await page.route("**/api/team-chats/whatsapp/unlink", (route) =>
      route.fulfill({ status: 503, json: { detail: { code: "db_busy", message: "x" } } }),
    );
    await button(page, "Unlink Dispatch").click();
    await question(page).getByRole("button", { name: "Unlink and delete 3 files" }).click();
    await expect(question(page)).toHaveCount(0);
    for (const name of names) await expect(button(page, name)).toBeEnabled();
    await button(page, "Unlink Sales").click();
    await expect(page.locator("[role=alert]").filter({ hasText: /./ }).first()).toBeVisible();
    for (const name of names) await expect(button(page, name)).toBeEnabled();
  });

  test("a group that another admin unlinked gets words, and one that the number left can still go", async ({ page }) => {
    const number = await openNumber(page, true, [{ ...DISPATCH, live_files: 3 }, SALES]);
    number.rows = [{ ...DISPATCH, linked: false }, SALES];
    await button(page, "Unlink Dispatch").click();
    await expect(page.getByText("This group is not linked.")).toBeVisible();
    await expect(button(page, "Pick Dispatch")).toBeEnabled();
    expect(number.unlinked).toEqual([]);
    number.rows = [{ ...DISPATCH, linked: false }];
    await button(page, "Unlink Sales").click();
    await expect(page.getByText("This group is not linked.")).toHaveCount(0);
    await expect(question(page).getByText("Sales")).toBeVisible();
    await expect(question(page).getByText(/^This group is not in the list any more\./)).toContainText(
      "The photos and files that the number brought to the group are deleted.",
    );
    await question(page).getByRole("button", { name: "Unlink", exact: true }).click();
    await expect.poll(() => number.unlinked).toEqual([SALES.id]);
    await expect(button(page, "Pick Dispatch")).toBeEnabled();
  });

  const ANSWERS = "Mira's answers in this group end, and she forgets what she may share.";

  test("a group that the number left stays in the list, and an Unlink ends its link", async ({ page }) => {
    const number = await openNumber(page, false, [{ ...DISPATCH, left: true, live_files: 2 }, { ...SALES, left: true }]);
    const list = page.getByRole("region", { name: "Groups of the number" });
    await expect(list.getByText("The number is not in this group any more.")).toHaveCount(2);
    await expect(list.getByText(/people/)).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^Pick / })).toHaveCount(0);
    await button(page, "Unlink Dispatch").click();
    await expect(question(page).getByText(ASKS)).toContainText("The 2 photos and files");
    await question(page).getByRole("button", { name: "Unlink and delete 2 files" }).click();
    await expect(button(page, "Unlink Dispatch")).toHaveCount(0);
    // With no file and no answers, it asks nothing.
    await button(page, "Unlink Sales").click();
    await expect(page.getByText("This number is in no group yet.")).toBeVisible();
    expect(number.unlinked).toEqual([DISPATCH.id, SALES.id]);
  });

  test("an Unlink of a group where Mira answers asks first, also with no file", async ({ page }) => {
    const number = await openNumber(page, false, [{ ...DISPATCH, answers_on: true }, SALES]);
    await button(page, "Unlink Dispatch").click();
    await expect(question(page).getByText(ASKS)).toHaveText(
      `New messages stop coming in. The messages that are here stay. ${ANSWERS}`,
    );
    await question(page).getByRole("button", { name: "Cancel" }).last().click();
    expect(number.unlinked).toEqual([]);
    // Another admin adds files and turns the answers on in the other group.
    number.rows = [DISPATCH, { ...SALES, answers_on: true, live_files: 3 }];
    await button(page, "Unlink Sales").click();
    await expect(question(page).getByText(ASKS)).toContainText("The 3 photos and files");
    await expect(question(page).getByText(ASKS)).toContainText(ANSWERS);
    await question(page).getByRole("button", { name: "Unlink and delete 3 files" }).click();
    await expect.poll(() => number.unlinked).toEqual([SALES.id]);
  });

  test("a closed dialog ends a press that waits, and it unlinks nothing", async ({ page }) => {
    const number = await openNumber(page, true, [DISPATCH]);
    const go = number.hold("/groups");
    await button(page, "Unlink Dispatch").click();
    await page.getByRole("dialog", { name: "WhatsApp" }).getByRole("button", { name: "Close" }).last().click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    go();
    await page.getByRole("button", { name: /WhatsApp/ }).first().click();
    await expect(button(page, "Unlink Dispatch")).toBeEnabled();
    expect(number.unlinked).toEqual([]);
    await button(page, "Unlink Dispatch").click();
    await expect.poll(() => number.unlinked).toEqual([DISPATCH.id]);
  });

  test("the flag of the newest list decides, and not the one of the page", async ({ page }) => {
    const number = await openNumber(page, false, [DISPATCH]);
    // The flag goes on under the open page. A new list knows it, and the page of the list does not.
    number.on = true;
    number.broken = true;
    await page.getByRole("dialog", { name: "WhatsApp" }).getByRole("button", { name: "Close" }).last().click();
    await page.getByRole("button", { name: /WhatsApp/ }).first().click();
    await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
    number.broken = false;
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(button(page, "Unlink Dispatch")).toBeVisible();
    number.rows = [{ ...DISPATCH, live_files: 2 }];
    await button(page, "Unlink Dispatch").click();
    await expect(question(page).getByText(ASKS)).toContainText("The 2 photos and files");
    expect(number.unlinked).toEqual([]);
  });
});

/** The photos and files in the messages (FILES-4a, §7.15.8, task 6748). */
test.describe("the files of a group", () => {
  test.setTimeout(90_000);

  const PNG = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
    "base64",
  );
  const FILES = "**/api/team-chats/*/files/*/content";
  const mid = (i: number) => `00000000-0000-4000-8000-${String(i).padStart(12, "0")}`;

  /** 40 messages. Each one of *photos* is a photo with no name. */
  async function openWithPhotos(page: Page, photos: readonly number[]) {
    const seen = { now: 0, most: 0, all: 0 };
    const waiting: (() => void)[] = [];
    const held = { on: false };
    const world = await openTeamChats(page);
    await page.route(FILES, async (route) => {
      seen.all += 1;
      seen.now += 1;
      seen.most = Math.max(seen.most, seen.now);
      if (held.on) await new Promise<void>((go) => waiting.push(go));
      else await new Promise((go) => setTimeout(go, 40));
      seen.now -= 1;
      // A request that the page stopped takes no answer.
      await route.fulfill({ contentType: "image/png", body: PNG }).catch(() => undefined);
    });
    await page.route("**/api/team-chats/*/messages**", (route) =>
      route.fulfill({
        json: {
          has_older: false,
          has_newer: false,
          messages: messages("the newest message").map((m, i) =>
            photos.includes(i)
              ? {
                  ...m, kind: "media", body: `photo ${i}`,
                  file: { id: mid(900 + i), state: "stored", kind: "image", mime: "image/png", size: 900 },
                }
              : m,
          ),
        },
      }),
    );
    const open = async () => {
      await page.reload();
      await expect(page.getByText("the newest message")).toBeVisible({ timeout: 30_000 });
    };
    const release = () => {
      held.on = false;
      for (const go of waiting.splice(0)) go();
    };
    return { world, seen, held, open, release };
  }

  const thread = (page: Page) => page.getByRole("region", { name: "Messages of Dispatch" });
  const photos = (page: Page) => page.getByRole("button", { name: /^Open the photo from/ });

  test("many photos never send more than two requests at one time", async ({ page }) => {
    const all = Array.from({ length: 39 }, (_, i) => i);
    const { seen, open } = await openWithPhotos(page, all);
    await open();
    for (let step = 0; step < 12; step += 1) {
      await thread(page).evaluate((el) => el.scrollBy(0, -900));
      await page.waitForTimeout(150);
    }
    await expect.poll(() => photos(page).count()).toBeGreaterThan(3);
    expect(seen.all).toBeGreaterThan(5);
    expect(seen.most).toBeLessThanOrEqual(2);
  });

  test("a hidden tab loads no photo", async ({ page }) => {
    const { seen, open } = await openWithPhotos(page, [36, 37]);
    await page.goto(`/team-chats/${ID}?view=happened`);
    await expect(page.getByText("Will send the revised quote")).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(500);
    expect(seen.all).toBe(0);
    await page.getByRole("tab", { name: "Messages" }).click();
    await expect(photos(page)).toHaveCount(2);
    await open();
  });

  test("a photo that arrives moves no message", async ({ page }) => {
    const { held, open, release } = await openWithPhotos(page, [30, 38]);
    held.on = true;
    await open();
    const newest = page.getByText("the newest message");
    const before = await newest.boundingBox();
    release();
    await expect(photos(page).last()).toBeVisible();
    expect(Math.abs((await newest.boundingBox())!.y - before!.y)).toBeLessThanOrEqual(2);

    // The one above the screen loads while the person reads below it.
    await expect(newest).toBeInViewport();
  });

  test("the large photo opens and closes with the keyboard, and asks for nothing again", async ({ page }) => {
    const { seen, open } = await openWithPhotos(page, [38]);
    await open();
    const photo = photos(page);
    await expect(photo).toBeVisible();
    await photo.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Photo" });
    await expect(dialog.getByRole("img", { name: /^The photo from Meena, 9 Dec/ })).toBeVisible();
    const saved = page.waitForEvent("download");
    await dialog.getByRole("button", { name: "Download" }).click();
    expect((await saved).suggestedFilename()).toBe("Photo.png");
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(photo).toBeFocused();
    expect(seen.all).toBe(1);
  });

  test("a person who is taken off the list loses the photo and the open dialog", async ({ page }) => {
    const { world, open } = await openWithPhotos(page, [38]);
    await open();
    await photos(page).click();
    await expect(page.getByRole("dialog", { name: "Photo" })).toBeVisible();
    world.list = { status: 200, body: { chats: [{ ...CHAT, can_read: false }], can_manage: true } };
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect(page.getByText("You are not on the list for this group.")).toBeVisible();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.locator('img[src^="blob:"]')).toHaveCount(0);
  });

  test("the photos of a group leave the memory with the group", async ({ page }) => {
    await page.addInitScript(() => {
      const drop = URL.revokeObjectURL.bind(URL);
      const gone: string[] = [];
      Object.assign(window, { gone });
      URL.revokeObjectURL = (url) => {
        gone.push(url);
        drop(url);
      };
    });
    const { world, open } = await openWithPhotos(page, [37, 38]);
    await open();
    await expect(photos(page)).toHaveCount(2);
    const urls = await page.locator('img[src^="blob:"]').evaluateAll((all) => all.map((i) => (i as HTMLImageElement).src));
    expect(urls).toHaveLength(2);
    world.list = { status: 200, body: { chats: [{ ...CHAT, can_read: false }], can_manage: true } };
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect(page.getByText("You are not on the list for this group.")).toBeVisible();
    await expect
      .poll(() => page.evaluate(() => (window as unknown as { gone: string[] }).gone))
      .toEqual(expect.arrayContaining(urls));
  });

  test("a refusal shows our words and a way to try again", async ({ page }) => {
    const { open } = await openWithPhotos(page, [38]);
    let answers = 0;
    await page.route(FILES, (route) => {
      answers += 1;
      return answers === 1
        ? route.fulfill({ status: 502, json: { detail: { code: "store_failed", message: "x" } } })
        : route.fulfill({ contentType: "image/png", body: PNG });
    });
    await open();
    await expect(page.getByText("This file did not open. Try again in a minute.")).toBeVisible();
    // The focus goes from "Show" to the photo, for a person with a keyboard.
    await page.getByRole("button", { name: /^Show the photo from Meena/ }).focus();
    await page.keyboard.press("Enter");
    await expect(photos(page)).toBeVisible();
    await expect(photos(page)).toBeFocused();
  });
});

/** The tab "Files" (FILES-4b, §7.15.8 items 8 to 10, task 6748). */
test.describe("the tab Files", () => {
  test.setTimeout(90_000);

  const mid = (i: number) => `00000000-0000-4000-8000-${String(i).padStart(12, "0")}`;
  /** 45 files, the newest first. Each third one is a photo, and the rest are PDFs. */
  const ALL = Array.from({ length: 45 }, (_, i) => ({
    id: mid(800 + i),
    message_id: mid(i % 40),
    sent_at: new Date(Date.UTC(2026, 11, 9 - Math.floor(i / 10), 5)).toISOString(),
    sender: "Arun",
    state: "stored",
    kind: i % 3 ? "document" : "image",
    mime: i % 3 ? "application/pdf" : "image/png",
    name: i % 3 ? `Offer ${i}.pdf` : null,
    size: 900,
  }));

  async function openWithFiles(page: Page, files: typeof ALL) {
    const asks: string[] = [];
    await openTeamChats(page);
    await page.route("**/api/team-chats/*/files?**", (route) => {
      const query = new URL(route.request().url()).searchParams;
      asks.push(query.toString());
      const kind = query.get("kind");
      const found = files.filter((f) => !kind || f.kind === kind);
      const from = found.findIndex((f) => f.id === query.get("before_id")) + 1;
      return route.fulfill({ json: { files: found.slice(from, from + 30), more: found.length > from + 30 } });
    });
    await page.route("**/api/team-chats/*/files/*/content", (route) =>
      route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30"><rect width="40" height="30" fill="gray"/></svg>',
      }),
    );
    await page.goto(`/team-chats/${ID}`);
    await expect(page.getByText("the newest message")).toBeVisible({ timeout: 30_000 });
    return asks;
  }
  const tab = (page: Page) => page.getByRole("tab", { name: "Files" });
  const links = (page: Page) => page.getByRole("link", { name: /^Go to the message of/ });

  test("a group with no file has no tab, also when it is linked", async ({ page }) => {
    const asks = await openWithFiles(page, []);
    await expect.poll(() => asks.length).toBeGreaterThan(0);
    await expect(page.getByRole("tab", { name: "Messages" })).toBeVisible();
    await expect(tab(page)).toHaveCount(0);
    // The address of the tab still answers.
    await page.goto(`/team-chats/${ID}?view=files`);
    await expect(page.getByText("No files here yet.")).toBeVisible({ timeout: 30_000 });
    await expect(tab(page)).toHaveAttribute("aria-selected", "true");
  });

  test("the pages and the filters hold each file once", async ({ page }) => {
    const asks = await openWithFiles(page, ALL);
    await tab(page).click();
    await expect(links(page)).toHaveCount(30);
    await expect(page.getByText("Older photos and files are not here.")).toHaveCount(0);
    await page.getByRole("button", { name: "Older files" }).click();
    await expect(links(page)).toHaveCount(45);
    expect(asks.at(-1)).toBe(`before_id=${ALL[29].id}`);
    await expect(page.getByText("Older photos and files are not here. Look for them in WhatsApp.")).toBeVisible();
    await page.getByRole("button", { name: "Photos" }).click();
    await expect(links(page)).toHaveCount(15);
    expect(asks.at(-1)).toBe("kind=image");
    await expect(page.getByText("Older photos and files are not here.")).toHaveCount(0);
    await page.getByRole("button", { name: "Video" }).click();
    await expect(page.getByText("No files of this kind.")).toBeVisible();
  });

  test("Back closes the large photo with its tab", async ({ page }) => {
    await openWithFiles(page, ALL);
    await tab(page).click();
    await page.getByRole("button", { name: /^Open the photo from/ }).first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.goBack();
    await expect(page.getByRole("tab", { name: "Messages" })).toHaveAttribute("aria-selected", "true");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  test("when the last file of the list went, Older files reads the list again", async ({ page }) => {
    const now = [...ALL];
    await openWithFiles(page, now);
    await page.route("**/api/team-chats/*/files?*before_id*", (route) => {
      const id = new URL(route.request().url()).searchParams.get("before_id");
      return now.some((f) => f.id === id)
        ? route.fallback()
        : route.fulfill({ status: 404, json: { detail: { code: "no_file", message: "x" } } });
    });
    await tab(page).click();
    await expect(links(page)).toHaveCount(30);
    now.splice(29, 1);
    await page.getByRole("button", { name: "Older files" }).click();
    await expect(page.getByText("Offer 31.pdf")).toHaveCount(0);
    await expect(links(page)).toHaveCount(30);
    await page.getByRole("button", { name: "Older files" }).click();
    await expect(links(page)).toHaveCount(44);
  });

  test("Go to the message opens it, and Back finds the filter and the place", async ({ page }) => {
    await openWithFiles(page, ALL);
    await tab(page).click();
    await page.getByRole("button", { name: "Documents" }).click();
    await expect(links(page)).toHaveCount(30);
    const link = links(page).nth(25);
    await link.scrollIntoViewIfNeeded();
    const before = await link.boundingBox();
    await link.click();
    await expect(page).toHaveURL(/\?message=/);
    await expect(page.getByRole("tab", { name: "Messages" })).toHaveAttribute("aria-selected", "true");
    await expect(page.locator(`[data-message="${ALL.filter((f) => f.kind === "document")[25].message_id}"]`)).toBeInViewport();
    await page.goBack();
    await expect(tab(page)).toHaveAttribute("aria-selected", "true");
    await expect(links(page)).toHaveCount(30);
    expect(Math.abs((await link.boundingBox())!.y - before!.y)).toBeLessThanOrEqual(2);
  });
});

/** The photos and files of a WhatsApp export (FILES-6b, task 6840, §7.15.9). The door of the files is a stub. */
test.describe("the files of an export", () => {
  test.setTimeout(120_000);

  const PHOTO = Uint8Array.from([0xff, 0xd8, 0x00, 0x80, 0xc3, 0x28, 0x0d, 0x0a]);
  const wanted = (n: number) =>
    Array.from({ length: n }, (_, i) => ({ message_id: `00000000-0000-4000-8000-${String(i).padStart(12, "0")}`, name: `IMG-${i}.jpg` }));

  interface Run {
    world: World;
    /** One row for each try of a file: the path, and the body. */
    tries: { path: string; body: Buffer }[];
    /** What the door says to each try. A test can hold the answer. */
    door: (n: number) => Promise<string | null> | string | null;
    /** The body of each import. */
    texts: Buffer[];
    /** What the import waits on before its answer. */
    hold: Promise<void> | null;
  }

  async function start(page: Page, files: number, on = true): Promise<Run> {
    const run: Run = { world: await openTeamChats(page), tries: [], texts: [], door: () => null, hold: null };
    const flag = on ? { files_on: true } : {};
    run.world.list = { status: 200, body: { chats: [CHAT], can_manage: true, ...flag } };
    await page.route(`**/api/team-chats/${ID}/import`, async (route) => {
      run.texts.push(route.request().postDataBuffer()!);
      await run.hold;
      const counts = { added: 2, skipped: 0, too_old: 0, first_at: null, last_at: null };
      return route.fulfill({ json: { counts, ...(on ? { files: wanted(files), files_more: false } : {}) } });
    });
    await page.route(`**/api/team-chats/${ID}/files/*`, async (route) => {
      const request = route.request();
      if (request.method() !== "POST") return route.fallback();
      run.tries.push({ path: new URL(request.url()).pathname, body: request.postDataBuffer()! });
      const code = await run.door(run.tries.length);
      const answer = code ? { status: 503, json: { detail: { code, message: "x" } } } : { status: 201, json: { stored: true } };
      // A Stop of the page ends the request first.
      await route.fulfill(answer).catch(() => {});
    });
    await page.reload();
    await expect(page.getByRole("region", { name: "Messages of Dispatch" })).toBeVisible({ timeout: 30_000 });
    await act(page, "Bring in a newer file");
    return run;
  }

  /** Pick a zip with the chat and *files* photos. */
  async function pickZip(page: Page, files: number) {
    const { zipSync } = await import("fflate");
    const inside: Record<string, Uint8Array> = { "_chat.txt": new TextEncoder().encode("the text of the chat") };
    for (let i = 0; i < files; i += 1) inside[`IMG-${i}.jpg`] = PHOTO;
    await page.locator('input[type="file"]').setInputFiles({
      name: "WhatsApp Chat with Dispatch.zip", mimeType: "application/zip", buffer: Buffer.from(zipSync(inside)),
    });
  }
  async function bringIn(page: Page, files: number) {
    await pickZip(page, files);
    await page.getByRole("button", { name: "Bring in", exact: true }).click();
  }

  /** Go to another page of the app with no new load, as a link does. */
  async function leave(page: Page) {
    await page.evaluate(() => (window as unknown as { next: { router: { push: (to: string) => void } } }).next.router.push("/settings/appearance"));
    await expect(page).toHaveURL(/settings\/appearance/, { timeout: 60_000 });
    await expect(page.getByRole("dialog", { name: /Bring in a newer file/ })).toHaveCount(0);
  }

  test("each file goes to its message, one at a time, and the end says how many", async ({ page }) => {
    const run = await start(page, 3);
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("Choose Include media, and send the file to yourself.")).toBeVisible();
    let open = 0;
    run.door = async () => {
      expect((open += 1)).toBe(1);
      await new Promise((r) => setTimeout(r, 150));
      open -= 1;
      return null;
    };
    await bringIn(page, 4);
    await expect(dialog.getByText("3 files came in.")).toBeVisible({ timeout: 30_000 });
    await expect(dialog.getByText("1 other file is here already, or we cannot match it to a message that we keep.")).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Done" })).toBeFocused();
    await expect(dialog.getByRole("button", { name: "Stop" })).toHaveCount(0);

    expect(run.tries.map((t) => t.path)).toEqual(wanted(3).map((w) => `/api/team-chats/${ID}/files/${w.message_id}`));
    for (const [i, t] of run.tries.entries()) {
      expect(t.body.includes(Buffer.from(PHOTO))).toBe(true);
      expect(t.body.includes(`IMG-${i}.jpg`)).toBe(true);
    }
    // The import got the text, and no byte of the zip.
    expect(run.texts).toHaveLength(1);
    expect(run.texts[0].includes("the text of the chat")).toBe(true);
    expect(run.texts[0].includes("PK\u0003\u0004")).toBe(false);
    expect(run.texts[0].includes("IMG-")).toBe(false);
  });

  test("a busy server gets the same file again", async ({ page }) => {
    const run = await start(page, 2);
    run.door = (n) => (n === 1 ? "busy" : null);
    await bringIn(page, 2);
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText(/Waiting to try again\./)).toBeVisible();
    await expect(dialog.getByText("2 files came in.")).toBeVisible({ timeout: 15_000 });
    expect(run.tries.map((t) => t.path.slice(-1))).toEqual(["0", "0", "1"]);
  });

  test("Stop ends the run, and no request goes out after it", async ({ page }) => {
    const run = await start(page, 5);
    await page.setViewportSize({ width: 390, height: 844 });
    run.door = (n) => (n < 3 ? null : new Promise(() => {}));
    await bringIn(page, 5);
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("Files: 2 of 5").first()).toBeVisible();
    const stop = dialog.getByRole("button", { name: "Stop" });
    await expect(stop).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await stop.click();
    await expect(dialog.getByText("2 files came in.")).toBeVisible();
    await expect(dialog.getByText("You stopped it. 3 files are left. Bring in the same file again to add the rest.")).toBeVisible();
    await page.waitForTimeout(2_500);
    expect(run.tries).toHaveLength(3);
  });

  test("a closed window ends the run, also in a wait", async ({ page }) => {
    const run = await start(page, 3);
    run.door = () => "busy";
    await bringIn(page, 3);
    // By its name: a toast has the role of a dialog too.
    const dialog = page.getByRole("dialog", { name: /Bring in a newer file/ });
    await expect(dialog.getByText(/Waiting to try again\./)).toBeVisible();
    // A press beside the window does not end it. Close does.
    await page.mouse.click(5, 5);
    await expect(dialog).toBeVisible();
    const before = run.tries.length;
    await dialog.getByRole("button", { name: "Close" }).last().click();
    await expect(dialog).toBeHidden();
    await page.waitForTimeout(3_000);
    expect(run.tries).toHaveLength(before);
  });

  test("a person who leaves the page while the zip opens sends nothing", async ({ page }) => {
    const run = await start(page, 3);
    // The browser gives no byte of a file before the test says so.
    await page.evaluate(() => {
      const w = window as unknown as { giveBytes: () => void; asked: boolean };
      const gate = new Promise<void>((resolve) => (w.giveBytes = resolve));
      const real = Blob.prototype.arrayBuffer;
      Blob.prototype.arrayBuffer = async function () {
        w.asked = true;
        await gate;
        return real.call(this);
      };
    });
    await bringIn(page, 3);
    await expect.poll(() => page.evaluate(() => (window as unknown as { asked: boolean }).asked)).toBe(true);
    await leave(page);
    await page.evaluate(() => (window as unknown as { giveBytes: () => void }).giveBytes());
    await page.waitForTimeout(1_500);
    expect([run.texts.length, run.tries.length]).toEqual([0, 0]);
  });

  test("a person who leaves the page during the import sends no file", async ({ page }) => {
    const run = await start(page, 3);
    let answer = () => {};
    run.hold = new Promise((resolve) => (answer = resolve));
    await bringIn(page, 3);
    await expect.poll(() => run.texts.length).toBe(1);
    await leave(page);
    const answered = page.waitForResponse((r) => r.url().endsWith(`/${ID}/import`));
    answer();
    await answered;
    await page.waitForTimeout(1_500);
    expect(run.tries).toEqual([]);
  });

  test("Add a group brings its files too, with the notice in view", async ({ page }) => {
    const run = await start(page, 3);
    await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
    await page.route("**/api/team-chats", (route) => {
      if (route.request().method() !== "POST") return route.fallback();
      run.texts.push(route.request().postDataBuffer()!);
      const counts = { added: 2, skipped: 0, too_old: 0, first_at: null, last_at: null };
      return route.fulfill({ status: 201, json: { chat: CHAT, counts, files: wanted(3), files_more: false } });
    });
    let go = () => {};
    run.door = (n) => (n < 3 ? null : new Promise((resolve) => (go = () => resolve(null))));
    await page.getByRole("button", { name: "Add a group" }).first().click();
    await pickZip(page, 3);
    const add = page.getByRole("dialog", { name: "Add a group" });
    await add.getByRole("button", { name: "Add group" }).click();
    await expect(add.getByText("Files: 2 of 3").first()).toBeVisible();
    await expect(add.getByText(/^Our AI, Mira, reads this group/)).toBeVisible();
    go();
    await expect(add.getByText("3 files came in.")).toBeVisible();
    expect(run.tries.map((t) => t.path)).toEqual(wanted(3).map((w) => `/api/team-chats/${ID}/files/${w.message_id}`));
    expect(run.texts).toHaveLength(1);
    expect(run.texts[0].includes("PK\u0003\u0004")).toBe(false);
  });

  test("an admin who does not read the group hears why no photo came", async ({ page }) => {
    const run = await start(page, 3);
    await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
    await page.route(`**/api/team-chats/${ID}/import`, (route) =>
      route.fulfill({ json: { counts: { added: 2, skipped: 0, too_old: 0, first_at: null, last_at: null } } }),
    );
    run.world.list = { status: 200, body: { chats: [{ ...CHAT, can_read: false }], can_manage: true, files_on: true } };
    await page.goto(`/team-chats/${ID}`);
    await act(page, "Bring in a newer file");
    await bringIn(page, 3);
    const dialog = page.getByRole("dialog", { name: /Bring in a newer file/ });
    await expect(
      dialog.getByText("The photos and files did not come in, because you are not on the list of people who can read this group."),
    ).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Done" })).toBeVisible();
    expect(run.tries).toEqual([]);
  });

  test("a lost session ends the run, and the page says so", async ({ page }) => {
    const run = await start(page, 3);
    await page.route(`**/api/team-chats/${ID}/files/*`, async (route) => {
      if (route.request().method() !== "POST") return route.fallback();
      run.tries.push({ path: "", body: Buffer.alloc(0) });
      run.world.list = { status: 401, body: { error: "x" } };
      return route.fulfill({ status: 401, json: { error: "x" } });
    });
    await bringIn(page, 3);
    const dialog = page.getByRole("dialog", { name: /Bring in a newer file/ });
    await expect(dialog.getByText("You are signed out. 3 files are left. Sign in, and bring in the same file again.")).toBeVisible();
    await expect(page.getByText("the newest message")).toBeHidden({ timeout: 10_000 });
    await dialog.getByRole("button", { name: "Done" }).click();
    // The page itself has the words of a lost session, as after each other read.
    await expect(page.getByRole("region", { name: "Messages of Dispatch" })).toHaveCount(0);
    await expect(page.getByText(/sign in/i).first()).toBeVisible();
    expect(run.tries).toHaveLength(1);
  });

  test("off the flag, the zip goes as it is, and no file goes after it", async ({ page }) => {
    const run = await start(page, 3, false);
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("Choose Without media, and send the file to yourself.")).toBeVisible();
    await expect(dialog.getByText("It ends in .txt or .zip. You do not need the photos.")).toBeVisible();
    await bringIn(page, 3);
    await expect(dialog.getByText("2 new messages brought in.")).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Done" })).toBeVisible();
    await expect(dialog.getByText(/Files:|came in/)).toHaveCount(0);
    expect(run.texts[0].includes("PK\u0003\u0004")).toBe(true);
    expect(run.tries).toEqual([]);
  });
});
