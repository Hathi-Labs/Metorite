"""NDG-2 (Metorite 7004), R8: a chat question that got too old, in My Day on a
REAL Postgres (``proactive_reach.md`` §19.2, ``chat_run_continuity.md`` §4.12).

``pending_ask.expired_asks`` runs its real SQL as the app role under FORCE row
level security, on the catalog of ``test_h3_rls_promotion_rehearsal.py``. The
suite shows that:

* the item is for the member that the chat asked, in that org only;
* the message of "Ask again" takes the item away, and the stored call of the
  old card never runs;
* the retention rules hold: the prune clears the call at ``expires_at`` and
  deletes the row 7 days later, and the item leaves then.

The hermetic half is ``test_feed_ask_again.py``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import json
import uuid

import pytest

pytest.importorskip("sqlalchemy")
pending_ask = pytest.importorskip("orchestrator.pending_ask")

from acb_common import get_settings  # noqa: E402
from acb_common.db import tenant_session  # noqa: E402
from gateway.routes import agent as agent_routes  # noqa: E402
from gateway.routes.shell import state  # noqa: E402
from sqlalchemy import text  # noqa: E402

# Shared rather than copied. Fixtures are used by name, so the imports are
# load-bearing.
from tests.unit.test_email_keep_separate import (  # noqa: E402, F401
    _DB_GATE,
    _as_member,
    app_engine,
    promoted,
)
from tests.unit.test_feed_people_chat_kinds_r8 import (  # noqa: E402, F401
    _by_kind,
    _feed,
    _one_instant,
    _user,
    as_app,
)
from tests.unit.test_h3_rls_promotion_rehearsal import _APP_ROLE  # noqa: E402

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ME = f"aa-me-{TAG}@ndg2.test"
OTHER = f"aa-other-{TAG}@ndg2.test"
#: The argument of the stored call, and the words of the question. Neither may
#: leave the row.
SENTINEL = f"zebra-{TAG}"
KIND = "agent_ask_expired"


@pytest.fixture(scope="module")
def people(promoted):  # noqa: F811
    with promoted.admin_engine.begin() as c:
        for email in (ME, OTHER):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, 'Name', 'employee', 'active', CAST(:o AS uuid))"),
                {"e": email, "o": promoted.org_b})
        c.execute(text(
            f"GRANT EXECUTE ON FUNCTION public.chat_session_exists(text) TO {_APP_ROLE}"))
    return promoted


class World:
    """Rows of one test, written as the superuser. Each time is the clock of
    the database, as in the product."""

    def __init__(self, p) -> None:
        self.p = p
        self.threads: list[str] = []

    def run(self, sql: str, **params):
        with self.p.admin_engine.begin() as c:
            return c.execute(text(sql), params)

    def chat(self, *, owner: str = ME, org: str | None = None) -> str:
        tid = f"aa-{uuid.uuid4().hex[:12]}"
        self.threads.append(tid)
        self.run("INSERT INTO chat_session (id, user_id, agent_name, title, organization_id) "
                 "VALUES (:id, :u, 'orchestrator', 'a chat', :o)",
                 id=tid, u=owner, o=org or self.p.org_b)
        return tid

    def ask(self, tid: str, *, actor: str = ME, org: str | None = None, days_past: float = 1,
            state: str = "parked", kind: str = "confirmation", settled_ago: float = 0) -> str:
        """A question that expired ``days_past`` days ago, with a stored call.
        A negative number is a question that still waits. ``settled_ago`` is the
        age in days of the answer or the close."""
        rid = uuid.uuid4().hex
        self.run(
            "INSERT INTO chat_pending_ask (organization_id, request_id, thread_id, actor_email, "
            "agent_name, kind, question, payload, stored_call, state, answered_at, asked_at, "
            "expires_at) VALUES (CAST(:o AS uuid), :r, :t, :a, 'orchestrator', :k, :q, "
            "CAST(:p AS jsonb), CAST(:s AS jsonb), :st, "
            "CASE WHEN :st IN ('answered', 'closed') THEN now() - make_interval(secs => :ago) END, "
            "now() - make_interval(secs => :past) - interval '7 days', "
            "now() - make_interval(secs => :past))",
            o=org or self.p.org_b, r=rid, t=tid, a=actor, k=kind, q=SENTINEL,
            p=json.dumps({"request_id": rid, "title": SENTINEL}),
            s=json.dumps({"tool": "set_reminder", "args": {"title": SENTINEL}}),
            st=state, past=days_past * 86400, ago=settled_ago * 86400)
        return rid

    def says(self, tid: str, *, who: str = ME, days_ago: float = 0, role: str = "user") -> None:
        self.run("INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
                 "author_email, author_kind, created_at, organization_id) VALUES (:i, :t, :r, 'hi', "
                 "1, :w, 'human', now() - make_interval(secs => :s), CAST(:o AS uuid))",
                 i=uuid.uuid4().hex, t=tid, r=role, w=who, s=days_ago * 86400, o=self.p.org_b)

    def row(self, rid: str) -> dict | None:
        with self.p.admin_engine.begin() as c:
            r = c.execute(text("SELECT state, stored_call, answer FROM chat_pending_ask "
                               "WHERE request_id = :r"), {"r": rid}).first()
        return dict(r._mapping) if r is not None else None

    def clean(self) -> None:
        self.run("DELETE FROM chat_pending_ask WHERE thread_id = ANY(:t)", t=self.threads)
        self.run("DELETE FROM chat_message WHERE session_id = ANY(:t)", t=self.threads)
        self.run("DELETE FROM chat_session WHERE id = ANY(:t)", t=self.threads)
        self.run("DELETE FROM my_day_card_state WHERE signal_id = ANY(:s)",
                 s=[f"chat:{t}" for t in self.threads])


@pytest.fixture()
def world(as_app, people, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "new_chat_items_orgs", as_app.org_b)
    w = World(as_app)
    try:
        yield w
    finally:
        w.clean()


async def _mine(w: World, monkeypatch, email: str = ME) -> dict:
    answer = await _feed(w.p, monkeypatch, _user(email, w.p.org_b), listed="chat")
    assert answer["sources"]["chat"] == "ok"
    return answer


async def _threads(w: World, monkeypatch, email: str = ME) -> set[str]:
    got = _by_kind(await _mine(w, monkeypatch, email), KIND)
    return {sid.removeprefix("chat:") for sid in got}


class TestWhoSeesIt:
    async def test_the_expired_row_shows_for_its_member_only(self, world, monkeypatch):
        tid = world.chat()
        rid = world.ask(tid)
        # OTHER owns a chat too, and the same address of ME is asked in org A.
        theirs = world.chat(owner=OTHER)
        world.ask(theirs, actor=OTHER)
        far = world.chat(org=world.p.org_a)
        world.ask(far, org=world.p.org_a)

        answer = await _mine(world, monkeypatch)
        cards = _by_kind(answer, KIND)
        assert set(cards) == {f"chat:{tid}"}
        c = cards[f"chat:{tid}"]
        assert (c["title"], c["group"], c["why_key"], c["folded"]) == (
            "This question is too old to answer", "needs_you", "ask_expired", [])
        assert [(a["label"], a["way"], a["act"], a["act_ref"]) for a in c["acts"]] == [
            ("Ask again", "tap", "ask_again", tid)]
        assert c["facts"]["request_ids"] == [rid]
        # No text of the model, and no argument of the call.
        assert SENTINEL not in json.dumps(answer, default=str)
        assert await _threads(world, monkeypatch, OTHER) == {theirs}

    async def test_another_org_reads_only_its_own_row(self, world, monkeypatch):
        world.ask(world.chat())
        far = world.chat(org=world.p.org_a)
        world.ask(far, org=world.p.org_a)
        rows = pending_ask.expired_asks(world.p.org_a, actor_email=ME)
        assert [r["thread_id"] for r in rows] == [far]
        assert not {"stored_call", "payload", "question"} & set(rows[0])

    async def test_the_predicates_hold_on_a_session_that_bypasses_rls(self, world):
        """The superuser reads each tenant. So only the SQL can filter."""
        tid = world.chat()
        world.ask(tid)
        world.ask(world.chat(org=world.p.org_a), org=world.p.org_a)
        world.ask(world.chat(owner=OTHER), actor=OTHER)
        with world.p.admin_engine.begin() as c:
            rows = c.execute(text(pending_ask._EXPIRED_SQL), {
                "org": world.p.org_b, "actor": ME, "keep": 7,
                "waiting": list(pending_ask.WAITING),
                "settled": list(pending_ask.SETTLED)}).fetchall()
        assert [r.thread_id for r in rows] == [tid]

    async def test_an_org_off_the_list_sees_no_item(self, world, monkeypatch):
        world.ask(world.chat())
        for orgs in ("", world.p.org_a):
            monkeypatch.setattr(get_settings(), "new_chat_items_orgs", orgs)
            assert await _threads(world, monkeypatch) == set()

    async def test_a_chat_that_the_shell_may_not_write_in_has_no_ask_again(
        self, world, monkeypatch,
    ):
        """A room and an archived chat offer the door. A chat where the member
        cannot send, and a deleted chat, give no item."""
        room, archived, viewer = world.chat(), world.chat(), world.chat(owner=OTHER)
        for tid in (room, archived, viewer, f"aa-deleted-{TAG}"):
            world.ask(tid)
        world.threads.append(f"aa-deleted-{TAG}")
        for who, role in ((ME, "owner"), (OTHER, "member")):
            world.run("INSERT INTO chat_session_participant (session_id, subject, role, "
                      "organization_id) VALUES (:s, :w, :r, CAST(:o AS uuid))",
                      s=room, w=who, r=role, o=world.p.org_b)
        world.run("UPDATE chat_session SET archived_at = now() WHERE id = :s", s=archived)
        cards = _by_kind(await _mine(world, monkeypatch), KIND)
        assert set(cards) == {f"chat:{room}", f"chat:{archived}"}
        for c in cards.values():
            assert [(a["id"], a["way"]) for a in c["acts"]] == [("open-chat", "open")]


class TestTheActNeverRunsTheOldCall:
    async def test_the_message_ends_the_item_and_the_call_stays_unread(self, world, monkeypatch):
        """The act is one message. The run route writes it with
        ``_write_prompt_row``. The old row then moves nowhere, no claim takes
        its call, and the item is gone."""
        ran: list[str] = []
        for name in ("claim_stored_call", "claim_declined_call", "read_stored_call", "move_ask"):
            real = getattr(pending_ask, name)
            monkeypatch.setattr(pending_ask, name,
                                lambda *a, _n=name, _r=real, **k: ran.append(_n) or _r(*a, **k))
        tid = world.chat()
        rid = world.ask(tid)
        before = world.row(rid)
        assert before["stored_call"]["args"] == {"title": SENTINEL}, "non-vacuity"
        assert await _threads(world, monkeypatch) == {tid}
        prompt = agent_routes.PromptToSave(
            message_id=uuid.uuid4().hex, content="Please ask me again.", timestamp_ms=1)
        assert agent_routes._write_prompt_row(
            tid, prompt, member=ME, agent_name="orchestrator", organization_id=world.p.org_b)
        assert await _threads(world, monkeypatch) == set()
        assert ran == []
        assert world.row(rid) == before
        # And nothing else can run it: each door of the call refuses the row.
        org = world.p.org_b
        assert pending_ask.read_ask(org, rid) is None
        assert pending_ask.read_stored_call(org, rid) is None
        assert pending_ask.claim_stored_call(
            org, rid, member=ME, thread_id=tid, answer="APPROVE") is None
        assert pending_ask.move_ask(
            org, rid, to="answered", from_states=pending_ask.WAITING, answer="APPROVE") is None
        assert world.row(rid) == before

    async def test_a_new_card_takes_the_place_and_the_old_item_stays_away(
        self, world, monkeypatch,
    ):
        """Mira asks on a new card. The live card shows, once. After its answer
        the old item does not come back, also with no message in the chat."""
        tid = world.chat()
        world.ask(tid)
        new = world.ask(tid, days_past=-7)  # asked now
        answer = await _mine(world, monkeypatch)
        assert _by_kind(answer, KIND) == {}
        assert _by_kind(answer, "agent_asks")[f"chat:{tid}"]["facts"]["request_ids"] == [new]
        assert pending_ask.move_ask(world.p.org_b, new, to="answered",
                                    from_states=("parked",), answer="APPROVE")
        answer = await _mine(world, monkeypatch)
        assert not [c for c in answer["cards"] if c["signal_id"] == f"chat:{tid}"]

    async def test_a_live_question_from_before_the_expiry_wins_too(self, world, monkeypatch):
        """One chat, one card. When the live one goes with no answer, the old
        one shows again, because the member did nothing in the chat."""
        tid = world.chat()
        old = world.ask(tid, days_past=1)
        live = world.ask(tid, days_past=-2)
        answer = await _mine(world, monkeypatch)
        assert _by_kind(answer, KIND) == {} and f"chat:{tid}" in _by_kind(answer, "agent_asks")
        world.run("DELETE FROM chat_pending_ask WHERE request_id = :r", r=live)
        got = _by_kind(await _mine(world, monkeypatch), KIND)
        assert got[f"chat:{tid}"]["facts"]["request_ids"] == [old]
        # An answer to another card, after the expiry, ends it.
        world.ask(tid, days_past=-3, state="answered")
        assert await _threads(world, monkeypatch) == set()


class TestWhenItEnds:
    async def test_only_the_members_own_message_after_the_expiry_ends_it(
        self, world, monkeypatch,
    ):
        quiet, before, by_other, by_mira, after = (world.chat() for _ in range(5))
        for tid in (quiet, before, by_other, by_mira, after):
            world.ask(tid, days_past=1)
        world.says(before, days_ago=2)
        world.says(by_other, who=OTHER)
        world.says(by_mira, role="assistant")
        world.says(after, who=ME.upper(), days_ago=0.5)
        assert await _threads(world, monkeypatch) == {quiet, before, by_other, by_mira}

    async def test_the_read_itself_holds_the_two_ends(self, world):
        """The feed would hide both rows too. So this asks the read alone."""
        live, gone, old = world.chat(), world.chat(), world.chat()
        world.ask(live, days_past=-1)
        world.ask(gone, days_past=7.1)
        world.ask(old, days_past=6.9)
        rows = pending_ask.expired_asks(world.p.org_b, actor_email=ME)
        assert [r["thread_id"] for r in rows] == [old]

    async def test_a_newer_question_ends_it_also_when_nobody_answered_that_one(
        self, world, monkeypatch,
    ):
        tid = world.chat()
        world.ask(tid, days_past=1)
        new = world.ask(tid, days_past=-7)
        assert pending_ask.expired_asks(world.p.org_b, actor_email=ME) == []
        assert pending_ask.move_ask(world.p.org_b, new, to="closed", from_states=("parked",))
        assert await _threads(world, monkeypatch) == set()

    @pytest.mark.parametrize("settled", ["answered", "closed"])
    async def test_a_later_card_settled_before_the_expiry_ends_it(
        self, world, monkeypatch, settled,
    ):
        """The member changed the approval in words, and settled the new card.
        After a yes the act is done, so nothing may offer it again. The control
        chat has the same words and no later card."""
        tid, words_only = world.chat(), world.chat()
        world.ask(tid, days_past=1)
        world.ask(words_only, days_past=1)
        for t in (tid, words_only):
            world.says(t, days_ago=7.8)
        world.ask(tid, days_past=0.7, state=settled, settled_ago=7.6)
        assert await _threads(world, monkeypatch) == {words_only}

    async def test_a_decline_after_the_expiry_ends_it(self, world, monkeypatch):
        """The declined card can be the later one, or an older one of the chat."""
        later, older = world.chat(), world.chat()
        for tid in (later, older):
            world.ask(tid, days_past=1)
        assert await _threads(world, monkeypatch) == {later, older}
        world.ask(later, days_past=0.7, state="closed", settled_ago=0.8)
        world.ask(older, days_past=1.2, state="closed", settled_ago=0.8)
        assert await _threads(world, monkeypatch) == set()

    @pytest.mark.parametrize("settled", ["answered", "closed"])
    async def test_an_older_card_settled_after_the_question_came_ends_it(
        self, world, monkeypatch, settled,
    ):
        """The member scrolled up and said yes to the older card, after the newer
        one came. The act is done, so the newer card may not offer it again."""
        tid = world.chat()
        old = world.ask(tid, days_past=1.2, state=settled, settled_ago=7.5)
        world.ask(tid, days_past=1)
        assert await _threads(world, monkeypatch) == set()
        # The known limit: the row of the older card goes first (`prune`).
        world.run("DELETE FROM chat_pending_ask WHERE request_id = :r", r=old)
        assert await _threads(world, monkeypatch) == {tid}

    async def test_an_older_card_settled_before_the_question_came_keeps_it(
        self, world, monkeypatch,
    ):
        tid = world.chat()
        world.ask(tid, days_past=1.2, state="answered", settled_ago=8.1)
        world.ask(tid, days_past=1)
        assert await _threads(world, monkeypatch) == {tid}

    async def test_a_later_card_that_nobody_settled_keeps_it(self, world, monkeypatch):
        """While the later card waits it shows. When it expires too, one item
        names both questions."""
        tid = world.chat()
        old = world.ask(tid, days_past=1)
        later = world.ask(tid, days_past=-1)
        assert [r["request_id"] for r in pending_ask.expired_asks(
            world.p.org_b, actor_email=ME)] == [old]
        answer = await _mine(world, monkeypatch)
        assert _by_kind(answer, KIND) == {} and f"chat:{tid}" in _by_kind(answer, "agent_asks")
        world.run("UPDATE chat_pending_ask SET expires_at = now() - interval '1 hour' "
                  "WHERE request_id = :r", r=later)
        got = _by_kind(await _mine(world, monkeypatch), KIND)
        assert got[f"chat:{tid}"]["facts"]["request_ids"] == sorted([old, later])

    async def test_the_cards_of_another_member_in_the_room_never_end_mine(
        self, world, monkeypatch,
    ):
        room = world.chat()
        for who, role in ((ME, "owner"), (OTHER, "member")):
            world.run("INSERT INTO chat_session_participant (session_id, subject, role, "
                      "organization_id) VALUES (:s, :w, :r, CAST(:o AS uuid))",
                      s=room, w=who, r=role, o=world.p.org_b)
        world.ask(room, days_past=1)
        world.ask(room, actor=OTHER, days_past=0.7, state="answered")
        world.ask(room, actor=OTHER, days_past=-7)
        assert await _threads(world, monkeypatch) == {room}

    async def test_a_settled_question_gives_no_item(self, world, monkeypatch):
        for state_ in ("answered", "closed"):
            world.ask(world.chat(), state=state_)
        assert await _threads(world, monkeypatch) == set()

    async def test_the_prune_keeps_both_rules_and_the_item_goes_with_the_row(
        self, world, monkeypatch,
    ):
        """At ``expires_at`` the call goes and the item stays. 7 days later the
        row goes, and the item with it. The item does not wait for a late prune."""
        young, late = world.chat(), world.chat()
        r_young, r_late = world.ask(young, days_past=1), world.ask(late, days_past=7.5)
        assert await _threads(world, monkeypatch) == {young}  # before any prune
        assert world.row(r_late) is not None
        async with _as_member(world.p, world.p.org_b), tenant_session() as db:
            deleted, cleared = await pending_ask.prune(db)
        assert deleted >= 1 and cleared >= 1
        assert world.row(r_late) is None
        assert world.row(r_young)["stored_call"] is None
        assert await _threads(world, monkeypatch) == {young}

    async def test_a_dismiss_of_the_live_card_holds_after_the_expiry(self, world, monkeypatch):
        """The question did not change, so the member's own dismiss holds. An
        expired question is no waiting chat, so ``hidden_chats`` leaves it out."""
        tid = world.chat()
        rid = world.ask(tid, days_past=-1)
        sid = f"chat:{tid}"
        live = _by_kind(await _mine(world, monkeypatch), "agent_asks")[sid]
        body = state.StateBody.model_validate({"items": [{
            "signal_id": sid, "state_fp": live["state_fp"], "kind": live["kind"],
            "action": "dismiss"}]})
        async with _as_member(world.p, world.p.org_b):
            await state.post_feed_state(body=body, user=_user(ME, world.p.org_b))
        assert (await _mine(world, monkeypatch))["hidden_chats"] == [sid]
        world.run("UPDATE chat_pending_ask SET expires_at = now() - interval '1 hour' "
                  "WHERE request_id = :r", r=rid)
        assert pending_ask.expired_asks(world.p.org_b, actor_email=ME), "non-vacuity"
        answer = await _mine(world, monkeypatch)
        assert _by_kind(answer, KIND) == {} and "hidden_chats" not in answer
        # A restore, or a dismiss that never was, shows it.
        world.run("DELETE FROM my_day_card_state WHERE signal_id = :s", s=sid)
        c = _by_kind(await _mine(world, monkeypatch), KIND)[sid]
        assert c["state_fp"] == live["state_fp"]
