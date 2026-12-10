"""FORGE-3 (task 5956): the start order of Metorite Forge (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §4.3, §4.4, §4.5 and §14.2
FORGE-3 (Done when). Migration: the file that creates ``pm_agent_run_starts``,
found by its CONTENT, never by number (R1).

The R8 tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds. The world is the one of
``test_agent_runs_r8.py``: org A with a member, a task and a live connection,
and org B with its own. This file adds one machine record (a seat) for each
connection that it uses.

Run::

    ~/lanes/r8run uv run pytest tests/unit/test_forge_starts_r8.py -v -rxs

Without the database every R8 test SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py``.

* M1. ``S`` drops the 409 guard (the own open run and the ``created`` test).
  ``test_one_order_for_one_task_and_a_second_gets_409``.
* M2. ``S`` drops ``_require_forge`` from a route.
  ``test_with_the_flag_off_each_route_is_404``.
* M3. The migration drops FORCE RLS.
  ``test_the_table_has_force_rls_and_the_role_cannot_bypass_it``.
* M4. ``S`` reads the stored state, with no derived ``cancelled``.
  ``test_an_order_24_hours_old_reads_cancelled``.
* M5. ``S`` sends the text as it is. ``test_a_start_with_no_text_gets_the_wish``.
"""

from __future__ import annotations

import inspect
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import agent_run_starts as starts
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit.test_agent_runs_r8 import (  # noqa: F401 — fixtures
    _count,
    _principal,
    _seed_connection,
    _session,
    w,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]


def _route(task: str) -> str:
    return f"/projects/tasks/{task}/starts"


def _migration() -> str:
    found = [p.read_text(encoding="utf-8")
             for p in (_ROOT / "infra" / "postgres").glob("[0-9]*.sql")
             if "CREATE TABLE IF NOT EXISTS pm_agent_run_starts" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, len(found)
    return found[0]


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic
# ═══════════════════════════════════════════════════════════════════════════


class TestTheShape:

    def test_the_body_names_no_member_and_no_org(self) -> None:
        """R5. The member and the tenant come from the session."""
        assert set(starts.StartOrderIn.model_fields) == {"connection_id", "text", "agent"}

    def test_the_migration_holds_the_states_and_force_rls(self) -> None:
        sql = _migration()
        for state in starts.START_STATES:
            assert f"'{state}'" in sql
        assert "ALTER TABLE pm_agent_run_starts FORCE  ROW LEVEL SECURITY" in sql
        assert "WHERE state IN ('waiting', 'taken', 'running', 'stopping')" in sql
        assert sql.count("CREATE UNIQUE INDEX") == 1

    def test_the_migration_is_expand_only(self) -> None:
        body = "\n".join(ln for ln in _migration().splitlines() if not ln.startswith("--"))
        for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "DELETE FROM",
                     "ALTER TABLE pm_agent_runs", "ALTER TABLE pm_tasks"):
            assert word not in body, word
        assert not re.search(r"^\s*UPDATE\s", body, re.MULTILINE), "the file writes no row"

    def test_the_run_opens_by_the_member_start(self) -> None:
        """The route calls the one member start and copies none of it."""
        source = inspect.getsource(starts.post_start_order)
        assert "agent_runs.start_agent_run(" in source
        assert "INSERT INTO pm_agent_runs" not in inspect.getsource(starts)


# ═══════════════════════════════════════════════════════════════════════════
# R8: the world
# ═══════════════════════════════════════════════════════════════════════════


def seat(p: Any, org: str, member: str, connection: str) -> str:
    """One machine record (a seat) of *member* on *connection*."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO agent_box_health (organization_id, connection_id, member_email)"
            " VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :m) ON CONFLICT DO NOTHING"),
            {"o": org, "c": connection, "m": member})
    return connection


@pytest.fixture
def f(w, monkeypatch):  # noqa: F811 — a fixture
    """The world of the agent runs, with a seat for each connection, the
    flag on, and no order of the last test."""
    if getattr(w, "forge3", None) is None:
        p = w.p
        w.seat_a = seat(p, p.org_a, w.a_email, w.conn_a)
        w.seat_b = seat(p, p.org_b, "ea12-b@runs-r8.test", w.conn_b)
        w.conn_c = _seed_connection(p, p.org_a, w.c_email)
        w.seat_c = seat(p, p.org_a, w.c_email, w.conn_c)
        # A live connection of A with no machine record.
        w.bare_a = _seed_connection(p, p.org_a, w.a_email)
        w.m_email = "ea12-m@runs-r8.test"
        w.conn_m = _seed_connection(p, p.org_a, w.m_email)
        w.seat_m = seat(p, p.org_a, w.m_email, w.conn_m)
        w.forge3 = True
    monkeypatch.setattr(get_settings(), "forge_orgs", "*")
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_run_starts"))
    return w


async def order(call: Any, who: Any, task: str, connection: str, **body: Any) -> Any:
    return await call(who, "POST", _route(task), {"connection_id": connection, **body})


# ═══════════════════════════════════════════════════════════════════════════
# R8
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
class TestTheStartOrder:

    async def test_the_table_has_force_rls_and_the_role_cannot_bypass_it(
            self, f, app_engine) -> None:  # noqa: F811
        with app_engine.connect() as c:
            role = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )).first()
            forced = c.execute(text(
                "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class"
                " WHERE relname = 'pm_agent_run_starts'")).scalar()
        assert role is not None and not role[0] and not role[1]
        assert forced is True

    async def test_one_order_for_one_task_and_a_second_gets_409(self, f) -> None:
        async with _session(f.p) as call:
            first = await order(call, f.a, f.task_a, f.seat_a, agent="claude")
            second = await order(call, f.a, f.task_a, f.seat_a)
        assert first.status_code == 201, first.text
        got = first.json()
        assert got["run"]["status"] == "created"
        assert got["start"]["state"] == "waiting"
        assert got["start"]["run_id"] == got["run"]["id"]
        assert got["start"]["seat_connection_id"] == f.seat_a
        assert got["start"]["member_email"] == f.a_email
        assert got["start"]["agent"] == "claude"
        assert got["start"]["kind"] == "work"
        assert second.status_code == 409, second.text
        assert second.json()["detail"]["error"] == starts.START_EXISTS
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        # The 409 wrote no second prompt on the open run.
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_activities"
                           " WHERE type = 'prompt'") == 1

    async def test_another_member_on_a_held_task_gets_409(self, f) -> None:
        async with _session(f.p) as call:
            first = await order(call, f.a, f.task_a, f.seat_a)
            other = await order(call, f.c, f.task_a, f.seat_c)
        assert first.status_code == 201, first.text
        assert other.status_code == 409, other.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1

    async def test_a_start_with_no_text_gets_the_wish(self, f) -> None:
        async with _session(f.p) as call:
            blank = await order(call, f.a, f.task_a, f.seat_a, text="   ")
        assert blank.status_code == 201, blank.text
        with f.p.admin_engine.connect() as c:
            body = c.execute(text(
                "SELECT content ->> 'body' FROM pm_agent_run_activities"
                " WHERE run_id = CAST(:r AS uuid) AND type = 'prompt'"),
                {"r": blank.json()["run"]["id"]}).scalar_one()
        assert body == starts.DEFAULT_WISH == "Work on this task"

    async def test_a_start_with_text_keeps_it(self, f) -> None:
        async with _session(f.p) as call:
            said = await order(call, f.a, f.task_a, f.seat_a, text="Fix the build.")
        assert said.status_code == 201, said.text
        with f.p.admin_engine.connect() as c:
            body = c.execute(text(
                "SELECT content ->> 'body' FROM pm_agent_run_activities"
                " WHERE run_id = CAST(:r AS uuid) AND type = 'prompt'"),
                {"r": said.json()["run"]["id"]}).scalar_one()
        assert body == "Fix the build."

    async def test_an_order_24_hours_old_reads_cancelled(self, f) -> None:
        async with _session(f.p) as call:
            made = await order(call, f.a, f.task_a, f.seat_a)
            assert made.status_code == 201, made.text
            sid = made.json()["start"]["id"]
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_run_starts SET made_at = now()"
                               " - interval '23 hours' WHERE id = CAST(:s AS uuid)"), {"s": sid})
            young = await call(f.a, "GET", _route(f.task_a))
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_run_starts SET made_at = now()"
                               " - interval '24 hours 1 minute' WHERE id = CAST(:s AS uuid)"),
                          {"s": sid})
            old = await call(f.a, "GET", _route(f.task_a))
        assert young.status_code == 200, young.text
        assert [s["state"] for s in young.json()["starts"]] == ["waiting"]
        assert [s["state"] for s in old.json()["starts"]] == ["cancelled"]
        # A read derives it. No writer changed the stored row.
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts"
                           " WHERE state = 'waiting'") == 1

    async def test_an_order_of_org_b_never_shows_to_org_a(self, f, app_engine) -> None:  # noqa: F811
        async with _session(f.p) as call:
            made_b = await order(call, f.b, f.task_b, f.seat_b)
            made_a = await order(call, f.a, f.task_a, f.seat_a)
            read_a = await call(f.a, "GET", _route(f.task_a))
            cross = await call(f.a, "GET", _route(f.task_b))
        assert made_b.status_code == 201, made_b.text
        assert made_a.status_code == 201, made_a.text
        assert [s["id"] for s in read_a.json()["starts"]] == [made_a.json()["start"]["id"]]
        assert cross.status_code == 404, cross.text
        # The app role, bound to org A, reads no row of org B.
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": f.p.org_a})
            orgs = {str(r[0]) for r in c.execute(text(
                "SELECT organization_id FROM pm_agent_run_starts")).all()}
            by_id = c.execute(text(
                "SELECT count(*) FROM pm_agent_run_starts WHERE id = CAST(:s AS uuid)"),
                {"s": made_b.json()["start"]["id"]}).scalar()
        assert orgs == {str(f.p.org_a)}
        assert by_id == 0
        # And it cannot write a row of org B.
        with app_engine.connect() as c, pytest.raises(DBAPIError), c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": f.p.org_a})
            c.execute(text(
                "INSERT INTO pm_agent_run_starts (organization_id, run_id, task_id,"
                " member_email, ordered_by, state) VALUES (CAST(:o AS uuid),"
                " CAST(:r AS uuid), CAST(:t AS uuid), 'x@y.test', 'member', 'ended')"),
                {"o": f.p.org_b, "r": made_b.json()["run"]["id"], "t": f.task_b})

    async def test_with_the_flag_off_each_route_is_404(self, f, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        async with _session(f.p) as call:
            post = await order(call, f.a, f.task_a, f.seat_a)
            read = await call(f.a, "GET", _route(f.task_a))
        assert post.status_code == 404, post.text
        assert read.status_code == 404, read.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0

    async def test_with_the_flag_off_a_malformed_body_is_404_and_not_422(
            self, f, monkeypatch) -> None:
        """A 422 would show that the dark route exists. The gate is a route
        dependency, so it runs before FastAPI reads the body. Mutation: move
        the gate back into the handler and this case goes red."""
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        async with _session(f.p) as call:
            got = await call(f.a, "POST", _route(f.task_a), {})
        assert got.status_code == 404, got.text

    async def test_the_flag_of_another_org_does_not_open_this_one(
            self, f, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "forge_orgs", str(f.p.org_b))
        async with _session(f.p) as call:
            post = await order(call, f.a, f.task_a, f.seat_a)
        assert post.status_code == 404, post.text

    async def test_a_signed_agent_gets_403(self, f) -> None:
        agent = _principal(f.a_email, f.p.org_a, agent_connection=f.conn_a)
        async with _session(f.p) as call:
            got = await order(call, agent, f.task_a, f.seat_a)
        assert got.status_code == 403, got.text
        assert got.json()["detail"]["error"] == starts.MEMBER_ONLY
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0

    async def test_an_unknown_key_in_the_body_is_422(self, f) -> None:
        async with _session(f.p) as call:
            got = await order(call, f.a, f.task_a, f.seat_a,
                              organization_id=str(uuid.uuid4()))
        assert got.status_code == 422, got.text
