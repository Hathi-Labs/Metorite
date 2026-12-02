/**
 * UI-INK-2 (task 4897): the accent AS TEXT reads on every accent.
 *
 * The COMPUTED paint, not a class name. `text-primary` draws the accent as a
 * link, a count or a label. It sits on the page surface and on a 15% tint of the
 * accent fill (an open rail count, a peek pill, a drawer count). Each case
 * stores an accent as Settings → Appearance does, loads a real page, and
 * measures the text against what the browser paints under it.
 */
import { expect, test, type Page } from "@playwright/test";
import { contrast } from "../src/lib/theme/contrast";
import { ACCENTS, useAccent, useModeAndBrand } from "./accentPaint";

/** The classes of a tint pill: `NeedsDot`, a peek pill and a drawer count. */
const TINT_PILL = "text-primary bg-primary/15";
const BARE_TEXT = "text-primary";

/**
 * The text and what is under it, as sRGB hex. The probe sits on `--card`, an
 * opaque surface of the page, so the tint composites over a known colour.
 */
async function paint(page: Page, classes: string) {
  return page.evaluate((c) => {
    const host = document.createElement("div");
    host.style.cssText = "position:fixed;top:0;left:0;padding:8px;background:var(--card);z-index:2147483647";
    const el = document.createElement("span");
    el.className = c;
    el.textContent = "11";
    host.appendChild(el);
    document.body.appendChild(host);
    const rgba = (value: string) => {
      const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
      ctx.fillStyle = value;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      return { r, g, b, a };
    };
    const hex = ({ r, g, b }: { r: number; g: number; b: number }) =>
      "#" + [r, g, b].map((n) => n.toString(16).padStart(2, "0")).join("");
    const style = getComputedStyle(el);
    const ink = rgba(style.color);
    const card = rgba(getComputedStyle(host).backgroundColor);
    const tint = rgba(style.backgroundColor);
    const alpha = tint.a / 255;
    const under = {
      r: Math.round(tint.r * alpha + card.r * (1 - alpha)),
      g: Math.round(tint.g * alpha + card.g * (1 - alpha)),
      b: Math.round(tint.b * alpha + card.b * (1 - alpha)),
    };
    const out = { ink: hex(ink), under: hex(under), cardAlpha: card.a, inkAlpha: ink.a, opacity: style.opacity };
    host.remove();
    return out;
  }, classes);
}

test("the accent as text reads at 4.5 : 1 on every accent, bare and on its tint, in both modes", async ({ page }) => {
  test.setTimeout(240_000);
  await page.route("**/api/**", (route) => route.fulfill({ json: {} }));
  await page.goto("/settings/appearance");
  const failures: string[] = [];
  const distinct = new Set<string>();
  for (const accent of ACCENTS) {
    await useAccent(page, accent);
    for (const brand of [null, "aroh"]) {
      for (const light of [false, true]) {
        await useModeAndBrand(page, light, brand);
        for (const classes of [BARE_TEXT, TINT_PILL]) {
          const got = await paint(page, classes);
          const ratio = contrast(got.ink, got.under) ?? 0;
          distinct.add(got.ink);
          const where = `accent=${accent ?? "default"} brand=${brand ?? "metorite"} ${light ? "light" : "dark"} ${classes === BARE_TEXT ? "bare" : "tint"}`;
          if (got.cardAlpha !== 255 || got.inkAlpha !== 255 || got.opacity !== "1" || ratio < 4.5) {
            failures.push(`${where}: ${got.ink} on ${got.under} = ${ratio.toFixed(2)} (card alpha ${got.cardAlpha})`);
          }
        }
      }
    }
  }
  // The token follows the accent: a run that paints one colour for every case
  // would pass the ratio and prove nothing.
  expect(distinct.size).toBeGreaterThanOrEqual(6);
  expect(failures).toEqual([]);
});
