"""WS-STU C2a and C2b — the object query and the aggregate on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §3.1 and the §14 C2a and C2b rows.
Code: ``gateway/studio/objects_store.query_records`` and
``aggregate_records``, and ``acb_common/studio_query.py``.
``test_studio_query.py`` holds the hermetic half.

The store runs on a phase-4 promoted scratch database, as the app role with no
BYPASSRLS, so FORCE RLS binds each statement and each plan. Two organizations.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/<private db>
    uv run pytest tests/unit/test_studio_query_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (C2a).**

a. Each op of each type gives the same records on a hot field and on a field
   that is not hot. ``ne`` matches only a record that holds a value.
b. A text of 256 characters or more matches against ``data`` too.
c. A sort reads the hot rows in order, with the record id as the tie-break,
   and the records with no value come last, in the order of their id. Each
   page holds each record once.
d. A query of one package or org reads nothing of another, and a query of
   one object reads no record of another object.
e. ``hot_or_small``: a filter on a field that is not hot is refused over
   5,000 records.
f. A timeout stops the query with ``query_timeout``. The session stays usable,
   and the old ``statement_timeout`` comes back.
g. On 50,000 records, EXPLAIN of the SQL of ``build_query`` and
   ``build_count`` shows the hot indexes and no Seq Scan. A hot sort sorts
   only the rows of the page. A filter on a field that is not hot, after a
   hot filter, reads at most 5,000 records.
h. One statement reads a page and its total. A write between two reads never
   puts a record on a page twice (fix round 1, F1).
i. One call has one deadline of 5 s. A slow statement leaves less time for
   the next one (F5).
j. A checkbox has two states. ``eq false`` and ``ne true`` match a record
   with no value too, and ``is_empty`` matches only that record (round 2).
k. A field that turns cold during a call gives the right page. The store reads
   the fields again, once, and then stops with a clear error (round 2).
l. The guard reads the snapshot of the page, so a bulk insert during a call
   cannot pass it (round 2).

**Acceptance (C2b).**

m. Count, sum and average, with no group and by each group type. A select
   is in the order of its options, and the group with no value comes last. A
   text groups by its whole text. A checkbox has two states. A date and a
   datetime group by day or by month in UTC, also on a session clock of India.
   A group or a measure on a field that is not hot gives ``query_not_indexed``,
   and the guard of a cold filter holds. A money sum of two currencies is
   refused, also when each group holds one. The 50 groups with the most
   records stay, and the rest fold into ``other``. Another package, object or
   org reads nothing. On 50,000 records the plan reads the hot index and no
   table. A timeout and a field that turns cold stop the aggregate.

**The mutations (R7).** Commit before each, and restore with git after.

* Q1. ``objects_store._q_where``: start ``parts`` with ``"TRUE"`` in place of
  ``_IN_PACKAGE``. ``test_r8_the_built_sql_of_another_package_reads_nothing``
  goes red.
* Q2. ``objects_store._OF_OBJECT``: make it ``"object_id IS NOT NULL"``.
  ``test_r8_a_query_reads_its_own_object_only`` goes red.
* Q3 is hermetic: ``test_studio_query.py``.
* Q4. ``objects_store._q_text_eq``: for a value of 256 or more, drop the
  check ``AND r.data ->> ... = ...`` and keep the test of ``v_text``.
  ``test_r8_a_long_text_match_is_checked_against_data`` goes red. In
  ``_q_contains``, drop the second branch: the same test goes red.
* Q5. ``objects_store._Timed.arm``: drop the ``set_config`` of the timeout.
  ``test_r8_a_query_past_the_timeout_stops_with_query_timeout`` goes red. The
  lock of the test has a bound, so the test does not hang.
* Q6. ``objects_store._time_limit``: drop ``begin_nested()``, or drop the
  restore in ``finally``. ``test_r8_a_query_past_the_timeout_stops_with_query_timeout``
  or ``test_r8_the_old_timeout_is_back_after_a_query`` goes red.
* Q7. ``objects_store._check_hot_or_small``: ``return`` before the ``raise``.
  The page is then empty, with no error.
  ``test_r8_a_cold_filter_on_more_than_5000_records_is_refused`` goes red.
* Q8. ``objects_store._q_sorted_ids``: drop ``, s.record_id{dirn}`` from the
  ORDER BY of the head.
  ``test_r8_a_sort_pages_each_record_once_in_order`` goes red.
* Q9. ``objects_store._CMP``: swap ``<`` and ``<=``.
  ``test_r8_lt_and_lte_differ_at_the_boundary`` goes red.
* Q10. ``objects_store._q_hot``: return ``NOT EXISTS ({row} AND NOT ({frag}))``
  for ``ne``. ``test_r8_ne_matches_only_records_that_hold_a_value`` goes red.
* F1. ``objects_store.query_records``: read the head and the tail in two
  statements again. ``test_r8_a_write_between_two_reads_never_puts_a_record_twice``
  goes red.
* F2. ``objects_store._q_source``: always give the records of the object.
  ``test_r8_a_cold_filter_after_a_hot_filter_reads_at_most_5000_records``
  goes red.
* R1. ``objects_store._q_hot`` or ``_q_cold``: drop the branch of a checkbox
  that is not ticked. ``test_r8_a_checkbox_has_two_states`` goes red.
* R2. ``objects_store._read_page``: drop the check of ``v.n``.
  ``test_r8_a_field_that_turns_cold_during_a_query_gives_the_right_page``
  goes red.
* R3. ``objects_store``: make ``_GUARD_GATE`` ``TRUE``, and run the count in a
  statement of its own before the page.
  ``test_r8_a_bulk_insert_during_a_query_cannot_pass_the_guard`` goes red.
* A1. ``objects_store._TEXT_KEY``: make it ``"gk.v_text"``.
  ``test_r8_a_long_text_groups_by_the_whole_text`` goes red.
* A2. ``objects_store._BUCKET_KEY``: drop `` AT TIME ZONE 'UTC'``.
  ``test_r8_a_date_groups_by_day_or_month_in_utc`` goes red.
* A3. ``objects_store._GROUP_KEY``: make the checkbox key ``"gk.v_bool"``.
  ``test_r8_a_checkbox_group_has_two_states`` goes red.
* A4. ``objects_store._read_aggregate``: drop the check of ``v.n``.
  ``test_r8_a_group_field_that_turns_cold_during_an_aggregate_is_refused``
  goes red.
* A5. ``objects_store._one_currency``: ``return low`` before the check.
  ``test_r8_a_money_sum_of_two_currencies_is_refused`` goes red.
* A6. ``objects_store.build_aggregate``: make ``r.rk <= :groups`` read
  ``r.rk > 0``. ``test_r8_fifty_groups_stay_and_the_rest_fold_into_other``
  goes red.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import studio_fields as sf
from acb_common import studio_query
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_query import QueryError
from gateway.studio import objects_store as store
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, PendingRollbackError

from tests.unit._held_lock import LIMIT_MS, held_lock
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@stuc2.test"
#: C8a. The store takes a viewer. No object of this suite declares `access`,
#: so each object is open and any member reads and writes it.
_VIEWER = Viewer(ANA)
_TABLES = ("studio_records", "studio_record_hot")

_PACKAGE_INSERT = (
    "INSERT INTO apps (slug, name, owner_email, workspace_path, organization_id, "
    "format, manifest) VALUES (:s, 'stuc2', :oe, '', CAST(:org AS uuid), 'manifest', "
    "CAST(:manifest AS jsonb)) RETURNING id"
)
_PACKAGE_MANIFEST = json.dumps(
    {"studio": 1, "id": "stuc2", "name": "stuc2", "purpose": "The C2a R8 suite."})

#: The eight types of the op table. Each has a hot field and a cold twin
#: (`c_<key>`) that holds the same value.
_TYPED: list[dict[str, Any]] = [
    {"key": "name", "type": "text"},
    {"key": "mail", "type": "email"},
    {"key": "status", "type": "select", "options": ["planned", "on site", "done"]},
    {"key": "hours", "type": "number"},
    {"key": "fee", "type": "money"},
    {"key": "day", "type": "date"},
    {"key": "at", "type": "datetime"},
    {"key": "paid", "type": "checkbox"},
]
_FIELDS = [{**f, "hot": True} for f in _TYPED] + [{**f, "key": "c_" + f["key"]} for f in _TYPED]

_PREFIX = "x" * 250 + "abcdef"  # 256 characters
L1 = _PREFIX + "-tail-one"
L2 = _PREFIX + "-tail-two"

#: The records of the object `visit`, by label. Each value is in the hot field
#: and in its cold twin.
_RECORDS: dict[str, dict[str, Any]] = {
    "r1": {"name": "Alpha", "mail": "a@x.test", "status": "planned", "hours": 1,
           "fee": {"minor": 100, "currency": "INR"}, "day": "2026-01-01",
           "at": "2026-01-01T10:00:00Z", "paid": True},
    "r2": {"name": "beta 50% off_now", "mail": "B@Y.test", "status": "done", "hours": 5,
           "fee": {"minor": 500, "currency": "INR"}, "day": "2026-01-05",
           "at": "2026-01-05T00:00:00Z", "paid": False},
    "r3": {"name": "Gamma", "status": "on site", "hours": 5.5,
           "fee": {"minor": 500, "currency": "USD"}, "day": "2026-01-10",
           "at": "2026-01-05T23:59:59Z", "paid": True},
    "r4": {"name": "back\\slash", "hours": 10, "day": "2026-02-01",
           "at": "2026-02-01T00:00:00+05:30"},
    "r5": {},
    "r6": {"name": L1},
    "r7": {"name": L2},
    "r8": {"name": _PREFIX},
}

_ALL = set(_RECORDS)
_NONE: set[str] = set()


def _twin(data: dict[str, Any]) -> dict[str, Any]:
    return {**data, **{"c_" + k: v for k, v in data.items()}}


#: (field, op, value, the labels that match). Each case runs on the hot
#: field and on its cold twin.
_CASES: dict[str, list[tuple[str, Any, set[str]]]] = {
    "text": [
        ("eq", "Alpha", {"r1"}),
        ("eq", "alpha", _NONE),
        ("eq", L1, {"r6"}),
        ("eq", _PREFIX, {"r8"}),
        ("ne", "Alpha", {"r2", "r3", "r4", "r6", "r7", "r8"}),
        ("ne", L1, {"r1", "r2", "r3", "r4", "r7", "r8"}),
        ("in", ["Alpha", "Gamma", L2], {"r1", "r3", "r7"}),
        ("contains", "ph", {"r1"}),
        ("contains", "GAMMA", {"r3"}),
        ("contains", "%", {"r2"}),
        ("contains", "_", {"r2"}),
        ("contains", "\\", {"r4"}),
        ("contains", "tail-two", {"r7"}),
        ("contains", "ABCDEF", {"r6", "r7", "r8"}),
        ("is_empty", True, {"r5"}),
        ("is_empty", False, _ALL - {"r5"}),
    ],
    "email": [
        ("eq", "B@Y.test", {"r2"}),
        ("ne", "a@x.test", {"r2"}),
        ("in", ["a@x.test", "b@y.test"], {"r1", "r2"}),
        ("contains", "X.TEST", {"r1"}),
        ("is_empty", True, _ALL - {"r1", "r2"}),
    ],
    "select": [
        ("eq", "done", {"r2"}),
        ("ne", "done", {"r1", "r3"}),
        ("in", ["planned", "on site"], {"r1", "r3"}),
        ("is_empty", True, _ALL - {"r1", "r2", "r3"}),
    ],
    "number": [
        ("eq", 5, {"r2"}),
        ("eq", 5.5, {"r3"}),
        ("ne", 5, {"r1", "r3", "r4"}),
        ("lt", 5, {"r1"}),
        ("lte", 5, {"r1", "r2"}),
        ("gt", 5, {"r3", "r4"}),
        ("gte", 5, {"r2", "r3", "r4"}),
        ("in", [1, 10], {"r1", "r4"}),
        ("is_empty", True, _ALL - {"r1", "r2", "r3", "r4"}),
    ],
    "money": [
        ("eq", 500, {"r2", "r3"}),
        ("ne", 500, {"r1"}),
        ("lt", 500, {"r1"}),
        ("lte", 500, {"r1", "r2", "r3"}),
        ("gte", 500, {"r2", "r3"}),
        ("in", [100], {"r1"}),
        ("is_empty", True, _ALL - {"r1", "r2", "r3"}),
    ],
    "date": [
        ("eq", "2026-01-05", {"r2"}),
        ("lt", "2026-01-05", {"r1"}),
        ("lte", "2026-01-05", {"r1", "r2"}),
        ("gt", "2026-01-05", {"r3", "r4"}),
        ("gte", "2026-01-05", {"r2", "r3", "r4"}),
        ("is_empty", True, _ALL - {"r1", "r2", "r3", "r4"}),
    ],
    "datetime": [
        ("eq", "2026-01-05", {"r2", "r3"}),
        ("eq", "2026-01-05T00:00:00Z", {"r2"}),
        ("eq", "2026-01-05T05:30:00+05:30", {"r2"}),
        ("lt", "2026-01-05", {"r1"}),
        ("lte", "2026-01-05", {"r1", "r2", "r3"}),
        ("gt", "2026-01-05", {"r4"}),
        ("gte", "2026-01-05", {"r2", "r3", "r4"}),
        ("lt", "2026-01-05T00:00:00Z", {"r1"}),
        ("lte", "2026-01-05T00:00:00Z", {"r1", "r2"}),
        ("gt", "2026-01-05T00:00:00Z", {"r3", "r4"}),
        ("is_empty", True, _ALL - {"r1", "r2", "r3", "r4"}),
    ],
    "checkbox": [
        ("eq", True, {"r1", "r3"}),
        ("eq", False, _ALL - {"r1", "r3"}),
        ("ne", True, _ALL - {"r1", "r3"}),
        ("ne", False, {"r1", "r3"}),
        ("is_empty", True, _ALL - {"r1", "r2", "r3"}),
        ("is_empty", False, {"r1", "r2", "r3"}),
    ],
}
_KEY_OF = {f["type"]: f["key"] for f in _TYPED}
# `relation` (C7b) and `person` (C8a) are the types outside this table. `visit` holds 8 hot
# fields, the cap of an object before C10c raised it to 16. The table stays as it is. `test_studio_rollup_r8.py`
# runs each op of a relation on a hot field and on a cold twin, and
# `test_studio_row_rules_r8.py` runs the ops of a hot person field.
assert set(_CASES) | {"relation", "person"} == set(studio_query.OPS_BY_TYPE)

#: The big object: 50,000 records. `n` is missing on each tenth record.
_BIG_FIELDS: list[dict[str, Any]] = [
    {"key": "n", "type": "number", "hot": True},
    {"key": "t", "type": "text", "hot": True},
    {"key": "d", "type": "datetime", "hot": True},
    {"key": "b", "type": "checkbox", "hot": True},
    {"key": "cold", "type": "text"},
]
BIG = 50_000
#: Record g is at 2026-01-01T00:00Z + 3g minutes, so one day holds 480 records (1%).
_BIG_RECORDS_SQL = (
    "INSERT INTO studio_records (object_id, id, data, created_by, updated_by) "
    "SELECT CAST(:oid AS uuid), CAST(md5(CAST(:oid AS text) || '-' || g) AS uuid), jsonb_strip_nulls(jsonb_build_object("
    "'n', CASE WHEN g % 10 <> 0 THEN g END, "
    "'t', 'name ' || lpad(g::text, 6, '0'), "
    "'d', to_char((timestamptz '2026-01-01T00:00:00Z' + g * interval '3 minutes') "
    "AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"'), "
    "'b', g % 2 = 0, 'cold', 'c' || (g % 100))), :a, :a "
    "FROM generate_series(1, :big) g"
)
_BIG_HOT_SQL = (
    "INSERT INTO studio_record_hot (object_id, record_id, field_key, v_text, v_num, v_ts, v_bool) "
    "SELECT CAST(:oid AS uuid), CAST(md5(CAST(:oid AS text) || '-' || g) AS uuid), f.k, "
    "CASE f.k WHEN 't' THEN 'name ' || lpad(g::text, 6, '0') END, "
    "CASE f.k WHEN 'n' THEN g END, "
    "CASE f.k WHEN 'd' THEN timestamptz '2026-01-01T00:00:00Z' + g * interval '3 minutes' END, "
    "CASE f.k WHEN 'b' THEN g % 2 = 0 END "
    "FROM generate_series(1, :big) g CROSS JOIN (VALUES ('n'), ('t'), ('d'), ('b')) f(k) "
    "WHERE NOT (f.k = 'n' AND g % 10 = 0)"
)


def _dsn(url: Any) -> str:
    return url.render_as_string(hide_password=False)


def _run(url: Any, fn: Callable[[], Any]) -> Any:
    """Run ``fn()`` in a new event loop, on the app role's engine."""
    async def go() -> Any:
        async with tenant_engine_scope(_dsn(url)):
            return await fn()
    return asyncio.run(go())


async def _define(org: str, pkg: str, name: str, fields: list[dict[str, Any]]) -> store.StudioObject:
    async with tenant_session(org) as db:
        made = await store.define_object(db, ANA, package_id=pkg, name=name, fields=fields)
    assert made is not None
    return made


async def _create(org: str, obj: store.StudioObject, rows: dict[str, dict[str, Any]]) -> dict[str, str]:
    """Create the records *rows*, and answer the id of each label."""
    out: dict[str, str] = {}
    async with tenant_session(org) as db:
        for label, data in rows.items():
            rec = await store.create_record(db, ANA, obj.id, data, package_id=obj.package_id, viewer=_VIEWER)
            assert rec is not None
            out[label] = rec.id
    return out


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    """Read-only data for the whole module.

    Org A: `visit` in package a (the operator table), `visit` in package a2
    and `trip` in package a (the same keys and values), and `tie` in package a
    (the sort). Org B: `visit` in package b, and `big` with 50,000 records.
    """
    p = promoted
    run = uuid.uuid4().hex[:6]
    pkgs: dict[str, str] = {}
    with p.admin_engine.begin() as c:
        for key, org in (("a", p.org_a), ("a2", p.org_a), ("b", p.org_b)):
            pkgs[key] = str(c.execute(text(_PACKAGE_INSERT), {
                "s": f"stuc2-{TAG}-{run}-{key}", "oe": ANA, "org": org,
                "manifest": _PACKAGE_MANIFEST}).scalar_one())

    async def seed() -> SimpleNamespace:
        visit = await _define(p.org_a, pkgs["a"], "visit", _FIELDS)
        ids = await _create(p.org_a, visit, {k: _twin(v) for k, v in _RECORDS.items()})
        other_pkg = await _define(p.org_a, pkgs["a2"], "visit", _FIELDS)
        await _create(p.org_a, other_pkg, {k: _twin(_RECORDS[k]) for k in ("r1", "r2", "r3")})
        trip = await _define(p.org_a, pkgs["a"], "trip", [
            {"key": "name", "type": "text", "hot": True},
            {"key": "hours", "type": "number", "hot": True}])
        await _create(p.org_a, trip, {"t1": {"name": "Alpha", "hours": 5}})
        tie = await _define(p.org_a, pkgs["a"], "tie", [
            {"key": "hours", "type": "number", "hot": True}])
        tie_rows = {f"t{n}": {"hours": 1 + n % 3} for n in range(30)}
        tie_rows.update({f"e{n}": {} for n in range(5)})
        tie_ids = await _create(p.org_a, tie, tie_rows)
        visit_b = await _define(p.org_b, pkgs["b"], "visit", _FIELDS)
        b_ids = await _create(p.org_b, visit_b, {k: _twin(_RECORDS[k]) for k in ("r1", "r2")})
        big = await _define(p.org_b, pkgs["b"], "big", _BIG_FIELDS)
        async with tenant_session(p.org_b) as db:
            await db.execute(text(_BIG_RECORDS_SQL), {"oid": big.id, "a": ANA, "big": BIG})
            await db.execute(text(_BIG_HOT_SQL), {"oid": big.id, "big": BIG})
        return SimpleNamespace(visit=visit, ids=ids, other_pkg=other_pkg, trip=trip, tie=tie,
                               tie_ids=tie_ids, tie_rows=tie_rows, visit_b=visit_b,
                               b_ids=b_ids, big=big)

    ns = _run(p.app_url, seed)
    with p.admin_engine.begin() as c:
        c.execute(text("ANALYZE studio_records"))
        c.execute(text("ANALYZE studio_record_hot"))
    ns.p, ns.a, ns.b = p, p.org_a, p.org_b
    ns.pkg_a, ns.pkg_a2, ns.pkg_b = pkgs["a"], pkgs["a2"], pkgs["b"]
    ns.label = {v: k for k, v in ns.ids.items()}
    yield ns
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_objects WHERE organization_id IN "
                       "(CAST(:a AS uuid), CAST(:b AS uuid))"), {"a": p.org_a, "b": p.org_b})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": f"stuc2-{TAG}-{run}-%"})


async def _query(org: str, obj: store.StudioObject, **kw: Any) -> store.RecordPage | None:
    async with tenant_session(org) as db:
        return await store.query_records(db, package_id=obj.package_id, object_id=obj.id, **kw, viewer=_VIEWER)


def _labels(world: Any, page: store.RecordPage | None) -> set[str]:
    assert page is not None
    return {world.label[r.id] for r in page.records}


# ── a. Each op of each type, hot and cold ───────────────────────────────────


@pytest.mark.parametrize("kind", sorted(_CASES))
def test_r8_each_op_of_each_type_on_a_hot_and_a_cold_field(world, kind: str) -> None:
    """The hot rows and `data` give the same answer, and each matches the table."""
    key = _KEY_OF[kind]

    async def go() -> list[str]:
        wrong: list[str] = []
        for field in (key, "c_" + key):
            for op, value, want in _CASES[kind]:
                page = await _query(world.a, world.visit, filter=[
                    {"field": field, "op": op, "value": value}], limit=100)
                got = _labels(world, page)
                if got != want or page.total != len(want):
                    wrong.append(f"{field} {op} {value!r:.40}: got {sorted(got)}, "
                                 f"total {page.total}, want {sorted(want)}")
        return wrong

    assert _run(world.p.app_url, go) == []


def test_r8_ne_matches_only_records_that_hold_a_value(world) -> None:
    """Alone, a hot `ne` gives the candidates. After `name` (r6, r7 and r8
    hold a name and no hours), it tests each candidate."""
    async def go() -> tuple[set[str], set[str], set[str]]:
        hot = await _query(world.a, world.visit, filter=[{"field": "hours", "op": "ne", "value": 5}])
        cold = await _query(world.a, world.visit, filter=[{"field": "c_hours", "op": "ne", "value": 5}])
        after = await _query(world.a, world.visit, filter=[
            {"field": "name", "op": "is_empty", "value": False},
            {"field": "hours", "op": "ne", "value": 5}])
        return _labels(world, hot), _labels(world, cold), _labels(world, after)

    assert _run(world.p.app_url, go) == ({"r1", "r3", "r4"},) * 3


def test_r8_lt_and_lte_differ_at_the_boundary(world) -> None:
    async def go() -> list[set[str]]:
        out = []
        for field, op, value in (("hours", "lt", 5), ("hours", "lte", 5),
                                 ("at", "lt", "2026-01-05T00:00:00Z"),
                                 ("at", "lte", "2026-01-05T00:00:00Z")):
            out.append(_labels(world, await _query(world.a, world.visit, filter=[
                {"field": field, "op": op, "value": value}])))
        return out

    assert _run(world.p.app_url, go) == [{"r1"}, {"r1", "r2"}, {"r1"}, {"r1", "r2"}]


# ── b. A long text ──────────────────────────────────────────────────────────


def test_r8_a_long_text_match_is_checked_against_data(world) -> None:
    """r6, r7 and r8 have the same 256 characters in `v_text`. Only `data`
    tells them apart."""
    async def go() -> list[set[str]]:
        out = []
        for op, value in (("eq", L1), ("eq", _PREFIX), ("in", [L2]),
                          ("contains", "tail-one"), ("ne", L2)):
            out.append(_labels(world, await _query(world.a, world.visit, filter=[
                {"field": "name", "op": op, "value": value}])))
        return out

    assert _run(world.p.app_url, go) == [
        {"r6"}, {"r8"}, {"r7"}, {"r6"}, {"r1", "r2", "r3", "r4", "r6", "r8"}]


# ── c. The sort ─────────────────────────────────────────────────────────────


def _pages(world: Any, size: int, desc: bool) -> list[str]:
    async def go() -> list[str]:
        seen: list[str] = []
        offset = 0
        while True:
            page = await _query(world.a, world.tie, sort={
                "field": "hours", "dir": "desc" if desc else "asc"}, limit=size, offset=offset)
            assert page is not None and page.total == 35
            seen += [r.id for r in page.records]
            offset += size
            if offset >= 35:
                return seen

    return _run(world.p.app_url, go)


@pytest.mark.parametrize(("size", "desc"), [(4, False), (7, True)])
def test_r8_a_sort_pages_each_record_once_in_order(world, size: int, desc: bool) -> None:
    """Ties go by the record id, and the 5 records with no value come last,
    in the order of their id. A page of 4 starts the tail after an empty head."""
    hours = {world.tie_ids[k]: v.get("hours") for k, v in world.tie_rows.items()}
    valued = sorted((i for i in hours if hours[i] is not None),
                    key=lambda i: (hours[i], uuid.UUID(i)), reverse=desc)
    empty = sorted((i for i in hours if hours[i] is None), key=uuid.UUID)
    assert _pages(world, size, desc) == valued + empty


def test_r8_a_page_past_the_end_is_empty_and_says_so(world) -> None:
    async def go() -> store.RecordPage | None:
        return await _query(world.a, world.tie, sort={"field": "hours"}, offset=40)

    page = _run(world.p.app_url, go)
    assert page is not None and page.records == () and page.total == 35
    assert page.line == "Nothing at offset=40. There are 35 records, so start below offset=35."


# ── d. Tenancy: package, object and org ─────────────────────────────────────


def test_r8_a_query_names_its_package(world) -> None:
    async def go() -> list[Any]:
        async with tenant_session(world.a) as db:
            return [
                await store.query_records(db, package_id=world.pkg_a2, object_id=world.visit.id, viewer=_VIEWER),
                await store.query_records(db, package_id=world.pkg_a, object_id=world.other_pkg.id, viewer=_VIEWER),
            ]

    assert _run(world.p.app_url, go) == [None, None]


def test_r8_the_built_sql_of_another_package_reads_nothing(world) -> None:
    """The statement itself checks the package, also with a true object id."""
    query = studio_query.parse_query((), None)

    async def go() -> tuple[int, ...]:
        out: list[int] = []
        async with tenant_session(world.a) as db:
            for pid in (world.pkg_a, world.pkg_a2):
                sql, params = store.build_query(query, object_id=world.visit.id, package_id=pid,
                                                limit=100, offset=0)
                rows = (await db.execute(text(sql), params)).all()
                out += [sum(1 for r in rows if r[3] is not None), int(rows[0][0])]
                sql, params = store.build_count((), object_id=world.visit.id, package_id=pid,
                                                cap=100)
                out.append(int((await db.execute(text(sql), params)).scalar_one()))
        return tuple(out)

    assert _run(world.p.app_url, go) == (8, 8, 8, 0, 0, 0)


def test_r8_a_query_reads_its_own_object_only(world) -> None:
    """`trip` and `tie` are in the same package, and `trip` holds an Alpha too."""
    async def go() -> tuple[Any, Any]:
        whole = await _query(world.a, world.visit, limit=100)
        alpha = await _query(world.a, world.visit, filter=[
            {"field": "name", "op": "eq", "value": "Alpha"}])
        return whole, alpha

    whole, alpha = _run(world.p.app_url, go)
    assert {r.object_id for r in whole.records} == {world.visit.id}
    assert _labels(world, whole) == _ALL and whole.total == 8
    assert _labels(world, alpha) == {"r1"} and alpha.total == 1


def test_r8_org_b_reads_nothing_of_org_a(world) -> None:
    async def go() -> tuple[Any, Any]:
        async with tenant_session(world.b) as db:
            theirs = await store.query_records(db, package_id=world.pkg_a, object_id=world.visit.id, viewer=_VIEWER)
            mine = await store.query_records(db, package_id=world.pkg_b,
                                             object_id=world.visit_b.id, filter=[
                {"field": "name", "op": "eq", "value": "Alpha"}], viewer=_VIEWER)
        return theirs, mine

    theirs, mine = _run(world.p.app_url, go)
    assert theirs is None
    assert [r.id for r in mine.records] == [world.b_ids["r1"]] and mine.total == 1


# ── e. hot_or_small ─────────────────────────────────────────────────────────


def test_r8_a_cold_filter_on_more_than_5000_records_is_refused(world) -> None:
    async def go() -> QueryError:
        with pytest.raises(QueryError) as refused:
            await _query(world.b, world.big, filter=[{"field": "cold", "op": "eq", "value": "c5"}])
        return refused.value

    err = _run(world.p.app_url, go)
    assert err.code == "query_not_indexed" and err.field == "cold"
    assert "`cold`" in err.message and "Turn it hot" in err.message


def test_r8_a_hot_filter_that_leaves_5000_or_fewer_lets_a_cold_filter_run(world) -> None:
    """`n` lte 1000 leaves 900 records, and 10 of them hold `cold` = c5."""
    async def go() -> Any:
        return await _query(world.b, world.big, filter=[
            {"field": "n", "op": "lte", "value": 1000},
            {"field": "cold", "op": "eq", "value": "c5"}], limit=100)

    page = _run(world.p.app_url, go)
    assert page.total == 10 and len(page.records) == 10
    assert all(r.data["cold"] == "c5" and r.data["n"] <= 1000 for r in page.records)


def test_r8_the_session_stays_usable_after_a_refusal(world) -> None:
    async def go() -> Any:
        async with tenant_session(world.b) as db:
            with pytest.raises(QueryError):
                await store.query_records(db, package_id=world.pkg_b, object_id=world.big.id,
                                          filter=[{"field": "cold", "op": "eq", "value": "c5"}], viewer=_VIEWER)
            return await store.get_record(db, world.visit_b.id, world.b_ids["r2"],
                                          package_id=world.pkg_b, viewer=_VIEWER)

    rec = _run(world.p.app_url, go)
    assert rec is not None and rec.data["name"] == "beta 50% off_now"


def test_r8_a_big_object_says_at_least_and_stops_at_the_offset_cap(world) -> None:
    async def go() -> tuple[Any, Any]:
        first = await _query(world.b, world.big)
        last = await _query(world.b, world.big, offset=studio_query.MAX_OFFSET, limit=100)
        with pytest.raises(QueryError) as past:
            await _query(world.b, world.big, offset=studio_query.MAX_OFFSET + 1)
        assert past.value.code == "query_too_big"
        return first, last

    first, last = _run(world.p.app_url, go)
    assert first.total is None and first.total_at_least == studio_query.TOTAL_CAP
    assert len(first.records) == studio_query.DEFAULT_LIMIT
    assert first.line == "Showing 1-25. More records exist. Call again with offset=25 for the rest."
    assert len(last.records) == 100
    assert last.line == ("Showing 10001-10100. More records exist. A page starts at "
                         "offset=10000 or before. Narrow the filter to see the rest.")


# ── f. The timeout ──────────────────────────────────────────────────────────


async def _timeout(db: Any) -> str:
    return str((await db.execute(text("SELECT current_setting('statement_timeout')"))).scalar_one())


def test_r8_a_query_past_the_timeout_stops_with_query_timeout(world, monkeypatch) -> None:
    """Another session holds a lock on the hot rows, so the page statement
    waits. The clock stands still, so the store gives the statement its limit
    and Postgres cancels it. The caller's transaction stays usable, and its
    own timeout is back."""
    monkeypatch.setattr(studio_query, "TIMEOUT_MS", LIMIT_MS)
    monkeypatch.setattr(store, "_clock", lambda: 0.0)

    async def go() -> tuple[str, Any, str]:
        async with tenant_session(world.b) as db:
            await db.execute(text("SELECT set_config('statement_timeout', '42s', true)"))
            with held_lock(world.p.admin_engine, "studio_record_hot"), \
                    pytest.raises(QueryError) as stopped:
                await store.query_records(db, package_id=world.pkg_b, object_id=world.big.id,
                                          filter=[{"field": "t", "op": "contains", "value": "zzz"}], viewer=_VIEWER)
            rec = await store.get_record(db, world.visit_b.id, world.b_ids["r1"],
                                         package_id=world.pkg_b, viewer=_VIEWER)
            return stopped.value.code, rec, await _timeout(db)

    code, rec, after = _run(world.p.app_url, go)
    assert code == "query_timeout"
    assert rec is not None and rec.data["name"] == "Alpha"
    assert after == "42s"


def test_r8_a_lost_connection_gives_its_first_error(world) -> None:
    """Postgres ends the session in the middle of a query. The old timeout
    cannot come back then. The caller gets the error of the lost connection,
    and not the one of the restore. The session stays broken until a rollback.
    Mutation: let the restore of ``_time_limit`` raise. Then the first error is
    a ``PendingRollbackError``."""
    async def go() -> tuple[DBAPIError, Exception]:
        async with tenant_session(world.a) as db:
            with pytest.raises(DBAPIError) as lost:
                async with store._time_limit(db, store._clock() + 30) as timed:
                    await timed.execute(text("SELECT pg_terminate_backend(pg_backend_pid())"), {})
            with pytest.raises(PendingRollbackError) as after:
                await db.execute(text("SELECT 1"))
            await db.rollback()
            return lost.value, after.value

    lost, _ = _run(world.p.app_url, go)
    assert lost.connection_invalidated, lost


def test_r8_the_old_timeout_is_back_after_a_query(world) -> None:
    """A success releases the SAVEPOINT, and a LOCAL setting survives that.
    So the store sets the old value back itself."""
    async def go() -> tuple[str, str, str]:
        async with tenant_session(world.a) as db:
            await db.execute(text("SELECT set_config('statement_timeout', '42s', true)"))
            page = await store.query_records(db, package_id=world.pkg_a, object_id=world.visit.id, viewer=_VIEWER)
            assert page is not None and page.total == 8
            set_before = await _timeout(db)
        async with tenant_session(world.a) as db:
            plain = await _timeout(db)
            await store.query_records(db, package_id=world.pkg_a, object_id=world.visit.id, viewer=_VIEWER)
            return set_before, plain, await _timeout(db)

    set_before, plain, plain_after = _run(world.p.app_url, go)
    assert set_before == "42s"
    assert plain_after == plain


# ── g. The plans on 50,000 records ──────────────────────────────────────────


def _nodes(plan: dict[str, Any]) -> list[dict[str, Any]]:
    out = [plan]
    for child in plan.get("Plans", []):
        out += _nodes(child)
    return out


def _explain(world: Any, sql: str, params: dict[str, Any],
             seqscan: bool = True) -> list[dict[str, Any]]:
    async def go() -> Any:
        async with tenant_session(world.b) as db:
            if not seqscan:
                await db.execute(text("SELECT set_config('enable_seqscan', 'off', true)"))
            return (await db.execute(text("EXPLAIN (ANALYZE, FORMAT JSON) " + sql), params)).scalar_one()

    raw = _run(world.p.app_url, go)
    doc = json.loads(raw) if isinstance(raw, str) else raw
    return _nodes(doc[0]["Plan"])


_PAGE = 25


def _plan(world: Any, obj: Any, specs: list[dict[str, Any]], filter: Any = None,
          sort: Any = None, seqscan: bool = True) -> list[dict[str, Any]]:
    """The plan of the one page statement of `build_query`, in org B."""
    fields = [sf.parse_field_spec(f) for f in specs]
    query = studio_query.parse_query(fields, filter, sort)
    sql, params = store.build_query(query, object_id=obj.id, package_id=obj.package_id,
                                    limit=_PAGE, offset=0)
    return _explain(world, sql, params, seqscan=seqscan)


def _page_plan(world: Any, filter: Any = None, sort: Any = None,
               seqscan: bool = True) -> list[dict[str, Any]]:
    return _plan(world, world.big, _BIG_FIELDS, filter, sort, seqscan)


def _count_plan(world: Any, filter: Any, cap: int) -> list[dict[str, Any]]:
    fields = [sf.parse_field_spec(f) for f in _BIG_FIELDS]
    conditions = studio_query.parse_query(fields, filter).conditions
    sql, params = store.build_count(conditions, object_id=world.big.id, package_id=world.pkg_b,
                                    cap=cap)
    return _explain(world, sql, params)


def _sort_inputs(nodes: list[dict[str, Any]]) -> list[int]:
    """The rows that each Sort node took in."""
    return [sum(int(c["Actual Rows"]) * int(c["Actual Loops"]) for c in n.get("Plans", []))
            for n in nodes if n["Node Type"] == "Sort"]


def _records_read(nodes: list[dict[str, Any]]) -> int:
    """The rows that the scans of `studio_records` examined."""
    return sum((int(n["Actual Rows"]) + int(n.get("Rows Removed by Filter", 0))) * int(n["Actual Loops"])
               for n in nodes if n.get("Relation Name") == "studio_records"
               or str(n.get("Index Name", "")).startswith("studio_records_"))


def _hot_scans(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [n for n in nodes if n.get("Relation Name") == "studio_record_hot"
            or str(n.get("Index Name", "")).startswith("studio_record_hot_")]


def _rows_read(nodes: list[dict[str, Any]]) -> int:
    """The rows that the scans of `studio_record_hot` examined: the rows they
    gave and the rows that a filter removed. A Bitmap Index Scan feeds its
    heap scan, so only the heap scan counts."""
    return sum((int(n["Actual Rows"]) + int(n.get("Rows Removed by Filter", 0))
                + int(n.get("Rows Removed by Index Recheck", 0))) * int(n["Actual Loops"])
               for n in _hot_scans(nodes) if n["Node Type"] != "Bitmap Index Scan")


def _no_seq_scan(nodes: list[dict[str, Any]]) -> None:
    seq = [n["Relation Name"] for n in nodes
           if n["Node Type"] == "Seq Scan" and n.get("Relation Name") in _TABLES]
    assert seq == [], seq


def _uses(nodes: list[dict[str, Any]], index: str, column: str | None = None) -> bool:
    return any(n["Node Type"] in ("Index Scan", "Index Only Scan", "Bitmap Index Scan")
               and n.get("Index Name") == index
               and (column is None or column in str(n.get("Index Cond", "")))
               for n in nodes)


@pytest.mark.parametrize(("key", "index", "desc"), [
    ("n", "studio_record_hot_num_idx", False),
    ("t", "studio_record_hot_text_idx", False),
    ("d", "studio_record_hot_ts_idx", True),
])
def test_r8_a_hot_sort_reads_its_index_in_order_and_sorts_only_the_page(
        world, key: str, index: str, desc: bool) -> None:
    """The head reads the hot index in order (an Incremental Sort sorts the
    ties by id). A Sort node takes at most the head and the tail of one page,
    never the object. The total of the same statement reads the records index.

    ⚠️ The plan is read with `enable_seqscan` off (task 6088). The count of the
    head takes 25 rows in no order, and here each key holds a quarter of the
    hot table. So a Seq Scan that stops at 25 costs almost the same as the
    index, and the random sample of ANALYZE chose it about once in 360 plans.
    In production the object is a small share of the table. A statement that
    defeats the index still fails here: it keeps its Seq Scan, or it reads more
    than 1,000 rows."""
    nodes = _page_plan(world, sort={"field": key, "dir": "desc" if desc else "asc"},
                       seqscan=False)
    assert _uses(nodes, index), [n["Node Type"] for n in nodes]
    _no_seq_scan(nodes)
    assert all(rows <= 2 * _PAGE for rows in _sort_inputs(nodes)), _sort_inputs(nodes)
    assert _rows_read(nodes) < 1_000


def test_r8_a_one_percent_time_filter_reads_a_small_share(world) -> None:
    """One day holds 480 of the 50,000 records. `timestamptz` comparisons are
    LEAKPROOF, so the bound is an index condition for the app role."""
    nodes = _page_plan(world, filter=[{"field": "d", "op": "eq", "value": "2026-01-05"}])
    assert _uses(nodes, "studio_record_hot_ts_idx", "v_ts")
    _no_seq_scan(nodes)
    assert _rows_read(nodes) <= 2_500


def test_r8_a_text_eq_reads_the_text_index(world) -> None:
    nodes = _page_plan(world, filter=[{"field": "t", "op": "eq", "value": "name 000123"}])
    assert _uses(nodes, "studio_record_hot_text_idx", "v_text")
    _no_seq_scan(nodes)
    assert _rows_read(nodes) <= 10


@pytest.mark.parametrize(("key", "op", "value"), [
    ("n", "lte", 500),
    ("b", "eq", True),
])
def test_r8_a_number_or_checkbox_filter_is_bounded_to_its_field(world, key: str, op: str,
                                                                 value: Any) -> None:
    """With the flag OFF, the known gap. No `numeric` comparison is LEAKPROOF,
    and `v_bool` has no index. So the app role reads the hot rows of the one
    field, through the field prefix of a hot index, and no more. The page and
    its total read them in one statement, so the bound is twice the field."""
    nodes = _page_plan(world, filter=[{"field": key, "op": op, "value": value}])
    _no_seq_scan(nodes)
    scans = _hot_scans(nodes)
    assert scans and all("field_key" in str(n.get("Index Cond", "")) for n in scans
                         if n["Node Type"] != "Bitmap Heap Scan"), scans
    assert _rows_read(nodes) <= 2 * BIG
    assert _records_read(nodes) <= _PAGE


@pytest.fixture(autouse=True)
def _c2c_scratch_objects(request):
    """The C2c tests define small objects with a hot field. An org holds at
    most ``MAX_HOT_PER_ORG`` hot fields, so each such test drops its objects at the end."""
    yield
    if not request.node.name.startswith("test_r8_c2c") or "world" not in request.fixturenames:
        return
    world = request.getfixturevalue("world")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_objects WHERE name IN ('edge', 'legacy', 'tiny', 'fill') "
                       "AND organization_id IN (CAST(:a AS uuid), CAST(:b AS uuid))"),
                  {"a": world.a, "b": world.b})


@pytest.mark.parametrize(("op", "value", "bound"), [
    ("lte", 500, 2 * 500),
    ("eq", 123, 2 * 2),
    ("in", [5, 6, 7], 2 * 3),
    ("gte", 49_990, 2 * 11),
])
def test_r8_c2c_a_number_filter_reads_the_float8_index_when_the_flag_is_on(
        world, monkeypatch, op: str, value: Any, bound: int) -> None:
    """C2c. With the flag ON, `v_num_f8` takes the index condition as the app
    role, because the float8 comparisons are LEAKPROOF. `lte 500` reads at
    most 1,000 hot rows (twice the 500 values, for the page and its total, and
    450 rows hold a number), not the 45,000 of the
    field. The exact `v_num` test stays as a filter."""
    monkeypatch.setattr(store, "_f8_on", lambda: True)
    nodes = _page_plan(world, filter=[{"field": "n", "op": op, "value": value}])
    _no_seq_scan(nodes)
    assert _uses(nodes, "studio_record_hot_num_f8_idx", "v_num_f8"), \
        [(n["Node Type"], n.get("Index Name")) for n in nodes]
    assert _rows_read(nodes) <= max(bound, 2 * 500)
    assert _records_read(nodes) <= _PAGE


def test_r8_c2c_the_count_reads_the_float8_index_too(world, monkeypatch) -> None:
    monkeypatch.setattr(store, "_f8_on", lambda: True)
    nodes = _count_plan(world, [{"field": "n", "op": "lte", "value": 500}], studio_query.TOTAL_CAP)
    _no_seq_scan(nodes)
    assert _uses(nodes, "studio_record_hot_num_f8_idx", "v_num_f8")
    assert _rows_read(nodes) <= 500


_EDGE_VALUES: list[Any] = [0, -1, 1, 0.0001, 0.1, 0.3, 0.30000000000000004, 500,
                           999999999999999, 999999999999999.9]
#: Exact numerics that one float8 holds for two values. They are written with
#: SQL, because a JSON number would be rounded to a float first.
_COLLIDING = ["0.1000000000000000001", "0.0999999999999999999", "0.3000000000000000001"]
_EDGE_QUERY_VALUES: list[Any] = [0, -1, 1, 0.0001, 0.1, 0.3, 0.30000000000000004, 500,
                                 999999999999999, 999999999999999.9]


def _edge_filters() -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = []
    for v in _EDGE_QUERY_VALUES:
        for op in ("eq", "ne", "lt", "lte", "gt", "gte"):
            out.append([{"field": "x", "op": op, "value": v}])
        out.append([{"field": "x", "op": "gte", "value": v}, {"field": "x", "op": "lte", "value": v}])
    out.append([{"field": "x", "op": "in", "value": [0.1, 0.3, 1]}])
    out.append([{"field": "x", "op": "in", "value": [0, 999999999999999, 999999999999999.9]}])
    out.append([{"field": "x", "op": "gte", "value": 0.0001}, {"field": "x", "op": "lte", "value": 0.3}])
    out.append([{"field": "x", "op": "gt", "value": -1}, {"field": "x", "op": "lt", "value": 1}])
    return out


def _holds(op: str, stored: Decimal, value: Any) -> bool:
    bound = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    return {"eq": stored == bound, "ne": stored != bound, "lt": stored < bound,
            "lte": stored <= bound, "gt": stored > bound, "gte": stored >= bound}[op]


def test_r8_c2c_the_flag_off_and_on_give_the_same_records(world, monkeypatch) -> None:
    """C2c. Each op, on edge values and on numerics that one float8 holds for
    two values, gives the same records with the float8 test off and on, and
    the records that Python finds on the stored numerics."""
    async def seed() -> tuple[store.StudioObject, dict[str, Decimal]]:
        obj = await _define(world.a, world.pkg_a, "edge", [{"key": "x", "type": "number", "hot": True}])
        rows: dict[str, dict[str, Any]] = {f"v{i}": {"x": v} for i, v in enumerate(_EDGE_VALUES)}
        rows.update({f"c{i}": {"x": 1} for i in range(len(_COLLIDING))})
        rows["none"] = {}
        ids = await _create(world.a, obj, rows)
        async with tenant_session(world.a) as db:
            for i, v in enumerate(_COLLIDING):
                await db.execute(text(
                    "UPDATE studio_record_hot SET v_num = CAST(:v AS numeric) "
                    "WHERE record_id = CAST(:r AS uuid) AND field_key = 'x'"), {"v": v, "r": ids[f"c{i}"]})
            got = (await db.execute(text(
                "SELECT record_id, v_num, v_num_f8 FROM studio_record_hot "
                "WHERE object_id = CAST(:o AS uuid) AND field_key = 'x'"), {"o": obj.id})).all()
        # The trigger filled the float8 copy of each row, also after the UPDATE.
        assert got and all(r[2] is not None and r[2] == float(r[1]) for r in got)
        return obj, {str(r[0]): r[1] for r in got}

    async def ids_of(obj: store.StudioObject, flt: list[dict[str, Any]]) -> set[str]:
        page = await _query(world.a, obj, filter=flt, limit=100)
        assert page is not None
        return {r.id for r in page.records}

    async def go() -> list[str]:
        obj, stored = await seed()
        wrong: list[str] = []
        proper_subset = False
        for flt in _edge_filters():
            monkeypatch.setattr(store, "_f8_on", lambda: False)
            off = await ids_of(obj, flt)
            monkeypatch.setattr(store, "_f8_on", lambda: True)
            on = await ids_of(obj, flt)
            want = {rid for rid, v in stored.items() if all(
                (c["value"] is not None) and (
                    any(_holds("eq", v, x) for x in c["value"]) if c["op"] == "in"
                    else _holds(c["op"], v, c["value"])) for c in flt)}
            if off != on or on != want:
                wrong.append(f"{flt}: off={len(off)} on={len(on)} want={len(want)}")
            proper_subset = proper_subset or 0 < len(on) < len(stored)
        assert proper_subset
        return wrong

    assert _run(world.p.app_url, go) == []


def _backfill_script() -> Any:
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "backfill_studio_num_f8",
        Path(__file__).resolve().parents[2] / "scripts" / "backfill_studio_num_f8.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def test_r8_c2c_the_flag_waits_for_the_copy_and_a_pre_432_row_is_never_dropped(
        world, monkeypatch) -> None:
    """P2b. A row from before migration 433 has a NULL copy, and a float8 test
    would drop it. So the store honours the flag for an org only when no row
    lacks its copy. Before the backfill the query uses the exact SQL and
    returns the row. After it, the float8 SQL returns the same records. A
    value beyond float8 range takes the infinity of its sign (the trigger does
    not raise), so the float8 test keeps it too."""
    from acb_common.studio_flags import num_f8_org  # noqa: F401  (the name the store holds)

    monkeypatch.setattr(store, "num_f8_org", lambda: world.a)
    script = _backfill_script()
    seen: list[bool] = []
    real = store._q_num_f8

    def spy(*a: Any, **k: Any) -> str:
        seen.append(True)
        return real(*a, **k)

    monkeypatch.setattr(store, "_q_num_f8", spy)

    async def seed() -> tuple[store.StudioObject, dict[str, str]]:
        obj = await _define(world.a, world.pkg_a, "legacy", [{"key": "x", "type": "number", "hot": True}])
        ids = await _create(world.a, obj, {"old": {"x": 5}, "new": {"x": 6}, "big": {"x": 7}, "lo": {"x": 2}})
        async with tenant_session(world.a) as db:
            # A column list without v_num: the trigger does not fire. This is a pre-433 row.
            await db.execute(text("UPDATE studio_record_hot SET v_num_f8 = NULL "
                                  "WHERE record_id = CAST(:r AS uuid)"), {"r": ids["old"]})
            # Beyond float8 range: the trigger must not raise.
            await db.execute(text("UPDATE studio_record_hot SET v_num = CAST('1e400' AS numeric) "
                                  "WHERE record_id = CAST(:r AS uuid)"), {"r": ids["big"]})
            got = dict((await db.execute(text(
                "SELECT record_id::text, v_num_f8 FROM studio_record_hot "
                "WHERE object_id = CAST(:o AS uuid)"), {"o": obj.id})).all())
        assert got[ids["old"]] is None and got[ids["big"]] == float("inf")
        assert got[ids["new"]] == 6.0 and got[ids["lo"]] == 2.0
        return obj, ids

    async def read(obj: store.StudioObject, label: dict[str, str]) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for op, v in (("lte", 5), ("lt", 6), ("gte", 6), ("gt", 5), ("eq", 5), ("in", [5, 7])):
            page = await _query(world.a, obj, filter=[{"field": "x", "op": op, "value": v}], limit=50)
            assert page is not None
            out[op] = {label[r.id] for r in page.records}
        return out

    async def go() -> tuple[dict[str, set[str]], dict[str, set[str]], bool, bool]:
        obj, ids = await seed()
        label = {v: k for k, v in ids.items()}
        store._F8_READY.clear()
        before = await read(obj, label)            # not ready: the exact SQL
        used_before = bool(seen)
        await script._fill(world.a, 100, 0)
        store._F8_READY.clear()
        after = await read(obj, label)             # ready: the float8 SQL
        return before, after, used_before, bool(seen)

    before, after, used_before, used_after = _run(world.p.app_url, go)
    assert not used_before and used_after
    assert before == after
    assert before["lte"] == {"old", "lo"} and before["gte"] == {"new", "big"}
    assert before["eq"] == {"old"} and before["in"] == {"old"}
    store._F8_READY.clear()


def test_r8_c2c_a_slow_guard_stays_inside_the_deadline_and_fails_closed(
        world, monkeypatch) -> None:
    """P2. The guard gets at most its cap of the call's budget. A guard that
    sleeps longer than the cap times out, is cached as not ready, and the
    call returns the records of the exact SQL inside its one deadline.

    An event, not a budget: a spy reads the time that is left when the guard
    statement starts. That time is the ``statement_timeout`` of the guard.
    Mutation: drop the cap, and the guard gets the whole deadline, the sleep
    ends and the cache reads ready. Drop the cache, and the second call runs
    the guard again."""
    monkeypatch.setattr(store, "num_f8_org", lambda: world.a)
    monkeypatch.setattr(store, "_F8_GUARD_CAP_S", 0.2)
    monkeypatch.setattr(store, "_F8_READY_SQL", (
        "SELECT current_setting('app.tenant_id', true), "
        "(SELECT count(*) FROM (SELECT pg_sleep(3)) s) >= 0"))
    store._F8_READY.clear()
    guards: list[float] = []
    real_execute = store._Timed.execute

    async def spy(self: Any, stmt: Any, params: dict[str, Any]) -> Any:
        if str(stmt) == store._F8_READY_SQL:
            guards.append(self._deadline - store._clock())
        return await real_execute(self, stmt, params)

    monkeypatch.setattr(store._Timed, "execute", spy)

    async def go() -> set[str]:
        page = await _query(world.a, world.visit, filter=[
            {"field": "hours", "op": "lte", "value": 5}], limit=100)
        again = await _query(world.a, world.visit, filter=[
            {"field": "hours", "op": "lte", "value": 5}], limit=100)
        assert _labels(world, again) == _labels(world, page)
        return _labels(world, page)

    labels = _run(world.p.app_url, go)
    assert len(guards) == 1, "the second call pays no guard"
    assert guards[0] <= 0.2, "the guard got more than its cap"
    assert labels == {"r1", "r2"}
    ready, _ = store._F8_READY[world.a]
    assert ready is False
    store._F8_READY.clear()


def test_r8_c2c_the_guard_caches_only_for_the_org_it_counted(world, monkeypatch) -> None:
    """P3. The cache key is the org of the tenant seam, and the guard counts the
    org of the session GUC. When the two differ, nothing is cached and the
    query uses the exact SQL."""
    monkeypatch.setattr(store, "num_f8_org", lambda: world.b)  # the session is org A
    store._F8_READY.clear()

    async def go() -> set[str]:
        page = await _query(world.a, world.visit, filter=[
            {"field": "hours", "op": "lte", "value": 5}], limit=100)
        return _labels(world, page)

    assert _run(world.p.app_url, go) == {"r1", "r2"}
    assert store._F8_READY == {}
    monkeypatch.setattr(store, "num_f8_org", lambda: world.a)  # now they agree
    assert _run(world.p.app_url, go) == {"r1", "r2"}
    assert store._F8_READY[world.a][0] is True
    store._F8_READY.clear()


def test_r8_c2c_a_value_below_float8_range_does_not_raise(world) -> None:
    """P3. The cast of 1e-330 raises in float8. The trigger and the backfill
    take 0.0, and the clamp is monotone (direct SQL only)."""
    async def go() -> list[tuple[Any, ...]]:
        obj = await _define(world.a, world.pkg_a, "tiny", [{"key": "x", "type": "number", "hot": True}])
        ids = await _create(world.a, obj, {"a": {"x": 1}, "b": {"x": 2}})
        async with tenant_session(world.a) as db:
            for rid, v in ((ids["a"], "1e-330"), (ids["b"], "-1e-330")):
                await db.execute(text("UPDATE studio_record_hot SET v_num = CAST(:v AS numeric) "
                                      "WHERE record_id = CAST(:r AS uuid)"), {"v": v, "r": rid})
            got = [tuple(r) for r in (await db.execute(text(
                "SELECT v_num_f8 FROM studio_record_hot WHERE object_id = CAST(:o AS uuid)"),
                {"o": obj.id})).all()]
            # The backfill CASE on the same values, after the copy is cleared.
            await db.execute(text("UPDATE studio_record_hot SET v_num_f8 = NULL "
                                  "WHERE object_id = CAST(:o AS uuid)"), {"o": obj.id})
            await store.fill_num_f8_batch(db, store.NUM_F8_START, 1000)
            again = [tuple(r) for r in (await db.execute(text(
                "SELECT v_num_f8 FROM studio_record_hot WHERE object_id = CAST(:o AS uuid)"),
                {"o": obj.id})).all()]
        return got + again

    assert all(r == (0.0,) for r in _run(world.p.app_url, go))


def test_r8_c2c_the_trigger_and_the_backfill_fill_the_float8_copy(world) -> None:
    """The backfill fills a row with no copy, reports 0 remaining, and fills
    no row of another org. A second run fills nothing."""
    # The admin engine is sync, and it skips FORCE RLS, so it can null the copies.
    obj_other: dict[str, Any] = {}

    async def seed() -> None:
        obj_other["obj"] = await _define(world.a, world.pkg_a, "fill",
                                         [{"key": "x", "type": "number", "hot": True}])
        await _create(world.a, obj_other["obj"], {f"r{i}": {"x": i} for i in range(7)})
        other = await _define(world.b, world.pkg_b, "fill", [{"key": "x", "type": "number", "hot": True}])
        await _create(world.b, other, {"o": {"x": 9}})
        obj_other["other"] = other

    _run(world.p.app_url, seed)
    oid, bid = obj_other["obj"].id, obj_other["other"].id
    with world.p.admin_engine.begin() as c:
        # A column list that skips v_num: the trigger does not fire.
        c.execute(text("UPDATE studio_record_hot SET v_num_f8 = NULL WHERE object_id IN "
                       "(CAST(:a AS uuid), CAST(:b AS uuid))"), {"a": oid, "b": bid})

    script = _backfill_script()
    first = _run(world.p.app_url, lambda: script._fill(world.a, 3, 0))
    second = _run(world.p.app_url, lambda: script._fill(world.a, 3, 0))
    with world.p.admin_engine.begin() as c:
        mine = c.execute(text("SELECT count(*) FROM studio_record_hot WHERE object_id = "
                              "CAST(:o AS uuid) AND v_num_f8 IS NULL"), {"o": oid}).scalar_one()
        theirs = c.execute(text("SELECT count(*) FROM studio_record_hot WHERE object_id = "
                                "CAST(:o AS uuid) AND v_num_f8 IS NULL"), {"o": bid}).scalar_one()
    assert first["remaining"] == 0 and first["filled"] >= 7 and first["batches"] >= 3
    assert second == {"batches": 0, "filled": 0, "remaining": 0}
    assert mine == 0 and theirs == 1


@pytest.mark.parametrize(("filter", "cap"), [
    ([{"field": "n", "op": "lte", "value": 500}], studio_query.TOTAL_CAP),
    ([{"field": "b", "op": "eq", "value": True}], studio_query.TOTAL_CAP),
    ([{"field": "d", "op": "eq", "value": "2026-01-05"}], studio_query.TOTAL_CAP),
    ([], studio_query.TOTAL_CAP),
    ([{"field": "n", "op": "lte", "value": 1000}], studio_query.SMALL_OBJECT + 1),
])
def test_r8_a_count_reads_the_candidates_of_the_page_and_no_table_scan(world, filter: Any,
                                                                       cap: int) -> None:
    """F3. `build_count` reads the candidates as the page does: the hot rows
    of one condition, or the records index. It never scans a table."""
    nodes = _count_plan(world, filter, cap)
    _no_seq_scan(nodes)
    if filter:
        assert _records_read(nodes) == 0
    else:
        assert _records_read(nodes) <= cap + 1
    if filter and filter[0]["field"] == "d":
        assert _uses(nodes, "studio_record_hot_ts_idx", "v_ts") and _rows_read(nodes) <= 500


@pytest.mark.parametrize("sort", [None, {"field": "t", "dir": "desc"}])
def test_r8_a_cold_filter_after_a_hot_filter_reads_at_most_5000_records(world, sort: Any) -> None:
    """F2. The candidates come from the hot rows of `n` (900 records). Each
    is read by its key, and only then does `cold` read `data`. No scan of
    `studio_records` reads the object."""
    filter = [{"field": "n", "op": "lte", "value": 1000},
              {"field": "cold", "op": "eq", "value": "c5"}]
    nodes = _page_plan(world, filter=filter, sort=sort)
    _no_seq_scan(nodes)
    assert _records_read(nodes) <= studio_query.SMALL_OBJECT + _PAGE
    assert all(rows <= studio_query.SMALL_OBJECT for rows in _sort_inputs(nodes))
    probe = _count_plan(world, filter[:1], studio_query.SMALL_OBJECT + 1)
    _no_seq_scan(probe)
    assert _records_read(probe) == 0


def test_r8_the_guard_stops_m_before_it_reads_data(world) -> None:
    """Round 2. `g` counts 5,001 candidates on the records index. So the
    One-Time Filter of `m` is false, and no scan under it runs. The plan of
    `m` may hold a Seq Scan, because `m` has no LIMIT, but it runs 0 times."""
    nodes = _page_plan(world, filter=[{"field": "cold", "op": "eq", "value": "c5"}])
    ran = [n for n in nodes if n["Node Type"] == "Seq Scan" and int(n["Actual Loops"]) > 0
           and n.get("Relation Name") in _TABLES]
    assert ran == []
    assert _uses(nodes, "studio_records_object_id_key")
    assert _records_read(nodes) <= studio_query.SMALL_OBJECT + 1


def test_r8_a_cold_filter_with_no_hot_filter_reads_the_records_index(world) -> None:
    """F2. With no hot filter, the candidates are the records of the small
    object, read by the records index."""
    nodes = _plan(world, world.visit_b, _FIELDS, filter=[
        {"field": "c_name", "op": "eq", "value": "Alpha"}])
    _no_seq_scan(nodes)
    assert _records_read(nodes) <= 10


# ── h. One snapshot for a page (F1) ─────────────────────────────────────────


class _Spy:
    """A session that keeps the SQL and the timeout of each statement. It runs
    `after()` once, after the first statement that holds *marker*, or before
    it with *before*."""

    def __init__(self, db: Any, after: Callable[[], Any] | None = None,
                 marker: str = "LIMIT :lim", before: bool = False) -> None:
        self._db, self._after = db, after
        self._marker, self._before = marker, before
        self.fired = False
        self.statements: list[str] = []
        self.timeouts: list[str] = []

    def begin_nested(self) -> Any:
        return self._db.begin_nested()

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        sql = str(stmt)
        if "set_config('statement_timeout'" in sql:
            self.timeouts.append(params["ms"])
        else:
            self.statements.append(sql)
        due = self._after is not None and not self.fired and self._marker in sql
        if due and self._before:
            self.fired = True
            await self._after()
        out = await self._db.execute(stmt, params)
        if due and not self._before:
            self.fired = True
            await self._after()
        return out


def test_r8_a_write_between_two_reads_never_puts_a_record_twice(world) -> None:
    """a (v=1), b (v=2) and c (no value), sorted by v. A second session clears
    b's value and commits right after the first statement of the page. Two
    statements gave a, b, b, c. One statement gives each record once."""
    async def go() -> tuple[bool, dict[str, str], Any]:
        race = await _define(world.a, world.pkg_a, "race", [{"key": "v", "type": "number", "hot": True}])
        ids = await _create(world.a, race, {"a": {"v": 1}, "b": {"v": 2}, "c": {}})

        async def clear_b() -> None:
            async with tenant_session(world.a) as other:
                assert await store.update_record(other, ANA, race.id, ids["b"], {"v": None},
                                                 package_id=race.package_id, viewer=_VIEWER)

        async with tenant_session(world.a) as db:
            spy = _Spy(db, clear_b)
            page = await store.query_records(spy, package_id=race.package_id, object_id=race.id,
                                             sort={"field": "v"}, limit=10, viewer=_VIEWER)
        return spy.fired, ids, page

    fired, ids, page = _run(world.p.app_url, go)
    got = [r.id for r in page.records]
    assert fired
    assert len(got) == len(set(got)), got
    assert page.total is not None and len(got) <= page.total
    assert got == [ids["a"], ids["b"], ids["c"]]


# ── i. One deadline for a call (F5) ─────────────────────────────────────────


def _ticks(monkeypatch: Any, *values: float) -> None:
    """The clock gives *values*, one for each read, then the last again."""
    seq = list(values)
    monkeypatch.setattr(store, "_clock", lambda: seq.pop(0) if len(seq) > 1 else seq[0])


_COLD_B = [{"field": "c_name", "op": "eq", "value": "Alpha"}]


def test_r8_a_slow_statement_leaves_less_time_for_the_next(world, monkeypatch) -> None:
    """The call starts at 100 s, so its deadline is 105 s. The reads of the
    object and of its fields run at 100 s and each gets 5,000 ms. The page
    runs at 103 s and gets 2,000 ms."""
    _ticks(monkeypatch, 100.0, 100.0, 100.0, 103.0)

    async def go() -> tuple[list[str], Any]:
        async with tenant_session(world.b) as db:
            spy = _Spy(db)
            page = await store.query_records(spy, package_id=world.pkg_b,
                                             object_id=world.visit_b.id, filter=_COLD_B, viewer=_VIEWER)
        return spy.timeouts, page

    timeouts, page = _run(world.p.app_url, go)
    assert timeouts[:3] == ["5000", "5000", "2000"]
    assert page.total == 1


def test_r8_a_call_with_no_time_left_runs_no_more_statements(world, monkeypatch) -> None:
    """At 106 s the deadline has passed, so the page statement never runs.
    The call gives `query_timeout`, and the session stays usable."""
    _ticks(monkeypatch, 100.0, 100.0, 100.0, 106.0)

    async def go() -> tuple[str, list[str], Any]:
        async with tenant_session(world.b) as db:
            spy = _Spy(db)
            with pytest.raises(QueryError) as stopped:
                await store.query_records(spy, package_id=world.pkg_b,
                                          object_id=world.visit_b.id, filter=_COLD_B, viewer=_VIEWER)
            rec = await store.get_record(db, world.visit_b.id, world.b_ids["r1"],
                                         package_id=world.pkg_b, viewer=_VIEWER)
        return stopped.value.code, spy.statements, rec

    code, statements, rec = _run(world.p.app_url, go)
    assert code == "query_timeout"
    assert not any("SELECT t.n" in sql for sql in statements)
    assert rec is not None


# ── j. A checkbox has two states (round 2) ──────────────────────────────────


_NOT_TICKED = {"unticked", "blank1", "blank2"}
_BOX_WANT: dict[tuple[str, bool], set[str]] = {
    ("eq", True): {"ticked"},
    ("eq", False): _NOT_TICKED,
    ("ne", True): _NOT_TICKED,
    ("ne", False): {"ticked"},
    ("is_empty", True): {"blank1", "blank2"},
    ("is_empty", False): {"ticked", "unticked"},
}


def test_r8_a_checkbox_has_two_states(world) -> None:
    """A form that does not send an unticked box writes no value. So `eq false`
    and `ne true` match that record too, and `is_empty` matches it alone. Each
    op gives the same records on the hot field and on its cold twin."""
    async def go() -> dict[tuple[str, str, bool], tuple[set[str], int]]:
        box = await _define(world.a, world.pkg_a, "box", [
            {"key": "paid", "type": "checkbox", "hot": True},
            {"key": "c_paid", "type": "checkbox"}])
        ids = await _create(world.a, box, {
            "ticked": {"paid": True, "c_paid": True},
            "unticked": {"paid": False, "c_paid": False},
            "blank1": {}, "blank2": {}})
        label = {v: k for k, v in ids.items()}
        out = {}
        for field in ("paid", "c_paid"):
            for op, value in _BOX_WANT:
                page = await _query(world.a, box, filter=[{"field": field, "op": op, "value": value}])
                out[(field, op, value)] = ({label[r.id] for r in page.records}, page.total)
        async with tenant_session(world.a) as db:
            assert await store.drop_object(db, box.id)
        return out

    got = _run(world.p.app_url, go)
    for field in ("paid", "c_paid"):
        for (op, value), labels in _BOX_WANT.items():
            assert got[(field, op, value)] == (labels, len(labels)), (field, op, value)


# ── k. A field that turns cold during a call (round 2) ──────────────────────


def test_r8_a_field_that_turns_cold_during_a_query_gives_the_right_page(world) -> None:
    """The store reads `status` as hot. A second session turns it cold and
    commits, and its hot rows go. The page statement sees that, so the store
    reads the fields again and answers from `data`."""
    async def go() -> tuple[bool, Any]:
        obj = await _define(world.a, world.pkg_a, "cooling", [
            {"key": "status", "type": "text", "hot": True}])
        await _create(world.a, obj, {"a": {"status": "open"}, "b": {"status": "open"},
                                     "c": {"status": "open"}, "d": {"status": "done"}})

        async def unhot() -> None:
            async with tenant_session(world.a) as other:
                assert await store.set_field_hot(other, obj.id, "status", False)

        async with tenant_session(world.a) as db:
            spy = _Spy(db, unhot, marker="FROM studio_object_fields")
            page = await store.query_records(spy, package_id=obj.package_id, object_id=obj.id,
                                             filter=[{"field": "status", "op": "eq", "value": "open"}], viewer=_VIEWER)
        async with tenant_session(world.a) as db:
            assert await store.drop_object(db, obj.id)
        return spy.fired, page

    fired, page = _run(world.p.app_url, go)
    assert fired
    assert page.total == 3 and len(page.records) == 3


def test_r8_a_sort_field_that_turns_cold_during_a_query_is_refused(world) -> None:
    """Only the sort reads `rank`. A second session turns it cold and commits,
    and its hot rows go, so each record would fall to the tail in id order and
    the page would lose its order with no error. The page statement sees that,
    so the store reads the fields again and refuses the sort."""
    async def go() -> tuple[bool, QueryError]:
        obj = await _define(world.a, world.pkg_a, "cooling_sort", [
            {"key": "rank", "type": "number", "hot": True}])
        await _create(world.a, obj, {"a": {"rank": 3}, "b": {"rank": 1}, "c": {"rank": 2}})

        async def unhot() -> None:
            async with tenant_session(world.a) as other:
                assert await store.set_field_hot(other, obj.id, "rank", False)

        async with tenant_session(world.a) as db:
            spy = _Spy(db, unhot, marker="FROM studio_object_fields")
            with pytest.raises(QueryError) as stopped:
                await store.query_records(spy, package_id=obj.package_id, object_id=obj.id,
                                          sort={"field": "rank"}, viewer=_VIEWER)
        async with tenant_session(world.a) as db:
            assert await store.drop_object(db, obj.id)
        return spy.fired, stopped.value

    fired, err = _run(world.p.app_url, go)
    assert fired
    assert err.code == "query_not_indexed" and err.field == "rank"


def test_r8_a_field_that_keeps_changing_stops_with_a_clear_error(world, monkeypatch) -> None:
    """The store believes that `cold` is hot on each read, and the statement
    says it is not. The store tries twice, then stops."""
    reads: list[str] = []
    real = store._fields

    async def stale(db: Any, oid: str) -> list[Any]:
        reads.append(oid)
        return [replace(f, hot=True) if f.key == "cold" else f for f in await real(db, oid)]

    monkeypatch.setattr(store, "_fields", stale)

    async def go() -> QueryError:
        with pytest.raises(QueryError) as stopped:
            await _query(world.b, world.big, filter=[{"field": "cold", "op": "eq", "value": "c5"}])
        return stopped.value

    err = _run(world.p.app_url, go)
    assert err.code == "query_timeout" and len(reads) == 2
    assert err.message == "The fields of this object changed during the query. Try again."


# ── l. One snapshot for the guard (round 2) ─────────────────────────────────

_CROWD_SQL = (
    "INSERT INTO studio_records (object_id, id, data, created_by, updated_by) "
    "SELECT CAST(:oid AS uuid), CAST(md5(CAST(:oid AS text) || '-' || g) AS uuid), "
    "jsonb_build_object('cold', 'c' || (g % 100)), :a, :a FROM generate_series(CAST(:lo AS int), CAST(:hi AS int)) g"
)


def test_r8_a_bulk_insert_during_a_query_cannot_pass_the_guard(world) -> None:
    """The object holds 5,000 records, so a cold filter runs. A second session
    adds 10 records right before the page statement. The guard counts in that
    statement, so it sees 5,010 and refuses."""
    small = studio_query.SMALL_OBJECT
    filter = [{"field": "cold", "op": "eq", "value": "c5"}]

    async def go() -> tuple[Any, bool, QueryError]:
        crowd = await _define(world.a, world.pkg_a, "crowd", [{"key": "cold", "type": "text"}])
        async with tenant_session(world.a) as db:
            await db.execute(text(_CROWD_SQL), {"oid": crowd.id, "a": ANA, "lo": 1, "hi": small})
        page = await _query(world.a, crowd, filter=filter)

        async def insert() -> None:
            async with tenant_session(world.a) as other:
                await other.execute(text(_CROWD_SQL), {"oid": crowd.id, "a": ANA, "lo": small + 1,
                                                       "hi": small + 10})

        async with tenant_session(world.a) as db:
            spy = _Spy(db, insert, marker="SELECT t.n", before=True)
            with pytest.raises(QueryError) as refused:
                await store.query_records(spy, package_id=crowd.package_id, object_id=crowd.id,
                                          filter=filter, viewer=_VIEWER)
        async with tenant_session(world.a) as db:
            assert await store.drop_object(db, crowd.id)
        return page, spy.fired, refused.value

    page, fired, err = _run(world.p.app_url, go)
    assert page.total == 50
    assert fired and err.code == "query_not_indexed" and err.field == "cold"


# ── m. The aggregate (C2b) ──────────────────────────────────────────────────

_HOURS = [{"op": "count"}, {"op": "sum", "field": "hours"}, {"op": "average", "field": "hours"}]
D = Decimal


async def _agg(org: str, obj: store.StudioObject, **kw: Any) -> store.AggregateResult | None:
    async with tenant_session(org) as db:
        return await store.aggregate_records(db, package_id=obj.package_id, object_id=obj.id, **kw, viewer=_VIEWER)


def _groups(result: store.AggregateResult | None) -> list[tuple[Any, int, tuple[Any, ...]]]:
    assert result is not None
    return [(g.key, g.count, g.values) for g in result.groups]


def _refused_agg(world: Any, org: str, obj: Any, **kw: Any) -> QueryError:
    async def go() -> QueryError:
        with pytest.raises(QueryError) as refused:
            await _agg(org, obj, **kw)
        return refused.value

    return _run(world.p.app_url, go)


def test_r8_count_sum_and_average_with_no_group(world) -> None:
    """With no group, the total holds each measure over every record that the
    filter keeps. A sum with no value is 0, and an average with no value is None."""
    async def go() -> list[Any]:
        return [
            await _agg(world.a, world.visit, measures=_HOURS),
            await _agg(world.a, world.visit, filter=[
                {"field": "status", "op": "eq", "value": "done"}], measures=_HOURS),
            await _agg(world.a, world.visit, filter=[
                {"field": "name", "op": "eq", "value": "nobody"}], measures=_HOURS),
            await _agg(world.a, world.visit),
        ]

    every, done, none, plain = _run(world.p.app_url, go)
    assert (every.total.count, every.total.values) == (8, (8, D("21.5"), D("5.375")))
    assert (every.groups, every.other, every.folded) == ((), None, 0)
    assert (done.total.count, done.total.values) == (1, (1, D(5), D(5)))
    assert (none.total.count, none.total.values) == (0, (0, D(0), None))
    assert plain.total.values == (8,) and plain.currencies == (None,)


def test_r8_each_aggregate_by_a_select_in_the_order_of_its_options(world) -> None:
    """`status` holds planned (r1), done (r2) and on site (r3). The five other
    records have no value, so they form the group None, and it comes last."""
    result = _run(world.p.app_url, lambda: _agg(world.a, world.visit,
                                                group_by={"field": "status"}, measures=_HOURS))
    assert _groups(result) == [
        ("planned", 1, (1, D(1), D(1))),
        ("on site", 1, (1, D("5.5"), D("5.5"))),
        ("done", 1, (1, D(5), D(5))),
        (None, 5, (5, D(10), D(10))),
    ]
    assert (result.total.count, result.total.values) == (8, (8, D("21.5"), D("5.375")))
    assert (result.other, result.folded) == (None, 0)


def test_r8_a_checkbox_group_has_two_states(world) -> None:
    """A record with no value of `paid` joins `false`, as `eq false` matches it."""
    result = _run(world.p.app_url, lambda: _agg(world.a, world.visit, group_by={"field": "paid"}))
    assert _groups(result) == [(False, 6, (6,)), (True, 2, (2,))]


def test_r8_a_long_text_groups_by_the_whole_text(world) -> None:
    """`v_text` holds 256 characters, and L1, L2 and the prefix share them.
    Each is its own group, as `eq` tells them apart."""
    result = _run(world.p.app_url, lambda: _agg(world.a, world.visit, group_by={"field": "name"}))
    groups = _groups(result)
    assert {k for k, _, _ in groups} == {"Alpha", "beta 50% off_now", "Gamma", "back\\slash",
                                         L1, L2, _PREFIX, None}
    assert all(n == 1 for _, n, _ in groups) and groups[-1][0] is None


def test_r8_a_number_and_an_email_group(world) -> None:
    hours = _run(world.p.app_url, lambda: _agg(world.a, world.visit, group_by={"field": "hours"}))
    assert _groups(hours) == [(D(1), 1, (1,)), (D(5), 1, (1,)), (D("5.5"), 1, (1,)),
                              (D(10), 1, (1,)), (None, 4, (4,))]
    mail = _run(world.p.app_url, lambda: _agg(world.a, world.visit, group_by={"field": "mail"}))
    assert _groups(mail) == [("a@x.test", 1, (1,)), ("b@y.test", 1, (1,)), (None, 6, (6,))]


@pytest.mark.parametrize(("key", "bucket", "want"), [
    ("day", "day", [("2026-01-01", 1), ("2026-01-05", 1), ("2026-01-10", 1), ("2026-02-01", 1),
                    (None, 4)]),
    ("day", None, [("2026-01-01", 1), ("2026-01-05", 1), ("2026-01-10", 1), ("2026-02-01", 1),
                   (None, 4)]),
    ("day", "month", [("2026-01", 3), ("2026-02", 1), (None, 4)]),
    # r3 is at 23:59:59Z, and r4 at 2026-02-01T00:00+05:30, which is 18:30 UTC on 31 January.
    ("at", "day", [("2026-01-01", 1), ("2026-01-05", 2), ("2026-01-31", 1), (None, 4)]),
    ("at", "month", [("2026-01", 4), (None, 4)]),
])
def test_r8_a_date_groups_by_day_or_month_in_utc(world, key: str, bucket: str | None,
                                                  want: list[tuple[Any, int]]) -> None:
    """The session is on the clock of India, and the buckets stay in UTC."""
    group = {"field": key} if bucket is None else {"field": key, "bucket": bucket}

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            await db.execute(text("SELECT set_config('TimeZone', 'Asia/Kolkata', true)"))
            return await store.aggregate_records(db, package_id=world.pkg_a,
                                                 object_id=world.visit.id, group_by=group, viewer=_VIEWER)

    assert [(k, n) for k, n, _ in _groups(_run(world.p.app_url, go))] == want


def test_r8_a_money_sum_of_two_currencies_is_refused(world) -> None:
    """r1 and r2 hold INR, and r3 holds USD. A sum that adds r3 to an INR
    amount is refused, also when each group holds one currency. The sentence
    names no currency, and the session stays usable."""
    fee = [{"op": "count"}, {"op": "sum", "field": "fee"}]

    async def go() -> tuple[QueryError, QueryError, Any]:
        async with tenant_session(world.a) as db:
            with pytest.raises(QueryError) as whole:
                await store.aggregate_records(db, package_id=world.pkg_a,
                                              object_id=world.visit.id, measures=fee, viewer=_VIEWER)
            with pytest.raises(QueryError) as grouped:
                await store.aggregate_records(db, package_id=world.pkg_a, object_id=world.visit.id,
                                              group_by={"field": "status"}, measures=fee, viewer=_VIEWER)
            rec = await store.get_record(db, world.visit.id, world.ids["r1"], package_id=world.pkg_a, viewer=_VIEWER)
        return whole.value, grouped.value, rec

    whole, grouped, rec = _run(world.p.app_url, go)
    for err in (whole, grouped):
        assert err.code == "query_op_not_allowed" and err.field == "fee"
        assert "`fee`" in err.message and "USD" not in err.message and "INR" not in err.message
    assert rec is not None and rec.data["name"] == "Alpha"


def test_r8_a_money_sum_of_one_currency_names_it(world) -> None:
    fee = [{"op": "count"}, {"op": "sum", "field": "fee"}]
    inr = [{"field": "status", "op": "in", "value": ["planned", "done"]}]

    async def go() -> list[Any]:
        return [
            await _agg(world.a, world.visit, filter=inr, measures=fee),
            await _agg(world.a, world.visit, filter=inr, group_by={"field": "status"}, measures=fee),
            await _agg(world.a, world.visit, filter=[{"field": "fee", "op": "is_empty"}],
                       measures=fee),
        ]

    both, grouped, empty = _run(world.p.app_url, go)
    assert (both.total.values, both.currencies) == ((2, 600), (None, "INR"))
    assert _groups(grouped) == [("planned", 1, (1, 100)), ("done", 1, (1, 500))]
    assert grouped.currencies == (None, "INR")
    assert (empty.total.values, empty.currencies) == ((5, 0), (None, None))


@pytest.mark.parametrize(("group_by", "measures", "field"), [
    ({"field": "c_status"}, None, "c_status"),
    (None, [{"op": "sum", "field": "c_hours"}], "c_hours"),
    (None, [{"op": "average", "field": "c_hours"}], "c_hours"),
    (None, [{"op": "sum", "field": "c_fee"}], "c_fee"),
])
def test_r8_a_group_or_a_measure_on_a_field_that_is_not_hot_is_refused(
        world, group_by: Any, measures: Any, field: str) -> None:
    err = _refused_agg(world, world.a, world.visit, group_by=group_by, measures=measures)
    assert err.code == "query_not_indexed" and err.field == field
    assert f"`{field}`" in err.message and "Turn it hot" in err.message


def test_r8_an_aggregate_keeps_the_guard_of_a_cold_filter(world) -> None:
    """A cold filter on 50,000 records is refused. After a hot filter that
    leaves 900 records, it runs: 10 records hold `cold` = c5, and each is odd."""
    err = _refused_agg(world, world.b, world.big, filter=[
        {"field": "cold", "op": "eq", "value": "c5"}], group_by={"field": "b"})
    assert err.code == "query_not_indexed" and err.field == "cold"
    result = _run(world.p.app_url, lambda: _agg(world.b, world.big, filter=[
        {"field": "n", "op": "lte", "value": 1000},
        {"field": "cold", "op": "eq", "value": "c5"}], group_by={"field": "b"}))
    assert _groups(result) == [(False, 10, (10,))]


def test_r8_an_aggregate_reads_its_own_package_object_and_org(world) -> None:
    """A package that does not hold the object, and another org, read nothing.
    `trip` is in the same package and holds hours too."""
    async def go() -> list[Any]:
        async with tenant_session(world.a) as db:
            out = [await store.aggregate_records(db, package_id=world.pkg_a2, object_id=world.visit.id, viewer=_VIEWER),
                   await store.aggregate_records(db, package_id=world.pkg_a,
                                                 object_id=world.other_pkg.id, viewer=_VIEWER),
                   await store.aggregate_records(db, package_id=world.pkg_a,
                                                 object_id=world.visit.id, measures=_HOURS, viewer=_VIEWER)]
        async with tenant_session(world.b) as db:
            out.append(await store.aggregate_records(db, package_id=world.pkg_a,
                                                     object_id=world.visit.id, viewer=_VIEWER))
            out.append(await store.aggregate_records(db, package_id=world.pkg_b,
                                                     object_id=world.visit_b.id, measures=_HOURS, viewer=_VIEWER))
        return out

    wrong_pkg, wrong_obj, mine, theirs, org_b = _run(world.p.app_url, go)
    assert (wrong_pkg, wrong_obj, theirs) == (None, None, None)
    assert mine.total.values == (8, D("21.5"), D("5.375"))
    assert org_b.total.values == (2, D(6), D(3))


def test_r8_the_built_aggregate_of_another_package_reads_nothing(world) -> None:
    """The statement itself checks the package, also with a true object id."""
    fields = [sf.parse_field_spec(f) for f in _FIELDS]
    agg = studio_query.parse_aggregate(fields, None, {"field": "status"}, _HOURS)

    async def go() -> list[tuple[int, int]]:
        out = []
        async with tenant_session(world.a) as db:
            for pid in (world.pkg_a, world.pkg_a2):
                sql, params = store.build_aggregate(agg, object_id=world.visit.id, package_id=pid)
                rows = (await db.execute(text(sql), params)).all()
                out.append((int(rows[0][2]), int(rows[0][3])))
        return out

    assert _run(world.p.app_url, go) == [(4, 8), (0, 0)]


def _big_n(g: int) -> int | None:
    return g if g % 10 else None


def _big_day(g: int) -> int:
    return (3 * g) // 1440


def test_r8_fifty_groups_stay_and_the_rest_fold_into_other(world) -> None:
    """Record g is at 3g minutes, so the 105 days hold 479, then 480 each, and
    81 on the last day. The 50 days with the most records stay: 2 January to
    20 February, in time order. The other 55 days fold into `other`."""
    measures = [{"op": "count"}, {"op": "sum", "field": "n"}, {"op": "average", "field": "n"}]
    result = _run(world.p.app_url, lambda: _agg(world.b, world.big, group_by={"field": "d"},
                                                measures=measures))
    groups = _groups(result)
    assert len(groups) == studio_query.MAX_GROUPS == 50
    assert [k for k, _, _ in groups][:2] == ["2026-01-02", "2026-01-03"]
    assert groups[-1][0] == "2026-02-20" and all(n == 480 for _, n, _ in groups)
    assert result.folded == 55 and result.other is not None and result.other.count == 26_000
    kept_days = set(range(1, 51))
    every = [g for g in range(1, BIG + 1)]
    n_all = [_big_n(g) for g in every if _big_n(g) is not None]
    n_other = [_big_n(g) for g in every if _big_day(g) not in kept_days and _big_n(g) is not None]
    assert result.total.values == (BIG, D(sum(n_all)), D(sum(n_all)) / D(len(n_all)))
    assert result.other.values == (26_000, D(sum(n_other)), D(sum(n_other)) / D(len(n_other)))
    assert sum(g.values[1] for g in result.groups) + result.other.values[1] == result.total.values[1]


def test_r8_a_month_group_of_50000_records(world) -> None:
    result = _run(world.p.app_url, lambda: _agg(world.b, world.big, group_by={
        "field": "d", "bucket": "month"}, measures=[{"op": "count"}, {"op": "sum", "field": "n"}]))
    months: dict[str, list[int]] = {}
    for g in range(1, BIG + 1):
        day = date(2026, 1, 1) + timedelta(days=_big_day(g))
        months.setdefault(f"{day.year:04d}-{day.month:02d}", []).append(g)
    want = [(m, len(gs), (len(gs), D(sum(g for g in gs if _big_n(g) is not None))))
            for m, gs in sorted(months.items())]
    assert _groups(result) == want
    assert [n for _, n, _ in want] == [14_879, 13_440, 14_880, 6_801]


def _agg_plan(world: Any, filter: Any, group_by: Any, measures: Any,
              seqscan: bool = True) -> list[dict[str, Any]]:
    fields = [sf.parse_field_spec(f) for f in _BIG_FIELDS]
    agg = studio_query.parse_aggregate(fields, filter, group_by, measures)
    sql, params = store.build_aggregate(agg, object_id=world.big.id, package_id=world.pkg_b)
    return _explain(world, sql, params, seqscan=seqscan)


def test_r8_an_aggregate_of_50000_records_reads_the_hot_index_and_no_table_scan(world) -> None:
    """A hot filter keeps each of the 50,000 records. The candidates come from
    the hot time index, and each reads its group and its value by the key of
    the hot table. No scan reads a table, and no record is read."""
    nodes = _agg_plan(world, [{"field": "d", "op": "gte", "value": "2026-01-01"}],
                      {"field": "d", "bucket": "month"}, [{"op": "sum", "field": "n"}])
    _no_seq_scan(nodes)
    assert _uses(nodes, "studio_record_hot_ts_idx", "v_ts")
    assert _uses(nodes, "studio_record_hot_pkey")
    assert _rows_read(nodes) <= 3 * BIG
    assert _records_read(nodes) == 0


def test_r8_an_aggregate_with_no_filter_reads_each_record_of_its_object_once(world) -> None:
    """With no filter, the candidates are the records of the object, in no
    order. Each reads its two hot rows by the key of the hot table.

    ⚠️ Here `studio_records` holds this object and almost nothing else. So the
    planner may read it by a Seq Scan, which its estimate makes cheaper. The
    read stays the object, and with `enable_seqscan` off the same statement
    reads the records by an index, so no part of it defeats an index. In
    production the object is a small share of a table of many tenants. With
    the order of the id, the planner sorted the whole object too."""
    group, measures = {"field": "d", "bucket": "month"}, [{"op": "sum", "field": "n"}]
    nodes = _agg_plan(world, None, group, measures)
    assert _uses(nodes, "studio_record_hot_pkey")
    assert not [n for n in nodes if n["Node Type"] == "Seq Scan"
                and n.get("Relation Name") == "studio_record_hot"]
    assert all(rows <= BIG for rows in _sort_inputs(nodes))
    assert _rows_read(nodes) <= 2 * BIG
    assert _records_read(nodes) <= BIG + 100
    forced = _agg_plan(world, None, group, measures, seqscan=False)
    _no_seq_scan(forced)
    assert _records_read(forced) <= BIG + 100


def test_r8_a_filtered_aggregate_reads_the_hot_time_index(world) -> None:
    """One day holds 480 of the 50,000 records. The candidates come from the
    time index, each reads two hot rows by the key, and no record is read."""
    nodes = _agg_plan(world, [{"field": "d", "op": "eq", "value": "2026-02-01"}],
                      {"field": "b"}, [{"op": "average", "field": "n"}])
    _no_seq_scan(nodes)
    assert _uses(nodes, "studio_record_hot_ts_idx", "v_ts")
    assert _rows_read(nodes) <= 3 * 480
    assert _records_read(nodes) == 0


def test_r8_an_aggregate_past_the_timeout_stops_with_query_timeout(world, monkeypatch) -> None:
    monkeypatch.setattr(studio_query, "TIMEOUT_MS", LIMIT_MS)
    monkeypatch.setattr(store, "_clock", lambda: 0.0)

    async def go() -> tuple[str, Any, str]:
        async with tenant_session(world.b) as db:
            await db.execute(text("SELECT set_config('statement_timeout', '42s', true)"))
            with held_lock(world.p.admin_engine, "studio_record_hot"), \
                    pytest.raises(QueryError) as stopped:
                await store.aggregate_records(db, package_id=world.pkg_b, object_id=world.big.id,
                                              group_by={"field": "t"}, viewer=_VIEWER)
            rec = await store.get_record(db, world.visit_b.id, world.b_ids["r1"],
                                         package_id=world.pkg_b, viewer=_VIEWER)
            return stopped.value.code, rec, await _timeout(db)

    code, rec, after = _run(world.p.app_url, go)
    assert code == "query_timeout"
    assert rec is not None and after == "42s"


def test_r8_a_group_field_that_turns_cold_during_an_aggregate_is_refused(world) -> None:
    """A second session turns `rank` cold and commits after the store read the
    fields. Its hot rows go, so each record would join the group with no
    value. The statement sees that, so the store reads the fields again and
    refuses the group."""
    async def go() -> tuple[bool, QueryError]:
        obj = await _define(world.a, world.pkg_a, "cooling_group", [
            {"key": "rank", "type": "number", "hot": True}])
        await _create(world.a, obj, {"a": {"rank": 3}, "b": {"rank": 1}, "c": {"rank": 1}})

        async def unhot() -> None:
            async with tenant_session(world.a) as other:
                assert await store.set_field_hot(other, obj.id, "rank", False)

        async with tenant_session(world.a) as db:
            spy = _Spy(db, unhot, marker="FROM studio_object_fields")
            with pytest.raises(QueryError) as stopped:
                await store.aggregate_records(spy, package_id=obj.package_id, object_id=obj.id,
                                              group_by={"field": "rank"}, viewer=_VIEWER)
        async with tenant_session(world.a) as db:
            assert await store.drop_object(db, obj.id)
        return spy.fired, stopped.value

    fired, err = _run(world.p.app_url, go)
    assert fired
    assert err.code == "query_not_indexed" and err.field == "rank"
