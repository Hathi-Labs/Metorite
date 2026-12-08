/**
 * Mount ONE custom screen in the real locked frame and capture it (STU-CF-R1, task 5554).
 *
 *     KIT_SCREEN=<index.tsx> KIT_SHOTS=<dir> [KIT_ROWS=<rows.json>] [KIT_WIDTH=870] [KIT_NAME=<name>] \
 *       npx playwright test e2e/studio-kit-mount.visual.ts --project=visual
 *
 * `KIT_ROWS` is a JSON map of object name to rows. The stub door answers `object:<name>.list` from it.
 * The test fails on a page error, a console error, a CSP violation or the error state of the screen.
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
const SCREEN = process.env.KIT_SCREEN;
const SHOTS = process.env.KIT_SHOTS;
const WIDTH = Number(process.env.KIT_WIDTH ?? 870);
const NAME = process.env.KIT_NAME ?? "screen";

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

test("mount one screen in the locked frame", async ({ page }) => {
  test.skip(!SCREEN, "set KIT_SCREEN to a screen file");
  test.setTimeout(120_000);
  const source = fs.readFileSync(SCREEN as string, "utf8");
  // The copy sits under node_modules, so the screen resolves `react` from the app.
  const dir = path.join(ROOT, "node_modules", ".cache", "kit-mount");
  fs.mkdirSync(dir, { recursive: true });
  const copy = path.join(dir, `${NAME}.tsx`);
  fs.writeFileSync(copy, source);
  const rows = process.env.KIT_ROWS ? fs.readFileSync(process.env.KIT_ROWS, "utf8") : "{}";
  const entry = `
import "./src/lib/studio/screenRuntime";
import Screen from ${JSON.stringify(copy.split(path.sep).join("/"))};
const ROWS = ${rows};
const report = (kind: string, message: unknown) => parent.postMessage({ __cc: true, kind, message: String(message) }, "*");
window.addEventListener("error", (e) => report("kit-error", e.message));
(window as any).cc = { door: {
  read: async (s: any) => { const a = typeof s === "string" ? s : s.action; const m = /object:([a-z_0-9]+)\./.exec(a); return (m && ROWS[m[1]]) || []; },
  run: async () => ({ ok: true }),
} };
(window as any).__ccScreen.mount(Screen);
`;
  const css = await buildFrameCss([...(await kitClosure(ROOT)), path.relative(ROOT, copy).split(path.sep).join("/")], ROOT);
  const js = (await buildFrameBundle(entry, ROOT, ROOT, { iconShim: true })).js;
  const icons = await iconMap(screenIconNames({ "index.tsx": source }));
  const srcDoc = buildSrcDoc(frameMarkup(js, css), THEME, "dark", icons, "classic", "screen");
  const html =
    `<!doctype html><html><body style="margin:0;background:#888">` +
    `<iframe id="f" sandbox="allow-scripts" style="width:${WIDTH}px;height:1000px;border:0" ` +
    `srcdoc="${srcDoc.replace(/&/g, "&amp;").replace(/"/g, "&quot;")}"></iframe></body></html>`;
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setViewportSize({ width: WIDTH, height: 1000 });
  await page.setContent(html);
  await page.waitForTimeout(2500);
  if (SHOTS) {
    fs.mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: path.join(SHOTS, `${NAME}-${WIDTH}.png`) });
  }
  const frame = page.frames().find((f) => f !== page.mainFrame());
  const text = frame ? await frame.locator("body").innerText() : "";
  console.log(`TEXT[${NAME}]: ${text.slice(0, 300).replace(/\n/g, " | ")}`);
  console.log(`ERRORS[${NAME}]: ${JSON.stringify(errors)}`);
  expect(text).not.toContain("did not load");
  expect(errors).toEqual([]);
});
