"""Make the place lookup files of the gateway from GeoNames (CRX rung 11a).

Spec: ``project-docs/specs/crm_complete.md`` §18, slice 11a (task 6240). The
files and their credit: ``apps/services/gateway/gateway/places_data/README.md``.

Usage (the downloads are untrusted data: put each in a new empty folder, and
run this script from the repo with ``-I``)::

    curl -L -o <dl1>/IN.zip https://download.geonames.org/export/zip/IN.zip
    curl -L -o <dl2>/cities15000.zip \\
        https://download.geonames.org/export/dump/cities15000.zip
    curl -L -o <dl3>/IN.zip https://download.geonames.org/export/dump/IN.zip
    uv run python -I scripts/build_place_data.py <dl1>/IN.zip \\
        <dl2>/cities15000.zip <dl3>/IN.zip

The first ``IN.zip`` is the postal codes, and the third is the gazetteer of
India (every named place). The script reads the zip files as data, and it
writes ``in_pins.tsv.gz`` and ``cities.tsv.gz`` beside
``places_data/__init__.py``. The gzip time stamp is 0 and the rows are sorted,
so the same input gives the same bytes.

**The PIN rows.** GeoNames lists each post office of a PIN code. One PIN row is:

* the district: the ``admin2`` name that the most post offices of the PIN carry
  (a tie goes to the first name in A to Z order), with the official name of
  :data:`DISTRICT_NAMES` in place of a GeoNames name.
* the state: the ``admin1`` code of the PIN, as the ISO code of
  ``places_data.INDIA_STATES``. GeoNames still puts Leh and Kargil in Jammu &
  Kashmir, so a PIN of those two districts goes to Ladakh.
* the city: a city of ``cities15000`` in the same state, whose name is the
  sub-district (``admin3``) or the district of the PIN, or a new name of it
  (``places_data.CITY_ALIASES``). Its ASCII name is kept, so a filter needs no
  accent. The city must lie :data:`DISTRICT_RADIUS_KM` or less from the
  district point, and 20 km or less from the point below.
* the point and ``exact``. Each rule needs an ANCHOR: the city of the PIN, else
  its district point. The district point is the town of ``cities15000`` that
  carries the name of the district, else the median of the postal means of the
  district that no other PIN shares. The first rule that holds wins:

  1. The places of the gazetteer that carry the name of a post office of the
     PIN, in the same state, 30 km or less from the anchor: their median
     point. ``exact`` is 1.
  2. The mean point of the post offices, when fewer than :data:`SHARED_MAX`
     PINs share it, and it lies near the anchor: 20 km from a city, or
     :data:`ANCHOR_RADIUS_KM` from a district point. ``exact`` is 1.
  3. Else the point of the city, when it lies :data:`DISTRICT_RADIUS_KM` or
     less from the centre of the district, or else the centre, with no city.
     The centre is the median of the exact points of the district, else its
     district point. ``exact`` is 0, and a write stores the precision ``city``
     or ``district``.

  An exact point that :data:`SHARED_MAX` or more PINs share is a placeholder
  too, and so is an exact point more than :data:`DISTRICT_RADIUS_KM` from the
  median of the exact points of its district. Both take rule 3. So no village
  or town of the same name 500 km away gives a PIN its point.
"""

from __future__ import annotations

import argparse
import gzip
import importlib.util
import io
import math
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "apps" / "services" / "gateway" / "gateway" / "places_data"

#: The farthest a city, or a place of a post office, may be from the PIN, in km.
CITY_RADIUS_KM = 30.0
#: The farthest the mean point of the post offices may be from the city, in km.
POSTAL_RADIUS_KM = 20.0
#: The farthest the mean point may be from the district point of a PIN with no city.
ANCHOR_RADIUS_KM = 50.0
#: The farthest an exact point may be from the median of the exact points of its district.
DISTRICT_RADIUS_KM = 50.0
#: A point that this many PINs or more share is a placeholder.
SHARED_MAX = 5
#: The districts of Ladakh, which GeoNames still puts in Jammu & Kashmir.
LADAKH_DISTRICTS = frozenset({"leh", "kargil", "leh ladakh"})
#: The town that carries the name of its district counts only when it lies this
#: far or less from the postal median of the district (task 6296). A town of the
#: same name in another part of the state is not the district town.
DISTRICT_TOWN_KM = 70.0
#: The two districts whose postal means GeoNames puts 190 km from the town (see
#: :func:`_district_points`), so they have no limit.
DISTRICT_TOWN_ANY = frozenset({"leh", "kargil"})
#: (state, GeoNames district) → the official name of the district. GeoNames
#: calls Bengaluru Urban "Bengaluru", and Bengaluru Rural by its old name.
DISTRICT_NAMES: dict[tuple[str, str], str] = {
    ("KA", "Bengaluru"): "Bengaluru Urban",
    ("KA", "Bangalore Rural"): "Bengaluru Rural",
}
#: The words of a post office name that are no place: "Whitefield S.O" is
#: Whitefield, and "Pune H.O" is Pune.
OFFICE_WORDS = frozenset({
    "ho", "so", "bo", "h o", "s o", "b o", "gpo", "post office", "po", "nso",
    "mdg", "edso",
})


def _tables() -> ModuleType:
    """``places_data/__init__.py``, loaded by its path, so the gateway does not load."""
    spec = importlib.util.spec_from_file_location("places_data", DATA / "__init__.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass reads its own module from `sys.modules`.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _lines(archive: Path, member: str) -> list[list[str]]:
    with zipfile.ZipFile(archive) as z:
        text = z.read(member).decode("utf-8")
    return [line.split("\t") for line in text.splitlines() if line.strip()]


def _km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """The great-circle distance between two points, in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def _majority(values: list[str]) -> str:
    counts = Counter(v for v in values if v and v != "NA")
    if not counts:
        return ""
    best = max(counts.values())
    return sorted(v for v, n in counts.items() if n == best)[0]


def _median(points: list[tuple[float, float]]) -> tuple[float, float]:
    return (statistics.median(p[0] for p in points), statistics.median(p[1] for p in points))


def _office_name(tables: ModuleType, raw: str) -> str:
    """The place name inside a post office name: "Whitefield S.O" → "whitefield"."""
    words = tables.fold(raw.replace(".", " ").replace("(", " ").replace(")", " ")).split()
    while words and (words[-1] in OFFICE_WORDS or " ".join(words[-2:]) in OFFICE_WORDS):
        words = words[:-2] if " ".join(words[-2:]) in OFFICE_WORDS else words[:-1]
    return " ".join(words)


def build_cities(tables: ModuleType, rows: list[list[str]]) -> list[list[str]]:
    """The city rows: name, ascii name, country, state (India only), lat, lng,
    population. GeoNames ``cities15000`` columns: 1 name, 2 ascii name,
    4 latitude, 5 longitude, 8 country code, 10 admin1 code, 14 population."""
    out = []
    for r in rows:
        name, ascii_name, country = r[1].strip(), r[2].strip(), r[8].strip().upper()
        if not name or len(country) != 2 or "\t" in name:
            continue
        state = tables.ADMIN1_STATE.get(r[10].strip(), "") if country == "IN" else ""
        out.append([
            name, "" if ascii_name == name else ascii_name, country, state,
            f"{float(r[4]):.4f}", f"{float(r[5]):.4f}", str(int(r[14] or 0)),
        ])
    out.sort(key=lambda row: (row[2], row[0], row[3], row[4], row[5]))
    return out


def _gazetteer(tables: ModuleType, rows: list[list[str]]) -> dict[tuple[str, str], list[tuple[float, float]]]:
    """(state, folded name) → the points of the populated places of India
    (feature class ``P``). Gazetteer columns: 1 name, 2 ascii name,
    4 latitude, 5 longitude, 6 feature class, 10 admin1 code."""
    found: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for r in rows:
        if len(r) < 11 or r[6] != "P":
            continue
        state = tables.ADMIN1_STATE.get(r[10].strip())
        if state is None:
            continue
        point = (float(r[4]), float(r[5]))
        for name in {tables.fold(r[1]), tables.fold(r[2])} - {""}:
            found[(state, name)].append(point)
    return found


def _city_of(tables: ModuleType, by_state: dict[str, list[list[str]]], state: str,
             wants: list[str], near: tuple[float, float]) -> list[str] | None:
    """The city of ``cities15000`` that a PIN names (sub-district first, then
    district), the nearest to *near* (the district point) when two share the
    name. A city more than :data:`DISTRICT_RADIUS_KM` from *near* is a town of
    the same name in another part of the state, so it does not count."""
    for want in wants:
        key = tables.fold(want)
        keys = {key, tables.CITY_ALIASES.get(key, key)} - {""}
        named = [c for c in by_state.get(state, ())
                 if keys & {tables.fold(c[0]), tables.fold(c[1] or c[0])}
                 and _km(near[0], near[1], float(c[4]), float(c[5])) <= DISTRICT_RADIUS_KM]
        if named:
            return min(named, key=lambda c: (_km(near[0], near[1], float(c[4]), float(c[5])),
                                             -int(c[6])))
    return None


def _district_points(tables: ModuleType, offices: dict[str, list[list[str]]],
                     postal: dict[str, tuple[float, float]], shared: Counter,
                     by_state: dict[str, list[list[str]]]) -> dict:
    """(state, GeoNames district) → the district point: the town of
    ``cities15000`` that carries the name of the district, in its state (the
    nearest to the postal median, when two do). Else the median of the postal
    means of its PINs that no other PIN shares (else of all its PINs).

    The town counts only within :data:`DISTRICT_TOWN_KM` of the median, and
    Leh and Kargil have no limit.

    The town comes first because GeoNames puts whole districts at wrong
    postal means: the PINs of Leh sit 190 km away, in Jammu & Kashmir."""
    loose: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    alone: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for pin, group in offices.items():
        key = _district_key(tables, group)
        loose[key].append(postal[pin])
        if shared[(round(postal[pin][0], 4), round(postal[pin][1], 4))] < SHARED_MAX:
            alone[key].append(postal[pin])
    points = {}
    for key, found in loose.items():
        median = _median(alone.get(key) or found)
        state, raw = key
        name = DISTRICT_NAMES.get(key, raw)
        wants = {tables.fold(w) for w in (raw, name)} - {""}
        wants |= {tables.CITY_ALIASES.get(w, w) for w in wants}
        towns = [c for c in by_state.get(state, ())
                 if wants & {tables.fold(c[0]), tables.fold(c[1] or c[0])}]
        if not wants & DISTRICT_TOWN_ANY:
            towns = [c for c in towns
                     if _km(median[0], median[1], float(c[4]), float(c[5])) <= DISTRICT_TOWN_KM]
        town = min(towns, key=lambda c: (_km(median[0], median[1], float(c[4]), float(c[5])),
                                         -int(c[6])), default=None)
        points[key] = (float(town[4]), float(town[5])) if town else median
    return points


def _district_key(tables: ModuleType, group: list[list[str]]) -> tuple[str, str]:
    """(state, GeoNames district) of a PIN, with Leh and Kargil in Ladakh."""
    state = tables.ADMIN1_STATE.get(_majority([r[4] for r in group]))
    if state is None:
        raise SystemExit(f"PIN {group[0][1]}: unknown admin1 code {group[0][4]!r}")
    district = _majority([r[5] for r in group])
    return ("LA" if tables.fold(district) in LADAKH_DISTRICTS else state), district


def _plan_pin(tables: ModuleType, group: list[list[str]], point: tuple[float, float],
              shared: Counter, by_state: dict[str, list[list[str]]],
              places: dict[tuple[str, str], list[tuple[float, float]]],
              districts: dict) -> dict:
    """Rules 1 and 2 for one PIN: its state, district, city, point and ``exact``.
    Both rules need an anchor: the city of the PIN, else its district point."""
    state, raw_district = _district_key(tables, group)
    district_point = districts[(state, raw_district)]
    city = _city_of(tables, by_state, state, [_majority([r[7] for r in group]), raw_district],
                    district_point)
    anchor = (float(city[4]), float(city[5])) if city else district_point
    radius = POSTAL_RADIUS_KM if city else ANCHOR_RADIUS_KM
    # Rule 1: the places that carry the names of the post offices, near the anchor.
    found: list[tuple[float, float]] = []
    for name in {_office_name(tables, r[2]) for r in group} - {""}:
        found.extend(p for p in places.get((state, name), ())
                     if _km(anchor[0], anchor[1], p[0], p[1]) <= CITY_RADIUS_KM)
    if found:
        return {"state": state, "raw_district": raw_district, "city": city,
                "point": _median(found), "exact": True}
    # Rule 2: the postal mean, when no other PIN shares it and it lies near the anchor.
    alone = shared[(round(point[0], 4), round(point[1], 4))] < SHARED_MAX
    near = _km(point[0], point[1], anchor[0], anchor[1]) <= radius
    return {"state": state, "raw_district": raw_district, "city": city, "point": point,
            "exact": alone and near}


def _fall_back(tables: ModuleType, plan: dict[str, dict],
               districts: dict) -> None:
    """A shared exact point is a placeholder too, and so is an exact point more than
    :data:`DISTRICT_RADIUS_KM` from the median of the exact points of its district.
    Rule 3: a placeholder takes its city, when the city lies within
    :data:`DISTRICT_RADIUS_KM` of the centre of its district, else the centre,
    with no city and ``exact`` 0. The centre is the median of the exact points
    of the district, else (a district with no exact point) its district point."""
    counts = Counter((round(v["point"][0], 4), round(v["point"][1], 4))
                     for v in plan.values() if v["exact"])
    for v in plan.values():
        if v["exact"] and counts[(round(v["point"][0], 4), round(v["point"][1], 4))] >= SHARED_MAX:
            v["exact"] = False
    for _ in range(10):
        medians: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
        for v in plan.values():
            if v["exact"]:
                medians[(v["state"], v["raw_district"])].append(v["point"])
        middle = {key: _median(points) for key, points in medians.items()}
        far = [v for v in plan.values() if v["exact"] and _km(
            *v["point"], *middle[(v["state"], v["raw_district"])]) > DISTRICT_RADIUS_KM]
        if not far:
            break
        for v in far:
            v["exact"] = False
    centres = _centres(plan, districts)
    for v in plan.values():
        if v["exact"]:
            continue
        centre = centres[(v["state"], v["raw_district"])]
        city = v["city"]
        if city and _km(*centre, float(city[4]), float(city[5])) <= DISTRICT_RADIUS_KM:
            v["point"] = (float(city[4]), float(city[5]))
        else:
            v["city"], v["point"] = None, centre


def _centres(plan: dict[str, dict], districts: dict) -> dict:
    """(state, GeoNames district) → the centre of the district: the median of
    its exact points, else its district point."""
    exact: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for v in plan.values():
        if v["exact"]:
            exact[(v["state"], v["raw_district"])].append(v["point"])
    return {key: (_median(exact[key]) if exact.get(key) else point)
            for key, point in districts.items()}


def _pin_row(pin: str, v: dict) -> list[str]:
    city = v["city"]
    # A PIN far from the city that its district names is no part of it.
    if city and _km(v["point"][0], v["point"][1], float(city[4]), float(city[5])) > POSTAL_RADIUS_KM:
        city = None
    district = DISTRICT_NAMES.get((v["state"], v["raw_district"]), v["raw_district"])
    return [pin, district, v["state"], (city[1] or city[0]) if city else "",
            f"{v['point'][0]:.4f}", f"{v['point'][1]:.4f}", "1" if v["exact"] else "0"]


def build_pins(tables: ModuleType, rows: list[list[str]], cities: list[list[str]],
               gazetteer: list[list[str]]) -> list[list[str]]:
    """The PIN rows: pin, district, state, city, lat, lng, exact. GeoNames
    postal columns: 1 postal code, 2 place name, 4 admin1 code, 5 admin2
    name, 7 admin3 name, 9 latitude, 10 longitude. The rules are the
    docstring of this module."""
    offices: dict[str, list[list[str]]] = defaultdict(list)
    for r in rows:
        pin = r[1].strip()
        if r[0] == "IN" and len(pin) == 6 and pin.isdigit() and r[9] and r[10]:
            offices[pin].append(r)
    by_state: dict[str, list[list[str]]] = defaultdict(list)
    for c in cities:
        if c[2] == "IN" and c[3]:
            by_state[c[3]].append(c)
    places = _gazetteer(tables, gazetteer)
    postal = {pin: (sum(float(r[9]) for r in group) / len(group),
                    sum(float(r[10]) for r in group) / len(group))
              for pin, group in offices.items()}
    shared = Counter((round(p[0], 4), round(p[1], 4)) for p in postal.values())
    districts = _district_points(tables, offices, postal, shared, by_state)
    plan = {pin: _plan_pin(tables, offices[pin], postal[pin], shared, by_state, places, districts)
            for pin in sorted(offices)}
    _fall_back(tables, plan, districts)
    return [_pin_row(pin, plan[pin]) for pin in sorted(plan)]


def _write(path: Path, header: list[str], rows: list[list[str]]) -> None:
    body = "\n".join("\t".join(r) for r in [header, *rows]) + "\n"
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0, compresslevel=9) as z:
        z.write(body.encode("utf-8"))
    path.write_bytes(buffer.getvalue())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("postal_zip", type=Path, help="GeoNames postal codes, IN.zip")
    parser.add_argument("cities_zip", type=Path, help="GeoNames cities15000.zip")
    parser.add_argument("gazetteer_zip", type=Path, help="GeoNames gazetteer dump, IN.zip")
    parser.add_argument("--out", type=Path, default=DATA)
    args = parser.parse_args(argv)
    tables = _tables()
    cities = build_cities(tables, _lines(args.cities_zip, "cities15000.txt"))
    pins = build_pins(tables, _lines(args.postal_zip, "IN.txt"), cities,
                      _lines(args.gazetteer_zip, "IN.txt"))
    _write(args.out / "cities.tsv.gz",
           ["name", "ascii", "country", "state", "lat", "lng", "population"], cities)
    _write(args.out / "in_pins.tsv.gz",
           ["pin", "district", "state", "city", "lat", "lng", "exact"], pins)
    with_city = sum(1 for p in pins if p[3])
    exact = sum(1 for p in pins if p[6] == "1")
    print(f"pins: {len(pins)} rows, {with_city} with a city, {exact} exact, "
          f"{len({p[2] for p in pins})} states")
    print(f"cities: {len(cities)} rows, {len({c[2] for c in cities})} countries")
    for name in ("cities.tsv.gz", "in_pins.tsv.gz"):
        print(f"{name}: {(args.out / name).stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
