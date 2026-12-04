/**
 * A kit block in the frame of a custom screen (L4a, task 4784, done-when 5).
 *
 * The real frame (`buildSrcDoc` of `lib/theme/sandbox-frame.ts`, with `FRAME_CSP`)
 * in an iframe with `sandbox="allow-scripts"` and nothing more. In it, the fixture
 * screen `lib/studio/kitScreenFixture.tsx` draws `StudioStat` from `@cc/ui/blocks`
 * with React 19, over the sample door. No dev server is used: the page is set
 * from a string, as in `react-artifact.spec.ts`.
 *
 * What it holds that a unit test cannot:
 *  1. the bundle runs under the CSP of the frame with no page error;
 *  2. the colours of a kit block follow `--cc-*`, in light mode and in dark mode,
 *     and after a live theme patch of the bridge;
 *  3. the React in the frame is the React of package.json;
 *  4. L4b (task 4882): a screen that `__ccScreen.mount` draws gets the controls of
 *     the app (`Input`, `Textarea`, `Checkbox`) and a toast, with each glyph.
 *
 * Set `KIT_FRAME_SHOTS=<dir>` to write the captures of the visual review.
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
const PKG = JSON.parse(fs.readFileSync(path.join(ROOT, "package.json"), "utf8")) as { dependencies: Record<string, string> };
const SHOTS = process.env.KIT_FRAME_SHOTS;

/** The host of the screen in the frame. It reports each error of the frame to the page. */
const ENTRY = `
import { createElement, version } from "react";
import { createRoot } from "react-dom/client";
import Screen from "./src/lib/studio/kitScreenFixture";
import { makeSampleDoor } from "./src/lib/studio/sampleDoor";
const report = (kind: string, message: unknown) => parent.postMessage({ __cc: true, kind, message: String(message) }, "*");
window.addEventListener("error", (e) => report("kit-error", e.message));
window.addEventListener("unhandledrejection", (e) => report("kit-error", e.reason));
document.addEventListener("securitypolicyviolation", (e) => report("kit-csp", e.violatedDirective + " " + e.blockedURI));
document.documentElement.setAttribute("data-react", version);
createRoot(document.getElementById("root")!).render(createElement(Screen, { door: makeSampleDoor(undefined, undefined, 30) }));
`;

/** L4b: a screen with the controls of the kit, drawn by the mount of the runtime. */
const CONTROLS = `
import { useState } from "react";
import "./src/lib/studio/screenRuntime";
import { Button, Checkbox, Input, Textarea, useToast } from "@cc/ui/blocks";
const report = (kind: string, message: unknown) => parent.postMessage({ __cc: true, kind, message: String(message) }, "*");
window.addEventListener("error", (e) => report("kit-error", e.message));
window.addEventListener("unhandledrejection", (e) => report("kit-error", e.reason));
document.addEventListener("securitypolicyviolation", (e) => report("kit-csp", e.violatedDirective + " " + e.blockedURI));
function Controls() {
  const toast = useToast();
  const [name, setName] = useState("");
  const [done, setDone] = useState(false);
  return (
    <div data-controls="" className="flex flex-col gap-3 p-3">
      <Input icon="Search" aria-label="Name" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} />
      <Textarea aria-label="Note" placeholder="Note" rows={3} />
      <label className="flex items-center gap-2 text-sm text-foreground">
        <Checkbox checked={done} onChange={(e) => setDone(e.target.checked)} /> Visit done
      </label>
      <div className="flex gap-2">
        <Button size="sm" onClick={() => toast.show({ key: "ok", title: "Visit saved", description: name })}>Save</Button>
        <Button size="sm" variant="secondary" onClick={() => toast.show({ key: "bad", variant: "error", title: "The save failed" })}>Fail</Button>
      </div>
    </div>
  );
}
(window as unknown as { __ccScreen: { mount: (s: unknown) => void } }).__ccScreen.mount(Controls);
`;

/**
 * The icon map that the parent sends, from `buildIconMap` of the app. esbuild
 * builds it for node, because the loader of the spec does not map `@/`.
 */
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

let icons: Record<string, string> = {};
let js = "";
let controlsJs = "";
let css = "";

test.beforeAll(async () => {
  css = await buildFrameCss(await kitClosure(ROOT), ROOT);
  js = (await buildFrameBundle(ENTRY, ROOT, ROOT)).js;
  // The icon shim, as in the runtime asset, so each glyph comes from the map of the bridge.
  controlsJs = (await buildFrameBundle(CONTROLS, ROOT, ROOT, { iconShim: true })).js;
  icons = await iconMap(screenIconNames({ "index.tsx": CONTROLS }));
});

function host(srcDoc: string, width: number): string {
  return (
    `<!doctype html><html><body style="margin:0;background:#888">` +
    `<iframe id="f" sandbox="allow-scripts" style="width:${width}px;height:420px;border:0" ` +
    `srcdoc="${srcDoc.replace(/&/g, "&amp;").replace(/"/g, "&quot;")}"></iframe>` +
    `<script>window.__msgs=[];addEventListener("message",e=>{` +
    `if(e.data&&e.data.__cc)window.__msgs.push(e.data)});<` + `/script></body></html>`
  );
}

async function openFrame(page: Page, mode: ThemeMode, width = 720): Promise<{ frame: Frame; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setContent(host(buildSrcDoc(frameMarkup(js, css), THEME, mode, {}, "classic", "screen"), width));
  await expect(page.locator("#f")).toHaveAttribute("sandbox", "allow-scripts");
  const frame = page.frames().find((f) => f !== page.mainFrame());
  if (!frame) throw new Error("the frame did not load");
  await expect(frame.locator("[data-studio-stat]")).toBeVisible({ timeout: 10_000 });
  return { frame, errors };
}

/** The paint of the Stat, beside the value of each `--cc-*` token it must follow. */
async function paint(frame: Frame) {
  return frame.evaluate(() => {
    const read = (css: Partial<CSSStyleDeclaration>) => {
      const probe = document.createElement("div");
      Object.assign(probe.style, css);
      document.body.appendChild(probe);
      const s = getComputedStyle(probe);
      const out = { bg: s.backgroundColor, fg: s.color, border: s.borderTopColor };
      probe.remove();
      return out;
    };
    const stat = document.querySelector("[data-studio-stat]") as HTMLElement;
    const value = document.querySelector("[data-stat-value]") as HTMLElement;
    const spark = stat.querySelector("polyline")?.closest("svg");
    const s = getComputedStyle(stat);
    return {
      statBg: s.backgroundColor,
      statBorder: s.borderTopColor,
      valueColor: getComputedStyle(value).color,
      sparkColor: spark ? getComputedStyle(spark).color : null,
      cc: read({ backgroundColor: "var(--cc-card)", color: "var(--cc-fg)", borderTopColor: "var(--cc-border)", borderTopStyle: "solid", borderTopWidth: "1px" }),
      ccPrimary: read({ color: "var(--cc-primary)" }).fg,
      react: document.documentElement.getAttribute("data-react"),
      origin: location.origin,
      value: value.textContent,
    };
  });
}

test("a kit Stat draws in the locked frame, with React 19 and the --cc-* colours of each mode", async ({ page }) => {
  const seen: Record<string, Awaited<ReturnType<typeof paint>>> = {};
  for (const mode of ["dark", "light"] as const) {
    const { frame, errors } = await openFrame(page, mode);
    const p = await paint(frame);
    seen[mode] = p;
    expect(p.origin, "the frame has an opaque origin").toBe("null");
    expect(p.react).toBe(PKG.dependencies.react);
    expect(p.value ?? "").toMatch(/\d/);
    expect(p.statBg).toBe(p.cc.bg);
    expect(p.statBorder).toBe(p.cc.border);
    expect(p.valueColor).toBe(p.cc.fg);
    expect(p.sparkColor).toBe(p.ccPrimary);
    const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string; message?: string }[] }).__msgs);
    expect(msgs.filter((m) => m.kind.startsWith("kit-")), "an error inside the frame").toEqual([]);
    expect(errors).toEqual([]);
    page.removeAllListeners("pageerror");
    page.removeAllListeners("console");
  }
  expect(seen.dark.statBg).not.toBe(seen.light.statBg);
  expect(seen.dark.valueColor).not.toBe(seen.light.valueColor);
});

test("a live theme patch recolours the kit block, and the tabs work", async ({ page }) => {
  const { frame, errors } = await openFrame(page, "dark");
  await page.evaluate(() => {
    const f = document.getElementById("f") as HTMLIFrameElement;
    f.contentWindow?.postMessage({ __cc: true, kind: "theme", mode: "dark", vars: { "--cc-card": "rgb(1, 2, 3)", "--cc-primary": "rgb(120, 60, 200)" } }, "*");
  });
  await expect.poll(async () => (await paint(frame)).statBg).toBe("rgb(1, 2, 3)");
  expect((await paint(frame)).sparkColor).toBe("rgb(120, 60, 200)");
  await frame.getByRole("tab", { name: "Quotes" }).click();
  await expect(frame.locator("[data-stat-heading]")).toHaveText("Quotes");
  await frame.getByRole("button", { name: "Reload" }).click();
  await expect(frame.locator("[data-studio-stat]")).toBeVisible();
  expect(errors).toEqual([]);
});

async function openControls(page: Page, mode: ThemeMode, width = 720): Promise<{ frame: Frame; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setContent(host(buildSrcDoc(frameMarkup(controlsJs, css), THEME, mode, icons, "classic", "screen"), width));
  const frame = page.frames().find((f) => f !== page.mainFrame());
  if (!frame) throw new Error("the frame did not load");
  await expect(frame.locator("[data-controls]")).toBeVisible({ timeout: 10_000 });
  return { frame, errors };
}

/** Fill the controls and raise one toast of each kind. */
async function fillControls(frame: Frame): Promise<void> {
  await frame.getByRole("textbox", { name: "Name" }).fill("Asha");
  await frame.getByRole("textbox", { name: "Note" }).fill("Called at noon");
  await frame.getByRole("checkbox").check();
  await frame.getByRole("button", { name: "Save" }).click();
  await expect(frame.locator('[data-cc-toast="success"]')).toContainText("Visit saved");
  await frame.getByRole("button", { name: "Fail" }).click();
  await expect(frame.locator('[data-cc-toast="error"]')).toBeVisible();
}

test("the controls and a toast draw in a screen that the runtime mounts", async ({ page }) => {
  const { frame, errors } = await openControls(page, "light");
  await fillControls(frame);
  await expect(frame.getByRole("checkbox")).toBeChecked();
  await expect(frame.locator('[data-cc-toast="success"]')).toContainText("Asha");
  // Each glyph of the field and of a toast holds shapes, so its name is in the map.
  for (const name of ["Search", "CheckCircle2", "AlertCircle", "X"]) {
    const glyph = frame.locator(`svg[data-cc-glyph="${name}"]`).first();
    await expect.poll(() => glyph.evaluate((el) => el.childElementCount), { message: name }).toBeGreaterThan(0);
  }
  const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string }[] }).__msgs);
  expect(msgs.filter((m) => m.kind.startsWith("kit-")), "an error inside the frame").toEqual([]);
  expect(errors).toEqual([]);
});

test("captures for the visual review", async ({ page }) => {
  test.skip(!SHOTS, "set KIT_FRAME_SHOTS to write the captures");
  const dir = SHOTS as string;
  fs.mkdirSync(dir, { recursive: true });
  const shot = async (name: string) => {
    await page.waitForTimeout(300);
    await page.locator("#f").screenshot({ path: path.join(dir, `${name}.png`) });
  };
  const setRoot = (frame: Frame, prop: string, value: string) =>
    frame.evaluate(([p, v]) => document.documentElement.style.setProperty(p, v), [prop, value]);

  let { frame } = await openFrame(page, "dark");
  await shot("dark-720");
  ({ frame } = await openFrame(page, "light"));
  await shot("light-720");
  ({ frame } = await openFrame(page, "dark"));
  await setRoot(frame, "--ui-scale", "0.875");
  await shot("compact-dark-720");
  ({ frame } = await openFrame(page, "light"));
  await setRoot(frame, "--cc-primary", "hsl(268 70% 50%)");
  await shot("accent-violet-light-720");
  ({ frame } = await openFrame(page, "dark", 390));
  await shot("mobile-dark-390");
  ({ frame } = await openFrame(page, "light", 390));
  await frame.getByRole("button", { name: "Reload" }).focus();
  await shot("mobile-light-390-focus");
  await frame.getByRole("button", { name: "Reload" }).click();
  await shot("loading-light-390");
  for (const [name, mode, width] of [
    ["controls-light-720", "light", 720], ["controls-dark-720", "dark", 720],
    ["controls-light-390", "light", 390], ["controls-dark-390", "dark", 390],
  ] as const) {
    ({ frame } = await openControls(page, mode, width));
    await fillControls(frame);
    await shot(name);
  }
  ({ frame } = await openControls(page, "dark"));
  await shot("controls-empty-dark-720");
  ({ frame } = await openControls(page, "light"));
  await setRoot(frame, "--ui-scale", "0.875");
  await setRoot(frame, "--cc-primary", "hsl(268 70% 50%)");
  await fillControls(frame);
  await frame.getByRole("textbox", { name: "Name" }).focus();
  await shot("controls-compact-violet-light-720");
});
