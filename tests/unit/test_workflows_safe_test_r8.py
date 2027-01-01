"""FO-61a (task 4475) on a real database: the safe test door and "Run again".

Spec: ``project-docs/specs/workflows_app.md`` §16.5. Code:
``routes/workflows/safe_test.py``. The members, the roles and the app role come
from ``test_workflows_author_gate_r8.py``: the real router, the real
``resolve_access`` and FORCE RLS.

Mutations that these tests catch (R7): drop ``AUTHOR_GATE``. Drop the workflow
from ``_INPUT_SQL``. Drop ``run_mode`` from the insert. Drop the ``run_mode``
test of either "last run" in ``crud.list_workflows``. Let the post refusal of
``service.start_run`` stop a safe test. Hand the run the live
services (the approval then pauses it).

The chat tool (task 6794) runs on the same router in the last test. Mutation:
post the safe test of the tool to ``/run`` -> red.

⚠️ A skip is not a pass. The gate is ``TENANT_LADDER_DATABASE_URL``.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_skills import ask_tools
from acb_skills import studio_tools as st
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

pytestmark = _DB_GATE


def _node(nid: str, ntype: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


#: Each kind of pause and two sends. A real run would stop at the approval. A real
#: Test of this draft is refused before its row, for its channel post.
_CHAIN = [
    _node("start", "trigger"), _node("ask", "approval", {"message": "Send?"}),
    _node("post", "channel_post", {"channel_id": str(uuid.uuid4()), "text": "Booked"}),
    _node("send", "tool", {"action": "http.request",
                           "args": {"method": "GET", "url": "https://example.com"}}),
    _node("hold", "wait", {"seconds": 3600}),
    _node("done", "output", {"value": "Hello {{trigger.name}}"}),
]
GRAPH = {"nodes": _CHAIN, "edges": [
    {"id": f"e{i}", "source": a["id"], "target": b["id"]}
    for i, (a, b) in enumerate(itertools.pairwise(_CHAIN))]}


@pytest.fixture
def flows(world: Any) -> Iterator[dict[str, str]]:  # noqa: F811
    """Two draft workflows of org A and one of org B, each with a past run."""
    ids: dict[str, str] = {}
    with world.p.admin_engine.begin() as c:
        for key, org in (("a1", world.a), ("a2", world.a), ("b1", world.b)):
            ids[key] = str(c.execute(text(
                "INSERT INTO workflows (name, description, owner_email, hook_token, graph, "
                "organization_id) VALUES (:n, '', :e, :t, CAST(:g AS jsonb), CAST(:o AS uuid)) "
                "RETURNING id"),
                {"n": f"safe {key} {TAG}", "e": _email("owner"), "t": uuid.uuid4().hex,
                 "g": json.dumps(GRAPH), "o": org}).scalar())
            ids[f"run_{key}"] = str(c.execute(text(
                "INSERT INTO workflow_runs (workflow_id, workflow_name, version, trigger_kind, "
                "trigger_payload, status, started_by, delivery_key, started_at, organization_id) "
                "VALUES (:w, 'x', 1, 'event', CAST(:p AS jsonb), 'failed', 'event:crm', :k, "
                "now() - interval '1 hour', CAST(:o AS uuid)) RETURNING id"),
                {"w": ids[key], "p": json.dumps({"name": f"stored {key}"}), "k": f"key-{key}",
                 "o": org}).scalar())
    yield ids
    with world.p.admin_engine.begin() as c:
        for key in ("a1", "a2", "b1"):
            c.execute(text("DELETE FROM workflow_runs WHERE workflow_id = :w"), {"w": ids[key]})
            c.execute(text("DELETE FROM workflows WHERE id = :w"), {"w": ids[key]})


async def _ended(call: Any, run_id: str) -> dict[str, Any]:
    async with asyncio.timeout(30):
        while True:
            run = (await call("member", "GET", f"/workflows/runs/{run_id}")).json()
            if run["status"] != "running":
                return run
            await asyncio.sleep(0.05)


def _count(world: Any, sql: str, **binds: Any) -> int:  # noqa: F811
    with world.p.admin_engine.connect() as c:
        return int(c.execute(text(sql), binds).scalar() or 0)


def test_a_safe_test_walks_the_whole_draft_and_leaves_nothing_open(world, flows) -> None:  # noqa: F811
    async def fn(call: Any) -> Any:
        res = await call("member", "POST", f"/workflows/{flows['a1']}/safe-test",
                         {"payload": {"name": "Asha"}})
        assert res.status_code == 202, res.text
        run = await _ended(call, res.json()["run_id"])
        runs = (await call("member", "GET", f"/workflows/{flows['a1']}/runs")).json()
        listed = (await call("member", "GET", "/workflows")).json()
        return run, runs, next(w for w in listed if w["id"] == flows["a1"])

    cards = "SELECT count(*) FROM pending_actions"
    before = _count(world, cards)
    run, runs, card = _run(world, fn)
    assert (run["status"], run["error"], run["run_mode"]) == ("succeeded", None, "safe")
    assert run["output"] == ["Hello Asha"]
    assert {k: v["output"].get("test_stub") for k, v in run["node_results"].items()} == {
        "start": None, "ask": True, "post": True, "send": True, "hold": True, "done": None}
    assert [r["run_mode"] for r in runs] == ["safe", None]
    # The gallery shows the last REAL run.
    assert card["last_run_status"] == "failed"
    assert card["last_run_at"] == runs[1]["started_at"] != runs[0]["started_at"]
    assert _count(world, cards) == before
    assert _count(world, "SELECT count(*) FROM workflow_run_pauses WHERE run_id = :r",
                  r=run["id"]) == 0


def test_run_again_uses_the_stored_input_and_no_key_of_the_first_run(world, flows) -> None:  # noqa: F811
    async def fn(call: Any) -> Any:
        res = await call("member", "POST", f"/workflows/{flows['a1']}/safe-test",
                         {"from_run_id": flows["run_a1"]})
        assert res.status_code == 202, res.text
        return await _ended(call, res.json()["run_id"])

    run = _run(world, fn)
    assert (run["status"], run["output"]) == ("succeeded", ["Hello stored a1"])
    assert run["trigger_payload"] == {"name": "stored a1"}
    assert _count(world, "SELECT count(*) FROM workflow_runs WHERE id = :r AND run_mode = 'safe' "
                  "AND trigger_kind = 'manual' AND delivery_key IS NULL AND record_id IS NULL "
                  "AND conversation_key IS NULL", r=run["id"]) == 1


def test_the_door_refuses_and_starts_nothing(world, flows) -> None:  # noqa: F811
    cases = [
        # The run of another workflow, of another org, an unknown id and no id.
        ("member", "a1", {"from_run_id": flows["run_a2"]}, 404),
        ("member", "a1", {"from_run_id": flows["run_b1"]}, 404),
        ("member", "a1", {"from_run_id": str(uuid.uuid4())}, 404),
        ("member", "a1", {"from_run_id": "x"}, 404),
        ("member", "a1", {"from_run_id": ""}, 404),
        ("member", "a1", {"from_run_id": flows["run_a1"], "payload": {"name": "x"}}, 422),
        ("member", "b1", {}, 404),  # the workflow of another org
        ("studio_denied", "a1", {}, 403),
        ("workflows_denied", "a1", {}, 403),
    ]

    async def fn(call: Any) -> list[int]:
        return [(await call(who, "POST", f"/workflows/{flows[wf]}/safe-test", body)).status_code
                for who, wf, body, _ in cases]

    assert _run(world, fn) == [c[3] for c in cases]
    assert _count(world, "SELECT count(*) FROM workflow_runs WHERE run_mode = 'safe'") == 0


def test_the_chat_starts_a_safe_test_and_names_the_steps_with_no_data(
    world, flows, monkeypatch,  # noqa: F811
) -> None:
    """Task 6794: the real tools over the real router, with no card at any point."""
    graph = json.loads(json.dumps(GRAPH))
    graph["nodes"][-1]["data"]["config"]["value"] = "{{trigger.name}} / {{send.body}}"
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE workflows SET graph = CAST(:g AS jsonb) WHERE id = :w"),
                  {"g": json.dumps(graph), "w": flows["a1"]})
    sent: list[str] = []

    async def no_card(*_a: Any, **_k: Any) -> bool:
        raise AssertionError("a safe test showed a card")

    async def fn(call: Any) -> Any:
        class Client:
            """The HTTP client of the tools: each request goes to the real router."""

            async def __aenter__(self) -> Client:
                return self

            async def __aexit__(self, *_exc: Any) -> None:
                return None

            async def request(self, method: str, url: str, headers: Any = None,
                              json: Any = None) -> Any:
                path = "/" + url.split("//", 1)[1].split("/", 1)[1]
                sent.append(f"{method} {path.rsplit('/', 1)[1]}")
                return await call("member", method, path, json)

        monkeypatch.setattr(st.httpx, "AsyncClient", lambda **_kw: Client())
        first = await st.studio_workflow_run(
            flows["a1"], '{"name": "Asha", "test_stub": true, "approved": true}', safe=True)
        assert first["ok"], first
        await _ended(call, first["run_id"])
        read = await st.studio_workflow_runs(run_id=first["run_id"])
        again = await st.studio_workflow_run(flows["a1"], safe=True, from_run_id=flows["run_a1"])
        assert again["ok"], again
        await _ended(call, again["run_id"])
        other = [await st.studio_workflow_run(flows["a1"], safe=True, from_run_id=flows[r])
                 for r in ("run_a2", "run_b1")]
        return first, read, again, other

    # The fake client replaces ``httpx.AsyncClient`` of the module, which is the
    # client of ``_run`` too, so ``fn`` sets it after ``_run`` made its own.
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")
    monkeypatch.setattr(st, "_current_user_email", lambda: _email("member"))
    monkeypatch.setattr(ask_tools, "request_confirmation", no_card)
    _first, read, again, other = _run(world, fn)
    assert read["safe_test"] is True and read["status"] == "succeeded"
    assert read["step_states"] == {"did_not_run": 4, "ok": 2} and read["no_data_steps"] == 1
    assert '"step":"start","state":"ok"}' in read["run"]  # the input holds the mark
    assert '"step":"done","state":"ok","no_data_from":["send"]' in read["run"]
    assert '"step":"send","state":"did_not_run","gave":"no data"' in read["run"]
    assert [(o["ok"], o["status"], o["errors"][0]["message"]) for o in other] == [
        (False, 404, "Run not found")] * 2
    assert [s for s in sent if s.startswith("POST")] == ["POST safe-test"] * 4
    assert _count(world, "SELECT count(*) FROM workflow_runs WHERE workflow_id = :w "
                  "AND run_mode IS NULL", w=flows["a1"]) == 1  # the seeded run only
    assert _count(world, "SELECT count(*) FROM workflow_runs WHERE id = :r AND run_mode = 'safe' "
                  "AND trigger_payload->>'name' = 'stored a1'", r=again["run_id"]) == 1


def test_run_again_keeps_the_writer_of_the_input_on_the_new_run(world, flows) -> None:  # noqa: F811
    """Task 7410. An event started the stored run, so its input is of an unknown writer. The new run
    says it at the start and in each later read, also after a second "Run again". No answer and no
    step holds the marker. Mutations: pass no ``other_input`` to ``start_run``, or read the payload
    with no ``_stored_input`` -> red."""
    from gateway.routes.workflows.core import OTHER_INPUT

    graph = json.loads(json.dumps(GRAPH))
    graph["nodes"][-1]["data"]["config"]["value"] = "{{trigger}}"
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE workflows SET graph = CAST(:g AS jsonb) WHERE id = :w"),
                  {"g": json.dumps(graph), "w": flows["a1"]})
    path = f"/workflows/{flows['a1']}"

    async def fn(call: Any) -> Any:
        async def start(who: str, body: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
            res = await call(who, "POST", f"{path}/safe-test", body)
            assert res.status_code == 202, res.text
            return res.json()["other_member"], await _ended(call, res.json()["run_id"])

        own = await start("owner", {"payload": {"name": "Asha"}})
        again = await start("owner", {"from_run_id": flows["run_a1"]})
        third = await start("owner", {"from_run_id": again[1]["id"]})
        fourth = await start("owner", {"from_run_id": own[1]["id"]})
        theirs = await start("member", {"payload": {"name": "Asha"}})
        mixed = await start("owner", {"from_run_id": theirs[1]["id"]})
        rows = {r["id"]: r["other_member"] for r in (await call("owner", "GET", f"{path}/runs")).json()}
        ones = {i: (await call("owner", "GET", f"/workflows/runs/{i}")).json()["other_member"]
                for i in rows}
        return [own, again, third, fourth, theirs, mixed], rows, ones

    started, rows, ones = _run(world, fn)
    assert [said for said, _run_ in started] == [False, True, True, False, True, True]
    for said, run in started:
        assert rows[run["id"]] is ones[run["id"]] is said, run["id"]
        assert run["status"] == "succeeded" and OTHER_INPUT not in json.dumps(run)
    for _said, run in started[1:3]:
        assert run["trigger_payload"] == {"name": "stored a1"} == run["output"][0]
    assert _count(world, "SELECT count(*) FROM workflow_runs WHERE workflow_id = :w "
                  f"AND trigger_payload ->> '{OTHER_INPUT}' = 'true'", w=flows["a1"]) == 3


def test_a_refused_safe_test_says_who_owns_the_draft(world) -> None:  # noqa: F811
    """Task 7410. The seed workflow has no step, so the check of the draft refuses it."""
    async def fn(call: Any) -> Any:
        return [await call(who, "POST", f"/workflows/{world.wid}/safe-test", {"payload": {}})
                for who in ("owner", "member")]

    got = _run(world, fn)
    assert [(r.status_code, r.json()["detail"]["error"]) for r in got] == [(422, "graph_invalid")] * 2
    assert [r.json()["detail"]["other_member"] for r in got] == [False, True]
    assert all("@" not in r.text for r in got)
