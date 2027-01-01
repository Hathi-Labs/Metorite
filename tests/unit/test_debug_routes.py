"""R8: the run trace pages ``/debug/runs`` (E2 Phase 3, repaired in task 7280).

The real router of ``gateway/routes/debug.py`` runs behind FastAPI on a real
Postgres, as the NOSUPERUSER NOBYPASSRLS role of the phase-4 rehearsal. The
runs go in through ``record_run_trace``, the door that the run boundary uses,
with the organization of the run. Only the signed-in person is a stand-in. The
role gate is the real one.

``test_h201_readers_under_rls.py`` owns the tenant rule of the three handlers.
This file owns the rest: the filters, the lean list, the refusal of a status
that does not exist, which run keeps its trace, the flag, the 404 and the role
gate. One case reads the pages as a person of another organization.

Until task 7280 this file had the mark ``integration``. The default run leaves
that mark out, so no job ran the file, and its setup was out of date unseen.

Mutations, each red here (R7): drop one filter, or the order, from
``list_runs``; return ``trace`` from ``_row_summary``; drop the status check;
keep the trace of each run in ``build_run_trace_row``, or of none; open
``_ADMIN`` to an employee, or close it to an agent; do not mount the router in
``gateway/main.py``.

Run::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5550/acb_tenant \\
        uv run pytest tests/unit/test_debug_routes.py -v -rs
"""
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_chat_write_under_rls import (  # noqa: F401
    _ALICE,
    _BOB,
    _CAROL,
    graph_as_app,
    members,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_HOUR_MS = 3_600_000


def _client(email: str, org: str | None, role: str = "EXECUTIVE"):
    """The real /debug router, with its real role gate, for one signed-in person."""
    from acb_auth import UserContext, get_current_user
    from acb_auth.roles import UserRole
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import debug

    app = FastAPI()
    app.include_router(debug.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole[role], organization_id=org)
    return TestClient(app)


@pytest.fixture
def world(graph_as_app):  # noqa: F811
    """Two runs of org A in one thread: Alice's failed, and Bob's was clean and
    started five hours ago. The names are new for each test."""
    import time

    from gateway.run_trace import record_run_trace

    tag, now = uuid.uuid4().hex[:10], int(time.time() * 1000)
    w = SimpleNamespace(org_a=graph_as_app.org_a, org_b=graph_as_app.org_b,
                        agent=f"dbg-agent-{tag}", other_agent=f"dbg-other-{tag}",
                        thread=f"dbg-thread-{tag}", err=f"dbg-err-{tag}", ok=f"dbg-ok-{tag}")

    def _record(run_id, agent, user, event, folded, started):
        asyncio.run(record_run_trace(
            run_id=run_id, thread_id=w.thread, agent_name=agent, user_id=user,
            model="tier3", events=[event], folded=folded, started_ms=started,
            ended_ms=started + 400, organization_id=w.org_a))

    # The older run goes in first. The rows on disk then have the wrong order for
    # the list, so a list with no ORDER BY goes red.
    _record(w.ok, w.other_agent, _BOB, {"type": "RUN_FINISHED"},
            {"content": "done", "tool_events": [], "reasoning": None,
             "custom_events": []}, now - 5 * _HOUR_MS)
    _record(w.err, w.agent, _ALICE, {"type": "RUN_ERROR", "message": "kaboom"},
            {"content": "partial", "tool_events": [{"name": "search", "status": "error"}],
             "reasoning": None, "custom_events": []}, now - 1000)
    # record_run_trace never raises, so a write that failed shows here.
    from sqlalchemy import text

    with graph_as_app.admin_engine.connect() as c:
        stored = c.execute(text("SELECT run_id FROM agent_run WHERE thread_id = :t "
                                "AND organization_id = CAST(:o AS uuid)"),
                           {"t": w.thread, "o": w.org_a}).scalars().all()
    assert set(stored) == {w.err, w.ok}
    w.staff = _client(_ALICE, w.org_a)
    return w


def _ids(client, **params) -> list[str]:
    r = client.get("/debug/runs", params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == len(body["runs"])
    return [run["run_id"] for run in body["runs"]]


def test_the_list_filters_and_is_newest_first(world):
    w, t = world, world.thread
    assert _ids(w.staff, thread_id=t) == [w.err, w.ok]
    assert _ids(w.staff, thread_id=t, limit=1) == [w.err]
    assert _ids(w.staff, thread_id=t, agent=w.other_agent) == [w.ok]
    assert _ids(w.staff, thread_id=t, status="error") == [w.err]
    assert _ids(w.staff, thread_id=t, status="completed") == [w.ok]
    assert _ids(w.staff, thread_id=t, user=_BOB) == [w.ok]
    assert _ids(w.staff, thread_id=t, since_hours=2) == [w.err]
    assert _ids(w.staff, agent=w.agent) == [w.err]
    assert _ids(w.staff, thread_id=f"{t}-none") == []


def test_a_row_of_the_list_is_lean(world):
    run = world.staff.get("/debug/runs", params={"agent": world.agent}).json()["runs"][0]
    assert run["status"] == "error"
    assert run["error_message"] == "kaboom"
    assert run["duration_ms"] == 400
    assert run["tool_count"] == 1
    assert "trace" not in run
    assert "error_traceback" not in run


def test_a_status_that_does_not_exist_is_400(world):
    assert world.staff.get("/debug/runs", params={"status": "bogus"}).status_code == 400


def test_a_failed_run_keeps_its_trace_and_a_clean_run_does_not(world):
    failed = world.staff.get(f"/debug/runs/{world.err}")
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "error"
    assert failed.json()["trace"]["content"] == "partial"
    clean = world.staff.get(f"/debug/runs/{world.ok}")
    assert clean.status_code == 200, clean.text
    assert clean.json()["status"] == "completed"
    assert clean.json()["trace"] is None


def test_the_flag_stays_and_an_unknown_run_is_404(world):
    r = world.staff.post(f"/debug/runs/{world.ok}/flag")
    assert (r.status_code, r.json()) == (200, {"run_id": world.ok, "flagged": True})
    assert world.staff.get(f"/debug/runs/{world.ok}").json()["flagged"] is True
    assert world.staff.get(f"/debug/runs/{world.err}").json()["flagged"] is False
    unknown = f"{world.ok}-none"
    assert world.staff.get(f"/debug/runs/{unknown}").status_code == 404
    assert world.staff.post(f"/debug/runs/{unknown}/flag").status_code == 404


def test_a_person_of_another_organization_sees_none_of_it(world):
    carol = _client(_CAROL, world.org_b)
    assert _ids(carol, thread_id=world.thread) == []
    assert carol.get(f"/debug/runs/{world.err}").status_code == 404
    assert carol.post(f"/debug/runs/{world.ok}/flag").status_code == 404
    assert world.staff.get(f"/debug/runs/{world.ok}").json()["flagged"] is False


def test_an_employee_is_refused_on_each_page(world):
    bob = _client(_BOB, world.org_a, role="EMPLOYEE")
    assert bob.get("/debug/runs").status_code == 403
    assert bob.get(f"/debug/runs/{world.err}").status_code == 403
    assert bob.post(f"/debug/runs/{world.ok}/flag").status_code == 403
    assert world.staff.get(f"/debug/runs/{world.ok}").json()["flagged"] is False


def test_an_agent_of_the_organization_reads_the_pages(world):
    agent = _client("agent@dbg.test", world.org_a, role="AGENT")
    assert _ids(agent, thread_id=world.thread) == [world.err, world.ok]


def test_the_main_app_serves_the_three_pages():
    """``main.py`` mounts the router in a ``try`` that hides an import fault. The
    cases above build their own app, so they stay green when that happens."""
    from gateway import main

    from tests.unit._routes import served_routes

    served = {(m, getattr(r, "path", "")) for r in served_routes(main.app.routes)
              for m in getattr(r, "methods", None) or ()}
    assert {("GET", "/debug/runs"), ("GET", "/debug/runs/{run_id}"),
            ("POST", "/debug/runs/{run_id}/flag")} <= served
