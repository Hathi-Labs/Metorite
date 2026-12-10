/**
 * AROH-10f (task 6050, `aroh_look.md` §8.3): the Aroh look of onboarding.
 * This is the R7 fence of the slice.
 *
 * 1. The Aroh onboarding block sits in the brand layer of `globals.css`, each
 *    of its rules starts with the brand attribute, and it sets no accent token.
 * 2. The glass card and the pill keep the shape of aroh.si.
 * 3. Text on a photograph, and text on the glass card over it, pass 4.5 : 1
 *    on the real pixels, in each scene, each mode and two window sizes.
 * 4. The motion of the block stops for a member who asked for less motion.
 * 5. With the default brand, an onboarding act is the shared `Button`,
 *    byte for byte. With BRAND=aroh, a view has one main act.
 *
 * ⚠️ This file spells no brand colour. It reads each value from the block,
 * because `lib/brandLayer.test.ts` scans this file too.
 *
 * The pixels come from `arohOnboardingPixels.json`. `scripts/
 * aroh-onboarding-pixels.mjs` writes it, and this test fails when a
 * photograph changed after that.
 */
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import Button from "@/components/ui/Button";
import { BRAND_ATTRIBUTE } from "@/lib/brand";
import { arohOnboarding, onboardingFrameOn } from "@/lib/designRefresh";
import { AA_NORMAL_TEXT } from "@/lib/theme/contrast";

import { ArohOnboardingFrame, arohOnboardingPhotos, type OnboardingScene } from "./ArohOnboardingFrame";
import { OnboardingAct } from "./OnboardingAct";
import pixels from "./arohOnboardingPixels.json";

const read = (relative: string) => readFileSync(fileURLToPath(new URL(relative, import.meta.url)), "utf8");
const CSS = read("../../app/globals.css");
const PUBLIC = fileURLToPath(new URL("../../../public", import.meta.url));

const LAYER = CSS.slice(CSS.indexOf("BRAND-LAYER-START"), CSS.indexOf("BRAND-LAYER-END"));
const START = "AROH-ONBOARDING-START";
const END = "AROH-ONBOARDING-END";
/** The block, with its comments taken out. */
const BLOCK = CSS.slice(CSS.indexOf(START), CSS.indexOf(END)).replace(/^[\s\S]*?\*\//, "").replace(/\/\*[\s\S]*?\*\//g, "");

// Built from the attribute name: the brand layer fence lets no other file
// spell the brand selector.
const BRAND = `html[${BRAND_ATTRIBUTE}="aroh"]`;
const HEADS = { light: `${BRAND}.light .ao-frame`, dark: `${BRAND} .ao-frame` } as const;
type Mode = keyof typeof HEADS;

/** The custom properties of the first rule whose head is exactly `head`. */
function tokens(head: string): Record<string, string> {
  const start = BLOCK.indexOf(`\n${head} {`);
  if (start === -1) throw new Error(`no \`${head}\` rule`);
  const body = BLOCK.slice(BLOCK.indexOf("{", start) + 1, BLOCK.indexOf("}", start));
  const out: Record<string, string> = {};
  for (const m of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) out[m[1]] = m[2].trim();
  return out;
}

/** Each rule of the block: its selectors and its body. At-rule lines are dropped. */
function rules(): { selectors: string[]; body: string }[] {
  const flat = BLOCK.replace(/@(container|media)[^{]*\{/g, "");
  return [...flat.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({
    selectors: m[1].split(",").map((s) => s.trim()).filter(Boolean),
    body: m[2],
  }));
}

// ── Colour maths, in sRGB as a browser composites ───────────────────────────
type Rgb = [number, number, number];

function hexRgb(value: string): Rgb {
  let h = value.replace("#", "");
  if (h.length === 3) h = [...h].map((c) => c + c).join("");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as Rgb;
}
const linear = (c: number) => (c / 255 <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4);
const luminance = ([r, g, b]: Rgb) => 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
function ratio(a: Rgb, b: Rgb): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
const over = (top: Rgb, alpha: number, under: Rgb) => top.map((c, i) => c * alpha + under[i] * (1 - alpha)) as Rgb;

type Stop = { rgb: Rgb; alpha: number; at: number };

/** A `linear-gradient(<n>deg, rgba(…) [p%], …)` of the block. */
function gradient(value: string): { angle: number; stops: Stop[] } {
  const angle = Number(value.match(/^linear-gradient\((\d+)deg/)?.[1]);
  const found = [...value.matchAll(/rgba\((\d+), (\d+), (\d+), ([\d.]+)\)(?: (\d+)%)?/g)];
  const stops = found.map((m, i) => ({
    rgb: [Number(m[1]), Number(m[2]), Number(m[3])] as Rgb,
    alpha: Number(m[4]),
    at: m[5] !== undefined ? Number(m[5]) / 100 : i === 0 ? 0 : 1,
  }));
  if (!Number.isFinite(angle) || stops.length < 2) throw new Error(`cannot read ${value}`);
  return { angle, stops };
}

/** The colour and the alpha of a 90deg or a 180deg gradient at a point of the box. */
function at(g: { angle: number; stops: Stop[] }, x: number, y: number): { rgb: Rgb; alpha: number } {
  const t = g.angle === 90 ? x : y;
  const s = g.stops;
  if (t <= s[0].at) return s[0];
  for (let i = 1; i < s.length; i++) {
    if (t > s[i].at) continue;
    const k = (t - s[i - 1].at) / (s[i].at - s[i - 1].at);
    return {
      rgb: s[i].rgb.map((c, j) => s[i - 1].rgb[j] + (c - s[i - 1].rgb[j]) * k) as Rgb,
      alpha: s[i - 1].alpha + (s[i].alpha - s[i - 1].alpha) * k,
    };
  }
  return s[s.length - 1];
}

type Window = keyof typeof pixels.windows;
type Photo = keyof typeof pixels.photos;

/**
 * Where text can be, as fractions of the frame: [x0, x1, y0, y1].
 * Wide: the text column is the left 6 of 11 parts, above the last fifth. The
 * card is in the right half, at any height.
 * Phone: the text is above the card, in the top half. The card can be anywhere.
 */
const ZONES: Record<Window, { text: number[]; card: number[] }> = {
  desktop: { text: [0, 0.56, 0.05, 0.8], card: [0.5, 1, 0, 1] },
  phone: { text: [0, 1, 0.03, 0.46], card: [0, 1, 0, 1] },
};

const SCENES: OnboardingScene[] = ["signin", "welcome", "setup"];
const photoName = (path: string) => path.slice(path.lastIndexOf("/") + 1, -".webp".length) as Photo;

/** The lowest contrast of the on-photo text, and of the two card inks, in one drawing. */
function measure(scene: OnboardingScene, mode: Mode, win: Window) {
  const t = tokens(HEADS[mode]);
  const w = pixels.windows[win];
  const grid = pixels.photos[photoName(arohOnboardingPhotos(scene)[mode])].grids[win];
  const veil = gradient(win === "desktop" ? t["--ao-veil"] : t["--ao-veil-phone"]);
  const glass = gradient(t["--ao-glass"]);
  // The thinnest part of the glass, so the result holds at each point of it.
  const glassAlpha = Math.min(...glass.stops.map((s) => s.alpha));
  const inside = (zone: number[], x: number, y: number) => x >= zone[0] && x <= zone[1] && y >= zone[2] && y <= zone[3];
  const low = { text: Infinity, ink: Infinity, ink2: Infinity };
  for (let r = 0; r < w.rows; r++) {
    for (let c = 0; c < w.columns; c++) {
      const x = (c + 0.5) / w.columns;
      const y = (r + 0.5) / w.rows;
      const i = (r * w.columns + c) * 6;
      const v = at(veil, x, y);
      const ground = over(v.rgb, v.alpha, hexRgb(grid.slice(i, i + 6)));
      if (inside(ZONES[win].text, x, y)) low.text = Math.min(low.text, ratio(hexRgb(t["--ao-on-photo"]), ground));
      if (inside(ZONES[win].card, x, y)) {
        const card = over(glass.stops[0].rgb, glassAlpha, ground);
        low.ink = Math.min(low.ink, ratio(hexRgb(t["--ao-ink"]), card));
        low.ink2 = Math.min(low.ink2, ratio(hexRgb(t["--ao-ink-2"]), card));
      }
    }
  }
  return low;
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("1. the Aroh onboarding block stays in the brand layer", () => {
  it("sits between the brand layer markers, once", () => {
    expect(LAYER).toContain(START);
    expect(LAYER).toContain(END);
    expect(CSS.split(START).length).toBe(2);
  });

  it("starts each selector with the brand attribute, so a Metorite page matches nothing", () => {
    const all = rules();
    expect(all.length).toBeGreaterThan(20);
    for (const rule of all) for (const s of rule.selectors) expect(s.startsWith(BRAND), s).toBe(true);
  });

  it("names only its own classes, the shared button and the shared field", () => {
    for (const rule of rules()) {
      for (const s of rule.selectors) expect(s, s).toMatch(/\.ao-(frame|photo|veil|grid|brand|copy|display|lead|card|act|act-label|seed)\b/);
    }
  });

  it("sets no accent token, so a member's accent still wins", () => {
    for (const t of ["--primary", "--primary-fill", "--primary-foreground", "--primary-text", "--ring", "--sidebar-primary"]) {
      expect(BLOCK, t).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });

  it("has the same tokens in the light and the dark rule", () => {
    expect(Object.keys(tokens(HEADS.light)).sort()).toEqual(Object.keys(tokens(HEADS.dark)).sort());
  });
});

describe("2. the glass card and the pill keep the shape of aroh.si", () => {
  it("light glass: 160 degrees, 0.86 to 0.66, with the white edge of 75% and 45%", () => {
    const t = tokens(HEADS.light);
    expect(t["--ao-glass"]).toMatch(/^linear-gradient\(160deg, rgba\(\d+, \d+, \d+, 0\.86\), rgba\(\d+, \d+, \d+, 0\.66\)\)$/);
    expect(t["--ao-glass-edge"]).toMatch(/^inset 0 1px 0 color-mix\(in srgb, #fff 75%, transparent\), inset 0 0 0 1px color-mix\(in srgb, #fff 45%, transparent\)$/);
  });

  it("the card blurs 22 px and saturates 170%, in both modes", () => {
    const card = rules().find((r) => r.selectors.length === 1 && r.selectors[0] === `${BRAND} .ao-card`);
    expect(card?.body).toMatch(/[^-]backdrop-filter: blur\(22px\) saturate\(170%\);/);
    expect(card?.body).toMatch(/-webkit-backdrop-filter: blur\(22px\) saturate\(170%\);/);
    expect(card?.body).toContain("background: var(--ao-glass);");
  });

  it("an act is a pill, 52 px tall, and the main act holds the seed at its right", () => {
    const act = rules().find((r) => r.selectors[0] === `${BRAND} .ao-card .cc-button.ao-act`);
    expect(act?.body).toContain("--button-radius: 999px;");
    expect(act?.body).toContain("height: 3.25rem;");
    const seed = rules().find((r) => r.selectors[0] === `${BRAND} .ao-seed`);
    expect(seed?.body).toContain("border-radius: 50%;");
    expect(seed?.body).toContain("width: 2.25rem;");
  });
});

describe("3. text passes 4.5 : 1 on the photographs and on the glass over them", () => {
  it("keeps a photograph for each scene and mode, under public/", () => {
    for (const scene of SCENES) {
      const p = arohOnboardingPhotos(scene);
      for (const path of [p.light, p.dark]) expect(existsSync(`${PUBLIC}${path}`), path).toBe(true);
    }
    expect(new Set(SCENES.map((s) => arohOnboardingPhotos(s).light)).size).toBe(3);
  });

  it("lets a person with no session load each photograph", () => {
    // The proxy passes only the files of its public list. A photograph that
    // is not on it redirects to sign-in, and the frame shows a flat colour.
    const proxy = read("../../proxy.ts");
    for (const scene of SCENES) {
      const p = arohOnboardingPhotos(scene);
      for (const path of [p.light, p.dark]) expect(proxy, path).toContain(`"${path}",`);
    }
  });

  it("measures the photographs that ship", () => {
    for (const [name, photo] of Object.entries(pixels.photos)) {
      const sha = createHash("sha256").update(readFileSync(`${PUBLIC}/onboarding/aroh/${name}.webp`)).digest("hex");
      expect(sha, `${name}.webp changed: run node scripts/aroh-onboarding-pixels.mjs`).toBe(photo.sha256);
    }
  });

  it("measures each photograph as the stylesheet draws it", () => {
    const dark = rules().find((r) => r.selectors[0] === `${BRAND} .ao-photo`)?.body ?? "";
    const light = rules().find((r) => r.selectors[0] === `${BRAND}.light .ao-photo`)?.body ?? "";
    // Dark: the night field, centred and mirrored. Light: the bottom edge, not mirrored.
    expect(dark).toContain("center / cover");
    expect(dark).toContain("transform: scaleX(-1);");
    expect(light).toContain("background-position: center bottom;");
    expect(light).toContain("transform: none;");
    expect(pixels.photos.night).toMatchObject({ mirror: true, position: "centre" });
    for (const name of ["sky", "meadow", "aura"] as const) {
      expect(pixels.photos[name]).toMatchObject({ mirror: false, position: "bottom" });
    }
  });

  for (const mode of ["light", "dark"] as const) {
    for (const scene of SCENES) {
      for (const win of ["desktop", "phone"] as const) {
        it(`${mode}, ${scene}, ${win}`, () => {
          const low = measure(scene, mode, win);
          expect(low.text, "the text on the photograph").toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
          expect(low.ink, "the ink on the glass card").toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
          expect(low.ink2, "the second ink on the glass card").toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
        });
      }
    }
  }

  it("passes on the solid parts: the field, the pill and the seed", () => {
    for (const mode of ["light", "dark"] as const) {
      const t = tokens(HEADS[mode]);
      const pair = (fg: string, bg: string) => ratio(hexRgb(t[fg]), hexRgb(t[bg]));
      expect(pair("--ao-ink", "--ao-field")).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(pair("--ao-ink-2", "--ao-field")).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(pair("--ao-pill-ink", "--ao-pill")).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(pair("--ao-seed-ink", "--ao-seed")).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(pair("--ao-off-ink", "--ao-off")).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    }
  });
});

describe("4. the motion stops for a member who asked for less", () => {
  it("turns each transition and each transform of the block off under reduce", () => {
    const reduce = BLOCK.slice(BLOCK.indexOf("@media (prefers-reduced-motion: reduce)"));
    expect(reduce).toContain("transition: none;");
    expect(reduce).toContain("transform: none;");
    // Each selector that moves is named in the reduce block.
    const moving = rules().filter((r) => /transition:|transform: translate/.test(r.body) && !/none/.test(r.body));
    expect(moving.length).toBeGreaterThan(0);
    for (const rule of moving) for (const s of rule.selectors) expect(reduce, s).toContain(s);
  });

  it("has no keyframes: nothing in onboarding loops", () => {
    expect(BLOCK).not.toContain("@keyframes");
    expect(BLOCK).not.toMatch(/animation\s*:/);
  });
});

describe("5. one frame, one control, one main act", () => {
  it("reads the brand, and not the refresh flag", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(arohOnboarding()).toBe(false);
    expect(onboardingFrameOn()).toBe(false);
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    expect(arohOnboarding()).toBe(true);
    expect(onboardingFrameOn()).toBe(true);
  });

  it("default brand: an act is the shared Button, byte for byte", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(renderToStaticMarkup(<OnboardingAct>x</OnboardingAct>)).not.toContain("ao-");
    expect(renderToStaticMarkup(<OnboardingAct type="submit">Verify code</OnboardingAct>)).toBe(
      renderToStaticMarkup(
        <Button type="submit" size="lg" className="w-full">
          Verify code
        </Button>,
      ),
    );
    expect(
      renderToStaticMarkup(
        <OnboardingAct rank="second" variant="ghost" className="mt-2 w-full" title="t">
          Check again
        </OnboardingAct>,
      ),
    ).toBe(
      renderToStaticMarkup(
        <Button variant="ghost" size="lg" className="mt-2 w-full" title="t">
          Check again
        </Button>,
      ),
    );
  });

  it("Aroh: the main act is the primary with the seed, and a second act has none", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const main = renderToStaticMarkup(<OnboardingAct>Continue</OnboardingAct>);
    expect(main).toContain('data-variant="primary"');
    expect(main).toMatch(/class="[^"]*\bw-full ao-act"/);
    expect(main).toMatch(/class="ao-seed" aria-hidden="true"/);
    const second = renderToStaticMarkup(
      <OnboardingAct rank="second" variant="ghost">
        Check again
      </OnboardingAct>,
    );
    expect(second).toContain('data-variant="secondary"');
    expect(second).not.toContain("ao-seed");
    expect(second).toMatch(/class="[^"]*\bao-act"/);
  });

  it("each view gives the main rank to one act", () => {
    // Sign-in and the sign-in fallback of the set-up draw a list of providers:
    // the first is the main act. Each other view has one act with no rank,
    // which is the main one, and each further act says `second`.
    for (const f of ["../../app/signin/SignInForm.tsx", "../../app/signup/SignUpForm.tsx"]) {
      const src = read(f);
      const ranked = src.match(/rank=\{i === 0 \? "main" : "second"\}/g) ?? [];
      const acts = src.match(/<OnboardingAct\b/g) ?? [];
      expect(ranked.length, f).toBeGreaterThan(0);
      // An act outside the provider list is the submit of the form, one at most.
      expect(acts.length - ranked.length, f).toBeLessThanOrEqual(1);
    }
    const welcome = read("./OrglessWelcome.tsx");
    expect(welcome.match(/<OnboardingAct\b/g)?.length).toBe(2);
    expect(welcome.match(/rank="second"/g)?.length).toBe(1);
    expect(read("../../app/signin/code/CodeForm.tsx").match(/<OnboardingAct\b/g)?.length).toBe(1);
  });

  it("only OnboardingFrame draws the Aroh frame", () => {
    for (const f of [
      "../../app/signin/SignInForm.tsx",
      "../../app/signin/code/CodeForm.tsx",
      "../../app/signup/SignUpForm.tsx",
      "../../app/signup/page.tsx",
      "./OrglessWelcome.tsx",
      "../AccessGate.tsx",
    ]) {
      expect(read(f), f).not.toContain("ArohOnboardingFrame");
    }
    expect(read("./OnboardingFrame.tsx")).toContain("<ArohOnboardingFrame");
  });

  it("draws one heading, the brand name and the photographs of the scene", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const html = renderToStaticMarkup(
      <ArohOnboardingFrame full scene="welcome" heading="Set up your company" lead="Signed in">
        <p>form</p>
      </ArohOnboardingFrame>,
    );
    expect(html.match(/<h1\b/g)?.length).toBe(1);
    expect(html).toContain('data-aroh-onboarding="welcome"');
    expect(html).toContain("/onboarding/aroh/meadow.webp");
    expect(html).toContain("/onboarding/aroh/night.webp");
    expect(html).toContain("<span>Aroh</span>");
    expect(html).toContain('class="ao-card"');
  });
});
