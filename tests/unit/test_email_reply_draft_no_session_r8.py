"""EM-T4a-4 slice 4c-2 (task 599): the save of a reply draft of the chat holds no
database session while a mail provider answers
(``email_app_master_plan.md`` §10.4.6).

The one writer ``drafting._upsert_reply_draft`` through its three callers. A real
database (R8): it needs ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
Every name and address is made up.

Mutations (R7). Each one turns the named tests red:

* Put the ``signed_in_provider`` block inside a session: ``no_session``.
* Drop the turn of the conversation: ``leave_one_draft``.
* Read ``prior`` in place of the stored record: ``two_cards_leave_one_draft``.
* Drop the turn of the draft: ``waits_for_a_save``.
* Drop ``parent`` from ``_read_reply_draft``: ``keeps_its_parent``.
* Ignore ``held``: ``past_the_wait``.
* Drop the second read: ``after_a_discard``.
* Drop ``ours.id != first.id``: ``another_draft_after_the_wait``.
* Drop ``refusal_route`` from ``save_draft``: ``a_refused_gmail_create``.
* Drop the ``signed_in`` check of ``save_draft``: ``unchecked_after_the_sign_in``.
* Store the record of a follow-up: ``a_follow_up``.
* Drop the second run of ``_store_reply_draft``: ``loses_the_database``.
* Drop ``outage_up``: ``the_connection_dies``.
* Move ``_store_reply_draft`` below the block: ``before_the_token_store``.
* Catch ``SignInRefused`` only in ``save_draft``: ``no_sign_in``.

Run: ``uv run pytest tests/unit/test_email_reply_draft_no_session_r8.py -q``
"""
from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("asyncpg")

import httpx
from email_ingestion.providers.base import ProviderDidNotAnswer, ProviderSignInUnchecked
from fastapi import HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import drafting
from gateway.routes.email.automation import reply_card as rc
from sqlalchemy import text
from structlog.testing import capture_logs

from tests.unit import _miq_mail_files as h
from tests.unit.test_email_attachment_no_session_r8 import (  # noqa: F401
    FAULTS,
    _token,
    box,
    post,
)
from tests.unit.test_email_card_no_session_r8 import WROTE, _Cards, _me, card  # noqa: F401
from tests.unit.test_email_draft_save_no_session_r8 import (  # noqa: F401
    _break_stores,
    _drafts,
    _row,
    w,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

NEW = "It goes out on Monday."
MINE = "I wrote this myself."
ROUTES = Path(core.__file__).parent


class _Chat(_Cards):
    """The provider of a chat draft: it holds the text of each draft."""

    def __init__(self, w: Any, kind: str = "outlook") -> None:  # noqa: F811
        super().__init__(w, kind)
        self.texts: dict[str, str] = {}
        #: The error of a create only.
        self.no_create: Exception | None = None

    async def create_draft(self, **kw: Any) -> str:
        if self.no_create is not None:
            self._step("create")
            raise self.no_create
        pmid = await super().create_draft(**kw)
        self.texts[pmid] = kw["body_text"]
        return pmid

    async def update_draft(self, pmid: str, **kw: Any) -> str:
        new = await super().update_draft(pmid, **kw)
        self.texts[new] = kw["body_text"]
        return new

    async def get_message_body(self, pmid: str) -> Any:
        self._step("read")
        return SimpleNamespace(body_text=self.texts.get(pmid, WROTE), body_html="")


@pytest.fixture
def chat(card):  # noqa: F811 — the fixture of slice 4c-1
    """The draft ``w.draft`` that the chat wrote, and a drafter that writes ``w.says``."""
    w = card  # noqa: F811
    w.sender, w.says = _Chat(w), NEW

    async def _context(*_a: Any, **_k: Any) -> dict[str, Any]:
        return {"subject": "Our order", "body": "When?", "thread_id": w.thread,
                "from": "kim@acme.example", "self": w.owner}

    async def _about(*_a: Any, **_k: Any) -> Any:
        return "", drafting._NO_FORMS

    async def _model(*_a: Any, **_k: Any) -> str:
        return w.says

    async def _files(*_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(read_names=lambda: [], notices=lambda: [])

    for name, fake in (("_build_reply_context", _context), ("_load_assistant_about", _about),
                       ("_agent_draft_reply", _model), ("load_draft_files", _files)):
        w.patch.setattr(drafting, name, fake)
    return w


def _record(w: Any) -> str | None:  # noqa: F811
    got = h.rows(w.p, "SELECT draft_text FROM email_ai_drafts WHERE account_id = "
                 "CAST(:a AS uuid) AND thread_id = :t", a=w.aid, t=w.thread)
    return got[0][0] if got else None


def _forget(w: Any) -> None:  # noqa: F811
    """The chat wrote no draft of this conversation yet."""
    h.seed(w.p, "DELETE FROM email_messages WHERE id = CAST(:d AS uuid)", d=w.draft)
    h.seed(w.p, "DELETE FROM email_ai_drafts WHERE account_id = CAST(:a AS uuid)", a=w.aid)


def _texts(w: Any) -> list[str]:  # noqa: F811
    return sorted(r.body_text for r in _drafts(w))


async def _smart(w: Any, **by: Any) -> Any:  # noqa: F811
    return await drafting.draft_reply_smart(drafting.DraftReplyRequest(
        account_id=w.aid, message_id=w.mid, create_draft=True), user=_me(w, **by))


async def _save(w: Any, **by: Any) -> Any:  # noqa: F811
    return await drafting.save_draft(drafting.SaveDraftRequest(
        account_id=w.aid, message_id=w.mid, body=w.says), user=_me(w, **by))


async def _card(w: Any, *, says: str | None = None, prior: Any = None, **by: Any) -> Any:  # noqa: F811
    mail = await rc._load_mail(w.mid, _me(w, **by).email)
    return await rc._keep_card_draft(mail, w.owner, ["kim@acme.example"], [], "Re: Our order",
                                     says or w.says, prior=prior)


CALLERS = {"drafter": _smart, "save": _save, "card": _card}


def _id(name: str, out: Any) -> str:
    """The local id of the answer of one caller."""
    return str(out[0] if name == "card" else out["draft_id" if name == "drafter" else "id"])


async def _run(w: Any, name: str, **by: Any) -> Any:  # noqa: F811
    async with h.as_app(w.p, by.get("org") or w.org):
        return await CALLERS[name](w, **by)


# ── 1 and 2: no session, and the token ──────────────────────────────────────


@pytest.mark.parametrize("kind", ["outlook", "gmail", "imap"])
@pytest.mark.parametrize("name", CALLERS)
async def test_r8_no_session_is_open_while_a_draft_is_updated(chat, name, kind) -> None:
    """The fake raises on a step with a session open. One draft stays."""
    chat.sender.kind = kind
    chat.mail.dirty = True
    out = await _run(chat, name)
    assert _id(name, out) == chat.draft
    assert _texts(chat) == [NEW] and "rotated" in _token(chat)
    # The Reply-To first, with its own sign-in, and then the draft.
    write = ["create", "trash"] if kind == "imap" else ["update"]
    assert chat.sender.steps == ["sign-in", "reply-to", "sign-in", "read", *write]
    assert _record(chat) == (WROTE if name == "save" else NEW)


@pytest.mark.parametrize("name", CALLERS)
async def test_r8_no_session_is_open_while_a_draft_is_made(chat, name) -> None:
    _forget(chat)
    out = await _run(chat, name)
    assert _texts(chat) == [NEW]
    assert _id(name, out) == str(_drafts(chat)[0].id)
    assert chat.sender.steps == ["sign-in", "reply-to", "sign-in", "create"]
    assert _record(chat) == (None if name == "save" else NEW)


async def test_r8_an_imap_draft_keeps_its_parent(chat) -> None:
    """A mailbox with no update call gets a fresh draft, in the same thread."""
    chat.sender.kind = "imap"
    h.seed(chat.p, "UPDATE email_messages SET thread_refs = CAST(:r AS text[]) "
           "WHERE id = CAST(:d AS uuid) RETURNING id",
           r=["<root@acme.example>", "<parent@acme.example>"], d=chat.draft)
    assert (await _run(chat, "card"))[0] == chat.draft
    assert chat.sender.writes[0]["reply_to_message_id"] == "<parent@acme.example>"


async def test_r8_the_fence_finds_an_open_session(chat) -> None:
    async with h.as_app(chat.p, chat.org):
        with pytest.raises(AssertionError, match="open across the sign-in"):
            async with drafting._tenant_session():
                await drafting._upsert_reply_draft(
                    chat.owner, chat.aid, thread_id=chat.thread, owner_email=chat.owner,
                    to=["kim@acme.example"], subject="Re: Our order", body=NEW)


async def test_r8_a_rotated_token_is_stored_after_a_failed_write(chat) -> None:
    _forget(chat)
    chat.mail.dirty = True
    chat.sender.reply_to = ()
    chat.sender.no_create = httpx.ConnectError("the provider is down")
    out = await _run(chat, "card")
    assert out.outcome == rc.DRAFT_FAILED and "rotated" in _token(chat)
    assert _drafts(chat) == []


@pytest.mark.parametrize("hangs", [False, True], ids=["fails", "hangs"])
async def test_r8_the_row_is_stored_before_the_token_store(chat, hangs) -> None:
    chat.mail.dirty = True
    seen: list[Any] = []

    async def _store(*_a: Any, **_k: Any) -> None:
        seen.append(_texts(chat))
        if hangs:
            await asyncio.sleep(60)
        raise ConnectionRefusedError("the database is away")

    chat.patch.setattr(core, "_persist_rotated_creds", _store)
    chat.patch.setattr(core, "TOKEN_STORE_LIMIT_S", 0.1)
    out = await _run(chat, "drafter")
    assert out["created"] is True and out["draft_id"] == chat.draft
    assert seen == [[WROTE], [NEW]]  # the Reply-To read, then the draft


# ── 3: the answers of a mailbox that does not take it ───────────────────────


@pytest.mark.parametrize("signs_in", [
    False, ProviderSignInUnchecked("microsoft", "token", "no answer")],
    ids=["refused", "unchecked"])
@pytest.mark.parametrize("name", CALLERS)
async def test_r8_no_sign_in_gives_the_answer_of_before(chat, name, signs_in) -> None:
    chat.sender.signs_in = signs_in
    out = await _run(chat, name)
    assert _texts(chat) == [WROTE] and chat.sender.writes == []
    if name == "save":
        assert out == {"created": False, "reason": "auth failed"}
    elif name == "card":
        assert out.outcome == rc.DRAFT_FAILED
    else:
        assert (out["created"], out["draft"], out["draft_id"]) == (False, NEW, "")
        assert _record(chat) == NEW


async def test_r8_a_provider_with_no_answer_goes_up_and_stores_no_record(chat) -> None:
    _forget(chat)
    chat.sender.no_create = ProviderDidNotAnswer("microsoft", "draft")
    with pytest.raises(ProviderDidNotAnswer):
        await _run(chat, "drafter")
    assert _record(chat) is None and _drafts(chat) == []


async def test_r8_a_refused_gmail_create_keeps_its_words(chat) -> None:
    """``save_draft`` names its route, or a refused create is a bare 500 (task 4965)."""
    _forget(chat)
    chat.sender.kind = "gmail"
    ask = httpx.Request("POST", "https://gmail.googleapis.com/gmail/v1/users/me/drafts")
    chat.sender.no_create = httpx.HTTPStatusError("400", request=ask, response=httpx.Response(
        400, json={"error": {"message": "Invalid To header"}}, request=ask))
    with pytest.raises(HTTPException) as err:
        await _run(chat, "save")
    assert err.value.status_code == 502 and "Invalid To header" in str(err.value.detail)


async def test_r8_unchecked_after_the_sign_in_goes_up(chat) -> None:
    """A fault of the write itself is never "auth failed"."""
    _forget(chat)
    chat.sender.no_create = ProviderSignInUnchecked("microsoft", "token", "no answer")
    with pytest.raises(ProviderSignInUnchecked):
        await _run(chat, "save")


async def test_r8_a_follow_up_stores_no_record(chat) -> None:
    async with h.as_app(chat.p, chat.org):
        out = await drafting.draft_reply_smart(drafting.DraftReplyRequest(
            account_id=chat.aid, message_id=chat.mid, create_draft=True, follow_up=True),
            user=_me(chat))
    assert out["created"] is True and _record(chat) == WROTE


# ── 4: the database goes away after the provider write ──────────────────────


@pytest.mark.parametrize("after_commit", [False, True], ids=["before", "after-commit"])
@pytest.mark.parametrize("lost", [1, 2])
@pytest.mark.parametrize("fault", FAULTS)
async def test_r8_a_store_that_loses_the_database(chat, fault, lost, after_commit) -> None:
    """One provider write in each case, and no error."""
    chat.sender.kind = "gmail"  # the row moves to a new provider id too

    async def _during(_kw: Any) -> None:
        _break_stores(chat, [FAULTS[fault]() for _ in range(lost)], after_commit=after_commit)

    chat.sender.during = _during
    with capture_logs() as logs:
        out = await _run(chat, "card")
    stored = lost == 1 or after_commit
    assert _texts(chat) == [NEW if stored else WROTE]
    assert _record(chat) == (NEW if stored else WROTE)
    assert [c["call"] for c in chat.sender.writes] == ["update"]
    assert out[0] == (chat.draft if lost == 1 else "")
    assert out.outcome == (rc.DRAFT_WRITTEN if lost == 1 else rc.DRAFT_UNKNOWN)
    gone = [e for e in logs if e["event"] == "email.reply_draft_not_stored"]
    assert len(gone) == (lost == 2)


@pytest.mark.parametrize("at", ["row", "record"])
async def test_r8_the_connection_dies_inside_the_store(chat, at) -> None:
    """The server ends the real connection of the store one time."""
    left = [True]
    name = "_upsert_local_draft" if at == "row" else "_store_ai_draft"
    real = getattr(drafting, name)

    async def _dies(db: Any, *a: Any, **kw: Any) -> Any:
        if left:
            left.clear()
            pid = (await db.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            h.seed(chat.p, "SELECT pg_terminate_backend(:p)", p=pid)
        return await real(db, *a, **kw)

    chat.patch.setattr(drafting, name, _dies)
    out = await _run(chat, "card")
    assert out[0] == chat.draft and out.outcome == rc.DRAFT_WRITTEN
    assert _texts(chat) == [NEW] and _record(chat) == NEW
    assert [c["call"] for c in chat.sender.writes] == ["update"]


async def test_r8_a_refused_row_still_stores_the_record(chat) -> None:
    async def _refused(*_a: Any, **_k: Any) -> str:
        raise ValueError("a fault of the code")

    chat.patch.setattr(drafting, "_upsert_local_draft", _refused)
    out = await _run(chat, "drafter")
    assert (out["created"], out["draft_id"]) == (True, "")
    assert _record(chat) == NEW and _texts(chat) == [WROTE]
    assert len(chat.sender.writes) == 1


# ── 5: two writers of one conversation ──────────────────────────────────────


def _slow(w: Any) -> None:  # noqa: F811
    async def _wait(_kw: Any) -> None:
        await asyncio.sleep(0.3)

    w.sender.during, w.mail.together = _wait, True


async def test_r8_two_drafters_leave_one_draft(chat) -> None:
    _forget(chat)
    _slow(chat)
    async with h.as_app(chat.p, chat.org):
        one, two = await asyncio.gather(_smart(chat), _smart(chat))
    assert _texts(chat) == [NEW] and one["draft_id"] == two["draft_id"]
    assert [c["call"] for c in chat.sender.writes] == ["create", "update"]


async def test_r8_two_cards_leave_one_draft(chat) -> None:
    """Both cards read their ``prior`` before the first write."""
    _forget(chat)
    _slow(chat)
    async with h.as_app(chat.p, chat.org):
        one, two = await asyncio.gather(_card(chat, says="Card one.", prior=[]),
                                        _card(chat, says="Card two.", prior=[]))
    assert one[0] == two[0] and (one[1], two[1]) == (False, False)
    assert len(_drafts(chat)) == 1
    assert [c["call"] for c in chat.sender.writes] == ["create", "update"]


async def _beside_a_save(w: Any) -> Any:  # noqa: F811
    """A card writes while the provider takes a save of the same draft."""
    inside, go = asyncio.Event(), asyncio.Event()

    async def _during(kw: Any) -> None:
        if kw["body_text"] == MINE:
            inside.set()
            await asyncio.wait_for(go.wait(), 10)

    w.sender.during, w.mail.together = _during, True
    async with h.as_app(w.p, w.org):
        save = asyncio.create_task(w.raw(draft_id=w.draft, body=MINE))
        await asyncio.wait_for(inside.wait(), 10)
        card_ = asyncio.create_task(_card(w))
        await asyncio.wait({card_}, timeout=1.0)
        early = card_.done()
        go.set()
        await save
        return early, await card_


async def test_r8_a_chat_write_waits_for_a_save(chat) -> None:
    """The text that the member saved stays, and the chat writes beside it."""
    early, out = await _beside_a_save(chat)
    assert not early and out[1] is True and out[0] != chat.draft
    assert _texts(chat) == sorted([MINE, NEW])
    assert _row(chat, chat.draft).body_text == MINE
    assert [c["call"] for c in chat.sender.writes] == ["update", "create"]


async def test_r8_a_chat_write_after_a_discard_makes_a_new_draft(chat) -> None:
    """The Discard ends during the wait, so the chat never writes into the trash."""
    inside = asyncio.Event()

    async def _during(kw: Any) -> None:
        if not kw:  # the trash
            inside.set()
            await asyncio.sleep(0.5)

    chat.sender.during, chat.mail.together = _during, True
    async with h.as_app(chat.p, chat.org):
        gone = asyncio.create_task(rc.reply_card_discard(rc.ReplyCardDiscardRequest(
            message_id=chat.mid, draft_id=chat.draft), user=_me(chat)))
        await asyncio.wait_for(inside.wait(), 10)
        out = await _card(chat)
        assert (await gone)["trashed"] is True
    assert out[1] is False and out[0] == str(_drafts(chat)[0].id) != chat.draft
    assert _texts(chat) == [NEW]
    assert [c["call"] for c in chat.sender.writes] == ["trash", "create"]


async def test_r8_another_draft_after_the_wait_stays(chat) -> None:
    """The second read names a draft whose turn the chat does not hold."""
    async with h.as_app(chat.p, chat.org):
        async with drafting._save_turn(chat.draft):
            card_ = asyncio.create_task(_card(chat))
            await asyncio.wait({card_}, timeout=1.0)
            assert not card_.done()
            other = str(h.seed(
                chat.p, "UPDATE email_messages SET id = gen_random_uuid(), "
                "provider_message_id = 'another' WHERE id = CAST(:d AS uuid) RETURNING id",
                d=chat.draft))
        out = await card_
    assert out[1] is True and out[0] != other
    assert _row(chat, other).body_text == WROTE
    assert [c["call"] for c in chat.sender.writes] == ["create"]


async def test_r8_a_chat_write_past_the_wait_leaves_that_draft_alone(chat) -> None:
    """The save still runs, and the row still holds the old text of the chat."""
    chat.may_overlap = True
    chat.patch.setattr(drafting, "SAVE_TURN_WAIT_S", 0.05)
    early, out = await _beside_a_save(chat)
    assert early and out[1] is True and out[0] != chat.draft
    assert _row(chat, chat.draft).body_text == MINE
    assert [c["call"] for c in chat.sender.writes] == ["create", "update"]


# ── 7: who may do it ────────────────────────────────────────────────────────


@pytest.mark.parametrize("by", ["member", "organization"])
@pytest.mark.parametrize("name", CALLERS)
async def test_r8_a_foreign_mail_is_404_with_no_sign_in(chat, name, by) -> None:
    who = {"who": f"noah{h.SUFFIX}"} if by == "member" else {"org": chat.p.org_b}
    with pytest.raises(HTTPException) as err:
        await _run(chat, name, **who)
    assert err.value.status_code == 404
    assert chat.sender.steps == [] and _texts(chat) == [WROTE]


@pytest.mark.parametrize("mail", [False, True], ids=["mailbox", "mail"])
async def test_r8_the_writer_itself_refuses_another_member(chat, mail) -> None:
    async with h.as_app(chat.p, chat.org):
        with pytest.raises(HTTPException) as err:
            await drafting._upsert_reply_draft(
                f"noah{h.SUFFIX}", chat.aid, thread_id=chat.thread,
                message_id=chat.mid if mail else None, owner_email="x@acme.example",
                to=["kim@acme.example"], subject="Re: Our order", body=NEW)
    assert err.value.status_code == 404 and chat.sender.steps == []


# ── 8: no caller holds a session ────────────────────────────────────────────


#: The writer, and each function that calls it.
WRITERS = {"_upsert_reply_draft", "draft_reply_smart", "save_draft", "_write_draft",
           "_keep_card_draft", "_save_draft"}


def _inside_a_session(tree: ast.AST) -> list[int]:
    """The lines that call a writer inside a ``_tenant_session`` block."""
    return [c.lineno for b in ast.walk(tree) if isinstance(b, ast.AsyncWith)
            and any("_tenant_session" in ast.unparse(i.context_expr) for i in b.items)
            for c in ast.walk(b) if isinstance(c, ast.Call)
            and ast.unparse(c.func).rsplit(".", 1)[-1] in WRITERS]


def test_no_code_calls_the_writer_inside_a_session() -> None:
    calls = 0
    for path in ROUTES.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        calls += source.count("await _upsert_reply_draft(")
        assert _inside_a_session(ast.parse(source)) == [], path
    assert calls == 3
    assert _inside_a_session(ast.parse(
        "async def f():\n async with _tenant_session() as db:\n"
        "  await _upsert_reply_draft(1)\n  await rc._save_draft(2)")) == [3, 4]
