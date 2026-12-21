"""The map rule of a Studio screen (STU-MAPS MAPS-4, task 6252): the ONE text.

The ``AGENTS.md`` of the outside kit holds it for an org with maps on
(``acb_playbook.kit_zip.maps_section``). MAPS-1b-iii gives the same text to
Mira as ``_STUDIO_MAP_RULES`` (``acb_skills/tool_packs.py``). It must import
this name, so the kit and Mira never teach two rules. The text holds at most
80 words (MAPS-1b D4). It lives here because both packages depend on
``acb_common`` and not on each other.

Fence: ``tests/unit/test_studio_outside_kit.py``.
"""

STUDIO_MAP_RULES = (
    "- MAPS. Show places with `MapView` of `@cc/ui/maps`. Give it `label`, `height` and `markers` of "
    "`{id, lat, lng, label}`, read from a `geo` field. `fit=\"markers\"` fits them, and `onMarkerClick` gets the id. "
    "For a road route, call `useRoute(points)`, pass its `line` in `routes`, and show `RouteSummary`. "
    "Save `distance_m` in a `number`, `duration_s` in a `duration` and `line` in a `longText` field. "
    "Never load a map script or a tile URL.\n"
)
