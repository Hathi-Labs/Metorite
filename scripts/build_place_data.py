"""Make the place lookup files of the gateway from GeoNames (CRX rung 11a).

Spec: ``project-docs/specs/crm_complete.md`` §18, slice 11a (task 6240). The
files and their credit: ``apps/services/gateway/gateway/places_data/README.md``.

Usage (the downloads are untrusted data: put each in a new empty folder, and
run this script from the repo with ``-I``)::

    curl -L -o <dl>/IN.zip https://download.geonames.org/export/zip/IN.zip
    curl -L -o <dl2>/cities15000.zip \\
        https://download.geonames.org/export/dump/cities15000.zip
    uv run python -I scripts/build_place_data.py <dl>/IN.zip <dl2>/cities15000.zip

It reads the two zip files as data, and it writes ``in_pins.tsv.gz`` and
``cities.tsv.gz`` beside ``places_data/__init__.py``. The gzip time stamp is
0 and the rows are sorted, so the same input gives the same bytes.

**The PIN rows.** GeoNames lists each post office of a PIN code. One PIN row is:

* the district: the ``admin2`` name that the most post offices of the PIN carry
  (a tie goes to the first name in A to Z order), with the official name of
  :data:`DISTRICT_NAMES` in place of a GeoNames name.
* the state: the ``admin1`` code of the PIN, as the ISO code of
  ``places_data.INDIA_STATES``. GeoNames still puts Leh and Kargil in Jammu &
  Kashmir, so a PIN of those two districts goes to Ladakh.
* the centre: the mean of the points of its post offices.
* the city: a city of ``cities15000`` in the same state, 30 km or less from the
  centre, whose name is the sub-district (``admin3``) or the district of the
  PIN, or a new name of it (``places_data.CITY_ALIASES``). The sub-district is
  tried first. The largest such city wins. Else no city.
"""

from __future__ import annotations

import argparse
import gzip
import importlib.util
import io
import math
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "apps" / "services" / "gateway" / "gateway" / "places_data"

#: The farthest a city may be from the centre of a PIN, in km.
CITY_RADIUS_KM = 30.0
#: The districts of Ladakh, which GeoNames still puts in Jammu & Kashmir.
LADAKH_DISTRICTS = frozenset({"leh", "kargil", "leh ladakh"})
#: (state, GeoNames district) → the official name of the district. GeoNames
#: calls Bengaluru Urban "Bengaluru", and Bengaluru Rural by its old name.
DISTRICT_NAMES: dict[tuple[str, str], str] = {
    ("KA", "Bengaluru"): "Bengaluru Urban",
    ("KA", "Bangalore Rural"): "Bengaluru Rural",
}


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


def build_pins(tables: ModuleType, rows: list[list[str]],
               cities: list[list[str]]) -> list[list[str]]:
    """The PIN rows: pin, district, state, city, lat, lng. GeoNames postal
    columns: 1 postal code, 4 admin1 code, 5 admin2 name, 7 admin3 name,
    9 latitude, 10 longitude."""
    offices: dict[str, list[list[str]]] = defaultdict(list)
    for r in rows:
        pin = r[1].strip()
        if r[0] == "IN" and len(pin) == 6 and pin.isdigit() and r[9] and r[10]:
            offices[pin].append(r)
    by_state: dict[str, list[list[str]]] = defaultdict(list)
    for c in cities:
        if c[2] == "IN" and c[3]:
            by_state[c[3]].append(c)
    out = []
    for pin in sorted(offices):
        group = offices[pin]
        state = tables.ADMIN1_STATE.get(_majority([r[4] for r in group]))
        if state is None:
            raise SystemExit(f"PIN {pin}: unknown admin1 code {group[0][4]!r}")
        district = _majority([r[5] for r in group])
        if tables.fold(district) in LADAKH_DISTRICTS:
            state = "LA"
        lat = sum(float(r[9]) for r in group) / len(group)
        lng = sum(float(r[10]) for r in group) / len(group)
        city = ""
        for want in (_majority([r[7] for r in group]), district):
            key = tables.fold(want)
            keys = {key, tables.CITY_ALIASES.get(key, key)} - {""}
            near = [
                c for c in by_state.get(state, ())
                if keys & {tables.fold(c[0]), tables.fold(c[1] or c[0])}
                and _km(lat, lng, float(c[4]), float(c[5])) <= CITY_RADIUS_KM
            ]
            if near:
                city = max(near, key=lambda c: int(c[6]))[0]
                break
        # The city match reads the GeoNames name. The row keeps the official one.
        district = DISTRICT_NAMES.get((state, district), district)
        out.append([pin, district, state, city, f"{lat:.4f}", f"{lng:.4f}"])
    return out


def _write(path: Path, header: list[str], rows: list[list[str]]) -> None:
    body = "\n".join("\t".join(r) for r in [header, *rows]) + "\n"
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0, compresslevel=9) as z:
        z.write(body.encode("utf-8"))
    path.write_bytes(buffer.getvalue())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("postal_zip", type=Path, help="GeoNames IN.zip")
    parser.add_argument("cities_zip", type=Path, help="GeoNames cities15000.zip")
    parser.add_argument("--out", type=Path, default=DATA)
    args = parser.parse_args(argv)
    tables = _tables()
    cities = build_cities(tables, _lines(args.cities_zip, "cities15000.txt"))
    pins = build_pins(tables, _lines(args.postal_zip, "IN.txt"), cities)
    _write(args.out / "cities.tsv.gz",
           ["name", "ascii", "country", "state", "lat", "lng", "population"], cities)
    _write(args.out / "in_pins.tsv.gz", ["pin", "district", "state", "city", "lat", "lng"], pins)
    with_city = sum(1 for p in pins if p[3])
    states = sorted({p[2] for p in pins})
    print(f"pins: {len(pins)} rows, {with_city} with a city, {len(states)} states")
    print(f"cities: {len(cities)} rows, {len({c[2] for c in cities})} countries")
    for name in ("cities.tsv.gz", "in_pins.tsv.gz"):
        print(f"{name}: {(args.out / name).stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
