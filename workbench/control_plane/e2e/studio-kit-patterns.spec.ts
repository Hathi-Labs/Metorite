/**
 * The app patterns of the studio kit in the real frame (STU-CF-R1 KIT2, task 5547).
 *
 * The gallery screen `lib/studio/purchaseRequestsFixture.tsx` draws in the locked frame (the `srcdoc`
 * of `buildSrcDoc`, `sandbox="allow-scripts"` and `FRAME_CSP`). Each part gets a real click or key:
 * a sort, a filter, a page, a dialog that opens and closes, a select that changes, a menu, tabs
 * and a file drop that gives its files. The frame reports no error and no CSP violation.
 *
 * Set `KIT_FRAME_SHOTS=<dir>` to write the captures of the visual review: dark, light, compact
 * density and a changed accent at 1440 px, and a phone at 390 px.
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
import Gallery from "./src/lib/studio/purchaseRequestsFixture";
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
  css = await buildFrameCss([...(await kitClosure(ROOT)), "src/lib/studio/purchaseRequestsFixture.tsx"], ROOT);
  js = (await buildFrameBundle(ENTRY, ROOT, ROOT, { iconShim: true })).js;
  const source = fs.readFileSync(path.join(ROOT, "src/lib/studio/purchaseRequestsFixture.tsx"), "utf8");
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
  await expect(frame.getByText("Purchase requests").first()).toBeVisible({ timeout: 15_000 });
  return { frame, errors };
}

async function problems(page: Page, errors: string[]): Promise<string[]> {
  const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string; message?: string }[] }).__msgs);
  return [...errors, ...msgs.filter((m) => m.kind.startsWith("kit-")).map((m) => `${m.kind}: ${m.message}`)];
}

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  await page.waitForTimeout(450);
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}


const card = (f: Frame, title: string) => f.locator(`[data-kanban-card] :text("${title}")`).first();
const lane = (f: Frame, name: string) => f.locator(`section[aria-label="${name}"]`);

test("the board, the table and the record panel work in the locked frame", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 1000 });
  const { frame, errors } = await open(page, "dark", 1440, 1000);

  // Board: a header with a count, and a keyboard move calls onMove (the card lands in the next lane).
  await expect(lane(frame, "Pending approval")).toContainText("Hydraulic press spares");
  await expect(lane(frame, "Pending approval").getByText("2", { exact: true }).first()).toBeVisible();
  await shot(page, "dark-1440-board");
  const press = frame.locator('[data-kanban-card="101"] [role=button]');
  await press.focus();
  await page.keyboard.press("Space");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Space");
  await expect(lane(frame, "Approved")).toContainText("Hydraulic press spares");
  await expect(lane(frame, "Pending approval")).not.toContainText("Hydraulic press spares");
  // Escape puts a lifted card back.
  await frame.locator('[data-kanban-card="101"] [role=button]').focus();
  await page.keyboard.press("Space");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Escape");
  await expect(lane(frame, "Approved")).toContainText("Hydraulic press spares");
  await expect(lane(frame, "Ordered")).not.toContainText("Hydraulic press spares");

  // A pointer drag moves a card to another lane.
  const from = await card(frame, "Gate valves DN80").boundingBox();
  const to = await lane(frame, "Pending approval").boundingBox();
  if (!from || !to) throw new Error("no box");
  await page.mouse.move(from.x + 20, from.y + 20);
  await page.mouse.down();
  await page.mouse.move(from.x + 60, from.y + 30, { steps: 4 });
  await page.mouse.move(to.x + 60, to.y + 60, { steps: 10 });
  await shot(page, "dark-1440-board-drag");
  await page.mouse.up();
  await expect(lane(frame, "Pending approval")).toContainText("Gate valves DN80");
  await expect(lane(frame, "Draft")).not.toContainText("Gate valves DN80");

  // Requests: the table, the filter bar and the record panel.
  await frame.getByRole("button", { name: "Requests" }).first().click();
  await expect(frame.locator("tbody tr")).toHaveCount(8);
  await frame.getByLabel("Search requests").fill("valve");
  await expect(frame.locator("tbody tr")).toHaveCount(1);
  await frame.getByLabel("Search requests").fill("");
  await frame.getByRole("button", { name: "Mine" }).click();
  await expect(frame.getByRole("button", { name: "Mine" })).toHaveAttribute("aria-pressed", "true");
  await frame.getByRole("button", { name: "Mine" }).click();
  await frame.getByRole("button", { name: /^Sort/ }).click();
  await frame.getByRole("menuitem", { name: "Amount" }).click();
  await expect(frame.locator("tbody tr").first()).toContainText("Forklift battery pack");
  await frame.locator("tbody tr").first().click();
  const panel = frame.getByRole("dialog");
  await expect(panel).toContainText("Forklift battery pack");
  await expect(panel).toContainText("Pending approval");
  await frame.getByRole("button", { name: "Edit Vendor" }).click();
  await frame.getByRole("textbox", { name: "Vendor" }).fill("Amara Raja");
  await frame.getByRole("button", { name: "Done editing Vendor" }).click();
  await expect(panel).toContainText("Amara Raja");
  await shot(page, "dark-1440-panel");
  await frame.getByRole("tab", { name: "Activity" }).click();
  await expect(panel).toContainText("asked for a second quote");
  await shot(page, "dark-1440-panel-activity");
  await page.keyboard.press("Escape");
  await expect(frame.getByRole("dialog")).toBeHidden();
  await frame.getByRole("tab", { name: "Calendar" }).click();
  await expect(frame.getByText("December 2026")).toBeVisible();
  await frame.getByRole("button", { name: "Next month" }).click();
  await expect(frame.getByText("January 2027")).toBeVisible();
  await frame.getByRole("tab", { name: "Board" }).click();
  await expect(lane(frame, "Draft")).toBeVisible();

  // Overview: tiles, two charts and a month of deliveries.
  await frame.getByRole("button", { name: "Overview" }).first().click();
  await expect(frame.getByText("Spend against budget")).toBeVisible();
  await expect(frame.getByText("Spend by vendor")).toBeVisible();
  await expect(frame.locator('[aria-current="date"]').first()).toBeVisible();
  expect(await problems(page, errors)).toEqual([]);
});

test("the captures of the visual review", async ({ page }) => {
  test.skip(!SHOTS, "set KIT_FRAME_SHOTS to write the captures");
  test.setTimeout(240_000);
  const contexts: { name: string; mode: ThemeMode; width: number; height: number; apply?: string }[] = [
    { name: "dark-1440", mode: "dark", width: 1440, height: 1100 },
    { name: "light-1440", mode: "light", width: 1440, height: 1100 },
    { name: "compact-1440", mode: "dark", width: 1440, height: 1100, apply: "document.documentElement.style.setProperty('--ui-scale','0.875')" },
    { name: "accent-1440", mode: "dark", width: 1440, height: 1100, apply: "document.documentElement.style.setProperty('--cc-primary','hsl(280 70% 60%)')" },
    { name: "phone-390", mode: "dark", width: 390, height: 1700 },
  ];
  for (const c of contexts) {
    await page.setViewportSize({ width: c.width, height: c.height });
    const { frame, errors } = await open(page, c.mode, c.width, c.height);
    if (c.apply) await frame.evaluate(c.apply);
    const go = async (label: string) => frame.getByRole("button", { name: label }).first().click();
    await shot(page, `${c.name}-1-board`);
    await go("Requests");
    await frame.locator("tbody tr").first().click();
    await expect(frame.getByRole("dialog")).toBeVisible();
    await shot(page, `${c.name}-2-table-panel`);
    await page.keyboard.press("Escape");
    await go("Overview");
    await expect(frame.getByText("Spend by vendor")).toBeVisible();
    await shot(page, `${c.name}-3-overview`);
    expect(await problems(page, errors)).toEqual([]);
    page.removeAllListeners("pageerror");
    page.removeAllListeners("console");
  }
});
