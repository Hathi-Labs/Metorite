"""R8 — the filter words of a core list (WS-53 CRM-UI-1g, task 4622).

Spec: ``project-docs/specs/crm_platform.md`` §21. The hermetic half is
section 6 and 7 of ``test_crm_filter_words.py``.

Against a REAL Postgres, through the real ``/crm`` router, as the
non-privileged role of the phase-4 rehearsal. The seed goes in as the
superuser. The deals of org A hold dirty values in each type of field.

1. Each word: the list, the lanes of the Deals board, the CSV export, the
   aggregate and the spreadsheet tool hold the same deals. The names are
   the ones written here by hand, and an INDEPENDENT SQL count of the test
   agrees.
2. Org B holds the same key and value, and counts 0 in each answer of org A.
3. The flag off: a word is the 422 of before. ``=`` and ``.in`` give the
   rows of before, with the flag on and off.
4. A hostile key and a hostile value stay bound.
5. A saved view holds its words. The read leaves out and names in
   ``skipped_filters`` each word that the list cannot apply now: a retired
   field, a field whose type changed, or each word with the flag off. So
   the view always opens (A7). A save refuses each such word with 422, and
   with the flag off it refuses every word.
6. The leads (and their board, a list for each status), the contacts and the
   organizations take a word too.
7. ``.has`` over 30,000 deals of one org answers inside the 10 s bound.

A hermetic fake agrees with any SQL it is handed, so none of these is proved
without the database.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import csv
import io
import json
import time
from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_crm_aggregate_fields_r8 import _TABLES as _AGG_TABLES
from tests.unit.test_crm_aggregate_fields_r8 import _defs
from tests.unit.test_crm_find_and_page_r8 import _FIRST_STAGE, _admin, _call, _native
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

#: The bound of one list answer over 30,000 rows, in seconds: the statement
#: timeout of the aggregate. The measure is printed.
TIMEOUT_S = 10.0

_TABLES = (*_AGG_TABLES, "crm_views", "crm_change_log")

#: ``(key, type, options, is_system, retired)`` of the deals.
_DEAL_DEFS = [
    ("Notes", "text", None, False, False),
    ("Tier", "select", None, False, False),
    ("Tags", "multiselect", None, False, False),
    ("Units", "number", None, False, False),
    ("Price", "currency", None, False, False),
    ("Due", "date", None, False, False),
    ("Seen", "datetime", None, False, False),
    ("Vip", "boolean", None, False, False),
    ("Site", "lookup", {"lookup_module": "Accounts"}, False, False),
    ("Old", "text", None, False, True),
    # A key that ends in a word, and a hostile key.
    ("Code.has", "text", None, False, False),
    ("x'); DROP TABLE crm_deals; --", "text", None, False, False),
]
_HOSTILE_KEY = "x'); DROP TABLE crm_deals; --"
_HOSTILE_VALUE = "'); DELETE FROM crm_deals; --%_\\"

#: Org A: (name, custom). A missing key is a field with no value.
_DEALS_A: list[tuple[str, dict[str, Any]]] = [
    ("D01", {"Notes": "has 100% literal", "Units": 5, "Price": "200", "Due": "2026-01-05",
             "Seen": "2026-01-31T20:00:00+00:00", "Vip": True, "Tier": "Gold",
             "Tags": ["Red", "Blue"], "Site": {"id": "s1", "name": "Acme Ltd"},
             "Code.has": "K1", "Old": "x"}),
    ("D02", {"Notes": "under_score here", "Units": "7", "Price": "NA", "Due": "2026-02-30",
             "Vip": False, "Tier": "gold ", "Tags": ["Green"],
             "Site": {"id": "s2", "name": "Beta"}}),
    ("D03", {"Notes": "back\\slash", "Units": "abc", "Price": 50, "Due": None,
             "Tier": "Silver", "Tags": [], "Site": "s3",
             _HOSTILE_KEY: _HOSTILE_VALUE}),
    ("D04", {"Notes": "it's 'quoted' NEEDLE", "Units": None, "Price": " 300 ",
             "Due": "2026-03-01", "Seen": "2026-02-01T01:00:00+05:30", "Tier": None}),
    ("D05", {"Notes": "", "Units": 12.5, "Tags": "Red"}),
    ("D06", {}),
    ("D07", {"Notes": ["a%b", "plain needle"], "Units": -1, "Price": 100000}),
    ("D08", {"Notes": {"id": "n1", "name": "Obj needle"}, "Seen": "garbage", "Vip": "true"}),
    ("D09", {"Notes": "   ", "Due": "2026-01-31", "Seen": "2026-02-01T00:00:00Z"}),
]
_ALL = [name for name, _c in _DEALS_A]
#: Org B: the same keys and values. No answer of org A may count them.
_DEALS_B: list[tuple[str, dict[str, Any]]] = [
    ("B01", {"Notes": "plain needle", "Units": 9, "Price": 900, "Due": "2026-02-02",
             "Seen": "2026-02-02T00:00:00Z", "Vip": True, "Tier": "Gold",
             "Tags": ["Red"], "Site": {"id": "s1", "name": "Acme Ltd"}}),
]


def _num(key: str) -> str:
    """An independent number read: a JSON number, or a string that trims to
    a plain decimal. The CASE keeps the cast off any other text."""
    v = f"(custom ->> '{key}')"
    return (f"(CASE WHEN jsonb_typeof(custom -> '{key}') = 'number' THEN {v}::numeric "
            f"WHEN jsonb_typeof(custom -> '{key}') = 'string' "
            f"AND btrim({v}) ~ '^-?[0-9]+(\\.[0-9]+)?$' THEN btrim({v})::numeric END)")


def _day(key: str) -> str:
    """An independent date read of this seed: a whole ISO date that is a
    real day. ``2026-02-30`` is the one false day of the seed."""
    v = f"(custom ->> '{key}')"
    return (f"(CASE WHEN {v} ~ '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$' AND {v} <> '2026-02-30' "
            f"THEN {v}::date END)")


def _utc_day(key: str) -> str:
    v = f"(custom ->> '{key}')"
    return (f"(CASE WHEN {v} ~ '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}T' "
            f"THEN ({v}::timestamptz AT TIME ZONE 'UTC')::date END)")


def _path(key: str, regex: str) -> str:
    """An independent text read through jsonpath: a string (or each string
    of a list) of the key, or the ``name`` of an object, that matches
    *regex* in any case. A JSON id never matches."""
    return (f"(jsonb_path_exists(custom, '$.\"{key}\" ? (@.type() == \"string\" "
            f"&& @ like_regex \"{regex}\" flag \"i\")') "
            f"OR jsonb_path_exists(custom, '$.\"{key}\".name ? (@.type() == \"string\" "
            f"&& @ like_regex \"{regex}\" flag \"i\")'))")


def _blank(key: str) -> str:
    return (f"(NOT custom ? '{key}' OR custom -> '{key}' = 'null'::jsonb "
            f"OR (jsonb_typeof(custom -> '{key}') = 'string' AND btrim(custom ->> '{key}') = '') "
            f"OR custom -> '{key}' = '[]'::jsonb)")


#: (filter name, value, the deals by hand, an independent SQL predicate).
_CASES: list[tuple[str, str, list[str], str]] = [
    ("Notes.has", "needle", ["D04", "D07", "D08"], _path("Notes", "needle")),
    ("Notes.has", "100%", ["D01"], _path("Notes", "100%")),
    ("Notes.has", "_", ["D02"], _path("Notes", "_")),
    ("Notes.has", "\\", ["D03"], _path("Notes", "\\\\\\\\")),
    ("Notes.has", "n1", [], _path("Notes", "n1")),
    ("Notes.starts", "it's", ["D04"], "btrim(custom ->> 'Notes') ILIKE 'it''s%'"),
    ("Notes.empty", "true", ["D05", "D06", "D09"], _blank("Notes")),
    ("Notes.empty", "false", ["D01", "D02", "D03", "D04", "D07", "D08"],
     f"NOT {_blank('Notes')}"),
    ("Tier.not", "Gold", [n for n in _ALL if n != "D01"],
     "custom ->> 'Tier' IS DISTINCT FROM 'Gold'"),
    ("Tier.starts", "gol", ["D01", "D02"], "btrim(custom ->> 'Tier') ILIKE 'gol%'"),
    ("Tags.not", "Red", ["D02", "D03", "D04", "D06", "D07", "D08", "D09"],
     "NOT (coalesce(custom ->> 'Tags' = 'Red', false) "
     "OR coalesce(custom -> 'Tags' @> '[\"Red\"]'::jsonb, false))"),
    ("Tags.has", "re", ["D01", "D02", "D05"], _path("Tags", "re")),
    ("Tags.empty", "true", ["D03", "D04", "D06", "D07", "D08", "D09"], _blank("Tags")),
    ("Units.from", "6", ["D02", "D05"], f"{_num('Units')} >= 6"),
    ("Units.to", "5", ["D01", "D07"], f"{_num('Units')} <= 5"),
    ("Price.from", "100", ["D01", "D04", "D07"], f"{_num('Price')} >= 100"),
    ("Price.empty", "true", ["D02", "D05", "D06", "D08", "D09"], f"{_num('Price')} IS NULL"),
    ("Price.not", "50", [n for n in _ALL if n != "D03"],
     "custom ->> 'Price' IS DISTINCT FROM '50'"),
    ("Due.from", "2026-01-31", ["D04", "D09"], f"{_day('Due')} >= DATE '2026-01-31'"),
    ("Due.to", "2026-01-31", ["D01", "D09"], f"{_day('Due')} <= DATE '2026-01-31'"),
    ("Due.empty", "true", ["D03", "D05", "D06", "D07", "D08"], _blank("Due")),
    # D04 is 2026-02-01 at +05:30, so 2026-01-31 in the zone of a Native org (UTC).
    ("Seen.from", "2026-02-01", ["D09"], f"{_utc_day('Seen')} >= DATE '2026-02-01'"),
    ("Seen.to", "2026-01-31", ["D01", "D04"], f"{_utc_day('Seen')} <= DATE '2026-01-31'"),
    ("Vip.not", "true", ["D02", "D03", "D04", "D05", "D06", "D07", "D09"],
     "custom ->> 'Vip' IS DISTINCT FROM 'true'"),
    ("Vip.empty", "true", ["D03", "D04", "D05", "D06", "D07", "D09"], _blank("Vip")),
    ("Site.has", "acme", ["D01"],
     "jsonb_path_exists(custom, '$.Site.name ? (@ like_regex \"acme\" flag \"i\")')"),
    ("Site.has", "s1", [], "false"),
    ("Site.not", "s3", [n for n in _ALL if n != "D03"],
     "custom ->> 'Site' IS DISTINCT FROM 's3'"),
]


def _seed_deals(p: Any, org: str, rows: list[tuple[str, dict[str, Any]]]) -> None:
    with p.admin_engine.begin() as c:
        for name, custom in rows:
            c.execute(text(
                "INSERT INTO crm_deals (organization_id, name, amount, status_id, custom) "
                f"VALUES (CAST(:o AS uuid), :n, 10, {_FIRST_STAGE}, CAST(:c AS jsonb))"),
                {"o": org, "n": name, "c": json.dumps(custom)})


def _flag(monkeypatch: Any, orgs: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_core_filter_words_orgs", orgs, raising=False)


@pytest.fixture
def ns(promoted, monkeypatch):
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    _flag(monkeypatch, "*")
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            for table in _TABLES:
                c.execute(text(
                    f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": org})


@pytest.fixture
async def deals(ns, app_engine):
    a, b = ns.org_a, ns.org_b
    await _native(ns, a)
    await _native(ns, b)
    _defs(ns, a, "deal", _DEAL_DEFS)
    _defs(ns, b, "deal", _DEAL_DEFS)
    _seed_deals(ns, a, _DEALS_A)
    _seed_deals(ns, b, _DEALS_B)
    return ns


async def _get(p: Any, org: str, path: str, query: dict[str, Any]) -> Any:
    return await _call(p, _admin(org), "GET", f"{path}?{urlencode(query)}")


async def _list(p: Any, org: str, query: dict[str, Any], entity: str = "deals") -> list[str]:
    res = await _get(p, org, f"/crm/{entity}", {"page_size": 100, **query})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == len(body["rows"])
    key = "lead_name" if entity == "leads" else (
        "first_name" if entity == "contacts" else "name")
    return sorted(r[key] for r in body["rows"])


async def _board(p: Any, org: str, query: dict[str, Any]) -> list[str]:
    res = await _get(p, org, "/crm/pipeline", query)
    assert res.status_code == 200, res.text
    lanes = res.json()["lanes"]
    names = sorted(r["name"] for lane in lanes for r in lane["rows"])
    assert sum(lane["count"] for lane in lanes) == len(names)
    return names


async def _export(p: Any, org: str, query: dict[str, Any]) -> list[str]:
    res = await _get(p, org, "/crm/export/deals.csv", query)
    assert res.status_code == 200, res.text
    rows = list(csv.DictReader(io.StringIO(res.content.decode("utf-8-sig"))))
    return sorted(r["Deal"] for r in rows)


async def _aggregate(p: Any, org: str, query: dict[str, Any]) -> int:
    res = await _get(p, org, "/crm/aggregate", {"entity": "deals", **query})
    assert res.status_code == 200, res.text
    return int(res.json()["records"])


async def _sheet(p: Any, org: str, custom: dict[str, str]) -> list[str]:
    from openpyxl import load_workbook

    spec = {"sheets": [{"source": {"type": "crm", "module": "deals", "custom": custom}}]}
    res = await _get(p, org, "/crm/export/workbook.xlsx", {"spec": json.dumps(spec)})
    assert res.status_code == 200, res.text
    rows = list(load_workbook(io.BytesIO(res.content)).worksheets[0].iter_rows(values_only=True))
    header = list(rows[0])
    at = header.index("Name")
    names = sorted(str(r[at]) for r in rows[1:] if r[at] is not None)
    assert int(res.headers["X-Export-Rows"]) == len(names)
    return names


def _independent(p: Any, org: str, predicate: str) -> list[str]:
    with p.admin_engine.connect() as c:
        return sorted(r[0] for r in c.execute(text(
            f"SELECT name FROM crm_deals WHERE organization_id = CAST(:o AS uuid) "
            f"AND ({predicate})"), {"o": org}))


# ── 1. Each word: five readers and an independent count agree ────────────────


@pytest.mark.parametrize(("name", "value", "names", "predicate"), _CASES,
                         ids=[f"{c[0]}={c[1]}" for c in _CASES])
async def test_each_word_holds_the_same_deals_on_every_reader(
        deals, app_engine, name: str, value: str, names: list[str], predicate: str) -> None:
    a = deals.org_a
    query = {f"custom.{name}": value}
    assert _independent(deals, a, predicate) == names
    assert await _list(deals, a, query) == names
    assert await _board(deals, a, query) == names
    assert await _export(deals, a, query) == names
    assert await _aggregate(deals, a, query) == len(names)
    assert await _sheet(deals, a, {name: value}) == names


async def test_two_words_and_a_pair_narrow_together(deals, app_engine) -> None:
    a = deals.org_a
    query = [("custom.Notes.has", "needle"), ("custom.Units.to", "0"),
             ("custom.Tier.not", "Gold")]
    res = await _call(deals, _admin(a), "GET", "/crm/deals?" + urlencode(query))
    assert res.status_code == 200, res.text
    assert [r["name"] for r in res.json()["rows"]] == ["D07"]


# ── 2. Org B never counts ────────────────────────────────────────────────────


async def test_org_b_with_the_same_key_and_value_counts_zero_for_org_a(
        deals, app_engine) -> None:
    a, b = deals.org_a, deals.org_b
    query = {"custom.Notes.has": "plain needle"}
    assert await _list(deals, a, query) == ["D07"]
    assert await _board(deals, a, query) == ["D07"]
    assert await _export(deals, a, query) == ["D07"]
    assert await _aggregate(deals, a, query) == 1
    assert await _list(deals, b, query) == ["B01"]
    only_b = {"custom.Seen.from": "2026-02-02"}
    assert await _list(deals, a, only_b) == []
    assert await _aggregate(deals, a, only_b) == 0
    assert await _list(deals, b, only_b) == ["B01"]


# ── 3. The flag, and the rows of before ──────────────────────────────────────


@pytest.mark.parametrize("name", ["Notes.has", "Units.from", "Tier.not", "Vip.empty"])
async def test_off_a_word_is_the_422_of_before(deals, app_engine, monkeypatch,
                                               name: str) -> None:
    _flag(monkeypatch, "")
    res = await _get(deals, deals.org_a, "/crm/deals", {f"custom.{name}": "1"})
    assert res.status_code == 422
    assert res.json()["detail"] == f"'{name}' is not a custom field of deals."
    agg = await _get(deals, deals.org_a, "/crm/aggregate",
                     {"entity": "deals", f"custom.{name}": "1"})
    assert agg.status_code == 422


@pytest.mark.parametrize(("query", "names"), [
    ({"custom.Tier": "Gold"}, ["D01"]),
    ({"custom.Tier.in": "Gold,Silver"}, ["D01", "D03"]),
    ({"custom.Tags": "Red"}, ["D01", "D05"]),
    ({"custom.Tags.in": "Green,Blue"}, ["D01", "D02"]),
    # A key that ends in a word stays a key.
    ({"custom.Code.has": "K1"}, ["D01"]),
    ({"custom.Code.has.in": "K1,K2"}, ["D01"]),
])
@pytest.mark.parametrize("on", [False, True])
async def test_eq_and_in_give_the_rows_of_before(deals, app_engine, monkeypatch,
                                                 query, names, on) -> None:
    _flag(monkeypatch, "*" if on else "")
    assert await _list(deals, deals.org_a, query) == names
    assert await _board(deals, deals.org_a, query) == names
    assert await _aggregate(deals, deals.org_a, query) == len(names)


async def test_in_takes_more_than_fifty_values_as_before(deals, app_engine) -> None:
    values = ",".join([*(f"v{i}" for i in range(60)), "Silver"])
    assert await _list(deals, deals.org_a, {"custom.Tier.in": values}) == ["D03"]


async def test_a_word_on_a_retired_key_is_field_retired(deals, app_engine) -> None:
    res = await _get(deals, deals.org_a, "/crm/deals", {"custom.Old.has": "x"})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "field_retired"


@pytest.mark.parametrize(("name", "said"), [
    ("Units.has", "'custom.Units.has' does not work: 'Units' is a number field."),
    ("Notes.from", "'custom.Notes.from' does not work: 'Notes' is a text field."),
    ("Vip.starts", "'custom.Vip.starts' does not work: 'Vip' is a boolean field."),
])
async def test_a_word_the_type_does_not_take_names_the_custom_words(
        deals, app_engine, name: str, said: str) -> None:
    res = await _get(deals, deals.org_a, "/crm/deals", {f"custom.{name}": "1"})
    assert res.status_code == 422
    message = res.json()["detail"]["message"]
    assert message.startswith(said) and "field." not in message.replace(" field.", "")
    key = name.split(".")[0]
    assert f"custom.{key}=<value>" in message and f"custom.{key}.empty" in message


# ── 4. A hostile key and value stay bound ────────────────────────────────────


async def test_a_hostile_key_and_value_stay_bound(deals, app_engine) -> None:
    a = deals.org_a
    for word, value, names in ((".has", "DELETE FROM", ["D03"]),
                               (".starts", _HOSTILE_VALUE[:8], ["D03"]),
                               (".not", _HOSTILE_VALUE, [n for n in _ALL if n != "D03"]),
                               (".has", _HOSTILE_VALUE, ["D03"])):
        query = {f"custom.{_HOSTILE_KEY}{word}": value}
        assert await _list(deals, a, query) == names, (word, value)
        assert await _aggregate(deals, a, query) == len(names)
    with deals.admin_engine.connect() as c:
        left = c.execute(text("SELECT count(*) FROM crm_deals WHERE organization_id = "
                              "CAST(:o AS uuid)"), {"o": a}).scalar()
    assert left == len(_ALL)


# ── 5. A saved view keeps its words ──────────────────────────────────────────


async def _views(p: Any, org: str) -> list[dict]:
    res = await _get(p, org, "/crm/views", {"entity": "deals"})
    assert res.status_code == 200, res.text
    return res.json()


def _set_def(p: Any, org: str, key: str, sql: str) -> None:
    """Change one deal field of *org* as a Mirror sync or an admin does."""
    with p.admin_engine.begin() as c:
        c.execute(text(f"UPDATE crm_field_defs SET {sql} WHERE organization_id = "
                       "CAST(:o AS uuid) AND entity = 'deal' AND key = :k"),
                  {"o": org, "k": key})


def _stored(p: Any, org: str) -> dict:
    with p.admin_engine.connect() as c:
        return c.execute(text("SELECT filters FROM crm_views WHERE organization_id = "
                              "CAST(:o AS uuid)"), {"o": org}).scalar()


async def test_a_view_round_trips_its_words(deals, app_engine, monkeypatch) -> None:
    a = deals.org_a
    words = {"Notes.has": "needle", "Units.to": "5", "Tier.not": "Gold"}
    made = await _call(deals, _admin(a), "POST", "/crm/views", {
        "entity": "deals", "name": "Needles", "filters": {"custom_words": words}})
    assert made.status_code == 201, made.text
    # An admin retires Tier after the save.
    _set_def(deals, a, "Tier", "retired_at = now()")
    (view,) = await _views(deals, a)
    assert view["filters"]["custom_words"] == {"Notes.has": "needle", "Units.to": "5"}
    assert view["skipped_filters"] == ["Tier.not"]
    # The list with the words of the view: the deals that both words hold.
    query = {f"custom.{k}": v for k, v in view["filters"]["custom_words"].items()}
    assert await _list(deals, a, query) == ["D07"]
    # The flag off: the view still opens, and names each word.
    _flag(monkeypatch, "")
    (off,) = await _views(deals, a)
    assert off["filters"]["custom_words"] == {}
    assert off["skipped_filters"] == ["Notes.has", "Tier.not", "Units.to"]
    # The stored view keeps every word.
    assert _stored(deals, a)["custom_words"] == words


async def test_a_view_skips_a_word_whose_field_type_changed(deals, app_engine) -> None:
    """A7: a Mirror sync turns the number field Units into a text field. The
    view still opens, and names the word that the type does not take now."""
    a = deals.org_a
    words = {"Units.from": "6", "Notes.has": "needle"}
    made = await _call(deals, _admin(a), "POST", "/crm/views", {
        "entity": "deals", "name": "Units", "filters": {"custom_words": words}})
    assert made.status_code == 201, made.text
    _set_def(deals, a, "Units", "type = 'text'")
    (view,) = await _views(deals, a)
    assert view["filters"]["custom_words"] == {"Notes.has": "needle"}
    assert view["skipped_filters"] == ["Units.from"]
    query = {f"custom.{k}": v for k, v in view["filters"]["custom_words"].items()}
    assert await _list(deals, a, query) == ["D04", "D07", "D08"]
    # The word that the read left out is a 422 on the list, as before.
    res = await _get(deals, a, "/crm/deals", {"custom.Units.from": "6"})
    assert res.status_code == 422
    assert _stored(deals, a)["custom_words"] == words


@pytest.mark.parametrize("filters", [
    {"custom_words": {"Notes.in": "a"}},
    {"custom_words": {"Notes.has": ""}},
    {"custom_words": {f"k{i}.has": "x" for i in range(21)}},
    {"custom.Notes.has": "x"},
    # The type does not take the word, or the value does not fit the type.
    {"custom_words": {"Units.has": "5"}},
    {"custom_words": {"Notes.from": "5"}},
    {"custom_words": {"Due.from": "abc"}},
    {"custom_words": {"Units.to": "many"}},
    {"custom_words": {"Vip.empty": "maybe"}},
    {"custom_words": {"Notes.has": "  "}},
    # No field, a retired field, and a key that ends in a word (a key wins).
    {"custom_words": {"Nope.has": "x"}},
    {"custom_words": {"Old.has": "x"}},
    {"custom_words": {"Code.has": "x"}},
])
async def test_a_view_refuses_a_bad_word(deals, app_engine, filters) -> None:
    res = await _call(deals, _admin(deals.org_a), "POST", "/crm/views", {
        "entity": "deals", "name": "Bad", "filters": filters})
    assert res.status_code == 422, res.text
    assert _stored(deals, deals.org_a) is None


async def test_a_view_change_refuses_a_bad_word(deals, app_engine) -> None:
    a = deals.org_a
    made = await _call(deals, _admin(a), "POST", "/crm/views", {
        "entity": "deals", "name": "Fine", "filters": {"custom_words": {"Units.from": "6"}}})
    assert made.status_code == 201, made.text
    res = await _call(deals, _admin(a), "PATCH", f"/crm/views/{made.json()['id']}", {
        "filters": {"custom_words": {"Units.has": "6"}}})
    assert res.status_code == 422, res.text
    assert _stored(deals, a)["custom_words"] == {"Units.from": "6"}


async def test_off_a_view_refuses_a_word_and_skips_an_old_one(
        deals, app_engine, monkeypatch) -> None:
    """Ship dark: with the flag off, a save that holds a word is a 422, and a
    word that a view saved before the flip is left out and named."""
    a = deals.org_a
    made = await _call(deals, _admin(a), "POST", "/crm/views", {
        "entity": "deals", "name": "Old", "filters": {"custom_words": {"Notes.has": "x"}}})
    assert made.status_code == 201, made.text
    _flag(monkeypatch, "")
    for method, path in (("POST", "/crm/views"),
                         ("PATCH", f"/crm/views/{made.json()['id']}")):
        res = await _call(deals, _admin(a), method, path, {
            "entity": "deals", "name": "New",
            "filters": {"custom_words": {"Units.from": "6"}}})
        assert res.status_code == 422, (method, res.text)
    (view,) = await _views(deals, a)
    assert view["name"] == "Old"
    assert view["filters"]["custom_words"] == {}
    assert view["skipped_filters"] == ["Notes.has"]
    assert _stored(deals, a)["custom_words"] == {"Notes.has": "x"}


# ── 6. The other core lists ──────────────────────────────────────────────────


async def test_leads_contacts_and_organizations_take_a_word(ns, app_engine) -> None:
    a, b = ns.org_a, ns.org_b
    await _native(ns, a)
    await _native(ns, b)
    for org in (a, b):
        for entity in ("lead", "contact", "company"):
            _defs(ns, org, entity, [("Ref", "text", None, False, False),
                                    ("Size", "number", None, False, False)])
    with ns.admin_engine.begin() as c:
        for org, tag in ((a, "A"), (b, "B")):
            for i, (ref, size) in enumerate((("web form", 10), ("Webinar", "3"), (None, "x"))):
                custom = json.dumps({"Ref": ref, "Size": size})
                c.execute(text(
                    "INSERT INTO crm_leads (organization_id, lead_name, status_id, custom) "
                    "SELECT CAST(:o AS uuid), :n, id, CAST(:c AS jsonb) FROM crm_lead_statuses "
                    "WHERE organization_id = CAST(:o AS uuid) ORDER BY position LIMIT 1"),
                    {"o": org, "n": f"L{tag}{i}", "c": custom})
                c.execute(text(
                    "INSERT INTO crm_contacts (organization_id, first_name, custom) "
                    "VALUES (CAST(:o AS uuid), :n, CAST(:c AS jsonb))"),
                    {"o": org, "n": f"C{tag}{i}", "c": custom})
                c.execute(text(
                    "INSERT INTO crm_companies (organization_id, name, custom) "
                    "VALUES (CAST(:o AS uuid), :n, CAST(:c AS jsonb))"),
                    {"o": org, "n": f"O{tag}{i}", "c": custom})
        status = c.execute(text(
            "SELECT id FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid) "
            "ORDER BY position LIMIT 1"), {"o": a}).scalar()
    for entity, prefix in (("leads", "L"), ("contacts", "C"), ("organizations", "O")):
        assert await _list(ns, a, {"custom.Ref.starts": "web"}, entity) == [
            f"{prefix}A0", f"{prefix}A1"]
        assert await _list(ns, a, {"custom.Size.from": "4"}, entity) == [f"{prefix}A0"]
        assert await _list(ns, a, {"custom.Ref.empty": "true"}, entity) == [f"{prefix}A2"]
    # The Leads board: one list for each status.
    assert await _list(ns, a, {"status_id": str(status), "custom.Ref.has": "form"},
                       "leads") == ["LA0"]


# ── 7. 30,000 deals of one org ───────────────────────────────────────────────


@pytest.fixture
async def big(ns, app_engine):
    a = ns.org_a
    await _native(ns, a)
    _defs(ns, a, "deal", _DEAL_DEFS)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_deals (organization_id, name, amount, status_id, custom) "
            f"SELECT CAST(:o AS uuid), 'G' || g, 10, {_FIRST_STAGE}, "
            "jsonb_build_object('Notes', repeat(md5(g::text), 90) || "
            "CASE WHEN g % 1000 = 0 THEN ' needle' ELSE '' END, 'Units', g) "
            "FROM generate_series(1, 30000) g"), {"o": a})
        c.execute(text("ANALYZE crm_deals"))
    return ns


async def test_has_over_thirty_thousand_deals_answers_in_time(big, app_engine) -> None:
    a = big.org_a
    query = {"custom.Notes.has": "needle"}
    await _list(big, a, query)  # a warm engine, as a member meets it
    took: dict[str, float] = {}
    for reader in ("list", "aggregate", "board"):
        start = time.perf_counter()
        if reader == "list":
            names = await _list(big, a, query)
            assert len(names) == 30
        elif reader == "aggregate":
            assert await _aggregate(big, a, query) == 30
        else:
            assert len(await _board(big, a, query)) == 30
        took[reader] = time.perf_counter() - start
    print(f"\n.has over 30,000 deals of about 2.9 KB: {took}")
    assert max(took.values()) < TIMEOUT_S, took
