/**
 * The pure rules of a road route (STU-MAPS MAPS-2 D3, D4 and D6, task 6250).
 *
 * - `routeRequestOf` checks a request and keeps only the two numbers of each point. The parent of a screen frame
 *   runs it before any call, so no name, no address and no record text leaves the page.
 * - `routeResultOf` checks the answer of the BFF, so a screen gets the shape of D4 or an error.
 * - `straightRoute` is the sample route of a preview door: a straight line, with `provider: "sample"`. No preview
 *   asks the route service.
 * - `MapRouteError` carries the plain sentence of a refusal. It has none of the words of a reason for the author
 *   (`DEV_REASON_SOURCE`), so the screen shows it to the member.
 *
 * The gateway keeps the twins of the limits (`gateway/routes/maps.py`). It imports no engine.
 */
import { boundsOf, encodeLine } from "./geo";
import { ROUTE_PROFILES, type MapBounds, type RouteLeg, type RoutePoint, type RouteProfile, type RouteRequest, type RouteResult } from "./types";

/** The points of a route (D3): 2 to 25. The twin of `_MIN_POINTS` and `_MAX_POINTS` of the gateway. */
export const ROUTE_MIN_POINTS = 2;
export const ROUTE_MAX_POINTS = 25;
/** The longest line of a result (D4). */
export const ROUTE_LINE_MAX = 16_000;
/** The words of a sample route. A preview asks no route service. */
export const SAMPLE_ATTRIBUTION = "Sample straight line. The preview asks no route service.";
/** The speeds of a sample route, in km/h: a rough time, only for the preview. */
const SAMPLE_KMH: Record<RouteProfile, number> = { car: 40, bike: 15, walk: 5 };
const EARTH_KM = 6371.0088;

/** The plain words of a route that fails, in the words of DESIGN_SYSTEM §10. */
export const ROUTE_WORDS = {
  off: "Road routes are not turned on for this company. An admin can turn them on.",
  failed: "No road route came back. Try again in a minute.",
  bad: "A route needs 2 to 25 points on the map, each with a latitude and a longitude.",
  noRoute: "This page gets no road route.",
  busy: "Routes are busy. Wait a moment, then try again.",
  replaced: "A newer route of this screen took its place.",
} as const;

/**
 * The road route of a door of the PARENT page (D6). Only the parent calls it, from `maps.route` of a screen frame,
 * with a request that `routeRequestOf` checked. The real door of a live app posts to `/api/maps/route`
 * (`fetchRoute`). Each preview door answers a straight sample line (`sampleRoute`), so a preview never spends a
 * lookup. A door with none gives a screen no route.
 *
 * It is a part of its own, and not a member of `StudioDataDoor`, so the door type of the outside kit does not change
 * (MAPS-4 owns that kit).
 */
export interface RouteDoor {
  route?(request: RouteRequest): Promise<RouteResult>;
}

/** A refusal of a route, with its HTTP status, its code and a plain sentence. */
export class MapRouteError extends Error {
  readonly status: number;
  readonly code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "MapRouteError";
    this.status = status;
    this.code = code;
  }
}

function coordinate(value: unknown, limit: number): number | null {
  if (typeof value !== "number" || !Number.isFinite(value) || Math.abs(value) > limit) return null;
  return Math.round(value * 1e6) / 1e6;
}

/**
 * A route request with only `{lat, lng}` for each point (at 6 decimals) and a known profile, or `null` for a request
 * outside the grammar of D3. A point may carry other keys, such as the `id` and the `label` of a marker: they stay
 * here, and only the two numbers go on.
 */
export function routeRequestOf(raw: unknown): RouteRequest | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const r = raw as { points?: unknown; profile?: unknown };
  const profile = r.profile === undefined || r.profile === null ? "car" : r.profile;
  if (typeof profile !== "string" || !(ROUTE_PROFILES as readonly string[]).includes(profile)) return null;
  if (!Array.isArray(r.points) || r.points.length < ROUTE_MIN_POINTS || r.points.length > ROUTE_MAX_POINTS) return null;
  const points: RoutePoint[] = [];
  for (const p of r.points as unknown[]) {
    if (!p || typeof p !== "object") return null;
    const lat = coordinate((p as { lat?: unknown }).lat, 90);
    const lng = coordinate((p as { lng?: unknown }).lng, 180);
    if (lat === null || lng === null) return null;
    points.push({ lat, lng });
  }
  return { points, profile: profile as RouteProfile };
}

function wholeNumber(v: unknown): v is number {
  return typeof v === "number" && Number.isFinite(v) && v >= 0;
}

function legsOf(v: unknown): RouteLeg[] | null {
  if (!Array.isArray(v)) return null;
  const out: RouteLeg[] = [];
  for (const l of v) {
    if (!l || typeof l !== "object" || !wholeNumber(l.distance_m) || !wholeNumber(l.duration_s)) return null;
    out.push({ distance_m: l.distance_m, duration_s: l.duration_s });
  }
  return out;
}

/** The result of D4 from an answer of the BFF, or `null` for an answer of another shape. */
export function routeResultOf(raw: unknown): RouteResult | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const r = raw as Record<string, unknown>;
  if (!wholeNumber(r.distance_m) || !wholeNumber(r.duration_s)) return null;
  if (typeof r.line !== "string" || r.line.length > ROUTE_LINE_MAX) return null;
  if (!Array.isArray(r.bbox) || r.bbox.length !== 4 || !r.bbox.every((n) => typeof n === "number" && Number.isFinite(n))) return null;
  if (r.provider !== "openrouteservice" && r.provider !== "own" && r.provider !== "sample") return null;
  const legs = legsOf(r.legs);
  if (!legs || !Array.isArray(r.steps) || typeof r.at !== "string" || typeof r.attribution !== "string") return null;
  const steps = (r.steps as unknown[]).filter((s): s is Record<string, unknown> => !!s && typeof s === "object").map((s) => ({
    text: typeof s.text === "string" ? s.text : "",
    road: typeof s.road === "string" ? s.road : "",
    distance_m: wholeNumber(s.distance_m) ? s.distance_m : 0,
    duration_s: wholeNumber(s.duration_s) ? s.duration_s : 0,
  }));
  return {
    distance_m: r.distance_m,
    duration_s: r.duration_s,
    line: r.line,
    bbox: r.bbox as MapBounds,
    legs,
    steps,
    provider: r.provider,
    at: r.at,
    attribution: r.attribution,
  };
}

/** The great-circle distance between two points, in km. */
export function legKm(a: RoutePoint, b: RoutePoint): number {
  const rad = Math.PI / 180;
  const h =
    Math.sin(((b.lat - a.lat) * rad) / 2) ** 2 +
    Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(((b.lng - a.lng) * rad) / 2) ** 2;
  return 2 * EARTH_KM * Math.asin(Math.min(1, Math.sqrt(h)));
}

/**
 * The sample route of a preview door (D6): a straight line through the points, with the great-circle distance, a
 * rough time and no step. `provider` is `sample`, so a screen can tell it from a real route.
 */
export function straightRoute(request: RouteRequest, now: Date = new Date()): RouteResult {
  const kmh = SAMPLE_KMH[request.profile ?? "car"];
  const legs: RouteLeg[] = [];
  for (let i = 1; i < request.points.length; i += 1) {
    const km = legKm(request.points[i - 1], request.points[i]);
    legs.push({ distance_m: Math.round(km * 1000), duration_s: Math.round((km / kmh) * 3600) });
  }
  const pairs = request.points.map((p) => [p.lng, p.lat] as [number, number]);
  return {
    distance_m: legs.reduce((s, l) => s + l.distance_m, 0),
    duration_s: legs.reduce((s, l) => s + l.duration_s, 0),
    line: encodeLine(pairs),
    bbox: boundsOf(pairs) ?? [0, 0, 0, 0],
    legs,
    steps: [],
    provider: "sample",
    at: now.toISOString().replace(/\.\d{3}Z$/, "Z"),
    attribution: SAMPLE_ATTRIBUTION,
  };
}

/** The sample route of a preview door, as a door method: it checks the request as the parent does. */
export async function sampleRoute(request: RouteRequest): Promise<RouteResult> {
  const checked = routeRequestOf(request);
  if (!checked) throw new MapRouteError(400, "bad_map_request", ROUTE_WORDS.bad);
  return straightRoute(checked);
}
