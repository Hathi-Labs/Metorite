/**
 * A place by name in a screen, saved on a record, in the `ci` project of pr-check (STU-MAPS MAPS-3b done-when 2, 7, 8
 * and 9, task 6452).
 *
 * No dev server is used. `page.route` serves one origin: a host page that bundles the REAL `CustomScreen` (so the
 * real `SandboxedHtml`, `ccBridge.ts`, the kit `@cc/ui/maps` and `MapView`), with the code-first, map and place facts
 * on, and the route fact OFF. The card of a write is the real card of L1c (`useScreenAsk`). The door of the host:
 *
 * - `place` is the real page fetch of a place (`fetchPlace`), so the request goes to `/api/maps/place`. The spec answers
 *   it with the answers that `gateway/maps/places.py` gave for these texts on 2026-12-22 (`e2e/maps/placeAnswers.json`).
 * - `read` and the spend of a write go to a store that this spec keeps in Node, so a reload of the page keeps the
 *   saved record.
 *
 * The screen is "Site place": the member types a city or a PIN code, clicks Find place, picks a place when the name has
 * more than one, clicks Save and approves the card. The record keeps `point`, `place` and `place_kind`.
 *
 * Set `STUDIO_MAP_PLACE_SHOTS=<dir>` to write the captures of the visual review (light, dark and 390 px).
 */
import fs from "node:fs";
import path from "node:path";

import { build } from "esbuild";
import { expect, test, type Frame, type Page } from "@playwright/test";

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
import answers from "./maps/placeAnswers.json";

const ROOT = path.resolve(__dirname, "..");
const ORIGIN = "http://localhost:3994";
const SHOTS = process.env.STUDIO_MAP_PLACE_SHOTS;
const ASK_RID = "6452c0de-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
const CREDIT = "Places: GeoNames (CC BY 4.0)";

/** The screen of the app "Site places", as Mira writes it with the place rule of MAPS-3b. */
const PLACE_SCREEN = {
  "index.tsx": [
    'import { useEffect, useState } from "react";',
    'import * as ml from "maplibre-gl";',
    'import { MapView, PlaceSearch, placeMarker, placeView, type PlaceMatch } from "@cc/ui/maps";',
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
    "type Site = { id: string; name?: string; point?: { lat: number; lng: number } | null; place?: string; place_kind?: string };",
    "",
    "export default function SitePlace({ door }: { door: StudioDataDoor }) {",
    "  const [site, setSite] = useState<Site | null>(null);",
    "  const [place, setPlace] = useState<PlaceMatch | null>(null);",
    '  const [note, setNote] = useState("");',
    "  useEffect(() => {",
    '    door.read({ action: "object:site.list" }).then((rows) => setSite((rows[0] as Site) ?? null), () => setSite(null));',
    "  }, [door]);",
    "  const save = () => {",
    "    if (!place || !site) return;",
    '    door.run("object:site.update", { id: site.id, data: { point: { lat: place.lat, lng: place.lng }, place: place.label, place_kind: place.kind } })',
    '      .then((r) => setNote(r.ok ? "Saved to the record." : "Not saved: " + (r.message || "")));',
    "  };",
    "  const shown = place ? placeMarker(place) : site?.point ? placeMarker({ ...site.point, label: site.place, kind: site.place_kind }) : null;",
    "  return (",
    '    <div className="flex flex-col gap-3 p-3">',
    '      <PlaceSearch label="Where is the site?" onPick={(p) => { setPlace(p); setNote(""); }} />',
    '      <MapView markers={shown ? [shown] : []} fit="markers" {...placeView(shown)} cluster={false} height={300} emptyText="Find a place to see it on the map." label="The place of the site" />',
    '      <div className="flex items-center gap-3">',
    '        <Button data-save="" onClick={save} disabled={!place || !site}>Save the place</Button>',
    '        <p data-note={note} role="status" className="text-sm text-muted-foreground">{note}</p>',
    "      </div>",
    '      <p data-saved={site?.place ?? ""} className="text-sm text-foreground">{site?.place ? "Saved place: " + site.place : "No place saved yet."}</p>',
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
import { fetchPlace } from "@/lib/maps/host";
import { __setStudioCodeFirstForTests, __setStudioMapsForTests, __setStudioMapsPlaceForTests } from "@/lib/shell/shellPrefs";

const H = window.__harness;
__setStudioCodeFirstForTests(true);
__setStudioMapsForTests(true);
__setStudioMapsPlaceForTests(H.place);
const w = window;
w.__pending = {};
// The door of a live app, with its store in the test: a reload keeps each saved record.
const door = {
  scope: "site:live",
  read: async () => (await fetch("/store/rows")).json(),
  run: async () => ({ ok: false, message: "This page stores no write with no card." }),
  ask: async (action, args) => { w.__pending[H.askRid] = [action, args]; return { state: "awaiting", requestId: H.askRid, expiresAt: null }; },
  spend: async (action, rid) => {
    const [a, args] = w.__pending[rid];
    const res = await fetch("/store/write", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: a, args }) });
    return { ok: res.ok, data: { record: { id: "s1" } }, status: res.status };
  },
  // STU-MAPS MAPS-3b D5: the real page fetch of a place, as createRealDoor gives it.
  place: (request) => fetchPlace(request),
};
const navigate = () => undefined;
function Cell() {
  const ask = useScreenAsk(door);
  return h("div", null, h(CustomScreen, { screenId: "site", files: H.files, door, onNavigate: navigate, onAsk: ask.onAsk }), ask.card);
}
function Page() {
  return h("div", { className: "p-3", style: { maxWidth: H.width - 24 } },
    h("section", { id: "c-place", className: "rounded-xl border border-border bg-card p-3" }, h(ScreenCellBoundary, null, h(Cell))));
}
createRoot(document.getElementById("root")).render(
  h(ThemeProvider, { attribute: "class", defaultTheme: H.mode, forcedTheme: H.mode, enableSystem: false }, h(Page)),
);
`;

const ASK_REQUEST = {
  request_id: ASK_RID, run_id: "run-1", state: "awaiting", decision: null, source: "studio", app: "studio",
  subject: null, op: "change", class: "B", client_via: null,
  card: { app_name: "Site places", title: "Change a site", class_line: "This change writes a record." },
  call: { method: "PATCH", body: { id: "s1", data: { point: { lat: 24.752, lng: 84.3742 }, place: "Aurangabad, Bihar", place_kind: "city" } } },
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

/** The store of the test: one site record. It lives in Node, so a reload of the page keeps it. */
interface Store {
  rows: Record<string, unknown>[];
  writes: { action: string; args: Record<string, unknown> }[];
  /** Each request to `/api/maps/place`: its URL and its body. */
  asked: { url: string; body: unknown }[];
  /** Answer the lookup with this refusal of the gateway. */
  refuse?: { status: number; body: unknown };
}
const newStore = (over: Partial<Store> = {}): Store => ({ rows: [{ id: "s1", name: "Depot 4" }], writes: [], asked: [], ...over });

async function open(page: Page, store: Store, opts: { mode?: "light" | "dark"; width?: number; place?: boolean } = {}): Promise<void> {
  const { mode = "light", width = 1100, place = true } = opts;
  await page.setViewportSize({ width, height: 1000 });
  const answerMap = mapAnswerer();
  await page.route(`${ORIGIN}/**`, async (r) => {
    const u = new URL(r.request().url());
    if (u.pathname === "/") {
      const data = JSON.stringify({ files: PLACE_SCREEN, mode, width, place, askRid: ASK_RID }).replace(/</g, "\\u003c");
      const html =
        `<!doctype html><html class="${mode === "light" ? "light" : ""}"><head><meta charset="utf-8">` +
        `<link rel="stylesheet" href="/host.css"><style>:root{color-scheme:${mode};\n${appTokenCss(THEME, mode, "  ", "classic")}\n}</style></head>` +
        `<body class="bg-background text-foreground"><div id="root"></div>` +
        `<script>window.__harness = ${data};</script>` +
        `<script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return r.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    if (u.pathname === "/api/maps/place" && r.request().method() === "POST") {
      const body = r.request().postDataJSON() as { q: string };
      store.asked.push({ url: r.request().url(), body });
      if (store.refuse) return r.fulfill({ status: store.refuse.status, contentType: "application/json", body: JSON.stringify(store.refuse.body) });
      return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify((answers as Record<string, unknown>)[body.q] ?? answers.Xyzzyville) });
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
  const handle = await page.locator("#c-place iframe").elementHandle({ timeout: 60_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error("no frame in the place cell");
  return frame;
}

async function ready(frame: Frame): Promise<void> {
  await expect(frame.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "ready", { timeout: 60_000 });
  await frame.waitForFunction(() => {
    const m = (window as unknown as { __maps: { loaded(): boolean }[] }).__maps[0];
    return Boolean(m && m.loaded());
  }, null, { timeout: 60_000 });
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

/** The point that the map draws: its label, and whether it is hollow (`a`, an approximate point). */
function drawn(frame: Frame): Promise<{ hollow: boolean; at: [number, number] }[]> {
  return frame.evaluate(() => {
    const m = (window as unknown as { __maps: { queryRenderedFeatures(o: unknown): { properties: Record<string, unknown>; geometry: { coordinates: [number, number] } }[] }[] }).__maps[0];
    return m.queryRenderedFeatures({ layers: ["cc-points"] }).map((f) => ({ hollow: f.properties.a === 1, at: f.geometry.coordinates }));
  });
}

async function find(frame: Frame, text: string): Promise<void> {
  await frame.getByLabel("Where is the site?").fill(text);
  await frame.getByRole("button", { name: "Find place" }).click();
}

async function shot(page: Page, name: string): Promise<void> {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(700);
  await page.locator("#c-place").screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

test("2, 7, 8, 9: pick one of two cities, save its point and its words through the card, and reload", async ({ page }) => {
  test.setTimeout(240_000);
  const store = newStore();
  await open(page, store);
  let frame = await screenFrame(page);
  await ready(frame);
  await expect(frame.locator("[data-saved]")).toHaveText("No place saved yet.");
  const save = frame.getByRole("button", { name: "Save the place" });

  await find(frame, "Aurangabad");
  const choices = frame.locator("[data-place-choice]");
  await expect(choices).toHaveText(["Aurangabad, Maharashtra", "Aurangabad, Bihar"], { timeout: 20_000 });
  await expect(frame.locator("[data-place-words]")).toHaveText("More than one place has this name. Pick the right one.");
  // Done-when 8: the credit is the text of the answer, beside the choices too.
  await expect(frame.locator("[data-place-credit]")).toHaveText(CREDIT);
  // Nothing is picked, so nothing can save.
  await expect(save).toBeDisabled();
  await expect(frame.locator("[data-place-picked]")).toHaveCount(0);
  // Done-when 4: the text went in the body, and the URL holds no text.
  expect(store.asked).toEqual([{ url: `${ORIGIN}/api/maps/place`, body: { q: "Aurangabad" } }]);

  await choices.nth(1).click();
  await expect(frame.locator("[data-place-picked]")).toHaveText("Aurangabad, Bihar · The point is the centre of the city.");
  await expect.poll(() => drawn(frame), { timeout: 20_000 }).toMatchObject([{ hollow: true }]);

  // Save: the write takes the card of L1c in the parent, and nothing stores before Approve.
  await save.click();
  const card = page.locator(`#c-place [data-app-request-card="${ASK_RID}"]`);
  await expect(card).toBeVisible({ timeout: 20_000 });
  expect(store.writes).toEqual([]);
  await page.waitForTimeout(500);
  await page.locator("#c-place [data-app-request-approve]").click();
  await expect(frame.locator("[data-note]")).toHaveAttribute("data-note", "Saved to the record.", { timeout: 20_000 });
  expect(store.writes).toEqual([
    { action: "object:site.update", args: { id: "s1", data: { point: { lat: 24.752, lng: 84.3742 }, place: "Aurangabad, Bihar", place_kind: "city" } } },
  ]);

  // After a reload, the record shows its words, and the map draws the saved point, hollow. No new lookup runs.
  await page.reload();
  frame = await screenFrame(page);
  await ready(frame);
  await expect(frame.locator("[data-saved]")).toHaveText("Saved place: Aurangabad, Bihar", { timeout: 20_000 });
  await expect.poll(() => drawn(frame), { timeout: 20_000 }).toMatchObject([{ hollow: true }]);
  const [point] = await drawn(frame);
  expect(point.at[0]).toBeCloseTo(84.3742, 1);
  expect(point.at[1]).toBeCloseTo(24.752, 1);
  expect(store.asked).toHaveLength(1);
});

test("a PIN code with a point of its own is picked at once and draws full, and a new text takes it away", async ({ page }) => {
  test.setTimeout(180_000);
  const store = newStore();
  await open(page, store);
  const frame = await screenFrame(page);
  await ready(frame);
  const field = frame.getByLabel("Where is the site?");
  await field.fill("560066");
  await field.press("Enter");
  await expect(frame.locator("[data-place-picked]")).toHaveText("560066, Bengaluru, Karnataka", { timeout: 20_000 });
  await expect(frame.locator("[data-place-choice]")).toHaveCount(0);
  await expect(frame.locator("[data-place-credit]")).toHaveText(CREDIT);
  await expect.poll(() => drawn(frame), { timeout: 20_000 }).toMatchObject([{ hollow: false }]);
  await expect(frame.getByRole("button", { name: "Save the place" })).toBeEnabled();
  // The map goes to a second place too. The fit of the map runs once, so `placeView` moves it.
  await find(frame, "Bengaluru");
  await expect(frame.locator("[data-place-picked]")).toContainText("centre of the city", { timeout: 20_000 });
  await expect.poll(() => drawn(frame), { timeout: 20_000 }).toMatchObject([{ hollow: true }]);
  await page.waitForTimeout(1_100);
  await find(frame, "Aurangabad");
  await frame.locator("[data-place-choice]").first().click();
  await expect.poll(async () => Math.round((await drawn(frame))[0]?.at[0] ?? 0), { timeout: 20_000 }).toBe(75);
  // A Save never keeps the place of an older text.
  await field.fill("56006");
  await expect(frame.locator("[data-place-picked]")).toHaveCount(0);
  await expect(frame.getByRole("button", { name: "Save the place" })).toBeDisabled();
  expect(store.writes).toEqual([]);
});

test("7: an offer is not picked by itself, no match has plain words, and a refusal says what to do", async ({ page }) => {
  test.setTimeout(180_000);
  const store = newStore();
  await open(page, store);
  const frame = await screenFrame(page);
  await ready(frame);
  const save = frame.getByRole("button", { name: "Save the place" });
  // `exact: false`: one match, and it only starts with the text.
  await find(frame, "Thiruvananthap");
  await expect(frame.locator("[data-place-choice]")).toHaveText(["Thiruvananthapuram, Kerala"], { timeout: 20_000 });
  await expect(frame.locator("[data-place-words]")).toHaveText("No place has exactly this name. Pick one of these if it is the right one.");
  await expect(save).toBeDisabled();
  // One exact place outside India, with no country in the text.
  await find(frame, "Whitefield");
  await expect(frame.locator("[data-place-choice]")).toHaveText(["Whitefield, GB"], { timeout: 20_000 });
  await expect(save).toBeDisabled();
  // Two towns of one state share a label, so each shows its numbers.
  await page.waitForTimeout(1_100);
  await find(frame, "Udaipur, Rajasthan");
  await expect(frame.locator("[data-place-choice]")).toHaveText(["Udaipur, Rajasthan (24.59, 73.71)", "Udaipur, Rajasthan (27.72, 75.47)"], { timeout: 20_000 });
  await find(frame, "Xyzzyville");
  await expect(frame.locator("[data-place-words]")).toHaveText("No city or PIN code matches this text. Check the spelling, or type a 6-digit PIN code.", { timeout: 20_000 });
  await expect(frame.locator("[data-place-credit]")).toHaveCount(0);
  await expect(save).toBeDisabled();
  await page.waitForTimeout(1_100);
  store.refuse = { status: 429, body: { detail: { code: "maps_busy", message: "You asked for many places in a short time. Wait a minute, then try again." } } };
  await find(frame, "Pune");
  await expect(frame.locator("[data-place-error]")).toHaveText("You asked for many places in a short time. Wait a minute, then try again.", { timeout: 20_000 });
  expect(store.writes).toEqual([]);
});

test("1: off the place fact, cc.maps.place is absent: the screen says why, and nothing asks for a place", async ({ page }) => {
  test.setTimeout(180_000);
  const store = newStore();
  await open(page, store, { place: false });
  const frame = await screenFrame(page);
  await ready(frame);
  await find(frame, "Pune");
  await expect(frame.locator("[data-place-error]")).toHaveText("Place search is not turned on for this company. An admin can turn it on.", { timeout: 20_000 });
  expect(await frame.evaluate(() => typeof (window as unknown as { cc: { maps: { place?: unknown } } }).cc.maps.place)).toBe("undefined");
  expect(store.asked).toEqual([]);
});

// The captures of the visual review. Each one is a state of the flow, in light, in dark and on a phone.
for (const [name, mode, width] of [["light", "light", 1100], ["dark", "dark", 1100], ["390", "light", 390], ["390-dark", "dark", 390]] as const) {
  test(`the captures of the flow: ${name}`, async ({ page }) => {
    test.skip(!SHOTS, "set STUDIO_MAP_PLACE_SHOTS to write the captures");
    test.setTimeout(240_000);
    const store = newStore();
    await open(page, store, { mode, width });
    let frame = await screenFrame(page);
    await ready(frame);
    await shot(page, `1-start-${name}`);
    await find(frame, "560066");
    await expect.poll(() => drawn(frame), { timeout: 20_000 }).toHaveLength(1);
    await shot(page, `2-search-pin-${name}`);
    await find(frame, "Bengaluru");
    await expect(frame.locator("[data-place-picked]")).toContainText("centre of the city", { timeout: 20_000 });
    await expect.poll(() => drawn(frame), { timeout: 20_000 }).toMatchObject([{ hollow: true }]);
    await shot(page, `3-approximate-${name}`);
    await page.waitForTimeout(1_100);
    await find(frame, "Xyzzyville");
    await expect(frame.locator("[data-place-words]")).toContainText("No city", { timeout: 20_000 });
    await shot(page, `4-no-match-${name}`);
    await find(frame, "Thiruvananthap");
    await expect(frame.locator("[data-place-choice]")).toHaveCount(1, { timeout: 20_000 });
    await shot(page, `5-offer-${name}`);
    await page.waitForTimeout(1_100);
    await find(frame, "Aurangabad");
    await expect(frame.locator("[data-place-choice]")).toHaveCount(2, { timeout: 20_000 });
    await shot(page, `6-choices-${name}`);
    await frame.locator("[data-place-choice]").nth(1).click();
    await expect.poll(() => drawn(frame), { timeout: 20_000 }).toHaveLength(1);
    await shot(page, `7-picked-${name}`);
    await frame.getByRole("button", { name: "Save the place" }).click();
    await expect(page.locator(`#c-place [data-app-request-card="${ASK_RID}"]`)).toBeVisible({ timeout: 20_000 });
    await shot(page, `8-card-${name}`);
    await page.locator("#c-place [data-app-request-approve]").click();
    await expect(frame.locator("[data-note]")).toHaveAttribute("data-note", "Saved to the record.", { timeout: 20_000 });
    await page.reload();
    frame = await screenFrame(page);
    await ready(frame);
    await expect.poll(() => drawn(frame), { timeout: 20_000 }).toHaveLength(1);
    await shot(page, `9-saved-after-reload-${name}`);
  });
}
