import { expect, test, type Page, type Route } from "@playwright/test";
import { readFileSync } from "node:fs";
import { strFromU8, strToU8, unzipSync, zipSync } from "fflate";

import { captureContexts } from "./visual/harness";

/**
 * STU-MCP S2b (task 6521, `ai_studio.md` §6.9): a zip replaces an app, with the data backed up first.
 *
 * The member uploads a zip over an app whose live table loses a field. They read the change list and the
 * backup line, press one button, download the data, open the draft, publish with the move of the data, and
 * restore the old version. No gateway runs: the stub below keeps the order of the calls and answers in the
 * shapes of the server. `test_studio_zip_replace_r8.py` proves the same chain on a real database.
 *
 * `ZIP_REPLACE_SHOTS=<dir>` writes the captures of the visual review.
 */
const SHOTS = process.env.ZIP_REPLACE_SHOTS;
const PKG = "11111111-2222-3333-4444-555555555555";
const HASH = "b".repeat(64);
const field = (key: string) => ({ key, type: "text" });
const manifest = (keys: string[], name = "Site visits") => ({
  studio: 1, id: "site-visits", name, purpose: "Track the visits",
  objects: [{ name: "visit", label: "Visits", fields: keys.map(field) }],
});
const OLD = manifest(["title", "city"]);
const NEW = manifest(["title", "region"]);

const ADMIN = {
  authenticated: true, email: "asha@example.test", name: "Asha Rao", is_admin: true, features: ["studio", "build.apps"], permissions: [],
  capabilities: [], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};
const CHECK = { ok: true, problems: [], other_paths: [], record_actions: { added: [], skipped: [] } };
const CHANGES = {
  files: { added: ["screens/map/index.tsx"], changed: ["app.json", "data/visit.json"], removed: ["screens/old/index.tsx"], kept: ["functions/price.py"] },
  data: {
    added: [{ object: "visit", field: "region" }], refused: [], labels: { visit: "Visits" },
    // S3h: a new label needs no migration, so it is no part of `shape`.
    edited: [{ object: "visit", field: "title", part: "label" }],
    shape: [{ kind: "field_removed", object: "visit", field: "city", message: "Field `city` of `visit` is not in the manifest. A published field cannot go yet." }],
  },
};
const ZIP = () => Buffer.from(zipSync({ "app.json": strToU8(JSON.stringify(NEW)), "data/visit.json": strToU8("{}") }));

interface World { canReplace?: boolean; changes?: typeof CHANGES; right?: "migrate" | "backup" | "none"; backup?: "ready" | "failed"; stale?: number; liveEdits?: boolean }

async function install(page: Page, w: World = {}) {
  const right = w.right ?? "migrate";
  const app = { draft: OLD, live: 1, stale: w.stale ?? 0 };
  const backups: Record<string, unknown>[] = [];
  const calls: { call: string; body: Record<string, unknown> | null }[] = [];
  const at = `/api/studio/packages/${PKG}`;
  await page.addInitScript(() => {
    window.localStorage.setItem("cc-studio-store", "1");
    for (const k of ["cc-shell-chat", "cc-shell-bar", "cc-shell-nav"]) window.localStorage.setItem(k, "1");
  });
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    const method = req.method();
    const send = (json: unknown, status = 200) => route.fulfill({ status, json: json as object });
    if (path === "/api/auth/me") return send(ADMIN);
    if (path === "/api/health") return send({ gateway: "up" });
    if (!path.startsWith("/api/studio/")) return send(/^\/api\/(notes|chat|agent|apps|agents|integrations)\b/.test(path) ? [] : {});
    if (method !== "GET") calls.push({ call: `${method} ${path.replace(at, "")}`, body: req.postData() ? JSON.parse(req.postData()!) : null });
    if (path === "/api/studio/packages") {
      return send({ packages: [{ id: PKG, name: "Site visits", status: "live", live_version: app.live }], ...(w.canReplace === false ? {} : { can_replace: true }) });
    }
    if (path === "/api/studio/folder/check") return send(CHECK);
    if (path === at) {
      return send({ package: { id: PKG, name: "Site visits", access: "owner", status: "live", live_version: app.live, manifest: app.draft, manifest_hash: HASH },
        objects: w.liveEdits === undefined ? [] : OLD.objects, ...(w.liveEdits ? { can_edit_live_fields: true } : {}) });
    }
    if (path === `${at}/tree/check`) return send({ ...CHECK, base: `tree-${app.stale}`, changes: w.changes ?? CHANGES });
    if (path === `${at}/tree`) {
      if (app.stale > 0) { app.stale -= 1; return send({ detail: { code: "draft_changed", message: "The draft changed." } }, 409); }
      app.draft = NEW;
      return send({ package_id: PKG });
    }
    if (path === `${at}/files`) return send({ files: {}, draft_files_sha256: null, writable: true, refusal: null });
    if (path === `${at}/versions` && method === "POST") {
      const body = JSON.parse(req.postData() ?? "{}");
      if (!body.backup_id) {
        return send({ detail: { code: "objects_out_of_sync", message: "The data does not fit.", problems: CHANGES.data.shape,
          move: { possible: true, live_version: 1, tables: [], fields: [["visit", "city"]] } } }, 409);
      }
      app.live += 1;
      backups.forEach((b) => { if (b.backup_id === body.backup_id) b.used = true; });
      return send({ state: "done", version: { version: app.live }, sync: { objects_created: [], fields_added: [["visit", "region"]] } }, 201);
    }
    if (path.startsWith(`${at}/versions/`)) return send({ version: { version: 1, manifest: OLD } });
    if (path === `${at}/backups` && right === "none") return send({ detail: "Not found" }, 404);
    if (path === `${at}/backups` && method === "POST") {
      const row = { backup_id: `bk-${backups.length + 1}`, state: w.backup ?? "ready", failure: null, app_version: app.live, reason: "export",
        created_at: "2026-12-28T05:00:00Z", expires_at: "2027-01-27T05:00:00Z", counts: { record: 2, file: 1 }, objects: [{ name: "visit" }], used: false, staged: 0 };
      backups.unshift(row);
      return send({ ...row, state: "running" }, 201);
    }
    if (path === `${at}/backups`) return send({ backups, live_version: app.live, ...(right === "migrate" ? { can_restore: true } : {}) });
    if (path.endsWith("/restore")) {
      app.live += 1; app.draft = OLD;
      return send({ state: "done", version: { version: app.live }, before_backup_id: "bk-9", removed_records: 0 });
    }
    if (path.endsWith("/records")) return send({ records: [{ id: "r1", data: { title: "Gate", city: "Pune" } }], withheld: ["phone"], next_cursor: null });
    if (path.endsWith("/files")) {
      return send({ files: [{ id: "f1", record_id: "r1", field: "scan", name: "scan.pdf", mime: "application/pdf", size_bytes: 3, withheld: false }], next_cursor: null });
    }
    if (path.endsWith("/files/f1")) return route.fulfill({ status: 200, contentType: "application/pdf", body: Buffer.from([1, 2, 3]) });
    const one = backups.find((b) => path.endsWith(`/backups/${b.backup_id}`));
    if (one) return send({ ...one, restore: { live_version: app.live, ends_prepared: [] } });
    return send({ detail: "Not found" }, 404);
  });
  return { calls, app, names: () => calls.map((c) => c.call) };
}

const panel = (page: Page) => page.locator("[data-build-upload]");

async function pickZip(page: Page) {
  await page.goto("/studio");
  await page.locator("[data-build-app-button]").first().click();
  await page.getByRole("dialog").getByRole("button", { name: /\.zip/ }).first().click();
  await panel(page).locator("[data-build-file]").setInputFiles({ name: "site-visits.zip", mimeType: "application/zip", buffer: ZIP() });
  await expect(panel(page)).toHaveAttribute("data-upload-state", "checked", { timeout: 30_000 });
}
async function chooseApp(page: Page) {
  await pickZip(page);
  await panel(page).getByRole("radio", { name: "Replace an app" }).click();
  await panel(page).getByRole("button", { name: /Choose the app to replace/ }).click();
  await page.getByRole("option", { name: /Site visits/ }).click();
  await expect(panel(page).locator("[data-replace-app]")).toHaveAttribute("data-replace-state", "ready", { timeout: 30_000 });
}
const press = (page: Page) => panel(page).locator("[data-replace-press]");

test.describe("a zip replaces an app", () => {
  test.describe.configure({ timeout: 180_000 });
  test.use({ viewport: { width: 1440, height: 900 } });

  test("back up, replace, download, publish, restore", async ({ page }) => {
    const w = await install(page);
    await chooseApp(page);
    const list = panel(page).locator("[data-replace-changes]");
    await expect(list.locator('[data-replace-files="added"]')).toContainText("screens/map/index.tsx");
    await expect(list.locator('[data-replace-files="changed"]')).toContainText("data/visit.json");
    await expect(list.locator('[data-replace-files="removed"]')).toContainText("screens/old/index.tsx");
    await expect(list.locator("[data-replace-data]")).toContainText("Visits loses the field city, with its values.");
    await expect(list.locator("[data-replace-new]")).toContainText("The field title in Visits gets a new label.");
    await expect(list.locator("[data-replace-backup]")).toContainText("keeps the backup for 30 days");
    // The check wrote nothing.
    expect(w.names()).toEqual(["POST /api/studio/folder/check", "POST /tree/check"]);

    await press(page).click();
    await expect(panel(page).locator("[data-replace-done]")).toBeVisible({ timeout: 30_000 });
    expect(w.names().slice(2)).toEqual(["POST /backups", "PUT /tree"]);
    expect(w.calls[3].body).toMatchObject({ base: "tree-0", replace: true });

    const waiting = page.waitForEvent("download");
    await expect(panel(page).locator("[data-replace-kept-until]")).toContainText(/until .*2027/);
    await panel(page).locator("[data-replace-download]").click();
    const got = await waiting;
    expect(got.suggestedFilename()).toBe("site-visits-data.zip");
    const zip = unzipSync(new Uint8Array(readFileSync((await got.path())!)));
    expect(Object.keys(zip).sort()).toEqual(["README.md", "backup.json", "files.json", "files/visit/f1-scan.pdf", "records/visit.json"]);
    expect(strFromU8(zip["records/visit.json"])).toContain("Pune");
    expect(strFromU8(zip["README.md"])).toContain("bk-1");

    await panel(page).getByRole("button", { name: "Open the draft" }).click();
    await expect(page).toHaveURL(new RegExp(`/studio/build\\?pkg=${PKG}`), { timeout: 60_000 });
    await page.getByRole("button", { name: /^Publish/ }).first().click();
    const box = page.getByRole("dialog");
    await box.getByRole("button", { name: "Publish version 2" }).click();
    await expect(box.locator("[data-publish-move]")).toContainText('The values of "city" go from "Visits".');
    await box.getByRole("button", { name: "Back up the data and publish" }).click();
    await expect(box).toContainText("Published version 2.", { timeout: 30_000 });
    await expect(box).not.toContainText("No member can remove");
    // The backup that the replace made is still good, so the publish makes no second one.
    expect(w.names().filter((c) => c === "POST /backups")).toHaveLength(1);
    expect(w.calls.filter((c) => c.call === "POST /versions").at(-1)?.body).toMatchObject({ backup_id: "bk-1", based_on: HASH, remove_objects: [] });
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);

    await page.getByRole("button", { name: /^(More|Options|Actions).*Site visits/ }).click();
    await page.getByRole("menuitem", { name: "Backups" }).click();
    await page.getByRole("button", { name: /^Restore the backup of/ }).click();
    await page.getByRole("button", { name: "Restore", exact: true }).last().click();
    await expect(page.getByText("The backup is back, as version 3.")).toBeVisible({ timeout: 30_000 });
    expect(w.app.draft).toEqual(OLD);
  });

  test("the Data tab says what Publish takes for a live field (S3h)", async ({ page }) => {
    for (const liveEdits of [true, false]) {
      await page.unrouteAll();
      await install(page, { liveEdits });
      await page.goto(`/studio/build?pkg=${PKG}`);
      await page.getByRole("tab", { name: "Data" }).or(page.getByRole("button", { name: "Data", exact: true })).first().click();
      await expect(page.getByText("A change is a draft until you press Save.")).toContainText(
        liveEdits ? "Publish takes a new label, added options" : "publish is refused until you press Revert", { timeout: 60_000 });
      if (SHOTS) await captureContexts(page, liveEdits ? "live-field" : "live-field-off", { out: SHOTS });
      if (SHOTS && liveEdits) {
        // The chat covers a phone, so close it first.
        await page.setViewportSize({ width: 390, height: 844 });
        await page.getByRole("button", { name: /close/i }).first().click();
        await captureContexts(page, "live-field-phone", { out: SHOTS, only: ["mobile-390"] });
        await page.setViewportSize({ width: 1440, height: 900 });
      }
    }
  });

  test("a backup that fails replaces nothing", async ({ page }) => {
    const w = await install(page, { backup: "failed" });
    await chooseApp(page);
    await press(page).click();
    await expect(panel(page).locator("[data-replace-error]")).toContainText("so the draft was not replaced", { timeout: 30_000 });
    expect(w.names()).not.toContain("PUT /tree");
    expect(w.app.draft).toEqual(OLD);
  });

  test("a draft that changed is checked again, and the same backup serves the next press", async ({ page }) => {
    const w = await install(page, { stale: 1 });
    await chooseApp(page);
    await press(page).click();
    await expect(panel(page).locator("[data-replace-error]")).toContainText("changed after the check", { timeout: 30_000 });
    await expect(press(page)).toHaveText("Replace the draft");
    await press(page).click();
    await expect(panel(page).locator("[data-replace-done]")).toBeVisible({ timeout: 30_000 });
    expect(w.names().filter((c) => c === "POST /backups")).toHaveLength(1);
    expect(w.calls.at(-1)?.body).toMatchObject({ base: "tree-0" });
  });

  test("with no change of the data there is no backup, and the draft opens", async ({ page }) => {
    const w = await install(page, { changes: { ...CHANGES, data: { ...CHANGES.data, added: [], shape: [] } } });
    await chooseApp(page);
    await expect(panel(page).locator("[data-replace-data]")).toHaveCount(0);
    await press(page).click();
    await expect(page).toHaveURL(new RegExp(`/studio/build\\?pkg=${PKG}`), { timeout: 60_000 });
    expect(w.names()).not.toContain("POST /backups");
  });

  test("an organization with no backup reads that Publish refuses, and can still replace the draft", async ({ page }) => {
    const w = await install(page, { right: "none" });
    await chooseApp(page);
    await expect(panel(page).locator("[data-replace-backup]")).toContainText("cannot back up the data of an app yet");
    await press(page).click();
    await expect(page).toHaveURL(new RegExp(`/studio/build\\?pkg=${PKG}`), { timeout: 60_000 });
    expect(w.names()).not.toContain("POST /backups");
  });

  test("with the switch off the choice is not there", async ({ page }) => {
    await install(page, { canReplace: false });
    await pickZip(page);
    await expect(panel(page).getByRole("button", { name: "Save as a draft" })).toBeVisible();
    await expect(panel(page).locator("[data-upload-choice]")).toHaveCount(0);
  });

  test("captures for the visual review", async ({ page }) => {
    test.skip(!SHOTS, "set ZIP_REPLACE_SHOTS to write the captures");
    test.setTimeout(400_000);
    await install(page);
    await chooseApp(page);
    await captureContexts(page, "replace-changes", { out: SHOTS });
    await press(page).click();
    await expect(panel(page).locator("[data-replace-done]")).toBeVisible({ timeout: 30_000 });
    await captureContexts(page, "replace-done", { out: SHOTS });
    await panel(page).getByRole("button", { name: "Open the draft" }).click();
    await page.getByRole("button", { name: /^Publish/ }).first().click();
    await page.getByRole("dialog").getByRole("button", { name: "Publish version 2" }).click();
    await expect(page.locator("[data-publish-move]")).toBeVisible({ timeout: 30_000 });
    await captureContexts(page, "publish-move", { out: SHOTS, only: ["dark-1440", "light-1440", "compact-1440", "accent-violet-1440"] });
    // The phone shell draws the box again, so the member presses Publish there first.
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("dialog").getByRole("button", { name: "Publish version 2" }).click();
    await expect(page.locator("[data-publish-move]")).toBeVisible({ timeout: 30_000 });
    await captureContexts(page, "publish-move-phone", { out: SHOTS, only: ["mobile-390"] });
  });
});
