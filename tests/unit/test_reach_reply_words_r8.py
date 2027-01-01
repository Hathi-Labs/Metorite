"""WN-4 part B, R8: LATER and FEWER as a reply to a nudge, on a REAL Postgres
with FORCE RLS as the app role, with two organizations
(``proactive_reach.md`` §20.9, task 7155).

Both real doors run: the webhook of the bot of Metorite, and the sealed door of the
linked number of a company. The real pass of Reach plans and sends each nudge. The
two senders are local fakes, so nothing leaves the machine.

The day of each member runs from 09:00 to 18:00 in a zone where it is about 10:00
now. So "later today" is 3 hours from now, at each hour that this file runs.

Mutations, each red here (commit first, restore with git after):

* in ``outbox._NUDGE_SQL`` drop the member predicate:
  ``test_only_a_reply_to_a_nudge_of_that_member_counts``;
* in ``outbox._REMIND_SQL`` drop ``_NOT_AGAIN``:
  ``test_later_moves_the_card_and_sends_one_more_message``;
* in ``inbound._handle_nudge_reply`` read the current link only:
  ``test_the_company_of_the_nudge_gets_the_answer``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_common import get_settings
from fastapi import FastAPI
from gateway.reach import consent, loop, outbox, plan, replies, requests, settings, team_number
from gateway.routes.shell import feed, state
from gateway.routes.whatsapp_channel import inbound

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_wa_direct_r8 import (  # noqa: F401  (fixtures used by name)
    _DB_GATE,
    _change,
    _email,
    _link,
    _live,
    _phone,
    _post,
    _run_admin,
    _say,
    _seed_link,
    _seed_member,
    _settle,
    app_engine,
    bot,
    granted,
    promoted,
    wa,
)

pytestmark = _DB_GATE
BOTH = pytest.mark.parametrize("path", ["bot", "company"])


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_reach_reply_words_r8.py" in r8_lists.must_run()


def _card(n: int, title: str = "Refund") -> dict[str, Any]:
    return {"signal_id": f"approvals:{n}", "app": "approvals", "kind": "approval",
            "group": "needs_you", "score": 50, "title": f"{title} {n}", "facts": {},
            "fingerprint": f"fp{n:06d}", "at": None, "why": "Why."}


@pytest.fixture()
def w(wa: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    now = datetime.now(UTC)
    ahead = (10 - now.hour + 12) % 24 - 12  # the zone where the hour is 10 now
    day = state.Day(ZoneInfo(f"Etc/GMT{-ahead:+d}"), 9, 18,
                    working_days=frozenset(range(1, 8)))
    s = get_settings()
    for name, value in (("reach_enabled", True), ("reach_orgs", f"{wa.a},{wa.b}"),
                        ("reach_members", f"{wa.asha},{wa.ben}"), ("reach_daily_cap", 6),
                        ("reach_link_orgs", "*"), ("reach_needs_you_template", ""),
                        ("reach_brief_template", "")):
        monkeypatch.setattr(s, name, value)
    monkeypatch.setattr(state, "STATE_TIMEOUT_S", 60.0)
    wa.cards, wa.day, wa.now, wa.working = [], day, now, True

    async def hours(_user: Any, _db: Any) -> state.Day:
        return day

    async def working_days(_db: Any, _user: Any) -> frozenset[int]:
        return day.working_days

    async def working_day(_user: Any, _on: Any) -> bool:
        return wa.working

    async def snapshot(_org: str, user: Any, at: datetime | None = None) -> loop.Snapshot:
        got = await state.apply_state(user, [dict(c) for c in wa.cards], at)
        assert got.ok
        return loop.Snapshot(got.cards, at, day, wa.working)

    async def no_brief(*_a: Any, **_kw: Any) -> tuple[None, str]:
        return None, "none"

    monkeypatch.setattr(state, "_hours", hours)
    monkeypatch.setattr(state, "_working_days", working_days)
    monkeypatch.setattr(feed, "_working_day", working_day)
    monkeypatch.setattr(loop, "snapshot", snapshot)
    monkeypatch.setattr(loop, "_brief_step", no_brief)
    return wa


# ── What a test does ────────────────────────────────────────────────────────


class Line:
    """One member with one phone, on one of the two numbers."""

    def __init__(self, w: Any, path: str) -> None:
        self.w, self.path, self.org, self.member = w, path, w.a, w.asha
        self.phone = self.lid = ""

    async def open(self) -> Line:
        if self.path == "company":
            self.phone, self.lid = await _link(self.w)
        else:
            self.phone = _phone()
            _seed_link(self.w.p.admin_engine, org=self.org, email=self.member,
                       phone=self.phone)
        await self.say("START")
        assert await consent.consented(self.org, self.member, self.phone)
        assert await loop.member_pass(self.org, self.member, self.w.now) == "baseline"
        self.clear()
        return self

    def clear(self) -> None:
        self.w.svc.directs.clear()
        self.w.bot.sent.clear()

    def got(self) -> list[str]:
        """Each text that the phone got since the last look."""
        out = [a["text"] for _, a in self.w.svc.directs] + [t for _, t in self.w.bot.sent]
        self.clear()
        return out

    async def say(self, words: str, *, to: str | None = None, mid: str | None = None,
                  forwarded: bool = False) -> None:
        if self.path == "company":
            got = await _say(self.w, words, phone=self.phone, lid=self.lid, reply_to=to,
                             mid=mid, forwarded=forwarded)
            assert got.status == 200
            return
        await _hook(self.w, self.phone, words, to=to, mid=mid, forwarded=forwarded)

    async def run(self, minutes: int = 0) -> str:
        return await loop.member_pass(self.org, self.member,
                                      self.w.now + timedelta(minutes=minutes))

    async def nudge(self, *cards: dict[str, Any]) -> str:
        """The pass sends one nudge about *cards*. Gives its id at WhatsApp."""
        self.w.cards = list(cards)
        assert await self.run() == "interrupt:sent"
        [body] = self.got()
        assert body.endswith(plan.WORDS_HINT)
        return _rows(self.w, self.member)[-1].provider_message_id


async def _hook(w: Any, phone: str, words: str, *, to: str | None = None,
                mid: str | None = None, forwarded: bool = False) -> None:
    from gateway.routes.whatsapp.transport.webhook import receive_webhook

    change = _change(phone, words, mid)
    change["value"]["messages"][0]["timestamp"] = str(int(datetime.now(UTC).timestamp()) + 1)
    context = {**({"id": to, "from": "919800000000"} if to else {}),
               **({"forwarded": True} if forwarded else {})}
    if context:
        change["value"]["messages"][0]["context"] = context
    app = FastAPI()
    app.post("/whatsapp/webhook")(receive_webhook)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://gateway.test") as client:
        assert (await _post(client, change)).status_code == 200
    await _settle(w)


def _rows(w: Any, member: str, org: str | None = None) -> list[Any]:
    return _run_admin(w.p, "SELECT id::text, dedupe_key, state, remind_at, feedback, "
                           "feedback_at, provider_message_id, cards FROM reach_outbox WHERE "
                           "organization_id = CAST(:o AS uuid) AND member_email = :m "
                           "ORDER BY created_at, id", o=org or w.a, m=member)


def _state(w: Any, member: str, org: str | None = None) -> dict[str, tuple[Any, ...]]:
    return {r[0]: tuple(r[1:]) for r in _run_admin(
        w.p, "SELECT signal_id, state, snoozed_until, not_useful_at FROM my_day_card_state "
             "WHERE organization_id = CAST(:o AS uuid) AND member_email = :m",
        o=org or w.a, m=member)}


async def _seed_nudge(w: Any, org: str, member: str, *, kind: str = "interrupt",
                      n: int = 1) -> str:
    """One sent row, as ``loop._send_now`` writes it. Gives its id at WhatsApp."""
    card = {**_card(n), "state_fp": state.state_fp(f"approvals:{n}", {})}
    out = f"wamid.seed.{uuid.uuid4().hex}"
    row = await outbox.plan(org, member, kind=kind, signal_ids=[card["signal_id"]],
                            key=uuid.uuid4().hex, body="x", local_date=w.now.date(),
                            cards=plan.stored_cards([card]))
    assert row is not None
    await outbox.finish(org, row, state="sent", regime="free_text", provider_message_id=out)
    return out


# ── LATER ───────────────────────────────────────────────────────────────────


@BOTH
async def test_later_moves_the_card_and_sends_one_more_message(w: Any, path: str) -> None:
    async with _live(w):
        line = await Line(w, path).open()
        first = await line.nudge(_card(1), _card(2))
        await line.say(" Later ", to=first)
        [answer] = line.got()
        assert answer.startswith("OK. It is back in My Day at 1") and "one more time" in answer
        cards = _state(w, line.member)
        assert {s[0] for s in cards.values()} == {"snoozed"} and len(cards) == 2
        until = cards["approvals:1"][1]
        assert timedelta(hours=2, minutes=55) < until - w.now < timedelta(hours=3, minutes=5)
        assert _rows(w, line.member)[0].remind_at == until
        assert w.bot.agent.calls == [], "the word went to the model"

        # Before that time nothing goes. Then the open card goes, and not the closed one.
        assert await line.run(60) == "nothing"
        w.cards = [_card(2)]
        assert await line.run(190) == "again:sent"
        [again] = line.got()
        assert "Refund 2" in again and "Refund 1" not in again
        assert await line.run(240) == "nothing"

        # A LATER on either message now moves the card only.
        second = _rows(w, line.member)[1].provider_message_id
        for quoted in (first, second):
            await line.say("LATER", to=quoted)
            [answer] = line.got()
            assert "I do not send it here again" in answer
        assert await line.run(400) == "nothing"
        assert line.got() == [] and len(_rows(w, line.member)) == 2


@BOTH
async def test_a_second_later_before_the_message_moves_its_time(w: Any, path: str) -> None:
    async with _live(w):
        line = await Line(w, path).open()
        first = await line.nudge(_card(1))
        await line.say("later", to=first)
        before = _rows(w, line.member)[0].remind_at
        await line.say("later", to=first)
        after = _rows(w, line.member)[0].remind_at
        assert after > before and len(line.got()) == 2
        assert await line.run(190) == "again:sent"
        assert await line.run(230) == "nothing" and len(line.got()) == 1


@BOTH
async def test_one_message_twice_acts_and_answers_once(w: Any, path: str) -> None:
    async with _live(w):
        line = await Line(w, path).open()
        first = await line.nudge(_card(1))
        mid = f"3AAAF{uuid.uuid4().hex[:12].upper()}"
        await line.say("LATER", to=first, mid=mid)
        at = _rows(w, line.member)[0].remind_at
        inbound._HANDLED.clear()  # a restart of the gateway forgets the ids
        await line.say("LATER", to=first, mid=mid)
        assert len(line.got()) == 1 and _rows(w, line.member)[0].remind_at == at


@BOTH
async def test_a_fault_loses_no_answer(w: Any, path: str,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """The write fails, so the sender tries again, and that try does it all."""
    real = state.write_state

    async def down(*_a: Any) -> int:
        raise RuntimeError("down")

    async with _live(w):
        line = await Line(w, path).open()
        first = await line.nudge(_card(1))
        mid = f"3AAAF{uuid.uuid4().hex[:12].upper()}"
        monkeypatch.setattr(state, "write_state", down)
        with pytest.raises(AssertionError):
            await line.say("LATER", to=first, mid=mid)
        assert line.got() == [] and _state(w, line.member) == {}
        monkeypatch.setattr(state, "write_state", real)
        await line.say("LATER", to=first, mid=mid)
        assert len(line.got()) == 1 and len(_state(w, line.member)) == 1


@pytest.mark.parametrize("why", ["stop", "quiet", "cap", "group", "closed", "tomorrow"])
async def test_what_ends_the_one_more_message(w: Any, why: str,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    async with _live(w):
        line = await Line(w, "company").open()
        await line.say("LATER", to=await line.nudge(_card(1)))
        line.clear()
        minutes = 190
        if why == "stop":
            await line.say("STOP")
            line.clear()
        elif why == "quiet":
            w.working = False
        elif why == "cap":
            monkeypatch.setattr(get_settings(), "reach_daily_cap", 1)
        elif why == "group":
            real = settings.of

            async def off(org: str, member: str) -> settings.Settings:
                await real(org, member)
                return settings.Settings(no_whatsapp=frozenset({"approvals"}))

            monkeypatch.setattr(settings, "of", off)
        elif why == "closed":
            w.cards = []
        else:
            minutes = 24 * 60 + 30
        did = await line.run(minutes)
        assert did == ("no_consent" if why == "stop" else "again_ended")
        assert line.got() == [] and len(_rows(w, line.member)) == 1
        if why != "stop":
            assert _rows(w, line.member)[0].remind_at is None


async def test_a_pause_and_a_closed_window_hold_the_one_more_message(
        w: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from gateway.reach import pause

    paused = [True]

    async def is_paused(*_a: Any) -> bool:
        return paused[0]

    async with _live(w):
        line = await Line(w, "bot").open()
        await line.say("LATER", to=await line.nudge(_card(1)))
        line.clear()
        monkeypatch.setattr(pause, "paused", is_paused)
        assert await line.run(190) == "paused"
        paused[0] = False
        _run_admin(w.p, "UPDATE whatsapp_bot_messages SET received_at = now() - interval "
                        "'2 days' WHERE wa_id = :w", w=line.phone)
        assert await line.run(191) == "again_wait"
        assert line.got() == [] and _rows(w, line.member)[0].remind_at is not None


async def test_later_leaves_an_item_that_the_member_closed(w: Any) -> None:
    async with _live(w):
        line = await Line(w, "company").open()
        quoted = await line.nudge(_card(1), _card(2), _card(3))
        fp = {n: state.state_fp(f"approvals:{n}", {}) for n in (1, 2, 3)}
        user = await loop.asyncio.create_task(loop.resolve(w.a, w.asha))
        await state.write_state(user, [
            state.StateItem(signal_id="approvals:1", kind="approval", state_fp=fp[1],
                            action="dismiss"),
            state.StateItem(signal_id="approvals:2", kind="approval", state_fp=fp[2],
                            action="snooze", until="next_week")], w.now)
        before = _state(w, w.asha)
        await line.say("LATER", to=quoted)
        after = _state(w, w.asha)
        assert {k: after[k] for k in before} == before and after["approvals:3"][0] == "snoozed"
        line.clear()
        assert await line.run(190) == "again:sent"
        [text] = line.got()
        assert "Refund 3" in text and "Refund 1" not in text and "Refund 2" not in text
        # Now each item is closed, so a word changes nothing and says so.
        await state.write_state(user, [
            state.StateItem(signal_id="approvals:3", kind="approval", state_fp=fp[3],
                            action="dismiss")], w.now)
        await line.say("LATER", to=quoted)
        [answer] = line.got()
        assert answer.startswith("Open My Day") and _state(w, w.asha)["approvals:3"][0] == "dismissed"


@pytest.mark.parametrize("how, until", [("dismiss", None), ("not_useful", None),
                                        ("snooze", "on_change")])
@pytest.mark.parametrize("version", ["same", "newer", "reopened"])
async def test_a_closed_item_that_changed(w: Any, how: str, until: str | None,
                                          version: str) -> None:
    """The member closes the same item, or a newer version of it, after the nudge. Both
    stay closed. An item that they closed BEFORE it changed opened again, so it moves."""
    old, new = _card(1), {**_card(1), "facts": {"message_id": "m2"}}

    async def close(card: dict[str, Any]) -> None:
        user = await loop.asyncio.create_task(loop.resolve(w.a, w.asha))
        await state.write_state(user, [state.StateItem(
            signal_id="approvals:1", kind="approval", action=how, until=until,
            state_fp=state.state_fp("approvals:1", card["facts"]))], w.now)

    async with _live(w):
        line = await Line(w, "company").open()
        if version == "reopened":
            await close(old)
        quoted = await line.nudge(new if version == "reopened" else old)
        w.cards = [old if version == "same" else new]
        if version != "reopened":
            await close(w.cards[0])
        before = _state(w, w.asha)
        await line.say("LATER", to=quoted)
        [answer] = line.got()
        if version == "reopened":
            assert "one more time" in answer
            assert await line.run(190) == "again:sent"
        else:
            assert answer.startswith("Open My Day") and _state(w, w.asha) == before
            assert await line.run(190) == "nothing" and line.got() == []


async def test_an_item_that_the_member_saw_still_moves(w: Any) -> None:
    async with _live(w):
        line = await Line(w, "company").open()
        quoted = await line.nudge(_card(1))
        user = await loop.asyncio.create_task(loop.resolve(w.a, w.asha))
        await state.write_state(user, [state.StateItem(
            signal_id="approvals:1", kind="approval", action="seen",
            state_fp=state.state_fp("approvals:1", {}))], w.now)
        await line.say("LATER", to=quoted)
        assert _state(w, w.asha)["approvals:1"][0] == "snoozed"


async def test_a_short_identity_fault_makes_the_sender_try_again(
        w: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fault(_org: str, _member: str) -> str:
        return "identity_failed"

    async with _live(w):
        phone = (await Line(w, "company").open()).phone
        quoted = await _seed_nudge(w, w.a, w.asha)
        monkeypatch.setattr(loop, "resolve", fault)
        with pytest.raises(RuntimeError):
            await replies.act(w.a, w.asha, phone, "later", quoted)


@pytest.mark.parametrize("why", ["stop", "phone"])
async def test_the_answer_promises_no_message_that_cannot_go(w: Any, why: str) -> None:
    async with _live(w):
        line = await Line(w, "bot").open()
        quoted = await line.nudge(_card(1))
        if why == "stop":
            await line.say("STOP")
        else:  # the member linked a newer phone, and Reach uses that one
            _run_admin(w.p, "UPDATE whatsapp_member_links SET linked_at = now() - interval "
                            "'1 day' WHERE wa_id = :w", w=line.phone)
            _seed_link(w.p.admin_engine, org=w.a, email=w.asha, phone=_phone())
        line.clear()
        await line.say("LATER", to=quoted)
        [answer] = line.got()
        assert "I do not send it here again" in answer and len(_state(w, w.asha)) == 1


async def test_an_answer_that_meta_dropped_comes_with_the_next_try(
        w: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """One batch holds a LATER and a message that fails once. Meta sends both again."""
    from gateway.routes.whatsapp.transport.webhook import receive_webhook

    real, fails = inbound._handle_message, [True]

    async def once(msg: Any) -> Any:
        if msg.body_text == "boom" and fails and fails.pop():
            raise RuntimeError("down")
        return await real(msg)

    async with _live(w):
        line = await Line(w, "bot").open()
        quoted = await line.nudge(_card(1))
        change = _change(line.phone, "LATER")
        first = change["value"]["messages"][0]
        first["context"] = {"id": quoted, "from": "919800000000"}
        change["value"]["messages"].append({**first, "id": f"wamid.{uuid.uuid4().hex}",
                                            "context": {}, "text": {"body": "boom"}})
        monkeypatch.setattr(inbound, "_handle_message", once)
        app = FastAPI()
        app.post("/whatsapp/webhook")(receive_webhook)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://gateway.test") as client:
            assert (await _post(client, change)).status_code == 500
            assert not [t for t in line.got() if t.startswith("OK.")]
            assert (await _post(client, change)).status_code == 200
            await _settle(w)
            assert len([t for t in line.got() if t.startswith("OK.")]) == 1
            assert (await _post(client, change)).status_code == 200
            await _settle(w)
        assert line.got() == []


async def test_a_member_that_no_try_can_resolve_gets_an_answer(w: Any) -> None:
    """A second active membership of one address makes the identity ambiguous."""
    async with _live(w):
        line = await Line(w, "bot").open()
        quoted = await line.nudge(_card(1))
        _run_admin(w.p, "INSERT INTO org_membership (organization_id, user_id, status) "
                        "SELECT CAST(:o AS uuid), id, 'active' FROM user_identity "
                        "WHERE email = :e", o=w.b, e=w.asha)
        await line.say("LATER", to=quoted)
        [answer] = line.got()
        assert answer.startswith("Open My Day") and _state(w, w.asha) == {}


async def test_late_in_the_day_only_the_card_moves(w: Any) -> None:
    """The end of the snooze is the end of the day, and quiet hours start there."""
    async with _live(w):
        phone = (await Line(w, "company").open()).phone
        quoted = await _seed_nudge(w, w.a, w.asha)
        late = w.day.at(w.day.feed_day(w.now), 17)
        said = await replies.act(w.a, w.asha, phone, "later", quoted, late)
        assert said == replies.REPLY_MOVED.format(time="18:00")
        after = w.day.at(w.day.feed_day(w.now), 19)
        said = await replies.act(w.a, w.asha, phone, "later", quoted, after)
        assert said is not None and "09:00 on " in said and "not send" in said
        assert _rows(w, w.asha)[0].remind_at is None


async def test_a_later_on_the_nudge_of_yesterday_moves_the_card_only(w: Any) -> None:
    async with _live(w):
        line = await Line(w, "company").open()
        quoted = await _seed_nudge(w, w.a, w.asha)
        _run_admin(w.p, "UPDATE reach_outbox SET sent_at = now() - interval '1 day' "
                        "WHERE member_email = :m", m=w.asha)
        await line.say("LATER", to=quoted)
        [answer] = line.got()
        assert "I do not send it here again" in answer and len(_state(w, w.asha)) == 1
        assert _rows(w, w.asha)[0].remind_at is None


async def test_the_one_more_message_keeps_the_settings_and_its_own_items(
        w: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The details stay hidden, and another open card does not join the message."""
    mine = settings.Settings(hide=True)

    async def of(_org: str, _member: str) -> settings.Settings:
        return mine

    monkeypatch.setattr(settings, "of", of)
    async with _live(w):
        line = await Line(w, "company").open()
        await line.say("LATER", to=await line.nudge(_card(1)))
        line.clear()
        new = _card(7)
        w.cards = [_card(1), new]
        assert await line.run(190) == "again:sent,batch_wait"
        [text] = line.got()
        assert "Refund" not in text and _rows(w, line.member)[1].cards == [
            {"id": "approvals:1", "kind": "approval", "fp": state.state_fp("approvals:1", {})}]
        assert await line.run(230) == "interrupt:sent"


async def test_the_own_limit_of_the_member_ends_it(
        w: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async def of(_org: str, _member: str) -> settings.Settings:
        return settings.Settings(cap=1)

    monkeypatch.setattr(settings, "of", of)
    async with _live(w):
        line = await Line(w, "company").open()
        await line.say("LATER", to=await line.nudge(_card(1)))
        assert await line.run(190) == "again_ended"


async def test_it_waits_for_the_number_and_the_batch_window(w: Any) -> None:
    from tests.unit.test_wa_direct_r8 import DEV_A, _device

    async with _live(w):
        line = await Line(w, "company").open()
        await line.say("LATER", to=await line.nudge(_card(1)))
        line.clear()
        _device(w, w.a, DEV_A, state="disconnected")
        assert await line.run(190) == "again_wait"
        _device(w, w.a, DEV_A)
        # Another nudge went a moment ago.
        other = await _seed_nudge(w, w.a, w.asha, n=9)
        _run_admin(w.p, "UPDATE reach_outbox SET created_at = now() + interval '185 minutes' "
                        "WHERE provider_message_id = :x", x=other)
        assert await line.run(190) == "again_wait" and line.got() == []
        assert await line.run(230) == "again:sent"


async def test_a_request_waits_one_pass_after_it(w: Any) -> None:
    async with _live(w):
        line = await Line(w, "company").open()
        await line.say("LATER", to=await line.nudge(_card(1)))
        line.clear()
        await requests.tell_me(w.a, w.asha, source="chat", title="Buy milk",
                               requested_by=w.asha)
        _run_admin(w.p, "UPDATE reach_requests SET expires_at = now() + interval '5 days' "
                        "WHERE member_email = :m", m=w.asha)
        assert await line.run(190) == "again:sent,requests_wait"
        assert len(line.got()) == 1
        assert await line.run(191) == "request:sent"


async def test_an_unsure_send_can_still_be_answered(
        w: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The service gave no clear answer, and the message did arrive."""
    async def unsure(*_a: Any, **_kw: Any) -> str:
        return team_number.UNSURE

    async with _live(w):
        line = await Line(w, "company").open()
        real = team_number.send
        monkeypatch.setattr(team_number, "send", unsure)
        w.cards = [_card(1)]
        assert await line.run() == "interrupt:failed:send_unsure"
        monkeypatch.setattr(team_number, "send", real)
        await line.say("LATER", to=_rows(w, line.member)[0].provider_message_id)
        assert len(line.got()) == 1 and len(_state(w, line.member)) == 1


@pytest.mark.parametrize("hide", [False, True])
async def test_a_template_stores_what_the_member_saw(
        w: Any, monkeypatch: pytest.MonkeyPatch, hide: bool) -> None:
    async def of(_org: str, _member: str) -> settings.Settings:
        return settings.Settings(hide=hide)

    async with _live(w):
        line = await Line(w, "bot").open()
        monkeypatch.setattr(settings, "of", of)
        monkeypatch.setattr(get_settings(), "reach_needs_you_template", "needs_you")
        _run_admin(w.p, "UPDATE whatsapp_bot_messages SET received_at = now() - interval "
                        "'2 days' WHERE wa_id = :w", w=line.phone)
        w.cards = [_card(1), _card(2)]
        await line.run()
        assert len(_rows(w, line.member)[0].cards) == (2 if hide else 1)


# ── FEWER, and the messages that no word changes ────────────────────────────


@BOTH
async def test_fewer_is_stored_for_the_channel_only(w: Any, path: str) -> None:
    async with _live(w):
        line = await Line(w, path).open()
        await line.say("Fewer", to=await line.nudge(_card(1)))
        assert line.got() == [replies.REPLY_FEWER]
        [row] = _rows(w, line.member)
        assert row.feedback == "not_here" and row.feedback_at is not None
        # It is no "Not useful" of My Day, so the card stays there.
        assert _state(w, line.member) == {}


@BOTH
@pytest.mark.parametrize("kind", ["brief", "request"])
async def test_a_brief_and_a_request_change_nothing(w: Any, path: str, kind: str) -> None:
    async with _live(w):
        line = await Line(w, path).open()
        quoted = await _seed_nudge(w, line.org, line.member, kind=kind)
        for word in ("LATER", "FEWER"):
            await line.say(word, to=quoted)
            [answer] = line.got()
            assert answer.startswith("Open My Day")
        [row] = _rows(w, line.member)
        assert _state(w, line.member) == {} and (row.feedback, row.remind_at) == (None, None)


@BOTH
async def test_only_a_reply_to_a_nudge_of_that_member_counts(w: Any, path: str) -> None:
    """Each of these is a plain message, so the assistant answers it."""
    async with _live(w):
        line = await Line(w, path).open()
        mine = await line.nudge(_card(1))
        omar = _email("omar")
        _seed_member(w.p.admin_engine, org=w.a, email=omar)
        colleague = await _seed_nudge(w, w.a, omar)
        stranger = await _seed_nudge(w, w.b, w.ben)
        for words, how in (("LATER", {}), ("LATER", {"to": colleague}),
                           ("FEWER", {"to": stranger}), ("LATER", {"to": "wamid.nothing"}),
                           ("LATER", {"to": mine, "forwarded": True}),
                           ("later please", {"to": mine})):
            asked = len(w.bot.agent.calls)
            await line.say(words, **how)
            assert len(w.bot.agent.calls) == asked + 1, (words, how)
        for org, who in ((w.a, line.member), (w.a, omar), (w.b, w.ben)):
            assert _state(w, who, org) == {}
            [row] = _rows(w, who, org)
            assert (row.feedback, row.remind_at) == (None, None), who


async def test_the_company_of_the_nudge_gets_the_answer(w: Any) -> None:
    """One person with an account in each company and one phone at the bot. The nudge
    of the company that is NOT current gets the word, also when no link is current."""
    async with _live(w):
        phone = _phone()
        for org, email in ((w.a, w.asha), (w.b, w.ben)):
            _run_admin(w.p, "UPDATE whatsapp_member_links SET is_current = false "
                            "WHERE wa_id = :w", w=phone)
            _seed_link(w.p.admin_engine, org=org, email=email, phone=phone)
        in_a = await _seed_nudge(w, w.a, w.asha)
        in_b = await _seed_nudge(w, w.b, w.ben, n=2)
        await _hook(w, phone, "FEWER", to=in_a)
        assert _rows(w, w.asha)[0].feedback == "not_here"
        assert _rows(w, w.ben, w.b)[0].feedback is None
        # The word of the second company lands there, and its cards move there only.
        await _hook(w, phone, "LATER", to=in_b)
        assert set(_state(w, w.ben, w.b)) == {"approvals:2"} and _state(w, w.asha) == {}
        _run_admin(w.p, "UPDATE whatsapp_member_links SET is_current = false "
                        "WHERE wa_id = :w", w=phone)
        await _hook(w, phone, "FEWER", to=in_b)
        assert _rows(w, w.ben, w.b)[0].feedback == "not_here"
        assert len(w.bot.sent) == 3 and w.bot.agent.calls == []


async def test_an_old_nudge_and_a_person_who_left_change_nothing(w: Any) -> None:
    async with _live(w):
        line = await Line(w, "bot").open()
        quoted = await _seed_nudge(w, w.a, w.asha)
        _run_admin(w.p, "UPDATE reach_outbox SET created_at = now() - interval '31 days' "
                        "WHERE member_email = :m", m=w.asha)
        await line.say("FEWER", to=quoted)
        assert _rows(w, w.asha)[0].feedback is None and len(w.bot.agent.calls) == 1
        _run_admin(w.p, "UPDATE reach_outbox SET created_at = now() WHERE member_email = :m",
                   m=w.asha)
        _run_admin(w.p, "UPDATE app_user SET status = 'suspended' WHERE email = :m", m=w.asha)
        line.clear()
        await line.say("FEWER", to=quoted)
        assert _rows(w, w.asha)[0].feedback is None
        assert replies.REPLY_FEWER not in line.got()


async def test_a_member_off_reach_gets_the_assistant(
        w: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async with _live(w):
        quoted = await _seed_nudge(w, w.a, w.asha)
        phone = _phone()
        monkeypatch.setattr(get_settings(), "reach_members", "")
        assert await replies.act(w.a, w.asha, phone, "fewer", quoted) is None


def test_the_table_takes_the_known_answers_only(w: Any) -> None:
    from sqlalchemy.exc import IntegrityError

    _run_admin(w.p, "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, "
                    "signal_ids, dedupe_key, body, state) VALUES (CAST(:o AS uuid), :m, "
                    "'whatsapp', 'interrupt', '{}', :k, 'x', 'sent')",
               o=w.a, m=w.asha, k=uuid.uuid4().hex)
    with pytest.raises(IntegrityError):
        _run_admin(w.p, "UPDATE reach_outbox SET feedback = 'maybe' WHERE member_email = :m",
                   m=w.asha)


def test_the_words() -> None:
    assert [replies.word_of(x) for x in (" LATER\n", "fewer", "later!", "", None)] == [
        "later", "fewer", None, None, None]
    asked = {**_card(1), "kind": "notify_me", "state_fp": "x"}
    assert plan.stored_cards([asked, _card(2)]) == []
    assert plan.with_hint("b", [{**_card(1), "state_fp": "f"}], "") == "b"
    assert plan.with_hint("b", [_card(1)], "org") == "b"
