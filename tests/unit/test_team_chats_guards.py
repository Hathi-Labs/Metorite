"""TC-3a: the mark of a chat that read a team chat, and its words (task 6044).

Spec: ``project-docs/specs/team_chats.md`` §6.1 and §7.3. The doors on a real
database are in ``test_team_chats_guards_r8.py``. The list of each door that
opens a chat to another person is in ``test_team_chats_share_doors.py``. This
file holds the seam and the words. ``test_team_chats_words.py`` finds each text
that gives mail as a reason:

1. ``egress.mark_team_chat_read`` records the column and the mark together,
   and it fails closed: each answer but ``ok`` is false, and each one says why.
   A run that another run started is no chat.
2. Each text of a mark names a team chat, and no email, in a chat that read a
   team chat. In a chat that read mail, each text stays as it was, byte for
   byte. A chat that read both names the team chat.
3. A chat that read a team chat writes nothing to Knowledge, and shows no card.
   A chat that read mail shows its card as before. A fault says that nobody
   could check the chat, and it names no team chat.
4. A hold of a run reads the column when Redis lost the mark, and once for each
   run. With the org out of ``TEAM_CHATS_ORGS`` it reads nothing, so a database
   fault holds no run of that org, and the seam marks no chat. A write of a
   chat that was marked before reads the mark in Redis, for half a second at
   most, and a fault of it holds nobody.

Mutations, each red here (R7): the seam gives ``ok`` when ``mark_chat`` gives
another answer (case 1); ``TeamChatMark`` loses its ``__bool__`` (case 1); the
``sub_run`` test goes (case 1); ``_merged_source`` lets email win (case 2); the
email mark writes ``"email"`` over a team chat (case 2); ``in_words_of_mark``
gives its text back (case 2); the check in ``knowledge_tools._card`` goes, or a
fault takes the words of a team chat (case 3); ``run_holds_mail`` does not ask
the column, or asks it at each call (case 4); ``team_chat_state`` or the seam
does not ask ``TEAM_CHATS_ORGS``, or the read has no limit of time (case 4);
``_marked_before`` says no, or says yes to a mark of mail, or has no limit of
time (case 4); ``profile_tools._write_gate`` or ``_still_open`` does not ask
the column (case 4).
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any, ClassVar

import pytest

pytest.importorskip("sqlalchemy")

from acb_skills import egress
from gateway import team_chat_mark

ORG = "6044aaaa-0000-4000-8000-000000000001"
CHAT = "tc3a-chat"
MEMBER = "alice@tc3a.test"
KEY = f"cc:{ORG}:egress-mark:{CHAT}"


@pytest.fixture(autouse=True)
def flag(monkeypatch) -> Any:
    """Set ``TEAM_CHATS_ORGS``. It holds the org, until a test empties it."""
    from acb_common import get_settings

    def _set(value: str) -> None:
        monkeypatch.setattr(get_settings(), "team_chats_orgs", value, raising=False)

    _set(ORG)
    return _set


@contextlib.contextmanager
def _frame(**ctx: Any) -> Iterator[None]:
    """A run of *MEMBER* in *CHAT*. A key of *ctx* changes one part of it."""
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    token = bind_tenant(ORG)
    try:
        with artifact_context_scope():
            bind_artifact_context(**{"session_id": CHAT, "member": MEMBER,
                                     "agent_name": "orchestrator", **ctx})
            yield
    finally:
        release_tenant(token)


@pytest.fixture
def store(monkeypatch) -> Any:
    """The in-memory store of the Redis mark, with a frame bound."""
    from tests.unit._egress_mark_store import clear_marks, install_memory_mark_store

    client = install_memory_mark_store(monkeypatch)
    with _frame():
        yield client
    clear_marks()


class _Db:
    """The database half of the mark: what it answers, and what it was asked.
    With ``ok``, it runs the Redis half before its commit, as the real one."""

    def __init__(self, store: Any) -> None:
        self.answer: Any = egress.TeamChatMark.OK
        self.asked: list[tuple[str, str, str]] = []
        self.redis_first = False
        self._store = store

    async def mark_chat(self, org: str, session: str, member: str, *,
                        before_commit: Any) -> egress.TeamChatMark:
        self.asked.append((org, session, member))
        self.redis_first = KEY in self._store.values
        if isinstance(self.answer, Exception):
            raise self.answer
        if self.answer is egress.TeamChatMark.OK and not await before_commit():
            return egress.TeamChatMark.UNAVAILABLE
        return self.answer


@pytest.fixture
def marks(store, monkeypatch) -> _Db:
    db = _Db(store)
    monkeypatch.setattr(team_chat_mark, "mark_chat", db.mark_chat)
    return db


# ── 1. The seam ─────────────────────────────────────────────────────────────


async def test_the_seam_records_the_column_and_the_mark(store, marks) -> None:
    assert await egress.mark_team_chat_read() is egress.TeamChatMark.OK
    assert marks.asked == [(ORG, CHAT, MEMBER)]
    assert marks.redis_first is False, "a chat that is not solo must take no mark"
    assert store.values[KEY] == egress.MARK_SOURCE_TEAM_CHAT
    assert await egress.run_holds_mail("orchestrator") is True


@pytest.mark.parametrize(("answer", "says"), [
    (egress.TeamChatMark.SHARED, "shared"),
    (egress.TeamChatMark.NOT_A_CHAT, "not_a_chat"),
    (egress.TeamChatMark.UNAVAILABLE, "unavailable"),
    (RuntimeError("no database"), "unavailable"),
])
async def test_no_record_in_the_database_is_a_no(store, marks, answer, says) -> None:
    """Not solo, no row, another org, and a fault. No mark goes to Redis."""
    marks.answer = answer
    found = await egress.mark_team_chat_read()
    assert found == says and not found
    assert KEY not in store.values
    assert await egress.session_mark_state() == egress.MARK_CLEAR


def test_only_ok_is_true() -> None:
    """A tool that writes ``if not await mark_team_chat_read()`` is safe."""
    assert [m.value for m in egress.TeamChatMark if m] == ["ok"]
    assert {m.value for m in egress.TeamChatMark} == {
        "ok", "shared", "unavailable", "not_a_chat"}


async def test_a_fault_of_redis_is_a_no(store, marks, monkeypatch) -> None:
    def _down() -> Any:
        raise ConnectionError("no Redis")

    with monkeypatch.context() as m:
        m.setattr(egress, "get_tenant_redis", _down)
        assert await egress.mark_team_chat_read() is egress.TeamChatMark.UNAVAILABLE
    # The chat read nothing, so nothing holds it.
    assert not egress.read_untrusted_answer()
    assert await egress.session_mark_state() == egress.MARK_CLEAR


@pytest.mark.parametrize("ctx", [
    {"session_id": ""}, {"member": ""}, {"member": None}, {"batch_thread": True},
    # A run that another run started: a streamed one shares the session of the
    # chat, and a batch one binds a session of its own.
    {"sub_run": True}, {"deliver_to": {"session_id": "the-chat-that-asked"}},
    {"session_id": "its-own-run-id", "sub_run": True},
])
async def test_a_frame_that_is_not_a_chat_of_a_member_is_a_no(store, marks, ctx) -> None:
    with _frame(**ctx):
        assert await egress.mark_team_chat_read() is egress.TeamChatMark.NOT_A_CHAT
    assert marks.asked == [] and store.values == {}


async def test_a_frame_with_no_tenant_is_a_no(store, marks) -> None:
    from acb_common.db import bind_tenant, release_tenant

    token = bind_tenant("")
    try:
        assert await egress.mark_team_chat_read() is egress.TeamChatMark.NOT_A_CHAT
    finally:
        release_tenant(token)
    assert marks.asked == []


# ── The read of the mark ────────────────────────────────────────────────────


class _Column(dict[str, str]):
    """What the column says of each chat. A chat that is not here has no row.
    ``asked`` holds each read."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[str] = []

    async def read(self, org: str | None, sid: str | None) -> str:
        assert org == ORG
        self.asked.append(str(sid))
        return self.get(str(sid), team_chat_mark.GONE)


@pytest.fixture
def column(store, monkeypatch) -> _Column:
    """The real readers of the run, over a column that the test sets."""
    from tests.unit._egress_mark_store import REAL_TEAM_CHAT_STATE

    found = _Column()
    monkeypatch.setattr(team_chat_mark, "chat_state", found.read)
    monkeypatch.setattr(egress, "team_chat_state", REAL_TEAM_CHAT_STATE)
    egress._TEAM_CHAT_CLEAR.clear()
    return found


async def test_the_read_of_the_column_never_guesses(monkeypatch) -> None:
    @contextlib.asynccontextmanager
    async def _broken(_org: str | None = None):
        raise RuntimeError("no database")
        yield  # pragma: no cover

    monkeypatch.setattr(team_chat_mark, "tenant_session", _broken)
    assert await team_chat_mark.chat_state(ORG, CHAT) == team_chat_mark.UNKNOWN
    # Nothing to check, and an org that nobody knows.
    assert await team_chat_mark.chat_state(ORG, "") == team_chat_mark.CLEAR
    assert await team_chat_mark.chat_state(ORG, None) == team_chat_mark.CLEAR
    assert await team_chat_mark.chat_state(None, CHAT) == team_chat_mark.UNKNOWN


@pytest.mark.parametrize(("found", "says", "holds"), [
    ("used", "read", True), ("clear", "clear", False),
    ("gone", "clear", False), ("unknown", "unknown", True),
])
async def test_the_state_of_the_chat_of_a_run(column, found, says, holds) -> None:
    """No row is clear here, because a workflow has none. The save on close
    reads no row as "skip" (``test_team_chats_guards_r8.py``)."""
    column[CHAT] = found
    assert await egress.team_chat_state() == says
    assert await egress.chat_read_team_chat() is holds


async def test_a_run_with_no_chat_reads_nothing(column) -> None:
    for ctx in ({"session_id": ""}, {"batch_thread": True}):
        with _frame(**ctx):
            assert await egress.team_chat_state() == "clear"
    assert column.asked == []


async def test_a_delegated_run_reads_the_chat_that_asked(column) -> None:
    """A delegated batch run binds a session of its own, with no row."""
    column[CHAT] = team_chat_mark.USED
    with _frame(session_id="its-own-run-id", deliver_to={"session_id": CHAT}):
        assert await egress.team_chat_state() == "read"
        assert await egress.run_holds_mail("orchestrator") is True
    with _frame(session_id="its-own-run-id", deliver_to={"session_id": "another"}):
        assert await egress.team_chat_state() == "clear"


# ── 4. The hold of a run, when Redis lost the mark ──────────────────────────


async def test_the_column_holds_a_run_when_redis_lost_the_mark(store, column) -> None:
    from orchestrator import _tool_injection as ti

    column[CHAT] = team_chat_mark.USED
    assert KEY not in store.values
    assert await ti._store_write_refusal("save_note") is not None
    # The chat has its mark again, so the readers of the mark hold too, with
    # the words of a team chat.
    assert store.values[KEY] == egress.MARK_SOURCE_TEAM_CHAT
    assert await egress.session_is_marked()
    assert "team chat" in egress.store_write_refused_text("save_note")


async def test_a_run_reads_the_column_once_and_only_for_a_hold(column) -> None:
    column[CHAT] = team_chat_mark.CLEAR
    with _frame(run_id="run-1"):
        assert column.asked == []
        for _ in range(3):
            assert await egress.run_holds_mail("orchestrator") is False
        assert column.asked == [CHAT]
    with _frame(run_id="run-2"):
        assert await egress.run_holds_mail("orchestrator") is False
    assert column.asked == [CHAT, CHAT]


async def test_a_team_chat_in_the_middle_of_a_run_holds_it(column, marks) -> None:
    column[CHAT] = team_chat_mark.CLEAR
    with _frame(run_id="run-3"):
        assert await egress.run_holds_mail("orchestrator") is False
        assert await egress.mark_team_chat_read()
        assert not egress._TEAM_CHAT_CLEAR
        assert await egress.run_holds_mail("orchestrator") is True


async def test_an_org_with_no_team_chats_reads_no_column(store, column, flag, marks) -> None:
    """The hold reads nothing, also in a chat that was marked."""
    flag("")
    column[CHAT] = team_chat_mark.USED
    with _frame(run_id="run-4"):
        assert await egress.team_chat_state() == "clear"
        assert await egress.chat_read_team_chat() is False
        assert await egress.run_holds_mail("orchestrator") is False
    assert column.asked == []
    # Its runs read no column, so no tool may give it a message.
    assert await egress.mark_team_chat_read() is egress.TeamChatMark.NOT_A_CHAT
    assert marks.asked == [] and store.values == {}


async def test_a_chat_of_an_org_that_left_keeps_the_mark_of_redis(store, column, flag) -> None:
    """A hold then goes by the mark in Redis, as for a chat that read mail."""
    assert await egress.mark_untrusted_answer(source=egress.MARK_SOURCE_TEAM_CHAT)
    flag("")
    assert await egress.run_holds_mail("orchestrator") is True


async def _tried() -> dict[str, bool]:
    """Each write that asks what the chat read: a file of ``agent-data/``, the
    memory of a reply, and a page of Knowledge."""
    from importlib import import_module

    from acb_skills import knowledge_tools as kt

    wa = import_module("acb_skills.write_artifact")
    held = False
    try:
        await kt._card("Save a page", "", "")
    except kt._Refused:
        held = True
    return {
        "a file": bool(await wa.team_chat_write_refusal(
            "agent-data/x.md", {"instance": f"o:{ORG}", "session_id": CHAT})),
        "a reply": await egress.chat_read_team_chat(),
        "a page": held,
    }


async def test_a_chat_of_an_org_that_left_still_writes_nothing(
    store, column, flag, cards) -> None:
    """The org leaves the flag, or the flag does not read. The chat holds the
    messages still, so its writes stay closed. Another process holds no cache."""
    from tests.unit._egress_mark_store import clear_marks

    assert await egress.mark_untrusted_answer(source=egress.MARK_SOURCE_TEAM_CHAT)
    flag("")
    for _ in ("this process", "another process"):
        assert all((await _tried()).values())
        clear_marks()
    with _frame(session_id="its-own-run-id", batch_thread=True,
                deliver_to={"session_id": CHAT}):
        assert await egress.team_chat_state() == "read", "a run of that chat"
    assert column.asked == [] and cards == []


@pytest.mark.parametrize("source", ["", egress.MARK_SOURCE_EMAIL, egress.MARK_SOURCE_PROGRAM])
async def test_an_org_with_no_team_chats_writes_as_before(
    store, column, flag, cards, source) -> None:
    """No mark, the mark of mail and the mark of a program hold no write here."""
    from tests.unit._egress_mark_store import clear_marks

    if source:
        assert await egress.mark_untrusted_answer(source=source)
    flag("")
    for _ in ("this process", "another process"):
        assert not any((await _tried()).values())
        clear_marks()
    assert column.asked == [] and len(cards) == 2


@pytest.mark.parametrize("down", ["refuses", "hangs"])
async def test_a_dead_redis_holds_no_write_of_an_org_with_no_team_chats(
    store, column, flag, cards, monkeypatch, down) -> None:
    import asyncio

    class _Down:
        async def get(self, *_a: Any) -> str:
            if down == "hangs":
                await asyncio.sleep(60)
            raise ConnectionError("no Redis")

    monkeypatch.setattr(egress, "get_tenant_redis", _Down)
    assert egress.TEAM_CHAT_MARK_S == 0.5
    monkeypatch.setattr(egress, "TEAM_CHAT_MARK_S", 0.05)
    flag("")
    async with asyncio.timeout(2):
        assert not any((await _tried()).values())
    assert column.asked == [] and cards == ["Save a page"]
    # A chat that this process marked stays closed, with no Redis.
    with egress._MARKED_LOCK:
        egress._MARKED_SESSIONS.add((ORG, CHAT), egress.MARK_SOURCE_TEAM_CHAT)
    assert all((await _tried()).values())


async def test_a_run_of_an_org_with_no_team_chats_reads_redis_once(store, column, flag) -> None:
    """The hold of a run read the mark already, so it costs nothing more."""
    flag("")
    store.calls.clear()
    assert await egress.run_holds_mail("orchestrator") is False
    assert [name for name, _key in store.calls] == ["exists"]


@pytest.mark.parametrize("down", ["refuses", "hangs"])
async def test_a_dead_database_holds_no_run_of_an_org_with_no_team_chats(
    store, flag, cards, monkeypatch, down,
) -> None:
    """The REAL read, with no database. An ordinary run of a customer that has
    no team chats goes on as it did before TC-3a, and at once."""
    import asyncio
    from importlib import import_module

    from acb_skills import knowledge_tools as kt

    from tests.unit._egress_mark_store import REAL_TEAM_CHAT_STATE

    @contextlib.asynccontextmanager
    async def _down(_org: str | None = None):
        if down == "hangs":  # a full pool
            await asyncio.sleep(60)
        raise RuntimeError("no database")
        yield  # pragma: no cover

    monkeypatch.setattr(egress, "team_chat_state", REAL_TEAM_CHAT_STATE)
    monkeypatch.setattr(team_chat_mark, "tenant_session", _down)
    wa = import_module("acb_skills.write_artifact")

    async def _no_card() -> bool:
        try:
            await kt._card("Save a page", "", "")
        except kt._Refused:
            return True
        return False

    async def _holds() -> dict[str, Any]:
        return {
            "a run": await egress.run_holds_mail("orchestrator"),
            "a file": await wa.team_chat_write_refusal(
                "agent-data/x.md", {"instance": f"o:{ORG}", "session_id": CHAT}),
            "a reply": await egress.chat_read_team_chat(),
            "a page": await _no_card(),
        }

    flag("")
    async with asyncio.timeout(1.5):  # less than the limit of the read
        assert not any((await _holds()).values())
    assert cards == ["Save a page"]
    # Non-vacuity: for an org on the flag, the same database holds each of them.
    flag(ORG)
    monkeypatch.setattr(egress, "TEAM_CHAT_READ_S", 0.1)
    egress._TEAM_CHAT_CLEAR.clear()
    assert all((await _holds()).values())


async def test_a_run_waits_two_seconds_at_most(column, monkeypatch) -> None:
    """A full pool waits longer. The run is held, and it goes on."""
    import asyncio

    async def _hangs(_org: Any, _sid: Any) -> str:
        await asyncio.sleep(60)
        return team_chat_mark.CLEAR

    assert egress.TEAM_CHAT_READ_S == 2.0
    monkeypatch.setattr(egress, "TEAM_CHAT_READ_S", 0.1)
    monkeypatch.setattr(team_chat_mark, "chat_state", _hangs)
    assert await asyncio.wait_for(egress.team_chat_state(), 10) == "unknown"


async def test_a_chat_that_read_mail_reads_no_column(column) -> None:
    """Item 4. The mark of the mail already holds it."""
    assert await egress.mark_untrusted_answer()
    assert await egress.run_holds_mail("orchestrator") is True
    assert await egress.run_holds_mail("email-assistant") is True
    assert column.asked == []


async def test_the_profile_holds_too(column) -> None:
    from acb_common import assistant_profile
    from acb_skills import profile_tools as pt

    column[CHAT] = team_chat_mark.USED
    token = assistant_profile.bind_writes(True)
    try:
        with pytest.raises(pt._Refused) as caught:
            await pt._still_open()
    finally:
        assistant_profile.release_writes(token)
    assert str(caught.value) == pt.MARKED


async def test_the_profile_holds_before_its_card(column, monkeypatch) -> None:
    """The first gate, which comes before any call and any card. Redis lost the
    mark, so only the column says that the chat read a team chat."""
    from acb_common import assistant_profile
    from acb_skills import profile_tools as pt

    monkeypatch.setattr(pt, "_current_user_email", lambda: MEMBER)
    token = assistant_profile.bind_writes(True)
    try:
        column[CHAT] = team_chat_mark.CLEAR
        assert (await pt._write_gate())["X-User-Email"] == MEMBER, "non-vacuity"
        column[CHAT] = team_chat_mark.USED
        with pytest.raises(pt._Refused) as caught:
            await pt._write_gate()
    finally:
        assistant_profile.release_writes(token)
    assert str(caught.value) == pt.MARKED


def test_a_fault_of_the_read_ends_the_share(monkeypatch) -> None:
    """The share reads the column in its own transaction. A fault goes up, so
    the transaction writes nothing, and the chat stays as it was."""
    from gateway.routes import rooms

    class _Broken:
        wrote: ClassVar[list[str]] = []

        def execute(self, statement: Any, _params: Any = None) -> Any:
            sql = str(statement)
            if "team_chat_read_at" in sql:
                raise RuntimeError("no column, or no database")
            self.wrote.append(sql)
            raise AssertionError("a write after a fault of the read")

    @contextlib.contextmanager
    def _session(_org: str | None):
        yield _Broken()

    import acb_graph

    monkeypatch.setattr(acb_graph, "tenant_session", _session)
    for share in (
        lambda: rooms._add_participant(CHAT, "bob@tc3a.test", "member", MEMBER,
                                       waterline_ms=1, organization_id=ORG),
        lambda: rooms._set_visibility(CHAT, "people", ORG),
        lambda: rooms._update_room(CHAT, {"visibility": "org"}, ORG),
    ):
        with pytest.raises(RuntimeError, match="no column"):
            share()
    assert _Broken.wrote == []


# ── 2. The words ────────────────────────────────────────────────────────────

#: Each text that a mark picks, by the function that gives it to the model or
#: to the member. A new text of a mark goes here too.
def _texts() -> dict[str, str]:
    from acb_skills import (
        chat_room_tools,
        permission_policy,
        server_brief,
        studio_plan_card,
        studio_tools,
        whatsapp_acts,
    )
    from gateway.datasets import store
    from orchestrator import _tool_injection as ti

    found = {
        "a store write": egress.store_write_refused_text("save_memory"),
        "a call with no yes": ti._untrusted_answer_refused_text("fetch_page"),
        "a call that is too long": egress.call_too_long_text("fetch_page"),
        "a card": egress.egress_card_detail(),
        "a cut card": egress.held_cut_refusal("x"),
        "a held parameter": egress.held_param_refusal("create_project", "lead"),
        "a held write of a pack": egress._chat_hold_answer("delete_project"),
        "a parked call": whatsapp_acts.egress_parked_text(),
        "a held run": egress.egress_held_answer("send_email"),
        "the note of a held run": egress.egress_hold_note(reads_open=False),
        "the reason of a Copilot run": permission_policy._egress_withheld_result().feedback,
        "a write of who is in a chat": chat_room_tools._in_words(chat_room_tools._HELD),
        "a chat that takes no more people": chat_room_tools._in_words(
            chat_room_tools._TARGET_MARKED, CHAT),
        "a data set": store.mail_refused(),
        "a system that asks": server_brief.reason_line("Books", "books", "asks_each_call"),
        "a system that asks, with its reads open": server_brief.reason_line(
            "Books", "books", "asks_each_call", reads_granted=True),
        "the plan of an app": studio_plan_card.approve_line(True),
        "a publish that does not fit": studio_tools._in_words(
            studio_tools._PUBLISH_HELD_WONT_FIT),
    }
    for owner in ("email-assistant", "crm-assistant"):
        with _frame(agent_name=owner, **{egress.PACK_CALL_KEY: True}):
            found[f"a held tool of the {owner} pack"] = egress.egress_held_answer("send_email")
            found[f"the note of the {owner} pack"] = egress.egress_hold_note()
    return found


#: A phrase that says that the reason is email. An act may still be about
#: email ("send a new email"), so the bare word is no fault.
_EMAIL_REASONS = ("read email", "reads email", "text from email", "email assistant",
                  "outside email", "such as an email", "mail from outside", "a mail ",
                  "the email asked", "copy of email", "read mail", "outside mail",
                  "reads any email")


@pytest.fixture(params=["writes", "continue", "plain"])
def forms(request, monkeypatch) -> str:
    """Each form of the held texts: the switches that pick them."""
    from acb_skills import held_card

    monkeypatch.setattr(held_card, "held_card_send_enabled", lambda: request.param == "writes")
    monkeypatch.setattr(egress, "held_card_writes_on", lambda *_a: request.param == "writes")
    monkeypatch.setattr(egress, "offer_continue", lambda: request.param == "continue")
    return request.param


async def test_each_text_of_a_team_chat_names_the_team_chat(store, marks, forms) -> None:
    """Item 3. A chat that read a team chat and no mail."""
    assert await egress.mark_team_chat_read()
    for name, text in _texts().items():
        assert "team chat" in text, (name, text)
        assert [p for p in _EMAIL_REASONS if p in text] == [], (name, text)


async def test_a_chat_that_read_mail_keeps_each_text(store, forms) -> None:
    """Item 4. The email mark gives the text of the constant, byte for byte."""
    assert await egress.mark_untrusted_answer()
    for name, text in _texts().items():
        assert "team chat" not in text, (name, text)
        assert any(p in text for p in _EMAIL_REASONS), (name, text)
    assert egress.store_write_refused_text("save_memory") == (
        egress.MAIL_STORE_WRITE_REFUSED.format(tool="save_memory"))
    assert egress.egress_card_detail() == egress.EGRESS_CARD_DETAIL
    assert egress.call_too_long_text("fetch_page") == (
        egress.EGRESS_CALL_TOO_LONG_TEXT.format(tool="fetch_page"))


async def test_a_chat_that_read_a_program_keeps_each_text(store, forms) -> None:
    assert await egress.mark_untrusted_answer(source=egress.MARK_SOURCE_PROGRAM)
    for name, text in _texts().items():
        assert "team chat" not in text, (name, text)
    assert "connected program" in egress.store_write_refused_text("save_memory")


async def test_a_chat_that_read_both_names_the_team_chat(store, marks) -> None:
    """Mail before the team chat, and mail after it. The Redis value keeps the
    team chat, so another process and a later turn give the same words."""
    assert await egress.mark_untrusted_answer()
    assert await egress.mark_team_chat_read()
    assert await egress.mark_untrusted_answer()
    assert await egress.mark_untrusted_answer(source=egress.MARK_SOURCE_PROGRAM)
    assert store.values[KEY] == egress.MARK_SOURCE_TEAM_CHAT
    assert "team chat" in egress.store_write_refused_text("save_memory")

    from tests.unit._egress_mark_store import clear_marks

    clear_marks()  # a restart
    assert await egress.session_mark_state() == egress.MARK_MARKED
    assert "team chat" in egress.store_write_refused_text("save_memory")

    clear_marks()  # a restart, and then the chat reads mail before any read of the mark
    assert await egress.mark_untrusted_answer()
    assert store.values[KEY] == egress.MARK_SOURCE_TEAM_CHAT
    assert "team chat" in egress.store_write_refused_text("save_memory")


async def test_another_chat_that_read_a_team_chat_is_named(store, marks) -> None:
    """The room tools of THIS chat refuse more people for another chat. The
    words come from the mark of that other chat."""
    from acb_skills import chat_room_tools as crt

    with _frame(session_id="tc3a-other"):
        assert await egress.mark_team_chat_read()
    assert await crt._target_marked("tc3a-other") is True
    assert crt._in_words(crt._TARGET_MARKED, "tc3a-other") == (
        "That chat used a team chat, so it takes no more people or agents. Nothing changed.")
    assert crt._in_words(crt._TARGET_MARKED, "tc3a-third") == crt._TARGET_MARKED


async def test_the_gate_of_a_memory_tool_names_the_team_chat(store, marks) -> None:
    """The real gate of the five ``STORE_WRITES`` tools."""
    from orchestrator import _tool_injection as ti

    assert await egress.mark_team_chat_read()
    for tool in sorted(egress.STORE_WRITES):
        said = await ti._store_write_refusal(tool)
        assert said is not None and said.startswith(f"{tool} did not run."), said
        assert "team chat" in said and "email" not in said, said


async def test_an_email_mark_writes_what_it_wrote(store) -> None:
    """Item 4. The email mark sends Redis the one call of before."""
    assert await egress.mark_untrusted_answer()
    assert store.values[KEY] == egress.MARK_SOURCE_EMAIL
    assert [c for c in store.calls if c[0] != "get"] == [("setex", KEY)]


# ── 3. Knowledge ────────────────────────────────────────────────────────────


@pytest.fixture
def cards(monkeypatch) -> list[str]:
    from acb_skills import ask_tools

    shown: list[str] = []

    async def _no(*_a: Any, title: str = "", **_k: Any) -> bool:
        shown.append(title)
        return False

    monkeypatch.setattr(ask_tools, "request_confirmation", _no)
    return shown


def _writes() -> dict[str, Any]:
    from acb_skills import knowledge_tools as kt

    return {
        "propose_page": lambda: kt.propose_page("T", "B", "S"),
        "create_page": lambda: kt.create_page("T", "B"),
        "create_space": lambda: kt.create_space("Sales", "Deals"),
    }


async def test_a_team_chat_writes_nothing_to_knowledge(column, cards, monkeypatch) -> None:
    from acb_skills import knowledge_tools as kt

    monkeypatch.setattr(kt, "_current_user_email", lambda: MEMBER)
    column[CHAT] = team_chat_mark.USED
    for name, call in _writes().items():
        assert await call() == kt.TEAM_CHAT_HELD, name
    # A fault: no customer reads of a team chat that nobody has.
    column[CHAT] = team_chat_mark.UNKNOWN
    for name, call in _writes().items():
        said = await call()
        assert said == kt.CHAT_NOT_CHECKED and "team chat" not in said, name
    assert cards == [], "a refused write shows no card"

    # Item 4: a chat that read mail shows the card. So does a workflow, which
    # has no chat row.
    assert await egress.mark_untrusted_answer()
    for state in (team_chat_mark.CLEAR, team_chat_mark.GONE):
        column[CHAT] = state
        for name, call in _writes().items():
            assert await call() not in (kt.TEAM_CHAT_HELD, kt.CHAT_NOT_CHECKED), name
    assert len(cards) == 2 * len(_writes())


def test_each_knowledge_write_passes_the_one_card() -> None:
    """``_card`` holds the check, so a write with its own card would pass by."""
    import inspect

    from acb_skills import knowledge_tools as kt

    source = inspect.getsource(kt)
    assert source.count("await request_confirmation(") == 1
    assert "await request_confirmation(" in inspect.getsource(kt._card)
    for name in ("propose_page", "propose_edit", "create_page", "edit_page",
                 "create_space", "edit_space", "move_page", "revert_page"):
        assert "await _card(" in inspect.getsource(getattr(kt, name)), name
