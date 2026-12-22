"""The map rule of a Studio screen (STU-MAPS MAPS-4, task 6252): the ONE text.

The ``AGENTS.md`` of the outside kit holds it for an org with maps on
(``acb_playbook.kit_zip.maps_section``). Mira gets the same text as
``_STUDIO_MAP_RULES`` (``acb_skills/tool_packs.py``, MAPS-1b-iii, task 6432),
which imports this name. So the kit and Mira never teach two rules. The text
holds at most 80 words (MAPS-1b D4). The first line opens the two dark imports
of ``SCREEN_VENDOR_IMPORTS``, because the IMPORTS rule of Mira names neither.
It lives here because both packages depend on ``acb_common`` and not on each
other.

Fences: ``tests/unit/test_studio_outside_kit.py`` and
``tests/unit/test_studio_code_tools.py``.
"""

STUDIO_MAP_RULES = (
    "- MAPS. A file may also import `@cc/ui/maps` and its engine `maplibre-gl`. "
    "Show places with `MapView`. Give it `label`, `height` and `markers` of "
    "`{id, lat, lng, label}`, read from a `geo` field. `fit=\"markers\"` fits them, and `onMarkerClick` gets the id. "
    "For a road route, `useRoute(points)` gives `{result,error}`. "
    "Pass `routes={result?[{id:\"route\",line:result.line}]:[]}`, show `RouteSummary` with `result={result}`, and `error`. "
    "Save `result.distance_m` in a `number`, `result.duration_s` in a `duration` and `result.line` in a `longText` field. "
    "Never load a map script or a tile URL.\n"
)
