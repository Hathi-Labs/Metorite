/**
 * A screen in the sealed frame with the REAL built files, for the library specs (STU-LIB, tasks 7366 and 7367).
 *
 * The stubbed harness of `e2e/studio-screen-frame.spec.ts`: no dev server, and `page.route` serves one origin. The
 * host page bundles the REAL `CustomScreen`. The runtime, the compile worker, the Tailwind files and each vendor file
 * come from `frameBuild.ts`, as the build step writes them.
 */
import fs from "node:fs";
import path from "node:path";

import { build } from "esbuild";
import { expect, type Frame, type Page } from "@playwright/test";

import {
  buildScreenCompileWorker,
  buildScreenRuntime,
  buildScreenTailwind,
  buildScreenVendors,
  kitClassNames,
  screenTailwindInput,
} from "../src/lib/studio/frameBuild";
import { appTokenCss } from "../src/lib/theme/app-tokens";
import { FRAME_CSP } from "../src/lib/theme/sandbox-frame";
import { THEME } from "../src/lib/theme/themes";

const ROOT = path.resolve(__dirname, "..");
const ORIGIN = "http://localhost:3992";

const HARNESS = `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { ThemeProvider } from "next-themes";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { useScreenAsk } from "@/components/studio/ScreenAskCard";
import { makeSampleDoor } from "@/lib/studio/sampleDoor";
import { makeTestDoor } from "@/lib/studio/sampleRows";
import { __setStudioCodeFirstForTests } from "@/lib/shell/shellPrefs";

const H = window.__harness;
__setStudioCodeFirstForTests(true);
// With H.objects, the test door of the IDE: a write runs on memory at once, so a screen can save (task 7378).
const door = H.objects ? makeTestDoor("p:t", H.objects) : makeSampleDoor(undefined, undefined, 5);
const navigate = () => undefined;
function Page() {
  // The write path of the test view of the IDE, as Stage.tsx wires it.
  const ask = useScreenAsk(door);
  return h("div", { className: "p-3", style: { maxWidth: 1000 } },
    h("section", { id: "c-flow", className: "rounded-xl border border-border bg-card p-3" },
      h(ScreenCellBoundary, null, h(CustomScreen, { screenId: "flow", files: H.files, door, onNavigate: navigate, author: true, onAsk: H.objects ? ask.onAsk : undefined }))));
}
createRoot(document.getElementById("root")).render(
  h(ThemeProvider, { attribute: "class", defaultTheme: H.mode, forcedTheme: H.mode, enableSystem: false }, h(Page)),
);
`;

let harness = "";
const assets: Record<string, { body: Buffer | string; type: string }> = {};
const files = new Map<string, string>();

/** Build the runtime, the worker, the vendor files of `specs` (none: each one) and the host page. */
export async function buildAll(specs?: readonly string[]): Promise<void> {
  const [runtime, worker, vendors, tailwindLib, host] = await Promise.all([
    buildScreenRuntime(ROOT),
    buildScreenCompileWorker(ROOT),
    buildScreenVendors(ROOT, specs),
    buildScreenTailwind(ROOT),
    build({
      stdin: { contents: HARNESS, resolveDir: path.join(ROOT, "src"), loader: "tsx", sourcefile: "harness.tsx" },
      bundle: true,
      write: false,
      format: "iife",
      platform: "browser",
      jsx: "automatic",
      alias: { "@": path.join(ROOT, "src") },
      define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
      logLevel: "silent",
    }),
  ]);
  harness = host.outputFiles[0].text;
  const manifest = { version: runtime.version, runtime: "runtime.js", css: "kit.css", mainCss: "kit-main.css" };
  assets["/studio/screen/manifest.json"] = { body: JSON.stringify(manifest), type: "application/json" };
  assets["/studio/screen/runtime.js"] = { body: runtime.js, type: "text/javascript" };
  assets["/studio/screen/kit.css"] = { body: runtime.css, type: "text/css" };
  assets["/studio/screen/kit-main.css"] = { body: runtime.mainCss, type: "text/css" };
  assets["/studio/screen/compile-worker.js"] = { body: worker, type: "text/javascript" };
  assets["/studio/screen/esbuild.wasm"] = { body: fs.readFileSync(path.join(ROOT, "node_modules/esbuild-wasm/esbuild.wasm")), type: "application/wasm" };
  assets["/studio/screen/screen-tailwind.js"] = { body: tailwindLib, type: "text/javascript" };
  assets["/studio/screen/screen-tailwind.css"] = { body: screenTailwindInput(ROOT), type: "text/css" };
  assets["/studio/screen/kit-classes.json"] = { body: JSON.stringify(kitClassNames(runtime.css)), type: "application/json" };
  const vendorManifest: { vendors: Record<string, { file: string; version: string; sha256: string; bytes: number }> } = { vendors: {} };
  for (const v of vendors) {
    const file = `${v.spec.replace(/^@/, "").replace(/\//g, "__")}.js`;
    assets[`/studio/screen/vendor/${file}`] = { body: v.js, type: "text/javascript" };
    vendorManifest.vendors[v.spec] = { file, version: v.version, sha256: v.sha256, bytes: Buffer.byteLength(v.js) };
    files.set(file, v.spec);
  }
  assets["/studio/screen/vendor/manifest.json"] = { body: JSON.stringify(vendorManifest), type: "application/json" };
  assets["/host.css"] = { body: runtime.css, type: "text/css" };
}

export interface Run {
  /** Each console error and page error of the page and of its frames. */
  errors: string[];
  /** Each console warning, for the report of a run. */
  warnings: string[];
  /** The libraries whose vendor file the page asked for. */
  vendors: string[];
  /** Each request that left the one origin. */
  outside: string[];
}

export async function open(
  page: Page, screen: Record<string, string>, mode: "light" | "dark", objects?: Record<string, unknown[]>,
): Promise<{ run: Run; frame: Frame }> {
  const run: Run = { errors: [], warnings: [], vendors: [], outside: [] };
  page.on("pageerror", (e) => run.errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error") run.errors.push(m.text());
    if (m.type() === "warning") run.warnings.push(m.text());
  });
  // Each document, the frame too, keeps what its CSP refuses, from its first script.
  await page.addInitScript(() => {
    const w = window as unknown as { __csp: string[] };
    w.__csp = [];
    document.addEventListener("securitypolicyviolation", (e) => w.__csp.push(`${e.violatedDirective} ${e.blockedURI}`));
  });
  await page.setViewportSize({ width: 1100, height: 1000 });
  await page.route(`${ORIGIN}/**`, async (route) => {
    const u = new URL(route.request().url());
    if (u.pathname === "/") {
      const data = JSON.stringify({ files: screen, mode, objects }).replace(/</g, "\\u003c");
      const html =
        `<!doctype html><html class="${mode}"><head><meta charset="utf-8">` +
        `<link rel="icon" href="data:,">` +
        `<link rel="stylesheet" href="/host.css"><style>:root{color-scheme:${mode};\n${appTokenCss(THEME, mode, "  ", "classic")}\n}</style></head>` +
        `<body class="bg-background text-foreground"><div id="root"></div>` +
        `<script>window.__harness = ${data};</script>` +
        `<script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return route.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    const file = u.pathname.split("/studio/screen/vendor/")[1];
    if (file && file !== "manifest.json") run.vendors.push(files.get(file) ?? file);
    const a = assets[u.pathname];
    if (a) return route.fulfill({ status: 200, contentType: a.type, body: a.body });
    return route.fulfill({ status: 404, contentType: "text/plain", body: "not here" });
  });
  await page.route((u) => !u.href.startsWith(ORIGIN) && !/^(about|data|blob):/.test(u.href), (route) => {
    run.outside.push(route.request().url());
    return route.abort();
  });
  await page.goto(`${ORIGIN}/`);
  const handle = await page.locator("#c-flow iframe").elementHandle({ timeout: 90_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error("no frame");
  return { run, frame };
}

export async function clean(page: Page, frame: Frame, run: Run): Promise<void> {
  const srcdoc = await page.locator("#c-flow iframe").getAttribute("srcdoc");
  expect(srcdoc).toContain(`content="${FRAME_CSP}"`);
  expect(await frame.evaluate(() => (window as unknown as { __csp: string[] }).__csp)).toEqual([]);
  expect(run.errors).toEqual([]);
  expect(run.outside).toEqual([]);
  if (run.warnings.length) console.log(`console warnings:\n${run.warnings.join("\n")}`);
}

export const style = (frame: Frame, selector: string, prop: string) =>
  frame.locator(selector).first().evaluate((el, p) => getComputedStyle(el).getPropertyValue(p), prop);

export async function centre(frame: Frame, selector: string): Promise<{ x: number; y: number }> {
  const box = await frame.locator(selector).first().boundingBox();
  if (!box) throw new Error(`no box for ${selector}`);
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

export async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }): Promise<void> {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(to.x, to.y, { steps: 12 });
  await page.mouse.up();
}
