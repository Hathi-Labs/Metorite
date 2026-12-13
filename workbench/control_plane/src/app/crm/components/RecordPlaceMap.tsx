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
 * - A map key on the focused canvas stops before the engine reads it.
 */

import { useMemo, type KeyboardEvent } from "react";

import Button from "@/components/ui/Button";
import MapView from "@/components/ui/MapView";
import { fetchTransport, shellTokens } from "@/lib/maps/host";

import { pushOnPlainClick } from "../lib/history";
import { PLACE_ZOOM } from "../lib/map";
import { nearbyHref, type MapPoint } from "../lib/recordMap";

/** The height of the part, in px: its least one (`lib/maps/geo.ts`). */
const HEIGHT = 160;

/** The keys that the engine reads to move or zoom a map. `j` and `k` pass. */
const MAP_KEYS = new Set(["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "+", "=", "-", "_"]);

function stopMapKeys(event: KeyboardEvent) {
  if (MAP_KEYS.has(event.key) && (event.target as HTMLElement).tagName === "CANVAS") event.stopPropagation();
}

export default function RecordPlaceMap({
  point,
  approximate,
  label,
}: {
  point: MapPoint;
  /** True when the point is not the record's own: the pin draws hollow. */
  approximate: boolean;
  /** The place line, for the accessible name of the map. */
  label: string;
}) {
  const { lat, lng } = point;
  // Held stable, so a render of the sheet draws no new style.
  const markers = useMemo(() => [{ id: "record", lat, lng, approximate }], [lat, lng, approximate]);
  const href = nearbyHref(point);

  return (
    <div data-record-place-map="" className="mt-2 space-y-1">
      <div
        data-record-place-still=""
        onKeyDownCapture={stopMapKeys}
        className="pointer-events-none [&_[role=alert]]:pointer-events-auto [&_div:has(>[aria-label='Zoom_in'])]:hidden"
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
        onClick={(event) => pushOnPlainClick(event, href)}
      >
        Customers nearby
      </Button>
    </div>
  );
}
