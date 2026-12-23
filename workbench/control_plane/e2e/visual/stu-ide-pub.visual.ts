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
const OUT = process.env.UX_OUT || "ux-shots/stu-ide-pub";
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

let stubState: { sha: string | null } = { sha: null };
const FILES = { ...FILES_BEFORE, "listing.json": "{}" };

const LIVE = { ...PACKAGE, package: { ...PACKAGE.package, live_version: 2 } };

async function stub(page: Page, files: Record<string, string>, initial: string | null, live = false) {
  const st = { sha: initial };
  const sha = () => st.sha;
  stubState = st;
  await page.addInitScript(() => localStorage.setItem("cc-sidebar-fold-hints", "99"));
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  await page.route(`**/api/studio/packages/${PKG}`, (r) => r.fulfill({ json: live ? LIVE : PACKAGE }));
  await page.route(`**/api/studio/packages/${PKG}/connections*`, (r) => r.fulfill({ json: { connections: [] } }));
  await page.route(`**/api/studio/packages/${PKG}/revisions*`, (r) => r.fulfill({ json: REVISIONS }));
  await page.route(`**/api/studio/packages/${PKG}/files*`, (r) =>
    r.fulfill({ json: { files, draft_files_sha256: sha(), writable: true, refusal: null } }));
  await page.route(`**/api/studio/packages/${PKG}/versions/2`, (r) => r.fulfill({ json: { version: { version: 2, manifest: PACKAGE.package.manifest } } }));
  await page.route(`**/api/studio/packages/${PKG}/versions`, async (r) => {
    const body = JSON.parse(r.request().postData() || "{}");
    await r.fulfill({ status: body.files_based_on === sha() ? 201 : 409, json: body.files_based_on === sha()
      ? { version: { version: 1 }, sync: { objects_created: ["quote"], fields_added: [] } }
      : { detail: { code: "draft_changed", ...(body.files_based_on ? {} : { reason: "files_unnamed" }) } } });
  });
}

const shot = async (page: Page, name: string) => {
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, `${name}.png`) });
};

const openDialog = async (page: Page, after?: string) => {
  await page.goto(`/studio/build?pkg=${PKG}`);
  await page.locator("[data-one-ide]").waitFor({ timeout: 120_000 });
  await page.waitForTimeout(3_000);
  if (after === "compact") await page.evaluate(() => document.documentElement.style.setProperty("--ui-scale", "0.875"));
  if (after === "accent") await page.evaluate(() => document.documentElement.style.setProperty("--primary", "hsl(280 70% 55%)"));
  const narrow = (page.viewportSize()?.width ?? 1440) < 600;
  if (narrow) {
    await page.getByRole("button", { name: /^More for/ }).click();
    await page.getByRole("menuitem", { name: /Share/ }).click().catch(() => {});
  } else {
    await page.getByRole("button", { name: "Share", exact: true }).click();
  }
  await page.waitForTimeout(800);
  await shot(page, "share-sheet");
  await page.getByRole("button", { name: /^Publish/ }).last().click();
  await page.locator("[data-publish-dialog]").waitFor({ timeout: 20_000 });
  await page.waitForTimeout(1_000);
};

const CTX: [string, number, number, "dark" | "light", (p: Page) => Promise<unknown>][] = [
  ["dark-1440", 1440, 900, "dark", async () => {}],
  ["light-1440", 1440, 900, "light", async (p) => p.addInitScript(() => localStorage.setItem("theme", "light"))],
  ["compact-1440", 1440, 900, "dark", async (p) => p.addInitScript(() => document.documentElement.style.setProperty("--ui-scale", "0.875"))],
  ["accent-1440", 1440, 900, "dark", async (p) => p.addInitScript(() => document.documentElement.style.setProperty("--primary", "hsl(280 70% 55%)"))],
  ["mobile-390", 390, 844, "dark", async () => {}],
];

test.describe("the Publish dialog with code", () => {
  test.setTimeout(300_000);
  for (const [name, w, h, scheme, prep] of CTX) {
    test(`app with code: ${name}`, async ({ page }) => {
      await page.setViewportSize({ width: w, height: h });
      await page.emulateMedia({ colorScheme: scheme });
      await stub(page, FILES, "f1");
      await prep(page);
      await openDialog(page, name.startsWith("compact") ? "compact" : name.startsWith("accent") ? "accent" : undefined);
      await shot(page, `publish-code-${name}`);
      if (name === "dark-1440") {
        await page.getByRole("button", { name: /^Publish version/ }).click();
        await page.waitForTimeout(1_500);
        await shot(page, "publish-code-done-dark-1440");
      }
    });
  }
  test("a new app with no code", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await stub(page, {}, null);
    await openDialog(page);
    await shot(page, "publish-nocode-dark-1440");
  });

  test("a live app, same manifest, changed code", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await stub(page, FILES, "f1", true);
    await openDialog(page);
    await shot(page, "publish-live-codeonly-dark-1440");
    await page.getByRole("button", { name: /^Publish version/ }).click();
    await page.waitForTimeout(1_500);
    await shot(page, "publish-live-codeonly-done-dark-1440");
  });

  test("the draft moved while the box was open, then Reload", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await stub(page, FILES, "f1");
    await openDialog(page);
    stubState.sha = "f2";
    await page.getByRole("button", { name: /^Publish version/ }).click();
    await page.waitForTimeout(1_500);
    await shot(page, "publish-stale-dark-1440");
    await page.getByRole("button", { name: "Reload" }).click();
    await page.waitForTimeout(2_500);
    await page.getByRole("button", { name: "Share", exact: true }).click();
    await page.getByRole("button", { name: /^Publish/ }).last().click();
    await page.locator("[data-publish-dialog]").waitFor();
    await page.getByRole("button", { name: /^Publish version/ }).click();
    await page.waitForTimeout(1_500);
    await shot(page, "publish-after-reload-done-dark-1440");
  });
});
