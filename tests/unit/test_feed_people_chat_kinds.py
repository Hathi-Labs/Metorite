"""WS-58 MD-3f — people and chat in My Day (``my_day_feed.md`` §5.9 items 2
to 7, 10.3, 10.5 and 14).

The source ``people`` gives ``colleague_out``: a co-assignee of a task with
a block today is away all day today. The source ``chat`` gives
``agent_asks``: a question of a run waits for the member, in a room where
the member can still send. The R8 half, with the real SQL of
``absences.away_on`` and of the chat store, is
``test_feed_people_chat_kinds_r8.py``. This file fences what the feed does
with the rows:

* **Dark by the list.** With the two sources not in ``MY_DAY_PROVIDERS``,
  no read runs and the answer has no new byte (done-when 1).
* **Each kind gives its card** with the ``BASE``, group, ``why_key``, text,
  act and label of §5.9 (done-when 2).
* **The HR gate** (done-when 3 and 4): a member without
  ``admin:members:read`` gets ``people`` as ``absent``, and a spy shows that
  the provider never ran. ``away_on`` itself raises 403.
* **The negatives** (done-when 5, 6, 8, 9, 10 and 11): a ``partial``
  absence, my own absence, an agent co-assignee, a question of another
  member, a room where I cannot send, ``CHAT_DURABLE_ASKS`` off, and no
  question text on the card.
* **The bumps** (done-when 12): the admin absence writes bump the org, and
  an insert and a settle of a question bump the member. Each write still
  succeeds when the bump raises, hangs, or Redis is down.
* **The reads** (done-when 13): ``people`` makes 3 reads at most, and
  ``chat`` 1, plus 1 for each thread, 15 threads at most.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from gateway.routes.shell import feed, feed_rank, state
from gateway.routes.shell import needs as shell

from tests.unit.test_my_day_cache import answer_keys, on, read, redis  # noqa: F401  (fixtures)
from tests.unit.test_shell_feed import (  # noqa: F401  (fixtures by name)
    FULL,
    FeedFakes,
    _bound,
    _list,
    admin,
    card,
    fakes,
    member,
    run_feed,
)
from tests.unit.test_shell_needs import ME, ORG

pending_ask = pytest.importorskip("orchestrator.pending_ask")

from gateway.routes.agent import _resolve_room as _REAL_RESOLVE_ROOM  # noqa: E402
from gateway.routes.chat import _my_chat_titles as _REAL_CHAT_TITLES  # noqa: E402

#: The features of a member who holds both sources.
EVERY = (*FULL, "people", "chat")
COLL = "priya@customer.example"
COLL2 = "ravi@customer.example"
AGENT = "agent:projects-assistant"
QUESTION = "Archive the zebra project?"
#: A detail of the card that no reader of the feed may get.
PAYLOAD = "payload-of-the-card"


def hr(*features: str) -> object:
    """A member with the HR grant, in the org."""
    return dataclasses.replace(admin(*features), organization_id=ORG)


def plain(*features: str) -> object:
    """A member without the HR grant, in the org."""
    return dataclasses.replace(member(*features), organization_id=ORG)


class Away:
    """``absences.away_on`` as a fake that keeps the HR gate of the real
    one, and records each call. ``rows`` holds the answer by address."""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.calls: list[tuple[list[str], object]] = []

    async def away_on(self, user, emails, day):
        from gateway.routes.people.absences import can_read_hr_fields

        if not can_read_hr_fields(user):
            raise HTTPException(status_code=403, detail="HR")
        self.calls.append((sorted(emails), day))
        return {e: dict(self.rows[e]) for e in emails if e in self.rows}


@pytest.fixture()
def away(fakes, monkeypatch) -> Away:  # noqa: F811
    from gateway.routes.people import absences

    a = Away()
    monkeypatch.setattr(absences, "away_on", a.away_on)
    return a


def _today(f: FeedFakes):
    return f.now.astimezone(ZoneInfo(f.zone)).date()


def _share(f: FeedFakes, *people: str) -> None:
    """My first block of today names ``people`` as co-assignees."""
    f.blocks[ME][0]["assignees"] = [ME, *people]


def _platform_agents() -> tuple[str, ...]:
    """Every agent slug of the platform, from its own lists, so a new agent
    joins the test with no edit here."""
    from acb_skills.agent_paths import BROKER_AGENT_NAMES
    from gateway.routes import agent as routes

    listed = {a["name"] for a in (*routes._AGENT_REGISTRY, *routes._INTERNAL_AGENTS,
                                  *routes._PACK_OWNER_AGENTS)}
    return tuple(sorted(listed | routes._KNOWN_AGENTS | BROKER_AGENT_NAMES))


_PLATFORM_AGENTS = _platform_agents()


class Asks:
    """The chat store (``pending_ask.waiting_asks``) and the room check
    (``agent._resolve_room``), each recording its call. ``leaky`` makes the
    store ignore the member, so the provider's own check is what holds."""

    def __init__(self, f: FeedFakes) -> None:
        self.f = f
        self.rows: list[dict] = []
        self.can_send: dict[str, bool] = {}
        self.reads = 0
        self.rooms: list[str] = []
        self.error: Exception | None = None
        self.leaky = False
        self.titles: dict[str, str] = {}
        self.asked_titles: list[list[str]] = []

    def add(self, thread: str, *, actor: str = ME, agent: str | None = "projects-assistant",
            minutes_ago: int = 30, can_send: bool = True, question: str = QUESTION) -> str:
        rid = uuid.uuid4().hex
        at = self.f.now - timedelta(minutes=minutes_ago)
        self.rows.append({
            "request_id": rid, "thread_id": thread, "actor_email": actor,
            "agent_name": agent, "kind": "questions", "question": question,
            "payload": {"request_id": rid, "title": question, "detail": PAYLOAD}, "state": "open",
            "asked_at": at.isoformat(), "expires_at": (at + timedelta(hours=168)).isoformat(),
        })
        self.can_send[thread] = can_send
        return rid

    def waiting_asks(self, org, *, thread_id=None, actor_email=None):
        self.reads += 1
        if self.error is not None:
            raise self.error
        out = []
        for row in sorted(self.rows, key=lambda r: r["asked_at"]):
            if not self.leaky and actor_email and row["actor_email"] != actor_email.lower():
                continue
            out.append(dict(row))
        return out

    async def chat_titles(self, org, email, ids):
        self.asked_titles.append(list(ids))
        return {i: self.titles[i] for i in ids if i in self.titles}

    def resolve_room(self, thread_id, email, org):
        self.rooms.append(thread_id)
        return SimpleNamespace(can_send=self.can_send.get(thread_id, False))


@pytest.fixture()
def asks(fakes, monkeypatch) -> Asks:  # noqa: F811
    from acb_common import get_settings
    from gateway.routes import agent as agent_routes
    from gateway.routes import chat as chat_routes

    a = Asks(fakes)
    monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
    monkeypatch.setattr(get_settings(), "my_day_chat_orgs", ORG)
    monkeypatch.setattr(pending_ask, "waiting_asks", a.waiting_asks)
    monkeypatch.setattr(agent_routes, "_resolve_room", a.resolve_room)
    monkeypatch.setattr(chat_routes, "_my_chat_titles", a.chat_titles)
    return a


def _signal_ids(answer: dict) -> list[str]:
    return [c["signal_id"] for c in answer["cards"]]


# ── done-when 1: dark until listed ──────────────────────────────────────────


class TestDarkUntilListed:
    def test_the_two_providers_are_gated_and_feed_only(self):
        p = shell.REGISTRY["people"]
        assert (p.gated, p.needs, p.features, p.app, p.handled, p.permission) == (
            True, False, ("people", "tasks", "projects"), None, None, "admin:members:read")
        assert p.kinds == frozenset({"colleague_out"})
        c = shell.REGISTRY["chat"]
        assert (c.gated, c.needs, c.features, c.app, c.handled, c.permission) == (
            True, False, ("chat",), None, None, None)
        assert c.kinds == frozenset({"agent_asks", "agent_ask_expired"})
        assert shell.source_app("people") == "people"
        assert shell.source_app("chat") == "chat"

    def test_the_permission_is_the_hr_grant(self):
        from gateway.routes.tasks.core import PEOPLE_HR_READ_PERMISSION

        assert shell.REGISTRY["people"].permission == PEOPLE_HR_READ_PERMISSION

    def test_with_the_list_empty_no_read_runs_and_no_byte_changes(
        self, fakes, away, asks, monkeypatch,  # noqa: F811
    ):
        _list(monkeypatch, "")
        _share(fakes, COLL)
        away.rows[COLL] = {"name": "Priya", "kind": "away"}
        asks.add("t-ask")
        answer = run_feed(hr(*EVERY))
        assert away.calls == [] and asks.reads == 0 and asks.rooms == []
        assert not {"people", "chat"} & set(answer["sources"])
        assert not {"people", "chat"} & set(answer["source_apps"])
        assert not {c["kind"] for c in answer["cards"]} & {"colleague_out", "agent_asks"}

    def test_listed_they_run(self, fakes, away, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "people,chat")
        answer = run_feed(hr(*EVERY))
        assert (answer["sources"]["people"], answer["sources"]["chat"]) == ("ok", "ok")
        assert answer["source_apps"]["people"] == "people"
        assert answer["source_apps"]["chat"] == "chat"


# ── done-when 2: each kind gives its card ───────────────────────────────────


class TestEachKindGivesItsCard:
    def test_colleague_out(self, fakes, away, monkeypatch):  # noqa: F811
        _list(monkeypatch, "people")
        _share(fakes, COLL)
        away.rows[COLL] = {"name": "Priya", "kind": "away"}
        answer = run_feed(hr(*EVERY))
        today = _today(fakes)
        c = card(answer, f"calendar:{today.isoformat()}")
        assert (c["kind"], c["app"], c["group"], c["why_key"]) == (
            "colleague_out", "people", "fyi", "colleague_out")
        assert c["title"] == "Priya is away today"
        assert c["why"] == "Priya is away today. You share Ship the extruder with them."
        assert c["acts"] == [{"id": "open-day", "label": "Open the day", "class": "A",
                              "way": "open", "href": f"/calendar?date={today.isoformat()}"}]
        assert c["score"] == feed_rank.BASE["colleague_out"] == 26
        assert c["facts"] == {"out": ["Priya"], "task": "Ship the extruder"}
        assert "source" not in c
        tz = ZoneInfo(fakes.zone)
        midnight = datetime.combine(today + timedelta(days=1), datetime.min.time(), tzinfo=tz)
        assert c["expires_at"] == midnight.isoformat()
        # The day is the main read of the provider: the member's zone.
        assert away.calls == [([COLL], today)]

    def test_two_colleagues_away(self, fakes, away, monkeypatch):  # noqa: F811
        _list(monkeypatch, "people")
        _share(fakes, COLL, COLL2)
        away.rows[COLL] = {"name": "Priya", "kind": "holiday"}
        away.rows[COLL2] = {"name": "", "kind": "away"}
        c = card(run_feed(hr(*EVERY)), f"calendar:{_today(fakes).isoformat()}")
        assert c["title"] == "2 colleagues are away today"
        # A row with no name reads as the local part of the address.
        assert c["facts"]["out"] == ["Priya", "ravi"]
        assert c["why"] == "Priya and 1 more are away today. You share Ship the extruder with them."

    def test_it_folds_into_a_calendar_card_of_today(self, fakes, away, monkeypatch):  # noqa: F811
        """One entity, one card (§4.5): an overbooked today carries it."""
        _list(monkeypatch, "people")
        fakes.capacity[ME] = 30
        _share(fakes, COLL)
        away.rows[COLL] = {"name": "Priya", "kind": "away"}
        c = card(run_feed(hr(*EVERY)), f"calendar:{_today(fakes).isoformat()}")
        assert (c["kind"], c["app"], c["folded"]) == ("day_overbooked", "calendar",
                                                      ["colleague_out"])
        assert c["why"].endswith(" Priya is away today. You share Ship the extruder with them.")

    def test_a_fold_keeps_the_state_fingerprint_of_the_day(self, fakes, away, monkeypatch):  # noqa: F811
        _list(monkeypatch, "people")
        fakes.capacity[ME] = 30
        sid = f"calendar:{_today(fakes).isoformat()}"
        alone = card(run_feed(hr(*EVERY)), sid)
        _share(fakes, COLL)
        away.rows[COLL] = {"name": "Priya", "kind": "away"}
        both = card(run_feed(hr(*EVERY)), sid)
        assert both["folded"] == ["colleague_out"]
        assert state.state_fp(sid, both["facts"]) == state.state_fp(sid, alone["facts"])
        assert not {"out", "task"} & set(state.STATE_FACTS)

    def test_agent_asks(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        rid = asks.add("t-ask", minutes_ago=30)
        answer = run_feed(hr(*EVERY))
        c = card(answer, "chat:t-ask")
        assert (c["kind"], c["app"], c["group"], c["why_key"]) == (
            "agent_asks", "chat", "needs_you", "asks")
        assert c["title"] == "Metorite asked you a question"
        tz = ZoneInfo(fakes.zone)
        at = (fakes.now - timedelta(minutes=30)).astimezone(tz)
        when = "today" if at.date() == _today(fakes) else "yesterday"
        assert c["why"] == (f"Asked {when} at {at.hour:02d}:{at.minute:02d}.")
        href = "/chat?do=open-chat&fill.session=t-ask"
        assert c["href"] == href
        assert c["acts"] == [{"id": "open-chat", "label": "Open chat", "class": "A",
                              "way": "open", "href": href}]
        assert c["score"] == feed_rank.BASE["agent_asks"] == 43
        assert c["facts"] == {"waiting_since": (fakes.now - timedelta(minutes=30)).isoformat(),
                              "request_ids": [rid], "ask": QUESTION}
        assert c["expires_at"] == (fakes.now - timedelta(minutes=30)
                                   + timedelta(hours=168)).isoformat()
        assert c["entity"] == {"type": "chat", "id": "t-ask",
                               "label": "Metorite"}

    def test_two_questions_in_one_thread_key_on_the_newest(self, fakes, asks, monkeypatch):  # noqa: F811
        """§5.9 item 4: the card takes the NEWEST question of the thread, and
        every waiting id. The entry of the chat app stays the oldest row."""
        _list(monkeypatch, "chat")
        q1 = asks.add("t-two", minutes_ago=90, agent="first-agent")
        q2 = asks.add("t-two", minutes_ago=10, agent="second-agent")
        c = card(run_feed(hr(*EVERY)), "chat:t-two")
        assert c["facts"] == {
            "waiting_since": (fakes.now - timedelta(minutes=10)).isoformat(),
            "request_ids": sorted([q1, q2]), "ask": QUESTION}
        assert asks.rooms == ["t-two"]  # one card, one room check

    def test_a_new_question_brings_back_a_dismissed_card(self, fakes, asks, monkeypatch):  # noqa: F811
        """The member dismisses the card after Q1. A later run asks Q2 in the
        same thread, so the state fingerprint moves and the card comes back."""
        _list(monkeypatch, "chat")
        asks.add("t-back", minutes_ago=90)
        first = card(run_feed(hr(*EVERY)), "chat:t-back")
        fakes.state_rows.setdefault(ME, {})["chat:t-back"] = {
            "kind": "agent_asks", "state": "dismissed", "dismiss_reason": "dismiss",
            "fingerprint": first["state_fp"], "visits": 1, "visits_day": None,
            "first_seen_at": None, "last_seen_at": None, "acted_at": None,
            "not_useful_at": None, "snoozed_until": None, "snooze_on_change": False}
        # The dismiss holds while only Q1 waits.
        assert "chat:t-back" not in _signal_ids(run_feed(hr(*EVERY)))
        asks.add("t-back", minutes_ago=5)
        again = card(run_feed(hr(*EVERY)), "chat:t-back")
        assert again["state_fp"] != first["state_fp"]

    def test_the_active_sessions_entry_keeps_the_oldest_kind(self, fakes, asks):  # noqa: F811
        """The other reader of ``_my_waiting_asks`` reads ``kind``, from the
        oldest row, as before the fix round."""
        from gateway.routes.chat import _my_waiting_asks

        asks.add("t-k", minutes_ago=60)
        asks.add("t-k", minutes_ago=5)
        asks.rows[0]["kind"] = "confirmation"
        got = asyncio.run(_my_waiting_asks(ORG, ME))
        assert got["t-k"]["kind"] == "confirmation"
        assert got["t-k"]["request_id"] == asks.rows[0]["request_id"]
        assert got["t-k"]["newest_asked_at"] == asks.rows[1]["asked_at"]

    def test_a_thread_id_is_quoted_in_the_link(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.add("t/a&b")
        c = card(run_feed(hr(*EVERY)), "chat:t/a&b")
        assert c["href"] == "/chat?do=open-chat&fill.session=t%2Fa%26b"

    @pytest.mark.parametrize("slug", [None, "", "unknown", "strategy", *_PLATFORM_AGENTS])
    def test_no_card_shows_an_internal_agent_name(self, fakes, asks, monkeypatch, slug):  # noqa: F811
        """WAIT-1a: a member reads the assistant's own name. The row holds the
        slug of the agent that ran, and no part of the card may carry it."""
        _list(monkeypatch, "chat")
        asks.add("t-who", agent=slug)
        c = card(run_feed(hr(*EVERY)), "chat:t-who")
        assert c["title"] == "Metorite asked you a question"
        assert c["entity"]["label"] == "Metorite"
        if slug:
            assert slug not in json.dumps(c)

    def test_the_name_follows_the_brand(self, fakes, asks, monkeypatch):  # noqa: F811
        from acb_common import get_settings

        _list(monkeypatch, "chat")
        monkeypatch.setattr(get_settings(), "brand", "aroh")
        asks.add("t-brand", agent="orchestrator")
        assert card(run_feed(hr(*EVERY)), "chat:t-brand")["title"] == "Aroh asked you a question"

    def test_each_card_has_its_label(self, fakes, away, asks, monkeypatch):  # noqa: F811
        from tests.unit.test_feed_task_kinds import _labels

        labels = _labels()
        assert labels["colleague_out"] == "Colleague away"
        assert labels["agent_asks"] == "Waiting for your answer"


# ── done-when 3 and 4: the HR gate ──────────────────────────────────────────


class TestTheHrGate:
    def test_a_member_without_the_grant_gets_absent_and_the_provider_never_runs(
        self, fakes, away, monkeypatch,  # noqa: F811
    ):
        ran: list[str] = []
        real = shell.REGISTRY["people"]

        async def _spy(user):
            ran.append(user.email)
            return await real.run(user)

        monkeypatch.setitem(shell.REGISTRY, "people", dataclasses.replace(real, run=_spy))
        _list(monkeypatch, "people")
        _share(fakes, COLL)
        away.rows[COLL] = {"name": "Priya", "kind": "away"}
        answer = run_feed(plain(*EVERY))
        assert answer["sources"]["people"] == "absent"
        assert ran == [] and away.calls == []
        assert "colleague_out" not in {c["kind"] for c in answer["cards"]}
        # The same member with the grant runs it: the spy is live.
        run_feed(hr(*EVERY))
        assert ran == [ME]

    def test_a_member_without_people_gets_absent(self, fakes, away, monkeypatch):  # noqa: F811
        _list(monkeypatch, "people")
        answer = run_feed(hr(*FULL))
        assert answer["sources"]["people"] == "absent"
        assert away.calls == []

    def test_away_on_raises_403_without_the_grant_and_opens_no_session(self, monkeypatch):
        from gateway.routes.people import absences

        def _no_session():
            raise AssertionError("away_on opened a session for a member with no grant")

        monkeypatch.setattr(absences, "_tenant_session", _no_session)
        with pytest.raises(HTTPException) as err:
            asyncio.run(absences.away_on(plain("people"), [COLL], datetime(2026, 10, 12).date()))
        assert err.value.status_code == 403

    def test_away_on_with_no_address_opens_no_session(self, monkeypatch):
        from gateway.routes.people import absences

        monkeypatch.setattr(absences, "_tenant_session", lambda: (_ for _ in ()).throw(
            AssertionError("a session for no address")))
        assert asyncio.run(absences.away_on(
            hr("people"), [ME.upper().split("@")[0], ""], datetime(2026, 10, 12).date())) == {}


# ── done-when 5 and 6, and the agent: who never gives a row ─────────────────


class TestWhoGivesNoRow:
    def test_a_partial_absence_gives_no_row(self, fakes, away, monkeypatch):  # noqa: F811
        """The provider half. The R8 suite proves that ``away_on`` gives no
        partial row at all."""
        _list(monkeypatch, "people")
        _share(fakes, COLL)
        away.rows[COLL] = {"name": "Priya", "kind": "partial"}
        answer = run_feed(hr(*EVERY))
        assert answer["sources"]["people"] == "ok"
        assert "colleague_out" not in {c["kind"] for c in answer["cards"]}

    def test_my_own_absence_gives_no_row(self, fakes, away, monkeypatch):  # noqa: F811
        _list(monkeypatch, "people")
        fakes.blocks[ME][0]["assignees"] = [ME.upper(), COLL]
        away.rows[ME] = {"name": "Me", "kind": "away"}
        answer = run_feed(hr(*EVERY))
        assert "colleague_out" not in {c["kind"] for c in answer["cards"]}
        # I am never asked about.
        assert away.calls == [([COLL], _today(fakes))]

    def test_an_agent_co_assignee_gives_no_row(self, fakes, away, monkeypatch):  # noqa: F811
        _list(monkeypatch, "people")
        _share(fakes, AGENT)
        away.rows[AGENT] = {"name": "Bot", "kind": "away"}
        answer = run_feed(hr(*EVERY))
        assert "colleague_out" not in {c["kind"] for c in answer["cards"]}
        assert away.calls == []  # nobody to ask about, so no session

    def test_a_colleague_who_works_today_gives_no_row(self, fakes, away, monkeypatch):  # noqa: F811
        _list(monkeypatch, "people")
        _share(fakes, COLL)
        answer = run_feed(hr(*EVERY))
        assert answer["sources"]["people"] == "ok"
        assert "colleague_out" not in {c["kind"] for c in answer["cards"]}

    def test_another_members_block_never_reaches_the_card(self, fakes, away, monkeypatch):  # noqa: F811
        from tests.unit.test_shell_needs import OTHER

        _list(monkeypatch, "people")
        fakes.blocks[OTHER][0]["assignees"] = [OTHER, COLL]
        away.rows[COLL] = {"name": "Priya", "kind": "away"}
        answer = run_feed(hr(*EVERY))
        assert "colleague_out" not in {c["kind"] for c in answer["cards"]}

    def test_an_absence_read_that_fails_fails_the_source(self, fakes, monkeypatch):  # noqa: F811
        from gateway.routes.people import absences

        async def _down(user, emails, day):
            raise RuntimeError("down")

        monkeypatch.setattr(absences, "away_on", _down)
        _list(monkeypatch, "people")
        _share(fakes, COLL)
        assert run_feed(hr(*EVERY))["sources"]["people"] == "failed"


# ── done-when 8 to 11: the chat negatives ───────────────────────────────────


class TestTheChatNegatives:
    def test_a_question_of_another_member_gives_no_row(self, fakes, asks, monkeypatch):  # noqa: F811
        """The store reads only my questions. A leaky store is held by the
        provider's own check of ``actor_email``."""
        from tests.unit.test_shell_needs import OTHER

        _list(monkeypatch, "chat")
        asks.add("t-theirs", actor=OTHER)
        asks.leaky = True
        answer = run_feed(hr(*EVERY))
        assert answer["sources"]["chat"] == "ok"
        assert "chat:t-theirs" not in _signal_ids(answer)
        assert asks.rooms == []

    def test_a_room_where_i_cannot_send_gives_no_row(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.add("t-viewer", can_send=False)
        asks.add("t-mine")
        answer = run_feed(hr(*EVERY))
        assert "chat:t-viewer" not in _signal_ids(answer)
        assert "chat:t-mine" in _signal_ids(answer)

    def test_a_room_layer_that_answers_none_gives_no_row(self, fakes, asks, monkeypatch):  # noqa: F811
        from gateway.routes import agent as agent_routes

        _list(monkeypatch, "chat")
        asks.add("t-none")
        monkeypatch.setattr(agent_routes, "_resolve_room", lambda *_a: None)
        answer = run_feed(hr(*EVERY))
        assert "chat:t-none" not in _signal_ids(answer)
        # The lookup failed. That is no proof that the member may not send.
        assert answer["sources"]["chat"] == "failed"

    def test_with_durable_asks_off_the_source_is_absent(self, fakes, asks, monkeypatch):  # noqa: F811
        from acb_common import get_settings

        _list(monkeypatch, "chat")
        asks.add("t-ask")
        monkeypatch.setattr(get_settings(), "chat_durable_asks", False)
        answer = run_feed(hr(*EVERY))
        assert answer["sources"]["chat"] == "absent"
        assert asks.reads == 0 and asks.rooms == []

    @pytest.mark.parametrize("orgs", ["", "0c0c0c0c-0000-4000-8000-00000000beef"])
    def test_an_org_off_the_list_gets_absent_and_no_read_runs(
        self, fakes, asks, monkeypatch, orgs,  # noqa: F811
    ):
        """WAIT-1a: ``chat`` is listed for the process, and ``MY_DAY_CHAT_ORGS``
        does not hold the org. So the store and the rooms are never asked."""
        from acb_common import get_settings

        _list(monkeypatch, "chat")
        monkeypatch.setattr(get_settings(), "my_day_chat_orgs", orgs)
        asks.add("t-dark")
        answer = run_feed(hr(*EVERY))
        assert answer["sources"]["chat"] == "absent"
        assert "chat:t-dark" not in _signal_ids(answer)
        assert asks.reads == 0 and asks.rooms == []

    def test_a_flip_of_the_org_list_moves_the_cache_key(self, fakes, asks, monkeypatch):  # noqa: F811
        """Only while ``chat`` is listed, so no other key changes."""
        from acb_common import get_settings
        from gateway.routes.shell import cache

        user = hr(*EVERY)
        keys = {}
        for listed in ("", "chat"):
            for orgs in ("", ORG):
                _list(monkeypatch, listed)
                monkeypatch.setattr(get_settings(), "my_day_chat_orgs", orgs)
                keys[listed, orgs] = cache.features_hash(user)
        assert keys["", ""] == keys["", ORG]
        assert keys["chat", ""] != keys["chat", ORG]

    def test_a_member_without_chat_gets_absent(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.add("t-ask")
        assert run_feed(hr(*FULL))["sources"]["chat"] == "absent"
        assert asks.reads == 0

    def test_a_store_error_fails_the_source(self, fakes, asks, monkeypatch):  # noqa: F811
        """``_my_waiting_asks`` answers None on a database error. An empty
        ``ok`` would hide each question, so the source fails."""
        _list(monkeypatch, "chat")
        asks.error = RuntimeError("down")
        assert run_feed(hr(*EVERY))["sources"]["chat"] == "failed"

    def test_the_question_text_is_a_fact_and_never_a_word_of_the_card(self, fakes, asks, monkeypatch):  # noqa: F811
        """WAIT-2: a model wrote the question. It sits in ``facts`` alone, so the
        title, the why line and each reader of them hold fixed words."""
        _list(monkeypatch, "chat")
        asks.titles = {"t-ask": "Walrus plan"}
        asks.add("t-ask")
        c = card(run_feed(hr(*EVERY)), "chat:t-ask")
        assert (c["facts"]["ask"], c["facts"]["chat"]) == (QUESTION, "Walrus plan")
        rest = json.dumps({k: v for k, v in c.items() if k != "facts"}, default=str)
        assert "zebra" in QUESTION and "zebra" not in rest and "Walrus" not in rest

    def test_two_waiting_chats_give_two_different_cards(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.titles = {"t-1": "Quarterly plan", "t-2": "Hiring"}
        asks.add("t-1", question="Send the plan to the team?")
        asks.add("t-2", question="Which role comes first?")
        answer = run_feed(hr(*EVERY))
        said = {tid: (card(answer, f"chat:{tid}")["facts"]["chat"],
                      card(answer, f"chat:{tid}")["facts"]["ask"]) for tid in ("t-1", "t-2")}
        assert said == {"t-1": ("Quarterly plan", "Send the plan to the team?"),
                        "t-2": ("Hiring", "Which role comes first?")}
        assert asks.asked_titles == [["t-1", "t-2"]], "one read for all the chats"

    def test_a_failed_read_of_the_names_costs_no_card(self, fakes, asks, monkeypatch):  # noqa: F811
        """A partial answer stops Reach for the member, so a missing name must
        not make one. The real read runs here, on a session that fails."""
        import acb_graph
        from gateway.routes import chat as chat_routes

        def down(*_a, **_k):
            raise RuntimeError("the pool is down")

        _list(monkeypatch, "chat")
        monkeypatch.setattr(chat_routes, "_my_chat_titles", _REAL_CHAT_TITLES)
        monkeypatch.setattr(acb_graph, "tenant_session", down)
        asks.add("t-ask")
        answer = run_feed(hr(*EVERY))
        assert answer["sources"]["chat"] == "ok" and "chat" not in answer["capped"]
        facts = card(answer, "chat:t-ask")["facts"]
        assert facts["ask"] == QUESTION and "chat" not in facts

    def test_the_card_never_carries_the_payload(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.add("t-ask")
        answer = run_feed(hr(*EVERY))
        assert "chat:t-ask" in _signal_ids(answer)
        assert PAYLOAD not in json.dumps(answer, default=str)

    def test_a_chat_where_the_member_may_not_send_is_never_named(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.titles = {"t-read": "Walrus plan"}
        asks.add("t-read", can_send=False)
        answer = run_feed(hr(*EVERY))
        assert asks.asked_titles == [[]]
        assert "Walrus" not in json.dumps(answer, default=str)

    def test_the_facts_are_one_clipped_line_with_no_double_quote(self, fakes, asks, monkeypatch):  # noqa: F811
        """The page puts the text in quotes, so the text cannot end them, hold
        a line break or turn the line around."""
        _list(monkeypatch, "chat")
        asks.titles = {"t-ask": 'A "big"\nplan ' + "x" * 200}
        asks.add("t-ask", question='Say \u201cyes\u201d\n\nnow \u202egnp ' + "y" * 400)
        f = card(run_feed(hr(*EVERY)), "chat:t-ask")["facts"]
        assert f["chat"].startswith("A 'big' plan x") and len(f["chat"]) == feed.CHAT_NAME_CLIP
        assert f["ask"].startswith("Say 'yes' now gnp y") and len(f["ask"]) == feed.ASK_CLIP

    def test_a_question_with_no_text_and_a_chat_with_no_name_add_no_fact(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.add("t-ask", question="  ")
        assert set(card(run_feed(hr(*EVERY)), "chat:t-ask")["facts"]) == {"waiting_since", "request_ids"}

    def test_the_new_facts_never_move_the_state_fingerprint(self, fakes, asks, monkeypatch):  # noqa: F811
        """A rename of the chat must not bring a dismissed card back."""
        assert not {"ask", "chat"} & set(state.STATE_FACTS)

    def test_a_thread_id_that_fails_the_pattern_is_skipped(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.add("t bad")
        asks.add("t-good")
        answer = run_feed(hr(*EVERY))
        assert "chat:t-good" in _signal_ids(answer)
        assert not any(s.startswith("chat:t bad") for s in _signal_ids(answer))
        assert asks.rooms == ["t-good"]


# ── WAIT-1a repair: a lookup that failed, and a card that the member hid ────


class TestAFailedRoomLookup:
    """The REAL ``_resolve_room`` on a room store that fails. The question
    still waits, so the answer must not read as whole and must not be kept."""

    @pytest.fixture()
    def store(self, asks, monkeypatch):
        from gateway import rooms
        from gateway.routes import agent as agent_routes

        broken: set[str] = set()

        def load(session_id, email, organization_id):
            if session_id in broken:
                raise RuntimeError("the store is away")
            return None  # no row yet: a room of one, and its member may send

        monkeypatch.setattr(agent_routes, "_resolve_room", _REAL_RESOLVE_ROOM)
        monkeypatch.setattr(rooms, "_load_room", load)
        return broken

    def test_the_other_cards_stay_and_the_answer_is_not_kept(
        self, fakes, asks, store, redis, on, monkeypatch,  # noqa: F811
    ):
        _list(monkeypatch, "chat")
        asks.add("t-broken")
        asks.add("t-good")
        store.add("t-broken")
        user = hr(*EVERY)
        answer, _ = read(user)
        assert [s for s in _signal_ids(answer) if s.startswith("chat:")] == ["chat:t-good"]
        assert answer["sources"]["chat"] == "ok" and "chat" in answer["capped"]
        assert "hidden_chats" not in answer
        assert answer_keys(redis) == []
        # The next poll finds the store, shows the card, and keeps the answer.
        store.clear()
        again, _ = read(user)
        assert {"chat:t-broken", "chat:t-good"} <= set(_signal_ids(again))
        assert "chat" not in again["capped"]
        assert len(answer_keys(redis)) == 1

    def test_no_room_at_all_fails_the_source(self, fakes, asks, store, redis, on, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.add("t-broken")
        store.add("t-broken")
        answer, _ = read(hr(*EVERY))
        assert answer["sources"]["chat"] == "failed"
        assert answer_keys(redis) == []

    def test_a_room_that_i_cannot_send_in_is_no_failure(
        self, fakes, asks, redis, on, monkeypatch,  # noqa: F811
    ):
        _list(monkeypatch, "chat")
        asks.add("t-viewer", can_send=False)
        answer, _ = read(hr(*EVERY))
        assert answer["sources"]["chat"] == "ok" and "chat" not in answer["capped"]
        assert len(answer_keys(redis)) == 1

    def test_reach_plans_nothing_from_it(self, fakes, asks, store, monkeypatch):  # noqa: F811
        from gateway.reach import loop

        _list(monkeypatch, "chat")
        asks.add("t-broken")
        asks.add("t-good")

        async def working(user, day):
            return True

        monkeypatch.setattr(feed, "_working_day", working)
        whole = _bound(lambda: loop.snapshot(ORG, hr(*EVERY)))
        assert whole.complete is True
        store.add("t-broken")
        assert _bound(lambda: loop.snapshot(ORG, hr(*EVERY))).complete is False


class TestTheHiddenChats:
    """``hidden_chats``: the chats that still wait, and whose card the
    member's own snooze or dismiss hides now."""

    @staticmethod
    def _act(answer: dict, sid: str, **item) -> None:
        c = card(answer, sid)
        body = state.StateBody.model_validate({"items": [{
            "signal_id": sid, "state_fp": c["state_fp"], "kind": c["kind"], **item}]})
        assert _bound(lambda: state.post_feed_state(body=body, user=hr(*EVERY))) == {"written": 1}

    def test_a_dismiss_names_the_chat_until_a_new_question(
        self, fakes, asks, redis, on, monkeypatch,  # noqa: F811
    ):
        _list(monkeypatch, "chat")
        asks.add("t-ask")
        user = hr(*EVERY)
        first, _ = read(user)
        # An answer with none keeps its bytes.
        assert "hidden_chats" not in first
        self._act(first, "chat:t-ask", action="dismiss")
        after, _ = read(user)
        assert after["hidden_chats"] == ["chat:t-ask"]
        assert "chat:t-ask" not in _signal_ids(after)
        # The kept answer says the same.
        kept, _ = read(user)
        assert kept["hidden_chats"] == ["chat:t-ask"]
        # A new question in the chat brings the card back.
        asks.add("t-ask", minutes_ago=1)
        _bound(lambda: feed.cache.bump_member(ORG, ME))
        back, _ = read(user)
        assert "chat:t-ask" in _signal_ids(back) and "hidden_chats" not in back

    def test_a_snooze_names_the_chat_until_it_ends(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.add("t-ask")
        user = hr(*EVERY)
        self._act(run_feed(user), "chat:t-ask", action="snooze", until="later_today")
        assert run_feed(user)["hidden_chats"] == ["chat:t-ask"]
        fakes.state_rows[ME]["chat:t-ask"]["snoozed_until"] = fakes.now - timedelta(minutes=1)
        back = run_feed(user)
        assert "chat:t-ask" in _signal_ids(back) and "hidden_chats" not in back

    @pytest.mark.parametrize("until", ["later_today", "tomorrow", "next_week"])
    def test_a_new_question_ends_the_name_of_a_time_snooze(
        self, fakes, asks, monkeypatch, until,  # noqa: F811
    ):
        """The card stays snoozed (rule 1). The row of the run must show the
        new question, so the answer must not name the chat."""
        _list(monkeypatch, "chat")
        asks.add("t-ask")
        user = hr(*EVERY)
        self._act(run_feed(user), "chat:t-ask", action="snooze", until=until)
        assert run_feed(user)["hidden_chats"] == ["chat:t-ask"]
        asks.add("t-ask", minutes_ago=1)
        after = run_feed(user)
        assert "chat:t-ask" not in _signal_ids(after)
        assert "hidden_chats" not in after

    def test_an_answered_question_and_another_app_are_not_named(
        self, fakes, asks, monkeypatch,  # noqa: F811
    ):
        _list(monkeypatch, "chat")
        asks.add("t-ask")
        user = hr(*EVERY)
        first = run_feed(user)
        other = next(c["signal_id"] for c in first["cards"] if c["app"] != "chat")
        self._act(first, "chat:t-ask", action="dismiss")
        self._act(first, other, action="dismiss")
        assert run_feed(user)["hidden_chats"] == ["chat:t-ask"]
        asks.rows.clear()
        assert "hidden_chats" not in run_feed(user)

    def test_an_expired_card_is_not_named(self, fakes):  # noqa: F811
        c = {"signal_id": "chat:t", "facts": {"waiting_since": "a"}, "expires_at": None}
        row = {"state": "dismissed", "fingerprint": state.state_fp("chat:t", c["facts"])}
        assert state.held_ids([c], {"chat:t": row}, fakes.now) == {"chat:t"}
        gone = {**c, "expires_at": (fakes.now - timedelta(minutes=1)).isoformat()}
        assert state.held_ids([gone], {"chat:t": row}, fakes.now) == frozenset()

    def test_the_learned_join_names_it_too(self, fakes, asks, monkeypatch):  # noqa: F811
        _list(monkeypatch, "chat")
        asks.add("t-ask")
        user = hr(*EVERY)
        self._act(run_feed(user), "chat:t-ask", action="dismiss")

        async def taught(*_a):
            return state.Learned()

        monkeypatch.setattr(state, "learned", taught)
        assert run_feed(user)["hidden_chats"] == ["chat:t-ask"]


# ── done-when 13: the reads ─────────────────────────────────────────────────


class TestTheReads:
    def test_people_makes_three_reads_at_most(self, fakes, away, monkeypatch):  # noqa: F811
        _list(monkeypatch, "people")
        _share(fakes, COLL)
        away.rows[COLL] = {"name": "Priya", "kind": "away"}
        fakes.calls.clear()
        _bound(lambda: feed._people(hr(*EVERY)))
        made = [c[0] for c in fakes.calls]
        assert made == ["get_user_settings", "my_calendar"]
        assert len(made) + len(away.calls) == 3

    def test_chat_reads_one_plus_one_for_each_thread_and_15_threads(
        self, fakes, asks, monkeypatch,  # noqa: F811
    ):
        _list(monkeypatch, "chat")
        for n in range(20):
            asks.add(f"t-{n:02d}", minutes_ago=100 - n)
        found = _bound(lambda: feed._chat(hr(*EVERY)))
        assert asks.reads == 1
        assert len(asks.rooms) == feed.CHAT_THREADS == 15
        # The oldest threads first, and the newest five are cut.
        assert asks.rooms == [f"t-{n:02d}" for n in range(15)]
        assert found.capped is True
        assert len(found.signals()) == 15


# ── done-when 12: the bumps, and a bump never breaks a write ────────────────


class _Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


@pytest.fixture()
def cache_on(monkeypatch):
    from acb_common.settings import get_settings

    monkeypatch.setattr(get_settings(), "my_day_cache", True)


class TestTheAdminAbsenceWritesBumpTheOrg:
    @pytest.fixture()
    def writes(self, cache_on, monkeypatch):
        from gateway.routes.people import absences
        from gateway.routes.shell import cache

        got: list[str] = []

        async def _set(org, _msg):
            got.append(org)

        monkeypatch.setattr(cache, "_set_org_version", _set)
        monkeypatch.setattr(absences, "_tenant_session", lambda: _Session())

        async def _authorized(db, pid, user, *, write):
            return SimpleNamespace(id=pid, email=COLL)

        async def _created(db, pid, body, by):
            return {"id": "a-1"}

        async def _deleted(db, pid, aid):
            return aid == "a-1"

        monkeypatch.setattr(absences, "_authorized", _authorized)
        monkeypatch.setattr(absences, "create_absence", _created)
        monkeypatch.setattr(absences, "delete_absence", _deleted)
        return got

    def _body(self):
        from gateway.routes.people.absences import AbsenceIn

        return AbsenceIn(starts_on="2026-10-20", ends_on="2026-10-21")

    def test_post_and_delete_bump_the_org_version(self, writes):
        from gateway.routes.people import absences

        asyncio.run(absences.add_absence("p-1", self._body(), user=hr("people")))
        assert writes == [ORG]
        asyncio.run(absences.remove_absence("p-1", "a-1", user=hr("people")))
        assert writes == [ORG, ORG]

    def test_a_delete_that_deleted_nothing_bumps_nothing(self, writes):
        from gateway.routes.people import absences

        with pytest.raises(HTTPException):
            asyncio.run(absences.remove_absence("p-1", "a-9", user=hr("people")))
        assert writes == []

    def test_with_the_cache_off_nothing_bumps(self, writes, monkeypatch):
        from acb_common.settings import get_settings
        from gateway.routes.people import absences

        monkeypatch.setattr(get_settings(), "my_day_cache", False)
        asyncio.run(absences.add_absence("p-1", self._body(), user=hr("people")))
        assert writes == []

    def test_a_bump_that_raises_never_fails_the_write(self, writes, monkeypatch):
        from gateway.routes.people import absences
        from gateway.routes.shell import cache

        async def _boom(org):
            raise RuntimeError("bump down")

        monkeypatch.setattr(cache, "bump_org", _boom)
        assert asyncio.run(absences.add_absence("p-1", self._body(),
                                                user=hr("people"))) == {"id": "a-1"}
        assert asyncio.run(absences.remove_absence("p-1", "a-1", user=hr("people"))) == {
            "deleted": "a-1"}

    def test_redis_down_never_fails_the_write(self, cache_on, monkeypatch):
        from gateway.routes.people import absences
        from gateway.routes.shell import cache

        def _down():
            raise ConnectionError("redis down")

        monkeypatch.setattr(cache, "_redis", _down)
        monkeypatch.setattr(absences, "_tenant_session", lambda: _Session())

        async def _authorized(db, pid, user, *, write):
            return SimpleNamespace(id=pid, email=COLL)

        async def _created(db, pid, body, by):
            return {"id": "a-1"}

        monkeypatch.setattr(absences, "_authorized", _authorized)
        monkeypatch.setattr(absences, "create_absence", _created)
        assert asyncio.run(absences.add_absence("p-1", self._body(),
                                                user=hr("people"))) == {"id": "a-1"}

    def test_a_bump_that_hangs_is_cut_off(self, writes, monkeypatch):
        from gateway.routes.people import absences
        from gateway.routes.shell import cache

        async def _hang(org):
            await asyncio.sleep(30)

        monkeypatch.setattr(cache, "bump_org", _hang)
        monkeypatch.setattr(cache, "BUMP_SAFE_WAIT_S", 0.01)
        out = asyncio.run(asyncio.wait_for(
            absences.add_absence("p-1", self._body(), user=hr("people")), 20))
        assert out == {"id": "a-1"}


class _Store:
    """``chat_pending_ask`` in memory, for the two writes."""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    def insert_ask(self, org, row):
        self.rows[row["request_id"]] = {**row, "state": "open"}
        return True

    def move_ask(self, org, rid, *, to, from_states, answer=None):
        row = self.rows.get(rid)
        if row is None or row["state"] not in from_states:
            return None
        row["state"] = to
        return dict(row)


class TestTheQuestionWritesBumpTheMember:
    @pytest.fixture()
    def store(self, monkeypatch):
        from gateway.routes.shell import cache

        s = _Store()
        s.bumps = []

        async def _incr(org, op, event):
            s.bumps.append(org)

        monkeypatch.setattr(pending_ask, "insert_ask", s.insert_ask)
        monkeypatch.setattr(pending_ask, "move_ask", s.move_ask)

        async def _facts(thread_id):
            return ORG, "run-1", "projects-assistant", ME

        monkeypatch.setattr(pending_ask, "_run_facts", _facts)
        monkeypatch.setattr(cache, "_bump", _incr)
        pending_ask._reset_for_tests()
        yield s
        pending_ask._reset_for_tests()

    def _ask(self) -> object:
        rid = uuid.uuid4().hex
        return pending_ask.CardAsk(request_id=rid, kind="ask_user", question=QUESTION,
                                   payload={"request_id": rid})

    def _member_bumps(self, monkeypatch) -> list[tuple[str, str]]:
        from gateway.routes.shell import cache

        got: list[tuple[str, str]] = []
        real = cache.bump_member

        async def _spy(org, email):
            got.append((org, email))
            await real(org, email)

        monkeypatch.setattr(cache, "bump_member", _spy)
        return got

    def test_an_insert_and_a_settle_bump_the_member(self, store, cache_on, monkeypatch):
        got = self._member_bumps(monkeypatch)
        ask = self._ask()

        async def go():
            assert await pending_ask._record("t-1", ask) == ORG
            pending_ask._INSERTS[ask.request_id] = asyncio.get_running_loop().create_task(
                asyncio.sleep(0, result=ORG))
            await pending_ask.settle(ask.request_id, answer="Yes")

        asyncio.run(go())
        assert got == [(ORG, ME), (ORG, ME)]
        assert store.bumps == [ORG, ORG]
        assert store.rows[ask.request_id]["state"] == "answered"

    def test_with_the_cache_off_nothing_bumps(self, store, monkeypatch):
        from acb_common.settings import get_settings

        monkeypatch.setattr(get_settings(), "my_day_cache", False)
        asyncio.run(pending_ask._record("t-1", self._ask()))
        assert store.bumps == []

    def test_a_settle_that_moved_no_row_bumps_nothing(self, store, cache_on, monkeypatch):
        got = self._member_bumps(monkeypatch)

        async def go():
            pending_ask._INSERTS["r-gone"] = asyncio.get_running_loop().create_task(
                asyncio.sleep(0, result=ORG))
            await pending_ask.settle("r-gone", answer=None)

        asyncio.run(go())
        assert got == []

    def test_a_bump_that_raises_never_breaks_the_ask(self, store, cache_on, monkeypatch):
        from gateway.routes.shell import cache

        async def _boom(org, email):
            raise RuntimeError("bump down")

        monkeypatch.setattr(cache, "bump_member", _boom)
        ask = self._ask()

        async def go():
            org = await pending_ask._record("t-1", ask)
            pending_ask._INSERTS[ask.request_id] = asyncio.get_running_loop().create_task(
                asyncio.sleep(0, result=org))
            await pending_ask.settle(ask.request_id, answer="Yes")
            return org

        assert asyncio.run(go()) == ORG
        assert store.rows[ask.request_id]["state"] == "answered"

    def test_redis_down_never_breaks_the_ask(self, cache_on, monkeypatch):
        from gateway.routes.shell import cache

        s = _Store()
        monkeypatch.setattr(pending_ask, "insert_ask", s.insert_ask)
        monkeypatch.setattr(pending_ask, "move_ask", s.move_ask)

        async def _facts(thread_id):
            return ORG, "run-1", "projects-assistant", ME

        def _down():
            raise ConnectionError("redis down")

        monkeypatch.setattr(pending_ask, "_run_facts", _facts)
        monkeypatch.setattr(cache, "_redis", _down)
        ask = self._ask()
        assert asyncio.run(pending_ask._record("t-1", ask)) == ORG
        assert s.rows[ask.request_id]["state"] == "open"

    def test_a_bump_that_hangs_is_cut_off(self, store, cache_on, monkeypatch):
        from gateway.routes.shell import cache

        async def _hang(org, email):
            await asyncio.sleep(30)

        monkeypatch.setattr(cache, "bump_member", _hang)
        monkeypatch.setattr(cache, "BUMP_SAFE_WAIT_S", 0.01)
        out = asyncio.run(asyncio.wait_for(pending_ask._record("t-1", self._ask()), 20))
        assert out == ORG

    def test_a_failed_insert_bumps_nothing(self, store, cache_on, monkeypatch):
        def _fails(org, row):
            raise RuntimeError("db down")

        monkeypatch.setattr(pending_ask, "insert_ask", _fails)
        assert asyncio.run(pending_ask._record("t-1", self._ask())) is None
        assert store.bumps == []


# ── fix round 1: the late answer and the delete end a question too ──────────


class TestTheLateAnswerBumpsTheMember:
    @pytest.fixture()
    def late(self, cache_on, monkeypatch):
        from acb_common import get_settings
        from gateway import chat_recovery
        from gateway.routes.shell import cache

        monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
        s = _Store()
        s.bumps = []
        rid = uuid.uuid4().hex
        s.rows[rid] = {"request_id": rid, "thread_id": "t-late", "actor_email": ME,
                       "state": "parked"}

        def _read(org, request_id):
            row = s.rows.get(request_id)
            return dict(row) if row and row["state"] in pending_ask.WAITING else None

        async def _resend(thread_id, row, answer, *, organization_id):
            return "RESEND"

        async def _incr(org, op, event):
            s.bumps.append(org)

        monkeypatch.setattr(pending_ask, "read_ask", _read)
        monkeypatch.setattr(pending_ask, "move_ask", s.move_ask)
        monkeypatch.setattr(chat_recovery, "card_answer_from_ask", _resend)
        monkeypatch.setattr(cache, "_bump", _incr)
        s.rid = rid
        return s

    def _answer(self, rid: str):
        from gateway.routes import agent as agent_routes

        req = agent_routes.UserInputResponseRequest(request_id=rid, answer="Yes",
                                                    thread_id="t-late")
        return asyncio.run(asyncio.wait_for(
            agent_routes._late_answer_from_row(req, plain("chat")), 20))

    def test_a_late_answer_bumps_the_member_it_asked(self, late, monkeypatch):
        got = TestTheQuestionWritesBumpTheMember()._member_bumps(monkeypatch)
        assert self._answer(late.rid) == ("RESEND", True)
        assert late.rows[late.rid]["state"] == "answered"
        assert got == [(ORG, ME)] and late.bumps == [ORG]

    def test_an_answer_that_found_no_waiting_row_bumps_nothing(self, late, monkeypatch):
        got = TestTheQuestionWritesBumpTheMember()._member_bumps(monkeypatch)
        late.rows[late.rid]["state"] = "answered"
        assert self._answer(late.rid) == (None, False)
        assert got == []

    def test_a_bump_that_raises_never_breaks_the_answer(self, late, monkeypatch):
        from gateway.routes.shell import cache

        async def _boom(org, email):
            raise RuntimeError("bump down")

        monkeypatch.setattr(cache, "bump_member", _boom)
        assert self._answer(late.rid) == ("RESEND", True)
        assert late.rows[late.rid]["state"] == "answered"

    def test_a_bump_that_hangs_is_cut_off(self, late, monkeypatch):
        from gateway.routes.shell import cache

        async def _hang(org, email):
            await asyncio.sleep(30)

        monkeypatch.setattr(cache, "bump_member", _hang)
        monkeypatch.setattr(cache, "BUMP_SAFE_WAIT_S", 0.01)
        assert self._answer(late.rid) == ("RESEND", True)


class TestTheChatDeleteBumpsTheOrg:
    @pytest.fixture()
    def deleting(self, cache_on, monkeypatch):
        from acb_common import get_settings
        from gateway.routes import chat as chat_routes
        from gateway.routes import workspace
        from gateway.routes.shell import cache

        monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
        got: list[str] = []

        async def _set(org, _msg):
            got.append(org)

        async def _purge(*_a, **_k):
            return None

        monkeypatch.setattr(cache, "_set_org_version", _set)
        monkeypatch.setattr(workspace, "purge_thread_files", _purge)
        monkeypatch.setattr(chat_routes, "_may_delete_session", lambda *_a, **_k: True)
        monkeypatch.setattr(chat_routes, "_delete_session", lambda *_a, **_k: True)
        return got

    def _delete(self):
        from gateway.routes import chat as chat_routes

        return asyncio.run(asyncio.wait_for(
            chat_routes.delete_session("t-gone", user=plain("chat")), 20))

    def test_a_delete_bumps_the_org(self, deleting):
        assert self._delete() is None
        assert deleting == [ORG]

    def test_with_durable_asks_off_a_delete_bumps_nothing(self, deleting, monkeypatch):
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "chat_durable_asks", False)
        self._delete()
        assert deleting == []

    def test_a_delete_that_found_no_chat_bumps_nothing(self, deleting, monkeypatch):
        from gateway.routes import chat as chat_routes

        monkeypatch.setattr(chat_routes, "_delete_session", lambda *_a, **_k: False)
        with pytest.raises(HTTPException):
            self._delete()
        assert deleting == []

    def test_a_bump_that_raises_or_hangs_never_breaks_the_delete(self, deleting, monkeypatch):
        from gateway.routes.shell import cache

        async def _boom(org):
            raise RuntimeError("bump down")

        monkeypatch.setattr(cache, "bump_org", _boom)
        assert self._delete() is None

        async def _hang(org):
            await asyncio.sleep(30)

        monkeypatch.setattr(cache, "bump_org", _hang)
        monkeypatch.setattr(cache, "BUMP_SAFE_WAIT_S", 0.01)
        assert self._delete() is None
