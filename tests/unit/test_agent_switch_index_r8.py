"""FLEET-9c (task 5160) — the index of the last account switch (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §3.14 rule F7 and the row
FLEET-9c.

``GET /agent-machines`` reads ``box_health._MACHINES_SQL``. Its CTE
``last_switch`` finds the newest switch record of each machine in the bound
organization, from the rows of ``pm_agent_runs`` with ``switch_box IS NOT
NULL``. The partial index ``pm_agent_runs_switch_box`` (migration
``agent_run_switch_box_index``) serves that read, so it scans no run table.

This file runs on a REAL Postgres (R8): the ladder, the phase-4 promotion and
the non-privileged role of ``test_h3_rls_promotion_rehearsal.py``. That role
is not BYPASSRLS, and the table has FORCE ROW LEVEL SECURITY, so the planner
uses a clause as an index condition only when each function in it is
LEAKPROOF. The file seeds about 20000 runs in two organizations and a few
dozen switch records, then runs ANALYZE. It never forces the plan with
``enable_seqscan = off``. It explains the exact text of ``_MACHINES_SQL``: a
custom plan with ``:all`` true and false, and a generic plan of a prepared
statement under ``plan_cache_mode = force_generic_plan``.

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_switch_index_r8.py -v -rs

Mutations (R7). ``M`` is the migration
``infra/postgres/<n>_agent_run_switch_box_index.sql``.

* I1. ``M``: drop the ``CREATE INDEX``. ``test_the_index_is_a_valid_partial_index``
  and ``test_the_machine_read_uses_the_index``.
* I2. ``M``: drop ``WHERE switch_box IS NOT NULL``.
  ``test_the_index_is_a_valid_partial_index``.
* I3. ``M``: drop ``organization_id`` from the keys.
  ``test_the_index_is_a_valid_partial_index`` and
  ``test_the_machine_read_uses_the_index``.
* I4. ``M``: drop the DO block. ``test_the_file_replaces_an_invalid_leftover``.
* I5. ``M``: a statement that fails on a second run (no ``IF NOT EXISTS``).
  ``test_the_file_replaces_an_invalid_leftover``.
"""

from __future__ import annotations

import json
import re
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import _seed_task
from tests.unit.test_agent_runs_r8 import _rows
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    _ROOT,
    app_engine,
    promoted,
)

INDEX = "pm_agent_runs_switch_box"
MEMBERS = ("fleet9c-a@switch.test", "fleet9c-b@switch.test", "fleet9c-c@switch.test")
BOXES = ("box-1", "Box-2 ", "box-3", "BOX-4")
#: Plain runs for each of the two organizations.
RUNS_PER_ORG = 10_000
#: Switch records for each member of each organization.
SWITCHES_PER_MEMBER = 8
#: The definition, word for word as Postgres gives it back.
DEFINITION = (
    "CREATE INDEX pm_agent_runs_switch_box ON public.pm_agent_runs USING btree"
    " (organization_id, member_email, lower(btrim(switch_box)),"
    " ended_at DESC NULLS LAST, id DESC) WHERE (switch_box IS NOT NULL)")


def _migration() -> Any:
    """The FLEET-9c file, found by CONTENT, never by number (R1)."""
    found = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
             if f"INDEX CONCURRENTLY IF NOT EXISTS {INDEX} " in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


def _statements(sql: str) -> list[str]:
    """The statements of *sql*, one by one, as psql sends them: a ``;``
    outside a dollar quote ends a statement, and a ``--`` line is a
    comment."""
    out, buf, quote = [], [], None
    for line in sql.splitlines():
        if quote is None and line.lstrip().startswith("--"):
            continue
        buf.append(line)
        for tag in re.findall(r"\$[A-Za-z_]*\$", line):
            quote = None if quote == tag else (tag if quote is None else quote)
        if quote is None and line.rstrip().endswith(";"):
            out.append("\n".join(buf).strip())
            buf = []
    assert not "".join(buf).strip(), buf
    return out


def _machines_sql() -> str:
    from gateway.routes import box_health

    return box_health._MACHINES_SQL


def _numbered(sql: str) -> tuple[str, list[str]]:
    """*sql* with each ``:name`` as ``$n``, and the names in order. The same
    name takes the same number."""
    names: list[str] = []

    def _one(match: re.Match[str]) -> str:
        if match.group(1) not in names:
            names.append(match.group(1))
        return f"${names.index(match.group(1)) + 1}"

    return re.sub(r"(?<![:\w]):([a-z_]+)\b", _one, sql), names


def _params(org: str, everyone: bool) -> dict[str, Any]:
    return {"org": org, "all": everyone, "member": MEMBERS[0], "now": None,
            "offline_s": 300, "limits_on": False, "fresh_s": 900, "cap": 200}


def _literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def _nodes(plan: dict) -> list[dict]:
    """Each node of an ``EXPLAIN (FORMAT JSON)`` plan, depth first."""
    out = [plan]
    for child in plan.get("Plans", []):
        out += _nodes(child)
    return out


def _plan(raw: Any) -> dict:
    data = json.loads(raw) if isinstance(raw, str) else raw
    return data[0]["Plan"]


def _run_scans(plan: dict) -> list[dict]:
    """Each node that reads ``pm_agent_runs``: a scan of the heap, or a scan
    of one of its indexes. A Bitmap Index Scan names the index and no
    relation, so it counts by its index name."""
    def _reads(node: dict) -> bool:
        if node.get("Relation Name") == "pm_agent_runs":
            return True
        return (node["Node Type"] == "Bitmap Index Scan"
                and str(node.get("Index Name", "")).startswith("pm_agent_runs"))

    return [node for node in _nodes(plan) if _reads(node)]


def _assert_uses_the_index(plan: dict) -> None:
    """The read of the switch records uses the index, with an Index Cond on
    ``organization_id``, and no Seq Scan reads ``pm_agent_runs``.

    Two shapes are correct: an Index Scan (or Index Only Scan) of the index,
    or a Bitmap Heap Scan over a Bitmap Index Scan of the index. In both, the
    node that names the index carries the Index Cond."""
    scans = _run_scans(plan)
    kinds = [(n["Node Type"], n.get("Index Name")) for n in scans]
    assert scans, json.dumps(plan)[:2000]
    assert not [n for n in scans if n["Node Type"] == "Seq Scan"], kinds
    named = [n for n in scans if n.get("Index Name") == INDEX]
    assert named, kinds
    for node in named:
        assert node["Node Type"] in ("Index Scan", "Index Only Scan",
                                     "Bitmap Index Scan"), kinds
        assert "organization_id" in node.get("Index Cond", ""), node
    # Each other node on the table is the heap half of a bitmap of the index.
    for node in scans:
        if node.get("Index Name") == INDEX:
            continue
        assert node["Node Type"] == "Bitmap Heap Scan", kinds
        inner = [c for c in node.get("Plans", []) if c.get("Index Name") == INDEX]
        assert inner, kinds


def _bind(c: Any, org: str) -> None:
    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})


def _custom_plan(app_engine: Any, org: str, everyone: bool) -> dict:  # noqa: F811
    with app_engine.connect() as c, c.begin():
        _bind(c, org)
        raw = c.execute(text("EXPLAIN (FORMAT JSON) " + _machines_sql()),
                        _params(org, everyone)).scalar_one()
    return _plan(raw)


def _generic_plan(app_engine: Any, org: str, everyone: bool) -> dict:  # noqa: F811
    sql, names = _numbered(_machines_sql())
    values = _params(org, everyone)
    args = ", ".join(_literal(values[name]) for name in names)
    with app_engine.connect() as c, c.begin():
        _bind(c, org)
        c.execute(text("SET LOCAL plan_cache_mode = force_generic_plan"))
        cur = c.connection.dbapi_connection.cursor()
        cur.execute(f"PREPARE fleet9c_machines AS {sql}")
        try:
            cur.execute(f"EXPLAIN (FORMAT JSON) EXECUTE fleet9c_machines({args})")
            [[raw]] = cur.fetchall()
        finally:
            cur.execute("DEALLOCATE fleet9c_machines")
    return _plan(raw)


_numbers = iter(range(210_000, 220_000))


def _seed(c: Any, org: str, task: str) -> None:
    """*RUNS_PER_ORG* ended runs of *org* on *task*, spread over the members,
    then the switch records: each one a child of the first run, of kind
    ``account_switch``, on one of the boxes."""
    c.execute(text(
        "INSERT INTO pm_agent_runs (organization_id, task_id, member_email, client_via,"
        " status, started_by, ended_at)"
        " SELECT CAST(:o AS uuid), CAST(:t AS uuid), (CAST(:m AS text[]))[1 + g % 3],"
        "  'mcp:claude-code', 'completed', (CAST(:m AS text[]))[1 + g % 3],"
        "  now() - g * interval '1 minute'"
        " FROM generate_series(1, :n) AS g"),
        {"o": org, "t": task, "m": list(MEMBERS), "n": RUNS_PER_ORG})
    parent = c.execute(text(
        "SELECT id FROM pm_agent_runs WHERE organization_id = CAST(:o AS uuid)"
        " ORDER BY ended_at DESC LIMIT 1"), {"o": org}).scalar_one()
    for member in MEMBERS:
        c.execute(text(
            "INSERT INTO pm_agent_runs (organization_id, member_email, client_via, status,"
            " started_by, ended_at, kind, parent_run_id, job_kind, agent_label,"
            " switch_box, switch_from, switch_to, switch_test)"
            " SELECT CAST(:o AS uuid), :m, 'mcp:claude-code',"
            "  CASE WHEN g % 4 = 0 THEN 'failed' ELSE 'completed' END, :m,"
            "  CASE WHEN g = 1 THEN NULL ELSE now() - g * interval '1 hour' END,"
            "  'child', CAST(:p AS uuid), 'account_switch', 'switch',"
            "  (CAST(:b AS text[]))[1 + g % 4], 'a***@example.com', 'b***@example.com',"
            "  CASE WHEN g % 4 = 0 THEN 'failed' ELSE 'passed' END"
            " FROM generate_series(1, :n) AS g"),
            {"o": org, "m": member, "p": parent, "b": list(BOXES),
             "n": SWITCHES_PER_MEMBER})


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    """Two organizations with about 10000 runs each and a few dozen switch
    records, then ANALYZE."""
    p = promoted
    ns = SimpleNamespace(p=p, org=p.org_a, org_b=p.org_b)
    task = _seed_task(p, p.org_a, MEMBERS[0], n=next(_numbers))
    task_b = _seed_task(p, p.org_b, MEMBERS[0], n=next(_numbers))
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
        _seed(c, p.org_a, task)
        _seed(c, p.org_b, task_b)
    with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("ANALYZE pm_agent_runs"))
        c.execute(text("ANALYZE agent_box_health"))
    yield ns
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))


def _index_row(p: Any) -> Any:
    found = _rows(p, (
        "SELECT i.indisvalid, i.indisready, i.indisunique,"
        " pg_get_indexdef(i.indexrelid) AS definition"
        " FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid"
        " WHERE c.relname = :n"), n=INDEX)
    assert len(found) == 1, found
    return found[0]


def _invalid_leftover(p: Any) -> None:
    """Make the leftover of a failed CONCURRENTLY build: a UNIQUE build with
    the same name over rows that collide fails, and leaves an INVALID
    index."""
    with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text(f"DROP INDEX IF EXISTS {INDEX}"))
        with pytest.raises(Exception, match="could not create unique index"):
            c.execute(text(
                f"CREATE UNIQUE INDEX CONCURRENTLY {INDEX} ON pm_agent_runs"
                " (organization_id) WHERE switch_box IS NOT NULL"))


def _run_file(p: Any) -> None:
    """Run the file as the runner does: psql with no single transaction, so
    each statement commits by itself and CONCURRENTLY stays."""
    with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        cur = c.connection.dbapi_connection.cursor()
        for statement in _statements(_migration().read_text(encoding="utf-8")):
            cur.execute(statement)


class TestTheFile:
    """The shape of the file. No database."""

    def test_the_file_holds_the_drop_then_one_concurrent_build(self) -> None:
        statements = _statements(_migration().read_text(encoding="utf-8"))
        assert len(statements) == 4, statements
        drop, before, build, after = statements
        assert drop.startswith("DO $do$") and "NOT i.indisvalid" in drop
        assert f"c.relname = '{INDEX}'" in drop
        assert before == "SET lock_timeout = '10min';"
        assert build == (
            f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {INDEX} ON pm_agent_runs"
            " (organization_id, member_email, lower(btrim(switch_box)),"
            " ended_at DESC NULLS LAST, id DESC) WHERE switch_box IS NOT NULL;")
        assert after == "RESET lock_timeout;"
        assert not [s for s in statements if re.match(r"(?i)BEGIN\b", s)]

    def test_the_splitter_keeps_a_dollar_quote_whole(self) -> None:
        sql = "DO $x$\nBEGIN\n  PERFORM 1;\nEND\n$x$;\n-- note;\nSELECT 2;\n"
        assert _statements(sql) == ["DO $x$\nBEGIN\n  PERFORM 1;\nEND\n$x$;", "SELECT 2;"]

    def test_the_read_names_the_index_keys(self) -> None:
        """The CTE filters by the org and orders by the keys of the index.
        A change of the read without the index fails here first."""
        sql = " ".join(_machines_sql().split())
        assert "s.organization_id = CAST(:org AS uuid)" in sql
        assert "AND s.switch_box IS NOT NULL" in sql
        assert ("ORDER BY s.member_email, lower(btrim(s.switch_box)),"
                " s.ended_at DESC NULLS LAST, s.id DESC") in sql

    def test_the_numbering_keeps_one_number_for_a_name(self) -> None:
        sql, names = _numbered("SELECT CAST(:a AS uuid), :b, :a, x::text")
        assert sql == "SELECT CAST($1 AS uuid), $2, $1, x::text"
        assert names == ["a", "b"]

    def test_the_check_refuses_a_plan_with_no_index(self):
        """The assertion sees a Seq Scan and a plan without the index."""
        seq = {"Node Type": "Seq Scan", "Relation Name": "pm_agent_runs"}
        with pytest.raises(AssertionError):
            _assert_uses_the_index({"Node Type": "Hash Join", "Plans": [seq]})
        other = {"Node Type": "Index Scan", "Relation Name": "pm_agent_runs",
                 "Index Name": "pm_agent_runs_pkey", "Index Cond": "(id = $1)"}
        with pytest.raises(AssertionError):
            _assert_uses_the_index({"Node Type": "Hash Join", "Plans": [other]})
        no_org = {"Node Type": "Index Scan", "Relation Name": "pm_agent_runs",
                  "Index Name": INDEX, "Index Cond": "(member_email = $3)"}
        with pytest.raises(AssertionError):
            _assert_uses_the_index({"Node Type": "Hash Join", "Plans": [no_org]})
        bitmap = {"Node Type": "Bitmap Heap Scan", "Relation Name": "pm_agent_runs",
                  "Plans": [{"Node Type": "Bitmap Index Scan", "Index Name": INDEX,
                             "Index Cond": "(organization_id = $1)"}]}
        _assert_uses_the_index({"Node Type": "Sort", "Plans": [bitmap]})


@_DB_GATE
class TestTheIndexOnARealDatabase:

    def test_the_seed_is_real(self, world):
        [row] = _rows(world.p, (
            "SELECT count(*) AS runs, count(switch_box) AS switches,"
            " count(DISTINCT organization_id) AS orgs FROM pm_agent_runs"))
        assert row.runs >= 20_000 and row.orgs == 2, row
        assert row.switches == 2 * len(MEMBERS) * SWITCHES_PER_MEMBER, row

    def test_the_index_is_a_valid_partial_index(self, world):
        row = _index_row(world.p)
        assert (row.indisvalid, row.indisready, row.indisunique) == (True, True, False)
        assert row.definition == DEFINITION

    def test_the_app_role_is_bound_by_rls(self, world, app_engine):  # noqa: F811
        """The role of the plans is not BYPASSRLS, the table has FORCE RLS,
        and the bound tenant sees its own switch records only."""
        with app_engine.connect() as c, c.begin():
            _bind(c, world.org)
            role = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles"
                " WHERE rolname = current_user")).one()
            table = c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
                " WHERE oid = to_regclass('pm_agent_runs')")).one()
            orgs = c.execute(text(
                "SELECT DISTINCT CAST(organization_id AS text) FROM pm_agent_runs"
                " WHERE switch_box IS NOT NULL")).scalars().all()
        assert tuple(role) == (False, False)
        assert tuple(table) == (True, True)
        assert orgs == [world.org]

    @pytest.mark.parametrize("everyone", [True, False], ids=["all", "own"])
    def test_the_machine_read_uses_the_index(self, world, app_engine, everyone):  # noqa: F811
        _assert_uses_the_index(_custom_plan(app_engine, world.org, everyone))

    @pytest.mark.parametrize("everyone", [True, False], ids=["all", "own"])
    def test_the_generic_plan_uses_the_index(self, world, app_engine, everyone):  # noqa: F811
        _assert_uses_the_index(_generic_plan(app_engine, world.org, everyone))

    def test_the_file_replaces_an_invalid_leftover(self, world, app_engine):  # noqa: F811
        """A failed CONCURRENTLY build leaves an INVALID index. A bare
        ``IF NOT EXISTS`` skips it, so the DO block drops it first. The file
        then builds a valid index, and a second run changes nothing."""
        p = world.p
        _invalid_leftover(p)
        assert _index_row(p).indisvalid is False
        with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.execute(text(
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {INDEX} ON pm_agent_runs"
                " (organization_id) WHERE switch_box IS NOT NULL"))
        assert _index_row(p).indisvalid is False, "IF NOT EXISTS alone skips the leftover"
        for _ in range(2):
            _run_file(p)
            row = _index_row(p)
            assert (row.indisvalid, row.indisready, row.indisunique) == (True, True, False)
            assert row.definition == DEFINITION
        with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.execute(text("ANALYZE pm_agent_runs"))
        _assert_uses_the_index(_generic_plan(app_engine, world.org, False))
