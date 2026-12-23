/**
 * The map lane of the mock door (STU-MAPS MAPS-4, task 6252).
 *
 * `cc.maps` of a screen, for a local preview and the unit tests of an outside app. It sends no network call. The rules
 * are the ones of Metorite, never a copy: the closed set of a map request (`lib/maps/requests.ts`), the four credits
 * (`lib/maps/words.ts`) and the sample route of the Studio preview (`lib/maps/route.ts`). The kit ships this file as
 * `mock/mapMock.ts`, bundled with those rules by `scripts/build-studio-kit.mjs`.
 *
 *  - `tile` gives a blank tile, and "no data" (204) for a boundary file, a glyph range and a sprite. So the preview of
 *    the app in Studio is the real look at a map.
 *  - `route` gives a straight sample line, with `provider: "sample"`. It is absent when the organization has no routes.
 *  - `place` gives one marked sample place, with `provider: "sample"` (MAPS-3b). It is absent when the organization has
 *    no place search.
 *  - A request outside the closed set, and an unknown credit, get the refusal of the real lane (`door_refused`).
 *
 * The real lane is `ccBridge.ts`, and it sends each request to the gateway, which holds the flags and the caps.
 * Fence: `mockDoor.test.ts` beside it.
 */
import { PLACE_WORDS, placeRequestOf, samplePlaces } from "../../maps/place";
import { MAP_REQUEST_REASON, validRequest } from "../../maps/requests";
import { ROUTE_WORDS, routeRequestOf, straightRoute } from "../../maps/route";
import type { MapRequest, PlaceRequest, RouteRequest } from "../../maps/types";
import { MAP_CREDITS } from "../../maps/words";
import type { MapLane } from "../kit/maps";

/** The twin of `CREDIT_REASON` of `ccBridge.ts`. `mockDoor.test.ts` holds the two equal. */
export const MOCK_CREDIT_REASON = "A map opens only one of its own credit links.";

/** The refusal of the lane, as the SDK of the frame throws it: a code and a reason. */
const refused = (reason: string) => Object.assign(new Error(reason), { code: "door_refused", reason });

/** The `cc.maps` of a mock. *route* and *place* are the `mapsRoute` and the `mapsPlace` of `kit.json`. */
export function createMockMaps(route: boolean, place = false): MapLane {
  return {
    async tile(request: MapRequest) {
      if (!request || !validRequest(request)) throw refused(MAP_REQUEST_REASON);
      return request.kind === "tile" ? { status: 200, bytes: new ArrayBuffer(0) } : { status: 204 };
    },
    async openCredit(name: string) {
      if (!MAP_CREDITS.some((c) => c.name === name)) throw refused(MOCK_CREDIT_REASON);
      return null;
    },
    ...(route
      ? {
          async route(request: RouteRequest) {
            const checked = routeRequestOf(request);
            if (!checked) throw refused(ROUTE_WORDS.bad);
            return straightRoute(checked);
          },
        }
      : {}),
    ...(place
      ? {
          async place(request: PlaceRequest) {
            const checked = placeRequestOf(request);
            if (!checked) throw refused(PLACE_WORDS.bad);
            return samplePlaces(checked);
          },
        }
      : {}),
  };
}
