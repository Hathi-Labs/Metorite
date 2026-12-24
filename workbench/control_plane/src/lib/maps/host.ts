/**
 * The host readers of a page (STU-MAPS 11c): the transport and the tokens that a CRM page or the
 * chat passes to `MapView`. A screen frame passes the readers of the kit of MAPS-1a instead.
 */
import { MapPlaceError, PLACE_WORDS, placeAnswerOf } from "./place";
import { MapRequestError, requestPath } from "./requests";
import { MapRouteError, ROUTE_WORDS, routeResultOf } from "./route";
import type { MapRequest, MapToken, MapTransport, PlaceAnswer, PlaceRequest, RouteRequest, RouteResult } from "./types";

// The one error of a failed map request. It lives in `requests.ts`, so the kit of a frame reads it too.
export { MapRequestError };

/** The `Retry-After` header in ms: a count of seconds, or an HTTP date. `undefined` when absent or bad. */
export function retryAfterMs(header: string | null, now = Date.now()): number | undefined {
  if (!header) return undefined;
  const text = header.trim();
  if (/^\d+$/.test(text)) return Number(text) * 1000;
  const at = Date.parse(text);
  return Number.isFinite(at) ? Math.max(0, at - now) : undefined;
}

/**
 * The transport of a page: one same-origin GET of the path of each request (MAPS-1a D6).
 *
 * - 204 is "no tile here": the file does not hold the tile, and MapView draws its ancestor.
 * - 404 fails. For a tile it means that the org has neither map flag, so MapView shows the failed
 *   state. It is never a missing tile.
 * - Any other answer that is not 200 fails with its status, and a 429 carries its `Retry-After`.
 */
export const fetchTransport: MapTransport = async (request: MapRequest, signal: AbortSignal) => {
  const res = await fetch(requestPath(request), { signal, credentials: "same-origin" });
  if (res.status === 204) return null;
  if (!res.ok) throw new MapRequestError(res.status, request.kind, retryAfterMs(res.headers.get("Retry-After")));
  return res.arrayBuffer();
};

/** The tokens of a page: the shell tokens on `<html>`, so mode, density and accent all apply. */
export function shellTokens(name: MapToken): string {
  if (typeof document === "undefined") return "";
  return getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
}

/** The plain sentence of a refusal of the gateway, or the words of its status. */
function routeRefusal(status: number, body: unknown): MapRouteError {
  const detail = (body as { detail?: { code?: unknown; message?: unknown } } | null)?.detail;
  const code = typeof detail?.code === "string" ? detail.code : `http_${status}`;
  if (status === 404) return new MapRouteError(404, "maps_route_off", ROUTE_WORDS.off);
  const message = typeof detail?.message === "string" && detail.message.length <= 200 ? detail.message : undefined;
  return new MapRouteError(status, code, message ?? (status === 429 ? ROUTE_WORDS.busy : ROUTE_WORDS.failed));
}

/**
 * One road route through the BFF (STU-MAPS MAPS-2 D6): a same-origin POST of `{points, profile}` to
 * `/api/maps/route`. The request holds only the two numbers of each point (`routeRequestOf`). It gives the result of
 * D4, or throws a `MapRouteError` with the plain sentence of the gateway. Only the real door of a live app calls it
 * (`createRealDoor`). No preview door does.
 */
export async function fetchRoute(request: RouteRequest, fetchImpl: typeof fetch = fetch): Promise<RouteResult> {
  let res: Response;
  try {
    res = await fetchImpl("/api/maps/route", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ points: request.points.map((p) => ({ lat: p.lat, lng: p.lng })), profile: request.profile ?? "car" }),
    });
  } catch {
    throw new MapRouteError(0, "maps_unreachable", ROUTE_WORDS.failed);
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw routeRefusal(res.status, body);
  const result = routeResultOf(body);
  if (!result) throw new MapRouteError(502, "maps_upstream", ROUTE_WORDS.failed);
  return result;
}

/** The plain sentence of a refused place lookup. A 503 names a count that a member cannot act on, so it has our words. */
function placeRefusal(status: number, body: unknown): MapPlaceError {
  const detail = (body as { detail?: { code?: unknown; message?: unknown } } | null)?.detail;
  const code = typeof detail?.code === "string" ? detail.code : `http_${status}`;
  if (status === 404) return new MapPlaceError(404, "maps_place_off", PLACE_WORDS.off);
  if (status === 503) return new MapPlaceError(503, code, PLACE_WORDS.busy);
  const message = typeof detail?.message === "string" && detail.message.length <= 200 ? detail.message : undefined;
  return new MapPlaceError(status, code, message ?? (status === 429 ? PLACE_WORDS.busy : PLACE_WORDS.failed));
}

/**
 * The places of one name or PIN code through the BFF (STU-MAPS MAPS-3b D4): a same-origin POST of `{q}` to
 * `/api/maps/place`. ⚠️ The text goes in the body only, never in the URL, and no error holds it. It gives the answer of
 * MAPS-3a D3, or throws a `MapPlaceError` with a plain sentence. Only the real door of a live app calls it
 * (`createRealDoor`). No preview door does.
 */
export async function fetchPlace(request: PlaceRequest, fetchImpl: typeof fetch = fetch): Promise<PlaceAnswer> {
  let res: Response;
  try {
    res = await fetchImpl("/api/maps/place", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ q: request.q }),
    });
  } catch {
    throw new MapPlaceError(0, "maps_unreachable", PLACE_WORDS.failed);
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw placeRefusal(res.status, body);
  const answer = placeAnswerOf(body);
  if (!answer) throw new MapPlaceError(502, "maps_upstream", PLACE_WORDS.failed);
  return answer;
}
