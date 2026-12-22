"""Build the four boundary files of the map part (STU-MAPS 11c, task 6242, and MAPS-1b-ii, task 6298).

    uv run python scripts/maps/build_boundaries.py            # download the sources, write the files
    uv run python scripts/maps/build_boundaries.py --check    # build again, compare with the files on disk
    uv run python scripts/maps/build_boundaries.py --sources DIR   # read the sources from DIR, no download

It writes the one directory of the built files, ``apps/services/gateway/gateway/maps/data/``
(STU-MAPS 11c "The boundary files"). MAPS-1a D6 serves them from there. The four files:

* ``india-outline.geojson``: the DataMeet ``india-composite`` outline, the official boundary
  of India (CC0). Each map that shows India draws it on top (CRX rule 7).
* ``india-states.geojson``: the 36 states and union territories of DataMeet ``States/Admin2``
  (CC BY 4.0 by the default of the repository, CC BY 2.5 India by projects.datameet.org).
* ``india-districts.geojson``: the 640 districts of the Census of 2011, DataMeet
  ``Districts/Census_2011`` (CC BY 2.5 India, ``Districts/README.md``).
* ``countries.geojson``: Natural Earth ``ne_10m_admin_0_countries_ind``, the countries from
  the point of view of India (public domain).

Each source is pinned by its commit and its sha256, so a build is the same on each machine.
The tolerances are those of the research page (``project-docs/research/crm_map_2026-12``):
0.03 degrees for India and 0.08 for the world. The districts take 0.02, and a small district whose
area moves more than 5 % takes 0.004, so Chennai and Mahe keep their shape. The research files are an oracle only:
``tests/unit/test_maps_boundaries.py`` checks the built names against them. This script
never copies them.

The keys match the place vocabulary of CRX 11a: a country is its ISO 3166-1 alpha-2 code
(``IN``), and a state is its ISO 3166-2 code (``IN-KA``). So a state key cannot equal a
country key (``AR`` is Argentina, ``IN-AR`` is Arunachal Pradesh). A district is the key of its
state and its 3-digit code of the Census of 2011 (``IN-KL-595`` is Ernakulam in Kerala). The
source has one record with the code 0, ``Data Not Available``, for the land that the census did not
count. It is no district, so the file leaves it out, and the official outline still draws round it.

A fresh build needs the network, so ``--check`` is advisory (11c done-when 5). The fence of
the files is ``tests/unit/test_maps_boundaries.py``.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import struct
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import shapely
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.ops import unary_union

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "apps" / "services" / "gateway" / "gateway" / "maps" / "data"

DATAMEET = (
    "https://raw.githubusercontent.com/datameet/maps/b3fbbde595310b397a55d718e0958ce249a4fa1f"
)
NATURAL_EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/ca96624a56bd078437bca8184e78163e5039ad19"

#: The tolerances and the grids of the research page.
INDIA_TOLERANCE = 0.03
WORLD_TOLERANCE = 0.08
#: The districts (MAPS-1b-ii). A district whose area moves more than ``DISTRICT_DRIFT`` at the first
#: tolerance is small, so it takes the fine one. The file stays under 700 KB.
DISTRICT_TOLERANCE = 0.02
DISTRICT_FINE_TOLERANCE = 0.004
DISTRICT_DRIFT = 0.05
INDIA_DIGITS = 3
WORLD_DIGITS = 2


@dataclass(frozen=True)
class Source:
    """One pinned source file."""

    name: str
    url: str
    sha256: str


SOURCES: tuple[Source, ...] = (
    Source(
        "india-composite.geojson",
        f"{DATAMEET}/Country/india-composite.geojson",
        "5e44c39b18aa8fe57267d8018fa4ad4a10eaa3aa4cb7cb7382a1813ef8eb8c53",
    ),
    Source(
        "Admin2.shp",
        f"{DATAMEET}/States/Admin2.shp",
        "b61ebc11a7487ce1c340d55fc9d0c1a2b63af1f73191fef691c11693c726130d",
    ),
    Source(
        "Admin2.dbf",
        f"{DATAMEET}/States/Admin2.dbf",
        "4ec2f9b83263c85781bc9abf0d281d441b5e02377be124bda6b5d87bd9dc4ccd",
    ),
    Source(
        "2011_Dist.shp",
        f"{DATAMEET}/Districts/Census_2011/2011_Dist.shp",
        "3636e627a519f67b4615b6a97df48c2b279e8c7b2566d3bfbc3eda1d06e33206",
    ),
    Source(
        "2011_Dist.dbf",
        f"{DATAMEET}/Districts/Census_2011/2011_Dist.dbf",
        "2c7b03578fdf41a4c4e29941a564fa90bf0b0e4f865f5e54481ef7ac8494eb7d",
    ),
    Source(
        "ne_10m_admin_0_countries_ind.geojson",
        f"{NATURAL_EARTH}/geojson/ne_10m_admin_0_countries_ind.geojson",
        "3e67a5a6ddeff3247ca8400cd2514fd4a5ac6e5432823b25d610a7028597d45f",
    ),
)

#: The URL of each source by its file name.
SOURCE_URLS: dict[str, str] = {src.name: src.url for src in SOURCES}

#: The credit line and the licence of each built file. The attribution of the map part names
#: the same three sources (DataMeet, Natural Earth, OpenStreetMap).
CREDITS: dict[str, tuple[str, str]] = {
    "india-outline": (
        "India outline: DataMeet india-composite, the official boundary of India. CC0 1.0.",
        "CC0-1.0",
    ),
    # As found at the pinned commit: `States/` has no README, and the README of the repository makes
    # CC BY 4.0 the default of each dataset. projects.datameet.org lists CC BY 2.5 India for the states.
    # Both ask for the credit of DataMeet, and each map gives it.
    "india-states": (
        "States and union territories of India: DataMeet community, States/Admin2. CC BY 4.0, the default "
        "of the repository (projects.datameet.org lists CC BY 2.5 India).",
        "CC-BY-4.0",
    ),
    # `Districts/README.md` at the pinned commit: "The dataset is shared under Creative Commons
    # Attribution 2.5 India license." It wins over the CC BY 4.0 default of the repository.
    "india-districts": (
        "Districts of India, Census of 2011: DataMeet community, Districts/Census_2011. CC BY 2.5 India. "
        "Simplified.",
        "CC-BY-2.5-IN",
    ),
    "countries": (
        "Countries: Natural Earth, admin 0, the point of view of India. Public domain.",
        "public-domain",
    ),
}

#: The DataMeet name of each state → its ISO 3166-2 code. The names are the names of CRX 11a
#: (``gateway/places_data``), so a state region and a state filter hold the same records.
STATE_CODES: dict[str, str] = {
    "Andaman & Nicobar": "AN",
    "Andhra Pradesh": "AP",
    "Arunachal Pradesh": "AR",
    "Assam": "AS",
    "Bihar": "BR",
    "Chandigarh": "CH",
    "Chhattisgarh": "CG",
    "Dadra and Nagar Haveli and Daman and Diu": "DH",
    "Delhi": "DL",
    "Goa": "GA",
    "Gujarat": "GJ",
    "Haryana": "HR",
    "Himachal Pradesh": "HP",
    "Jammu & Kashmir": "JK",
    "Jharkhand": "JH",
    "Karnataka": "KA",
    "Kerala": "KL",
    "Ladakh": "LA",
    "Lakshadweep": "LD",
    "Madhya Pradesh": "MP",
    "Maharashtra": "MH",
    "Manipur": "MN",
    "Meghalaya": "ML",
    "Mizoram": "MZ",
    "Nagaland": "NL",
    "Odisha": "OD",
    "Puducherry": "PY",
    "Punjab": "PB",
    "Rajasthan": "RJ",
    "Sikkim": "SK",
    "Tamil Nadu": "TN",
    "Telangana": "TS",
    "Tripura": "TR",
    "Uttar Pradesh": "UP",
    "Uttarakhand": "UK",
    "West Bengal": "WB",
}

#: The state names of ``2011_Dist.dbf`` that differ from ``STATE_CODES``.
DISTRICT_STATE_CODES: dict[str, str] = {
    "Andaman & Nicobar Island": "AN",
    "Arunanchal Pradesh": "AR",
    "Dadara & Nagar Havelli": "DH",
    "Daman & Diu": "DH",
    "NCT of Delhi": "DL",
}

#: The districts that a state made after the census holds now, by census code. So a district key
#: names a state of ``india-states.geojson``: Ladakh (2019) and Telangana (2014).
DISTRICT_NEW_STATES: dict[int, str] = {3: "LA", 4: "LA", **dict.fromkeys(range(532, 542), "TS")}

#: The names that ``2011_Dist.dbf`` writes with a wrong case or a lost space, by census code.
DISTRICT_NAMES: dict[int, str] = {
    3: "Leh (Ladakh)",
    198: "Sant Ravi Das Nagar (Bhadohi)",
    219: "Saran (Chhapra)",
    233: "Kaimur (Bhabua)",
    369: "Saraikela-Kharsawan",
    405: "Janjgir-Champa",
    551: "Y.S.R.",
}

#: The districts of the Census of 2011. Their codes run from 1 to this number with no gap.
DISTRICT_COUNT = 640


# ── The sources ──────────────────────────────────────────────────────────────


def fetch_sources(into: Path) -> None:
    """Download each source into *into*. A file that is there with the right sha256 stays."""
    for src in SOURCES:
        path = into / src.name
        if path.exists() and sha256_of(path) == src.sha256:
            continue
        print(f"boundaries: download {src.url}", file=sys.stderr)
        with urllib.request.urlopen(src.url, timeout=300) as res:
            path.write_bytes(res.read())


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_sources(root: Path) -> None:
    """Refuse a source whose sha256 is not the pinned one."""
    for src in SOURCES:
        got = sha256_of(root / src.name)
        if got != src.sha256:
            raise SystemExit(
                f"boundaries: {src.name} has sha256 {got}, and the pin is {src.sha256}"
            )


# ── A small shapefile reader (polygons only) ─────────────────────────────────


def read_dbf_names(path: Path, field: str) -> list[str]:
    """The values of one text field of a dBASE file, in record order."""
    data = path.read_bytes()
    count, header_len, record_len = struct.unpack("<IHH", data[4:12])
    fields: list[tuple[str, int]] = []
    pos = 32
    while data[pos] != 0x0D:
        name = data[pos : pos + 11].split(b"\0")[0].decode("ascii")
        fields.append((name, data[pos + 16]))
        pos += 32
    out: list[str] = []
    for i in range(count):
        rec = data[header_len + i * record_len : header_len + (i + 1) * record_len]
        off = 1
        for name, length in fields:
            if name == field:
                out.append(rec[off : off + length].decode("utf-8").strip())
            off += length
    return out


def read_shp_polygons(path: Path) -> list[MultiPolygon]:
    """Each polygon record of a shapefile (type 5), as a valid MultiPolygon.

    A shapefile writes an outer ring clockwise and a hole counter-clockwise. A hole joins the
    last outer ring before it. ``make_valid`` repairs what that rule gets wrong.
    """
    data = path.read_bytes()
    if struct.unpack("<i", data[32:36])[0] != 5:
        raise SystemExit(f"boundaries: {path.name} is not a polygon shapefile")
    out: list[MultiPolygon] = []
    pos = 100
    while pos < len(data):
        _, words = struct.unpack(">ii", data[pos : pos + 8])
        content = data[pos + 8 : pos + 8 + words * 2]
        pos += 8 + words * 2
        if struct.unpack("<i", content[0:4])[0] == 0:
            out.append(MultiPolygon())
            continue
        n_parts, n_points = struct.unpack("<ii", content[36:44])
        parts = list(struct.unpack(f"<{n_parts}i", content[44 : 44 + 4 * n_parts]))
        base = 44 + 4 * n_parts
        pts = struct.unpack(f"<{2 * n_points}d", content[base : base + 16 * n_points])
        coords = [(pts[2 * i], pts[2 * i + 1]) for i in range(n_points)]
        bounds = [*parts, n_points]
        polys: list[tuple[list[tuple[float, float]], list[list[tuple[float, float]]]]] = []
        for a, b in itertools.pairwise(bounds):
            ring = coords[a:b]
            if len(ring) < 4:
                continue
            if signed_area(ring) <= 0 or not polys:
                polys.append((ring, []))
            else:
                polys[-1][1].append(ring)
        geom = shapely.make_valid(MultiPolygon([Polygon(shell, holes) for shell, holes in polys]))
        out.append(as_multipolygon(geom))
    return out


def signed_area(ring: list[tuple[float, float]]) -> float:
    """Positive for a counter-clockwise ring."""
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in itertools.pairwise(ring)) / 2


# ── Geometry ─────────────────────────────────────────────────────────────────


def as_multipolygon(geom: Any) -> MultiPolygon:
    """Keep the polygon parts of *geom* only (``make_valid`` can add lines and points)."""
    if isinstance(geom, MultiPolygon):
        return geom
    if isinstance(geom, Polygon):
        return MultiPolygon([geom]) if not geom.is_empty else MultiPolygon()
    parts = [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon | MultiPolygon)]
    polys: list[Polygon] = []
    for p in parts:
        polys.extend(p.geoms if isinstance(p, MultiPolygon) else [p])
    return MultiPolygon(polys)


def small(geom: Any, tolerance: float, digits: int) -> MultiPolygon:
    """Simplify, snap to the grid of *digits*, and keep it valid."""
    simple = geom.simplify(tolerance, preserve_topology=True)
    snapped = shapely.set_precision(simple, 10.0**-digits)
    return as_multipolygon(shapely.make_valid(snapped))


def geometry_json(geom: MultiPolygon, digits: int) -> dict[str, Any]:
    """The GeoJSON of *geom*: a Polygon for one part, else a MultiPolygon. Fixed digits."""

    def ring(r: Any) -> list[list[float]]:
        return [[round(x, digits), round(y, digits)] for x, y in r]

    polys = [[ring(p.exterior.coords), *[ring(h.coords) for h in p.interiors]] for p in geom.geoms]
    if len(polys) == 1:
        return {"type": "Polygon", "coordinates": polys[0]}
    return {"type": "MultiPolygon", "coordinates": polys}


def collection(kind: str, features: list[dict[str, Any]], source_urls: list[str]) -> dict[str, Any]:
    credit, licence = CREDITS[kind]
    return {
        "type": "FeatureCollection",
        "name": kind,
        "credit": credit,
        "licence": licence,
        "sources": source_urls,
        "features": sorted(features, key=lambda f: f["properties"]["key"]),
    }


def feature(key: str, name: str, kind: str, geom: MultiPolygon, digits: int) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": {"key": key, "name": name, "kind": kind},
        "geometry": geometry_json(geom, digits),
    }


# ── The four files ──────────────────────────────────────────────────────────


def build_outline(root: Path) -> dict[str, Any]:
    data = json.loads((root / "india-composite.geojson").read_text(encoding="utf-8"))
    geom = unary_union([shape(f["geometry"]) for f in data["features"]])
    out = small(geom, INDIA_TOLERANCE, INDIA_DIGITS)
    return collection(
        "india-outline", [feature("IN", "India", "outline", out, INDIA_DIGITS)], [SOURCE_URLS["india-composite.geojson"]]
    )


def build_states(root: Path) -> dict[str, Any]:
    names = read_dbf_names(root / "Admin2.dbf", "ST_NM")
    polys = read_shp_polygons(root / "Admin2.shp")
    if len(names) != len(polys):
        raise SystemExit(f"boundaries: Admin2 has {len(names)} names and {len(polys)} shapes")
    feats = []
    for name, geom in zip(names, polys, strict=True):
        code = STATE_CODES.get(name)
        if code is None:
            raise SystemExit(f"boundaries: the state {name!r} has no ISO code in STATE_CODES")
        feats.append(
            feature(
                f"IN-{code}",
                name,
                "state",
                small(geom, INDIA_TOLERANCE, INDIA_DIGITS),
                INDIA_DIGITS,
            )
        )
    return collection("india-states", feats, [SOURCE_URLS["Admin2.shp"], SOURCE_URLS["Admin2.dbf"]])


def small_district(geom: MultiPolygon) -> MultiPolygon:
    """A district at ``DISTRICT_TOLERANCE``, or at the fine one when its area moves too much."""
    out = small(geom, DISTRICT_TOLERANCE, INDIA_DIGITS)
    if abs(out.area / geom.area - 1) > DISTRICT_DRIFT:
        out = small(geom, DISTRICT_FINE_TOLERANCE, INDIA_DIGITS)
    return out


def build_districts(root: Path) -> dict[str, Any]:
    """The districts of the Census of 2011 (MAPS-1b-ii). The record with the code 0 is no district."""
    dbf = root / "2011_Dist.dbf"
    codes = [int(code) for code in read_dbf_names(dbf, "censuscode")]
    names = read_dbf_names(dbf, "DISTRICT")
    states = read_dbf_names(dbf, "ST_NM")
    polys = read_shp_polygons(root / "2011_Dist.shp")
    if len(names) != len(polys):
        raise SystemExit(f"boundaries: 2011_Dist has {len(names)} names and {len(polys)} shapes")
    feats = []
    for census, name, state_name, geom in zip(codes, names, states, polys, strict=True):
        if census == 0:
            continue
        state = (
            DISTRICT_NEW_STATES.get(census)
            or DISTRICT_STATE_CODES.get(state_name)
            or STATE_CODES.get(state_name)
        )
        if state is None:
            raise SystemExit(f"boundaries: the state {state_name!r} of {name!r} has no code")
        out = small_district(geom)
        if out.is_empty:
            raise SystemExit(f"boundaries: the district {name!r} has no area at the tolerance")
        feats.append(
            feature(
                f"IN-{state}-{census:03d}",
                DISTRICT_NAMES.get(census, name),
                "district",
                out,
                INDIA_DIGITS,
            )
        )
    if sorted(c for c in codes if c) != list(range(1, DISTRICT_COUNT + 1)):
        raise SystemExit("boundaries: the census codes do not run from 1 to 640")
    return collection(
        "india-districts", feats, [SOURCE_URLS["2011_Dist.shp"], SOURCE_URLS["2011_Dist.dbf"]]
    )


def country_key(props: dict[str, Any]) -> str | None:
    """The ISO alpha-2 code of a Natural Earth feature. ``-99`` reads as none."""
    for field in ("ISO_A2_EH", "ISO_A2"):
        value = str(props.get(field) or "")
        if len(value) == 2 and value.isalpha():
            return value.upper()
    return None


def build_countries(root: Path) -> tuple[dict[str, Any], list[str]]:
    """The countries, one feature for each code. Parts with one code join (France and Clipperton)."""
    data = json.loads((root / "ne_10m_admin_0_countries_ind.geojson").read_text(encoding="utf-8"))
    by_key: dict[str, list[Any]] = {}
    names: dict[str, str] = {}
    dropped: list[str] = []
    for f in data["features"]:
        props = f["properties"]
        key = country_key(props)
        if key is None:
            dropped.append(str(props.get("NAME")))
            continue
        by_key.setdefault(key, []).append(shape(f["geometry"]))
        # The main part names the country: the one whose own ISO_A2 is the key.
        if key not in names or props.get("ISO_A2") == key:
            names[key] = str(props.get("NAME_EN") or props.get("NAME"))
    feats = []
    for key, geoms in by_key.items():
        geom = small(unary_union(geoms), WORLD_TOLERANCE, WORLD_DIGITS)
        if geom.is_empty:
            # A small island can vanish at the tolerance of the world. Keep a speck of it.
            geom = small(unary_union(geoms), WORLD_TOLERANCE / 8, WORLD_DIGITS)
        if geom.is_empty:
            dropped.append(names[key])
            continue
        feats.append(feature(key, names[key], "country", geom, WORLD_DIGITS))
    return collection("countries", feats, [SOURCE_URLS["ne_10m_admin_0_countries_ind.geojson"]]), sorted(dropped)


def render(doc: dict[str, Any]) -> bytes:
    """Fixed bytes for a document: one feature on each line, so a diff stays readable."""
    head = {k: v for k, v in doc.items() if k != "features"}
    lines = [json.dumps(f, ensure_ascii=False, separators=(",", ":")) for f in doc["features"]]
    body = json.dumps(head, ensure_ascii=False, separators=(",", ":"))[:-1]
    return (body + ',"features":[\n' + ",\n".join(lines) + "\n]}\n").encode("utf-8")


def build(root: Path) -> tuple[dict[str, bytes], list[str]]:
    check_sources(root)
    countries, dropped = build_countries(root)
    files = {
        "india-outline.geojson": render(build_outline(root)),
        "india-states.geojson": render(build_states(root)),
        "india-districts.geojson": render(build_districts(root)),
        "countries.geojson": render(countries),
    }
    return files, dropped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--sources", type=Path, help="read the sources from this directory, no download"
    )
    parser.add_argument(
        "--check", action="store_true", help="compare a fresh build with the files on disk"
    )
    args = parser.parse_args(argv)

    with tempfile.TemporaryDirectory(prefix="cc-boundaries-") as tmp:
        root = args.sources or Path(tmp)
        if args.sources is None:
            fetch_sources(root)
        files, dropped = build(root)

    if dropped:
        print(
            f"boundaries: no ISO code or no area, left out: {', '.join(dropped)}", file=sys.stderr
        )
    if args.check:
        stale = [
            name
            for name, data in files.items()
            if not (OUT / name).exists() or (OUT / name).read_bytes() != data
        ]
        if stale:
            print(
                f"boundaries: these files differ from a fresh build: {', '.join(stale)}",
                file=sys.stderr,
            )
            return 1
        print("boundaries: the files equal a fresh build")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (OUT / name).write_bytes(data)
        print(f"boundaries: wrote {OUT.relative_to(REPO).as_posix()}/{name} ({len(data):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
