"""WS-STU I10a-1 — the ``broken`` row of a connection, with no database.

Spec: ``project-docs/specs/ai_studio_rows/I10a.md`` and ``ai_studio.md`` §8.1
rule 8. Code: the hook ``connections/store._on_break``, ``attention.on_break``,
the clear in ``attention.clear_on_connect``, ``resolve.named_in_org`` and the
migration of the partial unique index (found by content). The R8 twin is
``tests/unit/test_studio_connection_break_r8.py``.

The checks here:

1. The hook. With the gate off, it sends no statement. It acts only for an
   org row that is not ``connected``, or that went. It reads the org and the
   provider from the row, runs in a savepoint, and never raises.
2. The writers. With the gate off, ``mark_needs_reconnect``,
   ``mark_needs_reset`` and ``delete`` send one statement and read no row.
3. ``attention.on_break``. It takes the lock first. A provider that is still
   met, or that no live org install names, writes no row. A session with no
   bound tenant raises.
4. The source. Each of the eight writers calls the hook once, and no other
   function does. The hook reads the gate before the savepoint. The conflict
   target equals the index of the migration. The clear and the break take
   one lock.
5. ``named_in_org``. Its SQL starts from the same text as ``INSTALLS_SQL``,
   at org scope, with a version. A manifest of a wrong shape names nothing.
6. The R8 twin is in the ``must_run`` list.
7. The keyword ``break_hook`` (I10a-2a, task 5180). ``set_status`` and
   ``save_headers`` take it keyword-only, default ``True``, and call the hook
   only when it holds. ``mcp.save`` and ``mcp.save_link`` pass True only for
   a row that was ``connected`` before the write. ``migrate_legacy`` passes
   False. No other caller of the two writers passes it.

**R7.** M1: drop the gate check from ``_on_break``. Check 1 goes red. M2:
change the conflict target of ``_BROKEN_SQL``. Check 4 goes red. M3: drop
the org filter of ``_CLEAR_SQL``. Check 4 goes red. FORCE RLS still binds
the R8 run, so the R8 check c stays green there: the filter is a second
layer, and check 4 is its fence.
"""

from __future__ import annotations

import ast
import asyncio
import re
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.connections import attention
from gateway.connections import store as conn_store
from gateway.package_host import resolve

ROOT = Path(__file__).resolve().parents[2]
ORG = str(uuid.uuid4())
OTHER = str(uuid.uuid4())
STORE = ROOT / "apps/services/gateway/gateway/connections/store.py"
MCP = ROOT / "apps/services/gateway/gateway/connections/mcp.py"
TABLE = "integration_attention"
#: The eight writers of the registry that can leave an org row not ``connected``.
WRITERS = {"set_status", "mark_needs_reconnect", "mark_needs_reset", "disconnect", "delete", "delete_by_id",
           "save_headers", "update_oauth_public"}


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _conn(*, status: str = "needs_reconnect", scope: str = "org", org: str = ORG,
          provider: str = "mcp:tally") -> conn_store.Connection:
    now = datetime(2026, 12, 4, tzinfo=UTC)
    return conn_store.Connection(
        id=str(uuid.uuid4()), organization_id=org, provider=provider, owning_app="integrations",
        scope_kind=scope, member_email="ben@i10a.test" if scope == "member" else None,
        status=status, provider_meta={}, scopes=(), connected_by=None, last_sync_at=None,
        last_error=None, created_at=now, updated_at=now)


class _Db:
    """A session that records each savepoint and each statement."""

    def __init__(self, fail: bool = False, bound: bool = True, row: Any = None) -> None:
        self.events: list[str] = []
        self.params: list[dict[str, Any]] = []
        self.fail = fail
        self.bound = bound
        self.row = row
        self.read = 0

    @asynccontextmanager
    async def _nested(self) -> Any:
        self.events.append("savepoint")
        try:
            yield self
        except Exception:
            self.events.append("rollback to savepoint")
            raise

    def begin_nested(self) -> Any:
        return self._nested()

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> Any:
        self.events.append(str(stmt))
        self.params.append(dict(params or {}))
        if self.fail:
            raise RuntimeError("the statement failed: secret-value")
        db = self

        class _R:
            rowcount = 1

            def first(self) -> Any:
                db.read += 1
                if "pg_advisory_xact_lock" in str(stmt):
                    return (db.bound, None)
                return db.row
        return _R()


@pytest.fixture
def hook(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """A stand-in for ``attention.on_break``: each call as (org, provider)."""
    calls: list[tuple[str, str]] = []

    async def on_break(db: Any, org: str, provider: str) -> bool:
        calls.append((org, provider))
        await db.execute("on_break", {})
        return True

    monkeypatch.setattr(attention, "on_break", on_break)
    return calls


# ── 1. The hook ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("value", ["", OTHER], ids=["empty", "another-org"])
def test_with_the_gate_off_the_hook_sends_no_statement(
    monkeypatch: pytest.MonkeyPatch, hook: list[Any], value: str,
) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", value)
    for conn, removed in ((_conn(), False), (_conn(status="connected"), True)):
        db = _Db()
        _run(conn_store._on_break(db, conn, removed=removed))
        assert db.events == [] and hook == []


@pytest.mark.parametrize("conn,removed", [
    (None, False),
    (None, True),
    (_conn(status="connected"), False),
    (_conn(scope="member"), False),
    (_conn(scope="member"), True),
])
def test_the_hook_acts_only_for_an_org_row_that_left_connected(
    monkeypatch: pytest.MonkeyPatch, hook: list[Any], conn: Any, removed: bool,
) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*")
    db = _Db()
    _run(conn_store._on_break(db, conn, removed=removed))
    assert db.events == [] and hook == []


@pytest.mark.parametrize("conn,removed", [
    (_conn(status="needs_reconnect"), False),
    (_conn(status="needs_reset"), False),
    (_conn(status="disconnected"), False),
    (_conn(status="connected"), True),
])
def test_an_org_row_that_left_connected_calls_on_break_in_a_savepoint(
    monkeypatch: pytest.MonkeyPatch, hook: list[Any], conn: Any, removed: bool,
) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", ORG)
    db = _Db()
    _run(conn_store._on_break(db, conn, removed=removed))
    assert db.events == ["savepoint", "on_break"]
    # The org and the provider come from the row.
    assert hook == [(ORG, "mcp:tally")]


def test_a_failed_break_never_raises_and_logs_the_class_only(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*")
    db = _Db(fail=True)
    _run(conn_store._on_break(db, _conn()))
    assert db.events[0] == "savepoint" and db.events[-1] == "rollback to savepoint"
    assert "secret-value" not in caplog.text


def test_a_failed_break_keeps_the_write_of_the_writer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``set_status`` returns its row although the hook failed."""
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*")
    row = _conn()

    class _Row:
        def __getattr__(self, key: str) -> Any:
            return getattr(row, key)

    async def boom(db: Any, org: str, provider: str) -> bool:
        raise RuntimeError("secret-value")

    monkeypatch.setattr(attention, "on_break", boom)
    db = _Db(row=_Row())
    got = _run(conn_store.set_status(db, ORG, row.id, "needs_reconnect", "expired"))
    assert got is not None and got.status == "needs_reconnect"
    assert db.events[-1] == "rollback to savepoint"


# ── 2. The writers with the gate off ───────────────────────────────────────


def test_with_the_gate_off_three_writers_send_one_statement_and_read_no_row(
    monkeypatch: pytest.MonkeyPatch, hook: list[Any],
) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    for call in (
        lambda db: conn_store.mark_needs_reconnect(db, ORG, str(uuid.uuid4()), "expired"),
        lambda db: conn_store.mark_needs_reset(db, ORG, str(uuid.uuid4())),
    ):
        db = _Db()
        _run(call(db))
        assert len(db.events) == 1 and db.read == 0
    db = _Db(row=object())
    assert _run(conn_store.delete(db, ORG, "mcp:tally", "integrations")) is True
    assert len(db.events) == 1 and db.read == 1 and hook == []


def test_the_writers_of_a_break_return_the_row() -> None:
    for sql in (conn_store._NEEDS_RECONNECT_SQL, conn_store._NEEDS_RESET_SQL,
                conn_store._DELETE_SQL):
        assert sql.endswith(f"RETURNING {conn_store._PUBLIC_COLUMNS}"), sql
        assert "credentials_encrypted" not in sql.split("RETURNING")[1]


# ── 3. attention.on_break ──────────────────────────────────────────────────


@pytest.fixture
def checks(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"met": {}, "named": True, "order": []}

    async def met_providers(db: Any, org: str, member: str) -> Any:
        state["order"].append(("met", org, member))
        return state["met"], {}

    async def named_in_org(db: Any, provider: str) -> bool:
        state["order"].append(("named", provider))
        return state["named"]

    monkeypatch.setattr(conn_store, "met_providers", met_providers)
    monkeypatch.setattr(resolve, "named_in_org", named_in_org)
    return state


def test_on_break_takes_the_lock_then_checks_then_writes(checks: dict[str, Any]) -> None:
    db = _Db(row=("id",))
    assert _run(attention.on_break(db, ORG, "mcp:tally")) is True
    assert "pg_advisory_xact_lock" in db.events[0]
    assert db.params[0] == {"provider": "mcp:tally"}
    assert checks["order"] == [("met", ORG, ""), ("named", "mcp:tally")]
    assert db.events[1] == attention._BROKEN_SQL
    assert db.params[1] == {"org": ORG, "provider": "mcp:tally"}


def test_on_break_of_a_provider_that_is_still_met_writes_no_row(checks: dict[str, Any]) -> None:
    checks["met"] = {"mcp:tally": (frozenset(),)}
    db = _Db(row=("id",))
    assert _run(attention.on_break(db, ORG, "mcp:tally")) is False
    assert len(db.events) == 1 and checks["order"] == [("met", ORG, "")]


def test_on_break_of_a_provider_that_no_install_names_writes_no_row(
    checks: dict[str, Any],
) -> None:
    checks["named"] = False
    db = _Db(row=("id",))
    assert _run(attention.on_break(db, ORG, "mcp:tally")) is False
    assert len(db.events) == 1


def test_a_second_break_returns_false(checks: dict[str, Any]) -> None:
    db = _Db(row=None)
    assert _run(attention.on_break(db, ORG, "mcp:tally")) is False


def test_on_break_with_no_bound_tenant_raises(checks: dict[str, Any]) -> None:
    db = _Db(bound=False)
    with pytest.raises(ValueError):
        _run(attention.on_break(db, ORG, "mcp:tally"))
    assert len(db.events) == 1 and checks["order"] == []


# ── 4. The source ──────────────────────────────────────────────────────────


def _functions(path: Path) -> dict[str, ast.AsyncFunctionDef | ast.FunctionDef]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name: n for n in tree.body if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef)}


def _calls(fn: ast.AST) -> list[str]:
    return [ast.unparse(n.func) for n in ast.walk(fn) if isinstance(n, ast.Call)]


def test_each_of_the_eight_writers_calls_the_hook_and_no_other_function_does() -> None:
    funcs = _functions(STORE)
    callers = {name for name, fn in funcs.items() if "_on_break" in _calls(fn)}
    assert callers == WRITERS
    for name in WRITERS:
        assert _calls(funcs[name]).count("_on_break") == 1, name


def test_the_hook_reads_the_row_then_the_gate_then_opens_a_savepoint() -> None:
    fn = _functions(STORE)["_on_break"]
    src = ast.unparse(fn)
    scope = src.index("conn.scope_kind != SCOPE_ORG")
    status = src.index("conn.status == STATUS_CONNECTED and (not removed)")
    gate = src.index("connection_gate_on(conn.organization_id)")
    nested = src.index("db.begin_nested()")
    write = src.index("attention.on_break(db, conn.organization_id, conn.provider)")
    assert scope < gate and status < gate < nested < write
    tries = [n for n in ast.walk(fn) if isinstance(n, ast.Try)]
    assert len(tries) == 1
    assert [ast.unparse(h.type) for h in tries[0].handlers] == ["Exception"]
    assert "type(exc).__name__" in ast.unparse(tries[0].handlers[0])


def _index_migration() -> str:
    """The file that adds the index of the break, found by content (R1)."""
    found = [p for p in (ROOT / "infra/postgres").glob("[0-9]*_*.sql")
             if "integration_attention_broken_uq" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0].read_text(encoding="utf-8")


def test_the_conflict_target_is_the_partial_unique_index() -> None:
    target = re.search(r"ON CONFLICT \(([^)]*)\) WHERE (kind = '\w+') DO NOTHING",
                       attention._BROKEN_SQL)
    assert target is not None
    index = re.search(
        r"CREATE UNIQUE INDEX IF NOT EXISTS integration_attention_broken_uq\s+"
        r"ON integration_attention \(([^)]*)\)\s+WHERE (kind = '\w+');", _index_migration())
    assert index is not None
    assert (target.group(1), target.group(2)) == (index.group(1), index.group(2))
    assert target.group(1) == "organization_id, provider"
    assert target.group(2) == f"kind = '{attention.KIND_BROKEN}'"


def test_the_migration_is_expand_only() -> None:
    sql = _index_migration()
    body = sql.split("BEGIN;", 1)[1]
    assert body.rstrip().endswith("COMMIT;")
    for word in ("DROP ", "ALTER TABLE", "RENAME", "DELETE ", "UPDATE "):
        assert word not in body, word
    assert body.count("CREATE UNIQUE INDEX IF NOT EXISTS") == 1


def test_the_clear_and_the_break_name_the_org_and_take_one_lock() -> None:
    assert "organization_id = CAST(:org AS uuid)" in attention._CLEAR_SQL
    assert f"kind IN ('{attention.KIND_ASK}', '{attention.KIND_BROKEN}')" in attention._CLEAR_SQL
    assert "VALUES (CAST(:org AS uuid), 'broken', :provider)" in attention._BROKEN_SQL
    lock = attention._BROKEN_LOCK
    assert "'integration_broken:'" in lock and "app.tenant_id" in lock
    for fn in ("clear_on_connect", "on_break"):
        src = ast.unparse(_functions(STORE.parent / "attention.py")[fn])
        first = re.search(r"text\((_\w+)\)", src)
        assert first is not None and first.group(1) == "_BROKEN_LOCK", fn


def test_the_clear_takes_the_lock_before_the_delete() -> None:
    db = _Db()
    _run(attention.clear_on_connect(db, ORG, "mcp:tally"))
    assert "pg_advisory_xact_lock" in db.events[0] and db.events[1] == attention._CLEAR_SQL


# ── 5. named_in_org ────────────────────────────────────────────────────────


def test_named_in_org_starts_from_the_text_of_the_install_read() -> None:
    assert resolve.INSTALL_LIVE_FROM_SQL in resolve.INSTALLS_SQL
    assert resolve.INSTALL_LIVE_FROM_SQL in resolve.NAMED_IN_ORG_SQL
    tail = resolve.NAMED_IN_ORG_SQL.split(resolve.INSTALL_LIVE_FROM_SQL, 1)[1]
    assert "package_install.scope_kind = 'org'" in tail
    assert "package_install.version IS NOT NULL" in tail
    assert "app.tenant_id" in resolve.INSTALL_LIVE_FROM_SQL


def test_named_in_org_reads_the_names_of_each_manifest() -> None:
    class _Rows:
        def __init__(self, rows: list[Any]) -> None:
            self.rows = rows

        def all(self) -> list[Any]:
            return self.rows

    class _Fake:
        def __init__(self, rows: list[Any]) -> None:
            self.rows = rows

        async def execute(self, stmt: Any, params: Any = None) -> Any:
            assert str(stmt) == resolve.NAMED_IN_ORG_SQL
            return _Rows(self.rows)

    good = ({"connections": ["zoho", {"name": "mcp:tally", "as": "org"}]},)
    bad = ({"connections": "mcp:tally"},)
    assert _run(resolve.named_in_org(_Fake([good]), "mcp:tally")) is True
    assert _run(resolve.named_in_org(_Fake([good]), "github")) is False
    assert _run(resolve.named_in_org(_Fake([bad, (None,)]), "mcp:tally")) is False
    assert _run(resolve.named_in_org(_Fake([]), "mcp:tally")) is False


# ── 6. The R8 twin runs in CI ──────────────────────────────────────────────


def test_the_r8_twin_is_in_the_must_run_list() -> None:
    from tests.unit import _r8_lists as r8_lists

    assert "tests/unit/test_studio_connection_break_r8.py" in r8_lists.must_run()


# ── 7. The keyword break_hook (I10a-2a) ────────────────────────────────────


def test_two_writers_take_break_hook_keyword_only_with_default_true() -> None:
    funcs = _functions(STORE)
    for name in ("set_status", "save_headers"):
        args = funcs[name].args
        kw = [a.arg for a in args.kwonlyargs]
        assert "break_hook" in kw, name
        default = args.kw_defaults[kw.index("break_hook")]
        assert isinstance(default, ast.Constant) and default.value is True, name
        guards = [n for n in ast.walk(funcs[name]) if isinstance(n, ast.If)
                  and ast.unparse(n.test) == "break_hook"]
        assert len(guards) == 1, name
        assert [ast.unparse(c.value.value.func) for c in guards[0].body
                if isinstance(c, ast.Expr) and isinstance(c.value, ast.Await)] == ["_on_break"]


def _break_hook_args(path: Path) -> dict[str, list[str]]:
    """Each function of *path* that passes ``break_hook``, with the values."""
    out: dict[str, list[str]] = {}
    for name, fn in _functions(path).items():
        for n in ast.walk(fn):
            if isinstance(n, ast.Call):
                for k in n.keywords:
                    if k.arg == "break_hook":
                        out.setdefault(name, []).append(ast.unparse(k.value))
    return out


def test_only_the_new_row_writers_of_mcp_pass_break_hook() -> None:
    was_connected = "locked is not None and locked[0].status == store.STATUS_CONNECTED"
    assert _break_hook_args(MCP) == {
        "migrate_legacy": ["False"],
        "save": [was_connected],
        "save_link": [was_connected],
    }
    gateway = ROOT / "apps/services/gateway/gateway"
    others = [str(p.relative_to(ROOT)) for p in gateway.rglob("*.py")
              if p not in (MCP, STORE) and "break_hook" in p.read_text(encoding="utf-8")]
    assert others == []
