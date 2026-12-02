import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * The Files branch of the Studio IDE (G8c, `ai_studio_rows/G8.md`).
 *
 * The API is stubbed (`e2e/visual/harness.ts`), so no seeded package is needed. The spec asserts the
 * page and not Monaco: the editor loads from a CDN, and the spec must not need the network.
 *
 * The branch is dark behind `NEXT_PUBLIC_STUDIO_FILES`, a build-time flag. The dev server of this run
 * must start with `NEXT_PUBLIC_STUDIO_FILES=1` for the branch specs. Without it, the spec skips them
 * and runs the one flag-off proof: no Files tab, no Files branch and no read of the files.
 */
const FILES_ON = process.env.NEXT_PUBLIC_STUDIO_FILES === "1";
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

const PACKAGE = {
  package: {
    name: "Shop floor",
    access: "owner",
    manifest: { studio: 1, id: "shop-floor", name: "Shop floor", purpose: "Track the floor", objects: [] },
    manifest_hash: "m1",
    live_version: null,
  },
  objects: [],
};

interface FilesBody { files: Record<string, string>; draft_files_sha256: string | null; writable: boolean; refusal: string | null }

const FILES: FilesBody = {
  files: { "screens/App.tsx": "export default function App() { return null; }", "lib/util.ts": "export const one = 1;" },
  draft_files_sha256: "f1",
  writable: true,
  refusal: null,
};

/** Stub the page. `put` answers a PUT of the files, and `puts` collects each one. */
async function open(page: Page, files: FilesBody, put?: (n: number) => { status: number; body: unknown }) {
  const puts: { url: string; body: string }[] = [];
  await stubApi(page, {
    "auth/me": ADMIN,
    health: { gateway: "up" },
    [`studio/packages/${PKG}/files`]: files,
    [`studio/packages/${PKG}`]: PACKAGE,
  }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  await page.route(`**/api/studio/packages/${PKG}/files*`, async (route) => {
    const req = route.request();
    if (req.method() === "PUT") {
      puts.push({ url: req.url(), body: req.postData() ?? "" });
      const r = put ? put(puts.length) : { status: 200, body: { ...files, files: JSON.parse(req.postData() ?? "{}"), draft_files_sha256: "f2" } };
      return route.fulfill({ status: r.status, json: r.body as object });
    }
    return route.fulfill({ json: files });
  });
  await page.goto(`/studio/build?pkg=${PKG}`);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Shop floor", { timeout: 30_000 });
  return puts;
}

const explorer = (page: Page) => page.getByRole("complementary", { name: "Explorer" });

test.describe("the Files branch of the Studio IDE, flag off", () => {
  test.skip(FILES_ON, "NEXT_PUBLIC_STUDIO_FILES is 1 in this run");
  test.use({ viewport: { width: 1440, height: 900 } });

  test("a draft with files shows no Files tab, no Files branch and makes no read of the files", async ({ page }) => {
    const reads: string[] = [];
    page.on("request", (r) => { if (r.method() === "GET" && r.url().includes(`/studio/packages/${PKG}/files`)) reads.push(r.url()); });
    await open(page, FILES);
    await expect(explorer(page).getByRole("button", { name: "Data", exact: true })).toBeVisible();
    await expect(explorer(page).getByRole("button", { name: /^Files\b/ })).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Files" })).toHaveCount(0);
    expect(reads).toEqual([]);
  });
});

test.describe("the Files branch of the Studio IDE", () => {
  test.skip(!FILES_ON, "NEXT_PUBLIC_STUDIO_FILES is not 1 in this run");

  test.describe("at 1440 px", () => {
    test.use({ viewport: { width: 1440, height: 900 } });

    test("a member with the right adds a file, and Save sends based_on and the whole map", async ({ page }) => {
      const puts = await open(page, FILES);
      const tree = explorer(page);
      await expect(tree.getByRole("button", { name: /^Files\b/ })).toBeVisible();
      await expect(page.getByRole("tab", { name: "Files" })).toBeVisible();
      await tree.getByRole("button", { name: "screens/App.tsx", exact: true }).click();
      await expect(page.locator("[data-file-path]")).toHaveText("screens/App.tsx");

      await page.getByRole("button", { name: "Add file" }).click();
      const path = page.getByLabel("Path of the new file");
      await path.fill("screens/Scan.js");
      await page.getByRole("button", { name: "Add", exact: true }).click();
      await expect(page.locator("[data-files-notice]")).toHaveText("Each file is a .ts or a .tsx file with a name.");
      await path.fill("screens/Scan.tsx");
      await page.getByRole("button", { name: "Add", exact: true }).click();
      await expect(tree.getByRole("button", { name: "screens/Scan.tsx", exact: true })).toBeVisible();
      await expect(page.getByText("Unsaved changes")).toBeVisible();

      await page.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.locator("[data-files-notice]")).toHaveText("Saved 3 files.");
      expect(puts).toHaveLength(1);
      expect(new URL(puts[0].url).searchParams.get("based_on")).toBe("f1");
      expect(Object.keys(JSON.parse(puts[0].body)).sort()).toEqual(["lib/util.ts", "screens/App.tsx", "screens/Scan.tsx"]);
    });

    test("a delete asks first, and a 409 loads the newer files and says so", async ({ page }) => {
      await open(page, FILES, () => ({ status: 409, body: { detail: { code: "draft_changed", message: "x" } } }));
      await explorer(page).getByRole("button", { name: "lib/util.ts", exact: true }).click();
      await page.getByRole("button", { name: "Delete", exact: true }).click();
      const dialog = page.getByRole("dialog");
      await expect(dialog).toContainText("Delete this file?");
      await dialog.getByRole("button", { name: "Delete", exact: true }).click();
      await expect(explorer(page).getByRole("button", { name: "lib/util.ts", exact: true })).toHaveCount(0);
      await page.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.locator("[data-files-notice]")).toContainText("The files changed after you opened them");
      await expect(explorer(page).getByRole("button", { name: "lib/util.ts", exact: true })).toBeVisible();
    });

    test("with no right the files are read only, and Clear all still works", async ({ page }) => {
      const puts = await open(page, { ...FILES, writable: false, refusal: "code_off" });
      await explorer(page).getByRole("button", { name: "screens/App.tsx", exact: true }).click();
      await expect(page.locator("[data-files-readonly]")).toContainText("You have no code right, so ask an admin to turn code on for your group.");
      await expect(page.getByRole("button", { name: "Add file" })).toBeDisabled();
      await expect(page.getByRole("button", { name: "Delete", exact: true })).toBeDisabled();
      const clear = page.getByRole("button", { name: "Clear all" });
      await expect(clear).toBeEnabled();
      await clear.click();
      await page.getByRole("dialog").getByRole("button", { name: "Clear all files" }).click();
      await expect.poll(() => puts.length).toBe(1);
      expect(puts[0].body).toBe("{}");
      expect(new URL(puts[0].url).searchParams.get("based_on")).toBe("f1");
    });

    test("with no files and no right the branch and the tab stay out of sight", async ({ page }) => {
      await open(page, { files: {}, draft_files_sha256: null, writable: false, refusal: "code_off" });
      await expect(explorer(page).getByRole("button", { name: "Data", exact: true })).toBeVisible();
      await expect(explorer(page).getByRole("button", { name: /^Files\b/ })).toHaveCount(0);
      await expect(page.getByRole("tab", { name: "Files" })).toHaveCount(0);
    });
  });

  test.describe("at 390 px", () => {
    test.use({ viewport: { width: 390, height: 844 } });

    test("the Files branch is in the Explorer section, and a file opens in the Editor section", async ({ page }) => {
      await open(page, FILES);
      await page.getByRole("tab", { name: "Explorer" }).click();
      await page.getByRole("button", { name: "screens/App.tsx", exact: true }).click();
      await expect(page.locator("[data-file-path]")).toHaveText("screens/App.tsx");
      const bar = page.getByRole("button", { name: "Save", exact: true });
      await expect(bar).toBeVisible();
      const box = await bar.boundingBox();
      expect(box && box.x + box.width).toBeLessThanOrEqual(390);
    });
  });
});
