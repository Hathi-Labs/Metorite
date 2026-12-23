/**
 * The colours of the map part (STU-MAPS 11c, CRX §18 rules 3 and 5).
 *
 * WebGL paints concrete values, so the part resolves each token to a hex value when it draws, and
 * again when the mode, the density or the accent changes. No colour is written here: each value
 * comes from a token of the host (`host.ts` for a page, the kit of MAPS-1a for a frame), and the
 * ramps mix two tokens.
 *
 * - A cluster and a region use ONE colour family, from the accent (`--primary`). The ramp gets
 *   darker as the count grows. It never uses green, amber or red, because those colours mean a
 *   status (CRX rule 3). A member accent in one of those hues falls back to `--info`.
 * - A point with `colorBy` takes a status token (`statusAccent.ts`) or a categorical slot
 *   (`categorical.ts`, `hashSlot`). A caller names a key, never a colour.
 */
import { hashSlot, rankSlot } from "@/lib/categorical";
import { resolveHue, type AccentHue } from "@/lib/statusAccent";

import type { MapColorBy, MapMarker, MapMode, MapToken, MapTokens } from "./types";

export interface Rgb {
  r: number;
  g: number;
  b: number;
  a: number;
}

const FUNCTIONAL = /^(rgb|hsl)a?\s*\(\s*([^)]*)\)$/i;

/** Parse a hex, an rgb or an hsl colour, in the comma or the space syntax. Else `null`. */
export function parseColor(css: string): Rgb | null {
  const s = css.trim().toLowerCase();
  const hex = /^#([0-9a-f]{3,8})$/.exec(s);
  if (hex) {
    const h = hex[1];
    if (h.length === 3 || h.length === 4) {
      const [r, g, b, a] = [...h].map((c) => parseInt(c + c, 16));
      return { r, g, b, a: h.length === 4 ? a / 255 : 1 };
    }
    if (h.length === 6 || h.length === 8) {
      const n = (i: number) => parseInt(h.slice(i, i + 2), 16);
      return { r: n(0), g: n(2), b: n(4), a: h.length === 8 ? n(6) / 255 : 1 };
    }
    return null;
  }
  const fn = FUNCTIONAL.exec(s);
  if (!fn) return null;
  const parts = fn[2].split(/[\s,/]+/).filter(Boolean);
  if (parts.length < 3) return null;
  const alpha = parts[3] === undefined ? 1 : parts[3].endsWith("%") ? parseFloat(parts[3]) / 100 : parseFloat(parts[3]);
  if (fn[1] === "rgb") {
    const ch = (p: string) => (p.endsWith("%") ? (parseFloat(p) / 100) * 255 : parseFloat(p));
    const [r, g, b] = parts.slice(0, 3).map(ch);
    return [r, g, b, alpha].every(Number.isFinite) ? { r, g, b, a: alpha } : null;
  }
  const h = (((parseFloat(parts[0]) % 360) + 360) % 360) / 360;
  const sat = parseFloat(parts[1]) / 100;
  const light = parseFloat(parts[2]) / 100;
  if (![h, sat, light, alpha].every(Number.isFinite)) return null;
  const q = light < 0.5 ? light * (1 + sat) : light + sat - light * sat;
  const p = 2 * light - q;
  const t = (x: number) => {
    const v = x < 0 ? x + 1 : x > 1 ? x - 1 : x;
    if (v < 1 / 6) return p + (q - p) * 6 * v;
    if (v < 1 / 2) return q;
    if (v < 2 / 3) return p + (q - p) * (2 / 3 - v) * 6;
    return p;
  };
  return { r: t(h + 1 / 3) * 255, g: t(h) * 255, b: t(h - 1 / 3) * 255, a: alpha };
}

/** A resolver for a colour that `parseColor` cannot read (`oklch`, `color-mix`). Browser only. */
export type ColorResolver = (css: string) => Rgb | null;

/** The browser resolves any CSS colour: draw one pixel and read it back. */
export function canvasResolver(): ColorResolver | undefined {
  if (typeof document === "undefined") return undefined;
  const canvas = document.createElement("canvas");
  canvas.width = 1;
  canvas.height = 1;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return undefined;
  return (css: string) => {
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillStyle = css;
    ctx.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
    return a === 0 ? null : { r, g, b, a: a / 255 };
  };
}

const hex2 = (v: number) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0");

/** `#rrggbb`. The alpha goes into an opacity property of the layer, not into the colour. */
export function toHex(c: Rgb): string {
  return `#${hex2(c.r)}${hex2(c.g)}${hex2(c.b)}`;
}

/** Mix `a` toward `b` by `t` (0 is `a`, 1 is `b`). */
export function mix(a: Rgb, b: Rgb, t: number): Rgb {
  return { r: a.r + (b.r - a.r) * t, g: a.g + (b.g - a.g) * t, b: a.b + (b.b - a.b) * t, a: 1 };
}

/** The relative luminance of WCAG. */
export function luminance(c: Rgb): number {
  const lin = (v: number) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b);
}

export function contrast(a: Rgb, b: Rgb): number {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

/** The hue in degrees, or `null` for a gray. */
export function hueOf(c: Rgb): number | null {
  const [r, g, b] = [c.r / 255, c.g / 255, c.b / 255];
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const d = max - min;
  if (d < 0.04) return null;
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return (h * 60 + 360) % 360;
}

/** True for a hue that a status owns: red, orange, amber, yellow or green (CRX rule 3). */
export function isStatusHue(c: Rgb): boolean {
  const h = hueOf(c);
  return h !== null && (h < 165 || h >= 340);
}

/** The token of each hue of `statusAccent.ts`. */
export const HUE_TOKENS: Record<AccentHue, MapToken> = {
  gray: "muted-foreground",
  red: "destructive",
  amber: "warning",
  green: "success",
  blue: "info",
  violet: "violet",
};

export interface MapPalette {
  mode: MapMode;
  /** The family of the clusters and the regions. */
  family: string;
  /** Four steps, light to dark, for 1, 10, 40 and 120 points or more. */
  ramp: string[];
  /** The text of a count on each step of `ramp`. */
  rampInk: string[];
  /** Five steps, light to dark, for the regions. */
  regionRamp: string[];
  /** The 1 px edge of a filled region in light mode (MAPS-1b-polish-2). `null` in dark mode, which needs none. */
  regionEdge: string | null;
  /** The edge of a point and a cluster: the card. */
  halo: string;
  /** The highlight ring. */
  ring: string;
  /** The India outline. */
  outline: string;
  /** The lines between the states. */
  stateLine: string;
  /** A route line. */
  route: string;
  /** A point with no `colorBy`. */
  point: string;
  /** The hex value of one token. */
  token: (name: MapToken) => string;
}

/** The colours of the part, from the tokens of the host. */
export function mapPalette(read: MapTokens, resolve?: ColorResolver): MapPalette {
  const cache = new Map<MapToken, Rgb>();
  const tokenRgb = (name: MapToken): Rgb => {
    const hit = cache.get(name);
    if (hit) return hit;
    const css = read(name);
    const c = parseColor(css) ?? resolve?.(css) ?? parseColor(read("foreground")) ?? { r: 128, g: 128, b: 128, a: 1 };
    cache.set(name, c);
    return c;
  };
  const bg = tokenRgb("background");
  const fg = tokenRgb("foreground");
  const mode: MapMode = luminance(bg) < 0.4 ? "dark" : "light";
  const [darkInk, lightInk] = luminance(bg) < luminance(fg) ? [bg, fg] : [fg, bg];
  const accent = tokenRgb("primary");
  const family = isStatusHue(accent) ? tokenRgb("info") : accent;
  const tint = (t: number) => mix(family, lightInk, t);
  const shade = (t: number) => mix(family, darkInk, t);
  const rampRgb = [tint(0.72), tint(0.42), family, shade(0.38)];
  const ink = (c: Rgb) => toHex(contrast(c, darkInk) >= contrast(c, lightInk) ? darkInk : lightInk);
  return {
    mode,
    family: toHex(family),
    ramp: rampRgb.map(toHex),
    rampInk: rampRgb.map(ink),
    // Light mode starts darker (task 6429): tint(0.82) was 1.16:1 against the land, and the weakest
    // step now keeps a visible fill. Dark mode keeps its values (13:1 against the land).
    regionRamp: (mode === "light"
      ? [tint(0.55), tint(0.42), tint(0.28), family, shade(0.38)]
      : [tint(0.82), tint(0.6), tint(0.32), family, shade(0.38)]
    ).map(toHex),
    regionEdge: mode === "light" ? toHex(shade(0.3)) : null,
    halo: toHex(tokenRgb("card")),
    ring: toHex(fg),
    outline: toHex(tokenRgb("muted-foreground")),
    stateLine: toHex(tokenRgb("muted-foreground")),
    route: toHex(family),
    point: toHex(family),
    token: (name) => toHex(tokenRgb(name)),
  };
}

/** The colour of one point, from `colorBy`. A value that is missing takes the plain point colour. */
export function pointColor(marker: MapMarker, colorBy: MapColorBy | undefined, palette: MapPalette): string {
  if (!colorBy) return palette.point;
  let raw = marker.props?.[colorBy.key];
  // A point with no rank paints as before ranks: the hash of its value.
  if (colorBy.scale === "rank" && colorBy.fallback && (raw === undefined || raw === null || String(raw).trim() === "")) {
    const value = marker.props?.[colorBy.fallback];
    if (value !== undefined && value !== null && String(value).trim() !== "") {
      return palette.token(`cat-${hashSlot(String(value)) + 1}` as MapToken);
    }
  }
  if (raw === undefined || raw === null || String(raw).trim() === "") return palette.token("muted-foreground");
  const value = String(raw);
  if (colorBy.scale === "status") return palette.token(HUE_TOKENS[resolveHue({ color: value, stageType: value, name: value })]);
  if (colorBy.scale === "rank") {
    const slot = rankSlot(Number(value));
    return palette.token(slot === null ? "muted-foreground" : (`cat-${slot + 1}` as MapToken));
  }
  return palette.token(`cat-${hashSlot(value) + 1}` as MapToken);
}
