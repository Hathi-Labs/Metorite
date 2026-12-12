"""The boundary files of the map part (STU-MAPS 11c done-when 5, task 6242).

`scripts/maps/build_boundaries.py` writes three GeoJSON files into
`apps/services/gateway/gateway/maps/data/`. MAPS-1a serves them, and `MapView` draws them.
This fence holds each file to its schema, its property keys, its key format and its credit
line. The research files of `project-docs/research/crm_map_2026-12/` are the oracle of the
names: the build must hold each state and each country that the approved look drew.

A fresh build needs the network, so `build_boundaries.py --check` is advisory.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "apps" / "services" / "gateway" / "gateway" / "maps" / "data"
RESEARCH = REPO / "project-docs" / "research" / "crm_map_2026-12"

FILES = {
    "india-outline.geojson": ("india-outline", "outline", "CC0-1.0", "DataMeet"),
    "india-states.geojson": ("india-states", "state", "CC-BY-2.5-IN", "DataMeet"),
    "countries.geojson": ("countries", "country", "public-domain", "Natural Earth"),
}


def load(name: str) -> dict[str, Any]:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def research(name: str) -> dict[str, Any]:
    """A `window.X = {...};` research file, as JSON."""
    text = (RESEARCH / name).read_text(encoding="utf-8")
    return json.loads(text[text.index("{") :].rstrip().rstrip(";"))


def rings(geometry: dict[str, Any]) -> list[list[list[float]]]:
    if geometry["type"] == "Polygon":
        return geometry["coordinates"]
    assert geometry["type"] == "MultiPolygon", geometry["type"]
    return [ring for poly in geometry["coordinates"] for ring in poly]


@pytest.mark.parametrize("name", sorted(FILES))
def test_each_file_has_its_schema_and_its_credit(name: str) -> None:
    doc = load(name)
    title, kind, licence, source = FILES[name]
    assert doc["type"] == "FeatureCollection"
    assert set(doc) == {"type", "name", "credit", "licence", "sources", "features"}
    assert doc["name"] == title
    assert doc["licence"] == licence
    assert source in doc["credit"], "the credit line names its source"
    assert doc["sources"] and all(
        u.startswith("https://raw.githubusercontent.com/") for u in doc["sources"]
    )
    assert all(re.search(r"/[0-9a-f]{40}/", u) for u in doc["sources"]), (
        "each source is pinned by a commit"
    )
    keys = [f["properties"]["key"] for f in doc["features"]]
    assert keys == sorted(keys) and len(keys) == len(set(keys)), "one sorted feature for each key"
    for f in doc["features"]:
        assert f["type"] == "Feature"
        assert set(f["properties"]) == {"key", "name", "kind"}
        assert f["properties"]["kind"] == kind
        assert f["properties"]["name"].strip()
        for ring in rings(f["geometry"]):
            assert len(ring) >= 4 and ring[0] == ring[-1], "a closed ring"
            for lng, lat in ring:
                assert -180 <= lng <= 180 and -90 <= lat <= 90


def test_the_outline_is_india_alone() -> None:
    feats = load("india-outline.geojson")["features"]
    assert [f["properties"]["key"] for f in feats] == ["IN"]
    xs = [p[0] for ring in rings(feats[0]["geometry"]) for p in ring]
    ys = [p[1] for ring in rings(feats[0]["geometry"]) for p in ring]
    # The official outline reaches the north of Ladakh, past 35.5 degrees, and the east of
    # Arunachal Pradesh, past 97 degrees.
    assert max(ys) > 35.5 and min(ys) < 7.0
    assert min(xs) < 68.5 and max(xs) > 97.0


def test_the_states_are_the_36_of_the_research_page_with_iso_keys() -> None:
    feats = load("india-states.geojson")["features"]
    oracle = {
        f["properties"]["name"]
        for f in research("india-states.js")["features"]
        if f["properties"]["kind"] == "state"
    }
    assert {f["properties"]["name"] for f in feats} == oracle
    assert len(feats) == 36
    for f in feats:
        assert re.fullmatch(r"IN-[A-Z]{2}", f["properties"]["key"]), f["properties"]
    assert {f["properties"]["key"] for f in feats} >= {
        "IN-KA",
        "IN-MH",
        "IN-TS",
        "IN-OD",
        "IN-UK",
        "IN-LA",
    }


def test_the_countries_hold_each_country_of_the_research_page() -> None:
    feats = load("countries.geojson")["features"]
    keys = {f["properties"]["key"] for f in feats}
    for key in keys:
        assert re.fullmatch(r"[A-Z]{2}", key), key
    oracle = {f["properties"]["iso"] for f in research("prototype/world.js")["features"]} - {"-99"}
    assert oracle <= keys, f"missing: {sorted(oracle - keys)}"
    assert {"IN", "PK", "CN", "NP", "BD", "LK", "AE", "US", "FR"} <= keys


def test_a_state_key_never_equals_a_country_key() -> None:
    states = {f["properties"]["key"] for f in load("india-states.geojson")["features"]}
    countries = {f["properties"]["key"] for f in load("countries.geojson")["features"]}
    assert not states & countries


def test_the_build_script_pins_each_source_by_sha256() -> None:
    text = (REPO / "scripts" / "maps" / "build_boundaries.py").read_text(encoding="utf-8")
    for doc_name in FILES:
        for url in load(doc_name)["sources"]:
            assert url in text or url.rsplit("/", 2)[0] in text
    assert len(re.findall(r'"[0-9a-f]{64}"', text)) == 4, "four sources, each with its sha256"
    assert "0.03" in text and "0.08" in text, "the tolerances of the research page"


def test_the_readme_holds_the_three_credit_lines() -> None:
    text = (DATA / "README.md").read_text(encoding="utf-8")
    for word in (
        "DataMeet",
        "Natural Earth",
        "OpenStreetMap",
        "CC0",
        "CC BY 2.5 India",
        "Public domain",
    ):
        assert word in text
