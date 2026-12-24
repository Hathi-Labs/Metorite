/**
 * Every export of the studio kit draws in the real locked frame (STU-CF-R1, task 5554, K1).
 *
 * `renderEveryExportFixture.tsx` draws one case for each name of `@cc/ui/blocks`, from the table that the
 * vitest fence `renderEveryExport.test.tsx` shares. The frame (`srcdoc`, `sandbox="allow-scripts"` and
 * `FRAME_CSP`) reports no error, no CSP violation, and no case that threw.
 */
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

import { expect, test } from "@playwright/test";
import { build } from "esbuild";

import { buildFrameBundle, buildFrameCss, kitClosure } from "../src/lib/studio/frameBuild";
import { frameMarkup, screenIconNames } from "../src/lib/studio/frameRuntime";
import { buildSrcDoc } from "../src/lib/theme/sandbox-frame";
import { THEME } from "../src/lib/theme/themes";

const ROOT = path.resolve(__dirname, "..");
const SHOTS = process.env.KIT_FRAME_SHOTS;

const ENTRY = `
import "./src/lib/studio/screenRuntime";
import Gallery from "./src/lib/studio/kit/renderEveryExportFixture";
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
  css = await buildFrameCss([...(await kitClosure(ROOT)), "src/lib/studio/kit/renderEveryExportFixture.tsx", "src/lib/studio/kit/renderCases.tsx"], ROOT);
  js = (await buildFrameBundle(ENTRY, ROOT, ROOT, { iconShim: true })).js;
  const source = ["renderEveryExportFixture.tsx", "renderCases.tsx"]
    .map((f) => fs.readFileSync(path.join(ROOT, "src/lib/studio/kit", f), "utf8"))
    .join(" ");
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

test("every export of the kit draws in the locked frame", async ({ page }) => {
  test.setTimeout(120_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setViewportSize({ width: 870, height: 1000 });
  await page.setContent(host(buildSrcDoc(frameMarkup(js, css), THEME, "dark", icons, "classic", "screen"), 870, 1000));
  await expect(page.locator("#f")).toHaveAttribute("sandbox", "allow-scripts");
  const frame = page.frames().find((f) => f !== page.mainFrame());
  if (!frame) throw new Error("the frame did not load");
  await expect(frame.locator("[data-case]").first()).toBeAttached({ timeout: 15_000 });
  // The fixture lists the exports of the entry. Each one has a drawn case.
  const exported = (await frame.locator("[data-exports]").getAttribute("data-exports"))?.split(",") ?? [];
  expect(exported.length).toBeGreaterThan(80);
  const cases = await frame.locator("[data-case]").evaluateAll((els) => els.map((e) => e.getAttribute("data-case") ?? "").sort());
  expect(cases).toEqual(exported);
  expect(await frame.locator("[data-case-error]").allTextContents()).toEqual([]);
  const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string; message?: string }[] }).__msgs);
  expect([...errors, ...msgs.filter((m) => m.kind.startsWith("kit-")).map((m) => `${m.kind}: ${m.message}`)]).toEqual([]);
  if (SHOTS) {
    fs.mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: path.join(SHOTS, "every-export-870.png"), fullPage: true });
  }
});
