"""The place lookup files of the gateway, and the pure rules of a place (CRX 11a).

Spec: ``project-docs/specs/crm_complete.md`` §18, slice 11a (task 6240). Code:
``gateway/places_data`` (the files and their reader) and
``gateway/routes/crm/places.py`` (``plan_place``, ``list_filters``).

Hermetic: no database and no network. The R8 suite is
``tests/unit/test_crm_places_r8.py``.

What this proves:

1. The two files hold the rows that the build made: 19,238 PIN codes and
   34,275 cities. Each file is under the 1024 KB limit of the repo.
2. Known PIN codes read their place: 560066 is Bengaluru Urban in Karnataka,
   411001 is Pune in Maharashtra, and 110001 is in Delhi with the city New
   Delhi.
3. The 36 states are the names of the DataMeet state map, each PIN names
   one of them, and each state holds a PIN.
4. The state codes of a GSTIN name a state of the list. 97 names none.
5. Each new name of a renamed city is a city of the file.
6. The rules of a write: a PIN fills, a typed value wins, an unknown PIN is a
   422, a city gives a point, a GSTIN fills an empty state only.
7. The filter grammar binds every value, and a deal filters by its company.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException
from gateway import places_data as pd
from gateway.routes.crm import places
from gateway.routes.crm.core import DEALS, LEADS

#: The names of the DataMeet state map (`india-states.js` of the research page
#: `project-docs/research/crm_map_2026-12/`): 36 states and union territories.
DATAMEET_STATES = frozenset({
    "Andaman & Nicobar", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar",
    "Chandigarh", "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi",
    "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jammu & Kashmir", "Jharkhand",
    "Karnataka", "Kerala", "Ladakh", "Lakshadweep", "Madhya Pradesh", "Maharashtra",
    "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry", "Punjab",
    "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
    "Uttarakhand", "West Bengal",
})

#: The limit of `check-added-large-files` in `.pre-commit-config.yaml`.
MAX_FILE_BYTES = 1024 * 1024


def _gstin(state: str, pan: str = "AAPFU0939F", entity: str = "1") -> str:
    """A GSTIN of the standard form, with its correct check character."""
    from gateway.kb_entities.graph import gstin_check

    first14 = f"{state}{pan}{entity}Z"
    return first14 + gstin_check(first14)


# ── 1. The files ────────────────────────────────────────────────────────────


def test_the_files_hold_the_rows_of_the_build() -> None:
    assert len(pd.pins()) == 19238
    assert len(pd.cities()) == 34275
    assert len({c.country_code for c in pd.cities()}) == 244


def test_each_file_is_under_the_repo_limit() -> None:
    for path in (pd.PINS_FILE, pd.CITIES_FILE):
        assert 0 < path.stat().st_size < MAX_FILE_BYTES, path.name


def test_the_notices_and_the_screen_credit_geonames() -> None:
    """S3 of the review: CC BY 4.0 needs the credit."""
    root = pd.HERE.parents[4]
    notices = (root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "## GeoNames (CC BY 4.0)" in notices
    assert "places_data/in_pins.tsv.gz" in notices
    screen = (root / "workbench" / "control_plane" / "src" / "app" / "crm" / "lib"
              / "places.ts").read_text(encoding="utf-8")
    assert 'PLACES_CREDIT = "Places: GeoNames (CC BY 4.0)"' in screen


def test_the_readme_credits_geonames() -> None:
    readme = (pd.HERE / "README.md").read_text(encoding="utf-8")
    assert "GeoNames" in readme and "CC BY 4.0" in readme
    assert "scripts/build_place_data.py" in readme


# ── 2. Known PIN codes ──────────────────────────────────────────────────────


@pytest.mark.parametrize(("pin", "district", "state", "city"), [
    ("560066", "Bengaluru Urban", "Karnataka", "Bengaluru"),
    ("411001", "Pune", "Maharashtra", "Pune"),
    ("110001", "Central Delhi", "Delhi", "New Delhi"),
    ("122001", "Gurgaon", "Haryana", "Gurugram"),
])
def test_a_known_pin_reads_its_place(pin: str, district: str, state: str, city: str) -> None:
    found = pd.pins()[pin]
    assert (found.district, found.state_name, found.city) == (district, state, city)
    assert 6 < found.lat < 37 and 68 < found.lng < 98, "a point in India"


def test_a_pin_of_leh_is_in_ladakh() -> None:
    assert pd.pins()["194101"].state_name == "Ladakh"
    assert pd.pins()["194101"].city == "Leh"


# ── 2a. The points (S2 of the review: GeoNames gave placeholders) ──────────

#: A point that this many PINs share is a placeholder (`build_place_data.SHARED_MAX`).
SHARED_MAX = 5


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    import math

    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(x))


def test_no_exact_point_is_a_placeholder_that_many_pins_share() -> None:
    from collections import Counter

    shared = Counter((p.lat, p.lng) for p in pd.pins().values() if p.exact)
    point, count = shared.most_common(1)[0]
    assert count < SHARED_MAX, f"{count} PINs share the exact point {point}"


def test_known_pins_sit_at_their_place() -> None:
    pins = pd.pins()
    assert _km((pins["560066"].lat, pins["560066"].lng), (12.97, 77.75)) < 10, "Whitefield"
    pune = pd.find_city("IN", "Pune")
    assert _km((pins["411001"].lat, pins["411001"].lng), (pune.lat, pune.lng)) < 5
    assert pins["560066"].exact and pins["411001"].exact


def test_each_row_lies_near_its_district() -> None:
    """Round 4 S2: a placeholder took the point of a town of the same name 500 km
    away (517561 of Chittoor, 344703 of Barmer). Each row, exact or not, now lies
    within 50 km of the centre of its district: the median of the exact points
    of the district, else (a district with no exact point) the median of all."""
    import statistics
    from collections import defaultdict

    rows: dict[tuple[str, str], list[pd.PinPlace]] = defaultdict(list)
    for p in pd.pins().values():
        rows[(p.state_code, p.district)].append(p)
    far = []
    for group in rows.values():
        points = [(p.lat, p.lng) for p in group if p.exact] or [(p.lat, p.lng) for p in group]
        centre = (statistics.median(x[0] for x in points), statistics.median(x[1] for x in points))
        far += [(p.pin, round(_km((p.lat, p.lng), centre))) for p in group
                if _km((p.lat, p.lng), centre) > 50]
    assert not far, f"{len(far)} PINs lie more than 50 km from their district: {far[:5]}"


@pytest.mark.parametrize(("pin", "town", "state", "exact", "city"), [
    ("344703", "Barmer", "RJ", True, ""),             # was 487 km away
    ("517561", "Chittoor", "AP", True, "Chittoor"),   # was 504 km away
    ("394410", "Surat", "GJ", False, "Surat"),        # was 295 km away
    ("630566", "Sivaganga", "TN", True, ""),          # was 293 km away
])
def test_a_pin_sits_near_the_town_of_its_district(pin: str, town: str, state: str,
                                                  exact: bool, city: str) -> None:
    """The town comes from the cities file, not from the PIN file. A town of the
    same name far away would anchor the PIN, and it would lose its exact point
    and its city (the build's 50 km limit in ``_city_of``)."""
    found, centre = pd.pins()[pin], pd.find_city("IN", town, state)
    assert centre is not None and found.state_code == state
    assert _km((found.lat, found.lng), (centre.lat, centre.lng)) < 50
    assert (found.exact, found.city) == (exact, city)


@pytest.mark.parametrize(("pin", "place", "within"), [
    ("416801", (16.40, 73.43), 30),   # Sindhudurg coast, Maharashtra
    ("744101", (11.62, 92.73), 30),   # Port Blair, Andaman
    ("403001", (15.49, 73.83), 10),   # Panaji, Goa
    ("194107", (34.16, 77.58), 50),   # Leh district, Ladakh
])
def test_a_remote_pin_with_no_city_sits_at_its_place(pin: str, place: tuple[float, float],
                                                    within: int) -> None:
    found = pd.pins()[pin]
    assert found.city == "", "these PINs have no city, so no city anchors them"
    assert _km((found.lat, found.lng), place) < within


def test_a_placeholder_takes_the_point_of_its_city_and_no_pin_precision() -> None:
    pins = pd.pins()
    loose = [p for p in pins.values() if not p.exact]
    assert loose, "GeoNames gives placeholders, so some PINs take the city point"
    gurgaon = pins["122001"]
    assert not gurgaon.exact
    city = pd.find_city("IN", "Gurugram")
    assert _km((gurgaon.lat, gurgaon.lng), (city.lat, city.lng)) < 1
    out = _plan({"pin": "122001"})
    assert (out["place_precision"], out["place_source"]) == ("city", "pin")


def test_a_placeholder_with_no_city_stores_the_precision_district() -> None:
    """Round 4 NIT: its point is the centre of its district, not of a city."""
    loose = sorted(p.pin for p in pd.pins().values() if not p.exact and not p.city)
    assert loose, "some placeholders have no city near them"
    out = _plan({"pin": loose[0]})
    assert out["city"] is None
    assert (out["place_precision"], out["place_source"]) == ("district", "pin")


def test_each_city_of_a_pin_is_ascii() -> None:
    """B1 of the review: "Ghāziābād" never matched a filter of "Ghaziabad"."""
    pins = pd.pins()
    assert all(p.city.isascii() for p in pins.values())
    assert (pins["201001"].city, pins["416001"].city) == ("Ghaziabad", "Kolhapur")


def test_the_accent_fold_strips_the_marks_of_a_transliteration() -> None:
    assert pd.fold_accents("Ghāziābād") == "ghaziabad"
    assert pd.fold_accents("KOLHĀPUR") == "kolhapur"
    assert pd.fold_accents("Ṭhāṇe") == "thane"
    assert len(pd.ACCENT_FROM) == len(pd.ACCENT_TO)


# ── 3. The states ───────────────────────────────────────────────────────────


def test_the_states_are_the_datameet_names() -> None:
    assert {name for name, _, _ in pd.INDIA_STATES} == DATAMEET_STATES
    assert len(pd.INDIA_STATES) == 36
    assert len(pd.STATE_CODE) == 36 and len(pd.ADMIN1_STATE) == 36


def test_the_screen_lists_the_same_states() -> None:
    """`lib/places.ts::INDIA_STATES` is the twin of this list, read from its source."""
    import re
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "workbench" / "control_plane" / "src"
              / "app" / "crm" / "lib" / "places.ts").read_text(encoding="utf-8")
    block = source.split("export const INDIA_STATES", 1)[1].split("];", 1)[0]
    assert re.findall(r'"([^"]+)"', block) == [name for name, _, _ in pd.INDIA_STATES]
    # CRX 10g-2: the codes of the same list, in the same order (the address of a quote).
    codes = source.split("export const INDIA_STATE_CODES", 1)[1].split('"')[1].split()
    assert [pd.STATE_NAME[c] for c in codes] == [name for name, _, _ in pd.INDIA_STATES]


def test_each_pin_names_a_state_of_the_list_and_each_state_has_a_pin() -> None:
    named = {p.state_name for p in pd.pins().values()}
    assert named == DATAMEET_STATES


@pytest.mark.parametrize(("typed", "code"), [
    ("Karnataka", "KA"), ("karnataka", "KA"), ("KA", "KA"), ("Orissa", "OD"),
    ("Pondicherry", "PY"), ("Jammu and Kashmir", "JK"), ("Andaman and Nicobar Islands", "AN"),
    ("Atlantis", None), ("", None),
])
def test_a_typed_state_finds_its_code(typed: str, code: str | None) -> None:
    assert pd.india_state(typed) == code


# ── 4. GSTIN state codes ────────────────────────────────────────────────────


def test_the_gstin_codes_name_states_of_the_list() -> None:
    # 01 to 38: 25 and 26 are one territory now, and 28 and 37 are one state.
    assert sorted(pd.GSTIN_STATES) == [f"{n:02d}" for n in range(1, 39)]
    assert set(pd.GSTIN_STATES.values()) <= set(pd.STATE_NAME)
    assert "97" not in pd.GSTIN_STATES, "the other territory names no state"
    assert pd.STATE_NAME[pd.GSTIN_STATES["29"]] == "Karnataka"
    assert pd.STATE_NAME[pd.GSTIN_STATES["27"]] == "Maharashtra"


def test_a_gstin_in_a_tax_field_names_its_state() -> None:
    assert places.gstin_state_of({"gstin": _gstin("29")}) == "KA"
    assert places.gstin_state_of({"GST_No": f"GSTIN: {_gstin('27')}"}) == "MH"
    # A field whose name is no tax word is not read.
    assert places.gstin_state_of({"notes": _gstin("29")}) is None
    # Except the certified tax id field of the companies.
    assert places.gstin_state_of({"registration": _gstin("29")}, "registration") == "KA"
    # A wrong check character is no GSTIN.
    bad = _gstin("29")[:-1] + ("A" if _gstin("29")[-1] != "A" else "B")
    assert places.gstin_state_of({"gstin": bad}) is None


# ── 5. City names ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("old", sorted(pd.CITY_ALIASES))
def test_each_old_city_name_finds_a_city(old: str) -> None:
    found = pd.find_city("IN", old)
    assert found is not None, f"{old} -> {pd.CITY_ALIASES[old]} is no city of the file"
    assert pd.fold(found.name) == pd.CITY_ALIASES[old] or pd.fold(
        found.ascii_name) == pd.CITY_ALIASES[old]


def test_a_city_of_a_state_wins_over_a_larger_one_of_another() -> None:
    assert pd.find_city("IN", "Aurangabad", "BR").state_code == "BR"
    assert pd.find_city("IN", "Aurangabad").state_code == "MH", "the largest wins"


# ── 6. The rules of a write ─────────────────────────────────────────────────

EMPTY = dict.fromkeys(places.PLACE_COLUMNS)


def _plan(typed: dict, stored: dict | None = None, gstin: str | None = None) -> dict:
    return places.plan_place(places.clean_typed(typed), {**EMPTY, **(stored or {})}, gstin)


def test_a_pin_fills_the_district_the_state_the_country_and_the_point() -> None:
    out = _plan({"pin": "560 066"})
    assert out["pin"] == "560066"
    assert (out["district"], out["state_name"], out["state_code"], out["country_code"]) == (
        "Bengaluru Urban", "Karnataka", "KA", "IN")
    assert out["city"] == "Bengaluru"
    assert out["lat"] == pd.pins()["560066"].lat
    assert (out["place_precision"], out["place_source"]) == ("pin", "pin")


def test_a_typed_value_wins_over_the_pin() -> None:
    out = _plan({"pin": "560066", "city": "Whitefield", "state_name": "kerala"})
    assert out["city"] == "Whitefield"
    assert out["state_name"] == "Kerala", "typed, and in its DataMeet form"
    assert out["district"] == "Bengaluru Urban", "the PIN fills what was not typed"


@pytest.mark.parametrize(("pin", "code"), [("999999", "pin_unknown"), ("012345", "pin_shape"),
                                           ("5600", "pin_shape")])
def test_a_bad_pin_is_a_422_with_a_next_step(pin: str, code: str) -> None:
    with pytest.raises(HTTPException) as caught:
        _plan({"pin": pin})
    assert caught.value.status_code == 422
    assert caught.value.detail["code"] == code
    assert "type the city" in caught.value.detail["message"]


def test_a_city_with_a_country_gives_the_point_of_the_city() -> None:
    out = _plan({"city": "Bangalore", "country_code": "in"})
    assert out["country_code"] == "IN"
    assert (out["lat"], out["lng"]) == (pd.find_city("IN", "Bengaluru").lat,
                                        pd.find_city("IN", "Bengaluru").lng)
    assert (out["place_precision"], out["place_source"]) == ("city", "typed")
    assert out["state_name"] is None, "a city fills no state"


def test_an_unknown_city_keeps_no_point() -> None:
    out = _plan({"city": "Nowhere Town", "country_code": "IN"})
    assert out["lat"] is None and out["place_precision"] == "city"


def test_a_gstin_fills_an_empty_state_only() -> None:
    out = _plan({}, gstin="KA")
    assert (out["state_name"], out["country_code"]) == ("Karnataka", "IN")
    assert (out["place_precision"], out["place_source"]) == ("state", "gstin")
    # A stored state, typed or filled, never moves for a GSTIN.
    assert _plan({}, {"state_name": "Kerala", "state_code": "KL", "country_code": "IN",
                      "place_precision": "state", "place_source": "typed"}, "KA") == {}


def test_a_state_of_a_gstin_follows_a_corrected_gstin() -> None:
    filled = _plan({}, gstin="KA")
    moved = _plan({}, filled, "MH")
    assert (moved["state_name"], moved["place_source"]) == ("Maharashtra", "gstin")
    # A typed state never follows.
    typed = _plan({"state_name": "Goa"}, filled)
    assert _plan({}, {**filled, **typed}, "MH") == {}


def test_a_write_that_types_nothing_keeps_the_source() -> None:
    filled = _plan({}, gstin="KA")
    assert filled["place_source"] == "gstin"
    # A later write of the record that names no place changes nothing.
    assert _plan({}, filled, "KA") == {}
    assert _plan({}, filled) == {}
    # A typed city makes the place typed.
    assert _plan({"city": "Mysuru"}, filled)["place_source"] == "typed"


def test_a_new_pin_moves_the_place_and_an_unchanged_one_keeps_its_point() -> None:
    first = _plan({"pin": "560066"})
    assert _plan({}, first) == {}, "nothing changes"
    moved = _plan({"pin": "411001"}, first)
    assert (moved["state_name"], moved["district"]) == ("Maharashtra", "Pune")
    kept = _plan({"city": "Whitefield"}, first)
    assert kept["lat"] == first["lat"] and kept["place_precision"] == "pin"


def test_a_cleared_pin_takes_its_district_and_its_point() -> None:
    first = _plan({"pin": "560066"})
    out = _plan({"pin": None, "city": "Mumbai", "state_name": "Maharashtra"}, first)
    assert out["pin"] is None and out["district"] is None
    assert out["lat"] == pd.find_city("IN", "Mumbai").lat and out["place_precision"] == "city"
    # Round 4 NIT: "Mumbai" with the state of the PIN (Karnataka) is no city there.
    assert _plan({"pin": None, "city": "Mumbai"}, first)["lat"] is None


def test_a_state_off_the_list_of_india_is_a_422() -> None:
    with pytest.raises(HTTPException) as caught:
        _plan({"state_name": "Atlantis", "country_code": "IN"})
    assert caught.value.detail["code"] == "state_unknown"


def test_a_state_of_another_country_stays_as_typed() -> None:
    out = _plan({"state_name": "Bavaria", "country_code": "DE"})
    assert (out["state_name"], out["state_code"], out["place_precision"]) == (
        "Bavaria", None, "state")


def test_a_clear_empties_every_column() -> None:
    first = _plan({"pin": "560066"})
    assert places.plan_place({}, first, clear=True) == EMPTY


# ── 7. The filter grammar ───────────────────────────────────────────────────


def _filters(entity, pairs, monkeypatch) -> tuple[list[str], dict]:
    monkeypatch.setattr(places, "_on", lambda org=None: True)
    return places.list_filters(entity, pairs)


def test_the_filters_bind_every_value(monkeypatch) -> None:
    clauses, bound = _filters(LEADS, [("place.state", "karnataka"), ("place.country", "in"),
                                      ("place.city", "Ghāziābād")], monkeypatch)
    assert {k: bound[k] for k in ("pl_state", "pl_country", "pl_city")} == {
        "pl_state": ["karnataka"], "pl_country": ["IN"], "pl_city": ["ghaziabad"]}
    assert (bound["pl_from"], bound["pl_to"]) == (pd.ACCENT_FROM, pd.ACCENT_TO)
    joined = " ".join(clauses)
    assert "lower(state_name)" in joined and "translate(lower(city)" in joined
    assert "karnataka" not in joined.lower().replace("pl_state", "")
    assert "hazi" not in joined


def test_a_deal_filters_by_its_company(monkeypatch) -> None:
    (clause,), _ = _filters(DEALS, [("place.state", "Karnataka")], monkeypatch)
    assert clause.startswith("company_id IN (SELECT pc.id FROM crm_companies pc")
    (none,), _ = _filters(DEALS, [("place", "none")], monkeypatch)
    assert none.startswith("(company_id IS NULL OR company_id IN")


@pytest.mark.parametrize("pairs", [
    [("place", "some")], [("place.zip", "1")], [("place", "none"), ("place.state", "Goa")],
    [("place.country", "India")],
])
def test_a_bad_filter_is_a_422(pairs, monkeypatch) -> None:
    with pytest.raises(HTTPException) as caught:
        _filters(LEADS, pairs, monkeypatch)
    assert caught.value.status_code == 422


def test_a_mirror_crm_takes_no_pair(monkeypatch) -> None:
    monkeypatch.setattr(places, "_on", lambda org=None: True)
    assert places.list_filters(LEADS, [("place.state", "Goa")], mirror=True) == ([], {})


def test_off_the_flag_no_pair_is_taken(monkeypatch) -> None:
    monkeypatch.setattr(places, "_on", lambda org=None: False)
    assert places.list_filters(LEADS, [("place.zip", "bad")]) == ([], {})


# ── Round 3: what the screen shows is what the gateway stores (B2 gap) ─────

SCREEN = Path(__file__).resolve().parents[1] / "fixtures" / "crm_places_screen_saves.json"


def _screen_cases() -> list[dict]:
    import json

    return json.loads(SCREEN.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", _screen_cases(), ids=lambda c: c["name"])
def test_what_the_screen_shows_is_what_is_stored(case: dict) -> None:
    """`components/crmPlaces.test.ts` makes `shown` and `body` from the edits;
    here the gateway stores the body over the stored place."""
    if case["lookup"]:
        assert case["lookup"] == places._pin_wire(pd.pins()[case["lookup"]["pin"]])
    stored = {**EMPTY, **case["stored"]}
    out = places.plan_place(places.clean_typed(case["body"]), stored) or stored
    shown = {k: (v or None) for k, v in case["shown"].items()}
    assert {k: out[k] for k in shown} == shown


#: A place that a PIN filled: 560066, Bengaluru Urban.
PIN_PLACE = {"country_code": "IN", "state_code": "KA", "state_name": "Karnataka",
             "district": "Bengaluru Urban", "city": "Bengaluru", "pin": "560066",
             "lat": pd.pins()["560066"].lat, "lng": pd.pins()["560066"].lng,
             "place_precision": "pin", "place_source": "pin"}


@pytest.mark.parametrize(("key", "keeps"), [
    ("city", {"state_name": "Karnataka", "country_code": "IN"}),
    ("state_name", {"city": "Bengaluru", "country_code": "IN", "state_code": None}),
    ("country_code", {"city": "Bengaluru", "state_name": "Karnataka", "state_code": None}),
])
def test_a_cleared_input_beside_a_kept_pin_stays_empty(key: str, keeps: dict) -> None:
    """Round 4 SHOULD-FIX 3: a key that the body names with null is a typed
    clear. The PIN does not fill it again, and the source is `typed`."""
    body = {"country_code": "IN", "state_name": "Karnataka", "city": "Bengaluru", "pin": "560066"}
    out = _plan({**body, key: None}, PIN_PLACE)
    assert out[key] is None
    assert {k: out[k] for k in keeps} == keeps
    assert (out["pin"], out["lat"], out["place_precision"]) == ("560066", PIN_PLACE["lat"], "pin")
    assert out["place_source"] == "typed"
    # A body that leaves the key out still takes it from the PIN.
    assert _plan({k: v for k, v in body.items() if k != key}, PIN_PLACE) == {}


def test_a_gstin_does_not_fill_a_state_that_the_body_cleared() -> None:
    body = {"country_code": "IN", "state_name": None, "city": "Bengaluru", "pin": "560066"}
    cleared = _plan(body, PIN_PLACE, "KA")
    assert cleared["state_name"] is None
    # A later write that names no place (an edit of the GSTIN field) keeps it empty.
    assert _plan({}, cleared, "KA") == {}
    assert _plan({"state_name": None}, {**EMPTY, "state_name": "Karnataka", "state_code": "KA",
                                        "country_code": "IN", "place_precision": "state",
                                        "place_source": "gstin"}, "KA")["state_name"] is None


def test_a_typed_place_keeps_the_point_of_its_pin() -> None:
    """Rule 3 holds for a place that a typed clear made `typed`: a later write
    with no PIN keeps the point of the PIN."""
    cleared = _plan({"city": None, "pin": "560066"}, PIN_PLACE)
    assert cleared["place_source"] == "typed"
    later = _plan({"city": "Whitefield"}, cleared)
    assert (later["lat"], later["lng"], later["place_precision"]) == (
        PIN_PLACE["lat"], PIN_PLACE["lng"], "pin")


def test_a_city_of_another_state_gives_no_point() -> None:
    """Round 4 NIT: "Pune" typed in Karnataka is no city of Karnataka."""
    assert pd.find_city("IN", "Pune", "KA") is None
    out = _plan({"country_code": "IN", "state_name": "Karnataka", "city": "Pune"})
    assert (out["city"], out["lat"], out["lng"]) == ("Pune", None, None)
    assert pd.find_city("IN", "Leh", "LA") is not None


def test_a_pin_of_the_body_beats_a_gstin() -> None:
    """Round 3 S1: typed, then a PIN of the same body, then a GSTIN."""
    filled = _plan({}, gstin="KA")
    moved = _plan({"pin": "411001"}, filled, "KA")
    assert (moved["state_name"], moved["place_source"]) == ("Maharashtra", "pin")
    both = _plan({"pin": "560066"}, filled, "MH")
    assert both["state_name"] == "Karnataka"


# ── Task 6296 (CRX 11a-b): the words of a typed city, the null of a create, the town limit ──


def test_a_typed_city_that_differs_from_the_pin_is_typed_not_a_pin_fill() -> None:
    out = _plan({"pin": "122001", "city": "Manesar", "state_name": "Haryana"})
    assert out["city"] == "Manesar"
    assert out["lat"] == pd.pins()["122001"].lat, "the point stays the point of the PIN"
    assert (out["place_precision"], out["place_source"]) == ("city", "typed")
    # The city that the PIN gives (case apart) is still a PIN fill.
    same = _plan({"pin": "122001", "city": "gurugram"})
    assert same["place_source"] == "pin"


def test_a_create_reads_a_null_as_not_given_and_an_update_as_a_typed_clear() -> None:
    nulls = {"country_code": None, "state_name": None, "district": None, "city": None, "pin": "560066"}
    # What `plan_for_write` hands to `plan_place` for a create: the nulls dropped.
    created = _plan({k: v for k, v in places.clean_typed(nulls).items() if v is not None})
    assert (created["country_code"], created["state_code"]) == ("IN", "KA")
    assert created["lat"] is not None and created["place_source"] == "pin"
    # An update keeps the rule: a named null clears the stored city.
    stored = {**created}
    cleared = _plan({"city": None}, stored)
    assert cleared["city"] is None and cleared["place_source"] == "typed"


def _build_script():
    import importlib.util
    import sys

    path = Path(__file__).resolve().parents[2] / "scripts" / "build_place_data.py"
    spec = importlib.util.spec_from_file_location("build_place_data_6296", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_district_town_has_a_distance_limit_with_leh_and_kargil_outside_it() -> None:
    build = _build_script()
    tables = build._tables()
    row = lambda pin, state, district, lat, lng: [  # noqa: E731
        "IN", pin, "Office", "State", state, district, "", "", "", str(lat), str(lng), "4"]
    # Not used by `_district_key`: it reads admin1 (r[4]) and district (r[5]).
    admin1 = next(code for code, st in tables.ADMIN1_STATE.items() if st == "KA")
    leh_admin1 = next(code for code, st in tables.ADMIN1_STATE.items() if st == "JK")
    offices = {
        "560001": [row("560001", admin1, "Mysore", 12.0, 77.0)],
        "194101": [row("194101", leh_admin1, "Leh", 34.0, 77.5)],
    }
    postal = {"560001": (12.0, 77.0), "194101": (34.0, 77.5)}
    shared: build.Counter = build.Counter()
    # A town named Mysore 200 km away, and a town named Leh 190 km away.
    by_state = {
        "KA": [["Mysore", "Mysore", "", "", "12.0", "79.0", "900000"]],
        "LA": [["Leh", "Leh", "", "", "35.7", "77.5", "30000"]],
    }
    points = build._district_points(tables, offices, postal, shared, by_state)
    assert points[("KA", "Mysore")] == (12.0, 77.0), "a town 200 km away is not the district town"
    assert points[("LA", "Leh")] == (35.7, 77.5), "Leh keeps its town, 190 km away"
    near = {"KA": [["Mysore", "Mysore", "", "", "12.3", "77.0", "900000"]]}
    assert build._district_points(tables, offices, postal, shared, near)[("KA", "Mysore")] == (12.3, 77.0)


@pytest.mark.parametrize("typed", [{"state_name": "KA"}, {"city": "Bangalore"}, {"city": "bengaluru"},
                                   {"state_name": "karnataka"}])
def test_another_form_of_what_the_pin_gives_stays_a_pin_fill(typed: dict) -> None:
    assert _plan({"pin": "560066", **typed})["place_source"] == "pin"


def test_lookup_ranks_the_home_country_first_when_none_is_picked() -> None:
    """CRX 11a-c: "pu" with no country gives Pune before the larger Chinese cities."""
    from gateway import places_data as pd

    free = pd.search_cities(None, "pu", 10)
    assert free[0].ascii_name == "Pune" and free[0].country_code == "IN"
    seen_foreign = False
    for city in free:  # India first as one block, then the rest
        if city.country_code != "IN":
            seen_foreign = True
        assert not (seen_foreign and city.country_code == "IN")
    china = pd.search_cities("CN", "pu", 10)
    assert china and all(c.country_code == "CN" for c in china)
