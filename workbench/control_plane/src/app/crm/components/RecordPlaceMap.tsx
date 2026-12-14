"use client";

/**
 * The small map of the Place group (CRX rung 11e, task 6244), for an org on
 * `CRM_MAP_ORGS`: one pin on the one map part (`components/ui/MapView.tsx`),
 * and "Customers nearby" under it.
 *
 * The map is still. It is a picture of where the record is, inside a sheet that
 * scrolls, so a drag, a pinch or the wheel over it must scroll the sheet:
 *
 * - The box takes no pointer. The credit links of the part take it back by
 *   themselves, and the failed state takes it back here, for Try again.
 * - The zoom buttons of the part are hidden.
 * - The canvas leaves the Tab order, so no key reaches the engine.
 * - While the part loads or fails, the canvas is hidden. Else the pin shows
 *   through the state, over its words.
 */

import { useEffect, useMemo, useRef } from "react";

import Button from "@/components/ui/Button";
import MapView from "@/components/ui/MapView";
import { fetchTransport, shellTokens } from "@/lib/maps/host";

import { PLACE_ZOOM } from "../lib/map";
import { followNearby, nearbyHref, type MapPoint } from "../lib/recordMap";

/** The height of the part, in px: its least one (`lib/maps/geo.ts`). */
const HEIGHT = 160;

export default function RecordPlaceMap({
  point,
  approximate,
  label,
  onNearby,
}: {
  point: MapPoint;
  /** True when the point is not the record's own: the pin draws hollow. */
  approximate: boolean;
  /** The place line, for the accessible name of the map. */
  label: string;
  /** The member pressed "Customers nearby", and the address now holds that view. */
  onNearby?: () => void;
}) {
  const { lat, lng } = point;
  // Held stable, so a render of the sheet draws no new style.
  const markers = useMemo(() => [{ id: "record", lat, lng, approximate }], [lat, lng, approximate]);
  const href = nearbyHref(point);

  // The engine makes its canvas after the first draw, and again on Try again.
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const leaveTabOrder = () => el.querySelectorAll("canvas").forEach((c) => (c.tabIndex = -1));
    leaveTabOrder();
    const watch = new MutationObserver(leaveTabOrder);
    watch.observe(el, { childList: true, subtree: true });
    return () => watch.disconnect();
  }, []);

  return (
    <div data-record-place-map="" className="mt-2 space-y-1">
      <div
        ref={box}
        data-record-place-still=""
        className="pointer-events-none [&_[role=alert]]:pointer-events-auto [&_div:has(>[aria-label='Zoom_in'])]:hidden [&_[data-map-phase=failed]_canvas]:invisible [&_[data-map-phase=loading]_canvas]:invisible"
      >
        <MapView
          transport={fetchTransport}
          tokens={shellTokens}
          markers={markers}
          cluster={false}
          view={{ lat, lng, zoom: PLACE_ZOOM }}
          fit="none"
          height={HEIGHT}
          label={`Map of ${label}`}
        />
      </div>
      <Button
        variant="text"
        size="none"
        icon="MapPin"
        className="gap-1 text-xs"
        href={href}
        // A plain click changes the view with no server request (`history.ts`).
        onClick={(event) => followNearby(event, href, onNearby)}
      >
        Customers nearby
      </Button>
    </div>
  );
}
