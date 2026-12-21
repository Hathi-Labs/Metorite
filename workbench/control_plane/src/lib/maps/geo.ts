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

/**
 * The place of a click on the map (STU-MAPS MAPS-2 D8): 6 decimals, and a longitude in -180 to 180. MapLibre gives a
 * longitude past 180 when the member pans across the date line.
 */
export function clickPoint(lng: number, lat: number): { lat: number; lng: number } {
  const wrapped = ((((lng + 180) % 360) + 360) % 360) - 180;
  const round = (v: number) => Math.round(v * 1e6) / 1e6;
  return { lat: round(Math.max(-90, Math.min(90, lat))), lng: round(wrapped === -180 && lng > 0 ? 180 : wrapped) };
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

/** The key of a district of India: its state and its code of the Census of 2011 (`IN-KL-595`). */
export const DISTRICT_KEY = /^IN-[A-Z]{2}-\d{3}$/;

/** True when a value is of a district, so the map loads and draws the districts file. */
export function hasDistricts(values: Readonly<Record<string, number>>): boolean {
  return Object.keys(values).some((key) => DISTRICT_KEY.test(key));
}

type Ring = number[][];

/**
 * The box of a polygon or a multi polygon of a boundary file, or null. It moved here from the CRM
 * (MAPS-1b-i fix round 1), because the map card fits the regions that it fills with it.
 */
export function boundsOfGeometry(geometry: { type: string; coordinates: unknown } | null | undefined): MapBounds | null {
  if (!geometry) return null;
  let [west, south, east, north] = [180, 90, -180, -90];
  const walk = (node: unknown): void => {
    if (!Array.isArray(node)) return;
    if (typeof node[0] === "number" && typeof node[1] === "number") {
      west = Math.min(west, node[0]);
      east = Math.max(east, node[0]);
      south = Math.min(south, node[1]);
      north = Math.max(north, node[1]);
      return;
    }
    for (const child of node as Ring[]) walk(child);
  };
  walk(geometry.coordinates);
  return west > east ? null : [west, south, east, north];
}

/**
 * The share of the area of the largest polygon of a country that another of its polygons needs, to
 * join the box of its main land (MAPS-1b-i fix round 2). The North Island of New Zealand (70 %),
 * Sumatra (81 %) and Hokkaido (37 %) join. Alaska (31 %), French Guiana (11 %) and Svalbard (28 %)
 * do not.
 */
export const MAIN_LAND_SHARE = 1 / 3;

/** The area of a ring, in square degrees: enough to rank the polygons of one country. */
function ringArea(ring: unknown): number {
  if (!Array.isArray(ring)) return 0;
  let sum = 0;
  for (let i = 0; i + 1 < ring.length; i++) {
    const [a, b] = [ring[i] as number[], ring[i + 1] as number[]];
    sum += a[0] * b[1] - b[0] * a[1];
  }
  return Math.abs(sum) / 2;
}

/**
 * The box of the main land of a country, or null (MAPS-1b-i fix round 2): its largest polygon,
 * with each polygon of at least MAIN_LAND_SHARE of its area. The box of each polygon would take
 * the overseas land of France and the Netherlands, and the islands of the United States, Russia,
 * New Zealand and Fiji past the 180th meridian, so France and Germany would fit the whole world.
 * A box that spans more than half the world is the largest polygon alone.
 */
export function mainLandBounds(geometry: { type: string; coordinates: unknown } | null | undefined): MapBounds | null {
  if (!geometry || !Array.isArray(geometry.coordinates)) return null;
  if (geometry.type !== "MultiPolygon") return boundsOfGeometry(geometry);
  const polygons = (geometry.coordinates as unknown[][])
    .map((coordinates) => ({ coordinates, area: ringArea(coordinates[0]) }))
    .sort((a, b) => b.area - a.area);
  if (polygons.length === 0) return null;
  const largest = boundsOfGeometry({ type: "Polygon", coordinates: polygons[0].coordinates });
  const main = polygons.filter((p) => p.area >= polygons[0].area * MAIN_LAND_SHARE);
  const box = boundsOfGeometry({ type: "MultiPolygon", coordinates: main.map((p) => p.coordinates) });
  const land = box && box[2] - box[0] <= 180 ? box : largest;
  // An atoll country: its main land is so small that the fit stops at the highest zoom, and then the
  // map shows 1 to 10 % of the country. The whole box shows it all, when it stays under half the world.
  if (land && fitZoomOf(land) >= MAIN_LAND_FIT_ZOOM) {
    const whole = boundsOfGeometry(geometry);
    if (whole && whole[2] - whole[0] < 180) return whole;
  }
  return land;
}

/**
 * The highest zoom of a fit of regions: it equals `REGIONS_FIT_MAX_ZOOM` of `layers.ts`, which this
 * file cannot import (a cycle). `card.test.ts` pins the two together.
 */
export const MAIN_LAND_FIT_ZOOM = 7.5;
/** The size of a chat card map in px, to find the zoom at which a box fits (`mainLandBounds`). */
const REFERENCE_CARD_PX = { width: 720, height: 360 };

/** The zoom at which a box fits the reference card, with 512 px tiles and the Mercator height. */
function fitZoomOf(box: MapBounds): number {
  const mercator = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (Math.max(-85, Math.min(85, lat)) * Math.PI) / 360));
  const wide = Math.max(box[2] - box[0], 1e-9);
  const high = Math.max((mercator(box[3]) - mercator(box[1])) * (180 / Math.PI), 1e-9);
  return Math.min(Math.log2((REFERENCE_CARD_PX.width * 360) / (512 * wide)), Math.log2((REFERENCE_CARD_PX.height * 360) / (512 * high)));
}

/**
 * The box of the features of a boundary file whose `key` is in `keys`, or null when none is
 * there. The map card fits the regions that it fills with it (`fit="regions"`). With `mainLand`
 * (the countries file), each country gives the box of its main land (`mainLandBounds`). A state of
 * India gives its whole box, so the islands of Andaman and Nicobar and the four parts of
 * Puducherry stay in view.
 */
export function regionsBounds(
  features: readonly { properties?: { key?: unknown } | null; geometry?: { type: string; coordinates: unknown } | null }[],
  keys: ReadonlySet<string>,
  mainLand = false,
): MapBounds | null {
  let out: MapBounds | null = null;
  for (const f of features) {
    const key = f.properties?.key;
    if (typeof key !== "string" || !keys.has(key)) continue;
    const b = mainLand ? mainLandBounds(f.geometry) : boundsOfGeometry(f.geometry);
    if (!b) continue;
    out = out ? [Math.min(out[0], b[0]), Math.min(out[1], b[1]), Math.max(out[2], b[2]), Math.max(out[3], b[3])] : b;
  }
  return out;
}

/** The padding of a fit, in px: a short map (a chat card) keeps more of its height for the content. */
export function fitPadding(height: number): number {
  return height <= 400 ? 16 : 48;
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

/** The rounding step of a place that a page may write to its address: 4 decimals of a degree. */
export const VIEW_DEGREE_STEP = 1e-4;
/** The rounding step of a zoom that a page may write to its address: 2 decimals. */
export const VIEW_ZOOM_STEP = 0.01;
/** The size of one MapLibre tile, in px. One px at zoom z is 360 / (TILE_PX * 2^z) degrees. */
const TILE_PX = 512;

/**
 * True when two views are one view to a page that rounds them. A page that writes the view to its
 * address rounds it, so its echo never equals the report exactly (CRX 11d keeps the view in the
 * address). The step is the larger of the address step and one px of the map at that zoom, so a page
 * that rounds by the zoom matches too. The zoom step is 0.01.
 */
export function sameView(a: MapViewState, b: MapViewState): boolean {
  return within(a, b, VIEW_DEGREE_STEP, VIEW_ZOOM_STEP);
}

/** The zoom step of a command: one px of the map is a zoom of about 0.003 at its edge. */
const COMMAND_ZOOM_STEP = 1e-3;

/**
 * True when two views are one view to the eye: less than 1 px apart. A command uses this (rules 1 and
 * 4 of `ViewEchoes`), never the rounding step of `sameView`. At zoom 18 that step is 11 m, or 37 px,
 * and it would drop a command that moves the map by 8 m.
 */
export function sameSpot(a: MapViewState, b: MapViewState): boolean {
  return within(a, b, 0, COMMAND_ZOOM_STEP);
}

function within(a: MapViewState, b: MapViewState, degreeFloor: number, zoomStep: number): boolean {
  if (Math.abs(a.zoom - b.zoom) > zoomStep + 1e-9) return false;
  const px = 360 / (TILE_PX * 2 ** Math.max(a.zoom, b.zoom));
  const cos = Math.cos((Math.max(Math.abs(a.lat), Math.abs(b.lat)) * Math.PI) / 180);
  const lngStep = Math.max(degreeFloor, px);
  const latStep = Math.max(degreeFloor, px * cos);
  return Math.abs(a.lng - b.lng) <= lngStep && Math.abs(a.lat - b.lat) <= latStep;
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

/** The `viewKey` prop of MapView: a new value applies the `view` again. */
export type ViewKey = string | number | undefined;

/** The key before the first prop, so the first prop always counts as new. */
const NO_KEY: unique symbol = Symbol("no view key yet");

/**
 * The rule of a controlled view (the contract of the `view` and `viewKey` props of MapView). Each
 * new prop is one of these, in this order. Only an echo (rule 2) has the rounding of `sameView`, so a
 * rounded echo is the same. Rules 1 and 4 use `sameSpot`: 1 px, so a command 8 m away moves the map.
 *
 * 1. The same `view` (less than 1 px apart) and the same `viewKey` as the last prop: no move. So a page that does not
 *    echo, and draws again for another reason, never pulls the map back after a drag.
 * 2. With the same `viewKey`, a `view` that is the same as a move that the map reported since the
 *    last command is an echo: no move. The echo uses up that report and each report before it, so
 *    the echo of an older frame never stops an animation.
 * 3. Any other prop is a command, a view that the map showed before included (Back). A new
 *    `viewKey` is always a command, so a page that does not echo sets "Go to a place" twice.
 * 4. A command to the view that the map shows now (less than 1 px apart) needs no move. A command that moves clears the
 *    reports.
 *
 * MapView reports the moves of the member and of an animation. It does not report a move that a
 * command or the fit causes, so a command never comes back as an echo of itself.
 */
export class ViewEchoes {
  private pending: MapViewState[] = [];
  private last: MapViewState | null = null;
  private lastKey: ViewKey | typeof NO_KEY = NO_KEY;

  constructor(private readonly max = 60) {}

  /** A move of the member or of an animation, which the page may echo. */
  report(v: MapViewState): void {
    this.pending.push(v);
    if (this.pending.length > this.max) this.pending.shift();
  }

  /** A new map starts at the view of the prop: no report of the old map is an echo. */
  reset(): void {
    this.pending.length = 0;
  }

  /** The page passed `v` with `key`, and the map shows `camera`. True when the map must go to `v`. */
  take(v: MapViewState, key: ViewKey, camera: MapViewState): boolean {
    const newKey = key !== this.lastKey;
    this.lastKey = key;
    if (!newKey && this.last && sameSpot(this.last, v)) return false;
    this.last = v;
    if (!newKey) {
      const i = this.pending.findIndex((r) => sameView(r, v));
      if (i >= 0) {
        this.pending.splice(0, i + 1);
        return false;
      }
    }
    if (sameSpot(camera, v)) return false;
    this.pending.length = 0;
    return true;
  }
}
