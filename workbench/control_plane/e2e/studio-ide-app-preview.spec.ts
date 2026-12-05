import { mkdirSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page, type Request } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * The app pane of the Studio IDE (ONE-2, task 5274, `ai_studio.md` §6.3 and §6.7).
 *
 * The middle pane draws the real app frame with the DRAFT manifest on sample rows. The API is stubbed
 * (`e2e/visual/harness.ts`), so no seeded package is needed.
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

const answer = (extra: boolean) => ({
  package: { name: "Shop jobs", access: "owner", manifest: manifest(extra), manifest_hash: extra ? "m2" : "m1", live_version: null },
  objects: [],
});

/** Every request to a Studio route. The pane may only GET the draft and its files. */
interface Seen { method: string; path: string }

async function open(page: Page, state: { extra: boolean }): Promise<Seen[]> {
  const seen: Seen[] = [];
  page.on("request", (r: Request) => {
    const p = new URL(r.url()).pathname;
    if (p.startsWith("/api/studio/")) seen.push({ method: r.method(), path: p.replace(/^\/api\//, "") });
  });
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  await page.route(`**/api/studio/packages/${PKG}`, (route) => route.fulfill({ json: answer(state.extra) }));
  await page.route(`**/api/studio/packages/${PKG}/connections*`, (route) => route.fulfill({ json: { connections: [] } }));
  await page.goto(`/studio/build?pkg=${PKG}`);
  return seen;
}

const pane = (page: Page) => page.locator("[data-preview-frame]");

/** No write, and no read of live data of the package: only the draft, its connections and its files. */
function onlyDraftReads(seen: Seen[]) {
  const allowed = new RegExp(`^studio/packages/${PKG}(/connections|/files)?$`);
  for (const s of seen) {
    expect(s.method, `${s.method} ${s.path}`).toBe("GET");
    expect(s.path, `${s.method} ${s.path}`).toMatch(allowed);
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

  test("draws the draft in the app frame, refuses a write, and keeps the page and record over a save", async ({ page }) => {
    const state = { extra: false };
    const seen = await open(page, state);
    const app = pane(page);
    await expect(app).toHaveAttribute("data-preview-frame", "desktop", { timeout: 30_000 });
    await expect(page.getByText("Sample data. Nothing is saved.")).toBeVisible();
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

    // A dialog opens, and its write is refused. Nothing is saved.
    await app.getByRole("button", { name: "Close" }).first().click().catch(() => {});
    await app.getByRole("button", { name: "New Job" }).first().click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await dialog.getByLabel("Title").first().fill("A new job");
    await dialog.getByRole("button", { name: "Add record" }).click();
    await expect(dialog.getByText("This is a sample. Nothing is saved.")).toBeVisible();
    await dialog.getByRole("button", { name: /Cancel|Close/ }).first().click();

    onlyDraftReads(seen);
    expect(seen.some((s) => s.path === `studio/packages/${PKG}`)).toBe(true);
  });

  test("Phone gives the phone frame at 390 px, with the pages in a sheet inside the frame", async ({ page }) => {
    const seen = await open(page, { extra: false });
    await expect(pane(page)).toBeVisible({ timeout: 30_000 });
    await page.getByRole("tab", { name: "Phone" }).or(page.getByRole("button", { name: "Phone", exact: true })).first().click();
    const app = pane(page);
    await expect(app).toHaveAttribute("data-preview-frame", "phone");
    const box = await app.boundingBox();
    expect(Math.round(box?.width ?? 0)).toBe(390);
    // The phone frame: no rail column, and the title opens the pages.
    await expect(app.getByRole("navigation", { name: "Pages" })).toHaveCount(0);
    await app.getByRole("button", { name: "Show pages" }).click();
    const sheet = app.locator("[data-pages-sheet]");
    await expect(sheet).toBeVisible();
    // The sheet sits inside the frame, and the shell's drawer stays shut.
    const s = await sheet.boundingBox();
    expect((s?.x ?? 0) >= (box?.x ?? 0) - 1 && (s?.x ?? 0) + (s?.width ?? 0) <= (box?.x ?? 0) + (box?.width ?? 0) + 1).toBe(true);
    await expect(page.locator("[data-mobile-drawer], [data-shell-drawer]")).toHaveCount(0);
    await sheet.getByRole("button", { name: "Done" }).click();
    await expect(sheet).toHaveCount(0);
    await expect(page).toHaveURL(/[?&]page=done\b/);
    onlyDraftReads(seen);
  });
});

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
      }
    });
  }
});
