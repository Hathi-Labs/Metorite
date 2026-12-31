"""NDG-2 (Metorite 7004): the item of a chat question that got too old, on the
fakes of the feed (``proactive_reach.md`` §19.2). ``NEW_CHAT_ITEMS_ORGS`` gates
it beside the gates of WAIT-1a. The SQL is in ``test_feed_ask_again_r8.py``.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("orchestrator.pending_ask")

from acb_common import get_settings
from gateway.reach import classes, exceptions, plan
from gateway.routes import agent as agent_routes
from gateway.routes.shell import cache, feed, feed_rank, state
from orchestrator import pending_ask

# The world of MD-3f and WAIT-1a. Fixtures are used by name, so the import is
# load-bearing.
from tests.unit.test_feed_people_chat_kinds import (  # noqa: F401
    EVERY,
    ME,
    ORG,
    _bound,
    _list,
    _signal_ids,
    answer_keys,
    asks,
    card,
    fakes,
    hr,
    on,
    read,
    redis,
    run_feed,
)

KIND = "agent_ask_expired"
CHAT = "chat:t-old"


class Old:
    """``pending_ask.expired_asks`` and the rooms, each recording its call."""

    def __init__(self, f, a) -> None:
        self.f, self.a = f, a
        self.rows: list[dict] = []
        self.reads: list[tuple] = []
        self.error: Exception | None = None
        self.rooms: dict[str, dict] = {}

    def add(self, thread: str = "t-old", *, actor: str = ME, days_past: float = 1,
            archived: bool = False, **room) -> str:
        rid = uuid.uuid4().hex
        end = self.f.now - timedelta(days=days_past)
        self.rows.append({
            "request_id": rid, "thread_id": thread, "actor_email": actor,
            "asked_at": (end - timedelta(days=7)).isoformat(), "expires_at": end.isoformat(),
            "gone_at": (end + timedelta(days=7)).isoformat(), "archived": archived})
        self.rooms[thread] = {"can_send": True, "is_shared": False, "role": "owner", **room}
        return rid

    def expired_asks(self, org, *, actor_email):
        self.reads.append((org, actor_email))
        if self.error is not None:
            raise self.error
        return sorted(self.rows, key=lambda r: r["asked_at"], reverse=True)

    def resolve_room(self, thread_id, email, org):
        if thread_id in self.rooms:
            self.a.rooms.append(thread_id)
            return SimpleNamespace(**self.rooms[thread_id])
        return self.a.resolve_room(thread_id, email, org)


@pytest.fixture()
def old(fakes, asks, monkeypatch) -> Old:  # noqa: F811
    o = Old(fakes, asks)
    _list(monkeypatch, "chat")
    monkeypatch.setattr(get_settings(), "new_chat_items_orgs", ORG)
    monkeypatch.setattr(pending_ask, "expired_asks", o.expired_asks)
    monkeypatch.setattr(agent_routes, "_resolve_room", o.resolve_room)
    return o


class TestTheItem:
    def test_the_words_the_act_and_the_end(self, fakes, old):  # noqa: F811
        rid = old.add()
        c = card(run_feed(hr(*EVERY)), CHAT)
        assert (c["kind"], c["app"], c["group"], c["why_key"]) == (
            KIND, "chat", "needs_you", "ask_expired")
        assert c["title"] == "This question is too old to answer"
        assert c["why"].startswith("Asked ") and c["why"].endswith(".")
        assert c["href"] == "/chat?do=open-chat&fill.session=t-old"
        assert c["acts"] == [{"id": "ask-again", "label": "Ask again", "class": "A", "way": "tap",
                              "act": "ask_again", "act_ref": "t-old"}]
        assert c["facts"] == {"waiting_since": (fakes.now - timedelta(days=8)).isoformat(),
                              "request_ids": [rid]}
        # The item ends when the row goes, 7 days after the expiry.
        assert c["expires_at"] == (fakes.now + timedelta(days=6)).isoformat()
        assert c["score"] == feed_rank.BASE[KIND] < feed_rank.BASE["agent_asks"]
        assert old.reads == [(ORG, ME)]  # the session's org and member

    @pytest.mark.parametrize("room", [
        {"is_shared": True}, {"role": "member"}, {"archived": True}])
    def test_a_chat_that_the_shell_may_not_write_in_only_opens(self, old, room):
        old.add(**room)
        c = card(run_feed(hr(*EVERY)), CHAT)
        assert [(a["id"], a["way"], a["href"]) for a in c["acts"]] == [
            ("open-chat", "open", c["href"])]

    def test_a_room_where_the_member_cannot_send_gives_no_item(self, old):
        old.add(can_send=False)
        answer = run_feed(hr(*EVERY))
        assert answer["sources"]["chat"] == "ok" and CHAT not in _signal_ids(answer)

    def test_a_live_question_in_the_chat_wins(self, old, asks):  # noqa: F811
        old.add()
        asks.add("t-old")
        answer = run_feed(hr(*EVERY))
        c = card(answer, CHAT)
        assert (c["kind"], c["folded"]) == ("agent_asks", [])
        assert _signal_ids(answer).count(CHAT) == 1
        assert asks.rooms == ["t-old"]  # the old one takes no room check

    def test_two_old_questions_give_one_item_with_the_newest(self, fakes, old):  # noqa: F811
        a, b = old.add(days_past=3), old.add(days_past=1)
        c = card(run_feed(hr(*EVERY)), CHAT)
        assert c["facts"] == {"waiting_since": (fakes.now - timedelta(days=8)).isoformat(),
                              "request_ids": sorted([a, b])}

    def test_a_row_of_another_member_gives_no_item(self, old):
        """The store is leaky here, so the check of the provider holds it."""
        old.add(actor="other@customer.example")
        assert CHAT not in _signal_ids(run_feed(hr(*EVERY)))


class TestDark:
    @pytest.mark.parametrize("orgs", ["", "0c0c0c0c-0000-4000-8000-00000000beef"])
    def test_an_org_off_the_list_reads_nothing_and_keeps_its_bytes(
        self, old, asks, monkeypatch, orgs,  # noqa: F811
    ):
        asks.add("t-live")
        monkeypatch.setattr(get_settings(), "new_chat_items_orgs", orgs)
        before = run_feed(hr(*EVERY))
        old.add()
        assert run_feed(hr(*EVERY)) == before
        assert old.reads == []

    @pytest.mark.parametrize("gate", ["my_day_chat_orgs", "chat_durable_asks", "my_day_providers"])
    def test_each_gate_of_the_chat_source_holds_it_too(self, old, monkeypatch, gate):
        old.add()
        monkeypatch.setattr(get_settings(), gate, False if gate == "chat_durable_asks" else "")
        answer = run_feed(hr(*EVERY))
        assert CHAT not in _signal_ids(answer) and old.reads == []

    def test_the_cache_key_moves_only_where_the_item_can_show(self, old, monkeypatch):
        keys = {}
        for listed in ("", "chat"):
            for chat in ("", ORG):
                for new in ("", ORG):
                    _list(monkeypatch, listed)
                    monkeypatch.setattr(get_settings(), "my_day_chat_orgs", chat)
                    monkeypatch.setattr(get_settings(), "new_chat_items_orgs", new)
                    keys[listed, chat, new] = cache.features_hash(hr(*EVERY))
        for listed, chat in (("", ""), ("", ORG), ("chat", "")):
            assert keys[listed, chat, ""] == keys[listed, chat, ORG]
        assert keys["chat", ORG, ""] != keys["chat", ORG, ORG]


class TestAFault:
    def test_a_failed_read_keeps_the_live_questions_and_is_not_kept(
        self, old, asks, redis, on,  # noqa: F811
    ):
        asks.add("t-live")
        old.add()
        old.error = RuntimeError("down")
        answer, _ = read(hr(*EVERY))
        assert answer["sources"]["chat"] == "ok" and "chat" in answer["capped"]
        assert "chat:t-live" in _signal_ids(answer) and answer_keys(redis) == []
        old.error = None
        again, _ = read(hr(*EVERY))
        assert CHAT in _signal_ids(again) and len(answer_keys(redis)) == 1

    def test_the_live_questions_take_the_room_checks_first(self, old, asks):  # noqa: F811
        for n in range(feed.CHAT_THREADS):
            asks.add(f"t-{n}")
        old.add()
        answer = run_feed(hr(*EVERY))
        assert "t-old" not in asks.rooms and len(asks.rooms) == feed.CHAT_THREADS
        assert "chat" in answer["capped"]


class TestTheStateOfTheMember:
    def test_the_expiry_does_not_bring_back_a_dismissed_question(self, fakes, old, asks):  # noqa: F811
        rid = asks.add("t-old", minutes_ago=8 * 24 * 60)
        asks.rows[0]["expires_at"] = (fakes.now + timedelta(hours=1)).isoformat()
        live = card(run_feed(hr(*EVERY)), CHAT)
        asks.rows.clear()
        old.add()
        old.rows[0]["request_id"] = rid
        gone = card(run_feed(hr(*EVERY)), CHAT)
        assert gone["kind"] == KIND and gone["state_fp"] == live["state_fp"]
        body = state.StateBody.model_validate({"items": [{
            "signal_id": CHAT, "state_fp": live["state_fp"], "kind": "agent_asks",
            "action": "dismiss"}]})
        _bound(lambda: state.post_feed_state(body=body, user=hr(*EVERY)))
        after = run_feed(hr(*EVERY))
        # No run waits on it, so the row of a live run must not hide for it.
        assert CHAT not in _signal_ids(after) and "hidden_chats" not in after
        # Mira asks on a new card: a new question comes back.
        asks.add("t-old", minutes_ago=1)
        assert card(run_feed(hr(*EVERY)), CHAT)["kind"] == "agent_asks"


class TestReach:
    def test_it_never_interrupts_and_no_brief_names_it(self, fakes, old, asks):  # noqa: F811
        old.add()
        asks.add("t-live")
        cards = run_feed(hr(*EVERY))["cards"]
        c = next(x for x in cards if x["signal_id"] == CHAT)
        assert classes.reach_class(c) == "none"
        for rules in (False, True):
            got = [x["signal_id"] for x in
                   plan.interrupt_candidates(cards, set(), fakes.now, rules=rules)]
            assert "chat:t-live" in got and CHAT not in got
        assert not exceptions.may_interrupt(c, fakes.now)
        assert CHAT not in [x["signal_id"] for x in plan.on_whatsapp(cards)]
        # The chat brief reads the cards with no WhatsApp filter.
        named = [x["signal_id"] for x in plan.brief_items(cards)]
        assert "chat:t-live" in named and CHAT not in named
        assert plan.brief_parts([c], fakes.now.date(), now=fakes.now) is None
