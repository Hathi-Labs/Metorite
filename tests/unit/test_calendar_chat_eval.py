"""CAL-6c (task 1680): the free scripted eval of 14 calendar requests.

``project-docs/specs/one_assistant_context.md`` §7, CAL-6c. The 2026-11-05
audit of the Calendar in chat (task 1652) asks for a scripted eval of the
requests that a member makes. Each case runs the REAL
``run_agent_stream("orchestrator")`` through the routing harness, with
``TOOL_PACKS`` and ``TOOL_PACKS_ORGS`` at ``*``. A scripted model makes the choice, so a case proves
the path and never the choice of a real model:

1. The words of the request put the tool in the FIRST model request.
2. The tool takes the arguments, and calls the routes that the Calendar app
   calls, with the body that the case names. Only the gateway is a fake.

A proposal changes nothing, so each write that needs the member's agreement
sends ``apply=False`` or ``confirmed=False`` and stores no change.

Run: ``uv run pytest tests/unit/test_calendar_chat_eval.py -q``.
"""
from __future__ import annotations

import asyncio
from typing import Any, NamedTuple

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("gateway", reason="gateway not installed")

from evals.routing import dataset as ds
from evals.routing.harness import (
    ORCHESTRATOR,
    ReplyModel,
    RoutingHarness,
    text_turn,
    tool_turn,
)

TASK = "7b0f4c1e-0000-4000-8000-00000000d3c0"
DONE = "Done."

_ROW = {"id": TASK, "title": "Draft the deck", "disposition": "NEXT",
        "scheduled_start": "2026-12-04T15:00:00+00:00",
        "scheduled_end": "2026-12-04T16:00:00+00:00"}
_PLAN = {"applied": False, "blocks": []}


class Gateway:
    """Every route of the day planner, and each call that reached it."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any]] = []

    async def __call__(self, method: str, path: str, **kw: Any) -> Any:
        self.calls.append((method, path, kw.get("json", kw.get("params"))))
        if path.endswith("-today"):
            return _PLAN
        if path == "/tasks/settings":
            return {"day_start_hour": 9, "day_end_hour": 17, "buffer_mins": 5,
                    "day_templates": []}
        if path == "/tasks/calendar/day-summary":
            return {"day": "2026-12-03", "scheduled": [], "overdue_count": 0}
        if path == "/projects/my/inbox":
            return {"rows": [_ROW], "total": 1}
        if path == "/projects/my/calendar":
            return []
        return _ROW

    def writes(self) -> list[tuple[str, str, Any]]:
        return [c for c in self.calls if c[0] != "GET"]


class Case(NamedTuple):
    words: str
    tool: str
    args: dict[str, Any]
    #: The non-GET calls, in order: (method, path, the body keys that matter).
    writes: tuple[tuple[str, str, dict[str, Any]], ...] = ()
    #: A route that the tool must read.
    reads: str = ""


def _plan(path: str) -> tuple[str, str, dict[str, Any]]:
    return ("POST", f"/tasks/calendar/{path}", {"apply": False})


CASES: tuple[Case, ...] = (
    Case("rebuild my day", "my_tasks_plan_day", {"apply": False},
         (_plan("plan-today"),)),
    Case("I fell behind, fix my day", "my_tasks_replan_day", {"apply": False},
         (_plan("replan-today"),)),
    Case("start my day", "my_tasks_start_my_day", {},
         (_plan("rollover-today"), _plan("plan-today")),
         reads="/tasks/calendar/day-summary"),
    Case("close my day", "my_tasks_close_my_day", {},
         (_plan("rollover-today"),), reads="/tasks/calendar/day-summary"),
    Case("block the next hour for the deck", "my_tasks_schedule",
         {"item_id": TASK, "start": "now", "minutes": 60},
         (("PATCH", f"/projects/tasks/{TASK}/personal", {}),)),
    Case("block 2 hours for the deck tomorrow morning", "my_tasks_schedule",
         {"item_id": TASK, "start": "2026-12-04T09:00:00+00:00", "minutes": 120},
         (("PATCH", f"/projects/tasks/{TASK}/personal",
           {"scheduled_start": "2026-12-04T09:00:00+00:00",
            "scheduled_end": "2026-12-04T11:00:00+00:00"}),)),
    Case("move my 3pm block to 5pm", "my_tasks_schedule",
         {"item_id": TASK, "start": "2026-12-04T17:00:00+00:00", "minutes": 60},
         (("PATCH", f"/projects/tasks/{TASK}/personal",
           {"scheduled_start": "2026-12-04T17:00:00+00:00"}),)),
    Case("take that block off my calendar", "my_tasks_unschedule", {"item_id": TASK},
         (("PATCH", f"/projects/tasks/{TASK}/personal",
           {"scheduled_start": None, "scheduled_end": None}),)),
    Case("roll over my tasks from yesterday", "my_tasks_rollover", {"apply": False},
         (_plan("rollover-today"),)),
    Case("make the deck my one thing for today", "my_tasks_set_one_thing",
         {"item_id": TASK, "date": "2026-12-03"},
         (("PUT", "/tasks/calendar/day-state",
           {"day": "2026-12-03", "one_thing_id": TASK}),)),
    Case("I work 8 to 6", "my_tasks_update_calendar_settings",
         {"day_start_hour": 8, "day_end_hour": 18, "confirmed": False},
         reads="/tasks/settings"),
    Case("set my buffer between meetings to 10 minutes",
         "my_tasks_update_calendar_settings",
         {"buffer_mins": 10, "confirmed": False}, reads="/tasks/settings"),
    Case("from now on keep mornings for deep work", "my_tasks_add_day_rule",
         {"days": [0, 1, 2, 3, 4], "start_hour": 8, "end_hour": 11,
          "kind": "focus", "label": "Deep work", "confirmed": False},
         reads="/tasks/settings"),
    Case("what is on my calendar tomorrow?", "my_tasks_list_events",
         {"from_iso": "2026-12-04T00:00:00+00:00", "to_iso": "2026-12-05T00:00:00+00:00"},
         reads="/projects/my/calendar"),
)


def test_the_eval_holds_fourteen_requests() -> None:
    """Mutation: drop a case -> red."""
    assert len(CASES) == len({c.words for c in CASES}) == 14


@pytest.mark.parametrize("case", CASES, ids=[c.words for c in CASES])
def test_a_request_reaches_its_tool_and_its_route(
        monkeypatch: pytest.MonkeyPatch, case: Case) -> None:
    """Mutation: drop the word of the request from its pack, or change the
    route or the body of the tool -> red."""
    from acb_common import get_settings
    from skill_my_tasks import core

    for flag in ("tool_packs", "tool_packs_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    gw = Gateway()
    monkeypatch.setattr(core, "_request", gw)
    with RoutingHarness() as harness:
        harness.models = {ORCHESTRATOR: ReplyModel(
            [tool_turn(case.tool, case.args), text_turn(DONE)])}
        model = harness.models[ORCHESTRATOR]
        record = asyncio.run(harness.drive(
            case.words, "", member=ds.MEMBER, org=ds.ORG, typed=case.words,
            timeout=60.0))
        assert harness.sent == [], harness.sent
    assert record.error is None, record.error

    offered = {str((t.get("function") or {}).get("name") or "")
               for t in model.bodies[0].get("tools") or []}
    assert case.tool in offered, sorted(n for n in offered if n.startswith("my_tasks"))
    assert [name for name, _ in record.tool_calls] == [case.tool]

    writes = gw.writes()
    assert [(m, p) for m, p, _ in writes] == [(m, p) for m, p, _ in case.writes], gw.calls
    for (_, _, body), (_, _, want) in zip(writes, case.writes, strict=True):
        assert {k: body.get(k) for k in want} == want, body
    if case.reads:
        assert ("GET", case.reads) in [(m, p) for m, p, _ in gw.calls], gw.calls
    assert record.answer == DONE
