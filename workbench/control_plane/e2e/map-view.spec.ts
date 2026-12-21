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
  expect(served.pageErrors, "an uncaught error of the page").toEqual([]);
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

// STU-MAPS MAPS-2 D8 (task 6250). A call of `onMapClick` on each click would turn the first half red (a click on a
// point gives no place), and no call would turn the second half red.
test("a click off each point gives its place to onMapClick, and a click on a point does not", async ({ page }) => {
  const served = await open(page, "case=single");
  await ready(page);
  const pt = await withMap<{ x: number; y: number }>(
    page,
    `(map) => { const f = map.queryRenderedFeatures({ layers: ["cc-points"] })[0]; const p = map.project(f.geometry.coordinates); return { x: p.x, y: p.y }; }`,
  );
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.mouse.click(box.x + pt.x, box.y + pt.y);
  await expect(page.locator("[data-map-card]")).toBeVisible();
  const clicks = () => page.evaluate(() => window.__log.filter((l) => l.kind === "mapclick").map((l) => l.data as { lat: number; lng: number }));
  expect(await clicks()).toEqual([]);
  // A corner of the map holds no point at this zoom.
  const at = { x: 40, y: box.height - 60 };
  const want = await withMap<{ lat: number; lng: number }>(page, `(map) => { const l = map.unproject([${at.x}, ${at.y}]); return { lat: l.lat, lng: l.lng }; }`);
  await page.mouse.click(box.x + at.x, box.y + at.y);
  await expect.poll(async () => (await clicks()).length).toBe(1);
  const [got] = await clicks();
  expect(Math.abs(got.lat - want.lat)).toBeLessThan(1e-4);
  expect(Math.abs(got.lng - want.lng)).toBeLessThan(1e-4);
  expect(String(got.lat).split(".")[1]?.length ?? 0).toBeLessThanOrEqual(6);
  // The click off the point closed the card too.
  await expect(page.locator("[data-map-card]")).toBeHidden();
  onlyOurHost(served);
});

// STU-MAPS MAPS-2 D8, fix round 1 (P2). Mutation run on 2026-12-13: drop the `dblclick` handler of MapView -> red.
test("a double-click off each point zooms the map and gives onMapClick no place", async ({ page }) => {
  const served = await open(page, "case=single");
  await ready(page);
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  const before = await withMap<number>(page, "(map) => map.getZoom()");
  await page.mouse.dblclick(box.x + 40, box.y + box.height - 60);
  await page.waitForTimeout(800);
  const clicks = await page.evaluate(() => window.__log.filter((l) => l.kind === "mapclick").length);
  expect(clicks, "a double-click places no point").toBe(0);
  await expect.poll(() => withMap<number>(page, "(map) => map.getZoom()")).toBeGreaterThan(before + 0.5);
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
  await expect(page.locator("[data-map-credit]")).toHaveText("DataMeet · Natural Earth · Protomaps · © OpenStreetMap");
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

test("past zoom 6, a tile that the file does not hold draws its parent, never an empty tile", async ({ page }) => {
  // The fixture holds Dubai at zoom 6 only. At zoom 11 each tile of 7 to 11 is missing (204).
  const served = await open(page, "case=dubai");
  await ready(page);
  expect(served.requests.some((u) => /\/api\/maps\/tiles\/11\//.test(u))).toBe(true);
  const land = await withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["earth"] }).length`);
  expect(land, "no land drawn: a missing tile drew as an empty tile").toBeGreaterThan(0);
  onlyOurHost(served);
});

test("at a street zoom no border draws, and at a regional zoom the outline does", async ({ page }) => {
  const outline = `(map) => map.queryRenderedFeatures({ layers: ["cc-outline", "cc-states-line"] }).length`;
  let served = await open(page, "case=mumbai&zoom=11");
  await ready(page);
  expect(await withMap<number>(page, outline)).toBe(0);
  onlyOurHost(served);
  await page.unrouteAll({ behavior: "ignoreErrors" });
  served = await open(page, "case=mumbai&zoom=6.5");
  await ready(page);
  expect(await withMap<number>(page, outline)).toBeGreaterThan(0);
  onlyOurHost(served);
});

for (const edge of ["top", "left", "right"] as const) {
  test(`a card of a point near the ${edge} edge stays inside the map`, async ({ page }) => {
    const served = await open(page, "case=single");
    await ready(page);
    const rb = (await page.locator("[data-map-phase]").boundingBox())!;
    const canvas = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
    const want = edge === "top" ? { x: canvas.width / 2, y: 18 } : edge === "left" ? { x: 16, y: canvas.height / 2 } : { x: canvas.width - 16, y: canvas.height / 2 };
    // Move the map so one point sits at `want`, then click it there.
    const id = await withMap<string>(
      page,
      `(map) => { const f = map.queryRenderedFeatures({ layers: ["cc-points"] })[0]; const p = map.project(f.geometry.coordinates);
         map.panBy([p.x - ${want.x}, p.y - ${want.y}], { duration: 0 }); return f.properties.id; }`,
    );
    await page.waitForFunction(() => !(window.__maps.at(-1) as { isMoving(): boolean }).isMoving());
    await page.mouse.click(canvas.x + want.x, canvas.y + want.y);
    const card = page.locator("[data-map-card]");
    await expect(card).toBeVisible();
    expect(await page.evaluate(() => window.__log.filter((l) => l.kind === "marker").map((l) => l.data))).toContain(id);
    const cb = (await card.boundingBox())!;
    expect(cb.x).toBeGreaterThanOrEqual(rb.x);
    expect(cb.y).toBeGreaterThanOrEqual(rb.y);
    expect(cb.x + cb.width).toBeLessThanOrEqual(rb.x + rb.width);
    expect(cb.y + cb.height).toBeLessThanOrEqual(rb.y + rb.height);
    await expect(card.getByRole("button", { name: "Close the card" })).toBeInViewport();
    await expect(card.getByText("Open the deal")).toBeVisible();
    if (edge === "top") await expect(card).toHaveAttribute("data-side", "below");
    onlyOurHost(served);
  });
}

test("Try again after a failure past ready fits the markers again", async ({ page }) => {
  const served = await open(page, "case=fit", { failCountriesOnce: true });
  await ready(page);
  await expect.poll(() => withMap<number>(page, "(map) => map.getZoom()")).toBeGreaterThan(9);
  await page.getByRole("button", { name: "Add regions" }).click();
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The map did not load", { timeout: 30_000 });
  await alert.getByRole("button", { name: "Try again" }).click();
  await ready(page);
  await expect.poll(() => withMap<number>(page, "(map) => map.getZoom()"), { timeout: 10_000 }).toBeGreaterThan(9);
  onlyOurHost(served);
});

const viewOfMap = (page: Page) => withMap<{ lat: number; lng: number; zoom: number }>(page, "(map) => { const c = map.getCenter(); return { lat: c.lat, lng: c.lng, zoom: map.getZoom() }; }");

test("a view that the page sets again moves the map, after a drag", async ({ page }) => {
  const served = await open(page, "case=regions");
  await ready(page);
  const X = { lat: 19.4, lng: 75.7, zoom: 5.6 };
  await page.evaluate((v) => window.__setView({ ...v }), X);
  await expect.poll(async () => Math.round((await viewOfMap(page)).zoom * 10) / 10).toBe(5.6);
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 - 200, box.y + box.height / 2, { steps: 5 });
  await page.mouse.up();
  await page.waitForFunction(() => !(window.__maps.at(-1) as { isMoving(): boolean }).isMoving());
  expect(Math.abs((await viewOfMap(page)).lng - X.lng)).toBeGreaterThan(0.5);
  await page.evaluate((v) => window.__setView({ ...v }), X);
  await expect.poll(async () => Math.abs((await viewOfMap(page)).lng - X.lng), { timeout: 5_000 }).toBeLessThan(0.001);
  onlyOurHost(served);
});

test("a view that the map showed before is a command too: zoom in twice, then set the middle view", async ({ page }) => {
  const served = await open(page, "case=regions");
  await ready(page);
  const zoomIn = page.getByRole("button", { name: "Zoom in" });
  await zoomIn.click();
  await page.waitForFunction(() => !(window.__maps.at(-1) as { isMoving(): boolean }).isMoving());
  const middle = await viewOfMap(page);
  await zoomIn.click();
  await page.waitForFunction(() => !(window.__maps.at(-1) as { isMoving(): boolean }).isMoving());
  expect((await viewOfMap(page)).zoom).toBeGreaterThan(middle.zoom + 0.5);
  await page.evaluate((v) => window.__setView({ ...v }), middle);
  await expect.poll(async () => Math.abs((await viewOfMap(page)).zoom - middle.zoom), { timeout: 5_000 }).toBeLessThan(0.001);
  onlyOurHost(served);
});

// ── The contract of `view` with each form of echo (`ViewEchoes`, `?echo=` of the harness) ──────

const still = (page: Page) => page.waitForFunction(() => !(window.__maps.at(-1) as { isMoving(): boolean }).isMoving(), null, { timeout: 10_000 });

async function drag(page: Page, dx: number, dy: number, steps = 5): Promise<void> {
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + dx, box.y + box.height / 2 + dy, { steps });
  await page.mouse.up();
  await still(page);
}

/** The px between two views, at the zoom of the map now. */
const pxBetween = (page: Page, a: { lat: number; lng: number }, b: { lat: number; lng: number }) =>
  withMap<number>(page, `(map) => { const p = map.project([${a.lng}, ${a.lat}]); const q = map.project([${b.lng}, ${b.lat}]); return Math.hypot(q.x - p.x, q.y - p.y); }`);

test("a page that echoes each move rounded, as an address does: Zoom in and a cluster click reach their zoom", async ({ page }) => {
  const served = await open(page, "case=points&echo=rounded");
  await ready(page);
  const z0 = (await viewOfMap(page)).zoom;
  await page.getByRole("button", { name: "Zoom in" }).click();
  await page.waitForTimeout(300);
  await still(page);
  expect(Math.abs((await viewOfMap(page)).zoom - (z0 + 1)), "the echo stopped the zoom").toBeLessThan(0.01);

  const target = await withMap<{ x: number; y: number; id: number }>(
    page,
    `(map) => { const f = map.queryRenderedFeatures({ layers: ["cc-clusters"] }).sort((a, b) => b.properties.point_count - a.properties.point_count)[0];
       const p = map.project(f.geometry.coordinates); return { x: p.x, y: p.y, id: f.properties.cluster_id }; }`,
  );
  const want = await withMap<number>(page, `(map) => map.getSource("cc-markers").getClusterExpansionZoom(${target.id})`);
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.mouse.click(box.x + target.x, box.y + target.y);
  await page.waitForTimeout(300);
  await still(page);
  expect(Math.abs((await viewOfMap(page)).zoom - want), "the echo stopped the cluster zoom").toBeLessThan(0.01);
  expect(await page.evaluate(() => window.__log.filter((l) => l.kind === "view").length)).toBeGreaterThan(5);
  onlyOurHost(served);
});

test("a page that echoes each move rounded: a drag of 300 px moves the map 300 px", async ({ page }) => {
  const served = await open(page, "case=regions&echo=rounded");
  await ready(page);
  const before = await viewOfMap(page);
  await drag(page, -300, 0, 10);
  await page.waitForTimeout(500);
  expect(await pxBetween(page, before, await viewOfMap(page)), "the echo stopped the drag").toBeGreaterThan(250);
  onlyOurHost(served);
});

test("a page that echoes the end of each move: Go to a place twice, and Back", async ({ page }) => {
  const served = await open(page, "case=regions&echo=moveend");
  await ready(page);
  const X = { lat: 12.97, lng: 77.59, zoom: 9 };
  await page.evaluate((v) => window.__setView({ ...v }), X);
  await expect.poll(async () => pxBetween(page, X, await viewOfMap(page))).toBeLessThan(1);
  await drag(page, -250, 0);
  const A = await viewOfMap(page);
  expect(await pxBetween(page, X, A)).toBeGreaterThan(200);
  await page.evaluate((v) => window.__setView({ ...v }), X);
  await expect.poll(async () => pxBetween(page, X, await viewOfMap(page)), { timeout: 5_000 }).toBeLessThan(1);
  await drag(page, 0, -200);
  await page.evaluate((v) => window.__setView({ ...v }), A);
  await expect.poll(async () => pxBetween(page, A, await viewOfMap(page)), { timeout: 5_000 }).toBeLessThan(1);
  onlyOurHost(served);
});

test("a page that does not echo: a draw never pulls the map back, and a new viewKey goes again", async ({ page }) => {
  const served = await open(page, "case=regions&echo=none");
  await ready(page);
  const X = { lat: 12.97, lng: 77.59, zoom: 9 };
  await page.evaluate((v) => window.__goTo({ ...v }), X);
  await expect.poll(async () => pxBetween(page, X, await viewOfMap(page))).toBeLessThan(1);
  await drag(page, -250, 0);
  const dragged = await viewOfMap(page);
  // The page draws again with the same view and the same key: the map stays where the member left it.
  await page.evaluate((v) => window.__setView({ ...v }), X);
  await page.waitForTimeout(600);
  expect(await pxBetween(page, dragged, await viewOfMap(page)), "the map jumped back after a drag").toBeLessThan(1);
  // "Go to a place" again, with a new key: the map goes back to X.
  await page.evaluate((v) => window.__goTo({ ...v }), X);
  await expect.poll(async () => pxBetween(page, X, await viewOfMap(page)), { timeout: 5_000 }).toBeLessThan(1);
  // Back to a view that the map showed since that command, with a new key.
  await drag(page, -200, 0);
  const B = await viewOfMap(page);
  await drag(page, 0, -200);
  await page.evaluate((v) => window.__goTo({ ...v }), B);
  await expect.poll(async () => pxBetween(page, B, await viewOfMap(page)), { timeout: 5_000 }).toBeLessThan(1);
  onlyOurHost(served);
});

test("each point draws its name under it", async ({ page }) => {
  const served = await open(page, "case=single");
  await ready(page);
  const names = await withMap<string[]>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-point-labels"] }).map((f) => f.properties.label)`);
  expect(names.length).toBeGreaterThan(2);
  expect(names.every((n) => typeof n === "string" && n.length > 0)).toBe(true);
  onlyOurHost(served);
});

test("when every tile fails, the map says so and offers Try again", async ({ page }) => {
  const served = await open(page, "case=points", { tileStatus: 503 });
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The street map did not load", { timeout: 30_000 });
  await expect(alert.getByRole("button", { name: "Try again" })).toBeVisible();
  onlyOurHost(served);
});

test("when the tiles fail after the first draw, the map says so and does not show an empty sea", async ({ page }) => {
  const opts: ServeOptions = {};
  const served = await open(page, "case=dubai", opts);
  await ready(page);
  opts.tileStatus = 503;
  await page.evaluate(() => window.__setView({ lat: 12.97, lng: 77.59, zoom: 9 }));
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The street map did not load", { timeout: 30_000 });
  // Try again, with the tiles back: the map draws land at the new place.
  opts.tileStatus = undefined;
  await alert.getByRole("button", { name: "Try again" }).click();
  await ready(page);
  expect(await withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["earth"] }).length`)).toBeGreaterThan(0);
  onlyOurHost(served);
});

test("Try again forgets the missing tiles, so a tile that is back draws", async ({ page }) => {
  // Every tile is missing (204), and the loader keeps each miss, the Dubai tile of zoom 6 included.
  const opts: ServeOptions = { tileStatus: 204 };
  const served = await open(page, "case=dubai", opts);
  await ready(page);
  const land = `(map) => map.queryRenderedFeatures({ layers: ["earth"] }).length`;
  expect(await withMap<number>(page, land)).toBe(0);
  // An outage at another place, then Try again with the street map back.
  opts.tileStatus = 503;
  await page.evaluate(() => window.__setView({ lat: 12.97, lng: 77.59, zoom: 9 }));
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The street map did not load", { timeout: 30_000 });
  opts.tileStatus = undefined;
  await alert.getByRole("button", { name: "Try again" }).click();
  await ready(page);
  // Back at Dubai, the tile of zoom 6 comes from the server again, not from a kept miss.
  await page.evaluate(() => window.__setView({ lat: 25.2, lng: 55.27, zoom: 11 }));
  await ready(page);
  expect(await withMap<number>(page, land), "a kept miss hid a tile that is back").toBeGreaterThan(0);
  onlyOurHost(served);
});

test("on a small map that asks for few tiles, every tile at 503 still shows the failed state", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 700 });
  const served = await open(page, "case=single&height=160", { tileStatus: 503 });
  await expect(page.getByRole("alert")).toContainText("The street map did not load", { timeout: 30_000 });
  onlyOurHost(served);
});

test("a tile answer of 404 means no map flag: its own words, a quiet Check again, never a missing tile", async ({ page }) => {
  const opts: ServeOptions = { tileStatus: 404 };
  const served = await open(page, "case=points", opts);
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("Maps are not turned on for this company. An admin can turn them on.", { timeout: 30_000 });
  await expect(alert).not.toContainText("Check the connection");
  await expect(alert.getByRole("button", { name: "Try again" })).toHaveCount(0);
  // Still off: Check again shows the same words.
  await alert.getByRole("button", { name: "Check again" }).click();
  await expect(alert).toContainText("Maps are not turned on", { timeout: 30_000 });
  // An admin turns the flag on. Check again loads the map.
  opts.tileStatus = undefined;
  await alert.getByRole("button", { name: "Check again" }).click();
  await ready(page);
  await expect(alert).toBeHidden();
  onlyOurHost(served);
});

test("a short loss of the network after the first draw does not fail the map", async ({ page }) => {
  const served = await open(page, "case=dubai");
  await ready(page);
  let down = false;
  await page.route(/\/api\/maps\/tiles\//, (route) => (down ? route.abort("failed") : route.fallback()));
  down = true;
  // A jump during the loss asks for new tiles, and each of them fails.
  await page.evaluate(() => window.__setView({ lat: 25.3, lng: 55.5, zoom: 11 }));
  await page.waitForTimeout(1000);
  down = false;
  // Wait past the time that a lasting outage needs, so a late failed state would show here.
  await page.waitForTimeout(7000);
  await expect(page.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "ready");
  await expect(page.getByRole("alert")).toHaveCount(0);
  // The tiles that failed in the loss load again: no hole stays, with no move of the member.
  await expect
    .poll(
      () =>
        withMap<number>(
          page,
          `(map) => { const tm = map.style.tileManagers.protomaps; return tm._inViewTiles.getAllIds().filter((id) => tm._inViewTiles.getTileById(id).state === "errored").length; }`,
        ),
      { timeout: 5_000, message: "a tile that failed in the loss stayed errored" },
    )
    .toBe(0);
  // After the refresh settles, each tile in view is loaded: none errored, and none stuck at "loading"
  // (MapLibre 6.22 leaves the tiles there when `refreshTiles` gets no ids).
  await expect
    .poll(
      () =>
        withMap<string[]>(
          page,
          `(map) => { const tm = map.style.tileManagers.protomaps; return [...new Set(tm._inViewTiles.getAllIds().map((id) => tm._inViewTiles.getTileById(id).state))]; }`,
        ),
      { timeout: 5_000, message: "a tile in view is not loaded" },
    )
    .toEqual(["loaded"]);
  expect(served.pageErrors).toEqual([]);
});

test("a probe that never gets an answer times out, and the map says so", async ({ page }) => {
  const served = await open(page, "case=dubai");
  await ready(page);
  // The tiles fail at once, and then the network hangs: each tile call waits and gets no answer.
  let phase: "fail" | "hang" = "fail";
  await page.route(/\/api\/maps\/tiles\//, (route) => (phase === "fail" ? route.abort("failed") : new Promise(() => undefined)));
  await page.evaluate(() => window.__setView({ lat: 25.3, lng: 55.5, zoom: 11 }));
  await page.waitForTimeout(1000);
  phase = "hang";
  // 5 s of outage, then a probe that waits 8 s: the failed state shows at about 14 s.
  await expect(page.getByRole("alert")).toContainText("The street map did not load", { timeout: 25_000 });
  void served;
});

test("every tile answers 429 after the first draw: the failed state says why", async ({ page }) => {
  const opts: ServeOptions = {};
  const served = await open(page, "case=dubai", opts);
  await ready(page);
  opts.tileStatus = 429;
  await page.evaluate(() => window.__setView({ lat: 12.97, lng: 77.59, zoom: 9 }));
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The map is busy. Try again in a minute.", { timeout: 30_000 });
  await expect(alert.getByRole("button", { name: "Try again" })).toBeVisible();
  void served;
});

test("every tile answers 401 after the first draw: the failed state says why", async ({ page }) => {
  const opts: ServeOptions = {};
  const served = await open(page, "case=dubai", opts);
  await ready(page);
  opts.tileStatus = 401;
  await page.evaluate(() => window.__setView({ lat: 12.97, lng: 77.59, zoom: 9 }));
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("Your session ended", { timeout: 30_000 });
  await expect(alert.getByRole("button", { name: "Try again" })).toBeVisible();
  void served;
});

test("one tile that keeps failing, with the server up, does not fail the map", async ({ page }) => {
  const opts: ServeOptions = {};
  const served = await open(page, "case=dubai", opts);
  await ready(page);
  // Half of the tiles of the next view answer 500. The rest load.
  opts.badTile = (_z, x, y) => (x + y) % 2 === 0;
  await page.evaluate(() => window.__setView({ lat: 25.3, lng: 55.5, zoom: 11 }));
  await page.waitForTimeout(8000);
  await expect(page.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "ready");
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect(served.pageErrors).toEqual([]);
});

test("Try again after an outage keeps the camera of the member, and fits no more", async ({ page }) => {
  const opts: ServeOptions = {};
  const served = await open(page, "case=fit", opts);
  await ready(page);
  await expect.poll(() => withMap<number>(page, "(map) => map.getZoom()")).toBeGreaterThan(9);
  const zoomOut = page.getByRole("button", { name: "Zoom out" });
  for (let i = 0; i < 3; i++) {
    await zoomOut.click();
    await page.waitForTimeout(500);
  }
  await still(page);
  // A long outage, and a long pan that asks for new tiles: the failed state shows.
  opts.tileStatus = 503;
  await drag(page, 500, 150, 10);
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The street map did not load", { timeout: 30_000 });
  const before = await viewOfMap(page);
  expect(before.zoom, "the member zoomed out of the fit").toBeLessThan(9);
  opts.tileStatus = undefined;
  await alert.getByRole("button", { name: "Try again" }).click();
  await ready(page);
  const after = await viewOfMap(page);
  expect(Math.abs(after.zoom - before.zoom), "Try again fitted the markers again").toBeLessThan(0.01);
  expect(Math.abs(after.lng - before.lng)).toBeLessThan(1e-4);
  expect(Math.abs(after.lat - before.lat)).toBeLessThan(1e-4);
  onlyOurHost(served);
});

test("a command 8e-5 degrees away at zoom 18 moves the map", async ({ page }) => {
  const served = await open(page, "case=single");
  await ready(page);
  const X = { lat: 12.97, lng: 77.59, zoom: 18 };
  await page.evaluate((v) => window.__setView({ ...v }), X);
  await expect.poll(async () => pxBetween(page, X, await viewOfMap(page))).toBeLessThan(1);
  const Y = { lat: 12.97, lng: 77.59008, zoom: 18 };
  expect(await pxBetween(page, X, Y), "the command is about 30 px away").toBeGreaterThan(20);
  await page.evaluate((v) => window.__setView({ ...v }), Y);
  await expect.poll(async () => pxBetween(page, Y, await viewOfMap(page)), { timeout: 5_000, message: "the map dropped a command of 8 m" }).toBeLessThan(1);
  onlyOurHost(served);
});

test("a page that echoes each move rounded, at a street zoom: a drag and a slow zoom are not stopped", async ({ page }) => {
  const served = await open(page, "case=mumbai&zoom=16.5&echo=rounded");
  await ready(page);
  const before = await viewOfMap(page);
  expect(before.zoom).toBeGreaterThan(16.4);
  // MapView calls `jumpTo` for a command only. An echo must never make one.
  await withMap<void>(page, `(map) => { window.__jumps = 0; const jump = map.jumpTo.bind(map); map.jumpTo = (...a) => { window.__jumps++; return jump(...a); }; }`);
  await drag(page, -300, 0, 10);
  await page.waitForTimeout(500);
  expect(await pxBetween(page, before, await viewOfMap(page)), "the echo stopped the drag at a street zoom").toBeGreaterThan(250);
  // A slow animation, as a cluster click makes: each frame of it is reported and echoed, rounded.
  const z0 = (await viewOfMap(page)).zoom;
  await withMap<void>(page, `(map) => map.easeTo({ zoom: ${z0} + 1, duration: 1500 })`);
  await page.waitForTimeout(1800);
  await still(page);
  expect((await viewOfMap(page)).zoom, "the echo stopped the zoom at a street zoom").toBeGreaterThan(z0 + 0.99);
  expect(await page.evaluate(() => (window as unknown as { __jumps: number }).__jumps), "a rounded echo was read as a command").toBe(0);
  onlyOurHost(served);
});

test("a quick move aborts the tiles of the views that it left", async ({ page }) => {
  await page.addInitScript(() => {
    const plain = window.fetch;
    const w = window as unknown as { __tiles: { asked: number; aborted: number } };
    w.__tiles = { asked: 0, aborted: 0 };
    window.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).includes("/api/maps/tiles/")) {
        w.__tiles.asked++;
        init?.signal?.addEventListener("abort", () => w.__tiles.aborted++);
      }
      return plain.call(window, input, init);
    }) as typeof window.fetch;
  });
  const opts: ServeOptions = {};
  const served = await open(page, "case=regions", opts);
  await ready(page);
  // Each tile answer now waits 1.5 s, and the page jumps to five places, one each 150 ms.
  opts.tileDelayMs = 1500;
  for (const v of [
    { lat: 28.6, lng: 77.2, zoom: 9 },
    { lat: 19.07, lng: 72.87, zoom: 10 },
    { lat: 13.08, lng: 80.27, zoom: 11 },
    { lat: 22.57, lng: 88.36, zoom: 12 },
    { lat: 12.97, lng: 77.59, zoom: 12 },
  ]) {
    await page.evaluate((x) => window.__setView(x), v);
    await page.waitForTimeout(150);
  }
  // The final view loads. The fixture holds few tiles, so most of its wait is the ancestor ladder
  // of the missing tiles, one level each 1.5 s, and the time says nothing about the abort.
  await page.waitForFunction(() => (window.__maps.at(-1) as { areTilesLoaded(): boolean }).areTilesLoaded(), null, { timeout: 35_000, polling: 100 });
  const counts = await page.evaluate(() => (window as unknown as { __tiles: { asked: number; aborted: number } }).__tiles);
  // Without the abort, no tile fetch ever aborts: 54 asked and 0 aborted (review of round 2).
  expect(counts.asked, JSON.stringify(counts)).toBeGreaterThan(10);
  expect(counts.aborted, JSON.stringify(counts)).toBeGreaterThan(counts.asked / 3);
  onlyOurHost(served);
});

test("the credit links each source, and © OpenStreetMap opens its copyright page", async ({ page }) => {
  const served = await open(page, "case=empty");
  await ready(page);
  const credit = page.locator("[data-map-credit]");
  const osm = credit.getByRole("link", { name: "© OpenStreetMap" });
  await expect(osm).toBeVisible();
  await expect(osm).toHaveAttribute("href", "https://www.openstreetmap.org/copyright");
  for (const name of ["DataMeet", "Natural Earth", "Protomaps"]) await expect(credit.getByRole("link", { name })).toBeVisible();
  // Only the links take the pointer. The band lets a press through to the map.
  expect(await osm.evaluate((el) => getComputedStyle(el).pointerEvents)).toBe("auto");
  expect(await credit.evaluate((el) => getComputedStyle(el).pointerEvents)).toBe("none");
  await expect(osm).toHaveAttribute("title", /ODbL/);
  onlyOurHost(served);
});

test("a credit link takes the house focus ring, as a button does", async ({ page }) => {
  const served = await open(page, "case=empty");
  await ready(page);
  const ring = () =>
    page.evaluate(() => {
      const el = document.activeElement as HTMLElement;
      const cs = getComputedStyle(el);
      return { tag: el.tagName, text: el.textContent, style: cs.outlineStyle, width: cs.outlineWidth, color: cs.outlineColor, offset: cs.outlineOffset };
    });
  // Tab to the first credit link, with the keyboard, so that :focus-visible matches.
  await page.locator("body").press("Tab");
  for (let i = 0; i < 6 && (await ring()).tag !== "A"; i++) await page.keyboard.press("Tab");
  const link = await ring();
  expect(link.tag).toBe("A");
  // The house ring of `globals.css`: solid, `--control-focus-ring` wide, in `--ring`, 2px off the box.
  const house = await page.evaluate(() => {
    const probe = document.createElement("span");
    probe.style.color = "var(--ring)";
    document.body.append(probe);
    const color = getComputedStyle(probe).color;
    probe.remove();
    return { width: getComputedStyle(document.documentElement).getPropertyValue("--control-focus-ring").trim(), color };
  });
  expect(link.style, "a browser ring (auto), not the house ring").toBe("solid");
  expect({ width: link.width, color: link.color, offset: link.offset }).toEqual({ width: house.width, color: house.color, offset: "2px" });
  onlyOurHost(served);
});

test("on a narrow map the credit is one line, © OpenStreetMap stays, and a button shows the rest", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 700 });
  const served = await open(page, "case=single&height=300");
  await ready(page);
  const credit = page.locator("[data-map-credit]");
  await expect(credit).toHaveAttribute("data-credit-form", "short");
  const osm = credit.getByRole("link", { name: "© OpenStreetMap" });
  await expect(osm).toBeVisible();
  await expect(osm).toHaveAttribute("href", "https://www.openstreetmap.org/copyright");
  // One line: "©" and "OpenStreetMap" never split, and the band stays small.
  const box = (await credit.boundingBox())!;
  const rb = (await page.locator("[data-map-phase]").boundingBox())!;
  expect(box.height).toBeLessThan(30);
  expect(box.width).toBeLessThan(rb.width / 2);
  expect(await osm.evaluate((el) => el.getClientRects().length)).toBe(1);
  // A press on the band, beside the link, goes to the map.
  const osmBox = (await osm.boundingBox())!;
  const hit = await page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.tagName ?? "", [osmBox.x - 3, box.y + box.height / 2]);
  expect(hit).toBe("CANVAS");
  const more = credit.getByRole("button", { name: "Show all map credits" });
  await expect(more).toHaveAttribute("aria-expanded", "false");
  await more.click();
  await expect(credit).toHaveAttribute("data-credit-form", "open");
  for (const name of ["DataMeet", "Natural Earth", "Protomaps", "© OpenStreetMap"]) await expect(credit.getByRole("link", { name })).toBeVisible();
  // The open form may wrap, but only between two links: "©" never splits from "OpenStreetMap".
  for (const link of await credit.getByRole("link").all()) expect(await link.evaluate((el) => el.getClientRects().length)).toBe(1);
  await credit.getByRole("button", { name: "Show fewer map credits" }).click();
  await expect(credit).toHaveAttribute("data-credit-form", "short");
  onlyOurHost(served);
});

test("a card in a map of 160 px stays in the map, and its act is in reach", async ({ page }) => {
  const served = await open(page, "case=single&height=160&card=tall");
  await ready(page);
  const pt = await withMap<{ x: number; y: number }>(page, `(map) => { const f = map.queryRenderedFeatures({ layers: ["cc-points"] })[0]; return map.project(f.geometry.coordinates); }`);
  const canvas = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.mouse.click(canvas.x + pt.x, canvas.y + pt.y);
  const card = page.locator("[data-map-card]");
  await expect(card).toBeVisible();
  const rb = (await page.locator("[data-map-phase]").boundingBox())!;
  const cb = (await card.boundingBox())!;
  expect(cb.y).toBeGreaterThanOrEqual(rb.y);
  expect(cb.y + cb.height).toBeLessThanOrEqual(rb.y + rb.height);
  // The card is taller than the map, so it scrolls inside the map and never runs past its edge.
  expect(await card.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(true);
  const act = card.getByRole("button", { name: "Open the deal" });
  await act.scrollIntoViewIfNeeded();
  const bb = (await act.boundingBox())!;
  const hit = await page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.textContent ?? "", [bb.x + bb.width / 2, bb.y + bb.height / 2]);
  expect(hit).toContain("Open the deal");
  onlyOurHost(served);
});

test("a still map takes no pointer and no key, and has no zoom buttons (CRX 11e-b)", async ({ page }) => {
  const served = await open(page, "case=single&still=1");
  await ready(page);
  const zoom = await withMap<number>(page, "(map) => map.getZoom()");
  await expect(page.getByRole("button", { name: "Zoom in" })).toHaveCount(0);
  await expect(page.locator("canvas")).toHaveAttribute("tabindex", "-1");
  expect(await page.locator("[data-map-phase]").evaluate((el) => getComputedStyle(el).pointerEvents)).toBe("none");
  const box = (await page.locator("[data-map-phase]").boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.wheel(0, -600);
  await page.waitForTimeout(600);
  expect(await withMap<number>(page, "(map) => map.getZoom()")).toBe(zoom);
  // The credit links still take a press.
  const link = page.locator("[data-map-credit] a").first();
  expect(await link.evaluate((el) => getComputedStyle(el).pointerEvents)).toBe("auto");
  onlyOurHost(served);
});

test("a still map that failed hides the canvas, and Try again takes a press (CRX 11e-b)", async ({ page }) => {
  await open(page, "case=single&still=1", { failOnce: true });
  await expect(page.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "failed", { timeout: 30_000 });
  await expect(page.locator("canvas")).toBeHidden();
  await page.getByRole("button", { name: "Try again" }).click();
  await ready(page);
  await expect(page.locator("canvas")).toBeVisible();
});
