"""No chat file draws the border of India by hand (task 6440).

The model drew India in an HTML file, and the border was wrong. The official
outline comes only from ``show_map``. ``acb_skills.india_outline_guard`` finds a
labelled outline, and the three write paths refuse the write.

Mutations this file catches (R7):

* a guard that misses a path labelled India -> ``test_a_labelled_outline_is_caught``;
* a guard that catches a chart -> ``test_an_ordinary_file_is_not_caught``;
* a refusal that names show_map for an org off ``MAPS_ORGS`` -> ``test_the_refusal_follows_the_flag``;
* a write path that skips the guard -> ``test_write_artifact_refuses_the_outline``,
  ``test_the_file_store_refuses_the_outline`` and ``test_edit_chat_file_refuses_the_outline``.
"""

from __future__ import annotations

import inspect
import math

import acb_common.studio_flags  # noqa: F401 (before any patch, tests/_kept_fakes.py)
import pytest
from acb_skills import india_outline_guard as g

#: The real gate, kept before the fixture below replaces it.
REAL_GUARD_ON = g._guard_on


def _ring(n: int = 24) -> list[tuple[float, float]]:
    """A made-up traced border: *n* straight segments that go in and out, as a coast does."""
    return [(round(100 + (80 if k % 2 == 0 else 50) * math.cos(math.radians(k * 360 / n)), 2),
             round(100 + (80 if k % 2 == 0 else 50) * math.sin(math.radians(k * 360 / n)), 2))
            for k in range(n)]


RING = _ring()
#: 24 points of a made-up border, closed.
POINTS = " ".join(f"{x},{y}" for x, y in RING)
D = "M" + " L".join(f"{x} {y}" for x, y in RING) + " Z"
#: A closed area of a chart: 24 points that run one way, then the base line back.
AREA = ("M0 100 " + " ".join(f"L{10 * k} {60 + (k * 7) % 25}" for k in range(24)) + " L230 100 Z")
CHART_DATA = ", ".join(f"{{x: {k}, y: {5 + k % 4}}}" for k in range(8))


@pytest.fixture(autouse=True)
def guard_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The write paths below run as an org where the maps pack is on."""
    monkeypatch.setattr(g, "_guard_on", lambda: True)
LINE_TO = "\n".join(f"ctx.lineTo({x}, {y});" for x, y in zip(range(10, 130, 10), range(200, 80, -10), strict=True))
PAIRS = ", ".join(f"[{x}.5, {y}.25]" for x, y in zip(range(68, 80), range(8, 20), strict=True))

CAUGHT = {
    "path id": (f'<svg><path id="india" d="{D}"/></svg>', ".html", "India"),
    "path class of a state": (f'<svg><path class="state kerala" d="{D}"/></svg>', ".svg", "Kerala"),
    "path code": (f'<svg><path id="IN-KA" d="{D}"/></svg>', ".svg", "Karnataka"),
    "polygon aria-label": (f'<svg><polygon aria-label="Tamil Nadu" points="{POINTS}"/></svg>', ".html",
                           "Tamil Nadu"),
    "path title child": (f'<svg><path d="{D}"><title>Maharashtra</title></path></svg>', ".html", "Maharashtra"),
    "camel id": (f'<svg><path id="indiaOutline" d="{D}"/></svg>', ".html", "India"),
    "labelled svg box": (f'<svg aria-label="Map of India"><path d="{D}"/><circle r="4"/></svg>', ".html",
                         "India"),
    "svg box title": (f'<svg><title>India map of field staff</title><path d="{D}"/></svg>', ".html", "India"),
    "canvas": (f"<canvas id=c></canvas><script>// Draw India\nctx.beginPath();\n{LINE_TO}\n</script>",
               ".html", "India"),
    "coordinate list": (f"const india_border = [{PAIRS}];", ".js", "India"),
    "geojson": ('{"type":"Feature","properties":{"name":"India"},"geometry":'
                '{"type":"Polygon","coordinates":[[[68.1,23.5],[97.4,28.2]]]}}', ".geojson", "India"),
    "svg in a markdown file": (f'<svg><path id="gujarat" d="{D}"/></svg>', ".md", "Gujarat"),
    # Round 3: a closed path labelled with a state, and a polyline that ends at its first point.
    "closed path labelled kerala": (f"<svg><path class='kerala' d='{D}'/></svg>", ".svg", "Kerala"),
    "closed polyline": (f"<svg><polyline id='india' points='{POINTS} {RING[0][0]},{RING[0][1]}'/></svg>",
                        ".svg", "India"),
    "relative path": ("<svg><path id='india' d='m" + " l".join(
        f"{b[0] - a[0]:.2f} {b[1] - a[1]:.2f}" if i else f"{a[0]} {a[1]}"
        for i, (a, b) in enumerate(zip([RING[0], *RING], [RING[0], *RING][1:], strict=False))) + "z'/></svg>",
        ".svg", "India"),
}

#: An open line of 8 points: the series of a line chart.
OPEN_POINTS = " ".join(f"{x},{y}" for x, y in zip(range(0, 80, 10), (5, 8, 6, 9, 12, 11, 14, 15), strict=True))
OPEN_D = "M0 5" + "".join(f"L{x} {y}" for x, y in zip(range(10, 80, 10), (8, 6, 9, 12, 11, 14, 15), strict=True))
#: An open path of 18 numbers.
OPEN_D_18 = "M0 5" + "".join(f"L{x} {y}" for x, y in zip(range(10, 90, 10), (8, 6, 9, 12, 11, 14, 15, 17), strict=True))

NOT_CAUGHT = {
    "bar chart with state labels": (
        '<svg aria-label="Staff by state"><rect x="0" y="10" width="40" height="80"/>'
        '<text x="0" y="100">Karnataka</text><rect x="50" y="30" width="40" height="60"/>'
        '<text x="50" y="100">Kerala</text><path d="M0 0 L0 100 L200 100"/></svg>', ".html"),
    "a bar path labelled with a state": ('<svg><path id="kerala" d="M0 0h10v40h-10z"/></svg>', ".svg"),
    "line chart with no label": (f'<svg aria-label="Revenue trend"><path d="{D}"/></svg>', ".html"),
    "line chart of India sales": (f'<svg aria-label="India sales by month"><path d="M{POINTS}"/></svg>',
                                  ".html"),
    "a show_map result": (
        '<p>Field staff of India by circle.</p><img src="/api/maps/boundary/india-outline" alt="India map">',
        ".html"),
    "a plain report": ("# India field ops\n\nTen circles. Karnataka has 40 staff.", ".md"),
    "an unlabelled outline": (f'<svg><path d="{D}"/></svg>', ".svg"),
    "indiana is no state of India": (f'<svg><path id="indiana" d="{D}"/></svg>', ".svg"),
    "a python file": (f"india = [{PAIRS}]", ".py"),
    "bytes that are no text": (b"\xff\xfe\x00<svg", ".svg"),
    # Round 3 (the verifier): an open series of a line chart, labelled with a place, is no outline.
    "open polyline series of kerala": (f"<svg><polyline class='series kerala' points='{OPEN_POINTS}'/></svg>",
                                       ".html"),
    "open line-india path": (f"<svg><path class='line-india' d='{OPEN_D}'/></svg>", ".html"),
    "open path of goa": (f"<svg><path data-state='Goa' d='{OPEN_D_18}'/></svg>", ".html"),
    "indian ocean": (f"<svg><path id='indian-ocean' d='{D}'/></svg>", ".svg"),
    # Round 4 (the diff-reviewer): each one returned a label before.
    "rounded bar": ('<svg><path data-state="Karnataka" d="M10 100V24a4 4 0 0 1 4-4h32a4 4 0 0 1 4 4v76z"/>'
                    "</svg>", ".svg"),
    "rounded bar with a title": ('<svg><path data-state="Karnataka" d="M10 100V24a4 4 0 0 1 4-4h32a4 4 0 0 1 '
                                 '4 4v76z"><title>Kerala: 40 staff</title></path></svg>', ".svg"),
    "donut slice": ('<svg><path data-state="Goa" d="M100,20 A80,80 0 0,1 176.08,75.28 L147.55,84.55 '
                    'A50,50 0 0,0 100,50 Z"/></svg>', ".svg"),
    "closed area chart": (f'<svg><path aria-label="India headcount" d="{AREA}"/></svg>', ".html"),
    "icon slide-in-up": (f'<svg><path class="slide-in-up" d="{D}"/></svg>', ".html"),
    "log in as admin": (f'<svg><path aria-label="Log in as admin" d="{D}"/></svg>', ".html"),
    "check in ka samay": (f'<svg><path d="{D}"><title>check in ka samay</title></path></svg>', ".html"),
    "chart.js dataset": (f"new Chart(c, {{data: {{datasets: [{{label: 'India', borderColor: '#36a', "
                         f"data: [{CHART_DATA}]}}]}}}});", ".js"),
}


@pytest.mark.parametrize("name", sorted(CAUGHT))
def test_a_labelled_outline_is_caught(name: str) -> None:
    text, suffix, place = CAUGHT[name]
    assert g.india_outline_label(text, suffix) == place, name


@pytest.mark.parametrize("name", sorted(NOT_CAUGHT))
def test_an_ordinary_file_is_not_caught(name: str) -> None:
    text, suffix = NOT_CAUGHT[name]
    assert g.india_outline_label(text, suffix) is None, name


def test_the_refusal_names_show_map() -> None:
    text = g.refusal_text("India")
    assert "show_map" in text and "official outline" in text


def test_the_guard_acts_only_where_the_maps_pack_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Round 4: off the maps pack, the guard refuses nothing, so a refusal always names a
    tool that the run can load. Mutation: drop the gate -> red. Mutation: read MAPS_ORGS
    alone, with no TOOL_PACKS -> red."""
    from acb_common import db, get_settings

    monkeypatch.setattr(g, "_guard_on", REAL_GUARD_ON)
    org = "0f0f0f0f-0000-4000-8000-0000000000c4"
    monkeypatch.setattr(db, "current_tenant", lambda: org)
    s = get_settings()
    for name, value in (("tool_packs", "projects,maps"), ("tool_packs_orgs", "*"), ("maps_orgs", org)):
        monkeypatch.setattr(s, name, value, raising=False)
    text = CAUGHT["path id"][0]
    assert "show_map" in (g.outline_refusal(text, ".html") or "")
    assert g.outline_refusal(NOT_CAUGHT["a plain report"][0], ".md") is None
    monkeypatch.setattr(s, "maps_orgs", "", raising=False)
    assert g.outline_refusal(text, ".html") is None
    monkeypatch.setattr(s, "maps_orgs", org, raising=False)
    monkeypatch.setattr(s, "tool_packs", "projects", raising=False)
    assert g.outline_refusal(text, ".html") is None
    monkeypatch.setattr(db, "current_tenant", lambda: None)
    monkeypatch.setattr(s, "tool_packs", "projects,maps", raising=False)
    assert g.outline_refusal(text, ".html") is None


def test_the_docstring_says_what_it_cannot_catch() -> None:
    doc = (g.__doc__ or "").lower()
    for part in ("cannot catch", "no label", "raster", "hidden"):
        assert part in doc, part


# ── The write paths ─────────────────────────────────────────────────────────


async def test_write_artifact_refuses_the_outline(tmp_path) -> None:
    import importlib

    wa = importlib.import_module("acb_skills.write_artifact")
    with wa.artifact_context_scope():
        wa.bind_artifact_context(workspace_root=str(tmp_path), session_id="s-1")
        out = await wa.write_artifact("india.html", CAUGHT["path id"][0])
        chart = await wa.write_artifact("chart.html", NOT_CAUGHT["bar chart with state labels"][0])
    assert "error" not in chart, chart
    assert "Not written" in out.get("error", ""), out
    assert not list(tmp_path.rglob("india*.html"))


def test_the_file_store_refuses_the_outline() -> None:
    from acb_skills import tenant_file_store as tfs

    source = inspect.getsource(tfs.TenantFileStore.write)
    assert "outline_refusal(" in source
    assert source.index("outline_refusal(") < source.index("self._decide(")


def test_edit_chat_file_refuses_the_outline() -> None:
    from acb_skills import chat_workspace_tools as cwt

    source = inspect.getsource(cwt.edit_chat_file)
    assert "outline_refusal(" in source
    assert source.index("outline_refusal(") < source.index("_approved(")


# ── The inline card of emit_generative_ui (task 6440) ───────────────────────


def _genui():
    import importlib

    return importlib.import_module("acb_skills.write_artifact")


def test_an_html_node_with_a_labelled_outline_is_refused() -> None:
    wa = _genui()
    spec = {"type": "html", "props": {"code": CAUGHT["path id"][0]}}
    assert "Not written" in (wa.genui_outline_refusal(spec) or "")
    nested = {"type": "card", "children": [{"type": "react", "props": {"code": CAUGHT["camel id"][0]}}]}
    assert "Not written" in (wa.genui_outline_refusal(nested) or "")


def test_an_ordinary_chart_node_passes() -> None:
    wa = _genui()
    chart = {"type": "html", "props": {"code": NOT_CAUGHT["bar chart with state labels"][0]}}
    assert wa.genui_outline_refusal(chart) is None
    # A path text outside an html or react node is no drawing.
    plain = {"type": "markdown", "props": {"text": CAUGHT["path id"][0]}}
    assert wa.genui_outline_refusal(plain) is None


async def test_emit_generative_ui_refuses_the_outline_before_the_push() -> None:
    import json

    wa = _genui()
    out = await wa.emit_generative_ui(json.dumps({"type": "html", "props": {"code": CAUGHT["path id"][0]}}))
    assert out.get("ok") is False and "Not written" in out.get("error", ""), out


def test_the_scan_of_many_open_boxes_is_fast() -> None:
    """Round 3 (the verifier): 100,000 open boxes took 171 s with a square-time scan.
    Mutation: find the end of each box from its start again -> red."""
    import time

    text = "<g title='India map'>" * 100_000 + f'<path d="{D}"/>'
    started = time.perf_counter()
    g.india_outline_label(text, ".svg")
    assert time.perf_counter() - started < 2.0


def test_the_scan_reads_at_most_the_cap() -> None:
    """A border past :data:`MAX_SCAN` is not read, so the scan time stays bounded."""
    pad = " " * g.MAX_SCAN
    assert g.india_outline_label(pad + CAUGHT["path id"][0], ".html") is None
    assert g.india_outline_label(CAUGHT["path id"][0] + pad, ".html") == "India"
