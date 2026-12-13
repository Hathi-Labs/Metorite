"""STU-MAPS MAPS-2 done-when 11: one LIVE road route from hosted openrouteservice (HeiGIT).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-2 D2 to D5 and done-when 11.

``tests/unit/test_maps_route.py`` fakes ``outbound_guard.request_https`` with answers built from the
public docs. This script is the half that checks the real service: the host, the header of the
key, the path of the profile and the field names of the answer. It runs the REAL adapter
(``gateway.maps.openrouteservice.lookup``) through the real guard, for two points in Bengaluru.

It spends ONE lookup of the key, and it needs the key. It reads ``MAPS_ORS_API_KEY`` from the
environment and never prints it. Only the two coordinates below leave this machine. Run it by hand
after the owner gives the key (an OWNER-GATE step), never in CI::

    MAPS_ORS_API_KEY=... uv run python tests/live/live_maps_route.py

It exits 0 when the route has the shape of D4, 1 when a check fails, and 2 with no key.
"""

import asyncio
import os
import sys
from datetime import UTC, datetime

sys.path.insert(0, os.environ.get("LIVE_GATEWAY_PATH", "apps/services/gateway"))

from gateway.maps import line as route_line
from gateway.maps import openrouteservice as ors

#: MG Road metro and Lalbagh West Gate, Bengaluru: about 4 km by road.
POINTS = [(12.975601, 77.606543), (12.950743, 77.584777)]
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


async def main() -> int:
    key = os.environ.get("MAPS_ORS_API_KEY", "").strip()
    if not key:
        print("MAPS_ORS_API_KEY is not set. Nothing was sent.")
        return 2
    try:
        result = await ors.lookup(POINTS, "car", key, datetime.now(UTC))
    except ors.RouteFailed as failed:
        # The kind and the status only: never the body, which can hold the coordinates.
        print(f"FAIL the service gave no route: kind={failed.kind} status={failed.status}")
        return 1
    check(set(result) == {"distance_m", "duration_s", "line", "bbox", "legs", "steps", "provider", "at",
                          "attribution"}, "the result has the keys of D4")
    check(2_000 <= result["distance_m"] <= 10_000, f"the road distance is near 4 km ({result['distance_m']} m)")
    check(60 <= result["duration_s"] <= 3_600, f"the drive time is plausible ({result['duration_s']} s)")
    check(len(result["legs"]) == 1, "two points give one leg")
    check(0 < len(result["steps"]) <= ors.MAX_STEPS, f"the steps have text ({len(result['steps'])} steps)")
    check(any(s["road"] for s in result["steps"]), "at least one step names a road")
    pts = route_line.decode(result["line"])
    check(len(pts) >= 2 and len(result["line"]) <= route_line.MAX_LINE_CHARS, "the line decodes and fits")
    west, south, east, north = result["bbox"]
    check(77.5 < west < east < 77.7 and 12.9 < south < north < 13.0, "the box is in Bengaluru")
    check(result["provider"] == "openrouteservice", "the provider is openrouteservice")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
