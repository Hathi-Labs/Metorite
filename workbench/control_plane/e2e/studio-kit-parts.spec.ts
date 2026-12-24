/**
 * The shadcn-style parts of the studio kit in the real frame (STU-CF-R1, task 5547).
 *
 * The gallery screen `lib/studio/kitGalleryFixture.tsx` draws in the locked frame (the `srcdoc`
 * of `buildSrcDoc`, `sandbox="allow-scripts"` and `FRAME_CSP`). Each part gets a real click or key:
 * a sort, a filter, a page, a dialog that opens and closes, a select that changes, a menu, tabs
 * and a file drop that gives its files. The frame reports no error and no CSP violation.
 *
 * Set `KIT_FRAME_SHOTS=<dir>` to write the captures of the visual review, in dark and light, at
 * 1440 and 390 px.
 */
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

import { expect, test, type Frame, type Page } from "@playwright/test";
import { build } from "esbuild";

import { buildFrameBundle, buildFrameCss, kitClosure } from "../src/lib/studio/frameBuild";
import { frameMarkup, screenIconNames } from "../src/lib/studio/frameRuntime";
import { buildSrcDoc } from "../src/lib/theme/sandbox-frame";
import { THEME } from "../src/lib/theme/themes";
import type { ThemeMode } from "../src/lib/theme/types";

const ROOT = path.resolve(__dirname, "..");
const SHOTS = process.env.KIT_FRAME_SHOTS;

const ENTRY = `
import "./src/lib/studio/screenRuntime";
import Gallery from "./src/lib/studio/kitGalleryFixture";
const report = (kind: string, message: unknown) => parent.postMessage({ __cc: true, kind, message: String(message) }, "*");
window.addEventListener("error", (e) => report("kit-error", e.message));
window.addEventListener("unhandledrejection", (e) => report("kit-error", e.reason));
document.addEventListener("securitypolicyviolation", (e) => report("kit-csp", e.violatedDirective + " " + e.blockedURI));
(window as unknown as { __ccScreen: { mount: (s: unknown) => void } }).__ccScreen.mount(Gallery);
`;

/** The icon map that the parent sends, from `buildIconMap` of the app. */
async function iconMap(names: string[]): Promise<Record<string, string>> {
  const out = await build({
    entryPoints: [path.join(ROOT, "src/lib/iconSvg.ts")],
    bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic",
    tsconfig: path.join(ROOT, "tsconfig.json"), logLevel: "silent",
  });
  const mod = { exports: {} as { buildIconMap: (n: unknown) => Record<string, string> } };
  new Function("module", "exports", "require", out.outputFiles[0].text)(mod, mod.exports, createRequire(__filename));
  return mod.exports.buildIconMap(names);
}

let js = "";
let css = "";
let icons: Record<string, string> = {};

test.beforeAll(async () => {
  css = await buildFrameCss(await kitClosure(ROOT), ROOT);
  js = (await buildFrameBundle(ENTRY, ROOT, ROOT, { iconShim: true })).js;
  const source = fs.readFileSync(path.join(ROOT, "src/lib/studio/kitGalleryFixture.tsx"), "utf8");
  icons = await iconMap(screenIconNames({ "index.tsx": source }));
});

function host(srcDoc: string, width: number, height: number): string {
  return (
    `<!doctype html><html><body style="margin:0;background:#888">` +
    `<iframe id="f" sandbox="allow-scripts" style="width:${width}px;height:${height}px;border:0" ` +
    `srcdoc="${srcDoc.replace(/&/g, "&amp;").replace(/"/g, "&quot;")}"></iframe>` +
    `<script>window.__msgs=[];addEventListener("message",e=>{if(e.data&&e.data.__cc)window.__msgs.push(e.data)})<` +
    `/script></body></html>`
  );
}

async function open(page: Page, mode: ThemeMode, width: number, height: number): Promise<{ frame: Frame; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setContent(host(buildSrcDoc(frameMarkup(js, css), THEME, mode, icons, "classic", "screen"), width, height));
  await expect(page.locator("#f")).toHaveAttribute("sandbox", "allow-scripts");
  const frame = page.frames().find((f) => f !== page.mainFrame());
  if (!frame) throw new Error("the frame did not load");
  await expect(frame.getByText("Site visits").first()).toBeVisible({ timeout: 15_000 });
  return { frame, errors };
}

async function problems(page: Page, errors: string[]): Promise<string[]> {
  const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string; message?: string }[] }).__msgs);
  return [...errors, ...msgs.filter((m) => m.kind.startsWith("kit-")).map((m) => `${m.kind}: ${m.message}`)];
}

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

test("every part of the gallery works in the locked frame", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 1000 });
  const { frame, errors } = await open(page, "dark", 1440, 1000);

  // DataTable: first page of five, then sort by amount, filter, and page.
  const rows = frame.locator("tbody tr");
  await expect(rows).toHaveCount(5);
  await expect(frame.getByText("Page 1 of 3")).toBeVisible();
  await frame.getByRole("button", { name: "Amount" }).click();
  const firstAsc = await rows.first().innerText();
  expect(firstAsc).toContain("1200");
  await frame.getByRole("button", { name: "Amount" }).click();
  const firstDesc = await rows.first().innerText();
  expect(firstDesc).not.toBe(firstAsc);
  await frame.getByRole("button", { name: "Next page" }).click();
  await expect(frame.getByText("Page 2 of 3")).toBeVisible();
  await frame.getByLabel("Filter rows").fill("valve");
  await expect(frame.getByText("Page 1 of 1")).toBeVisible();
  await expect(rows.first()).toContainText("Gate valve");
  await frame.getByLabel("Filter rows").fill("");
  await shot(page, "dark-1440-rest");

  // Dialog: opens from its trigger, takes a pick, and closes on Escape and on Cancel.
  await frame.getByRole("button", { name: "Add visit" }).click();
  const dialog = frame.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Add a visit");
  await shot(page, "dark-1440-dialog");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await frame.getByRole("button", { name: "Add visit" }).click();
  await frame.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();

  // Select: the list opens, a pick changes the value.
  const stage = frame.getByRole("button", { name: "Filter by stage" });
  await stage.click();
  await shot(page, "dark-1440-select");
  await frame.getByRole("option", { name: "On site" }).click();
  await expect(frame.getByRole("button", { name: "Filter by stage" })).toContainText("On site");

  // DropdownMenu: opens, a pick runs its handler and closes the menu.
  await frame.getByRole("button", { name: "Actions" }).click();
  await expect(frame.getByRole("menu")).toBeVisible();
  await shot(page, "dark-1440-menu");
  await frame.getByRole("menuitem", { name: "Duplicate" }).click();
  await expect(frame.locator("[data-picked]")).toContainText("Duplicate");
  await expect(frame.getByRole("menu")).toBeHidden();

  // Sheet: a side panel that closes with its button.
  await frame.getByRole("button", { name: "Details" }).click();
  await expect(frame.getByRole("dialog")).toContainText("Visit details");
  await shot(page, "dark-1440-sheet");
  await frame.getByRole("button", { name: "Close" }).click();
  await expect(frame.getByRole("dialog")).toBeHidden();

  // Tabs: the compositional parts switch their panel.
  await frame.getByRole("tab", { name: "Files" }).click();
  await expect(frame.getByText("Files of the visit.")).toBeVisible();
  await expect(frame.getByText("Notes of the visit.")).toBeHidden();

  // Switch: a label click flips it.
  const sw = frame.getByRole("switch");
  await expect(sw).toHaveAttribute("aria-checked", "true");
  await frame.getByText("Notify the owner").click();
  await expect(sw).toHaveAttribute("aria-checked", "false");

  // FileDrop: a chosen file reaches the screen as a File, and nothing leaves the frame.
  await frame.getByRole("button", { name: "Files" }).first().click();
  await expect(frame.locator("input[type=file]")).toBeHidden();
  await frame.locator("input[type=file]").setInputFiles([
    { name: "visits.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2\n") },
    { name: "site.png", mimeType: "image/png", buffer: Buffer.from("x") },
  ]);
  await expect(frame.locator("[data-files]")).toContainText("2 files received");
  await expect(frame.getByText("visits.csv")).toBeVisible();
  await shot(page, "dark-1440-files");

  expect(await problems(page, errors)).toEqual([]);
});

test("the gallery in light and dark, at 1440 and 390", async ({ page }) => {
  test.skip(!SHOTS, "set KIT_FRAME_SHOTS to write the captures");
  test.setTimeout(120_000);
  for (const [width, height] of [[1440, 1500], [390, 2600]] as const) {
    for (const mode of ["dark", "light"] as const) {
      await page.setViewportSize({ width, height });
      const { errors } = await open(page, mode, width, height);
      await shot(page, `${mode}-${width}`);
      expect(await problems(page, errors)).toEqual([]);
      page.removeAllListeners("pageerror");
      page.removeAllListeners("console");
    }
  }
});
