"""WFC-5 on a REAL database (R8): a stored step of a retired assistant fails
its run, and the agent never runs.

Spec: ``project-docs/specs/ai_studio_rows/WFC-5.md`` (task 4591). Decision:
D242 item 6a in ``work_plan.md`` §3 (the owner, 2026-11-30). Code:
``catalog.retired_agent_names``, ``catalog.known_agent_names`` and
``service._agent_runner``. The hermetic half is
``test_workflows_catalog_offer.py``.

The world is the ``promoted`` catalog: the full ladder and the four
``generated/`` phases, as a role that is NOT a superuser, NOT the owner and
has NO BYPASSRLS. Two orgs.

**The fences, by name.**

* R1. A published version that names a retired assistant, run through
  ``start_run`` and ``_execute_run``, ends ``workflow_runs.status='failed'``.
  Its step carries the words. ``executor.run_agent`` never runs, and the
  step reads no billing member (the run reads it once, before any step):
  ``test_r1_*``.
* R2. The control: the same run with Ask Mira reaches ``run_agent`` once and
  succeeds, so the empty spy of R1 means something: ``test_r2_*``.
* R3. With a tenant bound, ``known_agent_names()`` holds the org's own
  dynamic agent, and no dynamic row that is named like a retired assistant,
  and no agent of the other org: ``test_r3_*``.

**Mutations this suite catches** (each was run before the push):

* M1. ``service._agent_runner``: drop ``_refuse_retired_agent`` (R1 red: the
  run succeeds and the spy sees ``crm-assistant``). Move it after the
  member read (R1 red: the spy sees a second read).
* M2. ``catalog.known_agent_names``: return the union with no subtraction
  (R3 red: the dynamic ``crm-assistant`` row comes back).

Run (a PRIVATE database, because the fixture drops ``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private>
    uv run pytest tests/unit/test_workflows_retired_agent_r8.py -v -rs

Without the database each test SKIPS. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from gateway.routes.workflows import catalog, service
from gateway.routes.workflows.engine.graph import RETIRED_AGENT_MESSAGE, compile_graph
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_auto_park import _node, _seed_workflow
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

# Without the gate the suite ERRORS where no ladder URL is set (deploy.yml).
pytestmark = _DB_GATE

#: Every bound on a wait. Broken code goes red and never hangs.
_WAIT = 60

OWNER_A = "owner@a.wfc5.test"
RETIRED = "crm-assistant"
ORG_AGENT_A = "lead-scorer-wfc5"
ORG_AGENT_B = "b-only-wfc5"


def _stored(agent: str) -> dict[str, Any]:
    """The run-model of a version that was published before WFC-5. The
    compile takes no agent list, as an old publish did not refuse the name."""
    nodes = [
        _node("start", "trigger", config={"kind": "manual"}),
        _node("step", "agent", "Sort the lead", {"agent": agent, "message": "Sort: x"}),
        _node("done", "output", config={"value": "{{step.result}}"}),
    ]
    edges = [{"id": "a", "source": "start", "target": "step"},
             {"id": "b", "source": "step", "target": "done"}]
    return compile_graph({"nodes": nodes, "edges": edges})


@pytest.fixture
def w(promoted, monkeypatch):  # noqa: F811 — a fixture
    """``executor.run_agent`` and the billing member read are spies. No run
    and no dynamic agent is left from the last test."""
    from orchestrator import executor

    promoted.calls = []

    async def _run_agent(agent: str, payload: dict, **kw: Any) -> dict[str, Any]:
        promoted.calls.append(("run_agent", agent))
        return {"result": "sorted"}

    async def _member(workflow_id: str) -> str:
        promoted.calls.append(("member", workflow_id))
        return OWNER_A

    monkeypatch.setattr(executor, "run_agent", _run_agent)
    monkeypatch.setattr(service, "_workflow_billing_member", _member)
    promoted.app_dsn = promoted.app_url.render_as_string(hide_password=False)
    yield promoted
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM workflow_runs"))
        c.execute(text("DELETE FROM workflow_versions"))
        c.execute(text("DELETE FROM workflows"))
        c.execute(text("DELETE FROM dynamic_agents WHERE name = ANY(CAST(:n AS text[]))"),
                  {"n": [RETIRED, ORG_AGENT_A, ORG_AGENT_B]})


async def _drain_runs() -> None:
    tasks = [t for t in asyncio.all_tasks() if t.get_name().startswith("workflow-run:")]
    if tasks:
        await asyncio.wait(tasks, timeout=30)


def _run_on_app_role(w: Any, agent: str) -> str:
    """Seed a published workflow in org A, and run it as a member's Run does."""
    from tests.unit._tenant_ladder import tenant_engine_scope

    serialized = _stored(agent)
    with w.admin_engine.begin() as conn:
        wid = _seed_workflow(conn, w.org_a, OWNER_A, f"Sort with {agent}", serialized)
    w.seeded = wid

    async def body() -> str:
        async with tenant_engine_scope(w.app_dsn):
            try:
                return await asyncio.wait_for(service.start_run(
                    workflow_id=wid, workflow_name="Sort", version=1, serialized=serialized,
                    trigger_kind="manual", trigger_payload={}, started_by=OWNER_A,
                    organization_id=w.org_a), _WAIT)
            finally:
                await _drain_runs()

    return asyncio.run(body())


def _seeded_id(w: Any) -> str:
    return str(w.seeded)


def _run_row(w: Any, run_id: str) -> Any:
    with w.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT status, error, node_results, organization_id FROM workflow_runs "
            "WHERE id = CAST(:r AS uuid)"), {"r": run_id}).fetchone()


def _results(row: Any) -> dict[str, Any]:
    import json

    value = row.node_results
    return value if isinstance(value, dict) else json.loads(value)


# ── R1 and R2: the run ──────────────────────────────────────────────────────


def test_r1_a_stored_retired_step_fails_the_run_and_the_agent_never_runs(w) -> None:
    run_id = _run_on_app_role(w, RETIRED)
    row = _run_row(w, run_id)
    assert row is not None, "the run row was not written"
    assert row.status == "failed", row
    assert str(row.organization_id) == w.org_a
    steps = _results(row)
    assert steps["step"] == {"status": "error", "error": RETIRED_AGENT_MESSAGE}
    assert steps["done"]["status"] == "skipped"
    assert RETIRED_AGENT_MESSAGE in str(row.error or ""), row.error
    # `_execute_run` reads the billing member ONCE for the run, before any
    # step. The step adds no read and no `run_agent`, so the guard runs first.
    assert w.calls == [("member", _seeded_id(w))], w.calls


def test_r2_the_same_run_with_ask_mira_reaches_the_agent(w) -> None:
    run_id = _run_on_app_role(w, catalog.ASK_MIRA_AGENT)
    row = _run_row(w, run_id)
    assert row.status == "succeeded", row
    assert _results(row)["step"]["status"] == "ok"
    # The run's read, then the step's own read and `run_agent`.
    assert [c[0] for c in w.calls] == ["member", "member", "run_agent"], w.calls
    assert w.calls[-1] == ("run_agent", catalog.ASK_MIRA_AGENT)


# ── R3: the accepted names, with a tenant bound ─────────────────────────────


def _bind_graph_sessions(monkeypatch: Any, w: Any, org: str) -> Any:
    """Point ``acb_graph.get_session`` at the catalog as the app role, with
    *org* bound on each connection, as a tenant-bound read of the agents
    would see it (the pattern of ``test_no_sales_assistant_r8.py``)."""
    from acb_graph import db as graph_db

    eng = create_engine(w.app_dsn, future=True, poolclass=NullPool)

    @event.listens_for(eng, "connect")
    def _bind(dbapi_conn: Any, _record: Any) -> None:
        with dbapi_conn.cursor() as cur:
            cur.execute("SELECT set_config('app.tenant_id', %s, false)", (org,))
        dbapi_conn.commit()

    factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    return eng


def test_r3_known_agent_names_with_a_tenant_bound(w, monkeypatch) -> None:
    import gateway.routes.agent as routes_agent

    with w.admin_engine.begin() as c:
        for org, name in ((w.org_a, ORG_AGENT_A), (w.org_a, RETIRED), (w.org_b, ORG_AGENT_B)):
            c.execute(text(
                "INSERT INTO dynamic_agents (name, description, organization_id) "
                "VALUES (:n, 'wfc5', CAST(:o AS uuid))"), {"n": name, "o": org})
    from acb_common.db import bind_tenant, release_tenant

    eng = _bind_graph_sessions(monkeypatch, w, w.org_a)
    # Task 2956: the registry reads the table with the bound tenant of the
    # request or run. With none bound it reads only the agents.json path.
    token = bind_tenant(w.org_a)
    try:
        dynamic = {a["name"] for a in routes_agent._load_dynamic_agents()}
        assert {ORG_AGENT_A, RETIRED} <= dynamic and ORG_AGENT_B not in dynamic, dynamic
        known = catalog.known_agent_names()
    finally:
        release_tenant(token)
        eng.dispose()
    assert ORG_AGENT_A in known and catalog.ASK_MIRA_AGENT in known
    assert RETIRED not in known, "a dynamic row named like a retired assistant came back"
    assert ORG_AGENT_B not in known
    assert not known & catalog.retired_agent_names()


def test_the_suite_is_on_the_r8_must_run_list() -> None:
    assert "tests/unit/test_workflows_retired_agent_r8.py" in r8_lists.must_run()
