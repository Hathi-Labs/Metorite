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

test("the credit links each source, and © OpenStreetMap opens its copyright page", async ({ page }) => {
  const served = await open(page, "case=empty");
  await ready(page);
  const credit = page.locator("[data-map-credit]");
  const osm = credit.getByRole("link", { name: "© OpenStreetMap" });
  await expect(osm).toBeVisible();
  await expect(osm).toHaveAttribute("href", "https://www.openstreetmap.org/copyright");
  for (const name of ["DataMeet", "Natural Earth", "Protomaps"]) await expect(credit.getByRole("link", { name })).toBeVisible();
  expect(await credit.evaluate((el) => getComputedStyle(el).pointerEvents)).not.toBe("none");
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
