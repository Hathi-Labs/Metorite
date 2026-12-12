/**
 * The host readers of a page (STU-MAPS 11c): the transport and the tokens that a CRM page or the
 * chat passes to `MapView`. A screen frame passes the readers of the kit of MAPS-1a instead.
 */
import { requestPath } from "./requests";
import type { MapRequest, MapToken, MapTransport } from "./types";

/**
 * A failed map request. `status` is the HTTP answer. `retryAfterMs` is the `Retry-After` of a 429,
 * so the tile loader waits that long before its one retry (`retryDelay` of `tileLoader.ts`).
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
