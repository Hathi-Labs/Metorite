"""The switches of the map (STU-MAPS MAPS-1a D1, task 6249).

``MAPS_ORGS`` opens the map of a Studio screen and of the chat.
``CRM_MAP_ORGS`` opens the map of the CRM (CRX 11d to 11g,
``crm_complete.md`` §18). ``MAPS_ROUTE_ORGS`` opens the road route of a
Studio screen (MAPS-2 D1, task 6250). ``MAPS_PLACE_ORGS`` opens a place name
in the chat (MAPS-3a D1, task 6251) and in a Studio screen (MAPS-3b D1, task
6452). Each is a comma list of organization ids. ``*``
opens every org, and empty opens none. The default is OFF. The readers run on
each call, so a reload of the settings (SIGHUP) takes effect with no restart
(``docs/flag_reload.md``).

The tile and boundary routes of ``/maps`` (``gateway/routes/maps.py``) open
for an org on either list (:func:`tiles_on`). A tile holds no data of the org,
so the two callers share one transport.

The org comes from the session, never from request input (R5).
A fault reads as off.
"""

from __future__ import annotations

import functools


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def _listed(field: str, organization_id: str | None) -> bool:
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), field, "") or "")
    except Exception:  # never open a map after a fault of the settings read
        return False
    listed = _parse_orgs(raw)
    return "*" in listed or org in listed


def maps_on(organization_id: str | None) -> bool:
    """True when ``MAPS_ORGS`` holds the org, or holds ``*``. Default OFF.

    The shell fact ``studio_maps`` asks it, beside ``code_first_on``."""
    return _listed("maps_orgs", organization_id)


def crm_map_on(organization_id: str | None) -> bool:
    """True when ``CRM_MAP_ORGS`` holds the org, or holds ``*``. Default OFF.

    The one reader of the field. ``gateway.routes.crm.flags.map_allowed`` asks
    it, beside the places of the CRM (CRX 11d), and :func:`tiles_on` asks it
    for the tile routes."""
    return _listed("crm_map_orgs", organization_id)


def tiles_on(organization_id: str | None) -> bool:
    """True when ``CRM_MAP_ORGS`` or ``MAPS_ORGS`` holds the org, or holds
    ``*``. Default OFF. The tile and boundary routes of ``/maps`` read it."""
    return crm_map_on(organization_id) or maps_on(organization_id)


def route_on(organization_id: str | None) -> bool:
    """True when ``MAPS_ROUTE_ORGS`` holds the org, or holds ``*``, AND the
    tiles are on for it (:func:`tiles_on`). Default OFF (STU-MAPS MAPS-2 D1).

    A route sends the coordinates of its points to a hosted router, so the
    routes have their own flag, and its flip is the owner's. The route needs
    the tiles too, so a route never shows on a map that cannot draw.
    ``POST /maps/route`` reads it, and the shell fact ``studio_maps_route``
    asks it beside ``maps_on`` and ``code_first_on``."""
    return _listed("maps_route_orgs", organization_id) and tiles_on(organization_id)


def place_on(organization_id: str | None) -> bool:
    """True when ``MAPS_PLACE_ORGS`` holds the org, or holds ``*``, AND the
    tiles are on for it (:func:`tiles_on`). Default OFF (STU-MAPS MAPS-3a D1).

    A place name becomes a point from the PIN and city table of the gateway
    (``gateway.places_data``), so nothing leaves Metorite and the flip is not
    owner-only. ``POST /maps/place``, the pack filter of ``map_place`` and the
    place form of ``show_map`` and ``map_route`` read it. The shell fact
    ``studio_maps_place``, the rule of Mira and the outside kit ask it beside
    ``maps_on`` and ``code_first_on`` (MAPS-3b)."""
    return _listed("maps_place_orgs", organization_id) and tiles_on(organization_id)
