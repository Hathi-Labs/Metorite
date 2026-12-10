import { mkdirSync } from "node:fs";
import path from "node:path";

import { test, type Page } from "@playwright/test";

import { stubApi } from "./harness";

/**
 * The captures of the state of the app in the Studio IDE (task 6001, STU-RUN). It asserts nothing.
 * The API is stubbed, and each name is synthetic.
 *
 *     NEXT_PUBLIC_STUDIO_ONE_IDE=1 NEXT_PUBLIC_STUDIO_IDE_APP=1 NEXT_PUBLIC_STUDIO_CODE_SCREENS=1 \
 *     NEXT_PUBLIC_STUDIO_APP_FRAME=1 NEXT_PUBLIC_STUDIO_FILES=1 UX_OUT=/some/folder \
 *     npx playwright test e2e/visual/studio-run-state.visual.ts --project=visual
 */
const OUT = process.env.UX_OUT || "ux-shots/studio-run";
const PKG = "11111111-2222-3333-4444-555555555555";

const ADMIN = {
  authenticated: true, email: "admin@example.com", name: "Asha Rao", is_admin: true, features: ["studio", "build.apps", "chat"],
  permissions: [], capabilities: [], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

const CATS = `import { useEffect, useState } from "react";
import { Button, type Row, type StudioDataDoor } from "@cc/ui/blocks";

export default function Cats({ door }: { door: StudioDataDoor }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const load = () => door.read({ action: "object:feed.list" }).then(setRows, () => setRows([]));
  useEffect(() => { void load(); }, [door]);
  return (
    <div className="flex flex-col gap-3 p-3">
      <h2 className="text-base font-semibold">Feeds</h2>
      <ul className="flex flex-col gap-2">
        {(rows ?? []).map((r) => (
          <li key={String(r.id)} className="flex items-center gap-3 text-sm">
            <span className="w-24">{String(r.title)}</span>
            <span className="w-16 text-muted-foreground">{r.fed ? "Fed" : "Hungry"}</span>
            <Button size="sm" onClick={async () => { await door.run("object:feed.update", { id: r.id, data: { fed: true } }); await load(); }}>Fed</Button>
          </li>
        ))}
      </ul>
    </div>
  );
}
`;
const BROKEN = "export default function Cats() {\n  return <p>Cats</p>\n  const = 1;\n}\n";

const MANIFEST = {
  studio: 1, id: "reminds-me-how", name: "Reminds me how", purpose: "Feed the cat", icon: "Cat",
  objects: [{ name: "feed", label: "Feed", fields: [{ key: "title", type: "text", label: "Title", required: true }, { key: "fed", type: "checkbox", label: "Fed" }] }],
  actions: [{ id: "list_feeds", uses: "object:feed.list" }, { id: "edit", uses: "object:feed.update" }],
  views: [], pages: [],
};

/** The screen sits in a page of the app frame, as a code view (the picture of the owner). */
const FRAMED = {
  ...MANIFEST,
  views: [{ id: "cats", block: "code", screen: "Cats", title: "Cats" }],
  pages: [{ id: "home", title: "Home", cells: [{ view: "cats" }] }],
};
/** Two pages, so the frame keeps its rail and its own bar. */
const RAILED = {
  ...MANIFEST,
  views: [{ id: "cats", block: "code", screen: "Cats", title: "Cats" }, { id: "all", block: "table", object: "feed", title: "All feeds" }],
  pages: [{ id: "home", title: "Home", cells: [{ view: "cats" }] }, { id: "list", title: "All feeds", cells: [{ view: "all" }] }],
};

async function stub(page: Page, o: { files: Record<string, string>; liveVersion?: number | null; delayFilesMs?: number; manifest?: object }) {
  await page.addInitScript(() => localStorage.setItem("cc-sidebar-fold-hints", "99"));
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  const detail = { package: { name: "Reminds me how", access: "owner", live_version: o.liveVersion ?? null, manifest_hash: "m1", manifest: o.manifest ?? MANIFEST }, objects: [] };
  await page.route(`**/api/studio/packages/${PKG}`, (r) => r.fulfill({ json: detail }));
  await page.route(`**/api/studio/packages/${PKG}/connections*`, (r) => r.fulfill({ json: { connections: [] } }));
  await page.route(`**/api/studio/packages/${PKG}/revisions*`, (r) => r.fulfill({ json: { revisions: [], next_before: null } }));
  await page.route(`**/api/studio/packages/${PKG}/files*`, async (r) => {
    if (o.delayFilesMs) await new Promise((done) => setTimeout(done, o.delayFilesMs));
    await r.fulfill({ json: { files: o.files, draft_files_sha256: "f1", writable: true, refusal: null } });
  });
}

const shot = async (page: Page, name: string) => {
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, `${name}.png`) });
};

const open = async (page: Page) => {
  await page.goto(`/studio/build?pkg=${PKG}`);
  await page.locator("[data-one-ide]").waitFor({ timeout: 120_000 });
};

const light = (page: Page) => page.addInitScript(() => localStorage.setItem("theme", "light"));

/** Wait for the first row of the screen, press Fed on the second row, and wait. */
async function pressFed(page: Page) {
  const frame = page.frameLocator("[data-stage] iframe").first();
  await frame.getByText("Hungry").first().waitFor({ timeout: 90_000 });
  await frame.getByRole("button", { name: "Fed" }).nth(1).click();
  await page.waitForTimeout(800);
}

test.describe("the state of the app in the Studio IDE", () => {
  test.setTimeout(300_000);

  test("running, dark, 1440", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: { "screens/Cats.tsx": CATS } });
    await open(page);
    await pressFed(page);
    await shot(page, "running-dark-1440");
    await page.evaluate(() => document.documentElement.style.setProperty("--ui-scale", "0.875"));
    await page.waitForTimeout(800);
    await shot(page, "running-compact-1440");
    await page.evaluate(() => document.documentElement.style.removeProperty("--ui-scale"));
    await page.evaluate(() => document.documentElement.style.setProperty("--primary", "hsl(280 70% 55%)"));
    await page.waitForTimeout(800);
    await shot(page, "running-accent-1440");
    await page.evaluate(() => document.documentElement.style.removeProperty("--primary"));
    await page.getByRole("button", { name: "Reset", exact: true }).click();
    await page.waitForTimeout(800);
    await shot(page, "running-dark-1440-after-reset");
  });

  test("running, light, 1440, published", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "light" });
    await stub(page, { files: { "screens/Cats.tsx": CATS }, liveVersion: 1 });
    await light(page);
    await open(page);
    await pressFed(page);
    await shot(page, "running-light-1440-published");
  });

  test("updating, dark, 1440", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: { "screens/Cats.tsx": CATS }, delayFilesMs: 25_000 });
    await open(page);
    await page.waitForTimeout(3_000);
    await shot(page, "updating-dark-1440");
  });

  test("stopped, dark and light, 1440", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: { "screens/Cats.tsx": BROKEN } });
    await open(page);
    await page.getByText("The app stopped because").waitFor({ timeout: 90_000 });
    await page.waitForTimeout(1_000);
    await shot(page, "stopped-dark-1440");
    await page.emulateMedia({ colorScheme: "light" });
    await page.evaluate(() => { localStorage.setItem("theme", "light"); });
    await page.reload();
    await page.locator("[data-one-ide]").waitFor({ timeout: 120_000 });
    await page.getByText("The app stopped because").waitFor({ timeout: 90_000 });
    await page.waitForTimeout(1_000);
    await shot(page, "stopped-light-1440");
  });

  test("phone, 390: running, the menu, and stopped", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: { "screens/Cats.tsx": CATS }, liveVersion: 1 });
    await open(page);
    await pressFed(page);
    await shot(page, "running-dark-390");
    await page.getByRole("button", { name: /Reminds me how/ }).last().click().catch(() => {});
    await page.waitForTimeout(600);
    await shot(page, "running-dark-390-menu");
  });

  test("phone, 390: stopped", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: { "screens/Cats.tsx": BROKEN } });
    await open(page);
    await page.getByText("The app stopped because").waitFor({ timeout: 90_000 });
    await page.waitForTimeout(800);
    await shot(page, "stopped-dark-390");
  });
});

test.describe("before and after: the same surfaces (compare)", () => {
  test.setTimeout(300_000);
  const waitRows = async (page: Page) => {
    await page.frameLocator("[data-stage] iframe").first().getByText("Hungry").first().waitFor({ timeout: 90_000 });
    await page.waitForTimeout(1_000);
  };

  test("compare: a screen on its own, dark", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: { "screens/Cats.tsx": CATS } });
    await open(page);
    await waitRows(page);
    await shot(page, "compare-screen-dark-1440");
  });

  test("compare: the screen in the app frame, dark and light", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: { "screens/Cats.tsx": CATS }, manifest: FRAMED });
    await open(page);
    await waitRows(page);
    await shot(page, "compare-framed-dark-1440");
    await page.emulateMedia({ colorScheme: "light" });
    await page.evaluate(() => { localStorage.setItem("theme", "light"); });
    await page.reload();
    await page.locator("[data-one-ide]").waitFor({ timeout: 120_000 });
    await waitRows(page);
    await shot(page, "compare-framed-light-1440");
  });

  test("compare: an app with a rail, dark", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: { "screens/Cats.tsx": CATS }, manifest: RAILED });
    await open(page);
    await waitRows(page);
    await shot(page, "compare-rail-dark-1440");
  });
});
