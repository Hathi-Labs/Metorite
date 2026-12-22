"""The guard that stops a hand-drawn border of India in a file (task 6440).

The fault: a member asked the chat for a field view of India. The model did not
hold ``show_map``, so it wrote an HTML file and traced the border of India by
hand. The border was wrong. A generated file runs in a closed frame and cannot
load the official outline. Only ``show_map`` (``map_tools.py``) draws it, from
``apps/services/gateway/gateway/maps/data/`` (CRX rule 7).

:func:`india_outline_label` is a pure function. It reads the text of a file and
returns the name of India or of an Indian state that labels a drawn outline, or
None. It finds four shapes:

1. An SVG ``<path>``, ``<polygon>`` or ``<polyline>`` that names the place in its
   ``id``, ``class``, ``aria-label``, ``title``, a ``data-`` or ``name``
   attribute, or a ``<title>`` child. The shape holds 16 numbers or more, so a
   bar or a pie slice is out.
2. An ``<svg>``, ``<g>`` or ``<symbol>`` whose label names the place and a map
   word ("map", "outline", "border", "boundary"), with a closed shape of 16
   numbers or more inside.
3. A canvas or a coordinate list: a name of the place, then within 400
   characters eight ``moveTo`` or ``lineTo`` calls with number arguments, or
   eight number pairs next to a shape word ("border", "outline", "path").
4. A GeoJSON ``Polygon`` or ``MultiPolygon`` with a property that names the place.

What it cannot catch, said plainly:

* an outline with no label: a path of many points, with no name of India near it;
* a raster image (PNG, JPEG) of a border, or an image that a script fetches;
* a label that is hidden: split, encoded, built at run time, or in another language;
* a border drawn in a file that does not go through a guarded write (see the
  callers below).

The callers: ``write_artifact.write_artifact`` (the chat document, direct and
delegated), ``TenantFileStore.write`` (the file tools of a sandboxed run) and
``chat_workspace_tools.edit_chat_file`` (the Save of a chat file). Each one
refuses the write with :func:`outline_refusal`. The refusal names ``show_map``
only for an org on ``MAPS_ORGS``, where the pack can be offered. Fence:
``tests/unit/test_india_outline_guard.py``.
"""

from __future__ import annotations

import re

from acb_skills.map_regions import ALIASES, STATES, plain_name

__all__ = ["SUFFIXES", "india_outline_label", "outline_refusal", "refusal_text"]

#: The file kinds that can draw a shape in text. Each other file is read only
#: when its text holds ``<svg`` or ``<canvas``.
SUFFIXES = frozenset({
    ".html", ".htm", ".xhtml", ".svg", ".js", ".mjs", ".jsx", ".ts", ".tsx", ".json", ".geojson",
})

#: The least count of numbers in one shape. A hand-traced border holds many
#: points. A bar ("M0 0h10v40h-10z") and a pie slice hold fewer.
MIN_NUMBERS = 16

#: The least count of drawn points in a canvas or a coordinate list.
MIN_POINTS = 8

#: How far after a name the guard looks for the points of a canvas or a list.
NEAR = 400

#: Each name of the place -> the name that a refusal shows.
_CANON: dict[str, str] = {"india": "India", "indian": "India", "bharat": "India"}
_CANON.update({plain_name(name): name for name in STATES.values()})
_CANON.update({k: STATES[v] for k, v in ALIASES.items()
               if v.startswith("IN-") and len(k) > 5 and k != "j and k"})


def _name_pattern(name: str) -> str:
    """*name* as a pattern that also matches it in code: "tamil_nadu", "tamilNadu"."""
    return r"[\s_-]?".join(re.escape(part) for part in name.split())


#: A name of the place, in text or in code. No letter may come before it, and no
#: small letter after it, so "indiaBorder" and "india_outline" match and "indiana" does not.
_NAME_RE = re.compile(
    r"(?<![A-Za-z])(" + "|".join(_name_pattern(n) for n in sorted(_CANON, key=len, reverse=True))
    + r")(?-i:(?![a-z]))", re.I)
_CODE_RE = re.compile(r"\bin[-_ ](" + "|".join(k[3:].lower() for k in STATES) + r")\b")
_MAP_WORD_RE = re.compile(r"\b(map|outline|border|borders|boundary|boundaries)\b")
_SHAPE_WORD_RE = re.compile(
    r"(border|outline|boundary|boundaries|path|polygon|shape|coords|coordinates|geometry)", re.I)

_SHAPE_TAG_RE = re.compile(r"<(path|polygon|polyline)\b([^>]*?)(/?)>", re.I | re.S)
_BOX_TAG_RE = re.compile(r"<(svg|g|symbol)\b([^>]*)>", re.I | re.S)
_ATTR_RE = re.compile(
    r"""\b(id|class|aria-label|title|name|data-[\w-]+)\s*=\s*("[^"]*"|'[^']*')""", re.I)
_GEOM_RE = re.compile(r"""\b(d|points)\s*=\s*("[^"]*"|'[^']*')""", re.I)
_TITLE_RE = re.compile(r"<(title|desc)\b[^>]*>(.*?)</\1\s*>", re.I | re.S)
_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
_DRAW_CALL_RE = re.compile(r"\.(?:moveTo|lineTo)\s*\(\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*\)")
_PAIR_RE = re.compile(r"[\[{(]\s*(?:[xy]\s*:\s*)?-?\d+(?:\.\d+)?\s*,\s*(?:[xy]\s*:\s*)?-?\d+(?:\.\d+)?\s*[\]})]")
_POLYGON_RE = re.compile(r"""["']type["']\s*:\s*["'](?:Multi)?Polygon["']""")
_PROPERTY_RE = re.compile(
    r"""["'](?:name|NAME|ST_NM|state|STATE|country|COUNTRY|admin|ADMIN|title|label)["']\s*:\s*["']([^"']*)["']""")
_CAMEL_RE = re.compile(r"(?<=[a-z])(?=[A-Z])")


def _plain_label(text: str) -> str:
    """*text* as plain words: camel case split, marks as spaces, lower case."""
    text = _CAMEL_RE.sub(" ", text)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower().replace("&", " and ")).split())


def _canon(found: str) -> str:
    key = " ".join(re.sub(r"[\s_-]+", " ", _CAMEL_RE.sub(" ", found)).lower().split())
    return _CANON.get(key) or _CANON.get(key.replace(" ", ""), "India") if key else "India"


def _place_in(text: str) -> str | None:
    """The name of India or of a state in *text*, or None."""
    code = _CODE_RE.search(text.lower())
    if code:
        return STATES.get(f"IN-{code.group(1).upper()}")
    hit = _NAME_RE.search(text)
    return _canon(hit.group(1)) if hit else None


def _labels(attrs: str) -> str:
    return " ".join(value[1:-1] for _, value in _ATTR_RE.findall(attrs))


def _numbers(attrs: str) -> tuple[int, bool]:
    """The count of numbers in the shape, and True when the shape is closed."""
    count, closed = 0, False
    for name, value in _GEOM_RE.findall(attrs):
        body = value[1:-1]
        count += len(_NUMBER_RE.findall(body))
        closed = closed or name.lower() == "points" or bool(re.search(r"[zZ]\s*$", body))
    return count, closed


def _svg_shape(text: str) -> str | None:
    """Shape 1: a labelled SVG shape of many points."""
    for match in _SHAPE_TAG_RE.finditer(text):
        tag, attrs, self_closed = match.group(1).lower(), match.group(2), match.group(3)
        count, _ = _numbers(attrs)
        if count < MIN_NUMBERS:
            continue
        label = _labels(attrs)
        if not self_closed:
            end = text.lower().find(f"</{tag}", match.end())
            inner = text[match.end():end if end >= 0 else match.end() + 400]
            label += " " + " ".join(t for _, t in _TITLE_RE.findall(inner))
        place = _place_in(label)
        if place:
            return place
    return None


def _svg_box(text: str) -> str | None:
    """Shape 2: an SVG box labelled as a map of the place, with a closed outline inside."""
    lower = text.lower()
    for match in _BOX_TAG_RE.finditer(text):
        tag = match.group(1).lower()
        end = lower.find(f"</{tag}", match.end())
        body = text[match.end():end if end >= 0 else len(text)]
        head = _TITLE_RE.search(body[:600])
        label = _labels(match.group(2)) + " " + (head.group(2) if head else "")
        place = _place_in(label)
        if not place or not _MAP_WORD_RE.search(_plain_label(label)):
            continue
        for shape in _SHAPE_TAG_RE.finditer(body):
            count, closed = _numbers(shape.group(2))
            if count >= MIN_NUMBERS and closed:
                return place
    return None


def _drawn_points(text: str) -> str | None:
    """Shape 3: a canvas path or a coordinate list after a name of the place."""
    for hit in _NAME_RE.finditer(text):
        window = text[hit.end():hit.end() + NEAR]
        if len(_DRAW_CALL_RE.findall(window)) >= MIN_POINTS:
            return _canon(hit.group(1))
        near = text[max(0, hit.start() - 40):hit.end() + 60]
        if _SHAPE_WORD_RE.search(near) and len(_PAIR_RE.findall(window)) >= MIN_POINTS:
            return _canon(hit.group(1))
    return None


def _geojson(text: str) -> str | None:
    """Shape 4: a GeoJSON polygon with a property that names the place."""
    for match in _POLYGON_RE.finditer(text):
        window = text[max(0, match.start() - 1500):match.end() + 1500]
        for value in _PROPERTY_RE.findall(window):
            place = _place_in(value)
            if place:
                return place
    return None


def india_outline_label(content: str | bytes, suffix: str = "") -> str | None:
    """The name of India or of an Indian state that labels an outline drawn in
    *content*, or None. *suffix* is the file kind, such as ``".html"``. Pure: no I/O."""
    if isinstance(content, (bytes, bytearray)):
        try:
            content = bytes(content).decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not isinstance(content, str) or not content:
        return None
    lower = content.lower()
    if suffix.lower() not in SUFFIXES and "<svg" not in lower and "<canvas" not in lower:
        return None
    return _svg_shape(content) or _svg_box(content) or _drawn_points(content) or _geojson(content)


def refusal_text(place: str, *, maps_offered: bool) -> str:
    """The refusal of a write that draws the border of *place* by hand."""
    head = (f"Not written. This file draws the border of {place} by hand, and a hand-drawn "
            "border of India is wrong.")
    if maps_offered:
        return (f"{head} Call show_map (load the maps tools first if you do not hold them). "
                "It draws the official outline of India, its states and districts. Then write "
                "the file again with no border in it.")
    return (f"{head} Show the figures in a table or a chart with no map. Then write the file "
            "again with no border in it.")


def _maps_offered() -> bool:
    """True when the bound org is on ``MAPS_ORGS``. The org comes from the run
    binding, never from input (R5). A fault reads as off."""
    try:
        from acb_common.db import current_tenant
        from acb_common.maps_flag import maps_on

        org = current_tenant()
        return bool(org and maps_on(str(org)))
    except Exception:  # a fault never names a tool that the run cannot hold
        return False


def outline_refusal(content: str | bytes, suffix: str = "") -> str | None:
    """The refusal text for a write of *content*, or None when the write may go."""
    try:
        place = india_outline_label(content, suffix)
    except Exception:  # a bug of the guard never blocks an ordinary write
        return None
    if place is None:
        return None
    return refusal_text(place, maps_offered=_maps_offered())
