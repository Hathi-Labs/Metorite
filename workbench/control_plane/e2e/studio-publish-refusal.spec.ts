import { expect, test, type Page } from "@playwright/test";

import { CONTEXTS, capture, stubApi } from "./visual/harness";

/**
 * A refused publish of a Studio app shows in view (BRAIN-9d follow-up, task 6859). The list of changes
 * scrolls inside the Publish box, and the message is the last part of that list. With a long list and the
 * member at the top, nothing visible changed after the press.
 *
 * Mutation: drop the effect with `scrollIntoView` in `PublishDialog.tsx` -> the long list is red.
 *
 * The same holds for the offer to move the data below that message, and for the box of a version that an
 * agent prepared (task 7437). Mutations: drop the line with `offerBox` in that effect -> "the offer" is red.
 * Drop the effect in `PreparedVersionPanel.tsx` -> each long "prepared version" is red.
 *
 * `PUBLISH_CARD_SHOTS=<dir>` writes the captures of the visual review.
 */
const SHOTS = process.env.PUBLISH_CARD_SHOTS;
const PKG = "11111111-2222-3333-4444-555555555555";
const ADMIN = {
  authenticated: true, email: "admin@example.com", name: "Asha Rao", is_admin: true, features: ["studio", "build.apps", "chat"],
  permissions: [], capabilities: [], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};
const table = (name: string, label: string) => ({ name, label, fields: [{ key: "title", type: "text", label: "Title" }] });
const LIVE = {
  studio: 1, id: "claims", name: "Claims", purpose: "Track the claims.", objects: [table("claim", "Claim")],
  actions: [{ id: "find", uses: "object:claim.list" }], views: [{ id: "all", block: "table", object: "claim", title: "Claims" }],
  pages: [{ id: "home", title: "Home", cells: [{ view: "all" }] }],
};
const draftWith = (tables: number) => ({
  ...LIVE, objects: [...LIVE.objects, ...Array.from({ length: tables }, (_, i) => table(`extra_${i + 1}`, `Extra table ${i + 1}`))],
});

const BACKUP = { backup_id: "b1", state: "ready", app_version: 1, prepared_version: null, created_at: "2027-01-01T09:00:00Z" };
/** What the server says of a version that an agent prepared, with *tables* lines. */
const prepared = (tables: number, blocked: boolean) => ({
  backup_id: "b1", version: { version: 2 }, live_version: 1, files_sha256: "a".repeat(64), consent_hash: "c1",
  installs: [{ scope: "org", version: 1, widens: [] }], removed_objects: [],
  migrated: Object.fromEntries(Array.from({ length: tables }, (_, i) => [`extra_${i + 1}`, { kept: 0, changed: 0, added: 1, removed: 0 }])),
  labels: Object.fromEntries(Array.from({ length: tables }, (_, i) => [`extra_${i + 1}`, `Extra table ${i + 1}`])),
  stale_views: [], stale_workflows: [], data_changed: blocked, review_status: "auto", needs_approval: false, can_install: true,
});
const SERVER_NO = "An install of this app changed. Nothing was published.";

interface Setup { refusal?: object; waits?: { tables: number; blocked: () => boolean; silent?: boolean } }

/** The build page of a live app whose draft adds *tables* record types. Each publish gets 409. */
async function openBox(page: Page, tables: number, { refusal, waits }: Setup = {}): Promise<void> {
  await page.addInitScript(() => localStorage.setItem("cc-sidebar-fold-hints", "99"));
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  const base = `/api/studio/packages/${PKG}`;
  const app = { id: PKG, name: "Claims", status: "live", live_version: 1 };
  await page.route((u) => u.pathname === "/api/studio/packages", (r) => r.fulfill({ json: { packages: [app] } }));
  await page.route((u) => u.pathname === base, (r) =>
    r.fulfill({ json: { package: { ...app, manifest: draftWith(tables), manifest_hash: "d".repeat(64) }, objects: [] } }));
  await page.route((u) => u.pathname === `${base}/versions/1`, (r) =>
    r.fulfill({ json: { version: { version: 1, manifest: LIVE }, manifest_hash: "l".repeat(64), files_sha256: "lf" } }));
  await page.route((u) => u.pathname === `${base}/connections`, (r) => r.fulfill({ json: { connections: [] } }));
  await page.route((u) => u.pathname === `${base}/revisions`, (r) => r.fulfill({ json: { revisions: [], next_before: null } }));
  await page.route((u) => u.pathname === `${base}/files`, (r) =>
    r.fulfill({ json: { files: {}, draft_files_sha256: "", writable: true, refusal: null } }));
  await page.route((u) => u.pathname === `${base}/versions`, (r) =>
    r.fulfill({ status: 409, json: { detail: refusal ?? { code: "stale", message: "The draft changed." } } }));
  await page.route((u) => u.pathname === `${base}/backups`, (r) => r.fulfill({ json: {
    can_restore: true, live_version: 1, backups: [{ ...BACKUP, prepared_version: waits ? 2 : null }],
  } }));
  await page.route((u) => u.pathname === `${base}/backups/b1/prepared`, (r) =>
    r.fulfill({ json: prepared(waits?.tables ?? 0, waits?.blocked() ?? false) }));
  await page.route((u) => u.pathname === `${base}/backups/b1/publish`, (r) =>
    r.fulfill(waits?.silent ? { status: 502, json: {} } : { status: 409, json: { detail: { code: "prepared_changed", message: SERVER_NO } } }));
  await page.goto(`/studio/build?pkg=${PKG}`);
  await page.getByRole("button", { name: /^Publish( changes)?$/ }).first().click({ timeout: 120_000 });
  await page.locator("[data-publish-dialog]").waitFor();
}

test.describe("a refused publish of a Studio app", () => {
  test.describe.configure({ timeout: 240_000 });

  for (const [width, height] of [[1280, 720], [390, 720]] as const) {
    test(`shows its message and Reload after a long list at ${width}x${height}`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      await openBox(page, 40);
      const box = page.locator("[data-publish-dialog]");
      await box.getByRole("button", { name: /^Show all/ }).click();
      await expect(box.getByRole("listitem")).toHaveCount(40);
      const refused = async () => {
        await box.evaluate((el) => el.scrollTo(0, 0));
        await page.getByRole("button", { name: "Publish version 2" }).click();
        const message = box.getByRole("alert");
        await expect(message).toContainText("The draft changed after you opened this.");
        await expect(message).toBeInViewport({ ratio: 1 });
        await expect(message.getByRole("button", { name: "Reload" })).toBeInViewport({ ratio: 1 });
      };
      await refused();
      if (SHOTS) {
        // The contexts of the visual review at THIS size, because the height decides what shows.
        for (const ctx of [{ name: "dark", apply: undefined, undo: undefined }, ...CONTEXTS.filter((c) => c.apply)]) {
          await ctx.apply?.(page);
          await refused(); // a change of the density moves the text, so each context gets its own press
          await capture(page, `long-${width}-${ctx.name}`, SHOTS);
          await ctx.undo?.(page);
        }
      }
    });
  }

  test("does not scroll a list of normal length", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 720 });
    await openBox(page, 3);
    const box = page.locator("[data-publish-dialog]");
    await page.getByRole("button", { name: "Publish version 2" }).click();
    await expect(box.getByRole("alert")).toBeInViewport({ ratio: 1 });
    expect(await box.evaluate((el) => el.scrollTop)).toBe(0);
    if (SHOTS) await capture(page, "short-1280", SHOTS);
  });

  for (const [width, height] of [[1280, 720], [390, 720]] as const) {
    test(`shows the offer to move the data after a long list at ${width}x${height}`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      await openBox(page, 40, { refusal: { code: "objects_out_of_sync", message: "A table goes.", move: { possible: true, live_version: 1, tables: ["claim"], fields: [] } } });
      const box = page.locator("[data-publish-dialog]");
      await box.getByRole("button", { name: /^Show all/ }).click();
      await box.evaluate((el) => el.scrollTo(0, 0));
      await page.getByRole("button", { name: "Publish version 2" }).click();
      const offer = box.getByRole("region", { name: "Move the data" });
      await expect(offer).toBeInViewport({ ratio: 1 });
      await expect(box.getByRole("alert")).toBeInViewport({ ratio: 1 });
      if (SHOTS) await capture(page, `offer-${width}`, SHOTS);
    });

    test(`shows the refusal of a prepared version after a long list at ${width}x${height}`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      let changed = false;
      await openBox(page, 0, { waits: { tables: 40, blocked: () => changed } });
      const box = page.locator("[data-publish-dialog]");
      await expect(box.getByRole("region", { name: "What happens to the records" }).getByRole("listitem")).toHaveCount(40);
      expect(await box.evaluate((el) => el.scrollTop)).toBe(0);
      const press = page.getByRole("button", { name: "Publish version 2" });
      const refusal = box.getByRole("alert").filter({ hasText: SERVER_NO });
      await press.click();
      await expect(refusal).toBeInViewport({ ratio: 1 });
      if (SHOTS) {
        await capture(page, `prepared-${width}-dark`, SHOTS);
        for (const ctx of CONTEXTS.filter((c) => c.apply)) {
          await ctx.apply?.(page);
          await box.evaluate((el) => el.scrollTo(0, 0));
          await press.click();
          await expect(refusal).toBeInViewport({ ratio: 1 });
          await capture(page, `prepared-${width}-${ctx.name}`, SHOTS);
          await ctx.undo?.(page);
        }
      }
      // The second refusal has the same words. The read after it says why the press is closed now.
      await box.evaluate((el) => el.scrollTo(0, 0));
      changed = true;
      await press.click();
      await expect(press).toBeDisabled();
      await expect(box.getByRole("alert")).toHaveCount(2);
      await expect(box.getByRole("alert").first()).toBeInViewport({ ratio: 1 });
      await expect(refusal).toBeInViewport({ ratio: 1 });
    });
  }

  test("shows at once why the press of a prepared version is closed", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 720 });
    await openBox(page, 0, { waits: { tables: 40, blocked: () => true } });
    await expect(page.getByRole("button", { name: "Publish version 2" })).toBeDisabled();
    await expect(page.locator("[data-publish-dialog]").getByRole("alert")).toBeInViewport({ ratio: 1 });
  });

  // No read follows this end, so only the message itself can start the scroll.
  test("shows after a long list that the press of a prepared version got no answer", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 720 });
    await openBox(page, 0, { waits: { tables: 40, blocked: () => false, silent: true } });
    await page.getByRole("button", { name: "Publish version 2" }).click();
    const message = page.locator("[data-publish-dialog]").getByRole("alert");
    await expect(message).toContainText("The server did not answer");
    await expect(message).toBeInViewport({ ratio: 1 });
  });

  test("does not scroll a prepared version of normal length", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 720 });
    await openBox(page, 0, { waits: { tables: 3, blocked: () => false } });
    const box = page.locator("[data-publish-dialog]");
    await page.getByRole("button", { name: "Publish version 2" }).click();
    await expect(box.getByRole("alert")).toBeInViewport({ ratio: 1 });
    expect(await box.evaluate((el) => el.scrollTop)).toBe(0);
    if (SHOTS) await capture(page, "prepared-short-1280", SHOTS);
  });
});
