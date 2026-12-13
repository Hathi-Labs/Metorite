/**
 * The map card of the chat in a real Chromium (STU-MAPS MAPS-1b-i, task 6256, done-when 6 and 11).
 *
 * `e2e/maps/mapHarness.ts` serves `MapToolCard` at `http://maps.test/?case=card`, with the value
 * of a stubbed `map_card` event, as the tool `show_map` puts it on the stream. Each case checks
 * one rule:
 *
 * - The card of three points draws three pins on the street map, in the card frame of the chat.
 * - A card of CRM records draws its approximate point hollow, as the CRM Map layout does.
 * - The outline card of figures by state fills the states, and asks for no tile at all.
 * - An outline card whose boundary files answer 404 says that maps are not turned on.
 * - Each request goes to our own host.
 *
 * WebGL needs SwiftShader in a headless Chromium with no GPU, as `map-view.spec.ts` sets it.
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
  await page.goto(`${HOST}/?case=card&${query}`);
  return served;
}

async function ready(page: Page): Promise<void> {
  await expect(page.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "ready", { timeout: 30_000 });
  await page.waitForFunction(() => {
    const m = window.__maps.at(-1) as { loaded(): boolean; areTilesLoaded(): boolean } | undefined;
    return Boolean(m && m.loaded() && m.areTilesLoaded());
  }, null, { timeout: 30_000 });
}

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

const tileCalls = (served: Served) => served.requests.filter((u) => u.includes("/api/maps/tiles/"));

/**
 * The share of the card, in its width or its height, that the box of the filled states takes, or 0
 * when a part of the box is out of the card. A view that cuts a state off is no fit.
 */
const FILLED_SHARE = `async (map) => {
  const data = await map.getSource("cc-states").getData();
  const keys = new Set(Object.keys(window.__filled ?? {}));
  let [w, s, e, n] = [180, 90, -180, -90];
  const walk = (c) => { if (typeof c[0] === "number") { w = Math.min(w, c[0]); e = Math.max(e, c[0]); s = Math.min(s, c[1]); n = Math.max(n, c[1]); } else c.forEach(walk); };
  for (const f of data.features) if (keys.has(f.properties.key)) walk(f.geometry.coordinates);
  const a = map.project([w, n]), b = map.project([e, s]);
  const c = map.getCanvas();
  const inside = a.x >= -2 && a.y >= -2 && b.x <= c.clientWidth + 2 && b.y <= c.clientHeight + 2;
  return inside ? Math.max((b.x - a.x) / c.clientWidth, (b.y - a.y) / c.clientHeight) : 0;
}`;

test("the card of a stubbed event draws three pins on the street map", async ({ page }) => {
  const served = await open(page, "kind=points");
  const card = page.locator("[data-map-tool-card]");
  await expect(card).toHaveAttribute("data-basemap", "street");
  await expect(card.getByText("Our depots")).toBeVisible();
  await ready(page);
  const pins = await withMap<string[]>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-points"] }).map((f) => f.properties.label)`);
  expect(pins.sort()).toEqual(["Bengaluru depot", "Chennai depot", "Hyderabad depot"]);
  expect(tileCalls(served).length, "a street map asks for tiles").toBeGreaterThan(0);
  await expect(page.getByRole("button", { name: "Zoom in" })).toBeVisible();
  onlyOurHost(served);
});

test("a card of CRM records draws its approximate point hollow, as the CRM layout does", async ({ page }) => {
  const served = await open(page, "kind=crm");
  await ready(page);
  // The points that the card gave the map: `a` marks an approximate point, which the point layer
  // draws hollow (the CRX 11d rule). Two of them may join in a cluster, so read the source.
  const pins = await withMap<{ label: string; approximate: boolean }[]>(
    page,
    `(map) => map.getStyle().sources["cc-markers"].data.features.map((f) => ({ label: f.properties.label, approximate: f.properties.a === 1 }))`,
  );
  expect(pins.map((p) => p.label).sort()).toEqual(["Kaveri Foods", "Lotus Textiles", "Shree Mills"]);
  expect(pins.find((p) => p.label === "Shree Mills")?.approximate).toBe(true);
  expect(pins.find((p) => p.label === "Kaveri Foods")?.approximate).toBe(false);
  await expect(page.getByText(/^2 records are not on the map\./)).toBeVisible();
  onlyOurHost(served);
});

test("the outline card fills the states and asks for no tile", async ({ page }) => {
  const served = await open(page, "kind=states");
  await expect(page.locator("[data-map-tool-card]")).toHaveAttribute("data-basemap", "outline");
  await ready(page);
  const sources = await withMap<string[]>(page, "(map) => Object.keys(map.getStyle().sources)");
  expect(sources).not.toContain("protomaps");
  expect(sources).toEqual(expect.arrayContaining(["cc-outline", "cc-states", "cc-countries"]));
  const filled = await withMap<number>(page, `(map) => map.getFeatureState({ source: "cc-states", id: "IN-KA" }).v`);
  expect(filled).toBe(120);
  // Fix round 1 (P2-4): the card fits the six filled states, not all of India. Their box fills
  // most of the card, in its width or in its height.
  await expect.poll(() => withMap<number>(page, FILLED_SHARE), { timeout: 10_000 }).toBeGreaterThan(0.7);
  const fills = await withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-states-fill"] }).length`);
  expect(fills).toBeGreaterThan(0);
  const land = await withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-land"] }).length`);
  expect(land).toBeGreaterThan(0);
  expect(tileCalls(served), "an outline map asks for no tile").toEqual([]);
  expect(served.requests.some((u) => u.endsWith("/api/maps/boundary/countries"))).toBe(true);
  onlyOurHost(served);
});

test("states from the north to the south fill at the zoom that fits them in a card", async ({ page }) => {
  // India does not fit a card of 320 px at zoom 3.5, the zoom of the states (statesOnly).
  const served = await open(page, "kind=india");
  await ready(page);
  await expect.poll(() => withMap<number>(page, "(map) => map.getZoom()"), { timeout: 10_000 }).toBeLessThan(3.5);
  const fills = await withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["cc-states-fill"] }).length`);
  expect(fills).toBeGreaterThan(0);
  onlyOurHost(served);
});

test("the legend shows the steps, a press reads a region, and the card lists each value", async ({ page }) => {
  // Fix round 1 (P1-2): colour is never the only signal.
  const served = await open(page, "kind=states");
  await ready(page);
  const legend = page.locator("[data-map-legend]");
  await expect(legend).toBeVisible();
  expect(await legend.locator("li").count()).toBeGreaterThan(1);
  await expect(legend.locator("[data-map-readout]")).toHaveText("Press a region to read its value");
  const at = await withMap<{ x: number; y: number }>(page, "(map) => map.project([76.2, 14.6])");
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.mouse.click(box.x + at.x, box.y + at.y);
  await expect(legend.locator("[data-map-readout]")).toHaveText("Karnataka: 120");
  const values = page.locator("[data-map-values]");
  await expect(values.locator("li").first()).toHaveText("Karnataka 120");
  await expect(values).toContainText("Kerala 12");
  onlyOurHost(served);
});

test("a wheel over the card scrolls the page and never zooms the map", async ({ page }) => {
  // Fix round 1 (P1-3): the card is a part of the chat thread (rule C3 of chatCardScroll.test.ts).
  const served = await open(page, "kind=states&scroll=1");
  await ready(page);
  const before = await withMap<number>(page, "(map) => map.getZoom()");
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  const scrollTop = () => page.evaluate(() => document.querySelector("[data-scroller]")!.scrollTop);
  const top = await scrollTop();
  await page.mouse.wheel(0, 400);
  await expect.poll(scrollTop).toBeGreaterThan(top);
  await page.waitForTimeout(500);
  expect(await withMap<number>(page, "(map) => map.getZoom()")).toBeCloseTo(before, 5);
  onlyOurHost(served);
});

test("an outline card with no map flag says that maps are not turned on", async ({ page }) => {
  const served = await open(page, "kind=states", { boundaryStatus: 404 });
  await expect(page.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "failed", { timeout: 30_000 });
  await expect(page.getByText("Maps are not turned on for this company. An admin can turn them on.")).toBeVisible();
  expect(tileCalls(served)).toEqual([]);
  onlyOurHost(served);
});
