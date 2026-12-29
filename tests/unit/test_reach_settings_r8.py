"""WN-2 (task 7153), R8: the settings of a member bind each web push.

Spec: ``project-docs/specs/proactive_reach.md`` §20.4. A real Postgres, FORCE RLS,
two orgs, a frozen clock and a fake push service, as ``test_reach_pause_r8.py``.

**The mutations (R7).** Each one turns the named test red.

* M1. ``settings.change``: store ``channels`` as it came.
  ``test_r8_a_write_merges_and_a_null_clears``.
* M2. ``settings.change``: drop ``lock_member``.
  ``test_r8_two_writes_at_once_lose_no_key``.
* M3. ``push_channel.read_facts``: pass no settings to ``_held_back``.
  ``test_r8_the_limit_and_quiet_hours_bind_at_the_send``.
* M4. ``interrupt_push.read_facts``: drop the check of the group.
  ``test_r8_a_group_with_no_app_sends_no_push``.
* M5. ``interrupt_push.plan_bell_push``: drop the check of the group. The same test.
* M6. ``mail_push.plan``: drop the check of the group, or ``quiet_ends``.
  ``test_r8_the_mail_push_follows_the_group_and_the_own_hours``.
* M7. ``push_channel.read_item``: drop the check of the summaries.
  ``test_r8_no_brief_means_no_morning_push``.
* M8. ``push_channel.read_facts``: read the settings for a reminder.
  ``test_r8_no_setting_holds_a_reminder``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.reach import due_push, mail_push, outbox, prefs, push_channel, push_message, settings
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_interrupt_push_r8 import _notify, ask  # noqa: F401
from tests.unit.test_mail_push_r8 import RULE, _message, _plan, mail  # noqa: F401
from tests.unit.test_reach_push import (  # noqa: F401
    ALICE,
    BOB,
    CAROL,
    _in_org,
    _outbox,
    _payloads,
    _seed,
    _send,
    _ticks,
    _utc,
    world,
)

pytestmark = _DB_GATE


def _set(w: Any, org: str, member: str, **patch: Any) -> None:
    _in_org(w, org, lambda: settings.change(org, member, patch))


def _raw(w: Any, org: str, member: str) -> dict[str, Any]:
    async def work() -> dict[str, Any]:
        async with tenant_session(org) as db:
            return await prefs.read(db, member)
    return _in_org(w, org, work)


def _why(w: Any, member: str) -> list[str | None]:
    return [r.reason for r in _outbox(w, member.lower())]


def _question(w: Any, member: str, at: datetime, monkeypatch: Any, times: int = 1) -> None:
    for i in range(times):
        _notify(w, w.p.org_b, w.task_b, [member], at + timedelta(seconds=i), monkeypatch)


# ── The store ───────────────────────────────────────────────────────────────


def test_r8_a_write_merges_and_a_null_clears(ask) -> None:  # noqa: F811
    b = ask.p.org_b
    _set(ask, b, ALICE, cap=2, channels={"email": "app", "crm": "none"})
    _set(ask, b, ALICE, hide=True, channels={"email": None, "tasks": "whatsapp"})
    assert _raw(ask, b, ALICE) == {
        "cap": 2, "hide": True, "channels": {"crm": "none", "tasks": "whatsapp"}}
    _set(ask, b, ALICE, cap=None, hide=None, channels={"crm": None, "tasks": None})
    assert _raw(ask, b, ALICE) == {}


def test_r8_two_writes_at_once_lose_no_key(ask, monkeypatch) -> None:  # noqa: F811
    b = ask.p.org_b
    real = prefs.read

    async def slow(db: Any, member: str) -> dict[str, Any]:
        got = await real(db, member)
        await asyncio.sleep(0.05)
        return got

    monkeypatch.setattr(prefs, "read", slow)

    async def both() -> None:
        await asyncio.gather(*(settings.change(b, ALICE, p) for p in (
            {"cap": 1}, {"hide": True}, {"channels": {"email": "app"}},
            {"channels": {"crm": "none"}})))
    _in_org(ask, b, both)
    monkeypatch.setattr(prefs, "read", real)
    assert _raw(ask, b, ALICE) == {
        "cap": 1, "hide": True, "channels": {"email": "app", "crm": "none"}}


def test_r8_a_setting_binds_one_member_of_one_org(ask, monkeypatch) -> None:  # noqa: F811
    """R5: the same address in org A holds other settings, and Bob holds none."""
    a, b = ask.p.org_a, ask.p.org_b
    off = {"agents": "none"}
    _set(ask, b, ALICE, channels=off)
    _set(ask, a, BOB, channels=off)
    assert _raw(ask, a, ALICE) == {} and _raw(ask, b, BOB) == {}
    _notify(ask, b, ask.task_b, [ALICE, BOB], _utc(10, 10), monkeypatch)
    _notify(ask, a, ask.task_a, [CAROL], _utc(10, 10), monkeypatch)
    _send(ask, b, _utc(10, 10, 1))
    _send(ask, a, _utc(10, 10, 1))
    assert _payloads(ask, ALICE) == []
    assert len(_payloads(ask, BOB)) == 1 and len(_payloads(ask, CAROL)) == 1


# ── The pushes ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("choice", ["whatsapp", "none"])
def test_r8_a_group_with_no_app_sends_no_push(ask, monkeypatch, choice) -> None:  # noqa: F811
    b = ask.p.org_b
    _question(ask, ALICE, _utc(10, 10), monkeypatch)          # planned before the change
    _set(ask, b, ALICE, channels={"agents": choice})
    _question(ask, ALICE, _utc(10, 10, 1), monkeypatch)       # not planned at all
    assert len(_outbox(ask, ALICE)) == 1
    _send(ask, b, _utc(10, 10, 2))
    assert _payloads(ask, ALICE) == [] and _why(ask, ALICE) == ["turned_off"]
    # Another group still goes.
    _notify(ask, b, ask.task_b, [ALICE], _utc(10, 10, 3), monkeypatch, kind="mention")
    _send(ask, b, _utc(10, 10, 4))
    assert len(_payloads(ask, ALICE)) == 1


def test_r8_the_limit_and_quiet_hours_bind_at_the_send(ask, monkeypatch) -> None:  # noqa: F811
    b = ask.p.org_b
    _question(ask, ALICE, _utc(10, 10), monkeypatch, times=2)
    _set(ask, b, ALICE, cap=1)
    _send(ask, b, _utc(10, 10, 1))
    assert len(_payloads(ask, ALICE)) == 1 and sorted(_why(ask, ALICE), key=str) == [
        None, "capped"]
    _question(ask, BOB, _utc(10, 10), monkeypatch)
    _set(ask, b, BOB, quiet={"from": "10:00", "to": "11:00"})
    _send(ask, b, _utc(10, 10, 2))
    assert _payloads(ask, BOB) == [] and _why(ask, BOB) == ["quiet"]


def test_r8_a_limit_of_zero_sends_no_interrupt(ask, monkeypatch) -> None:  # noqa: F811
    _set(ask, ask.p.org_b, ALICE, cap=0)
    _question(ask, ALICE, _utc(10, 10), monkeypatch)
    _send(ask, ask.p.org_b, _utc(10, 10, 1))
    assert _payloads(ask, ALICE) == [] and _why(ask, ALICE) == ["capped"]


def test_r8_the_own_hours_replace_the_day_hours_at_the_plan(ask, monkeypatch) -> None:  # noqa: F811
    """23:00 is outside the day of Alice (07 to 22), and inside her own hours."""
    b = ask.p.org_b
    _question(ask, ALICE, _utc(10, 23), monkeypatch)
    assert _outbox(ask, ALICE) == []
    _set(ask, b, ALICE, quiet={"from": "23:30", "to": "06:00"})
    _question(ask, ALICE, _utc(10, 23, 1), monkeypatch)
    _send(ask, b, _utc(10, 23, 2))
    assert len(_payloads(ask, ALICE)) == 1
    _question(ask, ALICE, _utc(10, 23, 40), monkeypatch)
    assert len(_outbox(ask, ALICE)) == 1


def test_r8_no_setting_holds_a_reminder(ask, monkeypatch) -> None:  # noqa: F811
    """The member set the reminder, so no switch of Reach holds it. ``reminder_due``
    skips quiet hours anyway, so the settings that the check gets are recorded too:
    a check-back (``reminder_check``) reads the same line."""
    seen: list[Any] = []
    real = push_channel._held_back

    async def record(db: Any, row: Any, now: datetime, mine: Any = settings.DEFAULT) -> Any:
        seen.append(mine)
        return await real(db, row, now, mine)

    monkeypatch.setattr(push_channel, "_held_back", record)
    _set(ask, ask.p.org_b, ALICE, cap=0, brief=False,
         quiet={"from": "10:00", "to": "11:00"},
         channels={g: "none" for g in settings.GROUPS})
    _seed(ask, ALICE, _utc(10, 10, 30))
    _ticks(ask, _utc(10, 10, 31))
    [got] = _payloads(ask, ALICE)
    assert "haircut" in str(got) and seen == [settings.DEFAULT]


@pytest.mark.parametrize(("patch", "kind", "goes"), [
    ({}, push_message.DUE_SUMMARY, True),
    ({"brief": False}, push_message.DUE_SUMMARY, False),
    ({"channels": {"tasks": "whatsapp"}}, push_message.DUE_SUMMARY, False),
    ({"channels": {"email": "none"}}, push_message.DUE_SUMMARY, True),
    ({"brief": False}, push_message.GROUPS_SUMMARY, False),
])
def test_r8_no_brief_means_no_morning_push(ask, monkeypatch, patch, kind, goes) -> None:  # noqa: F811
    from gateway.reach import groups_push

    async def found(db: Any, row: Any, now: datetime, mine: Any) -> Any:
        return push_channel.Facts("read")

    monkeypatch.setattr(due_push, "read_facts", found)
    monkeypatch.setattr(groups_push, "read_facts", found)
    b = ask.p.org_b
    _set(ask, b, ALICE, **patch)

    async def plan() -> str | None:
        async with tenant_session(b) as db:
            return await outbox.plan_push(db, ALICE, kind=kind, signal_ids=[], key="sum:x",
                                          body="due", local_date=_utc(10, 8).date())
    assert _in_org(ask, b, plan)
    _send(ask, b, _utc(10, 8, 1))
    assert _why(ask, ALICE) == ["read" if goes else "turned_off"]


def test_r8_the_mail_push_follows_the_group_and_the_own_hours(mail, monkeypatch) -> None:  # noqa: F811
    b = mail.p.org_b
    planned = _message(mail)
    assert _plan(mail, monkeypatch, planned, _utc(10, 10))
    _set(mail, b, ALICE, channels={"email": "whatsapp"})
    with pytest.raises(mail_push.CannotNotify, match="turned off"):
        _plan(mail, monkeypatch, _message(mail), _utc(10, 10, 1))
    _send(mail, b, _utc(10, 10, 2))
    assert _payloads(mail, ALICE) == [] and _why(mail, ALICE) == ["turned_off"]

    _set(mail, b, ALICE, channels={"email": None}, cap=0,
         quiet={"from": "12:00", "to": "13:30"})
    with pytest.raises(mail_push.CannotNotify, match="quiet hours"):
        _plan(mail, monkeypatch, _message(mail, at=_utc(10, 11)), _utc(10, 12))
    # A one-time rule waits for the end of the own hours, not for the morning.
    monkeypatch.setattr(mail_push, "_ONCE_SQL", "SELECT true WHERE :r <> ''")
    late = _plan(mail, monkeypatch, _message(mail, at=_utc(10, 11)), _utc(10, 12))
    with mail.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT not_before FROM reach_outbox WHERE id = "
                              "CAST(:i AS uuid)"), {"i": late}).scalar_one() == _utc(10, 13, 30)
    # The limit of the interrupts does not count a mail that a rule asked for.
    assert _plan(mail, monkeypatch, _message(mail, at=_utc(10, 14)), _utc(10, 14))
    _send(mail, b, _utc(10, 14, 1))
    assert len(_payloads(mail, ALICE)) == 1


def test_r8_the_route_answers_the_session_member_only(ask, monkeypatch) -> None:  # noqa: F811
    """The real store under the real route body, for one address in two orgs."""
    from gateway.reach import routes

    monkeypatch.setattr(get_settings(), "reach_settings_orgs", "*")
    a, b = ask.p.org_a, ask.p.org_b
    _set(ask, b, ALICE, cap=0, quiet={"from": "23:00", "to": "06:30"},
         channels={"email": "app"}, brief_at="06:45")
    got = _in_org(ask, b, lambda: routes._settings_body(b, ALICE))
    assert got["effective"]["cap"] == 0 and got["effective"]["brief_at"] == "06:45"
    assert got["effective"]["quiet"] == {"from": "23:00", "to": "06:30"}
    assert got["effective"]["channels"]["email"] == "app"
    assert got["effective"]["channels"]["crm"] == "both"
    assert got["whatsapp"] == {"linked": False, "nudges": False}
    # Bob chose nothing: the defaults follow his day, 07 to 22.
    bob = _in_org(ask, b, lambda: routes._settings_body(b, BOB))
    assert set(bob["chosen"].values()) == {None}
    assert bob["effective"]["quiet"] == {"from": "22:00", "to": "07:00"}
    assert bob["effective"]["brief_at"] == "07:00" and bob["effective"]["cap"] == 3
    # Quiet hours over his morning move the brief, and the answer says the real time.
    _set(ask, b, BOB, quiet={"from": "06:00", "to": "11:00"})
    bob = _in_org(ask, b, lambda: routes._settings_body(b, BOB))
    assert bob["effective"]["brief_at"] == "11:00" and bob["chosen"]["brief_at"] is None
    other = _in_org(ask, a, lambda: routes._settings_body(a, ALICE))
    assert set(other["chosen"].values()) == {None}
