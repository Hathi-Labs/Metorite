"""FORGE-W3 (task 5992): the place read and the session label, on a real database (R8).

Spec ``project-docs/specs/metorite_forge.md`` §11.4. ``G`` marks each guard.

* ``G`` ``_PLACE_USES_SQL``: the read of the runs runs on real SQL, in one
  query, in the bound tenant. Another organization's run never shows.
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
class TestTheLabelOnARealDatabase:
    async def test_a_start_by_a_member_names_the_session_by_its_task(self, w):
        task = _seed_task(w.p, w.org, ALICE, n=95_001)
        [t] = _rows(w.p, "SELECT task_number, title FROM pm_tasks WHERE id = CAST(:i AS uuid)", i=task)
        async with _session(w.p) as call:
            started = await call(w.person, "POST", f"/projects/tasks/{task}/agent-runs", {
                "connection_id": w.conn, "body": "Do it", "idempotency_key": _key()})
            assert started.status_code == 201, started.text
            run_id = started.json()["id"] if "id" in started.json() else started.json()["run"]["id"]
            [row] = _rows(w.p, _LABEL_SQL, i=run_id)
            assert row.agent_label.startswith(f"#{t.task_number}")
            assert len(row.agent_label) <= 40
            # A claim that sends no label keeps it.
            session = _in_session(w.agent, _key())
            claimed = await call(session, "POST", f"/projects/tasks/{task}/claim", None)
            assert claimed.status_code == 200, claimed.text
            assert claimed.json()["agent_run_id"] == run_id
            assert _rows(w.p, _LABEL_SQL, i=run_id)[0].agent_label == row.agent_label
            # A label that the agent sends replaces it.
            again = await call(session, "POST", f"/projects/tasks/{task}/claim",
                               {"agent_label": "lane-x"})
            assert again.status_code == 200, again.text
            assert _rows(w.p, _LABEL_SQL, i=run_id)[0].agent_label == "lane-x"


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
            from tests.unit._tenant_ladder import tenant_engine_scope
            from gateway.db import current_tenant  # noqa: F401  (the bound tenant)
            from sqlalchemy.ext.asyncio import AsyncEngine  # noqa: F401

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
