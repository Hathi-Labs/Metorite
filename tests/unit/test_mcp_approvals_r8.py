"""R8 — "approved once" for an MCP operation, on a REAL Postgres (task 6229, item 38).

Spec: ``project-docs/specs/agent_architecture.md`` §12.2, WS-8c item 38.
Migration 770 (``mcp_call_approvals``). Code: ``orchestrator/mcp_approvals.py``
(the store) and ``gateway/routes/mcp_approvals.py`` (list and withdraw).

What this proves, as the NON-privileged role with the phase 4 policies:

1. The migration runs again, and the table holds ENABLE and FORCE RLS.
2. Org B reads no row of org A, an unbound session reads none, and a write
   stamped with another org is refused.
3. The store: ``remember`` then ``is_remembered`` is True. Another member,
   another operation and another server identity read False.
4. A new approval updates the row: it resets the dates and clears the withdraw.
5. An expired row and a withdrawn row read False.
6. The list shows the member's OWN active rows only.
7. A withdraw of a row of another member answers 404, and the row stays.
   A withdraw of an own row works once, and then the list is empty.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.

Mutations (R7), each seen to turn a named test red:

* M1. ``_ACTIVE`` without ``member_email = :member``: test 3.
* M2. ``_WITHDRAW`` without ``member_email = :member``: test 7.
* M3. ``_LIST`` without ``member_email = :member``: test 6.
* M4. The FORCE line of the migration removed: test 1.
"""
from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("asyncpg")

from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_REPO = Path(__file__).resolve().parents[2]
ALICE, BOB = "alice@r8-approvals.test", "bob@r8-approvals.test"
OWNER = SimpleNamespace(url="https://mcp.r8.test/mcp")
MOVED = SimpleNamespace(url="https://mcp.elsewhere.test/mcp")


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_mcp_approvals_r8.py" in r8_lists.must_run()


def _migration() -> Path:
    return _REPO / "infra" / "postgres" / "770_mcp_call_approvals.sql"


@pytest.fixture
def seams(promoted, monkeypatch):  # noqa: F811
    """The store and the routes open sessions of the APP role, bound as
    ``tenant_session`` binds them."""
    from contextlib import asynccontextmanager

    from gateway.routes import mcp_approvals as routes
    from orchestrator import mcp_approvals as store

    url = promoted.app_url.set(drivername="postgresql+asyncpg")
    engine = create_async_engine(url, poolclass=NullPool)
    bound: dict[str, str] = {"org": ""}

    @asynccontextmanager
    async def session(org: str | None = None):
        tenant = org or bound["org"]
        async with engine.connect() as conn, conn.begin():
            await conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                               {"t": tenant})
            yield conn

    monkeypatch.setattr(store, "_session", session)
    monkeypatch.setattr(routes, "tenant_session", lambda: session())
    with promoted.admin_engine.begin() as conn:
        conn.execute(text("DELETE FROM mcp_call_approvals"))
    yield SimpleNamespace(p=promoted, bound=bound, store=store, routes=routes)
    with promoted.admin_engine.begin() as conn:
        conn.execute(text("DELETE FROM mcp_call_approvals"))


def _user(org: str, email: str) -> SimpleNamespace:
    return SimpleNamespace(email=email, organization_id=org)


def _admin(w, sql: str, **params):
    with w.p.admin_engine.begin() as conn:
        return conn.execute(text(sql), params)


def _row(w, org: str, member: str):
    with w.p.admin_engine.connect() as conn:
        return conn.execute(text(
            "SELECT * FROM mcp_call_approvals WHERE organization_id = CAST(:o AS uuid) "
            "AND member_email = :m"), {"o": org, "m": member}).mappings().first()


# ── 1 and 2: the table and its isolation ────────────────────────────────────


def test_the_migration_runs_again_and_the_table_holds_force_rls(promoted) -> None:  # noqa: F811
    sql = _migration().read_text(encoding="utf-8")
    raw = promoted.admin_engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute(sql)
        raw.commit()
    finally:
        raw.close()
    with promoted.admin_engine.connect() as conn:
        flags = conn.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = to_regclass('mcp_call_approvals')")).one()
        policies = conn.execute(text(
            "SELECT count(*) FROM pg_policies WHERE tablename = 'mcp_call_approvals'")).scalar()
    assert tuple(flags) == (True, True)
    assert policies == 1


def test_another_org_and_an_unbound_session_read_no_row(promoted, app_engine) -> None:  # noqa: F811
    with promoted.admin_engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO mcp_call_approvals (organization_id, member_email, server, "
            "server_identity, operation, expires_at) VALUES (CAST(:o AS uuid), :m, 's', 'i', "
            "'op', now() + interval '1 day')"), {"o": promoted.org_a, "m": ALICE})
    try:
        def seen(org: str | None) -> int:
            eng = create_engine(promoted.app_url, poolclass=NullPool)
            try:
                with eng.begin() as conn:
                    if org is not None:
                        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
                    return conn.execute(text("SELECT count(*) FROM mcp_call_approvals")).scalar()
            finally:
                eng.dispose()

        assert seen(promoted.org_a) == 1
        assert seen(promoted.org_b) == 0
        assert seen(None) == 0
        with pytest.raises(DBAPIError, match="row-level security"), app_engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                         {"t": promoted.org_b})
            conn.execute(text(
                "INSERT INTO mcp_call_approvals (organization_id, member_email, server, "
                "server_identity, operation, expires_at) VALUES (CAST(:o AS uuid), :m, 's', "
                "'i', 'op', now())"), {"o": promoted.org_a, "m": ALICE})
    finally:
        with promoted.admin_engine.begin() as conn:
            conn.execute(text("DELETE FROM mcp_call_approvals"))


# ── 3 to 5: the store ───────────────────────────────────────────────────────


async def test_remember_then_read_by_member_operation_and_identity(seams) -> None:
    w, a = seams, seams.p.org_a
    assert await w.store.remember(a, ALICE, OWNER, "Shaurrya", "op1", "List the invoices")
    assert await w.store.is_remembered(a, ALICE, OWNER, "op1") is True
    assert await w.store.is_remembered(a, BOB, OWNER, "op1") is False
    assert await w.store.is_remembered(a, ALICE, OWNER, "op2") is False
    assert await w.store.is_remembered(a, ALICE, MOVED, "op1") is False
    assert await w.store.is_remembered(seams.p.org_b, ALICE, OWNER, "op1") is False
    row = _row(w, a, ALICE)
    assert (row["server"], row["label"], row["operation"]) == (
        "Shaurrya", "List the invoices", "op1")
    assert row["expires_at"] - row["approved_at"] == __import__("datetime").timedelta(days=30)


async def test_a_new_approval_updates_the_row_and_clears_the_withdraw(seams) -> None:
    w, a = seams, seams.p.org_a
    await w.store.remember(a, ALICE, OWNER, "Shaurrya", "op1", "One")
    _admin(w, "UPDATE mcp_call_approvals SET withdrawn_at = now(), "
              "approved_at = now() - interval '20 days', "
              "expires_at = now() + interval '1 day'")
    assert await w.store.is_remembered(a, ALICE, OWNER, "op1") is False
    await w.store.remember(a, ALICE, OWNER, "Shaurrya", "op1", "Two")
    row = _row(w, a, ALICE)
    assert row["withdrawn_at"] is None and row["label"] == "Two"
    assert row["expires_at"] - row["approved_at"] == __import__("datetime").timedelta(days=30)
    assert _admin(w, "SELECT count(*) FROM mcp_call_approvals").scalar() == 1
    assert await w.store.is_remembered(a, ALICE, OWNER, "op1") is True


async def test_an_expired_row_reads_false(seams) -> None:
    w, a = seams, seams.p.org_a
    await w.store.remember(a, ALICE, OWNER, "Shaurrya", "op1", "One")
    _admin(w, "UPDATE mcp_call_approvals SET expires_at = now() - interval '1 second'")
    assert await w.store.is_remembered(a, ALICE, OWNER, "op1") is False


# ── 6 and 7: the routes ─────────────────────────────────────────────────────


async def test_the_list_shows_the_members_own_active_rows_only(seams) -> None:
    w, a = seams, seams.p.org_a
    w.bound["org"] = a
    await w.store.remember(a, ALICE, OWNER, "Shaurrya", "op1", "One")
    await w.store.remember(a, ALICE, OWNER, "Shaurrya", "op2", "Two")
    await w.store.remember(a, BOB, OWNER, "Shaurrya", "op3", "Three")
    _admin(w, "UPDATE mcp_call_approvals SET expires_at = now() - interval '1 day' "
              "WHERE operation = 'op2'")
    out = await w.routes.list_approvals(_user(a, ALICE))
    assert [r["operation"] for r in out["approvals"]] == ["op1"]
    assert set(out["approvals"][0]) == {
        "id", "server", "label", "operation", "approved_at", "expires_at"}
    bob = await w.routes.list_approvals(_user(a, BOB))
    assert [r["operation"] for r in bob["approvals"]] == ["op3"]
    w.bound["org"] = w.p.org_b
    assert (await w.routes.list_approvals(_user(w.p.org_b, ALICE)))["approvals"] == []


async def test_a_withdraw_needs_the_same_member_and_the_same_org(seams) -> None:
    from fastapi import HTTPException

    w, a = seams, seams.p.org_a
    w.bound["org"] = a
    await w.store.remember(a, ALICE, OWNER, "Shaurrya", "op1", "One")
    mine = (await w.routes.list_approvals(_user(a, ALICE)))["approvals"][0]["id"]
    for who, org in ((BOB, a), (ALICE, w.p.org_b)):
        w.bound["org"] = org
        with pytest.raises(HTTPException) as err:
            await w.routes.withdraw_approval(mine, _user(org, who))
        assert err.value.status_code == 404
    assert _row(w, a, ALICE)["withdrawn_at"] is None
    w.bound["org"] = a
    with pytest.raises(HTTPException) as err:
        await w.routes.withdraw_approval("not-a-uuid", _user(a, ALICE))
    assert err.value.status_code == 404
    with pytest.raises(HTTPException) as err:
        await w.routes.withdraw_approval(str(uuid.uuid4()), _user(a, ALICE))
    assert err.value.status_code == 404
    assert (await w.routes.withdraw_approval(mine, _user(a, ALICE)))["withdrawn"] is True
    assert _row(w, a, ALICE)["withdrawn_at"] is not None
    assert (await w.routes.list_approvals(_user(a, ALICE)))["approvals"] == []
    assert await w.store.is_remembered(a, ALICE, OWNER, "op1") is False
    with pytest.raises(HTTPException) as err:
        await w.routes.withdraw_approval(mine, _user(a, ALICE))
    assert err.value.status_code == 404
