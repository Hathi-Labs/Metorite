"""Task 608 (H-104) and task 609 (H-112): the ladder against the promoted schema.

A fresh database gets the numbered ladder of ``infra/postgres`` only. The
tenancy of the older tables lives in ``infra/postgres/generated/01..04``, which
no deploy replays. So a new table can put its policy in ``generated/04`` alone,
pass each other fence, and have no row security in production.

This suite builds both schemas on a real Postgres and compares, for each tenant
table, the tenancy that the catalog holds. ``tenancy_ladder_gap.json`` lists the
tables that differ today. The list can only shrink, and a table that a migration
after 899 creates can never enter it:

* A new entry, or one more aspect on an old entry, is red. Put the column, the
  NOT NULL, the foreign key, the index, FORCE and the policy in the migration.
* An entry that no longer differs is red too, until you delete it.

A policy that the ladder adds is on both sides, so a comparison cannot see it.
Postgres ORs permissive policies, and one ``USING (true)`` opens the table to
each tenant. So each policy must also have one of the known forms: the tenant form,
the two reads of ``_unknown_policies``, or the one RESTRICTIVE policy of the change
log. A restrictive policy only takes rows away, and it still needs its exact text.

⚠️ Two limits. This is the REPO's model of production, not production. And
``generated/04`` runs after the ladder here, so it repairs a migration that turns
row security OFF on a table of the baseline. Production does not get that repair.
A comparison with a schema dump of production is the next slice of task 608.

The suite compares by meaning. It ignores the names of constraints, indexes and
policies, because ``generated/03`` puts a second one on some tables.

Print the current gap, to update the baseline after you repaired a table::

    uv run python -m tests.unit.test_tenancy_ladder_parity_r8

⚠️ The gate is ``TENANT_LADDER_DATABASE_URL``, never ``DATABASE_URL``. A skip is
not a pass (R8).
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.pool import NullPool

from tests.unit._definer_lookups import ALL_POLICY_TABLES
from tests.unit._definer_lookups import ROLE as DEFINER
from tests.unit._tenant_ladder import (
    HARNESS_POLICY,
    apply_ladder,
    create_scratch_db,
    ladder,
    owner_parity,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (
    _DB_GATE,
    _TERMINATE_SQL,
    _URL,
    _clone_promoted_database,
)
from tests.unit.test_tenant_coverage import LIVE_CATALOG_SQL, _generator, missing_tenancy

_BASELINE = Path(__file__).with_name("tenancy_ladder_gap.json")

#: The aspects in the baseline on 2027-01-01. Lower it when you repair a table.
#: Never raise it: a migration of an older branch must bring its own tenancy.
_MOST = 860
#: The newest migration when the baseline was made. No later table may enter it.
_LAST_OLD = 899

#: The one form of a tenant policy, for USING and for WITH CHECK.
_TENANT = "(organization_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid)"
#: ``pm_change_log`` (migration 915, ``project_management_app.md`` §3.8a.7 item 6). It
#: hides each private row from a read of the app, beside the tenant policy.
_CHANGE_LOG = (
    "RESTRICTIVE", "SELECT", "{public}",
    "((NOT is_private) OR (COALESCE(current_setting('app.change_log_all'::text, true), "
    "''::text) = 'on'::text))", None,
)
_POLICIES_SQL = """
SELECT tablename, policyname, permissive, cmd, roles::text AS roles, qual, with_check
  FROM pg_catalog.pg_policies
 WHERE schemaname = 'public' AND policyname <> :harness
"""

#: One row for each ordinary table of ``public``, with its tenancy. A table with
#: no ``organization_id`` has NULL for each column aspect.
_TENANCY_SQL = """
SELECT c.relname AS table_name,
       pg_catalog.format_type(a.atttypid, a.atttypmod) AS "column",
       a.attnotnull AS not_null,
       pg_catalog.pg_get_expr(d.adbin, d.adrelid) AS "default",
       (SELECT array_agg(DISTINCT k.confdeltype::text ORDER BY k.confdeltype::text)
          FROM pg_catalog.pg_constraint k
         WHERE k.conrelid = c.oid AND k.contype = 'f' AND k.convalidated
           AND k.confrelid = 'public.organization'::regclass
           AND k.conkey = ARRAY[a.attnum]) AS foreign_key,
       EXISTS (SELECT 1 FROM pg_catalog.pg_index i
                WHERE i.indrelid = c.oid AND i.indisvalid AND i.indpred IS NULL
                  AND i.indkey[0] = a.attnum) AS "index",
       c.relrowsecurity AS rls,
       c.relforcerowsecurity AS force_rls,
       (SELECT array_agg(DISTINCT x.body ORDER BY x.body)
          FROM (SELECT concat_ws(' | ', p.permissive, p.cmd, p.roles::text,
                                 p.qual, p.with_check) AS body
                  FROM pg_catalog.pg_policies p
                 WHERE p.schemaname = 'public' AND p.tablename = c.relname
                   AND p.policyname <> :harness) x) AS policy
  FROM pg_catalog.pg_class c
  LEFT JOIN pg_catalog.pg_attribute a
    ON a.attrelid = c.oid AND a.attname = 'organization_id' AND NOT a.attisdropped
  LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
 WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
"""

State = dict[str, dict[str, object]]


def _tenancy(conn: Connection) -> State:
    rows = conn.execute(text(_TENANCY_SQL), {"harness": HARNESS_POLICY}).mappings().all()
    return {r["table_name"]: {k: v for k, v in r.items() if k != "table_name"} for r in rows}


def _gap(ladder: State, promoted: State) -> dict[str, list[str]]:
    """The aspects of each scoped table that differ between the two schemas."""
    gen = _generator()
    out = {}
    for table in sorted(set(ladder) & set(promoted)):
        if table in gen.EXEMPT or table in gen.HOMONYM_BLOCKED:
            continue
        differs = sorted(k for k, v in promoted[table].items() if ladder[table][k] != v)
        if differs:
            out[table] = differs
    return out


def _verdict(gap: dict[str, list[str]], baseline: dict[str, list[str]]) -> tuple[list, list]:
    """``(new, repaired)``: the pairs that only the gap, or only the baseline, has."""
    now = {(t, a) for t, aspects in gap.items() for a in aspects}
    known = {(t, a) for t, aspects in baseline.items() for a in aspects}
    return sorted(now - known), sorted(known - now)


def _baseline() -> dict[str, list[str]]:
    return json.loads(_BASELINE.read_text(encoding="utf-8"))


def _unknown_policies(conn: Connection) -> list[tuple[str, str]]:
    """The policies that are not the tenant form, the read of the definer role on
    a table of ``_definer_lookups``, the read of an OPEN_READ table, or the
    restrictive policy of ``pm_change_log``."""
    open_read = _generator().OPEN_READ
    out = []
    for r in conn.execute(text(_POLICIES_SQL), {"harness": HARNESS_POLICY}).mappings():
        table = r["tablename"]
        form = (r["permissive"], r["cmd"], r["roles"], r["qual"], r["with_check"])
        known = [("PERMISSIVE", "ALL", "{public}", _TENANT, _TENANT)]
        if table in ALL_POLICY_TABLES:
            known.append(("PERMISSIVE", "SELECT", f"{{{DEFINER}}}", "true", None))
        if table in open_read:
            known.append(("PERMISSIVE", "SELECT", "{public}", "true", None))
        if table == "pm_change_log":
            known.append(_CHANGE_LOG)
        if form not in known:
            out.append((table, r["policyname"]))
    return sorted(out)


def _drop(conn: Connection, database: str) -> None:
    conn.execute(text(_TERMINATE_SQL), {"d": database})
    conn.execute(text(f'DROP DATABASE IF EXISTS "{database}"'))


def _schemas() -> Iterator[tuple[Engine, Engine]]:
    """The ladder alone, and the ladder plus the four generated phases."""
    admin_url = make_url(_URL)
    names = [f"{admin_url.database}_ladpar_{suffix}" for suffix in ("a", "b")]
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    engines = [
        create_engine(admin_url.set(database=n), future=True, poolclass=NullPool) for n in names
    ]
    try:
        with maint.connect() as c:
            _drop(c, names[0])
            create_scratch_db(c, names[0])
        with engines[0].begin() as conn:
            apply_ladder(conn)
        with engines[0].begin() as conn:
            owner_parity(conn)
        _clone_promoted_database(admin_url, names[1])
        yield engines[0], engines[1]
    finally:
        with maint.connect() as c:
            for name in names:
                _drop(c, name)
        maint.dispose()


@pytest.fixture(scope="module")
def schemas() -> Iterator[tuple[Engine, Engine]]:
    yield from _schemas()


def test_the_baseline_only_shrinks() -> None:
    size = sum(len(aspects) for aspects in _baseline().values())
    assert size == _MOST, f"the baseline holds {size} aspects. Set _MOST only lower, never higher."


def _created_later(baseline) -> list[str]:
    created = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?\"?(\w+)", re.I)
    late = {
        name.lower()
        for path in map(Path, ladder())
        if int(path.name.split("_")[0]) > _LAST_OLD
        for name in created.findall(path.read_text(encoding="utf-8"))
    }
    return sorted(late & set(baseline))


def test_no_new_table_enters_the_baseline(monkeypatch) -> None:
    assert _created_later(_baseline()) == []
    # The fence goes red: with an older limit, tables of the list count as new.
    monkeypatch.setitem(globals(), "_LAST_OLD", 1)
    assert "pm_tasks" in _created_later(_baseline())


@_DB_GATE
def test_r8_the_two_schemas_hold_the_same_tables(schemas) -> None:
    ladder, promoted = schemas
    with ladder.connect() as a, promoted.connect() as b:
        left, right = _tenancy(a), _tenancy(b)
    assert len(left) > 300, "the ladder built almost no tables, so nothing is compared"
    assert set(left) == set(right)


@_DB_GATE
def test_r8_the_ladder_gap_equals_the_baseline(schemas) -> None:
    ladder, promoted = schemas
    with ladder.connect() as a, promoted.connect() as b:
        new, repaired = _verdict(_gap(_tenancy(a), _tenancy(b)), _baseline())
    assert not new, (
        f"{new}: the ladder does not give these tables the tenancy that "
        "infra/postgres/generated gives them. No deploy replays generated/, so "
        "production does not get it. Put it in your migration. Do not add to "
        "tenancy_ladder_gap.json."
    )
    assert not repaired, f"{repaired} no longer differ. Delete them from tenancy_ladder_gap.json, and lower _MOST."


@_DB_GATE
def test_r8_each_table_of_the_promoted_schema_has_its_tenancy(schemas) -> None:
    """Task 609: the whole-catalog check of ``test_tenant_coverage`` in CI."""
    with schemas[1].connect() as conn:
        rows = conn.execute(text(LIVE_CATALOG_SQL), {"harness": HARNESS_POLICY}).mappings().all()
    assert len(rows) > 300
    assert missing_tenancy(rows) == []


@_DB_GATE
def test_r8_each_policy_has_a_known_form(schemas) -> None:
    for engine in schemas:
        with engine.connect() as conn:
            unknown = _unknown_policies(conn)
        assert not unknown, (
            f"{unknown}: a permissive policy opens the table for each row that it "
            "passes, beside the tenant policy. Use the tenant form of "
            "scripts/gen_tenant_migration.py."
        )


# ── The fence goes red ──────────────────────────────────────────────────────

_NEW = "zz_parity_probe"
_POLICY = (
    f"CREATE POLICY tenant_isolation ON {_NEW} USING (organization_id = "
    "NULLIF(current_setting('app.tenant_id', true), '')::uuid);"
)


def _table(null: str = "NOT NULL") -> str:
    return (
        f"CREATE TABLE {_NEW} (id int, organization_id uuid {null} "
        "REFERENCES organization(id) ON DELETE CASCADE);"
        f"CREATE INDEX ON {_NEW} (organization_id);"
    )


def _probe(engine: Engine, sql: str, read):
    """Run ``sql`` and ``read`` in a transaction that never commits."""
    with engine.connect() as conn:
        with conn.connection.dbapi_connection.cursor() as cur:
            cur.execute(sql)
        try:
            return read(conn)
        finally:
            conn.rollback()


@_DB_GATE
@pytest.mark.parametrize(
    ("migration", "aspects"),
    [
        (_table(), {"force_rls", "policy", "rls"}),
        (_table() + f"ALTER TABLE {_NEW} ENABLE ROW LEVEL SECURITY;" + _POLICY, {"force_rls"}),
        (_table("NULL"), {"force_rls", "not_null", "policy", "rls"}),
    ],
    ids=["policy only in generated", "no FORCE", "nullable key"],
)
def test_r8_a_new_table_with_a_hole_is_red(schemas, migration, aspects) -> None:
    ladder, promoted = schemas
    left = _probe(ladder, migration, _tenancy)
    whole = (
        _table()
        + f"ALTER TABLE {_NEW} ENABLE ROW LEVEL SECURITY;"
        + f"ALTER TABLE {_NEW} FORCE ROW LEVEL SECURITY;"
        + _POLICY
    )
    right = _probe(promoted, whole, _tenancy)
    new, repaired = _verdict(_gap(left, right), _baseline())
    assert {(t, a) for t, a in new} == {(_NEW, a) for a in aspects}
    assert not repaired


@_DB_GATE
def test_r8_a_repaired_table_must_leave_the_baseline(schemas) -> None:
    ladder, promoted = schemas
    table = next(t for t, aspects in _baseline().items() if "force_rls" in aspects)
    left = _probe(ladder, f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY", _tenancy)
    with promoted.connect() as conn:
        new, repaired = _verdict(_gap(left, _tenancy(conn)), _baseline())
    assert (new, repaired) == ([], [(table, "force_rls")])


@_DB_GATE
@pytest.mark.parametrize("table", [_NEW, "pm_tasks", "email_accounts", "pm_change_log"],
                         ids=["new table", "baseline table", "table with a definer read",
                              "table with a restrictive policy"])
def test_r8_a_second_open_policy_is_red(schemas, table) -> None:
    sql = (_table() if table == _NEW else "") + (
        f"CREATE POLICY extra_read ON {table} FOR SELECT USING (true)"
    )
    for engine in schemas:
        assert _probe(engine, sql, _unknown_policies) == [(table, "extra_read")]


@_DB_GATE
@pytest.mark.parametrize(("table", "kind", "private"), [
    ("pm_tasks", "RESTRICTIVE", "archived_at IS NULL"),
    ("pm_change_log", "RESTRICTIVE", "true"),
    ("pm_change_log", "PERMISSIVE", _CHANGE_LOG[3]),
], ids=["another table", "another text", "the same text, permissive"])
def test_r8_only_the_exact_restrictive_policy_is_known(schemas, table, kind, private) -> None:
    sql = f"CREATE POLICY extra_read ON {table} AS {kind} FOR SELECT USING ({private})"
    for engine in schemas:
        assert _probe(engine, sql, _unknown_policies) == [(table, "extra_read")]


@_DB_GATE
@pytest.mark.parametrize("sql", [f"CREATE TABLE {_NEW} (id int);", _table()],
                         ids=["no key", "no policy"])
def test_r8_the_live_check_sees_a_table_without_tenancy(schemas, sql) -> None:
    def read(conn: Connection) -> list[str]:
        return missing_tenancy(
            conn.execute(text(LIVE_CATALOG_SQL), {"harness": HARNESS_POLICY}).mappings().all())

    assert _probe(schemas[1], sql, read) == [_NEW]


if __name__ == "__main__":
    for _a, _b in _schemas():
        with _a.connect() as _ca, _b.connect() as _cb:
            _rows = _gap(_tenancy(_ca), _tenancy(_cb)).items()
            print("{\n" + ",\n".join(f"  {json.dumps(t)}: {json.dumps(v)}" for t, v in _rows) + "\n}")
