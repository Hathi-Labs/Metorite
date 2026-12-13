"""R8 — a place on each record (CRX rung 11a, task 6240).

Spec: ``project-docs/specs/crm_complete.md`` §18, slice 11a. Code:
``routes/crm/places.py``, its callers in ``records.py``, ``core.extra_filters``
and ``settings.py``, and migration 782 (found by CONTENT, never by number).

What this proves against a REAL Postgres, as the NON-privileged role under
FORCE RLS, through the real ``/crm`` router, with two organizations:

1. Migration 782 runs again and changes nothing. The columns are nullable,
   the CHECKs are valid, and the two indexes of each table exist.
2. ``GET /crm/mode`` says ``places`` only on the flag.
3. A PIN fills the district, the state, the country and the point of a lead.
4. A typed value wins over a filled one, in one write and across writes.
5. A PIN that the lookup does not know is a 422 in plain words, and it writes
   nothing.
6. A GSTIN in a tax field of a company fills an empty state, and never a
   typed one.
7. The place filters narrow the list, the aggregate and the export the same
   way, and org B sees none of org A's records.
8. A deal reads the place of its company at query time, and filters by it.
9. The lookup route answers a PIN and a city.
10. Off the flag, each answer is the answer of before: no ``place`` key, no
    column written, each filter left out, and the lookup is a 404.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_product_r8 import _admin, _call, _member, _scalar
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"
_WIPE = ("crm_deleted_records", "crm_views", "crm_status_changes", "crm_activities",
         "crm_deal_contacts", "crm_deals",
         "crm_leads", "crm_contacts", "crm_companies", "crm_change_log",
         "crm_deal_statuses", "crm_lead_statuses", "crm_field_defs", "crm_settings")
_TABLES = ("crm_leads", "crm_contacts", "crm_companies")
_COLUMNS = ("country_code", "state_code", "state_name", "district", "city", "pin",
            "lat", "lng", "place_precision", "place_source")


def _gstin(state: str) -> str:
    from gateway.kb_entities.graph import gstin_check

    first14 = f"{state}AAPFU0939F1Z"
    return first14 + gstin_check(first14)


def _flag(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    monkeypatch.setattr(get_settings(), "crm_places_orgs", orgs, raising=False)


@pytest.fixture
def pl(promoted, monkeypatch):
    """Two Native orgs with the CRM on. The places flag is on for both. Org A
    made the company field `gstin`."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    _flag(monkeypatch, "*")
    orgs = (promoted.org_a, promoted.org_b)

    def wipe(c: Any) -> None:
        for org in orgs:
            for table in _WIPE:
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                               "CAST(:o AS uuid)"), {"o": org})

    with promoted.admin_engine.begin() as c:
        wipe(c)
        for org in orgs:
            o = {"o": org}
            c.execute(text("INSERT INTO crm_settings (organization_id, mode, access) "
                           "VALUES (CAST(:o AS uuid), 'native', 'everyone')"), o)
            c.execute(text("INSERT INTO crm_deal_statuses (organization_id, name, position, "
                           "type, is_default, probability) VALUES "
                           "(CAST(:o AS uuid), 'Open', 0, 'open', true, 10)"), o)
            c.execute(text("INSERT INTO crm_lead_statuses (organization_id, name, position, "
                           "type, is_default) VALUES (CAST(:o AS uuid), 'New', 0, 'open', true)"),
                      o)
        c.execute(text("INSERT INTO crm_field_defs (organization_id, entity, key, label, type, "
                       "source) VALUES (CAST(:a AS uuid), 'company', 'gstin', 'GSTIN', 'text', "
                       "'manual')"), {"a": promoted.org_a})
    yield promoted
    with promoted.admin_engine.begin() as c:
        wipe(c)


async def _ok(p: Any, org: str, method: str, path: str, body: Any = None,
              code: int = 200) -> Any:
    res = await _call(p, _member(org), method, path, body)
    assert res.status_code == code, res.text
    return res.json()


def _row(p: Any, table: str, record_id: str) -> Any:
    with p.admin_engine.connect() as c:
        return c.execute(text(f"SELECT * FROM {table} WHERE id = CAST(:i AS uuid)"),
                         {"i": record_id}).first()


def _raw_lead(c: Any, org: str, name: str) -> Any:
    """A lead as the SQL of an old gateway writes it: no place column named."""
    return c.execute(text(
        "INSERT INTO crm_leads (organization_id, lead_name, status_id) VALUES "
        "(CAST(:o AS uuid), :n, (SELECT id FROM crm_lead_statuses WHERE "
        "organization_id = CAST(:o AS uuid) AND name = 'New')) RETURNING id"),
        {"o": org, "n": name}).scalar()


async def _lead(p: Any, org: str, name: str, place: dict | None = None) -> dict:
    body: dict[str, Any] = {"first_name": name}
    if place is not None:
        body["place"] = place
    return await _ok(p, org, "POST", "/crm/leads", body, code=201)


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_places_r8.py" in r8_lists.must_run()


# ── 1. The migration ────────────────────────────────────────────────────────


def _migration() -> Path:
    adds = re.compile(r"ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\s+place_precision\b")
    found = [f for f in _MIGRATIONS.glob("*.sql") if adds.search(f.read_text(encoding="utf-8"))]
    assert len(found) == 1, found
    return found[0]


def test_r8_the_migration_runs_again_and_changes_nothing(pl) -> None:
    sql = _migration().read_text(encoding="utf-8")
    raw = pl.admin_engine.raw_connection()
    try:
        raw.autocommit = True
        with raw.cursor() as cur:
            cur.execute(sql)
            cur.execute(sql)
    finally:
        raw.close()
    with pl.admin_engine.connect() as c:
        for table in _TABLES:
            cols = {r.column_name: r for r in c.execute(text(
                "SELECT column_name, is_nullable, column_default FROM information_schema.columns "
                "WHERE table_name = :t AND column_name = ANY(:c)"),
                {"t": table, "c": list(_COLUMNS)})}
            assert set(cols) == set(_COLUMNS), table
            assert all(r.is_nullable == "YES" and r.column_default is None
                       for r in cols.values()), table
            checks = c.execute(text(
                "SELECT conname, convalidated FROM pg_constraint WHERE conrelid = "
                "CAST(:t AS regclass) AND conname LIKE :n"),
                {"t": table, "n": f"{table}_place_%"}).fetchall()
            assert {r.conname for r in checks} == {
                f"{table}_place_{k}" for k in ("precision", "source", "point", "country")}
            assert all(r.convalidated for r in checks), table
            indexes = {r.indexname for r in c.execute(text(
                "SELECT indexname FROM pg_indexes WHERE tablename = :t"), {"t": table})}
            assert {f"idx_{table}_place_state", f"idx_{table}_place_point"} <= indexes


def test_r8_the_checks_refuse_a_bad_value(pl) -> None:
    with pl.admin_engine.begin() as c:
        lead = _raw_lead(c, pl.org_a, "Checked")
    for column, value in (("place_precision", "street"), ("place_source", "guess"),
                          ("country_code", "india"), ("lat", "91")):
        with pytest.raises(Exception, match="place_"), pl.admin_engine.begin() as c:
            extra = ", lng = 1" if column == "lat" else ""
            c.execute(text(f"UPDATE crm_leads SET {column} = :v{extra} WHERE id = :i"),
                      {"v": float(value) if column == "lat" else value, "i": lead})


def test_r8_old_code_still_inserts_and_updates(pl) -> None:
    """An old gateway names none of the columns: its INSERT and UPDATE work."""
    with pl.admin_engine.begin() as c:
        lead = _raw_lead(c, pl.org_a, "Old code")
        c.execute(text("UPDATE crm_leads SET lead_name = 'Old code 2' WHERE id = :i"),
                  {"i": lead})
    row = _row(pl, "crm_leads", str(lead))
    assert row.lead_name == "Old code 2"
    assert all(getattr(row, col) is None for col in _COLUMNS)


# ── 2. The mode ─────────────────────────────────────────────────────────────


async def test_r8_the_mode_says_places_only_on_the_flag(pl, app_engine, monkeypatch) -> None:
    body = await _ok(pl, pl.org_a, "GET", "/crm/mode")
    assert body.get("places") is True
    _flag(monkeypatch, "")
    body = await _ok(pl, pl.org_a, "GET", "/crm/mode")
    assert "places" not in body


# ── 3, 4 and 5. A PIN, a typed value, an unknown PIN ────────────────────────


async def test_r8_a_pin_fills_the_place_of_a_lead(pl, app_engine) -> None:
    lead = await _lead(pl, pl.org_a, "Asha", {"pin": "560066"})
    place = lead["place"]
    assert (place["district"], place["state_name"], place["state_code"],
            place["country_code"], place["city"], place["pin"]) == (
        "Bengaluru Urban", "Karnataka", "KA", "IN", "Bengaluru", "560066")
    assert (place["precision"], place["source"]) == ("pin", "pin")
    row = _row(pl, "crm_leads", lead["id"])
    assert (row.state_name, row.place_precision, row.place_source) == ("Karnataka", "pin", "pin")
    assert 12 < row.lat < 14 and 77 < row.lng < 78
    read = await _ok(pl, pl.org_a, "GET", f"/crm/leads/{lead['id']}")
    assert read["place"] == place


async def test_r8_a_typed_value_wins_over_a_filled_one(pl, app_engine) -> None:
    contact = await _ok(pl, pl.org_a, "POST", "/crm/contacts", {
        "first_name": "Ravi", "place": {"pin": "560066", "city": "Whitefield"}}, code=201)
    assert contact["place"]["city"] == "Whitefield"
    assert contact["place"]["state_name"] == "Karnataka"
    # Across writes: a later PATCH that names only the state keeps the PIN point.
    patched = await _ok(pl, pl.org_a, "PATCH", f"/crm/contacts/{contact['id']}",
                        {"place": {"state_name": "Kerala"}})
    assert patched["place"]["state_name"] == "Kerala"
    assert patched["place"]["city"] == "Whitefield"
    assert patched["place"]["precision"] == "pin"
    # A new PIN fills each field that its body does not name.
    moved = await _ok(pl, pl.org_a, "PATCH", f"/crm/contacts/{contact['id']}",
                      {"place": {"pin": "411001"}})
    assert (moved["place"]["state_name"], moved["place"]["city"]) == ("Maharashtra", "Pune")


async def test_r8_a_new_pin_with_no_city_clears_the_old_city(pl, app_engine) -> None:
    """The body that the screen sends names only what changed (`placeBody`)."""
    lead = await _lead(pl, pl.org_a, "Moved", {"pin": "560066"})
    assert lead["place"]["city"] == "Bengaluru"
    # A save while the lookup failed: the PIN alone. 194107 has no city.
    moved = await _ok(pl, pl.org_a, "PATCH", f"/crm/leads/{lead['id']}",
                      {"place": {"pin": "194107"}})
    assert (moved["place"]["state_name"], moved["place"]["city"]) == ("Ladakh", None)
    assert moved["place"]["district"] == "Leh"
    # A save after the lookup: the PIN and what it changed on the screen.
    other = await _lead(pl, pl.org_a, "Moved too", {"pin": "560066"})
    shown = await _ok(pl, pl.org_a, "PATCH", f"/crm/leads/{other['id']}", {
        "place": {"pin": "194107", "state_name": "Ladakh", "city": None}})
    assert (shown["place"]["state_name"], shown["place"]["city"]) == ("Ladakh", None)
    # A PIN sent as a number is its digits.
    number = await _lead(pl, pl.org_a, "Number", {"pin": 411001})
    assert number["place"]["pin"] == "411001"
    bad = await _call(pl, _member(pl.org_a), "POST", "/crm/leads",
                      {"first_name": "Bad", "place": "Pune"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "place_shape"


async def test_r8_a_mirror_crm_holds_no_place(pl, app_engine) -> None:
    lead = await _lead(pl, pl.org_a, "Mirrored later", {"pin": "560066"})
    with pl.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
                       "CAST(:o AS uuid)"), {"o": pl.org_a})
    assert "places" not in await _ok(pl, pl.org_a, "GET", "/crm/mode")
    read = await _ok(pl, pl.org_a, "GET", f"/crm/leads/{lead['id']}")
    assert "place" not in read
    listed = await _ok(pl, pl.org_a, "GET", "/crm/leads")
    assert all("place" not in r for r in listed["rows"])
    # A place filter answers as off: the whole list, never an empty one.
    for query in ("place.state=Karnataka", "place=none", "place.zip=1"):
        filtered = await _ok(pl, pl.org_a, "GET", f"/crm/leads?{query}")
        assert filtered["total"] == listed["total"], query


async def test_r8_an_unknown_pin_is_a_422_and_writes_nothing(pl, app_engine) -> None:
    before = _scalar(pl, "SELECT count(*) FROM crm_leads WHERE organization_id = "
                         "CAST(:o AS uuid)", o=pl.org_a)
    res = await _call(pl, _member(pl.org_a), "POST", "/crm/leads",
                      {"first_name": "Nobody", "place": {"pin": "999999"}})
    assert res.status_code == 422
    detail = res.json()["detail"]
    assert detail["code"] == "pin_unknown" and detail["field"] == "place.pin"
    assert "We do not know the PIN code 999999" in detail["message"]
    assert "type the city" in detail["message"]
    after = _scalar(pl, "SELECT count(*) FROM crm_leads WHERE organization_id = "
                        "CAST(:o AS uuid)", o=pl.org_a)
    assert after == before


async def test_r8_a_city_with_a_country_gives_the_point(pl, app_engine) -> None:
    lead = await _lead(pl, pl.org_a, "Meera", {"city": "Pune", "country_code": "IN"})
    assert lead["place"]["precision"] == "city" and lead["place"]["source"] == "typed"
    assert 18 < lead["place"]["lat"] < 19


# ── 6. A GSTIN ──────────────────────────────────────────────────────────────


async def test_r8_a_gstin_fills_the_state_and_never_a_typed_one(pl, app_engine) -> None:
    company = await _ok(pl, pl.org_a, "POST", "/crm/organizations", {
        "name": "Fracktal Test", "custom": {"gstin": _gstin("29")}}, code=201)
    assert company["place"]["state_name"] == "Karnataka"
    assert (company["place"]["precision"], company["place"]["source"]) == ("state", "gstin")
    # A typed state wins.
    typed = await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}",
                      {"place": {"state_name": "Goa"}})
    assert typed["place"]["state_name"] == "Goa"
    # A new GSTIN of another state does not move a stored state.
    again = await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}",
                      {"custom": {"gstin": _gstin("27")}})
    assert again["place"]["state_name"] == "Goa"
    assert _row(pl, "crm_companies", company["id"]).state_name == "Goa"


# ── 7. The filters: the list, the aggregate and the export ─────────────────


async def test_r8_the_filters_narrow_the_list_the_aggregate_and_the_export(pl, app_engine) -> None:
    await _lead(pl, pl.org_a, "K1", {"pin": "560066"})
    await _lead(pl, pl.org_a, "K2", {"state_name": "karnataka"})
    await _lead(pl, pl.org_a, "M1", {"pin": "411001"})
    await _lead(pl, pl.org_a, "None1")
    await _lead(pl, pl.org_b, "B-K", {"pin": "560066"})
    for query, total in (("place.state=Karnataka", 2), ("place.country=IN", 3),
                         ("place.city=pune", 1), ("place=none", 1),
                         ("place.state=Karnataka&place.state=Maharashtra", 3)):
        listed = await _ok(pl, pl.org_a, "GET", f"/crm/leads?{query}")
        assert listed["total"] == total, query
        assert all("place" in r for r in listed["rows"])
        agg = await _ok(pl, pl.org_a, "GET", f"/crm/aggregate?entity=leads&{query}")
        assert agg["total"] == total, query
    res = await _call(pl, _member(pl.org_a), "GET",
                      "/crm/export/leads.csv?place.state=Karnataka")
    assert res.status_code == 200, res.text
    rows = list(csv.reader(io.StringIO(res.text.lstrip("﻿"))))
    assert len(rows) - 1 == 2
    # Org B sees its own lead only, under RLS.
    theirs = await _ok(pl, pl.org_b, "GET", "/crm/leads?place.state=Karnataka")
    assert theirs["total"] == 1 and theirs["rows"][0]["first_name"] == "B-K"


async def test_r8_the_list_export_gets_a_place_column_on_the_flag_only(
    pl, app_engine, monkeypatch,
) -> None:
    """CRX 11a-c: the CSV and the XLSX of a list hold Place before the owner,
    and the file is the file of before off the flag."""
    await _lead(pl, pl.org_a, "K1", {"pin": "560066"})
    await _lead(pl, pl.org_a, "None1")
    res = await _call(pl, _member(pl.org_a), "GET", "/crm/export/leads.csv")
    assert res.status_code == 200, res.text
    rows = list(csv.reader(io.StringIO(res.text.lstrip("\ufeff"))))
    header = rows[0]
    assert "Place" in header and header.index("Place") == header.index("Owner") - 1
    cells = {r[0]: r[header.index("Place")] for r in rows[1:]}
    assert cells["K1"] == "Bengaluru, Karnataka" or cells["K1"].endswith(", Karnataka")
    assert cells["None1"] == ""
    xlsx = await _call(pl, _member(pl.org_a), "GET", "/crm/export/leads.xlsx")
    assert xlsx.status_code == 200
    # An org off the flag gets the file of before.
    _flag(monkeypatch, "")
    off = await _call(pl, _member(pl.org_a), "GET", "/crm/export/leads.csv")
    off_header = next(csv.reader(io.StringIO(off.text.lstrip("\ufeff"))))
    assert "Place" not in off_header


async def test_r8_a_bad_filter_is_a_422(pl, app_engine) -> None:
    res = await _call(pl, _member(pl.org_a), "GET", "/crm/leads?place=somewhere")
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "place_filter"


# ── 8. A deal reads the place of its company ────────────────────────────────


async def test_r8_a_deal_reads_and_filters_by_its_company(pl, app_engine) -> None:
    company = await _ok(pl, pl.org_a, "POST", "/crm/organizations", {
        "name": "Acme Pune", "place": {"pin": "411001"}}, code=201)
    deal = await _ok(pl, pl.org_a, "POST", "/crm/deals", {
        "name": "Two printers", "company_id": company["id"]}, code=201)
    lone = await _ok(pl, pl.org_a, "POST", "/crm/deals", {"name": "No company"}, code=201)
    read = await _ok(pl, pl.org_a, "GET", f"/crm/deals/{deal['id']}")
    assert read["place"]["state_name"] == "Maharashtra"
    assert read["place"] == company["place"]
    # The answer of a write equals the read, so the page keeps the place.
    assert deal["place"] == company["place"]
    edited = await _ok(pl, pl.org_a, "PATCH", f"/crm/deals/{deal['id']}", {"amount": 5})
    assert edited["place"] == company["place"]
    # Not stored: a move of the company moves the deal.
    await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}",
              {"place": {"pin": "560066"}})
    read = await _ok(pl, pl.org_a, "GET", f"/crm/deals/{deal['id']}")
    assert read["place"]["state_name"] == "Karnataka"
    assert "state_name" not in set(_row(pl, "crm_deals", deal["id"])._mapping)
    listed = await _ok(pl, pl.org_a, "GET", "/crm/deals?place.state=Karnataka")
    assert [r["id"] for r in listed["rows"]] == [deal["id"]]
    assert listed["rows"][0]["place"]["state_name"] == "Karnataka"
    none = await _ok(pl, pl.org_a, "GET", "/crm/deals?place=none")
    assert [r["id"] for r in none["rows"]] == [lone["id"]]
    assert none["rows"][0]["place"] is None


# ── 9. The lookup ───────────────────────────────────────────────────────────


async def test_r8_the_lookup_answers_a_pin_and_a_city(pl, app_engine) -> None:
    found = await _ok(pl, pl.org_a, "GET", "/crm/places/lookup?pin=110001")
    assert found["place"]["state_name"] == "Delhi" and found["place"]["city"] == "New Delhi"
    res = await _call(pl, _member(pl.org_a), "GET", "/crm/places/lookup?pin=999999")
    assert res.status_code == 422 and res.json()["detail"]["code"] == "pin_unknown"
    cities = await _ok(pl, pl.org_a, "GET", "/crm/places/lookup?q=pun&country=IN")
    assert cities["cities"][0]["name"] == "Pune"
    assert cities["cities"][0]["state_name"] == "Maharashtra"
    # CRX 11a-c: with no country picked, an Indian org sees Pune before the larger Chinese cities.
    free = await _ok(pl, pl.org_a, "GET", "/crm/places/lookup?q=pu")
    assert free["cities"][0]["name"] == "Pune" and free["cities"][0]["country_code"] == "IN"


# ── 10. Off the flag ────────────────────────────────────────────────────────


async def test_r8_off_the_flag_each_answer_is_the_answer_of_before(
        pl, app_engine, monkeypatch) -> None:
    on = await _lead(pl, pl.org_a, "Before", {"pin": "560066"})
    plain = await _lead(pl, pl.org_a, "Plain")
    _flag(monkeypatch, "")
    # The read of a record holds no `place`, and is the on-flag read less it.
    read = await _ok(pl, pl.org_a, "GET", f"/crm/leads/{on['id']}")
    assert "place" not in read
    assert read == {k: v for k, v in on.items() if k != "place"} | {
        "updated_at": read["updated_at"], "last_activity_at": read["last_activity_at"]}
    # A write drops the place: no key in the answer, and no column written.
    off = await _lead(pl, pl.org_a, "Off", {"pin": "560066"})
    assert "place" not in off
    assert _row(pl, "crm_leads", off["id"]).pin is None
    for body in ({"pin": "999999"}, "x", {"pin": 560066}, 7, ["a"]):
        bad = await _call(pl, _member(pl.org_a), "POST", "/crm/leads",
                          {"first_name": "Off bad", "place": body})
        assert bad.status_code == 201, (body, "an unknown key was left out before the slice")
    patched = await _ok(pl, pl.org_a, "PATCH", f"/crm/leads/{plain['id']}",
                        {"place": {"pin": "411001"}})
    assert "place" not in patched and _row(pl, "crm_leads", plain["id"]).pin is None
    # A filter is left out, as an unknown name was: the list of before.
    every = await _ok(pl, pl.org_a, "GET", "/crm/leads")
    for query in ("place.state=Karnataka", "place=somewhere", "place.zip=1"):
        listed = await _ok(pl, pl.org_a, "GET", f"/crm/leads?{query}")
        assert listed == every, query
    agg = await _ok(pl, pl.org_a, "GET", "/crm/aggregate?entity=leads&place.state=Karnataka")
    assert agg["total"] == every["total"]
    rows = (await _ok(pl, pl.org_a, "GET", "/crm/leads"))["rows"]
    assert all("place" not in r for r in rows)
    # The lookup route is a 404.
    res = await _call(pl, _member(pl.org_a), "GET", "/crm/places/lookup?pin=560066")
    assert res.status_code == 404


async def _zip_heads(p: Any, org: str) -> dict[str, list[str]]:
    """The header row of each record file of the full export of *org*."""
    import zipfile

    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import export

    from tests.unit._tenant_ladder import tenant_engine_scope

    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            data = b"".join([part async for part in export.zip_stream(org)])
    finally:
        release_tenant(token)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = {n.split(".")[0]: n for n in archive.namelist()}
        return {name: next(csv.reader(io.StringIO(
            archive.read(files[name]).decode("utf-8-sig"))))
            for name in ("leads", "contacts", "companies") if name in files}


async def test_r8_off_the_flag_the_full_export_is_the_file_of_before(
        pl, app_engine, monkeypatch) -> None:
    await _lead(pl, pl.org_a, "Zipped", {"pin": "560066"})
    on = await _zip_heads(pl, pl.org_a)
    assert set(_COLUMNS) <= set(on["leads"])
    _flag(monkeypatch, "")
    off = await _zip_heads(pl, pl.org_a)
    assert off["leads"] == [c for c in on["leads"] if c not in _COLUMNS]
    assert not set(_COLUMNS) & set(off.get("companies", []))


# ── B1. A city with accents in GeoNames, and case ───────────────────────────


async def test_r8_the_city_filter_folds_accents_and_case(pl, app_engine) -> None:
    """GeoNames writes "Ghāziābād" and "Kolhāpur". A PIN stores the ASCII name,
    and the filter folds the marks of both sides, so each spelling finds it."""
    g = await _lead(pl, pl.org_a, "Gauri", {"pin": "201001"})
    k = await _lead(pl, pl.org_a, "Kiran", {"pin": "416001"})
    typed = await _lead(pl, pl.org_a, "Typed", {"city": "Ghāziābād", "country_code": "IN"})
    assert (g["place"]["city"], k["place"]["city"]) == ("Ghaziabad", "Kolhapur")
    for city, ids in (("Ghaziabad", {g["id"], typed["id"]}), ("ghāziābād", {g["id"], typed["id"]}),
                      ("KOLHAPUR", {k["id"]}), ("Kolhāpur", {k["id"]})):
        listed = await _ok(pl, pl.org_a, "GET", f"/crm/leads?place.city={city}")
        assert {r["id"] for r in listed["rows"]} == ids, city
    # N3: the state ignores case too, in India and outside it.
    texas = await _lead(pl, pl.org_a, "Tex", {"state_name": "Texas", "country_code": "US"})
    for query, want in (("place.state=uttar%20pradesh", g["id"]), ("place.state=TEXAS", texas["id"])):
        listed = await _ok(pl, pl.org_a, "GET", f"/crm/leads?{query}")
        assert [r["id"] for r in listed["rows"]] == [want], query


# ── S1. A state of a GSTIN follows a corrected GSTIN ────────────────────────


async def test_r8_a_gstin_state_follows_a_corrected_gstin_and_a_typed_one_stays(
        pl, app_engine) -> None:
    company = await _ok(pl, pl.org_a, "POST", "/crm/organizations", {
        "name": "Wrong GSTIN Ltd", "custom": {"gstin": _gstin("29")}}, code=201)
    assert company["place"]["state_name"] == "Karnataka"
    fixed = await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}",
                      {"custom": {"gstin": _gstin("27")}})
    assert (fixed["place"]["state_name"], fixed["place"]["source"]) == ("Maharashtra", "gstin")
    typed = await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}",
                      {"place": {"state_name": "Goa"}})
    assert typed["place"]["state_name"] == "Goa"
    again = await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}",
                      {"custom": {"gstin": _gstin("29")}})
    assert again["place"]["state_name"] == "Goa"


# ── S2. A placeholder PIN stores no PIN precision ───────────────────────────


async def test_r8_a_placeholder_pin_stores_the_city_point_as_city(pl, app_engine) -> None:
    lead = await _lead(pl, pl.org_a, "Gurgaon", {"pin": "122001"})
    assert (lead["place"]["precision"], lead["place"]["source"]) == ("city", "pin")
    assert lead["place"]["city"] == "Gurugram"


# ── Task 6296 (CRX 11a-b): a typed city beside a PIN, and the nulls of a create ──


async def test_r8_a_typed_city_beside_a_pin_is_stored_as_typed(pl, app_engine) -> None:
    lead = await _lead(pl, pl.org_a, "Manesar", {
        "country_code": "IN", "state_name": "Haryana", "city": "Manesar", "pin": "122001"})
    place = lead["place"]
    assert place["city"] == "Manesar"
    assert (place["precision"], place["source"]) == ("city", "typed")
    row = _row(pl, "crm_leads", lead["id"])
    assert row.place_source == "typed" and 28 < row.lat < 29, "the point of the PIN stays"


async def test_r8_a_create_with_nulls_is_filled_by_the_pin_and_an_update_clears(pl, app_engine) -> None:
    lead = await _lead(pl, pl.org_a, "Nulls", {
        "country_code": None, "state_name": None, "district": None, "city": None, "pin": "560066"})
    place = lead["place"]
    assert (place["country_code"], place["state_code"], place["city"]) == ("IN", "KA", "Bengaluru")
    row = _row(pl, "crm_leads", lead["id"])
    assert row.lat is not None and row.place_source == "pin"
    # An update keeps "a named null is a typed clear".
    cleared = await _ok(pl, pl.org_a, "PATCH", f"/crm/leads/{lead['id']}", {"place": {"city": None}})
    assert cleared["place"]["city"] is None and cleared["place"]["source"] == "typed"


async def test_r8_a_null_beside_a_typed_value_on_a_create_stays_a_clear(pl, app_engine) -> None:
    # The new record form: the member cleared the city that the lookup filled.
    lead = await _lead(pl, pl.org_a, "Cleared", {
        "country_code": "IN", "state_name": "Karnataka", "city": None, "pin": "560066"})
    assert lead["place"]["city"] is None and lead["place"]["state_name"] == "Karnataka"
    assert lead["place"]["source"] == "typed"


# ── B3. A saved view keeps the place filter ─────────────────────────────────


async def test_r8_a_saved_view_keeps_the_place_filter_on_the_flag_only(
        pl, app_engine, monkeypatch) -> None:
    body = {"entity": "leads", "name": "Karnataka leads",
            "filters": {"place": {"state": "Karnataka", "city": "Bengaluru"}}}
    made = await _ok(pl, pl.org_a, "POST", "/crm/views", body, code=201)
    assert made["filters"]["place"] == {"state": "Karnataka", "city": "Bengaluru"}
    listed = await _ok(pl, pl.org_a, "GET", "/crm/views?entity=leads")
    rows = listed if isinstance(listed, list) else listed.get("views", listed.get("rows", []))
    assert any(v["filters"].get("place") == body["filters"]["place"] for v in rows)
    bad = await _call(pl, _member(pl.org_a), "POST", "/crm/views", {
        **body, "name": "Bad", "filters": {"place": {"none": True, "state": "Goa"}}})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "place_filter"
    _flag(monkeypatch, "")
    off = await _call(pl, _member(pl.org_a), "POST", "/crm/views", {**body, "name": "Off"})
    assert off.status_code == 422 and "Unknown filter ['place']" in off.text
    # Off the flag the view opens wider, and it says so (the tag pattern).
    read = await _ok(pl, pl.org_a, "GET", "/crm/views?entity=leads")
    rows = read if isinstance(read, list) else read.get("views", read.get("rows", []))
    mine = next(v for v in rows if v["id"] == made["id"])
    assert "place" not in mine["filters"] and mine["skipped_filters"] == ["place"]


async def test_r8_a_mirror_crm_keeps_no_place_in_a_view(pl, app_engine) -> None:
    with pl.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
                       "CAST(:o AS uuid)"), {"o": pl.org_a})
    res = await _call(pl, _member(pl.org_a), "POST", "/crm/views", {
        "entity": "leads", "name": "Mirror", "filters": {"place": {"state": "Goa"}}})
    assert res.status_code == 422 and "Unknown filter ['place']" in res.text


# ── Convert and merge ───────────────────────────────────────────────────────


async def test_r8_a_convert_carries_the_place_to_the_contact_and_the_company(
        pl, app_engine) -> None:
    lead = await _ok(pl, pl.org_a, "POST", "/crm/leads", {
        "first_name": "Convert", "organization_name": "Convert Co", "email": "conv@places.test",
        "place": {"pin": "560066"}}, code=201)
    made = await _ok(pl, pl.org_a, "POST", f"/crm/leads/{lead['id']}/convert", {})
    contact, company, deal = made["contact"], made["organization"], made["deal"]
    for table, record in (("crm_contacts", contact), ("crm_companies", company)):
        row = _row(pl, table, record["id"])
        assert (row.pin, row.state_name, row.place_source) == ("560066", "Karnataka", "pin"), table
    read = await _ok(pl, pl.org_a, "GET", f"/crm/deals/{deal['id']}")
    assert read["place"]["pin"] == "560066"


async def test_r8_a_convert_keeps_the_place_of_a_company_that_has_one(pl, app_engine) -> None:
    company = await _ok(pl, pl.org_a, "POST", "/crm/organizations", {
        "name": "Placed Co", "place": {"pin": "411001"}}, code=201)
    lead = await _lead(pl, pl.org_a, "Second", {"pin": "560066"})
    made = await _ok(pl, pl.org_a, "POST", f"/crm/leads/{lead['id']}/convert",
                     {"company_id": company["id"]})
    assert made["organization"]["id"] == company["id"]
    assert _row(pl, "crm_companies", company["id"]).pin == "411001"


async def test_r8_a_merge_keeps_the_place_of_the_record_that_has_one(
        pl, app_engine, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "crm_merge_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "*", raising=False)
    kept = await _lead(pl, pl.org_a, "Kept")
    other = await _lead(pl, pl.org_a, "Other", {"pin": "411001"})
    compare = await _call(pl, _admin(pl.org_a), "GET",
                          f"/crm/duplicates/leads/compare?keep={kept['id']}&other={other['id']}")
    assert compare.status_code == 200, compare.text
    res = await _call(pl, _admin(pl.org_a), "POST", f"/crm/leads/{kept['id']}/merge",
                      {"other": other["id"], "picks": [], "seen": compare.json()["seen"]})
    assert res.status_code == 200, res.text
    row = _row(pl, "crm_leads", kept["id"])
    assert (row.pin, row.state_name, row.city) == ("411001", "Maharashtra", "Pune")
    # A kept record with its own place keeps it.
    mine = await _lead(pl, pl.org_a, "Mine", {"pin": "560066"})
    theirs = await _lead(pl, pl.org_a, "Theirs", {"pin": "411001"})
    compare = await _call(pl, _admin(pl.org_a), "GET",
                          f"/crm/duplicates/leads/compare?keep={mine['id']}&other={theirs['id']}")
    res = await _call(pl, _admin(pl.org_a), "POST", f"/crm/leads/{mine['id']}/merge",
                      {"other": theirs["id"], "picks": [], "seen": compare.json()["seen"]})
    assert res.status_code == 200, res.text
    assert _row(pl, "crm_leads", mine["id"]).pin == "560066"



# ── Round 3 ─────────────────────────────────────────────────────────────────


async def test_r8_a_pin_of_the_body_beats_a_gstin(pl, app_engine) -> None:
    """S1: the order is typed, then a PIN of the same body, then a GSTIN."""
    company = await _ok(pl, pl.org_a, "POST", "/crm/organizations", {
        "name": "GSTIN then PIN", "custom": {"gstin": _gstin("29")}}, code=201)
    assert company["place"]["state_name"] == "Karnataka"
    moved = await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}",
                      {"place": {"pin": "411001"}})
    assert (moved["place"]["state_name"], moved["place"]["city"]) == ("Maharashtra", "Pune")
    assert _row(pl, "crm_companies", company["id"]).state_name == "Maharashtra"
    both = await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}", {
        "place": {"pin": "560066"}, "custom": {"gstin": _gstin("33")}})
    assert both["place"]["state_name"] == "Karnataka"


async def test_r8_a_merge_undo_puts_the_place_back_as_one_unit(pl, app_engine, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "crm_merge_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "*", raising=False)

    async def merge(keep: str, other: str) -> str:
        compare = await _call(pl, _admin(pl.org_a), "GET",
                              f"/crm/duplicates/leads/compare?keep={keep}&other={other}")
        res = await _call(pl, _admin(pl.org_a), "POST", f"/crm/leads/{keep}/merge",
                          {"other": other, "picks": [], "seen": compare.json()["seen"]})
        assert res.status_code == 200, res.text
        return res.json()["change_id"]

    # A merge, a new PIN, then the Undo: the place of now stays whole.
    kept = await _lead(pl, pl.org_a, "Kept")
    change = await merge(kept["id"], (await _lead(pl, pl.org_a, "Other", {"pin": "411001"}))["id"])
    await _ok(pl, pl.org_a, "PATCH", f"/crm/leads/{kept['id']}", {"place": {"pin": "560066"}})
    undo = await _call(pl, _admin(pl.org_a), "POST", f"/crm/merges/{change}/undo")
    assert undo.status_code == 200, undo.text
    row = _row(pl, "crm_leads", kept["id"])
    assert (row.country_code, row.state_name, row.pin, row.place_precision, row.place_source) == (
        "IN", "Karnataka", "560066", "pin", "pin")
    # A merge and an Undo with no change since: the whole place goes back to none.
    plain = await _lead(pl, pl.org_a, "Plain")
    change = await merge(plain["id"], (await _lead(pl, pl.org_a, "Placed", {"pin": "411001"}))["id"])
    undo = await _call(pl, _admin(pl.org_a), "POST", f"/crm/merges/{change}/undo")
    assert undo.status_code == 200, undo.text
    row = _row(pl, "crm_leads", plain["id"])
    assert all(getattr(row, col) is None for col in _COLUMNS)


async def test_r8_a_convert_into_a_company_with_no_place_gives_it_the_place(
        pl, app_engine) -> None:
    company = await _ok(pl, pl.org_a, "POST", "/crm/organizations", {"name": "Bare Co"}, code=201)
    lead = await _lead(pl, pl.org_a, "Third", {"pin": "416801"})
    made = await _ok(pl, pl.org_a, "POST", f"/crm/leads/{lead['id']}/convert",
                     {"company_id": company["id"]})
    assert made["organization"]["id"] == company["id"]
    row = _row(pl, "crm_companies", company["id"])
    assert (row.pin, row.district, row.place_source) == ("416801", "Sindhudurg", "pin")


# ── Round 4 ─────────────────────────────────────────────────────────────────

_SCREEN = Path(__file__).resolve().parents[1] / "fixtures" / "crm_places_screen_saves.json"


def _screen_cases() -> list[dict]:
    import json

    return json.loads(_SCREEN.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", _screen_cases(), ids=lambda c: c["name"])
async def test_r8_the_route_stores_what_the_screen_shows(pl, app_engine, case: dict) -> None:
    """SHOULD-FIX 3: each body of the record page, through the real PATCH, over
    the stored place. The four inputs that the gateway stores are the screen's."""
    with pl.admin_engine.begin() as c:
        lead = str(_raw_lead(c, pl.org_a, f"Screen {case['name']}"))
        c.execute(text("UPDATE crm_leads SET " + ", ".join(f"{k} = :{k}" for k in _COLUMNS)
                       + " WHERE id = CAST(:i AS uuid)"), {**case["stored"], "i": lead})
    await _ok(pl, pl.org_a, "PATCH", f"/crm/leads/{lead}", {"place": case["body"]})
    row = _row(pl, "crm_leads", lead)
    assert {k: getattr(row, k) for k in case["shown"]} == {
        k: (v or None) for k, v in case["shown"].items()}


async def test_r8_a_gstin_does_not_fill_a_state_that_the_body_cleared(pl, app_engine) -> None:
    company = await _ok(pl, pl.org_a, "POST", "/crm/organizations", {
        "name": "Cleared State Ltd", "custom": {"gstin": _gstin("29")},
        "place": {"pin": "560066"}}, code=201)
    assert company["place"]["state_name"] == "Karnataka"
    await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}", {"place": {
        "country_code": "IN", "state_name": None, "city": "Bengaluru", "pin": "560066"}})
    row = _row(pl, "crm_companies", company["id"])
    assert (row.state_name, row.pin, row.place_source) == (None, "560066", "typed")
    # A later write of the GSTIN field alone, with no place, keeps it empty too.
    await _ok(pl, pl.org_a, "PATCH", f"/crm/organizations/{company['id']}", {
        "custom": {"gstin": _gstin("29")}})
    assert _row(pl, "crm_companies", company["id"]).state_name is None


async def test_r8_a_placeholder_pin_with_no_city_stores_the_precision_district(
        pl, app_engine) -> None:
    """NIT: the point is the centre of the district, and the CHECK takes it."""
    from gateway import places_data as pd

    pin = sorted(p.pin for p in pd.pins().values() if not p.exact and not p.city)[0]
    lead = await _lead(pl, pl.org_a, "District Point", {"pin": pin})
    assert (lead["place"]["precision"], lead["place"]["city"]) == ("district", None)
    row = _row(pl, "crm_leads", lead["id"])
    assert (row.place_precision, row.lat) == ("district", pd.pins()[pin].lat)


async def test_r8_a_merge_undo_keeps_a_place_whose_city_was_typed_after(
        pl, app_engine, monkeypatch) -> None:
    """SHOULD-FIX 2: the other record has PIN 194107 and no city. After the
    merge a member types the city "Hemis". The Undo leaves all ten columns."""
    monkeypatch.setattr(get_settings(), "crm_merge_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "*", raising=False)
    kept = await _lead(pl, pl.org_a, "Kept Leh")
    other = await _lead(pl, pl.org_a, "Other Leh", {"pin": "194107"})
    assert other["place"]["city"] is None
    compare = await _call(pl, _admin(pl.org_a), "GET",
                          f"/crm/duplicates/leads/compare?keep={kept['id']}&other={other['id']}")
    res = await _call(pl, _admin(pl.org_a), "POST", f"/crm/leads/{kept['id']}/merge",
                      {"other": other["id"], "picks": [], "seen": compare.json()["seen"]})
    assert res.status_code == 200, res.text
    await _ok(pl, pl.org_a, "PATCH", f"/crm/leads/{kept['id']}", {"place": {"city": "Hemis"}})
    undo = await _call(pl, _admin(pl.org_a), "POST", f"/crm/merges/{res.json()['change_id']}/undo")
    assert undo.status_code == 200, undo.text
    row = _row(pl, "crm_leads", kept["id"])
    assert (row.country_code, row.state_name, row.district, row.city, row.pin) == (
        "IN", "Ladakh", "Leh", "Hemis", "194107")
    assert row.lat is not None and row.place_source is not None
