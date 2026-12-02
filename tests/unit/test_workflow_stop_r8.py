"""STU-J3c-1 under FORCE RLS: a disable stops a workflow run that is running.

Spec: ``project-docs/specs/ai_studio_rows/J3c.md`` (slice J3c-1, decisions 1
to 4). Flag: ``WORKFLOW_STOP_ORGS`` (``routes/workflows/stop_flag.py``).

**What this file proves, as the NON-privileged role.** It clones the promoted
catalog, and the shared engine connects as a role with no BYPASSRLS. Nothing
here patches ``_get_db`` or ``tenant_session``.

* a listed org: a disable during a run starts no new node, and the run ends
  ``cancelled`` with ``workflow_stopped`` and ``finished_at``;
* a stop at a gate writes no pause row and never calls ``_hold_at_gate``;
* a stop in a fan-out leaves no node ``pending``;
* ``resume_run`` refuses a paused run of a disabled workflow for the broker
  door, the wait scan, the decided scan and the task scan. The pause goes to
  ``rejected``, and no executor starts;
* a disable that lands after the resume claim is caught by the engine;
* the stop read writes nothing;
* an org off the flag: a disable leaves the run alone, as before;
* a disable in org B never stops a run of org A.

The disable during a run comes from a tool node. ``service._tool_runner`` is
the one stand-in: its runner disables a named workflow through the admin
engine, as a member's ``POST /disable`` does, and then returns.

Mutations this suite catches (R7):

* the engine check removed: section 1 goes red, and the step after the
  disable runs;
* the check after ``_gate_pause``: section 2 goes red with a pause row;
* the refusal in ``resume_run`` removed: section 4 goes red, and the step
  after the gate runs;
* the flag ignored: section 6 goes red.

⚠️ **R8.** The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_workflow_stop_r8.py -v -rs -p no:xdist
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant
from gateway.routes.workflows import broker_handlers, runs, scheduler, service
from gateway.routes.workflows.engine.graph import compile_graph
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (
    _SNAPSHOT
    if _SNAPSHOT is not None
    else os.environ.get("TENANT_LADDER_DATABASE_URL", "")
).strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres with "
        "pgvector. A skip here is not a pass; CI must set it. Do NOT export "
        "it as DATABASE_URL."
    ),
)

#: Suite-private role name. A role is cluster-wide.
_APP_ROLE = "acb_app_wfstop"
_APP_PW = "wfstop_scratch_pw"


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _flip(target: str) -> dict:
    """A tool node whose stand-in runner disables workflow *target*."""
    return _node("flip", "tool", {"action": "notify.activity",
                                  "args": {"message": "x", "disable": target}})


def _graph(nodes: list[dict], pairs: list[tuple[str, str]]) -> dict:
    """The run-model. The edit-model rides along under ``_edit`` for the
    ``workflows.graph`` column, which the draft door compiles."""
    edges = [{"id": f"{a}->{b}", "source": a, "target": b} for a, b in pairs]
    edit = {"nodes": nodes, "edges": edges}
    return {**compile_graph(edit), "_edit": edit}


def _set(nid: str) -> dict:
    return _node(nid, "set", {"assignments": {nid: "ran"}})


def _drop_database(admin_url, name: str) -> None:
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
    maint.dispose()


def _grant_app_role(ded_admin_url, dedicated: str) -> None:
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; "
            f"END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
            f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                       f"TO {_APP_ROLE}"))


@pytest.fixture(scope="module")
def promoted():
    """A dedicated phase-4 catalog, a NOBYPASSRLS role, and three orgs.

    A and B are on ``WORKFLOW_STOP_ORGS`` in each case. C is not."""
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_wfstop"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    _grant_app_role(ded_admin_url, dedicated)

    orgs = {tag: str(uuid.uuid4()) for tag in "ABC"}
    ids = {name: str(uuid.uuid4()) for name in (
        "Flip in A", "Flip at gate in A", "Fan in A", "Gated in A", "Wait in A",
        "Cross in A", "Other in B", "Flip in C",
    )}
    flows: dict[str, tuple[str, dict]] = {
        "Flip in A": ("A", _graph(
            [_node("start", "trigger"), _flip(ids["Flip in A"]), _set("step"),
             _node("done", "output", {"value": "end"})],
            [("start", "flip"), ("flip", "step"), ("step", "done")])),
        "Flip at gate in A": ("A", _graph(
            [_node("start", "trigger"), _flip(ids["Flip at gate in A"]),
             _node("gate", "approval"), _set("step")],
            [("start", "flip"), ("flip", "gate"), ("gate", "step")])),
        "Fan in A": ("A", _graph(
            [_node("start", "trigger"), _flip(ids["Fan in A"]), _set("side"),
             _set("after_flip"), _set("after_side")],
            [("start", "flip"), ("start", "side"), ("flip", "after_flip"),
             ("side", "after_side")])),
        "Gated in A": ("A", _graph(
            [_node("start", "trigger"), _node("gate", "approval"), _set("step"),
             _node("done", "output", {"value": "end"})],
            [("start", "gate"), ("gate", "step"), ("step", "done")])),
        "Wait in A": ("A", _graph(
            [_node("start", "trigger"), _node("hold", "wait", {"seconds": 3600}),
             _set("step")],
            [("start", "hold"), ("hold", "step")])),
        "Cross in A": ("A", _graph(
            [_node("start", "trigger"), _flip(ids["Other in B"]), _set("step")],
            [("start", "flip"), ("flip", "step")])),
        "Other in B": ("B", _graph(
            [_node("start", "trigger"), _set("step")], [("start", "step")])),
        "Flip in C": ("C", _graph(
            [_node("start", "trigger"), _flip(ids["Flip in C"]), _set("step")],
            [("start", "flip"), ("flip", "step")])),
    }
    with eng.begin() as conn:
        for tag, oid in orgs.items():
            conn.execute(text(
                "INSERT INTO organization (id, slug, display_name) "
                "VALUES (:id, :slug, :slug)"), {"id": oid, "slug": f"wfstop-{tag.lower()}"})
        for name, (tag, serialized) in flows.items():
            edit = serialized.pop("_edit")
            conn.execute(text(
                "INSERT INTO workflows (id, name, description, owner_email, status, "
                "latest_version, organization_id, graph) VALUES (:id, :n, '', :o, "
                "'published', 1, :org, CAST(:g AS jsonb))"),
                {"id": ids[name], "n": name, "o": f"owner@{tag.lower()}.wfstop.test",
                 "org": orgs[tag], "g": json.dumps(edit)})
            conn.execute(text(
                "INSERT INTO workflow_versions (workflow_id, version, serialized, "
                "published_by, organization_id) VALUES (:w, 1, CAST(:s AS jsonb), "
                "'seed', :org)"),
                {"w": ids[name], "s": json.dumps(serialized), "org": orgs[tag]})

    ns = SimpleNamespace(
        admin_engine=eng,
        app_dsn=admin_url.set(
            database=dedicated, username=_APP_ROLE, password=_APP_PW,
        ).render_as_string(hide_password=False),
        orgs=orgs, ids=ids, flows=flows,
    )
    yield ns
    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture(autouse=True)
def _seams(promoted, monkeypatch):
    """Each case: every workflow published, A and B on the stop flag, and
    the tool node disables its target through the admin engine."""
    from acb_common import get_settings

    with promoted.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE workflows SET status = 'published', disabled_reason = NULL, "
            "disabled_at = NULL"))
    monkeypatch.setattr(
        get_settings(), "workflow_stop_orgs",
        f"{promoted.orgs['A']},{promoted.orgs['B']}", raising=False)
    monkeypatch.setattr(
        get_settings(), "workflow_unattended_orgs", promoted.orgs["A"], raising=False)

    def _tool_runner(_wid: str, _org: Any) -> Any:
        async def _run(action: str, args: dict, actor: str) -> dict:
            target = args.get("disable")
            if target:
                _disable(promoted, target)
            return {"ok": True}
        return _run

    monkeypatch.setattr(service, "_tool_runner", _tool_runner)

    import action_broker.broker as broker

    async def _submit(proposal):
        return {"action_id": "pa-1"}

    monkeypatch.setattr(broker, "submit", _submit)


def _disable(promoted, workflow_id: str) -> None:
    """What ``POST /workflows/{id}/disable`` writes (``publish.py``)."""
    with promoted.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE workflows SET status = 'disabled', disabled_reason = 'stop', "
            "disabled_at = now() WHERE id = CAST(:w AS uuid)"), {"w": workflow_id})


async def _drain_runs() -> None:
    tasks = [t for t in asyncio.all_tasks()
             if t.get_name().startswith(("workflow-run:", "workflow-resume:"))]
    if tasks:
        await asyncio.wait(tasks, timeout=30)


def _on_app_role(promoted, ambient: str | None, body):
    async def _go():
        async with tenant_engine_scope(promoted.app_dsn):
            token = bind_tenant(ambient) if ambient else None
            try:
                return await body()
            finally:
                await _drain_runs()
                if token is not None:
                    release_tenant(token)

    return asyncio.run(_go())


def _start(promoted, name: str) -> str:
    tag, serialized = promoted.flows[name]

    async def body():
        return await service.start_run(
            workflow_id=promoted.ids[name], workflow_name=name, version=1,
            serialized=serialized, trigger_kind="manual", trigger_payload={},
            started_by="j3c", organization_id=promoted.orgs[tag])

    return _on_app_role(promoted, None, body)


def _run_row(promoted, run_id: str):
    with promoted.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT status, error, finished_at, node_results FROM workflow_runs "
            "WHERE id = CAST(:r AS uuid)"), {"r": run_id}).fetchone()
    results = row.node_results
    results = json.loads(results) if isinstance(results, str) else (results or {})
    return SimpleNamespace(status=row.status, error=row.error,
                           finished_at=row.finished_at, results=results)


def _pauses(promoted, run_id: str) -> list[str]:
    with promoted.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT status FROM workflow_run_pauses WHERE run_id = CAST(:r AS uuid) "
            "ORDER BY created_at"), {"r": run_id}).scalars())


def _paused_run(promoted, name: str) -> str:
    run_id = _start(promoted, name)
    row = _run_row(promoted, run_id)
    assert row.status == "paused", row
    assert _pauses(promoted, run_id) == ["pending"]
    return run_id


def _assert_stopped(row) -> None:
    assert row.status == "cancelled"
    assert row.error == "workflow_stopped"
    assert row.finished_at is not None
    assert "pending" not in {r.get("status") for r in row.results.values()}


# ── 1. A disable during a run starts no new node ─────────────────────────────


def test_a_disable_during_a_run_cancels_it_before_the_next_node(promoted):
    run_id = _start(promoted, "Flip in A")
    row = _run_row(promoted, run_id)
    _assert_stopped(row)
    assert row.results["flip"]["status"] == "ok"
    assert row.results["step"] == {"status": "skipped", "stopped": True}
    assert row.results["done"]["status"] == "skipped"


# ── 2. A stop at a gate writes no pause ──────────────────────────────────────


def test_a_stop_at_a_gate_writes_no_pause_and_never_holds(promoted, monkeypatch):
    held: list[Any] = []

    async def _hold(**kw: Any) -> None:
        held.append(kw)

    monkeypatch.setattr(service, "_hold_at_gate", _hold)
    run_id = _start(promoted, "Flip at gate in A")
    row = _run_row(promoted, run_id)
    _assert_stopped(row)
    assert row.results["gate"] == {"status": "skipped", "stopped": True}
    assert _pauses(promoted, run_id) == []
    assert held == []


# ── 3. A stop in a fan-out leaves no node pending ────────────────────────────


def test_a_stop_in_a_fan_out_starts_no_node_after_it(promoted):
    run_id = _start(promoted, "Fan in A")
    row = _run_row(promoted, run_id)
    _assert_stopped(row)
    assert row.results["flip"]["status"] == "ok"
    # MAF can cancel the sibling. No node starts after the stop.
    assert row.results["side"]["status"] in {"ok", "skipped"}
    for nid in ("after_flip", "after_side"):
        assert row.results[nid]["status"] == "skipped", row.results


# ── 4. resume_run refuses a disabled workflow, for each caller ──────────────


def _assert_refused(promoted, run_id: str, result: dict) -> None:
    assert result.get("ok") is False and result.get("error") == "workflow_stopped", result
    row = _run_row(promoted, run_id)
    assert (row.status, row.error) == ("cancelled", "workflow_stopped")
    assert row.finished_at is not None
    assert "step" not in row.results or row.results["step"].get("status") != "ok"
    assert _pauses(promoted, run_id)[-1] == "rejected"
    assert "pending" not in _pauses(promoted, run_id)


def test_the_broker_door_refuses_a_disabled_workflow(promoted, monkeypatch):
    run_id = _paused_run(promoted, "Gated in A")
    _disable(promoted, promoted.ids["Gated in A"])
    feed: list[dict] = []
    monkeypatch.setattr(service, "publish_workflow_activity",
                        lambda *a, **k: feed.append(k))
    executed: list[Any] = []
    real_execute = service._execute_run

    async def _spy(**kw: Any) -> None:
        executed.append(kw)
        await real_execute(**kw)

    monkeypatch.setattr(service, "_execute_run", _spy)
    proposal = SimpleNamespace(payload={"run_id": run_id})

    async def body():
        return await broker_handlers._resume_run_handler(proposal)

    result = _on_app_role(promoted, promoted.orgs["A"], body)
    _assert_refused(promoted, run_id, result)
    assert executed == []
    assert [(k.get("phase"), k.get("status")) for k in feed] == [("end", "cancelled")]
    # A second try finds nothing to resume.
    again = _on_app_role(promoted, promoted.orgs["A"], body)
    assert again.get("ok") is False and "not paused" in again.get("error", "")


def test_the_wait_scan_refuses_a_disabled_workflow(promoted):
    run_id = _paused_run(promoted, "Wait in A")
    _disable(promoted, promoted.ids["Wait in A"])

    async def body():
        return await scheduler.scan_due_waits(now=time.time() + 7200)

    assert _on_app_role(promoted, None, body) == 0
    row = _run_row(promoted, run_id)
    assert (row.status, row.error) == ("cancelled", "workflow_stopped")
    assert _pauses(promoted, run_id) == ["rejected"]
    # A second scan finds nothing pending.
    assert _on_app_role(promoted, None, body) == 0
    assert _pauses(promoted, run_id) == ["rejected"]


def _seed_paused(promoted, name: str, *, reason: str, extra: dict) -> tuple[str, str]:
    """A paused run of *name* in A with one pending pause row of *reason*."""
    tag, serialized = promoted.flows[name]
    org = promoted.orgs[tag]
    run_id = str(uuid.uuid4())
    snapshot = {"serialized": serialized, "workflow_id": promoted.ids[name],
                "workflow_name": name, "trigger_payload": {}, "variables": {}, **extra}
    with promoted.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO workflow_runs (id, workflow_id, workflow_name, version, "
            "trigger_kind, trigger_payload, status, started_by, node_results, "
            "organization_id) VALUES (:id, :w, :n, 1, 'schedule', '{}'::jsonb, "
            "'paused', 'scheduler', CAST(:nr AS jsonb), :org)"),
            {"id": run_id, "w": promoted.ids[name], "n": name, "org": org,
             "nr": json.dumps({"start": {"status": "ok", "output": {}}})})
        pause_id = str(c.execute(text(
            "INSERT INTO workflow_run_pauses (run_id, node_id, snapshot, reason, "
            "status, organization_id) VALUES (:r, 'gate', CAST(:s AS jsonb), :why, "
            "'pending', :org) RETURNING id"),
            {"r": run_id, "s": json.dumps(snapshot), "why": reason, "org": org},
        ).scalar_one())
    return run_id, pause_id


def test_the_decided_scan_shape_is_refused(promoted):
    """``scan_decided_pauses`` calls ``resume_run(pause_id=..., decided=True)``."""
    run_id, pause_id = _seed_paused(
        promoted, "Gated in A", reason="approval", extra={"decision_id": str(uuid.uuid4())})
    _disable(promoted, promoted.ids["Gated in A"])

    async def body():
        return await service.resume_run(
            run_id, resumed_by="owner@a.wfstop.test",
            organization_id=promoted.orgs["A"], pause_id=pause_id, decided=True)

    _assert_refused(promoted, run_id, _on_app_role(promoted, None, body))


def test_the_task_scan_shape_is_refused(promoted):
    """``scan_done_tasks`` calls ``resume_run(pause_id=..., task_done=True)``."""
    run_id, pause_id = _seed_paused(
        promoted, "Gated in A", reason="task", extra={"task_id": str(uuid.uuid4())})
    _disable(promoted, promoted.ids["Gated in A"])

    async def body():
        return await service.resume_run(
            run_id, resumed_by="scheduler:task",
            organization_id=promoted.orgs["A"], pause_id=pause_id, task_done=True)

    _assert_refused(promoted, run_id, _on_app_role(promoted, None, body))


def test_a_published_workflow_still_resumes(promoted):
    run_id = _paused_run(promoted, "Gated in A")

    async def body():
        return await service.resume_run(
            run_id, resumed_by="approver", organization_id=promoted.orgs["A"])

    assert _on_app_role(promoted, None, body)["ok"] is True
    row = _run_row(promoted, run_id)
    assert row.status == "succeeded"
    assert row.results["step"]["status"] == "ok"
    assert _pauses(promoted, run_id) == ["resolved"]


# ── 5. A disable after the resume claim: the engine catches it ───────────────


def test_a_disable_after_the_claim_is_caught_by_the_engine(promoted):
    run_id = _paused_run(promoted, "Gated in A")

    async def body():
        result = await service.resume_run(
            run_id, resumed_by="approver", organization_id=promoted.orgs["A"])
        # The executor task is scheduled, and it has not started yet.
        _disable(promoted, promoted.ids["Gated in A"])
        return result

    assert _on_app_role(promoted, None, body)["ok"] is True
    row = _run_row(promoted, run_id)
    _assert_stopped(row)
    assert row.results["start"].get("cached") is True
    assert row.results["gate"] == {"status": "skipped", "stopped": True}
    assert row.results["step"]["status"] == "skipped"
    assert _pauses(promoted, run_id) == ["resolved"]


# ── 6. The read writes nothing, the flag, and the org ────────────────────────


def test_the_stop_read_writes_nothing(promoted):
    _disable(promoted, promoted.ids["Gated in A"])

    def _snapshot():
        with promoted.admin_engine.connect() as c:
            return c.execute(text(
                "SELECT w.*, (SELECT count(*) FROM workflow_runs) AS runs, "
                "(SELECT count(*) FROM workflow_run_pauses) AS pauses "
                "FROM workflows w WHERE id = CAST(:w AS uuid)"),
                {"w": promoted.ids["Gated in A"]}).fetchone()

    before = _snapshot()
    reader = service._workflow_stop_reader(promoted.ids["Gated in A"], promoted.orgs["A"])

    async def body():
        return await reader()

    assert _on_app_role(promoted, None, body) is True
    assert _snapshot() == before


def test_an_org_off_the_flag_runs_as_before(promoted, monkeypatch):
    asked: list[Any] = []
    real = service._workflow_stop_reader

    def _spy(wid: str, org: Any, **kw: Any) -> Any:
        found = real(wid, org, **kw)
        if found is None:
            return None

        async def _asked() -> bool:
            asked.append(wid)
            return await found()

        return _asked

    monkeypatch.setattr(service, "_workflow_stop_reader", _spy)
    run_id = _start(promoted, "Flip in C")
    row = _run_row(promoted, run_id)
    assert row.status == "succeeded"
    assert row.results["step"]["status"] == "ok"
    assert asked == []


def test_a_disable_in_org_b_never_stops_a_run_of_org_a(promoted):
    run_id = _start(promoted, "Cross in A")
    row = _run_row(promoted, run_id)
    assert row.status == "succeeded"
    assert row.results["step"]["status"] == "ok"
    # The read of org A cannot see the disabled workflow of org B.
    reader = service._workflow_stop_reader(promoted.ids["Other in B"], promoted.orgs["A"])

    async def body():
        return await reader()

    assert _on_app_role(promoted, None, body) is False


# ── 7. A Test of the draft is never stopped ──────────────────────────────────


def test_a_draft_test_run_of_a_disabled_workflow_runs_its_nodes(promoted):
    """The author's Test (``runs.run_workflow`` with ``draft``) of a disabled
    workflow runs to the end. A run that is not a Test is still cancelled."""
    from acb_auth import UserContext, UserRole

    name = "Flip in A"
    _disable(promoted, promoted.ids[name])
    user = UserContext(email="owner@a.wfstop.test", role=UserRole.EMPLOYEE,
                       organization_id=promoted.orgs["A"])

    async def test_run():
        return await runs.run_workflow(
            promoted.ids[name], runs.RunRequest(draft=True), user=user)

    started = _on_app_role(promoted, promoted.orgs["A"], test_run)
    row = _run_row(promoted, started["run_id"])
    assert (row.status, row.error) == ("succeeded", None), row
    assert row.results["step"]["status"] == "ok"

    other = _run_row(promoted, _start(promoted, name))
    _assert_stopped(other)
    assert other.results["start"] == {"status": "skipped", "stopped": True}


# ── 8. CI must run this suite ────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard():
    assert "tests/unit/test_workflow_stop_r8.py" in r8_lists.must_run()
