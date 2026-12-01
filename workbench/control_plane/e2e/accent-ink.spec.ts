/**
 * UI-INK (task 4788): the member's chat bubble reads on every accent.
 *
 * The COMPUTED paint, not a class name. Each case stores an accent as
 * Settings → Appearance does, loads a real page, and measures the bubble's text
 * against its fill: the glass look in dark and light, and the Aroh brand.
 */
import { expect, test, type Page } from "@playwright/test";
import { contrast } from "../src/lib/theme/contrast";

/** The classes of the member's own bubble (`MessageBubble.tsx`). */
const BUBBLE = "bg-primary/15 text-foreground glass:bg-primary glass:text-primary-foreground";
const SOLID = "bg-primary text-primary-foreground";
/** A raw filled control, and the primary classes of `ui/Button.tsx`. */
const HOVERS = [
  "bg-primary text-primary-foreground hover:bg-primary-hover",
  "cc-button bg-primary text-primary-foreground hover:opacity-90 glass:not-disabled:hover:opacity-100 glass:not-disabled:hover:bg-primary-hover",
];

const ACCENTS: Array<string | null> = [
  null, // the app's own blue
  "hsl(206 100% 42%)", // Azure, the accent of the owner's report
  "hsl(258 60% 55%)",
  "hsl(158 64% 38%)",
  "hsl(32 95% 48%)",
  "hsl(347 77% 50%)",
  "#0a84ff",
  "#ffcc00",
  "#14213d",
];

async function paint(page: Page, classes: string) {
  return page.evaluate((c) => {
    const el = document.createElement("div");
    el.className = c;
    el.textContent = "Add a site visit app";
    document.body.appendChild(el);
    // A computed colour can be any CSS colour space. A canvas turns it into sRGB.
    const hex = (value: string) => {
      const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
      ctx.fillStyle = value;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      return { hex: "#" + [r, g, b].map((n) => n.toString(16).padStart(2, "0")).join(""), alpha: a };
    };
    const style = getComputedStyle(el);
    const out = { ink: hex(style.color), fill: hex(style.backgroundColor) };
    el.remove();
    return out;
  }, classes);
}

/** The paint of one control under the pointer, with its filter and opacity. */
async function hoverPaint(page: Page, classes: string) {
  await page.evaluate((c) => {
    const el = document.createElement("button");
    el.id = "ink-hover";
    el.className = c;
    el.textContent = "Add a site visit app";
    el.style.cssText = "position:fixed;top:8px;left:8px;z-index:2147483647;transition:none;padding:8px";
    document.body.appendChild(el);
  }, classes);
  const probe = page.locator("#ink-hover");
  const rest = await probe.evaluate((el) => getComputedStyle(el).backgroundColor);
  await probe.hover();
  const out = await probe.evaluate((el) => {
    const hex = (value: string) => {
      const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
      ctx.fillStyle = value;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      return { hex: "#" + [r, g, b].map((n) => n.toString(16).padStart(2, "0")).join(""), alpha: a };
    };
    const style = getComputedStyle(el);
    const got = {
      ink: hex(style.color),
      fill: hex(style.backgroundColor),
      background: style.backgroundColor,
      dimmed: style.filter !== "none" || style.opacity !== "1",
    };
    el.remove();
    return got;
  });
  await page.mouse.move(600, 600);
  return { ...out, changed: out.background !== rest };
}

test("the chat bubble and a primary fill read at 4.5 : 1 on every accent, in both modes", async ({ page }) => {
  test.setTimeout(240_000);
  await page.route("**/api/**", (route) => route.fulfill({ json: {} }));
  await page.goto("/settings/appearance");
  const failures: string[] = [];
  for (const accent of ACCENTS) {
    await page.evaluate((a) => {
      for (const key of Object.keys(localStorage)) if (key.startsWith("cc-accent")) localStorage.removeItem(key);
      if (a) localStorage.setItem("cc-accent", a);
    }, accent);
    await page.reload();
    await page.waitForLoadState("domcontentloaded");
    if (accent) {
      // The store writes the pair once it reads the stored accent.
      await page.waitForFunction(() => document.documentElement.style.getPropertyValue("--primary-foreground") !== "");
    }
    for (const brand of [null, "aroh"]) {
      for (const light of [false, true]) {
        await page.evaluate(
          ([isLight, name]) => {
            const root = document.documentElement;
            root.classList.toggle("light", isLight as boolean);
            if (name) root.setAttribute("data-brand", name as string);
            else root.removeAttribute("data-brand");
          },
          [light, brand] as const,
        );
        for (const classes of [BUBBLE, SOLID]) {
          const got = await paint(page, classes);
          const ratio = contrast(got.ink.hex, got.fill.hex) ?? 0;
          const where = `accent=${accent ?? "default"} brand=${brand ?? "metorite"} ${light ? "light" : "dark"} ${classes === BUBBLE ? "bubble" : "solid"}`;
          if (got.fill.alpha !== 255 || ratio < 4.5) {
            failures.push(`${where}: ${got.ink.hex} on ${got.fill.hex} = ${ratio.toFixed(2)} (alpha ${got.fill.alpha})`);
          }
          // The owner's rule: a blue or darker accent draws white.
          if (accent === "hsl(206 100% 42%)" && got.ink.hex !== "#ffffff") failures.push(`${where}: ink ${got.ink.hex}`);
        }
        for (const classes of HOVERS) {
          const got = await hoverPaint(page, classes);
          const ratio = contrast(got.ink.hex, got.fill.hex) ?? 0;
          if (!got.changed || got.dimmed || got.fill.alpha !== 255 || ratio < 4.5) {
            failures.push(
              `accent=${accent ?? "default"} brand=${brand ?? "metorite"} ${light ? "light" : "dark"} hover ${classes.split(" ")[0]}: ` +
                `${got.ink.hex} on ${got.fill.hex} = ${ratio.toFixed(2)} (changed ${got.changed}, dimmed ${got.dimmed})`,
            );
          }
        }
      }
    }
  }
  expect(failures).toEqual([]);
});
