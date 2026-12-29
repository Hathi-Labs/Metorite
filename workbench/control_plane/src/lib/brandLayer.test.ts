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
 * colours are MARK.hexes, the gradient stops of the Aroh mark. Rule 1 does not scan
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

/** The edges of a page: Aroh rules that stand after the shared rules they must beat (task 7095). */
const EDGES_START = "/* ── The edges of the page (task 7095)";
const EDGES_END = "/* ── GL-6, controls slice: the toolbar size";
function edgesBlock(css: string): string {
  const a = css.indexOf(EDGES_START);
  const b = css.indexOf(EDGES_END, a);
  if (a === -1 || b === -1) throw new Error("no edges block");
  expect(css.indexOf(EDGES_START, a + 1), "one edges block").toBe(-1);
  return css.slice(a, b);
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
  // `#087a50cc` is the same colour with an alpha pair, so a 6-digit hex also
  // matches with two more digits after it.
  const out = [...hexes].map((h) => new RegExp(`${h}${h.length === 7 ? "(?:[0-9a-f]{2})?" : ""}(?![0-9a-f])`, "i"));
  for (const t of triples) {
    const [r, g, b] = t.split(",");
    out.push(new RegExp(`rgba?\\(\\s*${r}[\\s,]+${g}[\\s,]+${b}\\b`, "i"));
  }
  return out;
}

const CP = split(read(CP_CSS));
const OC = split(read(OC_CSS));
/**
 * The Aroh mark draws in its own gradient (Forest, Growth, Sky) in light mode
 * and in white in dark mode. A logo keeps its colours under every accent, so
 * it cannot read a token. The nine gradient stops are brand colours, and they
 * are legal only in the mark, the lockup and the mark's test. They are read
 * from the master, so a stop that drifts from it fails here too.
 */
const MARK = {
  files: ["components/ArohMark.tsx", "components/ArohLockup.tsx", "components/arohMark.test.ts"],
  hexes: [...read(join(CP_SRC, "..", "..", "..", "brand", "aroh-logo.svg")).matchAll(/stop-color="(#[0-9a-fA-F]{6})"/g)].map((m) => m[1].toLowerCase()),
};
/**
 * The word of the lockup has one ink, and the light ink of the onboarding
 * block of the layer (AROH-10f) has the same value. So that ink is a brand
 * colour to the scan.
 * It is legal outside the layer only in the lockup. It is read from the fill
 * of the master lockup, so an ink that drifts from the master fails here.
 */
const WORD = {
  files: ["components/ArohLockup.tsx"],
  hexes: [...read(join(CP_SRC, "..", "..", "..", "brand", "aroh-lockup.svg")).matchAll(/fill="(#[0-9a-fA-F]{6})"/g)].map((m) => m[1].toLowerCase()),
};
const MARK_TEXT = MARK.hexes.map((h) => `${h};`).join("\n");
// The two apps share the brand values, so each pattern is kept once.
const PATTERNS = [
  ...new Map(
    [...brandPatterns(CP.layer), ...brandPatterns(OC.layer), ...brandPatterns(MARK_TEXT)].map((p) => [p.source, p]),
  ).values(),
];

/** The brand colours as 8-bit triples, for the notations that hold no hex and no rgb(). */
const BRAND_TRIPLES: number[][] = (() => {
  const out = new Map<string, number[]>();
  for (const layer of [CP.layer, OC.layer, MARK_TEXT]) {
    for (const [hex] of layer.matchAll(/#[0-9a-f]{6}\b/gi)) {
      if (NEUTRAL.has(hex.toLowerCase())) continue;
      const rgb = parseColor(hex)!;
      const t = [rgb.r, rgb.g, rgb.b].map((c) => Math.round(c * 255));
      out.set(t.join(","), t);
    }
  }
  return [...out.values()];
})();

/** OKLCH to 8-bit sRGB (the CSS Color 4 matrices). `l` is 0 to 1. */
function oklchToTriple(l: number, c: number, hueDeg: number): number[] {
  const h = (hueDeg * Math.PI) / 180;
  const a = c * Math.cos(h);
  const b = c * Math.sin(h);
  const l3 = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m3 = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s3 = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  const linear = [
    4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3,
    -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3,
    -0.0041960863 * l3 - 0.7034186147 * m3 + 1.707614701 * s3,
  ];
  return linear.map((x) => {
    const v = x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055;
    return Math.round(Math.min(1, Math.max(0, v)) * 255);
  });
}

/** Each `hsl()` and `oklch()` colour of `text`, as an 8-bit triple with its source text. */
function functionalColours(text: string): { source: string; triple: number[] }[] {
  const out: { source: string; triple: number[] }[] = [];
  for (const m of text.matchAll(/hsla?\(\s*([\d.]+)(?:deg)?\s*[, ]\s*([\d.]+)%?\s*[, ]\s*([\d.]+)%?/gi)) {
    // CSS also takes the two parts with no percent sign.
    const rgb = parseColor(`hsl(${m[1]} ${m[2]}% ${m[3]}%)`);
    if (rgb) out.push({ source: m[0], triple: [rgb.r, rgb.g, rgb.b].map((c) => Math.round(c * 255)) });
  }
  for (const m of text.matchAll(/oklch\(\s*([\d.]+)(%?)\s+([\d.]+)\s+([\d.]+)/gi)) {
    const l = m[2] ? Number(m[1]) / 100 : Number(m[1]);
    out.push({ source: m[0], triple: oklchToTriple(l, Number(m[3]), Number(m[4])) });
  }
  return out;
}

/**
 * True when `triple` is a brand colour, within the rounding of another
 * notation. A brand colour that is almost a grey matches only exactly: a
 * plain grey of Metorite, such as `hsl(0 0% 97%)`, is not a brand colour.
 */
const isBrandTriple = (triple: number[]) =>
  BRAND_TRIPLES.some((b) => {
    const slack = Math.max(...b) - Math.min(...b) < 12 ? 0 : 2;
    return b.every((c, i) => Math.abs(c - triple[i]) <= slack);
  });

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

/** The cascade layer that holds the classes of the look, below the Tailwind utilities. */
const CLASS_LAYER = "@layer components";
/** The one block of forced colours (§6a). It is not in a layer, and it names states, never a class. */
const FORCED = "@media (forced-colors: active)";

/** The top rules of a brand layer, with the rules of its `@layer components` block lifted beside them. */
function flatRules(layer: string): { head: string; body: string }[] {
  return topRules(rulesOf(layer)).flatMap((rule) => (rule.head === CLASS_LAYER ? topRules(rule.body) : [rule]));
}

describe("the brand layer holds the brand colours", () => {
  it("finds brand colours in both blocks, so the scan is not empty", () => {
    expect(brandPatterns(CP.layer).length).toBeGreaterThan(0);
    expect(brandPatterns(OC.layer).length).toBeGreaterThan(0);
  });

  it("1. no brand colour appears outside the two brand blocks", () => {
    // The one exception: the nine gradient stops of the Aroh mark (`MARK`,
    // above). Only these values, and only in the mark files, are exempt.
    expect(MARK.hexes).toHaveLength(9);
    // The second exception: the one ink of the lockup word (`WORD`, above),
    // only in the lockup.
    expect(WORD.hexes).toHaveLength(1);
    // That exception is live: a pattern of the scan finds the word ink.
    for (const hex of WORD.hexes) expect(PATTERNS.some((p) => p.test(hex)), hex).toBe(true);
    const hits: string[] = [];
    let exempt = 0;
    for (const { path, text } of scanned()) {
      const isMark = MARK.files.some((f) => path.replaceAll("\\", "/").endsWith(f));
      const isWord = WORD.files.some((f) => path.replaceAll("\\", "/").endsWith(f));
      for (const p of PATTERNS) {
        const noMark = isMark ? MARK.hexes.reduce((t, h) => t.replace(new RegExp(h, "gi"), ""), text) : text;
        // The word ink is legal as the whole 6-digit value only, with no alpha digits.
        const rest = isWord ? WORD.hexes.reduce((t, h) => t.replace(new RegExp(`${h}(?![0-9a-f])`, "gi"), ""), noMark) : noMark;
        if (isMark && p.test(text) && !p.test(rest)) exempt++;
        if (p.test(rest)) hits.push(`${path}: ${p.source}`);
      }
    }
    expect(hits).toEqual([]);
    // The exemption is live: the mark holds the colour, and a pattern finds it.
    expect(exempt).toBeGreaterThan(0);
    for (const hex of MARK.hexes) expect(PATTERNS.some((p) => p.test(hex)), hex).toBe(true);
  });

  it("1a. finds a brand colour in every notation: a hex with alpha, rgb(), hsl() and oklch()", () => {
    const hit = (text: string) => PATTERNS.some((p) => p.test(text)) || functionalColours(text).some((c) => isBrandTriple(c.triple));
    for (const text of ["#087a50", "#087A50cc", "rgb(8 122 80)", "rgba(8, 122, 80, 0.5)", "hsl(158 88% 25%)", "hsl(158, 88%, 25%, 0.4)", "oklch(0.512 0.113 160.3)", "oklch(51.2% 0.113 160.3 / 0.5)", MARK.hexes[0]]) {
      expect(hit(text), text).toBe(true);
    }
    // A colour of Metorite and a longer hex that only starts like a brand colour are not hits.
    expect(hit("hsl(158 88 25)"), "hsl with no percent sign").toBe(true);
    for (const text of ["#0a84ff", "hsl(210 100% 52%)", "oklch(0.62 0.19 255)", "#087a501", "hsl(0 0% 97%)", "oklch(0.98 0 0)"]) {
      expect(hit(text), text).toBe(false);
    }
  });

  it("1b. no brand colour appears as hsl() or oklch() outside the two brand blocks", () => {
    const hits: string[] = [];
    for (const { path, text } of scanned()) {
      for (const c of functionalColours(text)) if (isBrandTriple(c.triple)) hits.push(`${path}: ${c.source}`);
    }
    expect(hits).toEqual([]);
  });

  it("2. no data-brand selector appears outside the two brand blocks and the edges block", () => {
    // The edges block (task 7095) is the one more place. "keeps the edge rules
    // off Metorite" below holds each of its selectors to the brand.
    const edges = edgesBlock(read(CP_CSS));
    // `(?![\w-])`: `[data-brand-mark]` is another attribute (the sidebar).
    const selector = new RegExp(`\\[${BRAND_ATTRIBUTE}(?![\\w-])`);
    const hits = scanned()
      .filter(({ text }) => selector.test(text.replace(edges, "")))
      .map(({ path }) => path);
    expect(hits).toEqual([]);
    expect(CP.layer).toMatch(selector);
    expect(OC.layer).toMatch(selector);
  });

  it("2a. only brand.ts names the brand attribute in code, so no script can set it on a Metorite page", () => {
    // `brandAttributes()` is the one writer, and each layout spreads it. A
    // `setAttribute("data-brand", …)` or a `dataset.brand` in another file
    // would give a Metorite page the whole look at run time.
    // No file outside brand.ts writes a computed key into `dataset` today, so
    // `dataset[…]` is refused whole: `dataset["brand"]` hides the name.
    const names = new RegExp(`${BRAND_ATTRIBUTE}(?![\\w-])|dataset\\s*(\\.brand\\b|\\[)|\\bBRAND_ATTRIBUTE\\b`);
    const allowed = ["lib/brand.ts"];
    const hits = scanned()
      // A test file may read the constant. It renders no page.
      .filter(({ path }) => /\.(tsx?|m?js)$/.test(path) && !/\.test\.tsx?$/.test(path))
      .filter(({ path }) => !allowed.some((f) => path.replaceAll("\\", "/").endsWith(f)))
      // A comment may name the attribute. Code may not.
      .filter(({ text }) => names.test(text.replace(/\/\*[\s\S]*?\*\/|\/\/[^\n]*/g, "")))
      .map(({ path }) => path);
    expect(hits).toEqual([]);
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
    // One record and nothing beside it.
    expect(span.match(/^export /gm)).toHaveLength(1);
    expect(span.match(/\bas const;/g)).toHaveLength(1);
    expect(span).not.toMatch(/^(const|let|var|function|class|import)\b/m);
  });

  it("lets only the tests read the mirror, so no component can paint a Metorite page with it", () => {
    // The mirror is a second copy for the tests. A component reads the tokens.
    const hits = scanned()
      .filter(({ path }) => path !== MIRROR && !/\.test\.tsx?$/.test(path))
      .filter(({ text }) => /\bAROH_LOOK\b|\bArohLookRole\b/.test(text))
      .map(({ path }) => path);
    expect(hits).toEqual([]);
  });
});

describe("2b. every rule of a layer names the brand, so a Metorite page matches none", () => {
  const MOTION = "@media (prefers-reduced-motion: no-preference)";

  /** Each style rule of the layer, with the rules inside its one media block. */
  function styleRules(layer: string): { head: string; body: string }[] {
    const out: { head: string; body: string }[] = [];
    for (const rule of flatRules(layer)) {
      if (rule.head.startsWith("@keyframes ")) continue;
      if (rule.head.startsWith("@")) {
        expect([MOTION, FORCED], "the two at-rules with style rules").toContain(rule.head);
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
    const frames = flatRules(CP.layer).filter((r) => r.head.startsWith("@keyframes "));
    expect(frames.map((r) => r.head).sort()).toEqual(["@keyframes aroh-page-in", "@keyframes aroh-wave-drift"]);
    expect(flatRules(OC.layer).some((r) => r.head.startsWith("@keyframes "))).toBe(false);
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
    "--elevation", "--glass-shadow", "--glass-float-shadow",
    // The jobs of a line and the one calm ground (decision 25, task 7095).
    "--surface-edge", "--surface-lift", "--frame-line", "--row-line", "--page-panel", "--page-panel-shadow", "--page-solid",
    "--page-rail", "--side-panel", "--side-panel-shadow", "--choice-line", "--choice-fill", "--choice-hover", "--control-line", "--side-line", "--peek-edge", "--forced-edge",
    "--page-card", "--page-card-solid", "--inner-card", "--inner-box", "--page-card-shadow", "--page-card-radius", "--page-card-pad", "--page-card-gap", "--page-card-min",
  ];
  const OWN = [
    "--aroh-elevated", "--aroh-fresh", "--aroh-radius-control", "--aroh-radius-card", "--aroh-shadow-card", "--aroh-shadow-raised",
    "--aroh-border-strong", "--aroh-control-edge", "--aroh-active-ink", "--aroh-active-weight",
    "--aroh-banner-ground", "--aroh-banner-waves", "--aroh-card-glow", "--aroh-hill",
    "--aroh-mask-waves", "--aroh-mask-hill", "--aroh-wave-duration", "--aroh-lift", "--aroh-fade-duration",
  ];

  it("sets an exact list of tokens in the dark block, so a new token is a choice", () => {
    expect(Object.keys(dark).sort()).toEqual([...SHARED, ...OWN].sort());
  });

  it("restates in the light block only tokens of the dark block", () => {
    for (const t of Object.keys(block(CP.layer, LOOK.light))) expect(t in dark, t).toBe(true);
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
    // A member's accent wins over the glyph and the active row, so each of
    // the two reads the member's ink first. The brand value is the fallback.
    // Dark writes `var(--primary-text)`, the accent as text. Light writes the
    // member's ink with the brand value as the fallback. Any other value
    // throws, so a wrong token cannot pass as the accent.
    const ink = (t: Record<string, string>, token: string) => {
      const value = t[token];
      if (t === dark) {
        if (value !== "var(--primary-text)") throw new Error(`dark ${token} is ${value}`);
        expect(t["--primary-text"]).toBe("var(--primary-text-on-dark, var(--primary))");
        return resolve(t, "--primary");
      }
      const own = /^var\(--primary-text-on-light, (#[0-9a-f]{6})\)$/.exec(value);
      if (!own) throw new Error(`light ${token} is ${value}`);
      return own[1];
    };
    const cp = (t: Record<string, string>) => ({
      controlEdge: resolve(t, "--input"),
      activeInk: ink(t, "--aroh-active-ink"),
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
      controlEdge: resolve(t, "--aroh-control-edge"),
    });
    // The console has no active row. It has fields, so it
    // has the control edge. Its page, card and line are its own (decision 25):
    // the digest below holds them, so a change there is still a choice.
    const { elevated: _d, activeInk: _d2, background: _d3, surface: _d4, border: _d5, ...ocWantDark } = AROH_LOOK.dark;
    const { elevated: _l, activeInk: _l2, background: _l3, surface: _l4, border: _l5, ...ocWantLight } = AROH_LOOK.light;
    expect(oc(ocDark)).toMatchObject(ocWantDark);
    expect(oc(ocLight)).toMatchObject(ocWantLight);
    const own = [ocDark, ocLight].flatMap((t) => [oc(t).background, oc(t).surface, oc(t).border]);
    expect(own.every((v) => /^#[0-9a-f]{6}$/.test(v)), own.join(" ")).toBe(true);
    expect(digest(own.map((v) => v.slice(1)).join(""))).toBe(CONSOLE_DIGEST);
    // The raised step of the console is the elevated role in dark mode.
    expect(resolve(ocDark, "--panel-2")).toBe(AROH_LOOK.dark.elevated);
  });

  it("holds the values of the spec table (§3.1), so a wrong value in both copies still fails", () => {
    // The digest of the twenty-four values, in the order of the table. It is not
    // a colour, so this file holds no brand colour beside the stops of MARK.
    const order = ["background", "sidebar", "surface", "elevated", "text", "textSecondary", "border", "controlEdge", "activeInk", "primary", "onPrimary", "fresh"] as const;
    const row = (m: "dark" | "light") => order.map((k) => AROH_LOOK[m][k].slice(1)).join("");
    expect(digest(row("dark") + row("light"))).toBe(LOOK_DIGEST);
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

  it("hosts Geist as a file of the console, for both brands, so no console page gains a font tag", () => {
    // next/font adds a preconnect link and a size-adjust meta tag to each page
    // of every build. So the console layout loads no font at all.
    const layout = read(join(OC_SRC, "app", "layout.tsx"));
    expect(layout).not.toMatch(/next\/font|className=/);
    // One face, from a static file of the console. Both brands draw with it
    // (operator_console_redesign.md §4.5), so it is outside the layer. The path starts at the root: a relative path makes the bundler emit a font
    // asset, and Next then adds a preconnect tag to each page of every build.
    const rules = topRules(rulesOf(OC.rest));
    const faces = rules.filter((r) => r.head === "@font-face");
    expect(faces).toHaveLength(1);
    // No `local()` source: each person sees the same letters.
    const decls = faces[0].body.split(";").map((d) => d.trim()).filter(Boolean).map((d) => d.slice(0, d.indexOf(":")).trim());
    expect(decls.sort()).toEqual(["font-display", "font-family", "font-style", "font-weight", "src"]);
    expect(faces[0].body).not.toMatch(/local\(/);
    expect(faces[0].body).toMatch(/font-family:\s*"Geist";/);
    expect(faces[0].body).toMatch(/src:\s*url\("\/fonts\/Geist-Variable\.woff2"\) format\("woff2"\);/);
    const fonts = join(OC_SRC, "..", "public", "fonts");
    expect(statSync(join(fonts, "Geist-Variable.woff2")).size).toBeGreaterThan(20_000);
    expect(read(join(fonts, "OFL.txt"))).toContain("SIL Open Font License");
    // No font file under `src`, in either app: the bundler would emit it.
    const fontFiles = (dir: string): string[] =>
      readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
        e.isDirectory() ? fontFiles(join(dir, e.name)) : /\.(woff2?|ttf|otf)$/i.test(e.name) ? [join(dir, e.name)] : [],
      );
    expect([...fontFiles(OC_SRC), ...fontFiles(CP_SRC)]).toEqual([]);
    expect(bare(OC.rest).match(/url\(/g)).toHaveLength(1);
    // The layer names no font and no file, so the two brands cannot differ here.
    expect(bare(OC.layer)).not.toMatch(/@font-face|url\(|font-family|--sans/);
    expect(bare(OC.rest)).toMatch(/--sans:\s*"Geist", /);
    // The control plane loads Geist through next/font for every brand, as on main.
    expect(bare(rulesOf(CP.layer))).not.toMatch(/@font-face/);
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

  it("draws each edge of a page from one block of shared rules, and each rule reads a token (task 7095)", () => {
    const css = read(join(CP_SRC, "app/globals.css"));
    const from = css.indexOf("/* ── The edges of the page (task 7095)");
    expect(from).toBeGreaterThan(-1);
    const part = css.slice(from, css.indexOf("/* ── GL-6, controls slice: the toolbar size", from)).replace(/\/\*[\s\S]*?\*\//g, "");
    for (const t of ["--side-panel", "--side-line", "--frame-line", "--page-rail", "--surface-edge", "--surface-lift", "--choice-line", "--choice-fill", "--control-line", "--forced-edge", "--page-card", "--page-card-shadow"]) {
      expect(part, t).toContain(`var(${t})`);
    }
    // Each selector that carries a job. Another rule can hold the same token, so a token alone is no proof.
    for (const s of [
      ".sidebar-rail:not([data-peek]) {", ".sidebar-rail .border-sidebar-border {", "[data-app-bar],", ".border-b.border-border.overflow-x-auto",
      ':has(> [role="tablist"])', ":is(nav, aside, .shrink-0).bg-card:is(.border-r, .border-l)", ":is(section, div, p).rounded-xl.border.border-border",
      "border-top-color: var(--surface-edge)", "border-left-color: var(--surface-edge)", ":is(input, select, textarea).border.border-border",
      ".rounded-full.border-2.border-border", "outline: var(--forced-edge) solid CanvasText",
    ]) expect(part, s).toContain(s);
    expect(part).toMatch(/:is\(section, div, p\)\.rounded-xl[^{]*\{\s*border-color: var\(--surface-edge\)/);
    // The choice rule leaves an empty tick alone. The tick has no text, so it takes the control edge.
    expect(part).toMatch(/:is\(button, a\):is\([^{]*:not\([^{]*\.w-4,[^{]*\{\s*border-color: var\(--choice-line\)/);
    expect(part).toMatch(/:is\(button, a\):is\([^{]*:not\(\.w-4,[^{]*\{\s*background-color: var\(--choice-fill\)/);
    expect(part).toContain("button.w-4.rounded-full.border.border-border");
    // A choice has a fill at rest, so its hover must not paint the same one.
    expect(part).toMatch(/\.hover\\:bg-secondary:hover[^{]*\{\s*background-color: var\(--choice-hover\)/);
    expect(dark["--choice-hover"]).not.toBe(dark["--choice-fill"]);
    // A card in a card has the fill of its parent, so no surface rule may take its line or give it a shadow.
    const surface = [...part.matchAll(/^\s*(html[^{]*\.border\.border-border[^{]*)\{([^}]*)\}/gm)]
      .filter(([, selector, body]) => !/main :is\(\.page-card, /.test(selector) && /--surface-(edge|lift)|--page-card/.test(body));
    expect(surface).toHaveLength(5);
    for (const [, selector] of surface) {
      expect(selector).toContain(".page-card *");
      expect(selector).toContain('.rounded-xl.border.border-border:not([class*="bg-"]) *');
    }
    expect(part).toMatch(/main :is\(\.page-card, :is\(section, div, p\)\.rounded-xl[^{]*\) \.border\.border-border[^{]*\{[^}]*background-color: var\(--inner-card\)/);
    expect(part).toMatch(/main :is\(\.page-card, :is\(section, div, p\)\.rounded-xl[^{]*\) :is\(section, div, p\)[^{]*\{[^}]*background-color: var\(--inner-box\)/);
    // A colour here would skip the brand layer, and Metorite would change with it.
    for (const [, prop, value] of part.matchAll(/[{;]\s*(border[\w-]*|background[\w-]*|box-shadow|outline):\s*([^;}]+)/g)) {
      expect(value.trim(), prop).toMatch(/^var\(--[\w-]+\)( solid CanvasText)?$/);
    }
    // A pinned column lies over content that scrolls, so it keeps its fill (the Projects timeline).
    expect(part).toMatch(/:is\(nav, aside, \.shrink-0\)\.bg-card[^{]*:not\([^{]*\.sticky[^{]*\{/);
    // An element that names its own glass edge keeps it.
    for (const rule of part.match(/^html[^{]*\.border\.border-border[^{]*\{/gm) ?? []) {
      expect(rule).toContain('[class*="glass:border-"]');
    }
    // A spinner names one side of its ring, and the tick circle rule took that side.
    expect(part).toMatch(/\.rounded-full\.border-2\.border-border:not\(\[class\*="border-t-"\]/);
  });

  it("keeps the edge rules off Metorite (task 7095, Vijay 29 Dec: Metorite keeps its look)", () => {
    const css = read(join(CP_SRC, "app/globals.css"));
    const part = edgesBlock(css).replace(/\/\*[\s\S]*?\*\//g, "");
    // `:where` adds no weight, so Aroh draws the same with and without it.
    const gate = /^html\[data-look="glass"\]:where\(\[data-brand="aroh"\]\) /;
    // Each selector of each list, at any depth of an at-rule.
    const open = (text: string) => leafRules(text).flatMap((r) => selectors(r.head)).filter((sel) => !gate.test(sel));
    expect(leafRules(part).length).toBeGreaterThan(10);
    expect(open(part)).toEqual([]);
    // The check itself sees a selector with no brand in each place where it can hide.
    const ok = 'html[data-look="glass"]:where([data-brand="aroh"]) .x';
    for (const bad of [`${ok}, html[data-look="glass"] main .y { a: b }`, `${ok},\nmain .y { a: b }`, "@media (hover: hover) { .y { a: b } }", `@layer components { ${ok} { a: b } .y { a: b } }`]) {
      expect(open(bad), bad).toHaveLength(1);
    }
    // A class of a page reads a token of the glass block. There each token is the value that Metorite had before.
    const glass = css.slice(css.indexOf("The jobs of a line (task 7095)"));
    const metorite: Record<string, string> = {
      "--surface-edge": "var(--border)",
      "--frame-line": "var(--border)",
      "--row-line": "color-mix(in oklab, var(--border) 60%, transparent)",
      "--page-panel": "var(--card)",
      "--page-panel-shadow": "var(--card-shadow)",
      "--page-solid": "var(--card)",
      "--peek-edge": "0 0 0 0 transparent",
      "--page-rail": "var(--card)",
      // The class `page-card` draws nothing on Metorite.
      "--page-card": "transparent",
      "--page-card-solid": "var(--background-grouped)",
      "--page-card-shadow": "0 0 0 0 transparent",
      "--page-card-radius": "0px",
      "--page-card-pad": "0px",
      "--page-card-gap": "0px",
      "--page-card-min": "auto",
    };
    const shared = CP.rest.replace(/\/\*[\s\S]*?\*\//g, "");
    for (const [t, v] of Object.entries(metorite)) {
      expect(glass.match(new RegExp(`\\n\\s*${t}: ([^;]+);`))?.[1], t).toBe(v);
      // Set one time outside the brand layer, so light mode and a later block do not change it.
      expect(shared.match(new RegExp(`(?<![\\w-])${t}:`, "g")), t).toHaveLength(1);
    }
    // The design refresh, which is off on Metorite, keeps its lines too.
    expect(CP.rest).toContain("--rf-track: color-mix(in srgb, var(--border) 45%, transparent);");
    expect(CP.rest).toContain("--rf-divider: color-mix(in srgb, var(--border) 70%, transparent);");
    expect(CP.rest).toContain("--rf-mail-line: var(--rf-divider);");
    for (const part of ["[data-rf-cal-day]", "[data-rf-crm-record-head]", "[data-rf-art-agent] > div"]) {
      const bodies = leafRules(shared).filter((r) => r.head.endsWith(part)).map((r) => r.body);
      expect(bodies.some((b) => /border(-left|-bottom)?-color: var\(--border\)/.test(b)), part).toBe(true);
    }
  });

  it("sets the depth of §6: a tone and a soft shadow, and no line round a card (decision 25)", () => {
    expect(dark["--aroh-shadow-card"]).toBe("inset 0 1px 0 rgb(241 245 242 / 0.06), 0 8px 24px -12px rgb(0 0 0 / 0.6)");
    expect(light["--aroh-shadow-card"]).toBe("0 1px 3px rgb(23 33 28 / 0.06), 0 12px 30px -12px rgb(23 33 28 / 0.18)");
    // No surface has a line. `transparent`, never `none`: forced colours draw it.
    expect(dark["--card-shadow"]).toBe("var(--aroh-shadow-card)");
    for (const t of ["--surface-edge", "--frame-line", "--row-line"]) expect(light[t], t).toBe("transparent");
    // The sidebar, the page and its rails are one ground.
    for (const t of ["--page-panel", "--page-rail", "--side-panel"]) expect(light[t], t).toBe("transparent");
    expect(light["--page-solid"]).toBe("var(--background)");
    for (const t of ["--card-shadow", "--aroh-shadow-card", "--glass-float-shadow", "--page-panel-shadow", "--side-panel-shadow"]) {
      for (const m of [dark, light]) expect(m[t], t).not.toMatch(/0 0 0 [\d.]+px|var\(--border\)/);
    }
    expect(light["--card-shadow"]).toBe(dark["--card-shadow"]);
    for (const t of ["--card-shadow", "--aroh-shadow-card", "--aroh-shadow-raised"]) {
      expect(light[t], t).not.toMatch(/--primary|--aroh-fresh|--ring/);
      expect(dark[t], t).not.toMatch(/--primary|--aroh-fresh|--ring/);
    }
    // A menu in dark mode: one tight shadow, and its hair of an edge comes from `--glass-edge`, not the wide glass shadows.
    expect(dark["--elevation"]).toBe("var(--aroh-shadow-raised)");
    expect(dark["--glass-shadow"]).toBe("var(--aroh-shadow-raised)");
    expect(dark["--glass-float-shadow"]).toBe("var(--aroh-shadow-raised)");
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
      for (const token of ["--secondary", "--muted", "--sidebar-accent"]) {
        const rgb = parseColor(t[token])!;
        expect([rgb.r, rgb.g, rgb.b].map((c) => Math.round(c * 255)), `${mode} ${token}`).toEqual(want);
      }
    }
  });
});

/** One number for a row of hex values, so the file holds no brand colour. */
function digest(text: string): number {
  let sum = 0;
  for (const ch of text) sum = (sum * 31 + ch.charCodeAt(0)) % 1_000_000_007;
  return sum;
}
/** The page, the card and the line of the operator console, dark then light. */
const CONSOLE_DIGEST = 58_470_458;
/** The digest of the twenty-four values of aroh_look.md §3.1 (test 6, "holds the values of the spec table"). */
const LOOK_DIGEST = 424_437_862;

describe("6b. the contrast of aroh_look.md §3.2", () => {
  const D = AROH_LOOK.dark;
  const L = AROH_LOOK.light;
  // Each row is a pair of the spec table and the ratio that the spec measured.
  const PAIRS: [string, string, string, number][] = [
    ["dark text on the page", D.text, D.background, 17.7],
    ["dark text on a card", D.text, D.surface, 14.8],
    ["dark text on a raised card", D.text, D.elevated, 13.6],
    ["dark second text on a card", D.textSecondary, D.surface, 7.4],
    ["dark second text on a raised card", D.textSecondary, D.elevated, 6.8],
    ["dark accent on a card", D.primary, D.surface, 8.6],
    ["dark ink on the accent", D.onPrimary, D.primary, 10.3],
    ["light text on the page", L.text, L.background, 14.9],
    ["light second text on a card", L.textSecondary, L.surface, 7.9],
    ["light second text on the page", L.textSecondary, L.background, 7.2],
    ["light second text on the sidebar", L.textSecondary, L.sidebar, 7.2],
    ["light active row on a card", L.activeInk, L.surface, 8.1],
    ["light accent on a card", L.primary, L.surface, 5.4],
    ["light accent on the page", L.primary, L.background, 4.8],
    ["light ink on the accent", L.onPrimary, L.primary, 5.4],
  ];

  it.each(PAIRS)("%s keeps the measured ratio and passes AA", (_name, fg, bg, measured) => {
    const r = ratio(fg, bg);
    expect(r).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    expect(Math.abs(r - measured)).toBeLessThan(0.06);
  });

  it("gives the edge of a control 3 : 1 on its ground (WCAG 1.4.11, §3.1), and reads it from one token", () => {
    const NON_TEXT = 3;
    for (const [m, grounds, measured] of [
      [L, [L.surface, L.background], [3.5, 3.2]],
      [D, [D.surface, D.elevated], [3.5, 3.3]],
    ] as const) {
      grounds.forEach((ground, i) => {
        const r = ratio(m.controlEdge, ground);
        expect(r, `${m.controlEdge} on ${ground}`).toBeGreaterThanOrEqual(NON_TEXT);
        expect(Math.abs(r - measured[i]), `${m.controlEdge} on ${ground}`).toBeLessThan(0.06);
      });
    }
    const dark = block(CP.layer, LOOK.dark);
    expect(dark["--input"]).toBe("var(--aroh-control-edge)");
    expect(block(CP.layer, LOOK.light)["--input"]).toBeUndefined();
  });

  it("operator console: a field takes the control edge, 3 : 1 on the page and on the panel", () => {
    // A console field has the page colour as its ground, and it sits on a panel.
    for (const m of [L, D]) {
      for (const ground of [m.background, m.surface]) {
        expect(ratio(m.controlEdge, ground), `${m.controlEdge} on ${ground}`).toBeGreaterThanOrEqual(3);
      }
    }
    // One rule, under the brand only. The focused field keeps the accent edge.
    expect(OC.layer).toContain(
      ':root[data-brand="aroh"] :is(input, select, textarea):not(:focus) {\n  border-color: var(--aroh-control-edge);\n}',
    );
    expect(OC.layer.match(/--aroh-control-edge/g)?.length).toBe(3);
  });

  it("holds no icon tile, and the open row is heavier (decision 21, task 7015)", () => {
    // The emerald glyph on a tile left with decision 10. `lib/iconPack.test.ts` holds the icon colours.
    expect(CP.layer).not.toMatch(/--aroh-tile|\.aroh-icon-tile/);
    expect(block(CP.layer, LOOK.dark)["--aroh-active-weight"]).toBe("600");
  });

  it("keeps the accent as text, and the second text, at AA on a tint of the accent and on each neutral fill", () => {
    // UI-INK-2 for the brand accent. A chip is `bg-primary/15 text-primary`,
    // and a row or a segment is a neutral fill over a surface. §3.2 measures
    // the plain surfaces only, and the accent of light mode failed here.
    const hex2 = (c: number) => Math.round(c * 255).toString(16).padStart(2, "0");
    const over = (top: string, alpha: number, base: string) => {
      const a = parseColor(top)!;
      const b = parseColor(base)!;
      const mix = (x: number, y: number) => x * alpha + y * (1 - alpha);
      return `#${hex2(mix(a.r, b.r))}${hex2(mix(a.g, b.g))}${hex2(mix(a.b, b.b))}`;
    };
    const darkTokens = block(CP.layer, LOOK.dark);
    const tokensOf = { dark: darkTokens, light: { ...darkTokens, ...block(CP.layer, LOOK.light) } };
    let measured = 0;
    for (const mode of ["dark", "light"] as const) {
      const m = AROH_LOOK[mode];
      const tokens = tokensOf[mode];
      const fallback = /^var\(--primary-text-on-(dark|light), (.+)\)$/.exec(tokens["--primary-text"])!;
      expect(fallback[1]).toBe(mode);
      const accentText = fallback[2] === "var(--primary)" ? m.primary : fallback[2];
      expect(parseColor(accentText), accentText).not.toBeNull();
      for (const base of [m.background, m.sidebar, m.surface, m.elevated]) {
        // The tint of a chip, up to 20 %.
        expect(ratio(accentText, over(m.primary, 0.2, base)), `${mode} accent text on its tint over ${base}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
        for (const t of ["--secondary", "--muted", "--segment", "--sidebar-accent"]) {
          const fill = /^rgb\((\d+) (\d+) (\d+) \/ ([\d.]+)\)$/.exec(tokens[t]);
          // A solid fill is a plain surface, and the test above measures those.
          if (!fill) continue;
          const ground = over(`rgb(${fill[1]} ${fill[2]} ${fill[3]})`, Number(fill[4]), base);
          expect(ratio(accentText, ground), `${mode} accent text on ${t} over ${base}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
          // The selected segment draws the first text. The other fills also carry the second text.
          const inks = t === "--segment" ? [m.text] : [m.text, m.textSecondary];
          for (const ink of inks) expect(ratio(ink, ground), `${mode} ${ink} on ${t} over ${base}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
          measured++;
        }
      }
    }
    expect(measured).toBeGreaterThan(20);
    // The accent as text is never lighter than the accent in light mode, and it stays a green of the look.
    const lightText = /, (#[0-9a-f]{6})\)$/.exec(tokensOf.light["--primary-text"])![1];
    expect(ratio(lightText, AROH_LOOK.light.surface)).toBeGreaterThan(ratio(AROH_LOOK.light.primary, AROH_LOOK.light.surface));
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

  it("rule 1 in the console: every rule that draws text on the accent reads the ink of the brand", () => {
    // `--on` is that ink. It takes `--on-accent` of the layer, and each theme of
    // Metorite has its own fallback. The parts and the pages have their own
    // stylesheets, so read them all.
    const inks = bare(OC.rest).match(/--on:\s*[^;]+;/g) ?? [];
    expect(inks.length).toBeGreaterThan(0);
    for (const ink of inks) expect(ink).toMatch(/^--on:\s*var\(--on-accent,/);
    const sheets = sourceFiles(OC_SRC).filter((f) => f.endsWith(".css"));
    expect(sheets.length).toBeGreaterThan(3);
    let drawn = 0;
    for (const f of sheets) {
      const css = bare(f === OC_CSS ? OC.rest : read(f));
      expect(css, f).not.toMatch(/--on-accent\s*:/);
      for (const { head, body } of leafRules(css)) {
        if (!/background:\s*var\(--accent\)/.test(body)) continue;
        const ink = /(?:^|[\s;])color:\s*([^;}]+)/.exec(body);
        if (!ink) continue;
        drawn += 1;
        expect(ink[1].trim(), `${f} ${head}`).toBe("var(--on)");
      }
    }
    expect(drawn).toBeGreaterThanOrEqual(2);
  });

  it("rule 2: the fresh accent of light mode fails as text, and nothing uses it as a text colour", () => {
    expect(ratio(AROH_LOOK.light.fresh, AROH_LOOK.light.surface)).toBeLessThan(3);
    // In the stylesheets: no colour property reads the token.
    for (const css of [CP_CSS, ...sourceFiles(OC_SRC).filter((f) => f.endsWith(".css"))].map(read)) {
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
  const layerRules = flatRules(CP.layer);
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

  it("makes the composer glow from the accent only, so it follows a member's accent", () => {
    for (const t of ["--glow-1", "--glow-2", "--glow-3", "--glow-4", "--glow-5"]) {
      expect(dark[t], t).toBe("var(--primary)");
      expect(lightOnly[t], t).toBeUndefined();
    }
  });

  it("puts the classes of the look in the components layer, below the Tailwind utilities", () => {
    // An unlayered rule wins over every utility. So `hidden`, `absolute` or
    // `rounded-none` beside a class of the look would do nothing.
    const top = topRules(rulesOf(CP.layer));
    expect(top.filter((r) => r.head === CLASS_LAYER)).toHaveLength(1);
    for (const r of top) {
      if (r.head === CLASS_LAYER || r.head.startsWith("@keyframes ")) continue;
      if (r.head === FORCED) {
        // The forced-colours block must win over a utility, so it has no layer.
        // It names a state and never a class of the look.
        expect(r.body).not.toMatch(/\.aroh-/);
        continue;
      }
      expect(r.head.startsWith("@"), r.head).toBe(false);
      expect(r.head, r.head).not.toMatch(/\.aroh-/);
    }
    const inside = topRules(top.find((r) => r.head === CLASS_LAYER)!.body);
    expect(inside.length).toBeGreaterThan(8);
    for (const r of inside) {
      if (r.head.startsWith("@")) continue;
      for (const sel of selectors(r.head)) expect(sel, sel).toMatch(/^html\[data-brand="aroh"\] \.aroh-[\w-]+(::(before|after)|:hover)?$/);
    }
    expect(bare(OC.layer)).not.toContain("@layer");
  });

  it("uses only system colours under forced colours, for focus, the active bar and each selected state (§6a)", () => {
    const top = topRules(rulesOf(CP.layer));
    const forced = top.filter((r) => r.head === FORCED);
    expect(forced).toHaveLength(1);
    const rules = topRules(forced[0].body);
    // Each body ends with a semicolon here, so the last declaration of a
    // rule is read too, with or without its own.
    const all = rules.map((r) => `${r.head}{${r.body.trim().replace(/;?$/, ";")}}`).join("\n");
    // The browser keeps its own text and ground, so no text can become
    // unreadable in a contrast theme. A fill on a container did that.
    expect(all).not.toContain("forced-color-adjust");
    expect(all).not.toMatch(/(^|[;{\s])color\s*:/);
    const decls = [...all.matchAll(/([\w-]+)\s*:\s*([^;{}]+);/g)].map((m) => [m[1], m[2].trim()]);
    expect(decls.length).toBeGreaterThan(5);
    for (const [prop, value] of decls) {
      if (prop === "outline-offset") expect(value).toMatch(/^-?2px$/);
      else if (prop === "outline") expect(value).toBe("2px solid Highlight");
      else {
        expect(["border-color", "background-color"], prop).toContain(prop);
        expect(value, prop).toMatch(/^(Highlight|HighlightText)$/);
      }
    }
    // A selected state is a ring, never a fill: only a checked input and the
    // bar of the active row take a background.
    for (const r of rules) {
      if (!/background-color/.test(r.body)) continue;
      expect(r.head, r.head).toMatch(/^html\[data-brand="aroh"\] (input:is\(:checked, :indeterminate\)(::after)?|\[aria-current="page"\]::before)$/);
    }
    const heads = rules.map((r) => r.head);
    // Each state of §6a keeps its rule: a state that loses it shows nothing.
    const ring = rules.find((r) => /outline-offset:\s*-2px/.test(r.body));
    for (const state of ['[aria-current="page"]', '[aria-current="true"]', '[aria-selected="true"]', '[aria-pressed="true"]', '[aria-checked="true"]']) {
      expect(ring?.head, state).toContain(state);
    }
    for (const head of ['[aria-current="page"]::before', "input:is(:checked, :indeterminate)", "input:is(:checked, :indeterminate)::after"]) {
      expect(heads, head).toContain(`html[data-brand="aroh"] ${head}`);
    }
    // The focus ring comes last and sits outside, so it shows on a selected element.
    expect(heads[heads.length - 1]).toBe('html[data-brand="aroh"] :focus-visible');
    expect(rules[rules.length - 1].body).toMatch(/outline-offset:\s*2px/);
    expect(all).not.toMatch(/#[0-9a-f]{3,8}\b|rgb|var\(/i);
  });

  it("keeps the text side of a card and of the banner free of the waves (§7.1)", () => {
    const start = (cls: string) => {
      const rules = layerRules.filter((r) => selectors(r.head).includes(`html[data-brand="aroh"] ${cls}::before`));
      const inset = rules.map((r) => /inset:\s*0 0 0 (\d+)%/.exec(r.body)?.[1]).filter(Boolean).pop();
      return Number(inset);
    };
    // The wave layer of a card starts at 60 % of its width, and the mask is clear at its left edge.
    expect(start(".aroh-card-wave")).toBeGreaterThanOrEqual(60);
    expect(start(".aroh-banner")).toBeGreaterThanOrEqual(30);
    expect(dark["--aroh-mask-waves"]).toMatch(/stop offset='0' stop-opacity='0'/);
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
    for (const c of [".aroh-banner", ".aroh-banner::before", ".aroh-card-glow", ".aroh-card-wave::before", ".aroh-sidebar-hill::after", ".aroh-card"]) {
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
      // §7.2: transform and opacity only. The line of a card brightens at once.
      for (const p of props) expect(["transform", "opacity"], p).toContain(p);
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
    expect(block(CP.layer, SHELL_HEAD)).toEqual({
      "--rf-ink-3": "var(--muted-foreground)",
      "--rf-divider": "var(--border)",
      "--rf-band": "color-mix(in srgb, var(--foreground) 4%, transparent)",
      "--rf-track": "color-mix(in srgb, var(--foreground) 4%, transparent)",
      "--rf-mail-line": "var(--row-line)",
      "--rf-field-line": "var(--aroh-border-strong)",
    });
    // The shell palette is the shared tokens (`html[data-refresh]`, outside the
    // layer). A remap of a shared token to the palette here would be a cycle.
    const generic = block(CP.rest, "html[data-refresh]");
    expect(generic["--rf-canvas"]).toBe("var(--background)");
    expect(generic["--rf-card"]).toBe("var(--card)");
    expect(generic["--rf-card-line"]).toBe("var(--surface-edge, var(--border))");
    expect(generic["--rf-sidebar"]).toBe("var(--sidebar-background)");
    for (const { head, body } of flatRules(CP.layer)) {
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

// Task 6205: any import path whose last part is ArohLockup, with either quote
// and an optional extension. `the lockup rule sees every spelling` fences it.
const IMPORTS_LOCKUP = /from\s+["'](?:[^"']*\/)?ArohLockup(?:\.tsx?)?["']/;

describe("the logo slot", () => {
  it("draws the mark only through ProductMark", () => {
    const hits = sourceFiles(CP_SRC)
      .filter((path) => !/\.test\.tsx?$/.test(path) && !path.endsWith("ProductMark.tsx") && !path.endsWith("ArohLockup.tsx"))
      .filter((path) => /from "(@\/components|\.)\/(MetoriteMark|ArohMark)"/.test(read(path)));
    expect(hits).toEqual([]);
  });

  it("draws the lockup only through OrgBrandLockup", () => {
    // AROH-10c (task 6047): ArohLockup imports the mark path, so the rule
    // above lets it through. This rule keeps its importers to two files.
    // Task 6142: the onboarding frame draws the product's own lockup in an
    // Aroh build. Sign-in and sign-up have no organization yet, so
    // OrgBrandLockup, which reads the organization's branding and name, does
    // not fit there. One frame serves both brands (AROH-11d, task 6222).
    const ALLOWED = ["OrgBrandLockup.tsx", "ArohLockup.tsx", "onboarding/OnboardingFrame.tsx"];
    const hits = sourceFiles(CP_SRC)
      .filter((path) => !/\.test\.tsx?$/.test(path) && !ALLOWED.some((f) => path.split("\\").join("/").endsWith(f)))
      .filter((path) => IMPORTS_LOCKUP.test(read(path)));
    expect(hits).toEqual([]);
  });

  it("the lockup rule sees every spelling of the import", () => {
    // Task 6205: the rule once read only `@/components/ArohLockup` and
    // `./ArohLockup`. A file one folder down could write `../ArohLockup` and
    // pass. Each spelling below must trip it, and the look-alikes must not.
    for (const src of [
      `import { ArohLockup } from "@/components/ArohLockup";`,
      `import { ArohLockup } from "./ArohLockup";`,
      `import { ArohLockup } from "../ArohLockup";`,
      `import { ArohLockup } from "../../components/ArohLockup";`,
      `import { ArohLockup } from '../ArohLockup';`,
      `import { ArohLockup } from "@/components/ArohLockup.tsx";`,
    ]) {
      expect(IMPORTS_LOCKUP.test(src), src).toBe(true);
    }
    for (const src of [
      `import OrgBrandLockup from "@/components/OrgBrandLockup";`,
      `import { ArohLockupPreview } from "./ArohLockupPreview";`,
      `import { ArohMark } from "@/components/ArohMark";`,
    ]) {
      expect(IMPORTS_LOCKUP.test(src), src).toBe(false);
    }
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
        "--accent", "--accent-soft", "--accent-line", "--accent-2", "--on-accent", "--aroh-fresh", "--aroh-control-edge", "--bg-glow",
        "--r-sm", "--r", "--r-lg", "--shadow-1", "--shadow-2", "--lift",
        // The glass look of the console (task 7053, operator_console_redesign.md §4.4 rule 6).
        "--depth", "--glass", "--glass-thick", "--glass-solid", "--glass-depth", "--thumb",
      ].sort(),
    );
    const dark = block(OC.layer, OC_LOOK.dark);
    for (const t of Object.keys(block(OC.layer, OC_LOOK.light))) expect(t in dark, t).toBe(true);
  });
});
