"""TC-3a: the mark of a chat that read a team chat, and its words (task 6044).

Spec: ``project-docs/specs/team_chats.md`` §6.1 and §7.3. The doors on a real
database are in ``test_team_chats_guards_r8.py``. The list of each door that
opens a chat to another person is in ``test_team_chats_share_doors.py``. This
file holds the seam and the words. ``test_team_chats_words.py`` finds each text
that gives mail as a reason:

1. ``egress.mark_team_chat_read`` records the database first and Redis second,
   and it fails closed: each thing that can fail gives False.
2. Each text of a mark names a team chat, and no email, in a chat that read a
   team chat. In a chat that read mail, each text stays as it was, byte for
   byte. A chat that read both names the team chat.
3. A chat that read a team chat writes nothing to Knowledge, and shows no card.
   A chat that read mail shows its card as before.

Mutations, each red here (R7): the seam returns True when ``mark_chat`` gives
False (case 1); the seam writes Redis first (case 1); ``_merged_source`` lets
email win (case 2); the email mark writes ``"email"`` over a team chat
(case 2); ``in_words_of_mark`` gives its text back (case 2); the check in
``knowledge_tools._card`` goes (case 3).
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
    """The database half of the mark: what it answers, and what it was asked."""

    def __init__(self, store: Any) -> None:
        self.answer: Any = True
        self.asked: list[tuple[str, str, str]] = []
        self.redis_first = False
        self._store = store

    async def mark_chat(self, org: str, session: str, member: str) -> bool:
        self.asked.append((org, session, member))
        self.redis_first = KEY in self._store.values
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def marks(store, monkeypatch) -> _Db:
    db = _Db(store)
    monkeypatch.setattr(team_chat_mark, "mark_chat", db.mark_chat)
    return db


# ── 1. The seam ─────────────────────────────────────────────────────────────


async def test_the_seam_records_the_database_first_and_then_the_mark(store, marks) -> None:
    assert await egress.mark_team_chat_read() is True
    assert marks.asked == [(ORG, CHAT, MEMBER)]
    assert marks.redis_first is False, "a chat that is not solo must take no mark"
    assert store.values[KEY] == egress.MARK_SOURCE_TEAM_CHAT
    assert await egress.run_holds_mail("orchestrator") is True


@pytest.mark.parametrize("answer", [False, RuntimeError("no database")])
async def test_no_record_in_the_database_is_a_no(store, marks, answer) -> None:
    """Not solo, no row, another org, and a fault. No mark goes to Redis."""
    marks.answer = answer
    assert await egress.mark_team_chat_read() is False
    assert KEY not in store.values
    assert await egress.session_mark_state() == egress.MARK_CLEAR


async def test_a_fault_of_redis_is_a_no(store, marks, monkeypatch) -> None:
    def _down() -> Any:
        raise ConnectionError("no Redis")

    monkeypatch.setattr(egress, "get_tenant_redis", _down)
    assert await egress.mark_team_chat_read() is False


@pytest.mark.parametrize("ctx", [
    {"session_id": ""}, {"member": ""}, {"member": None}, {"batch_thread": True},
])
async def test_a_frame_that_is_not_a_chat_of_a_member_is_a_no(store, marks, ctx) -> None:
    with _frame(**ctx):
        assert await egress.mark_team_chat_read() is False
    assert marks.asked == [] and store.values == {}


async def test_a_frame_with_no_tenant_is_a_no(store, marks) -> None:
    from acb_common.db import bind_tenant, release_tenant

    token = bind_tenant("")
    try:
        assert await egress.mark_team_chat_read() is False
    finally:
        release_tenant(token)
    assert marks.asked == []


# ── The read of the mark ────────────────────────────────────────────────────


async def test_the_read_of_the_mark_fails_closed(store, monkeypatch) -> None:
    @contextlib.asynccontextmanager
    async def _broken(_org: str | None = None):
        raise RuntimeError("no database")
        yield  # pragma: no cover

    monkeypatch.setattr(team_chat_mark, "tenant_session", _broken)
    assert await team_chat_mark.chat_used_team_chat(ORG, CHAT) is True
    assert await egress.chat_read_team_chat() is True
    # Nothing to check, and an org that nobody knows.
    assert await team_chat_mark.chat_used_team_chat(ORG, "") is False
    assert await team_chat_mark.chat_used_team_chat(ORG, None) is False
    assert await team_chat_mark.chat_used_team_chat(None, CHAT) is True
    with _frame(session_id=""):
        assert await egress.chat_read_team_chat() is False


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


async def test_a_team_chat_writes_nothing_to_knowledge(store, cards, monkeypatch) -> None:
    from acb_skills import knowledge_tools as kt

    monkeypatch.setattr(kt, "_current_user_email", lambda: MEMBER)
    used = {"yes": True}

    async def _used(_org: str | None, _sid: str | None) -> bool:
        return used["yes"]

    monkeypatch.setattr(team_chat_mark, "chat_used_team_chat", _used)
    for name, call in _writes().items():
        assert await call() == kt.TEAM_CHAT_HELD, name
    assert cards == [], "a refused write shows no card"

    # Item 4: a chat that read mail, and one that read nothing, show the card.
    used["yes"] = False
    assert await egress.mark_untrusted_answer()
    for name, call in _writes().items():
        assert await call() != kt.TEAM_CHAT_HELD, name
    assert len(cards) == len(_writes())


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
