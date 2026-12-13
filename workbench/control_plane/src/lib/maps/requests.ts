/**
 * The grammar of a map request (STU-MAPS 11c, MAPS-1a D4).
 *
 * Each URL of the style uses the `cc-map:` scheme. MapView registers that scheme with MapLibre,
 * parses each URL here into one request of a closed set, and gives the request to its transport.
 * A URL outside the set parses to `null`, and the part refuses it with no fetch. The lane of a
 * screen frame (MAPS-1a) checks the same set.
 *
 *   cc-map://tiles/{z}/{x}/{y}                    -> /api/maps/tiles/{z}/{x}/{y}
 *   cc-map://boundary/{name}                      -> /api/maps/boundary/{name}
 *   cc-map://glyphs/{font stack}/{a}-{a+255}.pbf  -> /maps/glyphs/{font stack}/{a}-{a+255}.pbf
 *   cc-map://sprites/{light|dark}[@2x].{json|png} -> /maps/sprites/{name}[@2x].{ext}
 *
 * The two `/api/maps/` paths are the routes of MAPS-1a. The `/maps/` paths are the static files of
 * 11c under `public/maps/`. So each call goes to our own host.
 */
import { BOUNDARY_NAMES, type BoundaryName, type MapRequest } from "./types";

export const MAP_SCHEME = "cc-map";

/** The zoom range of the street map file (`scripts/maps-street-map.mjs`, `TILE_MAX_ZOOM`). */
export const TILE_MAX_ZOOM = 15;

/** The font stacks that the styles name. `styles.test.ts` holds this list to the styles. */
export const FONT_STACKS = [
  "Noto Sans Devanagari Regular v1",
  "Noto Sans Italic",
  "Noto Sans Medium",
  "Noto Sans Regular",
] as const;

const TILE = /^cc-map:\/\/tiles\/(\d{1,2})\/(\d{1,5})\/(\d{1,5})$/;
const BOUNDARY = /^cc-map:\/\/boundary\/([a-z-]+)$/;
const GLYPH = /^cc-map:\/\/glyphs\/([^/]+)\/(\d{1,5})-(\d{1,5})\.pbf$/;
const SPRITE = /^cc-map:\/\/sprites\/(light|dark)(@2x)?\.(json|png)$/;

/** True for a tile in the range of the street map file. */
export function validTile(z: number, x: number, y: number): boolean {
  const n = 2 ** z;
  return [z, x, y].every(Number.isInteger) && z >= 0 && z <= TILE_MAX_ZOOM && x >= 0 && x < n && y >= 0 && y < n;
}

/** The request of one `cc-map:` URL, or `null` for a URL outside the closed set. */
export function parseMapUrl(url: string): MapRequest | null {
  let m = TILE.exec(url);
  if (m) {
    const [z, x, y] = [Number(m[1]), Number(m[2]), Number(m[3])];
    return validTile(z, x, y) ? { kind: "tile", z, x, y } : null;
  }
  m = BOUNDARY.exec(url);
  if (m) {
    return (BOUNDARY_NAMES as readonly string[]).includes(m[1]) ? { kind: "boundary", name: m[1] as BoundaryName } : null;
  }
  m = GLYPH.exec(url);
  if (m) {
    let stack: string;
    try {
      stack = decodeURIComponent(m[1]);
    } catch {
      return null;
    }
    const start = Number(m[2]);
    const end = Number(m[3]);
    const known = (FONT_STACKS as readonly string[]).includes(stack);
    return known && start % 256 === 0 && start <= 65280 && end === start + 255 ? { kind: "glyph", stack, start } : null;
  }
  m = SPRITE.exec(url);
  if (m) {
    return { kind: "sprite", name: m[1] as "light" | "dark", ratio: m[2] ? 2 : 1, ext: m[3] as "json" | "png" };
  }
  return null;
}

/** True for a request of the closed set, checked part by part (a request can come from a frame). */
export function validRequest(r: MapRequest): boolean {
  switch (r.kind) {
    case "tile":
      return validTile(r.z, r.x, r.y);
    case "boundary":
      return (BOUNDARY_NAMES as readonly string[]).includes(r.name);
    case "glyph":
      return (FONT_STACKS as readonly string[]).includes(r.stack) && Number.isInteger(r.start) && r.start % 256 === 0 && r.start >= 0 && r.start <= 65280;
    case "sprite":
      return (r.name === "light" || r.name === "dark") && (r.ratio === 1 || r.ratio === 2) && (r.ext === "json" || r.ext === "png");
    default:
      return false;
  }
}

/**
 * The path on our own host that serves a request. It checks the request itself, so a name or a
 * number from outside the closed set never reaches a path: no `..`, no zoom past the file.
 */
export function requestPath(r: MapRequest): string {
  if (!validRequest(r)) throw new Error(`MapView refused a map request outside the closed set: ${JSON.stringify(r)}`);
  switch (r.kind) {
    case "tile":
      return `/api/maps/tiles/${r.z}/${r.x}/${r.y}`;
    case "boundary":
      return `/api/maps/boundary/${r.name}`;
    case "glyph":
      return `/maps/glyphs/${encodeURIComponent(r.stack)}/${r.start}-${r.start + 255}.pbf`;
    case "sprite":
      return `/maps/sprites/${r.name}${r.ratio === 2 ? "@2x" : ""}.${r.ext}`;
  }
}

/** The `cc-map:` URL of a boundary file, for a GeoJSON source of the style. */
export function boundaryUrl(name: BoundaryName): string {
  return `${MAP_SCHEME}://boundary/${name}`;
}

/**
 * The reasons of two refusals of the lane of a screen frame (MAPS-1a D4). They live here, in pure code, so the
 * dispatcher (`ccBridge.ts`) gives them and the kit (`lib/studio/kit/maps.tsx`) reads them. A frame reads a refusal
 * by its code and its reason only.
 */
/** A request outside the closed set of this file. The kit reads it as a 400. */
export const MAP_REQUEST_REASON = "A map asks for a tile, a boundary file, a glyph range or a sprite of the street map.";
/** The parent could not send the request, such as on a dropped connection. The kit reads it as a fetch that threw. */
export const MAP_FETCH_REASON = "The street map did not answer.";

/** The path of the MapLibre worker of a page (`public/maps/`, written by `scripts/maps-styles.mjs`). */
export const PAGE_WORKER_PATH = "/maps/maplibre-gl-worker.mjs";

/**
 * A failed map request. `status` is the HTTP answer. `retryAfterMs` is the `Retry-After` of a 429,
 * so the tile loader waits that long before its one retry (`retryDelay` of `tileLoader.ts`).
 *
 * It lives here, in pure code, so the transport of a page (`host.ts`) and the lane transport of a
 * screen frame (`lib/studio/kit/maps.tsx`, MAPS-1a D4) throw the same error for the same answer.
 */
export class MapRequestError extends Error {
  constructor(
    readonly status: number,
    readonly kind: MapRequest["kind"],
    readonly retryAfterMs?: number,
  ) {
    super(`map ${kind}: HTTP ${status}`);
  }
}
