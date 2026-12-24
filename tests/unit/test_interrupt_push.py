"""PUSH-ASK (task 4960): the interrupt push, with no database.

Spec: ``project-docs/specs/calendar_events_reminders.md`` §10.5. The SQL is in
``test_interrupt_push_r8.py`` (R8).

**The mutations (R7).** Each one turned the named test red.

* U1. ``interrupt_push.push_allowed``: answer True.
  ``TestTheFlagOff.test_a_plan_with_the_flag_off_runs_no_statement``.
* U2. ``interrupt_push.push_allowed``: drop the flag and keep ``push_on``.
  ``TestTheFlagOff.test_notify_with_the_flag_off_plans_nothing``.
* U3. ``classes.REACH_CLASS``: ``decision`` at ``brief``.
  ``TestTheKinds.test_the_pushed_kinds_are_the_interrupt_kinds``.
* U4. ``push_message.build_interrupt``: the title when hidden.
  ``TestTheMessage.test_hidden_holds_no_task_text``.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from gateway.reach import classes, interrupt_push, outbox, push_channel, push_message
from gateway.reach import flags as reach_flags
from gateway.routes.projects import notifications

ORG = "11111111-1111-4111-8111-111111111111"
NID = "22222222-2222-4222-8222-222222222222"
TASK = "33333333-3333-4333-8333-333333333333"


class _NoDb:
    """A session that records and fails each use. The flag-off path must not
    touch it. The plan catches each fault, so a test reads ``used``."""

    def __init__(self) -> None:
        self.used: list[str] = []

    def __getattr__(self, name: str) -> Any:
        self.used.append(name)
        raise AssertionError(f"the flag-off path used the session: {name}")


class TestTheFlagOff:
    @pytest.fixture(autouse=True)
    def _push_on(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "web_push_enabled", True)
        monkeypatch.setattr(push_channel, "push_on", lambda: True)
        monkeypatch.setattr(interrupt_push, "current_tenant", lambda: ORG)

    @pytest.mark.parametrize("raw", ["", "another-org"])
    def test_a_plan_with_the_flag_off_runs_no_statement(self, monkeypatch, raw):
        monkeypatch.setattr(get_settings(), "push_interrupts_orgs", raw)
        db = _NoDb()
        got = asyncio.run(interrupt_push.plan_bell_push(
            db, member="a@x.test", bell_kind="agent_question", notification_id=NID))
        assert got is None and db.used == []

    def test_notify_with_the_flag_off_plans_nothing(self, monkeypatch):
        """``notify`` writes its bell row as before, and plans no push."""
        monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "")
        inserted: list[dict[str, Any]] = []

        async def insert_row(db: Any, table: str, values: dict[str, Any]) -> Any:
            inserted.append(values)
            return SimpleNamespace(id=NID)

        async def deliverable(db: Any, who: list[str], task_id: str) -> list[str]:
            return who

        async def plan_push(*a: Any, **k: Any) -> str:
            raise AssertionError("the flag is off, so no push may be planned")

        monkeypatch.setattr(notifications, "insert_row", insert_row)
        monkeypatch.setattr(notifications, "deliverable", deliverable)
        monkeypatch.setattr(outbox, "plan_push", plan_push)
        db = _NoDb()
        got = asyncio.run(notifications.notify(
            db, recipients=["a@x.test"], kind="agent_question", task_id=TASK,
            actor_id="mcp:helper", excerpt="Q?"))
        assert got == {"notified": ["a@x.test"], "skipped": []}
        assert db.used == []
        assert [v["kind"] for v in inserted] == ["agent_question"]

    def test_push_off_shuts_the_gate_even_with_the_flag_on(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "*")
        monkeypatch.setattr(push_channel, "push_on", lambda: False)
        assert interrupt_push.push_allowed(ORG) is False
        db = _NoDb()
        got = asyncio.run(interrupt_push.plan_bell_push(
            db, member="a@x.test", bell_kind="agent_question", notification_id=NID))
        assert got is None and db.used == []

    def test_a_kind_that_does_not_interrupt_plans_nothing(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "*")
        for kind in ("comment", "nudge", "unknown"):
            db = _NoDb()
            assert asyncio.run(interrupt_push.plan_bell_push(
                db, member="a@x.test", bell_kind=kind, notification_id=NID)) is None
            assert db.used == []


class TestTheKinds:
    def test_the_pushed_kinds_are_the_interrupt_kinds(self):
        assert frozenset({"agent_question", "decision", "assigned", "mention"}) \
            == interrupt_push.PUSHED
        for kind in interrupt_push.PUSHED:
            assert interrupt_push.bell_class(kind) == "interrupt"
        assert interrupt_push.bell_class("comment") == "none"

    def test_the_card_kinds_are_rows_of_the_class_table(self):
        for card in interrupt_push.CARD_KIND.values():
            assert card in classes.REACH_CLASS

    def test_notify_offers_each_pushed_kind(self):
        assert notifications._PUSHED_KINDS == interrupt_push.PUSHED
        assert set(notifications._PUSHED_KINDS) <= set(notifications.NOTIFICATION_KINDS)

    def test_each_pushed_kind_has_its_words(self):
        assert set(push_message.INTERRUPT_WORDS) == interrupt_push.PUSHED

    def test_the_key_names_the_bell_row(self):
        key = interrupt_push.dedupe_key(NID)
        assert key == f"interrupt:{NID}"
        assert interrupt_push.parse_key(key) == NID
        assert interrupt_push.parse_key("interrupt:not-a-uuid") is None
        assert interrupt_push.parse_key(f"reminder:{NID}:{NID}") is None


class TestTheClassRules:
    def test_the_cap_is_the_interrupt_cap(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "reach_daily_cap", 5)
        assert push_channel.cap_of(push_message.INTERRUPT) == reach_flags.daily_cap() == 5

    def test_it_never_breaks_quiet_hours(self):
        assert push_message.INTERRUPT not in classes.REACH_CLASS
        assert classes.REACH_CLASS.get(push_message.INTERRUPT) != "urgent"

    def test_the_ttl(self):
        assert push_message.ttl_of(push_message.INTERRUPT) == push_message.INTERRUPT_TTL_S


class TestTheMessage:
    def _build(self, **kw: Any) -> Any:
        args: dict[str, Any] = {"notification_id": NID, "task_id": TASK,
                                "task_title": "Ship  the\nAcme deal", "org_name": "Acme",
                                "hide_details": False, "org_id": ORG}
        args.update(kw)
        return push_message.build_interrupt("agent_question", **args)

    def test_shown(self):
        msg = self._build()
        data = json.loads(msg.payload())
        assert data == {"title": "Ship the Acme deal",
                        "body": "An agent asked you a question · Acme",
                        "url": f"/projects?task={TASK}&org={ORG}", "tag": f"interrupt-{NID}",
                        "renotify": True}
        assert msg.ttl == push_message.INTERRUPT_TTL_S

    def test_hidden_holds_no_task_text(self):
        data = json.loads(self._build(hide_details=True).payload())
        assert data["title"] == push_message.HIDDEN_INTERRUPT_TITLE
        assert data["body"] == "Acme"
        assert "Acme deal" not in json.dumps(data)

    def test_a_long_title_is_cut(self):
        title = json.loads(self._build(task_title="x" * 200).payload())["title"]
        assert len(title) == push_message.TITLE_CLIP and title.endswith("…")

    def test_an_unknown_kind_raises(self):
        with pytest.raises(KeyError):
            push_message.build_interrupt("comment", notification_id=NID, task_id=TASK,
                                         task_title="t", org_name="o", hide_details=False,
                                         org_id=ORG)
