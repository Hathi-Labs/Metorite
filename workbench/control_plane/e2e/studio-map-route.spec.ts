/**
 * A road route in a screen, saved on a record, in the `ci` project of pr-check (STU-MAPS MAPS-2 done-when 7 and 13,
 * task 6250).
 *
 * No dev server is used. `page.route` serves one origin: a host page that bundles the REAL `CustomScreen` (so the
 * real `SandboxedHtml`, `ccBridge.ts`, the kit `@cc/ui/maps` and `MapView`), with the code-first, map and route facts
 * on. The card of a write is the real card of L1c (`useScreenAsk`). The door of the host:
 *
 * - `route` is the real page fetch of a route (`fetchRoute`), so the request goes to `/api/maps/route`. The spec
 *   answers it as the gateway does, from a fake provider: a road line between the two points.
 * - `read` and the spend of a write go to a store that this spec keeps in Node, so a reload of the page keeps the
 *   saved record.
 *
 * The screen is "Fibre route length": the member clicks two points, sees the route along the roads with its road
 * distance and drive time, clicks Save, approves the card, and the record keeps `length_m`, `drive_s` and
 * `route_line`. After a reload, the screen shows the saved distance and draws the saved line.
 *
 * Set `STUDIO_MAP_ROUTE_SHOTS=<dir>` to write the captures of the visual review (light and dark).
 */
import fs from "node:fs";
import path from "node:path";

import { build } from "esbuild";
import { expect, test, type Frame, type Page } from "@playwright/test";

import { encodeLine } from "../src/lib/maps/geo";
import {
  buildScreenCompileWorker,
  buildScreenRuntime,
  buildScreenTailwind,
  buildScreenVendors,
  kitClassNames,
  screenTailwindInput,
} from "../src/lib/studio/frameBuild";
import { appTokenCss } from "../src/lib/theme/app-tokens";
import { THEME } from "../src/lib/theme/themes";
import { mapAnswerer, WEBGL_ARGS } from "./maps/mapHarness";

const ROOT = path.resolve(__dirname, "..");
const ORIGIN = "http://localhost:3993";
const SHOTS = process.env.STUDIO_MAP_ROUTE_SHOTS;
const ASK_RID = "6250c0de-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
const CREDIT = "Route by openrouteservice (HeiGIT), OpenStreetMap contributors";

/** The screen of the app "Fibre route length", as Mira writes it with the kit of MAPS-2. */
const ROUTE_SCREEN = {
  "index.tsx": [
    'import { useEffect, useState } from "react";',
    'import * as ml from "maplibre-gl";',
    'import { MapView, RouteSummary, formatDistance, useRoute } from "@cc/ui/maps";',
    'import { Button, type StudioDataDoor } from "@cc/ui/blocks";',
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
    "type P = { lat: number; lng: number };",
    "type Saved = { id: string; length_m?: number; drive_s?: number; route_line?: string };",
    "// The one tile of the fixture street map over Bengaluru (12/2930/1899) spans 77.52 to 77.61 east and",
    "// 12.90 to 12.99 north. At zoom 14 the view stays on it, so no part of the map is blank.",
    "const VIEW = { lat: 12.942, lng: 77.5635, zoom: 14 };",
    "",
    "export default function FibreRoute({ door }: { door: StudioDataDoor }) {",
    "  const [points, setPoints] = useState<P[]>([]);",
    "  const [saved, setSaved] = useState<Saved | null>(null);",
    '  const [note, setNote] = useState("");',
    '  const [profile, setProfile] = useState<"car" | "walk">("car");',
    "  const { result, error, busy } = useRoute(points, profile);",
    "  useEffect(() => {",
    '    door.read({ action: "object:fibre_route.list" }).then((rows) => setSaved((rows[0] as Saved) ?? null), () => setSaved(null));',
    "  }, [door]);",
    "  const pick = (p: P) => setPoints((ps) => (ps.length >= 2 ? [p] : [...ps, p]));",
    "  const save = () => {",
    "    if (!result || !saved) return;",
    '    door.run("object:fibre_route.update", { id: saved.id, data: { length_m: result.distance_m, drive_s: result.duration_s, route_line: result.line } })',
    '      .then((r) => setNote(r.ok ? "Saved to the record." : "Not saved: " + (r.message || "")));',
    "  };",
    '  const line = result?.line ?? (typeof saved?.route_line === "string" && saved.route_line ? saved.route_line : null);',
    '  const markers = points.map((p, i) => ({ id: "p" + i, lat: p.lat, lng: p.lng, label: i === 0 ? "Start" : "End" }));',
    '  const length = typeof saved?.length_m === "number" ? saved.length_m : null;',
    "  return (",
    '    <div className="flex flex-col gap-3 p-3">',
    '      <p className="text-sm text-muted-foreground">Click a start and an end on the map.</p>',
    '      <MapView markers={markers} routes={line ? [{ id: "route", line }] : []} onMapClick={pick} view={VIEW} fit="none" cluster={false} height={380} emptyText="Click two points to see the road route." label="Fibre route" />',
    '      <div className="flex gap-2">',
    '        <Button data-car="" size="sm" variant={profile === "car" ? "primary" : "secondary"} onClick={() => setProfile("car")}>By car</Button>',
    '        <Button data-walk="" size="sm" variant={profile === "walk" ? "primary" : "secondary"} onClick={() => setProfile("walk")}>On foot</Button>',
    "      </div>",
    "      <RouteSummary result={result} />",
    '      {busy ? <p data-route-busy="" className="text-sm text-muted-foreground">Finding the road route…</p> : null}',
    '      {error ? <p data-route-error="" className="text-sm text-foreground">{error}</p> : null}',
    '      <div className="flex items-center gap-3">',
    '        <Button data-save="" onClick={save} disabled={!result || !saved}>Save the route</Button>',
    '        <p data-note={note} className="text-sm text-muted-foreground">{note}</p>',
    "      </div>",
    '      <p data-saved={length === null ? "" : String(length)} className="text-sm text-foreground">',
    '        {length === null ? "No route saved yet." : "Saved: " + formatDistance(length) + " by road"}',
    "      </p>",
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
import { useScreenAsk } from "@/components/studio/ScreenAskCard";
import { fetchRoute } from "@/lib/maps/host";
import { __setStudioCodeFirstForTests, __setStudioMapsForTests, __setStudioMapsRouteForTests } from "@/lib/shell/shellPrefs";

const H = window.__harness;
__setStudioCodeFirstForTests(true);
__setStudioMapsForTests(true);
__setStudioMapsRouteForTests(H.route);
const w = window;
w.__pending = {};
// The door of a live app, with its store in the test: a reload keeps each saved record.
const door = {
  scope: "fibre:live",
  read: async () => (await fetch("/store/rows")).json(),
  run: async () => ({ ok: false, message: "This page stores no write with no card." }),
  ask: async (action, args) => { w.__pending[H.askRid] = [action, args]; return { state: "awaiting", requestId: H.askRid, expiresAt: null }; },
  spend: async (action, rid) => {
    const [a, args] = w.__pending[rid];
    const res = await fetch("/store/write", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: a, args }) });
    return { ok: res.ok, data: { record: { id: "f1" } }, status: res.status };
  },
  // STU-MAPS MAPS-2 D6: the real page fetch of a route, as createRealDoor gives it.
  route: (request) => fetchRoute(request),
};
const navigate = () => undefined;
function Cell() {
  const ask = useScreenAsk(door);
  return h("div", null, h(CustomScreen, { screenId: "fibre", files: H.files, door, onNavigate: navigate, onAsk: ask.onAsk }), ask.card);
}
function Page() {
  return h("div", { className: "p-3", style: { maxWidth: H.width - 24 } },
    h("section", { id: "c-route", className: "rounded-xl border border-border bg-card p-3" }, h(ScreenCellBoundary, null, h(Cell))));
}
createRoot(document.getElementById("root")).render(
  h(ThemeProvider, { attribute: "class", defaultTheme: H.mode, forcedTheme: H.mode, enableSystem: false }, h(Page)),
);
`;

const ASK_REQUEST = {
  request_id: ASK_RID, run_id: "run-1", state: "awaiting", decision: null, source: "studio", app: "studio",
  subject: null, op: "change", class: "B", client_via: null,
  card: { app_name: "Fibre route length", title: "Change a fibre route", class_line: "This change writes a record." },
  call: { method: "PATCH", body: { id: "f1", data: { length_m: 4301, drive_s: 603 } } },
  expires_at: "2099-01-01T00:00:00Z", created_at: null, decided_at: null,
};

interface Asset {
  body: Buffer | string;
  type: string;
}
const assets: Record<string, Asset> = {};
let harness = "";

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

/** The store of the test: one fibre route record. It lives in Node, so a reload of the page keeps it. */
interface Store {
  rows: Record<string, unknown>[];
  writes: { action: string; args: Record<string, unknown> }[];
  routes: unknown[];
  /** Fix round 1: the wait of the first route answer, in ms, so a second ask comes during a lookup. */
  delayFirstMs?: number;
}

/** The fake provider: a road line from the first point to the last, with a bend, as the gateway answers. */
function routeAnswer(body: { points: { lat: number; lng: number }[]; profile?: string }): Record<string, unknown> {
  const walk = body.profile === "walk";
  const [a, b] = [body.points[0], body.points[body.points.length - 1]];
  const bend: [number, number] = [b.lng, a.lat];
  const pairs: [number, number][] = [[a.lng, a.lat], [(a.lng + bend[0]) / 2, a.lat + 0.0004], bend, [b.lng, b.lat]];
  return {
    distance_m: walk ? 3_900 : 4_301, duration_s: walk ? 2_820 : 603, line: encodeLine(pairs),
    bbox: [Math.min(a.lng, b.lng), Math.min(a.lat, b.lat), Math.max(a.lng, b.lng), Math.max(a.lat, b.lat)],
    legs: [{ distance_m: 4301, duration_s: 603 }],
    steps: [{ text: "Head east on MG Road", road: "MG Road", distance_m: 2100, duration_s: 300 }],
    provider: "openrouteservice", at: "2026-12-13T10:00:00Z", attribution: CREDIT,
  };
}

async function open(page: Page, store: Store, opts: { mode?: "light" | "dark"; width?: number; route?: boolean } = {}): Promise<void> {
  const { mode = "light", width = 1100, route = true } = opts;
  await page.setViewportSize({ width, height: 1000 });
  const answerMap = mapAnswerer();
  await page.route(`${ORIGIN}/**`, async (r) => {
    const u = new URL(r.request().url());
    if (u.pathname === "/") {
      const data = JSON.stringify({ files: ROUTE_SCREEN, mode, width, route, askRid: ASK_RID }).replace(/</g, "\\u003c");
      const html =
        `<!doctype html><html class="${mode === "light" ? "light" : ""}"><head><meta charset="utf-8">` +
        `<link rel="stylesheet" href="/host.css"><style>:root{color-scheme:${mode};\n${appTokenCss(THEME, mode, "  ", "classic")}\n}</style></head>` +
        `<body class="bg-background text-foreground"><div id="root"></div>` +
        `<script>window.__harness = ${data};</script>` +
        `<script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return r.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    if (u.pathname === "/api/maps/route" && r.request().method() === "POST") {
      const body = r.request().postDataJSON() as { points: { lat: number; lng: number }[]; profile?: string };
      store.routes.push(body);
      if (store.delayFirstMs && store.routes.length === 1) await new Promise((w) => setTimeout(w, store.delayFirstMs));
      return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(routeAnswer(body)) });
    }
    if (await answerMap(r, u)) return;
    if (u.pathname === "/store/rows") return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(store.rows) });
    if (u.pathname === "/store/write" && r.request().method() === "POST") {
      const write = r.request().postDataJSON() as Store["writes"][number];
      store.writes.push(write);
      const data = (write.args.data ?? {}) as Record<string, unknown>;
      store.rows = store.rows.map((row) => (row.id === write.args.id ? { ...row, ...data } : row));
      return r.fulfill({ status: 200, contentType: "application/json", body: "{}" });
    }
    if (u.pathname.startsWith("/api/agent-access/requests/")) {
      if (u.pathname.endsWith("/decision")) {
        const d = r.request().postDataJSON() as { decision: string };
        return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ state: d.decision === "approve" ? "approved" : "declined" }) });
      }
      return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(ASK_REQUEST) });
    }
    const a = assets[u.pathname];
    if (a) return r.fulfill({ status: 200, contentType: a.type, body: a.body });
    return r.fulfill({ status: 404, contentType: "text/plain", body: "not here" });
  });
  await page.route((u) => !u.href.startsWith(ORIGIN) && !/^(about|data|blob):/.test(u.href), (r) => r.abort());
  await page.goto(`${ORIGIN}/`);
}

async function screenFrame(page: Page): Promise<Frame> {
  const handle = await page.locator("#c-route iframe").elementHandle({ timeout: 60_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error("no frame in the route cell");
  return frame;
}

async function ready(frame: Frame): Promise<void> {
  await expect(frame.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "ready", { timeout: 60_000 });
  await frame.waitForFunction(() => {
    const m = (window as unknown as { __maps: { loaded(): boolean }[] }).__maps[0];
    return Boolean(m && m.loaded());
  }, null, { timeout: 60_000 });
}

function routeFeatures(frame: Frame): Promise<number> {
  return frame.evaluate(() => {
    const m = (window as unknown as { __maps: { queryRenderedFeatures(o: unknown): unknown[] }[] }).__maps[0];
    return m.queryRenderedFeatures({ layers: ["cc-route"] }).length;
  });
}

/** Click two points on the canvas of the map of the frame. */
async function pickTwo(frame: Frame): Promise<void> {
  const canvas = frame.locator("canvas.maplibregl-canvas");
  const box = (await canvas.boundingBox())!;
  await canvas.click({ position: { x: box.width * 0.28, y: box.height * 0.35 } });
  await canvas.click({ position: { x: box.width * 0.72, y: box.height * 0.68 } });
}

test.use({
  launchOptions: {
    args: WEBGL_ARGS,
    ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
  },
});
test.describe.configure({ mode: "serial" });
test.beforeAll(async () => {
  test.setTimeout(240_000);
  await buildAll();
});

test("7, 13: pick two points, see the road route and its distance, save it through the card, and reload", async ({ page }) => {
  test.setTimeout(240_000);
  const store: Store = { rows: [{ id: "f1", name: "MG Road to Lalbagh" }], writes: [], routes: [] };
  await open(page, store);
  let frame = await screenFrame(page);
  await ready(frame);
  await expect(frame.locator("[data-saved]")).toHaveText("No route saved yet.");
  if (SHOTS) {
    fs.mkdirSync(SHOTS, { recursive: true });
    await page.locator("#c-route").screenshot({ path: path.join(SHOTS, "route-empty-light.png") });
  }

  await pickTwo(frame);
  const summary = frame.locator("[data-route-summary]");
  await expect(summary).toBeVisible({ timeout: 20_000 });
  await expect(summary.locator("[data-route-distance]")).toHaveText("4.3 km");
  await expect(summary.locator("[data-route-time]")).toHaveText("10 min");
  // Done-when 13: the member sees who made the route.
  await expect(summary.locator("[data-route-credit]")).toHaveText(CREDIT);
  await expect.poll(() => routeFeatures(frame), { timeout: 20_000 }).toBeGreaterThan(0);
  // Only the two numbers of each point left the page, and the profile.
  expect(store.routes).toHaveLength(1);
  const asked = store.routes[0] as { points: Record<string, unknown>[]; profile: string };
  expect(Object.keys(asked).sort()).toEqual(["points", "profile"]);
  expect(asked.profile).toBe("car");
  expect(asked.points).toHaveLength(2);
  for (const p of asked.points) expect(Object.keys(p).sort()).toEqual(["lat", "lng"]);
  expect(JSON.stringify(asked)).not.toMatch(/Start|End|MG Road|Lalbagh/);
  if (SHOTS) await page.locator("#c-route").screenshot({ path: path.join(SHOTS, "route-light.png") });

  // Save: the write takes the card of L1c in the parent, and nothing stores before Approve.
  await frame.getByRole("button", { name: "Save the route" }).click();
  const card = page.locator(`#c-route [data-app-request-card="${ASK_RID}"]`);
  await expect(card).toBeVisible({ timeout: 20_000 });
  expect(store.writes).toEqual([]);
  if (SHOTS) await page.locator("#c-route").screenshot({ path: path.join(SHOTS, "route-card-light.png") });
  await page.waitForTimeout(500);
  await page.locator("#c-route [data-app-request-approve]").click();
  await expect(frame.locator("[data-note]")).toHaveAttribute("data-note", "Saved to the record.", { timeout: 20_000 });
  expect(store.writes).toHaveLength(1);
  const written = store.writes[0];
  expect(written.action).toBe("object:fibre_route.update");
  expect(written.args.id).toBe("f1");
  const data = written.args.data as Record<string, unknown>;
  expect(data.length_m).toBe(4301);
  expect(data.drive_s).toBe(603);
  expect(typeof data.route_line).toBe("string");

  // After a reload, the record shows the saved distance, and the map draws the saved line. No new lookup runs.
  await page.reload();
  frame = await screenFrame(page);
  await ready(frame);
  await expect(frame.locator("[data-saved]")).toHaveAttribute("data-saved", "4301", { timeout: 20_000 });
  await expect(frame.locator("[data-saved]")).toHaveText("Saved: 4.3 km by road");
  await expect.poll(() => routeFeatures(frame), { timeout: 20_000 }).toBeGreaterThan(0);
  expect(store.routes).toHaveLength(1);
  if (SHOTS) await page.locator("#c-route").screenshot({ path: path.join(SHOTS, "route-saved-light.png") });
});

// Fix round 1 (P1). Mutation run on 2026-12-13: refuse a route while one runs (`runtime_busy`) -> red.
test("a new profile during a lookup waits in the slot of the parent, and the screen gets its route", async ({ page }) => {
  test.setTimeout(180_000);
  const store: Store = { rows: [{ id: "f1" }], writes: [], routes: [], delayFirstMs: 2_500 };
  await open(page, store);
  const frame = await screenFrame(page);
  await ready(frame);
  await pickTwo(frame);
  await expect(frame.locator("[data-route-busy]")).toBeVisible({ timeout: 20_000 });
  await frame.getByRole("button", { name: "On foot" }).click();
  const summary = frame.locator("[data-route-summary]");
  await expect(summary.locator("[data-route-distance]")).toHaveText("3.9 km", { timeout: 20_000 });
  await expect(summary.locator("[data-route-time]")).toHaveText("47 min");
  await expect(frame.locator("[data-route-error]")).toHaveCount(0);
  expect((store.routes as { profile: string }[]).map((r) => r.profile)).toEqual(["car", "walk"]);
});

test("the route draws in dark too", async ({ page }) => {
  test.setTimeout(180_000);
  const store: Store = { rows: [{ id: "f1" }], writes: [], routes: [] };
  await open(page, store, { mode: "dark" });
  const frame = await screenFrame(page);
  await ready(frame);
  await pickTwo(frame);
  await expect(frame.locator("[data-route-summary] [data-route-distance]")).toHaveText("4.3 km", { timeout: 20_000 });
  await expect.poll(() => routeFeatures(frame), { timeout: 20_000 }).toBeGreaterThan(0);
  if (SHOTS) await page.locator("#c-route").screenshot({ path: path.join(SHOTS, "route-dark.png") });
});

test("1: off the route fact, cc.maps.route is absent: the screen says why, and nothing asks the route service", async ({ page }) => {
  test.setTimeout(180_000);
  const store: Store = { rows: [{ id: "f1" }], writes: [], routes: [] };
  await open(page, store, { route: false });
  const frame = await screenFrame(page);
  await ready(frame);
  await pickTwo(frame);
  await expect(frame.locator("[data-route-error]")).toHaveText(
    "Road routes are not turned on for this company. An admin can turn them on.", { timeout: 20_000 });
  await expect(frame.locator("[data-route-summary]")).toHaveCount(0);
  expect(await frame.evaluate(() => typeof (window as unknown as { cc: { maps: { route?: unknown } } }).cc.maps.route)).toBe("undefined");
  expect(store.routes).toEqual([]);
});
