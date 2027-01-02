"""WN-2 (task 7153): the settings of a member, their routes and the WhatsApp pass.

Spec: ``project-docs/specs/proactive_reach.md`` §20.4. Hermetic, on the fakes of
``test_reach_loop``. The SQL and the pushes are in ``test_reach_settings_r8.py``,
and the phone link is in ``test_reach_settings_wa_r8.py``.

Mutations (R7), each red here: give a kind no group, read a cap of 0 as "no
choice", compare quiet hours with no wrap at midnight, send the title in
``_hidden_message``, drop ``settings.split`` from the pass or its log, or drop the
second read of the settings in ``loop._send_now``.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace

import pytest
from acb_auth import UserContext, UserRole, get_current_user
from acb_auth.permissions import EffectiveAccess
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.reach import classes, loop, plan, settings
from gateway.reach.item_link import item_url
from gateway.routes.shell import feed_rank

from tests.unit.test_reach_loop import (  # noqa: F401
    DAY,
    ME,
    NOW,
    ORG,
    card,
    no_brief_yet,
    world,
)

SECRET = "Salary of Meera"


def chose(**raw) -> settings.Settings:
    return settings.parse(raw)


def at(hour: int, minute: int = 0, day: int = 15) -> datetime:
    """A time in Kolkata, the zone of the member."""
    return datetime(2026, 10, day, hour, minute, tzinfo=DAY.tz)


# ── The groups ──────────────────────────────────────────────────────────────


def test_each_kind_that_can_reach_has_exactly_one_group() -> None:
    """A new kind is red here until somebody gives it a group. Without one, no
    switch of the member turns it off."""
    listed = [k for kinds in settings.GROUPS.values() for k in kinds]
    assert len(listed) == len(set(listed))
    reach = {k for k, c in classes.REACH_CLASS.items() if c != "none"}
    # The WhatsApp brief takes its cards by the group of the feed, not by the class.
    def in_brief(kind: str) -> bool:
        try:
            return any(feed_rank.group(kind, facts, NOW, NOW.date()) in plan.BRIEF_GROUPS
                       for facts in ({}, {"money": True}))
        except KeyError:  # planned: no provider gives a card of this kind yet
            return False

    shown = {k for k in classes.REACH_CLASS if k not in classes.OFF_WHATSAPP and in_brief(k)}
    assert set(listed) == (reach | shown) - settings.UNGROUPED


def test_the_route_takes_the_same_groups_and_channels() -> None:
    from typing import get_args

    from gateway.reach import routes

    assert get_args(routes.Group) == tuple(settings.GROUPS)
    assert get_args(routes.Channel) == settings.CHANNELS


# ── The stored object ───────────────────────────────────────────────────────


@pytest.mark.parametrize("raw", [
    {}, {"cap": 7}, {"cap": -1}, {"cap": True}, {"cap": "3"}, {"quiet": {"from": "22:00"}},
    {"quiet": {"from": "22:00", "to": "22:00"}}, {"brief_at": "25:00"}, {"brief_at": 7},
    {"channels": {"email": "sms", "nobody": "none"}}, {"channels": []}, {"hide": "yes"},
    {"brief": None}, {"paused_until": "2099-01-01T00:00:00+00:00"},
])
def test_a_null_and_a_bad_value_read_as_the_default(raw) -> None:
    assert settings.parse(raw) == settings.DEFAULT


def test_one_bad_key_does_not_cost_the_others() -> None:
    assert chose(cap=9, hide=True) == settings.Settings(hide=True)


def test_a_limit_of_zero_is_a_choice() -> None:
    assert chose(cap=0).daily_cap(3) == 0 and settings.DEFAULT.daily_cap(3) == 3


@pytest.mark.parametrize("choice,whatsapp,app", [
    ("whatsapp", True, False), ("app", False, True), ("both", True, True),
    ("none", False, False)])
def test_what_each_channel_choice_lets_through(choice, whatsapp, app) -> None:
    mine = chose(channels={"email": choice})
    assert mine.whatsapp(card("email:a:t1")) is whatsapp
    assert mine.app("needs_reply") is app
    # Another group, and a request that the member made, stay as they are.
    assert mine.whatsapp(card("tasks:1", "overdue")) and mine.app("overdue")
    assert mine.whatsapp(card("reach:1", "notify_me"))


@pytest.mark.parametrize("span,quiet,loud", [
    (("22:00", "07:00"), [(22, 0), (23, 59), (0, 0), (6, 59)], [(7, 0), (21, 59), (12, 0)]),
    (("12:00", "14:00"), [(12, 0), (13, 59)], [(11, 59), (14, 0), (23, 0)]),
])
def test_quiet_hours_in_the_zone_of_the_member(span, quiet, loud) -> None:
    mine = chose(quiet={"from": span[0], "to": span[1]})
    assert all(mine.in_quiet(DAY, at(*t).astimezone(UTC)) for t in quiet)
    assert not any(mine.in_quiet(DAY, at(*t).astimezone(UTC)) for t in loud)


def test_the_own_hours_replace_the_day_hours_and_a_day_off_stays_quiet() -> None:
    mine = chose(quiet={"from": "22:00", "to": "07:00"})
    assert settings.quiet_now(settings.DEFAULT, DAY, at(20), True)
    assert not settings.quiet_now(mine, DAY, at(20), True)
    assert settings.quiet_now(mine, DAY, at(12), False)


def test_the_next_end_of_quiet_hours() -> None:
    mine = chose(quiet={"from": "22:00", "to": "07:00"})
    assert mine.quiet_ends(DAY, at(23)) == at(7, day=16)
    assert mine.quiet_ends(DAY, at(1)) == at(7)
    assert settings.DEFAULT.quiet_ends(DAY, at(1)) is None


# ── The words with the details hidden ───────────────────────────────────────


def secret_card(n: int = 1, **kw) -> dict:
    facts = {"who": "Meera Shah", "waiting_since": (NOW - timedelta(minutes=5)).isoformat(),
             **kw.pop("facts", {})}
    return card(f"email:a:t{n}", title=SECRET, why="Asked about pay", facts=facts, **kw)


def request(own: bool, title: str, n: int = 1) -> dict:
    return card(f"reach:{n}", "notify_me", title=title, at=NOW.isoformat(),
                facts={"self": own, "body": f"body of {title}", "source": "email.rule",
                       "urgency": "normal"})


def test_no_text_names_a_sender_a_subject_or_a_reason() -> None:
    cards = [secret_card(1), secret_card(2)]
    texts = [
        plan.compose_brief(cards, "https://x.test", NOW.date(), now=NOW, hide=True),
        plan.compose_interrupt(cards, "https://x.test", now=NOW, hide=True),
        *plan.brief_params("Priya", cards, NOW.date(), NOW, hide=True),
        *plan.needs_you_params("Priya", cards, NOW, hide=True),
        plan.compose_interrupt([request(False, SECRET)], "https://x.test", now=NOW, hide=True),
    ]
    for text in texts:
        assert not any(word in text for word in ("Salary", "Meera", "pay", "body of")), text
    assert "2 things need you" in texts[0] and "2 things need you now" in texts[1]
    assert "https://x.test/" in texts[0] and "https://x.test/" in texts[1]
    # A parameter of a template is one line, and Meta refuses an empty one.
    assert all(t and "\n" not in t for t in texts[2:8])


def test_the_own_request_keeps_its_words_and_the_rest_is_a_count() -> None:
    own = request(True, "Vendor number")
    text, kept = plan.compose_message([own, secret_card()], "https://x.test", now=NOW, hide=True)
    assert "Vendor number" in text and "1 thing needs you now" in text
    assert SECRET not in text and len(kept) == 2
    # My Day has no card for a request of a rule, so its own line has the link.
    mail = {**request(False, SECRET, 2), "href": "/email?thread=t2"}
    text, kept = plan.compose_message([mail, secret_card()], "https://x.test", now=NOW, hide=True)
    assert "An email rule has a message for you: https://x.test/email?thread=t2" in text
    assert "1 thing needs you now" in text and SECRET not in text and len(kept) == 2
    flow = request(False, SECRET, 3)
    flow["facts"]["source"], flow["href"] = "workflow", ""
    text, _ = plan.compose_message([flow], "https://x.test", now=NOW, hide=True)
    assert "A workflow has a message for you. Its text is hidden" in text
    assert "My Day" not in text and SECRET not in text
    assert plan.compose_message([own], "https://x.test", now=NOW, hide=True) == \
        plan.compose_message([own], "https://x.test", now=NOW)


def test_the_links_of_the_items_and_the_hidden_details_together() -> None:
    """WN-4 gives each line a link, and WN-2 hides the lines. A hidden message
    has no line of a card, so it has no link of one. The line of a request
    carries the link of the item, and never the address of its page."""
    app, org = "https://x.test", "11111111-1111-4111-8111-111111111111"
    cards = [secret_card(1, href="/email?thread=t1"), secret_card(2, href="/email?thread=t2")]
    texts = [plan.compose_brief(cards, app, NOW.date(), now=NOW, hide=True, org=org),
             plan.compose_interrupt(cards, app, now=NOW, hide=True, org=org)]
    assert texts == [plan.compose_brief(cards, app, NOW.date(), now=NOW, hide=True),
                     plan.compose_interrupt(cards, app, now=NOW, hide=True)]
    mail = {**request(False, SECRET, 3), "href": "/email?email=INBOX.Legal%3A7"}
    nowhere = {**request(False, SECRET, 4), "href": ""}
    text, kept = plan.compose_message([mail, nowhere, cards[0]], app, now=NOW, hide=True, org=org)
    rows = text.splitlines()
    at_mail = rows.index("• An email rule has a message for you")
    assert rows[at_mail + 1] == item_url(app, org, mail["signal_id"])
    assert text.count("/open?item=") == 1 and "Legal" not in text and SECRET not in text
    assert "Its text is hidden" in text and len(kept) == 3
    # The member's own request keeps its words, and it has its link too.
    own = {**request(True, "Vendor number", 5), "href": "/notes"}
    text, _ = plan.compose_message([own, cards[0]], app, now=NOW, hide=True, org=org)
    assert "Vendor number" in text and item_url(app, org, own["signal_id"]) in text


# ── The pass of the loop ────────────────────────────────────────────────────


class TestThePass:
    async def _base(self, world) -> None:  # noqa: F811
        assert await loop.member_pass(ORG, ME) == "baseline"

    @pytest.mark.parametrize("choice", ["app", "none"])
    async def test_a_group_with_no_whatsapp_sends_nothing_and_never_bursts(
            self, world, choice) -> None:  # noqa: F811
        await self._base(world)
        world.cards = [card("email:a:t1")]
        world.mine = chose(channels={"email": choice})
        assert await loop.member_pass(ORG, ME) == "stay:1"
        world.mine = settings.DEFAULT
        assert await loop.member_pass(ORG, ME) == "nothing"
        assert world.sent.calls == []

    async def test_the_brief_leaves_out_a_group_with_no_whatsapp(self, world):  # noqa: F811
        await self._base(world)
        no_brief_yet(world)
        world.mine = chose(channels={"email": "app"})
        world.cards = [secret_card(), card("tasks:1", "overdue", title="Send the quote")]
        await loop.member_pass(ORG, ME)
        (call,) = world.sent.calls
        assert "Send the quote" in call["body"] and SECRET not in call["body"]

    async def test_the_limit_of_the_member_wins_over_the_default(self, world):  # noqa: F811
        await self._base(world)
        world.mine = chose(cap=1)
        world.cards = [card("email:a:t1")]
        assert await loop.member_pass(ORG, ME) == "interrupt:sent"
        world.now = NOW + timedelta(minutes=20)
        world.cards = [card("email:a:t1"), card("approvals:2", "approval")]
        assert await loop.member_pass(ORG, ME) == "capped"

    async def test_a_limit_of_zero_ends_the_urgent_allowance_too(self, world):  # noqa: F811
        budget = SimpleNamespace(sent=_zero, urgent=_zero, recent=_no)
        urgent = request(False, "Rule")
        urgent["facts"]["urgency"] = "urgent"
        own = request(True, "Mine")
        ready = await loop._ready_requests([urgent, own], quiet=False, budget=budget,
                                           mine=chose(cap=0))
        assert ready == [own]
        assert urgent in await loop._ready_requests([urgent], quiet=False, budget=budget,
                                                    mine=chose(cap=1))

    async def test_the_own_quiet_hours_bind(self, world):  # noqa: F811
        await self._base(world)
        world.mine = chose(quiet={"from": "13:00", "to": "14:00"})  # NOW is 13:30
        world.cards = [card("email:a:t1")]
        assert await loop.member_pass(ORG, ME) == "quiet"

    async def test_an_evening_message_goes_when_the_own_hours_allow_it(
            self, world):  # noqa: F811
        await self._base(world)
        world.now = at(20, 30)
        world.mine = chose(quiet={"from": "22:00", "to": "07:00"})
        world.cards = [card("approvals:1", "approval")]
        assert await loop.member_pass(ORG, ME) == "interrupt:sent"

    async def test_hide_details_hides_them_in_the_message_and_the_thread(
            self, world):  # noqa: F811
        await self._base(world)
        world.mine = chose(hide=True)
        world.cards = [secret_card()]
        assert await loop.member_pass(ORG, ME) == "interrupt:sent"
        (call,) = world.sent.calls
        assert "1 thing needs you now" in call["body"]
        assert SECRET not in str(call) and "Meera" not in str(call)
        assert SECRET not in str(world.outbox.rows)

    async def test_hide_details_hides_them_in_the_brief_and_its_template(
            self, world, monkeypatch):  # noqa: F811
        await self._base(world)
        no_brief_yet(world)
        monkeypatch.setattr(get_settings(), "reach_brief_template", "day")
        world.now, world.open, world.mine = at(9, 30), False, chose(hide=True)
        world.cards = [secret_card()]
        assert "brief:sent" in await loop.member_pass(ORG, ME)
        (call,) = world.sent.calls
        assert call["params"][-1] == plan.HIDDEN_LINE
        assert SECRET not in str(call) and "Meera" not in str(call)

    @pytest.mark.parametrize("links", ["", ORG])
    async def test_hide_details_hides_them_in_the_needs_you_template_and_its_row(
            self, world, monkeypatch, links):  # noqa: F811
        """The window is closed, so a template goes. Its parameters and the text
        that the outbox keeps beside it hold no detail."""
        await self._base(world)
        monkeypatch.setattr(get_settings(), "reach_needs_you_template", "needs_you")
        monkeypatch.setattr(get_settings(), "reach_link_orgs", links)
        world.open, world.mine, world.cards = False, chose(hide=True), [secret_card()]
        assert await loop.member_pass(ORG, ME) == "interrupt:sent"
        (call,) = world.sent.calls
        assert call["template"] and call["params"]
        for held in (str(call), str(world.outbox.rows)):
            assert SECRET not in held and "Meera" not in held and "/open?item=" not in held

    @pytest.mark.parametrize("links", ["", ORG])
    async def test_hide_details_hides_them_in_the_full_brief_after_a_template(
            self, world, monkeypatch, links):  # noqa: F811
        """A template brief goes first. The full brief of the first open window
        holds the count only, and a group with no WhatsApp is not in the count."""
        await self._base(world)
        no_brief_yet(world)
        monkeypatch.setattr(get_settings(), "reach_brief_template", "day")
        monkeypatch.setattr(get_settings(), "reach_link_orgs", links)
        world.now, world.open = at(9, 30), False
        world.mine = chose(hide=True, channels={"tasks": "app"})
        world.cards = [secret_card(), card("tasks:1", "overdue", title=SECRET)]
        assert "brief:sent" in await loop.member_pass(ORG, ME)
        world.now, world.open = at(9, 45), True
        assert "brief_full:sent" in await loop.member_pass(ORG, ME)
        full = world.sent.calls[1]["body"]
        assert "1 thing needs you" in full
        for held in (str(world.sent.calls), str(world.outbox.rows)):
            assert SECRET not in held and "Meera" not in held and "/open?item=" not in held

    async def test_a_setting_that_changes_before_the_send_stops_the_send(
            self, world, monkeypatch):  # noqa: F811
        """The member hides the details between the plan and the send. Nothing goes
        and nothing is logged, so the next pass sends the hidden text."""
        await self._base(world)
        world.cards = [secret_card()]
        reads = []

        async def of(org, member):
            reads.append(org)
            return settings.DEFAULT if len(reads) == 1 else chose(hide=True)

        monkeypatch.setattr(settings, "of", of)
        assert await loop.member_pass(ORG, ME) == "interrupt:settings_changed"
        assert world.sent.calls == []
        assert await loop.member_pass(ORG, ME) == "interrupt:sent"
        assert SECRET not in world.sent.calls[0]["body"]

    async def test_settings_that_cannot_be_read_send_nothing(
            self, world, monkeypatch):  # noqa: F811
        await self._base(world)
        world.cards = [card("email:a:t1")]

        async def of(org, member):
            raise RuntimeError("down")

        monkeypatch.setattr(settings, "of", of)
        assert await loop.member_pass(ORG, ME) == "state_failed"
        assert world.sent.calls == []


async def _zero() -> int:
    return 0


async def _no() -> bool:
    return False


class TestTheSeenRule:
    @pytest.fixture(autouse=True)
    def on(self, world, monkeypatch):  # noqa: F811
        monkeypatch.setattr(get_settings(), "reach_settings_orgs", ORG)

    async def test_a_card_that_the_member_saw_sends_no_interrupt(self, world):  # noqa: F811
        await loop.member_pass(ORG, ME)
        world.cards = [card("email:a:t1", state="seen"), card("approvals:1", "approval")]
        assert await loop.member_pass(ORG, ME) == "stay:1,interrupt:sent"
        assert "Reply to" not in world.sent.calls[0]["body"]

    async def test_a_new_card_of_an_unread_day_still_goes(self, world):  # noqa: F811
        await loop.member_pass(ORG, ME)
        world.cards = [card("email:a:t1")]
        assert await loop.member_pass(ORG, ME) == "interrupt:sent"

    async def test_with_the_flag_off_a_seen_card_goes_as_before(
            self, world, monkeypatch):  # noqa: F811
        monkeypatch.setattr(get_settings(), "reach_settings_orgs", "")
        await loop.member_pass(ORG, ME)
        world.cards = [card("email:a:t1", state="seen")]
        assert await loop.member_pass(ORG, ME) == "interrupt:sent"

    def test_a_block_that_starts_soon_and_an_urgent_card_still_go(self) -> None:
        assert settings.already_seen(card("email:a:t1", state="seen"))
        assert not settings.already_seen(card("calendar:1", "block_soon", state="seen"))
        assert not settings.already_seen({**request(True, "x"), "state": "seen"})


class TestTheBriefTime:
    async def _brief(self, world, when: datetime, **raw) -> str:  # noqa: F811
        if not await loop.outbox.has_log(ORG, ME):
            await loop.member_pass(ORG, ME)
            no_brief_yet(world)
        world.now, world.mine = when, chose(**raw)
        world.cards = [card("tasks:1", "overdue", title="Send the quote")]
        return await loop.member_pass(ORG, ME)

    async def test_the_brief_waits_for_the_own_time(self, world):  # noqa: F811
        assert await self._brief(world, at(9, 30), brief_at="10:00") == "nothing"
        assert await self._brief(world, at(10, 0), brief_at="10:00") == "brief:sent"
        # Once a day: a later change of the time sends no second one.
        assert await self._brief(world, at(12, 0), brief_at="11:00") == "nothing"

    async def test_a_time_before_the_day_start_is_for_that_date(
            self, world, monkeypatch):  # noqa: F811
        """At 07:30 the member's day is still yesterday. The brief says today, and
        it asks if TODAY is a working day."""
        from gateway.routes.shell import feed

        asked = []

        async def working(user, day):
            asked.append(day)
            return day == at(7).date()

        monkeypatch.setattr(feed, "_working_day", working)
        world.working = False  # yesterday was a day off
        assert await self._brief(world, at(7, 30), brief_at="07:30") == "brief:sent"
        assert asked == [at(7).date()]
        assert "Thu 15 Oct" in world.sent.calls[0]["body"]
        assert world.outbox.rows[-1]["local_date"] == at(7).date()
        # The start of the day brings no second brief of the same date.
        world.working = True
        assert await self._brief(world, at(9, 30)) == "nothing"

    async def _by_hand(self, world, when: datetime, monkeypatch, **raw) -> dict:  # noqa: F811
        """The real ``POST /reach/brief``, with the member's settings at *when*."""
        from gateway.reach import routes
        from gateway.routes.shell import feed

        async def working(user, day):
            return True

        monkeypatch.setattr(feed, "_working_day", working)
        assert await self._brief(world, when, brief=False) == "nothing"
        world.sent.calls.clear()
        world.now, world.mine = when, chose(**raw)
        user = UserContext(email=ME, role=UserRole.EMPLOYEE, organization_id=ORG)
        assert await routes.reach_brief_now(user) == {"state": "sent", "reason": None}
        world.outbox.rows[-1]["created_at"] = when
        return world.sent.calls[0]

    @pytest.mark.parametrize("is_open", [True, False])
    @pytest.mark.parametrize(("asked", "morning", "raw"), [
        (at(0, 10), at(8, 0), {"brief_at": "08:00"}),
        (at(7, 59), at(8, 0), {"brief_at": "08:00"}),
        # No own time: own quiet hours move the morning to 10:00.
        (at(9, 30), at(10, 0), {"quiet": {"from": "22:00", "to": "10:00"}}),
    ])
    async def test_a_brief_by_hand_before_the_morning_does_not_stop_it(
            self, world, monkeypatch, asked, morning, raw, is_open):  # noqa: F811
        """Task 7319. Mutation: give the row the date of the brief, and this is red."""
        # An open window takes free text, and only a closed one takes the template.
        monkeypatch.setattr(get_settings(), "reach_brief_template",
                            "" if is_open else "daily_brief")
        world.open = is_open
        call = await self._by_hand(world, asked, monkeypatch, **raw)
        assert "Thu 15 Oct" in call["body"]  # the words name the date of today
        assert await self._brief(world, morning, **raw) == "brief:sent"
        # One brief for the morning, and no full brief for the one before it.
        world.open = True
        full = "nothing" if is_open else "brief_full:sent"
        later = morning + timedelta(minutes=10)
        assert await self._brief(world, later, **raw) == full
        assert await self._brief(world, later, **raw) == "nothing"

    @pytest.mark.parametrize("is_open", [True, False])
    async def test_a_brief_by_hand_in_the_morning_is_the_one_of_the_day(
            self, world, monkeypatch, is_open):  # noqa: F811
        """Also when the member moves the time later, because the row keeps its date."""
        # An open window takes free text, and only a closed one takes the template.
        monkeypatch.setattr(get_settings(), "reach_brief_template",
                            "" if is_open else "daily_brief")
        world.open = is_open
        await self._by_hand(world, at(9, 31), monkeypatch, brief_at="09:30")
        assert await self._brief(world, at(9, 35), brief_at="09:30") == "nothing"
        assert await self._brief(world, at(11, 5), brief_at="11:00") == "nothing"

    @pytest.mark.parametrize("is_open", [True, False])
    @pytest.mark.parametrize(("asked", "before", "after"), [
        (at(9, 30), {"brief_at": "11:00"}, {"brief_at": "09:00"}),
        (at(10, 30), {"brief_at": "12:00"}, {}),
        (at(9, 40), {"quiet": {"from": "22:00", "to": "10:00"}}, {}),
    ])
    async def test_a_morning_moved_earlier_sends_no_second_brief(
            self, world, monkeypatch, asked, before, after, is_open):  # noqa: F811
        """The member finds 11:00 too late: they ask at 09:30, and set 09:00."""
        monkeypatch.setattr(get_settings(), "reach_brief_template",
                            "" if is_open else "daily_brief")
        world.open = is_open
        await self._by_hand(world, asked, monkeypatch, **before)
        assert await self._brief(world, asked + timedelta(minutes=2), **after) == "nothing"
        # The template named one item, so the full brief still follows it.
        world.open = True
        later = asked + timedelta(minutes=9)
        assert await self._brief(world, later, **after) == (
            "nothing" if is_open else "brief_full:sent")

    async def test_a_late_time_has_its_own_three_hours(self, world):  # noqa: F811
        assert await self._brief(world, at(21, 0), brief_at="20:00") == "brief:sent"

    async def test_no_brief_when_the_member_turned_it_off(self, world):  # noqa: F811
        assert await self._brief(world, at(9, 30), brief=False) == "nothing"
        assert world.sent.calls == []

    async def test_own_quiet_hours_hold_the_brief_until_they_end(self, world):  # noqa: F811
        quiet = {"from": "22:00", "to": "10:00"}
        assert await self._brief(world, at(9, 30), quiet=quiet) == "nothing"
        assert await self._brief(world, at(10, 0), quiet=quiet) == "brief:sent"

    async def test_quiet_hours_over_the_whole_day_move_the_brief_and_keep_it(
            self, world):  # noqa: F811
        """The day is 09:00 to 18:00. "Not while I work" gives the brief at 18:00."""
        quiet = {"from": "08:00", "to": "18:00"}
        assert await self._brief(world, at(17, 59), quiet=quiet) == "nothing"
        assert await self._brief(world, at(18, 0), quiet=quiet) == "brief:sent"

    async def test_the_template_hours_start_at_the_end_of_quiet_hours(
            self, world, monkeypatch):  # noqa: F811
        """With a closed window, only the template can carry the brief."""
        monkeypatch.setattr(get_settings(), "reach_brief_template", "daily_brief")
        quiet = {"from": "22:00", "to": "12:30"}
        world.open = False
        assert await self._brief(world, at(12, 0), quiet=quiet) == "nothing"
        assert await self._brief(world, at(12, 35), quiet=quiet) == "brief:sent"

    async def test_quiet_hours_that_end_early_do_not_wake_a_day_off(
            self, world, monkeypatch):  # noqa: F811
        """At 07:30 the feed still has the date of yesterday. The day starts at 09:00."""
        from gateway.routes.shell import feed

        today = {"working": False}

        async def working(user, day):
            assert day == at(7).date()
            return today["working"]

        monkeypatch.setattr(feed, "_working_day", working)
        await loop.member_pass(ORG, ME)
        world.mine = chose(quiet={"from": "22:00", "to": "07:00"}, brief=False)
        world.now, world.working = at(7, 30), True  # yesterday was a working day
        fresh = {"waiting_since": at(7, 20).isoformat()}
        world.cards = [card("email:a:t1", facts=fresh)]
        assert await loop.member_pass(ORG, ME) == "quiet"
        world.cards = [card("email:a:t2", facts=fresh)]
        today["working"], world.working = True, False  # as a Sunday, then a Monday
        assert await loop.member_pass(ORG, ME) == "interrupt:sent"

    def test_a_time_before_midnight_keeps_its_hours_after_it(self) -> None:
        mine = chose(brief_at="23:59")
        for now, due in ((at(23, 58), False), (at(23, 59), True), (at(0, 5, day=16), True),
                         (at(3, 0, day=16), False)):
            own = settings.brief_span(mine, DAY, now, 3)
            assert (plan.brief_date(DAY, now, True, own) == at(1).date()) is due, now
            assert plan.brief_morning(DAY, now, own) is due, now

    def test_an_own_time_wins_over_quiet_hours(self) -> None:
        mine = chose(brief_at="06:00", quiet={"from": "22:00", "to": "07:00"})
        own = settings.brief_span(mine, DAY, at(6, 5), 3)
        assert plan.brief_date(DAY, at(6, 5), True, own) == at(6).date()
        assert plan.brief_morning(DAY, at(8, 59), own)
        assert not plan.brief_morning(DAY, at(9, 0), own)
        assert time(6) == mine.brief_at


# ── The routes ──────────────────────────────────────────────────────────────


def _client(email: str = ME, org: str = ORG) -> TestClient:
    from gateway.reach.routes import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=org,
        access=EffectiveAccess(role_granted=frozenset({"feature:chat"})))
    return TestClient(app)


def test_with_the_flag_off_the_pane_hides_and_a_write_is_404() -> None:
    assert _client().get("/reach/settings").json() == {"available": False}
    assert _client().put("/reach/settings", json={"cap": 1}).status_code == 404


@pytest.mark.parametrize("body", [
    {"cap": 7}, {"cap": -1}, {"cap": True}, {"cap": "2"}, {"cap": 1.5},
    {"quiet": {"from": "22:00", "to": "22:00"}}, {"quiet": {"from": "22:00"}},
    {"quiet": {"from": "9", "to": "10:00"}}, {"brief_at": "24:00"}, {"brief": "no"},
    {"channels": {"email": "sms"}}, {"channels": {"payroll": "app"}},
    {"member": "other@reach.test"}, {"organization_id": ORG}, {"paused_until": "x"},
    {"nudges": True}, {"hide": 1},
])
def test_the_route_refuses_a_bad_value_and_each_other_key(monkeypatch, body) -> None:
    """No member, no org, no pause and no consent goes in through here (R5, WN-1)."""
    monkeypatch.setattr(get_settings(), "reach_settings_orgs", "*")

    async def change(*a):
        raise AssertionError("nothing may be stored")

    monkeypatch.setattr(settings, "change", change)
    assert _client().put("/reach/settings", json=body).status_code == 422


def test_the_route_stores_only_the_keys_that_came(monkeypatch) -> None:
    from gateway.reach import routes

    monkeypatch.setattr(get_settings(), "reach_settings_orgs", "*")
    got = []

    async def change(org, uid, patch):
        got.append((org, uid, patch))

    async def answer(org, email):
        return {"available": True}

    monkeypatch.setattr(settings, "change", change)
    monkeypatch.setattr(routes, "_settings_body", answer)
    body = {"cap": 0, "quiet": {"from": "22:00", "to": "07:00"}, "brief_at": None,
            "channels": {"email": "app", "crm": None}}
    assert _client().put("/reach/settings", json=body).status_code == 200
    assert got == [(ORG, ME, body)]
