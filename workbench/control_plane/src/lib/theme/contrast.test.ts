import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
/**
 * Contrast gate — every theme, every mode.
 *
 * Themes are colours picked by eye, and the failure they invite is a pair that
 * reads fine to the author and not at all to someone on a dimmer screen. This
 * runs the arithmetic so a new theme cannot ship unreadable.
 *
 * The RapidTool exceptions
 * ------------------------
 * Seven pairs in the default theme were below AA, and one still is (the light
 * accent ink). H-174 and H-193 fixed the status tones. They were the app's ORIGINAL
 * colours, preserved token-for-token when the theming engine was built, and
 * fixing them means changing how the shipped product looks — a design decision
 * for whoever owns the brand, not a side effect of adding a test.
 *
 * So they are recorded below with their measured ratios and treated as a
 * ratchet: each may not get worse, and `every recorded shortfall is still a
 * shortfall` fails once one is fixed, which forces the entry to be deleted
 * rather than quietly outliving the problem. New themes get no such latitude.
 */

import { describe, expect, it } from "vitest";

import {
  AA_LARGE_TEXT,
  AA_NORMAL_TEXT,
  TEXT_SURFACES,
  TEXT_TINT_MAX,
  accentFill,
  accentInk,
  accentText,
  contrast,
  contrastRatio,
  luminance,
  parseColor,
} from "./contrast";
import { ACCENT_HUES, accentForHue } from "../statusAccent";
import { GLASS_CC_COLOURS } from "./glassTokens";
import { THEME } from "./themes";
import { CATEGORICAL_TOKENS, TERMINAL_INKS } from "./types";
import type { ColorTokens } from "./types";

type Pair = {
  fg: keyof ColorTokens;
  bg: keyof ColorTokens;
  min: number;
};

/**
 * The semantic hues a member reads as WORDS: `statusAccent.ts` draws its red,
 * amber, green, blue and violet text slots with these, and so do toasts,
 * banners, badges and the priority chip. The accent (`primary`) is not here,
 * because a member picks it.
 */
const STATUS_TEXT_TONES = ["destructive", "success", "warning", "info", "violet"] as const;

/** The tint behind a status chip: `bg-warning/10` on a card. */
const CHIP_TINT = 0.1;

/**
 * Token pairs that actually carry text or convey state.
 *
 * `min` is AA for body text (4.5) where the pair renders words, and the
 * large-text/UI threshold (3.0) where it renders a status dot, an icon or a
 * chart mark against a surface.
 */
const PAIRS: Pair[] = [
  { fg: "foreground", bg: "background", min: AA_NORMAL_TEXT },
  { fg: "cardForeground", bg: "card", min: AA_NORMAL_TEXT },
  { fg: "popoverForeground", bg: "popover", min: AA_NORMAL_TEXT },
  // The whole-name hover tip (`OverflowTip`) carries words.
  { fg: "tooltipForeground", bg: "tooltip", min: AA_NORMAL_TEXT },
  { fg: "mutedForeground", bg: "background", min: AA_NORMAL_TEXT },
  { fg: "mutedForeground", bg: "card", min: AA_NORMAL_TEXT },
  { fg: "primaryForeground", bg: "primary", min: AA_NORMAL_TEXT },
  { fg: "secondaryForeground", bg: "secondary", min: AA_NORMAL_TEXT },
  { fg: "accentForeground", bg: "accent", min: AA_NORMAL_TEXT },
  { fg: "destructiveForeground", bg: "destructive", min: AA_NORMAL_TEXT },
  { fg: "successForeground", bg: "success", min: AA_NORMAL_TEXT },
  { fg: "warningForeground", bg: "warning", min: AA_NORMAL_TEXT },
  // H-193: the two tones added for lanes also carry words on a solid fill.
  { fg: "infoForeground", bg: "info", min: AA_NORMAL_TEXT },
  { fg: "violetForeground", bg: "violet", min: AA_NORMAL_TEXT },
  // The accent, as a link or an active mark on a surface.
  { fg: "primary", bg: "background", min: AA_LARGE_TEXT },
  { fg: "primary", bg: "card", min: AA_LARGE_TEXT },
  // The status TEXT tones, at the BODY-TEXT threshold (H-174). Each one is
  // `text-warning`, `text-success` … on a page, a card or a muted panel — small
  // words, not only a dot. They were measured at 3.0 on the card alone, so the
  // light-mode `--warning` shipped at 1.57 : 1 as text with only a ratchet
  // entry to show for it. `STATUS_TEXT_TONES` below also measures each one on
  // its own 10% chip tint, which is what `statusAccent.ts` draws.
  ...STATUS_TEXT_TONES.flatMap((token) =>
    (["background", "card", "muted"] as const).map(
      (bg) => ({ fg: token, bg, min: AA_NORMAL_TEXT }) as Pair,
    ),
  ),
  // The categorical ramp, at the BODY-TEXT threshold rather than the 3.0 used
  // for dots and icons: a `--cat-*` slot's main job is `text-cat-3` on a
  // context chip, i.e. small words, and a chip is measured against both the
  // card it sits on and the page behind it (Fluent's light page is 95% grey,
  // a full stop darker than its white card, so the two are not the same test).
  ...CATEGORICAL_TOKENS.flatMap((token) => [
    { fg: token, bg: "card", min: AA_NORMAL_TEXT } as Pair,
    { fg: token, bg: "background", min: AA_NORMAL_TEXT } as Pair,
  ]),
];

const key = (themeId: string, mode: string, p: Pair) => `${themeId}/${mode}/${p.fg}-on-${p.bg}`;

/**
 * Pre-existing shortfalls in the original design, with the ratio measured when
 * the gate was added. Values may improve; they may not regress.
 *
 * Every entry here is a real readability problem for someone. Removing one
 * means picking a new colour — see the module comment.
 */
const KNOWN_SHORTFALLS: Record<string, number> = {
  "rapidtool/light/accentForeground-on-accent": 2.16,
  // No status tone has an entry, and none may get one. H-174 fixed `--warning`
  // and H-193 fixed the other four, with their `-foreground` inks. The test
  // "every status tone clears AA …" below refuses a new entry for any of them.
};

/** Float noise guard — ratios are compared to two decimal places. */
const EPSILON = 0.01;

type Measured = { id: string; ratio: number; min: number };

const measurements: Measured[] = [];
for (const mode of ["dark", "light"] as const) {
  for (const pair of PAIRS) {
    const fg = THEME.colors[mode][pair.fg];
    const bg = THEME.colors[mode][pair.bg];
    if (!fg || !bg) continue;
    const ratio = contrast(fg, bg);
    if (ratio === null) continue;
    measurements.push({ id: key(THEME.id, mode, pair), ratio, min: pair.min });
  }
  // A chip is the tone as text on the tone itself at 10% over the card. The
  // browser composites the tint in sRGB, so the maths does the same.
  for (const tone of STATUS_TEXT_TONES) {
    const fg = parseColor(THEME.colors[mode][tone] ?? "");
    const card = parseColor(THEME.colors[mode].card ?? "");
    if (!fg || !card) continue;
    const over = (f: number, b: number) => f * CHIP_TINT + b * (1 - CHIP_TINT);
    const tint = { r: over(fg.r, card.r), g: over(fg.g, card.g), b: over(fg.b, card.b) };
    measurements.push({
      id: `${THEME.id}/${mode}/${tone}-on-${tone}-chip`,
      ratio: contrastRatio(fg, tint),
      min: AA_NORMAL_TEXT,
    });
  }
}

/**
 * Each status chip draws a pair that this file measures (WS-53 CRM-C2 review).
 *
 * The gray chip drew `text-muted-foreground` on `bg-secondary`, a pair that no
 * row here measured, and it read 4.33 : 1 in light mode. So the rule is
 * structural: a chip is either a status tone on its own 10 % tint, which the
 * chip-tint loop above measures, or a pair that `PAIRS` lists at AA for text.
 */
describe("every status chip draws a measured pair", () => {
  const camel = (token: string) =>
    token.replace(/-([a-z])/g, (_, c: string) => c.toUpperCase()) as keyof ColorTokens;

  it.each([...ACCENT_HUES])("the %s chip", (hue) => {
    const chip = accentForHue(hue).chip;
    const bg = /(?:^|\s)bg-([a-z-]+)(?:\/(\d+))?(?=\s|$)/.exec(chip);
    const fg = /(?:^|\s)text-([a-z-]+)(?=\s|$)/.exec(chip);
    expect(bg, `${hue}.chip has no bg- class: ${chip}`).not.toBeNull();
    expect(fg, `${hue}.chip has no text- class: ${chip}`).not.toBeNull();
    const [, bgToken, alpha] = bg!;
    const fgToken = fg![1];

    const tint =
      alpha === String(CHIP_TINT * 100) &&
      bgToken === fgToken &&
      (STATUS_TEXT_TONES as readonly string[]).includes(fgToken);
    const listed = PAIRS.some(
      (p) =>
        p.fg === camel(fgToken) && p.bg === camel(bgToken) && p.min >= AA_NORMAL_TEXT,
    );
    expect(
      tint || (alpha === undefined && listed),
      `${hue}.chip draws \`${chip}\`, a pair this file does not measure at AA. ` +
        "Use a status tone on its 10% tint, or a fill with its own -foreground ink.",
    ).toBe(true);
  });
});

describe("contrast maths", () => {
  it("computes the reference ratios correctly", () => {
    // Black on white is the WCAG maximum; a colour against itself is 1.
    expect(contrast("#000000", "#ffffff")).toBeCloseTo(21, 1);
    expect(contrast("#ffffff", "#ffffff")).toBeCloseTo(1, 5);
    // hsl and hex forms of the same colour must agree.
    expect(contrast("hsl(0 0% 0%)", "#ffffff")).toBeCloseTo(21, 1);
  });

  it("returns null rather than a wrong number for colours it cannot parse", () => {
    // A silent 0 or 21 here would turn an unchecked colour into a pass.
    expect(parseColor("var(--primary)")).toBeNull();
    expect(contrast("color-mix(in srgb, red, blue)", "#fff")).toBeNull();
  });

  it("parses every colour form the manifest uses", () => {
    for (const mode of ["dark", "light"] as const) {
      for (const [token, value] of Object.entries(THEME.colors[mode])) {
        if (!value) continue;
        expect(parseColor(value as string), `${mode}/${token}`).not.toBeNull();
      }
    }
  });
});

describe("theme contrast", () => {
  it("checks a meaningful number of pairs", () => {
    // Guards against a refactor that silently stops measuring anything.
    // Was >100 across four themes; one theme in two modes measures ~80, so
    // the floor moved with the divisor rather than being quietly deleted.
    expect(measurements.length).toBeGreaterThan(60);
  });

  it.each(measurements.map((m) => [m.id, m] as const))(
    "%s meets WCAG AA",
    (_id, m) => {
      const allowance = KNOWN_SHORTFALLS[m.id];
      if (allowance !== undefined) {
        // Ratchet: a recorded shortfall may improve, never regress.
        expect(
          m.ratio,
          `${m.id} regressed below its recorded ${allowance}:1`,
        ).toBeGreaterThanOrEqual(allowance - EPSILON);
        return;
      }
      expect(
        m.ratio,
        `${m.id} is ${m.ratio.toFixed(2)}:1, below the required ${m.min}:1`,
      ).toBeGreaterThanOrEqual(m.min);
    },
  );

  it("every recorded shortfall is still a shortfall", () => {
    // Keeps the exception list honest: fix a colour and this fails until the
    // entry is deleted, so the list can never grant latitude nobody needs.
    const byId = new Map(measurements.map((m) => [m.id, m]));
    const nowPassing = Object.keys(KNOWN_SHORTFALLS).filter((id) => {
      const m = byId.get(id);
      return m && m.ratio >= m.min;
    });
    expect(
      nowPassing,
      "these now pass — delete them from KNOWN_SHORTFALLS",
    ).toEqual([]);
  });

  it("every recorded shortfall names a pair that is still measured", () => {
    // A renamed token would otherwise leave a dead entry excusing nothing.
    const ids = new Set(measurements.map((m) => m.id));
    const stale = Object.keys(KNOWN_SHORTFALLS).filter((id) => !ids.has(id));
    expect(stale, "these no longer correspond to a measured pair").toEqual([]);
  });

  it.each(STATUS_TEXT_TONES)(
    "every status tone clears AA as text and under its ink, in both modes, with no exception (%s — H-174, H-193)",
    (tone) => {
      // The light `--warning` was the dark-mode yellow, 1.57 : 1 as words on a
      // white card (H-174). The light `--success` was 1.99 (H-193). This names
      // each tone, so a ratchet entry cannot excuse any of them again.
      const asText = new RegExp(`/${tone}-on-`);
      const asInk = new RegExp(`/${tone}Foreground-on-${tone}$`);
      const text = measurements.filter((m) => asText.test(m.id));
      const ink = measurements.filter((m) => asInk.test(m.id));
      expect(text.length).toBe(2 * 4); // two modes × page, card, muted, chip
      expect(ink.length).toBe(2); // the -foreground ink on the solid fill
      expect(
        Object.keys(KNOWN_SHORTFALLS).filter((id) => asText.test(id) || asInk.test(id)),
        `KNOWN_SHORTFALLS may not excuse --${tone}`,
      ).toEqual([]);
      for (const m of [...text, ...ink]) {
        expect(m.ratio, `${m.id} is ${m.ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      }
    },
  );

  it.each(TERMINAL_INKS)(
    "terminal ink %s clears AA on the black shell block, which does not change with the mode",
    (ink) => {
      // The shell block in ThinkingContainer is black in BOTH modes. Its ink
      // was the mode-aware `text-cat-12` and `text-cat-8`, which went dark on
      // black in light mode (3.7 : 1, PR #514 review). The `--term-*` set has
      // one value for both modes, so one measurement covers both. themes.test
      // refuses a `.light` copy, which is what would make it flip again.
      const ratio = contrast(THEME.terminal[ink], THEME.terminal.bg);
      expect(ratio, `--term-${ink}`).not.toBeNull();
      expect(ratio!, `--term-${ink} on --term-bg is ${ratio!.toFixed(2)}:1`).toBeGreaterThanOrEqual(
        AA_NORMAL_TEXT,
      );
    },
  );

  it("confines the exception list to the original theme", () => {
    // Themes added after the gate went in have no excuse for shipping below AA.
    const offenders = Object.keys(KNOWN_SHORTFALLS).filter(
      (id) => !id.startsWith("rapidtool/"),
    );
    expect(offenders, "new themes must meet AA outright").toEqual([]);
  });
});

describe("accentInk and accentFill (UI-INK, task 4788)", () => {
  /**
   * The bug: an accent override replaced `--primary` but not the ink drawn on
   * it, so Graphite dark (primary near-white, therefore primary-foreground
   * near-black) rendered black-on-red for every primary-filled surface — the
   * sidebar logo mark, every primary button, every active pill.
   *
   * Task 4788 (owner, 2026-12-01): a mid blue drew BLACK text on the member's
   * chat bubble. The text must be white, and the contrast sets itself.
   */
  const PRESETS = [
    "hsl(206 100% 42%)", // Azure
    "hsl(258 60% 55%)",  // Violet
    "hsl(158 64% 38%)",  // Emerald
    "hsl(32 95% 48%)",   // Amber
    "hsl(347 77% 50%)",  // Rose
  ];
  const MORE = [
    "#0a84ff", "#0078d6", "#0068d6", "#104020", "#8fd694", "#ffcc00", "#ff2d55", "#777777",
    "#000000", "#ffffff",
  ];

  it("gives every accent a pair that reads at 4.5 : 1", () => {
    for (const accent of [...PRESETS, ...MORE]) {
      const pair = accentFill(accent)!;
      expect(pair, accent).not.toBeNull();
      expect(accentInk(accent)).toBe(pair.ink);
      expect(contrast(pair.ink, pair.fill)!, `${pair.ink} on ${pair.fill} (${accent})`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("draws white on a blue, and darkens the fill only when white needs it", () => {
    for (const blue of ["#0a84ff", "#007aff", "hsl(206 100% 42%)"]) {
      expect(accentFill(blue)!.ink, blue).toBe("#ffffff");
      expect(accentFill(blue)!.fill, blue).not.toBe(blue);
    }
    for (const deep of ["#0068d6", "#104020", "#000000", "hsl(258 60% 55%)"]) {
      expect(accentFill(deep), deep).toEqual({ fill: deep, ink: "#ffffff" });
    }
    // Rose is just past 4.5 or just under it: white either way.
    expect(accentInk("hsl(347 77% 50%)")).toBe("#ffffff");
  });

  it("keeps a light accent as it is, with black ink", () => {
    for (const light of ["#ffffff", "#ffcc00", "#8fd694", "hsl(32 95% 48%)"]) {
      expect(accentFill(light), light).toEqual({ fill: light, ink: "#000000" });
    }
  });

  it("darkens toward the same hue, and no further than white needs", () => {
    const { fill } = accentFill("#0a84ff")!;
    expect(fill).toBe("#0975e3");
    const was = parseColor("#0a84ff")!;
    const now = parseColor(fill)!;
    expect(Math.abs(now.g / now.b - was.g / was.b)).toBeLessThan(0.02);
    expect(contrast("#ffffff", fill)!).toBeLessThan(4.75);
  });

  it("never dims the ink of a filled primary control on hover", () => {
    // A filter or an opacity dims the ink with the fill. A tint (`bg-primary/90`)
    // lets the surface through. Only `hover:bg-primary-hover` keeps the pair.
    const solid = /(?<![\w/:[-])bg-primary(?![\w/-])/;
    const dims = /(?<![\w-])hover:(opacity-(?!100)\d+|brightness-\d+|bg-primary\/\d+)/;
    const src = join(__dirname, "../..");
    const found: string[] = [];
    for (const name of readdirSync(src, { recursive: true }) as string[]) {
      if (!/\.tsx?$/.test(name) || /\.test\./.test(name)) continue;
      const lines = readFileSync(join(src, name), "utf-8").split("\n");
      lines.forEach((line, i) => {
        if (!dims.test(line)) return;
        if (lines.slice(Math.max(0, i - 4), i + 5).some((near) => solid.test(near))) found.push(`${name}:${i + 1}`);
      });
    }
    // The one exception is the classic base of Button. The glass classes cancel it.
    expect(found.filter((hit) => !hit.startsWith("components/ui/Button.tsx:"))).toEqual([]);
    const button = readFileSync(join(src, "components/ui/Button.tsx"), "utf-8");
    expect(button).toContain("glass:not-disabled:hover:opacity-100 glass:not-disabled:hover:bg-primary-hover");
    expect(button).not.toContain("hover:brightness-");
  });

  it("never fills with the accent on hover under the page's text colour", () => {
    // `bg-accent` and `bg-primary` paint the fill that the accent INK reads on.
    // Page text on it can fall under 4.5 : 1. A neutral hover takes `bg-muted`.
    const accentHover = /[\w\]-]:bg-(primary|accent|sidebar-primary)(?![\w/-])/;
    const ink = /text-(primary-foreground|accent-foreground|white)/;
    const src = join(__dirname, "../..");
    const found: string[] = [];
    for (const name of readdirSync(src, { recursive: true }) as string[]) {
      if (!/\.tsx?$/.test(name) || /\.test\./.test(name)) continue;
      readFileSync(join(src, name), "utf-8").split("\n").forEach((line, i) => {
        if (/hover:bg-(primary|accent|sidebar-primary)(?![\w/-])/.test(line) && accentHover.test(line) && !ink.test(line)) {
          found.push(`${name}:${i + 1}`);
        }
      });
    }
    expect(found).toEqual([]);
  });

  it("draws text on a filled accent in the accent ink, at full strength", () => {
    // `text-white` fails on a light accent. A dimmed count fails on a blue one.
    // The window reads the filled element and the lines of its children. A dim
    // class behind a condition (`on ? "ml-1" : "ml-1 opacity-70"`) passes.
    // It does not read a `Button` that is primary by default.
    const solid = /(?<![\w/:[-])bg-(primary|accent)(?![\w/-])/;
    const white = /(?<![\w:-])text-white(?![\w/-])/;
    const dim = /(?<![\w:-])(opacity-(?!0\b|100\b)\d+|text-(primary-foreground|accent-foreground)\/\d+)/;
    const src = join(__dirname, "../..");
    const found: string[] = [];
    for (const name of readdirSync(src, { recursive: true }) as string[]) {
      if (!name.endsWith(".tsx") || /\.test\./.test(name)) continue;
      const lines = readFileSync(join(src, name), "utf-8").split("\n");
      lines.forEach((line, i) => {
        // A chip of the ink colour with an alpha moves the fill toward the ink.
        if (/bg-(primary|accent)-foreground\/\d+/.test(line)) found.push(`${name}:${i + 1} ink chip`);
        // A `Button` that turns `primary` on a condition is a filled accent too.
        const button = /variant=\{[^}]*"primary"/.test(line);
        if (!button) {
          if (!solid.test(line)) return;
          if (white.test(line)) found.push(`${name}:${i + 1} text-white`);
          if (!/text-(primary|accent)-foreground/.test(line)) return;
        }
        // A `Button` holds its label further below its `variant` line.
        for (let k = i; k < Math.min(lines.length, i + (button ? 24 : 14)); k++) {
          if (dim.test(lines[k]) && !/\? (undefined|"[^"]*") : "[^"]*opacity-/.test(lines[k])) {
            found.push(`${name}:${k + 1} dimmed`);
          }
        }
      });
    }
    expect(found).toEqual([]);
  });

  it("matches the glass dark default of globals.css", () => {
    const css = readFileSync(join(__dirname, "../../app/globals.css"), "utf-8");
    const dark = css.slice(css.indexOf('html[data-look="glass"] {\n  /* SF Pro'));
    expect(dark.slice(0, dark.indexOf("\n}"))).toContain(`--primary-fill: ${accentFill("#0a84ff")!.fill};`);
    for (const ns of ["primary", "accent", "sidebar-primary"]) {
      expect(css).toContain(`--background-color-${ns}: var(--primary-fill, var(--${ns}));`);
    }
  });

  it("returns empty for a colour it cannot parse, keeping the theme's pairing", () => {
    // Guessing would be worse than deferring: the theme's own primary/ink pair
    // is at least a pair somebody chose.
    expect(accentInk("rebeccapurple")).toBe("");
    expect(accentInk("not-a-colour")).toBe("");
  });
});

describe("accentText: the accent as text (UI-INK-2, task 4897)", () => {
  // The accents of the owner's reports and of the e2e specs, plus the two that failed worst.
  const ACCENTS_UNDER_TEST = [
    "hsl(198 89% 50%)",
    "hsl(206 100% 42%)",
    "hsl(258 60% 55%)",
    "hsl(158 64% 38%)",
    "hsl(32 95% 48%)",
    "hsl(347 77% 50%)",
    "#0a84ff",
    "#ffcc00",
    "#14213d",
    "#ffffff",
    "#000000",
  ];

  const tintOver = (fillHex: string, surfaceHex: string) => {
    const f = parseColor(fillHex)!;
    const s = parseColor(surfaceHex)!;
    const over = (a: number, b: number) => a * TEXT_TINT_MAX + b * (1 - TEXT_TINT_MAX);
    return { r: over(f.r, s.r), g: over(f.g, s.g), b: over(f.b, s.b) };
  };

  for (const accent of ACCENTS_UNDER_TEST) {
    it(`${accent} reads as text on both modes, bare and on its tint`, () => {
      const text = accentText(accent)!;
      const fill = accentFill(accent)?.fill ?? accent;
      for (const [mode, ink] of [["dark", text.onDark], ["light", text.onLight]] as const) {
        const surface = TEXT_SURFACES[mode];
        const inkRgb = parseColor(ink)!;
        expect(contrastRatio(inkRgb, parseColor(surface)!), `${mode} bare`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
        expect(contrastRatio(inkRgb, tintOver(fill, surface)), `${mode} tint`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      }
    });
  }

  it("keeps an accent that already reads, byte for byte", () => {
    expect(accentText("#ffffff")!.onDark).toBe("#ffffff");
    expect(accentText("#000000")!.onLight).toBe("#000000");
  });

  it("moves a navy accent toward white on dark and keeps it dark on light", () => {
    const text = accentText("#14213d")!;
    expect(luminance(parseColor(text.onDark)!)).toBeGreaterThan(luminance(parseColor("#14213d")!));
    expect(text.onLight).toBe("#14213d");
  });

  it("moves a light accent toward black on light", () => {
    const text = accentText("#ffcc00")!;
    expect(luminance(parseColor(text.onLight)!)).toBeLessThan(luminance(parseColor("#ffcc00")!));
    expect(text.onDark).toBe("#ffcc00");
  });

  it("returns null for a colour it cannot parse", () => {
    expect(accentText("color-mix(in srgb, red, blue)")).toBeNull();
  });

  it("the glass defaults of globals.css are accentText of the glass blue, and text-primary reads them", () => {
    const css = readFileSync(join(__dirname, "../../app/globals.css"), "utf-8");
    expect(css).toContain(`--primary-text: var(--primary-text-on-dark, ${accentText(GLASS_CC_COLOURS.dark["--cc-primary"]!)!.onDark});`);
    expect(css).toContain(`--primary-text: var(--primary-text-on-light, ${accentText(GLASS_CC_COLOURS.light["--cc-primary"]!)!.onLight});`);
    expect(css).toContain("--text-color-primary: var(--primary-text, var(--primary));");
  });
});

describe("the glass sandbox pairs read (UI-INK-2, task 4897)", () => {
  // The agent UI sandbox draws `--cc-primary` as a fill under `--cc-primary-fg`.
  for (const mode of ["dark", "light"] as const) {
    it(`glass ${mode}: the sandbox primary ink reads on the sandbox primary fill`, () => {
      const tokens = GLASS_CC_COLOURS[mode];
      const ratio = contrast(tokens["--cc-primary-fg"]!, tokens["--cc-primary"]!)!;
      expect(ratio).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    });
  }
});
