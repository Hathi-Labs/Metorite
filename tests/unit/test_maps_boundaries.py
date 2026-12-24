"""The boundary files of the map part (STU-MAPS 11c done-when 5, task 6242).

`scripts/maps/build_boundaries.py` writes four GeoJSON files into
`apps/services/gateway/gateway/maps/data/`. MAPS-1a serves them, and `MapView` draws them.
This fence holds each file to its schema, its property keys, its key format and its credit
line. The research files of `project-docs/research/crm_map_2026-12/` are the oracle of the
names: the build must hold each state and each country that the approved look drew. The oracle
of the districts is the Census of 2011: 640 districts, with the codes 1 to 640 (MAPS-1b-ii).

A fresh build needs the network, so `build_boundaries.py --check` is advisory.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import shapely
from shapely.geometry import shape

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "apps" / "services" / "gateway" / "gateway" / "maps" / "data"
RESEARCH = REPO / "project-docs" / "research" / "crm_map_2026-12"

FILES = {
    "india-outline.geojson": ("india-outline", "outline", "CC0-1.0", "DataMeet"),
    "india-states.geojson": ("india-states", "state", "CC-BY-4.0", "DataMeet"),
    "india-districts.geojson": ("india-districts", "district", "CC-BY-2.5-IN", "DataMeet"),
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


#: The number of districts of each state in the Census of 2011, with the 10 districts of Telangana
#: and the 2 of Ladakh under the state that holds them now. They sum to 640.
CENSUS_2011 = {
    "AN": 3, "AP": 13, "AR": 16, "AS": 27, "BR": 38, "CG": 18, "CH": 1, "DH": 3, "DL": 9,
    "GA": 2, "GJ": 26, "HP": 12, "HR": 21, "JH": 24, "JK": 20, "KA": 30, "KL": 14, "LA": 2,
    "LD": 1, "MH": 35, "ML": 7, "MN": 9, "MP": 50, "MZ": 8, "NL": 11, "OD": 30, "PB": 20,
    "PY": 4, "RJ": 33, "SK": 4, "TN": 32, "TR": 4, "TS": 10, "UK": 13, "UP": 71, "WB": 19,
}  # fmt: skip


def test_the_districts_are_the_640_of_the_census_of_2011() -> None:
    """MAPS-1b-ii. Mutation: keep the record "Data Not Available" -> red."""
    feats = load("india-districts.geojson")["features"]
    keys = [f["properties"]["key"] for f in feats]
    assert all(re.fullmatch(r"IN-[A-Z]{2}-\d{3}", k) for k in keys)
    assert sorted(int(k[-3:]) for k in keys) == list(range(1, 641))
    assert Counter(k[3:5] for k in keys) == CENSUS_2011
    states = {f["properties"]["key"] for f in load("india-states.geojson")["features"]}
    assert {k[:5] for k in keys} == states, "each state of the states file has a district"
    names = {f["properties"]["key"]: f["properties"]["name"] for f in feats}
    assert "Data Not Available" not in names.values()
    assert names["IN-KL-595"] == "Ernakulam" and names["IN-GA-585"] == "North Goa"
    assert names["IN-TS-536"] == "Hyderabad" and names["IN-LA-003"] == "Leh (Ladakh)"


def test_each_district_has_a_valid_shape_in_its_own_state() -> None:
    """No empty ring and no ring that crosses itself, and a shape that lies in the state of its key.
    An island state and a town of Puducherry are too small for the states file (0.03 degrees), so
    they need only to touch the box of their state."""
    states = {
        f["properties"]["key"]: shape(f["geometry"])
        for f in load("india-states.geojson")["features"]
    }
    for f in load("india-districts.geojson")["features"]:
        key, geom = f["properties"]["key"], shape(f["geometry"])
        assert geom.is_valid and geom.area > 0, key
        state = states[key[:5]]
        if key[3:5] in {"AN", "DH", "LD", "PY"}:
            assert geom.intersects(shapely.box(*state.bounds).buffer(0.1)), key
        else:
            assert geom.intersection(state).area > 0.6 * geom.area, key


def test_the_districts_file_stays_under_its_size() -> None:
    """The lane of a screen frame takes 1 MiB for a boundary file, and the chat loads this one
    whole, so it stays under 700 KB."""
    assert (DATA / "india-districts.geojson").stat().st_size < 700_000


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
            path = url.split("/maps/", 1)[-1].split("/", 1)[-1]
            assert url in text or url.rsplit("/", 2)[0] in text or path in text
    assert len(re.findall(r'"[0-9a-f]{64}"', text)) == 6, "six sources, each with its sha256"
    assert "0.03" in text and "0.08" in text, "the tolerances of the research page"


def test_the_readme_holds_the_credit_lines() -> None:
    text = (DATA / "README.md").read_text(encoding="utf-8")
    for word in (
        "DataMeet",
        "Natural Earth",
        "OpenStreetMap",
        "CC0",
        "CC BY 2.5 India",
        "Districts/README.md",
        "Public domain",
    ):
        assert word in text
