/**
 * AROH-3d (task 4568): the brand layer holds everything that a brand changes,
 * and only in its two brand blocks. This is the R7 fence of that rule.
 *
 * AROH-10b (task 6046) widened the layer. An Aroh build now sets the surface
 * tokens, the font, the shape, the shadows, the gradients and the motion of
 * `project-docs/specs/aroh_look.md`, and not only the accent. The rules that
 * keep a Metorite build the same did not widen:
 *
 * 1. A brand colour appears only between the BRAND-LAYER markers of the two
 *    `globals.css` files (the control plane's and the operator console's),
 *    and in the AROH_LOOK mirror of `lib/theme/themes.ts`.
 * 2. A `data-brand` selector appears only in the two layers. Every rule of a
 *    layer names the brand, so a page with no `data-brand` matches none.
 * 3. The default brand renders no `data-brand`, so a Metorite page keeps its
 *    markup. Both layouts spread `brandAttributes()`. Rules 2 and 3 together
 *    are the proof that a Metorite build renders the same bytes.
 * 4. Each brand accent passes 4.5 : 1 as text on the page and on a card, in
 *    each mode, and its ink passes 4.5 : 1 on it.
 * 5. Only `ProductMark` imports `MetoriteMark` or `ArohMark`, so it stays the
 *    one logo slot.
 * 6. The look blocks set an exact list of tokens, with the values of §3.1,
 *    §4 and §6, and each pair of §3.2 keeps its measured contrast.
 * 7. The fresh accent is never a text colour, and dark emerald never
 *    carries white ink.
 * 8. Each gradient reads `--primary`, so a member's accent recolours it, and
 *    all motion sits behind `prefers-reduced-motion: no-preference`.
 *
 * The test reads the brand values from the blocks. Its one literal brand
 * colour is MARK.hex, the Evergreen of the Aroh mark. Rule 1 does not scan
 * this test file.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { BRAND_ATTRIBUTE, arohLook, brandAttributes, brandFor } from "./brand";
import { AA_NORMAL_TEXT, contrast, parseColor } from "./theme/contrast";
import { AROH_LOOK } from "./theme/themes";

const CP_SRC = fileURLToPath(new URL("..", import.meta.url));
const OC_SRC = fileURLToPath(new URL("../../../operator_console/src", import.meta.url));
const CP_CSS = join(CP_SRC, "app", "globals.css");
const OC_CSS = join(OC_SRC, "app", "globals.css");
const SELF = fileURLToPath(import.meta.url);
const MIRROR = join(CP_SRC, "lib", "theme", "themes.ts");
const MIRROR_START = "// AROH-LOOK-MIRROR-START";
const MIRROR_END = "// AROH-LOOK-MIRROR-END";

const START = "BRAND-LAYER-START";
const END = "BRAND-LAYER-END";

const read = (path: string) => readFileSync(path, "utf8");

/** The two look blocks of the control plane's layer: dark first, then light. */
const LOOK = { dark: 'html[data-look="glass"][data-brand="aroh"]', light: 'html[data-look="glass"][data-brand="aroh"].light' };
/** The two look blocks of the operator console's layer. */
const OC_LOOK = { dark: ':root[data-brand="aroh"]', light: ':root[data-brand="aroh"][data-theme="light"]' };

/** The refresh frame block and the refresh shell block of the layer (AROH-8). */
const FRAME_HEAD = 'html[data-brand="aroh"] .rf-frame';
const SHELL_HEAD = 'html[data-refresh][data-brand="aroh"]';

/** The two mode-tile preview blocks of the layer (THEME-1c, task 5164). */
const PREVIEW_HEADS = {
  light: 'html[data-refresh][data-brand="aroh"] [data-mode-preview="light"]',
  dark: 'html[data-refresh][data-brand="aroh"] [data-mode-preview="dark"]',
};

/** The text between the markers, and the text with that span taken out. */
function split(css: string): { layer: string; rest: string } {
  const a = css.indexOf(START);
  const b = css.indexOf(END);
  if (a === -1 || b === -1 || b < a) throw new Error("no BRAND-LAYER markers");
  expect(css.indexOf(START, a + 1), "one brand layer per file").toBe(-1);
  return { layer: css.slice(a, b), rest: css.slice(0, a) + css.slice(b) };
}

/** The declarations of the block whose head is exactly `head`. */
function block(css: string, head: string): Record<string, string> {
  const start = css.indexOf(`${head} {`);
  if (start === -1) throw new Error(`no \`${head}\` block`);
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start));
  const out: Record<string, string> = {};
  for (const m of body.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) {
    out[m[1]] = m[2].trim();
  }
  return out;
}

function sourceFiles(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) out.push(...sourceFiles(path));
    else if (/\.(tsx?|css|m?js|json)$/.test(name)) out.push(path);
  }
  return out;
}

const NEUTRAL = new Set(["#000", "#000000", "#fff", "#ffffff"]);
/** Pure black and pure white as an rgb() triple. They are no brand's colour. */
const NEUTRAL_TRIPLES = new Set(["0,0,0", "255,255,255"]);

/** Each brand-only colour of `layer`, in every form a file could spell it. */
function brandPatterns(layer: string): RegExp[] {
  const triples = new Set<string>();
  const hexes = new Set<string>();
  for (const [hex] of layer.matchAll(/#[0-9a-f]{3,8}\b/gi)) {
    if (NEUTRAL.has(hex.toLowerCase())) continue;
    hexes.add(hex.toLowerCase());
    const rgb = parseColor(hex);
    if (rgb) triples.add([rgb.r, rgb.g, rgb.b].map((c) => Math.round(c * 255)).join(","));
  }
  for (const m of layer.matchAll(/rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/gi)) {
    triples.add(`${m[1]},${m[2]},${m[3]}`);
  }
  for (const t of NEUTRAL_TRIPLES) triples.delete(t);
  const out = [...hexes].map((h) => new RegExp(`${h}(?![0-9a-f])`, "i"));
  for (const t of triples) {
    const [r, g, b] = t.split(",");
    out.push(new RegExp(`rgba?\\(\\s*${r}[\\s,]+${g}[\\s,]+${b}\\b`, "i"));
  }
  return out;
}

const CP = split(read(CP_CSS));
const OC = split(read(OC_CSS));
// The two apps share the brand values, so each pattern is kept once.
const PATTERNS = [
  ...new Map([...brandPatterns(CP.layer), ...brandPatterns(OC.layer)].map((p) => [p.source, p])).values(),
];

/** `themes.ts` with the span between the two mirror markers taken out. */
function mirrorRest(text: string): string {
  const a = text.indexOf(MIRROR_START);
  const b = text.indexOf(MIRROR_END);
  if (a === -1 || b === -1 || b < a) throw new Error("no AROH-LOOK-MIRROR markers");
  expect(text.indexOf(MIRROR_START, a + 1), "one mirror").toBe(-1);
  return text.slice(0, a) + text.slice(b);
}

/** Every source file of both apps, with the brand layers and the mirror taken out. */
function scanned(): { path: string; text: string }[] {
  return [...sourceFiles(CP_SRC), ...sourceFiles(OC_SRC)]
    .filter((path) => path !== SELF)
    .map((path) => {
      const text = read(path);
      if (path === CP_CSS) return { path, text: CP.rest };
      if (path === OC_CSS) return { path, text: OC.rest };
      if (path === MIRROR) return { path, text: mirrorRest(text) };
      return { path, text };
    });
}

/** The value of `token` in `tokens`, with each `var(--x)` it reads resolved in the same map. */
function resolve(tokens: Record<string, string>, token: string, depth = 0): string {
  const value = tokens[token];
  if (value === undefined) throw new Error(`no ${token}`);
  const ref = /^var\((--[\w-]+)\)$/.exec(value);
  if (!ref || depth > 8) return value;
  return resolve(tokens, ref[1], depth + 1);
}

/** The contrast of two colours. It throws when a value is not a colour. */
function ratio(fg: string, bg: string): number {
  const r = contrast(fg, bg);
  if (r === null) throw new Error(`cannot measure ${fg} on ${bg}`);
  return r;
}

/** `css` with its comments taken out. */
const bare = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "");

/**
 * The rules of `css` at the top level: the head of each one, and its body.
 * An at-rule with a block gives one entry, and its body holds its own rules.
 */
function topRules(css: string): { head: string; body: string }[] {
  const out: { head: string; body: string }[] = [];
  const text = bare(css);
  let depth = 0;
  let headStart = 0;
  let bodyStart = 0;
  let head = "";
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === "{") {
      if (depth === 0) {
        head = text.slice(headStart, i).trim();
        bodyStart = i + 1;
      }
      depth++;
    } else if (ch === "}") {
      depth--;
      if (depth === 0) {
        out.push({ head, body: text.slice(bodyStart, i) });
        headStart = i + 1;
      }
    }
  }
  expect(depth, "balanced braces").toBe(0);
  expect(text.slice(headStart).trim(), "no text after the last rule").toBe("");
  return out;
}

/** Every style rule of `css`, with the rules inside each at-rule block, at any depth. */
function leafRules(css: string): { head: string; body: string }[] {
  return topRules(css).flatMap((rule) =>
    rule.head.startsWith("@") && rule.body.includes("{") && !rule.head.startsWith("@keyframes ") ? leafRules(rule.body) : [rule],
  );
}

/** The selectors of a rule head: split at each comma outside brackets. */
function selectors(head: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let cur = "";
  for (const ch of head) {
    if (ch === "(" || ch === "[") depth++;
    if (ch === ")" || ch === "]") depth--;
    if (ch === "," && depth === 0) {
      parts.push(cur.trim());
      cur = "";
    } else cur += ch;
  }
  parts.push(cur.trim());
  return parts;
}

/** The rules of a layer: without its opening comment, which holds the START marker, and the open `/*` of the END marker. */
const rulesOf = (layer: string) => layer.slice(layer.indexOf("*/") + 2).replace(/\/\*\s*$/, "");

describe("the brand layer holds the brand colours", () => {
  it("finds brand colours in both blocks, so the scan is not empty", () => {
    expect(brandPatterns(CP.layer).length).toBeGreaterThan(0);
    expect(brandPatterns(OC.layer).length).toBeGreaterThan(0);
  });

  it("1. no brand colour appears outside the two brand blocks", () => {
    // The one exception: the Aroh mark draws in Evergreen in light mode. A
    // logo keeps its colour under every accent, so it cannot read a token.
    // Only this value, and only in the mark and its test, is exempt.
    const MARK = { files: ["components/ArohMark.tsx", "components/arohMark.test.ts"], hex: "#1f6e4b" };
    const hits: string[] = [];
    for (const { path, text } of scanned()) {
      const isMark = MARK.files.some((f) => path.replaceAll("\\", "/").endsWith(f));
      for (const p of PATTERNS) {
        if (isMark && p.test(MARK.hex) && !p.test(text.replaceAll(MARK.hex, ""))) continue;
        if (p.test(text)) hits.push(`${path}: ${p.source}`);
      }
    }
    expect(hits).toEqual([]);
  });

  it("2. no data-brand selector appears outside the two brand blocks", () => {
    // `(?![\w-])`: `[data-brand-mark]` is another attribute (the sidebar).
    const selector = new RegExp(`\\[${BRAND_ATTRIBUTE}(?![\\w-])`);
    const hits = scanned()
      .filter(({ text }) => selector.test(text))
      .map(({ path }) => path);
    expect(hits).toEqual([]);
    expect(CP.layer).toMatch(selector);
    expect(OC.layer).toMatch(selector);
  });

  it("keeps brand.ts free of colour, in both apps", () => {
    for (const path of [join(CP_SRC, "lib", "brand.ts"), join(OC_SRC, "lib", "brand.ts")]) {
      expect(read(path)).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch)\(/i);
    }
  });

  it("lets a brand colour sit in themes.ts only between the two mirror markers", () => {
    const text = read(MIRROR);
    const rest = mirrorRest(text);
    for (const p of PATTERNS) expect(p.test(rest), p.source).toBe(false);
    // The span is the mirror and nothing else: it starts at the record.
    const span = text.slice(text.indexOf(MIRROR_START), text.indexOf(MIRROR_END));
    expect(span.split("\n")[1]).toBe("export const AROH_LOOK = {");
    expect(span.trimEnd().endsWith("} as const;")).toBe(true);
  });
});

describe("2b. every rule of a layer names the brand, so a Metorite page matches none", () => {
  const MOTION = "@media (prefers-reduced-motion: no-preference)";

  /** Each style rule of the layer, with the rules inside its one media block. */
  function styleRules(layer: string): { head: string; body: string }[] {
    const out: { head: string; body: string }[] = [];
    for (const rule of topRules(rulesOf(layer))) {
      if (rule.head.startsWith("@keyframes ")) continue;
      if (rule.head.startsWith("@")) {
        expect(rule.head, "the one at-rule with style rules").toBe(MOTION);
        out.push(...topRules(rule.body));
      } else out.push(rule);
    }
    return out;
  }

  it("names data-brand in every selector of every rule, in both apps", () => {
    for (const layer of [CP.layer, OC.layer]) {
      const rules = styleRules(layer);
      expect(rules.length).toBeGreaterThan(1);
      for (const { head } of rules) {
        for (const sel of selectors(head)) {
          expect(sel, sel).toMatch(/^(html|:root)(\[[^\]]+\])*\[data-brand="aroh"\]/);
        }
      }
    }
  });

  it("starts each selector at the root element, so no rule can match under another root", () => {
    for (const layer of [CP.layer, OC.layer]) {
      for (const { head } of styleRules(layer)) {
        for (const sel of selectors(head)) expect(/^(html|:root)\[/.test(sel), sel).toBe(true);
      }
    }
  });

  it("names every keyframe and every class of the layer `aroh-`, and defines none of them outside it", () => {
    const frames = topRules(rulesOf(CP.layer)).filter((r) => r.head.startsWith("@keyframes "));
    expect(frames.map((r) => r.head).sort()).toEqual(["@keyframes aroh-page-in", "@keyframes aroh-wave-drift"]);
    expect(topRules(rulesOf(OC.layer)).some((r) => r.head.startsWith("@keyframes "))).toBe(false);
    // A class that the layer adds is `aroh-…`. `.light` and `.rf-frame` are the two it only reads.
    const classes = new Set([...bare(rulesOf(CP.layer)).matchAll(/(?<![\w-])\.([a-zA-Z][\w-]*)(?=[\s:{,.[])/g)].map((m) => m[1]));
    for (const c of classes) expect(c === "light" || c === "rf-frame" || c.startsWith("aroh-"), c).toBe(true);
    for (const rest of [CP.rest, OC.rest]) {
      const text = bare(rest);
      expect(text).not.toMatch(/\.aroh-[\w-]+\s*[{,:]/);
      expect(text).not.toMatch(/@keyframes\s+aroh-/);
      expect(text).not.toMatch(/--aroh-[\w-]+\s*:/);
    }
  });
});

describe("6. the look blocks (AROH-10b, task 6046, aroh_look.md §3.1, §4, §6)", () => {
  const dark = block(CP.layer, LOOK.dark);
  // The dark block also matches in light mode, so light is dark with the light block over it.
  const light = { ...dark, ...block(CP.layer, LOOK.light) };
  const ocDark = block(OC.layer, OC_LOOK.dark);
  const ocLight = { ...ocDark, ...block(OC.layer, OC_LOOK.light) };

  const SHARED = [
    "--background", "--background-grouped", "--card", "--card-foreground", "--foreground", "--muted-foreground", "--border",
    "--popover", "--popover-foreground", "--tooltip", "--tooltip-foreground",
    "--primary", "--primary-fill", "--primary-foreground", "--primary-tint-foreground", "--primary-text", "--ring",
    "--secondary", "--secondary-foreground", "--muted", "--field", "--segment", "--input",
    "--sidebar-background", "--sidebar-foreground", "--sidebar-primary", "--sidebar-primary-foreground", "--sidebar-accent",
    "--sidebar-accent-foreground", "--sidebar-border", "--sidebar-ring",
    "--glass-bg", "--glass-edge", "--glass-highlight", "--glass-thick-bg",
    "--glow-1", "--glow-2", "--glow-3", "--glow-4", "--glow-5",
    "--font-app", "--font-display", "--font-app-mono", "--heading-tracking",
    "--glass-radius-row", "--glass-radius-xl", "--glass-radius-2xl", "--card-shadow",
  ];
  const OWN = [
    "--aroh-elevated", "--aroh-fresh", "--aroh-radius-control", "--aroh-radius-card", "--aroh-shadow-card", "--aroh-shadow-raised",
    "--aroh-border-strong", "--aroh-tile", "--aroh-banner-ground", "--aroh-banner-waves", "--aroh-card-glow", "--aroh-hill",
    "--aroh-mask-waves", "--aroh-mask-hill", "--aroh-wave-duration", "--aroh-lift", "--aroh-fade-duration",
  ];

  it("sets an exact list of tokens in the dark block, so a new token is a choice", () => {
    expect(Object.keys(dark).sort()).toEqual([...SHARED, ...OWN].sort());
  });

  it("restates in the light block only tokens of the dark block", () => {
    const extra = ["--elevation", "--glass-shadow", "--glass-float-shadow"];
    for (const t of Object.keys(block(CP.layer, LOOK.light))) {
      expect(t in dark || extra.includes(t), t).toBe(true);
    }
  });

  it("restates in the light block every colour of the dark block that is not a reference", () => {
    // The dark block out-specifies glass light, so a dark hex that the light
    // block did not restate would show in light mode.
    const lightOnly = block(CP.layer, LOOK.light);
    const leaks = Object.keys(dark).filter((t) => /#[0-9a-f]{3,8}\b|rgba?\(/i.test(dark[t]) && !(t in lightOnly));
    // Dark keeps the glass shadows, and the raised shadow is restated: no leak.
    expect(leaks).toEqual([]);
  });

  it("gives each role of §3.1 the value of the AROH_LOOK mirror, in both modes and both apps", () => {
    const cp = (t: Record<string, string>) => ({
      background: resolve(t, "--background"),
      sidebar: resolve(t, "--sidebar-background"),
      surface: resolve(t, "--card"),
      elevated: resolve(t, "--aroh-elevated"),
      text: resolve(t, "--foreground"),
      textSecondary: resolve(t, "--muted-foreground"),
      border: resolve(t, "--border"),
      primary: resolve(t, "--primary"),
      onPrimary: resolve(t, "--primary-foreground"),
      fresh: resolve(t, "--aroh-fresh"),
    });
    expect(cp(dark)).toEqual(AROH_LOOK.dark);
    expect(cp(light)).toEqual(AROH_LOOK.light);
    const oc = (t: Record<string, string>) => ({
      background: resolve(t, "--bg"),
      sidebar: resolve(t, "--bg-subtle"),
      surface: resolve(t, "--panel"),
      text: resolve(t, "--text"),
      textSecondary: resolve(t, "--muted"),
      border: resolve(t, "--border"),
      primary: resolve(t, "--accent"),
      onPrimary: resolve(t, "--on-accent"),
      fresh: resolve(t, "--aroh-fresh"),
    });
    const { elevated: _d, ...ocWantDark } = AROH_LOOK.dark;
    const { elevated: _l, ...ocWantLight } = AROH_LOOK.light;
    expect(oc(ocDark)).toEqual(ocWantDark);
    expect(oc(ocLight)).toEqual(ocWantLight);
    // The raised step of the console is the elevated role in dark mode.
    expect(resolve(ocDark, "--panel-2")).toBe(AROH_LOOK.dark.elevated);
  });

  it("holds the values of the spec table (§3.1), so a wrong value in both copies still fails", () => {
    // The digest of the twenty values, in the order of the table. It is not
    // a colour, so this file holds no brand colour beside MARK.hex.
    const order = ["background", "sidebar", "surface", "elevated", "text", "textSecondary", "border", "primary", "onPrimary", "fresh"] as const;
    const row = (m: "dark" | "light") => order.map((k) => AROH_LOOK[m][k].slice(1)).join("");
    let sum = 0;
    for (const ch of row("dark") + row("light")) sum = (sum * 31 + ch.charCodeAt(0)) % 1_000_000_007;
    expect(sum).toBe(LOOK_DIGEST);
  });

  it("makes each token that names another role follow it, so the two never drift", () => {
    expect(dark["--background-grouped"]).toBe("var(--background)");
    expect(dark["--card-foreground"]).toBe("var(--foreground)");
    expect(dark["--popover"]).toBe("var(--aroh-elevated)");
    expect(dark["--popover-foreground"]).toBe("var(--foreground)");
    expect(dark["--sidebar-foreground"]).toBe("var(--foreground)");
    expect(dark["--sidebar-border"]).toBe("var(--border)");
    for (const t of [dark, light]) {
      expect(t["--primary-fill"]).toBe("var(--primary)");
      expect(t["--ring"]).toBe(t["--primary"]);
      expect(t["--sidebar-primary"]).toBe(t["--primary"]);
      expect(t["--sidebar-primary-foreground"]).toBe(t["--primary-foreground"]);
      expect(t["--primary-tint-foreground"]).toBe(t["--primary-foreground"]);
    }
  });

  it("is never pure white as the page in light mode, and the cards are white", () => {
    expect(resolve(light, "--background").toLowerCase()).not.toBe("#ffffff");
    expect(resolve(light, "--card").toLowerCase()).toBe("#ffffff");
    expect(resolve(ocLight, "--bg").toLowerCase()).not.toBe("#ffffff");
  });

  it("sets Geist Sans for all app text and Geist Mono for code (§4)", () => {
    for (const t of ["--font-app", "--font-display"]) expect(dark[t].startsWith("var(--font-geist-sans), ")).toBe(true);
    expect(dark["--font-app-mono"].startsWith("var(--font-geist-mono), ")).toBe(true);
    const layout = read(join(CP_SRC, "app", "layout.tsx"));
    expect(layout).toMatch(/Geist\(\{\s*variable: "--font-geist-sans"/);
    expect(layout).toMatch(/Geist_Mono\(\{\s*variable: "--font-geist-mono"/);
    // The light block does not change the type: both modes share one type.
    for (const t of Object.keys(block(CP.layer, LOOK.light))) expect(t.startsWith("--font-"), t).toBe(false);
  });

  it("loads Geist in the console only for the look, with no preload, so Metorite keeps its markup", () => {
    const layout = read(join(OC_SRC, "app", "layout.tsx"));
    expect(layout).toMatch(/Geist\(\{[^}]*variable: "--font-geist-sans"[^}]*preload: false/);
    expect(layout).toContain("className={arohLook() ? geistSans.variable : undefined}");
    const body = topRules(rulesOf(OC.layer)).find((r) => r.head === ':root[data-brand="aroh"] body');
    expect(body?.body).toMatch(/font-family:\s*var\(--font-geist-sans\), /);
  });

  it("sets the corners of §6: 12 px for a row and a button, 16 px for a card", () => {
    expect(dark["--aroh-radius-control"]).toBe("0.75rem");
    expect(dark["--aroh-radius-card"]).toBe("1rem");
    expect(dark["--glass-radius-row"]).toBe("var(--aroh-radius-control)");
    expect(dark["--glass-radius-xl"]).toBe("var(--aroh-radius-card)");
    expect(dark["--glass-radius-2xl"]).toBe("var(--aroh-radius-card)");
    expect(ocDark["--r"]).toBe("12px");
    expect(ocDark["--r-lg"]).toBe("16px");
    // Both modes share one shape.
    for (const t of Object.keys(block(CP.layer, LOOK.light))) expect(/radius/.test(t), t).toBe(false);
    for (const t of Object.keys(block(OC.layer, OC_LOOK.light))) expect(/^--r(-|$)/.test(t), t).toBe(false);
  });

  it("sets the depth of §6: almost no shadow in dark, the very soft shadow in light, and a thin neutral line", () => {
    expect(dark["--aroh-shadow-card"]).toBe("0 0 0 0 transparent");
    expect(light["--aroh-shadow-card"]).toBe("0 1px 2px rgb(23 33 28 / 0.04), 0 8px 24px -12px rgb(23 33 28 / 0.1)");
    // The edge of a card is the border token: neutral, 1 px, never the accent.
    expect(dark["--card-shadow"]).toBe("0 0 0 1px var(--border), var(--aroh-shadow-card)");
    expect(light["--card-shadow"]).toBe(dark["--card-shadow"]);
    for (const t of ["--card-shadow", "--aroh-shadow-card", "--aroh-shadow-raised"]) {
      expect(light[t], t).not.toMatch(/--primary|--aroh-fresh|--ring/);
      expect(dark[t], t).not.toMatch(/--primary|--aroh-fresh|--ring/);
    }
    expect(ocDark["--shadow-1"]).toBe("0 0 0 0 transparent");
    expect(ocLight["--shadow-1"]).toBe("0 1px 2px rgba(23, 33, 28, 0.04)");
    expect(ocLight["--shadow-2"]).toBe("0 8px 24px -12px rgba(23, 33, 28, 0.1)");
    // The console is a utility: no wash under the page.
    expect(ocDark["--bg-glow"]).toBe("none");
  });

  it("keeps each neutral fill a tint of the second text colour, never a new hue", () => {
    for (const [t, mode] of [[dark, "dark"], [light, "light"]] as const) {
      const hue = parseColor(AROH_LOOK[mode].textSecondary)!;
      const want = [hue.r, hue.g, hue.b].map((c) => Math.round(c * 255));
      for (const token of ["--secondary", "--muted", "--input", "--sidebar-accent"]) {
        const rgb = parseColor(t[token])!;
        expect([rgb.r, rgb.g, rgb.b].map((c) => Math.round(c * 255)), `${mode} ${token}`).toEqual(want);
      }
    }
  });
});

/** The digest of the twenty values of aroh_look.md §3.1 (test 6, "holds the values of the spec table"). */
const LOOK_DIGEST = 311_877_512;

describe("6b. the contrast of aroh_look.md §3.2", () => {
  const D = AROH_LOOK.dark;
  const L = AROH_LOOK.light;
  // Each row is a pair of the spec table and the ratio that the spec measured.
  const PAIRS: [string, string, string, number][] = [
    ["dark text on the page", D.text, D.background, 17.7],
    ["dark text on a card", D.text, D.surface, 16.0],
    ["dark text on a raised card", D.text, D.elevated, 13.6],
    ["dark second text on a card", D.textSecondary, D.surface, 8.0],
    ["dark second text on a raised card", D.textSecondary, D.elevated, 6.8],
    ["dark accent on a card", D.primary, D.surface, 9.3],
    ["dark ink on the accent", D.onPrimary, D.primary, 10.3],
    ["light text on the page", L.text, L.background, 15.6],
    ["light second text on a card", L.textSecondary, L.surface, 6.0],
    ["light second text on the page", L.textSecondary, L.background, 5.7],
    ["light second text on the sidebar", L.textSecondary, L.sidebar, 5.4],
    ["light accent on a card", L.primary, L.surface, 5.4],
    ["light accent on the page", L.primary, L.background, 5.1],
    ["light ink on the accent", L.onPrimary, L.primary, 5.4],
  ];

  it.each(PAIRS)("%s keeps the measured ratio and passes AA", (_name, fg, bg, measured) => {
    const r = ratio(fg, bg);
    expect(r).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    expect(Math.abs(r - measured)).toBeLessThan(0.06);
  });

  it("passes AA for text, second text and the accent on every surface of each mode", () => {
    for (const m of [D, L]) {
      for (const bg of [m.background, m.sidebar, m.surface, m.elevated]) {
        for (const fg of [m.text, m.textSecondary, m.primary]) {
          expect(ratio(fg, bg), `${fg} on ${bg}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
        }
      }
    }
  });

  it("never uses the border colour as a text colour: it fails AA on its own surfaces", () => {
    // This is why §3.2 rule 3 exists. The fence is that no token maps a text role to the border.
    for (const m of [D, L]) expect(ratio(m.border, m.surface)).toBeLessThan(AA_NORMAL_TEXT);
    const dark = block(CP.layer, LOOK.dark);
    for (const t of ["--foreground", "--muted-foreground", "--card-foreground", "--popover-foreground", "--sidebar-foreground"]) {
      expect(dark[t], t).not.toMatch(/--border/);
    }
  });
});

describe("7. the two ink rules of §3.2", () => {
  it("rule 1: white fails on dark emerald, so the ink on the accent in dark mode is the page colour", () => {
    expect(ratio("#ffffff", AROH_LOOK.dark.primary)).toBeLessThan(3);
    expect(AROH_LOOK.dark.onPrimary).toBe(AROH_LOOK.dark.background);
    expect(block(OC.layer, OC_LOOK.dark)["--on-accent"]).toBe(AROH_LOOK.dark.background);
  });

  it("rule 1 in the console: every rule that draws text on the accent reads --on-accent", () => {
    const rest = bare(OC.rest);
    // Outside the layer the token has a white fallback, so Metorite draws white, as before.
    expect(rest.match(/color: var\(--on-accent, #fff\);/g)?.length).toBe(4);
    for (const { head, body } of leafRules(rest)) {
      if (!/background:\s*var\(--(accent|brand-grad)\)/.test(body)) continue;
      expect(body, head).not.toMatch(/(^|[\s;])color:\s*(#fff(fff)?|white)\b/);
    }
    expect(rest).not.toMatch(/--on-accent\s*:/);
  });

  it("rule 2: the fresh accent of light mode fails as text, and nothing uses it as a text colour", () => {
    expect(ratio(AROH_LOOK.light.fresh, AROH_LOOK.light.surface)).toBeLessThan(3);
    // In the stylesheets: no colour property reads the token.
    for (const css of [read(CP_CSS), read(OC_CSS)]) {
      for (const m of bare(css).matchAll(/(?<![\w-])(color|caret-color|-webkit-text-fill-color|text-decoration-color)\s*:\s*([^;}]+)/g)) {
        expect(m[2], m[0]).not.toContain("--aroh-fresh");
      }
    }
    // In the components: no text class and no inline text colour reads it.
    const hits = scanned()
      .filter(({ path }) => /\.(tsx?|m?js)$/.test(path))
      .filter(({ text }) => /text-[[(][^\s"'`]*--aroh-fresh|(?<![\w-])color:\s*["'`]?var\(--aroh-fresh/.test(text))
      .map(({ path }) => path);
    expect(hits).toEqual([]);
  });

  it("rule 2: the fresh accent is one token for each mode, and no other token copies its light value", () => {
    for (const layer of [CP.layer, OC.layer]) {
      const uses = [...bare(layer).matchAll(/(--[\w-]+)\s*:\s*([^;]*#20b879[^;]*);/gi)].map((m) => m[1]);
      expect(uses).toEqual(["--aroh-fresh"]);
    }
  });
});

describe("8. the gradients and the motion (aroh_look.md §7)", () => {
  const dark = block(CP.layer, LOOK.dark);
  const lightOnly = block(CP.layer, LOOK.light);
  const GRADIENTS = ["--aroh-banner-ground", "--aroh-banner-waves", "--aroh-card-glow", "--aroh-hill"];
  const layerRules = topRules(rulesOf(CP.layer));
  const MOTION = "@media (prefers-reduced-motion: no-preference)";

  it("builds each gradient from --primary, with no colour of its own, so a member's accent recolours it", () => {
    for (const t of GRADIENTS) {
      for (const value of [dark[t], lightOnly[t]]) {
        expect(value, t).toMatch(/gradient\(/);
        expect(value, t).toContain("var(--primary)");
        expect(value, t).not.toMatch(/#[0-9a-f]{3,8}\b|rgba?\(/i);
        // The fresh accent is a brand constant. A gradient that read it would keep emerald under another accent.
        expect(value, t).not.toContain("--aroh-fresh");
      }
    }
  });

  it("keeps the two masks free of colour: shape and alpha only", () => {
    for (const t of ["--aroh-mask-waves", "--aroh-mask-hill"]) {
      expect(dark[t].startsWith('url("data:image/svg+xml,')).toBe(true);
      expect(dark[t]).not.toMatch(/%23[0-9a-f]{3,8}\b(?!\))/i);
      expect(dark[t]).not.toMatch(/(fill|stroke|stop-color)='(?!url\(|none)/);
      expect(lightOnly[t]).toBeUndefined();
    }
  });

  it("gives the other slices one class for each gradient", () => {
    const heads = layerRules.flatMap((r) => selectors(r.head));
    for (const c of [".aroh-banner", ".aroh-banner::before", ".aroh-card-glow", ".aroh-card-wave::before", ".aroh-sidebar-hill::after", ".aroh-icon-tile", ".aroh-card"]) {
      expect(heads, c).toContain(`html[data-brand="aroh"] ${c}`);
    }
  });

  it("puts every animation and every transition behind no-preference, so reduced motion turns them off", () => {
    for (const rule of layerRules) {
      if (rule.head === MOTION || rule.head.startsWith("@keyframes ")) continue;
      expect(rule.body, rule.head).not.toMatch(/(?<![\w-])(animation|transition)(-[\w-]+)?\s*:/);
      // A transform outside the media block would move a card under reduced motion.
      if (/:hover/.test(rule.head)) expect(rule.body, rule.head).not.toMatch(/(?<![\w-])transform\s*:/);
    }
    const motion = layerRules.filter((r) => r.head === MOTION);
    expect(motion).toHaveLength(1);
    expect(motion[0].body).toMatch(/animation:\s*aroh-wave-drift var\(--aroh-wave-duration\)/);
    expect(motion[0].body).toMatch(/animation:\s*aroh-page-in var\(--aroh-fade-duration\)/);
    // The console has no motion of the look.
    expect(bare(OC.layer)).not.toMatch(/(?<![\w-])(animation|transition)(-[\w-]+)?\s*:|@keyframes/);
  });

  it("animates transform and opacity only, and never layout", () => {
    for (const rule of layerRules.filter((r) => r.head.startsWith("@keyframes "))) {
      const props = [...rule.body.matchAll(/(?<![\w-])([a-z-]+)\s*:/g)].map((m) => m[1]);
      expect(props.length).toBeGreaterThan(0);
      for (const p of props) expect(["transform", "opacity"], `${rule.head} ${p}`).toContain(p);
    }
    const motion = layerRules.find((r) => r.head === MOTION)!;
    for (const m of motion.body.matchAll(/transition:\s*([^;]+);/g)) {
      const props = m[1].split(",").map((part) => part.trim().split(/\s+/)[0]);
      for (const p of props) expect(["transform", "border-color", "box-shadow"], p).toContain(p);
    }
  });

  it("keeps the motion calm: a wave loop of 20 s or more, a lift of 1 to 2 px, a fade of 150 to 200 ms", () => {
    expect(parseFloat(dark["--aroh-wave-duration"])).toBeGreaterThanOrEqual(20);
    expect(dark["--aroh-wave-duration"].endsWith("s")).toBe(true);
    expect(["-1px", "-2px"]).toContain(dark["--aroh-lift"]);
    const fade = parseFloat(dark["--aroh-fade-duration"]);
    expect(dark["--aroh-fade-duration"].endsWith("ms")).toBe(true);
    expect(fade).toBeGreaterThanOrEqual(150);
    expect(fade).toBeLessThanOrEqual(200);
  });

  it("keeps the waves on the right edge of the banner at each end of the drift", () => {
    // The layer scales from its left edge. At each keyframe it must reach
    // the right edge of its box, or a strip with no wave opens there (found
    // by the Home lane at 1440 px, 2026-12-11).
    const wave = layerRules.find((r) => r.head.includes(".aroh-banner::before") && r.body.includes("transform-origin"))!;
    expect(wave.body).toMatch(/transform-origin:\s*0% /);
    const frames = CP.layer.slice(CP.layer.indexOf("@keyframes aroh-wave-drift"));
    const steps = [...frames.slice(0, frames.indexOf("@keyframes aroh-page-in")).matchAll(/translate3d\((-?[\d.]+)%?,[^)]*\)\s*scale\(([\d.]+)\)/g)];
    expect(steps).toHaveLength(2);
    for (const [, x, scale] of steps) {
      const pastRightEdge = (parseFloat(scale) - 1) * 100 + parseFloat(x);
      expect(pastRightEdge, `translate ${x}% scale ${scale}`).toBeGreaterThanOrEqual(0);
    }
  });
});

describe("the refresh blocks under the look (AROH-8, task 4947)", () => {
  it("has one frame block, which sets the paper to the page of the look and nothing else", () => {
    expect(block(CP.layer, FRAME_HEAD)).toEqual({ "--rf-paper": "var(--background)" });
  });

  it("has one shell block, which sets the second text of the shell and no second palette", () => {
    // A shell card has its own line, so its shadow holds no second line ring.
    expect(block(CP.layer, SHELL_HEAD)).toEqual({
      "--rf-ink-3": "var(--muted-foreground)",
      "--rf-card-shadow": "var(--aroh-shadow-card)",
    });
    // The shell palette is the shared tokens (`html[data-refresh]`, outside the
    // layer). A remap of a shared token to the palette here would be a cycle.
    const generic = block(CP.rest, "html[data-refresh]");
    expect(generic["--rf-canvas"]).toBe("var(--background)");
    expect(generic["--rf-card"]).toBe("var(--card)");
    expect(generic["--rf-card-line"]).toBe("var(--border)");
    expect(generic["--rf-sidebar"]).toBe("var(--sidebar-background)");
    for (const { head, body } of topRules(rulesOf(CP.layer))) {
      if (head.startsWith("@")) continue;
      expect(body, head).not.toMatch(/:\s*var\(--rf-/);
    }
  });

  it("fills the active sidebar row with the accent, so a member's accent still wins", () => {
    const rule = CP.rest.match(/aside\[data-design-refresh\] \.glass\\:bg-sidebar-accent \{([^}]*)\}/);
    expect(rule?.[1]).toMatch(/background-color:\s*var\(--primary-fill, var\(--primary\)\)/);
    expect(rule?.[1]).toMatch(/color:\s*var\(--primary-foreground\)/);
  });
});

describe("the mode tile previews (THEME-1c, task 5164)", () => {
  const TOKENS = ["--background", "--border", "--card", "--foreground", "--muted-foreground"];

  it("has one light and one dark block, in the layer, scoped to the flag mark", () => {
    for (const head of Object.values(PREVIEW_HEADS)) {
      expect(CP.layer.split(`${head} {`).length - 1, head).toBe(1);
    }
  });

  it("sets only surface tokens, and never an accent token", () => {
    for (const mode of ["light", "dark"] as const) {
      expect(Object.keys(block(CP.layer, PREVIEW_HEADS[mode])).sort()).toEqual(TOKENS);
    }
  });

  it("paints the same page, card, line and inks as the real mode", () => {
    for (const mode of ["light", "dark"] as const) {
      const p = block(CP.layer, PREVIEW_HEADS[mode]);
      const look = AROH_LOOK[mode];
      expect(p["--background"]).toBe(look.background);
      expect(p["--card"]).toBe(look.surface);
      expect(p["--border"]).toBe(look.border);
      expect(p["--foreground"]).toBe(look.text);
      expect(p["--muted-foreground"]).toBe(look.textSecondary);
    }
  });

  it("keeps the inks readable on the page and the card", () => {
    for (const mode of ["light", "dark"] as const) {
      const p = block(CP.layer, PREVIEW_HEADS[mode]);
      for (const bg of [p["--background"], p["--card"]]) {
        expect(contrast(p["--foreground"], bg)!).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
        expect(contrast(p["--muted-foreground"], bg)!).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      }
    }
  });
});

describe("the logo slot", () => {
  it("draws the mark only through ProductMark", () => {
    const hits = sourceFiles(CP_SRC)
      .filter((path) => !/\.test\.tsx?$/.test(path) && !path.endsWith("ProductMark.tsx"))
      .filter((path) => /from "(@\/components|\.)\/(MetoriteMark|ArohMark)"/.test(read(path)));
    expect(hits).toEqual([]);
  });
});

describe("3. the default brand renders no data-brand", () => {
  it("gives Metorite, an empty value and an unknown value no attribute", () => {
    for (const raw of [undefined, "", "metorite", "Metorite", "dewin"]) {
      expect(brandAttributes(brandFor(raw))).toEqual({});
    }
  });

  it("gives Aroh its attribute", () => {
    expect(brandAttributes(brandFor("aroh"))).toEqual({ [BRAND_ATTRIBUTE]: "aroh" });
  });

  it("gives the look to Aroh only: Metorite, an empty value and an unknown value have none", () => {
    for (const raw of [undefined, "", "metorite", "Metorite", "dewin"]) expect(arohLook(brandFor(raw))).toBe(false);
    expect(arohLook(brandFor("aroh"))).toBe(true);
  });

  it("spreads brandAttributes() on <html> in both layouts", () => {
    for (const path of [join(CP_SRC, "app", "layout.tsx"), join(OC_SRC, "app", "layout.tsx")]) {
      const text = read(path);
      expect(text).toContain("{...brandAttributes()}");
      expect(text).not.toMatch(/data-brand=/);
    }
  });
});

describe("4. each brand accent passes AA", () => {
  it("control plane: accent text on the page and the card, and ink on the accent", () => {
    const dark = block(CP.layer, LOOK.dark);
    const light = { ...dark, ...block(CP.layer, LOOK.light) };
    for (const t of [dark, light]) {
      const accent = resolve(t, "--primary");
      for (const bg of ["--background", "--background-grouped", "--card", "--popover", "--sidebar-background"]) {
        expect(ratio(accent, resolve(t, bg)), `${accent} on ${bg}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      }
      expect(ratio(resolve(t, "--primary-foreground"), accent)).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      // UI-INK: the brand's own pair already reads, so its fill is the accent.
      expect(t["--primary-fill"]).toBe("var(--primary)");
      expect(t["--sidebar-primary"]).toBe(accent);
      expect(t["--ring"]).toBe(accent);
      expect(t["--sidebar-primary-foreground"]).toBe(t["--primary-foreground"]);
    }
  });

  it("control plane: the accent tokens are literal colours, as a member's accent sets them", () => {
    // `accentPaint` and the boot script write these five as colours. A var()
    // here would hide the brand accent from a reader of the computed value.
    for (const head of [LOOK.dark, LOOK.light]) {
      const t = block(CP.layer, head);
      for (const token of ["--primary", "--ring", "--sidebar-primary", "--primary-foreground", "--sidebar-primary-foreground"]) {
        expect(t[token], `${head} ${token}`).toMatch(/^#[0-9a-f]{6}$/);
      }
    }
  });

  it("operator console: accent text on the page and each panel, and ink on the accent", () => {
    const dark = block(OC.layer, OC_LOOK.dark);
    const light = { ...dark, ...block(OC.layer, OC_LOOK.light) };
    for (const t of [dark, light]) {
      const accent = t["--accent"];
      for (const bg of ["--bg", "--bg-subtle", "--panel", "--panel-2", "--panel-3"]) {
        expect(ratio(accent, t[bg]), `${accent} on ${bg}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
        expect(ratio(t["--text"], t[bg]), `text on ${bg}`).toBeGreaterThanOrEqual(7);
        expect(ratio(resolve(t, "--muted"), t[bg]), `muted on ${bg}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
        expect(ratio(resolve(t, "--faint"), t[bg]), `faint on ${bg}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      }
      expect(ratio(t["--on-accent"], accent)).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      // The soft and line tints are the accent at an alpha, never a new hue.
      const hue = parseColor(accent)!;
      for (const tint of ["--accent-soft", "--accent-line"]) {
        const rgb = parseColor(t[tint])!;
        expect([rgb.r, rgb.g, rgb.b].map((c) => Math.round(c * 255))).toEqual(
          [hue.r, hue.g, hue.b].map((c) => Math.round(c * 255)),
        );
      }
      expect(t["--accent-2"]).toBe(accent);
    }
  });

  it("operator console: sets an exact list of tokens, so a new token is a choice", () => {
    expect(Object.keys(block(OC.layer, OC_LOOK.dark)).sort()).toEqual(
      [
        "--bg", "--bg-subtle", "--panel", "--panel-2", "--panel-3", "--border", "--border-strong", "--text", "--muted", "--faint",
        "--accent", "--accent-soft", "--accent-line", "--accent-2", "--on-accent", "--aroh-fresh", "--bg-glow",
        "--r-sm", "--r", "--r-lg", "--shadow-1", "--shadow-2", "--lift",
      ].sort(),
    );
    const dark = block(OC.layer, OC_LOOK.dark);
    for (const t of Object.keys(block(OC.layer, OC_LOOK.light))) expect(t in dark, t).toBe(true);
  });
});
