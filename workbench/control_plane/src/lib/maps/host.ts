/**
 * The host readers of a page (STU-MAPS 11c): the transport and the tokens that a CRM page or the
 * chat passes to `MapView`. A screen frame passes the readers of the kit of MAPS-1a instead.
 */
import { requestPath } from "./requests";
import type { MapRequest, MapToken, MapTransport } from "./types";

/**
 * The transport of a page: one same-origin GET of the path of each request. 204 is "no tile here"
 * (MAPS-1a D6). Any other answer that is not 200 is a failed request.
 */
export const fetchTransport: MapTransport = async (request: MapRequest, signal: AbortSignal) => {
  const res = await fetch(requestPath(request), { signal, credentials: "same-origin" });
  if (res.status === 204) return null;
  if (!res.ok) throw new Error(`map ${request.kind}: HTTP ${res.status}`);
  return res.arrayBuffer();
};

/** The tokens of a page: the shell tokens on `<html>`, so mode, density and accent all apply. */
export function shellTokens(name: MapToken): string {
  if (typeof document === "undefined") return "";
  return getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
}
