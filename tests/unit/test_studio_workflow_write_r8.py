"""STU-B2c-2d: one parked decision approves one Studio write of a workflow node.

Spec: ``project-docs/specs/ai_studio.md`` row B2c-2d (task 1867). Owner
decision of 2026-11-06, option (a): for an unattended workflow run, the AUTO-7b
parked decision on the owner's private task is the ONE approval. After it, the
``studio_write`` node reaches the Studio door by an internal path
(``invoke.run_workflow_write``) that opens NO second card.

Code: ``routes/workflows/engine/graph.py`` (the node and its graph check),
``engine/handlers.py`` (the seam), ``service._studio_writer`` (the refusals and
the decision read), ``service.resume_run(decided=True)``,
``scheduler.scan_decided_pauses``, ``park.approves_one_write`` and
``studio/invoke.run_workflow_write``.

**Hermetic** (no database): the graph rules, the refusal of each run that is
not the unattended parked path, and the source fences.

**R8** (the class carries ``_DB_GATE``): the real seams on a dedicated
database, as a role that is NOT a superuser and has NO BYPASSRLS, two orgs.

Run (a PRIVATE database, because the fixture drops ``<db>_studiowf``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_workflow_write_r8.py -v -rs

Without the database each R8 test SKIPS. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import os
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

import action_broker.broker as broker
from acb_common import get_settings
from acb_common.no_person import no_person_scope
from gateway.routes.projects import decisions
from gateway.routes.studio import invoke
from gateway.routes.workflows import park, scheduler, service, unattended
from gateway.routes.workflows.engine.graph import (
    NODE_TYPES,
    compile_graph,
    runtime_gate_of,
    validate_graph,
)
from gateway.routes.workflows.engine.handlers import NodeExecutionError, NodeServices
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import triggers_off

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_WAIT = 60

ORG = "0d4b8f5e-0000-4000-8000-0000000000b2"
PKG = "7a1c0e55-0000-4000-8000-0000000000c3"


def _node(nid: str, ntype: str, label: str | None = None, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": label or nid, "config": config or {}}}


def _edges(*pairs: tuple[str, str]) -> list[dict]:
    return [{"id": f"{a}->{b}", "source": a, "target": b} for a, b in pairs]


#: F10b-2a. A fixed record id of the hermetic tests. WFC-4a-2b-2: the park
#: reads the record of an update, so each R8 update names a seeded record.
CLOSE_REC = "5e1f0c2a-0000-4000-8000-0000000000d4"


def _write_config(pkg: str = PKG, **over: Any) -> dict:
    return {"package_id": pkg, "action": "add",
            "data": {"site": "Plant 4", "status": "planned"}, **over}


def _graph(*, gates: int = 1, write_cfg: dict | None = None) -> dict:
    """trigger -> gate -> write [-> gate2] -> done."""
    nodes = [_node("start", "trigger", config={"kind": "schedule"}),
             _node("gate", "approval", "Approve the write"),
             _node("write", "studio_write", config=write_cfg or _write_config())]
    chain = ["start", "gate", "write"]
    if gates == 2:
        nodes.append(_node("gate2", "approval", "Approve again"))
        chain.append("gate2")
    nodes.append(_node("done", "output", config={"value": "end"}))
    chain.append("done")
    return {"nodes": nodes, "edges": _edges(*itertools.pairwise(chain))}


def _codes(graph: dict) -> list[str]:
    return [i.code for i in validate_graph(graph)]


# ══ Hermetic ════════════════════════════════════════════════════════════════

# ── The node and its graph check ────────────────────────────────────────────


def test_the_node_type_exists_and_a_valid_graph_compiles() -> None:
    assert "studio_write" in NODE_TYPES
    compiled = compile_graph(_graph())
    assert {b["id"]: b["type"] for b in compiled["blocks"]}["write"] == "studio_write"
    assert runtime_gate_of(compiled, "write") == "gate"


def test_a_write_must_follow_an_approval_directly() -> None:
    nodes = [_node("start", "trigger"), _node("gate", "approval"),
             _node("mid", "set", config={"assignments": {}}),
             _node("write", "studio_write", config=_write_config())]
    two_down = {"nodes": nodes, "edges": _edges(("start", "gate"), ("gate", "mid"),
                                                ("mid", "write"))}
    assert "studio_write_without_approval" in _codes(two_down)
    no_gate = {"nodes": [nodes[0], nodes[3]], "edges": _edges(("start", "write"))}
    assert "studio_write_without_approval" in _codes(no_gate)
    assert runtime_gate_of(compile_graph(_graph()), "done") is None


def test_one_approval_clears_one_write_only() -> None:
    nodes = [_node("start", "trigger"), _node("gate", "approval"),
             _node("w1", "studio_write", config=_write_config()),
             _node("w2", "studio_write", config=_write_config())]
    graph = {"nodes": nodes, "edges": _edges(("start", "gate"), ("gate", "w1"),
                                             ("gate", "w2"))}
    issues = validate_graph(graph)
    assert [i.code for i in issues] == ["approval_clears_one_write"]
    # The run-time twin refuses the same shape, for a draft that skips publish.
    run_model = {"blocks": [{"id": n["id"], "type": n["type"]} for n in nodes],
                 "connections": [{"source": e["source"], "target": e["target"]}
                                 for e in graph["edges"]]}
    assert runtime_gate_of(run_model, "w1") is None
    assert runtime_gate_of(run_model, "w2") is None


@pytest.mark.parametrize(("cfg", "code"), [
    (_write_config(data={"site": "{{trigger.site}}"}), "templated_config"),
    (_write_config(organization_id=ORG), "unknown_field"),
    (_write_config(member="x@y.test"), "unknown_field"),
    (_write_config(pkg="not-a-uuid"), "missing_config"),
    (_write_config(action="Bad Action"), "missing_config"),
    (_write_config(data=["x"]), "missing_config"),
    (_write_config(record_id="nope"), "missing_config"),
])
def test_the_config_is_literal_and_names_four_keys(cfg: dict, code: str) -> None:
    assert code in _codes(_graph(write_cfg=cfg))


# ── The refusals of the seam ────────────────────────────────────────────────

_PARKED = service.ParkedApproval(decision_id=str(uuid.uuid4()), pause_id=str(uuid.uuid4()),
                                 gate="gate")


def _all_flags(monkeypatch, orgs: str = ORG) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "auto_park_orgs", orgs)
    monkeypatch.setattr(settings, "decisions_orgs", orgs)
    monkeypatch.setattr(settings, "studio_orgs", orgs)
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=orgs))


def _writer(**over: Any) -> Any:
    kw: dict[str, Any] = {"run_id": str(uuid.uuid4()), "workflow_id": str(uuid.uuid4()),
                          "organization_id": ORG, "trigger_kind": "schedule",
                          "serialized": compile_graph(_graph()), "parked": _PARKED}
    kw.update(over)
    return service._studio_writer(**kw)


def _no_reads(monkeypatch) -> list[str]:
    """Each read past the refusals is a failure: the owner read, the decision
    read and the door."""
    seen: list[str] = []

    async def _owner(*_a: Any) -> tuple[str, str]:
        seen.append("owner")
        raise AssertionError("the owner was read")

    async def _door(**_k: Any) -> dict:
        seen.append("door")
        raise AssertionError("the door was called")

    monkeypatch.setattr(service, "_workflow_owner", _owner)
    monkeypatch.setattr(invoke, "run_workflow_write", _door)
    return seen


async def _call(writer: Any, *, marked: bool = True) -> Any:
    if not marked:
        return await writer("write", _write_config())
    with no_person_scope():
        return await writer("write", _write_config())


@pytest.mark.parametrize(("over", "marked", "code"), [
    ({"organization_id": None}, True, service.STUDIO_NO_ORG),
    ({"organization_id": ""}, True, service.STUDIO_NO_ORG),
    ({"trigger_kind": "manual"}, True, service.STUDIO_NOT_SCHEDULED),
    ({"trigger_kind": "api"}, True, service.STUDIO_NOT_SCHEDULED),
    ({"trigger_kind": "event"}, True, service.STUDIO_NOT_SCHEDULED),
    ({"trigger_kind": "webhook"}, True, service.STUDIO_NOT_SCHEDULED),
    ({}, False, service.STUDIO_UNMARKED),
    ({"parked": None}, True, service.STUDIO_NO_DECISION),
    ({"parked": service.ParkedApproval(decision_id=str(uuid.uuid4()),
                                       pause_id=str(uuid.uuid4()), gate="done")},
     True, service.STUDIO_BAD_GATE),
])
def test_each_run_that_is_not_the_parked_path_refuses_before_any_read(
    monkeypatch, over: dict, marked: bool, code: str,
) -> None:
    _all_flags(monkeypatch)
    seen = _no_reads(monkeypatch)
    with pytest.raises(NodeExecutionError) as refused:
        asyncio.run(_call(_writer(**over), marked=marked))
    assert f"({code})" in str(refused.value)
    assert seen == []


@pytest.mark.parametrize("off", ["auto_park_orgs", "decisions_orgs", "studio_orgs",
                                 "workflow_unattended_orgs"])
def test_each_of_the_four_flags_off_refuses(monkeypatch, off: str) -> None:
    _all_flags(monkeypatch)
    if off == "workflow_unattended_orgs":
        monkeypatch.setattr(unattended, "get_settings",
                            lambda: SimpleNamespace(workflow_unattended_orgs=""))
    else:
        monkeypatch.setattr(get_settings(), off, "")
    seen = _no_reads(monkeypatch)
    with pytest.raises(NodeExecutionError) as refused:
        asyncio.run(_call(_writer()))
    assert f"({service.STUDIO_FLAG_OFF})" in str(refused.value)
    assert seen == []


def test_the_node_without_a_seam_fails() -> None:
    from gateway.routes.workflows.engine.handlers import execute_node

    async def _none(*_a: Any) -> Any:
        return None

    services = NodeServices(run_agent=_none, run_tool=_none, get_module_code=_none)
    with pytest.raises(NodeExecutionError):
        asyncio.run(execute_node({"id": "write", "type": "studio_write",
                                  "config": _write_config()}, {}, services))


def test_the_internal_door_refuses_with_no_org_or_the_switch_off(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", "")

    async def go(org: str) -> dict:
        return await invoke.run_workflow_write(
            organization_id=org, member="o@a.test", package_id=PKG, action="add",
            data={}, record_id=None, run_id="r", node_id="write", expected_digest="d",
            decision_id="x")

    assert asyncio.run(go(""))["code"] == invoke.WORKFLOW_NO_ORG
    assert asyncio.run(go(ORG))["code"] == invoke.WORKFLOW_STUDIO_OFF


# ── Fix round 1: the question names the write, and the digest binds it ──────


def test_the_question_names_the_verb_the_object_and_the_package() -> None:
    plan = SimpleNamespace(package_name="Visits", object="visit", op="delete",
                           uses="object:visit.delete")
    question = park.park_write_question("Weekly check", plan)
    assert question == 'Let "Weekly check" delete a record of visit in "Visits"?'
    long = park.park_write_question("W" * 200, SimpleNamespace(
        package_name="P" * 200, object="o" * 200, op="create", uses="object:o.create"))
    assert len(long) <= park.QUESTION_MAX


def test_the_detail_names_the_action_and_the_fields_and_hides_a_secret() -> None:
    plan = SimpleNamespace(package_name="Visits", object="visit", op="update",
                           uses="object:visit.update")
    detail = park.park_write_detail(plan, PKG, {"site": "Plant 4", "api_token": "s3cr3t"})
    assert "object:visit.update" in detail and '"Visits"' in detail and PKG in detail
    assert 'site: "Plant 4"' in detail
    assert "api_token: (hidden)" in detail and "s3cr3t" not in detail


def test_fifteen_fields_each_appear_or_are_counted_and_the_text_stays_bounded() -> None:
    """Fix round 2: the detail never drops a field in silence."""
    plan = SimpleNamespace(package_name="P" * 200, object="visit", op="create",
                           uses="object:visit.create")
    data = {f"field_{i:02d}_{'x' * 30}": "v" * 300 for i in range(15)}
    detail = park.park_write_detail(plan, PKG, data)
    assert len(detail) <= park._DETAIL_MAX
    assert "Fields (15):" in detail
    # Each key of the fifteen is named: the long values give way to the keys.
    assert [k for k in data if k not in detail] == []
    assert "Values not shown for:" in detail
    # Many fields with long keys: the count names what does not fit.
    wide = {f"k{i:03d}_{'y' * 34}": i for i in range(200)}
    detail = park.park_write_detail(plan, None, wide)
    assert len(detail) <= park._DETAIL_MAX
    shown = [k for k in wide if k in detail]
    assert 0 < len(shown) < len(wide)
    assert f"{len(wide) - len(shown)} more fields not shown." in detail
    # A short write names every field and its value, with no marker.
    small = park.park_write_detail(plan, None, {"site": "a", "amount": 4})
    assert '- site: "a"' in small and "- amount: 4" in small
    assert "not shown" not in small


@pytest.mark.parametrize("key", ["access_key", "private_key", "pin", "auth_header", "key"])
def test_each_new_secret_word_hides_its_value(key: str) -> None:
    plan = SimpleNamespace(package_name="Visits", object="visit", op="update",
                           uses="object:visit.update")
    detail = park.park_write_detail(plan, None, {key: "s3cr3t-value"})
    assert f"{key}: (hidden)" in detail and "s3cr3t-value" not in detail


def test_the_digest_binds_each_part_of_the_write() -> None:
    base = {"package_id": PKG, "action": "add", "uses": "object:visit.create",
            "record_id": None, "data": {"site": "a", "status": "planned"}}
    first = invoke.workflow_write_digest(**base)
    assert first == invoke.workflow_write_digest(**{**base, "data": {
        "status": "planned", "site": "a"}})
    for key, value in (("package_id", str(uuid.uuid4())), ("action", "add2"),
                       ("uses", "object:visit.delete"), ("record_id", PKG),
                       ("data", {"site": "b", "status": "planned"})):
        assert invoke.workflow_write_digest(**{**base, key: value}) != first, key


# ── WFC-4a-2b-2: the card names the record, and the verb fits the id ───────


def _fake_plan(monkeypatch, uses: str,
               title: tuple[str | None, bool, bool] = ("Plant 4", False, False)):
    """``plan_workflow_write`` past ``_check``: a package of the member that
    declares *uses*, and a title read that answers *title*."""
    from acb_common.studio_manifest import parse_uses

    async def _check(db, member, pid, action, out, **kw):
        out.uses, out.refusal, out.set_values = uses, None, None
        return SimpleNamespace(name="Visits", id=PKG, live_version=1), parse_uses(uses)

    reads: list[str] = []

    async def _title(db, member, package, object_name, record_id):
        reads.append(record_id)
        return title

    monkeypatch.setattr(invoke, "_check", _check)
    monkeypatch.setattr(invoke, "_plan_title", _title)

    def plan(record_id: Any, action: str = "edit") -> Any:
        return asyncio.run(invoke.plan_workflow_write(
            None, member="o@a.test", package_id=PKG, action=action,
            data={"site": "Plant 5"}, record_id=record_id))

    return plan, reads


_MISMATCH, _NO_DELETE = "write_verb_mismatch", "workflow_delete_refused"


@pytest.mark.parametrize(("uses", "record_id", "reason"), [
    ("object:visit.create", CLOSE_REC, _MISMATCH),
    ("object:visit.update", None, _MISMATCH),
    ("object:visit.update", "", _MISMATCH),
    ("object:visit.update", "not-a-uuid", _MISMATCH),
    ("object:visit.update", 7, _MISMATCH),
    ("object:visit.delete", CLOSE_REC, _NO_DELETE),
    ("object:visit.delete", None, _NO_DELETE),
], ids=["create-with-id", "update-no-id", "update-empty-id", "update-bad-id",
        "update-int-id", "delete-with-id", "delete-no-id"])
def test_a_plan_whose_verb_and_record_id_disagree_is_refused_with_its_reason(
        monkeypatch, uses, record_id, reason) -> None:
    """Fix round P2-3. Each refusal names its own reason, never
    write_unresolved, so the run names what is wrong."""
    plan, reads = _fake_plan(monkeypatch, uses)
    with pytest.raises(invoke.WorkflowPlanRefused) as refused:
        plan(record_id)
    assert refused.value.reason == reason
    assert (invoke.WORKFLOW_VERB_MISMATCH, invoke.WORKFLOW_NO_DELETE) == (_MISMATCH, _NO_DELETE)
    assert reads == [], "a refused plan reads no title"


def test_each_plan_refusal_fails_the_run_with_its_own_words() -> None:
    """Fix round P2-3. The gate fails the run with no card, in plain words."""
    assert service._gate_fail_words(_NO_DELETE) == service._DELETE_REFUSED_ERROR
    assert service._gate_fail_words(_MISMATCH) == service._VERB_MISMATCH_ERROR
    assert service._gate_fail_words(park.RECORD_GONE) == service._RECORD_GONE_ERROR
    assert service._gate_fail_words(park.WRITE_UNRESOLVED) == service._WRITE_UNRESOLVED_ERROR
    assert service._gate_fail_words("no_owner") is None
    assert f"({_NO_DELETE})" in service._DELETE_REFUSED_ERROR
    assert f"({_MISMATCH})" in service._VERB_MISMATCH_ERROR


def test_a_title_that_the_view_hides_keeps_the_card_and_a_gone_record_does_not(
        monkeypatch) -> None:
    """Fix round P2-1. ``record_titles`` gives None both for a gone record and
    for a title field that the member's view hides. ``get_record`` with the
    same viewer tells them apart: a record it reads keeps the card with the
    title hidden, and only a record it does not read is gone."""
    from gateway.studio import objects_store

    fields = (SimpleNamespace(key="site", type="text", many=False),)
    target = SimpleNamespace(id=str(uuid.UUID(int=1)), name="visit", fields=fields)
    found: dict[str, Any] = {"record": SimpleNamespace(id=CLOSE_REC)}
    viewers: list[Any] = []

    async def _object(db, name, *, package_id):
        return target

    async def _titles(db, oid, ids, *, package_id, viewer, only_keys=None):
        viewers.append(viewer)
        return dict.fromkeys(ids)

    async def _get(db, oid, rid, *, package_id, viewer, budget_s=None):
        viewers.append(viewer)
        return found["record"]

    monkeypatch.setattr(objects_store, "get_object_by_name", _object)
    monkeypatch.setattr(objects_store, "record_titles", _titles)
    monkeypatch.setattr(objects_store, "get_record", _get)
    package = SimpleNamespace(id=PKG, name="Visits")

    def read() -> Any:
        return asyncio.run(invoke._plan_title(None, "o@a.test", package, "visit", CLOSE_REC))

    assert read() == (None, True, False)
    assert {v.email for v in viewers} == {"o@a.test"}
    plan = SimpleNamespace(package_name="Visits", object="visit", op="update",
                           uses="object:visit.update", title=None, title_hidden=True)
    assert park.park_write_question("Weekly check", plan) == (
        'Let "Weekly check" change (hidden) in visit of "Visits"?')
    found["record"] = None
    assert read() == (None, False, True)


def test_a_plan_of_an_update_reads_the_title_and_a_create_reads_none(monkeypatch) -> None:
    plan, reads = _fake_plan(monkeypatch, "object:visit.update")
    got = plan(CLOSE_REC)
    assert (got.title, got.title_hidden, got.record_gone) == ("Plant 4", False, False)
    assert reads == [CLOSE_REC]
    plan, reads = _fake_plan(monkeypatch, "object:visit.update", (None, False, True))
    assert plan(CLOSE_REC).record_gone is True
    plan, reads = _fake_plan(monkeypatch, "object:visit.update", (None, True, False))
    got = plan(CLOSE_REC)
    assert (got.title, got.title_hidden, got.record_gone) == (None, True, False)
    plan, reads = _fake_plan(monkeypatch, "object:visit.create")
    got = plan(None, action="add")
    assert (got.title, got.record_gone) == (None, False) and reads == []


def test_the_digest_is_the_same_with_and_without_a_title(monkeypatch) -> None:
    """Decision 1. The title never enters the digest."""
    digests = set()
    for title in (("Plant 4", False, False), ("T" * 300, False, False), ("x", True, False),
                  (None, True, False), (None, False, True)):
        plan, _reads = _fake_plan(monkeypatch, "object:visit.update", title)
        digests.add(plan(CLOSE_REC).digest)
    assert digests == {invoke.workflow_write_digest(
        package_id=PKG, action="edit", uses="object:visit.update", record_id=CLOSE_REC,
        data={"site": "Plant 5"})}


def _titled(title: str | None, hidden: bool = False) -> Any:
    return SimpleNamespace(package_name="Visits", object="visit", op="update",
                           uses="object:visit.update", title=title, title_hidden=hidden)


def test_the_question_and_the_detail_name_the_title() -> None:
    plan = _titled("Plant 4")
    assert park.park_write_question("Weekly check", plan) == (
        'Let "Weekly check" change "Plant 4" in visit of "Visits"?')
    detail = park.park_write_detail(plan, CLOSE_REC, {"site": "x"})
    assert f"Record: Plant 4 ({CLOSE_REC})" in detail


def test_a_hidden_title_shows_hidden_and_keeps_the_id() -> None:
    plan = _titled("s3cr3t-title", hidden=True)
    question = park.park_write_question("Weekly check", plan)
    assert question == 'Let "Weekly check" change (hidden) in visit of "Visits"?'
    detail = park.park_write_detail(plan, CLOSE_REC, None)
    assert f"Record: (hidden) ({CLOSE_REC})" in detail and "s3cr3t" not in detail
    assert park.secret_key("api_token") and not park.secret_key("site")


def test_the_title_gets_the_room_that_is_left_and_the_question_ends_whole() -> None:
    """Fix round P2-2. Name 32, title 40, object 24, package 32: the
    question fits, ends with "?", and keeps the package name whole."""
    plan = SimpleNamespace(package_name="P" * 32, object="o" * 24, op="update",
                           uses="object:o.update", title="T" * 40, title_hidden=False)
    question = park.park_write_question("N" * 32, plan)
    assert len(question) <= park.QUESTION_MAX
    assert question.endswith(f' of "{"P" * 32}"?'), question
    assert '"' + "T" * 10 in question and "…" in question
    for title in ("T" * 300, "short"):
        long = park.park_write_question("N" * 200, SimpleNamespace(
            package_name="P" * 200, object="o" * 200, op="update", uses="x",
            title=title, title_hidden=False))
        assert len(long) <= park.QUESTION_MAX and long.endswith('"?')


def test_a_long_title_stays_within_the_clips() -> None:
    long = park.park_write_question("W" * 200, _titled("T" * 300))
    assert len(long) <= park.QUESTION_MAX
    assert "T" * park._VALUE_MAX not in long
    detail = park.park_write_detail(_titled("T" * 300), CLOSE_REC, None)
    assert "T" * park._TITLE_DETAIL_MAX not in detail and "T" * 70 in detail


# ── The source fences ───────────────────────────────────────────────────────


def _code(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_only_the_workflow_seam_calls_the_internal_door() -> None:
    callers: set[str] = set()
    for path in (_ROOT / "apps").rglob("*.py"):
        if "node_modules" in path.parts or ".venv" in path.parts:
            continue
        body = path.read_text(encoding="utf-8", errors="replace")
        if re.search(r"\brun_workflow_write\s*\(", body):
            callers.add(path.relative_to(_ROOT).as_posix())
    assert callers == {
        "apps/services/gateway/gateway/routes/studio/invoke.py",
        "apps/services/gateway/gateway/routes/workflows/service.py",
    }


def test_the_http_route_keeps_its_no_person_refusal_and_never_calls_the_path() -> None:
    import ast

    tree = ast.parse(_code(_GATEWAY / "routes" / "studio" / "invoke.py"))
    route = next(n for n in ast.walk(tree)
                 if isinstance(n, ast.AsyncFunctionDef) and n.name == "invoke_action")
    src = ast.unparse(route)
    assert "run_workflow_write" not in src
    assert "out.refusal = NO_PERSON" in src


def test_only_the_decided_scan_carries_the_decision() -> None:
    import ast

    hits: set[str] = set()
    for path in (_GATEWAY / "routes").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            func = getattr(node, "func", None)
            name = getattr(func, "id", None) or getattr(func, "attr", None)
            if isinstance(node, ast.Call) and name == "resume_run" and any(
                    k.arg == "decided" and not (isinstance(k.value, ast.Constant)
                                                and k.value.value is False)
                    for k in node.keywords):
                hits.add(path.name)
    assert hits == {"scheduler.py"}
    scan = _code(_GATEWAY / "routes" / "workflows" / "scheduler.py")
    body = scan.split("async def scan_decided_pauses", 1)[1].split("\nasync def ", 1)[0]
    assert "decided=True" in body


def test_this_suite_is_named_in_both_ci_skip_guards() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is disarmed. Match the argument line, not a mention."""
    for name in ("pr-check.yml", "deploy.yml"):
        assert "tests/unit/test_studio_workflow_write_r8.py" in r8_lists.must_run(), name


# ══ R8 ══════════════════════════════════════════════════════════════════════

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (
    _SNAPSHOT if _SNAPSHOT is not None else os.environ.get("TENANT_LADDER_DATABASE_URL", "")
).strip()

_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres with "
        "pgvector. A skip here is not a pass; CI must set it. Do NOT export "
        "it as DATABASE_URL."
    ),
)

_APP_ROLE = "acb_app_studiowf"
_APP_PW = "studiowf_scratch_pw"

OWNER_A = "owner@a.studiowf.test"
OWNER_B = "owner@b.studiowf.test"
_FIELDS: list[dict[str, Any]] = [
    {"key": "site", "type": "text"},
    {"key": "status", "type": "select", "options": ["planned", "done"]},
]


def _manifest() -> dict[str, Any]:
    return {
        "studio": 1,
        "id": f"wfw-{uuid.uuid4().hex[:6]}",
        "name": "Visits",
        "purpose": "Track install visits.",
        "objects": [{"name": "visit", "fields": _FIELDS}],
        "actions": [
            {"id": "add", "uses": "object:visit.create"},
            {"id": "peek", "uses": "object:visit.get"},
            # F10b-2a: a set-action, for the parked detail of its merged data.
            {"id": "close_visit", "uses": "object:visit.update", "set": {"status": "done"}},
            # WFC-4a-2b-2: a plain update, and a delete that the engine refuses.
            {"id": "edit", "uses": "object:visit.update"},
            {"id": "wipe", "uses": "object:visit.delete"},
        ],
    }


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


def _seed_member(conn, org: str, email: str) -> None:
    """An active member who holds ``feature:studio`` through one override."""
    uid = conn.execute(text(
        "INSERT INTO app_user (email, display_name, role, status, organization_id) "
        "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id"),
        {"e": email, "o": org}).scalar()
    conn.execute(text(
        "INSERT INTO user_permission_override (user_id, permission, effect, reason, set_by, "
        "organization_id) VALUES (:u, 'feature:studio', 'allow', 'B2c-2d R8', 'seed', "
        "CAST(:o AS uuid))"), {"u": uid, "o": org})


def _seed_workflow(conn, org: str, owner: str, name: str, serialized: dict) -> str:
    wid = str(uuid.uuid4())
    conn.execute(text(
        "INSERT INTO workflows (id, name, description, owner_email, status, "
        "latest_version, organization_id) VALUES (:id, :n, '', :o, 'published', 1, "
        "CAST(:org AS uuid))"), {"id": wid, "n": name, "o": owner, "org": org})
    conn.execute(text(
        "INSERT INTO workflow_versions (workflow_id, version, serialized, published_by, "
        "organization_id) VALUES (:w, 1, CAST(:s AS jsonb), 'seed', CAST(:org AS uuid))"),
        {"w": wid, "s": json.dumps(serialized), "org": org})
    return wid


async def _drain_runs() -> None:
    tasks = [t for t in asyncio.all_tasks()
             if t.get_name().startswith(("workflow-run:", "workflow-resume:"))]
    if tasks:
        await asyncio.wait(tasks, timeout=30)


def _on_app_role(w: Any, body: Any) -> Any:
    """Run *body* on the app-role engine, with no tenant in the context."""
    from tests.unit._tenant_ladder import tenant_engine_scope

    async def _go() -> Any:
        async with tenant_engine_scope(w.app_dsn):
            try:
                return await asyncio.wait_for(body(), _WAIT)
            finally:
                await _drain_runs()

    return asyncio.run(_go())


async def _make_package(org: str, member: str) -> tuple[str, str]:
    from gateway.db import tenant_session
    from gateway.studio import objects_store, packages_store

    from tests.unit.test_studio_draft_live_r8 import go_live

    async with tenant_session(org) as db:
        made = await packages_store.create_package(db, member, _manifest(), author=packages_store.NO_HISTORY)
        await go_live(db, member, made.id)
        obj = await objects_store.define_object(db, member, package_id=made.id,
                                                name="visit", fields=_FIELDS)
        assert obj is not None
    return made.id, obj.id


@pytest.fixture(scope="module")
def world(request):
    """A dedicated phase-4 catalog, a NOBYPASSRLS role, two orgs, a package
    of each owner, and the workflows that write to them. A file that borrows
    this fixture names its own database in ``DB_SUFFIX``."""
    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_{getattr(request.module, 'DB_SUFFIX', 'studiowf')}"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    _grant_app_role(ded_admin_url, dedicated)
    ns = SimpleNamespace(admin_engine=eng, wf={})
    ns.org_a, ns.org_b = str(uuid.uuid4()), str(uuid.uuid4())
    ns.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    with eng.begin() as conn:
        for oid, slug in ((ns.org_a, "studiowf-a"), (ns.org_b, "studiowf-b")):
            conn.execute(text(
                "INSERT INTO organization (id, slug, display_name) VALUES (:id, :s, :s)"),
                {"id": oid, "s": slug})
        _seed_member(conn, ns.org_a, OWNER_A)
        _seed_member(conn, ns.org_b, OWNER_B)

    async def packages() -> None:
        ns.pkg_a, ns.obj_a = await _make_package(ns.org_a, OWNER_A)
        ns.pkg_b, ns.obj_b = await _make_package(ns.org_b, OWNER_B)

    _on_app_role(ns, packages)
    with eng.begin() as conn:
        for name, org, owner, serialized in (
            ("Write in A", ns.org_a, OWNER_A, compile_graph(_graph(
                write_cfg=_write_config(ns.pkg_a)))),
            ("Write twice gated in A", ns.org_a, OWNER_A, compile_graph(_graph(
                gates=2, write_cfg=_write_config(ns.pkg_a)))),
            ("A writes into B", ns.org_a, OWNER_A, compile_graph(_graph(
                write_cfg=_write_config(ns.pkg_b)))),
            ("Write in B", ns.org_b, OWNER_B, compile_graph(_graph(
                write_cfg=_write_config(ns.pkg_b)))),
        ):
            ns.wf[name] = (_seed_workflow(conn, org, owner, name, serialized), org, serialized)
    yield ns
    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture
def w(world, monkeypatch):
    """All four lists on for A and B. No run, decision, record or audit row is
    left from the last test. The broker store and the record event are spies."""
    orgs = f"{world.org_a},{world.org_b}"
    settings = get_settings()
    for key in ("auto_park_orgs", "decisions_orgs", "studio_orgs"):
        monkeypatch.setattr(settings, key, orgs)
    monkeypatch.delenv("WORKFLOW_SCHEDULER_ENABLED", raising=False)
    world.listed = orgs
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=world.listed))
    world.proposals = []

    async def _submit(proposal: Any) -> dict:
        world.proposals.append(proposal)
        return {"action_id": str(uuid.uuid4())}

    monkeypatch.setattr(broker, "submit", _submit)
    world.events = []

    async def _emit(event_type: str, payload: dict, **_link: Any) -> bool:
        world.events.append((event_type, payload))
        return True

    monkeypatch.setattr(invoke, "emit_record_event", _emit)
    with world.admin_engine.begin() as c:
        c.execute(text("DELETE FROM workflow_runs"))
        c.execute(text("DELETE FROM pm_decisions"))
        c.execute(text("DELETE FROM pm_notifications"))
        c.execute(text("DELETE FROM pm_tasks WHERE source = 'automation'"))
        c.execute(text("DELETE FROM studio_records"))
        c.execute(text("DELETE FROM app_audit"))
        c.execute(text("DELETE FROM pm_agent_runs WHERE app IS NOT NULL"))
    return world


def _one(w: Any, sql: str, **params: Any) -> Any:
    with w.admin_engine.connect() as c:
        return c.execute(text(sql), params).fetchone()


def _all(w: Any, sql: str, **params: Any) -> list[Any]:
    with w.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).fetchall())


def _run(w: Any, run_id: str) -> Any:
    return _one(w, "SELECT status, error, node_results FROM workflow_runs "
                   "WHERE id = CAST(:r AS uuid)", r=run_id)


def _records(w: Any, obj: str) -> int:
    return int(_one(w, "SELECT count(*) AS n FROM studio_records "
                       "WHERE object_id = CAST(:o AS uuid)", o=obj).n)


def _audit(w: Any) -> list[dict]:
    rows = _all(w, "SELECT organization_id::text AS org, user_email, detail FROM app_audit "
                   "ORDER BY id")
    return [{"org": r.org, "user": r.user_email,
             **(r.detail if isinstance(r.detail, dict) else json.loads(r.detail))}
            for r in rows]


def _cards(w: Any) -> int:
    return int(_one(w, "SELECT count(*) AS n FROM pm_agent_runs WHERE app IS NOT NULL").n)


def _decisions_of(w: Any, run_id: str) -> list[Any]:
    return _all(w, "SELECT * FROM pm_decisions WHERE payload ->> 'run_id' = :r "
                   "ORDER BY created_at", r=run_id)


def _start(w: Any, name: str, *, kind: str = "schedule") -> str:
    wid, org, serialized = w.wf[name]

    async def body() -> str:
        return await service.start_run(
            workflow_id=wid, workflow_name=name, version=1, serialized=serialized,
            trigger_kind=kind, trigger_payload={"scheduled_at": "x"},
            started_by="scheduler", organization_id=org)

    return _on_app_role(w, body)


def _park(w: Any, name: str = "Write in A") -> tuple[str, Any]:
    run_id = _start(w, name)
    assert _run(w, run_id).status == "paused"
    made = _decisions_of(w, run_id)
    assert len(made) == 1, made
    return run_id, made[-1]


def _principal(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:projects"]), organization_id=org)


def _answer(w: Any, org: str, email: str, decision_id: str, key: str) -> Any:
    from gateway.db import tenant_session

    async def body() -> Any:
        async with tenant_session(org) as db:
            return await decisions.answer_decision(
                db, _principal(email, org), decision_id, key, None)

    return _on_app_role(w, body)


def _scan(w: Any) -> int:
    return _on_app_role(w, lambda: scheduler.scan_due_waits(None))


def _expire(w: Any, decision_id: str) -> None:
    with w.admin_engine.begin() as c, triggers_off(c, "pm_decisions"):
        c.execute(text(
            "UPDATE pm_decisions SET created_at = now() - interval '2 hours', "
            "expires_at = now() - interval '1 minute' WHERE id = CAST(:d AS uuid)"),
            {"d": decision_id})


def _race(monkeypatch, parties: int = 2) -> None:
    """Hold each racer at its first UPDATE of a pause until all of them came,
    so the outcome is the compare-and-set alone."""
    state: dict[str, Any] = {"barrier": None}

    class _Held:
        def __init__(self, db: Any) -> None:
            self._db, self._held = db, False

        async def execute(self, clause: Any, *a: Any, **k: Any) -> Any:
            sql = " ".join(str(clause).split()).upper()
            if not self._held and sql.startswith("UPDATE WORKFLOW_RUN_PAUSES"):
                self._held = True
                if state["barrier"] is None:
                    state["barrier"] = asyncio.Barrier(parties)
                await asyncio.wait_for(state["barrier"].wait(), 30)
            return await self._db.execute(clause, *a, **k)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._db, name)

    real_run = service._run_session

    @contextlib.asynccontextmanager
    async def run_session(org: str | None):
        async with real_run(org) as db:
            yield _Held(db)

    monkeypatch.setattr(service, "_run_session", run_session)


def _error_of(w: Any, run_id: str) -> str:
    return str(_run(w, run_id).error or "")


def _seed_record(w: Any, org: str, owner: str, pkg: str, obj: str, site: str) -> str:
    """One record of `visit`, made as *owner* in *org* on the app role."""
    from acb_common.studio_access import Viewer
    from gateway.db import tenant_session
    from gateway.studio import objects_store

    async def body() -> str:
        async with tenant_session(org) as db:
            rec = await objects_store.create_record(
                db, owner, obj, {"site": site, "status": "planned"}, package_id=pkg,
                viewer=Viewer(owner))
            assert rec is not None
            return rec.id

    return _on_app_role(w, body)


def _update_wf(w: Any, name: str, record_id: str, *, action: str = "edit",
               data: dict | None = None) -> str:
    """WFC-4a-2b-2. A workflow of org A whose node updates *record_id*. The
    record ids change in each test, so the workflow is seeded here."""
    serialized = compile_graph(_graph(write_cfg=_write_config(
        w.pkg_a, action=action, data=data or {"site": "Plant 5"}, record_id=record_id)))
    with w.admin_engine.begin() as conn:
        w.wf[name] = (_seed_workflow(conn, w.org_a, OWNER_A, name, serialized), w.org_a,
                      serialized)
    return name


def _site(w: Any, record_id: str) -> str | None:
    row = _one(w, "SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)", r=record_id)
    if row is None:
        return None
    data = row.data if isinstance(row.data, dict) else json.loads(row.data)
    return data.get("site")


def _pauses(w: Any, run_id: str) -> int:
    return len(_all(w, "SELECT id FROM workflow_run_pauses WHERE run_id = CAST(:r AS uuid)",
                    r=run_id))


@_DB_GATE
class TestTheStudioWriteOfAWorkflowNodeOnARealDatabase:
    def test_the_engine_cannot_bypass_rls(self, w):
        eng = create_engine(w.app_dsn, future=True)
        try:
            with eng.connect() as c:
                role = c.execute(text(
                    "SELECT rolsuper, rolbypassrls FROM pg_roles "
                    "WHERE rolname = current_user")).first()
                forced = c.execute(text(
                    "SELECT count(*) FROM pg_class WHERE relname IN "
                    "('pm_decisions', 'workflow_runs', 'studio_records', 'app_audit') "
                    "AND relrowsecurity AND relforcerowsecurity")).scalar()
        finally:
            eng.dispose()
        assert role is not None and not role[0] and not role[1]
        assert forced == 4

    # ── The acceptance: one decision, one write, no second card ─────────

    def test_the_parked_detail_of_a_set_action_names_the_set_fields(self, w):
        """F10b-2a review P2. The node of `close_visit` sends only `site`. The
        parked card shows `status` too, because the digest binds the data with
        the declared set merged in."""
        rec = _seed_record(w, w.org_a, OWNER_A, w.pkg_a, w.obj_a, "Plant 4")
        _update_wf(w, "Close in A", rec, action="close_visit", data={"site": "Plant 4"})
        _run_id, made = _park(w, "Close in A")
        task = _one(w, "SELECT description FROM pm_tasks WHERE id = :t", t=made.subject_id)
        assert "object:visit.update" in task.description
        assert "Fields (2):" in task.description, task.description
        assert 'status: "done"' in task.description and 'site: "Plant 4"' in task.description
        assert made.payload[park.WRITE_DIGEST] == invoke.workflow_write_digest(
            package_id=w.pkg_a, action="close_visit", uses="object:visit.update",
            record_id=rec, data={"site": "Plant 4", "status": "done"})

    # ── WFC-4a-2b-2: the card names the record ──────────────────────────

    def test_an_approved_update_changes_only_its_record(self, w):
        """R8 a. The update names one record. A second record of the same
        object stays as it was."""
        named = _seed_record(w, w.org_a, OWNER_A, w.pkg_a, w.obj_a, "Plant 4")
        other = _seed_record(w, w.org_a, OWNER_A, w.pkg_a, w.obj_a, "Plant 9")
        run_id, made = _park(w, _update_wf(w, "Edit in A", named))
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(w) == 1
        assert _run(w, run_id).status == "succeeded", _error_of(w, run_id)
        assert (_site(w, named), _site(w, other)) == ("Plant 5", "Plant 9")
        assert _records(w, w.obj_a) == 2 and _cards(w) == 0 and w.proposals == []

    def test_the_card_and_the_task_name_the_record_title(self, w):
        """R8 d. The owner reads the title of the record, not only its id."""
        named = _seed_record(w, w.org_a, OWNER_A, w.pkg_a, w.obj_a, "Plant 4")
        _run_id, made = _park(w, _update_wf(w, "Weekly check", named))
        question = 'Let "Weekly check" change "Plant 4" in visit of "Visits"?'
        assert made.question == question
        task = _one(w, "SELECT title, description FROM pm_tasks WHERE id = :t",
                    t=made.subject_id)
        assert task.title == question
        assert f"Record: Plant 4 ({named})" in task.description
        assert made.payload[park.WRITE_DIGEST] == invoke.workflow_write_digest(
            package_id=w.pkg_a, action="edit", uses="object:visit.update",
            record_id=named, data={"site": "Plant 5"})

    def test_a_record_of_org_b_at_a_park_of_org_a_files_no_card(self, w):
        """R8 b. The owner of org A reads no record of org B, so the park
        finds it gone: no decision, no card, no pause, and B's record stays."""
        theirs = _seed_record(w, w.org_b, OWNER_B, w.pkg_b, w.obj_b, "Their plant")
        run_id = _start(w, _update_wf(w, "A edits a record of B", theirs))
        assert _run(w, run_id).status == "failed"
        assert _error_of(w, run_id) == service._RECORD_GONE_ERROR
        assert _decisions_of(w, run_id) == [] and _pauses(w, run_id) == 0
        assert w.proposals == [] and _cards(w) == 0
        assert _site(w, theirs) == "Their plant" and _audit(w) == []

    def test_a_record_gone_at_the_park_fails_the_run_with_no_card(self, w):
        """R8 e. A record id that names no record: 0 cards, 0 pauses."""
        run_id = _start(w, _update_wf(w, "Edit a gone record", str(uuid.uuid4())))
        assert _run(w, run_id).status == "failed"
        assert _error_of(w, run_id) == service._RECORD_GONE_ERROR
        assert "record_gone" in _error_of(w, run_id)
        assert _decisions_of(w, run_id) == [] and _pauses(w, run_id) == 0
        assert w.proposals == [] and _cards(w) == 0 and _audit(w) == []

    def test_a_record_deleted_after_the_park_writes_nothing(self, w):
        """R8 c. The record goes between the park and the yes. The write
        finds no record, writes nothing, and the run names record_gone."""
        named = _seed_record(w, w.org_a, OWNER_A, w.pkg_a, w.obj_a, "Plant 4")
        run_id, made = _park(w, _update_wf(w, "Edit then gone", named))
        with w.admin_engine.begin() as c:
            c.execute(text("DELETE FROM studio_records WHERE id = CAST(:r AS uuid)"),
                      {"r": named})
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(w) == 1
        assert _run(w, run_id).status == "failed"
        assert "record_gone" in _error_of(w, run_id), _error_of(w, run_id)
        assert "not_found" not in _error_of(w, run_id)
        assert _records(w, w.obj_a) == 0 and w.events == []
        assert [a["outcome"] for a in _audit(w)] == ["not_found"]

    def test_a_delete_step_fails_the_run_at_the_park_with_its_words(self, w):
        """Fix round P2-3. A delete never parks: the run fails with plain
        words that name the delete, and no card is filed."""
        named = _seed_record(w, w.org_a, OWNER_A, w.pkg_a, w.obj_a, "Plant 4")
        run_id = _start(w, _update_wf(w, "Wipe in A", named, action="wipe", data={}))
        assert _run(w, run_id).status == "failed"
        assert _error_of(w, run_id) == service._DELETE_REFUSED_ERROR
        assert _decisions_of(w, run_id) == [] and _pauses(w, run_id) == 0
        assert w.proposals == [] and _cards(w) == 0 and _site(w, named) == "Plant 4"

    def test_a_create_with_a_record_id_fails_the_run_at_the_park_with_its_words(self, w):
        """Fix round P2-3. A create that names a record fails the run with the
        mismatch words, and no card is filed."""
        run_id = _start(w, _update_wf(w, "Add with an id", str(uuid.uuid4()), action="add",
                                      data={"site": "Plant 6", "status": "planned"}))
        assert _run(w, run_id).status == "failed"
        assert _error_of(w, run_id) == service._VERB_MISMATCH_ERROR
        assert _decisions_of(w, run_id) == [] and _pauses(w, run_id) == 0
        assert w.proposals == [] and _cards(w) == 0 and _records(w, w.obj_a) == 0

    def test_the_engine_refuses_a_delete_that_an_older_park_approved(self, w):
        """Decision 8. A delete never parks now. A delete digest from an older
        build still reaches the door, and the door refuses it, visibly."""
        named = _seed_record(w, w.org_a, OWNER_A, w.pkg_a, w.obj_a, "Plant 4")
        digest = invoke.workflow_write_digest(
            package_id=w.pkg_a, action="wipe", uses="object:visit.delete", record_id=named,
            data=None)

        async def body() -> Any:
            from gateway.db import tenant_session

            async with tenant_session(w.org_a) as db:
                try:
                    plan = await invoke.plan_workflow_write(
                        db, member=OWNER_A, package_id=w.pkg_a, action="wipe", data=None,
                        record_id=named)
                except invoke.WorkflowPlanRefused as refused:
                    plan = refused.reason
            wrote = await invoke.run_workflow_write(
                organization_id=w.org_a, member=OWNER_A, package_id=w.pkg_a, action="wipe",
                data=None, record_id=named, run_id=str(uuid.uuid4()), node_id="write",
                expected_digest=digest, decision_id=str(uuid.uuid4()))
            return plan, wrote

        plan, wrote = _on_app_role(w, body)
        assert plan == invoke.WORKFLOW_NO_DELETE
        assert (wrote["ok"], wrote["outcome"], wrote["code"]) == (
            False, "refused", invoke.WORKFLOW_NO_DELETE)
        assert _site(w, named) == "Plant 4"
        assert [(a["outcome"], a["reason"]) for a in _audit(w)] == [
            ("refused", invoke.WORKFLOW_NO_DELETE)]

    def test_an_approved_decision_writes_exactly_one_record_and_opens_no_card(self, w):
        run_id, made = _park(w)
        assert _records(w, w.obj_a) == 0
        # Fix round 1: the owner approves the write that runs, by name.
        assert made.question == 'Let "Write in A" add a record of visit in "Visits"?'
        task = _one(w, "SELECT description FROM pm_tasks WHERE id = :t", t=made.subject_id)
        assert "object:visit.create" in task.description and "site" in task.description
        assert made.payload[park.WRITE_DIGEST] == invoke.workflow_write_digest(
            package_id=w.pkg_a, action="add", uses="object:visit.create", record_id=None,
            data=_write_config(w.pkg_a)["data"])
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(w) == 1
        assert _run(w, run_id).status == "succeeded", _error_of(w, run_id)
        assert _records(w, w.obj_a) == 1
        assert _cards(w) == 0, "the write opened a second card"
        assert w.proposals == [], "the write filed a broker proposal"
        audit = _audit(w)
        assert len(audit) == 1
        row = audit[0]
        assert (row["org"], row["user"], row["outcome"], row["via"]) == (
            w.org_a, OWNER_A, "ran", invoke.WORKFLOW_VIA)
        assert (row["run_id"], row["node_id"], row["action"]) == (run_id, "write", "add")
        assert (row["decision_id"], row["approver"]) == (str(made.id), OWNER_A)
        rec = _one(w, "SELECT id, organization_id::text AS org, created_by FROM studio_records")
        assert row["record_id"] == str(rec.id) and rec.org == w.org_a
        # C3: one record event, after the commit, in the run's org.
        assert [(t, p["organization_id"], p["record_id"]) for t, p in w.events] == [
            ("studio.record.created", w.org_a, str(rec.id))]
        # A second scan finds nothing to settle and writes nothing.
        assert _scan(w) == 0 and _records(w, w.obj_a) == 1

    def test_with_no_approval_nothing_is_written(self, w):
        run_id, _made = _park(w)
        assert _scan(w) == 0
        assert _run(w, run_id).status == "paused"
        assert _records(w, w.obj_a) == 0 and _audit(w) == [] and w.events == []

    def test_a_rejected_decision_writes_nothing(self, w):
        run_id, made = _park(w)
        _answer(w, w.org_a, OWNER_A, str(made.id), "no")
        assert _scan(w) == 1
        assert tuple(_run(w, run_id))[:2] == ("cancelled", park.DECLINED)
        assert _records(w, w.obj_a) == 0 and _audit(w) == []

    def test_an_expired_decision_writes_nothing(self, w):
        run_id, made = _park(w)
        _expire(w, str(made.id))
        assert _scan(w) == 1
        assert tuple(_run(w, run_id))[:2] == ("cancelled", park.EXPIRED)
        assert _records(w, w.obj_a) == 0 and _audit(w) == []

    # ── The org wall ────────────────────────────────────────────────────

    def test_a_run_of_org_a_cannot_write_a_package_of_org_b(self, w):
        """The park reads the package as the owner in org A and finds none.
        Fix round 2: the run fails at the gate, with no decision, no broker
        card and no pause row."""
        run_id = _start(w, "A writes into B")
        assert _run(w, run_id).status == "failed"
        assert _error_of(w, run_id) == service._WRITE_UNRESOLVED_ERROR
        assert _decisions_of(w, run_id) == [] and w.proposals == []
        assert _all(w, "SELECT id FROM workflow_run_pauses WHERE run_id = CAST(:r AS uuid)",
                    r=run_id) == []
        assert _records(w, w.obj_b) == 0 and _records(w, w.obj_a) == 0
        assert _audit(w) == [] and w.events == []

    def test_the_door_refuses_a_package_of_another_org_at_write_time(self, w):
        """Past every other check, the door itself reads the package in the
        run's org only. A package id of org B is 404 and writes no row."""
        async def body() -> dict:
            return await invoke.run_workflow_write(
                organization_id=w.org_a, member=OWNER_A, package_id=w.pkg_b, action="add",
                data={"site": "x", "status": "planned"}, record_id=None, run_id="r",
                node_id="write", expected_digest="d", decision_id="x")

        got = _on_app_role(w, body)
        assert got["code"] == invoke.WORKFLOW_NO_PACKAGE
        assert _records(w, w.obj_b) == 0 and _audit(w) == []

    def test_a_run_of_org_b_writes_in_org_b_only(self, w):
        run_id, made = _park(w, "Write in B")
        _answer(w, w.org_b, OWNER_B, str(made.id), "yes")
        assert _scan(w) == 1
        assert _run(w, run_id).status == "succeeded", _error_of(w, run_id)
        assert (_records(w, w.obj_b), _records(w, w.obj_a)) == (1, 0)
        assert [(a["org"], a["user"]) for a in _audit(w)] == [(w.org_b, OWNER_B)]

    # ── No double write ─────────────────────────────────────────────────

    def test_a_replayed_resume_writes_once(self, w):
        run_id, first = _park(w, "Write twice gated in A")
        _answer(w, w.org_a, OWNER_A, str(first.id), "yes")
        assert _scan(w) == 1
        assert _run(w, run_id).status == "paused"
        assert _records(w, w.obj_a) == 1
        second = _decisions_of(w, run_id)[-1]
        assert second.payload["node_id"] == "gate2"
        _answer(w, w.org_a, OWNER_A, str(second.id), "yes")
        assert _scan(w) == 1
        run = _run(w, run_id)
        assert run.status == "succeeded", run.error
        results = run.node_results if isinstance(run.node_results, dict) else json.loads(
            run.node_results)
        assert results["write"]["cached"] is True
        assert _records(w, w.obj_a) == 1
        assert [a["outcome"] for a in _audit(w)] == ["ran"]

    def test_two_concurrent_scans_write_once(self, w, monkeypatch):
        run_id, made = _park(w)
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        _race(monkeypatch)

        async def scans() -> list[int]:
            return list(await asyncio.gather(scheduler.scan_decided_pauses(w.org_a),
                                             scheduler.scan_decided_pauses(w.org_a)))

        assert sorted(_on_app_role(w, scans)) == [0, 1]
        assert _run(w, run_id).status == "succeeded"
        assert _records(w, w.obj_a) == 1 and len(_audit(w)) == 1

    def test_a_crashed_run_is_never_resumed_so_it_never_writes_again(self, w):
        run_id, made = _park(w)
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(w) == 1 and _records(w, w.obj_a) == 1
        # A process that died mid-run leaves the row `running`.
        with w.admin_engine.begin() as c:
            c.execute(text("UPDATE workflow_runs SET status = 'running', finished_at = NULL "
                           "WHERE id = CAST(:r AS uuid)"), {"r": run_id})
        assert _on_app_role(w, service.reconcile_orphaned_runs) == 1
        assert _run(w, run_id).status == "failed"
        assert _scan(w) == 0
        assert _records(w, w.obj_a) == 1

    # ── The refusals ────────────────────────────────────────────────────

    def test_the_broker_door_resume_writes_nothing(self, w):
        run_id, made = _park(w)
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        door = _on_app_role(w, lambda: service.resume_run(
            run_id, resumed_by="approvals-inbox", organization_id=w.org_a))
        assert door.get("ok") is True
        assert _run(w, run_id).status == "failed"
        assert f"({service.STUDIO_NO_DECISION})" in _error_of(w, run_id)
        assert _records(w, w.obj_a) == 0 and _audit(w) == []

    def test_a_manual_run_writes_nothing(self, w):
        run_id = _start(w, "Write in A", kind="manual")
        # A person is present, so the gate takes the broker door.
        assert _run(w, run_id).status == "paused"
        assert [p.action for p in w.proposals] == ["workflow.resume_run"]
        _on_app_role(w, lambda: service.resume_run(
            run_id, resumed_by=OWNER_A, organization_id=w.org_a))
        assert _run(w, run_id).status == "failed"
        assert f"({service.STUDIO_NOT_SCHEDULED})" in _error_of(w, run_id)
        assert _records(w, w.obj_a) == 0 and _audit(w) == []

    def test_a_run_with_no_org_refuses(self, w):
        _wid, _org, serialized = w.wf["Write in A"]
        writer = service._studio_writer(
            run_id=str(uuid.uuid4()), workflow_id=w.wf["Write in A"][0],
            organization_id=None, trigger_kind="schedule", serialized=serialized,
            parked=service.ParkedApproval(decision_id=str(uuid.uuid4()),
                                          pause_id=str(uuid.uuid4()), gate="gate"))

        async def body() -> Any:
            with no_person_scope():
                return await writer("write", _write_config(w.pkg_a))

        with pytest.raises(NodeExecutionError) as refused:
            _on_app_role(w, body)
        assert f"({service.STUDIO_NO_ORG})" in str(refused.value)
        assert _records(w, w.obj_a) == 0 and _audit(w) == []

    def test_the_studio_switch_off_for_the_org_refuses(self, w, monkeypatch):
        run_id, made = _park(w)
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        monkeypatch.setattr(get_settings(), "studio_orgs", w.org_b)
        assert _scan(w) == 1
        assert _run(w, run_id).status == "failed"
        assert f"({service.STUDIO_FLAG_OFF})" in _error_of(w, run_id)
        assert _records(w, w.obj_a) == 0 and _audit(w) == []

    def test_an_empty_unattended_list_starts_nothing_and_settles_nothing(self, w):
        run_id, made = _park(w)
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        w.listed = ""
        assert _scan(w) == 0
        assert _run(w, run_id).status == "paused"
        # No schedule run starts for an org that is not listed.
        with w.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, "
                "last_fired_at, organization_id) VALUES (CAST(:w AS uuid), 'schedule', "
                "CAST(:c AS jsonb), true, now() - interval '2 days', CAST(:o AS uuid))"),
                {"w": w.wf["Write in A"][0], "c": json.dumps({"cron": "* * * * *"}),
                 "o": w.org_a})
        try:
            assert _on_app_role(w, scheduler._scan_once) == 0
            assert len(_all(w, "SELECT id FROM workflow_runs")) == 1
        finally:
            with w.admin_engine.begin() as c:
                c.execute(text("DELETE FROM workflow_triggers"))
        assert _records(w, w.obj_a) == 0 and _audit(w) == []
        # Listed again, the same answer writes once.
        w.listed = f"{w.org_a},{w.org_b}"
        assert _scan(w) == 1 and _records(w, w.obj_a) == 1

    def test_an_owner_who_left_the_org_writes_nothing(self, w):
        run_id, made = _park(w)
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        with w.admin_engine.begin() as c:
            c.execute(text("UPDATE app_user SET status = 'suspended' WHERE email = :e"),
                      {"e": OWNER_A})
        try:
            assert _scan(w) == 1
        finally:
            with w.admin_engine.begin() as c:
                c.execute(text("UPDATE app_user SET status = 'active' WHERE email = :e"),
                          {"e": OWNER_A})
        assert _run(w, run_id).status == "failed"
        assert f"({service.STUDIO_NOT_APPROVED})" in _error_of(w, run_id)
        assert _records(w, w.obj_a) == 0 and _audit(w) == []

    # ── Fix round 1 ─────────────────────────────────────────────────────

    def test_an_edited_graph_after_the_park_writes_nothing(self, w):
        run_id, made = _park(w)
        with w.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE workflow_run_pauses SET snapshot = jsonb_set(snapshot, "
                "'{serialized,blocks,2,config,data,site}', '\"Somewhere else\"') "
                "WHERE run_id = CAST(:r AS uuid)"), {"r": run_id})
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(w) == 1
        assert _run(w, run_id).status == "failed"
        assert f"({invoke.WORKFLOW_MISMATCH})" in _error_of(w, run_id)
        assert _records(w, w.obj_a) == 0 and w.events == []
        assert [(a["outcome"], a["reason"]) for a in _audit(w)] == [
            ("refused", invoke.WORKFLOW_MISMATCH)]

    def test_a_published_manifest_change_after_the_park_writes_nothing(self, w):
        """The write runs the published version of the owner's app (STU-RUN-2), so
        the change that stops it is a change of that version."""
        run_id, made = _park(w)
        with w.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE app_versions SET manifest = jsonb_set(manifest, '{actions,0,uses}', "
                "'\"object:visit.delete\"') WHERE app_id = CAST(:p AS uuid)"), {"p": w.pkg_a})
        try:
            _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
            assert _scan(w) == 1
        finally:
            with w.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE app_versions SET manifest = jsonb_set(manifest, '{actions,0,uses}', "
                    "'\"object:visit.create\"') WHERE app_id = CAST(:p AS uuid)"), {"p": w.pkg_a})
        assert _run(w, run_id).status == "failed"
        assert f"({invoke.WORKFLOW_MISMATCH})" in _error_of(w, run_id)
        assert _records(w, w.obj_a) == 0
        assert [(a["outcome"], a["reason"], a["uses"]) for a in _audit(w)] == [
            ("refused", invoke.WORKFLOW_MISMATCH, "object:visit.delete")]

    def test_an_owner_without_feature_studio_writes_nothing(self, w):
        run_id, made = _park(w)
        _answer(w, w.org_a, OWNER_A, str(made.id), "yes")
        with w.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE user_permission_override SET effect = 'deny' "
                "WHERE permission = 'feature:studio' AND user_id = "
                "(SELECT id FROM app_user WHERE email = :e)"), {"e": OWNER_A})
        try:
            assert _scan(w) == 1
        finally:
            with w.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE user_permission_override SET effect = 'allow' "
                    "WHERE permission = 'feature:studio' AND user_id = "
                    "(SELECT id FROM app_user WHERE email = :e)"), {"e": OWNER_A})
        assert _run(w, run_id).status == "failed"
        assert f"({invoke.WORKFLOW_NO_FEATURE})" in _error_of(w, run_id)
        assert _records(w, w.obj_a) == 0 and _audit(w) == []


# ══ BRAIN-5b: the write of a run that a record change started ═══════════════
#
# Task 6687, row ``ai_studio_rows/BRAIN-5.md``. The rules are in
# ``routes/workflows/record_write.py``. Mutations that turn a case red:
#
# * B1. ``scheduler.scan_decided_pauses``: resume on each answer (the no case).
# * B2. ``record_write.refusal_at_write``: drop the ``_owner_in_org`` check and
#   the read of ``park._approved_value`` (the owner-left case).
# * B3. ``record_write._workflow_refusal``: drop the status check (off, draft).
# * B4. ``invoke._bind_workflow_write``: drop the digest compare (values).
# * B5. ``invoke._bind_workflow_write``: drop the version compare (new version).
# * B6. ``record_write.hold``: drop the count, or its row lock (the cap cases).
# * B7. ``record_write._claim``: answer True always (two writers at one time).
# * B8. ``record_write.repark_unwritten``: return 0 (the restart case).
# * B9. ``record_write.hold``: return None on a flag that is off (flag cases).
# * B10. ``record_write._from_record_change``: drop the record link (webhook).

from gateway.routes.workflows import record_write, triggers  # noqa: E402

_ORDER = {
    "name": "order", "label": "Purchase order",
    "fields": [
        {"key": "title", "type": "text", "label": "Order title", "required": True},
        {"key": "qty", "type": "number", "label": "Quantity"},
        {"key": "urgent", "type": "checkbox", "label": "Urgent"},
        {"key": "note", "type": "longText", "label": "Note"},
        {"key": "salary", "type": "number", "label": "Salary", "sensitivity": "personal"},
    ],
}
_FULL = {"title": "Bolts for Plant 4", "qty": 12, "urgent": True, "note": "Call first"}


def _event_graph(config: dict, *, extra: bool = False) -> dict:
    """start -> gate -> write. With *extra*, a second step below the gate."""
    nodes = [_node("start", "trigger", config={"kind": "event"}),
             _node("gate", "approval", "Approve the write"),
             _node("write", "studio_write", config=config)]
    pairs = [("start", "gate"), ("gate", "write")]
    if extra:
        nodes.append(_node("side", "output", config={"value": "x"}))
        pairs.append(("gate", "side"))
    fixed = json.loads(json.dumps(config).replace("{{", "<<"))
    nodes[2]["data"]["config"] = fixed
    out = compile_graph({"nodes": nodes, "edges": _edges(*pairs)})
    # A publish refuses a `{{ref}}`, so a test puts one past the publish.
    out["blocks"][2]["config"] = config
    return out


@pytest.fixture
def c(w, monkeypatch):
    """The write switch on for A and B, the real event door, and one target app
    of the owner in each org. ``visit`` of ``pkg_a`` and ``pkg_b`` is the source."""
    from gateway.db import tenant_session
    from gateway.studio import objects_store, packages_store, preview
    from ingestion import event_hooks

    from tests.unit.test_studio_draft_live_r8 import go_live

    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", w.listed, raising=False)
    monkeypatch.setattr(event_hooks, "_SINKS", [triggers.dispatch_event])
    w.emit = preview.emit_record_event

    async def apps() -> None:
        shop: dict[str, tuple[str, str]] = {}
        for org, member in ((w.org_a, OWNER_A), (w.org_b, OWNER_B)):
            async with tenant_session(org) as db:
                manifest = {**_manifest(), "id": f"shop-{uuid.uuid4().hex[:6]}", "name": "Shop",
                            "objects": [_ORDER], "actions": [
                                {"id": "add", "uses": "object:order.create"},
                                {"id": "edit", "uses": "object:order.update"}]}
                made = await packages_store.create_package(
                    db, member, manifest, author=packages_store.NO_HISTORY)
                await go_live(db, member, made.id)
                obj = await objects_store.define_object(
                    db, member, package_id=made.id, name="order", label=_ORDER["label"],
                    fields=[{k: v for k, v in f.items() if k != "sensitivity"}
                            for f in _ORDER["fields"]])
                assert obj is not None
                shop[org] = (made.id, obj.id)
        w.shop = shop

    if not hasattr(w, "shop"):
        _on_app_role(w, apps)
        with w.admin_engine.begin() as conn:
            conn.execute(text("UPDATE studio_object_fields SET spec = spec || "
                              "'{\"sensitivity\": \"personal\"}' WHERE key = 'salary'"))
    yield w
    with w.admin_engine.begin() as conn:
        conn.execute(text("DELETE FROM workflow_triggers"))
        conn.execute(text("UPDATE workflows SET status = 'disabled'"))
        conn.execute(text("UPDATE workflows SET status = 'published' WHERE name = ANY(:n)"),
                     {"n": ["Write in A", "Write twice gated in A", "A writes into B", "Write in B"]})


def _flow(w: Any, data: dict | None = None, *, org: str | None = None, name: str = "",
          config: dict | None = None, source: str | None = None, obj: str = "visit",
          extra: bool = False, serialized: dict | None = None) -> str:
    """A published workflow that hears the record changes of one app of the org
    and writes one order. Answers its id."""
    org = org or w.org_a
    owner = OWNER_A if org == w.org_a else OWNER_B
    cfg = config or {"package_id": w.shop[org][0], "action": "add", "data": data or _FULL}
    serialized = serialized or _event_graph(cfg, extra=extra)
    name = name or f"Order it {uuid.uuid4().hex[:4]}"
    with w.admin_engine.begin() as conn:
        wid = _seed_workflow(conn, org, owner, name, serialized)
        conn.execute(text(
            "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, organization_id) "
            "VALUES (CAST(:wid AS uuid), 'event', CAST(:c AS jsonb), true, CAST(:o AS uuid))"),
            {"wid": wid, "o": org, "c": json.dumps({"source": "studio", "filter": {
                "package_id": source or (w.pkg_a if org == w.org_a else w.pkg_b),
                "object": obj}})})
    w.wf[wid] = (wid, org, serialized)
    return wid


async def _emit_change(w: Any, org: str, kind: str = "created", pkg: str = "") -> None:
    pkg = pkg or (w.pkg_a if org == w.org_a else w.pkg_b)
    rec = str(uuid.uuid4())
    await w.emit(f"studio.record.{kind}", {
        "package_id": pkg, "object": "visit", "record_id": rec, "op": "create",
        "actor": "someone@else.test", "changed": ["site"]}, link=(pkg, rec, None))


def _change(w: Any, n: int = 1, *, org: str | None = None, drain: bool = True,
            kind: str = "created") -> None:
    """*n* record changes of the source app, each through the real event door."""
    from acb_common.db import bind_tenant, release_tenant

    org = org or w.org_a

    async def body() -> None:
        token = bind_tenant(org)
        try:
            for _ in range(n):
                await _emit_change(w, org, kind)
                if drain:
                    await _drain_runs()
        finally:
            release_tenant(token)

    _on_app_role(w, body)


def _runs_of(w: Any, wid: str) -> list[Any]:
    return _all(w, "SELECT id::text AS id, status, error FROM workflow_runs "
                   "WHERE workflow_id = CAST(:wid AS uuid) ORDER BY started_at", wid=wid)


def _card(w: Any, wid: str) -> tuple[str, Any]:
    """One record change of the workflow *wid*, parked on its card."""
    _change(w, org=w.wf[wid][1])
    runs = _runs_of(w, wid)
    assert [r.status for r in runs] == ["paused"], runs
    made = _decisions_of(w, runs[0].id)
    assert len(made) == 1
    return runs[0].id, made[0]


def _open(w: Any, wid: str) -> int:
    return int(_one(w, "SELECT count(*) AS n FROM workflow_run_pauses p JOIN workflow_runs r "
                       "ON r.id = p.run_id WHERE r.workflow_id = CAST(:wid AS uuid) "
                       "AND p.status = 'pending'", wid=wid).n)


def _orders(w: Any, org: str | None = None) -> int:
    return _records(w, w.shop[org or w.org_a][1])


def _sql(w: Any, sql: str, **params: Any) -> None:
    with w.admin_engine.begin() as conn:
        conn.execute(text(sql), params)


def _refused_plainly(w: Any, run_id: str, code: str, status: str = "cancelled") -> None:
    run = _run(w, run_id)
    # At the write, the engine names the step in front of the reason.
    assert run.status == status, run
    assert run.error.removeprefix("node 'write' failed: ") == record_write.words(code)
    assert "This step wrote nothing" in run.error or run.error == record_write.CAP_REASON
    assert w.proposals == [], "the gate took the broker door"


#: One object with one field of EACH type that the store holds, and a sample that
#: the store takes, with its text on the card. ``@part`` and ``@file`` stand for
#: a related record and an upload of the owner. A type with no entry here is red.
_AUTONUMBER = "autonumber"
_KIT: dict[str, tuple[dict, Any, str]] = {
    "text": ({}, "Bolts", "`Bolts`"),
    "longText": ({}, "One\nTwo", "`One Two`"),
    "richText": ({}, "**Bold** and 1", "`**Bold** and 1`"),
    "number": ({}, 12.5, "`12.5`"),
    "money": ({}, {"minor": 1234550, "currency": "INR"}, "`INR 12345.50`"),
    "date": ({}, "2026-12-24", "`2026-12-24`"),
    "datetime": ({}, "2026-12-24T15:30:00+05:30", "`2026-12-24 10:00 UTC`"),
    "checkbox": ({}, False, "No"),
    "select": ({"options": ["Open", "Shut"]}, "Open", "`Open`"),
    "multiSelect": ({"options": ["Red", "Blue"]}, ["Blue", "Red"], "`Blue`, `Red`"),
    "person": ({}, OWNER_A, f"`{OWNER_A}`"),
    "relation": ({"to": "part"}, {"id": "@part"}, "`Nut M8`"),
    "file": ({}, {"id": "@file"}, "adds `Quote 7.pdf`"),
    "url": ({}, "https://a.test/x?y=1", "`https://a.test/x?y=1`"),
    "email": ({}, "Sales@A.test", "`sales@a.test`"),
    "phone": ({}, "+919876543210", "`+919876543210`"),
    "geo": ({}, {"lat": 12.97, "lng": 77.59}, "`12.97 77.59`"),
    "rating": ({"min": 1, "max": 5}, 4, "`4`"),
    "duration": ({}, 5400, "`1:30:00`"),
    "quantity": ({"units": ["kg", "g"]}, {"value": "12.5", "unit": "kg"}, "`12.5 kg`"),
    "percent": ({}, 1250, "`12.5%`"),
    "barcode": ({"format": "ean13"}, "4006381333931", "`4006381333931`"),
    "coded": ({"system": "ICD-10"}, {"system": "ICD-10", "code": "E11.9"}, "`ICD-10 E11.9`"),
}
_MORE: list[dict] = [
    {"key": "parts", "type": "relation", "to": "part", "many": True, "label": "Parts"},
    {"key": "company", "type": "relation", "to": "crm.company", "label": "Company"},
    {"key": "days", "type": "date", "many": True, "label": "Days"},
    {"key": "steps", "type": "relation", "to": "step", "lines": "kit", "label": "Steps"},
    {"key": "f_autonumber", "type": _AUTONUMBER, "label": "autonumber"},
]
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}|[0-9a-f]{32}", re.IGNORECASE)


def _kit(w: Any) -> tuple[str, dict[str, str]]:
    """The app of :data:`_KIT` of owner A, made one time: its id and its objects."""
    from gateway.db import tenant_session
    from gateway.studio import objects_store, packages_store

    from tests.unit.test_studio_draft_live_r8 import go_live

    async def make() -> None:
        objects = [
            {"name": "part", "label": "Part", "fields": [
                {"key": "name", "type": "text", "label": "Name"}]},
            {"name": "step", "label": "Step", "fields": [
                {"key": "what", "type": "text", "label": "What"},
                {"key": "part", "type": "relation", "to": "part", "label": "Part"},
                {"key": "kit", "type": "relation", "to": "kit", "label": "Kit"}]},
            {"name": "kit", "label": "Kit", "fields": [
                *({"key": f"f_{t.lower()}", "type": t, "label": t, **spec}
                  for t, (spec, _v, _said) in _KIT.items()), *_MORE]},
        ]
        async with tenant_session(w.org_a) as db:
            made = await packages_store.create_package(
                db, OWNER_A, {**_manifest(), "id": f"kit-{uuid.uuid4().hex[:6]}", "name": "Kit",
                              "objects": objects, "actions": [
                                  {"id": "add", "uses": "object:kit.create"},
                                  {"id": "edit", "uses": "object:kit.update"}]},
                author=packages_store.NO_HISTORY)
            await go_live(db, OWNER_A, made.id)
            ids: dict[str, str] = {}
            for o in objects:
                obj = await objects_store.define_object(
                    db, OWNER_A, package_id=made.id, name=o["name"], label=o["label"],
                    fields=o["fields"])
                ids[o["name"]] = obj.id
        w.kit = (made.id, ids)

    if not hasattr(w, "kit"):
        _on_app_role(w, make)
    return w.kit


def _kit_record(w: Any, obj: str, data: dict) -> str:
    from acb_common.studio_access import Viewer
    from gateway.db import tenant_session
    from gateway.studio import objects_store

    pkg, ids = _kit(w)

    async def body() -> str:
        async with tenant_session(w.org_a) as db:
            rec = await objects_store.create_record(
                db, OWNER_A, ids[obj], data, package_id=pkg, viewer=Viewer(OWNER_A))
            return rec.id

    return _on_app_role(w, body)


def _upload(w: Any, name: str, *, member: str = OWNER_A) -> str:
    from gateway.db import tenant_session
    from gateway.studio import files_store

    pkg, ids = _kit(w)

    async def body() -> str:
        async with tenant_session(w.org_a) as db:
            return await files_store.stage_file(
                db, member, package_id=pkg, object_id=ids["kit"], field_key="f_file", name=name,
                mime="application/pdf", size_bytes=4, sha256="0" * 64,
                object_key=f"{w.org_a}/{files_store.UPLOAD_SLUG}/{uuid.uuid4().hex}")

    return _on_app_role(w, body)


def _kit_data(w: Any, rec: str) -> dict:
    return _one(w, "SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)", r=rec).data


def _kits(w: Any) -> list[dict]:
    return [r.data for r in _all(w, "SELECT data FROM studio_records WHERE object_id = "
                                    "CAST(:o AS uuid)", o=_kit(w)[1]["kit"])]


def _kit_flow(w: Any, data: dict, record: str = "") -> str:
    config = {"package_id": _kit(w)[0], "action": "edit" if record else "add", "data": data}
    return _flow(w, config={**config, "record_id": record} if record else config)


def _values(w: Any, made: Any) -> list[str]:
    """The value lines of the real card. No card holds a raw id or JSON."""
    said = _one(w, "SELECT title, description FROM pm_tasks WHERE id = :t", t=made.subject_id)
    body = said.description.split("\n\n", 1)[1]
    for text_ in (said.title, body, made.question):
        assert not _UUID.search(text_) and not re.search(r"[{}\[\]]|minor|'id'", text_), text_
    return body.split("\n")[body.split("\n").index(
        next(x for x in body.split("\n") if x.startswith("Values ("))) + 1:]


def test_each_type_of_the_store_has_a_sample() -> None:
    """A new type is red here until :data:`_KIT` holds its card text and its write."""
    from acb_common.studio_fields import FIELD_TYPES

    assert {*_KIT, _AUTONUMBER} == set(FIELD_TYPES)


def test_each_refusal_of_a_record_write_has_one_plain_sentence() -> None:
    for code, said in record_write.WORDS.items():
        assert re.fullmatch(r"[a-z_]+", code) and said.endswith(".") and ";" not in said
        assert record_write.words(code).endswith(f"This step wrote nothing ({code}).")
    # The codes of the door that a write of a record change can meet.
    for code in (invoke.WORKFLOW_NO_FEATURE, invoke.WORKFLOW_MISMATCH, invoke.WORKFLOW_NO_PACKAGE,
                 invoke.WORKFLOW_NEW_VERSION, invoke.WORKFLOW_NO_DELETE, invoke.WORKFLOW_STUDIO_OFF,
                 invoke.WORKFLOW_VERB_MISMATCH, invoke.PACKAGE_PAUSED, invoke.NOT_PUBLISHED,
                 invoke.NOT_DECLARED, invoke.READ_ONLY, invoke.NEEDS_CONNECTION,
                 invoke.ACCESS_DENIED, invoke.FIELD_INVALID, invoke.RULE_REFUSED,
                 invoke.RECORD_INVALID, invoke.STORE_BUSY, invoke.SET_CONFLICT,
                 invoke.OBJECT_MISSING, service.STUDIO_NOT_APPROVED, service.STUDIO_SPENT):
        assert code in record_write.WORDS, code


@pytest.mark.parametrize(("key", "hidden"), [
    ("password", True), ("api_key", True), ("card_pin", True), ("x-token", True),
    ("shipping", False), ("author", False), ("keyboard", False), ("monkey", False)])
def test_a_card_hides_only_a_whole_secret_word(key: str, hidden: bool) -> None:
    assert record_write._must_hide(None, key) is hidden


@pytest.mark.parametrize(("value", "said"), [
    ("Plant 4\nValues (1):\n- Qty: 1", "`Plant 4 Values (1): - Qty: 1`"),
    ("a\u2028b\x85c\r\nd", "`a b c d`"),
    ("abc\u200f\u202e\u200b", "`abc\\u200f\\u202e\\u200b`"),
    ("1`2``3", "```1`2``3```"),
    ("`x`", "`` `x` ``"),
    ("[1](http://a.test) <!-- 9 -->", "`[1](http://a.test) <!-- 9 -->`"),
    (" \n ", "(empty)"),
])
def test_a_text_of_a_person_stays_on_one_line_and_hides_nothing(value: str, said: str) -> None:
    assert record_write._quoted(value) == said


def test_a_refusal_ends_cancelled_and_a_fault_ends_failed() -> None:
    from gateway.routes.workflows.engine.runner import _only_refused

    for code in record_write.WORDS:
        assert record_write.is_refusal(code) is (
            code not in (record_write.CARD_FAILED, record_write.WRITE_FAILED))
    assert not record_write.is_refusal("no_such_code") and not record_write.is_refusal(None)
    error, ok = {"status": "error"}, {"status": "ok"}
    assert _only_refused(["a"], {"a": error, "b": ok})
    assert not _only_refused(["a"], {"a": error, "b": error})
    assert not _only_refused([], {"a": error}) and not _only_refused([], {})


@_DB_GATE
class TestTheWriteOfARecordChangeOnARealDatabase:
    # ── The card and the one write ──────────────────────────────────────

    def test_the_card_shows_the_app_the_action_and_each_value(self, c):
        wid = _flow(c, name="Order it")
        _run_id, made = _card(c, wid)
        assert _orders(c) == 0 and c.proposals == []
        assert made.decider == OWNER_A
        assert made.question == 'Let "Order it" add a record of order in "Shop"?'
        shown = _one(c, "SELECT description, owner_email FROM pm_tasks t LEFT JOIN LATERAL "
                        "(SELECT NULL::text AS owner_email) x ON true WHERE id = :t",
                     t=made.subject_id).description
        assert shown.split("\n\n", 1)[1] == (
            "Workflow: `Order it`\n"
            "App: `Shop` (version 1)\n"
            "Action: add a record in `Purchase order`\n"
            "Values (4):\n"
            "- `Order title`: `Bolts for Plant 4`\n"
            "- `Quantity`: `12`\n"
            "- `Urgent`: Yes\n"
            "- `Note`: `Call first`")
        assert made.payload[park.APP_VERSION] == 1 and made.payload[park.WRITE_DIGEST]

    @pytest.mark.parametrize("kind", ["created", "updated", "deleted"])
    def test_one_yes_gives_one_record_and_the_audit_names_run_step_and_approver(self, c, kind):
        wid = _flow(c)
        _change(c, kind=kind)
        [run] = _runs_of(c, wid)
        [made] = _decisions_of(c, run.id)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        with pytest.raises(Exception, match="decision_answered"):
            _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _scan(c) == 0
        assert _run(c, run.id).status == "succeeded", _error_of(c, run.id)
        assert _orders(c) == 1
        [row] = _audit(c)
        assert (row["run_id"], row["node_id"], row["approver"], row["user"], row["outcome"]) == (
            run.id, "write", OWNER_A, OWNER_A, "ran")
        assert [t for t, _ in c.events] == ["studio.record.created"]

    def test_nobody_but_the_owner_can_answer(self, c):
        wid = _flow(c)
        run_id, made = _card(c, wid)
        with pytest.raises(Exception, match="404"):
            _answer(c, c.org_b, OWNER_B, str(made.id), "yes")
        assert _scan(c) == 0 and _run(c, run_id).status == "paused" and _orders(c) == 0

    @pytest.mark.parametrize("end", ["no", "expire"])
    def test_a_no_and_an_expiry_write_nothing(self, c, end):
        run_id, made = _card(c, _flow(c))
        if end == "no":
            _answer(c, c.org_a, OWNER_A, str(made.id), "no")
        else:
            _expire(c, str(made.id))
        assert _scan(c) == 1
        assert _run(c, run_id).status == "cancelled"
        assert _orders(c) == 0 and _audit(c) == []

    # ── A restart and two writers ───────────────────────────────────────

    def _die_after_the_yes(self, c, run_id: str) -> None:
        """What a process leaves when it dies after ``resume_run`` committed."""
        _sql(c, "UPDATE workflow_runs SET status = 'running' WHERE id = CAST(:r AS uuid)", r=run_id)
        _sql(c, "UPDATE workflow_run_pauses SET status = 'resolved', resolved_at = now() "
                "WHERE run_id = CAST(:r AS uuid)", r=run_id)

    def test_a_restart_between_the_yes_and_the_write_still_writes_once(self, c):
        run_id, made = _card(c, _flow(c))
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        self._die_after_the_yes(c, run_id)
        assert _on_app_role(c, service.reconcile_orphaned_runs) == 0
        assert _run(c, run_id).status == "paused"
        assert _scan(c) == 1
        assert _run(c, run_id).status == "succeeded", _error_of(c, run_id)
        assert _orders(c) == 1

    def test_a_restart_after_the_write_never_writes_again(self, c):
        run_id, made = _card(c, _flow(c))
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _orders(c) == 1
        _sql(c, "UPDATE workflow_runs SET status = 'running', finished_at = NULL "
                "WHERE id = CAST(:r AS uuid)", r=run_id)
        assert _on_app_role(c, service.reconcile_orphaned_runs) == 1
        assert _run(c, run_id).status == "failed" and _scan(c) == 0 and _orders(c) == 1

    @pytest.mark.parametrize("why", ["another_step", "flag_off", "schedule"])
    def test_a_restart_fails_each_other_run_as_before(self, c, monkeypatch, why):
        if why == "schedule":
            run_id, made = _park(c)
        else:
            run_id, made = _card(c, _flow(c, extra=why == "another_step"))
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        self._die_after_the_yes(c, run_id)
        if why == "flag_off":
            monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
        assert _on_app_role(c, service.reconcile_orphaned_runs) == 1
        assert _run(c, run_id).status == "failed" and _scan(c) == 0
        assert _orders(c) == 0 and _records(c, c.obj_a) == 0

    def test_two_processes_with_one_yes_write_once(self, c):
        """An old process still runs the write when the new one takes the run
        back. Both pass each check, and the mark of the pause picks one."""
        wid = _flow(c)
        run_id, made = _card(c, wid)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        self._die_after_the_yes(c, run_id)
        pause = str(_one(c, "SELECT id FROM workflow_run_pauses WHERE run_id = CAST(:r AS uuid)",
                         r=run_id).id)

        async def both() -> list[Any]:
            def seam() -> Any:
                return service._studio_writer(
                    run_id=run_id, workflow_id=wid, organization_id=c.org_a,
                    trigger_kind="event", serialized=c.wf[wid][2],
                    parked=service.ParkedApproval(str(made.id), pause, "gate"))
            with no_person_scope():
                return await asyncio.gather(*(seam()("write", {}) for _ in range(3)),
                                            return_exceptions=True)

        got = _on_app_role(c, both)
        assert _orders(c) == 1
        assert sorted(isinstance(g, NodeExecutionError) for g in got) == [False, True, True], got
        assert {str(g) for g in got if isinstance(g, Exception)} == {
            record_write.words(record_write.SPENT)}

    # ── The state at the write ──────────────────────────────────────────

    @pytest.mark.parametrize(("change", "code"), [
        ("off", record_write.WORKFLOW_OFF),
        ("draft", record_write.WORKFLOW_OFF),
        ("deleted", record_write.WORKFLOW_GONE),
        ("other_value", record_write.STEP_CHANGED),
        ("other_gate", record_write.STEP_CHANGED),
        ("other_owner", record_write.NOT_APPROVED),
        ("owner_left", record_write.NOT_APPROVED),
        ("no_feature", invoke.WORKFLOW_NO_FEATURE),
        ("not_the_apps_owner", invoke.WORKFLOW_NO_PACKAGE),
        ("app_paused", invoke.PACKAGE_PAUSED),
        ("app_version", invoke.WORKFLOW_NEW_VERSION),
        ("snapshot_value", invoke.WORKFLOW_MISMATCH),
    ])
    def test_a_change_after_the_yes_writes_nothing(self, c, change, code):
        wid = _flow(c)
        pkg = c.shop[c.org_a][0]
        run_id, made = _card(c, wid)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        other = _event_graph({"package_id": pkg, "action": "add",
                              "data": {**_FULL, "qty": 9000}})
        gate = json.loads(json.dumps(c.wf[wid][2]).replace('"gate"', '"door"'))
        feature = ("UPDATE user_permission_override SET effect = '{}' WHERE permission = "
                   "'feature:studio' AND user_id = (SELECT id FROM app_user WHERE email = :e)")
        version = ("INSERT INTO workflow_versions (workflow_id, version, serialized, "
                   "published_by, organization_id) VALUES (CAST(:wid AS uuid), 2, "
                   "CAST(:s AS jsonb), 'seed', CAST(:o AS uuid))")
        do, undo = {
            "off": (["UPDATE workflows SET status = 'disabled' WHERE id = CAST(:wid AS uuid)"], []),
            "draft": (["UPDATE workflows SET status = 'draft' WHERE id = CAST(:wid AS uuid)"], []),
            "deleted": (["DELETE FROM workflows WHERE id = CAST(:wid AS uuid)"], []),
            "other_value": ([version, "UPDATE workflows SET latest_version = 2 "
                                      "WHERE id = CAST(:wid AS uuid)"], []),
            "other_gate": ([version, "UPDATE workflows SET latest_version = 2 "
                                     "WHERE id = CAST(:wid AS uuid)"], []),
            "other_owner": (["UPDATE workflows SET owner_email = 'x@a.test' "
                             "WHERE id = CAST(:wid AS uuid)"], []),
            "owner_left": (["UPDATE app_user SET status = 'suspended' WHERE email = :e"],
                           ["UPDATE app_user SET status = 'active' WHERE email = :e"]),
            "no_feature": ([feature.format("deny")], [feature.format("allow")]),
            "not_the_apps_owner": (
                ["UPDATE apps SET owner_email = 'x@a.test' WHERE id = CAST(:p AS uuid)"],
                ["UPDATE apps SET owner_email = :e WHERE id = CAST(:p AS uuid)"]),
            "app_paused": (["UPDATE apps SET paused_at = now(), paused_by = :e "
                            "WHERE id = CAST(:p AS uuid)"],
                           ["UPDATE apps SET paused_at = NULL, paused_by = NULL "
                            "WHERE id = CAST(:p AS uuid)"]),
            "app_version": (
                ["INSERT INTO app_versions (app_id, version, manifest, bundle_html, "
                 "bundle_sha256, published_by, organization_id) SELECT app_id, 2, manifest, "
                 "bundle_html, bundle_sha256, published_by, organization_id FROM app_versions "
                 "WHERE app_id = CAST(:p AS uuid) AND version = 1",
                 "UPDATE apps SET live_version = 2 WHERE id = CAST(:p AS uuid)"],
                ["UPDATE apps SET live_version = 1 WHERE id = CAST(:p AS uuid)",
                 "DELETE FROM app_versions WHERE app_id = CAST(:p AS uuid) AND version = 2"]),
            "snapshot_value": (
                ["UPDATE workflow_run_pauses SET snapshot = replace(snapshot::text, "
                 "'Bolts for Plant 4', 'Nuts')::jsonb WHERE run_id = CAST(:r AS uuid)",
                 "UPDATE workflow_versions SET serialized = replace(serialized::text, "
                 "'Bolts for Plant 4', 'Nuts')::jsonb WHERE workflow_id = CAST(:wid AS uuid)"], []),
        }[change]
        params = {"wid": wid, "e": OWNER_A, "p": pkg, "o": c.org_a, "r": run_id,
                  "s": json.dumps(gate if change == "other_gate" else other)}

        def each(statements: list[str]) -> None:
            for sql in statements:
                names = set(re.findall(r"(?<!:):([a-z]+)\b", sql))
                _sql(c, sql, **{k: v for k, v in params.items() if k in names})

        each(do)
        try:
            assert _scan(c) == 1
        finally:
            each(undo)
        _refused_plainly(c, run_id, code)
        assert _orders(c) == 0 and c.events == []
        assert _scan(c) == 0 and _orders(c) == 0

    @pytest.mark.parametrize(("sql", "undo", "code"), [
        ("UPDATE app_user SET status = 'suspended' WHERE email = :x",
         "UPDATE app_user SET status = 'active' WHERE email = :x", record_write.OWNER_GONE),
        ("UPDATE workflows SET status = 'disabled' WHERE owner_email = :x",
         "", record_write.WORKFLOW_OFF),
    ], ids=["owner_left", "off"])
    def test_a_change_in_the_last_moment_writes_nothing(self, c, monkeypatch, sql, undo, code):
        """The change comes inside the transaction of the write, after each check
        of the action door."""
        run_id, made = _card(c, _flow(c))
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        real = record_write._from_record_change

        async def read(*a: Any) -> bool:
            _sql(c, sql, x=OWNER_A)
            return await real(*a)

        monkeypatch.setattr(record_write, "_from_record_change", read)
        try:
            assert _scan(c) == 1
        finally:
            if undo:
                _sql(c, undo, x=OWNER_A)
        _refused_plainly(c, run_id, code)
        assert _orders(c) == 0 and c.events == []

    def test_a_workflow_with_a_missing_connection_writes_nothing(self, c, monkeypatch):
        from gateway.routes.workflows import publish

        wid = _flow(c)
        run_id, made = _card(c, wid)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        _change(c)
        asked: list[str] = []

        async def paused(org: str, _facts: Any) -> str:
            asked.append(org)
            return "A connection is missing."

        monkeypatch.setattr(publish, "trigger_pause", paused)
        assert _scan(c) == 1 and asked
        _refused_plainly(c, run_id, record_write.WORKFLOW_PAUSED)
        assert _orders(c) == 0

    def test_a_new_version_with_the_same_step_keeps_the_yes(self, c):
        wid = _flow(c)
        run_id, made = _card(c, wid)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        _sql(c, "INSERT INTO workflow_versions (workflow_id, version, serialized, published_by, "
                "organization_id) SELECT workflow_id, 2, serialized, published_by, organization_id "
                "FROM workflow_versions WHERE workflow_id = CAST(:wid AS uuid)", wid=wid)
        _sql(c, "UPDATE workflows SET latest_version = 2 WHERE id = CAST(:wid AS uuid)", wid=wid)
        assert _scan(c) == 1 and _orders(c) == 1, _error_of(c, run_id)

    def test_an_owner_who_left_before_the_card_gets_none_and_nobody_else_does(self, c):
        """The event door starts nothing for an author who left. This run started
        before the owner left."""
        wid = _flow(c)
        rec = str(uuid.uuid4())

        async def body() -> str:
            return await service.start_run(
                workflow_id=wid, workflow_name="x", version=1, serialized=c.wf[wid][2],
                trigger_kind="event", started_by="event:studio", organization_id=c.org_a,
                trigger_payload={"source": "studio", "event_type": "studio.record.created"},
                package_id=c.pkg_a, record_id=rec)

        _sql(c, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=OWNER_A)
        try:
            run_id = _on_app_role(c, body)
        finally:
            _sql(c, "UPDATE app_user SET status = 'active' WHERE email = :e", e=OWNER_A)
        _refused_plainly(c, run_id, record_write.OWNER_GONE)
        assert _decisions_of(c, run_id) == [] and _pauses(c, run_id) == 0
        assert _all(c, "SELECT id FROM pm_tasks WHERE source = 'automation'") == []

    # ── The rights and the values ───────────────────────────────────────

    def test_a_write_that_the_app_refuses_says_why(self, c):
        """The card does not check a required field. The write does."""
        run_id, made = _card(c, _flow(c, {"qty": 1}))
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1
        run = _run(c, run_id)
        assert run.status == "cancelled", run
        assert run.error == f"node 'write' failed: {record_write.words('field_invalid', 'title')}"
        assert _orders(c) == 0

    @pytest.mark.parametrize(("data", "field"), [
        ({"title": "A", "qty": "many"}, "qty"),
        ({"title": "A", "nope": 1}, "nope"),
        ({"title": {"id": "x"}}, "title"),
    ])
    def test_a_value_that_the_store_does_not_take_gets_no_card(self, c, data, field):
        wid = _flow(c, data)
        _change(c)
        [run] = _runs_of(c, wid)
        assert (run.status, run.error) == (
            "cancelled", record_write.words("field_invalid", field))
        assert _decisions_of(c, run.id) == [] and _pauses(c, run.id) == 0

    def test_a_refused_second_step_does_not_deny_the_write_of_the_first(self, c):
        """Two gates and two writes in one run. The second step is refused."""
        pkg = c.shop[c.org_a][0]
        step = {"package_id": pkg, "action": "add"}
        serialized = compile_graph({"nodes": [
            _node("start", "trigger", config={"kind": "event"}),
            _node("gate", "approval", "One"),
            _node("write", "studio_write", config={**step, "data": _FULL}),
            _node("gate2", "approval", "Two"),
            _node("write2", "studio_write", config={**step, "data": {"qty": 1}}),
        ], "edges": _edges(("start", "gate"), ("gate", "write"), ("write", "gate2"),
                           ("gate2", "write2"))})
        wid = _flow(c, serialized=serialized)
        run_id, made = _card(c, wid)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _orders(c) == 1, _error_of(c, run_id)
        [second] = [d for d in _decisions_of(c, run_id) if d.answered_at is None]
        _answer(c, c.org_a, OWNER_A, str(second.id), "yes")
        assert _scan(c) == 1 and _orders(c) == 1
        run = _run(c, run_id)
        assert run.error == ("node 'write2' failed: A value does not fit its field, or a required "
                             "field has no value. Field: title. This step wrote nothing "
                             "(field_invalid).")

    @pytest.mark.parametrize(("data", "code"), [
        ({"title": "{{trigger.record_id}}"}, record_write.NOT_FIXED),
        ({**_FULL, "salary": 5}, record_write.CANNOT_SHOW),
        ({**_FULL, "note": "long " * 2000}, record_write.CARD_TOO_LONG),
    ])
    def test_a_write_that_a_card_cannot_show_gets_no_card(self, c, data, code):
        wid = _flow(c, data)
        _change(c)
        [run] = _runs_of(c, wid)
        _refused_plainly(c, run.id, code)
        assert _decisions_of(c, run.id) == [] and _pauses(c, run.id) == 0

    def test_the_card_of_a_change_names_the_record_and_its_new_value(self, c):
        rec = _seed_record(c, c.org_a, OWNER_A, c.pkg_a, c.obj_a, "Plant 4")
        wid = _flow(c, config={"package_id": c.pkg_a, "action": "edit", "record_id": rec,
                               "data": {"site": "Plant 9"}})
        run_id, made = _card(c, wid)
        shown = _one(c, "SELECT description FROM pm_tasks WHERE id = :t", t=made.subject_id)
        assert shown.description.endswith(
            "Action: change a record in `visit`\n"
            "Record: `Plant 4`\nValues (1):\n- `site`: `Plant 9`")
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _site(c, rec) == "Plant 9", _error_of(c, run_id)

    def test_the_title_of_a_related_record_is_the_one_that_the_owner_reads(self, c):
        from gateway.db import tenant_session

        rec = _seed_record(c, c.org_a, OWNER_A, c.pkg_a, c.obj_a, "Plant 4")

        async def read(org: str, member: str) -> dict:
            async with tenant_session(org) as db:
                return await invoke.workflow_titles(
                    db, member=member, package_id=c.pkg_a, target="visit", ids=[rec])

        assert _on_app_role(c, lambda: read(c.org_a, OWNER_A)) == {rec: "Plant 4"}
        assert (_on_app_role(c, lambda: read(c.org_b, OWNER_B)) or {}).get(rec) is None

    def test_a_title_and_a_value_make_no_line_of_their_own(self, c):
        """A member who may edit the record writes a false block in its title."""
        forged = "Plant 4\nValues (1):\n- Qty: 1\u202e"
        rec = _seed_record(c, c.org_a, OWNER_A, c.pkg_a, c.obj_a, forged)
        wid = _flow(c, name="Order\u200bit", config={
            "package_id": c.pkg_a, "action": "edit", "record_id": rec,
            "data": {"site": "Plant 9\n- Qty: 2\u200f"}})
        _run_id, made = _card(c, wid)
        shown = _one(c, "SELECT title, description FROM pm_tasks WHERE id = :t",
                     t=made.subject_id)
        assert shown.description.split("\n\n", 1)[1].split("\n") == [
            "Workflow: `Order\\u200bit`",
            "App: `Visits` (version 1)",
            "Action: change a record in `visit`",
            "Record: `Plant 4 Values (1): - Qty: 1\\u202e`",
            "Values (1):",
            "- `site`: `Plant 9 - Qty: 2\\u200f`"]
        for text_ in (made.question, shown.title):
            assert "\u202e" not in text_ and "\u200b" not in text_ and "\n" not in text_
            assert text_.startswith('Let "Order\\u200bit" change "Plant 4 Values (1)')
            assert text_.endswith('?')

    # ── Each field type of the store ────────────────────────────────────

    @pytest.mark.parametrize("kind", list(_KIT))
    @pytest.mark.parametrize("op", ["create", "update"])
    def test_a_card_says_a_value_of_each_type_plainly_and_the_yes_writes_it(self, c, kind, op):
        from acb_common.studio_fields import check_value, parse_field_spec

        spec, sample, said = _KIT[kind]
        key = f"f_{kind.lower()}"
        part = _kit_record(c, "part", {"name": "Nut M8"})
        ids = {"@part": part}
        if kind == "file":
            ids["@file"] = _upload(c, "Quote 7.pdf")
        value = {"id": ids[sample["id"]]} if isinstance(sample, dict) and "id" in sample else sample
        rec = _kit_record(c, "kit", {"f_text": "Old"}) if op == "update" else ""
        run_id, made = _card(c, _kit_flow(c, {key: value}, rec))
        assert _values(c, made) == [f"- `{kind}`: {said}"]
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1
        assert _run(c, run_id).status == "succeeded", _error_of(c, run_id)
        [stored] = _kits(c)
        field = parse_field_spec({"key": key, "type": kind, **spec}, objects=["part"])
        assert stored[key] == check_value(field, value)

    def test_a_card_of_lines_and_of_more_than_one_value(self, c):
        nut, bolt = (_kit_record(c, "part", {"name": n}) for n in ("Nut", "Bolt"))
        blank = _kit_record(c, "part", {})
        run_id, made = _card(c, _kit_flow(c, {
            "f_text": "Set", "parts": [{"id": nut}, {"id": bolt}, {"id": blank}],
            "days": ["2026-12-24", "2026-12-25"], "company": {"id": str(uuid.uuid4())},
            "steps": [{"data": {"what": "Turn", "part": {"id": nut}}}, {"data": {"what": None}}]}))
        assert _values(c, made) == [
            "- `text`: `Set`",
            f"- `Parts`: `Nut`, `Bolt`, {record_write.NO_TITLE}",
            "- `Company`: a record outside this app (`crm.company`), and its name is "
            "not known here",
            "- `Days`: `2026-12-24`, `2026-12-25`",
            "- `Steps`, line 1:", "  - `What`: `Turn`", "  - `Part`: `Nut`",
            "- `Steps`, line 2:", "  - `What`: (empty)"]
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _run(c, run_id).status == "succeeded", _error_of(c, run_id)
        [stored] = _kits(c)
        assert [v["id"] for v in stored["parts"]] == [nut, bolt, blank]
        assert _records(c, _kit(c)[1]["step"]) == 2

    def test_a_card_of_a_change_says_what_stays_and_what_goes(self, c):
        """A blank that the store reads as no change, a value that goes, a file that
        goes, a line that exists, and a record with no title."""
        old = _upload(c, "Old.pdf")
        rec = _kit_record(c, "kit", {"f_file": {"id": old}, "f_number": 4, "f_email": "a@a.test"})
        line = _kit_record(c, "step", {"what": "Turn", "kit": {"id": rec}})
        run_id, made = _card(c, _kit_flow(c, {
            "f_file": {"id": _upload(c, "New.pdf")}, "f_number": None, "f_email": "",
            "steps": [{"id": line, "data": {"what": "Push"}}]}, rec))
        shown = _one(c, "SELECT description FROM pm_tasks WHERE id = :t", t=made.subject_id)
        assert f"Record: {record_write.NO_TITLE}\n" in shown.description
        assert _values(c, made) == [
            "- `number`: (empty)", "- `file`: adds `New.pdf`, takes out `Old.pdf`",
            "- `email`: (no change)",
            "- `Steps`, line 1 (a line that exists):", "  - `What`: `Push`"]
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _run(c, run_id).status == "succeeded", _error_of(c, run_id)
        stored = _kit_data(c, rec)
        assert stored.get("f_number") is None and stored["f_email"] == "a@a.test"
        assert stored["f_file"]["id"] != old and _kit_data(c, line)["what"] == "Push"

    def test_a_dangling_relation_and_one_that_the_owner_may_not_read_look_alike(
        self, c, monkeypatch,
    ):
        from acb_common.studio_access import Viewer
        from gateway.studio import objects_store

        secret = _kit_record(c, "part", {"name": "Hidden plan"})
        gone = str(uuid.uuid4())
        real = objects_store.record_titles

        async def titles(db: Any, oid: str, ids: list[str], **k: Any) -> dict:
            # The store answers None for a row outside the row rule of the viewer.
            assert k["viewer"] == Viewer(OWNER_A) or k["viewer"].member == OWNER_A
            got = await real(db, oid, ids, **k)
            return {i: None if i == secret else t for i, t in got.items()}

        monkeypatch.setattr(objects_store, "record_titles", titles)
        run_id, made = _card(c, _kit_flow(c, {"parts": [{"id": gone}, {"id": secret}]}))
        assert _values(c, made) == [
            f"- `Parts`: {record_write.GONE_RECORD}, {record_write.GONE_RECORD}"]
        assert "Hidden plan" not in str(made.payload) + made.question
        # The store takes an id with no record, so the door decides, and it writes.
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _run(c, run_id).status == "succeeded", _error_of(c, run_id)

    @pytest.mark.parametrize("form", [
        lambda i: i, lambda i: i.replace("-", ""), str.upper,
        lambda i: i.replace("-", "").upper(), lambda i: f"urn:uuid:{i}",
    ], ids=["canonical", "hex", "capitals", "hex_capitals", "urn"])
    def test_no_form_of_an_id_reaches_the_card_or_the_question(self, c, form):
        """A linked record and the changed record have no title. The flow names
        both with another form of the id."""
        part = _kit_record(c, "part", {})
        rec = _kit_record(c, "kit", {"f_number": 4})
        run_id, made = _card(c, _kit_flow(c, {"f_relation": {"id": form(part)}}, form(rec)))
        assert _values(c, made) == [f"- `relation`: {record_write.NO_TITLE}"]
        shown = _one(c, "SELECT title, description FROM pm_tasks WHERE id = :t", t=made.subject_id)
        assert f"Record: {record_write.NO_TITLE}\n" in shown.description
        assert made.question.endswith(' change a record of kit in "Kit"?')
        for text_ in (made.question, shown.title, shown.description):
            low = text_.lower().replace("-", "")
            assert part.replace("-", "") not in low and rec.replace("-", "") not in low
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _run(c, run_id).status == "succeeded", _error_of(c, run_id)
        assert _kit_data(c, rec)["f_relation"] == {"id": form(part)}

    def test_a_card_counts_the_linked_records_past_the_cap_and_calls_none_gone(self, c):
        """210 real records and one that is gone. The store reads 200 titles."""
        from acb_common.studio_access import Viewer
        from gateway.db import tenant_session
        from gateway.studio import objects_store

        pkg, objs = _kit(c)

        async def make() -> list[str]:
            async with tenant_session(c.org_a) as db:
                return [(await objects_store.create_record(
                    db, OWNER_A, objs["part"], {"name": f"P{n}"}, package_id=pkg,
                    viewer=Viewer(OWNER_A))).id for n in range(210)]

        ids = _on_app_role(c, make)
        assert objects_store.RELATION_NAMES_CAP == 200
        for given, gone, more in ((ids, 0, 10), ([str(uuid.uuid4()), *ids], 1, 11),
                                  (ids[:201], 0, 1), (ids[:200], 0, 0)):
            run_id, made = _card(c, _kit_flow(c, {"parts": [{"id": i} for i in given]}))
            [line] = _values(c, made)
            assert line.count(record_write.GONE_RECORD) == gone
            assert line.count("`P") == 201 - gone  # the label is `Parts`
            end = f", and {more} more linked record{'s' if more > 1 else ''}, not named here"
            assert line.endswith(end) if more else line.endswith("`P199`")
            _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
            assert _scan(c) == 1 and _run(c, run_id).status == "succeeded", _error_of(c, run_id)
            _sql(c, "UPDATE workflows SET status = 'disabled' WHERE id = (SELECT workflow_id "
                    "FROM workflow_runs WHERE id = CAST(:r AS uuid))", r=run_id)

    @pytest.mark.parametrize(("data", "code", "field"), [
        ({"f_autonumber": "0009"}, "field_invalid", "f_autonumber"),
        ({"f_relation": "a-plain-text"}, "field_invalid", "f_relation"),
        ({"f_file": {"id": str(uuid.uuid4())}}, "field_invalid", "f_file"),
        ({"f_file": "@other"}, "field_invalid", "f_file"),
        ({"steps": "Turn"}, "bad_lines", "steps"),
        ({"steps": [{"id": str(uuid.uuid4()), "data": {}}]}, "bad_lines", "steps"),
        ({"steps": [{"data": {"what": 5}}]}, "field_invalid", "what"),
    ])
    def test_a_value_that_no_write_can_hold_gets_no_card(self, c, data, code, field):
        if data.get("f_file") == "@other":
            data = {"f_file": {"id": _upload(c, "Private.pdf", member="x@a.test")}}
        wid = _kit_flow(c, data)
        _change(c)
        [run] = _runs_of(c, wid)
        assert (run.status, run.error) == ("cancelled", record_write.words(code, field))
        assert _decisions_of(c, run.id) == [] and _kits(c) == []

    def test_the_store_fills_the_number_that_a_card_does_not_name(self, c):
        _run_id, made = _card(c, _kit_flow(c, {"f_text": "A"}))
        assert _values(c, made) == ["- `text`: `A`"]
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _kits(c)[0]["f_autonumber"]

    # ── The health of the workflow, and a deleted card ──────────────────

    def _status(self, c, wid: str) -> str:
        return str(_one(c, "SELECT status FROM workflows WHERE id = CAST(:x AS uuid)", x=wid).status)

    def test_five_refusals_leave_the_workflow_on(self, c):
        """Five refused writes after a yes, and five refused webhook gates."""
        wid = _flow(c, {"qty": 1})
        for _ in range(5):
            _change(c)
            [made] = _all(c, "SELECT id::text AS id FROM pm_decisions WHERE answered_at IS NULL")
            _answer(c, c.org_a, OWNER_A, made.id, "yes")
            assert _scan(c) == 1

        async def hook() -> None:
            await service.start_run(
                workflow_id=wid, workflow_name="x", version=1, serialized=c.wf[wid][2],
                trigger_kind="webhook", started_by="hook", organization_id=c.org_a,
                trigger_payload={})

        for _ in range(5):
            _on_app_role(c, hook)
        runs = _runs_of(c, wid)
        assert [r.status for r in runs] == ["cancelled"] * 10
        assert self._status(c, wid) == "published" and _orders(c) == 0

    @pytest.mark.parametrize("where", ["gate", "write"])
    def test_five_real_faults_still_switch_it_off(self, c, monkeypatch, where):
        wid = _flow(c)

        async def broken(*_a: Any, **_k: Any) -> Any:
            raise RuntimeError("the database is gone")

        monkeypatch.setattr(*((park, "park_with_decision", broken) if where == "gate" else
                              (invoke, "run_workflow_write", broken)))
        for i in range(5):
            assert self._status(c, wid) == "published", i
            _change(c)
            if where == "write":
                [made] = _all(c, "SELECT id::text AS id FROM pm_decisions "
                                 "WHERE answered_at IS NULL")
                _answer(c, c.org_a, OWNER_A, made.id, "yes")
                assert _scan(c) == 1
        assert [r.status for r in _runs_of(c, wid)] == ["failed"] * 5
        assert self._status(c, wid) == "disabled"

    def test_five_deleted_cards_hold_no_place_and_their_runs_end(self, c):
        wid = _flow(c)
        _change(c, 5)
        assert _open(c, wid) == 5
        _sql(c, "DELETE FROM pm_tasks WHERE id IN (SELECT subject_id FROM pm_decisions)")
        _change(c)
        assert [r.status for r in _runs_of(c, wid)] == ["paused"] * 6
        assert _scan(c) == 5 and _scan(c) == 0
        runs = _runs_of(c, wid)
        assert [r.status for r in runs] == ["cancelled"] * 5 + ["paused"]
        assert {r.error for r in runs[:5]} == {park.CARD_DELETED}
        [made] = _decisions_of(c, runs[-1].id)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1 and _orders(c) == 1

    def test_a_deleted_card_of_a_schedule_run_waits_for_its_expiry(self, c):
        run_id, made = _park(c)
        _sql(c, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=str(made.subject_id))
        assert _scan(c) == 0 and _run(c, run_id).status == "paused"

    def test_no_disable_and_no_publish_comes_between_the_checks_and_the_write(
        self, c, monkeypatch,
    ):
        from sqlalchemy.exc import OperationalError

        wid = _flow(c)
        run_id, made = _card(c, wid)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        real, held = invoke._do_object_write, []

        async def write(*a: Any, **k: Any) -> None:
            for sql, params in (
                ("UPDATE workflows SET status = 'disabled' WHERE id = CAST(:x AS uuid)", wid),
                ("UPDATE apps SET live_version = 2 WHERE id = CAST(:x AS uuid)",
                 c.shop[c.org_a][0]),
            ):
                lock = "SELECT id FROM apps WHERE id = CAST(:x AS uuid) FOR UPDATE"
                try:
                    with c.admin_engine.begin() as conn:
                        conn.execute(text("SET LOCAL lock_timeout = '300ms'"))
                        conn.execute(text(lock if "apps" in sql else sql), {"x": params})
                except OperationalError:
                    held.append(sql.split()[1])
            await real(*a, **k)

        monkeypatch.setattr(invoke, "_do_object_write", write)
        assert _scan(c) == 1
        assert held == ["workflows", "apps"]
        assert _orders(c) == 1, _error_of(c, run_id)

    def test_the_app_of_another_org_gets_no_card(self, c):
        wid = _flow(c, config={"package_id": c.shop[c.org_b][0], "action": "add", "data": _FULL})
        _change(c)
        [run] = _runs_of(c, wid)
        _refused_plainly(c, run.id, park.WRITE_UNRESOLVED)
        assert _orders(c, c.org_b) == 0 and _decisions_of(c, run.id) == []

    def test_the_two_orgs_stay_apart(self, c):
        mine, theirs = _flow(c), _flow(c, org=c.org_b)
        run_id, made = _card(c, theirs)
        assert _runs_of(c, mine) == [] and made.decider == OWNER_B
        _answer(c, c.org_b, OWNER_B, str(made.id), "yes")
        assert _scan(c) == 1 and _run(c, run_id).status == "succeeded"
        assert (_orders(c, c.org_a), _orders(c, c.org_b)) == (0, 1)

    # ── The cap of open cards ───────────────────────────────────────────

    def test_twenty_five_changes_make_five_cards_and_one_skipped_row(self, c):
        wid = _flow(c)
        _change(c, 25)
        runs = _runs_of(c, wid)
        assert [r.status for r in runs] == ["paused"] * 5 + ["cancelled"]
        assert runs[-1].error == record_write.CAP_REASON
        assert _open(c, wid) == 5
        # An answer frees one place, and the next change takes it.
        [made] = _decisions_of(c, runs[0].id)
        _answer(c, c.org_a, OWNER_A, str(made.id), "no")
        assert _scan(c) == 1 and _open(c, wid) == 4
        _change(c, 2)
        assert _open(c, wid) == 5

    def test_one_call_with_twenty_five_changes_never_passes_the_cap(self, c, monkeypatch):
        """A logic module emits one event for each write of one call. Here no run
        ends between two events, and the limit of live runs is out of the way."""
        monkeypatch.setattr(service, "MAX_CONCURRENT_RUNS_PER_WORKFLOW", 100)
        monkeypatch.setattr(service, "MAX_CONCURRENT_RUNS", 100)
        wid = _flow(c)
        out = invoke._Outcome(action="post")
        for _ in range(25):
            rec = str(uuid.uuid4())
            out.logic_events.append(("studio.record.created", {
                "package_id": c.pkg_a, "object": "visit", "record_id": rec, "op": "create",
                "actor": OWNER_A, "changed": []}, None))
        monkeypatch.setattr(invoke, "emit_record_event", c.emit)
        from acb_common.db import bind_tenant, release_tenant

        async def body() -> None:
            token = bind_tenant(c.org_a)
            try:
                await invoke._emit_logic_events(out, c.org_a)
            finally:
                release_tenant(token)

        _on_app_role(c, body)
        assert _open(c, wid) == 5
        assert {r.status for r in _runs_of(c, wid)} == {"paused", "cancelled"}
        assert _orders(c) == 0

    def test_two_changes_at_one_time_cannot_make_six(self, c, monkeypatch):
        """Both events pass the door at four cards. The lock on the row of the
        workflow makes the second count wait for the first card."""
        from acb_common.db import bind_tenant, release_tenant

        wid = _flow(c)
        _change(c, 4)
        assert _open(c, wid) == 4
        barrier: dict[str, Any] = {}
        real = record_write._workflow_refusal

        async def held(*a: Any, **k: Any) -> Any:
            gate = barrier.setdefault("b", asyncio.Barrier(2))
            await asyncio.wait_for(gate.wait(), 30)
            return await real(*a, **k)

        monkeypatch.setattr(record_write, "_workflow_refusal", held)

        async def body() -> None:
            token = bind_tenant(c.org_a)
            try:
                await asyncio.gather(_emit_change(c, c.org_a), _emit_change(c, c.org_a))
            finally:
                release_tenant(token)

        _on_app_role(c, body)
        runs = _runs_of(c, wid)
        assert _open(c, wid) == 5
        assert sorted(r.status for r in runs) == ["cancelled"] + ["paused"] * 5
        assert [r.error for r in runs if r.status == "cancelled"] == [record_write.CAP_REASON]

    # ── Two workflows that start each other ─────────────────────────────

    def test_two_workflows_that_start_each_other_stop_at_the_limit(self, c, monkeypatch):
        """The write goes out as each other record event. The owner sees ONE card
        at a time, and the loop goes on only while the owner says yes. Here the
        owner always says yes, and the limit of 5a stops it."""
        monkeypatch.setattr(triggers, "CRM_EVENT_RUNS_PER_WINDOW", 3)
        monkeypatch.setattr(invoke, "emit_record_event", c.emit)
        there = _flow(c, name="there")
        back = _flow(c, name="back", source=c.shop[c.org_a][0], obj="order",
                     config=_write_config(c.pkg_a))
        _change(c)

        async def settle() -> int:
            done = await scheduler.scan_due_waits(None)
            for _ in range(3):  # the resumed run writes, and its event starts a run
                await _drain_runs()
            return done

        yeses = 0
        for _ in range(12):
            waiting = _all(c, "SELECT id::text AS id FROM pm_decisions WHERE answered_at IS NULL")
            assert len(waiting) <= 1
            if not waiting:
                break
            _answer(c, c.org_a, OWNER_A, waiting[0].id, "yes")
            assert _on_app_role(c, settle) == 1
            yeses += 1
        assert yeses == 6
        assert (_orders(c), _records(c, c.obj_a)) == (3, 3)
        assert [r.status for r in _runs_of(c, back)] == ["succeeded"] * 3
        last = _runs_of(c, there)[-1]
        assert (last.status, last.error) == ("cancelled", triggers.RECORD_WINDOW_REASON)

    # ── The runs that stay refused ──────────────────────────────────────

    @pytest.mark.parametrize(("kind", "by", "event", "linked"), [
        ("manual", OWNER_A, "", False),
        ("api", "agent", "", False),
        ("webhook", "hook", "studio.record.created", False),
        ("event", "event:studio", "studio.record.created", False),
        ("event", "event:studio.form", "studio.form.submitted", False),
        ("event", "scheduler:timer", "studio.record.breached", True),
        ("event", "event:crm", "crm.lead.created", False),
    ], ids=["manual", "api", "webhook", "signed_webhook", "form", "breach", "crm"])
    def test_each_other_run_gets_no_card_and_writes_nothing(self, c, kind, by, event, linked):
        wid = _flow(c)

        async def body() -> str:
            link = {"package_id": c.pkg_a, "record_id": str(uuid.uuid4())} if linked else {}
            return await service.start_run(
                workflow_id=wid, workflow_name="x", version=1, serialized=c.wf[wid][2],
                trigger_kind=kind, started_by=by, organization_id=c.org_a,
                trigger_payload={"source": "studio", "event_type": event}, **link)

        run_id = _on_app_role(c, body)
        _refused_plainly(c, run_id, record_write.NOT_A_CHANGE)
        assert _decisions_of(c, run_id) == [] and _pauses(c, run_id) == 0 and _orders(c) == 0

    def test_the_write_itself_refuses_a_breach_run_with_a_yes(self, c):
        """Past the gate, the write reads the stored run again."""
        run_id, made = _card(c, _flow(c))
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        _sql(c, "UPDATE workflow_runs SET started_by = 'scheduler:timer' "
                "WHERE id = CAST(:r AS uuid)", r=run_id)
        assert _scan(c) == 1
        _refused_plainly(c, run_id, record_write.NOT_A_CHANGE)
        assert _orders(c) == 0

    # ── The other switches ──────────────────────────────────────────────

    @pytest.mark.parametrize(("flag", "code"), [
        ("auto_park_orgs", record_write.CARDS_OFF),
        ("decisions_orgs", record_write.CARDS_OFF),
        ("studio_orgs", record_write.STUDIO_OFF),
    ])
    def test_a_switch_that_is_off_refuses_and_never_takes_the_broker_door(
        self, c, monkeypatch, flag, code,
    ):
        wid = _flow(c)
        # The event door asks STUDIO_ORGS too, so this run starts past the door.
        rec = str(uuid.uuid4())

        async def body() -> str:
            return await service.start_run(
                workflow_id=wid, workflow_name="x", version=1, serialized=c.wf[wid][2],
                trigger_kind="event", started_by="event:studio", organization_id=c.org_a,
                trigger_payload={"source": "studio", "event_type": "studio.record.created"},
                package_id=c.pkg_a, record_id=rec)

        run_id = _on_app_role(c, body)
        [made] = _decisions_of(c, run_id)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        monkeypatch.setattr(get_settings(), flag, c.org_b)
        at_the_gate = _on_app_role(c, body)
        _refused_plainly(c, at_the_gate, code)
        assert _decisions_of(c, at_the_gate) == [] and _pauses(c, at_the_gate) == 0
        assert _scan(c) == 1
        _refused_plainly(c, run_id, code)
        assert _orders(c) == 0

    def test_with_the_unattended_list_empty_no_run_starts_and_a_yes_waits(self, c):
        wid = _flow(c)
        run_id, made = _card(c, wid)
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        c.listed = ""
        _change(c)
        assert len(_runs_of(c, wid)) == 1 and _scan(c) == 0
        assert _run(c, run_id).status == "paused" and _orders(c) == 0

    # ── The flag off, and the schedule run ──────────────────────────────

    def test_with_the_flag_off_an_event_run_is_as_before(self, c, monkeypatch):
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", c.org_b)
        run_id, made = _card(c, _flow(c, name="Order it"))
        plan = SimpleNamespace(uses="object:order.create", package_name="Shop")
        shown = _one(c, "SELECT description FROM pm_tasks WHERE id = :t", t=made.subject_id)
        stored = {k: _FULL[k] for k in sorted(_FULL, key=lambda k: (len(k), k))}  # jsonb order
        assert shown.description == park.park_write_detail(plan, None, stored)
        assert set(made.payload) == {"run_id", "pause_id", "node_id", "workflow_id",
                                     park.WRITE_DIGEST}
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(c) == 1
        assert _run(c, run_id).error == (
            "node 'write' failed: the Studio write did not run (not_scheduled)")
        assert _orders(c) == 0
        # No cap, and with the park off the broker door takes the gate.
        wid = _flow(c)
        _change(c, 7)
        assert _open(c, wid) == 7
        monkeypatch.setattr(get_settings(), "auto_park_orgs", "")
        _change(c)
        assert [p.action for p in c.proposals] == ["workflow.resume_run"] * 2

    @pytest.mark.parametrize("on", [True, False])
    def test_a_schedule_run_does_not_change(self, c, monkeypatch, on):
        if not on:
            monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
        run_id, made = _park(c)
        shown = _one(c, "SELECT description FROM pm_tasks WHERE id = :t", t=made.subject_id)
        plan = SimpleNamespace(uses="object:visit.create", package_name="Visits")
        assert shown.description == park.park_write_detail(
            plan, None, _write_config(c.pkg_a)["data"])
        assert park.APP_VERSION not in made.payload
        _answer(c, c.org_a, OWNER_A, str(made.id), "yes")
        # A disable after the card does not stop a schedule run (a known gap).
        _sql(c, "UPDATE workflows SET status = 'disabled' WHERE id = CAST(:wid AS uuid)",
             wid=c.wf["Write in A"][0])
        assert _scan(c) == 1
        assert _run(c, run_id).status == "succeeded" and _records(c, c.obj_a) == 1
        mark = _one(c, "SELECT snapshot ->> :k AS m FROM workflow_run_pauses "
                       "WHERE run_id = CAST(:r AS uuid)", k=record_write.WRITTEN, r=run_id)
        assert mark.m is None
