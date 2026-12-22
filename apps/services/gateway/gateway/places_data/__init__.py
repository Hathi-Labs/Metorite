"""The place lookup: reference data that ships with the gateway (CRX rung 11a).

Spec: ``project-docs/specs/crm_complete.md`` §18, slice 11a (task 6240).

This is REFERENCE data, never a tenant row. Every organization reads the same
files, and no statement reads or writes them. Rule 6 of §18.1: no place leaves
the product, so a PIN code or a city becomes a point here, with no outside call.

Three tables:

* :data:`INDIA_STATES` — the 36 states and union territories of India, by the
  names of the DataMeet state map (the outline that the map draws), with the
  ISO 3166-2 code (2023 edition) and the GeoNames ``admin1`` code.
* :data:`GSTIN_STATES` — the state code of a GSTIN (its first two digits) to
  the ISO code. ``01`` to ``38`` name a state. ``97`` (the other territory)
  names none, so it fills nothing.
* The two files beside this module, made by ``scripts/build_place_data.py``
  from GeoNames (CC BY 4.0, ``README.md``):

  - ``in_pins.tsv.gz`` — one row for each Indian PIN code: the district, the
    state, a city when one fits, and the centre point.
  - ``cities.tsv.gz`` — the cities of the world with 15,000 people or more.

The files load once, on first use, and stay in memory (about 6 MB). Each read
is a dict lookup. Nothing here imports the gateway, so the build script loads
this module by its file path.
"""

from __future__ import annotations

import gzip
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS_FILE = HERE / "in_pins.tsv.gz"
CITIES_FILE = HERE / "cities.tsv.gz"

#: The country code of India, the one country with PIN codes here.
INDIA = "IN"

#: The 36 states and union territories of India: (the DataMeet name, the ISO
#: 3166-2 code, the GeoNames ``admin1`` code). The DataMeet names are the
#: names of the state map, so a filter by state and a region of the map hold
#: the same records. The ISO codes are those of the 2023 edition (CG, OD, TS
#: and UK). Fence: ``tests/unit/test_crm_places_data.py``.
INDIA_STATES: tuple[tuple[str, str, str], ...] = (
    ("Andaman & Nicobar", "AN", "01"),
    ("Andhra Pradesh", "AP", "02"),
    ("Arunachal Pradesh", "AR", "30"),
    ("Assam", "AS", "03"),
    ("Bihar", "BR", "34"),
    ("Chandigarh", "CH", "05"),
    ("Chhattisgarh", "CG", "37"),
    ("Dadra and Nagar Haveli and Daman and Diu", "DH", "52"),
    ("Delhi", "DL", "07"),
    ("Goa", "GA", "33"),
    ("Gujarat", "GJ", "09"),
    ("Haryana", "HR", "10"),
    ("Himachal Pradesh", "HP", "11"),
    ("Jammu & Kashmir", "JK", "12"),
    ("Jharkhand", "JH", "38"),
    ("Karnataka", "KA", "19"),
    ("Kerala", "KL", "13"),
    ("Ladakh", "LA", "41"),
    ("Lakshadweep", "LD", "14"),
    ("Madhya Pradesh", "MP", "35"),
    ("Maharashtra", "MH", "16"),
    ("Manipur", "MN", "17"),
    ("Meghalaya", "ML", "18"),
    ("Mizoram", "MZ", "31"),
    ("Nagaland", "NL", "20"),
    ("Odisha", "OD", "21"),
    ("Puducherry", "PY", "22"),
    ("Punjab", "PB", "23"),
    ("Rajasthan", "RJ", "24"),
    ("Sikkim", "SK", "29"),
    ("Tamil Nadu", "TN", "25"),
    ("Telangana", "TS", "40"),
    ("Tripura", "TR", "26"),
    ("Uttar Pradesh", "UP", "36"),
    ("Uttarakhand", "UK", "39"),
    ("West Bengal", "WB", "28"),
)

#: ISO code → DataMeet name.
STATE_NAME: dict[str, str] = {code: name for name, code, _ in INDIA_STATES}
#: DataMeet name → ISO code.
STATE_CODE: dict[str, str] = {name: code for name, code, _ in INDIA_STATES}
#: GeoNames ``admin1`` code of India → ISO code.
ADMIN1_STATE: dict[str, str] = {admin1: code for _, code, admin1 in INDIA_STATES}

#: The state code of a GSTIN → the ISO code. 25 (Daman and Diu before 2020)
#: and 26 are one union territory now. 28 (Andhra Pradesh before 2014) and 37
#: are one state. 97 is the other territory, and it names no state.
GSTIN_STATES: dict[str, str] = {
    "01": "JK", "02": "HP", "03": "PB", "04": "CH", "05": "UK", "06": "HR",
    "07": "DL", "08": "RJ", "09": "UP", "10": "BR", "11": "SK", "12": "AR",
    "13": "NL", "14": "MN", "15": "MZ", "16": "TR", "17": "ML", "18": "AS",
    "19": "WB", "20": "JH", "21": "OD", "22": "CG", "23": "MP", "24": "GJ",
    "25": "DH", "26": "DH", "27": "MH", "28": "AP", "29": "KA", "30": "GA",
    "31": "LD", "32": "KL", "33": "TN", "34": "PY", "35": "AN", "36": "TS",
    "37": "AP", "38": "LA",
}

#: Other names of a state that a person types, folded (:func:`fold`). The
#: DataMeet names and the ISO codes match too, with no row here.
STATE_ALIASES: dict[str, str] = {
    "andaman and nicobar": "AN",
    "andaman and nicobar islands": "AN",
    "andaman & nicobar islands": "AN",
    "orissa": "OD",
    "pondicherry": "PY",
    "uttaranchal": "UK",
    "jammu and kashmir": "JK",
    "j&k": "JK",
    "nct of delhi": "DL",
    "new delhi": "DL",
    "dadra and nagar haveli": "DH",
    "daman and diu": "DH",
    "dadra & nagar haveli": "DH",
    "daman & diu": "DH",
    "dnhdd": "DH",
    "chattisgarh": "CG",
    "telengana": "TS",
}

#: Other names of an Indian city that a person types, folded, to the GeoNames
#: name. GeoNames keeps the new name only. A short list of the renames that
#: people still type.
CITY_ALIASES: dict[str, str] = {
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "madras": "chennai",
    "calcutta": "kolkata",
    "poona": "pune",
    "mysore": "mysuru",
    "mangalore": "mangaluru",
    "trivandrum": "thiruvananthapuram",
    "cochin": "kochi",
    "baroda": "vadodara",
    "gurgaon": "gurugram",
    "benares": "varanasi",
    "belgaum": "belagavi",
    "hubli": "hubballi",
    "calicut": "kozhikode",
    "vizag": "visakhapatnam",
    "pondicherry": "puducherry",
    "allahabad": "prayagraj",
}


def fold(text: str) -> str:
    """*text* for a match: no accent, lower case, one space between words."""
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    return " ".join(plain.casefold().split())


def _accent_map() -> tuple[str, str]:
    """The ``translate()`` pairs that strip a mark from one Latin letter, for
    SQL. The ladder has no ``unaccent``, so a filter folds both sides with
    ``translate(lower(x), ACCENT_FROM, ACCENT_TO)``, and Python folds a value
    with :func:`fold_accents`. The letters are Latin-1, Latin Extended-A and B,
    and Latin Extended Additional, which holds the marks of the Indian
    transliterations (ṭ, ḍ, ṇ, ṣ). A letter that folds to two letters stays."""
    src: list[str] = []
    dst: list[str] = []
    for code in [*range(0xC0, 0x250), *range(0x1E00, 0x1F00)]:
        ch = chr(code).lower()
        if ch in src or len(ch) != 1:
            continue
        plain = "".join(c for c in unicodedata.normalize("NFKD", ch)
                        if not unicodedata.combining(c)).lower()
        if len(plain) == 1 and plain.isascii() and plain != ch:
            src.append(ch)
            dst.append(plain)
    return "".join(src), "".join(dst)


ACCENT_FROM, ACCENT_TO = _accent_map()
_ACCENTS = str.maketrans(ACCENT_FROM, ACCENT_TO)


def fold_accents(text: str) -> str:
    """*text* in lower case with each mark of :data:`ACCENT_FROM` stripped: the
    Python half of the SQL fold of a city filter."""
    return text.lower().translate(_ACCENTS)


def india_state(text: str | None) -> str | None:
    """The ISO code of the Indian state that *text* names, or None.

    A DataMeet name, an ISO code (``KA``) or an alias of
    :data:`STATE_ALIASES` matches, with no regard to case or accents."""
    if not text:
        return None
    key = fold(text)
    for name, code, _ in INDIA_STATES:
        if key in (fold(name), code.casefold()):
            return code
    return STATE_ALIASES.get(key)


@dataclass(frozen=True)
class PinPlace:
    """One PIN code of India, as the lookup file holds it."""

    pin: str
    district: str
    state_code: str
    #: A city of 15,000 people or more that fits the PIN, by its ASCII name,
    #: or "" (the README says the rule).
    city: str
    lat: float
    lng: float
    #: True when the point is the place of the PIN. False when GeoNames gave a
    #: placeholder, so the point is the city or the district: a write then
    #: stores the precision ``city``, never ``pin``.
    exact: bool = True

    @property
    def state_name(self) -> str:
        return STATE_NAME[self.state_code]


@dataclass(frozen=True)
class City:
    """One city of the world, as the lookup file holds it."""

    name: str
    ascii_name: str
    country_code: str
    #: The ISO code of the state, for a city of India only. Else "".
    state_code: str
    lat: float
    lng: float
    population: int


def _rows(path: Path) -> list[list[str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        lines = handle.read().split("\n")
    # The first line names the columns.
    return [line.split("\t") for line in lines[1:] if line]


@cache
def pins() -> dict[str, PinPlace]:
    """Each PIN code of India → its place. Read once."""
    return {
        r[0]: PinPlace(pin=r[0], district=r[1], state_code=r[2], city=r[3],
                       lat=float(r[4]), lng=float(r[5]), exact=r[6] == "1")
        for r in _rows(PINS_FILE)
    }


@cache
def cities() -> tuple[City, ...]:
    """Each city of the file, in the order of the file. Read once."""
    return tuple(
        City(name=r[0], ascii_name=r[1] or r[0], country_code=r[2], state_code=r[3],
             lat=float(r[4]), lng=float(r[5]), population=int(r[6] or 0))
        for r in _rows(CITIES_FILE)
    )


@cache
def _city_index() -> dict[tuple[str, str], tuple[City, ...]]:
    """(country code, folded name) → the cities of that name, the largest first."""
    found: dict[tuple[str, str], list[City]] = {}
    for city in cities():
        for name in {fold(city.name), fold(city.ascii_name)}:
            found.setdefault((city.country_code, name), []).append(city)
    return {key: tuple(sorted(group, key=lambda c: -c.population))
            for key, group in found.items()}


def find_city(country_code: str, name: str, state_code: str | None = None) -> City | None:
    """The city *name* of the country *country_code*, or None.

    The largest city of that name wins. With *state_code* (India only), only a
    city of that state counts: "Pune" in Karnataka is None, never the Pune of
    Maharashtra. A renamed Indian city matches its old name too
    (:data:`CITY_ALIASES`), so "Baroda" finds Vadodara and not the smaller
    town that GeoNames calls Baroda."""
    key = fold(name)
    country = country_code.upper()
    found = list(_city_index().get((country, key), ()))
    alias = CITY_ALIASES.get(key) if country == INDIA else None
    if alias:
        found += _city_index().get((country, alias), ())
        found.sort(key=lambda c: -c.population)
    if state_code:
        found = [city for city in found if city.state_code == state_code]
    return found[0] if found else None


@cache
def _name_index() -> dict[str, tuple[City, ...]]:
    """Folded name → the cities of that name in every country, the largest first.
    A hyphen reads as a space too, so "Pimpri Chinchwad" finds "Pimpri-Chinchwad"."""
    found: dict[str, list[City]] = {}
    for name, ascii_name, city in _folded():
        for key in {name, ascii_name, _spaced(name), _spaced(ascii_name)}:
            found.setdefault(key, []).append(city)
    return {key: tuple(sorted(group, key=lambda c: -c.population)) for key, group in found.items()}


def _spaced(name: str) -> str:
    return " ".join(name.replace("-", " ").split())


def other_names(name: str) -> tuple[str, ...]:
    """The folded names that mean the same Indian city as *name*, by
    :data:`CITY_ALIASES`, both ways: "Bangalore" gives "bengaluru", and "Bengaluru"
    gives "bangalore". *name* itself is not in the answer."""
    key = _spaced(fold(name))
    new = CITY_ALIASES.get(key, key)
    names = [new, *(old for old, to in CITY_ALIASES.items() if to == new)]
    return tuple(n for n in names if n != key)


def named_cities(name: str) -> tuple[City, ...]:
    """EVERY city that has exactly the name *name*, in every country, the largest
    first (STU-MAPS MAPS-3a). It never picks one, as :func:`find_city` does. An old
    name of an Indian city gives the city of the new name too (:data:`CITY_ALIASES`)."""
    key = _spaced(fold(name))
    found = list(_name_index().get(key, ()))
    alias = CITY_ALIASES.get(key)
    if alias:
        found += [c for c in _name_index().get(alias, ()) if c.country_code == INDIA and c not in found]
        found.sort(key=lambda c: -c.population)
    return tuple(found)


def longer_names(names: tuple[str, ...]) -> tuple[str, ...]:
    """The names of cities that hold one of *names* as whole words and more: "Mumbai" gives
    "navi mumbai" (STU-MAPS MAPS-3a). A longer name of the same state of India is no other
    place, so "Delhi" does not give "new delhi". A linear scan of a few milliseconds."""
    keys = {_spaced(fold(name)) for name in names}
    own = {state for key in keys if (state := india_state(key))}
    return tuple(sorted(
        other for other in _name_index()
        if other not in keys and " " in other and any(f" {key} " in f" {other} " for key in keys)
        and india_state(other) not in own))


def search_cities(country_code: str | None, query: str, limit: int) -> list[City]:
    """The cities whose name starts with *query*, the largest first, at most
    *limit*. With *country_code*, the cities of that country only. With none,
    the cities of India come before the rest."""
    key = fold(query)
    if not key:
        return []
    country = (country_code or "").upper()
    hits = [
        city for name, ascii_name, city in _folded()
        if (not country or city.country_code == country)
        and (name.startswith(key) or ascii_name.startswith(key))
    ]
    # No country picked: the home market first (India, as the PIN and GSTIN fill assume),
    # then the rest. Within one country the order stays largest first.
    home = "" if country else INDIA
    hits.sort(key=lambda c: (c.country_code != home, -c.population, c.name))
    return hits[:limit]


@cache
def _folded() -> tuple[tuple[str, str, City], ...]:
    """Each city with its two names folded once, for :func:`search_cities`."""
    return tuple((fold(c.name), fold(c.ascii_name), c) for c in cities())
