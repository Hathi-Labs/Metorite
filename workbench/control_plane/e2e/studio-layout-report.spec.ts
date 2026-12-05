import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { stubApi } from "./visual/harness";

/**
 * The layout report on the preview route (STU-LOOK-4b-2, task 5152, `studio_layouts.md` §11.6).
 * LOOK-4b-3 (task 5161): the probe opens each width a second time with no rows. The report then
 * holds the empty state of each view, and `check_look` measures check 6.
 *
 * `?layout_report=1` on the app page makes the browser build the report at 390 px and at desktop
 * width. The fixture app opens on a table at desktop width, so `check_look` must fail check 2 ("first thing to
 * read is a sentence or a number"). The Python model parses the report and runs the check. No API
 * call carries the report (that is LOOK-4c). The API is stubbed, so no seeded package is needed.
 *
 * The app frame is behind `NEXT_PUBLIC_STUDIO_APP_FRAME`, a build-time flag. The dev server of this
 * run must start with it set to 1, and this spec skips without it.
 */
const FRAME_ON = process.env.NEXT_PUBLIC_STUDIO_APP_FRAME === "1";
// A viewer: the owner cards of the app page (connect, install terms) stay out of the first page.
const PKG = "11111111-2222-3333-4444-555555555555";
const ROOT = path.resolve(__dirname, "..", "..", "..");

const ADMIN = {
  authenticated: true, email: "admin@example.com", name: "Asha Rao", is_admin: true, features: ["studio"],
  permissions: [], capabilities: [], roles: ["owner"],
  organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

const FIELDS = ["site", "inspector", "area", "status"];
const MANIFEST = {
  studio: 1, id: "visits", name: "Visits", purpose: "Track the visits",
  objects: [{ name: "visit" }],
  actions: [{ id: "list_visits", uses: "object:visit.list" }],
  views: [{ id: "all", block: "table", object: "visit" }],
  pages: [{ id: "home", title: "Visits", cells: [{ view: "all" }] }],
  nav: [{ title: "Work", rows: [{ page: "home", icon: "Home" }] }],
};
const PACKAGE = {
  package: { name: "Visits", access: "viewer", manifest: MANIFEST, manifest_hash: "m1", live_version: null },
  objects: [{
    id: "o1", name: "visit", label: "Visit",
    fields: FIELDS.map((key) => ({ key, type: "text", label: key, required: false, many: false, options: null, to: null, hot: false })),
  }],
};
const RECORDS = {
  records: [1, 2, 3].map((n) => ({
    id: `r${n}`,
    data: Object.fromEntries(FIELDS.map((k) => [k, `${k} value of the visit number ${n}, held in a cell`])),
  })),
  total: 3,
};

async function open(page: Page): Promise<void> {
  await stubApi(page, {
    "auth/me": ADMIN,
    health: { gateway: "up" },
    [`studio/packages/${PKG}`]: PACKAGE,
    [`studio/apps/${PKG}/actions/list_visits`]: RECORDS,
  }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
}

test.describe("the layout report of a Studio app", () => {
  test.skip(!FRAME_ON, "NEXT_PUBLIC_STUDIO_APP_FRAME is not 1 in this run");

  test("a wide table gives a report that parses and fails check 2", async ({ page }) => {
    test.setTimeout(120_000);
    const requests: string[] = [];
    page.on("request", (r) => requests.push(`${r.method()} ${new URL(r.url()).pathname}`));
    await open(page);
    await page.goto(`/studio/package-preview?pkg=${PKG}&layout_report=1`);
    await page.waitForFunction(
      () => "__studioLayoutReport" in window || "__studioLayoutReportError" in window, undefined, { timeout: 90_000 },
    );
    const error = await page.evaluate(() => (window as unknown as { __studioLayoutReportError?: string }).__studioLayoutReportError);
    expect(error).toBeUndefined();
    const report = await page.evaluate(() => (window as unknown as { __studioLayoutReport: unknown }).__studioLayoutReport);

    const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "look4b2-")), "report.json");
    fs.writeFileSync(file, JSON.stringify({ report, manifest: MANIFEST }));
    const code = [
      "import json, sys",
      "from acb_common.studio_look import LayoutReport, check_look",
      "d = json.load(open(sys.argv[1], encoding='utf-8'))",
      "r = LayoutReport.model_validate(d['report'])",
      "v = check_look(d['manifest'], r)",
      "six = next(c for c in v.checks if c.n == 6)",
      "print(json.dumps({'failed': v.failed, 'probed': [r.mobile_390.empty_states_probed, r.desktop.empty_states_probed],"
        + " 'first': [r.mobile_390.first_element.kind, r.desktop.first_element.kind],"
        + " 'empty': [[e.view_id for e in r.mobile_390.empty_states], [e.view_id for e in r.desktop.empty_states]],"
        + " 'six': six.status}))",
    ].join("\n");
    const out = execFileSync("uv", ["run", "python", "-c", code, file], { cwd: ROOT, encoding: "utf-8", timeout: 90_000 });
    const got = JSON.parse(out.trim().split("\n").pop() as string) as {
      failed: number[]; probed: boolean[]; first: string[]; empty: string[][]; six: string;
    };
    // At desktop width the grid is a table. At 390 px it stacks, and the first text is the note of a viewer.
    expect(got.first[1]).toBe("table");
    expect(got.failed).toContain(2);
    // The empty pass opened the empty state of the one view at each width, so check 6 is measured.
    expect(got.probed).toEqual([true, true]);
    expect(got.empty).toEqual([["all"], ["all"]]);
    expect(got.six).not.toBe("not_measured");
    // The page at the top of the window has no probe mark: only the hidden frame drew the empty pass.
    await expect(page.locator("[data-probe-view]")).toHaveCount(0);
    // The report goes nowhere (LOOK-4c): no API call names a layout report.
    expect(requests.filter((r) => /\/api\/.*layout/i.test(r))).toEqual([]);
  });

  test("with no probe key the page sets no report", async ({ page }) => {
    await open(page);
    await page.goto(`/studio/package-preview?pkg=${PKG}`);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Visits", { timeout: 30_000 });
    await page.waitForTimeout(1500);
    expect(await page.evaluate(() => "__studioLayoutReport" in window)).toBe(false);
  });
});
