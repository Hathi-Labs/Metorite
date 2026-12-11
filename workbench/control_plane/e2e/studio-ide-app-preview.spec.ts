import { mkdirSync } from "node:fs";
import path from "node:path";

import { expect, test, type Locator, type Page, type Request } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * The app pane of the Studio IDE (ONE-2, task 5274, `ai_studio.md` §6.3 and §6.7).
 *
 * The middle pane draws the real app frame with the DRAFT manifest on sample rows. The API is stubbed
 * (`e2e/visual/harness.ts`), so no seeded package is needed.
 *
 * Task 6001 (owner, 2026-12-10): the pane runs on test data. A create, an update and a delete change sample rows in
 * memory, and "Reset" puts them back. Nothing goes over the network.
 *
 * The pane is dark behind `NEXT_PUBLIC_STUDIO_IDE_APP`, a build-time flag. The dev server of this run
 * must start with `NEXT_PUBLIC_STUDIO_IDE_APP=1` for the pane specs. Without it, the spec runs the one
 * flag-off proof: the Preview tab draws the Table and Board as before.
 *
 * Set `E2E_STU_ONE2_SHOTS` to a folder to save the captures of the visual review.
 */
const ON = process.env.NEXT_PUBLIC_STUDIO_IDE_APP === "1";
const SHOTS = process.env.E2E_STU_ONE2_SHOTS ?? "";
const PKG = "11111111-2222-3333-4444-555555555555";

const ADMIN = {
  authenticated: true,
  email: "admin@example.com",
  name: "Asha Rao",
  is_admin: true,
  features: ["studio"],
  permissions: [],
  capabilities: [],
  roles: ["owner"],
  organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

/** The DRAFT manifest. `extra` adds a field, as a save from Mira would. */
function manifest(extra = false) {
  return {
    studio: 1,
    id: "shop-jobs",
    name: "Shop jobs",
    purpose: "Track the jobs of the shop floor",
    objects: [{
      name: "job",
      label: "Job",
      fields: [
        { key: "title", type: "text", label: "Title", required: true },
        { key: "status", type: "select", label: "Status", options: ["Open", "Done"] },
        { key: "contact", type: "email", label: "Contact" },
        { key: "due", type: "date", label: "Due" },
        { key: "client", type: "relation", label: "Client", to: "crm.company" },
        ...(extra ? [{ key: "priority", type: "number", label: "Priority" }] : []),
      ],
    }],
    actions: [
      { id: "find", uses: "object:job.list" },
      { id: "peek", uses: "object:job.get" },
      { id: "add", uses: "object:job.create" },
      { id: "edit", uses: "object:job.update" },
      { id: "drop", uses: "object:job.delete" },
      { id: "log", uses: "object:job.history" },
      { id: "runs", uses: "object:job.runs" },
    ],
    views: [
      { id: "jobs", block: "table", object: "job", title: "Jobs" },
      { id: "board", block: "board", object: "job", title: "Board", group_by: "status" },
    ],
    pages: [
      { id: "today", title: "Today", cells: [{ view: "jobs" }] },
      { id: "done", title: "Done", cells: [{ view: "board" }, { view: "jobs" }] },
    ],
  };
}

/** `hash` moves with a save of code that leaves the fields as they are. */
const answer = (extra: boolean, hash = extra ? "m2" : "m1") => ({
  package: { name: "Shop jobs", access: "owner", manifest: manifest(extra), manifest_hash: hash, live_version: null },
  objects: [],
});

/** Every request to `/api/`. The pane may only GET the draft, its connections and its files. */
interface Seen { method: string; path: string }

/**
 * The page records each request to `/api/`. The shell of the page makes its own reads (the member,
 * the needs, the chat sessions) and polls some of them. So the recording starts when the pane is on
 * screen and the page is quiet, and each path that the page read before then is the `shell`'s.
 * From then on, each request must be a GET. A GET must be of the draft, its connections or its
 * files, or a poll of a path that the shell read before the pane did anything. A read of the CRM,
 * Projects, People, tasks or workflows always fails, also before the recording starts.
 */
interface Opened { seen: Seen[]; shell: Set<string>; record: () => Promise<void> }

async function open(page: Page, state: { extra: boolean; hash?: string }): Promise<Opened> {
  const seen: Seen[] = [];
  const shell = new Set<string>();
  let on = false;
  page.on("request", (r: Request) => {
    const p = new URL(r.url()).pathname;
    if (!p.startsWith("/api/")) return;
    const path = p.replace(/^\/api\//, "");
    if (on) seen.push({ method: r.method(), path });
    else shell.add(`${r.method()} ${path}`);
  });
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  await page.route(`**/api/studio/packages/${PKG}`, (route) => route.fulfill({ json: answer(state.extra, state.hash) }));
  await page.route(`**/api/studio/packages/${PKG}/connections*`, (route) => route.fulfill({ json: { connections: [] } }));
  await page.goto(`/studio/build?pkg=${PKG}`);
  const record = async () => {
    await expect(pane(page)).toBeVisible({ timeout: 30_000 });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
    on = true;
  };
  return { seen, shell, record };
}

const pane = (page: Page) => page.locator("[data-preview-frame]");

/** No write, and no read but the draft, its connections, its files and the shell's own polls. */
function onlyDraftReads({ seen, shell }: Pick<Opened, "seen" | "shell">) {
  // The History button of the bar reads the versions of the draft (a GET), and a save reads them again.
  const allowed = new RegExp(`^studio/packages/${PKG}(/connections|/files|/revisions)?$`);
  // Live org data. No read of it, from page load on: the reads of the first draw count too (ONE-2b).
  const liveData = /^(crm|projects|people|tasks|workflows|records|search)\b/;
  const live = new RegExp(`${liveData.source}|^studio\\/(?!packages\\/[^/]+(\\/connections|\\/files|\\/revisions)?$)`);
  for (const line of shell) {
    expect(liveData.test(line.replace(/^\S+ /, "")), `before the pane: ${line}`).toBe(false);
  }
  for (const s of seen) {
    const line = `${s.method} ${s.path}`;
    expect(s.method, line).toBe("GET");
    expect(live.test(s.path), line).toBe(false);
    expect(allowed.test(s.path) || shell.has(line), line).toBe(true);
  }
}

test.describe("the app pane of the Studio IDE, flag off", () => {
  test.skip(ON, "NEXT_PUBLIC_STUDIO_IDE_APP is 1 in this run");
  test.use({ viewport: { width: 1440, height: 900 } });

  test("the Preview tab draws the Table and Board as before", async ({ page }) => {
    await open(page, { extra: false });
    await expect(page.getByRole("button", { name: "Phone width" })).toBeVisible({ timeout: 30_000 });
    await expect(page.locator("[data-app-preview]")).toHaveCount(0);
  });
});

test.describe("the app pane of the Studio IDE", () => {
  test.skip(!ON, "NEXT_PUBLIC_STUDIO_IDE_APP is not 1 in this run");
  test.describe.configure({ timeout: 120_000 });
  test.use({ viewport: { width: 1440, height: 900 } });

  test("draws the draft in the app frame, keeps its writes in memory, and keeps the page and record over a save", async ({ page }) => {
    const state = { extra: false };
    const opened = await open(page, state);
    const { seen, record } = opened;
    const app = pane(page);
    await expect(app).toHaveAttribute("data-preview-frame", "desktop", { timeout: 30_000 });
    await record();
    await expect(page.getByText("Draft · test data. Try anything, nothing is saved.")).toBeVisible();
    await expect(app.locator("[data-app-bar]")).toContainText("Shop jobs");
    const rail = app.getByRole("navigation", { name: "Pages" });
    await expect(rail.getByRole("button", { name: "Today" })).toBeVisible();

    // A page of the rail, then a record. Both live in the URL.
    await rail.getByRole("button", { name: "Done" }).click();
    await expect(page).toHaveURL(/[?&]page=done\b/);
    await app.getByRole("link", { name: "Title 1" }).first().click();
    await expect(page).toHaveURL(/[?&]rec=s1\b/);
    await expect(app.locator("[data-record-page]")).toBeVisible();

    // A save: the draft gets a field. The pane draws it on the same page, with the record open.
    state.extra = true;
    await expect(app.getByText("Priority").first()).toBeVisible({ timeout: 8_000 });
    await expect(page).toHaveURL(/[?&]page=done\b/);
    await expect(page).toHaveURL(/[?&]rec=s1\b/);
    await expect(app.locator("[data-record-page]")).toBeVisible();

    // A dialog opens. Its CRM picker offers sample names, and its write stays in memory. Nothing goes out.
    await app.getByRole("button", { name: "New Job" }).first().click();
    const dialog = addDialog(page);
    await expect(dialog).toBeVisible();
    await dialog.getByLabel("Title").first().fill("A new job");
    await pickSample(dialog);
    await dialog.getByRole("button", { name: "Add record" }).click();
    await expect(page.getByText("Record added")).toBeVisible();
    await expect(addDialog(page)).toHaveCount(0);

    onlyDraftReads(opened);
    expect(seen.some((s) => s.path === `studio/packages/${PKG}`)).toBe(true);
  });

  test("a new record shows at once, stays over a save of code, starts fresh when the fields change, and Reset puts the sample rows back", async ({ page }) => {
    const state: { extra: boolean; hash?: string } = { extra: false };
    const opened = await open(page, state);
    await opened.record();
    const app = pane(page);
    const rail = app.getByRole("navigation", { name: "Pages" });
    await rail.getByRole("button", { name: "Done" }).click();
    const add = async (title: string) => {
      await app.getByRole("button", { name: "New Job" }).first().click();
      const dialog = addDialog(page);
      await dialog.getByLabel("Title").first().fill(title);
      await pickSample(dialog);
      await dialog.getByRole("button", { name: "Add record" }).click();
      await expect(addDialog(page)).toHaveCount(0);
    };

    // A create shows in the list at once. Reset puts the sample rows back.
    await add("A new job");
    await expect(app.getByText("A new job").first()).toBeVisible();
    await page.getByRole("button", { name: "Reset", exact: true }).click();
    await expect(app.getByText("A new job")).toHaveCount(0);
    await expect(app.getByText("Title 1").first()).toBeVisible();

    // A save of new code (a new hash, the same fields) keeps the row.
    await add("Kept job");
    await expect(app.getByText("Kept job").first()).toBeVisible();
    state.hash = "m3";
    await expect.poll(async () => (await page.evaluate(() => document.body.innerText)).includes("Kept job"), { timeout: 15_000 }).toBe(true);
    await page.waitForTimeout(12_000);
    await expect(app.getByText("Kept job").first()).toBeVisible();

    // A save that changes the fields starts again from the sample rows.
    state.extra = true;
    await expect(app.getByText("Priority").first()).toBeVisible({ timeout: 15_000 });
    await expect(app.getByText("Kept job")).toHaveCount(0);

    // Nothing was written to the network.
    onlyDraftReads(opened);
  });

  test("Phone draws the phone layout at 390 px: stacked rows, the pages sheet and the dialog inside the frame", async ({ page }) => {
    const opened = await open(page, { extra: false });
    const { record } = opened;
    await record();
    await page.getByRole("tab", { name: "Phone" }).or(page.getByRole("button", { name: "Phone", exact: true })).first().click();
    const app = pane(page);
    await expect(app).toHaveAttribute("data-preview-frame", "phone");
    const box = (await app.boundingBox())!;
    expect(Math.round(box.width)).toBe(390);
    const inside = (b: { x: number; y: number; width: number; height: number } | null) => !!b
      && b.x >= box.x - 1 && b.y >= box.y - 1 && b.x + b.width <= box.x + box.width + 1 && b.y + b.height <= box.y + box.height + 1;

    // The rows stack as cards, as on a phone: no table grid.
    await expect(app.getByText("Title 1").first()).toBeVisible();
    await expect(app.getByRole("table")).toHaveCount(0);

    // The phone frame: no rail column, and the title opens the pages in a sheet inside the frame.
    await expect(app.getByRole("navigation", { name: "Pages" })).toHaveCount(0);
    const show = app.getByRole("button", { name: "Show pages" });
    await show.click();
    const sheet = app.locator("[data-pages-sheet]");
    await expect(sheet).toBeVisible();
    expect(inside(await sheet.boundingBox())).toBe(true);
    await expect(page.locator("[data-mobile-drawer], [data-shell-drawer]")).toHaveCount(0);
    // The sheet takes the focus, Escape closes it, and the focus goes back to "Show pages".
    expect(await sheet.evaluate((el) => el.contains(document.activeElement))).toBe(true);
    await page.keyboard.press("Escape");
    await expect(sheet).toHaveCount(0);
    await expect(show).toBeFocused();
    await show.click();
    await sheet.getByRole("button", { name: "Done" }).click();
    await expect(sheet).toHaveCount(0);
    await expect(page).toHaveURL(/[?&]page=done\b/);

    // The New dialog opens inside the frame, as a sheet, and its picker reads nothing live.
    await app.getByRole("button", { name: "New Job" }).first().click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    expect(inside(await dialog.boundingBox())).toBe(true);
    await pickSample(dialog);
    onlyDraftReads(opened);
  });
});

/** The dialog of "New Job". The Done page holds a docked panel that is a dialog too. */
const addDialog = (page: Page) => page.getByRole("dialog").filter({ has: page.getByRole("button", { name: "Add record" }) });

/** Open the Client picker of the New dialog. It offers sample company names, read from nothing. */
async function pickSample(dialog: Locator) {
  const client = dialog.getByRole("combobox").first();
  await client.click();
  const option = dialog.page().getByRole("option", { name: "Sample company 1" });
  await expect(option).toBeVisible();
  await option.click();
  await expect(dialog.locator("[data-linked-record]")).toHaveText("Sample company 1");
}

test.describe("the app pane in other looks (visual review)", () => {
  test.skip(!ON || !SHOTS, "Set NEXT_PUBLIC_STUDIO_IDE_APP=1 and E2E_STU_ONE2_SHOTS to a folder.");
  test.describe.configure({ timeout: 120_000 });

  const LOOKS: { name: string; width: number; phone?: boolean; store: Record<string, string> }[] = [
    { name: "app-pane-light-1440", width: 1440, store: { theme: "light" } },
    { name: "app-pane-dark-1440", width: 1440, store: { theme: "dark" } },
    {
      name: "app-pane-light-compact-accent-1440",
      width: 1440,
      store: { theme: "light", "cc-density": "compact", "cc-accent": "hsl(330 70% 42%)", "cc-accent-ink": "hsl(0 0% 100%)" },
    },
    { name: "app-pane-phone-light-1440", width: 1440, phone: true, store: { theme: "light" } },
  ];

  for (const look of LOOKS) {
    test(look.name, async ({ page }) => {
      await page.setViewportSize({ width: look.width, height: 900 });
      await page.addInitScript((store: Record<string, string>) => {
        for (const [k, v] of Object.entries(store)) localStorage.setItem(k, v);
      }, look.store);
      await open(page, { extra: false });
      await expect(pane(page)).toBeVisible({ timeout: 30_000 });
      // The shell's tip of the folded sidebar covers the title of the IDE. It is not part of this pane.
      await page.getByRole("button", { name: "Got it" }).click({ timeout: 3_000 }).catch(() => {});
      if (look.phone) {
        await page.getByRole("tab", { name: "Phone" }).or(page.getByRole("button", { name: "Phone", exact: true })).first().click();
        await expect(pane(page)).toHaveAttribute("data-preview-frame", "phone");
      }
      await expect(pane(page).getByText("Title 1").first()).toBeVisible();
      await page.waitForTimeout(800);
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: path.join(SHOTS, `${look.name}.png`) });
      if (look.phone) {
        await pane(page).getByRole("button", { name: "Show pages" }).click();
        await page.waitForTimeout(300);
        await page.screenshot({ path: path.join(SHOTS, `${look.name}-pages.png`) });
        await page.keyboard.press("Escape");
        await pane(page).getByRole("button", { name: "New Job" }).first().click();
        await expect(page.getByRole("dialog")).toBeVisible();
        await page.waitForTimeout(400);
        await page.screenshot({ path: path.join(SHOTS, `${look.name}-new.png`) });
      }
    });
  }
});
