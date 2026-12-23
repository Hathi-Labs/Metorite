/**
 * The layer builders of the map part (STU-MAPS 11c, API items 1, 2, 3 and 5).
 *
 * `composeStyle` puts the base style of the street map and the layers of the part into ONE style
 * object. MapView sets it with `setStyle(…, { diff: true })`, so a new mode, a new accent or new
 * points change only what moved. Each builder is pure, so `layers.test.ts` holds each rule:
 *
 * 1. Points and clusters: one GeoJSON source with clusters. A cluster shows its count, and its
 *    colour is a step ramp of ONE family (`paint.ts`) that gets darker as the count grows.
 * 2. The colour of a point comes from `colorBy`, set on each feature as `c` (`pointColor`).
 * 3. The ring of the selected point is its own source, so it shows when the point is in a cluster.
 * 5. Regions: the states of India at India zoom and the countries at world zoom. The districts of
 *    India draw only when a value is of a district (MAPS-1b-ii). The value of each
 *    region goes in by feature state (`v`), keyed by the feature property `key` (`promoteId`).
 *
 * The India outline is on top of the street map, below the labels, up to BORDER_MAX_ZOOM (CRX
 * rule 7). The base style draws no border line of its own (`scripts/maps-styles.mjs`).
 */
import { fitPadding, routePoints } from "./geo";
import type { MapPalette } from "./paint";
import { pointColor } from "./paint";
import { boundaryUrl } from "./requests";
import type {
  BoundaryName, Expression, GeoCollection, GeoFeature, LayerSpec, MapBasemap, MapBubble, MapColorBy, MapMarker, MapRoute, SourceSpec, StyleSpec,
} from "./types";

export const SOURCES = {
  markers: "cc-markers",
  bubbles: "cc-bubbles",
  ring: "cc-ring",
  routes: "cc-routes",
  outline: "cc-outline",
  states: "cc-states",
  districts: "cc-districts",
  countries: "cc-countries",
} as const;

export const LAYERS = {
  land: "cc-land",
  countriesLine: "cc-countries-line",
  countriesFill: "cc-countries-fill",
  countriesFarFill: "cc-countries-far-fill",
  statesFill: "cc-states-fill",
  statesLine: "cc-states-line",
  countriesHalo: "cc-countries-halo",
  countriesFarHalo: "cc-countries-far-halo",
  statesHalo: "cc-states-halo",
  countriesEdge: "cc-countries-edge",
  countriesFarEdge: "cc-countries-far-edge",
  statesEdge: "cc-states-edge",
  districtsFill: "cc-districts-fill",
  districtsHalo: "cc-districts-halo",
  districtsEdge: "cc-districts-edge",
  districtsLine: "cc-districts-line",
  outline: "cc-outline",
  routeCasing: "cc-route-casing",
  route: "cc-route",
  clusters: "cc-clusters",
  clusterCount: "cc-cluster-count",
  bubbles: "cc-bubbles",
  bubbleCount: "cc-bubble-count",
  pointLabels: "cc-point-labels",
  pointBoxes: "cc-point-boxes",
  points: "cc-points",
  ring: "cc-ring",
} as const;

/** The counts where a cluster takes the next step of the ramp. */
export const CLUSTER_STEPS = [10, 40, 120] as const;
export const CLUSTER_RADII = [13, 17, 22, 28] as const;
export const CLUSTER_RADIUS = 46;
export const CLUSTER_MAX_ZOOM = 11;
/** One font of a stack of the style, so each glyph range is one local file. */
export const COUNT_FONT = ["Noto Sans Medium"];
/** The font of the name of a point: the regular stack of the style. */
export const LABEL_FONT = ["Noto Sans Regular"];
/**
 * The padding of the box of a cluster count, in px. The larger cluster places first and the sort
 * keys make it draw last (CRX 11d, the overlap of `7-phone-collapsed`). At 14 px a box reached past
 * its circle and hid the count of a circle that no larger circle touched, so it is 8 px, as 11c had
 * it. The e2e case "a circle that no larger circle touches keeps its count" holds it.
 */
export const COUNT_PADDING = 8;
/** The gap from a point to the top of its name, in em. The name then clears the ring of its point. */
export const LABEL_OFFSET_EM = 1.2;
/** The size of the hidden glyph that keeps a box at each point, in px: about the circle of a point. */
export const POINT_BOX_SIZE = 14;
/** At this zoom and past it, the states of India show in place of India the country. */
export const STATES_MIN_ZOOM = 3.5;
/**
 * The borders draw below this zoom, and never at it or past it (CRX rule 7). The boundary files are
 * simplified at 0.03 degrees, about 3.3 km. At 20 degrees north a pixel is about 575 m at zoom 8,
 * so below zoom 8 the line stays within about 6 px of the true border, and a state fills the view
 * at zoom 6 to 7. Past it the line could put a border village on the wrong side. So at a street
 * zoom no country line and no state line draws: the street map hides its own borders too.
 */
export const BORDER_MAX_ZOOM = 8;

/**
 * The lines of the districts draw from this zoom (MAPS-1b-ii). Below it, India is about 400 px wide,
 * and 640 outlines read as a grey wash over the fills. The fills draw at each zoom.
 */
export const DISTRICT_LINES_MIN_ZOOM = 4;

/**
 * The highest zoom of a fit of the regions (MAPS-1b-i fix round 2): half a step under
 * BORDER_MAX_ZOOM, where each fill and each border stops. A fit of one small region (Delhi,
 * Singapore) would go past it and show the land with no fill.
 */
export const REGIONS_FIT_MAX_ZOOM = BORDER_MAX_ZOOM - 0.5;
/** The highest zoom of a fit of points. */
export const POINTS_FIT_MAX_ZOOM = 12;

/** The size of the name of a point, in px (`pointLabelLayer`). */
export const LABEL_SIZE_PX = 11;
/** The widest name of a point, in em (`text-max-width` of `pointLabelLayer`). */
export const LABEL_MAX_WIDTH_EM = 10;
/**
 * The width of one character of a name, in em. The regular font takes about 0.5 em, and the rest is a
 * margin, so a name near the limit counts as two lines and gets more room, never less.
 */
const LABEL_CHAR_EM = 0.55;
/** The height of the credit strip at the foot of the map, with its gap, in px (`data-map-credit`). */
export const CREDIT_STRIP_PX = 24;
/** The room that a narrow map (a phone) adds under a fit, because its credit strip sits higher and wider (task 6310). */
export const NARROW_CREDIT_EXTRA_PX = 12;

/**
 * The lines of the longest name of a point, from 1 to 3 (MAPS-3a fix round 1). A name past
 * LABEL_MAX_WIDTH_EM wraps: "560066, Bengaluru, Karnataka" takes two lines.
 */
export function nameLines(markers: readonly Pick<MapMarker, "label">[]): number {
  const longest = markers.reduce((n, m) => Math.max(n, m.label?.length ?? 0), 0);
  return Math.min(3, Math.max(1, Math.ceil((longest * LABEL_CHAR_EM) / LABEL_MAX_WIDTH_EM)));
}

/**
 * The padding of a fit of points, in px (MAPS-1b-i fix round 2). In a short map (a chat card) the
 * fit keeps room for the name under each pin, and for the credit strip at the foot. A name is
 * centred under its pin, so each side keeps half of the widest name. A tall map (the CRM page)
 * keeps `fitPadding`. `lines` is the count of `nameLines`: each line of a name takes its own room.
 */
export function pointsFitPadding(height: number, narrow = false, lines = 1): { top: number; right: number; bottom: number; left: number } {
  const base = fitPadding(height);
  const extra = narrow ? NARROW_CREDIT_EXTRA_PX : 0;
  if (height > 400) return { top: base, right: base, bottom: base, left: base };
  // The name starts LABEL_OFFSET_EM under the pin, and one line is about 1.2 em high.
  const name = Math.ceil(LABEL_SIZE_PX * (LABEL_OFFSET_EM + 1.2 * lines));
  const side = Math.ceil((LABEL_SIZE_PX * LABEL_MAX_WIDTH_EM) / 2);
  return { top: base, right: side, bottom: name + CREDIT_STRIP_PX + base / 2 + extra, left: side };
}

/**
 * The padding of a fit of regions, in px (MAPS-1b-i fix round 2): the filled regions clear the
 * legend at the top and the credit strip at the foot. `legendBottom` is the foot of the legend in
 * the map box, or 0 with no legend. On a phone the legend takes most of the width of the map.
 */
export function regionsFitPadding(height: number, legendBottom: number, narrow = false): { top: number; right: number; bottom: number; left: number } {
  const base = fitPadding(height);
  return { top: Math.max(base, legendBottom + base / 2), right: base, bottom: base + CREDIT_STRIP_PX + (narrow ? NARROW_CREDIT_EXTRA_PX : 0), left: base };
}

const VALUE: Expression = ["coalesce", ["feature-state", "v"], 0];

// ── 1 and 2. Points and clusters ─────────────────────────────────────────────

/** The GeoJSON of the points. `c` is the colour of `colorBy`, and `id` the id of the caller. */
export function markerData(markers: readonly MapMarker[], colorBy: MapColorBy | undefined, palette: MapPalette): GeoCollection {
  return {
    type: "FeatureCollection",
    features: markers.map(
      (m): GeoFeature => ({
        type: "Feature",
        properties: {
          id: m.id,
          c: pointColor(m, colorBy, palette),
          ...(m.label ? { label: m.label } : {}),
          ...(m.approximate ? { a: 1 } : {}),
          ...(m.selected ? { s: 1 } : {}),
        },
        geometry: { type: "Point", coordinates: [m.lng, m.lat] },
      }),
    ),
  };
}

/** The abbreviated count of a bubble: 950, 1.2k, 20k, 1.5M. */
export function abbreviate(n: number): string {
  if (n < 1000) return String(n);
  if (n < 1e6) return `${Math.round(n / 100) / 10}k`.replace(".0k", "k");
  return `${Math.round(n / 1e5) / 10}M`.replace(".0M", "M");
}

/** The GeoJSON of the server bubbles (CRX 11d). `n` is the count, `t` its short text. */
export function bubbleData(bubbles: readonly MapBubble[]): GeoCollection {
  return {
    type: "FeatureCollection",
    features: bubbles.map(
      (b): GeoFeature => ({
        type: "Feature",
        properties: { id: b.id, n: b.count, t: abbreviate(b.count) },
        geometry: { type: "Point", coordinates: [b.lng, b.lat] },
      }),
    ),
  };
}

/** A step ramp on the count `n` of a bubble, with the steps of a cluster. */
function bubbleStep(values: readonly (string | number)[]): Expression {
  const out: Expression = ["step", ["get", "n"], values[0]];
  CLUSTER_STEPS.forEach((n, i) => out.push(n, values[i + 1]));
  return out;
}

export function bubbleLayer(p: MapPalette): LayerSpec {
  return {
    id: LAYERS.bubbles,
    type: "circle",
    source: SOURCES.bubbles,
    layout: { "circle-sort-key": ["get", "n"] },
    paint: {
      "circle-color": bubbleStep(p.ramp),
      "circle-radius": bubbleStep(CLUSTER_RADII),
      "circle-stroke-color": p.halo,
      "circle-stroke-width": 2,
    },
  };
}

export function bubbleCountLayer(p: MapPalette): LayerSpec {
  return {
    id: LAYERS.bubbleCount,
    type: "symbol",
    source: SOURCES.bubbles,
    layout: {
      "text-field": ["get", "t"],
      "text-font": COUNT_FONT,
      "text-size": 12,
      "symbol-sort-key": ["-", 0, ["get", "n"]],
      "text-allow-overlap": false,
      "text-ignore-placement": false,
      "text-padding": COUNT_PADDING,
    },
    paint: { "text-color": bubbleStep(p.rampInk) },
  };
}

export function markerSource(data: GeoCollection, cluster: boolean): SourceSpec {
  return cluster
    ? { type: "geojson", data, cluster: true, clusterRadius: CLUSTER_RADIUS, clusterMaxZoom: CLUSTER_MAX_ZOOM }
    : { type: "geojson", data };
}

/** `["step", input, a, 10, b, 40, c, 120, d]`. */
function countStep(values: readonly (string | number)[]): Expression {
  const out: Expression = ["step", ["get", "point_count"], values[0]];
  CLUSTER_STEPS.forEach((n, i) => out.push(n, values[i + 1]));
  return out;
}

export function clusterLayer(p: MapPalette): LayerSpec {
  return {
    id: LAYERS.clusters,
    type: "circle",
    source: SOURCES.markers,
    filter: ["has", "point_count"],
    // A larger cluster draws last, so it covers a smaller one and never the other way round.
    layout: { "circle-sort-key": ["get", "point_count"] },
    paint: {
      "circle-color": countStep(p.ramp),
      "circle-radius": countStep(CLUSTER_RADII),
      "circle-stroke-color": p.halo,
      "circle-stroke-width": 2,
    },
  };
}

export function clusterCountLayer(p: MapPalette): LayerSpec {
  return {
    id: LAYERS.clusterCount,
    type: "symbol",
    source: SOURCES.markers,
    filter: ["has", "point_count"],
    layout: {
      "text-field": ["get", "point_count_abbreviated"],
      "text-font": COUNT_FONT,
      "text-size": 12,
      // The largest cluster places first (a lower key places first), and a count whose box meets a
      // placed one does not draw: it would sit inside the circle of the larger cluster. The box also
      // keeps the name of a point off a cluster (MapLibre places the higher layer first).
      "symbol-sort-key": ["-", 0, ["get", "point_count"]],
      "text-allow-overlap": false,
      "text-ignore-placement": false,
      "text-padding": COUNT_PADDING,
    },
    paint: { "text-color": countStep(p.rampInk) },
  };
}

export function pointLayer(p: MapPalette): LayerSpec {
  return {
    id: LAYERS.points,
    type: "circle",
    source: SOURCES.markers,
    filter: ["!", ["has", "point_count"]],
    paint: {
      // An approximate point (`a`) is hollow: the card colour inside, its own colour as the ring.
      "circle-color": ["case", ["==", ["get", "a"], 1], p.halo, ["get", "c"]],
      // A ticked point (`s`) is larger and has a ring of the ink colour (CRX 11d-b).
      // (One zoom interpolation, with the case inside each stop: a style allows only one.)
      "circle-radius": ["interpolate", ["linear"], ["zoom"],
        4, ["case", ["==", ["get", "s"], 1], 6, 4],
        10, ["case", ["==", ["get", "s"], 1], 10, 7]],
      "circle-stroke-color": ["case", ["==", ["get", "s"], 1], p.ring, ["==", ["get", "a"], 1], ["get", "c"], p.halo],
      "circle-stroke-width": ["case", ["==", ["get", "s"], 1], 3, ["==", ["get", "a"], 1], 2.5, 1.5],
    },
  };
}

/**
 * The name of a point (`MapMarker.label`), under the point, with a halo of the card colour. The
 * names may hide each other: a name that collides with another does not draw, so a crowded view
 * shows the points and some names, never a pile of text. A cluster draws no name.
 *
 * The names draw above the points, so the circle of a near point never covers a letter. The
 * clusters and the ring draw above the names (`composeStyle`).
 */
export function pointLabelLayer(p: MapPalette): LayerSpec {
  return {
    id: LAYERS.pointLabels,
    type: "symbol",
    source: SOURCES.markers,
    filter: ["all", ["!", ["has", "point_count"]], ["has", "label"]],
    layout: {
      "text-field": ["get", "label"],
      "text-font": LABEL_FONT,
      "text-size": 11,
      "text-anchor": "top",
      "text-offset": [0, LABEL_OFFSET_EM],
      "text-max-width": 10,
      "text-allow-overlap": false,
      "text-optional": true,
    },
    paint: {
      "text-color": p.ring,
      "text-halo-color": p.halo,
      "text-halo-width": 1.5,
    },
  };
}

/**
 * A box at each point that no name may cover. It draws nothing (`text-opacity` 0). MapLibre places
 * the higher layer first, and this layer is above the names. So a name of a point, or a name of the
 * street map, that would cover another point does not draw. The box of a point clears its own name
 * (`LABEL_OFFSET_EM`).
 */
export function pointBoxLayer(): LayerSpec {
  return {
    id: LAYERS.pointBoxes,
    type: "symbol",
    source: SOURCES.markers,
    filter: ["!", ["has", "point_count"]],
    layout: {
      "text-field": "\u25CF",
      "text-font": LABEL_FONT,
      "text-size": POINT_BOX_SIZE,
      "text-allow-overlap": true,
      "text-ignore-placement": false,
      "text-padding": 1,
    },
    paint: { "text-opacity": 0 },
  };
}

// ── 3. The ring ──────────────────────────────────────────────────────────────

export function ringData(marker: MapMarker | null): GeoCollection {
  return {
    type: "FeatureCollection",
    features: marker
      ? [{ type: "Feature", properties: { id: marker.id }, geometry: { type: "Point", coordinates: [marker.lng, marker.lat] } }]
      : [],
  };
}

export function ringLayer(p: MapPalette): LayerSpec {
  return {
    id: LAYERS.ring,
    type: "circle",
    source: SOURCES.ring,
    paint: {
      "circle-radius": 11,
      "circle-color": p.ring,
      "circle-opacity": 0,
      "circle-stroke-color": p.ring,
      "circle-stroke-width": 2.2,
    },
  };
}

// ── Routes ───────────────────────────────────────────────────────────────────

export function routeData(routes: readonly MapRoute[]): GeoCollection {
  return {
    type: "FeatureCollection",
    features: routes
      .map((r) => ({ id: r.id, points: routePoints(r) }))
      .filter((r) => r.points.length >= 2)
      .map((r): GeoFeature => ({ type: "Feature", properties: { id: r.id }, geometry: { type: "LineString", coordinates: r.points } })),
  };
}

export function routeLayers(p: MapPalette): LayerSpec[] {
  const layout = { "line-join": "round", "line-cap": "round" };
  return [
    { id: LAYERS.routeCasing, type: "line", source: SOURCES.routes, layout, paint: { "line-color": p.halo, "line-width": 7 } },
    { id: LAYERS.route, type: "line", source: SOURCES.routes, layout, paint: { "line-color": p.route, "line-width": 4 } },
  ];
}

// ── 5. Regions, and the official outline ─────────────────────────────────────

export function boundarySource(name: BoundaryName): SourceSpec {
  return { type: "geojson", data: boundaryUrl(name), promoteId: "key" };
}

/**
 * The thresholds of the region ramp for the largest value, strictly rising. A region with no
 * value, or 0 or less, draws no fill. From 1, in whole numbers, when the largest value is 1 or
 * more. Below 1 (a win rate of 0.42, fix round 2) the steps scale to the largest value, in units
 * of a tenth of its first digit, so the map and the legend still show each step.
 */
export function regionStops(max: number): number[] {
  if (!(max > 0) || !Number.isFinite(max)) return [1];
  const out: number[] = [];
  if (max >= 1) {
    for (const f of [0, 0.15, 0.35, 0.6, 0.85]) {
      const t = Math.max(1, Math.ceil(1 + (max - 1) * f));
      if (out.length === 0 || t > out[out.length - 1]) out.push(t);
    }
    return out;
  }
  const digits = 1 - Math.floor(Math.log10(max));
  const unit = 10 ** -digits;
  for (const f of [0, 0.15, 0.35, 0.6, 0.85]) {
    // The small step off the product keeps 0.15 × 100 = 15.000000000000002 at 15.
    const t = Number((Math.max(1, Math.ceil(max * f / unit - 1e-9)) * unit).toFixed(digits));
    if (out.length === 0 || t > out[out.length - 1]) out.push(t);
  }
  return out;
}

/** The fill colour of a region: the step of its feature state `v` on the region ramp. */
/**
 * The legend of the region fill (MAPS-1b-i fix round 1): each step of `regionFill`, with its
 * colour and the lowest value that takes it, from low to high. The fill and the legend read one
 * ramp, so a step never shows a colour that the map does not draw.
 */
export function regionLegend(p: MapPalette, max: number): { color: string; from: number; exact: boolean }[] {
  const stops = regionStops(max);
  const ramp = p.regionRamp.slice(p.regionRamp.length - stops.length);
  // One step only (the largest value is 1, so each value is 1): it reads "1", not "1+", and it
  // keeps the strongest colour of the ramp.
  return stops.map((from, i) => ({ color: ramp[i], from, exact: stops.length === 1 }));
}

export function regionFill(p: MapPalette, max: number): Expression {
  const stops = regionStops(max);
  // A value of 0 or less, or none, takes the opacity of 0 (`regionLayers`), so its colour never shows.
  const ramp = p.regionRamp.slice(p.regionRamp.length - stops.length);
  const out: Expression = ["step", VALUE, ramp[0]];
  stops.forEach((t, i) => out.push(t, ramp[i]));
  return out;
}

/**
 * The halo of tiny land (task 6429). A country of atolls fits the whole box, and each atoll then
 * draws as a speck of 1 to 3 px. A style cannot read the drawn size of a polygon, so each filled
 * region gets a line in its own fill colour. The line is 4 px wide. The atolls of the Maldives then
 * measure 3 to 6 px across in a chat card (2026-12-23).
 * It fades out from zoom 5 and is gone at zoom 7, where an atoll is large enough to see.
 */
export const TINY_LAND_HALO: Expression = ["interpolate", ["linear"], ["zoom"], 0, 4, 5, 4, 7, 0];

/** The source, the zoom range and the filter of a fill, with no key set to `undefined` (MapLibre rejects one). */
function sameRange(f: LayerSpec): Partial<LayerSpec> {
  const out: Record<string, unknown> = { source: f.source };
  for (const k of ["minzoom", "maxzoom", "filter"] as const) if (f[k] !== undefined) out[k] = f[k];
  return out as Partial<LayerSpec>;
}

/** The halo of one filled region layer (`TINY_LAND_HALO`), in the fill colour of the region. */
function haloOf(p: MapPalette, max: number, fill: LayerSpec, id: string): LayerSpec {
  return {
    ...sameRange(fill), id, type: "line",
    paint: {
      "line-color": regionFill(p, max),
      "line-opacity": ["case", [">", VALUE, 0], 0.85, 0],
      "line-width": TINY_LAND_HALO,
    },
  } as LayerSpec;
}

/** Light mode only: a 1 px edge on each filled region keeps a pale step visible against the land. */
function edgeOf(color: string, fill: LayerSpec, id: string): LayerSpec {
  return {
    ...sameRange(fill), id, type: "line",
    paint: { "line-color": color, "line-opacity": ["case", [">", VALUE, 0], 0.9, 0], "line-width": 1 },
  } as LayerSpec;
}

/**
 * The fills of the regions, with the halo and the light-mode edge of each. With `statesOnly` (each
 * value is a state of India, MAPS-1b-i), the states draw at each zoom up to BORDER_MAX_ZOOM. India
 * does not fit a chat card at the states zoom, and the countries file holds no value of a state, so
 * the map would show no fill there. `districtLayers` gives each district the edge, and only an island district the halo.
 */
export function regionLayers(p: MapPalette, max: number, statesOnly = false): LayerSpec[] {
  const paint = {
    "fill-color": regionFill(p, max),
    "fill-opacity": ["case", [">", VALUE, 0], 0.85, 0],
  };
  const fills: LayerSpec[] = [
    { id: LAYERS.countriesFill, type: "fill", source: SOURCES.countries, maxzoom: STATES_MIN_ZOOM, paint },
    {
      id: LAYERS.countriesFarFill,
      type: "fill",
      source: SOURCES.countries,
      minzoom: STATES_MIN_ZOOM,
      maxzoom: BORDER_MAX_ZOOM,
      filter: ["!=", ["get", "key"], "IN"],
      paint,
    },
    {
      id: LAYERS.statesFill, type: "fill", source: SOURCES.states, minzoom: statesOnly ? 0 : STATES_MIN_ZOOM,
      maxzoom: BORDER_MAX_ZOOM, paint,
    },
  ];
  const halos = [LAYERS.countriesHalo, LAYERS.countriesFarHalo, LAYERS.statesHalo];
  const edges = [LAYERS.countriesEdge, LAYERS.countriesFarEdge, LAYERS.statesEdge];
  const lines = fills.map((f, i) => haloOf(p, max, f, halos[i]));
  if (p.regionEdge) fills.forEach((f, i) => lines.push(edgeOf(p.regionEdge!, f, edges[i])));
  return [...fills, ...lines];
}

/**
 * The districts that get the halo: those of the island territories, Lakshadweep and the Andaman
 * and Nicobar Islands. On the mainland a halo makes each shared border heavy and blurred (task
 * 6494, the owner picked this on 2026-12-23). A key is `IN-<state>-<district>`.
 */
export const ISLAND_DISTRICTS: Expression = ["in", ["slice", ["get", "key"], 0, 5], ["literal", ["IN-LD", "IN-AN"]]];

/**
 * The fill and the lines of the districts of India (MAPS-1b-ii). The line is thinner and fainter than
 * the line of a state, so a state still reads as one shape. Both stop at BORDER_MAX_ZOOM, as each
 * border does (CRX rule 7).
 */
export function districtLayers(p: MapPalette, max: number): LayerSpec[] {
  const fill: LayerSpec = {
    id: LAYERS.districtsFill, type: "fill", source: SOURCES.districts, maxzoom: BORDER_MAX_ZOOM,
    paint: { "fill-color": regionFill(p, max), "fill-opacity": ["case", [">", VALUE, 0], 0.85, 0] },
  };
  return [
    fill,
    { ...haloOf(p, max, fill, LAYERS.districtsHalo), filter: ISLAND_DISTRICTS } as LayerSpec,
    ...(p.regionEdge ? [edgeOf(p.regionEdge, fill, LAYERS.districtsEdge)] : []),
    {
      id: LAYERS.districtsLine,
      type: "line",
      source: SOURCES.districts,
      minzoom: DISTRICT_LINES_MIN_ZOOM,
      maxzoom: BORDER_MAX_ZOOM,
      paint: {
        "line-color": p.stateLine,
        "line-opacity": 0.3,
        "line-width": ["interpolate", ["linear"], ["zoom"], DISTRICT_LINES_MIN_ZOOM, 0.3, 7, 0.8],
      },
    },
  ];
}

export function statesLineLayer(p: MapPalette): LayerSpec {
  return {
    id: LAYERS.statesLine,
    type: "line",
    source: SOURCES.states,
    minzoom: 2.5,
    maxzoom: BORDER_MAX_ZOOM,
    paint: {
      "line-color": p.stateLine,
      "line-opacity": 0.45,
      "line-width": ["interpolate", ["linear"], ["zoom"], 3, 0.4, 7, 1.2],
    },
  };
}

export function outlineLayer(p: MapPalette): LayerSpec {
  return {
    id: LAYERS.outline,
    type: "line",
    source: SOURCES.outline,
    maxzoom: BORDER_MAX_ZOOM,
    paint: {
      "line-color": p.outline,
      "line-width": ["interpolate", ["linear"], ["zoom"], 2, 0.6, 7, 1.6],
    },
  };
}

// ── The outline basemap (STU-MAPS MAPS-1b-i) ─────────────────────────────────

/** The source of the street map in the styles of `styles/`. Outline mode drops it. */
export const STREET_SOURCE = "protomaps";

/** The colour of the land: the `earth` fill of the base style, so both basemaps share it. */
export function landColor(base: StyleSpec, p: MapPalette): string {
  const fill = base.layers.find((l) => l.id === "earth")?.paint?.["fill-color"];
  return typeof fill === "string" ? fill : p.token("card");
}

/**
 * The land and the lines of the countries, from the countries file. With no street map under
 * them, they draw the world. The lines stop at BORDER_MAX_ZOOM, as each border does, and India
 * takes its line from the official outline.
 */
export function outlineBaseLayers(base: StyleSpec, p: MapPalette): LayerSpec[] {
  return [
    { id: LAYERS.land, type: "fill", source: SOURCES.countries, paint: { "fill-color": landColor(base, p) } },
    {
      id: LAYERS.countriesLine,
      type: "line",
      source: SOURCES.countries,
      maxzoom: BORDER_MAX_ZOOM,
      filter: ["!=", ["get", "key"], "IN"],
      paint: {
        "line-color": p.stateLine,
        "line-opacity": 0.5,
        "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.4, 6, 1],
      },
    },
  ];
}

// ── One style ────────────────────────────────────────────────────────────────

export interface OverlayInput {
  palette: MapPalette;
  /** The markers that draw (`splitMarkers`). */
  markers: readonly MapMarker[];
  cluster: boolean;
  colorBy?: MapColorBy;
  /** The point with the highlight ring, or `null`. */
  ring: MapMarker | null;
  routes: readonly MapRoute[];
  /** The largest region value, or `null` with no regions. */
  regionMax: number | null;
  /** The server bubbles (CRX 11d). Absent, the style holds none of their layers. */
  bubbles?: readonly MapBubble[];
  /**
   * The basemap (MAPS-1b-i). `outline` drops the street source and each of its layers, so the map
   * asks for no tile, and the land and the countries come from the countries file. Default street.
   */
  basemap?: MapBasemap;
  /** Each region value is a state of India (MAPS-1b-i), so the states fill at each zoom. */
  statesOnly?: boolean;
  /** A region value is of a district of India (`hasDistricts`), so the districts file loads and draws. */
  districts?: boolean;
}

/**
 * The base style with the layers of the part. The fills and the lines of the part go below the
 * first label of the base map, so a place name stays readable. The layers of the points go on top
 * of everything, in this order from the bottom: the points, their names, the hidden boxes of the
 * points, the clusters with their counts, and the ring. So no circle of a point covers a name, no
 * name covers another point, and the ring shows on a cluster.
 */
export function composeStyle(base: StyleSpec, input: OverlayInput): StyleSpec {
  const p = input.palette;
  const outline = input.basemap === "outline";
  // Outline mode keeps only the layers with no source (the background, the colour of the water).
  const baseLayers = outline ? base.layers.filter((l) => !l.source) : base.layers;
  const baseSources = outline
    ? Object.fromEntries(Object.entries(base.sources).filter(([id]) => id !== STREET_SOURCE))
    : base.sources;
  const firstLabel = baseLayers.findIndex((l) => l.type === "symbol");
  const split = firstLabel < 0 ? baseLayers.length : firstLabel;
  const sources: Record<string, SourceSpec> = {
    ...baseSources,
    [SOURCES.outline]: boundarySource("india-outline"),
    [SOURCES.states]: boundarySource("india-states"),
    [SOURCES.routes]: { type: "geojson", data: routeData(input.routes) },
    [SOURCES.markers]: markerSource(markerData(input.markers, input.colorBy, p), input.cluster),
    [SOURCES.ring]: { type: "geojson", data: ringData(input.ring) },
  };
  if (input.bubbles) sources[SOURCES.bubbles] = { type: "geojson", data: bubbleData(input.bubbles) };
  const below: LayerSpec[] = [];
  if (outline || input.regionMax !== null) sources[SOURCES.countries] = boundarySource("countries");
  if (outline) below.push(outlineBaseLayers(base, p)[0]);
  if (input.regionMax !== null) below.push(...regionLayers(p, input.regionMax, input.statesOnly));
  if (input.regionMax !== null && input.districts) {
    sources[SOURCES.districts] = boundarySource("india-districts");
    below.push(...districtLayers(p, input.regionMax));
  }
  if (outline) below.push(outlineBaseLayers(base, p)[1]);
  below.push(statesLineLayer(p), outlineLayer(p));
  const top: LayerSpec[] = [...routeLayers(p), pointLayer(p), pointLabelLayer(p), pointBoxLayer()];
  if (input.cluster) top.push(clusterLayer(p), clusterCountLayer(p));
  if (input.bubbles) top.push(bubbleLayer(p), bubbleCountLayer(p));
  top.push(ringLayer(p));
  return {
    ...base,
    sources,
    layers: [...baseLayers.slice(0, split), ...below, ...baseLayers.slice(split), ...top],
  };
}
