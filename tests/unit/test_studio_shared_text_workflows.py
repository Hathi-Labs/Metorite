"""Task 7410: the workflows and the code modules of the one mark of SHARE-1c-5 (no database).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-1c-5.md``. Code: the ``studio_workflow_*`` tools and
``_workflow_names`` of ``acb_skills/studio_tools.py``, ``_read_used_by`` of
``acb_skills/integrations_admin_tools.py``, ``_activity`` of ``acb_skills/agent_registry_tools.py``,
``orchestrator/workflow_tools.py``, and the field
``other_member`` of the routes in ``gateway/routes/workflows``. The harness is the one of
``test_studio_shared_text_card.py``. The SQL of each field has a case on a real database in
``test_studio_catalog_r8.py``, ``test_workflows_run_steps_r8.py``, ``test_workflows_safe_test_r8.py``
and ``test_workflows_tool_rls_r8.py``.

Mutations that turn a case red:

* W1. ``_mark_other_flow`` or ``_mark_other_module``: mark each row, or no row.
* W2. ``_mark_other_text``: take a missing ``other_member`` as False.
* W3. ``_catalog_read`` or ``_runs_of``: read the whole answer and not the page.
* W4. Put a new tool in a tuple of the workflow tools, with no case here.
* W5. ``workflow_tools.list_workflows``: leave ``owner_email`` in the text of the answer.
* W6. ``core.run_of_other_member``: drop the test of ``started_by`` or of ``other_input``.
* W7. ``core.module_of_other_member``: drop the test of ``saved_by``.
* W8. ``_safe_test``: drop the mark of the refusal, or the mark of the started run.
* W9. ``workflow_tools.run_workflow``: drop the mark before the return of an error.
* W10. ``service._startable_workflow``: drop the owner of one error.
* W11. ``agent_registry_tools._activity``: drop the mark of the shown events.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_skills import agent_registry_tools as registry_tools
from acb_skills import integrations_admin_tools as admin_tools
from acb_skills import shared_app_text as sat
from acb_skills import studio_tools as st
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
from gateway.routes.workflows import copilot as copilot_mod
from gateway.routes.workflows import core
from gateway.routes.workflows import search as search_mod
from orchestrator import workflow_tools

from tests.unit.test_studio_shared_text_card import (
    AT,
    ME,
    ORG_A,
    OTHER,
    PID,
    REC,
    STORED,
    WID,
    Case,
    _run,
)

RUN, MID = (str(uuid.UUID(int=n)) for n in (76, 77))
_FLOW_AT = f"/workflows/{WID}"
_MOD_AT = f"/workflows/modules/{MID}"
_POST_AT = f"{_FLOW_AT}/channel-posts/step-1"

#: The writer that a row names, and whether the read marks. The compare is in lower case.
WRITERS = {"mine": (ME.upper(), False), "another member": (OTHER, True), "unknown": (None, True)}


def _owned(who: str | None, **row: Any) -> dict[str, Any]:
    return {**row, **({"owner_email": who} if who else {})}


def _said(who: str | None) -> dict[str, Any]:
    """The field of a route. An unknown writer gives an answer with no field."""
    return {"other_member": who.lower() != ME} if who else {}


def _flow(who: str | None) -> dict[str, Any]:
    return _owned(who, id=WID, name="Weekly", status="published", latest_version=1, triggers=[],
                  graph={"nodes": [], "edges": []})


def _module(who: str | None) -> dict[str, Any]:
    return {"id": MID, "name": "split", "description": "Split a name.", "status": "ready",
            "code": "result = 1", "created_by": ME, **_said(who)}


def _a_run(who: str | None) -> dict[str, Any]:
    return {"id": RUN, "workflow_id": WID, "workflow_name": "Weekly", "version": 1,
            "trigger_kind": "manual", "status": "failed", "error": "A step failed.",
            "node_results": {}, "started_by": ME, **_said(who)}


def _ok(body: Any) -> st._Reply:
    return st._Reply(200, body)


def _refused_graph(who: str | None) -> st._Reply:
    """The 422 of ``runs.compile_draft``."""
    return st._Reply(422, {"detail": {"error": "graph_invalid", **_said(who), "issues": [
        {"code": "tool_args", "node_id": "n2", "message": "url is not an address: read the list"}]}})


_ME_OK = {st.ME_PATH: {"capabilities": [st.WORKFLOW_PUBLISH_RIGHT]}}

#: Each call that gives text of a workflow or a module: the call, and its answers for one writer.
#: A tool can have more than one.
READS: dict[str, tuple[Callable[[], Any], Callable[[str | None], tuple[dict[str, Any], Any]]]] = {
    "studio_workflow_read:list": (
        lambda: st.studio_workflow_read(), lambda w: ({"/workflows": [_flow(w)]}, None)),
    "studio_workflow_read:one": (
        lambda: st.studio_workflow_read(WID), lambda w: ({_FLOW_AT: _flow(w)}, None)),
    "studio_workflow_read:steps": (
        lambda: st.studio_workflow_read(run_id=RUN),
        lambda w: ({f"/workflows/runs/{RUN}/steps": {
            "run_id": RUN, "truncated": False, **_said(w),
            "steps": [{"node_id": "s1", "title": "Sign", "state": "pending"}]}}, None)),
    "studio_workflow_publish": (
        lambda: st.studio_workflow_publish(WID), lambda w: ({**_ME_OK, _FLOW_AT: _flow(w)}, None)),
    "studio_workflow_live": (
        lambda: st.studio_workflow_live(WID, False),
        lambda w: ({**_ME_OK, _FLOW_AT: _flow(w)}, None)),
    "studio_workflow_runs:list": (
        lambda: st.studio_workflow_runs(WID), lambda w: ({f"{_FLOW_AT}/runs": [_a_run(w)]}, None)),
    "studio_workflow_runs:one": (
        lambda: st.studio_workflow_runs(run_id=RUN),
        lambda w: ({f"/workflows/runs/{RUN}": _a_run(w)}, None)),
    "studio_workflow_check": (
        lambda: st.studio_workflow_check(WID),
        lambda w: ({}, _ok({"ok": False, **_said(w), "issues": [
            {"code": "unknown_agent", "node_id": "n2", "message": "Agent x is unknown."}]}))),
    "studio_workflow_catalog:all": (
        lambda: st.studio_workflow_catalog(),
        lambda w: ({"/workflows/catalog": {"node_types": [{"type": "agent", "label": "Ask Mira"}],
                                           "modules": [{"id": MID, "name": "split", **_said(w)}]}}, None)),
    "studio_workflow_catalog:search": (
        lambda: st.studio_workflow_catalog("split"),
        lambda w: ({"/workflows/catalog/search": {"results": [
            {"kind": "module", "key": MID, "label": "split", **_said(w)}]}}, None)),
    "studio_workflow_catalog:modules": (
        lambda: st.studio_workflow_catalog(modules=True),
        lambda w: ({"/workflows/modules": [_module(w)]}, None)),
    "studio_workflow_catalog:module": (
        lambda: st.studio_workflow_catalog(module_id=MID), lambda w: ({_MOD_AT: _module(w)}, None)),
    "studio_workflow_run": (
        lambda: st.studio_workflow_run(WID), lambda w: ({_FLOW_AT: _flow(w)}, None)),
    "studio_workflow_run:safe": (
        lambda: st.studio_workflow_run(WID, safe=True),
        lambda w: ({}, _ok({"run_id": RUN, "status": "running", **_said(w)}))),
    "studio_workflow_run:again": (
        lambda: st.studio_workflow_run(WID, safe=True, from_run_id=RUN),
        lambda w: ({}, _ok({"run_id": RUN, "status": "running", **_said(w)}))),
    "studio_workflow_run:safe_refused": (
        lambda: st.studio_workflow_run(WID, safe=True), lambda w: ({}, _refused_graph(w))),
    "studio_workflow_save:update": (
        lambda: st.studio_workflow_save("update", WID, name="Daily"),
        lambda w: ({_FLOW_AT: _flow(w)}, None)),
    "studio_workflow_save:copy": (
        lambda: st.studio_workflow_save("duplicate", WID), lambda w: ({_FLOW_AT: _flow(w)}, None)),
    "studio_workflow_save:delete": (
        lambda: st.studio_workflow_save("delete", WID), lambda w: ({_FLOW_AT: _flow(w)}, None)),
    "studio_workflow_build": (
        lambda: st.studio_workflow_build(WID, "Add a step."),
        lambda w: ({_FLOW_AT: _flow(w)}, None)),
    "studio_workflow_module:test": (
        lambda: st.studio_workflow_module("test", MID), lambda w: ({_MOD_AT: _module(w)}, None)),
    "studio_workflow_module:update": (
        lambda: st.studio_workflow_module("update", MID, name="cut"),
        lambda w: ({_MOD_AT: _module(w)}, None)),
    "studio_workflow_module:delete": (
        lambda: st.studio_workflow_module("delete", MID), lambda w: ({_MOD_AT: _module(w)}, None)),
    "studio_workflow_post_level": (
        lambda: st.studio_workflow_post_level(WID, "step-1", st.POST_LEVEL_ASK),
        lambda w: ({_POST_AT: {"may_lower": True, "workflow_name": "Weekly",
                               **({"owner": w.lower() == ME} if w else {})},
                    f"{_POST_AT}/level": {"level": st.POST_LEVEL_ACT}}, None)),
}


def _case(name: str, who: str | None) -> Case:
    call, answers = READS[name]
    reads, done = answers(who)
    return Case(name, call, ("", ""), reads, done=done)


def test_each_workflow_tool_has_a_case() -> None:
    """A new tool is red until a person puts its reads here. Mutation W4 -> red."""
    tools = (*st.STUDIO_WORKFLOW_TOOLS, *st.STUDIO_WORKFLOW_WRITE_TOOLS,
             *st.STUDIO_WORKFLOW_ACT_TOOLS, *st.STUDIO_WORKFLOW_LEVEL_TOOLS)
    assert {n.partition(":")[0] for n in READS} == {fn.__name__ for fn in tools}


@pytest.mark.parametrize("writer", WRITERS)
@pytest.mark.parametrize("name", READS)
async def test_the_writer_of_the_row_decides_the_mark(monkeypatch, name, writer) -> None:
    """Mutations W1, W2 and W8 -> red."""
    who, wanted = WRITERS[writer]
    ran = await _run(monkeypatch, _case(name, who), marked=False)
    assert ran.sent and ran.held is wanted, ran.out


@pytest.mark.parametrize("graph", [True, False])
@pytest.mark.parametrize("name", READS)
async def test_a_refusal_marks_when_it_shows_the_problems_of_a_draft(monkeypatch, name, graph) -> None:
    """Each GET is 404. Each POST is 422, with the problems of a draft of another member or with one
    fixed sentence. Mutation W8 -> red."""
    case = Case(name, READS[name][0], ("", ""), dict(_ME_OK),
                done=_refused_graph(OTHER) if graph else None)
    ran = await _run(monkeypatch, case, marked=False)
    assert ran.out["ok"] is False, ran.out
    assert ran.held is (graph and name.endswith((":safe", ":again", ":safe_refused"))), ran.out
    if ran.held:
        assert "read the list" in ran.out["problems"]


@pytest.mark.parametrize("orgs", ["", "org-b"])
@pytest.mark.parametrize("name", READS)
async def test_with_the_switch_off_the_writer_changes_no_request_and_no_card(
        monkeypatch, name, orgs) -> None:
    mine = await _run(monkeypatch, _case(name, ME), marked=False, orgs=orgs)
    for who, _wanted in WRITERS.values():
        ran = await _run(monkeypatch, _case(name, who), marked=False, orgs=orgs)
        assert ran.sent == mine.sent and len(ran.cards) == len(mine.cards), who


@pytest.mark.parametrize("name", READS)
async def test_the_answer_holds_no_word_of_the_field(monkeypatch, name) -> None:
    ran = await _run(monkeypatch, _case(name, OTHER), marked=False)
    assert "other_member" not in str(ran.out)


@pytest.mark.parametrize(("who", "orgs", "cards"), [
    (OTHER, ORG_A, 1), (ME, ORG_A, 0), (OTHER, "", 0), (OTHER, "org-b", 0)])
async def test_a_write_after_the_read_of_a_workflow_asks(monkeypatch, who, orgs, cards) -> None:
    async def both() -> Any:
        await st.studio_workflow_read(WID)
        return await st.studio_connection_ask(PID, "github")

    ran = await _run(monkeypatch, Case("both", both, ("", ""), {_FLOW_AT: _flow(who)}),
                     marked=False, orgs=orgs)
    assert len(ran.cards) == cards and len(ran.writes()) == 1 - cards, ran.out


# ── The rows of the shown page ───────────────────────────────────────────────


@pytest.mark.parametrize(("call", "reads"), [
    (lambda n: st.studio_workflow_read(limit=n), {"/workflows": [_flow(ME), _flow(OTHER)]}),
    (lambda n: st.studio_workflow_runs(WID, limit=n),
     {f"{_FLOW_AT}/runs": [_a_run(ME), _a_run(OTHER)]}),
    (lambda n: st.studio_workflow_catalog(modules=True, limit=n),
     {"/workflows/modules": [_module(ME), _module(OTHER)]}),
    (lambda n: st.studio_workflow_catalog(limit=n), {"/workflows/catalog": {
        "node_types": [{"type": "agent"}], "tools": [{"action": "crm.read"}],
        "modules": [{"id": MID, "name": "split", "other_member": True}]}}),
    (lambda n: st.studio_workflow_catalog("split", limit=n), {"/workflows/catalog/search": {
        "results": [{"kind": "tool", "key": "crm.read"},
                    {"kind": "module", "key": MID, "other_member": True}]}}),
], ids=["workflows", "runs", "modules", "catalog", "search"])
async def test_the_rows_of_the_shown_page_decide(monkeypatch, call, reads) -> None:
    """Mutation W3 -> red."""
    for limit, wanted in ((1, False), (3, True)):
        ran = await _run(monkeypatch, Case("page", lambda n=limit: call(n), ("", ""), reads), marked=False)
        assert ran.out["ok"] and ran.out["shown"] <= limit and ran.held is wanted, ran.out


@pytest.mark.parametrize("name", ["studio_workflow_read:steps", "studio_workflow_check"])
async def test_a_step_or_a_problem_has_to_show(monkeypatch, name) -> None:
    """A run with no human step, and a draft with no problem, give no text of the workflow."""
    call, _answers = READS[name]
    reads = {f"/workflows/runs/{RUN}/steps": {"run_id": RUN, "steps": [], "other_member": True}}
    done = _ok({"ok": True, "issues": [], "other_member": True})
    ran = await _run(monkeypatch, Case(name, call, ("", ""), reads, done=done), marked=False)
    assert ran.out["ok"] is True and ran.held is False, ran.out


# ── The helper, the publish card, a run of a record, and the lists ──────────


@pytest.mark.parametrize(("field", "wanted"), [
    ({"other_member": False}, False), ({"other_member": True}, True), ({}, True)])
async def test_the_helper_marks_when_it_read_a_module_of_another_member(
        monkeypatch, field, wanted) -> None:
    """The workflow is mine, and the helper reads the modules of the organization."""
    case = Case("build", READS["studio_workflow_build"][0], ("", ""), {_FLOW_AT: _flow(ME)},
                done=_ok({"reply": "Done.", "graph": None, **field}))
    ran = await _run(monkeypatch, case, marked=False)
    assert ran.out["changed"] is False and ran.held is wanted, ran.out


@pytest.mark.parametrize(("ids", "rows", "wanted"), [
    ([WID], [_flow(ME)], False), ([WID], [_flow(OTHER)], True), ([WID], [_flow(None)], True),
    ([MID], [_flow(OTHER)], False), ([], [_flow(OTHER)], False)])
async def test_the_publish_card_marks_for_a_name_that_it_uses(monkeypatch, ids, rows, wanted) -> None:
    case = Case("names", lambda: st._workflow_names(ids), ("", ""), {"/workflows": rows})
    ran = await _run(monkeypatch, case, marked=False)
    assert ran.held is wanted and bool(ran.out) is (ids == [WID])


@pytest.mark.parametrize("found", [True, False])
async def test_the_runs_of_a_record_mark_when_a_row_shows(monkeypatch, found) -> None:
    """The app is mine. The door names a workflow and no writer, so the writer is unknown."""
    manifest = {**STORED, "actions": [{"id": "visit_runs", "uses": "object:visit.runs"}]}
    package = {"package": {"id": PID, "name": "Mine", "access": "owner", "live_version": 2,
                           "version": 2, "manifest": manifest}}
    rows = [{"id": RUN, "workflow_name": "Weekly", "status": "succeeded", "trigger": "created"}]
    case = Case("runs", lambda: st.studio_record_list(PID, "visit", runs_of=REC), ("", ""),
                {AT: package}, done=_ok({"runs": rows if found else []}))
    ran = await _run(monkeypatch, case, marked=False)
    assert ran.out["ok"] is True and ran.out["count"] == int(found) and ran.held is found


@pytest.mark.parametrize(("call", "done"), [
    (lambda: st.studio_workflow_save("create", name="Weekly"), {"id": WID, "name": "Weekly"}),
    (lambda: st.studio_workflow_module("generate", prompt="Add two numbers."),
     {"ok": True, "module": {"name": "add", "code": "result = 1"}}),
    (lambda: st.studio_workflow_module("test", code="result = 1"), {"ok": True, "output": 1}),
    (lambda: st.studio_workflow_module("create", name="add", code="result = 1"),
     {"id": MID, "name": "add"}),
], ids=["workflow", "generate", "test", "create"])
async def test_the_member_makes_a_workflow_and_a_module_in_a_clear_run(monkeypatch, call, done) -> None:
    ran = await _run(monkeypatch, Case("own", call, ("", ""), done=_ok(done)), marked=False, answer=True)
    assert ran.out["ok"] is True and ran.held is False, ran.out


@pytest.mark.parametrize(("kinds", "wanted"), [
    (["workflow"], True), (["app"], True), (["skill"], True), (["app", "skill"], True), ([], False)])
async def test_the_list_of_what_uses_a_connection_marks_for_each_row(
        monkeypatch, kinds, wanted) -> None:
    async def users(_target: str) -> Any:
        return _ok({"available": True, "listable": True, "total": {}, "hidden": {},
                    "items": [{"kind": k, "id": WID, "name": "Weekly"} for k in kinds]})

    monkeypatch.setattr(admin_tools, "_users_reply", users)
    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        out = await admin_tools._read_used_by(f"github:{WID}")
        assert out["ok"] is True and sat.holds_shared_app_text() is wanted


@pytest.mark.parametrize(("kinds", "wanted"), [
    (["workflow"], True), (["app"], True), (["skill"], True), ([], False)])
async def test_the_disconnect_card_marks_when_it_names_what_uses_the_connection(
        monkeypatch, kinds, wanted) -> None:
    """The card and the answer name each row. With no row, the card gives one count. Mutation: drop
    the mark of ``_users_rows`` -> red."""
    async def users(_target: str) -> Any:
        return _ok({"available": True, "listable": True, "total": {"workflow": 1},
                    "hidden": {} if kinds else {"workflow": 1},
                    "items": [{"kind": k, "id": WID, "name": "Weekly"} for k in kinds]})

    monkeypatch.setattr(admin_tools, "_users_reply", users)
    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        rows, extra = await admin_tools._users_rows(f"github:{WID}")
        assert [key for key, _text in rows] == ["users", "notes" if kinds else "hidden"]
        assert ("Weekly" in extra["used_by"]) is wanted
        assert sat.holds_shared_app_text() is wanted


@pytest.mark.parametrize(("rows", "limit", "wanted"), [
    ([{"kind": "workflow", "agent": "workflow:Weekly"}], 5, True),
    ([{"agent": "workflow:Weekly"}], 5, True),
    ([{"kind": "agent", "agent": "sales"}], 5, False), ([], 5, False),
    # The route gives the oldest event first, and the tool shows the newest one.
    ([{"kind": "workflow", "agent": "workflow:Weekly"}, {"kind": "agent", "agent": "sales"}], 1, False)])
async def test_the_office_activity_marks_when_an_event_of_a_workflow_shows(
        monkeypatch, rows, limit, wanted) -> None:
    """The name of the workflow is in ``agent``, and the event names no owner. Mutation W11 -> red."""
    async def send(*_a: Any, **_kw: Any) -> Any:
        return 200, {"events": rows}

    async def read() -> None:
        return None

    monkeypatch.setattr(registry_tools, "_send", send)
    monkeypatch.setattr(registry_tools, "_mark_read", read)
    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        out = await registry_tools._activity(ME, 0, limit)
        assert out["ok"] is True and out["shown"] == min(len(rows), limit)
        assert sat.holds_shared_app_text() is wanted and ("Weekly" in out["events"]) is wanted


# ── The trio of the orchestrator ─────────────────────────────────────────────


async def _trio(monkeypatch: pytest.MonkeyPatch, call: Callable[[], Any], *,
                listed: Any = (), started: Any = None, summary: Any = None) -> tuple[str, bool]:
    """One call of a tool of the trio in a run of :data:`ME`: its text and the mark after it."""
    import gateway.routes.workflows.service as svc

    async def published(*, organization_id: str) -> Any:
        return list(listed)

    async def start(_ref: str, _payload: Any, *, started_by: str, organization_id: str) -> Any:
        return started

    async def one(_run_id: str, *, organization_id: str, reader: str) -> Any:
        return summary

    monkeypatch.setattr(svc, "list_published_workflows", published)
    monkeypatch.setattr(svc, "run_published_workflow", start)
    monkeypatch.setattr(svc, "run_summary", one)
    monkeypatch.setattr(workflow_tools, "_run_org", lambda: ORG_A)
    monkeypatch.setattr(workflow_tools, "_run_member", lambda: ME)
    monkeypatch.setattr(workflow_tools, "_run_reader", lambda: ME)
    monkeypatch.setattr(workflow_tools, "_no_person_reason", lambda: "batch_chain")
    with artifact_context_scope():
        bind_artifact_context(run_id="r", **sat.run_binding({}))
        return await call(), sat.holds_shared_app_text()


def test_the_trio_has_a_case_for_each_tool() -> None:
    names = [fn.__name__ for fn in workflow_tools.load_workflow_tools("orchestrator")]
    assert names == ["list_workflows", "run_workflow", "get_workflow_run"]


@pytest.mark.parametrize("writer", WRITERS)
async def test_the_trio_marks_by_the_writer_and_prints_no_address(monkeypatch, writer) -> None:
    """Mutation W5 -> red."""
    who, wanted = WRITERS[writer]
    row = _owned(who, id=WID, name="Weekly", description="", version=1)
    text, held = await _trio(monkeypatch, workflow_tools.list_workflows, listed=[row])
    assert json.loads(text) == [{"id": WID, "name": "Weekly", "description": "", "version": 1}]
    assert held is wanted
    text, held = await _trio(monkeypatch, lambda: workflow_tools.run_workflow("Weekly"),
                             started=_owned(who, run_id=RUN, workflow_name="Weekly"))
    assert RUN in text and "@" not in text and held is wanted
    summary = {"run_id": RUN, "workflow_name": "Weekly", "status": "succeeded", "output": ["x"],
               **_said(who)}
    text, held = await _trio(monkeypatch, lambda: workflow_tools.get_workflow_run(RUN), summary=summary)
    assert "Weekly" in text and "other_member" not in text and held is wanted


@pytest.mark.parametrize(("owners", "wanted"), [
    ({"owner_email": ME.upper()}, False), ({"owner_email": OTHER}, True), ({"owner_email": None}, True),
    ({"owner_emails": [ME, ME]}, False), ({"owner_emails": [ME, OTHER]}, True),
    ({"owner_emails": [ME, None]}, True), ({}, False)])
async def test_an_error_of_a_start_marks_by_the_owner_of_what_it_names(
        monkeypatch, owners, wanted) -> None:
    """Mutation W9 -> red."""
    text, held = await _trio(monkeypatch, lambda: workflow_tools.run_workflow("Weekly"),
                             started={"error": "workflow 'Weekly' has a wait node (w1).", **owners})
    assert text == "Could not start workflow: workflow 'Weekly' has a wait node (w1)."
    assert held is wanted


@pytest.mark.parametrize(("fault", "words"), [
    ("ambiguous", "is ambiguous"), ("version", "published version missing"),
    ("blind", "can change Projects tasks"), ("human", "has a human step"), ("wait", "has a wait node"),
    ("none", "no published workflow")])
async def test_each_error_that_names_a_workflow_carries_its_owner(monkeypatch, fault, words) -> None:
    """The real ``_startable_workflow`` with a stand-in session. Mutation W10 -> red."""
    import gateway.routes.workflows.service as svc
    from gateway.routes.workflows import publish

    found = [SimpleNamespace(id=WID, name="Weekly", latest_version=1, variables={}, owner_email=OTHER)]
    found = {"none": [], "ambiguous": [*found, SimpleNamespace(**{**vars(found[0]), "owner_email": ME})]
             }.get(fault, found)

    class Db:
        async def execute(self, _clause: Any, _params: Any = None) -> Any:
            return SimpleNamespace(fetchall=lambda: found)

    @asynccontextmanager
    async def session(_org: Any = None) -> Any:
        yield Db()

    async def version(*_a: Any) -> Any:
        return None if fault == "version" else {"blocks": []}

    async def facts(*_a: Any) -> Any:
        return None

    monkeypatch.setattr(svc, "_tenant_session", session)
    monkeypatch.setattr(svc, "load_version_serialized", version)
    monkeypatch.setattr(publish, "pause_facts", facts)
    monkeypatch.setattr(svc, "_member_blind_write_nodes", lambda _s: ["n1"] if fault == "blind" else [])
    monkeypatch.setattr(svc.human_step, "human_step_nodes", lambda _s: ["n1"] if fault == "human" else [])
    monkeypatch.setattr(svc.human_step, "org_ready", lambda _org: False)
    monkeypatch.setattr(svc, "_long_wait_nodes", lambda _s: ["n1"] if fault == "wait" else [])
    out = await svc._startable_workflow("Weekly", ORG_A)
    assert words in out["error"] and "@" not in out["error"]
    said = {k: v for k, v in out.items() if k != "error"}
    assert said == {"none": {}, "ambiguous": {"owner_emails": [OTHER, ME]}}.get(
        fault, {"owner_email": OTHER})


async def test_the_trio_marks_for_a_shown_page_and_a_found_run(monkeypatch) -> None:
    rows = [_owned(ME, id=WID, name=f"W{n}") for n in range(workflow_tools.WORKFLOWS_PAGE)]
    rows.append(_owned(OTHER, id=MID, name="Theirs"))
    _text, held = await _trio(monkeypatch, workflow_tools.list_workflows, listed=rows)
    assert held is False
    _text, held = await _trio(
        monkeypatch, lambda: workflow_tools.list_workflows(workflow_tools.WORKFLOWS_PAGE), listed=rows)
    assert held is True
    _text, held = await _trio(monkeypatch, lambda: workflow_tools.run_workflow("x"),
                              started={"error": "no published workflow"})
    assert held is False
    _text, held = await _trio(monkeypatch, lambda: workflow_tools.get_workflow_run(RUN),
                              summary={"error": f"no run {RUN}"})
    assert held is False


# ── The field of the routes ──────────────────────────────────────────────────


@pytest.mark.parametrize(("writer", "reader", "wanted"), [
    (ME, ME, False), (f" {ME.upper()} ", ME, False), (OTHER, ME, True), (None, ME, True),
    ("", "", True), (ME, None, True)])
def test_the_rule_of_the_field(writer, reader, wanted) -> None:
    assert core.of_other_member(writer, reader) is wanted


@pytest.mark.parametrize(("owner", "started_by", "kind", "wanted"), [
    (ME, ME, "manual", False), (ME, "scheduler", "schedule", False), (ME, OTHER, "manual", True),
    (OTHER, ME, "manual", True), (OTHER, "scheduler", "schedule", True), (None, ME, "manual", True),
    (ME, "scheduler", "event", True), (ME, "webhook", "webhook", True), (ME, "agent-tool", "api", True),
    (ME, None, "manual", True)])
def test_a_run_is_mine_only_when_i_own_the_workflow_and_started_the_run(
        owner, started_by, kind, wanted) -> None:
    """An input of a run of another member gives True for each run. Mutation W6 -> red."""
    row = SimpleNamespace(workflow_owner=owner, started_by=started_by, trigger_kind=kind, other_input=False)
    assert core.run_of_other_member(row, ME) is wanted
    row.other_input = True
    assert core.run_of_other_member(row, ME) is True


@pytest.mark.parametrize("gone", ["workflow_owner", "other_input", "started_by"])
def test_a_row_with_a_missing_column_is_of_another_member(gone) -> None:
    row = {"workflow_owner": ME, "started_by": ME, "trigger_kind": "manual", "other_input": False}
    assert core.run_of_other_member(SimpleNamespace(**row), ME) is False
    del row[gone]
    assert core.run_of_other_member(SimpleNamespace(**row), ME) is True


@pytest.mark.parametrize(("mode", "wanted"), [
    ("safe", {"name": "Asha"}), (None, {"name": "Asha", core.OTHER_INPUT: True})])
def test_the_stored_input_of_a_safe_test_shows_no_marker(mode, wanted) -> None:
    from gateway.routes.workflows import runs

    stored = json.dumps({"name": "Asha", core.OTHER_INPUT: True})
    assert runs._stored_input(SimpleNamespace(run_mode=mode, trigger_payload=stored)) == wanted


@pytest.mark.parametrize("writer", WRITERS)
async def test_the_refusal_of_a_draft_says_who_owns_it(writer) -> None:
    from fastapi import HTTPException
    from gateway.routes.workflows import runs

    class Db:
        async def execute(self, _clause: Any) -> Any:
            return SimpleNamespace(fetchall=list)

    who, wanted = WRITERS[writer]
    with pytest.raises(HTTPException) as err:
        await runs.compile_draft(Db(), SimpleNamespace(graph={"nodes": [], "edges": []}, owner_email=who),
                                 ME)
    detail = err.value.detail
    assert (err.value.status_code, detail["error"], detail["other_member"]) == (422, "graph_invalid", wanted)
    assert detail["issues"] and "@" not in json.dumps(detail)


@pytest.mark.parametrize(("maker", "provenance", "wanted"), [
    (ME, {"saved_by": ME.upper()}, False), (ME, json.dumps({"saved_by": ME}), False),
    (ME, {"saved_by": OTHER}, True), (OTHER, {"saved_by": ME}, True), (None, {"saved_by": ME}, True),
    (ME, {}, True), (ME, None, True), (ME, ["saved_by"], True)])
def test_a_module_is_mine_when_i_made_it_and_saved_it_last(maker, provenance, wanted) -> None:
    """Mutation W7 -> red."""
    row = SimpleNamespace(created_by=maker, provenance=provenance)
    assert core.module_of_other_member(row, ME) is wanted


def _made(who: str | None) -> Any:
    return SimpleNamespace(created_by=who, provenance={"saved_by": who} if who else {})


def _entries(monkeypatch: pytest.MonkeyPatch, *writers: str | None) -> None:
    async def found() -> list[Any]:
        return [search_mod.CatalogEntry(kind="module", key=f"m{i}", label="split name",
                                        description="", category="ready", row=_made(w))
                for i, w in enumerate(writers)]

    monkeypatch.setattr(search_mod, "_module_entries", found)


async def test_a_search_row_of_a_module_says_it_and_names_nobody(monkeypatch) -> None:
    _entries(monkeypatch, ME, OTHER, None)
    found = (await search_mod.search_catalog("split name", reader=ME))["results"]
    said = {r["key"]: r.get("other_member") for r in found if r["kind"] == "module"}
    assert said == {"m0": False, "m1": True, "m2": True}
    assert all("other_member" not in r for r in found if r["kind"] != "module")
    assert OTHER not in json.dumps(found)
    plain = (await search_mod.search_catalog("split name"))["results"]
    assert all("other_member" not in r for r in plain)


@pytest.mark.parametrize(("shortlisted", "ready", "wanted"), [
    ((), (), False), ((ME,), (ME,), False), ((OTHER,), (), True), ((), (OTHER,), True),
    ((), (None,), True)])
async def test_the_context_of_the_helper_says_it_beside_the_prompt(
        monkeypatch, shortlisted, ready, wanted) -> None:
    """The shortlist can hold a draft module, and the second list holds the ready ones. No row of
    the two lists holds the field or an address, so the prompt is the same for each writer."""
    _entries(monkeypatch, *shortlisted)

    class Db:
        async def execute(self, clause: Any, _params: Any = None) -> Any:
            assert "FROM workflow_modules" in str(clause)
            rows = [SimpleNamespace(id=MID, name="split name", description="", input_schema={},
                                    output_schema={}, **vars(_made(w))) for w in ready]
            return SimpleNamespace(fetchall=lambda: rows)

    context = await copilot_mod._capability_context("split name", Db(), ME)
    assert context["other_member"] is wanted
    prompt = json.dumps([context["shortlist"], context["modules"]], default=str)
    assert "other_member" not in prompt and ME not in prompt and OTHER not in prompt


@pytest.mark.parametrize("reader", [ME, None])
async def test_an_action_row_of_a_workflow_says_it_for_a_known_reader(monkeypatch, reader) -> None:
    from gateway.routes.studio import actions

    found = [SimpleNamespace(id=str(uuid.UUID(int=80 + i)), name="Weekly", owner_email=w)
             for i, w in enumerate((ME.upper(), OTHER, None))]

    class Db:
        async def execute(self, _clause: Any) -> Any:
            return SimpleNamespace(fetchall=lambda: found)

    @asynccontextmanager
    async def session() -> Any:
        yield Db()

    monkeypatch.setattr(actions, "_tenant_session", session)
    rows = await actions._workflow_rows(None, reader)
    if reader is None:
        assert all("other_member" not in r for r in rows)
    else:
        assert [r["other_member"] for r in rows] == [False, True, True]
    assert OTHER not in json.dumps(rows)
