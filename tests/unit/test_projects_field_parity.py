"""F2 — every request FIELD of a mapped Projects route has a tool or a reason.

Spec: ``project-docs/specs/projects_agent_parity.md`` §6.3 (WS-46 P4, D91).

D-PM-37 (``test_projects_chat_coverage.py``) holds each ROUTE to a decision.
This file holds each FIELD of a mapped route's request to one. The fields are
read from the real router, through FastAPI's own ``route.dependant``: the
body model's fields, the query parameters of the route and its dependencies,
and the headers the route itself declares. A hand list would drift, and that
drift is what a recurring task without its rule looked like (§4).

1. Each field is in exactly one of ``manifest.SENDS``, ``FIELD_EXEMPT`` and
   ``FIELD_PLANNED``. A new field fails, and the message names the route and
   the field.
2. No table names a field the router does not serve.
3. Each ``SENDS`` witness names a real argument of an exported tool that may
   reach the route, and the claim is TRUE ON THE WIRE: the tool is called
   through the fake gateway, the card is approved, and the request it sends
   to that route carries the field.
4. Each ``FIELD_PLANNED`` gap is a row of the spec's gap table, and its slice
   is a slice of §12 that is not yet built. A slice that ships removes its
   rows, so the list only goes down.

No database and no gateway process: the router imports, and the client is
patched at httpx.
"""

from __future__ import annotations

import inspect
import json
import re
from typing import Any

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

import skill_projects
from skill_projects import manifest as m

from tests.unit import test_projects_agent_writes as tw
from tests.unit._projects_agent_fakes import (
    REPO_ROOT,
    FakeResponse,
    approve,
    fake_gateway,
    form_stub,
    open_agent_chat,
)

Route = tuple[str, str]
SPEC = REPO_ROOT / "project-docs" / "specs" / "projects_agent_parity.md"
TABLES = ("SENDS", "FIELD_EXEMPT", "FIELD_PLANNED")


# ── The fields, as FastAPI reports them ─────────────────────────────────────


def _query_params(dependant: Any) -> list[Any]:
    out = list(dependant.query_params)
    for sub in dependant.dependencies:
        out.extend(_query_params(sub))
    return out


def _dependency_headers(dependant: Any) -> list[str]:
    out: list[str] = []
    for sub in dependant.dependencies:
        out.extend(h.alias for h in sub.header_params)
        out.extend(_dependency_headers(sub))
    return out


def _body_fields(dependant: Any) -> list[str]:
    from pydantic import BaseModel

    out: list[str] = []
    for param in dependant.body_params:
        model = param.field_info.annotation
        if isinstance(model, type) and issubclass(model, BaseModel):
            out.extend(f.alias or name for name, f in model.model_fields.items())
        else:
            # A dict body with no model is one field: the parameter itself.
            out.append(param.alias)
    return out


def _mapped_routes() -> list[tuple[Route, Any]]:
    """Each router route the manifest gives class A, B or C, with its dependant."""
    from gateway.routes.projects import router

    rows = {(r.method, r.path): r for r in m.MANIFEST}
    out: list[tuple[Route, Any]] = []
    for route in router.routes:
        for method in sorted(getattr(route, "methods", None) or ()):
            if method in ("HEAD", "OPTIONS"):
                continue
            row = rows.get((method, route.path))
            # A route with no row is F1's failure. A class X route has no tool.
            if row is None or row.cls == "X":
                continue
            out.append(((method, route.path), route.dependant))
    return out


def route_fields() -> dict[Route, dict[str, str]]:
    """``{(method, path): {wire name: "query" | "header" | "body"}}``."""
    out: dict[Route, dict[str, str]] = {}
    for key, dependant in _mapped_routes():
        fields: dict[str, str] = {}
        for q in _query_params(dependant):
            fields[q.alias] = "query"
        for h in dependant.header_params:
            fields[h.alias] = "header"
        for name in _body_fields(dependant):
            fields[name] = "body"
        out[key] = fields
    return out


def _recorded(table: str) -> dict[Route, dict[str, str]]:
    return getattr(m, table)


def unrecorded(fields: dict[Route, dict[str, str]]) -> list[str]:
    """Each field that is in no table, as ``METHOD path · field``."""
    missing: list[str] = []
    for key, names in sorted(fields.items()):
        for name in sorted(names):
            if not any(name in _recorded(t).get(key, {}) for t in TABLES):
                missing.append(f"{key[0]} {key[1]} · {name}")
    return missing


# ── 1 and 2. Each field in exactly one table, and no stale row ──────────────


def test_every_field_is_sent_exempt_or_planned() -> None:
    missing = unrecorded(route_fields())
    assert not missing, (
        "These Projects request fields have no decision. Add each one to "
        "apps/skills/skill-projects/skill_projects/manifest.py: SENDS with the "
        "tool argument that sets it, FIELD_EXEMPT with a reason, or "
        "FIELD_PLANNED with its gap id:\n  " + "\n  ".join(missing)
    )


def test_a_new_field_fails_by_name() -> None:
    """The fence names the route and the field, so the author knows what to add."""
    fields = route_fields()
    fields[("POST", "/projects/tasks")] = {
        **fields[("POST", "/projects/tasks")],
        "zz_new_field": "body",
    }
    assert unrecorded(fields) == ["POST /projects/tasks · zz_new_field"]


def test_no_field_is_in_two_tables() -> None:
    both: list[str] = []
    keys = {k for t in TABLES for k in _recorded(t)}
    for key in sorted(keys):
        seen: dict[str, list[str]] = {}
        for t in TABLES:
            for name in _recorded(t).get(key, {}):
                seen.setdefault(name, []).append(t)
        both.extend(f"{key[0]} {key[1]} · {n} in {ts}" for n, ts in seen.items() if len(ts) > 1)
    assert not both, "a field has one decision, not two:\n  " + "\n  ".join(both)


def test_no_table_names_a_field_the_router_does_not_serve() -> None:
    fields = route_fields()
    stale: list[str] = []
    for t in TABLES:
        for key, names in _recorded(t).items():
            served = fields.get(key)
            if served is None:
                stale.append(f"{t}: {key[0]} {key[1]} is not a mapped route")
                continue
            stale.extend(f"{t}: {key[0]} {key[1]} · {n}" for n in names if n not in served)
    assert not stale, "these rows name fields the router does not take:\n  " + "\n  ".join(stale)


def test_a_dependency_adds_no_header_but_identity() -> None:
    """A dependency's headers are the auth seam. The client sets them from
    the run binding (R11), and a tool argument never does. A new one fails."""
    other = sorted(
        {
            f"{key[0]} {key[1]} · {h}"
            for key, dependant in _mapped_routes()
            for h in _dependency_headers(dependant)
            if h.lower() not in m.IDENTITY_HEADERS
        }
    )
    assert not other, f"a dependency declares a header that is not identity: {other}"


def test_every_exemption_carries_a_reason() -> None:
    for key, names in m.FIELD_EXEMPT.items():
        for name, reason in names.items():
            assert len(reason.strip()) >= 20, f"{key} · {name} has no real reason: {reason!r}"


# ── 3. Each SENDS witness is real ───────────────────────────────────────────


def _witnesses() -> list[tuple[Route, str, str, str]]:
    """``(route, field, tool, argument)`` for each SENDS witness. ``argument`` is
    empty when the tool sets the field by itself. A value may hold several
    witnesses (WS-46 P13), and ``argument`` may name one key of a JSON row
    argument, as ``tasks.due``."""
    out = []
    for key, names in sorted(m.SENDS.items()):
        for name, value in sorted(names.items()):
            for witness in m.witnesses(value):
                tool, _, arg = witness.partition(".")
                out.append((key, name, tool, arg))
    return out


#: WS-39 EM-5: the routes that only the WIDE tool reaches. An org on
#: ``PROJECTS_PLAN_VIEW_ORGS`` holds that tool under the same name
#: (``milestones.for_this_org``). The exported tool is the one of before.
WIDE_TOOL_ROUTES: frozenset[Route] = frozenset({("POST", "/projects/plan/apply")})


def _tool(key: Route, name: str) -> Any:
    """The tool *name* as the chat holds it when it reaches the route *key*."""
    if key in WIDE_TOOL_ROUTES:
        from skill_projects import milestones

        return getattr(milestones, name)
    return getattr(skill_projects, name)


def _row_arguments() -> dict[tuple[str, str], tuple[str, ...]]:
    """The tools that take rows, each with its row argument and its row keys.

    This is the F2 row exception, and it is a list on purpose. ``create_tasks``
    (WS-46 P13) takes ``ROW_KEYS``. ``create_tags`` and ``create_types``
    (H-273) take the keys of their ``forms.VOCAB_KINDS`` entry. A new tool with
    rows must be added here by hand, and ``test_the_row_exception_is_exactly...``
    holds the list.
    """
    from skill_projects import forms

    out: dict[tuple[str, str], tuple[str, ...]] = {("create_tasks", "tasks"): forms.ROW_KEYS}
    for spec in forms.VOCAB_KINDS.values():
        out[(spec.tool, spec.arg)] = spec.keys
    return out


def test_the_row_exception_is_exactly_the_three_batch_tools() -> None:
    """Mutation: give a fourth tool rows, or drop one -> this test fails."""
    assert set(_row_arguments()) == {
        ("create_tasks", "tasks"),
        ("create_tags", "tags"),
        ("create_types", "types"),
    }


def test_every_row_key_of_a_vocabulary_batch_is_a_witness() -> None:
    """Each row key is sent on the wire, so F2 checks it. Mutation: a row key
    that no SENDS witness names -> this test fails."""
    named = {(t, a) for _k, _n, t, a in _witnesses()}
    for (tool, param), keys in _row_arguments().items():
        if tool == "create_tasks":
            continue  # held by test_projects_create_tasks.py
        for key in keys:
            assert (tool, f"{param}.{key}") in named, f"{tool}.{param}.{key} has no witness"


def test_every_witness_is_an_argument_of_a_tool_that_reaches_the_route() -> None:
    rows = {(r.method, r.path): r for r in m.MANIFEST}
    row_args = _row_arguments()
    for key, name, tool, arg in _witnesses():
        assert tool in skill_projects.__all__, f"{key} · {name}: {tool} is not an exported tool"
        if arg:
            param, _, row_key = arg.partition(".")
            params = inspect.signature(_tool(key, tool)).parameters
            assert param in params, f"{key} · {name}: {tool} has no argument {param!r}"
            if row_key:
                # Only the tools of the row exception take rows.
                assert (tool, param) in row_args, f"{key} · {name}: {arg}"
                assert row_key in row_args[(tool, param)], (
                    f"{key} · {name}: no row key {row_key!r}"
                )
        assert m.reaches(tool, rows[key].tool), (
            f"{key} · {name}: {tool} may not reach a route the manifest gives {rows[key].tool}"
        )


# The call for each witness. `_BASE` is the smallest call that reaches the
# tool's routes. A witness with an argument adds `_SAMPLE[argument]`, unless
# `_CALL` gives the whole call for that route and field.
UUID, OTHER = tw.UUID, tw.OTHER
_BASE: dict[str, dict[str, Any]] = {
    # WS-57 TR-3: a URL on the task.
    "add_task_ref": {"task_id": UUID, "url": "https://github.com/acme/widgets/pull/12"},
    "analytics_finished": {},
    "get_plan": {"root_task_id": UUID},
    "analytics_load": {},
    "analytics_outlook": {},
    "analytics_stuck": {},
    "analytics_throughput": {},
    # WS-46 P6: `LIVE` is not archived, and `UUID` is not done.
    "archive_task": {"task_id": tw.LIVE},
    "assign": {"task_id": UUID, "assignees": "priya@x.io"},
    "bulk_update": {"task_ids": f"{UUID},{OTHER}", "status": "done"},
    "calendar": {"start": "2026-09-22", "end": "2026-09-29"},
    "capture_intake": {"title": "Vendor called"},
    # WS-64 OP-6c: the file is in the fake upload (tw.UPLOAD).
    "attach_to_task": {"task_id": UUID, "file_name": "brief.pdf"},
    # WS-64 OP-6b: one grant, for the whole organization.
    "grant_access": {"project_id": UUID},
    # WS-ALN ALN-4: a pin is of one project. The page id is the witness.
    "project_authorities": {"project_id": UUID},
    "pin_authority": {"project_id": UUID},
    # WS-39 LP-1a: the updates of one project. The page and the cursor are the
    # witnesses of the read. The post sends the health and the text.
    "list_project_updates": {"project_id": UUID},
    # WS-39 LOG-1: the page and the cursor are the witnesses of the read.
    "project_history": {"project_id": UUID},
    # WS-39 LOG-6: each filter is a witness of the read.
    "find_deleted_work": {},
    "post_project_update": {"project_id": UUID, "health": "at_risk",
                            "body": "The vendor slipped a week."},
    # WS-39 SP-5a: the cycles. The date, the name and the goal are the witnesses of a plan.
    "create_cycle": {"project_id": UUID, "name": "Sprint 8", "starts_on": "2026-11-30",
                     "ends_on": "2026-12-11"},
    "plan_cycle": {"cycle_id": tw.PLANNED_CYCLE},
    "start_cycle": {"cycle_id": tw.PLANNED_CYCLE},
    "close_cycle": {"cycle_id": tw.ACTIVE_CYCLE},
    # WS-ALN ALN-2a: a decision of the member. The answer key is the witness.
    "answer_decision": {"decision_id": tw.DECISION_ID},
    # WS-AP AP-10a: a person ask on the task of the write fence. The addressee
    # and the question are the witnesses of their own fields.
    "ask_person": {"task_id": tw.LIVE, "addressee": "priya@x.io",
                   "question": "Is the drawing final?"},
    # The withdraw with no ask_id reads the asks of the task first.
    "withdraw_ask": {"task_id": tw.LIVE},
    # WS-64 OP-6d: the report is the one of the write fence.
    "add_report_recipient": {"report_id": UUID},
    "set_report_schedule": {"report_id": UUID},
    "comment": {"task_id": UUID, "body": "Waiting on legal."},
    "complete": {"task_id": UUID},
    "convert_folder_to_project": {"project_id": tw.FOLDER},
    "create_field": {"project_id": UUID, "name": "Region", "field_type": "select", "options": "EU"},
    "create_personal_task": {"title": "Renew the domain"},
    "create_project": {"name": "Q4 launch"},
    "create_status": {"project_id": UUID, "name": "Blocked"},
    "create_tag": {"project_id": UUID, "name": "q4"},
    "create_task": {"project_id": UUID, "title": "Call the vendor"},
    # WS-46 P13: one row. A witness of a row key replaces the row.
    "create_tasks": {"project_id": UUID, "tasks": '[{"title": "Call the vendor"}]'},
    # H-273: one row. A witness of a row key replaces the row.
    "create_tags": {"project_id": UUID, "tags": '[{"name": "q4"}]'},
    "create_type": {"project_id": UUID, "name": "Chore"},
    "create_types": {"project_id": UUID, "types": '[{"name": "Chore"}]'},
    "defer": {"task_id": UUID, "until": "2026-10-06"},
    "delete_status": {"project_id": UUID, "status": "to do", "move_to": "done"},
    "edit_comment": {"task_id": UUID, "comment_id": tw.LINK, "body": "Waiting on finance."},
    "export_tasks": {},
    "find_conflicts": {},
    "find_tasks": {"query": "extruder"},
    # WS-SF SF-2: a text search. The task_id witness is a call of its own (_CALL).
    "find_similar_tasks": {"text": "Pump leaks at plant 7"},
    # WS-SF SF-5b: the verdict read of one item, and the card of its verdict.
    "triage_verdict": {"task_id": UUID},
    "check_known_bug": {"task_id": UUID},
    # WS-AGA AGA-11: the agents at work, and the runs of one agent.
    "agents_list": {},
    "agent_recent_runs": {"agent_key": "external:mcp:abc"},
    "fit_for_task": {"title": "Weld the frame"},
    "intake_queue": {},
    "link_tasks": {"task_id": UUID, "other_task_id": OTHER},
    "list_tasks": {},
    "mark_notifications_read": {"ids": OTHER},
    "merge_tags": {"project_id": UUID, "tag": "urgent", "into": "p0"},
    "merge_tasks": {"target_task_id": UUID, "source_task_ids": OTHER},
    "move_project": {"project_id": UUID, "parent_project_id": tw.SALES},
    "move_task": {"task_ids": UUID, "destination_project_id": OTHER},
    "my_work": {},
    # WS-46 P7 (G17)
    "my_areas": {},
    "notifications": {},
    "people_for": {"query": "pri"},
    "propose_plan": {"name": "Q4 launch", "tasks": tw.PLAN_TASKS},
    "rebalance": {},
    "render_report": {"template": "team pulse"},
    "render_timeline": {"task_id": UUID},
    # WS-64 OP-6a: the area is in the fake gateway's list (tw.AREAS)
    "rename_area": {"area": "Home", "new_name": "House"},
    "report_save": {"name": "Weekly", "sections": "finished"},
    "save_view": {"project_id": UUID, "name": "Mine"},
    "set_my_overlay": {"task_id": UUID, "disposition": "someday"},
    "set_recurrence": {"task_id": UUID, "freq": "daily"},
    "set_status_set": {"project_id": UUID, "mode": "own"},
    "task_detail": {"task_id": UUID},
    "team_capacity": {},
    "triage_intake": {"task_id": UUID, "action": "accept"},
    "update_field": {"project_id": UUID, "field": "customer", "name": "Client"},
    "update_project": {"project_id": UUID, "name": "Ops v2"},
    "update_status": {"project_id": UUID, "status": "to do", "name": "Backlog"},
    "update_tag": {"project_id": UUID, "tag": "urgent", "name": "p1"},
    "update_task": {"task_id": UUID, "title": "Fix the extruder now"},
    "update_type": {"project_id": UUID, "type_name": "bug", "name": "Defect"},
    # WS-66 RM-3: the member's reminders. The fake saves the zone UTC.
    "list_reminders": {},
    # WS-55 EA-18d: the member answers an agent question (the fake holds one open run).
    "answer_agent_question": {"run_id": UUID, "answer": "Use the staging box"},
    # FORGE-W4: the member starts an agent on a task that no agent holds.
    "start_agent": {"instruction": "Find the cause", "task": tw.FREE_TASK_ID},
    "agent_places": {},
    "agent_sessions": {},
    # FORGE-10b: the agents that stopped, and the card that starts them again.
    "stopped_agents": {},
    "restart_agents": {},
    # FORGE-4c-2: the one agent of a silent machine (the fake holds one).
    "restart_silent_agent": {"run_id": tw.SILENT_RUN_ID},
    # SW-121c: the member names one admin of the fake org, with an end date.
    "add_answer_stand_in": {"stand_in": "Ravi", "until": "2099-12-31"},
    "set_reminder": {"title": "Call the bank", "at": "2099-10-31 09:00"},
    "update_reminder": {"reminder_id": tw.REMINDER, "title": "Fix the extruder today"},
    "resolve_reminder": {"reminder_id": tw.REMINDER},
    "reschedule_reminder": {"reminder_id": tw.REMINDER, "at": "2099-11-02 08:00"},
    # WS-39 TPL-1a: the fake org holds one template, `UUID`.
    "save_as_template": {"project_id": UUID, "name": "Office move"},
    "create_project_from_template": {"template_id": UUID, "parent_id": UUID},
    # SF-7a: the fake project `UUID` has no repository, so the tool links.
    "set_project_github_repo": {"project_id": UUID},
    # SW-43c: the fake run of `UUID` holds the member's live answer. A witness
    # names the argument that picks the route: `withdraw`, `option` or `answer`.
    "change_agent_answer": {"task_id": UUID},
    # SW-18c: the fake task `tw.REVIEWED` waits for review. A request for
    # changes sends each field: `decision`, `comment` and `If-Match`.
    "approve_agent_work": {"task_id": tw.REVIEWED, "decision": "request_changes",
                           "comment": "Add the tests"},
}
_SAMPLE: dict[str, Any] = {
    # SF-7a: a repository of the installation, as owner/name.
    "repository": "acme/widgets",
    # WS-SF SF-2: the text of a report, for `find_similar_tasks`.
    "text": "Pump leaks at plant 7",
    # FORGE-W4: the words that `start_agent` sends to the agent.
    "instruction": "Fix the extruder",
    # WS-55 EA-18d: the arguments of `agent_questions`.
    "scope": "everyone",
    "sort": "newest",
    "all_unread": True,
    # SW-43c: an option of the fake question (tw.QUESTION), and the withdraw.
    "option": "Not now",
    "withdraw": True,
    # WS-39 SP-5a: the witnesses of the cycle fields.
    "add_task_ids": UUID,
    "carry_over": "backlog",
    "ends_on": "2026-12-11",
    "goal": "Ship the nozzle",
    "starts_on": "2026-11-30",
    # WS-39 LP-1a: the cursor of the updates is the id of an update.
    "before": OTHER,
    "page_id": UUID,
    "include_removed": True,
    "answer_key": "yes",
    "subject": "org",
    "recipient": "priya@x.io",
    "enabled": True,
    "assignee": "priya@x.io",
    "assignees": "priya@x.io",
    "assignees_add": "Priya",
    "assignees_remove": "a@x.io",
    "category": "done",
    "color": "red",
    "context": "@home",
    "copy_from": OTHER,
    "day_of_month": 15,
    "description": "The full brief.",
    "destination_project_id": OTHER,
    "disposition": "someday",
    "due": "2026-10-09",
    "due_before": "2026-10-09",
    "emails": "a@x.io",
    "end": "2026-09-29",
    "energy": "high",
    "epic": "yes",
    "estimate_mins": 30,
    "field_type": "select",
    # WS-46 P6: a field and a type the fake project defines.
    "fields": '{"Customer": "SMB"}',
    "horizon_days": 21,
    "icon": "bug",
    "ids": OTHER,
    "important": "yes",
    "include_archived": True,
    "include_done": True,
    "include_subtasks": "yes",
    "include_subtree": False,
    "interval": 2,
    "into": "p0",
    "is_default": True,
    "is_epic": True,
    "lead": "Priya",
    "leveraged": "yes",
    "limit": 5,
    "link_type": "blocks",
    "make_default": True,
    "max_occurrences": 4,
    "move_to": "done",
    "name": "Renamed",
    "next_action": "Call Priya",
    "notes": "From the call.",
    "options": "EU, US",
    "org_wide": True,
    "overdue": True,
    "page": 2,
    "page_size": 10,
    "parent_project_id": tw.SALES,
    "parent_task_id": OTHER,
    "position": 2,
    "project_id": UUID,
    "query": "extruder",
    "reply_to": tw.LINK,
    "required": "yes",
    "skip_current_week": True,
    # WS-46 P9 (G10, G11): the one mail source, and its message id.
    "source": "email",
    "source_ref": "msg-123",
    "source_task_ids": OTHER,
    "start": "2026-10-01",
    "status": "in progress",
    "status_category": "todo",
    "tags": "urgent",
    "tags_add": "q4",
    "tags_remove": "urgent",
    "task_ids": UUID,
    "template": "team pulse",
    "title": "Weld the frame",
    "two_minute": "yes",
    "type": "bug",
    "unassigned": True,
    "unread_only": False,
    "until": "2099-12-31",
    "view_type": "board",
    "watching": True,
    "weekdays": "1,3",
    "weeks": 3,
    # 2026-10-14: the page of people in analytics_load (test_read_tool_paging.py).
    "offset": 20,
    # WS-46 P7: a space's settings, the member's overlay, a view and a place.
    "icon_slot": 3,
    "archive_after_months": 6,
    "close_after_months": 12,
    "timezone": "Asia/Kolkata",
    "untriaged": True,
    "block_start": "2026-10-07 14:00",
    "block_end": "2026-10-07 15:00",
    "flexible": "yes",
    # WS-64 OP-6c
    "file_name": "brief.pdf",
    "shown_fields": "status,tags",
    "hard_date": "yes",
    "actual_start": "2026-10-07 14:05",
    "actual_end": "2026-10-07 14:50",
    "deep_work": "yes",
    "waiting_on": "Priya",
    "waiting_since": "2026-10-05",
    "expected_by": "2026-10-09",
    # WS-MDC CC-2: today's focus.
    "todays_focus": "yes",
    "filters": '{"overdue": true}',
    "personal": '{"disposition": "someday", "context": "@home"}',
    # WS-66 RM-3: a reminder's time, kind, estimate, answer and list state.
    "at": "2099-11-01 10:00",
    "in_minutes": 60,
    "kind": "notice",
    "estimate_minutes": 30,
    "answer": "drop",
    "state": "done",
    # WS-39 TPL-1a: the day that a template's offsets count from.
    "start_date": "2026-12-01",
}
#: A row key's sample, where the argument of the same name takes another form.
_ROW_SAMPLE: dict[str, Any] = {"name": "Spike", "is_epic": "yes"}
#: The whole call, where the base call takes another branch of the tool.
_CALL: dict[tuple[str, str, str], dict[str, Any]] = {
    # WS-39 LOG-6: the filters of the list, then the page of one item.
    ("GET", "/projects/deleted", "kind"): {"kind": "task"},
    ("GET", "/projects/deleted", "by"): {"by": "priya@x.io"},
    ("GET", "/projects/deleted", "since"): {"since": "2026-12-01"},
    ("GET", "/projects/deleted", "until"): {"until": "2027-01-01"},
    ("GET", "/projects/deleted/{kind}/{item_id}", "limit"): {
        "kind": "task", "item_id": UUID, "limit": 5},
    ("GET", "/projects/deleted/{kind}/{item_id}", "before"): {
        "kind": "task", "item_id": UUID, "before": "WyJ4IiwgMV0"},
    # WS-AP AP-9d: the words of a reply to a person ask go as the reason.
    ("POST", "/projects/decisions/{decision_id}/answer", "reason"): {
        "decision_id": tw.REPLY_ASK_ID, "answer_key": "reply",
        "reply": "Yes, the drawing is final.",
    },
    # WS-AP AP-10a: the choices and the due date of a person ask.
    ("POST", "/projects/tasks/{task_id}/asks", "choices"): {
        "task_id": tw.LIVE, "addressee": "priya@x.io", "question": "Which one?",
        "choices": [{"key": "a", "label": "A"}, {"key": "b", "label": "B"}],
    },
    ("POST", "/projects/tasks/{task_id}/asks", "due_at"): {
        "task_id": tw.LIVE, "addressee": "priya@x.io", "question": "Is it final?",
        "due_at": "2030-01-01T10:00:00+00:00",
    },
    # WS-SF SF-2: a search by a task names no text.
    ("GET", "/projects/search/similar", "task_id"): {"task_id": UUID},
    # D-OP-10 (OP-7): the card sends the ids that the member ticked. One of
    # the three offered: since ARC-2b a full set sends the flag instead.
    ("DELETE", "/projects/tasks/{task_id}", "delete_subtask_ids"): {
        "task_id": tw.LIVE,
        "subtasks_to_delete": tw.SUB_B,
    },
    # The same tool, a tree above the 200-id cap: "all" sends the flag.
    ("DELETE", "/projects/tasks/{task_id}", "delete_all_subtasks"): {
        "task_id": tw.LIVE,
        "subtasks_to_delete": "all",
    },
    # WS-47 WAC-4b: a capture's block needs its start, as the Calendar reads
    # a block by its start.
    ("POST", "/projects/my/tasks", "scheduled_end"): {
        "title": "Call Sharath",
        "block_start": "2026-10-07 14:00",
        "block_end": "2026-10-07 15:00",
    },
    ("POST", "/projects/tasks/{task_id}/move", "parent_task_id"): {
        "task_ids": UUID,
        "parent_task_id": OTHER,
    },
    # WS-46 P6 (G8): with answers for the destination, one task moves
    # through the promote door's route.
    ("POST", "/projects/tasks/{task_id}/move", "project_id"): {
        "task_ids": UUID,
        "destination_project_id": OTHER,
        "fields": '{"Customer": "SMB"}',
    },
    ("POST", "/projects/tasks/{task_id}/move", "include_subtasks"): {
        "task_ids": UUID,
        "destination_project_id": OTHER,
        "fields": '{"Customer": "SMB"}',
        "include_subtasks": "yes",
    },
    # WS-46 P6 (G9): the flag rides with a move into a Done lane.
    ("PATCH", "/projects/tasks/{task_id}", "include_subtasks"): {
        "task_id": UUID,
        "status": "done",
        "include_subtasks": "yes",
    },
    ("POST", "/projects/tasks/bulk", "action"): {"task_ids": UUID, "action": "archive"},
    ("POST", "/projects/tasks/bulk", "assignees_add"): {"task_ids": UUID, "assignees_add": "Priya"},
    ("POST", "/projects/tasks/bulk", "assignees_remove"): {
        "task_ids": UUID,
        "assignees_remove": "a@x.io",
    },
    ("POST", "/projects/tasks/bulk", "tags_add"): {"task_ids": UUID, "tags_add": "q4"},
    ("POST", "/projects/tasks/bulk", "tags_remove"): {"task_ids": UUID, "tags_remove": "urgent"},
    ("GET", "/projects/my/inbox", "include_done"): {"view": "inbox", "include_done": True},
    # WS-55 SW-11a: the member's own rows of Needs attention.
    ("GET", "/projects/needs-attention", "mine"): {"mine": True},
    ("GET", "/projects/my/inbox", "page"): {"view": "inbox", "page": 2},
    ("GET", "/projects/my/inbox", "page_size"): {"view": "inbox"},
    # RSA-2e: the four lists of My tasks, and the filter by context.
    ("GET", "/projects/my/inbox", "disposition"): {"view": "waiting"},
    ("GET", "/projects/my/inbox", "context"): {"view": "next", "context": "@calls"},
    ("GET", "/projects/my/calendar", "start"): {
        "start": "2026-09-22",
        "end": "2026-09-29",
        "mine": True,
    },
    ("GET", "/projects/my/calendar", "end"): {
        "start": "2026-09-22",
        "end": "2026-09-29",
        "mine": True,
    },
    # WS-46 P5: the flag rides with a project, never without one.
    ("GET", "/projects/calendar", "include_subtree"): {
        "start": "2026-09-22",
        "end": "2026-09-29",
        "project_id": UUID,
        "include_subtree": True,
    },
    ("POST", "/projects/intake/{task_id}/duplicate", "duplicate_of_task_id"): {
        "task_id": UUID,
        "action": "duplicate",
        "duplicate_of": OTHER,
    },
    ("POST", "/projects/intake/{task_id}/snooze", "until"): {
        "task_id": UUID,
        "action": "snooze",
        "until": "2026-10-06",
    },
    ("POST", "/projects/intake/{task_id}/accept", "status_id"): {
        "task_id": UUID,
        "action": "accept",
        "status": "done",
    },
    ("PATCH", "/projects/nodes/{project_id}", "status"): {"project_id": UUID, "status": "paused"},
    ("PATCH", "/projects/reports/{report_id}", "payload"): {
        "report_id": UUID,
        "name": "Weekly v2",
    },
    ("PATCH", "/projects/views/{view_id}", "name"): {
        "project_id": UUID,
        "name": "Board v2",
        "view_id": tw.VIEW_ID,
    },
    ("PUT", "/projects/tasks/{task_id}/recurrence", "weekdays"): {
        "task_id": UUID,
        "freq": "weekly",
        "weekdays": "1,3",
    },
    ("PUT", "/projects/tasks/{task_id}/recurrence", "day_of_month"): {
        "task_id": UUID,
        "freq": "monthly",
        "day_of_month": 15,
    },
    ("PUT", "/projects/tasks/{task_id}/recurrence", "month_of_year"): {
        "task_id": UUID,
        "freq": "yearly",
        "day_of_month": 15,
        "month_of_year": 3,
    },
    ("PUT", "/projects/tasks/{task_id}/recurrence", "anchor"): {
        "task_id": UUID,
        "freq": "daily",
        "anchor": "completed",
    },
    ("POST", "/projects/notifications/read", "all"): {"all_unread": True},
    # SP-8a: three checks, the least that a contract takes.
    ("PUT", "/projects/tasks/{task_id}/epic-contract", "epic_contract"): {
        "task_id": UUID,
        "acceptance": "The page renders\nThe R8 suite passes\nThe owner approves",
    },
    ("GET", "/projects/candidates", "title"): {"title": "Weld the frame"},
    ("GET", "/projects/tasks/{task_id}/timeline", "kind"): {"task_id": UUID, "kind": "comments"},
    ("POST", "/projects/nodes", "kind"): {"name": "Q4 launch", "kind": "folder"},
    # WS-46 P7: a Space Settings icon, not a task type's.
    ("PATCH", "/projects/nodes/{project_id}", "icon"): {"project_id": UUID, "icon": "Rocket"},
    # WS-46 P7 (G13): a reorder alone. Ops is first of two top-level nodes in
    # the fake tree, and neither has a position, so the siblings spread too.
    ("POST", "/projects/nodes/{project_id}/move", "position"): {
        "project_id": UUID,
        "place": "last",
    },
    ("PATCH", "/projects/views/{view_id}", "config"): {
        "project_id": UUID,
        "view_id": tw.VIEW_ID,
        "filters": '{"overdue": true}',
    },
    # WS-64 PJM-2: a role needs an organization with project members, and
    # `_responder` gives that answer for the project OTHER.
    ("POST", "/projects/nodes/{project_id}/grants", "role"): {
        "project_id": OTHER, "subject": "priya@x.io", "role": "admin",
    },
    # WS-46 P7 (G16): the overlay goes on its own, with no status.
    ("POST", "/projects/tasks/bulk", "personal"): {
        "task_ids": f"{UUID},{OTHER}",
        "personal": '{"disposition": "someday"}',
    },
    # WS-66 RM-3: a link is both parts or neither, and a snooze is in_minutes.
    ("POST", "/projects/my/reminders", "subject_kind"): {
        "title": "Call the bank", "at": "2099-10-31 09:00",
        "subject_kind": "task", "subject_id": UUID,
    },
    ("POST", "/projects/my/reminders", "subject_id"): {
        "title": "Call the bank", "at": "2099-10-31 09:00",
        "subject_kind": "task", "subject_id": UUID,
    },
    ("PATCH", "/projects/my/reminders/{reminder_id}", "subject_kind"): {
        "reminder_id": tw.REMINDER, "subject_kind": "task", "subject_id": UUID,
    },
    ("PATCH", "/projects/my/reminders/{reminder_id}", "subject_id"): {
        "reminder_id": tw.REMINDER, "subject_kind": "task", "subject_id": UUID,
    },
    ("PATCH", "/projects/my/reminders/{reminder_id}", "tz"): {
        "reminder_id": tw.REMINDER, "at": "2099-11-01 10:00",
    },
    ("POST", "/projects/my/reminders/{reminder_id}/snooze", "fire_at"): {
        "reminder_id": tw.REMINDER, "in_minutes": 60, "snooze": "yes",
    },
    ("POST", "/projects/my/reminders/{reminder_id}/snooze", "tz"): {
        "reminder_id": tw.REMINDER, "in_minutes": 60, "snooze": "yes",
    },
}


def _call_for(key: Route, name: str, tool: str, arg: str) -> dict[str, Any]:
    param, _, row_key = arg.partition(".")
    if row_key:
        # WS-46 P13: one row, with the base title and the one key the witness names.
        # H-273: a vocabulary row has a name, not a title.
        first = {"title": "Call the vendor"} if tool == "create_tasks" else {"name": "Chore"}
        row = {**first, row_key: _ROW_SAMPLE.get(row_key, _SAMPLE.get(row_key))}
        return {**_BASE.get(tool, {}), param: json.dumps([row])}
    if key in WIDE_TOOL_ROUTES:
        return {
            "into_project_id": UUID,
            "milestones": json.dumps([{"name": "Booking works", "tasks": [{"title": "Build it"}]}]),
            "tasks": json.dumps([{"title": "Call the vendor", "owner": "priya@x.io"}]),
        }
    full = _CALL.get((key[0], key[1], name))
    if full is not None and tool != "create_tasks":
        return full
    base = dict(_BASE.get(tool, {}))
    if arg and arg not in base:
        base[arg] = _SAMPLE[arg]
    return base


def _responder(call: dict) -> Any:
    """The write fence's gateway, with the report catalogue it lacks."""
    if call["path"] == "/projects/plan/apply":
        # The door names one person who cannot open the project, so the tool
        # shows its second card and sends ``confirm_access`` (EM-5 rule 5).
        if "confirm_access" not in call["json"]:
            return FakeResponse({"detail": {
                "error": "needs_access",
                "detail": "These people get access to the project. Confirm them first.",
                "people": [{"email": "priya@x.io", "name": "Priya"}],
            }}, 409)
        return {"plan_id": OTHER, "milestones": [], "tasks": []}
    if call["path"].endswith("/plan") and call["path"].startswith("/projects/nodes/"):
        return {"milestones": [], "tasks": []}
    if call["path"] == "/projects/reports/templates":
        return {
            "templates": [
                {"key": "team_pulse", "name": "Team pulse", "available": True, "weeks": 4}
            ]
        }
    if call["path"] == "/projects/reports/preview":
        return {"name": "Team pulse", "sections": {}}
    if call["path"] == f"/projects/nodes/{OTHER}/grants" and call["method"] == "GET":
        return {"rows": [], "admins": []}
    return tw.responder(call)


def _wide_responder(call: dict) -> Any:
    """``_responder``, with a subtree of 250 rows (above the 200-id cap)."""
    if call["method"] == "GET" and call["path"].endswith("/subtree"):
        rows = [
            tw._sub(f"{i:08x}-d9cb-469f-a165-70867728950e", tw.LIVE, f"t{i}")
            for i in range(1, 251)
        ]
        return {"task_id": tw.LIVE, "subtasks": rows, "hidden": 0}
    return _responder(call)


def _carries(call: dict, name: str, where: str) -> bool:
    if where == "query":
        return name in (call["params"] or {})
    if where == "header":
        return name.lower() in {h.lower() for h in (call["headers"] or {})}
    if where == "body" and call.get("files") and name in call["files"]:
        return True
    body = call["json"]
    if name == "payload":
        return isinstance(body, dict) and bool(body)
    return isinstance(body, dict) and name in body


@pytest.fixture(autouse=True)
def _a_chat_upload(monkeypatch) -> None:
    tw.stub_chat_upload(monkeypatch)


@pytest.fixture(autouse=True)
def _the_own_chat(monkeypatch) -> None:
    open_agent_chat(monkeypatch)


@pytest.fixture
def _an_open_run() -> Any:
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    with artifact_context_scope():
        bind_artifact_context(agent_name="projects-assistant", no_egress=False)
        yield


@pytest.mark.parametrize(
    ("key", "name", "tool", "arg"),
    _witnesses(),
    ids=[f"{k[0]} {k[1]} {n}" for k, n, _t, _a in _witnesses()],
)
async def test_every_sends_claim_is_true_on_the_wire(
    key: Route, name: str, tool: str, arg: str, monkeypatch, _an_open_run
) -> None:
    approve(monkeypatch)
    form_stub(monkeypatch, tw.FORM_ANSWERS)
    calls = fake_gateway(
        monkeypatch, _wide_responder if name == "delete_all_subtasks" else _responder
    )
    kwargs = _call_for(key, name, tool, arg)
    out = await _tool(key, tool)(**kwargs)
    where = route_fields()[key][name]
    sent = [
        c for c in calls if (r := m.route_for(c["method"], c["path"])) and (r.method, r.path) == key
    ]
    assert sent, f"{tool}({kwargs}) sent nothing to {key[0]} {key[1]}. It said: {out!r}"
    assert any(_carries(c, name, where) for c in sent), (
        f"SENDS says {tool}{'.' + arg if arg else ''} sets {name!r} on {key[0]} {key[1]}, "
        f"and the request carries no such {where} field: {sent}"
    )


# ── 4. Each planned gap is open in the spec ─────────────────────────────────


def _spec_gaps() -> dict[str, str]:
    """``{gap id: slice}`` from the spec's §3.3 gap table."""
    out: dict[str, str] = {}
    for line in SPEC.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) > 3 and re.fullmatch(r"G\d+", cells[1]):
            out[cells[1]] = cells[-2]
    return out


def _built_slices() -> set[str]:
    """Each slice of §12 that the spec marks built."""
    built: set[str] = set()
    for line in SPEC.read_text(encoding="utf-8").splitlines():
        hit = re.match(r"\|\s*\*\*(P\d+) ·([^|]*)\|", line)
        if hit and "BUILT" in hit.group(2).upper():
            built.add(hit.group(1))
    return built


def test_the_spec_tables_parse() -> None:
    """A spec edit that breaks the parse would pass every check below."""
    # 23 since WS-55 EA-12a added G23, the agent-run routes (EA12-9). 24
    # since WS-66 RM-1 added G24, the reminder routes. 25 since WS-AP AP-8a
    # added G25, the person ask. 26 since WS-39 SP-1 added G26, the cycles.
    # 27 since WS-39 WM-5 added G27, the Goal fields.
    assert len(_spec_gaps()) == 27
    assert {"P1", "P2", "P3"} <= _built_slices()


def test_every_planned_field_names_an_open_gap_and_its_slice() -> None:
    gaps, built = _spec_gaps(), _built_slices()
    for gap, slice_id in m.FIELD_GAPS.items():
        assert gap in gaps, f"{gap} is not a row of the gap table in {SPEC.name}"
        assert gaps[gap] == slice_id, f"{gap}: the spec closes it in {gaps[gap]}, not {slice_id}"
        assert slice_id not in built, (
            f"{slice_id} is built, so {gap} is closed. Move its FIELD_PLANNED rows to SENDS."
        )
    used = {g for names in m.FIELD_PLANNED.values() for g in names.values()}
    assert used <= set(m.FIELD_GAPS), f"unknown gap ids: {sorted(used - set(m.FIELD_GAPS))}"
    assert set(m.FIELD_GAPS) <= used, f"gaps with no field: {sorted(set(m.FIELD_GAPS) - used)}"
