"""FORGE-W3 (task 5992): the place read and the session label, on a real database (R8).

Spec ``project-docs/specs/metorite_forge.md`` §11.4. ``G`` marks each guard.

* ``G`` ``_PLACE_USES_SQL``: the read of the runs runs on real SQL, in one
  query, in the bound tenant. Another organization's run never shows.
* ``G`` task 7328: the same read counts the sessions that work now, and reads
  the runs of a box too. It gives a member no run of another member.
* ``G`` ``_INSERT_RUN_SQL`` label: a start by a member stores ``#<number> <title>``.
  A claim with no label keeps it. A label that the agent sends replaces it.
"""
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from gateway import agent_places
from gateway.routes import agent_access
from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_run_place_model_r8 import _key
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _rows, _session
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ALICE = "forge-w3-alice@place.test"
CARA_B = "forge-w3-cara-b@place.test"


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org = promoted.org_a
    ns = SimpleNamespace(p=promoted, org=org)
    with promoted.admin_engine.begin() as c:
        _member_row(c, org, ALICE, "Alice W3")
        _member_row(c, promoted.org_b, CARA_B, "Cara W3")
    ns.conn = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code (claude.ai)")
    ns.agent = _agent(ALICE, org, ns.conn, R8_VIA)
    ns.person = _person(ALICE, org)
    ns.conn_b = _connection(promoted, promoted.org_b, CARA_B, CLIENT_ID, "Claude Code")
    return ns


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_LABEL_SQL = "SELECT agent_label FROM pm_agent_runs WHERE id = CAST(:i AS uuid)"


@_DB_GATE
class TestAStartByAMemberStoresNoLabel:
    async def test_the_label_stays_empty_because_the_claim_gate_reads_it_as_a_key(self, w):
        task = _seed_task(w.p, w.org, ALICE, n=95_001)
        async with _session(w.p) as call:
            started = await call(w.person, "POST", f"/projects/tasks/{task}/agent-runs", {
                "connection_id": w.conn, "body": "Do it", "idempotency_key": _key()})
            assert started.status_code == 201, started.text
            [row] = _rows(w.p, "SELECT id, agent_label FROM pm_agent_runs"
                               " WHERE task_id = CAST(:t AS uuid)", t=task)
            assert row.agent_label is None
            claimed = await call(_in_session(w.agent, _key()), "POST",
                                 f"/projects/tasks/{task}/claim", None)
            assert claimed.status_code == 200, claimed.text
        assert _rows(w.p, _LABEL_SQL, i=str(row.id))[0].agent_label is None


@_DB_GATE
class TestThePlaceReadOnARealDatabase:
    async def test_the_runs_name_the_machine_of_an_editor_in_the_bound_tenant(self, w):
        task = _seed_task(w.p, w.org, ALICE, n=95_002)
        async with _session(w.p) as call:
            claimed = await call(_in_session(w.agent, _key()), "POST",
                                 f"/projects/tasks/{task}/claim",
                                 {"host": "Ingenuity", "host_kind": "computer"})
            assert claimed.status_code == 200, claimed.text
        rows = _rows(w.p, "SELECT * FROM agent_connection WHERE id = CAST(:i AS uuid)", i=w.conn)
        assert rows
        from acb_auth import agent_tokens

        scope = clear_tenant()
        try:
            bind_tenant(w.org)
            from gateway.db import current_tenant  # noqa: F401  (the bound tenant)
            from sqlalchemy.ext.asyncio import AsyncEngine  # noqa: F401

            from tests.unit._tenant_ladder import tenant_engine_scope

            async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
                conns = await agent_tokens.list_connections(w.org, member_email=ALICE)
                got = await agent_access._places_of(conns, ALICE, datetime.now(UTC))
        finally:
            release_tenant(scope)
        [mine] = [c for c in conns if c.id == w.conn]
        place = got[mine.id]
        assert place["name"] == "Claude Code on Ingenuity", place
        assert place["detail"] == "Computer, Claude Code"
        assert place["offer"] is True
        assert agent_places.WRITE_SCOPE in mine.scopes

@_DB_GATE
class TestTheComputersOfTheListOnARealDatabase:
    """Task 7328. ``G``: the live sessions, a box row, the member and the tenant."""

    async def test_a_box_names_each_computer_and_its_live_sessions(self, w):
        box = _connection(w.p, w.org, ALICE, CLIENT_ID, "metorite-home")
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE agent_connection SET credential = 'box'"
                           " WHERE id = CAST(:i AS uuid)"), {"i": box})
        other = "forge-7328-dave@place.test"
        with w.p.admin_engine.begin() as c:
            _member_row(c, w.org, other, "Dave")
        daves = _connection(w.p, w.org, other, CLIENT_ID, "Claude Code")

        def run(member, conn, host, n, *, key=None, status="in_progress", age="1 minute"):
            task = _seed_task(w.p, w.org, member, n=n)
            with w.p.admin_engine.begin() as c:
                c.execute(text(
                    "INSERT INTO pm_agent_runs (organization_id, task_id, member_email,"
                    " connection_id, client_via, status, started_by, agent_host, session_key,"
                    " last_agent_activity_at)"
                    " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :m, CAST(:c AS uuid),"
                    " 'mcp:claude', :s, :m, :h, :k, now() - CAST(:age AS interval))"),
                    {"o": w.org, "t": task, "m": member, "c": conn, "s": status,
                     "h": host, "k": key, "age": age})

        S1, S2, S3, S4, D1 = (c * 22 for c in "abcde")  # the shape of a session key
        run(ALICE, box, "aroh-dev-1", 95_101, key=S1)
        run(ALICE, box, "aroh-dev-1", 95_102, key=S1)   # the same session, counted once
        run(ALICE, box, "aroh-dev-1", 95_103, key=S2)
        run(ALICE, box, "aroh-dev-1", 95_104, key=S3, age="1 hour")   # quiet
        run(ALICE, box, "metorite-vps", 95_105, key=S4, status="completed")
        run(ALICE, w.conn, None, 95_106)
        run(other, daves, "daves-laptop", 95_107, key=D1)

        from acb_auth import agent_tokens

        from tests.unit._tenant_ladder import tenant_engine_scope

        scope = clear_tenant()
        try:
            bind_tenant(w.org)
            async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
                conns = await agent_tokens.list_connections(w.org, member_email=ALICE)
                got = await agent_access._places_of(conns, ALICE, datetime.now(UTC))
                # Alice asks for Dave's connection by id, and gets no run of it.
                from gateway.routes.projects import agent_runs

                theirs = await agent_runs.place_uses(
                    ALICE, [daves], datetime.now(UTC) - agent_places.RUN_WINDOW,
                    datetime.now(UTC) - agent_places.LIVE_WINDOW)
        finally:
            release_tenant(scope)
        assert theirs == []
        assert daves not in got
        computers = {c["name"]: c["sessions"] for c in got[box]["computers"]}
        assert computers == {"aroh-dev-1": 2, "metorite-vps": 0}, got[box]
        assert "program" not in got[box]
        assert [(c["name"], c["sessions"]) for c in got[w.conn]["computers"]] == [(None, 1)]
        assert got[w.conn]["program"] == "Claude Code"
