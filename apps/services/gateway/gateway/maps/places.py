"""A place name or a PIN code to a point (STU-MAPS MAPS-3a, task 6251, D3 and D4).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-3a. The one caller is
``POST /maps/place`` (``gateway/routes/maps.py``).

This slice reads the table of ``gateway.places_data`` only: the PIN codes of India and
the cities of the world. It opens no socket, no session and no Redis. MAPS-3c puts an
address provider behind this seam, with its own switch.

:func:`lookup` never picks and never guesses:

* A name of several places gives each one, at most :data:`MAX_MATCHES`.
* With no country in the query, the places of India answer first. Places outside India
  answer when India has none, or beside India when they are :data:`FAR_LARGER` times
  larger than each city of India with the name. So "Hyderabad" is the city of India,
  "Dhaka" gives the capital of Bangladesh and the town of Bihar, and "Whitefield" is a
  town of Great Britain that the chat offers and does not draw.
* A part after a comma is a state of India or a country. Any other part gives no match,
  so "MG Road, Pune" is never Pune.
* A name that only starts a city name gives ``exact: False``. Such a match is an offer.

⚠️ No log line may hold the query or a coordinate, so this module does not log.

Fence: ``tests/unit/test_maps_place.py``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from acb_skills.map_regions import candidates

from gateway import places_data as pd

__all__ = ["ATTRIBUTION", "FAR_LARGER", "MAX_MATCHES", "MAX_QUERY", "PROVIDER", "Found", "clean_query", "lookup"]

#: The most places of one answer, and the longest query (D2, D3).
MAX_MATCHES = 5
MAX_QUERY = 200
#: The provider of a match of the table. MAPS-3c adds its own.
PROVIDER = "table"
#: The credit of GeoNames (CC BY 4.0). ``PLACES_CREDIT`` of the page is the same text.
ATTRIBUTION = "Places: GeoNames (CC BY 4.0)"
#: A city outside India with this many times the people of the largest city of India of
#: the same name answers beside it, so the member chooses. At 10, the table of 2026-12-22
#: gives six names: Dhaka, Jining, Kandahar, Bissau, Wellington and Samba. A border town
#: such as Bharatpur (1.5 times larger in Nepal) stays the city of India.
FAR_LARGER = 10
#: A shorter name starts too many city names to offer one.
_MIN_PREFIX = 3
#: The most words of a state or a country at the end of a name with no comma.
_MAX_TAIL = 8
#: The most rows of one prefix scan, before the filter by state.
_SCAN = 500
_PIN = re.compile(r"[1-9][0-9]{2} ?[0-9]{3}")
_PARTS = re.compile(r"[,()]")

#: ``(state code or None, country code or None)`` that a query asks for.
_Where = tuple[str | None, str | None]


@dataclass(frozen=True)
class Found:
    """The answer of :func:`lookup` (D3)."""

    matches: tuple[dict[str, Any], ...]
    #: False when each match only starts with the name.
    exact: bool
    #: True when the query names a state or a country.
    country_named: bool
    #: The folded names that mean the same place: the name and its old or new name.
    names: tuple[str, ...]
    #: The longer names of cities that hold the name as whole words: "navi mumbai" for "mumbai".
    longer: tuple[str, ...] = ()

    def wire(self) -> dict[str, Any]:
        return {"matches": list(self.matches), "exact": self.exact,
                "country_named": self.country_named, "names": list(self.names), "longer": list(self.longer)}


def clean_query(raw: Any) -> str | None:
    """The query as one trimmed line, or None outside the grammar of D2: not a text,
    empty, more than :data:`MAX_QUERY` characters, or with a control character or half
    of a surrogate pair."""
    if not isinstance(raw, str) or len(raw) > MAX_QUERY:
        return None
    if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in raw):
        return None
    return " ".join(raw.split()) or None


def _match(now: datetime, **values: Any) -> dict[str, Any]:
    out: dict[str, Any] = dict.fromkeys(
        ("lat", "lng", "label", "road", "area", "city", "state", "postcode", "country", "kind"))
    out.update(values)
    out.update(provider=PROVIDER, at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
               approximate=out["kind"] != "pin", attribution=ATTRIBUTION)
    return out


def _pin_match(place: pd.PinPlace, now: datetime) -> dict[str, Any]:
    """One PIN. GeoNames gives some PINs no point of their own. The point is then the
    city, or the district, as the CRM stores it (``place_precision``)."""
    kind = "pin" if place.exact else "city" if place.city else "district"
    words = (place.pin, place.city or place.district, place.state_name)
    return _match(now, lat=place.lat, lng=place.lng, label=", ".join(words), area=place.district,
                  city=place.city or None, state=place.state_name, postcode=place.pin,
                  country=pd.INDIA, kind=kind)


def _city_match(city: pd.City, now: datetime) -> dict[str, Any]:
    state = pd.STATE_NAME.get(city.state_code)
    return _match(now, lat=city.lat, lng=city.lng, label=f"{city.ascii_name}, {state or city.country_code}",
                  city=city.ascii_name, state=state, country=city.country_code, kind="city")


def _where(parts: list[str]) -> list[_Where] | None:
    """What the parts after the name can ask for, the most likely first, or None when a
    part is no state and no country. "TN" is Tamil Nadu first, and then Tunisia. Parts
    that do not agree give an empty list."""
    options: list[_Where] = [(None, None)]
    for part in parts:
        state, country = pd.india_state(part), candidates(part)[1]
        if not state and not country:
            return None
        given: list[_Where] = []
        for s, c in options:
            if state and s in (None, state) and c in (None, pd.INDIA):
                given.append((state, pd.INDIA))
            if country and c in (None, country):
                given.append((s, country))
        options = given
    return options


def _fits(city: pd.City, where: _Where) -> bool:
    state, country = where
    return (not country or city.country_code == country) and (not state or city.state_code == state)


def _home_first(cities: list[pd.City]) -> list[pd.City]:
    """The cities of India, or all of them when India has none."""
    return [c for c in cities if c.country_code == pd.INDIA] or cities


def _home_or_far_larger(cities: list[pd.City]) -> list[pd.City]:
    """The cities of ONE name for a query with no country: those of India, and each one outside
    India that is :data:`FAR_LARGER` times larger. All of them when India has none."""
    home = max((c.population for c in cities if c.country_code == pd.INDIA), default=0)
    return [c for c in cities if c.country_code == pd.INDIA or c.population >= FAR_LARGER * home]


def _exact(name: str, options: list[_Where] | None) -> list[pd.City]:
    """Each city that has the name, for the first option that has one."""
    named = pd.named_cities(name)
    if options is None:
        return _home_or_far_larger(list(named))
    return next((hits for where in options if (hits := [c for c in named if _fits(c, where)])), [])


def _starts(name: str, options: list[_Where] | None) -> list[pd.City]:
    """The cities whose name starts with *name*. A linear scan of about 3 ms."""
    if len(pd.fold(name)) < _MIN_PREFIX:
        return []
    if options is None:
        return _home_first(pd.search_cities(None, name, _SCAN))
    return next((hits for where in options
                 if (hits := [c for c in pd.search_cities(where[1], name, _SCAN) if _fits(c, where)])), [])


def _split_tail(name: str) -> tuple[str, list[_Where]] | None:
    """"Pune Maharashtra" as ("Pune", its state), or None. A bare code counts only
    after a comma, because "in" and "or" are words."""
    words = name.split()
    for cut in range(max(1, len(words) - _MAX_TAIL), len(words)):
        tail = " ".join(words[cut:])
        options = _where([tail]) if len(tail) > 2 else None
        if options:
            return " ".join(words[:cut]), options
    return None


def _pin(name: str, parts: list[str], now: datetime) -> list[dict[str, Any]]:
    """The one place of a PIN code, or none. Each part after it must agree with it."""
    place = pd.pins().get(name.replace(" ", ""))
    if place is None:
        return []
    known = {pd.fold(text) for text in (place.city, place.district) if text}
    # A district such as "Bilaspur (HP)" holds a mark that the query splits on, so each piece of it counts too.
    known |= {pd.fold(piece) for text in (place.city, place.district) for piece in _PARTS.split(text) if piece.strip()}
    known |= {other for text in (place.city, place.district) if text for other in pd.other_names(text)}
    for part in parts:
        if (pd.fold(part) not in known and pd.india_state(part) != place.state_code
                and candidates(part)[1] != pd.INDIA):
            return []
    return [_pin_match(place, now)]


def lookup(query: str, now: datetime) -> Found:
    """The places that *query* names, from the table (D3, D4). *query* is a text that
    :func:`clean_query` passed. The first call reads the files, and a prefix scan takes a
    few milliseconds, so the route runs it in a thread."""
    parts = [part for piece in _PARTS.split(query) if (part := piece.strip())]
    if not parts:
        return Found((), True, False, ())
    name, rest = parts[0], parts[1:]
    if _PIN.fullmatch(name):
        digits = name.replace(" ", "")
        return Found(tuple(_pin(name, rest, now)), True, bool(rest),
                     (digits, f"{digits[:3]} {digits[3:]}"))
    options = None
    if rest:
        options = _where(rest)
        if not options:
            return Found((), True, True, (pd.fold(name), *pd.other_names(name)))
    cities = _exact(name, options)
    if not cities and options is None and (split := _split_tail(name)):
        name, options = split
        if _PIN.fullmatch(name):
            return lookup(f"{name}, {query[len(name):].strip()}", now)
        cities = _exact(name, options)
    names = (pd.fold(name), *pd.other_names(name))
    if options is None and pd.india_state(name) and not any(c.country_code == pd.INDIA for c in cities):
        # "Goa" and "Kerala" are states, and no town of another country is a good offer.
        return Found((), True, False, names)
    exact = bool(cities)
    if not cities:
        cities = _starts(name, options)
    return Found(tuple(_city_match(c, now) for c in cities[:MAX_MATCHES]), exact or not cities,
                 options is not None, names, pd.longer_names(names) if exact else ())
