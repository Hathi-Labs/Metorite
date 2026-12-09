import { mkdirSync } from "node:fs";
import path from "node:path";

import { test, type Page } from "@playwright/test";

import { stubApi } from "./harness";

/**
 * The captures of the new Studio IDE shape (STU-CF-R2, task 5548). It asserts nothing. The API is
 * stubbed, and each name is synthetic.
 *
 * Start it with the flags of the shape and of the shell dock, after `npm run build:screen`:
 *
 *     NEXT_PUBLIC_STUDIO_ONE_IDE=1 NEXT_PUBLIC_STUDIO_FILES=1 NEXT_PUBLIC_STUDIO_IDE_APP=1 \
 *     NEXT_PUBLIC_STUDIO_CODE_SCREENS=1 NEXT_PUBLIC_STUDIO_APP_FRAME=1 \
 *     NEXT_PUBLIC_SHELL_CHAT=1 NEXT_PUBLIC_SHELL_BAR=1 NEXT_PUBLIC_SHELL_NAV=1 \
 *     UX_OUT=/some/folder npx playwright test e2e/visual/studio-ide-shape.visual.ts --project=visual
 */
const OUT = process.env.UX_OUT || "ux-shots/studio-ide";
const PKG = "11111111-2222-3333-4444-555555555555";
const NEW_PKG = "22222222-3333-4444-5555-666666666666";

const ADMIN = {
  authenticated: true, email: "admin@example.com", name: "Asha Rao", is_admin: true, features: ["studio", "build.apps", "chat"],
  permissions: [], capabilities: [], roles: ["owner"], organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

const CALCULATOR = `import { useState } from "react";
import { Button } from "@cc/ui/blocks";

import MaterialPicker from "../components/MaterialPicker";
import { cost } from "../lib/volume";

export default function Calculator() {
  const [volume, setVolume] = useState(24);
  const [material, setMaterial] = useState("PLA");
  return (
    <div className="flex flex-col gap-4 p-2 text-foreground">
      <h2 className="text-base font-semibold">Print cost</h2>
      <label className="flex flex-col gap-1 text-sm">
        Part volume (cm3)
        <input className="rounded-md border border-border bg-background px-2 py-1" type="number" value={volume}
          onChange={(e) => setVolume(Number(e.target.value))} />
      </label>
      <MaterialPicker value={material} onChange={setMaterial} />
      <div className="rounded-lg border border-border bg-background p-3">
        <p className="text-xs text-muted-foreground">Estimated cost</p>
        <p className="text-2xl font-semibold">Rs {cost(volume, material)}</p>
      </div>
      <Button size="sm">Save quote</Button>
    </div>
  );
}
`;

const PICKER = `export default function MaterialPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="flex gap-2" aria-label="Material">
      {["PLA", "PETG", "Resin"].map((m) => (
        <button key={m} type="button" onClick={() => onChange(m)}
          className={"rounded-full border px-3 py-1 text-sm " + (m === value ? "border-primary text-primary" : "border-border")}>
          {m}
        </button>
      ))}
    </div>
  );
}
`;

const VOLUME = `const RATE: Record<string, number> = { PLA: 6, PETG: 8, Resin: 14 };
export function cost(volume: number, material: string): number {
  return Math.round(volume * (RATE[material] ?? 6));
}
`;

const FILES_BEFORE = {
  "screens/Calculator.tsx": CALCULATOR,
  "components/MaterialPicker.tsx": PICKER,
  "lib/volume.ts": VOLUME,
};
const FILES_AFTER = {
  ...FILES_BEFORE,
  "lib/volume.ts": `${VOLUME}export const SUPPORT_FACTOR = 1.1;\n`,
  "data/materials.ts": "export const MATERIALS = [\"PLA\", \"PETG\", \"Resin\"];\n",
  "tests/volume.test.ts": "export const checks = 1;\n",
};

const PACKAGE = {
  package: {
    name: "Print cost calculator", access: "owner", live_version: null, manifest_hash: "m1",
    manifest: {
      studio: 1, id: "print-cost", name: "Print cost calculator", purpose: "Estimate the cost of a print", icon: "Calculator",
      objects: [{ name: "quote", label: "Quote", fields: [{ key: "title", type: "text", label: "Title", required: true }] }],
      actions: [{ id: "list_quotes", uses: "object:quote.list" }], views: [], workflows: [],
    },
  },
  objects: [],
};

const EMPTY = {
  package: {
    name: "Loan tracker", access: "owner", live_version: null, manifest_hash: "n1",
    manifest: { studio: 1, id: "loan-tracker", name: "Loan tracker", purpose: "Track tool loans", objects: [], actions: [], views: [], workflows: [] },
  },
  objects: [],
};

const REVISIONS = {
  revisions: [3, 2, 1].map((seq) => ({
    seq, author: "Asha Rao", author_kind: seq === 1 ? "member" : "agent", message: null, restores: null,
    created_at: new Date(Date.now() - (4 - seq) * 3_600_000).toISOString(),
  })),
  next_before: null,
};

/** The files grow while a chat run is live, as a turn of Mira would make them. */
async function stub(page: Page, state: { files: Record<string, string>; sha: string }) {
  // The one-time hint of a folded sidebar would cover the bar in each capture.
  await page.addInitScript(() => localStorage.setItem("cc-sidebar-fold-hints", "99"));
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  for (const [id, body] of [[PKG, PACKAGE], [NEW_PKG, EMPTY]] as const) {
    await page.route(`**/api/studio/packages/${id}`, (r) => r.fulfill({ json: body }));
    await page.route(`**/api/studio/packages/${id}/connections*`, (r) => r.fulfill({ json: { connections: [] } }));
    await page.route(`**/api/studio/packages/${id}/revisions*`, (r) => r.fulfill({ json: id === PKG ? REVISIONS : { revisions: [] } }));
    await page.route(`**/api/studio/packages/${id}/files*`, (r) =>
      r.fulfill({ json: { files: id === PKG ? state.files : {}, draft_files_sha256: id === PKG ? state.sha : null, writable: true, refusal: null } }));
  }
}

const shot = async (page: Page, name: string) => {
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, `${name}.png`) });
};

const open = async (page: Page, pkg: string) => {
  await page.goto(`/studio/build?pkg=${pkg}`);
  await page.locator("[data-one-ide]").waitFor({ timeout: 120_000 });
};

/** The member's own choice of light mode. Set it before the first load: the system setting does not count. */
const light = (page: Page) => page.addInitScript(() => localStorage.setItem("theme", "light"));

test.describe("the Studio IDE shape", () => {
  test.setTimeout(300_000);

  test("desktop: an app with files", async ({ page }) => {
    const state = { files: FILES_BEFORE as Record<string, string>, sha: "f1" };
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, state);
    // A slow answer of the chat keeps one run live, so the files can change under it.
    await page.route("**/api/agent/chat", async (r) => {
      state.files = FILES_AFTER;
      state.sha = "f2";
      await new Promise((done) => setTimeout(done, 6_000));
      await r.fulfill({ status: 200, contentType: "text/event-stream", body: "data: [DONE]\n\n" });
    });
    await open(page, PKG);
    await page.getByText("Compiled").waitFor({ timeout: 90_000 }).catch(() => {});
    await page.waitForTimeout(3_000);
    await shot(page, "ide-dark-1440-before-turn");

    const composer = page.locator("textarea").last();
    await composer.fill("Add a support factor and a test");
    await composer.press("Enter");
    await page.waitForTimeout(12_000);
    await shot(page, "ide-dark-1440");

    await page.evaluate(() => document.documentElement.style.setProperty("--ui-scale", "0.875"));
    await page.waitForTimeout(800);
    await shot(page, "ide-compact-1440");
    await page.evaluate(() => document.documentElement.style.removeProperty("--ui-scale"));
    await page.evaluate(() => document.documentElement.style.setProperty("--primary", "hsl(280 70% 55%)"));
    await page.waitForTimeout(800);
    await shot(page, "ide-accent-1440");
    await page.evaluate(() => document.documentElement.style.removeProperty("--primary"));

    await page.getByRole("button", { name: "Phone", exact: true }).click();
    await page.waitForTimeout(2_500);
    await shot(page, "ide-dark-1440-phone-device");
    await page.getByRole("button", { name: "Desktop", exact: true }).click();
    await page.waitForTimeout(2_500);

    await page.getByRole("button", { name: "Select a part of the app" }).click();
    const stage = page.locator("[data-select-layer]");
    await stage.click({ position: { x: 200, y: 120 } });
    await page.waitForTimeout(1_500);
    await shot(page, "ide-dark-1440-selected");

    await page.locator("[data-files-pane]").getByText("volume.ts", { exact: true }).click();
    await page.waitForTimeout(6_000);
    await shot(page, "ide-dark-1440-file");
    await page.locator("[data-files-pane]").getByText("Settings", { exact: true }).click();
    await page.locator("[data-files-pane]").getByText("app.json", { exact: true }).click();
    await page.waitForTimeout(4_000);
    await shot(page, "ide-dark-1440-settings-appjson");

    await page.getByRole("button", { name: /^History/ }).click();
    await page.waitForTimeout(1_500);
    await shot(page, "ide-dark-1440-history");
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Share", exact: true }).click();
    await page.waitForTimeout(1_500);
    await shot(page, "ide-dark-1440-share");
  });

  test("desktop light: an app with files", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "light" });
    await stub(page, { files: FILES_AFTER, sha: "f2" });
    await light(page);
    await open(page, PKG);
    await page.getByText("Compiled").waitFor({ timeout: 90_000 }).catch(() => {});
    await page.waitForTimeout(3_000);
    await shot(page, "ide-light-1440");
  });

  test("desktop: the new-app start", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: {}, sha: "f0" });
    await open(page, NEW_PKG);
    await page.waitForTimeout(5_000);
    await shot(page, "new-dark-1440");
  });

  test("desktop light: the new-app start", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "light" });
    await stub(page, { files: {}, sha: "f0" });
    await light(page);
    await open(page, NEW_PKG);
    await page.waitForTimeout(4_000);
    await shot(page, "new-light-1440");
  });

  test("desktop: the files are on the way, then fail", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: {}, sha: "f0" });
    let fail = () => {};
    const held = new Promise<void>((done) => { fail = done; });
    await page.route(`**/api/studio/packages/${NEW_PKG}/files`, async (r) => {
      await held;
      await r.fulfill({ status: 500, json: {} });
    });
    await open(page, NEW_PKG);
    await page.waitForTimeout(2_000);
    await shot(page, "files-loading-1440");
    fail();
    await page.waitForTimeout(2_000);
    await shot(page, "files-failed-1440");
  });

  test("phone 390", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    await stub(page, { files: FILES_AFTER, sha: "f2" });
    await open(page, PKG);
    await page.waitForTimeout(4_000);
    await shot(page, "ide-390-first");
    const bar = page.locator("nav").last();
    await bar.getByRole("button", { name: "App", exact: true }).click();
    await page.getByText("Compiled").waitFor({ timeout: 90_000 }).catch(() => {});
    await page.waitForTimeout(3_000);
    await shot(page, "ide-390-app");
    await bar.getByRole("button", { name: "Files", exact: true }).click();
    await page.waitForTimeout(1_500);
    await shot(page, "ide-390-files");
    await page.getByRole("button", { name: /^More for/ }).click();
    await page.waitForTimeout(800);
    await shot(page, "ide-390-menu");
    await page.keyboard.press("Escape");

    await open(page, NEW_PKG);
    await page.waitForTimeout(3_000);
    await shot(page, "new-390");
    await bar.getByRole("button", { name: "Ask Mira" }).click();
    await page.waitForTimeout(1_500);
    await shot(page, "new-390-mira");
  });
});
