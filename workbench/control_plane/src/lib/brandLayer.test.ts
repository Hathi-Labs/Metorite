/**
 * AROH-3d (task 4568): the brand layer may change the accent, and only in its
 * two brand blocks. This is the R7 fence of that rule.
 *
 * 1. A brand colour appears only between the BRAND-LAYER markers of the two
 *    `globals.css` files: the control plane's and the operator console's.
 * 2. A `data-brand` selector appears only there too.
 * 3. The default brand renders no `data-brand`, so a Metorite page keeps its
 *    markup. Both layouts spread `brandAttributes()`.
 * 4. Each brand accent passes 4.5 : 1 as text on the page and on a card, in
 *    each mode, and its ink passes 4.5 : 1 on it.
 * 5. Only `ProductMark` imports `MetoriteMark` or `ArohMark`, so it stays the
 *    one logo slot.
 *
 * The test reads the brand values from the blocks. Its one literal brand
 * colours are MARK.hexes, the gradient stops of the Aroh mark. Rule 1 does not scan
 * this test file.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { BRAND_ATTRIBUTE, brandAttributes, brandFor } from "./brand";
import { AA_NORMAL_TEXT, contrast, parseColor } from "./theme/contrast";

const CP_SRC = fileURLToPath(new URL("..", import.meta.url));
const OC_SRC = fileURLToPath(new URL("../../../operator_console/src", import.meta.url));
const CP_CSS = join(CP_SRC, "app", "globals.css");
const OC_CSS = join(OC_SRC, "app", "globals.css");
const SELF = fileURLToPath(import.meta.url);

const START = "BRAND-LAYER-START";
const END = "BRAND-LAYER-END";

const read = (path: string) => readFileSync(path, "utf8");

/** The refresh frame block of the brand layer, head and body. */
const REFRESH_BLOCK_RE = /html\[data-brand="aroh"\]\.light \.rf-frame \{[^}]*\}/g;

/** The two refresh shell blocks of the layer (AROH-8 stage 8b): light and dark. */
const SHELL_HEADS = ['html[data-refresh][data-brand="aroh"].light', 'html[data-refresh][data-brand="aroh"]:not(.light)'];
// AROH-9c (task 5941): the type block sets the two font tokens and nothing else.
const TYPE_BLOCK_RE = /html\[data-brand="aroh"\]\[data-look="glass"\] \{[^}]*\}/g;
const SHELL_BLOCK_RE = /html\[data-refresh\]\[data-brand="aroh"\](?:\.light|:not\(\.light\)) \{[^}]*\}/g;

/** The two mode-tile preview blocks of the layer (THEME-1c, task 5164). */
const PREVIEW_HEADS = {
  light: 'html[data-refresh][data-brand="aroh"] [data-mode-preview="light"]',
  dark: 'html[data-refresh][data-brand="aroh"] [data-mode-preview="dark"]',
};
const PREVIEW_BLOCK_RE = /html\[data-refresh\]\[data-brand="aroh"\] \[data-mode-preview="(?:light|dark)"\] \{[^}]*\}/g;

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

/** Every source file of both apps, with the brand layers taken out. */
function scanned(): { path: string; text: string }[] {
  return [...sourceFiles(CP_SRC), ...sourceFiles(OC_SRC)]
    .filter((path) => path !== SELF)
    .map((path) => {
      const text = read(path);
      if (path === CP_CSS) return { path, text: CP.rest };
      if (path === OC_CSS) return { path, text: OC.rest };
      return { path, text };
    });
}

describe("the brand layer holds the brand colours", () => {
  it("finds brand colours in both blocks, so the scan is not empty", () => {
    expect(brandPatterns(CP.layer).length).toBeGreaterThan(0);
    expect(brandPatterns(OC.layer).length).toBeGreaterThan(0);
  });

  it("1. no brand colour appears outside the two brand blocks", () => {
    // The one exception: the Aroh mark draws in its own gradient (Forest,
    // Growth, Sky) in light mode and in white in dark mode. A logo keeps its
    // colours under every accent, so it cannot read a token. Only the nine
    // gradient stops, and only in the mark and its test, are exempt. They are
    // read from the master, so a stop that drifts from it fails here too.
    const MARK = {
      files: ["components/ArohMark.tsx", "components/arohMark.test.ts"],
      hexes: [...read(join(CP_SRC, "..", "..", "..", "brand", "aroh-logo.svg")).matchAll(/stop-color="(#[0-9a-fA-F]{6})"/g)].map((m) => m[1].toLowerCase()),
    };
    expect(MARK.hexes).toHaveLength(9);
    const hits: string[] = [];
    for (const { path, text } of scanned()) {
      const isMark = MARK.files.some((f) => path.replaceAll("\\", "/").endsWith(f));
      for (const p of PATTERNS) {
        const rest = isMark ? MARK.hexes.reduce((t, h) => t.replace(new RegExp(h, "gi"), ""), text) : text;
        if (p.test(rest)) hits.push(`${path}: ${p.source}`);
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

  it("sets only the accent tokens, outside the refresh frame block", () => {
    // AROH-8 (task 4947): the refresh frame block may set surface tokens too,
    // and only inside `.rf-frame`. The test below fences it.
    const accentLayer = CP.layer.replace(REFRESH_BLOCK_RE, "").replace(SHELL_BLOCK_RE, "").replace(PREVIEW_BLOCK_RE, "").replace(TYPE_BLOCK_RE, "");
    const cpTokens = new Set([...accentLayer.matchAll(/(--[\w-]+)\s*:/g)].map((m) => m[1]));
    expect([...cpTokens].sort()).toEqual(
      [
        "--primary", "--primary-fill", "--primary-foreground", "--primary-text", "--ring", "--sidebar-primary", "--sidebar-primary-foreground",
      ].sort(),
    );
    const ocTokens = new Set([...OC.layer.matchAll(/(--[\w-]+)\s*:/g)].map((m) => m[1]));
    expect([...ocTokens].sort()).toEqual(["--accent", "--accent-2", "--accent-line", "--accent-soft"].sort());
  });
});

describe("the type block (AROH-9c, task 5941)", () => {
  it("sets only the two font tokens, to the Aroh faces, inside the layer", () => {
    const blocks = CP.layer.match(TYPE_BLOCK_RE) ?? [];
    expect(blocks).toHaveLength(1);
    const tokens = block(CP.layer, 'html[data-brand="aroh"][data-look="glass"]');
    expect(Object.keys(tokens).sort()).toEqual(["--font-app", "--font-display"]);
    expect(tokens["--font-app"]).toContain("var(--font-dm-sans)");
    expect(tokens["--font-display"]).toContain("var(--font-source-serif)");
  });

  it("loads the faces in layout.tsx, without a preload, so Metorite never fetches them", () => {
    const layout = read(join(CP_SRC, "app", "layout.tsx"));
    expect(layout).toMatch(/Source_Serif_4\(\{[^}]*weight: \["300", "400", "600"\][^}]*preload: false/);
    expect(layout).toMatch(/DM_Sans\(\{[^}]*preload: false/);
  });
});

describe("the refresh frame block (AROH-8, task 4947)", () => {
  const head = 'html[data-brand="aroh"].light .rf-frame';
  const rf = block(CP.layer, head);

  it("is the one block of the layer that sets surface tokens, scoped to .rf-frame", () => {
    expect(CP.layer.match(REFRESH_BLOCK_RE)?.length).toBe(1);
    expect(Object.keys(rf).sort()).toEqual(
      [
        "--rf-paper", "--rf-surface", "--rf-ink", "--rf-ink-2", "--rf-line",
        "--background", "--card", "--foreground", "--card-foreground", "--muted-foreground", "--border",
      ].sort(),
    );
    // It never sets an accent token, so a member's accent still wins.
    for (const t of ["--primary", "--ring", "--primary-foreground"]) expect(rf[t]).toBeUndefined();
  });

  it("passes AA: ink and the second ink on the paper and the surface, the accent on the surface", () => {
    const light = block(read(CP_CSS), 'html[data-look="glass"][data-brand="aroh"].light');
    for (const bg of [rf["--rf-paper"], rf["--rf-surface"]]) {
      expect(contrast(rf["--rf-ink"], bg)!).toBeGreaterThanOrEqual(7);
      expect(contrast(rf["--rf-ink-2"], bg)!).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(contrast(light["--primary"], bg)!).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    }
  });
});

describe("the refresh shell blocks (AROH-8 stage 8b, task 4947)", () => {
  const PALETTE = [
    "--rf-canvas", "--rf-card", "--rf-card-line", "--rf-card-shadow", "--rf-ink", "--rf-ink-2", "--rf-ink-3",
    "--rf-leaf", "--rf-amber", "--rf-sidebar",
  ];
  const REMAP = [
    "--background", "--background-grouped", "--card", "--popover", "--border", "--foreground", "--card-foreground",
    "--muted-foreground", "--card-shadow", "--sidebar-background", "--sidebar-foreground", "--sidebar-accent",
    "--sidebar-accent-foreground", "--sidebar-border",
  ];

  it("has one light and one dark block, scoped to the flag mark", () => {
    expect(CP.layer.match(SHELL_BLOCK_RE)?.length).toBe(2);
  });

  it("sets the palette and remaps the shared surfaces, and never an accent token", () => {
    for (const head of SHELL_HEADS) {
      const b = block(CP.layer, head);
      expect(Object.keys(b).sort()).toEqual([...PALETTE, ...REMAP].sort());
      // The remap reads the palette, so no second colour is spelled twice.
      for (const t of ["--background", "--card", "--border", "--foreground", "--sidebar-background"]) {
        expect(b[t]).toMatch(/^var\(--rf-/);
      }
      for (const t of ["--primary", "--ring", "--primary-foreground", "--sidebar-primary"]) expect(b[t]).toBeUndefined();
    }
  });

  it("is never pure white as the canvas, and the text passes AA on the canvas, the card and the sidebar", () => {
    for (const head of SHELL_HEADS) {
      const b = block(CP.layer, head);
      expect(b["--rf-canvas"].toLowerCase()).not.toBe("#ffffff");
      for (const bg of [b["--rf-canvas"], b["--rf-card"], b["--rf-sidebar"]]) {
        expect(contrast(b["--rf-ink"], bg)!).toBeGreaterThanOrEqual(7);
        expect(contrast(b["--rf-ink-2"], bg)!).toBeGreaterThanOrEqual(7);
        expect(contrast(b["--rf-ink-3"], bg)!).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      }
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
  // Each preview value is the value that the real mode block resolves to.
  const SHELL_OF = { light: SHELL_HEADS[0], dark: SHELL_HEADS[1] };

  it("has one light and one dark block, in the layer, scoped to the flag mark", () => {
    expect(CP.layer.match(PREVIEW_BLOCK_RE)?.length).toBe(2);
  });

  it("sets only surface tokens, and never an accent token", () => {
    for (const mode of ["light", "dark"] as const) {
      expect(Object.keys(block(CP.layer, PREVIEW_HEADS[mode])).sort()).toEqual(TOKENS);
    }
  });

  it("paints the same canvas, card, line and inks as the real mode block", () => {
    for (const mode of ["light", "dark"] as const) {
      const p = block(CP.layer, PREVIEW_HEADS[mode]);
      const s = block(CP.layer, SHELL_OF[mode]);
      expect(p["--background"].toLowerCase()).toBe(s["--rf-canvas"].toLowerCase());
      expect(p["--card"].toLowerCase()).toBe(s["--rf-card"].toLowerCase());
      expect(p["--border"].toLowerCase()).toBe(s["--rf-card-line"].toLowerCase());
      expect(p["--foreground"].toLowerCase()).toBe(s["--rf-ink-2"].toLowerCase());
      expect(p["--muted-foreground"].toLowerCase()).toBe(s["--rf-ink-3"].toLowerCase());
    }
  });

  it("keeps the inks readable on the canvas and the card", () => {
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

  it("spreads brandAttributes() on <html> in both layouts", () => {
    for (const path of [join(CP_SRC, "app", "layout.tsx"), join(OC_SRC, "app", "layout.tsx")]) {
      const text = read(path);
      expect(text).toContain("{...brandAttributes()}");
      expect(text).not.toMatch(/data-brand=/);
    }
  });
});

describe("4. each brand accent passes AA", () => {
  const cpCss = read(CP_CSS);
  const ocCss = read(OC_CSS);
  const ratio = (fg: string, bg: string) => {
    const r = contrast(fg, bg);
    if (r === null) throw new Error(`cannot measure ${fg} on ${bg}`);
    return r;
  };

  it("control plane: accent text on the page and the card, and ink on the accent", () => {
    const modes = [
      { look: block(cpCss, 'html[data-look="glass"]'), brand: block(cpCss, 'html[data-look="glass"][data-brand="aroh"]') },
      {
        look: block(cpCss, 'html[data-look="glass"].light'),
        brand: block(cpCss, 'html[data-look="glass"][data-brand="aroh"].light'),
      },
    ];
    for (const { look, brand } of modes) {
      const accent = brand["--primary"];
      for (const bg of ["--background", "--background-grouped", "--card"]) {
        expect(ratio(accent, look[bg]), `${accent} on ${bg}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      }
      expect(ratio(brand["--primary-foreground"], accent)).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      // UI-INK: the brand's own pair already reads, so its fill is the accent.
      expect(brand["--primary-fill"]).toBe("var(--primary)");
      expect(brand["--sidebar-primary"]).toBe(accent);
      expect(brand["--ring"]).toBe(accent);
      expect(brand["--sidebar-primary-foreground"]).toBe(brand["--primary-foreground"]);
    }
  });

  it("operator console: accent text on the page and each panel", () => {
    const modes = [
      { theme: block(ocCss, ":root"), brand: block(ocCss, ':root[data-brand="aroh"]') },
      {
        theme: { ...block(ocCss, ":root"), ...block(ocCss, ':root[data-theme="light"]') },
        brand: block(ocCss, ':root[data-brand="aroh"][data-theme="light"]'),
      },
    ];
    for (const { theme, brand } of modes) {
      const accent = brand["--accent"];
      for (const bg of ["--bg", "--bg-subtle", "--panel", "--panel-2", "--panel-3"]) {
        expect(ratio(accent, theme[bg]), `${accent} on ${bg}`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      }
      // The soft and line tints are the accent at an alpha, never a new hue.
      const hue = parseColor(accent)!;
      for (const tint of ["--accent-soft", "--accent-line"]) {
        const rgb = parseColor(brand[tint])!;
        expect([rgb.r, rgb.g, rgb.b].map((c) => Math.round(c * 255))).toEqual(
          [hue.r, hue.g, hue.b].map((c) => Math.round(c * 255)),
        );
      }
      expect(brand["--accent-2"]).toBe(accent);
    }
  });
});
