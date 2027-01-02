"""NDG-6 (task 7008): the rules of the pause, its routes and the WhatsApp pass.

Spec: ``project-docs/specs/proactive_reach.md`` §19.4. Hermetic. The SQL is in
``test_reach_pause_r8.py``. Mutations (R7), each red here: a cap of 24 or
28 hours, drop the cap in ``active_until``, count "tomorrow" from midnight, let
``PauseBody`` take a time, or drop the pause branch of ``loop.member_pass``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from acb_common import get_settings
from gateway.reach import loop, pause, push_message

from tests.unit import test_reach_loop as reach_loop
from tests.unit.test_reach_loop import (  # noqa: F401
    ME,
    ORG,
    OTHER,
    card,
    no_brief_yet,
    world,
)

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 29, 8, 0, tzinfo=UTC)  # 13:30 in Kolkata


@pytest.mark.parametrize("length,minutes", [("30m", 30), ("1h", 60), ("2h", 120)])
def test_a_span_ends_after_its_minutes(length, minutes) -> None:
    assert pause.end_of(length, NOW, IST) == NOW + timedelta(minutes=minutes)


@pytest.mark.parametrize("local,end", [
    ((29, 13, 30), (30, 9, 0)),
    ((29, 23, 59), (30, 9, 0)),
    ((29, 0, 30), (29, 9, 0)),   # after midnight, the morning that comes next
    ((29, 4, 59), (29, 9, 0)),
    ((29, 5, 0), (30, 9, 0)),    # the longest one, 28 hours
    ((29, 6, 0), (30, 9, 0)),    # the words of the menu hold (task 7285)
])
def test_tomorrow_is_nine_in_the_zone_of_the_member(local, end) -> None:
    at = datetime(2026, 12, *local, tzinfo=IST)
    assert pause.end_of("tomorrow", at, IST) == datetime(2026, 12, *end, tzinfo=IST)


@pytest.mark.parametrize("local", [(24, 5, 0), (24, 8, 59)])
def test_tomorrow_is_nine_also_when_the_clocks_go_back(local) -> None:
    """In Berlin the night to 2026-10-25 has one more hour, so it is 29 hours. A
    read of the stored end keeps it."""
    berlin = ZoneInfo("Europe/Berlin")
    # In UTC, as the route sends it. A sum on a local time counts the wall clock.
    at = datetime(2026, 10, *local, tzinfo=berlin).astimezone(UTC)
    end = pause.end_of("tomorrow", at, berlin)
    assert end.astimezone(berlin).isoformat() == "2026-10-25T09:00:00+01:00"
    assert pause.active_until({pause.KEY: end.isoformat()}, at) == end


@pytest.mark.parametrize("raw", [None, 5, "", "soon", "2026-12-29T09:00:00",
                                 "2026-12-29T08:00:00+00:00"])
def test_a_value_that_is_no_running_pause_holds_nothing(raw) -> None:
    assert pause.active_until({pause.KEY: raw}, NOW) is None


def test_a_stored_time_past_the_cap_ends_at_the_cap() -> None:
    assert pause.active_until({pause.KEY: "2099-01-01T00:00:00+00:00"}, NOW) == (
        NOW + timedelta(hours=29))


def test_what_a_pause_holds() -> None:
    assert pause.holds(push_message.INTERRUPT, "interrupt:1")
    for kind in push_message.SUMMARIES:
        assert pause.holds(kind, "due:1")
    assert not pause.holds(push_message.INTERRUPT, "mail:1")
    for kind in push_message.KINDS:
        assert not pause.holds(kind, "reminder:1")


class TestTheWhatsAppPass:
    async def test_a_pause_holds_the_interrupt_and_the_end_sends_one(self, world, monkeypatch):  # noqa: F811
        on = {"paused": False}

        async def paused(org, member, now):
            return on["paused"]

        monkeypatch.setattr(pause, "paused", paused)
        await loop.member_pass(ORG, ME)
        on["paused"] = True
        world.cards = [card("email:a:t1")]
        assert await loop.member_pass(ORG, ME) == "paused"
        world.cards = [card("email:a:t1"), card("email:a:t2")]
        assert await loop.member_pass(ORG, ME) == "paused"
        assert world.sent.calls == []
        on["paused"] = False
        assert await loop.member_pass(ORG, ME) == "interrupt:sent"
        assert len(world.sent.calls) == 1

    async def test_a_pause_holds_the_morning_brief(self, world, monkeypatch):  # noqa: F811
        async def paused(org, member, now):
            return True

        await loop.member_pass(ORG, ME)
        no_brief_yet(world)
        monkeypatch.setattr(pause, "paused", paused)
        world.cards = [card("email:a:t1")]
        assert await loop.member_pass(ORG, ME) == "paused"
        assert world.sent.calls == []

    async def test_no_yes_comes_before_the_pause(self, world, monkeypatch):  # noqa: F811
        """A member who sent STOP during a pause: the items are closed, not held. So a
        later yes and the end of the pause bring no old item (§20.3)."""
        on = {"paused": False}

        async def paused(org, member, now):
            return on["paused"]

        monkeypatch.setattr(pause, "paused", paused)
        await loop.member_pass(ORG, ME)
        on["paused"], world.yes = True, False
        world.cards = [card("email:a:t1")]
        assert await loop.member_pass(ORG, ME) == "no_consent"
        on["paused"], world.yes = False, True
        assert await loop.member_pass(ORG, ME) == "nothing"
        assert world.sent.calls == []

    async def test_the_alert_before_each_block_still_goes(self, world, monkeypatch):  # noqa: F811
        """The member turned that alert on, and after the pause it says nothing."""
        async def paused(org, member, now):
            return True

        monkeypatch.setattr(pause, "paused", paused)
        await reach_loop.TestTheRuleAndTheSetting()._on(world, monkeypatch)
        soon = card("calendar:1", "block_soon", facts={"minutes": 10}, title="Design review",
                    at=reach_loop.NOW.isoformat())
        world.cards = [soon, card("approvals:1", "approval", title="Refund")]
        assert await loop.member_pass(ORG, ME) == "paused"
        world.outbox.notify = True
        assert await loop.member_pass(ORG, ME) == "paused,interrupt:sent"
        (call,) = world.sent.calls
        assert "Design review" in call["body"] and "Refund" not in call["body"]

    async def test_a_card_that_another_rule_let_in_waits(self, world, monkeypatch):  # noqa: F811
        """The folded ``block_soon`` marks the card. The rule of the card decides."""
        async def paused(org, member, now):
            return True

        monkeypatch.setattr(pause, "paused", paused)
        await reach_loop.TestTheRuleAndTheSetting()._on(world, monkeypatch)
        world.outbox.notify = True
        ask = card("agent_asks:1", "agent_asks", title="Refund")
        monkeypatch.setattr(loop.exceptions, "with_notify", lambda cards, on: [
            {**c, "facts": {**(c.get("facts") or {}), "notify_me": True}} for c in cards])
        world.cards = [ask]
        assert await loop.member_pass(ORG, ME) == "paused"
        assert world.sent.calls == []


class TestThePauseRoutes:
    @pytest.fixture
    def kept(self, world, monkeypatch):  # noqa: F811
        monkeypatch.setattr(get_settings(), "reach_pause_orgs", ORG)
        kept: dict = {}

        async def store_pause(org, member, length, now):
            kept[(org, member)] = pause.end_of(length, now, IST) if length else None

        async def read_pause(org, member, now):
            return kept.get((org, member)), IST

        monkeypatch.setattr(pause, "store_pause", store_pause)
        monkeypatch.setattr(pause, "read_pause", read_pause)
        return kept

    def test_the_member_pauses_and_resumes(self, kept) -> None:
        client = reach_loop.TestTheRoutes()._client(ME, ORG)
        got = client.put("/reach/pause", json={"length": "1h"}).json()
        assert got["available"] is True and got["paused_until"].endswith("+05:30")
        assert list(kept) == [(ORG, ME)]
        assert client.get("/reach/pause").json() == got
        assert client.put("/reach/pause", json={"length": None}).json()["paused_until"] is None

    @pytest.mark.parametrize("body", [
        {}, {"length": "3h"}, {"length": "2099-01-01T00:00:00Z"},
        {"length": "1h", "member": "other@reach.test"}, {"length": "1h", "until": "x"}])
    def test_the_body_holds_only_the_name_of_a_length(self, kept, body) -> None:
        assert reach_loop.TestTheRoutes()._client(ME, ORG).put("/reach/pause", json=body).status_code == 422
        assert kept == {}

    def test_an_org_off_the_flag_reads_unavailable_and_writes_nothing(self, kept) -> None:
        client = reach_loop.TestTheRoutes()._client(ME, OTHER)
        assert client.get("/reach/pause").json() == {"available": False, "paused_until": None}
        assert client.put("/reach/pause", json={"length": "1h"}).status_code == 404
        assert kept == {}
