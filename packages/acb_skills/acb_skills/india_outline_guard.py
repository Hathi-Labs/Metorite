"""The guard that stops a hand-drawn border of India in a file (task 6440).

The fault: a member asked the chat for a field view of India. The model did not
hold ``show_map``, so it wrote an HTML file and traced the border of India by
hand. The border was wrong. A generated file runs in a closed frame and cannot
load the official outline. Only ``show_map`` (``map_tools.py``) draws it, from
``apps/services/gateway/gateway/maps/data/`` (CRX rule 7).

:func:`india_outline_label` is a pure function. It reads the text of a file and
returns the name of India or of an Indian state that labels a drawn outline, or
None. It finds four shapes:

1. A closed SVG shape that names the place in its ``id``, ``class``,
   ``aria-label``, ``title``, a ``data-`` or ``name`` attribute, or a ``<title>``
   child. A closed shape is a ``<polygon>``, a ``<path>`` whose ``d`` ends in
   ``z``, or a ``<polyline>`` whose first point is its last. An open line, such
   as the series of a line chart, is out. The shape holds 16 numbers or more,
   so a bar or a pie slice is out.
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
* a border drawn as an open line, such as a ``<polyline>`` that does not end at
  its first point;
* a border past the first 1 MB of text (:data:`MAX_SCAN`). The guard reads only
  that part, so the scan time stays bounded;
* a border drawn in a file that does not go through a guarded write (see the
  callers below).

The callers: ``write_artifact.write_artifact`` (the chat document, direct and
delegated), ``TenantFileStore.write`` (the file tools of a sandboxed run) and
``chat_workspace_tools.edit_chat_file`` (the Save of a chat file). Each one
refuses the write with :func:`outline_refusal`. ``write_artifact.emit_generative_ui``
refuses an ``html`` or ``react`` node of a card the same way. The refusal names ``show_map``
only for an org on ``MAPS_ORGS``, where the pack can be offered. Fence:
``tests/unit/test_india_outline_guard.py``.
"""

from __future__ import annotations

import bisect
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

#: The most characters that the guard reads. A longer text is cut to this size.
MAX_SCAN = 1_000_000

#: How far after a shape tag the guard looks for its ``<title>`` child.
TITLE_NEAR = 400

#: Each name of the place -> the name that a refusal shows.
#: "indian" is out: "indian ocean" is no place of India.
_CANON: dict[str, str] = {"india": "India", "bharat": "India"}
_CANON.update({plain_name(name): name for name in STATES.values()})
_CANON.update({k: STATES[v] for k, v in ALIASES.items()
               if v.startswith("IN-") and len(k) > 5 and k != "j and k"})


def _name_pattern(name: str) -> str:
    """*name* as a pattern that also matches it in code: "tamil_nadu", "tamilNadu"."""
    return r"[\s_-]?".join(re.escape(part) for part in name.split())


#: A name of the place, in text or in code. No letter may come before it, and no
#: small letter after it, so "indiaBorder" and "india_outline" match, and "indiana" and
#: "indian-ocean" do not.
_NAME_RE = re.compile(
    r"(?<![A-Za-z])(" + "|".join(_name_pattern(n) for n in sorted(_CANON, key=len, reverse=True))
    + r")(?-i:(?![a-z]))", re.I)
_CODE_RE = re.compile(r"\bin[-_ ](" + "|".join(k[3:].lower() for k in STATES) + r")\b")
_MAP_WORD_RE = re.compile(r"\b(map|outline|border|borders|boundary|boundaries)\b")
_SHAPE_WORD_RE = re.compile(
    r"(border|outline|boundary|boundaries|path|polygon|shape|coords|coordinates|geometry)", re.I)

#: One tag. Its attributes cannot hold "<" or ">", so each try stops at the next one
#: of them, and the scan of a text is linear.
_TAG_RE = re.compile(r"<(/?)([A-Za-z][\w:-]*)([^<>]*)>")
_SHAPES = frozenset({"path", "polygon", "polyline"})
_BOXES = frozenset({"svg", "g", "symbol"})
_ATTR_RE = re.compile(
    r"""\b(id|class|aria-label|title|name|data-[\w-]+)\s*=\s*("[^"]*"|'[^']*')""", re.I)
_GEOM_RE = re.compile(r"""\b(d|points)\s*=\s*("[^"]*"|'[^']*')""", re.I)
_TITLE_RE = re.compile(r"<(title|desc)\b[^<>]*>([^<]*)<", re.I)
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


def _numbers(tag: str, attrs: str) -> tuple[int, bool]:
    """The count of numbers in the shape *tag*, and True when the shape is closed: a
    polygon, a path whose ``d`` ends in ``z``, or a polyline that ends at its first point."""
    count, closed = 0, tag == "polygon"
    for name, value in _GEOM_RE.findall(attrs):
        body = value[1:-1]
        numbers = _NUMBER_RE.findall(body)
        count += len(numbers)
        if tag == "path" and name.lower() == "d":
            closed = closed or bool(re.search(r"[zZ]\s*$", body))
        elif tag == "polyline" and name.lower() == "points" and len(numbers) >= 4:
            closed = closed or [float(n) for n in numbers[:2]] == [float(n) for n in numbers[-2:]]
    return count, closed


class _Scan:
    """The parts of a text that the four shapes read, each found in ONE linear pass.

    Each shape then looks up what it needs by bisection, so no part of the text is
    read again for each tag or name. A text of many open tags costs no square time
    (the verifier of round 3: 100,000 open boxes took 171 s before)."""

    def __init__(self, text: str) -> None:
        self.text = text
        #: (start, end, tag, attrs, self-closed) of each closed outline of many numbers.
        self.outlines: list[tuple[int, int, str, str, bool]] = []
        #: (end, attrs) of each box tag.
        self.boxes: list[tuple[int, str]] = []
        #: The start of each box end tag.
        self.box_ends: list[int] = []
        for m in _TAG_RE.finditer(text):
            closing, tag, attrs = m.group(1), m.group(2).lower(), m.group(3)
            if closing:
                if tag in _BOXES:
                    self.box_ends.append(m.start())
            elif tag in _SHAPES:
                count, closed = _numbers(tag, attrs)
                if count >= MIN_NUMBERS and closed:
                    self.outlines.append((m.start(), m.end(), tag, attrs, attrs.rstrip().endswith("/")))
            elif tag in _BOXES:
                self.boxes.append((m.end(), attrs))
        self.outline_starts = [o[0] for o in self.outlines]
        titles = list(_TITLE_RE.finditer(text))
        self.title_starts = [t.start() for t in titles]
        self.titles = [t.group(2) for t in titles]

    def title_after(self, at: int, near: int) -> str:
        """The text of the first ``<title>`` or ``<desc>`` that starts in [at, at + near)."""
        i = bisect.bisect_left(self.title_starts, at)
        return self.titles[i] if i < len(self.title_starts) and self.title_starts[i] < at + near else ""


def _between(starts: list[int], low: int, high: int) -> int:
    """How many of the sorted *starts* lie in [low, high)."""
    return bisect.bisect_left(starts, high) - bisect.bisect_left(starts, low)


def _svg_shape(scan: _Scan) -> str | None:
    """Shape 1: a labelled, closed SVG shape of many points."""
    for _start, end, _tag, attrs, self_closed in scan.outlines:
        label = _labels(attrs)
        if not self_closed:
            label += " " + scan.title_after(end, TITLE_NEAR)
        place = _place_in(label)
        if place:
            return place
    return None


def _svg_box(scan: _Scan) -> str | None:
    """Shape 2: an SVG box labelled as a map of the place, with a closed outline inside.
    Each box finds its next end and its first outline by bisection."""
    if not scan.outlines:
        return None
    for end, attrs in scan.boxes:
        label = _labels(attrs) + " " + scan.title_after(end, 600)
        place = _place_in(label)
        if not place or not _MAP_WORD_RE.search(_plain_label(label)):
            continue
        at = bisect.bisect_left(scan.box_ends, end)
        stop = scan.box_ends[at] if at < len(scan.box_ends) else len(scan.text)
        if _between(scan.outline_starts, end, stop):
            return place
    return None


def _drawn_points(text: str) -> str | None:
    """Shape 3: a canvas path or a coordinate list after a name of the place."""
    calls = [m.start() for m in _DRAW_CALL_RE.finditer(text)]
    pairs = [m.start() for m in _PAIR_RE.finditer(text)]
    if len(calls) < MIN_POINTS and len(pairs) < MIN_POINTS:
        return None
    for hit in _NAME_RE.finditer(text):
        if _between(calls, hit.end(), hit.end() + NEAR) >= MIN_POINTS:
            return _canon(hit.group(1))
        if _between(pairs, hit.end(), hit.end() + NEAR) >= MIN_POINTS and _SHAPE_WORD_RE.search(
                text, max(0, hit.start() - 40), hit.end() + 60):
            return _canon(hit.group(1))
    return None


def _geojson(text: str) -> str | None:
    """Shape 4: a GeoJSON polygon with a property that names the place, within 1,500
    characters of it."""
    polygons = [m.start() for m in _POLYGON_RE.finditer(text)]
    if not polygons:
        return None
    for prop in _PROPERTY_RE.finditer(text):
        place = _place_in(prop.group(1))
        if place and _between(polygons, prop.start() - 1500, prop.end() + 1500):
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
    content = content[:MAX_SCAN]
    lower = content.lower()
    if suffix.lower() not in SUFFIXES and "<svg" not in lower and "<canvas" not in lower:
        return None
    scan = _Scan(content)
    return _svg_shape(scan) or _svg_box(scan) or _drawn_points(content) or _geojson(content)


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
