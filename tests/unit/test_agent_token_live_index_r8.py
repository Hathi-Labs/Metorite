"""Task 1869 — the partial index of the live tokens of a connection (R8).

Spec: ``project-docs/specs/external_agent_access.md`` §5.4 (the AI agents
view) and the migration ``infra/postgres/<n>_agent_token_live_index.sql``.

The AI agents view reads ``agent_tokens._LIST_CONNECTIONS_SQL``. For each live
connection, its sub-select ``_LIVE_TOKEN_SCOPES_EXPR`` reads the scope of each
live token: ``used_at IS NULL AND revoked_at IS NULL AND expires_at > now()``.
Each refresh spends one refresh row and leaves one access row that expires,
and no row is deleted. So a connection collects thousands of dead rows. The
partial index ``idx_agent_token_connection_live`` holds no spent and no
revoked row, and its key ``expires_at`` puts the expiry check in the Index
Cond. So the read visits one or two rows for each connection.

This file runs on a REAL Postgres (R8): the ladder, the phase-4 promotion and
the non-privileged role of ``test_h3_rls_promotion_rehearsal.py``. The role is
not BYPASSRLS, and ``agent_connection`` has FORCE ROW LEVEL SECURITY.
``agent_token`` is RLS-exempt (migration 248). The file seeds 30 connections
in two organizations, each with the history of real use: N spent refresh
rows, N expired access rows, a few revoked rows, one live access row and one
live refresh row. Then it runs ANALYZE. It never forces the plan with
``enable_seqscan = off``. It explains the exact text of
``_LIST_CONNECTIONS_SQL``: a custom plan, and a generic plan of a prepared
statement under ``plan_cache_mode = force_generic_plan``.

N is 3,000 by default. The full history of a busy connection (17,000 rows of
each kind) runs only on a disk-backed scratch slot::

    METORITE_SCRATCH_TMPFS=0 R8RUN_FRESH=1 ~/lanes/r8run uv run pytest \\
        tests/unit/test_agent_token_live_index_r8.py -v -rs -s

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_token_live_index_r8.py -v -rs -s

With ``-s`` the file prints the list time before and after the index, and the
build time of the index on the seeded table.

Mutations (R7). ``M`` is the migration
``infra/postgres/<n>_agent_token_live_index.sql``.

* I1. ``M``: drop the ``CREATE INDEX``.
  ``test_the_index_is_a_valid_partial_index`` and
  ``test_the_list_uses_the_index``.
* I2. ``M``: drop ``WHERE used_at IS NULL AND revoked_at IS NULL``.
  ``test_the_index_is_a_valid_partial_index``.
* I3. ``M``: put ``organization_id`` in the keys.
  ``test_the_index_is_a_valid_partial_index``.
* I4. ``M``: build with ``CONCURRENTLY``, drop the lock_timeout, or drop the
  old index. ``test_the_file_sets_the_lock_timeout_and_builds_one_plain_index``
  and ``test_the_old_index_stays``. The owner decided a plain build
  (SW-107b, 2026-11-23).
* I5. ``M``: a statement that fails on a second run (no ``IF NOT EXISTS``).
  ``test_the_file_runs_twice``.
* I6. ``M``: drop ``expires_at`` from the keys. ``test_the_list_uses_the_index``
  and ``test_the_generic_plan_uses_the_index`` (no ``expires_at`` in the
  Index Cond), and ``test_the_index_is_a_valid_partial_index``. Run by hand
  on 2026-12-13: 9 tests failed, the plan tests among them.
"""

from __future__ import annotations

import json
import os
import re
import statistics
import time
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("acb_auth.agent_tokens", reason="acb_auth not installed")

from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    _ROOT,
    app_engine,
    promoted,
)

INDEX = "idx_agent_token_connection_live"
OLD_INDEX = "idx_agent_token_connection"
#: The definition, word for word as Postgres gives it back.
DEFINITION = (
    "CREATE INDEX idx_agent_token_connection_live ON public.agent_token USING btree"
    " (connection_id, expires_at) WHERE ((used_at IS NULL) AND (revoked_at IS NULL))")

#: Connections for each of the two organizations (30 in all).
CONNECTIONS_PER_ORG = 15
#: Members of each organization. Each holds 5 connections.
MEMBERS_PER_ORG = 3
#: Revoked rows for each connection, never spent, never expired.
REVOKED_PER_CONNECTION = 3

#: The full history of a busy connection runs only on a scratch slot with a
#: disk (a slot on tmpfs holds 1 GiB).
FULL = (os.environ.get("METORITE_SCRATCH_TMPFS") == "0"
        and os.environ.get("R8RUN_FRESH") == "1")
#: Spent refresh rows, and expired access rows, for each connection.
HISTORY = 17_000 if FULL else 3_000

#: The numbers the PR quotes. ``-s`` prints them.
RESULTS: dict[str, float] = {}


def _migration() -> Any:
    """The task 1869 file, found by CONTENT, never by number (R1)."""
    found = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
             if f"INDEX IF NOT EXISTS {INDEX}\n" in p.read_text(encoding="utf-8")]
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


def _code() -> str:
    """The file with no comment line."""
    return "\n".join(line for line in _migration().read_text(encoding="utf-8").splitlines()
                     if not line.lstrip().startswith("--"))


def _list_sql() -> str:
    from acb_auth import agent_tokens

    return agent_tokens._LIST_CONNECTIONS_SQL


def _numbered(sql: str) -> tuple[str, list[str]]:
    """*sql* with each ``:name`` as ``$n``, and the names in order. The same
    name takes the same number."""
    names: list[str] = []

    def _one(match: re.Match[str]) -> str:
        if match.group(1) not in names:
            names.append(match.group(1))
        return f"${names.index(match.group(1)) + 1}"

    return re.sub(r"(?<![:\w]):([a-z_]+)\b", _one, sql), names


def _literal(value: Any) -> str:
    if value is None:
        return "NULL"
    return "'" + str(value).replace("'", "''") + "'"


def _nodes(plan: dict) -> list[dict]:
    """Each node of an ``EXPLAIN (FORMAT JSON)`` plan, depth first."""
    out = [plan]
    for child in plan.get("Plans", []):
        out += _nodes(child)
    return out


def _explained(raw: Any) -> dict:
    data = json.loads(raw) if isinstance(raw, str) else raw
    return data[0]


def _token_scans(plan: dict) -> list[dict]:
    """Each node that reads ``agent_token``: a scan of the heap, or a scan of
    one of its indexes. A Bitmap Index Scan names the index and no relation,
    so it counts by its index name."""
    def _reads(node: dict) -> bool:
        if node.get("Relation Name") == "agent_token":
            return True
        return (node["Node Type"] == "Bitmap Index Scan"
                and str(node.get("Index Name", "")).startswith("idx_agent_token"))

    return [node for node in _nodes(plan) if _reads(node)]


def _assert_uses_the_index(plan: dict) -> dict:
    """The read of the live tokens uses the index, with ``connection_id`` and
    ``expires_at`` in its Index Cond. Gives back the node that names the
    index.

    Two shapes are correct, as in ``test_agent_switch_index_r8.py``: one
    Index Scan of the index, or a Bitmap Heap Scan over one Bitmap Index Scan
    of the index. The planner takes the bitmap on the seeded table: it
    estimates about 1,500 rows for each connection, because it cannot see
    that only the live rows pass the expiry. The partial index holds no
    spent and no revoked row, and the Index Cond drops each expired row, so
    both shapes visit the live rows only. No other node reads
    ``agent_token``: no Seq Scan, and no scan of the old index."""
    scans = _token_scans(plan)
    kinds = [(n["Node Type"], n.get("Index Name")) for n in scans]
    if len(scans) == 2 and scans[0]["Node Type"] == "Bitmap Heap Scan":
        heap, node = scans
        assert [c.get("Index Name") for c in heap.get("Plans", [])] == [INDEX], kinds
        assert node["Node Type"] == "Bitmap Index Scan", kinds
    else:
        assert len(scans) == 1, kinds
        [node] = scans
        assert node["Node Type"] in ("Index Scan", "Index Only Scan"), kinds
    assert node.get("Index Name") == INDEX, kinds
    cond = node.get("Index Cond", "")
    assert "connection_id" in cond, node
    assert "expires_at" in cond, node
    return node


def _bind(c: Any, org: str) -> None:
    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})


def _custom(app_engine: Any, org: str, member: str | None,  # noqa: F811
            analyze: bool = False) -> dict:
    option = "ANALYZE, FORMAT JSON" if analyze else "FORMAT JSON"
    with app_engine.connect() as c, c.begin():
        _bind(c, org)
        raw = c.execute(text(f"EXPLAIN ({option}) " + _list_sql()),
                        {"org": org, "member": member}).scalar_one()
    return _explained(raw)


def _generic(app_engine: Any, org: str, member: str | None,  # noqa: F811
             analyze: bool = False) -> dict:
    sql, names = _numbered(_list_sql())
    assert names == ["org", "member"], names
    values = {"org": org, "member": member}
    args = ", ".join(_literal(values[name]) for name in names)
    option = "ANALYZE, FORMAT JSON" if analyze else "FORMAT JSON"
    with app_engine.connect() as c, c.begin():
        _bind(c, org)
        c.execute(text("SET LOCAL plan_cache_mode = force_generic_plan"))
        cur = c.connection.dbapi_connection.cursor()
        cur.execute(f"PREPARE t1869_list AS {sql}")
        try:
            cur.execute(f"EXPLAIN ({option}) EXECUTE t1869_list({args})")
            [[raw]] = cur.fetchall()
        finally:
            cur.execute("DEALLOCATE t1869_list")
    return _explained(raw)


def _rows(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params))


def _scope(i: int) -> str:
    """The scope of the live access row of connection *i*."""
    return "projects:read" if i % 2 else "projects:read projects:write"


#: The history of each connection, kind by kind. ``:tag`` picks the
#: connections of this seed, ``:n`` is the number of rows of each kind.
_SEED_SQL = (
    # N spent refresh rows. A refresh row lives 30 days, so some are past.
    """
    INSERT INTO agent_token (organization_id, connection_id, kind, token_hash,
                             created_at, expires_at, used_at, scope)
    SELECT c.organization_id, c.id, 'refresh',
           md5(c.id::text || '/r/' || g) || md5(c.id::text || '/R/' || g),
           now() - g * interval '10 minutes',
           now() + interval '30 days' - g * interval '10 minutes',
           now() - g * interval '10 minutes' + interval '9 minutes',
           'dead:spent offline_access'
      FROM agent_connection c CROSS JOIN generate_series(1, :n) AS g
     WHERE c.client_id = :tag AND c.organization_id = CAST(:o AS uuid)
    """,
    # N expired access rows: never spent, never revoked, past their expiry.
    """
    INSERT INTO agent_token (organization_id, connection_id, kind, token_hash,
                             created_at, expires_at, scope)
    SELECT c.organization_id, c.id, 'access',
           md5(c.id::text || '/a/' || g) || md5(c.id::text || '/A/' || g),
           now() - g * interval '10 minutes' - interval '1 hour',
           now() - g * interval '10 minutes',
           'dead:expired'
      FROM agent_connection c CROSS JOIN generate_series(1, :n) AS g
     WHERE c.client_id = :tag AND c.organization_id = CAST(:o AS uuid)
    """,
    # A few revoked rows: never spent, not expired.
    """
    INSERT INTO agent_token (organization_id, connection_id, kind, token_hash,
                             created_at, expires_at, revoked_at, scope)
    SELECT c.organization_id, c.id, 'access',
           md5(c.id::text || '/v/' || g) || md5(c.id::text || '/V/' || g),
           now() - interval '1 day', now() + interval '1 hour', now() - interval '1 hour',
           'dead:revoked'
      FROM agent_connection c CROSS JOIN generate_series(1, :r) AS g
     WHERE c.client_id = :tag AND c.organization_id = CAST(:o AS uuid)
    """,
    # One live access row and one live refresh row, at the connection's scope.
    """
    INSERT INTO agent_token (organization_id, connection_id, kind, token_hash,
                             created_at, expires_at, scope)
    SELECT c.organization_id, c.id, 'access',
           md5(c.id::text || '/la/') || md5(c.id::text || '/LA/'),
           now(), now() + interval '1 hour', c.client_name
      FROM agent_connection c
     WHERE c.client_id = :tag AND c.organization_id = CAST(:o AS uuid)
    """,
    """
    INSERT INTO agent_token (organization_id, connection_id, kind, token_hash,
                             created_at, expires_at, scope)
    SELECT c.organization_id, c.id, 'refresh',
           md5(c.id::text || '/lr/') || md5(c.id::text || '/LR/'),
           now(), now() + interval '30 days', c.client_name || ' offline_access'
      FROM agent_connection c
     WHERE c.client_id = :tag AND c.organization_id = CAST(:o AS uuid)
    """,
)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    """30 live connections in two organizations, each with the history of
    real use, then ANALYZE. The client id carries a uuid tag, so a second run
    in one database finds its own rows only."""
    p = promoted
    tag = f"https://t1869-{uuid.uuid4().hex[:12]}.test/meta.json"
    ns = SimpleNamespace(p=p, org=p.org_a, org_b=p.org_b, tag=tag,
                         members={}, expected={})
    for org in (p.org_a, p.org_b):
        members = [f"t1869-{k}-{uuid.uuid4().hex[:8]}@live-index.test"
                   for k in range(MEMBERS_PER_ORG)]
        ns.members[org] = members
        expected: dict[str, list[str]] = {}
        with p.admin_engine.begin() as c:
            _bind(c, org)
            for i in range(CONNECTIONS_PER_ORG):
                cid = c.execute(text(
                    "INSERT INTO agent_connection (organization_id, member_email,"
                    " client_id, client_name, scopes, expires_at)"
                    " VALUES (CAST(:o AS uuid), :m, :tag, :scope,"
                    "  CAST(:scopes AS text[]), now() + interval '90 days')"
                    " RETURNING CAST(id AS text)"),
                    {"o": org, "m": members[i % MEMBERS_PER_ORG], "tag": tag,
                     "scope": _scope(i),
                     "scopes": _scope(i).split()}).scalar_one()
                expected[cid] = sorted([_scope(i), _scope(i) + " offline_access"])
            for statement in _SEED_SQL:
                c.execute(text(statement), {"o": org, "tag": tag, "n": HISTORY,
                                            "r": REVOKED_PER_CONNECTION})
        ns.expected[org] = expected
    with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("ANALYZE agent_token"))
        c.execute(text("ANALYZE agent_connection"))
    yield ns
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            _bind(c, org)
            c.execute(text("DELETE FROM agent_connection WHERE client_id = :tag"),
                      {"tag": tag})
    if RESULTS:
        print(f"\n[t1869] history={HISTORY} rows of each kind per connection: "
              + ", ".join(f"{k}={v:.3f}" for k, v in RESULTS.items()))


def _index_row(p: Any, name: str = INDEX) -> Any:
    found = _rows(p, (
        "SELECT i.indisvalid, i.indisready, i.indisunique,"
        " pg_get_indexdef(i.indexrelid) AS definition"
        " FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid"
        " WHERE c.relname = :n"), n=name)
    assert len(found) == 1, found
    return found[0]


def _run_file(p: Any) -> None:
    """Run the file as the runner does: psql with no single transaction, so
    each statement commits by itself."""
    with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        cur = c.connection.dbapi_connection.cursor()
        for statement in _statements(_migration().read_text(encoding="utf-8")):
            cur.execute(statement)


def _drop_index(p: Any) -> None:
    with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text(f"DROP INDEX IF EXISTS {INDEX}"))


def _list_ms(app_engine: Any, org: str) -> tuple[float, float]:  # noqa: F811
    """The median execution time of the admin list, and the median JIT time
    inside it, in ms, warm: one run to warm the cache, then five measured
    runs. A plan with a high cost turns JIT on, and its time is not the
    time of the read."""
    _custom(app_engine, org, None, analyze=True)
    runs = [_custom(app_engine, org, None, analyze=True) for _ in range(5)]
    return (statistics.median(r["Execution Time"] for r in runs),
            statistics.median(r.get("JIT", {}).get("Timing", {}).get("Total", 0.0)
                              for r in runs))


class TestTheFile:
    """The shape of the file. No database."""

    def test_the_file_sets_the_lock_timeout_and_builds_one_plain_index(self) -> None:
        """The owner's decision (SW-107b, 2026-11-23): a plain partial index
        with a lock_timeout, never CONCURRENTLY. The old index stays."""
        statements = [" ".join(s.split()) for s in
                      _statements(_migration().read_text(encoding="utf-8"))]
        assert statements == [
            "SET lock_timeout = '5s';",
            f"CREATE INDEX IF NOT EXISTS {INDEX} ON agent_token"
            " (connection_id, expires_at) WHERE used_at IS NULL AND revoked_at IS NULL;",
        ], statements
        assert "CONCURRENTLY" not in _code()
        assert "DROP" not in _code().upper()

    def test_the_splitter_keeps_a_dollar_quote_whole(self) -> None:
        sql = "DO $x$\nBEGIN\n  PERFORM 1;\nEND\n$x$;\n-- note;\nSELECT 2;\n"
        assert _statements(sql) == ["DO $x$\nBEGIN\n  PERFORM 1;\nEND\n$x$;", "SELECT 2;"]

    def test_the_read_names_the_index_keys(self) -> None:
        """The sub-select filters by the connection, the two NULL marks and
        the expiry. A change of the read without the index fails here first."""
        sql = " ".join(_list_sql().split())
        assert "WHERE t.connection_id = c.id" in sql
        assert "AND t.used_at IS NULL AND t.revoked_at IS NULL" in sql
        assert "AND t.expires_at > now()" in sql

    def test_the_numbering_keeps_one_number_for_a_name(self) -> None:
        sql, names = _numbered("SELECT CAST(:a AS uuid), :b, :a, x::text")
        assert sql == "SELECT CAST($1 AS uuid), $2, $1, x::text"
        assert names == ["a", "b"]

    def test_the_check_refuses_a_wrong_plan(self) -> None:
        """The assertion sees a Seq Scan, the old index, a bitmap of the old
        index, and an Index Cond with no expiry. It takes an Index Scan and a
        bitmap of the new index."""
        def plan(*inner: dict) -> dict:
            return {"Node Type": "Sort", "Plans": [
                {"Node Type": "Seq Scan", "Relation Name": "agent_connection",
                 "Plans": list(inner)}]}

        def bitmap(index: str, cond: str) -> tuple[dict, dict]:
            inner = {"Node Type": "Bitmap Index Scan", "Index Name": index,
                     "Index Cond": cond}
            return {"Node Type": "Bitmap Heap Scan", "Relation Name": "agent_token",
                    "Plans": [inner]}, inner

        both = "((connection_id = c.id) AND (expires_at > now()))"
        seq = {"Node Type": "Seq Scan", "Relation Name": "agent_token"}
        old = {"Node Type": "Index Scan", "Relation Name": "agent_token",
               "Index Name": OLD_INDEX, "Index Cond": "(connection_id = c.id)"}
        old_bitmap, _ = bitmap(OLD_INDEX, "(connection_id = c.id)")
        no_expiry = {"Node Type": "Index Scan", "Relation Name": "agent_token",
                     "Index Name": INDEX, "Index Cond": "(connection_id = c.id)"}
        no_expiry_bitmap, _ = bitmap(INDEX, "(connection_id = c.id)")
        for wrong in (seq, old, old_bitmap, no_expiry, no_expiry_bitmap):
            with pytest.raises(AssertionError):
                _assert_uses_the_index(plan(wrong))
        with pytest.raises(AssertionError):
            _assert_uses_the_index(plan())
        with pytest.raises(AssertionError):
            _assert_uses_the_index(plan(seq, bitmap(INDEX, both)[0]))
        good = {"Node Type": "Index Scan", "Relation Name": "agent_token",
                "Index Name": INDEX, "Index Cond": both}
        assert _assert_uses_the_index(plan(good)) is good
        heap, inner = bitmap(INDEX, both)
        assert _assert_uses_the_index(plan(heap)) is inner


@_DB_GATE
class TestTheIndexOnARealDatabase:

    def test_the_seed_is_real(self, world):
        [row] = _rows(world.p, (
            "SELECT count(DISTINCT t.connection_id) AS conns,"
            " count(DISTINCT t.organization_id) AS orgs,"
            " count(*) FILTER (WHERE t.used_at IS NOT NULL) AS spent,"
            " count(*) FILTER (WHERE t.used_at IS NULL AND t.revoked_at IS NULL"
            "   AND t.expires_at <= now()) AS expired,"
            " count(*) FILTER (WHERE t.revoked_at IS NOT NULL) AS revoked,"
            " count(*) FILTER (WHERE t.used_at IS NULL AND t.revoked_at IS NULL"
            "   AND t.expires_at > now()) AS live"
            " FROM agent_token t JOIN agent_connection c ON c.id = t.connection_id"
            " WHERE c.client_id = :tag"), tag=world.tag)
        conns = 2 * CONNECTIONS_PER_ORG
        assert (row.conns, row.orgs) == (conns, 2), row
        assert row.spent == conns * HISTORY, row
        assert row.expired == conns * HISTORY, row
        assert row.revoked == conns * REVOKED_PER_CONNECTION, row
        assert row.live == conns * 2, row

    def test_the_index_is_a_valid_partial_index(self, world):
        row = _index_row(world.p)
        assert (row.indisvalid, row.indisready, row.indisunique) == (True, True, False)
        assert row.definition == DEFINITION

    def test_the_old_index_stays(self, world):
        """The revokes and the box rotation read every row of a connection,
        so they still need ``idx_agent_token_connection``."""
        row = _index_row(world.p, OLD_INDEX)
        assert (row.indisvalid, row.indisready) == (True, True)

    def test_the_app_role_is_bound_by_rls(self, world, app_engine):  # noqa: F811
        """The role of the plans is not BYPASSRLS, ``agent_connection`` has
        FORCE RLS, and the bound tenant sees its own connections only."""
        with app_engine.connect() as c, c.begin():
            _bind(c, world.org)
            role = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles"
                " WHERE rolname = current_user")).one()
            table = c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
                " WHERE oid = to_regclass('agent_connection')")).one()
            orgs = c.execute(text(
                "SELECT DISTINCT CAST(organization_id AS text) FROM agent_connection"
                " WHERE client_id = :tag"), {"tag": world.tag}).scalars().all()
        assert tuple(role) == (False, False)
        assert tuple(table) == (True, True)
        assert orgs == [world.org]

    @pytest.mark.parametrize("who", ["admin", "member"])
    def test_the_list_uses_the_index(self, world, app_engine, who):  # noqa: F811
        member = None if who == "admin" else world.members[world.org][0]
        _assert_uses_the_index(_custom(app_engine, world.org, member)["Plan"])

    @pytest.mark.parametrize("who", ["admin", "member"])
    def test_the_generic_plan_uses_the_index(self, world, app_engine, who):  # noqa: F811
        member = None if who == "admin" else world.members[world.org][0]
        _assert_uses_the_index(_generic(app_engine, world.org, member)["Plan"])

    @pytest.mark.parametrize("kind", ["custom", "generic"])
    def test_the_read_visits_the_live_rows_only(self, world, app_engine, kind):  # noqa: F811
        """EXPLAIN ANALYZE: for each connection, the index gives two rows at
        most. A spent, revoked or expired row never reaches the heap."""
        explain = _custom if kind == "custom" else _generic
        plan = explain(app_engine, world.org, None, analyze=True)["Plan"]
        _assert_uses_the_index(plan)
        for node in _token_scans(plan):
            assert node["Actual Loops"] == CONNECTIONS_PER_ORG, node
            assert float(node["Actual Rows"]) <= 2, node
            assert int(node.get("Rows Removed by Filter", 0)) == 0, node
            assert int(node.get("Rows Removed by Index Recheck", 0)) == 0, node

    @pytest.mark.parametrize("org_key", ["org", "org_b"])
    def test_the_list_answer_is_unchanged(self, world, app_engine, org_key):  # noqa: F811
        """Each connection's ``token_scopes`` is the scope of its live access
        row and of its live refresh row. No dead row leaks in."""
        org = getattr(world, org_key)
        with app_engine.connect() as c, c.begin():
            _bind(c, org)
            got = {row.id: sorted(row.token_scopes) for row in c.execute(
                text(_list_sql()), {"org": org, "member": None})
                if row.id in world.expected[org]}
        assert got == world.expected[org]

    def test_the_index_makes_the_list_fast(self, world, app_engine):  # noqa: F811
        """The list time before and after the index, and the build time of
        the index on the seeded table. ``-s`` prints them for the PR."""
        p = world.p
        _drop_index(p)
        try:
            before, jit_before = _list_ms(app_engine, world.org)
        finally:
            # The file restores the index, also when the measure fails.
            started = time.perf_counter()
            _run_file(p)
            build = (time.perf_counter() - started) * 1000
        after, jit_after = _list_ms(app_engine, world.org)
        RESULTS.update({"list_before_ms": before, "jit_before_ms": jit_before,
                        "list_after_ms": after, "jit_after_ms": jit_after,
                        "build_ms": build})
        print(f"\n[t1869] history={HISTORY}: list before {before:.3f} ms"
              f" (JIT {jit_before:.3f}), after {after:.3f} ms (JIT {jit_after:.3f}),"
              f" build {build:.1f} ms")
        assert after < before, RESULTS

    def test_the_file_runs_twice(self, world, app_engine):  # noqa: F811
        """Idempotent (R6): the runner tries a whole file again on a lock
        timeout. The file builds the index from nothing, then a second run
        changes nothing. The read still uses the index."""
        p = world.p
        _drop_index(p)
        for _ in range(2):
            _run_file(p)
            row = _index_row(p)
            assert (row.indisvalid, row.indisready, row.indisunique) == (True, True, False)
            assert row.definition == DEFINITION
        [count] = _rows(p, "SELECT count(*) AS n FROM pg_indexes WHERE indexname = :n", n=INDEX)
        assert count.n == 1
        _assert_uses_the_index(_generic(app_engine, world.org, None)["Plan"])

    @pytest.mark.skipif(not FULL, reason=(
        "The full history (17,000 rows of each kind per connection, about one"
        " million rows) needs a disk-backed slot. Run it with"
        " METORITE_SCRATCH_TMPFS=0 R8RUN_FRESH=1 ~/lanes/r8run."))
    def test_the_full_history_case(self, world, app_engine):  # noqa: F811
        """With 17,000 rows of each kind per connection, the plan still uses
        the index and visits the live rows only."""
        assert HISTORY == 17_000
        for explain in (_custom, _generic):
            plan = explain(app_engine, world.org, None, analyze=True)["Plan"]
            _assert_uses_the_index(plan)
            for node in _token_scans(plan):
                assert float(node["Actual Rows"]) <= 2, node
