"""WS-27f — the automation write seam and agent dispatch.

Spec: `project-docs/specs/project_management_app.md` §6.3/§6.4 ·
`project-docs/specs/workflows_app.md` §13 U1 and U7.

Two halves, and they are deliberately independent:

- **U1** — a `pm_task` node lets the one automation engine ACT on a task. It
  writes through `projects/automation.apply_task_patch`, the same helpers a
  human PATCH uses, so an automation's edit is indistinguishable in validation
  and identical in the timeline.
- **U7** — assigning `agent:<name>` starts a run, from an event sink rather
  than from inside the assignment handler.

Hermetic: `_get_db` is monkeypatched to a fake and the orchestrator is never
imported (a stand-in module takes `orchestrator.executor`'s place where the
run itself is under test). Nothing here needs Docker or a database.
"""

from __future__ import annotations

import ast
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from gateway.routes.projects import agent_dispatch
from gateway.routes.projects.automation import (
    PATCHABLE_FIELDS,
    TaskPatchError,
    apply_task_patch,
    resolve_status,
    workflow_actor,
)
from gateway.routes.workflows.engine.graph import (
    NODE_TYPES,
    PM_TASK_FIELDS,
    validate_graph,
)
from gateway.routes.workflows.engine.handlers import (
    NodeExecutionError,
    NodeServices,
    execute_node,
)

from tests.unit._projects_fakes import (
    DEFAULT_ORGANIZATION,
    FakeProjectsDB,
    bind_db,
)

# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture()
def db() -> FakeProjectsDB:
    return FakeProjectsDB()


@pytest.fixture()
def project(db: FakeProjectsDB):
    """A project with three lanes and one task sitting in the first."""
    proj = db.seed_project(name="Delivery")
    todo = db.seed_status(proj.id, name="To do", category="todo", is_default=True)
    doing = db.seed_status(
        proj.id, name="Doing", category="in_progress", is_default=False, position=20
    )
    done = db.seed_status(
        proj.id, name="Shipped", category="done", is_default=False, position=30
    )
    task = db.seed_task(proj.id, todo.id, title="Ship the thing")
    return SimpleNamespace(
        project=proj, todo=todo, doing=doing, done=done, task=task
    )


def run(coro):
    return asyncio.run(coro)


# ── The copied-vocabulary fence ─────────────────────────────────────────────

def test_the_engine_and_the_app_agree_on_what_a_task_node_may_set():
    """`PM_TASK_FIELDS` is a COPY of the app's list, so it needs a fence.

    Both directions on purpose. One direction catches the engine refusing a
    field the app supports (a maker sees "cannot set X" for something that
    works); the other catches the engine publishing a field the app will reject
    at run time, which is the worse half — it moves the failure from the canvas
    to 3am.
    """
    assert set(PATCHABLE_FIELDS) | {"status"} == PM_TASK_FIELDS


def test_structural_moves_are_not_patchable():
    """`project_id`/`parent_task_id` re-stamp `root_project_id` across a whole
    subtree, which is the move endpoint's job. A node that could set them here
    would leave tasks pointing at another project's status rows."""
    assert "project_id" not in PM_TASK_FIELDS
    assert "parent_task_id" not in PM_TASK_FIELDS
    # And status_id specifically: a status move is a TRANSITION, and `status`
    # (by name) is the supported spelling.
    assert "status_id" not in PM_TASK_FIELDS


# ── The actor ───────────────────────────────────────────────────────────────

def test_the_automation_actor_is_the_workflow_not_the_trigger():
    assert workflow_actor("wf-7") == "system:workflow:wf-7"


# ── resolve_status ──────────────────────────────────────────────────────────

def test_status_resolves_by_lane_name_case_insensitively(db, project):
    row = run(resolve_status(db, project.project.id, "  sHiPpEd "))
    assert str(row.id) == str(project.done.id)


def test_status_falls_back_to_category(db, project):
    """`"done"` keeps working on a project whose lane is called "Shipped" —
    otherwise every reusable automation has to know each project's wording."""
    row = run(resolve_status(db, project.project.id, "done"))
    assert str(row.id) == str(project.done.id)


def test_a_name_beats_a_category_when_both_could_match(db, project):
    # Seed a lane literally named "todo" alongside the category `todo`.
    named = db.seed_status(
        project.project.id, name="todo", category="in_progress",
        is_default=False, position=40,
    )
    row = run(resolve_status(db, project.project.id, "todo"))
    assert str(row.id) == str(named.id)


def test_an_unknown_status_names_the_lanes_that_do_exist(db, project):
    with pytest.raises(TaskPatchError) as err:
        run(resolve_status(db, project.project.id, "Finished"))
    message = str(err.value)
    assert "Finished" in message
    # The whole point: the maker is told the vocabulary instead of guessing.
    assert "Shipped" in message and "To do" in message


def test_an_empty_status_is_refused_before_it_scans(db, project):
    with pytest.raises(TaskPatchError):
        run(resolve_status(db, project.project.id, "   "))


# ── apply_task_patch ────────────────────────────────────────────────────────

def test_an_unknown_field_is_refused_and_names_the_legal_set(db, project):
    with pytest.raises(TaskPatchError) as err:
        run(apply_task_patch(db, project.task.id, {"clickup_id": "x"}, actor="a"))
    assert "clickup_id" in str(err.value)


def test_a_field_change_writes_the_field_change_activity(db, project):
    result = run(apply_task_patch(
        db, project.task.id, {"title": "Ship it properly"},
        actor=workflow_actor("wf-1"),
    ))
    assert result["changed"] == ["title"]
    assert result["skipped"] is False
    activities = db.activities("field_change")
    assert len(activities) == 1
    # Attribution is the automation, inside the one actor vocabulary.
    assert activities[0]["created_by"] == "system:workflow:wf-1"


def test_setting_a_field_to_the_value_it_already_has_writes_nothing(db, project):
    """The "already in target state" rule (Paca research §9).

    This is what makes a crashed automation walk safe to retry, and it is what
    stops a workflow that fires on every task update from rewriting the same
    value forever and filling the timeline with edits nobody made.
    """
    result = run(apply_task_patch(
        db, project.task.id, {"title": "Ship the thing"}, actor="a",
    ))
    assert result["skipped"] is True
    assert result["changed"] == []
    assert db.activities("field_change") == []
    # And no UPDATE is issued at all. This is the half that a "did anything
    # change?" assertion misses: `update_row` stamps `updated_at = now()`, so a
    # redundant write is invisible in the diff but leaves the task looking
    # freshly touched — and an automation firing on `pm.task.updated` would
    # bump every task it inspected, forever.
    assert db.statements_touching("UPDATE pm_tasks") == []


def test_a_status_move_is_a_transition_not_a_column_write(db, project):
    """Delegated to `apply_status_transition`, which owns `completed_at` and
    the `status_change` activity. A node that wrote the column would look right
    on the board and leave the timeline silent."""
    result = run(apply_task_patch(
        db, project.task.id, {"status": "Shipped"}, actor=workflow_actor("wf-2"),
    ))
    assert result["changed"] == ["status"]
    assert result["status"] == "Shipped"
    moves = db.activities("status_change")
    assert len(moves) == 1
    assert moves[0]["created_by"] == "system:workflow:wf-2"
    # The transition's own effect, not the node's.
    task = next(r for r in db.rows("pm_tasks") if str(r["id"]) == str(project.task.id))
    assert task["completed_at"] is not None


def test_moving_a_task_to_the_status_it_is_already_in_is_a_no_op(db, project):
    result = run(apply_task_patch(
        db, project.task.id, {"status": "To do"}, actor="a",
    ))
    assert result["skipped"] is True
    assert db.activities("status_change") == []


def test_one_node_sets_several_fields_at_once(db, project):
    """Paca's consolidation lesson adopted directly: `update_task` replaced five
    single-field actions. A per-field node set is the thing not to build."""
    result = run(apply_task_patch(
        db, project.task.id,
        {"title": "Renamed", "importance": 1, "status": "Doing"},
        actor="a",
    ))
    assert set(result["changed"]) == {"title", "importance", "status"}
    assert len(db.activities("field_change")) == 1
    assert len(db.activities("status_change")) == 1


def test_a_partly_redundant_patch_writes_only_the_part_that_changed(db, project):
    run(apply_task_patch(db, project.task.id, {"title": "Renamed"}, actor="a"))
    result = run(apply_task_patch(
        db, project.task.id, {"title": "Renamed", "importance": 3}, actor="a",
    ))
    assert result["changed"] == ["importance"]


# ── Graph validation (the publish gate) ─────────────────────────────────────

def _graph(config: dict) -> dict:
    return {
        "nodes": [
            {"id": "t", "type": "trigger", "data": {"config": {}}},
            {"id": "n", "type": "pm_task", "data": {"config": config}},
        ],
        "edges": [{"id": "e", "source": "t", "target": "n"}],
    }


def _codes(graph: dict) -> set[str]:
    return {issue.code for issue in validate_graph(graph)}


def test_the_task_node_type_exists():
    assert "pm_task" in NODE_TYPES


def test_a_valid_task_node_publishes_clean():
    assert _codes(_graph({"task_id": "{{trigger.task_id}}", "fields": {"status": "done"}})) == set()


def test_a_task_node_without_a_target_fails_at_publish():
    assert "missing_config" in _codes(_graph({"fields": {"status": "done"}}))


def test_a_task_node_that_sets_nothing_fails_at_publish():
    assert "missing_config" in _codes(_graph({"task_id": "abc", "fields": {}}))
    assert "missing_config" in _codes(_graph({"task_id": "abc"}))


def test_an_unknown_field_fails_at_publish_not_at_run_time(db):
    """The gate's whole purpose: the maker learns while looking at the canvas,
    not silently at 3am against a field that does not exist."""
    codes = _codes(_graph({"task_id": "abc", "fields": {"assignee": "x"}}))
    assert "unknown_field" in codes


def test_a_task_node_does_NOT_need_an_approval_ancestor():
    """Pinned deliberately, because the default reading of "write" would gate it.

    The `write_without_approval` gate exists for OUTWARD writes through the
    Integration Registry. A task moving to Done is internal, and nobody wants
    an approval step on it — so this must stay un-gated on purpose rather than
    by accident.
    """
    assert "write_without_approval" not in _codes(
        _graph({"task_id": "abc", "fields": {"status": "done"}})
    )


# ── The node handler ────────────────────────────────────────────────────────

def _services(**over) -> NodeServices:
    async def _unused(*a, **k):  # pragma: no cover - never called
        raise AssertionError("wrong seam")

    return NodeServices(
        run_agent=_unused, run_tool=_unused, get_module_code=_unused,
        actor="workflow:test", **over,
    )


def test_the_handler_resolves_refs_before_calling_the_seam():
    seen: dict = {}

    async def _update(task_id: str, fields: dict) -> dict:
        seen["task_id"] = task_id
        seen["fields"] = fields
        return {"changed": ["status"]}

    out = run(execute_node(
        {
            "type": "pm_task",
            "config": {"task_id": "{{trigger.task_id}}", "fields": {"status": "{{trigger.lane}}"}},
        },
        {"trigger": {"task_id": "T-1", "lane": "Shipped"}},
        _services(update_task=_update),
    ))
    assert seen == {"task_id": "T-1", "fields": {"status": "Shipped"}}
    assert out == {"changed": ["status"]}


def test_the_handler_fails_loudly_when_projects_is_not_wired():
    with pytest.raises(NodeExecutionError):
        run(execute_node(
            {"type": "pm_task", "config": {"task_id": "T", "fields": {"status": "done"}}},
            {},
            _services(),
        ))


def test_a_ref_that_resolves_to_nothing_fails_the_node_rather_than_patching_nothing():
    async def _update(task_id: str, fields: dict) -> dict:  # pragma: no cover
        raise AssertionError("should not reach the seam")

    with pytest.raises(NodeExecutionError):
        run(execute_node(
            {"type": "pm_task", "config": {"task_id": "{{trigger.missing}}", "fields": {"status": "x"}}},
            {"trigger": {}},
            _services(update_task=_update),
        ))


# ── U7 — assignment is dispatch ─────────────────────────────────────────────
#
# ⚠️ Every payload here carries `organization_id` because the REAL emitter
# does (`tasks.set_assignees`, WS-27aa) and the sink refuses without it. The
# helper exists so that is one fact in one place: a test that hand-built the
# dict would drift from the emitter, and the drift would read as "dispatch
# is broken".


@pytest.fixture(autouse=True)
def _dispatch_on(monkeypatch):
    """The run is dark by default (`PROJECTS_AGENT_DISPATCH`). The tests of
    the run need it ON. The OFF tests below take it away again.

    H-444 gap 4: the sink checks the member's ``agents:run:<name>`` before
    the cap. The hermetic fake has no access tables, so the check passes
    here. ``test_projects_agent_dispatch_reach_r8.py`` runs the real check."""
    monkeypatch.setenv(agent_dispatch.DISPATCH_FLAG, "1")

    async def may_run(*_a: object) -> str:
        return agent_dispatch.RUN_CHECK_OK

    monkeypatch.setattr(agent_dispatch, "run_check", may_run)


#: The member the emitter names on the event (H-240). The cap of H-444 gap 1
#: refuses an event that names nobody, so the helper names one by default.
ASSIGNER = "priya@fracktal.in"


def _assigned(
    task_id, assignees, org: str | None = DEFAULT_ORGANIZATION,
    member: str | None = ASSIGNER,
):
    payload = {"task_id": str(task_id), "assignees": assignees}
    if org is not None:
        payload["organization_id"] = org
    if member is not None:
        payload[agent_dispatch.MEMBER_KEY] = member
    return payload


async def _dispatch(payload):
    """The sink, then every run it started.

    The sink starts each run in the background and returns, so a test that
    reads the runs must wait for them. Without the wait, a test passes or
    fails on the order asyncio happens to run its ready callbacks in.
    """
    await agent_dispatch.on_event("projects", "pm.task.assigned", payload)
    await agent_dispatch.wait_for_runs()


def test_agent_targets_selects_agents_and_ignores_people():
    assert agent_dispatch.agent_targets(
        ["priya@fracktal.in", "agent:Researcher", "agent:researcher", "sam@x.com"]
    ) == ["researcher"]


def test_agent_targets_ignores_a_bare_prefix():
    assert agent_dispatch.agent_targets(["agent:", "agent:  "]) == []


def test_agent_targets_tolerates_a_payload_that_is_not_a_list():
    # An event payload is not a database row; it should not be trusted to have
    # been through the API's normalisation.
    assert agent_dispatch.agent_targets(None) == []
    assert agent_dispatch.agent_targets("agent:x") == []


def test_the_message_names_the_task_and_carries_its_id():
    message = agent_dispatch.build_message(
        SimpleNamespace(id="T-9", task_number=42, title="Fix the thing", description="Details")
    )
    assert "#42" in message
    assert "Fix the thing" in message
    assert "Details" in message
    assert "T-9" in message


def test_a_task_with_no_description_still_produces_a_message():
    message = agent_dispatch.build_message(
        SimpleNamespace(id="T-9", task_number=None, title="Bare", description=None)
    )
    assert "Bare" in message and "T-9" in message


def test_the_sink_ignores_events_from_other_sources_and_types(monkeypatch, db):
    bind_db(monkeypatch, db, (agent_dispatch,))
    calls: list = []
    monkeypatch.setattr(
        agent_dispatch, "_run_and_record",
        lambda *a: calls.append(a) or _noop(),
    )
    run(agent_dispatch.on_event("clickup", "pm.task.assigned", {"assignees": ["agent:x"]}))
    run(agent_dispatch.on_event("projects", "pm.task.updated", {"assignees": ["agent:x"]}))
    assert calls == []


def test_assigning_a_person_dispatches_nothing(monkeypatch, db, project):
    bind_db(monkeypatch, db, (agent_dispatch,))
    calls: list = []
    monkeypatch.setattr(
        agent_dispatch, "_run_and_record",
        lambda *a: calls.append(a) or _noop(),
    )
    run(_dispatch(
        _assigned(project.task.id, ["priya@fracktal.in"]),
    ))
    assert calls == []
    assert db.activities("agent_run") == []


def test_assigning_an_agent_records_the_handoff_BEFORE_the_run(monkeypatch, db, project):
    """Paca's `agent.session.started` move.

    A handoff that is invisible until the agent finishes looks, for its whole
    duration, exactly like a handoff that never happened. So the activity is
    asserted to exist at the moment dispatch is invoked, not afterwards.
    """
    bind_db(monkeypatch, db, (agent_dispatch,))
    seen_at_dispatch: list[int] = []

    async def _fake_run(
        agent, message, task_id, organization_id, member="", run_id="",
    ) -> None:
        seen_at_dispatch.append(len(db.activities("agent_run")))

    monkeypatch.setattr(agent_dispatch, "_run_and_record", _fake_run)
    run(_dispatch(
        _assigned(project.task.id, ["agent:researcher"]),
    ))
    assert seen_at_dispatch == [1]
    activity = db.activities("agent_run")[0]
    assert activity["created_by"] == "agent:researcher"


def test_a_missing_task_dispatches_nothing(monkeypatch, db):
    bind_db(monkeypatch, db, (agent_dispatch,))
    calls: list = []
    monkeypatch.setattr(
        agent_dispatch, "_run_and_record",
        lambda *a: calls.append(a) or _noop(),
    )
    run(_dispatch(
        _assigned("00000000-0000-0000-0000-000000000000", ["agent:researcher"]),
    ))
    assert calls == []


def test_two_agents_on_one_assignment_each_get_a_run(monkeypatch, db, project):
    bind_db(monkeypatch, db, (agent_dispatch,))
    dispatched: list[str] = []

    async def _fake_run(
        agent, message, task_id, organization_id, member="", run_id="",
    ) -> None:
        dispatched.append(agent)

    monkeypatch.setattr(agent_dispatch, "_run_and_record", _fake_run)
    run(_dispatch(
        _assigned(project.task.id, ["agent:a", "agent:b"]),
    ))
    assert dispatched == ["a", "b"]


# ── U7's tenant (WS-27aa / H4) ──────────────────────────────────────────────
#
# This module was the H2 ratchet's one Projects exemption. It stopped being one
# by taking an EXPLICIT tenant off the event, not by converting to the ambient
# `tenant_session()` — which for a sink fired from `emit_event`'s fan-out would
# have inherited whoever's request happened to be in context.


@pytest.mark.parametrize("org", [None, "", "   "])
def test_an_event_without_a_tenant_refuses_instead_of_running_unbound(
    monkeypatch, db, project, org,
):
    """No tenant → no session, no activity, no run. The refusal is a log line
    (`projects.agent_dispatch_refused`), NOT a timeline row: `pm_activities`
    is tenant data, so recording it there would need the very unbound session
    being refused — and under RLS phase 4 would write nothing anyway."""
    bind_db(monkeypatch, db, (agent_dispatch,))
    calls: list = []
    monkeypatch.setattr(
        agent_dispatch, "_run_and_record",
        lambda *a: calls.append(a) or _noop(),
    )
    run(_dispatch(
        _assigned(project.task.id, ["agent:researcher"], org=org),
    ))
    assert calls == []
    assert db.activities("agent_run") == []
    assert db.bound_tenants == []
    assert db.statements == []


def test_the_sink_binds_the_events_tenant_explicitly(monkeypatch, db, project):
    """`[None]` here would mean the ambient form — the inheritance H4 forbids."""
    bind_db(monkeypatch, db, (agent_dispatch,))

    async def _fake_run(
        agent, message, task_id, organization_id, member="", run_id="",
    ) -> None:
        return None

    monkeypatch.setattr(agent_dispatch, "_run_and_record", _fake_run)
    run(_dispatch(
        _assigned(project.task.id, ["agent:researcher"]),
    ))
    assert db.bound_tenants == [DEFAULT_ORGANIZATION]


@pytest.mark.parametrize("ok", [True, False])
def test_the_outcome_write_opens_its_session_under_the_threaded_tenant(
    monkeypatch, db, project, ok,
):
    """`_record_outcome` outlives the transaction that dispatched it, so the
    org is THREADED down rather than re-read — there is nothing left to read
    it from, and re-resolving would be a second answer to a settled question.

    Both arms, because the failure arm is the one that writes when everything
    else has already gone wrong, and it is the one a refactor forgets.
    """
    bind_db(monkeypatch, db, (agent_dispatch,))
    run(agent_dispatch._record_outcome(
        str(project.task.id), "researcher", DEFAULT_ORGANIZATION,
        ok=ok, detail="the agent exploded",
    ))
    assert db.bound_tenants == [DEFAULT_ORGANIZATION]
    last = db.activities("agent_run")[-1]
    assert last["meta"]["state"] == ("finished" if ok else "failed")
    assert "exploded" in str(last["body"])


def test_the_dispatch_loop_hands_the_events_tenant_to_every_run(
    monkeypatch, db, project,
):
    """The thread from payload → `_run_and_record` → `_record_outcome`, pinned
    at the one join a unit test can see without importing the orchestrator."""
    bind_db(monkeypatch, db, (agent_dispatch,))
    seen: list[tuple] = []

    async def _fake_run(
        agent, message, task_id, organization_id, member="", run_id="",
    ) -> None:
        seen.append((agent, task_id, organization_id))

    monkeypatch.setattr(agent_dispatch, "_run_and_record", _fake_run)
    run(_dispatch(
        _assigned(project.task.id, ["agent:a", "agent:b"]),
    ))
    assert seen == [
        ("a", str(project.task.id), DEFAULT_ORGANIZATION),
        ("b", str(project.task.id), DEFAULT_ORGANIZATION),
    ]


# ── The run itself: the payload, the reply, the failure, the wait ───────────
#
# From 2026-08-06 until 2026-10-04 the sink handed `run_agent` a STRING, and
# every dispatched run failed with `'str' object has no attribute 'keys'`.
# Every test above replaces `_run_and_record`, so none of them could see it.
# These tests run the REAL `_run_and_record` against a stand-in executor
# module. `test_projects_agent_dispatch_run.py` runs the real executor on a
# real Postgres.


def _executor(monkeypatch, run_agent) -> None:
    """Stand in for `orchestrator.executor`, so this suite imports no runtime."""
    monkeypatch.setitem(
        sys.modules, "orchestrator.executor", SimpleNamespace(run_agent=run_agent),
    )


class _Log:
    def __init__(self) -> None:
        self.warnings: list[tuple[str, dict]] = []

    def warning(self, event: str, **fields) -> None:
        self.warnings.append((event, fields))


def test_the_run_is_handed_a_dict_payload_and_the_tenant_as_a_keyword(
    monkeypatch, db, project,
):
    bind_db(monkeypatch, db, (agent_dispatch,))
    calls: list[tuple] = []

    async def run_agent(agent, payload, **kwargs):
        calls.append((agent, payload, kwargs))
        return {"answer": "done", "result": "done"}

    _executor(monkeypatch, run_agent)
    run(_dispatch(_assigned(project.task.id, ["agent:researcher"])))
    [(agent, payload, kwargs)] = calls
    assert agent == "researcher"
    assert isinstance(payload, dict), f"run_agent was handed {type(payload).__name__}"
    assert "Ship the thing" in payload["message"]
    assert payload["source"] == agent_dispatch.RUN_SOURCE
    # The tenant is a keyword. The payload is agent-visible (R5, R11). The
    # run is never solo: its reply goes on the task timeline (WS-63 PZ-2,
    # personalization.md §5.1).
    # H-240: the run acts for the member the event names.
    assert kwargs == {
        "organization_id": DEFAULT_ORGANIZATION, "session_user": ASSIGNER,
        "solo_room": False,
    }
    assert "organization_id" not in payload


# ── H-240: the run acts for the member who assigned the task ────────────────


def _record_runs(monkeypatch) -> list[tuple]:
    calls: list[tuple] = []

    async def run_agent(agent, payload, **kwargs):
        calls.append((agent, payload, kwargs))
        return {"result": "done"}

    _executor(monkeypatch, run_agent)
    return calls


def test_the_events_member_is_the_runs_session_user(monkeypatch, db, project):
    """H-240. The member the gateway's emitter wrote goes to ``run_agent`` as
    ``session_user``, the keyword no body can set, and as the run's own
    ``user_email``, which binds the acting user of the gateway-calling tools
    (``executor._bind_run_identity``).

    Mutation (R7): drop ``session_user=`` from ``_run_and_record``, or drop the
    member from ``run_payload``, and this fails."""
    bind_db(monkeypatch, db, (agent_dispatch,))
    calls = _record_runs(monkeypatch)

    payload = _assigned(project.task.id, ["agent:researcher"])
    payload[agent_dispatch.MEMBER_KEY] = "priya@fracktal.in"
    run(_dispatch(payload))
    [(_agent, sent, kwargs)] = calls
    assert kwargs["session_user"] == "priya@fracktal.in"
    assert sent["user_email"] == "priya@fracktal.in"
    assert set(sent) == {"message", "mode", "source", "user_email"}


@pytest.mark.parametrize("named", [None, "", "agent:researcher", "nobody", " "])
def test_a_member_that_is_not_an_address_starts_no_run(
    monkeypatch, db, project, named,
):
    """H-240. Only a plain address names a member. An agent key never
    becomes the run's member, so a run cannot act as an agent. H-444 gap 1:
    an event that names nobody starts no run. The member reads one
    ``capped`` row. The R8 fence is `test_projects_agent_dispatch_cap_r8.py`."""
    bind_db(monkeypatch, db, (agent_dispatch,))
    calls = _record_runs(monkeypatch)
    payload = _assigned(project.task.id, ["agent:researcher"], member=named)
    run(_dispatch(payload))
    assert calls == []
    rows = db.activities("agent_run")
    assert [(r["body"], r["meta"]["state"], r["meta"]["reason"]) for r in rows] == [
        (agent_dispatch.NO_MEMBER_BODY, "capped", "no_member"),
    ]


def test_an_agent_with_a_live_run_on_the_task_gets_no_second_run(
    monkeypatch, db, project,
):
    """H-240. The run acts as its member, so it can assign the task again.
    An agent that puts itself back on its own task must not start a copy of
    itself. The second event writes no row and starts no run, and a later
    event after the first run ends starts one again.

    Mutation (R7): remove the ``_LIVE`` check in ``on_event``, and the second
    event starts a second run."""
    bind_db(monkeypatch, db, (agent_dispatch,))
    release = asyncio.Event()
    calls: list[str] = []

    async def run_agent(agent, payload, **kwargs):
        calls.append(agent)
        await release.wait()
        return {"result": "done"}

    _executor(monkeypatch, run_agent)
    event = _assigned(project.task.id, ["agent:researcher"])

    async def go() -> None:
        await agent_dispatch.on_event("projects", "pm.task.assigned", event)
        await asyncio.sleep(0)
        await agent_dispatch.on_event("projects", "pm.task.assigned", event)
        release.set()
        await agent_dispatch.wait_for_runs()
        assert not agent_dispatch._LIVE, "a finished run kept its pair"
        await _dispatch(event)

    run(go())
    assert calls == ["researcher", "researcher"]
    states = [a["meta"]["state"] for a in db.activities("agent_run")]
    assert states == ["started", "finished", "started", "finished"], states


def test_a_dispatch_that_fails_before_its_run_gives_its_pair_back(
    monkeypatch, db, project,
):
    """H-240. The sink holds the pair before it writes the "started" row. A
    write or a commit that fails must give the pair back, or the agent could
    never run on that task again until a restart.

    Mutation (R7): remove the ``except`` that empties ``held``, and this
    fails."""
    bind_db(monkeypatch, db, (agent_dispatch,))

    async def broken(*_a, **_k):
        raise RuntimeError("the write failed")

    monkeypatch.setattr(agent_dispatch, "record_activity", broken)
    with pytest.raises(RuntimeError):
        run(agent_dispatch.on_event(
            "projects", "pm.task.assigned",
            _assigned(project.task.id, ["agent:researcher"]),
        ))
    assert not agent_dispatch._LIVE


_REPO = Path(__file__).resolve().parents[2]


def _calls_to(name: str):
    """Each call of *name* outside the tests: ``(path, call node, module)``."""
    for root in ("apps", "packages"):
        for path in (_REPO / root).rglob("*.py"):
            if "tests" in path.parts or ".venv" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            if name not in source:
                continue
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                called = f.id if isinstance(f, ast.Name) else getattr(f, "attr", "")
                rel = path.relative_to(_REPO).as_posix()
                if called == name:
                    yield rel, node, tree
                elif called == "add_task" and node.args and getattr(
                    node.args[0], "id", "",
                ) == name:
                    # `background_tasks.add_task(emit_event, SOURCE, ...)`.
                    yield rel, ast.Call(func=node.args[0], args=node.args[1:], keywords=[]), tree


def _source_value(node, tree) -> str | None:
    """The literal first argument of a call, through a module constant."""
    if not node.args:
        return None
    arg = node.args[0]
    if isinstance(arg, ast.Constant):
        return str(arg.value)
    if isinstance(arg, ast.Name):
        for stmt in tree.body:
            targets = (stmt.targets if isinstance(stmt, ast.Assign)
                       else [stmt.target] if isinstance(stmt, ast.AnnAssign) else [])
            if any(getattr(t, "id", "") == arg.id for t in targets) and isinstance(
                stmt.value, ast.Constant,
            ):
                return str(stmt.value.value)
    return None


def test_only_the_projects_emitter_can_publish_a_projects_event():
    """H-240. The sink trusts the member on ``pm.task.assigned`` because only
    the gateway's own emitter (``core.emit``) writes a ``projects`` event, and
    it reads the member from the verified session. So every other publisher
    must name a source that is a literal and is not ``projects``. The
    ingestion consumer reads only its fixed streams, and none is
    ``projects``.

    Mutation (R7): make a webhook call ``emit_event`` with ``"projects"``, or
    with a source it reads from its request, or add a ``projects`` stream to
    ``STREAM_SOURCES``, and this fails."""
    from ingestion.consumer import STREAM_SOURCES

    own = "apps/services/gateway/gateway/routes/projects/core.py"
    consumer = "apps/services/ingestion/ingestion/consumer.py"
    seen: dict[str, list[str | None]] = {}
    for path, node, tree in _calls_to("emit_event"):
        seen.setdefault(path, []).append(_source_value(node, tree))
    assert seen.get(own) == ["projects"], seen.get(own)
    assert "projects" not in STREAM_SOURCES.values(), STREAM_SOURCES
    others = {p: s for p, s in seen.items() if p not in (own, consumer)}
    assert others, "the scan found no other publisher, so it reads nothing"
    for path, sources in others.items():
        for source in sources:
            assert source is not None, f"{path}: a source that is not a literal"
            assert source != "projects", f"{path} publishes a projects event"


@pytest.mark.parametrize("result, shown", [
    ({"answer": "A", "result": "R"}, "R"),
    ({"answer": "A"}, "A"),
    ({"result": {"content": "C"}}, "C"),
    ({"answer": "", "result": ""}, "Finished with no reply."),
    (None, "Finished with no reply."),
])
def test_the_timeline_shows_the_reply_and_never_the_result_dict(
    monkeypatch, db, project, result, shown,
):
    bind_db(monkeypatch, db, (agent_dispatch,))

    async def run_agent(agent, payload, **kwargs):
        return result

    _executor(monkeypatch, run_agent)
    run(_dispatch(_assigned(project.task.id, ["agent:researcher"])))
    last = db.activities("agent_run")[-1]
    assert last["meta"]["state"] == "finished"
    assert last["body"] == shown


def test_a_long_reply_is_cut_at_the_limit(monkeypatch, db, project):
    bind_db(monkeypatch, db, (agent_dispatch,))

    async def run_agent(agent, payload, **kwargs):
        return {"result": "x" * (agent_dispatch.REPLY_LIMIT + 50)}

    _executor(monkeypatch, run_agent)
    run(_dispatch(_assigned(project.task.id, ["agent:researcher"])))
    assert len(db.activities("agent_run")[-1]["body"]) == agent_dispatch.REPLY_LIMIT


@pytest.mark.parametrize("error, detail", [
    (RuntimeError("SELECT * FROM pm_tasks failed at http://127.0.0.1:4000/v1"),
     "SELECT * FROM pm_tasks failed at http://127.0.0.1:4000/v1"),
    # An exception with no message still says what failed, in the log.
    (RuntimeError(), "RuntimeError"),
])
def test_a_failed_run_closes_the_handoff_and_logs_a_warning(
    monkeypatch, db, project, error, detail,
):
    """The 'keys' failure was a timeline row on a task nobody opened, and no
    log line. A failure now writes both. The member reads the exception's type
    and a fixed sentence. The text, which can carry SQL or an internal URL,
    goes to the WARNING log only."""
    bind_db(monkeypatch, db, (agent_dispatch,))
    log = _Log()
    monkeypatch.setattr(agent_dispatch, "_log", log)

    async def run_agent(agent, payload, **kwargs):
        raise error

    _executor(monkeypatch, run_agent)
    run(_dispatch(_assigned(project.task.id, ["agent:researcher"])))
    last = db.activities("agent_run")[-1]
    assert last["meta"]["state"] == "failed"
    assert last["body"] == (
        f"Agent run failed (RuntimeError). {agent_dispatch.FAILED_HINT}"
    )
    assert "SELECT" not in last["body"] and "127.0.0.1" not in last["body"]
    [(event, fields)] = log.warnings
    assert event == "projects.agent_dispatch_failed"
    assert fields["error"] == detail and fields["task_id"] == str(project.task.id)


def test_a_run_with_no_credits_says_so_on_the_task(monkeypatch, db, project):
    """Task 7139, Aroh only. "Agent run failed" told nobody what to do."""
    from acb_common import brand
    from acb_llm.routed import OUT_OF_CREDITS, RoutedRefusal

    monkeypatch.setattr(brand, "current_brand", lambda: brand.BRANDS["aroh"])
    bind_db(monkeypatch, db, (agent_dispatch,))

    async def run_agent(agent, payload, **kwargs):
        raise RuntimeError("the run failed") from RoutedRefusal(402, "insufficient_credits")

    _executor(monkeypatch, run_agent)
    run(_dispatch(_assigned(project.task.id, ["agent:researcher"])))
    assert db.activities("agent_run")[-1]["body"] == (
        f"The run stopped. {OUT_OF_CREDITS} Then assign the task again.")


def test_the_sink_returns_while_the_run_is_still_running(monkeypatch, db, project):
    """`PUT /tasks/{id}/assignees` awaits this sink. A sink that awaited the
    run held the member's request open for the whole run."""
    bind_db(monkeypatch, db, (agent_dispatch,))
    release = asyncio.Event()

    async def run_agent(agent, payload, **kwargs):
        await release.wait()
        return {"result": "done"}

    _executor(monkeypatch, run_agent)

    async def go() -> list[str]:
        await asyncio.wait_for(
            agent_dispatch.on_event(
                "projects", "pm.task.assigned",
                _assigned(project.task.id, ["agent:researcher"]),
            ),
            timeout=5,
        )
        before = [a["meta"]["state"] for a in db.activities("agent_run")]
        assert agent_dispatch._RUNS, "the sink started no run"
        release.set()
        await agent_dispatch.wait_for_runs()
        return before

    assert run(go()) == ["started"]
    assert [a["meta"]["state"] for a in db.activities("agent_run")] == [
        "started", "finished",
    ]
    assert not agent_dispatch._RUNS, "a finished run stayed in the set"
    # H-444 gap 1: the ledger row of the run closes by its run id.
    [ledger] = db.rows("pm_agent_dispatch_runs")
    started = db.activities("agent_run")[0]["meta"]
    assert ledger["run_id"] == started["run_id"]
    assert (ledger["member"], ledger["close_state"]) == (ASSIGNER, "finished")


# ── Dark by default: `PROJECTS_AGENT_DISPATCH` ──────────────────────────────
#
# A dispatched run spends the org's AI credits, and §9.12.10 keeps "Assign to
# AI" parked. OFF: no run, nothing spent, one row a member reads.


class _InfoLog(_Log):
    def __init__(self) -> None:
        super().__init__()
        self.infos: list[tuple[str, dict]] = []

    def info(self, event: str, **fields) -> None:
        self.infos.append((event, fields))


def test_the_flag_is_off_when_unset(monkeypatch):
    monkeypatch.delenv(agent_dispatch.DISPATCH_FLAG, raising=False)
    assert agent_dispatch.dispatch_enabled() is False


@pytest.mark.parametrize("raw, on", [
    ("1", True), ("on", True), (" TRUE ", True), ("yes", True),
    ("0", False), ("off", False), ("", False), ("maybe", False),
])
def test_only_the_usual_spellings_turn_the_flag_on(monkeypatch, raw, on):
    monkeypatch.setenv(agent_dispatch.DISPATCH_FLAG, raw)
    assert agent_dispatch.dispatch_enabled() is on


@pytest.mark.parametrize("raw", [None, "0", "maybe"])
def test_off_starts_no_run_and_tells_the_member_once(monkeypatch, db, project, raw):
    """The REAL sink with the flag OFF: no `run_agent` call, no "started" row,
    one row the member reads, and an INFO line. Two agents, still one row."""
    if raw is None:
        monkeypatch.delenv(agent_dispatch.DISPATCH_FLAG, raising=False)
    else:
        monkeypatch.setenv(agent_dispatch.DISPATCH_FLAG, raw)
    bind_db(monkeypatch, db, (agent_dispatch,))
    log = _InfoLog()
    monkeypatch.setattr(agent_dispatch, "_log", log)
    calls: list = []

    async def run_agent(*args, **kwargs):
        calls.append((args, kwargs))
        return {"result": "spent"}

    _executor(monkeypatch, run_agent)
    run(_dispatch(_assigned(project.task.id, ["agent:a", "agent:b"])))
    assert calls == [], "a run started with the flag OFF"
    rows = db.activities("agent_run")
    assert [(r["body"], r["meta"]["state"]) for r in rows] == [
        (agent_dispatch.DISABLED_BODY, "disabled"),
    ]
    assert rows[0]["meta"]["agents"] == ["a", "b"]
    assert [e for e, _ in log.infos] == ["projects.agent_dispatch_disabled"]
    assert log.warnings == []


def test_off_in_a_paused_project_stays_silent(monkeypatch, db, project):
    """The run-state guard comes first, as it did: a paused project gets no
    row at all, ON or OFF."""
    monkeypatch.delenv(agent_dispatch.DISPATCH_FLAG, raising=False)
    bind_db(monkeypatch, db, (agent_dispatch,))

    async def paused(*_a, **_k):
        return False

    monkeypatch.setattr(agent_dispatch, "is_runnable_with_ancestors", paused)
    run(_dispatch(_assigned(project.task.id, ["agent:a"])))
    assert db.activities("agent_run") == []


# ── A restart during a run ──────────────────────────────────────────────────


def test_a_cancelled_run_closes_its_row_and_stays_cancelled(monkeypatch, db, project):
    """A restart cancels the run. CancelledError is not an Exception, so
    without its own clause the "started" row stayed open for ever. The run
    writes "interrupted by a restart", and the task still ends cancelled."""
    bind_db(monkeypatch, db, (agent_dispatch,))
    entered = asyncio.Event()

    async def run_agent(agent, payload, **kwargs):
        entered.set()
        await asyncio.Event().wait()  # a run that never ends by itself

    _executor(monkeypatch, run_agent)

    async def go() -> bool:
        await agent_dispatch.on_event(
            "projects", "pm.task.assigned",
            _assigned(project.task.id, ["agent:researcher"]),
        )
        [task] = list(agent_dispatch._RUNS)
        await asyncio.wait_for(entered.wait(), timeout=5)
        await asyncio.wait_for(agent_dispatch.stop_runs(), timeout=10)
        return task.cancelled()

    assert run(go()) is True, "the cancellation was swallowed"
    rows = [(a["meta"]["state"], a["body"]) for a in db.activities("agent_run")]
    assert rows[-1] == (
        "failed", f"Agent run failed: {agent_dispatch.INTERRUPTED_DETAIL}",
    ), rows
    assert not agent_dispatch._RUNS


def test_the_gateway_stops_the_runs_on_shutdown():
    """The lifespan's shutdown half calls `stop_runs`, before the audit drain."""
    from pathlib import Path

    main = Path(agent_dispatch.__file__).resolve().parents[2] / "main.py"
    src = main.read_text(encoding="utf-8")
    assert "agent_dispatch import stop_runs" in src
    assert src.index("await stop_runs()") < src.index("await drain_audit()")


async def _noop() -> None:
    return None
