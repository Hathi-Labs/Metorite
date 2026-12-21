"""CRM · places — a place on each lead, contact and company (CRX rung 11a).

Spec: ``project-docs/specs/crm_complete.md`` §18, slice 11a (task 6240). Dark
behind ``CRM_PLACES_ORGS`` (one reader, ``flags.places_allowed``).

    GET /crm/places/lookup?pin=560066         → {place}
    GET /crm/places/lookup?q=pun&country=IN   → {cities}

This module is the ONE writer of the ten place columns of migration 782 on
``crm_leads``, ``crm_contacts`` and ``crm_companies``. ``records.create_record``
and ``records.patch_record`` call :func:`resolve`, so a place goes through the
write path of a record. The one other write is a new lead of a web form, which
takes :func:`form_place` (``form_lead._insert_lead``, CRX 11b-1). It is also the one reader of the
place filters (:func:`list_filters`, through ``core.extra_filters``) and the one
builder of ``place`` on a read (:func:`attach`).

**The lookup is reference data** (``gateway/places_data``). It ships with the
gateway, holds no tenant row, and makes no outside call (§18.1 rule 6).

**The rules of a write** (:func:`plan_place`, pure):

1. A key of ``place`` in the body is a TYPED value, and a typed value always
   wins over a filled one. A key that the body names with null is a typed
   clear: the column stays empty, and the source of the place is ``typed``.
   On a create whose body types no other place value, a null means "not given".
2. A PIN of India in the body fills each of the district, the state, the
   country and the city that the body leaves out, and the point. A PIN that
   the lookup does not know is a 422 with a next step. ``place_source`` is
   then ``pin``, unless a typed value differs from what the PIN gives (a typed
   city of another name, or a typed clear): the source is then ``typed``.
   ``place_precision`` is ``pin``, or ``city`` or ``district``
   for a placeholder point of GeoNames.
3. A PIN that the body does not change keeps its point.
4. With no PIN point, a city with a country takes the point of the cities
   file (precision ``city``). A city that the file does not know keeps no
   point.
5. A GSTIN in a field of the record fills the state when the state is empty
   (source ``gstin``), and a state that a GSTIN filled follows a corrected
   GSTIN. The order is typed, then a PIN of the same body, then a GSTIN. A
   state cleared beside a PIN stays empty on a later write too. There is one
   ``place_source`` for a place, not one for each column, so a state cleared on
   a place with no PIN can take a GSTIN on a later write that names no state.
   The field is the certified tax id of the companies (SEM-22), or a custom
   field whose key names a tax id. The parse is
   ``kb_entities.graph.tax_id_keys``, the one GSTIN rule of the product.
6. A state of India is stored by its DataMeet name, so the filter by state and
   the regions of the map read the same text.

**Off the flag** a place field of a body is dropped, no filter pair is taken,
no read holds ``place``, and the lookup route answers 404. **A Mirror CRM** is
off too: Zoho owns its records, so ``GET /crm/mode`` says no ``places`` and no
read or write holds one (slice 11h brings the places of Zoho).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query
from gateway import places_data as pd
from gateway.routes.crm import flags
from gateway.routes.crm.core import (
    CONTACTS,
    DEALS,
    LEADS,
    ORGANIZATIONS,
    Entity,
    current_tenant,
    is_mirror_mode,
    router,
    update_row,
)
from sqlalchemy import text

#: The ten columns of migration 782, in the order of the migration.
PLACE_COLUMNS: tuple[str, ...] = (
    "country_code", "state_code", "state_name", "district", "city", "pin",
    "lat", "lng", "place_precision", "place_source",
)
#: The fields that a person types (``place`` of a body of ``records.py``).
TYPED_FIELDS: tuple[str, ...] = ("country_code", "state_name", "district", "city", "pin")
#: The entities with place columns. A deal reads the place of its company.
PLACE_TABLES: frozenset[str] = frozenset({
    LEADS.table, CONTACTS.table, ORGANIZATIONS.table,
})
#: The longest typed text, in characters.
TEXT_MAX = 100
#: The most cities of one lookup.
CITY_LIMIT = 10
#: The shortest and the longest ``q`` of a city lookup.
Q_MIN, Q_MAX = 2, 60

_PIN_IN = re.compile(r"[1-9][0-9]{5}")
_POSTAL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 -]{1,11}")
_COUNTRY = re.compile(r"[A-Za-z]{2}")


def _refused(code: str, message: str, field: str | None = None) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    if field:
        detail["field"] = f"place.{field}"
    return HTTPException(status_code=422, detail=detail)


def _on(org: str | None = None) -> bool:
    return flags.places_allowed(org if org is not None else current_tenant())


# ── The typed values ────────────────────────────────────────────────────────


def _text(field: str, value: Any) -> str | None:
    """One typed text: trimmed, with one space between words. Empty is None."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise _refused("place_text", f"Type the {field.replace('_', ' ')} as text.", field)
    if any(unicodedata.category(ch) == "Cc" for ch in value):
        raise _refused("place_text", "Remove the control characters, then save again.", field)
    clean = " ".join(value.split())
    if len(clean) > TEXT_MAX:
        raise _refused("place_text", f"Use {TEXT_MAX} characters or fewer.", field)
    return clean or None


def clean_typed(given: Any) -> dict[str, str | None]:
    """The keys of *given* that a person typed, each checked. A key that the
    body does not name is absent. The PIN is checked in :func:`plan_place`,
    because its shape needs the country. A PIN sent as a number is its digits."""
    if not isinstance(given, Mapping):
        raise _refused("place_shape", "Send the place as an object with country_code, "
                       "state_name, city and pin.")
    typed: dict[str, str | None] = {}
    for field in TYPED_FIELDS:
        if field in given:
            value = given[field]
            if field == "pin" and isinstance(value, int) and not isinstance(value, bool):
                value = str(value)
            typed[field] = _text(field, value)
    country = typed.get("country_code")
    if country is not None:
        if not _COUNTRY.fullmatch(country):
            raise _refused("country_code",
                           "Pick a country from the list. A country code has two "
                           "letters, such as IN.", "country_code")
        typed["country_code"] = country.upper()
    pin = typed.get("pin")
    if pin is not None:
        typed["pin"] = pin.replace(" ", "")
    return typed


def stored_place(row: Any) -> dict[str, Any]:
    """The ten place columns of a stored row. A row with none reads all None."""
    if row is None:
        return dict.fromkeys(PLACE_COLUMNS)
    if isinstance(row, Mapping):
        return {c: row.get(c) for c in PLACE_COLUMNS}
    return {c: getattr(row, c, None) for c in PLACE_COLUMNS}


# ── The plan of a write (pure) ──────────────────────────────────────────────


def _pin_place(place: dict[str, Any], typed: Mapping[str, Any]) -> None:
    """Rule 2: fill from a PIN of India each key that the body leaves out. A key
    that the body names wins, also a typed clear (rule 1)."""
    pin = place["pin"]
    if not _PIN_IN.fullmatch(pin):
        raise _refused("pin_shape",
                       "A PIN code has six digits and does not start with 0, such as "
                       "560066. Check the PIN, or leave it empty and type the city.", "pin")
    found = pd.pins().get(pin)
    if found is None:
        raise _refused("pin_unknown",
                       f"We do not know the PIN code {pin}. Check the six digits, or "
                       "leave the PIN empty and type the city.", "pin")
    fills = {
        "country_code": pd.INDIA, "state_name": found.state_name,
        "district": found.district, "city": found.city or None,
    }
    cleared = False
    for key, value in fills.items():
        if key not in typed:
            # A PIN with no city clears the city of an older place.
            place[key] = value
        elif not _is_pin_value(key, typed[key], value):
            # A typed clear, or a typed city that is not the one of the PIN:
            # the place is typed, not filled from the PIN.
            cleared = True
    place["lat"], place["lng"] = found.lat, found.lng
    # A placeholder of GeoNames got the point of its city, else of its district.
    place["place_precision"] = "pin" if found.exact else ("city" if found.city else "district")
    place["place_source"] = "typed" if cleared else "pin"


def _is_pin_value(key: str, given: str | None, filled: str | None) -> bool:
    """True when a typed value names what the PIN gives, in any of its forms:
    "KA" and "Orissa" for a state, "Bangalore" for a city. A typed clear of a
    value that the PIN gives is not (so the place is typed)."""
    if given is None or filled is None:
        return given is filled
    if key == "state_name":
        return pd.india_state(given) is not None and pd.india_state(given) == pd.india_state(filled)
    def norm(text: str) -> str:
        return pd.CITY_ALIASES.get(pd.fold(text), pd.fold(text))

    return norm(given) == norm(filled)


def _clears(typed: Mapping[str, Any], stored: Mapping[str, Any]) -> bool:
    """True when the body clears a stored value (rule 1)."""
    return any(stored.get(key) for key, value in typed.items() if value is None)


def _at_pin(stored: Mapping[str, Any], pin: str) -> bool:
    """True when the stored point is the point of *pin* in the lookup."""
    found = pd.pins().get(pin)
    return (found is not None and _same(stored.get("lat"), found.lat)
            and _same(stored.get("lng"), found.lng))


def _india_state(place: dict[str, Any], typed: Mapping[str, Any]) -> None:
    """Rule 6: a state of India by its DataMeet name and its ISO code. A state
    of India with no country makes the country India, unless the body cleared
    the country (rule 1). A state of another country stays as typed, with no
    code."""
    state, country = place["state_name"], place["country_code"]
    code = pd.india_state(state) if state else None
    if country is None and code is not None and "country_code" not in typed:
        place["country_code"] = country = pd.INDIA
    if country == pd.INDIA and state:
        if code is None:
            raise _refused("state_unknown",
                           f"{state} is not a state of India. Pick a state from the "
                           "list, such as Karnataka.", "state_name")
        place["state_name"], place["state_code"] = pd.STATE_NAME[code], code
    else:
        place["state_code"] = None


def _finest(place: Mapping[str, Any]) -> str | None:
    for key, word in (("city", "city"), ("state_name", "state"), ("country_code", "country")):
        if place[key]:
            return word
    return None


def plan_place(
    typed: Mapping[str, str | None], stored: Mapping[str, Any],
    gstin_state: str | None = None, *, clear: bool = False,
) -> dict[str, Any]:
    """The ten place columns after one write, or ``{}`` when nothing changes.

    *typed* is :func:`clean_typed` of the body. *stored* is
    :func:`stored_place` of the row before the write (all None for a new
    record). *gstin_state* is the ISO code that a GSTIN of the record names,
    or None. *clear* is a body of ``place: null``: every column goes empty.
    The rules are the docstring of this module.
    """
    if clear:
        empty = dict.fromkeys(PLACE_COLUMNS)
        return empty if any(stored.get(c) is not None for c in PLACE_COLUMNS) else {}
    place: dict[str, Any] = {c: stored.get(c) for c in PLACE_COLUMNS}
    place.update(typed)
    if "pin" in typed and typed["pin"] is None and "district" not in typed:
        # A cleared PIN takes its district with it: no form types a district.
        place["district"] = None
    country = place["country_code"]
    pin = place["pin"]
    india_pin = pin is not None and country in (None, pd.INDIA)
    if pin is not None and not india_pin and not _POSTAL.fullmatch(pin):
        raise _refused("pin_shape", "Type the postal code with letters and digits only, "
                       "2 to 12 characters.", "pin")
    if india_pin and "pin" in typed:
        _pin_place(place, typed)
    _india_state(place, typed)
    kept_pin_point = (
        india_pin and "pin" not in typed and stored.get("lat") is not None
        and stored.get("pin") == pin
        and (stored.get("place_source") == "pin" or _at_pin(stored, pin))
    )
    if kept_pin_point:
        # Rule 3: the PIN did not change, so its point and precision stay. A
        # place that a typed clear made `typed` keeps its PIN point too.
        place["lat"], place["lng"] = stored.get("lat"), stored.get("lng")
        place["place_precision"] = stored.get("place_precision") or "pin"
        place["place_source"] = ("typed" if _clears(typed, stored)
                                 else stored.get("place_source") or "pin")
    elif not (india_pin and "pin" in typed):
        # Rule 4: no PIN point. A known city gives the point.
        city = None
        if place["city"] and place["country_code"]:
            city = pd.find_city(place["country_code"], place["city"], place["state_code"])
        place["lat"], place["lng"] = (city.lat, city.lng) if city else (None, None)
        place["place_precision"] = _finest(place)
        # A value typed in this body makes the place typed, and so does a typed
        # clear of a stored value. A body that types nothing keeps the source
        # of before, so a GSTIN place stays one.
        if any(typed.values()) or _clears(typed, stored):
            place["place_source"] = "typed"
        elif any(place[k] for k in TYPED_FIELDS):
            place["place_source"] = stored.get("place_source") or "typed"
        else:
            place["place_source"] = None
    # The order: a typed state, then the state of a PIN of this body, then a
    # GSTIN. So a PIN in the body sets the state, and no GSTIN moves it.
    pin_now = india_pin and "pin" in typed
    follows = stored.get("place_source") == "gstin" and place["state_code"] != gstin_state
    # A stored PIN of India always fills the state, so an empty state beside it
    # is one that a person cleared (rule 1). A later write does not fill it.
    cleared_by_hand = india_pin and stored.get("pin") == pin and not stored.get("state_name")
    if (gstin_state and not pin_now and not cleared_by_hand
            and place["country_code"] in (None, pd.INDIA)
            and "state_name" not in typed
            and (not place["state_name"] or follows)):
        # Rule 5: the GSTIN fills an empty state, and a state that an older
        # GSTIN filled follows a corrected one. A typed state never moves, and
        # a state that a person cleared stays empty (rule 1).
        place["state_name"] = pd.STATE_NAME[gstin_state]
        place["state_code"] = gstin_state
        place["country_code"] = pd.INDIA
        if place["place_precision"] in (None, "country"):
            place["place_precision"] = "state"
        if not (place["city"] or place["pin"] or place["district"]):
            place["place_source"] = "gstin"
    same = all(_same(place[c], stored.get(c)) for c in PLACE_COLUMNS)
    return {} if same else place


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return a is not None and b is not None and abs(float(a) - float(b)) < 1e-9
    return a == b


# ── The GSTIN of a record (rule 5) ──────────────────────────────────────────


def gstin_state_of(custom: Mapping[str, Any] | None, certified: str | None = None) -> str | None:
    """The ISO code of the state that a GSTIN of *custom* names, or None.

    The fields read are *certified* (the certified tax id of the companies)
    and each key that names a tax id word (``terms.TAX_ID_HINTS``). Each value
    goes through ``kb_entities.graph.tax_id_keys``: a GSTIN of the standard
    form with a correct check character. Two states, or none, give None."""
    if not custom:
        return None
    from gateway.crm_sync.terms import Candidate, tax_id_hinted
    from gateway.kb_entities.graph import tax_id_keys

    states: set[str] = set()
    for key, value in custom.items():
        if not isinstance(value, str):
            continue
        if key != certified and not tax_id_hinted(Candidate(key=str(key), label=str(key))):
            continue
        for gstin in tax_id_keys(value):
            code = pd.GSTIN_STATES.get(gstin[:2])
            if code:
                states.add(code)
    return states.pop() if len(states) == 1 else None


async def _certified(db: Any, entity: Entity) -> str | None:
    """The key of the certified tax id field of the companies, or None. It
    sends no SQL with the tax id term off (``questions.certified_tax_id_field``)."""
    if entity is not ORGANIZATIONS:
        return None
    from gateway.routes.crm.questions import certified_tax_id_field

    return await certified_tax_id_field(db, current_tenant())


# ── The write (rules 1 to 6) ────────────────────────────────────────────────


#: The body named no ``place``.
NOT_SENT: Any = object()


def take(values: dict[str, Any]) -> Any:
    """POP ``place`` from the values of a write, before any check reads them.
    So for each org the other checks and the SQL see the keys of before the
    slice. :data:`NOT_SENT` when the body named none."""
    return values.pop("place", NOT_SENT)


async def resolve(
    db: Any, entity: Entity, given: Any, *, row: Any = None,
    custom: Mapping[str, Any] | None = None, custom_changed: bool = False,
) -> dict[str, Any]:
    """The place columns that one write sets, for ``records.create_record``
    and ``records.patch_record``. Off the flag it returns ``{}``, so the
    write is the write of before the slice.

    *given* is :func:`take` of the values. *row* is the stored row of a
    PATCH, or None for a new record. *custom* is the custom map of the record
    after the write, and *custom_changed* says that this write changed it.
    Returns ``{}`` when no column changes.
    """
    sent = given is not NOT_SENT
    if entity.table not in PLACE_TABLES or not _on():
        return {}
    if not sent and not custom_changed and row is not None:
        return {}
    if await is_mirror_mode(db, current_tenant()):
        # 11a is a Native feature, as `GET /crm/mode` says. Zoho owns a mirror.
        return {}
    if sent and given is None:
        return plan_place({}, stored_place(row), clear=True)
    typed = clean_typed(given if sent else {})
    if row is None and not any(typed.get(k) for k in ("country_code", "state_name", "district", "city")):
        # A create has no stored value, so a null clears nothing. When the body
        # types no value beside the PIN, every null means "not given" (a tool
        # call sends null for an unknown key), and the PIN fills it. The new
        # record form sends null for the one input that a member cleared beside
        # the others, and that null stays a typed clear (task 6296, rule 1).
        typed = {key: value for key, value in typed.items() if value is not None}
    certified = await _certified(db, entity) if custom else None
    gstin = gstin_state_of(custom, certified)
    if not sent and gstin is None:
        return {}
    return plan_place(typed, stored_place(row), gstin)


# ── A web form (CRX 11b-1) ──────────────────────────────────────────────────


async def on_for_form(db: Any) -> bool:
    """True when a web form of this org may ask for a PIN code: on the flag, and
    not for a Mirror CRM. Off the flag no SQL runs."""
    return _on() and not await is_mirror_mode(db, current_tenant())


async def form_place(db: Any, pin: Any) -> dict[str, Any]:
    """The place columns of a new lead whose web form gave the PIN code *pin*.

    A PIN of India that the lookup knows fills the place (rule 2). A visitor
    cannot repair a bad PIN, so a PIN that the lookup does not take is kept as
    typed and fills nothing. ``place_source`` is ``form`` in both cases.
    Returns ``{}`` off the flag, for a Mirror CRM and for an empty PIN."""
    raw = "".join(ch for ch in str(pin or "") if unicodedata.category(ch) != "Cc")
    kept = raw.replace(" ", "")[:TEXT_MAX]
    if not kept or not await on_for_form(db):
        return {}
    try:
        place = plan_place(clean_typed({"pin": kept}), stored_place(None))
    except HTTPException:
        return {"pin": kept, "place_source": "form"}
    return {**place, "place_source": "form"}


# ── A convert and a merge ───────────────────────────────────────────────────


def has_place(row: Any) -> bool:
    """True when *row* names a country, a state, a city or a PIN."""
    stored = stored_place(row)
    return any(stored[c] for c in ("country_code", "state_name", "city", "pin"))


async def carry(db: Any, source: Any, targets: list[tuple[Entity, Any]]) -> list[Any]:
    """The place of a converted lead (*source*) on the contact and the company
    of the convert, each only when it has none (``pipeline.convert_lead``).
    The deal reads the place of its company, so the company carries it for
    the deal. Returns each target row, written or as it was. Off the flag, for
    a Mirror CRM, or for a lead with no place, it writes nothing."""
    rows = [row for _, row in targets]
    if not _on() or not has_place(source) or await is_mirror_mode(db, current_tenant()):
        return rows
    values = stored_place(source)
    out = []
    for (entity, row) in targets:
        if row is None or entity.table not in PLACE_TABLES or has_place(row):
            out.append(row)
            continue
        out.append(await update_row(db, entity.table, str(row.id), dict(values)))
    return out


def merge_values(entity: Entity, kept: Any, other: Any) -> dict[str, Any]:
    """The place columns that a merge gives the kept record (``merge._take``):
    the place of the other record when the kept one has none, the rule of the
    other values with no row on the screen. ``{}`` off the flag."""
    if entity.table not in PLACE_TABLES or not _on() or has_place(kept) or not has_place(other):
        return {}
    return stored_place(other)


# ── The read ────────────────────────────────────────────────────────────────


def wire_place(row: Any) -> dict[str, Any] | None:
    """``place`` of a read: the columns, with ``precision`` and ``source``.
    None for a row with no place."""
    stored = stored_place(row)
    if not any(stored[c] for c in ("country_code", "state_name", "city", "pin")):
        return None
    out = {c: stored[c] for c in PLACE_COLUMNS if not c.startswith("place_")}
    for key in ("lat", "lng"):
        out[key] = float(out[key]) if out[key] is not None else None
    out["precision"] = stored["place_precision"]
    out["source"] = stored["place_source"]
    return out


_COLUMNS_SQL = ", ".join(PLACE_COLUMNS)


async def attach(db: Any, entity: Entity, rows: list[dict[str, Any]]) -> None:
    """Put ``place`` on each row of a read, in ONE statement, on the flag only.

    A lead, a contact and a company read their own columns. A deal reads the
    place of its company at query time (§18, 11a), so a move of the company
    moves its deals. Off the flag no key is added and no SQL runs."""
    if not rows or not _on() or await is_mirror_mode(db, current_tenant()):
        return
    if entity is DEALS:
        ids = sorted({str(r["company_id"]) for r in rows if r.get("company_id")})
        found = await _read(db, ORGANIZATIONS.table, ids)
        for r in rows:
            r["place"] = wire_place(found.get(str(r.get("company_id") or "")))
        return
    if entity.table not in PLACE_TABLES:
        return
    found = await _read(db, entity.table, [str(r["id"]) for r in rows if r.get("id")])
    for r in rows:
        r["place"] = wire_place(found.get(str(r.get("id"))))


async def _read(db: Any, table: str, ids: list[str]) -> dict[str, Any]:
    if not ids:
        return {}
    # `table` is a constant of `PLACE_TABLES`, never caller text.
    result = await db.execute(
        text(f"SELECT id, {_COLUMNS_SQL} FROM {table} WHERE id = ANY(CAST(:ids AS uuid[]))"),
        {"ids": ids},
    )
    return {str(r.id): r for r in result.fetchall()}


def export_cell(place: dict[str, Any] | None) -> str:
    """The text of the Place column of a file: "Bengaluru, Karnataka". The twin of
    ``lib/places.ts::placeCell``. The server holds no country names, so a
    country outside India reads as its two-letter code."""
    if not place:
        return ""
    parts = [p for p in (place.get("city"), place.get("state_name")) if p]
    country = place.get("country_code")
    if country and (country != "IN" or not parts):
        parts.append("India" if country == "IN" else country)
    return ", ".join(parts) if parts else (place.get("pin") or "")


async def read_for_export(db: Any, entity: Entity, rows: list[dict[str, Any]]) -> bool:
    """Put ``place`` on the rows of a file, and say whether the file gets the
    Place column (CRX 11a-c). Off the flag, and for a Mirror CRM, no SQL runs and
    the file is the file of before."""
    if not _on() or await is_mirror_mode(db, current_tenant()):
        return False
    await attach(db, entity, rows)
    return True


def export_columns(columns: tuple[tuple[str, str], ...]) -> tuple[tuple[str, str], ...]:
    """*columns* with Place before the owner, or last when there is no owner."""
    at = next((i for i, (key, _) in enumerate(columns) if key == "owner_email"), len(columns))
    return (*columns[:at], ("place", "Place"), *columns[at:])


def hidden_columns(org: str | None, table: str) -> frozenset[str]:
    """The place columns of *table* that the full export leaves out: each of
    them for an org off the flag, so its file is the file of before."""
    if table in PLACE_TABLES and not _on(org):
        return frozenset(PLACE_COLUMNS)
    return frozenset()


async def attach_written(db: Any, entity: Entity, row: Any, out: dict[str, Any]) -> None:
    """``place`` on the answer of a write, so it equals the read: the row that
    the write returned, or the place of a deal's company (one read). The page
    puts the answer in place of the record, so a key that the answer lacked
    would leave the screen. Off the flag no key and no SQL."""
    if not _on() or await is_mirror_mode(db, current_tenant()):
        return
    if entity is DEALS:
        await attach(db, DEALS, [out])
    elif entity.table in PLACE_TABLES:
        out["place"] = wire_place(row)


# ── The filters (the ONE filter grammar) ────────────────────────────────────

#: The parts of ``place.<part>``, and the column of each.
_PARTS = {"place.country": "country_code", "place.state": "state_name", "place.city": "city"}
_NONE_SQL = "({p}country_code IS NULL AND {p}state_name IS NULL AND {p}city IS NULL AND {p}pin IS NULL)"
#: The SQL twin of :func:`has_place`: the rows that ``place=none`` leaves out.
HAS_PLACE_SQL = f"NOT {_NONE_SQL.format(p='')}"


def _parse_filters(pairs: Iterable[tuple[str, str]]) -> tuple[bool, dict[str, list[str]]]:
    """``(none, wanted)`` of the place pairs of a query, or a 422 in plain words."""
    wanted: dict[str, list[str]] = {}
    none = False
    for name, raw in pairs:
        value = " ".join(str(raw).split())
        if name == "place":
            if value.lower() != "none":
                raise _refused("place_filter", "Use place=none for the records with no place.")
            none = True
        elif name not in _PARTS:
            raise _refused("place_filter",
                           "Filter by place.country, place.state, place.city or place=none.")
        elif value:
            wanted.setdefault(name, []).append(value)
    if none and wanted:
        raise _refused("place_filter", "Pick the records with no place, or a place, not both.")
    if "place.country" in wanted and not all(
            _COUNTRY.fullmatch(v) for v in wanted["place.country"]):
        raise _refused("place_filter", "A country code has two letters, such as IN.")
    return none, wanted


def _part_clause(name: str, values: list[str], prefix: str) -> tuple[str, str, list[str]]:
    """The clause of one part, its bound name and its bound values."""
    column = _PARTS[name]
    if name == "place.country":
        return (f"{prefix}{column} = ANY(CAST(:pl_country AS text[]))", "pl_country",
                [v.upper() for v in values])
    if name == "place.state":
        # Case is no part of a state: the index reads `lower(state_name)`.
        states = [(pd.STATE_NAME[c] if (c := pd.india_state(v)) else v).lower() for v in values]
        return f"lower({prefix}{column}) = ANY(CAST(:pl_state AS text[]))", "pl_state", states
    # Case and accents are no part of a city: "Ghāziābād" is "ghaziabad". SQL and
    # Python fold with the one map of `places_data.ACCENT_FROM`.
    return (f"translate(lower({prefix}{column}), :pl_from, :pl_to) "
            "= ANY(CAST(:pl_city AS text[]))", "pl_city",
            [pd.fold_accents(v) for v in values])


def list_filters(
    entity: Entity, pairs: Iterable[tuple[str, str]], *, mirror: bool = False,
) -> tuple[list[str], dict[str, Any]]:
    """The place filters of a list, an export, an aggregate and the board.

    ``place.country=IN``, ``place.state=Karnataka`` and ``place.city=Pune``
    each match one value, and a name given twice matches either value.
    ``place=none`` keeps the records with no place. A deal filters by the
    place of its company. Off the flag, and for a Mirror CRM (*mirror*), no
    pair is taken, as an unknown name was before the slice. Every value is
    bound."""
    pairs = list(pairs)
    if not pairs or not _on() or mirror:
        return [], {}
    none, wanted = _parse_filters(pairs)
    if not none and not wanted:
        return [], {}
    if entity is not DEALS and entity.table not in PLACE_TABLES:
        return [], {}
    prefix = "pc." if entity is DEALS else ""
    clauses = [_NONE_SQL.format(p=prefix)] if none else []
    bound: dict[str, Any] = {}
    for name, values in wanted.items():
        clause, key, value = _part_clause(name, values, prefix)
        clauses.append(clause)
        bound[key] = value
        if key == "pl_city":
            bound["pl_from"], bound["pl_to"] = pd.ACCENT_FROM, pd.ACCENT_TO
    inner = " AND ".join(clauses)
    if entity is not DEALS:
        return [inner], bound
    sub = f"company_id IN (SELECT pc.id FROM crm_companies pc WHERE {inner})"
    return [f"(company_id IS NULL OR {sub})" if none else sub], bound


# ── The place filter of a saved view ────────────────────────────────────────

#: The key of ``filters`` of a saved view (``views.FILTER_KEYS`` on the flag).
VIEW_KEY = "place"
_VIEW_PARTS = {"country", "state", "city", "none"}


def on_for_view() -> bool:
    """True when a saved view of this org may keep a place filter."""
    return _on()


async def view_place_on(db: Any) -> bool:
    """True when a saved view of this org may keep and apply a place filter: on
    the flag, and not for a Mirror CRM, as the list answers it."""
    return _on() and not await is_mirror_mode(db, current_tenant())


async def refuse_view_place(db: Any, filters: Mapping[str, Any]) -> None:
    """The 422 of an unknown filter for a place of a view of a Mirror CRM. The
    flag check is ``views._check_filters``; this one needs the session."""
    if VIEW_KEY in filters and not await view_place_on(db):
        raise HTTPException(status_code=422, detail=f"Unknown filter ['{VIEW_KEY}'].")


def check_view_place(value: Any) -> None:
    """The shape of ``filters.place`` of a saved view, as ``lib/places.ts``
    writes it: ``{country, state, city}`` or ``{none: true}``. Else a 422."""
    bad = _refused("place_filter", "A view keeps a place as country, state and city, "
                   "or as none.")
    if not isinstance(value, Mapping) or not value or set(value) - _VIEW_PARTS:
        raise bad
    if "none" in value:
        if value["none"] is not True or len(value) != 1:
            raise bad
        return
    for key in ("country", "state", "city"):
        part = value.get(key)
        if part is None:
            continue
        if not isinstance(part, str) or not part.strip() or len(part) > TEXT_MAX:
            raise bad
    if "country" in value and not _COUNTRY.fullmatch(str(value["country"])):
        raise bad


# ── The lookup route ────────────────────────────────────────────────────────


def _pin_wire(found: pd.PinPlace) -> dict[str, Any]:
    return {
        "pin": found.pin, "district": found.district, "state_name": found.state_name,
        "state_code": found.state_code, "country_code": pd.INDIA,
        "city": found.city or None, "lat": found.lat, "lng": found.lng,
    }


def _city_wire(city: pd.City) -> dict[str, Any]:
    # The ASCII name, so a picked city matches the filter as it is typed.
    return {
        "name": city.ascii_name, "country_code": city.country_code,
        "state_name": pd.STATE_NAME.get(city.state_code) if city.state_code else None,
        "lat": city.lat, "lng": city.lng,
    }


@router.get("/places/lookup", dependencies=[Depends(flags.require_crm_places)])
async def lookup_place(
    pin: str | None = Query(None, max_length=20),
    q: str | None = Query(None, max_length=Q_MAX),
    country: str | None = Query(None, max_length=2),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The place of one PIN code, or the cities that start with ``q``, for the
    autofill of the record form. It reads the lookup files only: no session,
    no tenant row and no outside call."""
    if pin is not None and pin.strip():
        clean = pin.replace(" ", "").strip()
        if not _PIN_IN.fullmatch(clean):
            raise _refused("pin_shape", "A PIN code has six digits and does not start "
                           "with 0, such as 560066.", "pin")
        found = pd.pins().get(clean)
        if found is None:
            raise _refused("pin_unknown", f"We do not know the PIN code {clean}. Check the "
                           "six digits, or type the city.", "pin")
        return {"place": _pin_wire(found)}
    words = " ".join((q or "").split())
    if len(words) < Q_MIN:
        raise _refused("place_lookup", "Give a PIN code (pin=560066), or two letters or more "
                       "of a city (q=pun).")
    if country is not None and not _COUNTRY.fullmatch(country):
        raise _refused("place_lookup", "A country code has two letters, such as IN.")
    return {"cities": [_city_wire(c) for c in pd.search_cities(country, words, CITY_LIMIT)]}


__all__ = [
    "HAS_PLACE_SQL",
    "PLACE_COLUMNS",
    "attach",
    "attach_written",
    "carry",
    "clean_typed",
    "form_place",
    "gstin_state_of",
    "has_place",
    "hidden_columns",
    "list_filters",
    "lookup_place",
    "merge_values",
    "on_for_form",
    "plan_place",
    "resolve",
    "stored_place",
    "wire_place",
]
