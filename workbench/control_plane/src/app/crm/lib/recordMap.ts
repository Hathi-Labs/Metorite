// ── The place on a record page (CRX rung 11e, task 6244) ───────────────────
//
// `crm_complete.md` section 18. The pure rules of the small map of the Place
// group, and of "Customers nearby". They live apart from `places.ts`, because
// `urlState.ts` and `map.ts` both import that file.
// Fence: `components/recordPlaceMap.test.tsx`.

import { pushOnPlainClick } from "./history";
import { PLACE_ZOOM } from "./map";
import type { Place } from "./places";
import { parseView, viewHref } from "./urlState";

export type MapPoint = { lat: number; lng: number };

/** The point of a place, or null. A place with half a point has none. */
export function placePoint(place: Place | null): MapPoint | null {
  if (!place || place.lat === null || place.lng === null) return null;
  return { lat: place.lat, lng: place.lng };
}

/**
 * The Companies list in the Map layout, centred on the point. It starts from
 * the blank view, so no filter, saved view or open record of the screen travels.
 */
export function nearbyHref(point: MapPoint): string {
  return viewHref({
    ...parseView(""),
    tab: "organizations",
    layout: "map",
    mapView: { lat: point.lat, lng: point.lng, zoom: PLACE_ZOOM },
  });
}

/**
 * The click of "Customers nearby". A plain click changes the view with no
 * server request, and then tells the page. A map that is on screen reads its
 * camera from the address once, so the page must draw it again (`onNearby`).
 * A click with a modifier opens a new tab and tells nothing.
 */
export function followNearby(
  event: Parameters<typeof pushOnPlainClick>[0],
  href: string,
  onNearby?: () => void,
  history?: Parameters<typeof pushOnPlainClick>[2],
): void {
  if (pushOnPlainClick(event, href, history)) onNearby?.();
}
