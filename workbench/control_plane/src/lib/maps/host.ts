/**
 * The host readers of a page (STU-MAPS 11c): the transport and the tokens that a CRM page or the
 * chat passes to `MapView`. A screen frame passes the readers of the kit of MAPS-1a instead.
 */
import { requestPath } from "./requests";
import type { MapRequest, MapToken, MapTransport } from "./types";

/** A failed map request. `status` is the HTTP answer, so MapView can tell a busy answer (429). */
export class MapRequestError extends Error {
  constructor(
    readonly status: number,
    readonly kind: MapRequest["kind"],
  ) {
    super(`map ${kind}: HTTP ${status}`);
  }
}

/**
 * The transport of a page: one same-origin GET of the path of each request. For a tile, 204 and
 * 404 are "no tile here" (MAPS-1a D6), and MapView draws its ancestor. Any other answer that is
 * not 200 fails, with its status, so MapView retries a 429 once.
 */
export const fetchTransport: MapTransport = async (request: MapRequest, signal: AbortSignal) => {
  const res = await fetch(requestPath(request), { signal, credentials: "same-origin" });
  if (res.status === 204 || (request.kind === "tile" && res.status === 404)) return null;
  if (!res.ok) throw new MapRequestError(res.status, request.kind);
  return res.arrayBuffer();
};

/** The tokens of a page: the shell tokens on `<html>`, so mode, density and accent all apply. */
export function shellTokens(name: MapToken): string {
  if (typeof document === "undefined") return "";
  return getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
}
