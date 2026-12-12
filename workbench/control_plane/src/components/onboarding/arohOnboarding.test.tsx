/**
 * AROH-10f (task 6050, `aroh_look.md` §8.3): the Aroh look of onboarding.
 * This is the R7 fence of the slice.
 *
 * 1. The colours of the frame sit in the brand layer of `globals.css`, under
 *    the brand attribute. The layout sits below the layer, and it holds no
 *    colour. Only the two Aroh components render its classes.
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
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import Button from "@/components/ui/Button";
import { BRAND_ATTRIBUTE, arohLook } from "@/lib/brand";
import { onboardingFrameOn } from "@/lib/designRefresh";
import { AA_NORMAL_TEXT } from "@/lib/theme/contrast";

import SignInForm from "../../app/signin/SignInForm";
import CodeForm from "../../app/signin/code/CodeForm";
import SignUpForm from "../../app/signup/SignUpForm";
import { ArohOnboardingFrame, arohOnboardingPhotos, type OnboardingScene } from "./ArohOnboardingFrame";
import { OnboardingFrame } from "./OnboardingFrame";
import { OnboardingAct } from "./OnboardingAct";
import { NoMembership } from "./NoMembership";
import pixels from "./arohOnboardingPixels.json";

// The views render with no router, no session provider and no account list.
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("email=dana%40example.com"),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/signin",
}));
vi.mock("next-auth/react", () => ({
  signIn: () => undefined,
  signOut: () => undefined,
  useSession: () => ({ data: { user: { email: "dana@example.com" } }, status: "authenticated" }),
}));
// Its buttons are ghost rows of the shared list. `AccountSwitcher` owns them.
vi.mock("@/components/AccountSwitcher", () => ({ OrglessAccounts: () => null }));

const read = (relative: string) => readFileSync(fileURLToPath(new URL(relative, import.meta.url)), "utf8");
const CSS = read("../../app/globals.css");
const PUBLIC = fileURLToPath(new URL("../../../public", import.meta.url));

const LAYER = CSS.slice(CSS.indexOf("BRAND-LAYER-START"), CSS.indexOf("BRAND-LAYER-END"));
const START = "AROH-ONBOARDING-START";
const END = "AROH-ONBOARDING-END";
const LAYOUT_START = "AROH-ONBOARDING-LAYOUT-START";
const LAYOUT_END = "AROH-ONBOARDING-LAYOUT-END";
/** A block of the stylesheet, with its comments taken out. */
const blockOf = (start: string, end: string) =>
  CSS.slice(CSS.indexOf(start), CSS.indexOf(end)).replace(/^[\s\S]*?\*\//, "").replace(/\/\*[\s\S]*?\*\//g, "");
/** The colours: the block of the brand layer. */
const COLOURS = blockOf(START, END);
/** The layout, the shape and the motion: the block below the layer. */
const LAYOUT = blockOf(LAYOUT_START, LAYOUT_END);

// Built from the attribute name: the brand layer fence lets no other file
// spell the brand selector.
const BRAND = `html[${BRAND_ATTRIBUTE}="aroh"]`;
const HEADS = { light: `${BRAND}.light [data-aroh-onboarding]`, dark: `${BRAND} [data-aroh-onboarding]` } as const;
type Mode = keyof typeof HEADS;

/** The custom properties of the colour rule whose head is exactly `head`. */
function tokens(head: string): Record<string, string> {
  const start = COLOURS.indexOf(`\n${head} {`);
  if (start === -1) throw new Error(`no \`${head}\` rule`);
  const body = COLOURS.slice(COLOURS.indexOf("{", start) + 1, COLOURS.indexOf("}", start));
  const out: Record<string, string> = {};
  for (const m of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) out[m[1]] = m[2].trim();
  return out;
}

/** Each rule of a block: its selectors and its body. At-rule lines are dropped. */
function rules(css: string): { selectors: string[]; body: string }[] {
  const flat = css.replace(/@(container|media)[^{]*\{/g, "");
  return [...flat.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({
    selectors: m[1].split(",").map((s) => s.trim()).filter(Boolean),
    body: m[2],
  }));
}
/** The body of the layout rule whose one selector is `selector`. */
const layoutRule = (selector: string) =>
  rules(LAYOUT).find((r) => r.selectors.length === 1 && r.selectors[0] === selector)?.body ?? "";

const MOTION = "@media (prefers-reduced-motion: no-preference) {";
/** The layout block without its motion block, and the motion block alone. It is the last rule. */
const STILL = LAYOUT.slice(0, LAYOUT.indexOf(MOTION));
const MOVING = LAYOUT.slice(LAYOUT.indexOf(MOTION));

const AO_CLASS = /\.ao-(frame|photo|veil|grid|brand|copy|display|lead|card|act|act-label|seed)\b/;

/** Each source file of the app that is not a test. */
function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const path = join(dir, e.name);
    if (e.isDirectory()) return sources(path);
    return /\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) ? [path] : [];
  });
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
 * Wide: the text starts at the padding of the grid and ends at the `max-width`
 * of `.ao-copy` (34rem). At 1440 px that is 72 px plus 544 px. The text is
 * centred in the height, and three lines of heading with three lines of lead
 * stay inside 0.05 to 0.78. The card is in the right half, at any height.
 * The review measured that same box at 13 window sizes, from 320x568 to
 * 3440x1440: the lowest value was 4.95. A wider zone holds only at these
 * four windows, so the zone is the real text box and nothing more.
 * Phone: the text is at the top, above the card: 390 px of it or less. The
 * card can be anywhere.
 * The two tall windows are the set-up form, which is taller than the screen.
 */
const WIDE_TEXT_END = (72 + 544) / 1440;
const ZONES: Record<Window, { text: number[]; card: number[] }> = {
  desktop: { text: [0, WIDE_TEXT_END, 0.05, 0.78], card: [0.5, 1, 0, 1] },
  desktopTall: { text: [0, WIDE_TEXT_END, 0.05, 0.78], card: [0.5, 1, 0, 1] },
  phone: { text: [0, 1, 0.03, 0.46], card: [0, 1, 0, 1] },
  phoneTall: { text: [0, 1, 0.02, 0.33], card: [0, 1, 0, 1] },
};
const WINDOWS = Object.keys(ZONES) as Window[];
/** The three colours of a cell: its mean, its darkest 8 px spot and its lightest. */
const SPOTS = ["mean", "dark", "light"] as const;

const SCENES: OnboardingScene[] = ["signin", "welcome", "setup"];
const photoName = (path: string) => path.slice(path.lastIndexOf("/") + 1, -".webp".length) as Photo;

/** The lowest contrast of the on-photo text, and of the two card inks, in one drawing. */
function measure(scene: OnboardingScene, mode: Mode, win: Window) {
  const t = tokens(HEADS[mode]);
  const w = pixels.windows[win];
  const grid = pixels.photos[photoName(arohOnboardingPhotos(scene)[mode])].grids[win];
  const veil = gradient(win.startsWith("desktop") ? t["--ao-veil"] : t["--ao-veil-phone"]);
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
      // A mean hides a thin bright or dark part, so each spot of the cell counts.
      for (const spot of SPOTS) {
        const ground = over(v.rgb, v.alpha, hexRgb(grid[spot].slice(i, i + 6)));
        if (inside(ZONES[win].text, x, y)) low.text = Math.min(low.text, ratio(hexRgb(t["--ao-on-photo"]), ground));
        if (inside(ZONES[win].card, x, y)) {
          const card = over(glass.stops[0].rgb, glassAlpha, ground);
          low.ink = Math.min(low.ink, ratio(hexRgb(t["--ao-ink"]), card));
          low.ink2 = Math.min(low.ink2, ratio(hexRgb(t["--ao-ink-2"]), card));
        }
      }
    }
  }
  return low;
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("1. the colours stay in the brand layer, and the layout holds no colour", () => {
  it("keeps the colour block in the brand layer and the layout block below it, each once", () => {
    expect(LAYER).toContain(START);
    expect(LAYER).toContain(END);
    expect(LAYER).not.toContain(LAYOUT_START);
    expect(CSS.split(START).length).toBe(2);
    expect(CSS.split(LAYOUT_START).length).toBe(2);
    expect(CSS.indexOf(LAYOUT_START)).toBeGreaterThan(CSS.indexOf("BRAND-LAYER-END"));
  });

  it("the colour block is two rules, dark and light, and each sets only its own values", () => {
    const all = rules(COLOURS);
    expect(all.map((r) => r.selectors)).toEqual([[HEADS.dark], [HEADS.light]]);
    for (const rule of all) {
      const props = [...rule.body.matchAll(/(?<![\w-])([\w-]+)\s*:/g)].map((m) => m[1]);
      expect(props.length).toBeGreaterThan(20);
      for (const p of props) expect(p.startsWith("--ao-"), p).toBe(true);
    }
  });

  it("has the same values in the light and the dark rule", () => {
    expect(Object.keys(tokens(HEADS.light)).sort()).toEqual(Object.keys(tokens(HEADS.dark)).sort());
  });

  it("the layout block holds no colour: each one is a value of the colour block", () => {
    expect(LAYOUT).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch|oklab|color-mix)\(/i);
    for (const m of LAYOUT.matchAll(/var\((--ao-[\w-]+)\)/g)) {
      expect(Object.keys(tokens(HEADS.dark)), m[1]).toContain(m[1]);
    }
  });

  it("starts each layout selector with an ao- class, so it matches only inside the Aroh frame", () => {
    const all = rules(LAYOUT);
    expect(all.length).toBeGreaterThan(20);
    for (const rule of all) for (const s of rule.selectors) expect(s, s).toMatch(new RegExp(`^${AO_CLASS.source}`));
  });

  it("only the two Aroh components render an ao- class, so a Metorite page has none", () => {
    const SRC = fileURLToPath(new URL("../..", import.meta.url));
    const hits = sources(SRC)
      .filter((path) => /(?<![\w-])ao-(frame|photo|veil|grid|brand|copy|display|lead|card|act|seed)\b|data-aroh-onboarding/.test(readFileSync(path, "utf8")))
      .map((path) => path.slice(SRC.length).replaceAll("\\", "/"))
      .sort();
    expect(hits).toEqual(["components/onboarding/ArohOnboardingFrame.tsx", "components/onboarding/OnboardingAct.tsx"]);
    // Each of the two renders them only behind the brand.
    expect(read("./OnboardingFrame.tsx")).toMatch(/if \(arohLook\(\)\) \{\s+return \(\s+<ArohOnboardingFrame/);
    expect(read("./OnboardingAct.tsx")).toMatch(/if \(!arohLook\(\)\) \{\s+return \(\s+<Button \{\.\.\.rest\}/);
  });

  it("sets no accent token, so a member's accent still wins", () => {
    for (const t of ["--primary", "--primary-fill", "--primary-foreground", "--primary-text", "--ring", "--sidebar-primary"]) {
      expect(COLOURS + LAYOUT, t).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });
});

describe("2. the glass card and the pill keep the shape of aroh.si", () => {
  it("light glass: 160 degrees, 0.86 to 0.66, with the white edge of 75% and 45%", () => {
    const t = tokens(HEADS.light);
    expect(t["--ao-glass"]).toMatch(/^linear-gradient\(160deg, rgba\(\d+, \d+, \d+, 0\.86\), rgba\(\d+, \d+, \d+, 0\.66\)\)$/);
    expect(t["--ao-glass-edge"]).toMatch(/^inset 0 1px 0 color-mix\(in srgb, #fff 75%, transparent\), inset 0 0 0 1px color-mix\(in srgb, #fff 45%, transparent\)$/);
  });

  it("the card blurs 22 px and saturates 170%, in both modes", () => {
    const card = layoutRule(".ao-card");
    expect(card).toMatch(/[^-]backdrop-filter: blur\(22px\) saturate\(170%\);/);
    expect(card).toMatch(/-webkit-backdrop-filter: blur\(22px\) saturate\(170%\);/);
    expect(card).toContain("background: var(--ao-glass);");
  });

  it("an act is a pill, 52 px tall, and the main act holds the seed at its right", () => {
    const act = layoutRule(".ao-card .cc-button.ao-act");
    expect(act).toContain("--button-radius: 999px;");
    expect(act).toContain("min-height: 3.25rem;");
    const seed = layoutRule(".ao-seed");
    expect(seed).toContain("border-radius: 50%;");
    expect(seed).toContain("width: 2.25rem;");
  });
});

describe("2b. no text is cut on a narrow phone or at a high zoom", () => {
  it("lets the label of an act wrap, and the pill grow", () => {
    const act = layoutRule(".ao-card .cc-button.ao-act");
    expect(act).toContain("height: auto;");
    expect(act).toContain("white-space: normal;");
    expect(LAYOUT).not.toMatch(/white-space:\s*nowrap|text-overflow\s*:/);
  });

  it("breaks a long word of the heading and of the lead, such as an email address", () => {
    expect(layoutRule(".ao-lead")).toContain("overflow-wrap: anywhere;");
    expect(layoutRule(".ao-display")).toContain("overflow-wrap: anywhere;");
    // The email of the shared account row wraps in the card too.
    const row = layoutRule(".ao-card [data-orgless-accounts] .truncate");
    expect(row).toContain("white-space: normal;");
    expect(row).toContain("overflow-wrap: anywhere;");
    expect(read("../AccountSwitcher.tsx")).toMatch(/data-orgless-accounts=""/);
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
    const photo = layoutRule(".ao-photo");
    expect(photo).toContain("background: var(--ao-photo) var(--ao-photo-at) / cover no-repeat;");
    expect(photo).toContain("transform: var(--ao-photo-flip);");
    expect(photo).toContain("inset: var(--ao-photo-inset);");
    // Dark: the night field, centred, mirrored, and taller than the frame, so
    // its horizon sits below the text. Light: the bottom edge, not mirrored.
    const night = pixels.photos.night;
    expect(night).toMatchObject({ mirror: true, position: "centre" });
    expect(night.grow).toBeGreaterThan(0);
    expect(tokens(HEADS.dark)).toMatchObject({
      "--ao-photo": "var(--ao-photo-dark)",
      "--ao-photo-at": "center",
      "--ao-photo-flip": "scaleX(-1)",
      "--ao-photo-inset": `0 0 -${Math.round(night.grow * 100)}% 0`,
    });
    expect(tokens(HEADS.light)).toMatchObject({
      "--ao-photo": "var(--ao-photo-light)",
      "--ao-photo-at": "center bottom",
      "--ao-photo-flip": "none",
      "--ao-photo-inset": "0",
    });
    for (const name of ["sky", "meadow", "aura"] as const) {
      expect(pixels.photos[name]).toMatchObject({ mirror: false, position: "bottom", grow: 0 });
    }
    expect(pixels.spot).toBe(8);
  });

  for (const mode of ["light", "dark"] as const) {
    for (const scene of SCENES) {
      for (const win of WINDOWS) {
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
      expect(pair("--ao-ink-3", "--ao-field"), "the placeholder").toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(pair("--ao-pill-ink", "--ao-pill")).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(pair("--ao-seed-ink", "--ao-seed")).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(pair("--ao-off-ink", "--ao-off")).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      // The edge of a field is 3 : 1 or more on the field (WCAG 1.4.11, spec §3.1).
      // The edge is the control edge token of the look (AROH-10b), read from the layer.
      expect(t["--ao-edge"]).toBe("var(--aroh-control-edge)");
      const edges = [...LAYER.matchAll(/--aroh-control-edge:\s*(#[0-9a-f]{6});/g)].map((m) => m[1]);
      expect(edges).toHaveLength(2);
      const edge = mode === "dark" ? edges[0] : edges[1];
      expect(ratio(hexRgb(edge), hexRgb(t["--ao-field"])), "the field edge").toBeGreaterThanOrEqual(3);
    }
    const field = rules(LAYOUT).find((r) => r.selectors.includes(".ao-card input.cc-control"));
    expect(field?.selectors).toEqual([".ao-card input.cc-control", ".ao-card select.cc-control"]);
    expect(field?.body).toContain("border-color: var(--ao-edge);");
    expect(field?.body).not.toContain("--ao-line");
    // A choice tile is a control too, and the chosen one has a ring: a shape, not only a colour.
    expect(layoutRule('.ao-card .cc-button[role="radio"]')).toContain("border-color: var(--ao-edge);");
    expect(layoutRule('.ao-card .cc-button[role="radio"][aria-checked="true"]')).toContain("box-shadow: inset 0 0 0 2px var(--ao-ink);");
  });

  it("forced colours: the card and each act get a real edge, and the ring is the system highlight", () => {
    const start = LAYOUT.indexOf("@media (forced-colors: active) {");
    expect(start).toBeGreaterThan(-1);
    const block = LAYOUT.slice(start, LAYOUT.indexOf(MOTION));
    expect(block).toMatch(/\.ao-card \{\s+border: 1px solid CanvasText;/);
    expect(block).toMatch(/\.ao-card \.cc-button\.ao-act \{\s+border: 1px solid ButtonText;/);
    expect(block).toMatch(/:focus-visible \{\s+outline-color: Highlight;/);
    expect(block).toMatch(/\.ao-act:disabled,\s+\.ao-card \.cc-button\.ao-act:disabled \.ao-seed \{\s+border-color: GrayText;/);
    expect(block).toMatch(/\[role="radio"\]\[aria-checked="true"\] \{\s+border: 3px solid Highlight;/);
    expect(block).toContain("padding: calc(0.75rem - 2px);");
    // One rule for each of these, at the top level or in the forced block, and one
    // declaration of the property in it. A later rule cannot undo the edge or the ring.
    const all = rules(LAYOUT);
    const count = (sel: string) => all.filter((r) => r.selectors.includes(sel)).length;
    expect(count(".ao-card input.cc-control")).toBe(1);
    expect(count('.ao-card .cc-button[role="radio"]')).toBe(1);
    expect(count('.ao-card .cc-button[role="radio"][aria-checked="true"]')).toBe(2);
    // The seed of a disabled act: its look outside forced colours, and GrayText inside.
    expect(count(".ao-card .cc-button.ao-act:disabled .ao-seed")).toBe(2);
    const once = (body: string, prop: string) => (body.match(new RegExp(`(^|[;\\s])${prop}:`, "g")) ?? []).length;
    for (const r of all.filter((x) => x.selectors.some((s) => s.includes('[role="radio"]') || s.includes("input.cc-control")))) {
      expect(once(r.body, "border-color"), r.selectors.join()).toBeLessThanOrEqual(1);
      expect(once(r.body, "box-shadow"), r.selectors.join()).toBeLessThanOrEqual(1);
      expect(once(r.body, "border-width"), r.selectors.join()).toBe(0);
    }
    // The only at-rules of the layout block: the forced block, the motion block and the widths.
    expect([...LAYOUT.matchAll(/@media ([^{]+)\{/g)].map((m) => m[1].trim()).filter((q) => !/width/.test(q)).sort()).toEqual([
      "(forced-colors: active)",
      "(prefers-reduced-motion: no-preference)",
    ]);
    // Outside that block, no rule names a system colour.
    expect(LAYOUT.slice(0, start) + MOVING).not.toMatch(/\b(CanvasText|ButtonText|Highlight|GrayText)\b/);
  });
});

describe("4. the motion stops for a member who asked for less", () => {
  it("keeps each transition, and each transform of a hover or a press, in the no-preference block", () => {
    expect(LAYOUT.split(MOTION).length).toBe(2);
    expect(COLOURS + STILL).not.toMatch(/(?<![\w-])(animation|transition)(-[\w-]+)?\s*:/);
    for (const rule of rules(STILL)) {
      if (rule.selectors.some((s) => /:hover|:active/.test(s))) expect(rule.body, rule.selectors[0]).not.toMatch(/(?<![\w-])transform\s*:/);
    }
    expect(MOVING).toMatch(/transform: translateX\(3px\);/);
    expect(MOVING).toMatch(/transform: translateY\(1px\) scale\(0\.985\);/);
  });

  it("moves transform only, and never layout", () => {
    const moved = [...MOVING.matchAll(/transition:\s*([^;]+);/g)].map((m) => m[1].trim().split(/\s+/)[0]);
    expect(moved.length).toBeGreaterThan(0);
    for (const p of moved) expect(p).toBe("transform");
  });

  it("has no keyframes: nothing in onboarding loops", () => {
    expect(COLOURS + LAYOUT).not.toContain("@keyframes");
  });
});

describe("5. one frame, one control, one main act", () => {
  it("reads the brand, and not the refresh flag", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(arohLook()).toBe(false);
    expect(onboardingFrameOn()).toBe(false);
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    expect(arohLook()).toBe(true);
    expect(onboardingFrameOn()).toBe(true);
    // One check of the brand: `arohLook()` of `lib/brand.ts`. No file of the
    // slice compares the brand key again. (`OnboardingFrame.tsx` reads
    // `brand()` for the picture of stage 8a, and it compares no key for the look.)
    for (const f of ["./OnboardingAct.tsx", "./ForcedLight.tsx", "./ArohOnboardingFrame.tsx", "../../lib/designRefresh.ts"]) {
      expect(read(f), f).not.toMatch(/\.key\s*===|brand\(\)/);
    }
    expect(read("./OnboardingFrame.tsx")).not.toMatch(/\.key\s*===\s*"aroh"\s*\)\s*\{/);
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

  it("Aroh: a loading main act keeps its label in place and spins in the seed", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const html = renderToStaticMarkup(<OnboardingAct loading>Continue</OnboardingAct>);
    // The label is the first child, so it does not move. One spinner, in the seed.
    expect(html).toMatch(/^<button[^>]*><span class="ao-act-label">Continue<\/span><span class="ao-seed"/);
    expect(html.match(/animate-spin/g)?.length).toBe(1);
    expect(html).toMatch(/<button[^>]*\sdisabled=""/);
    expect(html).toContain('aria-busy="true"');
    // With the default brand, `loading` goes to the shared Button as before.
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(renderToStaticMarkup(<OnboardingAct loading>Continue</OnboardingAct>)).toBe(
      renderToStaticMarkup(
        <Button loading size="lg" className="w-full">
          Continue
        </Button>,
      ),
    );
  });

  it("Aroh: each rendered view has one main act", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const mains = (html: string) => html.match(/data-variant="primary"/g)?.length ?? 0;
    const google = { id: "google", label: "Continue with Google" } as const;
    const microsoft = { id: "microsoft-entra-id", label: "Continue with Microsoft" } as const;
    const email = { id: "resend", label: "Email me a sign-in code", kind: "email" } as const;
    for (const providers of [[google], [google, microsoft], [google, microsoft, email], [email], [microsoft, email]]) {
      const html = renderToStaticMarkup(<SignInForm providers={providers} />);
      expect(html, providers.map((p) => p.id).join()).toContain("ao-frame");
      expect(mains(html), providers.map((p) => p.id).join()).toBe(1);
    }
    expect(mains(renderToStaticMarkup(<CodeForm />))).toBe(1);
    // Each field that shows no label has a name for a screen reader, in both brands.
    expect(renderToStaticMarkup(<SignInForm providers={[email]} />)).toContain('aria-label="Work email"');
    expect(renderToStaticMarkup(<CodeForm />)).toContain('aria-label="Sign-in code"');
    const noCompany = renderToStaticMarkup(<NoMembership email="dana@example.com" onCheckAgain={async () => undefined} />);
    expect(mains(noCompany)).toBe(1);
    // The main act is the one that changes the address, and no other act.
    const mainAct = noCompany.split("<button").find((part) => part.includes('data-variant="primary"')) ?? "";
    expect(mainAct.split("</button>")[0]).toContain("Sign in with another address");
    // The place of the heading holds a title. The fact is a notice in the card,
    // before the first act (owner, 2026-12-11).
    const headingOf = (html: string) => html.split(/<h1\b[^>]*>/)[1]?.split("</h1>")[0] ?? "";
    expect(headingOf(noCompany)).toBe("Welcome to Aroh");
    const card = noCompany.split('class="ao-card"')[1] ?? "";
    const notice = card.indexOf("data-onboarding-notice");
    expect(notice).toBeGreaterThan(-1);
    expect(card.indexOf("This address is not a member of any company here.")).toBeGreaterThan(notice);
    expect(card.indexOf("<button")).toBeGreaterThan(notice);
    // The page of a deployment with signup off has the same shape, in the source.
    const off = read("../../app/signup/page.tsx");
    expect(off).toMatch(/if \(arohLook\(\)\) \{\s+return \(\s+<OnboardingFrame full scene="welcome" heading="Create your organization">\s+<div className="mb-5">\s+<OnboardingNotice>Signup is off here\./);
    // `src/app/signup/signupOff.aroh.test.tsx` renders that page (task 6142).
    const setup = renderToStaticMarkup(<SignUpForm providers={[google, microsoft]} />);
    expect(setup).toContain('data-aroh-onboarding="setup"');
    expect(mains(setup)).toBe(1);
  });

  it("each view gives the main rank to one act, in the source too", () => {
    // The sign-in fallback of the set-up form shows after a 401, which a
    // static render does not reach. So the source is held too.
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
    // The no-company screen (task 6025): one main act and two second acts.
    const welcome = read("./NoMembership.tsx");
    expect(welcome.match(/<OnboardingAct\b/g)?.length).toBe(3);
    expect(welcome.match(/rank="second"/g)?.length).toBe(2);
    expect(read("../../app/signin/code/CodeForm.tsx").match(/<OnboardingAct\b/g)?.length).toBe(1);
  });

  it("only OnboardingFrame draws the Aroh frame", () => {
    for (const f of [
      "../../app/signin/SignInForm.tsx",
      "../../app/signin/code/CodeForm.tsx",
      "../../app/signup/SignUpForm.tsx",
      "../../app/signup/page.tsx",
      "./NoMembership.tsx",
      "../AccessGate.tsx",
    ]) {
      expect(read(f), f).not.toContain("ArohOnboardingFrame");
    }
    expect(read("./OnboardingFrame.tsx")).toContain("<ArohOnboardingFrame");
  });

  it("draws one heading, the brand name and the photographs of the scene", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const html = renderToStaticMarkup(
      <OnboardingFrame full scene="welcome" heading="Set up your company" lead="Signed in">
        <p>form</p>
      </OnboardingFrame>,
    );
    expect(html.match(/<h1\b/g)?.length).toBe(1);
    // The shared frame owns the heading element, and the Aroh frame gives its class.
    // A regex, and not a string with the tag: pageHeading.test.ts counts each
    // file that holds the tag as text, test files too.
    expect(html).toMatch(/<h1\sclass="ao-display">Set up your company<\/h1>/);
    expect(read("./ArohOnboardingFrame.tsx")).not.toMatch(/<h1[\s>]/);
    expect(html).toContain('data-aroh-onboarding="welcome"');
    expect(html).toContain("/onboarding/aroh/meadow.webp");
    expect(html).toContain("/onboarding/aroh/night.webp");
    // The brand name is the lockup of AROH-10c, named for assistive technology (task 6142).
    expect(html).toMatch(/<svg[^>]*role="img"[^>]*aria-label="Aroh"[^>]*data-aroh-lockup=""/);
    expect(html).toContain('class="ao-card"');
    expect(html).toMatch(/class="ao-frame min-h-dvh"/);
  });
});

// Task 6142: four small items that the verifier and the review of AROH-10f left.
describe("6. the follow-up of AROH-10f (task 6142)", () => {
  it("the notice is static text: it has no live role", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const html = renderToStaticMarkup(<NoMembership email="dana@example.com" onCheckAgain={async () => {}} />);
    const notice = html.split("data-onboarding-notice")[0].split("<p").pop() ?? "";
    expect(html).toContain("data-onboarding-notice");
    expect(notice).not.toContain("role=");
    expect(read("./OnboardingFrame.tsx")).not.toMatch(/role="status" data-onboarding-notice/);
  });

  it("the main act draws one glyph, the seed, and no icon of the caller", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    for (const loading of [false, true]) {
      const plain = renderToStaticMarkup(<OnboardingAct loading={loading}>Go</OnboardingAct>);
      const iconed = renderToStaticMarkup(<OnboardingAct icon="UserPlus" loading={loading}>Go</OnboardingAct>);
      expect(iconed).toBe(plain);
    }
    // The default brand keeps the icon: a Metorite act does not change.
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    const metorite = renderToStaticMarkup(<OnboardingAct icon="UserPlus">Go</OnboardingAct>);
    expect(metorite).not.toBe(renderToStaticMarkup(<OnboardingAct>Go</OnboardingAct>));
  });

  it("the frame draws the lockup of AROH-10c, with the name for assistive technology", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const html = renderToStaticMarkup(
      // An h2: the page heading budget counts each raw h1 (`pageHeading.test.ts`).
      <ArohOnboardingFrame title={(c) => <h2 className={c}>T</h2>} full scene="signin" />,
    );
    const brandRow = html.split('class="ao-brand"')[1]?.split('class="ao-copy"')[0] ?? "";
    expect(brandRow).toContain("data-aroh-lockup");
    expect(brandRow).toContain('aria-label="Aroh"');
    expect(brandRow).not.toContain("<span>");
    expect(read("./ArohOnboardingFrame.tsx")).not.toContain("ProductMark");
  });
});
