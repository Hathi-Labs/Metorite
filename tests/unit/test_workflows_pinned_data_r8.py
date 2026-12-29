"""FO-61b (task 6791) on a real database: sample data stays in the draft.

Spec: ``project-docs/specs/workflows_app.md`` §16.5. The members, the roles and
the app role come from ``test_workflows_author_gate_r8.py``: the real router,
the real ``resolve_access`` and FORCE RLS. The hermetic half is
``test_workflows_pinned_data.py``.

Mutations that these tests catch (R7): take ``without_pins`` out of Publish, a
rollback or Duplicate. Drop ``refuse_bad_pins`` from the Save. Drop ``add_pins``
from the safe test. Give
the output or the error of a safe run in ``run_summary``. Drop the mark from the
stored replay of ``stream_run``.

⚠️ A skip is not a pass. The gate is ``TENANT_LADDER_DATABASE_URL``.
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_workflows_author_gate_r8 import (  # noqa: F401
    TAG,
    _email,
    _resolver,
    _run,
    world,
)
from tests.unit.test_workflows_safe_test_r8 import _ended, _node

pytestmark = _DB_GATE

SECRET = "The tooth of Asha hurts"


def _graph(*pins: Any) -> dict[str, Any]:
    """start -> wait -> approval -> output. The pins go on the two middle steps."""
    nodes = [_node("start", "trigger"), _node("hold", "wait", {"seconds": 3600}),
             _node("ask", "approval", {"message": "Send?"}),
             _node("done", "output", {"value": "{{hold.said}} / {{ask}}"})]
    for node, pin in zip(nodes[1:], pins, strict=False):
        node["data"]["pin"] = pin
    return {"nodes": nodes, "edges": [
        {"id": f"e{i}", "source": a, "target": b}
        for i, (a, b) in enumerate([("start", "hold"), ("hold", "ask"), ("ask", "done")])]}


@pytest.fixture
def flow(world: Any) -> Iterator[str]:  # noqa: F811
    with world.p.admin_engine.begin() as c:
        wid = str(c.execute(text(
            "INSERT INTO workflows (name, description, owner_email, hook_token, organization_id) "
            "VALUES (:n, '', :e, :t, CAST(:o AS uuid)) RETURNING id"),
            {"n": f"pins {TAG}", "e": _email("owner"), "t": uuid.uuid4().hex,
             "o": world.a}).scalar())
    yield wid
    with world.p.admin_engine.begin() as c:
        for table in ("workflow_runs", "workflow_versions"):
            c.execute(text(f"DELETE FROM {table} WHERE workflow_id = :w"), {"w": wid})
        c.execute(text("DELETE FROM workflows WHERE id = :w OR name LIKE :n"),
                  {"w": wid, "n": f"pins {TAG}%"})


def _pins(graph: dict[str, Any]) -> dict[str, Any]:
    return {n["id"]: n["data"]["pin"] for n in graph["nodes"] if "pin" in n["data"]}


def _versions(world: Any, wid: str) -> list[tuple[Any, Any]]:  # noqa: F811
    with world.p.admin_engine.connect() as c:
        return [(s, g) for s, g in c.execute(text(
            "SELECT serialized, graph FROM workflow_versions WHERE workflow_id = :w "
            "ORDER BY version"), {"w": wid}).all()]


def test_the_draft_keeps_the_pins_and_a_safe_test_gives_them_on(world, flow) -> None:  # noqa: F811
    async def fn(call: Any) -> Any:
        put = await call("member", "PUT", f"/workflows/{flow}",
                         {"graph": _graph({"said": SECRET}, None)})
        assert put.status_code == 200, put.text
        again = (await call("member", "GET", f"/workflows/{flow}")).json()
        res = await call("member", "POST", f"/workflows/{flow}/safe-test", {})
        assert res.status_code == 202, res.text
        return put.json()["graph"], again["graph"], await _ended(call, res.json()["run_id"])

    saved, opened, run = _run(world, fn)
    assert _pins(saved) == _pins(opened) == {"hold": {"said": SECRET}, "ask": None}
    assert (run["status"], run["output"]) == ("succeeded", [f"{SECRET} / null"])
    steps = run["node_results"]
    assert {k: v.get("sample_data") for k, v in steps.items()} == {
        "start": None, "hold": True, "ask": True, "done": None}
    assert steps["ask"]["output"] is None and "no_data_from" not in steps["done"]


def test_no_version_and_no_copy_holds_a_pin(world, flow) -> None:  # noqa: F811
    async def fn(call: Any) -> Any:
        put = await call("owner", "PUT", f"/workflows/{flow}",
                         {"graph": _graph({"said": SECRET}, {"ok": SECRET})})
        assert put.status_code == 200, put.text
        first = await call("owner", "POST", f"/workflows/{flow}/publish")
        assert first.status_code == 200, first.text
        # An older gateway can write a version with a pin during a release.
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE workflow_versions SET graph = CAST(:g AS jsonb) "
                           "WHERE workflow_id = :w"),
                      {"w": flow, "g": json.dumps(_graph({"said": SECRET}))})
        second = await call("owner", "POST", f"/workflows/{flow}/publish")
        assert second.status_code == 200, second.text
        back = await call("owner", "POST", f"/workflows/{flow}/versions/1/rollback")
        assert back.status_code == 200, back.text
        copy = await call("member", "POST", f"/workflows/{flow}/duplicate")
        assert copy.status_code == 201, copy.text
        opened = (await call("owner", "GET", f"/workflows/{flow}")).json()
        copied = (await call("owner", "GET", f"/workflows/{copy.json()['id']}")).json()
        return opened["graph"], copied["graph"]

    draft, copied = _run(world, fn)
    versions = _versions(world, flow)
    assert len(versions) == 3
    for serialized, graph in versions[1:]:
        assert SECRET not in json.dumps([serialized, graph])
        assert _pins(graph) == {} and all("pin" not in b for b in serialized["blocks"])
        assert [n["id"] for n in graph["nodes"]] == ["start", "hold", "ask", "done"]
    assert _pins(copied) == {} and SECRET not in json.dumps(copied)
    # The draft itself still holds each one.
    assert set(_pins(draft)) == {"hold", "ask"}


def test_a_bad_pin_saves_nothing(world, flow) -> None:  # noqa: F811
    bad = _graph()
    bad["nodes"][3]["data"]["pin"] = 1
    cases = [_graph("x" * 65536), _graph({"a": "x\x00"}), bad]

    async def fn(call: Any) -> Any:
        assert (await call("member", "PUT", f"/workflows/{flow}",
                           {"graph": _graph({"said": "first"})})).status_code == 200
        got = [await call("member", "PUT", f"/workflows/{flow}", {"graph": g}) for g in cases]
        return got, (await call("member", "GET", f"/workflows/{flow}")).json()["graph"]

    got, stored = _run(world, fn)
    assert [r.status_code for r in got] == [422] * len(cases)
    assert all(r.json()["detail"].startswith("The sample data of the step") for r in got)
    assert _pins(stored) == {"hold": {"said": "first"}}


def test_the_chat_tool_never_reads_the_result_of_a_safe_test(world, flow) -> None:  # noqa: F811
    """The real ``get_workflow_run``, the real ``run_summary`` and FORCE RLS."""
    from acb_common.db import bind_tenant, release_tenant
    from orchestrator import workflow_tools

    def put(run_id: str, sets: str) -> None:
        with world.p.admin_engine.begin() as c:
            c.execute(text(f"UPDATE workflow_runs SET {sets} WHERE id = CAST(:r AS uuid)"),
                      {"r": run_id, "e": f"It broke on {SECRET}"})

    async def fn(call: Any) -> Any:
        put_ = await call("member", "PUT", f"/workflows/{flow}",
                          {"graph": _graph({"said": SECRET}, None)})
        assert put_.status_code == 200, put_.text
        run_id = (await call("member", "POST", f"/workflows/{flow}/safe-test", {})).json()["run_id"]
        assert SECRET in json.dumps((await _ended(call, run_id))["output"])
        token = bind_tenant(str(world.a))
        try:
            said = [await workflow_tools.get_workflow_run(run_id)]
            put(run_id, "status = 'failed', error = :e")
            said.append(await workflow_tools.get_workflow_run(run_id))
            said.append(await workflow_tools._wait_and_report(run_id, 5, str(world.a)))
            put(run_id, "run_mode = NULL, error = :e")
            return said, await workflow_tools.get_workflow_run(run_id)
        finally:
            release_tenant(token)

    safe, real = _run(world, fn)
    for words, status in zip(safe, ["succeeded", "failed", "failed"], strict=True):
        assert SECRET not in words and "Output" not in words and "Error" not in words
        assert status in words and "safe test" in words and "workflow editor" in words
    # Any other run still gives both.
    assert f"Error: It broke on {SECRET}" in real and "Output" in real and "safe test" not in real


def test_the_stored_replay_of_the_stream_sends_the_mark(world, flow, monkeypatch) -> None:  # noqa: F811
    from gateway.routes.workflows import runs

    async def fn(call: Any) -> Any:
        await call("member", "PUT", f"/workflows/{flow}", {"graph": _graph({"said": SECRET}, None)})
        run_id = (await call("member", "POST", f"/workflows/{flow}/safe-test", {})).json()["run_id"]
        await _ended(call, run_id)
        monkeypatch.setattr(runs, "hub_for", lambda _id: None)
        return await call("member", "GET", f"/workflows/runs/{run_id}/stream")

    res = _run(world, fn)
    assert res.status_code == 200, res.text
    events = [json.loads(line[5:]) for line in res.text.splitlines() if line.startswith("data:")]
    marks = {e["node_id"]: e.get("sample_data") for e in events if e["event"] == "node"}
    assert marks == {"start": None, "hold": True, "ask": True, "done": None}
