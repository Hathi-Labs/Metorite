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
 * - Fix round 2: one small state fills, France and Germany fit Europe, values under 1 have a
 *   legend, the card names the regions that the tool left out, each pin and its name stay inside
 *   the card and clear of the credit after the card narrows, and the space that the chat keeps
 *   while the card loads is the height of a card.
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

test("a card of places by name credits GeoNames and draws a city centre hollow", async ({ page }) => {
  // MAPS-3a, task 6251, D7. A card with no place of the table has no such credit.
  const served = await open(page, "kind=places");
  await ready(page);
  const pins = await withMap<{ label: string; approximate: boolean }[]>(
    page,
    `(map) => map.getStyle().sources["cc-markers"].data.features.map((f) => ({ label: f.properties.label, approximate: f.properties.a === 1 }))`,
  );
  expect(pins.sort((a, b) => a.label.localeCompare(b.label))).toEqual([
    { label: "560066, Bengaluru, Karnataka", approximate: false },
    { label: "Pune, Maharashtra", approximate: true },
  ]);
  await expect(page.locator("[data-places-credit]")).toHaveText("Places: GeoNames (CC BY 4.0)");
  onlyOurHost(served);
  await open(page, "kind=points");
  await ready(page);
  await expect(page.locator("[data-places-credit]")).toHaveCount(0);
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
  // most of the card, in its width or in its height. Fix round 2: less the legend and the credit.
  await expect.poll(() => withMap<number>(page, FILLED_SHARE), { timeout: 10_000 }).toBeGreaterThan(0.55);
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

// ── Fix round 2 (PR 4587) ────────────────────────────────────────────────────

/** The layers of the fills, by zoom: the countries far and near, and the states. */
const FILL_LAYERS = `["cc-countries-fill", "cc-countries-far-fill", "cc-states-fill"]`;
const renderedFills = (page: Page) =>
  withMap<string[]>(page, `(map) => map.queryRenderedFeatures({ layers: ${FILL_LAYERS}.filter((l) => map.getLayer(l)) }).map((f) => f.properties.key)`);

/**
 * The px that the box `[w, s, e, n]` overlaps the legend or the credit strip, in the canvas. The
 * box of the filled states, or the main land of France and Germany.
 */
const OVERLAYS_HIT = (box: string) => `async (map) => {
  let [w, s, e, n] = ${box};
  if (w === null) {
    const data = await map.getSource("cc-states").getData();
    const keys = new Set(Object.keys(window.__filled ?? {}));
    [w, s, e, n] = [180, 90, -180, -90];
    const walk = (c) => { if (typeof c[0] === "number") { w = Math.min(w, c[0]); e = Math.max(e, c[0]); s = Math.min(s, c[1]); n = Math.max(n, c[1]); } else c.forEach(walk); };
    for (const f of data.features) if (keys.has(f.properties.key)) walk(f.geometry.coordinates);
  }
  const a = map.project([w, n]), b = map.project([e, s]);
  const at = map.getCanvas().getBoundingClientRect();
  const legend = document.querySelector("[data-map-legend]").getBoundingClientRect();
  const credit = document.querySelector("[data-map-credit]").getBoundingClientRect();
  return { legend: Math.max(0, legend.bottom - at.top - a.y), credit: Math.max(0, b.y - (credit.top - at.top)) };
}`;

for (const [kind, box] of [["states", "[null]"], ["europe", "[-4.8, 42.3, 15.0, 54.9]"]] as const) {
  for (const width of [1280, 390]) {
    test(`the filled regions clear the legend and the credit (${kind}, ${width} px)`, async ({ page }) => {
      // Fix round 2: on a phone the legend covered Maharashtra and the north of Germany.
      await page.setViewportSize({ width, height: 800 });
      const served = await open(page, `kind=${kind}`);
      await ready(page);
      await expect.poll(() => withMap<{ legend: number; credit: number }>(page, OVERLAYS_HIT(box)), { timeout: 10_000 })
        .toEqual({ legend: 0, credit: 0 });
      onlyOurHost(served);
    });
  }
}

test("one small state fills, at a zoom under the zoom where each fill stops", async ({ page }) => {
  // P1-2: a card of 320 px fits Delhi at zoom 8.55, and each fill stops at 8 (BORDER_MAX_ZOOM).
  const served = await open(page, "kind=delhi");
  await ready(page);
  await expect.poll(() => withMap<number>(page, FILLED_SHARE), { timeout: 10_000 }).toBeGreaterThan(0.2);
  expect(await withMap<number>(page, "(map) => map.getZoom()")).toBeLessThan(8);
  await expect.poll(() => renderedFills(page)).toContain("IN-DL");
  onlyOurHost(served);
});

test("the districts of Kerala fill, fit the card and name their year", async ({ page }) => {
  // MAPS-1b-ii: the districts file loads only for a map of districts, and a press reads one district.
  const served = await open(page, "kind=kerala");
  await ready(page);
  const asks = (name: string) => served.requests.filter((u) => u.endsWith(`/api/maps/boundary/${name}`)).length;
  expect(asks("india-districts")).toBeGreaterThan(0);
  expect(asks("india-districts"), "no more asks than the states file").toBeLessThanOrEqual(asks("india-states"));
  expect(tileCalls(served), "an outline map asks for no tile").toEqual([]);
  const fills = () => withMap<string[]>(page, `(map) => [...new Set(map.queryRenderedFeatures({ layers: ["cc-districts-fill"] }).filter((f) => f.state.v > 0).map((f) => f.properties.key))]`);
  await expect.poll(async () => (await fills()).length, { timeout: 10_000 }).toBe(14);
  // The fit is of the state of the districts, not of India.
  const zoom = await withMap<number>(page, "(map) => map.getZoom()");
  expect(zoom).toBeGreaterThan(4.5);
  expect(zoom).toBeLessThan(8);
  const at = await withMap<{ x: number; y: number }>(page, "(map) => map.project([76.6, 10.05])");
  const box = (await page.locator("canvas.maplibregl-canvas").boundingBox())!;
  await page.mouse.click(box.x + at.x, box.y + at.y);
  await expect(page.locator("[data-map-readout]")).toHaveText("Ernakulam: 120");
  await expect(page.getByText(/^The districts are those of the Census of 2011\./)).toBeVisible();
  onlyOurHost(served);
});

test("a map of states never loads the districts file", async ({ page }) => {
  const served = await open(page, "kind=states");
  await ready(page);
  expect(served.requests.some((u) => u.endsWith("/api/maps/boundary/india-districts"))).toBe(false);
  onlyOurHost(served);
});

test("France and Germany fit Europe, not the whole world", async ({ page }) => {
  // P2-2: the box of France holds French Guiana, so the box of each polygon fits zoom 1.3. The main
  // land fits about zoom 2.9 in a card of 320 px, less the legend and the credit.
  const served = await open(page, "kind=europe");
  await ready(page);
  await expect.poll(() => withMap<number>(page, "(map) => map.getZoom()"), { timeout: 10_000 }).toBeGreaterThan(2.5);
  // The main land of both (Brest to Görlitz, the Pyrenees to the Baltic) is inside the card.
  const inside = await withMap<boolean>(page, `(map) => {
    const a = map.project([-4.8, 54.9]), b = map.project([15.0, 42.3]);
    const c = map.getCanvas();
    return a.x >= 0 && a.y >= 0 && b.x <= c.clientWidth && b.y <= c.clientHeight;
  }`);
  expect(inside).toBe(true);
  const keys = await renderedFills(page);
  expect(keys).toEqual(expect.arrayContaining(["FR", "DE"]));
  onlyOurHost(served);
});

test("values under 1 fill on a ramp, and the legend names each step", async ({ page }) => {
  // P2-3: a win rate of 0.42 gave one step and no legend.
  const served = await open(page, "kind=rates");
  await ready(page);
  const steps = await page.locator("[data-map-legend] li").allTextContents();
  expect(steps.length).toBeGreaterThan(2);
  expect(new Set(steps).size).toBe(steps.length);
  await expect.poll(() => renderedFills(page)).toContain("IN-KL");
  // The step colour of the highest and the lowest value, from the fill of the style.
  const colours = await withMap<string[]>(page, `(map) => {
    const step = map.getPaintProperty("cc-states-fill", "fill-color");
    const of = (v) => { let c = step[2]; for (let i = 3; i < step.length; i += 2) if (v >= step[i]) c = step[i + 1]; return c; };
    return [of(map.getFeatureState({ source: "cc-states", id: "IN-KA" }).v), of(map.getFeatureState({ source: "cc-states", id: "IN-KL" }).v)];
  }`);
  expect(colours[0]).not.toEqual(colours[1]);
  onlyOurHost(served);
});

test("the card names the regions that the tool left out", async ({ page }) => {
  // P2-4: a member who typed "Orrisa" learns it from the card, not only the model.
  const served = await open(page, "kind=leftout");
  await ready(page);
  await expect(page.locator("[data-map-tool-card]").getByText(/^2 regions are not on the map\./)).toBeVisible();
  onlyOurHost(served);
});

/**
 * Each pin and its name, in the px of the canvas: inside the card, and above the credit strip. The
 * name is LABEL_OFFSET_EM (1.2 em) under the pin, in a line of 11 px. A name past 10 em wraps at a
 * space, as MapLibre wraps it ("560066, Bengaluru, Karnataka", MAPS-3a fix round 1).
 */
const PINS_CLEAR = `(map) => {
  const canvas = map.getCanvas();
  const [W, H] = [canvas.clientWidth, canvas.clientHeight];
  const at = canvas.getBoundingClientRect();
  const creditTop = document.querySelector("[data-map-credit]").getBoundingClientRect().top - at.top;
  const ctx = document.createElement("canvas").getContext("2d");
  ctx.font = "11px sans-serif";
  return map.getStyle().sources["cc-markers"].data.features.map((f) => {
    const p = map.project(f.geometry.coordinates);
    const lines = [];
    for (const word of f.properties.label.split(" ")) {
      const joined = lines.length ? lines[lines.length - 1] + " " + word : "";
      if (joined && ctx.measureText(joined).width <= 110) lines[lines.length - 1] = joined;
      else lines.push(word);
    }
    const half = Math.max(...lines.map((line) => ctx.measureText(line).width)) / 2;
    const bottom = p.y + 1.2 * 11 + 1.2 * 11 * lines.length;
    const clear = p.x - 7 >= 0 && p.x + 7 <= W && p.y - 7 >= 0 && p.y + 7 <= H
      && p.x - half >= 0 && p.x + half <= W && bottom <= creditTop;
    return clear ? "" : f.properties.label;
  }).filter(Boolean);
}`;

for (const kind of ["points", "wide", "places"]) {
  test(`each pin and its name stay clear of the edge and the credit, also after the card narrows (${kind})`, async ({ page }) => {
    // P2-5: the fit kept no room for the names or the credit, and it ran once, before the card had
    // its last width.
    const served = await open(page, `kind=${kind}`);
    await ready(page);
    await expect.poll(() => withMap<string[]>(page, PINS_CLEAR), { timeout: 10_000 }).toEqual([]);
    await page.setViewportSize({ width: 390, height: 800 });
    await expect.poll(() => page.evaluate(() => document.querySelector("canvas.maplibregl-canvas")!.clientWidth)).toBeLessThan(400);
    await expect.poll(() => withMap<string[]>(page, PINS_CLEAR), { timeout: 10_000 }).toEqual([]);
    onlyOurHost(served);
  });
}

test("a card that opens on a phone keeps each pin and its name inside", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  const served = await open(page, "kind=points");
  await ready(page);
  await expect.poll(() => withMap<string[]>(page, PINS_CLEAR), { timeout: 10_000 }).toEqual([]);
  onlyOurHost(served);
});

test("the space that the chat keeps while the card loads is the height of a card", async ({ page }) => {
  // P3: the placeholder was 384 px, and a card of points is about 356 px. The slot of MessageBubble
  // and the card have the same top gap (mt-3), and the box of an element holds no margin.
  const served = await open(page, "kind=points");
  await ready(page);
  const card = (await page.locator("[data-map-tool-card]").boundingBox())!;
  const slot = await page.evaluate(() => (window as unknown as { __slotPx: number }).__slotPx);
  expect(Math.abs(card.height - slot), `card ${card.height} px, slot ${slot} px`).toBeLessThanOrEqual(8);
  onlyOurHost(served);
});

for (const [kind, islands] of [["lakshadweep", true], ["andaman", true], ["kerala", false]] as const) {
  test(`only an island district draws the halo (${kind}, task 6494)`, async ({ page }) => {
    // The layer filter reads the district key. A filter that MapLibre rejects draws nothing.
    const served = await open(page, `kind=${kind}`);
    await ready(page);
    const count = (id: string) => withMap<number>(page, `(map) => map.queryRenderedFeatures({ layers: ["${id}"] }).filter((f) => f.state.v > 0).length`);
    await expect.poll(() => count("cc-districts-fill"), { timeout: 10_000 }).toBeGreaterThan(0);
    if (islands) await expect.poll(() => count("cc-districts-halo"), { timeout: 10_000 }).toBeGreaterThan(0);
    else expect(await count("cc-districts-halo")).toBe(0);
    onlyOurHost(served);
  });
}
