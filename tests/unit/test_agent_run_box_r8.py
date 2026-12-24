"""WS-MCP SW-50 — the run shows the box that it runs on (R8, server half).

Spec: ``project-docs/specs/agent_coordination.md`` §3.10.4 and the slice
SW-50 (task 1883).

The task-run wire gains ``box``. It is the name of the run's connection
(``pm_agent_runs.connection_id``) when that connection is a box token
(``credential = 'box'``), of the same organization as the run, and not
revoked or expired (``filters.connection_gone_sql``). Else it is null. The
server reads its own record of the connection, never the word of the agent.
A revoked or expired box reads null, and the read still answers 200.
``get_agent_run`` at the MCP edge gives it as untrusted text. It is display
data only.

The R8 half runs on a REAL Postgres, through the real ``/projects`` router,
under the non-privileged role of the phase-4 rehearsal. The hermetic half
(the SQL text and the edge shape) always runs.

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_run_box_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py`` and ``E``
is ``agent_edge/tools.py``.

* B1. ``G`` ``_RUN_BOX_SQL``: drop the ``credential`` test.
  ``test_an_oauth_run_reads_null``.
* B2. ``G`` ``_RUN_BOX_SQL``: drop the ``connection_gone_sql`` arm.
  ``test_a_revoked_box_reads_null_and_200`` and
  ``test_an_expired_box_reads_null_and_200``.
* B3. ``G`` ``_RUN_BOX_SQL``: drop the organization arm.
  ``test_a_box_of_another_org_never_joins``.
* B4. ``G`` ``_runs_out``: drop ``box``.
  ``test_a_box_run_shows_the_box``.
* B5. ``E`` ``agent_run``: send ``box`` as a plain string.
  ``test_the_edge_sends_the_box_as_untrusted_text``.
"""

from __future__ import annotations

import secrets
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from agent_edge import tools
from gateway.routes.projects import agent_runs, filters
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit._tenant_ladder import triggers_off
from tests.unit.test_agent_run_exclusive import (
    ORIGIN,
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _rows, _session
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ALICE = "sw50-alice@box.test"
CARA_B = "sw50-cara-b@box.test"


def _box_connection(p: Any, org: str, email: str, name: str) -> str:
    """A live box token of *email*: ``credential`` ``box``, as
    ``agent_tokens`` mints it (EA-19b)."""
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO agent_connection (organization_id, member_email, client_id,"
            " client_name, client_origin, scopes, pinned_projects, include_personal,"
            " expires_at, credential) VALUES (CAST(:o AS uuid), :m, :client, :name,"
            " :origin, ARRAY['projects:read', 'projects:write'], CAST('{}' AS uuid[]),"
            " false, now() + interval '1 day', 'box') RETURNING id"),
            {"o": org, "m": email, "client": agent_oauth.BOX_CLIENT_ID, "name": name,
             "origin": ORIGIN},
        ).scalar())


def _box_agent(conn: str, org: str, name: str) -> Any:
    via = agent_oauth.actor_via_for(
        None, client_id=agent_oauth.BOX_CLIENT_ID, credential=agent_oauth.BOX_CREDENTIAL,
        connection_id=conn, client_name=name)
    assert via.startswith(agent_oauth.BOX_STAMP_PREFIX), via
    return _agent(ALICE, org, conn, via)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org = promoted.org_a
    ns = SimpleNamespace(p=promoted, org=org, org_b=promoted.org_b)
    with promoted.admin_engine.begin() as c:
        _member_row(c, org, ALICE, "Alice Box")
        _member_row(c, promoted.org_b, CARA_B, "Cara Box")
    ns.conn_alice = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.alice = _agent(ALICE, org, ns.conn_alice, R8_VIA)
    ns.alice_person = _person(ALICE, org)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(120_000, 140_000))


def _fresh(w: Any) -> str:
    return _seed_task(w.p, w.org, ALICE, n=next(_numbers))


def _key() -> str:
    return secrets.token_urlsafe(16)


async def _claim(w: Any, agent: Any) -> str:
    task = _fresh(w)
    async with _session(w.p) as call:
        claimed = await call(_in_session(agent, _key()), "POST",
                             f"/projects/tasks/{task}/claim", None)
    assert claimed.status_code == 200, claimed.text
    return claimed.json()["agent_run_id"]


async def _read(w: Any, run_id: str) -> tuple[Any, Any]:
    """The ``box`` of the run on ``GET /agent-runs/{id}`` and on the runs
    list, each after a 200."""
    async with _session(w.p) as call:
        one = await call(w.alice_person, "GET", f"/projects/agent-runs/{run_id}", None)
        listed = await call(w.alice_person, "GET", "/projects/agent-runs", None)
    assert one.status_code == 200, one.text
    assert listed.status_code == 200, listed.text
    [row] = [r for r in listed.json()["rows"] if r["id"] == run_id]
    return one.json()["run"]["box"], row["box"]


def _set_connection(w: Any, conn: str, sql: str) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(f"UPDATE agent_connection SET {sql} WHERE id = CAST(:i AS uuid)"),
                  {"i": conn})


@_DB_GATE
class TestTheBoxOnARealDatabase:

    async def test_a_box_run_shows_the_box(self, w):
        """The first "Done when" of SW-50."""
        conn = _box_connection(w.p, w.org, ALICE, "metorite-home")
        run_id = await _claim(w, _box_agent(conn, w.org, "metorite-home"))
        assert await _read(w, run_id) == ("metorite-home", "metorite-home")

    async def test_the_box_is_the_live_name_of_the_connection(self, w):
        """The read is live: a rename of the connection shows on the run."""
        conn = _box_connection(w.p, w.org, ALICE, "box-one")
        run_id = await _claim(w, _box_agent(conn, w.org, "box-one"))
        _set_connection(w, conn, "client_name = 'box-two'")
        assert await _read(w, run_id) == ("box-two", "box-two")

    async def test_a_revoked_box_reads_null_and_200(self, w):
        """The second "Done when" of SW-50."""
        conn = _box_connection(w.p, w.org, ALICE, "revoked-box")
        run_id = await _claim(w, _box_agent(conn, w.org, "revoked-box"))
        _set_connection(w, conn, "revoked_at = now()")
        assert await _read(w, run_id) == (None, None)

    async def test_an_expired_box_reads_null_and_200(self, w):
        conn = _box_connection(w.p, w.org, ALICE, "expired-box")
        run_id = await _claim(w, _box_agent(conn, w.org, "expired-box"))
        _set_connection(w, conn, "expires_at = now() - interval '1 minute'")
        assert await _read(w, run_id) == (None, None)

    async def test_an_oauth_run_reads_null(self, w):
        run_id = await _claim(w, w.alice)
        assert await _read(w, run_id) == (None, None)

    async def test_a_run_with_no_connection_reads_null(self, w):
        conn = _box_connection(w.p, w.org, ALICE, "gone-link")
        run_id = await _claim(w, _box_agent(conn, w.org, "gone-link"))
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_agent_runs SET connection_id = NULL"
                           " WHERE id = CAST(:i AS uuid)"), {"i": run_id})
        assert await _read(w, run_id) == (None, None)

    async def test_a_box_of_another_org_never_joins(self, w):
        """R5. The trigger ``pm_same_org_ref`` refuses a run of org A that
        names a connection of org B. The test writes one past the trigger, as
        a bad row from before it would be. The run then reads null through the
        router (FORCE RLS and the organization arm). The RLS-bypassing admin,
        bound to org A, proves the organization arm alone."""
        conn_a = _box_connection(w.p, w.org, ALICE, "box-of-a")
        conn_b = _box_connection(w.p, w.org_b, CARA_B, "box-of-b")
        run_id = await _claim(w, _box_agent(conn_a, w.org, "box-of-a"))
        bad = text("UPDATE pm_agent_runs SET connection_id = CAST(:c AS uuid)"
                   " WHERE id = CAST(:i AS uuid)")
        with pytest.raises(IntegrityError), w.p.admin_engine.begin() as c:
            c.execute(bad, {"c": conn_b, "i": run_id})
        with w.p.admin_engine.begin() as c, triggers_off(c, "pm_agent_runs"):
            c.execute(bad, {"c": conn_b, "i": run_id})
        assert await _read(w, run_id) == (None, None)
        with w.p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org})
            row = c.execute(text(agent_runs._LOAD_TASK_RUN_SQL),
                            {"rid": run_id, **agent_runs.needs_agent_binds(None)}).one()
        assert row.box is None
        [stored] = _rows(w.p, "SELECT connection_id FROM pm_agent_runs"
                              " WHERE id = CAST(:i AS uuid)", i=run_id)
        assert str(stored.connection_id) == conn_b

    async def test_the_edge_shows_the_box_of_the_gateway_wire(self, w):
        """``get_agent_run`` at the edge gives the box of the real wire."""
        conn = _box_connection(w.p, w.org, ALICE, "edge-box")
        run_id = await _claim(w, _box_agent(conn, w.org, "edge-box"))
        async with _session(w.p) as call:
            one = await call(w.alice_person, "GET", f"/projects/agent-runs/{run_id}", None)
        assert one.status_code == 200, one.text
        out = tools.agent_run(one.json()["run"])
        assert out["box"] == {"untrusted_text": "edge-box"}
        assert tuple(out) == tools.RUN_KEYS


class TestTheBoxSqlText:
    """The SQL text of the box. Always runs."""

    def test_the_box_reuses_the_one_gone_rule(self):
        assert filters.connection_gone_sql("r") in agent_runs._RUN_BOX_SQL
        assert "NOT " + filters.connection_gone_sql("r") in agent_runs._RUN_BOX_SQL

    def test_the_box_reads_the_credential_and_the_org_of_the_run(self):
        sql = agent_runs._RUN_BOX_SQL
        assert f"bx.credential = '{agent_oauth.BOX_CREDENTIAL}'" in sql
        assert "bx.organization_id = r.organization_id" in sql
        assert "bx.id = r.connection_id" in sql

    def test_every_run_read_carries_the_box(self):
        assert f"{agent_runs._RUN_BOX_SQL} AS box" in agent_runs._RUN_SELECT
        assert agent_runs._LOAD_TASK_RUN_SQL.startswith(agent_runs._RUN_SELECT)

    def test_no_run_slot_rule_reads_the_box(self):
        """Display data only. A read that starts with ``_RUN_SELECT`` may
        select the box. The rule of the gate, the holder read and the
        adoption after that prefix never names it."""
        for sql in (agent_runs._OPEN_RUN_SQL, agent_runs._HOLDER_SQL, agent_runs._ADOPT_SQL):
            rule = sql.removeprefix(agent_runs._RUN_SELECT)
            assert "bx." not in rule and "box" not in rule, rule


class TestTheBoxAtTheEdge:
    """The edge shape. Always runs."""

    def test_the_schema_holds_the_box_as_untrusted_text(self):
        assert "box" in tools.RUN_KEYS
        assert tools._RUN_SCHEMA["properties"]["box"] == tools._UNTRUSTED_OR_NULL

    def test_the_edge_sends_the_box_as_untrusted_text(self):
        out = tools.agent_run({"id": "r1", "task_id": "t1", "box": "metorite-home"})
        assert out["box"] == {"untrusted_text": "metorite-home"}
        assert tuple(out) == tools.RUN_KEYS

    def test_a_missing_or_odd_box_reads_null(self):
        assert tools.agent_run({"id": "r1", "task_id": "t1"})["box"] is None
        assert tools.agent_run({"id": "r1", "task_id": "t1", "box": None})["box"] is None
        assert tools.agent_run({"id": "r1", "task_id": "t1", "box": 7})["box"] is None
