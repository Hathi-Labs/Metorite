"""CE-20 (task 6085): the day planner keeps the meetings of the member free.

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1 point 6. The R8
tests run the REAL read on a phase-4 promoted scratch database, as the
non-privileged app role. No test calls Google or Microsoft.

**The mutations (R7).** M1: ``_replan_core`` drops ``meetings``.
``test_a_meeting_keeps_its_time_free``. M2: ``_meetings_of`` drops one of its
row conditions. ``test_r8_only_a_busy_timed_meeting_of_mine_takes_time``. M3: a
caller drops ``meetings=``. ``test_each_planner_door_reads_the_meetings``.
"""
# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

import ast
import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from gateway.routes.tasks import calendar as cal
from sqlalchemy import text

from tests.unit.test_calendar_uid_match_r8 import (  # noqa: F401
    _DB_GATE,
    ANA,
    BOB,
    DAY,
    _connect,
    _copy,
    _scope,
    app_engine,
    promoted,
    world,
)

START, END = DAY - timedelta(hours=2), DAY + timedelta(hours=8)


def test_a_meeting_keeps_its_time_free(monkeypatch) -> None:
    async def prefs(*a: Any) -> dict:
        return {"planning_prompt": "", "max_focus_run_mins": 0, "break_mins": 0,
                "lunch_start_hour": None, "lunch_end_hour": None}

    async def pad(*a: Any) -> tuple:
        return 1.0, None

    async def none(*a: Any) -> list:
        return []

    task = SimpleNamespace(
        id="t1", title="Task", disposition="NEXT", flexible=True, is_mine=True,
        scheduled_start=None, scheduled_end=None, due_at=None, time_estimate_mins=60,
        energy=None, context=None, important=False, leveraged=False, deep_work=False,
        notes=None, project_name=None)

    async def one(*a: Any) -> list:
        return [task]

    src = SimpleNamespace(scheduled_today=none, carry_forward=none, candidates=one,
                          to_item=lambda r: r)
    monkeypatch.setattr(cal, "_planning_prefs", prefs)
    monkeypatch.setattr(cal, "_estimate_pad", pad)
    monkeypatch.setattr(cal, "_day_templates", none)
    req = cal.PlanDayRequest(day_start=DAY.isoformat(),
                             day_end=(DAY + timedelta(hours=8)).isoformat())

    def starts(*meetings: tuple) -> list[datetime]:
        plan = asyncio.run(cal._replan_core(
            None, ANA, DAY, DAY + timedelta(hours=8), req, DAY, None, True, src,
            meetings=meetings))
        return [cal._parse_iso(b.start) for b in plan.blocks]

    assert starts() == [DAY]
    meeting = (DAY + timedelta(minutes=30), DAY + timedelta(minutes=90))
    assert starts(meeting) == [meeting[1]]


def test_each_planner_door_reads_the_meetings() -> None:
    """Each call of the planner core passes the meetings of the session's
    member."""
    tree = ast.parse(Path(cal.__file__).read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and getattr(n.func, "id", "") == "_replan_core"]
    assert len(calls) == 2
    for call in calls:
        given = {k.arg: ast.unparse(k.value) for k in call.keywords}
        assert given.get("meetings", "").startswith("await _meetings_of(db, user,")


def _user(w: Any, *, features: tuple = ("feature:tasks",), **extra: Any) -> Any:
    user = UserContext(email=ANA, role=UserRole.EMPLOYEE,
                       access=build_access(list(features)), organization_id=w.org)
    return SimpleNamespace(
        email=user.email, organization_id=user.organization_id,
        has_permission=user.has_permission, **extra) if extra else user


async def _meetings(w: Any, user: Any = None) -> list[tuple[datetime, datetime]]:
    from acb_common.db import tenant_session

    async with _scope(w), tenant_session(w.org) as db:
        return await cal._meetings_of(db, user or _user(w), START, END, START)


@pytest.fixture
def on(world, monkeypatch):
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "calendar_events", True, raising=False)
    return world


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize(("change", "taken"), [
    ("title = title", True),
    ("busy = false", False),
    ("status = 'cancelled'", False),
    ("starts_at = NULL, ends_at = NULL, start_date = '2026-11-20', "
     "end_date = '2026-11-21'", False),
    (f"owner_email = '{BOB}'", False),
    ("starts_at = starts_at - interval '9 days', "
     "ends_at = ends_at - interval '9 days'", False),
])
async def test_r8_only_a_busy_timed_meeting_of_mine_takes_time(on, change, taken) -> None:
    entry = _copy(on, ANA, await _connect(on, ANA))
    with on.p.admin_engine.begin() as c:
        c.execute(text(f"UPDATE calendar_entries SET {change} WHERE id = CAST(:e AS uuid)"),
                  {"e": entry})
    want = [(DAY, DAY + timedelta(hours=1))] if taken else []
    got = await _meetings(on)
    assert [(s.astimezone(UTC), e.astimezone(UTC)) for s, e in got] == want


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize(("rsvp", "taken"), [
    ("declined", False), ("needs_action", True), ("accepted", True), ("tentative", True)])
async def test_r8_a_meeting_that_i_declined_takes_no_time(on, rsvp, taken) -> None:
    entry = _copy(on, ANA, await _connect(on, ANA))
    with on.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO calendar_entry_attendees (organization_id, entry_id, member_email, "
            "role, rsvp) VALUES (CAST(:o AS uuid), CAST(:e AS uuid), :m, 'attendee', :r)"),
            {"o": on.org, "e": entry, "m": ANA, "r": rsvp})
    assert bool(await _meetings(on)) is taken


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_gates_of_the_grid_bind_the_planner(on, monkeypatch) -> None:
    from acb_common import get_settings

    _copy(on, ANA, await _connect(on, ANA))
    assert len(await _meetings(on)) == 1
    # A dispatched run, and a member without the app, read no entry.
    assert await _meetings(on, _user(on, run_agent="agent:x")) == []
    assert await _meetings(on, _user(on, features=())) == []
    monkeypatch.setattr(get_settings(), "calendar_events", False, raising=False)
    assert await _meetings(on) == []
