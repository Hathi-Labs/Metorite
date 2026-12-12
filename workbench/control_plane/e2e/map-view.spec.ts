/**
 * The one map part in a real Chromium (STU-MAPS 11c done-when 4, task 6242).
 *
 * `e2e/maps/mapHarness.ts` serves a page with `MapView` at `http://maps.test/`, with the tiles of the
 * fixture street map file and the built boundary files. Each case checks one item of the API:
 *
 * - MapLibre loads on first use, and not before.
 * - Clusters show their counts, and a click on a cluster zooms in.
 * - The card slot and the highlight ring.
 * - A region fill by feature state, and a controlled view that reports its moves and its bounds.
 * - The official outline on top, no border line of the street map, and the credit line.
 * - The "nothing to show" state, and controls that take the focus.
 * - The loading state, and the failed state with Try again.
 * - Each request goes to our own host.
 *
 * WebGL needs SwiftShader in a headless Chromium with no GPU, so this file sets the launch
 * arguments of the spike and keeps `PLAYWRIGHT_EXECUTABLE_PATH`.
 */
import { expect, test, type Page } from "@playwright/test";

import { buildHarness, HOST, serveHarness, WEBGL_ARGS, type Harness, type ServeOptions, type Served } from "./maps/mapHarness";

test.use({
  launchOptions: {
    args: WEBGL_ARGS,
    ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
  },
  viewport: { width: 1280, height: 800 },
});
test.describe.configure({ mode: "serial" });

let harness: Harness;
test.beforeAll(async () => {
  harness = await buildHarness();
});

async function open(page: Page, query: string, opts: ServeOptions = {}): Promise<Served> {
  const served = await serveHarness(page, harness, opts);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(`${HOST}/?${query}`);
  return served;
}

async function ready(page: Page): Promise<void> {
  await expect(page.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "ready", { timeout: 30_000 });
  // The first frame with the sources loaded.
  await page.waitForFunction(() => {
    const m = window.__maps.at(-1) as { loaded(): boolean; areTilesLoaded(): boolean } | undefined;
    return Boolean(m && m.loaded() && m.areTilesLoaded());
  }, null, { timeout: 30_000 });
}

/** Evaluate with the newest map of the page (Try again makes a new one). */
function withMap<T>(page: Page, fn: string): Promise<T> {
  return page.evaluate((src) => {
    const map = window.__maps.at(-1);
    return new Function("map", `return (${src})(map)`)(map) as T;
  }, fn);
}

function onlyOurHost(served: Served): void {
  expect(served.outside, "a call to another host").toEqual([]);
  const others = served.requests.filter((u) => !u.startsWith(`${HOST}/`) && !u.startsWith("data:") && !u.startsWith("blob:"));
  expect(others).toEqual([]);
}

test("MapLibre loads on first use, and not before", async ({ page }) => {
  const served = await open(page, "case=lazy");
  await expect(page.getByRole("button", { name: "Show the map" })).toBeVisible();
  const engine = `${HOST}${harness.engineChunk}`;
  expect(served.requests).toContain(`${HOST}/app/app.js`);
  expect(served.requests, "MapLibre loaded before a map mounted").not.toContain(engine);
  await page.getByRole("button", { name: "Show the map" }).click();
  await ready(page);
  expect(served.requests).toContain(engine);
  expect(served.requests).toContain(`${HOST}/maps/maplibre-gl-worker.mjs?v=6.22.0`);
  onlyOurHost(served);
});

test("clusters show their counts, and a click on a cluster zooms in", async ({ page }) => {
  const served = await open(page, "case=points");
  await ready(page);
  const clusters = await withMap<{ count: number; x: number; y: number }[]>(
    page,
    `(map) => map.queryRenderedFeatures({ layers: ["cc-clusters"] }).map((f) => {
       const p = map.project(f.geometry.coordinates);
       return { count: f.properties.point_count, x: p.x, y: p.y };
     })`,
  );
  expect(clusters.length).toBeGreaterThan(3);
  expect(clusters.every((c) => c.count >= 2)).toBe(true);
  const labels = await withMap<string[]>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-cluster-count"] }).map((f) => String(f.properties.point_count_abbreviated))`);
  expect(labels.length).toBeGreaterThan(3);
  expect(served.requests.some((u) => u.includes("/maps/glyphs/Noto%20Sans%20Medium/0-255.pbf"))).toBe(true);

  const big = clusters.sort((a, b) => b.count - a.count)[0];
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  const before = await withMap<number>(page, "(map) => map.getZoom()");
  const want = await withMap<number>(
    page,
    `(map) => { const f = map.queryRenderedFeatures({ layers: ["cc-clusters"] }).sort((a, b) => b.properties.point_count - a.properties.point_count)[0];
       return map.getSource("cc-markers").getClusterExpansionZoom(f.properties.cluster_id); }`,
  );
  expect(want).toBeGreaterThan(before);
  await page.mouse.click(box.x + big.x, box.y + big.y);
  await expect.poll(() => withMap<number>(page, "(map) => Math.round(map.getZoom() * 100) / 100"), { timeout: 10_000 }).toBe(want);
  onlyOurHost(served);
});

test("a click on a point opens the card slot and draws the highlight ring", async ({ page }) => {
  const served = await open(page, "case=single");
  await ready(page);
  const pt = await withMap<{ id: string; x: number; y: number }>(
    page,
    `(map) => { const f = map.queryRenderedFeatures({ layers: ["cc-points"] })[0]; const p = map.project(f.geometry.coordinates); return { id: f.properties.id, x: p.x, y: p.y }; }`,
  );
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.mouse.click(box.x + pt.x, box.y + pt.y);
  const card = page.locator("[data-map-card]");
  await expect(card).toBeVisible();
  await expect(card.getByRole("button", { name: "Open the deal" })).toBeVisible();
  expect(await page.evaluate(() => window.__log.filter((l) => l.kind === "marker").map((l) => l.data))).toContain(pt.id);
  await expect.poll(() => withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-ring"] }).length`)).toBe(1);
  await page.keyboard.press("Escape");
  await expect(card).toBeHidden();
  await expect.poll(() => withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-ring"] }).length`)).toBe(0);
  onlyOurHost(served);
});

test("regions fill by feature state, and a controlled view reports its moves and bounds", async ({ page }) => {
  const served = await open(page, "case=regions");
  await ready(page);
  const ka = await withMap<{ v: number } | undefined>(page, `(map) => map.getFeatureState({ source: "cc-states", id: "IN-KA" })`);
  expect(ka?.v).toBe(107);
  const hit = await withMap<string[]>(
    page,
    `(map) => map.queryRenderedFeatures(map.project([76.2, 14.8]), { layers: ["cc-states-fill"] }).map((f) => f.properties.key)`,
  );
  expect(hit).toEqual(["IN-KA"]);

  // The view is controlled: the page sets it, and the map follows.
  await page.evaluate(() => window.__setView({ lat: 19.4, lng: 75.7, zoom: 5.6 }));
  await expect.poll(() => withMap<number>(page, "(map) => Math.round(map.getZoom() * 10) / 10")).toBe(5.6);

  // A drag reports each move and the bounds at its end.
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.evaluate(() => (window.__log.length = 0));
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 - 150, box.y + box.height / 2 - 60, { steps: 8 });
  await page.mouse.up();
  await expect.poll(() => page.evaluate(() => window.__log.filter((l) => l.kind === "moveend").length)).toBeGreaterThan(0);
  const log = await page.evaluate(() => window.__log);
  expect(log.filter((l) => l.kind === "view").length).toBeGreaterThan(2);
  const end = log.filter((l) => l.kind === "moveend").at(-1)!.data as { view: { lng: number }; bounds: number[] };
  expect(end.bounds).toHaveLength(4);
  expect(end.bounds[0]).toBeLessThan(end.view.lng);
  expect(end.bounds[2]).toBeGreaterThan(end.view.lng);
  expect(end.view.lng).toBeGreaterThan(75.7);

  const map = page.locator("canvas.maplibregl-canvas");
  const at = await withMap<{ x: number; y: number }>(page, "(map) => map.project([75.7, 19.4])");
  await map.click({ position: at });
  await expect.poll(() => page.evaluate(() => window.__log.filter((l) => l.kind === "region").map((l) => l.data))).toContain("IN-MH");
  onlyOurHost(served);
});

test("the official outline is on top, no border of the street map shows, and the credit is on", async ({ page }) => {
  const served = await open(page, "case=kashmir");
  await ready(page);
  const outline = await withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-outline"] }).length`);
  expect(outline).toBeGreaterThan(0);
  // The fixture tile over Kashmir holds country lines, so this fails if the style drew them.
  const data = await withMap<number>(page, `(map) => map.querySourceFeatures("protomaps", { sourceLayer: "boundaries" }).length`);
  expect(data).toBeGreaterThan(0);
  const drawn = await withMap<number>(page, `(map) => map.queryRenderedFeatures().filter((f) => f.sourceLayer === "boundaries").length`);
  expect(drawn).toBe(0);
  const order = await withMap<string[]>(page, "(map) => map.getStyle().layers.map((l) => l.id)");
  expect(order.indexOf("cc-outline")).toBeGreaterThan(order.indexOf("earth"));
  expect(order.indexOf("cc-outline")).toBeGreaterThan(order.indexOf("water"));
  await expect(page.getByText("DataMeet · Natural Earth · © OpenStreetMap")).toBeVisible();
  onlyOurHost(served);
});

test("the empty state, and controls that take the focus", async ({ page }) => {
  const served = await open(page, "case=empty");
  await ready(page);
  await expect(page.getByRole("status").filter({ hasText: "No record has a place yet." })).toBeVisible();
  const zoomIn = page.getByRole("button", { name: "Zoom in" });
  const zoomOut = page.getByRole("button", { name: "Zoom out" });
  await page.locator("body").press("Tab");
  for (let i = 0; i < 4 && !(await zoomIn.evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press("Tab");
  await expect(zoomIn).toBeFocused();
  const before = await withMap<number>(page, "(map) => map.getZoom()");
  await page.keyboard.press("Enter");
  await expect.poll(() => withMap<number>(page, "(map) => map.getZoom()")).toBeGreaterThan(before + 0.5);
  await page.keyboard.press("Tab");
  await expect(zoomOut).toBeFocused();
  onlyOurHost(served);
});

test("the loading state shows until the map loads", async ({ page }) => {
  const served = await open(page, "case=points", { hold: true });
  await expect(page.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "loading");
  await expect(page.getByRole("status").filter({ hasText: "Loading the map" })).toBeVisible();
  served.release();
  await ready(page);
  await expect(page.getByText("Loading the map")).toBeHidden();
  onlyOurHost(served);
});

test("a failed load shows Try again, and Try again loads the map", async ({ page }) => {
  const served = await open(page, "case=points", { failOnce: true });
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The map did not load", { timeout: 30_000 });
  await alert.getByRole("button", { name: "Try again" }).click();
  await ready(page);
  await expect(alert).toBeHidden();
  expect(await withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-outline"] }).length`)).toBeGreaterThan(0);
  onlyOurHost(served);
});
