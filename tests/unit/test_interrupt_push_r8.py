"""PUSH-ASK (task 4960), R8: an agent question sends a real web push.

Spec: ``project-docs/specs/calendar_events_reminders.md`` §10.5.

``notifications.notify`` writes the bell row and plans the push through
``reach/interrupt_push.py``. The send phase of the reminder tick
(``reminders.loop.run_tick``) sends it through ``push_channel.send_planned``.
All of it runs on a phase-4 promoted scratch database, as the non-privileged
app role, so FORCE RLS binds. Two orgs and a frozen clock. The sender is
real: pywebpush encrypts and ``Vapid02`` signs. Only the push service is
fake, at the door of ``outbound_guard.request_https``, and a test decrypts
what went out. The world is ``test_reach_push.world``.

Run (one R8 suite at a time, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_interrupt_push_r8.py -v -rs

**The mutations (R7).** Each one turned the named test red.

* M1. ``interrupt_push.plan_bell_push``: drop the ``quiet_blocks`` check.
  ``test_r8_a_question_in_quiet_hours_plans_no_push``.
* M2. ``push_channel.cap_of``: no cap for ``interrupt``.
  ``test_r8_the_interrupt_cap_holds_a_day``.
* M3. ``interrupt_push.dedupe_key``: a fresh uuid on each call.
  ``test_r8_one_bell_row_plans_one_push``.
* M4. ``interrupt_push.read_facts``: drop the ``read_at`` check.
  ``test_r8_a_bell_row_read_before_the_send_sends_nothing``.
* M5. ``interrupt_push.push_allowed``: answer True.
  ``test_r8_the_flag_gates_the_plan_and_the_send``.
* M6. ``notifications.notify`` plans for every kind, and
  ``plan_bell_push`` drops its ``PUSHED`` check (two gates, so one mutant
  takes both). ``test_r8_a_comment_plans_no_push``.
* M7. ``push_channel.read_facts``: send an interrupt with no ``_held_back``.
  ``test_r8_a_row_that_reaches_the_send_in_quiet_hours_is_skipped``.
* M8. ``interrupt_push.read_facts``: drop the ``deliverable`` check.
  ``test_r8_a_member_who_lost_the_task_gets_no_push``.
* M9. ``interrupt_push.read_facts``: pass ``hide_details=False``.
  ``test_r8_hide_details_keeps_the_task_title_off_the_lock_screen``.
* M10. ``interrupt_push.plan_bell_push``: drop ``begin_nested``.
  ``test_r8_a_planning_fault_keeps_the_bell_row``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.reach import interrupt_push, outbox, push_message
from gateway.routes.projects import notifications
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_push_subscriptions import _Browser
from tests.unit.test_reach_push import (  # noqa: F401
    ALICE,
    BOB,
    CAROL,
    _in_org,
    _org_name,
    _outbox,
    _payloads,
    _send,
    _ticks,
    _utc,
    world,
)
from tests.unit.test_shell_needs_r8 import _project, _task

pytestmark = _DB_GATE

#: The text of the question. It must never reach a payload.
QUESTION = "Shall I ship the private draft of the Acme deal?"


@pytest.fixture
def ask(world, monkeypatch):  # noqa: F811
    """``world`` with ``PUSH_INTERRUPTS_ORGS=*``, one task in each org that
    every member opens (an ``org`` grant), and a second device for Alice."""
    p = world.p
    monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "*")
    tag = uuid.uuid4().hex[:8]
    with p.admin_engine.begin() as c:
        b_project, b_lane = _project(c, org=p.org_b, name=f"PA B {tag}", grant_org=True)
        a_project, a_lane = _project(c, org=p.org_a, name=f"PA A {tag}", grant_org=True)
        world.task_b = _task(c, org=p.org_b, project=b_project, lane=b_lane,
                             title="Ship the Acme deal", due=_utc(20, 12), assignee=None,
                             number=9001)
        world.task_a = _task(c, org=p.org_a, project=a_project, lane=a_lane,
                             title="Org A work", due=_utc(20, 12), assignee=None, number=9002)
        world.projects = (b_project, a_project)
    # Alice holds two devices: the phone of the world and a desktop browser.
    world.desk = _Browser()
    world.desk_endpoint = f"https://fcm.googleapis.com/fcm/send/pa-desk-{tag}"
    sub = world.desk.sub(world.desk_endpoint)
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO push_subscriptions (organization_id, member_email, endpoint, "
            "p256dh, auth) VALUES (CAST(:o AS uuid), :m, :e, :p, :a)"),
            {"o": p.org_b, "m": ALICE, "e": sub.endpoint, "p": sub.p256dh, "a": sub.auth})
    yield world
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_notifications WHERE task_id = ANY(CAST(:t AS uuid[]))"),
                  {"t": [world.task_b, world.task_a]})
        c.execute(text("DELETE FROM pm_tasks WHERE id = ANY(CAST(:t AS uuid[]))"),
                  {"t": [world.task_b, world.task_a]})
        for sql in ("DELETE FROM pm_project_grants WHERE project_id = ANY(CAST(:p AS uuid[]))",
                    "DELETE FROM pm_task_statuses WHERE project_id = ANY(CAST(:p AS uuid[]))",
                    "DELETE FROM pm_projects WHERE id = ANY(CAST(:p AS uuid[]))"):
            c.execute(text(sql), {"p": list(world.projects)})


def _notify(w: Any, org: str, task: str, recipients: list[str], at: datetime,
            monkeypatch: Any, *, kind: str = "agent_question") -> dict[str, list[str]]:
    """``notify`` at the frozen *at*, as the app role, bound to *org*: the
    write of ``agent_runs._comment`` for a question."""
    monkeypatch.setattr(interrupt_push, "_now", lambda: at)

    async def work() -> dict[str, list[str]]:
        async with tenant_session(org) as db:
            return await notifications.notify(
                db, recipients=recipients, kind=kind, task_id=task,
                actor_id="mcp:helper", excerpt=QUESTION)
    return _in_org(w, org, work)


def _bell(w: Any, member: str, task: str) -> str:
    with w.p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT id FROM pm_notifications WHERE recipient = :m AND task_id = CAST(:t AS uuid) "
            "ORDER BY created_at DESC LIMIT 1"), {"m": member, "t": task}).scalar_one())


def _interrupts(w: Any, member: str) -> list[Any]:
    return [r for r in _outbox(w, member) if r.kind == "interrupt"]


def test_r8_an_agent_question_pushes_each_device_within_one_tick(ask, monkeypatch) -> None:
    """The DONE WHEN of the task: an ``ask_on_task`` to a member with push on
    gives a push on each of the member's devices in the next tick, outside
    quiet hours. The payload holds the task title, the phrase and the org,
    and no text of the question."""
    at = _utc(10, 10)
    got = _notify(ask, ask.p.org_b, ask.task_b, [ALICE], at, monkeypatch)
    assert got["notified"] == [ALICE.lower()]
    bell = _bell(ask, ALICE.lower(), ask.task_b)
    [row] = _interrupts(ask, ALICE.lower())
    assert (row.org, row.channel, row.state) == (ask.p.org_b, "web_push", "planned")
    assert row.dedupe_key == f"interrupt:{bell}" and row.body == "interrupt"
    assert row.signal_ids == [f"notifications:{bell}"]
    assert str(row.local_date) == "2099-03-10"

    _ticks(ask, _utc(10, 10, 1))
    [row] = _interrupts(ask, ALICE.lower())
    assert row.state == "sent"
    phone = _payloads(ask, ALICE)
    desk = [ask.desk.decrypt(p["data"]) for p in ask.service.posts
            if p["url"] == ask.desk_endpoint]
    assert len(phone) == 1 and len(desk) == 1
    for payload in (phone[0], desk[0]):
        assert payload["title"] == "Ship the Acme deal"
        assert payload["body"] == (f"{push_message.INTERRUPT_WORDS['agent_question']} · "
                                   f"{_org_name(ask, ask.p.org_b)}")
        assert payload["url"] == f"/projects?task={ask.task_b}&org={ask.p.org_b}"
        assert payload["tag"] == f"interrupt-{bell}"
        assert QUESTION not in str(payload) and "helper" not in str(payload)
    # Bob, who was not asked, gets nothing.
    assert _payloads(ask, BOB) == []


def test_r8_one_bell_row_plans_one_push(ask, monkeypatch) -> None:
    """A second plan of the same bell row, or a second process, plans no
    second row. Two questions are two bell rows and two pushes."""
    at = _utc(10, 10)
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], at, monkeypatch)
    bell = _bell(ask, ALICE.lower(), ask.task_b)

    async def again() -> str | None:
        async with tenant_session(ask.p.org_b) as db:
            return await interrupt_push.plan_bell_push(
                db, member=ALICE.lower(), bell_kind="agent_question", notification_id=bell)
    assert _in_org(ask, ask.p.org_b, again) is None
    assert len(_interrupts(ask, ALICE.lower())) == 1
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], at, monkeypatch)
    assert len(_interrupts(ask, ALICE.lower())) == 2


def test_r8_a_question_in_quiet_hours_plans_no_push(ask, monkeypatch) -> None:
    """Alice's day is 07:00 to 22:00 UTC. At 23:00 the bell row lands and no
    push is planned. The bell and Needs you still hold the question."""
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 23), monkeypatch)
    assert _bell(ask, ALICE.lower(), ask.task_b)
    assert _interrupts(ask, ALICE.lower()) == []


def test_r8_a_row_that_reaches_the_send_in_quiet_hours_is_skipped(ask, monkeypatch) -> None:
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 21, 59), monkeypatch)
    _send(ask, ask.p.org_b, _utc(10, 22, 30))
    [row] = _interrupts(ask, ALICE.lower())
    assert (row.state, row.reason) == ("skipped", "quiet")
    assert _payloads(ask, ALICE) == []


def test_r8_the_interrupt_cap_holds_a_day(ask, monkeypatch) -> None:
    """``REACH_DAILY_CAP`` is 3 in the world. The fourth question of the day
    sends nothing. The next local day sends again."""
    for minute in range(4):
        _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10, minute), monkeypatch)
    _send(ask, ask.p.org_b, _utc(10, 10, 5))
    states = [(r.state, r.reason) for r in _interrupts(ask, ALICE.lower())]
    assert states.count(("sent", None)) == 3
    assert states.count(("skipped", "capped")) == 1
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(11, 10), monkeypatch)
    _send(ask, ask.p.org_b, _utc(11, 10, 1))
    assert _interrupts(ask, ALICE.lower())[-1].state == "sent"


def test_r8_a_bell_row_read_before_the_send_sends_nothing(ask, monkeypatch) -> None:
    """An answer closes the question and marks the bell row read
    (``mark_rows_read``). A push that has not gone yet then sends nothing."""
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10), monkeypatch)
    with ask.p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_notifications SET read_at = now() WHERE recipient = :m"),
                  {"m": ALICE.lower()})
    _send(ask, ask.p.org_b, _utc(10, 10, 1))
    [row] = _interrupts(ask, ALICE.lower())
    assert (row.state, row.reason) == ("skipped", "closed")
    assert _payloads(ask, ALICE) == []


def test_r8_the_flag_gates_the_plan_and_the_send(ask, monkeypatch) -> None:
    """Off for the org: the bell row lands and no row is planned. A row
    planned while on, and sent after a flip to off, sends nothing. A list
    that names org B leaves org A off."""
    s = get_settings()
    monkeypatch.setattr(s, "push_interrupts_orgs", "")
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10), monkeypatch)
    assert _bell(ask, ALICE.lower(), ask.task_b)
    assert _interrupts(ask, ALICE.lower()) == []

    monkeypatch.setattr(s, "push_interrupts_orgs", ask.p.org_b)
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10, 1), monkeypatch)
    _notify(ask, ask.p.org_a, ask.task_a, [CAROL], _utc(10, 10, 1), monkeypatch)
    assert len(_interrupts(ask, ALICE.lower())) == 1
    assert _interrupts(ask, CAROL.lower()) == []

    monkeypatch.setattr(s, "push_interrupts_orgs", "")
    _send(ask, ask.p.org_b, _utc(10, 10, 2))
    [row] = _interrupts(ask, ALICE.lower())
    assert (row.state, row.reason) == ("skipped", "off")
    assert _payloads(ask, ALICE) == []


def test_r8_each_org_plans_and_sends_only_its_own(ask, monkeypatch) -> None:
    """A row takes the bound tenant, and the send of org B never claims a row
    of org A."""
    _notify(ask, ask.p.org_a, ask.task_a, [CAROL], _utc(10, 10), monkeypatch)
    [row] = _interrupts(ask, CAROL.lower())
    assert row.org == ask.p.org_a
    _send(ask, ask.p.org_b, _utc(10, 10, 1))
    assert _interrupts(ask, CAROL.lower())[0].state == "planned"
    _send(ask, ask.p.org_a, _utc(10, 10, 1))
    assert _interrupts(ask, CAROL.lower())[0].state == "sent"


def test_r8_a_comment_plans_no_push(ask, monkeypatch) -> None:
    """``comment`` and ``nudge`` class below ``interrupt``. Each other bell
    kind of :data:`interrupt_push.PUSHED` plans one push."""
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10), monkeypatch, kind="comment")
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10), monkeypatch, kind="nudge")
    assert _interrupts(ask, ALICE.lower()) == []
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10), monkeypatch, kind="mention")
    assert len(_interrupts(ask, ALICE.lower())) == 1


def test_r8_a_member_who_lost_the_task_gets_no_push(ask, monkeypatch) -> None:
    """The send asks ``notifications.deliverable`` again, so a member who no
    longer opens the task gets no title."""
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10), monkeypatch)
    with ask.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)"),
                  {"p": ask.projects[0]})
    _send(ask, ask.p.org_b, _utc(10, 10, 1))
    [row] = _interrupts(ask, ALICE.lower())
    assert (row.state, row.reason) == ("skipped", "hidden")


def test_r8_hide_details_keeps_the_task_title_off_the_lock_screen(ask, monkeypatch) -> None:
    """A member who hides push details gets the fixed title and the org only."""
    with ask.p.admin_engine.begin() as c:
        assert c.execute(text(
            "UPDATE user_settings SET my_day_prefs = CAST(:v AS jsonb) WHERE user_id = :u"),
            {"v": json.dumps({"hide_push_details": True}), "u": ALICE}).rowcount >= 1
    _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10), monkeypatch)
    _send(ask, ask.p.org_b, _utc(10, 10, 1))
    [payload] = _payloads(ask, ALICE)
    assert payload["title"] == push_message.HIDDEN_INTERRUPT_TITLE
    assert payload["body"] == _org_name(ask, ask.p.org_b)
    assert "Acme deal" not in str(payload)


def test_r8_a_planning_fault_keeps_the_bell_row(ask, monkeypatch) -> None:
    """A failed statement in the plan rolls back to its savepoint. The
    transaction of the bell row still commits."""
    async def broken(db: Any, *a: Any, **k: Any) -> str:
        await db.execute(text("SELECT 1 FROM zz_no_such_table"))
        return "never"

    monkeypatch.setattr(outbox, "plan_push", broken)
    got = _notify(ask, ask.p.org_b, ask.task_b, [ALICE], _utc(10, 10), monkeypatch)
    assert got["notified"] == [ALICE.lower()]
    assert _bell(ask, ALICE.lower(), ask.task_b)
    assert _interrupts(ask, ALICE.lower()) == []
