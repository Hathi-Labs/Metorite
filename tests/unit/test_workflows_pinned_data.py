"""FO-61b (task 6791): the sample data of a step, and the doors that drop it.

Spec: ``project-docs/specs/workflows_app.md`` §16.5, points 10 to 12. Code:
``engine/graph.py`` (the pins), ``engine/safe.py`` and ``engine/runner.py`` (the
safe run), and each door in ``routes/workflows``. No database and no flag. The
real doors on a real database are in ``test_workflows_pinned_data_r8.py``.

Mutations that these tests catch (R7): decide a pin by its value and not by its
key. Read the pin in a real run. Let the ``branch`` of a pin steer an edge. Name
a step with a pin in ``no_data_from``. Put the mark inside the output. Take
``without_pins`` out of one door, or add a door that forgets it. Put the pins
back before the last prompt of the Copilot. Drop one check of ``pin_problem``.
"""
from __future__ import annotations

import ast
import asyncio
import copy
import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException
from gateway.routes.workflows import crud, safe_test
from gateway.routes.workflows.engine import graph as graph_mod
from gateway.routes.workflows.engine.graph import (
    MAX_PIN_BYTES,
    MAX_PIN_DEPTH,
    NODE_TYPES,
    add_pins,
    compile_graph,
    keep_pins,
    pin_problem,
    without_pins,
)
from gateway.routes.workflows.engine.runner import RunOutcome, execute_workflow

from tests.unit.test_workflows_catalog_offer import _run_copilot
from tests.unit.test_workflows_safe_test import CONFIG, DATA_STEPS, _live

SECRET = "The tooth of Asha hurts"
#: Each kind of JSON value. The four empty ones are values too.
VALUES: list[Any] = [{"result": SECRET}, {}, [], [1, {"a": 2}], "text", "", 0, 5, False, True, None]
ACTS = sorted(NODE_TYPES - DATA_STEPS)


def _node(nid: str, ntype: str, config: dict[str, Any] | None = None, **data: Any) -> dict[str, Any]:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": f"Step {nid}", "config": config or {}, **data}}


def _draft(after: dict[str, Any], ntype: str = "agent", **data: Any) -> dict[str, Any]:
    """start -> step (*ntype*) -> after."""
    return {"nodes": [_node("start", "trigger"), _node("step", ntype, CONFIG.get(ntype), **data),
                      after],
            "edges": [{"id": "e1", "source": "start", "target": "step"},
                      {"id": "e2", "source": "step", "target": after["id"]}]}


def _out(value: str = "{{step}}") -> dict[str, Any]:
    return _node("after", "output", {"value": value})


def _model(graph: dict[str, Any], pins: bool = True) -> dict[str, Any]:
    """The run model with no publish check, so each step type builds."""
    run = {"entry": "start",
           "blocks": [{"id": n["id"], "type": n["type"], "config": n["data"]["config"]}
                      for n in graph["nodes"]],
           "connections": [{"source": e["source"], "target": e["target"],
                            "handle": e.get("sourceHandle")} for e in graph["edges"]]}
    return add_pins(run, graph) if pins else run


def _walk(run: dict[str, Any], calls: list[str] | None = None, safe: bool = True,
          emit: Any = None) -> RunOutcome:
    services = dataclasses.replace(_live([] if calls is None else calls), safe=safe)
    return asyncio.run(execute_workflow(run, {"name": "Asha"}, services, emit=emit))


# ── The safe run ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("value", VALUES, ids=repr)
@pytest.mark.parametrize("ntype", ACTS)
def test_a_step_gives_its_sample_data_and_never_runs_or_pauses(ntype: str, value: Any) -> None:
    calls: list[str] = []
    events: list[tuple[str, str, dict[str, Any]]] = []
    out = _walk(_model(_draft(_out(), ntype, pin=value)), calls,
                emit=lambda *e: events.append(e))
    assert calls == []
    assert (out.status, out.paused_nodes, out.wait_until) == ("succeeded", [], {})
    assert out.outputs == [value] and type(out.outputs[0]) is type(value)
    step = out.node_results["step"]
    assert (step["output"], step["sample_data"], step["status"]) == (value, True, "ok")
    assert "sample_data" not in out.node_results["after"] and "stand_in" not in step
    # The live console gets the mark too, beside the output.
    assert [e[2]["sample_data"] for e in events if e[:2] == ("step", "ok")] == [True]


def test_a_path_reads_into_the_sample_data() -> None:
    for pin, path, want in [({"a": [{"b": 0}]}, "a.0.b", 0), ({"a": None}, "a", None),
                            ([7, 8], "1", 8), (5, "a", "{{step.a}}")]:
        out = _walk(_model(_draft(_out(f"{{{{step.{path}}}}}"), pin=pin)))
        assert out.outputs == [want], (pin, path)


@pytest.mark.parametrize("value", VALUES, ids=repr)
def test_a_step_with_sample_data_is_never_named_as_no_data(value: Any) -> None:
    after = _node("after", "condition", {"left": "{{step}}", "op": "not_empty"})
    out = _walk(_model(_draft(after, pin=value)))
    assert out.status == "succeeded"
    assert "no_data_from" not in out.node_results["after"]
    assert _walk(_model(_draft(after))).node_results["after"]["no_data_from"] == ["step"]


def test_a_last_step_with_null_ends_the_run() -> None:
    graph = _draft(_node("after", "agent", CONFIG["agent"], pin=None))
    assert _walk(_model(graph)).status == "succeeded"


@pytest.mark.parametrize("branch", ["true", "false"])
def test_a_branch_in_the_sample_data_steers_no_edge(branch: str) -> None:
    """The gateway accepts a true or false handle on each step, so a pin must not
    open one, and a condition after the step takes its own branch."""
    graph = _draft(_out("x"), pin={"branch": branch, "result": branch == "true"})
    graph["edges"][1]["sourceHandle"] = branch
    out = _walk(_model(graph))
    assert (out.outputs, out.node_results["after"]["status"]) == ([], "skipped")

    ask = _node("ask", "condition", {"left": "{{trigger.name}}", "op": "equals", "right": "Asha"})
    graph = _draft(ask, pin={"branch": branch})
    graph["nodes"] += [_node("yes", "output", {"value": "y"}), _node("no", "output", {"value": "n"})]
    graph["edges"] += [{"id": "t", "source": "ask", "target": "yes", "sourceHandle": "true"},
                       {"id": "f", "source": "ask", "target": "no", "sourceHandle": "false"}]
    assert _walk(_model(graph)).outputs == ["y"]


@pytest.mark.parametrize("ntype", sorted(DATA_STEPS - {"trigger"}))
def test_a_step_that_runs_ignores_a_pin(ntype: str) -> None:
    config = {"condition": {"left": "a", "op": "equals", "right": "a"},
              "set": {"assignments": {"a": 1}}, "output": {"value": "real"}}[ntype]
    graph = _draft(_node("after", ntype, config, pin={"branch": "false", "value": SECRET}))
    out = _walk(_model(graph))
    assert SECRET not in json.dumps(out.node_results)
    # Also when a run model holds one.
    run = _model(graph, pins=False)
    run["blocks"][2]["pin"] = {"value": SECRET}
    assert SECRET not in json.dumps(_walk(run).node_results)


def test_a_real_run_ignores_a_pin_that_got_into_its_model() -> None:
    calls: list[str] = []
    out = _walk(_model(_draft(_out(), "tool", pin={"result": SECRET})), calls, safe=False)
    assert calls == ["run_tool"]
    assert SECRET not in json.dumps(out.node_results)
    assert "sample_data" not in out.node_results["step"]
    out = _walk(_model(_draft(_out(), "approval", pin=None)), safe=False)
    assert (out.status, out.paused_nodes) == ("paused", ["step"])


def test_only_the_safe_door_puts_the_pins_in_the_run_model(monkeypatch: pytest.MonkeyPatch) -> None:
    graph = _draft(_out(), pin={"result": SECRET})
    assert SECRET not in json.dumps(compile_graph(graph))
    names = {p.name for p in _sources() if "add_pins(" in p.read_text(encoding="utf-8")}
    assert names == {"graph.py", "safe_test.py"}
    assert safe_test.add_pins is add_pins


# ── The helpers ─────────────────────────────────────────────────────────────

ODD: list[Any] = [None, [], "x", {}, {"nodes": None}, {"nodes": {}}, {"nodes": [None, 1, "x", []]},
                  {"nodes": [{}, {"data": None}, {"id": 1, "data": []}, {"data": {}}]}]


@pytest.mark.parametrize("shape", ODD, ids=repr)
def test_an_odd_graph_breaks_no_helper(shape: Any) -> None:
    assert without_pins(shape) == shape
    assert pin_problem(shape) is None
    assert keep_pins(shape, _draft(_out(), pin=1)) == shape
    assert keep_pins(shape, shape) == shape


def test_without_pins_takes_each_pin_and_nothing_else() -> None:
    graph = _draft(_out(), pin=None)
    graph["nodes"][2]["data"]["pin"] = 0
    # A key of the config with the same name is a setting of the step.
    graph["nodes"][1]["data"]["config"] = {"pin": "a setting"}
    before = copy.deepcopy(graph)
    clean = without_pins(graph)
    assert graph == before
    for n in before["nodes"]:
        n["data"].pop("pin", None)
    assert clean == before


def test_keep_pins_is_for_the_same_id_and_type_only() -> None:
    stored = _draft(_out(), pin=None)
    stored["nodes"].append(_node("tool", "tool", pin={"a": 1}))
    answer = _draft(_out(), pin="the model made this up")
    answer["nodes"] += [_node("tool", "agent"), _node("new", "tool", pin="made up")]
    answer["nodes"][1]["data"]["label"] = "New name"
    kept = {n["id"]: n["data"] for n in keep_pins(answer, stored)["nodes"]}
    assert kept["step"] == {"label": "New name", "config": CONFIG["agent"], "pin": None}
    assert "pin" not in kept["tool"] and "pin" not in kept["new"]


@pytest.mark.parametrize("pin, words", [
    ("x" * MAX_PIN_BYTES, "64 KiB"),
    ("é" * (MAX_PIN_BYTES // 2), "64 KiB"),
    (float("nan"), "too large"),
    ({"a": [float("inf")]}, "too large"),
    ({"a": "x\x00y"}, "cannot be saved"),
    ({"\ud800": 1}, "cannot be saved"),
], ids=["long", "long bytes", "nan", "infinity", "nul", "half a pair"])
def test_a_save_refuses_a_bad_pin_in_plain_words(pin: Any, words: str) -> None:
    with pytest.raises(HTTPException) as err:
        crud.refuse_bad_pins(_draft(_out(), pin=pin))
    assert err.value.status_code == 422
    assert words in err.value.detail and "Step step" in err.value.detail


def test_the_editor_and_the_gateway_count_the_same_bytes() -> None:
    """``sampleData.test.ts`` reads the same file (FO-61b, repair round 1)."""
    sizes = json.loads((ROOT.parents[3] / "workbench/control_plane/src/app/workflows/lib/sampleSizes.json")
                       .read_text(encoding="utf-8"))
    assert len(sizes) > 10
    for case in sizes:
        room = "x" * (MAX_PIN_BYTES - case["bytes"] - 5)
        value = json.loads(case["json"])
        assert pin_problem(_draft(_out(), pin=[value, room])) is None, case
        assert "64 KiB" in str(pin_problem(_draft(_out(), pin=[value, room + "x"]))), case


def test_the_limits_of_a_pin() -> None:
    assert pin_problem(_draft(_out(), pin="x" * (MAX_PIN_BYTES - 2))) is None  # the two quotes
    assert pin_problem(_draft(_out(), pin="é" * (MAX_PIN_BYTES // 2 - 1))) is None
    deep: Any = 1
    for _ in range(MAX_PIN_DEPTH - 1):
        deep = [deep]
    assert pin_problem(_draft(_out(), pin=deep)) is None
    assert "levels" in str(pin_problem(_draft(_out(), pin=[deep])))
    for value in VALUES:
        assert pin_problem(_draft(_out(), pin=value)) is None


@pytest.mark.parametrize("ntype", sorted(DATA_STEPS))
def test_a_save_refuses_a_pin_on_a_step_that_runs(ntype: str) -> None:
    graph = {"nodes": [_node("n", ntype, pin=1)], "edges": []}
    assert "runs in a safe test" in str(pin_problem(graph))


# ── The Copilot ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("good", [True, False])
def test_no_prompt_holds_a_pin_and_the_answer_keeps_it(
    monkeypatch: pytest.MonkeyPatch, good: bool,
) -> None:
    """The second case is the repair round, which sends the answer back."""
    stored = _draft(_out(), pin={"result": SECRET})
    answer = without_pins(stored)
    if not good:
        answer = {**answer, "edges": [*answer["edges"],
                                      {"id": "bad", "source": "step", "target": "gone"}]}
    out, prompts = _run_copilot(monkeypatch, stored, answer)
    assert len(prompts) == (1 if good else 2)
    assert SECRET not in json.dumps(prompts)
    assert out["graph"]["nodes"][1]["data"]["pin"] == {"result": SECRET}


# ── The doors ───────────────────────────────────────────────────────────────

ROOT = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway"
#: Each function that reads the ``graph`` column of a row, and why no pin leaves.
#: "strips" is ``without_pins`` on that read. A new reader fails here until a person decides.
READERS = {
    ("crud.py", "create_workflow"): "the new row, with no steps",
    ("crud.py", "duplicate_workflow"): "strips",
    ("crud.py", "get_workflow"): "the editor of the draft",
    ("crud.py", "update_workflow"): "the editor of the draft",
    ("crud.py", "validate_workflow"): "gives issues only, from the config",
    ("crud.py", "_refuse_foreign_studio_write"): "compares the config of a write",
    ("copilot.py", "workflow_copilot"): "strips",
    ("publish.py", "publish_workflow"): "strips",
    ("publish.py", "rollback_workflow"): "strips",
    ("publish.py", "enable_workflow"): "reads the trigger of a version, copies nothing",
    ("publish.py", "pause_facts"): "reads the trigger of a version",
    ("runs.py", "compile_draft"): "compile_graph reads no pin",
    ("safe_test.py", "safe_test_workflow"): "the safe run",
}


def _sources() -> list[Path]:
    package = ROOT / "routes/workflows"
    return [*sorted(package.glob("*.py")), *sorted((package / "engine").glob("*.py"))]


def _reads_graph(node: ast.AST) -> bool:
    if isinstance(node, ast.Attribute) and node.attr == "graph":
        return not (isinstance(node.value, ast.Name) and node.value.id == "body")
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "getattr" and isinstance(node.args[1], ast.Constant)
            and node.args[1].value == "graph")


def _functions() -> list[tuple[str, Any]]:
    return [(p.name, fn) for p in _sources()
            for fn in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _strips(fn: ast.AST) -> bool:
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
               and n.func.id == "without_pins" for n in ast.walk(fn))


def test_each_reader_of_a_stored_graph_is_known() -> None:
    found = {(name, fn.name): _strips(fn) for name, fn in _functions()
             if any(_reads_graph(n) for n in ast.walk(fn))}
    assert set(found) == set(READERS)
    assert {k for k, strips in found.items() if strips} == {
        k for k, why in READERS.items() if why == "strips"}


def test_each_insert_of_a_graph_strips_the_pins() -> None:
    """A version, and a copy of a workflow. The words are in the SQL of each door."""
    doors = set()
    for name, fn in _functions():
        if any(isinstance(n, ast.Constant) and isinstance(n.value, str)
               and "INSERT INTO" in n.value and ":graph" in n.value for n in ast.walk(fn)):
            doors.add((name, fn.name))
            assert _strips(fn), (name, fn.name)
    assert doors == {("crud.py", "duplicate_workflow"), ("publish.py", "publish_workflow"),
                     ("publish.py", "rollback_workflow")}


def test_the_catalog_names_the_steps_that_take_sample_data() -> None:
    from gateway.routes.workflows.engine.safe import takes_pin

    assert {t for t in NODE_TYPES if takes_pin(t)} == set(ACTS)
    assert takes_pin("sends_a_fax")  # a type that no slice made yet
    assert graph_mod.PIN_KEY == "pin" and MAX_PIN_BYTES == 65536


def test_the_catalog_route_serves_them(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import asynccontextmanager

    from gateway.routes.workflows import catalog

    class _Db:
        async def execute(self, *_: Any) -> Any:
            return SimpleNamespace(fetchall=lambda: [])

    @asynccontextmanager
    async def _session() -> Any:
        yield _Db()

    monkeypatch.setattr(catalog, "_tenant_session", _session)
    user = SimpleNamespace(organization_id=None)
    assert asyncio.run(catalog.get_catalog(user=user))["sample_data_types"] == ACTS
