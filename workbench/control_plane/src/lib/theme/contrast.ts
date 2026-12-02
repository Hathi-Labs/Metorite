/**
 * WCAG contrast maths for theme validation.
 *
 * A theme is a few dozen colours chosen by eye, and the failure mode is
 * specific: a pair that looks fine to the author is unreadable for someone
 * else, on a worse screen, in sunlight. Checking it is arithmetic, so there is
 * no reason for a theme to ship unchecked — see `contrast.test.ts`, which runs
 * every shipped theme through this.
 *
 * Supports the colour forms the manifests actually use. Anything else returns
 * `null` rather than a wrong number, so an unparseable colour shows up as
 * "not checked" instead of silently passing.
 */

export type Rgb = { r: number; g: number; b: number };

/** WCAG 2.1 AA thresholds. */
export const AA_NORMAL_TEXT = 4.5;
export const AA_LARGE_TEXT = 3;

function hslToRgb(h: number, s: number, l: number): Rgb {
  const sat = s / 100;
  const lig = l / 100;
  const a = sat * Math.min(lig, 1 - lig);
  const f = (n: number) => {
    const k = (n + h / 30) % 12;
    return lig - a * Math.max(-1, Math.min(k - 3, Math.min(9 - k, 1)));
  };
  return { r: f(0), g: f(8), b: f(4) };
}

/**
 * Parse a CSS colour into normalised 0–1 RGB, or `null` when the form is not
 * one this checker understands.
 */
export function parseColor(value: string): Rgb | null {
  const v = value.trim().toLowerCase();

  const hsl = v.match(
    /^hsla?\(\s*([\d.]+)(?:deg)?\s*[, ]\s*([\d.]+)%\s*[, ]\s*([\d.]+)%/,
  );
  if (hsl) return hslToRgb(Number(hsl[1]), Number(hsl[2]), Number(hsl[3]));

  const rgb = v.match(/^rgba?\(\s*([\d.]+)\s*[, ]\s*([\d.]+)\s*[, ]\s*([\d.]+)/);
  if (rgb) {
    return { r: Number(rgb[1]) / 255, g: Number(rgb[2]) / 255, b: Number(rgb[3]) / 255 };
  }

  const hex = v.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/);
  if (hex) {
    const h = hex[1].length === 3 ? [...hex[1]].map((c) => c + c).join("") : hex[1];
    return {
      r: parseInt(h.slice(0, 2), 16) / 255,
      g: parseInt(h.slice(2, 4), 16) / 255,
      b: parseInt(h.slice(4, 6), 16) / 255,
    };
  }

  return null;
}

/** Relative luminance, per WCAG 2.1. */
export function luminance({ r, g, b }: Rgb): number {
  const channel = (c: number) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

/** Contrast ratio between two colours, 1–21. Order does not matter. */
export function contrastRatio(a: Rgb, b: Rgb): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/**
 * Ratio between two CSS colour strings, or `null` if either cannot be parsed.
 */
export function contrast(fg: string, bg: string): number | null {
  const a = parseColor(fg);
  const b = parseColor(bg);
  if (!a || !b) return null;
  return contrastRatio(a, b);
}


/**
 * The darkest an accent may start and still be darkened to carry white ink.
 * Blues, violets, roses and mid greens sit under it. A lighter accent, such as
 * amber, yellow or a pale green, keeps its own colour and takes black ink.
 */
const DARKEN_MAX_LUMINANCE = 0.3;

/** White on a fill meets AA for normal text (4.5 : 1) at this luminance or less. */
const WHITE_MAX_LUMINANCE = 1.05 / 4.5 - 0.05;

export interface AccentFill {
  /** The background under the ink. The accent itself, or a darker shade of it. */
  fill: string;
  ink: "#ffffff" | "#000000";
}

function hex({ r, g, b }: Rgb): string {
  const part = (c: number) => Math.round(c * 255).toString(16).padStart(2, "0");
  return `#${part(r)}${part(g)}${part(b)}`;
}

/** `rgb` scaled toward black until white reads on it, rounded to 8 bits. */
function darkenForWhite(rgb: Rgb): string {
  for (let step = 1000; step >= 0; step -= 2) {
    const k = step / 1000;
    const shade = hex({ r: rgb.r * k, g: rgb.g * k, b: rgb.b * k });
    if (luminance(parseColor(shade)!) <= WHITE_MAX_LUMINANCE) return shade;
  }
  return "#000000";
}

/**
 * The fill and the ink of an arbitrary accent (UI-INK, task 4788).
 *
 * Owner, 2026-12-01: the text on the member's chat bubble is white, and the
 * contrast sets itself for each colour scheme. So the answer is a PAIR:
 *
 * 1. White already reads on the accent: the accent, with white ink.
 * 2. A mid or dark accent where white does not read: a darker shade of the
 *    same accent, with white ink.
 * 3. A light accent: the accent itself, with black ink.
 *
 * Each pair meets 4.5 : 1. The accent itself (`--primary`) stays as it is for
 * links, rings and borders: only the surface under the ink may darken.
 *
 * `null` for a colour that cannot be parsed (a named colour, an exotic space):
 * the theme's own pairing stays, which is right more often than a guess.
 */
export function accentFill(accent: string): AccentFill | null {
  const rgb = parseColor(accent);
  if (!rgb) return null;
  const l = luminance(rgb);
  if (l <= WHITE_MAX_LUMINANCE) return { fill: accent, ink: "#ffffff" };
  if (l <= DARKEN_MAX_LUMINANCE) return { fill: darkenForWhite(rgb), ink: "#ffffff" };
  return { fill: accent, ink: "#000000" };
}

/** The ink of {@link accentFill}, or "" for a colour that cannot be parsed. */
export function accentInk(accent: string): string {
  return accentFill(accent)?.ink ?? "";
}

/**
 * The accent as TEXT (UI-INK-2, task 4897).
 *
 * `--primary` is the member's accent, and `text-primary` draws it as a link, a
 * count or a label, on the page surface and on its own 15% tint. UI-INK fixed
 * the ink ON a fill. This fixes the accent AS ink: a navy accent on a dark
 * card read 1.07 : 1, amber on white 2.67 : 1.
 *
 * The answer is one text colour per colour mode. It is the accent itself when
 * that already reads, and else the accent mixed toward white (dark mode) or
 * black (light mode) until it clears 4.5 : 1 on the worst surface of the mode
 * AND on the tint of the fill at {@link TEXT_TINT_MAX} over that surface.
 *
 * The browser picks the mode, so the pair is written for both and CSS chooses
 * (`--primary-text`, globals.css). `null` for a colour that cannot be parsed.
 */
export type AccentText = { onDark: string; onLight: string };

/** The lightest dark surface and the darkest light surface a text sits on. */
export const TEXT_SURFACES = { dark: "#2c2c2e", light: "#ececf0" } as const;

/** The strongest tint of an accent that a pill or a chip lays under its text. */
export const TEXT_TINT_MAX = 0.2;

const mixRgb = (from: Rgb, to: Rgb, t: number): Rgb => ({
  r: from.r * (1 - t) + to.r * t,
  g: from.g * (1 - t) + to.g * t,
  b: from.b * (1 - t) + to.b * t,
});

export function accentText(accent: string): AccentText | null {
  const rgb = parseColor(accent);
  if (!rgb) return null;
  const fill = parseColor(accentFill(accent)?.fill ?? accent) ?? rgb;
  const pick = (surfaceHex: string, toward: Rgb): string => {
    const surface = parseColor(surfaceHex)!;
    const tint = mixRgb(surface, fill, TEXT_TINT_MAX);
    for (let step = 0; step <= 100; step += 1) {
      // Measure the colour as it is written: 8 bits a channel. A float mix can
      // pass at 4.50 and round to 4.4956.
      const text = step === 0 ? rgb : parseColor(hex(mixRgb(rgb, toward, step / 100)))!;
      if (contrastRatio(text, surface) >= AA_NORMAL_TEXT && contrastRatio(text, tint) >= AA_NORMAL_TEXT) {
        return step === 0 ? accent : hex(text);
      }
    }
    return hex(toward);
  };
  return {
    onDark: pick(TEXT_SURFACES.dark, { r: 1, g: 1, b: 1 }),
    onLight: pick(TEXT_SURFACES.light, { r: 0, g: 0, b: 0 }),
  };
}
