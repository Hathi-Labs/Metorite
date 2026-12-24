import fs from "node:fs";
import { test, type Page } from "@playwright/test";

import { capture, captureContexts, gotoAndSettle, stubApi, watchErrors, writeNotes } from "./harness";

/**
 * The captures of the app store (STORE-1, task 5573). It asserts nothing. The
 * API is stubbed, and each name is synthetic.
 *
 * Start it from `workbench/control_plane`, with the shell flags of production.
 * Add `NEXT_PUBLIC_STUDIO_STORE=1` for the store. Without it, the run captures
 * the launcher of the base, for the "before" half:
 *
 *     NEXT_PUBLIC_SHELL_BAR=1 NEXT_PUBLIC_SHELL_NAV=1 NEXT_PUBLIC_STUDIO_STORE=1 \
 *     UX_OUT=/some/folder npx playwright test -c e2e/visual/appstore.config.ts --project=visual appstore.visual
 */
const OUT = process.env.UX_OUT || "ux-shots/appstore";
const STORE = process.env.NEXT_PUBLIC_STUDIO_STORE === "1";
const TAG = STORE ? "on" : "off";

const MEMBER = {
  authenticated: true, email: "asha@example.com", name: "Asha Rao", is_admin: true,
  features: ["studio", "build.apps", "chat", "tasks", "projects", "crm", "people", "email", "approvals"],
  permissions: [], capabilities: [], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

const TEMPLATES = {
  templates: [
    { id: "inventory", name: "Inventory", purpose: "Count the stock in each place, and see what runs low" },
    { id: "purchase", name: "Purchase orders for the second warehouse and its suppliers", purpose: "Raise an order, approve it, and track the delivery" },
    { id: "visits", name: "Field visits", purpose: "" },
  ],
};

const MINE = {
  packages: [
    { id: "11111111-2222-3333-4444-555555555555", name: "Tool for print quotes", status: "live", live_version: 3, updated_at: "2026-12-06T10:00:00Z", description: "Price a print job from its weight and material" },
    { id: "22222222-3333-4444-5555-666666666666", name: "Machine service history for every printer model", status: "draft", live_version: null, updated_at: "2026-12-07T10:00:00Z", description: "" },
  ],
};

const ORG = {
  admin: true, truncated: false,
  packages: [
    { id: "33333333-4444-5555-6666-777777777777", name: "Demo unit loans", status: "live", live_version: 2, updated_at: "2026-12-04T10:00:00Z", description: "Lend a demo unit, and see when it comes back",
      owner_email: "ravi@example.com", mine: false, action_calls: 4, action_calls_capped: false, last_error: null },
  ],
};

/** One org install of another member's app: the share that "From your team" lists (STORE-1 review, P1-2). */
const SHELL_MANIFEST = {
  version: "v1",
  contributions: {
    nav: [{ key: "/apps/33333333-4444-5555-6666-777777777777", source: "org", install_id: "inst-1",
      href: "/apps/33333333-4444-5555-6666-777777777777", label: "Demo unit loans", icon: "Boxes", feature: "studio" }],
  },
};

const APPS = [
  { slug: "ticket-board", name: "Service tickets by printer model", status: "live", visibility: "org", live_version: 1,
    owner_email: "meera@example.com", updated_at: "2026-12-05T10:00:00Z", role: "use", description: "Open service tickets, grouped by model" },
];

async function stub(page: Page, seen: Set<string>) {
  await stubApi(page, {
    "auth/me": MEMBER,
    "auth/me/shell": { pins: null, known: null },
    health: { gateway: "up" },
    "studio/templates": TEMPLATES,
    "shell/manifest": SHELL_MANIFEST,
    "studio/packages": MINE,
    apps: APPS,
  }, { seen, arrayPaths: /^(notes|chat|agent|agents)\b/ });
  // The admin list rides the same path with `?scope=org`. The newest route wins.
  await page.route("**/api/studio/packages?scope=org", (r) => r.fulfill({ json: ORG }));
}

async function openAllApps(page: Page) {
  await page.getByRole("button", { name: "All apps" }).first().click();
  await page.waitForTimeout(2500);
}

test("All apps at 1440, in each context", async ({ page }) => {
  test.setTimeout(600_000);
  const seen = new Set<string>();
  const errors = watchErrors(page);
  await stub(page, seen);
  await page.setViewportSize({ width: 1440, height: 900 });
  await gotoAndSettle(page, "/projects", 15000);
  await openAllApps(page);
  await captureContexts(page, `launcher-${TAG}`, {
    out: OUT, only: ["dark-1440", "light-1440", "compact-1440", "accent-violet-1440"],
  });
  if (STORE) {
    // The lower sections, scrolled into view.
    await page.locator('[data-store-section="you"]').scrollIntoViewIfNeeded();
    await capture(page, `launcher-${TAG}-lower--dark-1440`, OUT);
    await page.evaluate(() => document.documentElement.classList.add("light"));
    await capture(page, `launcher-${TAG}-lower--light-1440`, OUT);
    await page.evaluate(() => document.documentElement.classList.remove("light"));
  }
  writeNotes(OUT, seen, errors);
});

test("the Studio library at 1440", async ({ page }) => {
  test.setTimeout(600_000);
  await stub(page, new Set());
  await page.setViewportSize({ width: 1440, height: 900 });
  await gotoAndSettle(page, "/studio", 15000);
  await captureContexts(page, `studio-${TAG}`, { out: OUT, only: ["dark-1440", "light-1440"] });
});

test("the phone at 390", async ({ page }) => {
  test.setTimeout(600_000);
  await stub(page, new Set());
  await page.setViewportSize({ width: 390, height: 844 });
  await gotoAndSettle(page, "/studio", 15000);
  await capture(page, `studio-${TAG}--mobile-390`, OUT);
  if (!STORE) return;
  // The store row asks the shell to open the one launcher, here from the phone bar.
  await page.getByRole("button", { name: "Browse the app store" }).click();
  await page.waitForTimeout(2500);
  await capture(page, `launcher-${TAG}--mobile-390`, OUT);
  await page.locator('[data-store-section="aroh"]').scrollIntoViewIfNeeded();
  await capture(page, `launcher-${TAG}-aroh--mobile-390`, OUT);
});

// ── STORE-2: the "Build an app" dialog ─────────────────────────────────────

/** An app folder with one problem that the stubbed check places in a file and a line. */
async function appZip(): Promise<Buffer> {
  const { zipSync, strToU8 } = await import("fflate");
  const app = JSON.stringify({ id: "stock_room", name: "Stock room" }, null, 2);
  return Buffer.from(zipSync({
    "stock-room/app.json": strToU8(app),
    "stock-room/data/stock.json": strToU8("{}"),
    "stock-room/pages/home.page.json": strToU8("{}"),
    "stock-room/notes.txt": strToU8("notes"),
    "__MACOSX/stock-room/._app.json": strToU8("mac"),
    "stock-room/.DS_Store": strToU8("ds"),
  }));
}

const CHECK = {
  ok: false,
  problems: [
    { file: "pages/home.page.json", line: 1, path: "$.pages[0].id", message: "A page needs an id." },
    { file: "data/stock.json", line: 1, path: "$.objects[0].name", message: "An object needs a name of lowercase letters." },
  ],
  other_paths: ["notes.txt"],
  record_actions: { added: [], skipped: [] },
};

test("Build an app, at 1440 and 390", async ({ page }) => {
  test.setTimeout(600_000);
  if (!STORE) test.skip();
  await stub(page, new Set());
  await page.route("**/api/studio/folder/check", (r) => r.fulfill({ json: CHECK }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await gotoAndSettle(page, "/projects", 15000);
  await openAllApps(page);
  await capture(page, "store-head--dark-1440", OUT);
  await page.getByRole("button", { name: "Build an app" }).first().click();
  await page.waitForTimeout(1500);
  await capture(page, "build-app--dark-1440", OUT);
  await page.evaluate(() => document.documentElement.classList.add("light"));
  await capture(page, "build-app--light-1440", OUT);
  await page.evaluate(() => document.documentElement.classList.remove("light"));
  await page.getByRole("button", { name: /^Set up/ }).click();
  await capture(page, "build-app-agent--dark-1440", OUT);
  await page.getByRole("button", { name: "Back" }).first().click();
  await page.getByRole("button", { name: /^Choose a \.zip/ }).click();
  await page.locator("[data-build-file]").setInputFiles({ name: "stock-room.zip", mimeType: "application/zip", buffer: await appZip() });
  await page.locator('[data-upload-check="problems"]').waitFor({ timeout: 15000 });
  await capture(page, "build-app-upload-problems--dark-1440", OUT);
  await page.evaluate(() => document.documentElement.classList.add("light"));
  await capture(page, "build-app-upload-problems--light-1440", OUT);
  await page.evaluate(() => document.documentElement.classList.remove("light"));

  // The phone: the button beside the build bar of /studio.
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 390, height: 844 });
  await gotoAndSettle(page, "/studio", 15000);
  await capture(page, "studio-bar--mobile-390", OUT);
  await page.getByRole("button", { name: "Build an app" }).first().click();
  await page.waitForTimeout(1500);
  await capture(page, "build-app--mobile-390", OUT);
  await page.getByRole("button", { name: /^Choose a \.zip/ }).click();
  await page.locator("[data-build-file]").setInputFiles({ name: "stock-room.zip", mimeType: "application/zip", buffer: await appZip() });
  await page.locator('[data-upload-check="problems"]').waitFor({ timeout: 15000 });
  await capture(page, "build-app-upload-problems--mobile-390", OUT);

  // Path a: the dialog closes, and the build bar of /studio takes the focus.
  await page.getByRole("button", { name: "Back" }).first().click();
  await page.getByRole("button", { name: /^Describe it:/ }).click();
  await page.waitForTimeout(2000);
  const focused = await page.evaluate(() => document.activeElement?.getAttribute("aria-label") ?? "");
  fs.writeFileSync(`${OUT}/build-app-describe-focus.txt`, `focused: ${focused}\nurl: ${page.url()}\n`);
  await capture(page, "build-app-describe--mobile-390", OUT);
});
