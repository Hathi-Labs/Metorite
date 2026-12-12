import { expect, test, type Page, type Request } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * The app of the Studio IDE always runs, and its test data works (task 6001, owner change of 2026-12-10).
 *
 * The owner's own picture: "Reminds me how", an app with one code screen that lists feeds and has a "Fed" button.
 * The member presses "Fed". The row changes, nothing goes over the network, and Reset brings the row back. A send
 * stays refused with "Not sent. This is the test view."
 *
 * The API is stubbed (`e2e/visual/harness.ts`). Start the dev server with the flags of production, after `npm run build:screen`:
 *
 *     NEXT_PUBLIC_STUDIO_ONE_IDE=1 NEXT_PUBLIC_STUDIO_IDE_APP=1 NEXT_PUBLIC_STUDIO_CODE_SCREENS=1 \
 *     NEXT_PUBLIC_STUDIO_APP_FRAME=1 NEXT_PUBLIC_STUDIO_FILES=1 NEXT_PUBLIC_SHELL_NAV=1 npx playwright test e2e/studio-run-test-data.spec.ts
 *
 * NEXT_PUBLIC_SHELL_NAV makes the page read the shell fact, so the code-first cases are real. Without the Studio flags the spec skips, so a default run stays green.
 */
const ON = process.env.NEXT_PUBLIC_STUDIO_ONE_IDE === "1" && process.env.NEXT_PUBLIC_STUDIO_IDE_APP === "1"
  && process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS === "1" && process.env.NEXT_PUBLIC_STUDIO_FILES === "1";
const PKG = "11111111-2222-3333-4444-555555555555";

const ADMIN = {
  authenticated: true, email: "admin@example.com", name: "Asha Rao", is_admin: true, features: ["studio", "build.apps", "chat"],
  permissions: [], capabilities: [], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

const CATS = `import { useEffect, useState } from "react";
import { Button, type Row, type StudioDataDoor } from "@cc/ui/blocks";

export default function Cats({ door }: { door: StudioDataDoor }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [note, setNote] = useState("");
  const load = () => door.read({ action: "object:feed.list" }).then(setRows, () => setRows([]));
  useEffect(() => { void load(); }, [door]);
  return (
    <div className="flex flex-col gap-3 p-3">
      <h2 className="text-base font-semibold">Feeds</h2>
      <ul className="flex flex-col gap-2">
        {(rows ?? []).map((r) => (
          <li key={String(r.id)} data-feed={String(r.id)} className="flex items-center gap-3 text-sm">
            <span>{String(r.title)}</span>
            <span data-state>{r.fed ? "Fed" : "Hungry"}</span>
            <Button size="sm" onClick={async () => { await door.run("object:feed.update", { id: r.id, data: { fed: true } }); await load(); }}>Fed</Button>
          </li>
        ))}
      </ul>
      <Button size="sm" variant="secondary" onClick={async () => { const a = await door.run("remind", {}); setNote(String(a.message ?? "")); }}>
        Send reminder
      </Button>
      <p role="status" data-note className="text-sm">{note}</p>
    </div>
  );
}
`;

const OBJECT = {
  name: "feed", label: "Feed",
  fields: [{ key: "title", type: "text", label: "Title", required: true }, { key: "fed", type: "checkbox", label: "Fed" }],
};
const ACTIONS = [
  { id: "list_feeds", uses: "object:feed.list" }, { id: "peek", uses: "object:feed.get" }, { id: "add", uses: "object:feed.create" },
  { id: "edit", uses: "object:feed.update" }, { id: "drop", uses: "object:feed.delete" }, { id: "remind", uses: "workflow:remind" },
];

/** Screen only: the one real page is the screen. */
const SCREEN_ONLY = { studio: 1, id: "reminds-me-how", name: "Reminds me how", purpose: "Feed the cat", objects: [OBJECT], actions: ACTIONS, views: [], pages: [] };
/** The screen sits in a page of the app frame, as a code view. "App" is then the one real choice. */
const FRAMED = {
  ...SCREEN_ONLY,
  views: [{ id: "cats", block: "code", screen: "Cats", title: "Cats" }],
  pages: [{ id: "home", title: "Home", cells: [{ view: "cats" }] }],
};

/**
 * `codeFirst` answers the shell read of an org on STUDIO_CODE_FIRST_ORGS. Then the dispatcher vets each action,
 * the door reshapes a write body, and the frame reports its first paint. Production holds that fact, so both run.
 */
async function open(page: Page, manifest: object, liveVersion: number | null = null, codeFirst = false, screenCode = CATS) {
  const seen: { method: string; path: string }[] = [];
  page.on("request", (r: Request) => {
    const p = new URL(r.url()).pathname;
    if (p.startsWith("/api/")) seen.push({ method: r.method(), path: p.replace(/^\/api\//, "") });
  });
  await page.addInitScript(() => localStorage.setItem("cc-sidebar-fold-hints", "99"));
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  // After stubApi: the last route that matches wins in Playwright, so this one answers the shell read.
  await page.route("**/api/auth/me/shell", (r) =>
    r.fulfill({ json: { preset: null, answered: "skipped", pins: null, known: null, cardOrder: null, newOrder: null, studio_code_first: codeFirst } }));
  const detail = { package: { name: "Reminds me how", access: "owner", live_version: liveVersion, manifest_hash: "m1", manifest }, objects: [] };
  await page.route(`**/api/studio/packages/${PKG}`, (r) => r.fulfill({ json: detail }));
  await page.route(`**/api/studio/packages/${PKG}/connections*`, (r) => r.fulfill({ json: { connections: [] } }));
  await page.route(`**/api/studio/packages/${PKG}/revisions*`, (r) => r.fulfill({ json: { revisions: [], next_before: null } }));
  await page.route(`**/api/studio/packages/${PKG}/files*`, (r) =>
    r.fulfill({ json: { files: { "screens/Cats.tsx": screenCode }, draft_files_sha256: "f1", writable: true, refusal: null } }));
  await page.goto(`/studio/build?pkg=${PKG}`);
  await page.locator("[data-one-ide]").waitFor({ timeout: 120_000 });
  return seen;
}

/** The one frame of the screen, with its own text. */
const screen = (page: Page) => page.frameLocator("[data-stage] iframe").first();

const CASES = [
  ["a screen on its own", SCREEN_ONLY, false], ["a screen in a page of the app frame", FRAMED, false],
  ["a screen on its own, code first", SCREEN_ONLY, true], ["a screen in a page of the app frame, code first", FRAMED, true],
] as const;

for (const [label, manifest, codeFirst] of CASES) {
  test.describe(`the test data of ${label}`, () => {
    test.skip(!ON, "Set the Studio flags of production (see the header of this file).");
    test.describe.configure({ timeout: 180_000 });
    test.use({ viewport: { width: 1440, height: 900 } });

    test("Fed changes the row, nothing goes over the network, and Reset brings it back", async ({ page }) => {
      const seen = await open(page, manifest, null, codeFirst);
      const cats = screen(page);
      const row = cats.locator('[data-feed="s2"]');
      await expect(row.locator("[data-state]")).toHaveText("Hungry", { timeout: 90_000 });

      // The bar says that the app runs. It has no Run button, and no "No tests yet".
      await expect(page.locator("[data-run-state]")).toHaveAttribute("data-run-state", "running", { timeout: 30_000 });
      await expect(page.getByRole("button", { name: "Run", exact: true })).toHaveCount(0);
      await expect(page.getByText("No tests yet")).toHaveCount(0);
      // The name shows once, and the Screen select is gone: one real choice.
      await expect(page.getByRole("heading", { name: "Reminds me how" })).toHaveCount(1);
      await expect(page.getByRole("button", { name: /^Screen/ })).toHaveCount(0);
      await expect(page.getByText("Draft · test data. Try anything, nothing is saved.")).toBeVisible();

      const before = seen.length;
      await row.getByRole("button", { name: "Fed" }).click();
      await expect(row.locator("[data-state]")).toHaveText("Fed");
      // Seven more presses on other rows: the frame has no cap of five asks.
      for (const id of ["s1", "s3", "s4", "s5"]) await cats.locator(`[data-feed="${id}"]`).getByRole("button", { name: "Fed" }).click();
      await expect(cats.locator('[data-state]:text("Hungry")')).toHaveCount(0);

      // A send stays refused, in plain words.
      await cats.getByRole("button", { name: "Send reminder" }).click();
      await expect(cats.locator("[data-note]")).toHaveText("Not sent. This is the test view.");

      // Nothing went out: no write, and no read of a record.
      const sent = seen.slice(before);
      expect(sent.filter((s) => s.method !== "GET"), JSON.stringify(sent)).toEqual([]);
      expect(sent.filter((s) => /feed|records|objects/.test(s.path)), JSON.stringify(sent)).toEqual([]);

      await page.getByRole("button", { name: "Reset", exact: true }).click();
      await expect(screen(page).locator('[data-feed="s2"] [data-state]')).toHaveText("Hungry", { timeout: 30_000 });
    });
  });
}

test.describe("the bar of a published app", () => {
  test.skip(!ON, "Set the Studio flags of production (see the header of this file).");
  test.describe.configure({ timeout: 180_000 });
  test.use({ viewport: { width: 1440, height: 900 } });

  test("names the version once, in the Draft / Live switch, and offers the live app only in Live", async ({ page }) => {
    await open(page, SCREEN_ONLY, 1);
    await expect(page.getByText("Live v1")).toHaveCount(1);
    await expect(page.getByRole("tab", { name: "Draft" })).toHaveAttribute("aria-selected", "true");
    // The whole story of the switch is in `studio-draft-live.spec.ts`.
    await expect(page.getByRole("link", { name: "Open the live app" })).toHaveCount(0);
  });
});

/** The owner's STL viewer: the screen draws nothing until a library has loaded, then a canvas. */
const LATE_CANVAS = `import { useEffect, useState } from "react";
export default function Viewer() {
  const [ready, setReady] = useState(false);
  useEffect(() => { const t = setTimeout(() => setReady(true), 3000); return () => clearTimeout(t); }, []);
  return <div>{ready ? <canvas width={400} height={300} data-canvas /> : null}</div>;
}
`;
const EMPTY = "export default function Empty() { return <div />; }\n";

test.describe("a screen that draws late, or never (task 6001)", () => {
  test.skip(!ON, "Set the Studio flags of production (see the header of this file).");
  test.describe.configure({ timeout: 180_000 });
  test.use({ viewport: { width: 1440, height: 900 } });

  test("a canvas that comes after 3 seconds keeps Running and shows no empty line", async ({ page }) => {
    await open(page, SCREEN_ONLY, null, true, LATE_CANVAS);
    await expect(page.locator("[data-run-state]")).toHaveAttribute("data-run-state", "running", { timeout: 60_000 });
    await expect(screen(page).locator("[data-canvas]")).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(8_000);
    await expect(page.locator("[data-run-empty]")).toHaveCount(0);
    await expect(page.locator("[data-run-state]")).toHaveAttribute("data-run-state", "running");
  });

  test("a screen that draws nothing stays Running, and after about 6 seconds a quiet line says so", async ({ page }) => {
    await open(page, SCREEN_ONLY, null, true, EMPTY);
    await expect(page.locator("[data-run-state]")).toHaveAttribute("data-run-state", "running", { timeout: 60_000 });
    await expect(page.locator("[data-run-empty]")).toHaveText("The screen is empty. Ask Mira to look at it.", { timeout: 30_000 });
    await expect(page.locator("[data-run-state]")).toHaveAttribute("data-run-state", "running");
    await expect(page.locator("[data-run-stopped]")).toHaveCount(0);
  });
});
