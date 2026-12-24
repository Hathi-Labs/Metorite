/**
 * The Map layout of the CRM lists in a real Chromium (CRX rung 11d, task 6243).
 *
 * `e2e/maps/mapHarness.ts` serves `MapLayout` at `http://maps.test/?case=layout`, with the tiles
 * of the fixture street map, the boundary files, and a stub of the reads of the gateway. It checks
 * the layout as a member uses it: the records in view beside the map, a card with its acts, the
 * records in view for the bulk edit, the chip of the records with no place, "Go to a place", the
 * bubbles past the limit, and the sheet of a phone.
 *
 * `MAP_SHOTS_DIR` names a folder: then the spec also saves the captures of the PR (light, compact,
 * a changed accent, and 390 px). Without it, it saves none.
 */
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { buildHarness, HOST, serveHarness, WEBGL_ARGS, type Harness } from "./maps/mapHarness";

test.use({
  launchOptions: {
    args: WEBGL_ARGS,
    ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
  },
  viewport: { width: 1280, height: 720 },
});
test.describe.configure({ mode: "serial" });

const SHOTS = process.env.MAP_SHOTS_DIR;
let harness: Harness;
test.beforeAll(async () => {
  harness = await buildHarness();
});

async function open(page: Page, query: string): Promise<void> {
  await serveHarness(page, harness, {});
  await page.goto(`${HOST}/?case=layout&${query}`);
  await expect(page.locator("[data-map-phase]")).toHaveAttribute("data-map-phase", "ready", { timeout: 30_000 });
  await page.waitForFunction(() => {
    const m = window.__maps.at(-1) as { loaded(): boolean; areTilesLoaded(): boolean } | undefined;
    return Boolean(m && m.loaded() && m.areTilesLoaded());
  }, null, { timeout: 30_000 });
}

async function shot(page: Page, name: string): Promise<void> {
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

const log = (page: Page, kind: string) => page.evaluate((k) => window.__log.filter((e) => e.kind === k).map((e) => e.data), kind);

test("the list beside the map holds the records in view, with the money of each currency apart", async ({ page }) => {
  await open(page, "mode=light");
  const head = page.getByTestId("map-list").locator("h2");
  await expect(head).toHaveText(/\d[\d,]* in view/);
  const totals = page.getByTestId("map-totals");
  await expect(totals).toContainText("₹");
  await expect(totals).toContainText("USD");
  await shot(page, "1-light-default");
});

test("a press on a row flies to the record, and a pin opens its card with the acts", async ({ page }) => {
  await open(page, "mode=light&mv=1");
  await page.getByRole("button", { name: /^Show .* on the map$/ }).first().click();
  await page.waitForTimeout(1500);
  const box = await page.locator("[data-map-phase]").boundingBox();
  await page.mouse.click(box!.x + box!.width / 2, box!.y + box!.height / 2 - 4);
  const card = page.getByTestId("map-card");
  await expect(card).toBeVisible();
  await expect(card.getByRole("button", { name: "Open record" })).toBeVisible();
  // A deal has no phone: the first deal has a contact with none, so the phone of its company answers.
  await expect(card.getByRole("link", { name: /^Call / })).toHaveAttribute("href", /^tel:\+912055500100/);
  await expect(card.getByRole("link", { name: /^Email / })).toHaveCount(0);
  await expect(card).toContainText("Pune, Maharashtra");
  await expect(card).toContainText("The place of its company");
  await shot(page, "2-light-card");
});

test("after a reload at a view in the address, the list and Select in view hold the view only", async ({ page }) => {
  await open(page, "mode=light&mv=1");
  const inView = Number((await page.getByTestId("map-list").locator("h2").innerText()).replace(/\D/g, ""));
  // Mumbai at zoom 9 holds 70 of the 665 records.
  expect(inView).toBeGreaterThan(0);
  expect(inView).toBeLessThan(200);
  await page.getByRole("button", { name: "Select in view" }).click();
  expect(await log(page, "select")).toEqual([inView]);
});

test("a reload token reads the points again", async ({ page }) => {
  await open(page, "mode=light");
  const before = await page.evaluate(() => (window as unknown as { __reads: () => number }).__reads());
  await page.evaluate(() => (window as unknown as { __reload: () => void }).__reload());
  await expect.poll(() => page.evaluate(() => (window as unknown as { __reads: () => number }).__reads())).toBeGreaterThan(before);
});

test("a filter that matches no record says so, with the way out", async ({ page }) => {
  await serveHarness(page, harness, {});
  await page.goto(`${HOST}/?case=layout&mode=light&empty=1&filtered=1`);
  await expect(page.getByTestId("map-none")).toContainText("No record matches the filters.");
  await page.getByRole("button", { name: "Clear filters" }).click();
  expect(await log(page, "clear")).toEqual([1]);
});

const mapHeight = (page: Page) => page.locator("[data-map-phase]").first().evaluate((el) => el.getBoundingClientRect().height);
const reads = (page: Page) => page.evaluate(() => (window as unknown as { __reads: () => number }).__reads());

test("after a filter that matches nothing, Clear filters reads again and the map comes back at full height", async ({ page }) => {
  await serveHarness(page, harness, {});
  await page.goto(`${HOST}/?case=layout&mode=light&mv=1&emptyFirst=1&filtered=1`);
  await expect(page.getByTestId("map-none")).toContainText("No record matches the filters.");
  expect(await reads(page)).toBe(1);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect.poll(() => reads(page)).toBeGreaterThanOrEqual(2);
  await expect(page.locator("[data-map-phase]").first()).toHaveAttribute("data-map-phase", "ready", { timeout: 30_000 });
  expect(await mapHeight(page)).toBeGreaterThan(500);
  await expect(page.getByTestId("map-list").locator("h2")).toHaveText(/\d+ in view/);
});

test("after a failed read, Try again reads again and the map comes back at full height", async ({ page }) => {
  await serveHarness(page, harness, {});
  await page.goto(`${HOST}/?case=layout&mode=light&mv=1&fail=1`);
  await expect(page.getByRole("alert")).toContainText("The map did not load the records.");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect.poll(() => reads(page)).toBeGreaterThanOrEqual(2);
  await expect(page.locator("[data-map-phase]").first()).toHaveAttribute("data-map-phase", "ready", { timeout: 30_000 });
  expect(await mapHeight(page)).toBeGreaterThan(500);
});

test("past the limit, the first read after a reload counts the box in view, not the world", async ({ page }) => {
  await open(page, "mode=light&bubbles=1&mv=1");
  await expect.poll(async () => (await page.evaluate(() => (window as unknown as { __asks: { bbox?: unknown }[] }).__asks)).some((a) => a.bbox)).toBe(true);
  const heading = await page.getByTestId("map-list").locator("h2").innerText();
  expect(Number(heading.replace(/\D/g, ""))).toBeLessThan(665);
  // The first read had no box, so it asked at the zoom of the world, not at the street zoom of the view.
  const first = (await page.evaluate(() => (window as unknown as { __asks: { zoom?: number }[] }).__asks))[0];
  expect(first.zoom).toBeLessThan(2);
});

test("a slow older answer never replaces a newer one", async ({ page }) => {
  await serveHarness(page, harness, {});
  await page.goto(`${HOST}/?case=layout&mode=light&slow=1`);
  await page.waitForFunction(() => typeof (window as unknown as { __reload?: unknown }).__reload === "function");
  // The first read is in flight (it answers in 1.8 s). A second read answers at once.
  await page.evaluate(() => (window as unknown as { __reload: () => void }).__reload());
  await expect(page.locator("[data-map-phase]").first()).toHaveAttribute("data-map-phase", "ready", { timeout: 30_000 });
  await page.waitForTimeout(2600);
  await expect(page.getByTestId("map-list").locator("h2")).toHaveText("665 in view");
  await expect(page.getByTestId("map-list")).not.toContainText("STALE");
});

test("Show more lists each record once, whatever the presses", async ({ page }) => {
  await open(page, "mode=light&nopage=1");
  await page.getByTestId("map-noplace").click();
  await expect(page.getByTestId("map-list").locator("h2")).toHaveText("Showing 10 of 30");
  const more = page.getByRole("button", { name: "Show more" });
  await more.dblclick();
  await expect(page.getByTestId("map-list").locator("h2")).toHaveText("Showing 20 of 30");
  await page.waitForTimeout(800);
  const asks = await page.evaluate(() => (window as unknown as { __asks: { unplaced?: boolean; offset?: number }[] }).__asks.filter((a) => a.unplaced && a.offset === 10).length);
  expect(asks).toBe(1);
  await expect(page.getByTestId("map-list").getByRole("listitem")).toHaveCount(21);
});

test("at 390 px a smaller cluster never draws its count inside a larger one", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 780 });
  await open(page, "mode=light&mobile=1&height=700&mv=17,77,5.2");
  const bad = await page.evaluate(() => {
    const map = window.__maps.at(-1) as {
      queryRenderedFeatures(o: unknown): { properties: { point_count: number }; geometry: { coordinates: [number, number] } }[];
      project(c: [number, number]): { x: number; y: number };
    };
    const radius = (n: number) => (n < 10 ? 13 : n < 40 ? 17 : n < 120 ? 22 : 28);
    const at = (f: { geometry: { coordinates: [number, number] } }) => map.project(f.geometry.coordinates);
    const circles = map.queryRenderedFeatures({ layers: ["cc-clusters"] });
    const labels = map.queryRenderedFeatures({ layers: ["cc-cluster-count"] });
    const out: string[] = [];
    for (const l of labels) {
      for (const c of circles) {
        if (c.properties.point_count <= l.properties.point_count) continue;
        const a = at(l);
        const b = at(c);
        if (Math.hypot(a.x - b.x, a.y - b.y) < radius(c.properties.point_count)) out.push(`${l.properties.point_count} in ${c.properties.point_count}`);
      }
    }
    return out;
  });
  expect(bad).toEqual([]);
});

test("a circle that no larger circle touches keeps its count", async ({ page }) => {
  // 72 map jumps (2 sizes x 3 places x 12 zooms), each waiting for the map to settle. That takes
  // about 45 s, the default limit, so the case timed out at random on CI. The sampling stays the
  // same, because LIMIT below was measured on these exact views (4 at padding 8, 10 at 14).
  test.setTimeout(150_000);
  const all: string[] = [];
  // Two counts of each view stay hidden by the name of a point at zoom 9. At a padding of 14 the
  // same views hide 10, so the limit tells the two apart.
  const LIMIT = 4;
  for (const [w, h, extra] of [[1280, 720, ""], [390, 780, "&mobile=1&height=700"]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await open(page, `mode=light${extra}`);
    const hidden = await page.evaluate(async () => {
      const map = window.__maps.at(-1) as any;
      const radius = (n: number) => (n < 10 ? 13 : n < 40 ? 17 : n < 120 ? 22 : 28);
      const out: string[] = [];
      for (const [lat, lng] of [[22, 79], [19.07, 72.87], [12.97, 77.59]]) {
        for (let z = 3.5; z <= 9.01; z += 0.5) {
          map.jumpTo({ center: [lng, lat], zoom: z });
          await new Promise((r) => map.once("idle", r));
          const circles = map.queryRenderedFeatures({ layers: ["cc-clusters"] });
          const labelled = new Set(map.queryRenderedFeatures({ layers: ["cc-cluster-count"] }).map((f: any) => f.properties.cluster_id));
          const pts = circles.map((c: any) => ({ id: c.properties.cluster_id, n: c.properties.point_count, p: map.project(c.geometry.coordinates) }));
          const W = map.getCanvas().clientWidth, H = map.getCanvas().clientHeight;
          for (const c of pts) {
            if (c.p.x < 40 || c.p.y < 40 || c.p.x > W - 40 || c.p.y > H - 40 || labelled.has(c.id)) continue;
            const touched = pts.some((o: any) => o.id !== c.id && Math.hypot(o.p.x - c.p.x, o.p.y - c.p.y) < radius(o.n) + radius(c.n));
            if (!touched) out.push(`${W}px z${z} ${lat},${lng}: ${c.n}`);
          }
        }
      }
      return out;
    });
    all.push(...hidden);
  }
  expect(all.length).toBeLessThanOrEqual(LIMIT);
});

test("the list shows owner names and no address", async ({ page }) => {
  await open(page, "mode=light");
  const text = await page.getByTestId("map-list").innerText();
  expect(text).not.toContain("@");
  expect(text).toContain("Meera");
});

test("an approximate point is hollow, and its card says Approximate", async ({ page }) => {
  await open(page, "mode=light&mv=1");
  const row = page.getByTestId("map-list").locator("li", { has: page.getByRole("img", { name: "Approximate place" }) }).first();
  await row.getByRole("button").first().click();
  await page.waitForTimeout(1500);
  const box = await page.locator("[data-map-phase]").boundingBox();
  await page.mouse.click(box!.x + box!.width / 2, box!.y + box!.height / 2 - 4);
  await expect(page.getByTestId("map-approx")).toHaveText("Approximate: the centre of Pune.");
  await expect(page.getByTestId("map-card")).not.toContainText("411001");
  await shot(page, "9-light-approximate-card");
  const hollow = await page.evaluate(() => {
    const map = window.__maps.at(-1) as { queryRenderedFeatures(o: unknown): { properties: { a?: number } }[] };
    return map.queryRenderedFeatures({ layers: ["cc-points"] }).filter((f) => f.properties.a === 1).length;
  });
  expect(hollow).toBeGreaterThan(0);
});

test("Select in view gives the records in view, and Go to a place moves the map", async ({ page }) => {
  await open(page, "mode=light");
  const inView = Number((await page.getByTestId("map-list").locator("h2").innerText()).replace(/\D/g, ""));
  await page.getByRole("button", { name: "Select in view" }).click();
  expect(await log(page, "select")).toEqual([inView]);
  await page.getByRole("textbox", { name: "Go to a place" }).fill("411001");
  await page.getByRole("button", { name: "Go to a place" }).click();
  await expect.poll(async () => ((await log(page, "view")).at(-1) as { lat: number }).lat, { timeout: 8000 }).toBeCloseTo(18.52, 0);
  await page.getByRole("textbox", { name: "Go to a place" }).fill("Karnataka");
  await page.getByRole("button", { name: "Go to a place" }).click();
  await expect.poll(async () => ((await log(page, "view")).at(-1) as { lat: number }).lat, { timeout: 8000 }).toBeLessThan(16);
  await page.getByRole("textbox", { name: "Go to a place" }).fill("Atlantis");
  await page.getByRole("button", { name: "Go to a place" }).click();
  await expect(page.getByRole("status")).toContainText('We found no place for "Atlantis"');
});

test("the chip says how many have no place, and a press lists them", async ({ page }) => {
  await open(page, "mode=light");
  const chip = page.getByTestId("map-noplace");
  await expect(chip).toHaveText("14 have no place");
  await chip.click();
  await expect(page.getByTestId("map-list").locator("h2")).toHaveText("14 have no place");
  await expect(page.getByTestId("map-list").getByRole("listitem")).toHaveCount(14);
  await shot(page, "3-light-no-place");
  await page.getByRole("button", { name: "Back to the map" }).click();
  await expect(page.getByTestId("map-list").locator("h2")).toHaveText(/in view/);
});

test("past the limit the map shows bubbles, and the list holds the records of the view a page at a time", async ({ page }) => {
  await open(page, "mode=light&bubbles=1");
  const counts = await page.evaluate(() => {
    const map = window.__maps.at(-1) as { queryRenderedFeatures(o: unknown): { properties: { n: number } }[] };
    return map.queryRenderedFeatures({ layers: ["cc-bubbles"] }).map((f) => f.properties.n);
  });
  expect(counts.length).toBeGreaterThan(3);
  const list = page.getByTestId("map-list");
  // The list holds the records of the view from the server, a page at a time.
  await expect(list.getByRole("button", { name: /^Show .* on the map$/ })).toHaveCount(40);
  await expect(list.getByTestId("map-view-more")).toBeVisible();
  await list.getByTestId("map-view-more").click();
  await expect(list.getByRole("button", { name: /^Show .* on the map$/ })).toHaveCount(80);
  await expect(page.getByRole("button", { name: "Select in view" })).toBeDisabled();
  await shot(page, "4-light-bubbles");
});

test("the legend names the pin colours and colours by owner or source", async ({ page }) => {
  await open(page, "mode=light&mv=1");
  const legend = page.getByTestId("map-legend");
  await legend.getByRole("button", { name: "Pin colours" }).click();
  await expect(legend.getByRole("list", { name: "Pin colours" }).getByRole("listitem").first()).toBeVisible();
  // A swatch with no colour is a legend that says nothing: the harness stylesheet must hold the dot classes.
  const swatch = legend.getByRole("listitem").first().locator("span").first();
  await expect(swatch).not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  const stages = await legend.getByRole("listitem").allInnerTexts();
  await legend.getByRole("button", { name: "Owner" }).click();
  const owners = await legend.getByRole("listitem").allInnerTexts();
  expect(owners.length).toBeGreaterThan(0);
  expect(owners).not.toEqual(stages);
  // CRX 11d-d: the four owners have four colours, and the dot of a row is one of them.
  const paint = (all: Element[]) => all.map((el) => getComputedStyle(el).backgroundColor);
  const swatches = await legend.getByRole("listitem").locator("span[aria-hidden]").evaluateAll(paint);
  expect(swatches).toHaveLength(owners.length);
  expect(new Set(swatches).size).toBe(owners.length);
  expect(swatches).not.toContain("rgba(0, 0, 0, 0)");
  const rows = await page.getByTestId("map-row-dot").evaluateAll(paint);
  expect(rows.length).toBeGreaterThan(0);
  for (const dot of rows) expect(swatches).toContain(dot);
  await expect(legend.getByRole("button", { name: "Owner" })).toHaveAttribute("aria-pressed", "true");
  await expect(legend.getByRole("button", { name: "Stage" })).toHaveAttribute("aria-pressed", "false");
  // The toggle stays where it was pressed: the card opens above it.
  const toggle = await legend.getByRole("button", { name: "Pin colours" }).boundingBox();
  await legend.getByRole("button", { name: "Pin colours" }).click();
  await legend.getByRole("button", { name: "Pin colours" }).click();
  expect((await legend.getByRole("button", { name: "Pin colours" }).boundingBox())!.y).toBeCloseTo(toggle!.y, 0);
  await page.mouse.move(5, 5);
  await page.waitForTimeout(400);
  await shot(page, "10-light-legend-owner");
});

test("a failed read of the list of the view says so and offers Try again", async ({ page }) => {
  await open(page, "mode=light&bubbles=1&failview=1");
  const list = page.getByTestId("map-list");
  await expect(list.getByTestId("map-view-failed")).toContainText("did not load");
  await page.evaluate(() => ((window as unknown as { __viewOk: boolean }).__viewOk = true));
  await list.getByRole("button", { name: "Try again" }).click();
  await expect(list.getByRole("button", { name: /^Show .* on the map$/ }).first()).toBeVisible();
  await expect(list.getByTestId("map-view-failed")).toHaveCount(0);
});

test("the card logs a call, and Select in view marks the pins in the list", async ({ page }) => {
  await open(page, "mode=light&mv=1");
  await page.getByRole("button", { name: "Select in view" }).click();
  await expect(page.getByTestId("map-picked")).toContainText("selected");
  await page.getByRole("button", { name: /^Show .* on the map$/ }).first().click();
  await page.waitForTimeout(1500);
  const box = await page.locator("[data-map-phase]").boundingBox();
  await page.mouse.click(box!.x + box!.width / 2, box!.y + box!.height / 2 - 4);
  await page.getByTestId("map-card").getByRole("button", { name: /^Log call/ }).click();
  expect((await log(page, "logcall")).length).toBe(1);
  await shot(page, "11-light-selected");
});

test("light, compact, and a changed accent", async ({ page }) => {
  await open(page, "mode=light");
  await page.evaluate(() => {
    document.documentElement.style.fontSize = "92%";
    document.documentElement.style.setProperty("--primary", "#7c3aed");
  });
  await page.waitForTimeout(800);
  await shot(page, "5-light-compact-accent");
  await page.evaluate(() => document.documentElement.classList.remove("light"));
  await page.waitForTimeout(800);
  await shot(page, "6-dark-compact-accent");
});

test("on a phone the list is a sheet over the map", async ({ browser }) => {
  // A real phone has a touch screen: no mouse pointer, so no hover ring.
  const context = await browser.newContext({ viewport: { width: 390, height: 780 }, hasTouch: true, isMobile: true });
  const page = await context.newPage();
  await open(page, "mode=light&mobile=1&height=700");
  const sheet = page.getByTestId("map-sheet");
  await expect(sheet).toBeVisible();
  await expect(page.getByTestId("map-list")).toHaveCount(0);
  // The credit of the map stays above the sheet (rule 7).
  const credit = await page.getByRole("link", { name: /OpenStreetMap/ }).boundingBox();
  const top = (await sheet.boundingBox())!.y;
  expect(credit!.y + credit!.height).toBeLessThanOrEqual(top + 1);
  await shot(page, "7-phone-collapsed");
  await page.getByTestId("map-legend").getByRole("button", { name: "Pin colours" }).tap();
  await shot(page, "12-phone-legend-open");
  await page.getByTestId("map-legend").getByRole("button", { name: "Pin colours" }).tap();
  await sheet.getByRole("button").first().tap();
  await expect(page.getByTestId("map-list")).toBeVisible();
  await shot(page, "8-phone-sheet");
  await context.close();
});
