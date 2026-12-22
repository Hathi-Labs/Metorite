"""The names of the regions of the map in the chat (STU-MAPS MAPS-1b-i, task 6256,
and MAPS-1b-ii, task 6298).

``show_map`` (``map_tools.py``) takes ``regions`` as ``{name: value}``. A name is a
state of India, a district of India, a country, or the key of one (``IN-KA``,
``IN-KL-595``, ``FR``). This module is the
ONE map from such a name to the key of the boundary files of the map part.

The keys are the keys of ``apps/services/gateway/gateway/maps/data/``: the ISO
3166-2 code of a state of India in the DataMeet file, and the ISO alpha-2 code of a
country in the Natural Earth file. DataMeet names Uttarakhand ``IN-UK``, Telangana
``IN-TS``, Odisha ``IN-OD``, Chhattisgarh ``IN-CG`` and the joined union territory of
Dadra and Nagar Haveli and Daman and Diu ``IN-DH``. A district is the key of its state
and its code of the Census of 2011. ``map_districts.py`` holds the districts. ``acb_skills`` cannot import the
gateway, so this module holds a copy of the keys and the names.
``tests/unit/test_map_tools.py`` holds the copy equal to the files, so a new build of
the boundary files that moves a key fails there.

It is pure: no I/O, and it imports only the table of the districts.
"""

from __future__ import annotations

import re
import unicodedata

from acb_skills.map_districts import DISTRICT_ALIASES, DISTRICTS, NAMES_THAT_NEED_A_STATE

__all__ = [
    "ALIASES", "BOTH", "COUNTRIES", "COUNTRY", "DISTRICT", "DISTRICTS", "STATE", "STATES", "candidates",
    "district_candidates", "is_district", "kind_of", "names_of", "plain_name", "region_key", "region_name",
    "resolve_regions",
]

#: The states and union territories of India, keyed as ``india-states.geojson``.
STATES: dict[str, str] = {
    "IN-AN": "Andaman & Nicobar",
    "IN-AP": "Andhra Pradesh",
    "IN-AR": "Arunachal Pradesh",
    "IN-AS": "Assam",
    "IN-BR": "Bihar",
    "IN-CG": "Chhattisgarh",
    "IN-CH": "Chandigarh",
    "IN-DH": "Dadra and Nagar Haveli and Daman and Diu",
    "IN-DL": "Delhi",
    "IN-GA": "Goa",
    "IN-GJ": "Gujarat",
    "IN-HP": "Himachal Pradesh",
    "IN-HR": "Haryana",
    "IN-JH": "Jharkhand",
    "IN-JK": "Jammu & Kashmir",
    "IN-KA": "Karnataka",
    "IN-KL": "Kerala",
    "IN-LA": "Ladakh",
    "IN-LD": "Lakshadweep",
    "IN-MH": "Maharashtra",
    "IN-ML": "Meghalaya",
    "IN-MN": "Manipur",
    "IN-MP": "Madhya Pradesh",
    "IN-MZ": "Mizoram",
    "IN-NL": "Nagaland",
    "IN-OD": "Odisha",
    "IN-PB": "Punjab",
    "IN-PY": "Puducherry",
    "IN-RJ": "Rajasthan",
    "IN-SK": "Sikkim",
    "IN-TN": "Tamil Nadu",
    "IN-TR": "Tripura",
    "IN-TS": "Telangana",
    "IN-UK": "Uttarakhand",
    "IN-UP": "Uttar Pradesh",
    "IN-WB": "West Bengal",}

#: The countries, keyed as ``countries.geojson``. Four names of the file hold a
#: broken letter (U+FFFD), so this copy writes them in full.
COUNTRIES: dict[str, str] = {
    "AD": "Andorra",
    "AE": "United Arab Emirates",
    "AF": "Afghanistan",
    "AG": "Antigua and Barbuda",
    "AI": "Anguilla",
    "AL": "Albania",
    "AM": "Armenia",
    "AO": "Angola",
    "AQ": "Antarctica",
    "AR": "Argentina",
    "AS": "American Samoa",
    "AT": "Austria",
    "AU": "Australia",
    "AW": "Aruba",
    "AX": "Åland",
    "AZ": "Azerbaijan",
    "BA": "Bosnia and Herzegovina",
    "BB": "Barbados",
    "BD": "Bangladesh",
    "BE": "Belgium",
    "BF": "Burkina Faso",
    "BG": "Bulgaria",
    "BH": "Bahrain",
    "BI": "Burundi",
    "BJ": "Benin",
    "BL": "Saint Barthélemy",
    "BM": "Bermuda",
    "BN": "Brunei",
    "BO": "Bolivia",
    "BR": "Brazil",
    "BS": "The Bahamas",
    "BT": "Bhutan",
    "BW": "Botswana",
    "BY": "Belarus",
    "BZ": "Belize",
    "CA": "Canada",
    "CD": "Democratic Republic of the Congo",
    "CF": "Central African Republic",
    "CG": "Republic of the Congo",
    "CH": "Switzerland",
    "CI": "Ivory Coast",
    "CK": "Cook Islands",
    "CL": "Chile",
    "CM": "Cameroon",
    "CN": "People's Republic of China",
    "CO": "Colombia",
    "CR": "Costa Rica",
    "CU": "Cuba",
    "CV": "Cape Verde",
    "CW": "Curaçao",
    "CY": "Cyprus",
    "CZ": "Czech Republic",
    "DE": "Germany",
    "DJ": "Djibouti",
    "DK": "Denmark",
    "DM": "Dominica",
    "DO": "Dominican Republic",
    "DZ": "Algeria",
    "EC": "Ecuador",
    "EE": "Estonia",
    "EG": "Egypt",
    "ER": "Eritrea",
    "ES": "Spain",
    "ET": "Ethiopia",
    "FI": "Finland",
    "FJ": "Fiji",
    "FK": "Falkland Islands",
    "FM": "Federated States of Micronesia",
    "FO": "Faroe Islands",
    "FR": "France",
    "GA": "Gabon",
    "GB": "United Kingdom",
    "GD": "Grenada",
    "GE": "Georgia",
    "GG": "Guernsey",
    "GH": "Ghana",
    "GI": "Gibraltar",
    "GL": "Greenland",
    "GM": "The Gambia",
    "GN": "Guinea",
    "GQ": "Equatorial Guinea",
    "GR": "Greece",
    "GS": "South Georgia and the South Sandwich Islands",
    "GT": "Guatemala",
    "GU": "Guam",
    "GW": "Guinea-Bissau",
    "GY": "Guyana",
    "HK": "Hong Kong",
    "HM": "Heard Island and McDonald Islands",
    "HN": "Honduras",
    "HR": "Croatia",
    "HT": "Haiti",
    "HU": "Hungary",
    "ID": "Indonesia",
    "IE": "Ireland",
    "IL": "Israel",
    "IM": "Isle of Man",
    "IN": "India",
    "IO": "British Indian Ocean Territory",
    "IQ": "Iraq",
    "IR": "Iran",
    "IS": "Iceland",
    "IT": "Italy",
    "JE": "Jersey",
    "JM": "Jamaica",
    "JO": "Jordan",
    "JP": "Japan",
    "KE": "Kenya",
    "KG": "Kyrgyzstan",
    "KH": "Cambodia",
    "KI": "Kiribati",
    "KM": "Comoros",
    "KN": "Saint Kitts and Nevis",
    "KP": "North Korea",
    "KR": "South Korea",
    "KW": "Kuwait",
    "KY": "Cayman Islands",
    "KZ": "Kazakhstan",
    "LA": "Laos",
    "LB": "Lebanon",
    "LC": "Saint Lucia",
    "LI": "Liechtenstein",
    "LK": "Sri Lanka",
    "LR": "Liberia",
    "LS": "Lesotho",
    "LT": "Lithuania",
    "LU": "Luxembourg",
    "LV": "Latvia",
    "LY": "Libya",
    "MA": "Morocco",
    "MC": "Monaco",
    "MD": "Moldova",
    "ME": "Montenegro",
    "MF": "Saint Martin",
    "MG": "Madagascar",
    "MH": "Marshall Islands",
    "MK": "North Macedonia",
    "ML": "Mali",
    "MM": "Myanmar",
    "MN": "Mongolia",
    "MO": "Macau",
    "MP": "Northern Mariana Islands",
    "MR": "Mauritania",
    "MS": "Montserrat",
    "MT": "Malta",
    "MU": "Mauritius",
    "MV": "Maldives",
    "MW": "Malawi",
    "MX": "Mexico",
    "MY": "Malaysia",
    "MZ": "Mozambique",
    "NA": "Namibia",
    "NC": "New Caledonia",
    "NE": "Niger",
    "NF": "Norfolk Island",
    "NG": "Nigeria",
    "NI": "Nicaragua",
    "NL": "Netherlands",
    "NO": "Norway",
    "NP": "Nepal",
    "NR": "Nauru",
    "NU": "Niue",
    "NZ": "New Zealand",
    "OM": "Oman",
    "PA": "Panama",
    "PE": "Peru",
    "PF": "French Polynesia",
    "PG": "Papua New Guinea",
    "PH": "Philippines",
    "PK": "Pakistan",
    "PL": "Poland",
    "PM": "Saint Pierre and Miquelon",
    "PN": "Pitcairn Islands",
    "PR": "Puerto Rico",
    "PS": "Palestine",
    "PT": "Portugal",
    "PW": "Palau",
    "PY": "Paraguay",
    "QA": "Qatar",
    "RO": "Romania",
    "RS": "Serbia",
    "RU": "Russia",
    "RW": "Rwanda",
    "SA": "Saudi Arabia",
    "SB": "Solomon Islands",
    "SC": "Seychelles",
    "SD": "Sudan",
    "SE": "Sweden",
    "SG": "Singapore",
    "SH": "Saint Helena",
    "SI": "Slovenia",
    "SK": "Slovakia",
    "SL": "Sierra Leone",
    "SM": "San Marino",
    "SN": "Senegal",
    "SO": "Somalia",
    "SR": "Suriname",
    "SS": "South Sudan",
    "ST": "São Tomé and Príncipe",
    "SV": "El Salvador",
    "SX": "Sint Maarten",
    "SY": "Syria",
    "SZ": "Eswatini",
    "TC": "Turks and Caicos Islands",
    "TD": "Chad",
    "TF": "French Southern and Antarctic Lands",
    "TG": "Togo",
    "TH": "Thailand",
    "TJ": "Tajikistan",
    "TL": "East Timor",
    "TM": "Turkmenistan",
    "TN": "Tunisia",
    "TO": "Tonga",
    "TR": "Turkey",
    "TT": "Trinidad and Tobago",
    "TV": "Tuvalu",
    "TW": "Taiwan",
    "TZ": "Tanzania",
    "UA": "Ukraine",
    "UG": "Uganda",
    "UM": "United States Minor Outlying Islands",
    "US": "United States of America",
    "UY": "Uruguay",
    "UZ": "Uzbekistan",
    "VC": "Saint Vincent and the Grenadines",
    "VE": "Venezuela",
    "VG": "British Virgin Islands",
    "VI": "United States Virgin Islands",
    "VN": "Vietnam",
    "VU": "Vanuatu",
    "WF": "Wallis and Futuna",
    "WS": "Samoa",
    "YE": "Yemen",
    "ZA": "South Africa",
    "ZM": "Zambia",
    "ZW": "Zimbabwe",}

#: Other names that people use. The key of each must be a key above.
ALIASES: dict[str, str] = {
    # States of India: an old name, a short form, the "and" of a "&".
    "andaman and nicobar islands": "IN-AN",
    "andaman": "IN-AN",
    "orissa": "IN-OD",
    "uttaranchal": "IN-UK",
    "pondicherry": "IN-PY",
    "nct of delhi": "IN-DL",
    "national capital territory of delhi": "IN-DL",
    "new delhi": "IN-DL",
    "jammu and kashmir": "IN-JK",
    "j and k": "IN-JK",
    "dadra and nagar haveli": "IN-DH",
    "daman and diu": "IN-DH",
    "dnhdd": "IN-DH",
    "up": "IN-UP",
    "tamilnadu": "IN-TN",
    # Countries: the short names and the old names.
    "usa": "US",
    "us": "US",
    "united states": "US",
    "america": "US",
    "uk": "GB",
    "great britain": "GB",
    "britain": "GB",
    "england": "GB",
    "uae": "AE",
    "emirates": "AE",
    "china": "CN",
    "prc": "CN",
    "russian federation": "RU",
    "korea": "KR",
    "republic of korea": "KR",
    "czechia": "CZ",
    "drc": "CD",
    "dr congo": "CD",
    "congo": "CG",
    "cote d ivoire": "CI",
    "swaziland": "SZ",
    "timor leste": "TL",
    "burma": "MM",
    "holland": "NL",
    "the netherlands": "NL",
    "macedonia": "MK",
    "turkiye": "TR",
    "viet nam": "VN",
    "lao pdr": "LA",
    "micronesia": "FM",
}

_SPACE = re.compile(r"[^a-z0-9]+")


def plain_name(name: object) -> str:
    """*name* in a plain form: no accent, lower case, ``&`` as ``and``, and each run
    of other marks as one space. A leading "the" goes. "Jammu & Kashmir" and
    "jammu and kashmir" give the same form."""
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = _SPACE.sub(" ", text.replace("&", " and ")).strip()
    return text[4:] if text.startswith("the ") else text


def _index(table: dict[str, str], prefix: str) -> dict[str, str]:
    out = {plain_name(name): key for key, name in table.items()}
    out.update({k: v for k, v in ALIASES.items() if v.startswith("IN-") == (prefix == "IN-")})
    return out


#: The names of the states of India, and the names of the countries, kept apart, so a
#: name of one kind never reads as a name of the other.
_STATE_NAMES = _index(STATES, "IN-")
_COUNTRY_NAMES = _index(COUNTRIES, "")

#: The names of the districts (MAPS-1b-ii). One name can stand for a district in two
#: states (Bijapur), so each name holds each of its keys.
_DISTRICT_NAMES: dict[str, tuple[str, ...]] = {}
for _key, _name in DISTRICTS.items():
    _DISTRICT_NAMES[plain_name(_name)] = (*_DISTRICT_NAMES.get(plain_name(_name), ()), _key)
for _name, _key in DISTRICT_ALIASES.items():
    _DISTRICT_NAMES.setdefault(_name, (_key,))

#: The kinds of a name: a state of India, a country, both (a bare code such as ``MH``,
#: which the CRM stores for Maharashtra and which ISO gives to the Marshall Islands),
#: or a district of India.
STATE, COUNTRY, BOTH, DISTRICT = "state", "country", "both", "district"


def candidates(name: object) -> tuple[str | None, str | None]:
    """``(state key, country key)`` that *name* can name. Either can be None.

    A state of India comes from a full key (``IN-KA``), a name or an other name of
    a state, or a bare code that the CRM stores (``KA``, ``MH``). A country comes
    from its code (``FR``), its name or an other name. A bare code that is both,
    such as ``MH`` or ``TN``, gives both keys, and :func:`resolve_regions` decides."""
    raw = str(name or "").strip()
    if not raw or len(raw) > 80:
        return None, None
    upper = raw.upper()
    plain = plain_name(raw)
    state: str | None = None
    country: str | None = None
    if upper in STATES:
        state = upper
    elif re.fullmatch(r"[A-Z]{2}", upper) and f"IN-{upper}" in STATES:
        state = f"IN-{upper}"
    elif plain in _STATE_NAMES:
        state = _STATE_NAMES[plain]
    if re.fullmatch(r"[A-Z]{2}", upper) and upper in COUNTRIES:
        country = upper
    elif plain in _COUNTRY_NAMES:
        country = _COUNTRY_NAMES[plain]
    return state, country


def district_candidates(name: object) -> tuple[str, ...]:
    """The keys of the districts of India that *name* can name, or none (MAPS-1b-ii).

    A district comes from its key (``IN-KL-595``), its name, or an other name
    (``Gurugram``). The word "district" after a name goes. The name can carry its state,
    so it names one district: ``Bijapur, Karnataka``, ``Bijapur (KA)`` or
    ``Bijapur Karnataka``. A name with no state that two states share gives two keys."""
    raw = str(name or "").strip()
    if not raw or len(raw) > 80:
        return ()
    if raw.upper() in DISTRICTS:
        return (raw.upper(),)
    plain = plain_name(raw).removesuffix(" district")
    if plain in _DISTRICT_NAMES:
        return _DISTRICT_NAMES[plain]
    words = plain.split()
    # A bare code of a state counts only after a mark, so "Leh la" names nothing.
    marked = re.search(r"[,(/-]\s*[A-Za-z]{2}\s*\)?$", raw) is not None
    for cut in range(1, len(words)):
        tail = " ".join(words[cut:])
        state = _STATE_NAMES.get(tail)
        if state is None and marked and f"IN-{tail.upper()}" in STATES:
            state = f"IN-{tail.upper()}"
        if state is None:
            continue
        head = " ".join(words[:cut]).removesuffix(" district")
        found = tuple(k for k in _DISTRICT_NAMES.get(head, ()) if k.startswith(f"{state}-"))
        if found:
            return found
    return ()


def _needs_state(name: str, keys: tuple[str, ...]) -> bool:
    """True when *name* gives districts and does not say which one: two states share it,
    or it is a bare name of ``NAMES_THAT_NEED_A_STATE``."""
    return len(keys) > 1 or plain_name(name).removesuffix(" district") in NAMES_THAT_NEED_A_STATE


def _choices(name: str, keys: tuple[str, ...]) -> tuple[str, ...]:
    """What a name that needs its state can mean, in words."""
    other = NAMES_THAT_NEED_A_STATE.get(plain_name(name).removesuffix(" district"))
    return (*(f'"{region_name(key)}"' for key in keys), *((other,) if other else ()))


def kind_of(name: object) -> str | None:
    """:data:`STATE`, :data:`COUNTRY`, :data:`BOTH`, :data:`DISTRICT`, or None for an
    unknown name. A name that is a state and a district (``Puducherry``) reads as the state."""
    state, country = candidates(name)
    if state and country:
        return BOTH
    if state or country:
        return STATE if state else COUNTRY
    return DISTRICT if district_candidates(name) else None


def _options(name: str) -> dict[str, tuple[str, ...]]:
    """The keys that *name* can name, by kind."""
    state, country = candidates(name)
    districts = district_candidates(name)
    out: dict[str, tuple[str, ...]] = {}
    if state:
        out[STATE] = (state,)
    if country:
        out[COUNTRY] = (country,)
    if districts:
        out[DISTRICT] = districts
    return out


def resolve_regions(names: list[str]) -> tuple[
    dict[str, str], dict[str, list[str]], dict[str, tuple[str, ...]]
]:
    """``(keys, mixed, shared)`` for the names of one map.

    One map shows one kind: states of India, districts of India, or countries. *mixed*
    holds the names by kind when they do not fit one kind, and then the keys are empty.
    It is empty for a good map. The names
    that have one kind decide a name that has two: a bare code (``MH``), or a place that
    is a state and a district (``Puducherry``). With no such name, the map shows states,
    because the CRM stores the bare code of a state.

    *shared* holds each district name that needs its state, with the words of what it can
    mean: a name that two states share (``Bijapur``), or a name of
    ``NAMES_THAT_NEED_A_STATE`` (``Central``). Such a name gets no key, so the caller asks for the state and
    never picks one. An unknown name is in neither answer."""
    options = {name: _options(name) for name in names}
    known = {name: kinds for name, kinds in options.items() if kinds}
    sure = {next(iter(kinds)) for kinds in known.values() if len(kinds) == 1}
    kind = next(iter(sure), STATE)
    if len(sure) > 1 or any(kind not in kinds for kinds in known.values()):
        mixed: dict[str, list[str]] = {}
        for name, kinds in known.items():
            # A name of two kinds counts for a kind that the other names have, when it can.
            mixed.setdefault(next((k for k in kinds if k in sure), next(iter(kinds))), []).append(name)
        return {}, mixed, {}
    unsure = {name for name, kinds in known.items()
              if kind == DISTRICT and _needs_state(name, kinds[kind])}
    keys = {name: kinds[kind][0] for name, kinds in known.items() if name not in unsure}
    shared = {name: _choices(name, known[name][kind]) for name in known if name in unsure}
    return keys, {}, shared


def region_key(name: object) -> str | None:
    """The key of the region that *name* names alone, or None. A bare code that is
    both a state of India and a country reads as the state (:func:`resolve_regions`).
    A district name that needs its state gives None."""
    found, _mixed, _shared = resolve_regions([str(name or "")])
    return next(iter(found.values()), None)


def region_name(key: str) -> str:
    """The name of the region of *key*, from the boundary files. A district whose
    name needs its state carries it: ``Bijapur, Karnataka`` and ``Central, Delhi``."""
    district = DISTRICTS.get(key)
    if district is None:
        return STATES.get(key) or COUNTRIES.get(key) or key
    if _needs_state(district, _DISTRICT_NAMES[plain_name(district)]):
        return f"{district}, {STATES[key[:5]]}"
    return district


def names_of(key: str) -> tuple[str, ...]:
    """Each plain name (:func:`plain_name`) of the state or the country of *key*: its name
    and its other names. The bare code is not in the answer."""
    table = _STATE_NAMES if key in STATES else _COUNTRY_NAMES
    return tuple(name for name, found in table.items() if found == key)


def is_district(key: str) -> bool:
    """True for the key of a district of India."""
    return key in DISTRICTS
