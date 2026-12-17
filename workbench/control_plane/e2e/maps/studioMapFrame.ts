/**
 * A map in a screen frame, end to end in a real browser (STU-MAPS MAPS-1a done-when 3 and 4, task 6291).
 *
 * The body of two specs: `e2e/studio-map-frame.spec.ts` runs it in the `ci` project of pr-check (Chromium), and
 * `e2e/maps/studio-map-frame.browsers.ts` runs it in Chromium, Firefox and WebKit (`e2e/maps-browsers.config.ts`).
 *
 * No dev server is used. `page.route` serves one origin: a host page that bundles the REAL `CustomScreen` (so the
 * real `SandboxedHtml`, `ccBridge.ts` and `screenCompile.ts`), with the code-first fact and the `studio_maps` fact on.
 * The runtime, the compile worker and the two vendor files of the map (`maplibre-gl` and `@cc/ui/maps`) come from
 * `frameBuild.ts`, as the build step writes them. The map paths answer from the fixture street map file of 11c and
 * the built boundary files (`mapAnswerer` of `mapHarness.ts`).
 *
 * The screen imports `@cc/ui/maps` and draws three markers, one route and the India outline. It also imports
 * `maplibre-gl`, only to keep each map in `window.__maps`, so the test can read what MapLibre drew. Then it tries a
 * fetch from the frame, and a fetch from a worker that it starts itself. Both must fail.
 *
 * Set `STUDIO_MAP_SHOTS=<dir>` to write the captures of the visual review (light, dark, 390 px).
 */
import fs from "node:fs";
import path from "node:path";

import { build } from "esbuild";
import { expect, test, type Frame, type Page, type Request } from "@playwright/test";

import {
  buildScreenCompileWorker,
  buildScreenRuntime,
  buildScreenTailwind,
  buildScreenVendors,
  kitClassNames,
  screenTailwindInput,
} from "../../src/lib/studio/frameBuild";
import { appTokenCss } from "../../src/lib/theme/app-tokens";
import { SCREEN_MAP_CSP } from "../../src/lib/theme/sandbox-frame";
import { THEME } from "../../src/lib/theme/themes";
import { mapAnswerer, WEBGL_ARGS } from "./mapHarness";

const ROOT = path.resolve(__dirname, "..", "..");
// A secure origin: the compile cache needs `crypto.subtle`. `page.route` serves it, so no server listens.
const ORIGIN = "http://localhost:3991";
const SHOTS = process.env.STUDIO_MAP_SHOTS;

/** The two paths that only the probes of the network ask for. The harness answers each one, with CORS open. */
const PROBE_FRAME = "/csp-probe/frame";
const PROBE_WORKER = "/csp-probe/worker";

/** The screen: three markers, one route, our street map, and the two probes of the network. */
export const MAP_SCREEN = {
  "index.tsx": [
    'import { useEffect, useState } from "react";',
    'import * as ml from "maplibre-gl";',
    'import { MapView } from "@cc/ui/maps";',
    "",
    "// Test code only: keep each map that MapLibre makes, so the test can read its features.",
    "const w = window as unknown as { __maps: unknown[] };",
    "w.__maps = [];",
    "const proto = ml.Map.prototype as unknown as { on: (...a: unknown[]) => unknown };",
    "const on = proto.on;",
    "proto.on = function (this: unknown, ...a: unknown[]) {",
    "  if (!w.__maps.includes(this)) w.__maps.push(this);",
    "  return on.apply(this, a);",
    "};",
    "",
    "const MARKERS = [",
    '  { id: "blr", lat: 12.97, lng: 77.59, label: "Bengaluru" },',
    '  { id: "maa", lat: 13.08, lng: 80.27, label: "Chennai" },',
    '  { id: "hyd", lat: 17.39, lng: 78.49, label: "Hyderabad" },',
    "];",
    'const ROUTES = [{ id: "trip", line: [[77.59, 12.97], [78.49, 17.39], [80.27, 13.08]] as [number, number][] }];',
    "const VIEW = { lat: 18, lng: 79, zoom: 4.1 };",
    "",
    "async function probes(): Promise<[string, string]> {",
    "  let frame = \"\";",
    // no-cors, on a path that only the probe asks for and that the harness answers with Access-Control-Allow-Origin.
    // So CORS cannot block it: only connect-src can (review fix round 1).
    `  try { await fetch("${ORIGIN}${PROBE_FRAME}", { mode: "no-cors" }); frame = "resolved"; } catch { frame = "blocked"; }`,
    "  let worker = \"\";",
    "  try {",
    `    const src = 'fetch("${ORIGIN}${PROBE_WORKER}", { mode: "no-cors" }).then(function(){postMessage("resolved")},function(){postMessage("blocked")})';`,
    '    const wk = new Worker(URL.createObjectURL(new Blob([src], { type: "text/javascript" })));',
    "    worker = await new Promise<string>((resolve) => {",
    "      wk.onmessage = (e) => resolve(String(e.data));",
    '      wk.onerror = () => resolve("no worker");',
    '      setTimeout(() => resolve("timeout"), 5000);',
    "    });",
    "  } catch {",
    '    worker = "no worker";',
    "  }",
    "  return [frame, worker];",
    "}",
    "",
    "export default function Sites() {",
    '  const [probe, setProbe] = useState<[string, string]>(["", ""]);',
    "  useEffect(() => { void probes().then(setProbe); }, []);",
    "  return (",
    '    <div className="flex flex-col gap-2 p-3">',
    '      <MapView markers={MARKERS} routes={ROUTES} view={VIEW} cluster={false} height={420} label="Our sites" />',
    '      <p data-probe="" data-frame={probe[0]} data-worker={probe[1]} className="text-xs text-muted-foreground">Three sites</p>',
    "    </div>",
    "  );",
    "}",
    "",
  ].join("\n"),
};

const HARNESS = `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { ThemeProvider } from "next-themes";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { makeSampleDoor } from "@/lib/studio/sampleDoor";
import { __setStudioCodeFirstForTests, __setStudioMapsForTests } from "@/lib/shell/shellPrefs";

const H = window.__harness;
__setStudioCodeFirstForTests(true);
__setStudioMapsForTests(H.maps);
const door = makeSampleDoor(undefined, undefined, 5);
const navigate = () => undefined;
function Page() {
  return h("div", { className: "p-3", style: { maxWidth: H.width - 24 } },
    h("section", { id: "c-map", className: "rounded-xl border border-border bg-card p-3" },
      h(ScreenCellBoundary, null, h(CustomScreen, { screenId: "sites", files: H.files, door, onNavigate: navigate, author: true }))));
}
createRoot(document.getElementById("root")).render(
  h(ThemeProvider, { attribute: "class", defaultTheme: H.mode, forcedTheme: H.mode, enableSystem: false }, h(Page)),
);
`;

interface Asset {
  body: Buffer | string;
  type: string;
}
const assets: Record<string, Asset> = {};
let harness = "";

/** Build the runtime, the worker, the two vendor files of the map and the host page. Slow (about a minute). */
async function buildAll(): Promise<void> {
  const [runtime, worker, vendors, tailwindLib, host] = await Promise.all([
    buildScreenRuntime(ROOT),
    buildScreenCompileWorker(ROOT),
    buildScreenVendors(ROOT, ["maplibre-gl", "@cc/ui/maps"]),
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
  }
  assets["/studio/screen/vendor/manifest.json"] = { body: JSON.stringify(vendorManifest), type: "application/json" };
  assets["/host.css"] = { body: runtime.css, type: "text/css" };
}

interface Seen {
  url: string;
  path: string;
  fromFrame: boolean;
}

async function open(page: Page, mode: "light" | "dark", width: number, maps = true): Promise<{ seen: Seen[]; errors: string[] }> {
  const seen: Seen[] = [];
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r: Request) => {
    let fromFrame = false;
    try {
      fromFrame = r.frame() !== page.mainFrame();
    } catch {
      fromFrame = true; // a request of a worker has no frame. The compile worker asks for its assets on our host.
    }
    const u = new URL(r.url());
    seen.push({ url: r.url(), path: u.protocol.startsWith("http") ? u.pathname : u.protocol, fromFrame });
  });
  await page.setViewportSize({ width, height: 900 });
  const answerMap = mapAnswerer();
  await page.route(`${ORIGIN}/**`, async (route) => {
    const u = new URL(route.request().url());
    if (u.pathname === "/") {
      const data = JSON.stringify({ files: MAP_SCREEN, mode, width, maps }).replace(/</g, "\\u003c");
      const html =
        `<!doctype html><html class="${mode === "light" ? "light" : ""}"><head><meta charset="utf-8">` +
        `<link rel="stylesheet" href="/host.css"><style>:root{color-scheme:${mode};\n${appTokenCss(THEME, mode, "  ", "classic")}\n}</style></head>` +
        `<body class="bg-background text-foreground"><div id="root"></div>` +
        `<script>window.__harness = ${data};</script>` +
        // MAPS-1a D2: the parent opens a credit with window.open. The stub keeps each open, and opens no tab.
        `<script>window.__opened=[];window.open=function(u,t,f){window.__opened.push([String(u),String(t),String(f)]);return null;};</script>` +
        `<script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return route.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    if (await answerMap(route, u)) return;
    // A probe that reaches the network gets an answer that any origin may read. So only the CSP can stop it.
    if (u.pathname.startsWith("/csp-probe/")) {
      return route.fulfill({ status: 200, contentType: "text/plain", headers: { "Access-Control-Allow-Origin": "*" }, body: "reached" });
    }
    const a = assets[u.pathname];
    if (a) return route.fulfill({ status: 200, contentType: a.type, body: a.body });
    return route.fulfill({ status: 404, contentType: "text/plain", body: "not here" });
  });
  await page.route((u) => !u.href.startsWith(ORIGIN) && !/^(about|data|blob):/.test(u.href), (route) => {
    seen.push({ url: route.request().url(), path: "OUTSIDE", fromFrame: false });
    return route.abort();
  });
  await page.goto(`${ORIGIN}/`);
  return { seen, errors };
}

async function screenFrame(page: Page): Promise<Frame> {
  const handle = await page.locator("#c-map iframe").elementHandle({ timeout: 60_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error("no frame in the map cell");
  return frame;
}

/** Evaluate with the first map of the frame. */
function withMap<T>(frame: Frame, fn: string): Promise<T> {
  return frame.evaluate((src) => {
    const map = (window as unknown as { __maps: unknown[] }).__maps[0];
    return new Function("map", `return (${src})(map)`)(map) as T;
  }, fn);
}

async function ready(frame: Frame): Promise<void> {
  await expect(frame.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "ready", { timeout: 60_000 });
  await frame.waitForFunction(() => {
    const m = (window as unknown as { __maps: { loaded(): boolean; areTilesLoaded(): boolean }[] }).__maps[0];
    return Boolean(m && m.loaded() && m.areTilesLoaded());
  }, null, { timeout: 60_000 });
}

/**
 * The count of distinct colours of a capture: a canvas that drew nothing holds one or two. The host page decodes the
 * PNG, so the spec needs no image package.
 */
function colours(page: Page, png: Buffer): Promise<number> {
  return page.evaluate(async (b64) => {
    const img = new Image();
    img.src = `data:image/png;base64,${b64}`;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.naturalWidth;
    c.height = img.naturalHeight;
    const ctx = c.getContext("2d") as CanvasRenderingContext2D;
    ctx.drawImage(img, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    const seen = new Set<number>();
    for (let i = 0; i < d.length; i += 4 * 7) seen.add((d[i] << 16) | (d[i + 1] << 8) | d[i + 2]);
    return seen.size;
  }, png.toString("base64"));
}

/** Register the tests. `webgl` adds the SwiftShader launch arguments of the spike, for a Chromium with no GPU. */
export function defineStudioMapFrameTests(opts: { webgl: boolean }): void {
  if (opts.webgl) {
    test.use({
      launchOptions: {
        args: WEBGL_ARGS,
        ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
      },
    });
  }
  test.describe.configure({ mode: "serial" });
  test.beforeAll(async () => {
    test.setTimeout(240_000);
    await buildAll();
  });

  test("3: the screen draws our street map through cc.maps.tile, and the frame reaches no network", async ({ page }) => {
    test.setTimeout(180_000);
    const { seen, errors } = await open(page, "light", 1100);
    const frame = await screenFrame(page);

    // D2: the frame has the CSP of the map fact, and nothing more.
    const csp = await page.locator("#c-map iframe").getAttribute("srcdoc");
    expect(csp).toContain(`content="${SCREEN_MAP_CSP}"`);

    await ready(frame);
    const drawn = await withMap<Record<string, number | boolean>>(
      frame,
      `(map) => ({
        street: map.queryRenderedFeatures({ layers: ["earth", "water"] }).length,
        streetLoaded: map.isSourceLoaded("protomaps"),
        townIcons: map.queryRenderedFeatures({ layers: ["places_locality"] }).length,
        sprite: map.hasImage("townspot"),
        labels: map.queryRenderedFeatures({ layers: ["cc-point-labels"] }).length,
        points: map.queryRenderedFeatures({ layers: ["cc-points"] }).length,
        route: map.queryRenderedFeatures({ layers: ["cc-route"] }).length,
        outline: map.queryRenderedFeatures({ layers: ["cc-outline"] }).length,
        zoom: map.getZoom(),
        debug: JSON.stringify({ c: map.getCenter(), w: map.getCanvas().width, h: map.getCanvas().height, cw: map.getContainer().clientWidth, ch: map.getContainer().clientHeight, src: map.querySourceFeatures("cc-markers").length, pts: map.queryRenderedFeatures({ layers: ["cc-points"] }).map((f) => f.properties.id) }),
      })`,
    );
    // A vector tile of the street map drew (Protomaps schema, through the lane).
    expect(drawn.streetLoaded).toBe(true);
    expect(drawn.street as number).toBeGreaterThan(0);
    // A sprite icon: the town dots of the style draw below zoom 8, from the sprite that came through the lane.
    expect(drawn.sprite).toBe(true);
    expect(drawn.zoom as number).toBeLessThan(8);
    expect(drawn.townIcons as number).toBeGreaterThan(0);
    // A glyph label: a name of a point, in the local Noto Sans Regular. A name that collides does not draw (11c), so
    // at this zoom Chennai and Bengaluru keep one name between them.
    expect(drawn.labels as number).toBeGreaterThan(0);
    expect(drawn.points, String(drawn.debug)).toBe(3);
    expect(drawn.route as number).toBeGreaterThan(0);
    // The official outline of India, from the boundary kind of the lane (CRX rule 7).
    expect(drawn.outline as number).toBeGreaterThan(0);
    // The credit line, always in view.
    await expect(frame.locator("[data-map-credit]")).toContainText("OpenStreetMap");
    await expect(frame.locator("[data-map-credit]")).toBeVisible();
    // The canvas drew a map, not a blank box.
    const shot = await frame.locator("canvas.maplibregl-canvas").screenshot();
    expect(await colours(page, shot)).toBeGreaterThan(20);

    // Each byte came through the parent: it asked our own host for each kind, and the frame asked for nothing.
    const parent = seen.filter((s) => !s.fromFrame).map((s) => s.path);
    expect(parent.some((p) => /^\/api\/maps\/tiles\/\d+\/\d+\/\d+$/.test(p)), "a tile through the lane").toBe(true);
    expect(parent).toContain("/api/maps/boundary/india-outline");
    expect(parent.some((p) => p.startsWith("/maps/glyphs/Noto%20Sans%20Regular/")), "a glyph range through the lane").toBe(true);
    expect(parent.some((p) => /^\/maps\/sprites\/light(@2x)?\.png$/.test(p)), "the sprite through the lane").toBe(true);
    // A `blob:` or `data:` URL names memory of the frame, not the network. WebKit reports the load of the blob: worker.
    const fromFrame = seen.filter((s) => s.fromFrame && !s.path.startsWith("/studio/screen/") && !/^(blob|data):/.test(s.url));
    expect(fromFrame, "a request of the frame or of one of its workers").toEqual([]);
    expect(seen.filter((s) => s.path === "OUTSIDE")).toEqual([]);

    // connect-src 'none' holds: a fetch from the frame fails, and so does a fetch from a worker that it starts. Each
    // probe is no-cors to a path with open CORS, so a refusal can come from the CSP only. And no probe reached the
    // network. Mutation: open connect-src in SCREEN_MAP_CSP (`connect-src *`) -> red.
    const probe = frame.locator("[data-probe]");
    await expect(probe).toHaveAttribute("data-frame", "blocked", { timeout: 15_000 });
    await expect(probe).toHaveAttribute("data-worker", "blocked", { timeout: 15_000 });
    await page.waitForTimeout(500);
    expect(seen.filter((s) => s.path.startsWith("/csp-probe/")), "a probe that reached the network").toEqual([]);

    // Done-when 13: a click on a credit link in the frame opens its fixed href in the parent, with noopener. The frame
    // has no allow-popups, so the kit calls cc.maps.openCredit, and the click of the member lets the parent open it.
    await frame.getByRole("link", { name: "© OpenStreetMap" }).click();
    await expect
      .poll(() => page.evaluate(() => (window as unknown as { __opened: string[][] }).__opened))
      .toEqual([["https://www.openstreetmap.org/copyright", "_blank", "noopener,noreferrer"]]);
    expect(errors).toEqual([]);

    if (SHOTS) {
      fs.mkdirSync(SHOTS, { recursive: true });
      await page.locator("#c-map").screenshot({ path: path.join(SHOTS, "map-frame-light.png") });
    }
  });

  test("3: the map draws in dark too, and at 390 px", async ({ page }) => {
    test.setTimeout(180_000);
    for (const [mode, width] of [["dark", 1100], ["light", 390]] as const) {
      const { errors } = await open(page, mode, width);
      const frame = await screenFrame(page);
      await ready(frame);
      const points = await withMap<number>(frame, `(map) => map.queryRenderedFeatures({ layers: ["cc-points"] }).length`);
      expect(points).toBeGreaterThan(0);
      await expect(frame.locator("[data-map-credit]")).toBeVisible();
      expect(errors).toEqual([]);
      if (SHOTS) await page.locator("#c-map").screenshot({ path: path.join(SHOTS, `map-frame-${mode}-${width}.png`) });
    }
  });

  test("1: with the maps fact off, the frame keeps FRAME_CSP and the compile refuses the map import", async ({ page }) => {
    test.setTimeout(120_000);
    await open(page, "light", 1100, false);
    await expect(page.locator("#c-map [data-screen-state=failed]")).toBeVisible({ timeout: 60_000 });
    await expect(page.locator("#c-map [data-screen-problems]")).toContainText('may not import "maplibre-gl"');
    await expect(page.locator("#c-map iframe")).toHaveCount(0);
  });
}
