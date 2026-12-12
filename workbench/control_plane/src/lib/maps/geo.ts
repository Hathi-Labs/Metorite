/**
 * The pure geometry of the map part (STU-MAPS 11c): the line codec, the valid points, the view.
 */
import type { MapBounds, MapMarker, MapRoute, MapViewState } from "./types";

/** An encoded polyline (precision 5, the format of most routers) to `[lng, lat]` pairs. */
export function decodeLine(line: string): [number, number][] {
  const out: [number, number][] = [];
  let i = 0;
  let lat = 0;
  let lng = 0;
  const next = (): number | null => {
    let shift = 0;
    let result = 0;
    for (;;) {
      if (i >= line.length) return null;
      const b = line.charCodeAt(i++) - 63;
      if (b < 0 || b > 63) return null;
      result |= (b & 0x1f) << shift;
      shift += 5;
      if (b < 0x20) break;
      if (shift > 30) return null;
    }
    return result & 1 ? ~(result >> 1) : result >> 1;
  };
  while (i < line.length) {
    const dLat = next();
    const dLng = next();
    if (dLat === null || dLng === null) break;
    lat += dLat;
    lng += dLng;
    out.push([lng / 1e5, lat / 1e5]);
  }
  return out;
}

/** `[lng, lat]` pairs to an encoded polyline (precision 5). The inverse of `decodeLine`. */
export function encodeLine(points: [number, number][]): string {
  let out = "";
  let lastLat = 0;
  let lastLng = 0;
  const put = (v: number) => {
    let n = v < 0 ? ~(v << 1) : v << 1;
    while (n >= 0x20) {
      out += String.fromCharCode((0x20 | (n & 0x1f)) + 63);
      n >>= 5;
    }
    out += String.fromCharCode(n + 63);
  };
  for (const [lng, lat] of points) {
    const la = Math.round(lat * 1e5);
    const lo = Math.round(lng * 1e5);
    put(la - lastLat);
    put(lo - lastLng);
    lastLat = la;
    lastLng = lo;
  }
  return out;
}

/** The points of a route, from either form. */
export function routePoints(route: MapRoute): [number, number][] {
  return typeof route.line === "string" ? decodeLine(route.line) : route.line.filter(validPair);
}

function validPair(p: [number, number]): boolean {
  return Array.isArray(p) && validPoint(p[1], p[0]);
}

export function validPoint(lat: unknown, lng: unknown): boolean {
  return (
    typeof lat === "number" && typeof lng === "number" && Number.isFinite(lat) && Number.isFinite(lng) &&
    lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180
  );
}

/** At most this many markers draw as points with no clusters. */
export const MAX_POINTS = 2000;
/** At most this many markers draw with clusters. Past it, CRX 11d sends bubbles from the server. */
export const MAX_CLUSTERED = 20000;

export interface MarkerSplit {
  drawn: MapMarker[];
  /** The ids of the markers with no valid point. */
  invalid: string[];
  /** How many valid markers are past the cap. */
  over: number;
}

/** The markers that draw. A marker out of range draws no point, and the cap holds. */
export function splitMarkers(markers: readonly MapMarker[], clustered: boolean): MarkerSplit {
  const cap = clustered ? MAX_CLUSTERED : MAX_POINTS;
  const drawn: MapMarker[] = [];
  const invalid: string[] = [];
  let over = 0;
  for (const m of markers) {
    if (!validPoint(m.lat, m.lng)) invalid.push(m.id);
    else if (drawn.length < cap) drawn.push(m);
    else over++;
  }
  return { drawn, invalid, over };
}

/** The one log line of a split that dropped markers, or `null`. */
export function splitNote(split: MarkerSplit): string | null {
  const parts: string[] = [];
  if (split.invalid.length) {
    const ids = split.invalid.slice(0, 5).join(", ");
    parts.push(`${split.invalid.length} with no valid point (${ids}${split.invalid.length > 5 ? ", …" : ""})`);
  }
  if (split.over) parts.push(`${split.over} past the cap`);
  return parts.length ? `MapView: ${parts.join(" and ")} did not draw` : null;
}

/** The box around a set of `[lng, lat]` points, or `null` for none. */
export function boundsOf(points: readonly [number, number][]): MapBounds | null {
  if (points.length === 0) return null;
  let [w, s, e, n] = [180, 90, -180, -90];
  for (const [lng, lat] of points) {
    w = Math.min(w, lng);
    e = Math.max(e, lng);
    s = Math.min(s, lat);
    n = Math.max(n, lat);
  }
  return [w, s, e, n];
}

/** The default view: India, as the approved look opens. */
export const INDIA_VIEW: MapViewState = { lat: 21.5, lng: 78.9, zoom: 3.7 };

export const MIN_HEIGHT = 160;
export const MAX_HEIGHT = 960;
export const DEFAULT_HEIGHT = 360;

export function clampHeight(height: number | undefined): number {
  if (height === undefined || !Number.isFinite(height)) return DEFAULT_HEIGHT;
  return Math.round(Math.max(MIN_HEIGHT, Math.min(MAX_HEIGHT, height)));
}

/** True when two views differ by more than a rounding step. */
export function viewMoved(a: MapViewState, b: MapViewState): boolean {
  return Math.abs(a.lat - b.lat) > 1e-6 || Math.abs(a.lng - b.lng) > 1e-6 || Math.abs(a.zoom - b.zoom) > 1e-4;
}

export interface CardPlace {
  /** The top left corner of the card, in the px of the map box. */
  left: number;
  top: number;
  /** True when the card sits below its point. */
  below: boolean;
  /** The most height that the card may take. A taller card scrolls inside it. */
  maxHeight: number;
}

/**
 * Where the card of a clicked point goes, so the map box never cuts it. The card sits above its
 * point. Near the top edge it goes below, and it never passes a side edge. A card taller than the
 * box gets the height of the box less the margins, and it scrolls: its title, its close button and
 * its acts stay in reach in a map of 160 px too.
 */
export function placeCard(
  point: { x: number; y: number },
  card: { width: number; height: number },
  box: { width: number; height: number },
  gap = 16,
  margin = 8,
): CardPlace {
  const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));
  const maxHeight = Math.max(0, box.height - 2 * margin);
  const height = Math.min(card.height, maxHeight);
  const left = clamp(point.x - card.width / 2, margin, Math.max(margin, box.width - card.width - margin));
  const aboveTop = point.y - gap - height;
  const belowTop = point.y + gap;
  const aboveFits = aboveTop >= margin;
  const belowFits = belowTop + height <= box.height - margin;
  const below = !aboveFits && (belowFits || box.height - point.y > point.y);
  const top = clamp(below ? belowTop : aboveTop, margin, Math.max(margin, box.height - height - margin));
  return { left, top, below, maxHeight };
}

/**
 * The rule of a controlled view: is a new `view` prop a command of the page, or an echo of a move
 * that the map reported through `onViewChange`?
 *
 * - A prop with the value of the last prop is no change.
 * - A prop equal to a report that the page has not echoed yet is an echo: it moves nothing, so
 *   the echo of an older frame never pulls an animation back. The echo uses up that report and
 *   each report before it.
 * - Any other prop is a command, even a view that the map showed before: the page set it again
 *   (Back, "Go to a place" twice), so the map goes there. A command clears the reports.
 *
 * MapView reports the moves of the member and of an animation. It does not report a move that a
 * command or the fit causes, so a command never comes back as an echo of itself.
 */
export class ViewEchoes {
  private pending: MapViewState[] = [];
  private last: MapViewState | null = null;

  constructor(private readonly max = 60) {}

  /** A move of the member or of an animation, which the page may echo. */
  report(v: MapViewState): void {
    this.pending.push(v);
    if (this.pending.length > this.max) this.pending.shift();
  }

  /** The page set `v`. True when the map must go there. */
  isCommand(v: MapViewState): boolean {
    if (this.last && !viewMoved(this.last, v)) return false;
    this.last = v;
    const i = this.pending.findIndex((r) => !viewMoved(r, v));
    if (i >= 0) {
      this.pending.splice(0, i + 1);
      return false;
    }
    this.pending.length = 0;
    return true;
  }
}
