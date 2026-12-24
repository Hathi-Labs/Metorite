/**
 * The types of the one map part (STU-MAPS 11c, task 6242, CRX §18 rule 5).
 *
 * `components/ui/MapView.tsx` is the one file that imports MapLibre. This folder holds the pure
 * code of the part, and it imports no engine, not even its types: the conformance rule of the
 * map engine reads every `from "maplibre-gl"`. So the shapes of a style and a layer here are our
 * own, and they hold only what the builders write.
 */

/** One point on the map. A caller names a key of `props` for its colour, never a colour. */
export interface MapMarker {
  id: string;
  lat: number;
  lng: number;
  label?: string;
  props?: Record<string, string | number>;
  /**
   * A point that is not exact (CRX 11d): a city or a state centre in place of the record's own
   * place. It draws hollow, with its colour as the ring.
   */
  approximate?: boolean;
  /** A point that the member ticked (CRX 11d-b): it draws larger, with a ring of the ink colour. */
  selected?: boolean;
}

/**
 * A bubble that the server counted (CRX 11d). A page sends bubbles when it holds more points than
 * the part clusters (`MAX_CLUSTERED`). The part draws each one as a cluster with the count, and a
 * press gives `onBubbleClick`. A bubble never joins another one.
 */
export interface MapBubble {
  id: string;
  lat: number;
  lng: number;
  count: number;
}

/** The colour of a point: a key of `props`, read as a category or as a status. */
export interface MapColorBy {
  key: string;
  scale: "category" | "status" | "rank";
  /** Scale `rank` only: the key of `props` that colours a point that has no rank (a card saved before ranks, or an org off the flag). It takes the hash of that value, as before. */
  fallback?: string;
}

/** A line, as an encoded polyline (precision 5) or as `[lng, lat]` pairs. */
export interface MapRoute {
  id: string;
  line: string | [number, number][];
}

/**
 * The value of each region. `values` is keyed by the feature property `key` of a boundary file
 * (`IN-KA` for a state, `IN-KL-595` for a district, `FR` for a country). The districts draw only when
 * a value is of a district, so no other map loads their file.
 */
export interface MapRegions {
  values: Record<string, number>;
  onRegionClick?: (key: string) => void;
  /** The words of a value in the legend and its readout (MAPS-1b-i). Default: `compactNumber`. */
  format?: (value: number) => string;
}

export interface MapViewState {
  lat: number;
  lng: number;
  zoom: number;
}

/** `[west, south, east, north]`, in degrees. */
export type MapBounds = [number, number, number, number];

/** `regions` (MAPS-1b-i fix round 1) fits the regions that hold a value, from their boundary file. */
export type MapFit = "markers" | "none" | "regions" | MapBounds;

export type MapMode = "light" | "dark";

/**
 * The basemap (STU-MAPS MAPS-1b-i). `street` draws our own street map. `outline` draws only the
 * boundary files: the land, the countries, the states and the official outline of India. It asks
 * for no tile, so a map of figures by region costs no call to the street map.
 */
export type MapBasemap = "street" | "outline";

/** The boundary files (`gateway/maps/data/`): three of 11c, and the districts of MAPS-1b-ii. */
export const BOUNDARY_NAMES = ["india-outline", "india-states", "india-districts", "countries"] as const;
export type BoundaryName = (typeof BOUNDARY_NAMES)[number];

/**
 * One request of the part: the closed set of MAPS-1a D4. A `cc-map:` URL of the style parses to
 * one of these, and the transport gets the bytes.
 */
export type MapRequest =
  | { kind: "tile"; z: number; x: number; y: number }
  | { kind: "boundary"; name: BoundaryName }
  | { kind: "glyph"; stack: string; start: number }
  | { kind: "sprite"; name: MapMode; ratio: 1 | 2; ext: "json" | "png" };

/**
 * Gets the bytes of one request. `null` means "no data here": a tile that the street map file does
 * not hold. A throw is a failed request. A page passes `fetchTransport`, and a frame passes the lane
 * of MAPS-1a.
 */
export type MapTransport = (request: MapRequest, signal: AbortSignal) => Promise<ArrayBuffer | null>;

/**
 * The colour tokens that the part reads. A name is the shell token without `--`. A frame reader
 * maps each name to its `--cc-*` token (DESIGN_SYSTEM §5).
 */
export const MAP_TOKENS = [
  "background",
  "foreground",
  "card",
  "muted-foreground",
  "border",
  "primary",
  "info",
  "success",
  "warning",
  "destructive",
  "violet",
  "cat-1",
  "cat-2",
  "cat-3",
  "cat-4",
  "cat-5",
  "cat-6",
  "cat-7",
  "cat-8",
] as const;
export type MapToken = (typeof MAP_TOKENS)[number];

/** Reads one colour token, as CSS. */
export type MapTokens = (name: MapToken) => string;

// ── The shapes of a style, as far as the builders write them ──────────────

export type Expression = unknown[];
export type PropertyValue = string | number | boolean | Expression | Record<string, unknown>;

export interface LayerSpec {
  id: string;
  type: "background" | "fill" | "line" | "circle" | "symbol" | "raster" | "fill-extrusion" | "heatmap" | "hillshade";
  source?: string;
  "source-layer"?: string;
  filter?: Expression;
  minzoom?: number;
  maxzoom?: number;
  layout?: Record<string, PropertyValue>;
  paint?: Record<string, PropertyValue>;
  metadata?: Record<string, unknown>;
}

export interface SourceSpec {
  type: "vector" | "geojson" | "raster";
  [key: string]: unknown;
}

export interface StyleSpec {
  version: 8;
  name?: string;
  metadata?: Record<string, unknown>;
  glyphs?: string;
  sprite?: string;
  sources: Record<string, SourceSpec>;
  layers: LayerSpec[];
}

export interface GeoFeature {
  type: "Feature";
  id?: number | string;
  properties: Record<string, string | number | boolean | null>;
  geometry: { type: "Point"; coordinates: [number, number] } | { type: "LineString"; coordinates: [number, number][] };
}

export interface GeoCollection {
  type: "FeatureCollection";
  features: GeoFeature[];
}

// ── The road route (STU-MAPS MAPS-2 D3 and D4, task 6250) ──────────────────

/** The profiles of a route. The gateway sends `driving-car`, `cycling-regular` or `foot-walking`. */
export const ROUTE_PROFILES = ["car", "bike", "walk"] as const;
export type RouteProfile = (typeof ROUTE_PROFILES)[number];

/** One point of a route. Only these two numbers leave the page: no name, no address, no record text. */
export interface RoutePoint {
  lat: number;
  lng: number;
}

/** The one shape of a route request, for the gateway, the BFF and the lane (D3). */
export interface RouteRequest {
  points: RoutePoint[];
  profile?: RouteProfile;
}

/** One leg: the part of a route between two points that follow each other. */
export interface RouteLeg {
  distance_m: number;
  duration_s: number;
}

/** One turn of a route. `text` and `road` are outside text (OpenStreetMap), so a screen draws them as text. */
export interface RouteStep {
  text: string;
  road: string;
  distance_m: number;
  duration_s: number;
}

/** The result of a route (D4): the same for a screen and for the chat. */
export interface RouteResult {
  /** Whole metres, along the roads. */
  distance_m: number;
  /** Whole seconds. */
  duration_s: number;
  /** An encoded polyline, precision 5, at most 16,000 characters. `decodeLine` reads it. */
  line: string;
  bbox: MapBounds;
  legs: RouteLeg[];
  steps: RouteStep[];
  provider: "openrouteservice" | "own" | "sample";
  /** The time of the lookup, ISO 8601, UTC. */
  at: string;
  attribution: string;
}

// ── The place lookup (STU-MAPS MAPS-3a D3 and MAPS-3b, task 6452) ──────────

/** What a place is. `city` and `district` are centres, so their point is approximate. */
export const PLACE_KINDS = ["pin", "city", "district"] as const;
export type PlaceKind = (typeof PLACE_KINDS)[number];

/** The one shape of a place request, for the gateway, the BFF and the lane. Only this text leaves the page. */
export interface PlaceRequest {
  q: string;
}

/** One place of an answer (MAPS-3a D3). An unknown value is `null`. */
export interface PlaceMatch {
  lat: number;
  lng: number;
  /** The resolved name, such as "Pune, Maharashtra". */
  label: string;
  road: string | null;
  area: string | null;
  city: string | null;
  state: string | null;
  postcode: string | null;
  country: string | null;
  kind: PlaceKind;
  provider: "table" | "sample";
  /** The time of the lookup, ISO 8601, UTC. */
  at: string;
  /** True for a centre: the city or the district, not the place itself. */
  approximate: boolean;
  /** The credit of the source. A screen shows it beside the result. */
  attribution: string;
}

/** The answer of a place lookup (MAPS-3a D3): the same for a screen and for the chat. */
export interface PlaceAnswer {
  /** At most 5 places. The table never picks one of several. */
  matches: PlaceMatch[];
  /** False when no place has the name and each match only starts with it. Such a match is an offer. */
  exact: boolean;
  /** True when the text names a state or a country. */
  country_named: boolean;
  /** The names that mean the same place. */
  names: string[];
  /** The longer names of cities that hold the name. */
  longer: string[];
}
