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

test("past the limit the map shows bubbles, and the list says to zoom in", async ({ page }) => {
  await open(page, "mode=light&bubbles=1");
  const counts = await page.evaluate(() => {
    const map = window.__maps.at(-1) as { queryRenderedFeatures(o: unknown): { properties: { n: number } }[] };
    return map.queryRenderedFeatures({ layers: ["cc-bubbles"] }).map((f) => f.properties.n);
  });
  expect(counts.length).toBeGreaterThan(3);
  await expect(page.getByTestId("map-list")).toContainText("Zoom in to list them");
  await expect(page.getByRole("button", { name: "Select in view" })).toBeDisabled();
  await shot(page, "4-light-bubbles");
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

test("on a phone the list is a sheet over the map", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 780 });
  await open(page, "mode=light&mobile=1&height=700");
  const sheet = page.getByTestId("map-sheet");
  await expect(sheet).toBeVisible();
  await expect(page.getByTestId("map-list")).toHaveCount(0);
  // The credit of the map stays above the sheet (rule 7).
  const credit = await page.getByRole("link", { name: /OpenStreetMap/ }).boundingBox();
  const top = (await sheet.boundingBox())!.y;
  expect(credit!.y + credit!.height).toBeLessThanOrEqual(top + 1);
  await shot(page, "7-phone-collapsed");
  await sheet.getByRole("button").first().click();
  await expect(page.getByTestId("map-list")).toBeVisible();
  await shot(page, "8-phone-sheet");
});
