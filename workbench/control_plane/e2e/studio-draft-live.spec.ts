import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * The Draft / Live switch of the Studio IDE (STU-RUN-2, task 6019, owner change of 2026-12-10).
 *
 * The whole story of the owner: "What is a mockup? What is the actual app?" The draft has a screen and an action that
 * the published version does not have. The member tries the draft on test data, looks at the live app, presses a button
 * there, and comes back. The draft never reaches a record, and the live app never draws the code of the draft.
 *
 * The API is stubbed (`e2e/visual/harness.ts`). Start it with the flags of production, after `npm run build:screen`:
 *
 *     NEXT_PUBLIC_STUDIO_ONE_IDE=1 NEXT_PUBLIC_STUDIO_IDE_APP=1 NEXT_PUBLIC_STUDIO_CODE_SCREENS=1 \
 *     NEXT_PUBLIC_STUDIO_APP_FRAME=1 NEXT_PUBLIC_STUDIO_FILES=1 NEXT_PUBLIC_SHELL_NAV=1 npx playwright test e2e/studio-draft-live.spec.ts
 *
 * Without the Studio flags the spec skips, so a default run stays green.
 */
const ON = process.env.NEXT_PUBLIC_STUDIO_ONE_IDE === "1" && process.env.NEXT_PUBLIC_STUDIO_IDE_APP === "1"
  && process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS === "1" && process.env.NEXT_PUBLIC_STUDIO_FILES === "1"
  && process.env.NEXT_PUBLIC_STUDIO_APP_FRAME === "1";
const PKG = "11111111-2222-3333-4444-555555555555";
/** A second app of the same member, also live. */
const OTHER = "77777777-2222-3333-4444-555555555555";
const REQUEST = "99999999-2222-3333-4444-555555555555";

const ADMIN = {
  authenticated: true, email: "admin@example.com", name: "Asha Rao", is_admin: true, features: ["studio", "build.apps", "chat"],
  permissions: [], capabilities: [], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

const screenCode = (title: string) => `import { useEffect, useState } from "react";
import { Button, type Row, type StudioDataDoor } from "@cc/ui/blocks";

export default function Cats({ door }: { door: StudioDataDoor }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const load = () => door.read({ action: "object:feed.list" }).then(setRows, () => setRows([]));
  useEffect(() => { void load(); }, [door]);
  return (
    <div className="flex flex-col gap-3 p-3">
      <h2 className="text-base font-semibold">${title}</h2>
      <ul className="flex flex-col gap-2">
        {(rows ?? []).map((r) => (
          <li key={String(r.id)} data-feed={String(r.id)} className="flex items-center gap-3 text-sm">
            <span>{String(r.title)}</span>
            <span data-state>{r.fed ? "Fed" : "Hungry"}</span>
            <Button size="sm" onClick={async () => { await door.run("object:feed.update", { id: r.id, data: { fed: true } }); await load(); }}>Fed</Button>
          </li>
        ))}
      </ul>
      <a href="/tasks">My tasks</a>
    </div>
  );
}
`;
const DRAFT_SCREEN = screenCode("The new feeds of the draft");
const LIVE_SCREEN = screenCode("The feeds that people use");

const OBJECT = {
  name: "feed", label: "Feed",
  fields: [{ key: "title", type: "text", label: "Title", required: true }, { key: "fed", type: "checkbox", label: "Fed" }],
};
const VIEWS = {
  views: [{ id: "cats", block: "code", screen: "Cats", title: "Cats" }],
  pages: [{ id: "home", title: "Home", cells: [{ view: "cats" }] }],
};
const LIVE = {
  studio: 1, id: "reminds-me-how", name: "Reminds me how", purpose: "Feed the cat", objects: [OBJECT], ...VIEWS,
  actions: [{ id: "live_list", uses: "object:feed.list" }, { id: "live_edit", uses: "object:feed.update" }],
};
/** The draft renames each action and adds a table. The live app must never use one of them. */
const DRAFT = {
  ...LIVE,
  objects: [OBJECT, { name: "toy", label: "Toy", fields: [{ key: "title", type: "text", label: "Title" }] }],
  actions: [{ id: "draft_list", uses: "object:feed.list" }, { id: "draft_edit", uses: "object:feed.update" }],
};
const ROW = { key: "title", type: "text", label: "Title", required: true, many: false, options: null, to: null, hot: false };
const ROWS = [{ id: "o1", ...OBJECT, fields: [ROW, { ...ROW, key: "fed", type: "checkbox", label: "Fed", required: false }], rules: [] }];
const RECORDS = { records: [{ id: "real-1", data: { title: "Real breakfast", fed: false } }], total: 1 };

interface Seen { method: string; path: string; query: string }

async function open(page: Page, o: { live?: boolean; same?: boolean } = {}): Promise<Seen[]> {
  const { live = true, same = false } = o;
  const seen: Seen[] = [];
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (u.pathname.startsWith("/api/")) seen.push({ method: r.method(), path: u.pathname, query: u.search });
  });
  await page.addInitScript(() => localStorage.setItem("cc-sidebar-fold-hints", "99"));
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  await page.route("**/api/auth/me/shell", (r) =>
    r.fulfill({ json: { preset: null, answered: "skipped", pins: null, known: null, cardOrder: null, newOrder: null, studio_code_first: true } }));
  const base = `/api/studio/packages/${PKG}`;
  await page.route((u) => u.pathname === "/api/studio/packages", (r) => r.fulfill({ json: { packages: [{ id: PKG, name: "Reminds me how", status: "live", live_version: live ? 1 : null }] } }));
  await page.route((u) => u.pathname === base, (r) => {
    const asLive = new URL(r.request().url()).searchParams.get("live") === "1" && live;
    r.fulfill({ json: asLive
      ? { package: { id: PKG, name: "Reminds me how", access: "owner", live: true, version: 1, live_version: 1, status: "live", manifest: LIVE, manifest_hash: "l".repeat(64), files_sha256: "lf" }, objects: ROWS }
      : { package: { id: PKG, name: "Reminds me how", live_version: live ? 1 : null, status: live ? "live" : "draft", manifest: same ? LIVE : DRAFT, manifest_hash: (same ? "l" : "d").repeat(64) }, objects: ROWS } });
  });
  await page.route((u) => u.pathname === `${base}/versions/1`, (r) =>
    r.fulfill({ json: { version: { version: 1, manifest: LIVE }, manifest_hash: "l".repeat(64), files_sha256: "lf" } }));
  await page.route((u) => u.pathname === `${base}/connections`, (r) => r.fulfill({ json: { connections: [] } }));
  await page.route((u) => u.pathname === `${base}/revisions`, (r) => r.fulfill({ json: { revisions: [], next_before: null } }));
  await page.route((u) => u.pathname === `${base}/files`, (r) =>
    r.fulfill({ json: { files: { "screens/Cats.tsx": DRAFT_SCREEN }, draft_files_sha256: same ? "lf" : "df", writable: true, refusal: null } }));
  await page.route((u) => u.pathname === `${base}/screen`, (r) =>
    r.fulfill({ json: { files: { "screens/Cats.tsx": LIVE_SCREEN }, files_sha256: "lf" } }));
  await page.route((u) => u.pathname.startsWith(`/api/studio/apps/${PKG}/actions/`), (r) => {
    const u = new URL(r.request().url());
    if (u.pathname.endsWith("/live_list")) return r.fulfill({ json: RECORDS });
    if (u.pathname.endsWith("/live_edit") && u.searchParams.get("ask") === "1") {
      return r.fulfill({ status: 202, json: { state: "awaiting", request_id: REQUEST, expires_at: null } });
    }
    return r.fulfill({ status: 403, json: { detail: { code: "not_declared", message: "No." } } });
  });
  await page.route((u) => u.pathname === `/api/agent-access/requests/${REQUEST}`, (r) => r.fulfill({ json: {
    request_id: REQUEST, run_id: REQUEST, state: "awaiting", decision: null, source: "studio", app: "studio", subject: PKG,
    op: "object:feed.update", class: "B", client_via: "studio:door", created_at: null, decided_at: null,
    expires_at: new Date(Date.now() + 600_000).toISOString(),
    card: { app_name: "Reminds me how", title: "Change a record of feed.", class_line: "This changes your data." },
    call: { method: "POST", path: "/x", query: [], body: { id: "real-1", data: { fed: true } } },
  } }));
  const other = `/api/studio/packages/${OTHER}`;
  await page.route((u) => u.pathname === other, (r) =>
    r.fulfill({ json: { package: { id: OTHER, name: "The second app", live_version: 1, status: "live", manifest: { ...LIVE, id: "second-app", name: "The second app" }, manifest_hash: "s".repeat(64) }, objects: ROWS } }));
  await page.route((u) => u.pathname === `${other}/versions/1`, (r) =>
    r.fulfill({ json: { version: { version: 1, manifest: LIVE }, manifest_hash: "s".repeat(64), files_sha256: "sf" } }));
  await page.route((u) => u.pathname === `${other}/connections`, (r) => r.fulfill({ json: { connections: [] } }));
  await page.route((u) => u.pathname === `${other}/revisions`, (r) => r.fulfill({ json: { revisions: [], next_before: null } }));
  await page.route((u) => u.pathname === `${other}/files`, (r) =>
    r.fulfill({ json: { files: { "screens/Cats.tsx": DRAFT_SCREEN }, draft_files_sha256: "sf", writable: true, refusal: null } }));
  await page.goto(`/studio/build?pkg=${PKG}`);
  await page.locator("[data-one-ide]").waitFor({ timeout: 120_000 });
  return seen;
}

/** The calls that reach a record: the action route, or a file of a record. */
const records = (seen: Seen[]) => seen.filter((s) => /\/api\/studio\/apps\/|\/records\/|\/objects\//.test(s.path));
const draftFrame = (page: Page) => page.frameLocator("[data-stage] [data-preview-frame] iframe").first();
const liveFrame = (page: Page) => page.frameLocator("[data-live-pane] iframe").first();
const tab = (page: Page, name: string | RegExp) => page.locator("[data-app-view]").getByRole("tab", { name });

test.describe("the Draft / Live switch", () => {
  test.skip(!ON, "Set the Studio flags of production (see the header of this file).");
  test.describe.configure({ timeout: 240_000 });
  test.use({ viewport: { width: 1440, height: 900 } });

  test("the owner tries the draft, looks at the live app, and comes back", async ({ page }) => {
    const seen = await open(page);

    // 1. Draft first: the new code on test data.
    await expect(tab(page, "Draft")).toHaveAttribute("aria-selected", "true");
    await expect(page.getByText("Draft · test data. Try anything, nothing is saved.")).toBeVisible();
    await expect(draftFrame(page).getByText("The new feeds of the draft")).toBeVisible({ timeout: 90_000 });
    await draftFrame(page).locator('[data-feed="s2"]').getByRole("button", { name: "Fed" }).click();
    await expect(draftFrame(page).locator('[data-feed="s2"] [data-state]')).toHaveText("Fed");
    expect(records(seen), JSON.stringify(records(seen))).toEqual([]);
    // The draft differs, so the way to send it is beside the switch.
    await expect(page.getByRole("button", { name: "Publish changes" })).toBeVisible();

    // 2. Live: the published code on real data, and nobody can mistake it.
    await tab(page, "Live v1").click();
    await expect(page.locator("[data-app-view]")).toHaveAttribute("data-app-view", "live");
    await expect(page.getByText("Live v1 · real data. What you do here is saved.")).toBeVisible();
    await expect(page.getByText("The real app")).toBeVisible();
    await expect(liveFrame(page).getByText("The feeds that people use")).toBeVisible({ timeout: 90_000 });
    await expect(liveFrame(page).getByText("Real breakfast")).toBeVisible();
    await expect(page.getByText("The new feeds of the draft")).toHaveCount(0);
    await expect(page.locator("[data-run-state]")).toHaveAttribute("data-run-state", "running");
    // The problems, the console and the compile are of the draft, so Live names none of them.
    await expect(page.getByRole("button", { name: /^Problems/ })).toHaveCount(0);
    // Each call of the live app names an action of the published version.
    expect(new Set(records(seen).map((s) => s.path.split("/").pop()))).toEqual(new Set(["live_list"]));

    // 3. A write in Live asks, as the published app asks. Nothing is written before the member approves.
    await liveFrame(page).getByRole("button", { name: "Fed" }).first().click();
    await expect.poll(() => records(seen).filter((s) => s.path.endsWith("/live_edit")).map((s) => s.query)).toEqual(["?ask=1"]);
    await expect(page.locator("[data-live-pane] [data-screen-ask]").getByText("Change a record of feed.")).toBeVisible();

    // 4. Back in Draft: the test rows are as the member left them, and no draft call went out.
    await tab(page, "Draft").click();
    await expect(page.locator("[data-live-pane]")).toHaveCount(0);
    await expect(draftFrame(page).locator('[data-feed="s2"] [data-state]')).toHaveText("Fed", { timeout: 60_000 });
    expect(records(seen).filter((s) => /draft_/.test(s.path))).toEqual([]);

    // 5. Publish changes opens the dialog of today.
    await page.getByRole("button", { name: "Publish changes" }).click();
    await expect(page.locator("[data-publish-dialog]")).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();

    // 6. "Open the live app" opens the published version on its own page, and never the files of the draft.
    await tab(page, "Live v1").click();
    await page.getByRole("link", { name: "Open the live app" }).click();
    await page.waitForURL(/\/studio\/package-preview\?pkg=/, { timeout: 90_000 });
    await expect(page.frameLocator("iframe").first().getByText("The feeds that people use")).toBeVisible({ timeout: 90_000 });
    // A reload drops the cache and the last poll of the editor, so each read below is a read of this page.
    const before = seen.length;
    await page.reload();
    await expect(page.frameLocator("iframe").first().getByText("The feeds that people use")).toBeVisible({ timeout: 90_000 });
    const after = seen.slice(before).filter((s) => s.path.startsWith(`/api/studio/packages/${PKG}`));
    expect(after.some((s) => s.path.endsWith("/screen"))).toBe(true);
    expect(after.filter((s) => s.path.endsWith("/files")), JSON.stringify(after)).toEqual([]);
    // The read of the app says "live", and it names no version.
    expect(seen.filter((s) => s.path === `/api/studio/packages/${PKG}` && s.query).every((s) => s.query === "?live=1")).toBe(true);
  });

  test("a change of the switch keeps an edit that is not saved, and asks nothing", async ({ page }) => {
    await open(page);
    await expect(draftFrame(page).locator("[data-feed]").first()).toBeVisible({ timeout: 90_000 });
    page.on("dialog", (d) => { throw new Error(`the switch asked: ${d.message()}`); });
    // An edit in the form of a table of the draft. It stays in the page until Save.
    const files = page.locator("aside[aria-label=Files]");
    await files.getByText("Settings", { exact: true }).click();
    await files.getByText("Toy", { exact: true }).click();
    const label = page.getByRole("textbox", { name: "Label of the toy object" });
    await label.fill("Cat toys");
    await label.press("Enter");
    await expect(page.getByText("Unsaved changes", { exact: true }).first()).toBeVisible();
    const form = page.getByRole("tab", { name: /toy/i });

    await page.getByRole("tab", { name: "App" }).click();
    await tab(page, "Live v1").click();
    await expect(liveFrame(page).getByText("Real breakfast")).toBeVisible({ timeout: 90_000 });
    // A link of the live screen does not leave the editor, so it cannot lose the edit.
    const moves: string[] = [];
    page.on("request", (r) => { if (new URL(r.url()).pathname === "/tasks") moves.push(r.url()); });
    await liveFrame(page).getByRole("link", { name: "My tasks" }).click();
    await page.waitForTimeout(1_500);
    expect(moves).toEqual([]);
    await expect(page).toHaveURL(new RegExp(`/studio/build\\?pkg=${PKG}`));
    // The unsaved edit is of the draft, so the way to publish says to save first.
    await expect(page.getByRole("button", { name: "Publish changes" })).toBeDisabled();
    await tab(page, "Draft").click();
    await form.click();
    await expect(label).toHaveValue("Cat toys");
    await expect(page.getByText("Unsaved changes", { exact: true }).first()).toBeVisible();
  });

  test("another app starts on Draft, and a link to it asks about an edit that is not saved", async ({ page }) => {
    await open(page);
    await expect(tab(page, "Live v1")).toBeVisible({ timeout: 60_000 });
    const files = page.locator("aside[aria-label=Files]");
    await files.getByText("Settings", { exact: true }).click();
    await files.getByText("Toy", { exact: true }).click();
    const label = page.getByRole("textbox", { name: "Label of the toy object" });
    await label.fill("Cat toys");
    await label.press("Enter");
    await expect(page.getByText("Unsaved changes", { exact: true }).first()).toBeVisible();
    // The link asks. The answer is no, so the member stays, and the edit stays.
    let asked = "";
    page.once("dialog", (d) => { asked = d.message(); void d.dismiss(); });
    await page.evaluate((href) => {
      const a = document.createElement("a");
      a.href = href;
      document.body.append(a);
      a.click();
      a.remove();
    }, `/studio/build?pkg=${OTHER}`);
    expect(asked).toBe("You have unsaved changes. Leave this page and lose them?");
    await expect(page).toHaveURL(new RegExp(`pkg=${PKG}`));
    await expect(label).toHaveValue("Cat toys");
    await page.getByRole("button", { name: "Revert", exact: true }).click();
    await page.getByRole("button", { name: "Drop my changes" }).click();
    await expect(page.getByText("Unsaved changes", { exact: true })).toHaveCount(0);

    // Live is picked, and the address moves to the other app with no load of the page, as a link of the shell does.
    await page.getByRole("tab", { name: "App" }).click();
    await tab(page, "Live v1").click();
    await expect(page.locator("[data-app-view]")).toHaveAttribute("data-app-view", "live");
    await page.evaluate((href) => window.history.pushState(null, "", href), `/studio/build?pkg=${OTHER}`);
    await expect(page.getByText("The second app").first()).toBeVisible({ timeout: 60_000 });
    await expect(page.locator("[data-app-view]")).toHaveAttribute("data-app-view", "draft");
    await expect(page.locator("[data-live-pane]")).toHaveCount(0);
  });

  test("with nothing published, Live is off and the bar says so", async ({ page }) => {
    await open(page, { live: false });
    await expect(page.getByText("Not published yet")).toBeVisible({ timeout: 60_000 });
    const live = tab(page, "Live");
    await expect(live).toHaveAttribute("aria-disabled", "true");
    await live.click({ force: true });
    await expect(page.locator("[data-app-view]")).toHaveAttribute("data-app-view", "draft");
    await expect(page.getByRole("button", { name: "Publish changes" })).toHaveCount(0);
  });

  test("a draft that equals the live version offers no publish", async ({ page }) => {
    await open(page, { same: true });
    await expect(tab(page, "Live v1")).toBeVisible({ timeout: 60_000 });
    await expect(draftFrame(page).locator("[data-feed]").first()).toBeVisible({ timeout: 90_000 });
    await expect(page.getByRole("button", { name: "Publish changes" })).toHaveCount(0);
  });

  test("the switch fits a phone", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    // The one IDE on a phone needs the shell chat, which production holds on.
    await page.addInitScript(() => { for (const k of ["cc-shell-chat", "cc-shell-bar", "cc-shell-nav"]) localStorage.setItem(k, "1"); });
    await open(page);
    await tab(page, "Live v1").click();
    await expect(page.getByText("Live v1 · real data. What you do here is saved.")).toBeVisible({ timeout: 60_000 });
    const wide = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(wide).toBeLessThanOrEqual(390);
  });
});
