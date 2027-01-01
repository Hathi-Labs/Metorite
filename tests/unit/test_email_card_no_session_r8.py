"""EM-T4a-4 slice 4c-1 (task 599): a chat card holds no database session while
a mail provider answers (``email_app_master_plan.md`` §10.4.6).

The Reply-To of a reply card, the two seals of a draft and the Discard of a
reply card. A real database (R8): it needs ``TENANT_LADDER_DATABASE_URL``, and a
skip is not a pass. Every name and address is made up.

Mutations (R7). Each one turns the named tests red:

* Put a ``signed_in_provider`` block inside the session above it: ``no_session``.
* Take ``_save_turn`` out of ``trash_chat_draft``: ``waits_for_the_discard``.
* Drop the second run of ``_drop_chat_draft``: ``loses_the_database``.
* Drop ``account_id`` from ``_CARD_DRAFT_SQL``: ``of_another_mailbox``.
* Move ``_drop_chat_draft`` below the block: ``before_the_token_store``.
* Drop ``provider_message_id`` from its DELETE: ``another_provider_id_stays``.
* Drop ``body_text`` from its DELETE: ``past_the_wait``.

Run: ``uv run pytest tests/unit/test_email_card_no_session_r8.py -q``
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("asyncpg")

import httpx
from acb_common.db import tenant_session
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import drafting, held_card
from gateway.routes.email.automation import reply_card as rc
from sqlalchemy import text
from structlog.testing import capture_logs

from tests.unit import _miq_mail_files as h
from tests.unit.test_email_attachment_no_session_r8 import (  # noqa: F401
    FAULTS,
    _idle,
    _token,
    box,
    post,
)
from tests.unit.test_email_draft_save_no_session_r8 import (  # noqa: F401
    _break_stores,
    _Drafts,
    _row,
    w,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

#: The text that the chat wrote, in the row, at the provider and in the record.
WROTE = "The order goes out on Friday."
OTHER = "desk@acme.example"
#: The two answers of a Discard.
GONE, KEPT = {"ok": True, "trashed": True}, {"ok": True, "trashed": False}


class _Cards(_Drafts):
    """The provider of a card: a Reply-To, a body and a trash."""

    live_text: Any = WROTE
    reply_to: Any = (OTHER,)
    signs_in: Any = True

    async def authenticate(self) -> bool:
        self._step("sign-in")
        if isinstance(self.signs_in, Exception):
            raise self.signs_in
        return self.signs_in

    async def get_reply_to(self, _pmid: str, **_kw: Any) -> list[str]:
        self._step("reply-to")
        if isinstance(self.reply_to, Exception):
            raise self.reply_to
        return list(self.reply_to)

    async def get_message_body(self, _pmid: str) -> Any:
        self._step("read")
        if isinstance(self.live_text, Exception):
            raise self.live_text
        return SimpleNamespace(body_text=self.live_text, body_html="")

    async def trash_message(self, pmid: str) -> None:
        self._step("trash")
        self.writes.append({"call": "trash", "pmid": pmid})
        if self.during is not None:
            await self.during({})
        if self.error is not None:
            raise self.error


@pytest.fixture
def card(w):  # noqa: F811 — the fixture of slice 4b
    """A draft that the chat wrote as the reply to ``w.mid``."""
    w.sender = _Cards(w)
    for module in (rc, held_card):
        real = module._tenant_session

        @asynccontextmanager
        async def _counted(*a: Any, _real: Any = real, **kw: Any):
            async with _real(*a, **kw) as db:
                w.mail.open_sessions += 1
                try:
                    yield db
                finally:
                    w.mail.open_sessions -= 1

        w.patch.setattr(module, "_tenant_session", _counted)
    [(w.thread,)] = h.rows(w.p, "SELECT thread_id FROM email_messages "
                           "WHERE id = CAST(:m AS uuid)", m=w.mid)
    h.seed(w.p, "UPDATE email_messages SET thread_id = :t, body_text = :b, subject = 'Re: Our "
           "order', has_attachments = false WHERE id = CAST(:d AS uuid) RETURNING id",
           t=w.thread, b=WROTE, d=w.draft)
    h.seed(w.p, "INSERT INTO email_ai_drafts (account_id, thread_id, draft_text, "
           "organization_id) VALUES (CAST(:a AS uuid), :t, :b, CAST(:o AS uuid)) RETURNING thread_id",
           a=w.aid, t=w.thread, b=WROTE, o=w.org)
    return w


def _me(w: Any, who: str | None = None, org: str | None = None) -> Any:  # noqa: F811
    return h.user(who or w.owner, org or w.org)


async def _reply_to(w: Any, **by: Any) -> Any:  # noqa: F811
    return await rc.reply_recipients_route(message_id=w.mid, user=_me(w, **by))


async def _seal(w: Any, **by: Any) -> Any:  # noqa: F811
    return await drafting.draft_seal(account_id=w.aid, draft_id=w.draft, user=_me(w, **by))


async def _held(w: Any, **by: Any) -> Any:  # noqa: F811
    return await held_card.seal_of(_me(w, **by).email, w.aid, w.draft)


async def _discard(w: Any, *, draft: str | None = None, **by: Any) -> Any:  # noqa: F811
    """The route of the Discard."""
    return await rc.reply_card_discard(
        rc.ReplyCardDiscardRequest(message_id=w.mid, draft_id=draft or w.draft),
        user=_me(w, **by))


#: name → (the call, the steps at the provider in order).
READS = {
    "reply-to": (_reply_to, ["sign-in", "reply-to"]),
    "seal": (_seal, ["sign-in", "read"]),
    "held-seal": (_held, ["sign-in", "read"]),
    "discard": (_discard, ["sign-in", "read", "trash"]),
}


async def _run(w: Any, name: str, **by: Any) -> Any:  # noqa: F811
    async with h.as_app(w.p, by.get("org") or w.org):
        return await READS[name][0](w, **by)


# ── 1 and 2: no session, and the token ──────────────────────────────────────


@pytest.mark.parametrize("name", READS)
async def test_r8_no_session_is_open_while_a_card_reads(card, name) -> None:
    """Each step of the provider fails with a session open."""
    card.mail.dirty = True
    got = await _run(card, name)
    assert card.sender.steps == READS[name][1] and card.mail.open_sessions == 0
    assert "rotated" in _token(card)
    if name == "reply-to":
        assert got["to"] == [OTHER]
    elif name == "discard":
        assert got == GONE and _row(card, card.draft) is None
    else:
        assert _row(card, card.draft).body_text == WROTE


async def test_r8_the_two_seals_are_the_same(card) -> None:
    assert (await _run(card, "seal"))["text_digest"] == await _run(card, "held-seal")


@pytest.mark.parametrize("name", ["seal", "held-seal", "discard"])
async def test_r8_the_card_fence_can_fail(card, name) -> None:
    """The companion: a call inside a session goes red."""
    async with h.as_app(card.p, card.org), drafting._tenant_session():
        with pytest.raises(AssertionError, match="a session is open across the sign-in"):
            await READS[name][0](card)


async def test_r8_the_reply_to_fence_can_fail(card) -> None:
    """The read swallows each fault, so the fence shows as a lost Reply-To."""
    async with h.as_app(card.p, card.org), tenant_session() as db:
        await db.execute(text("SELECT 1"))
        assert (await _reply_to(card))["to"] != [OTHER]
    assert card.sender.steps == []


# ── 3: a fault at the provider ──────────────────────────────────────────────


@pytest.mark.parametrize("fault", ["refused", "unchecked", "read", "load"])
async def test_r8_a_fault_names_no_reply_to(card, fault) -> None:
    card.mail.dirty = True
    if fault == "refused":
        card.sender.signs_in = False
    elif fault == "unchecked":
        card.sender.signs_in = ProviderSignInUnchecked(
            "microsoft", "token", "no answer")
    elif fault == "read":
        card.sender.reply_to = httpx.ConnectError("the provider is down")
    else:
        async def _gone(*_a: Any, **_k: Any) -> Any:
            raise HTTPException(status_code=404, detail="Message not found")

        card.patch.setattr(rc, "_provider_for_message", _gone)
    assert (await _run(card, "reply-to"))["to"] == ["orders@acme.example"]
    assert ("rotated" in _token(card)) is (fault != "load")


@pytest.mark.parametrize("name", ["seal", "held-seal"])
async def test_r8_a_fault_gives_no_seal(card, name) -> None:
    card.mail.dirty = True
    card.sender.live_text = httpx.ConnectError("the provider is down")
    with pytest.raises(HTTPException) as err:
        await _run(card, name)
    assert (err.value.status_code, err.value.detail) == (
        502, drafting.DRAFT_TEXT_READ_FAILED_DETAIL)
    assert "rotated" in _token(card)


@pytest.mark.parametrize("name", ["seal", "held-seal", "discard"])
async def test_r8_a_refused_sign_in_is_401(card, name) -> None:
    card.sender.signs_in = False
    with pytest.raises(HTTPException) as err:
        await _run(card, name)
    assert (err.value.status_code, err.value.detail) == (401, core.SIGN_IN_REFUSED)
    assert card.sender.steps == ["sign-in"] and _row(card, card.draft).body_text == WROTE


# ── 4: only the text of the chat goes ───────────────────────────────────────


@pytest.mark.parametrize("where", ["row", "provider", "unread", "sent"])
async def test_r8_a_draft_that_is_not_the_text_of_the_chat_stays(card, where) -> None:
    steps = ["sign-in", "read"]
    if where == "row":
        h.seed(card.p, "UPDATE email_messages SET body_text = 'Mine.' "
               "WHERE id = CAST(:d AS uuid) RETURNING id", d=card.draft)
        steps = []
    elif where == "sent":
        h.seed(card.p, "UPDATE email_messages SET folder = 'sent' "
               "WHERE id = CAST(:d AS uuid) RETURNING id", d=card.draft)
        steps = []
    else:
        card.sender.live_text = ("Mine." if where == "provider"
                                 else httpx.ConnectError("the provider is down"))
    assert await _run(card, "discard") == KEPT
    assert _row(card, card.draft) is not None and card.sender.steps == steps


async def test_r8_a_trash_that_fails_keeps_the_row(card) -> None:
    card.mail.dirty = True
    card.sender.error = httpx.ConnectError("the provider is down")
    with pytest.raises(httpx.ConnectError):
        await _run(card, "discard")
    assert _row(card, card.draft) is not None and "rotated" in _token(card)


# ── 5 and 6: the crash rule and the turn ────────────────────────────────────


@pytest.mark.parametrize("after_commit", [False, True], ids=["before", "after-commit"])
@pytest.mark.parametrize("lost", [1, 2])
@pytest.mark.parametrize("fault", FAULTS)
async def test_r8_a_delete_that_loses_the_database(card, fault, lost, after_commit) -> None:
    """One trash in each case. The draft went, so the answer says so."""
    async def _during(_kw: Any) -> None:
        _break_stores(card, [FAULTS[fault]() for _ in range(lost)], after_commit=after_commit)

    card.sender.during = _during
    with capture_logs() as logs:
        assert await _run(card, "discard") == GONE
    assert (_row(card, card.draft) is None) is (lost == 1 or after_commit)
    assert [c["call"] for c in card.sender.writes] == ["trash"]
    kept = [e for e in logs if e["event"] == "email.chat_draft_row_kept"]
    assert len(kept) == (lost == 2)


async def test_r8_a_delete_that_fails_for_another_reason_goes_up(card) -> None:
    async def _during(_kw: Any) -> None:
        _break_stores(card, [ValueError("a fault of the code")])

    card.sender.during = _during
    with pytest.raises(ValueError, match="a fault of the code"):
        await _run(card, "discard")


@pytest.mark.parametrize("hangs", [False, True], ids=["fails", "hangs"])
async def test_r8_the_row_is_gone_before_the_token_store(card, hangs) -> None:
    card.mail.dirty = True
    seen: list[Any] = []

    async def _store(*_a: Any, **_k: Any) -> None:
        seen.append(_row(card, card.draft))
        if hangs:
            await asyncio.sleep(60)
        raise ConnectionRefusedError("the database is away")

    card.patch.setattr(core, "_persist_rotated_creds", _store)
    card.patch.setattr(core, "TOKEN_STORE_LIMIT_S", 0.1)
    assert await _run(card, "discard") == GONE
    assert seen == [None]


async def test_r8_a_row_that_took_another_provider_id_stays(card) -> None:
    """The row names a new draft when the delete runs, so it is not this one."""
    async def _moved(_kw: Any) -> None:
        h.seed(card.p, "UPDATE email_messages SET provider_message_id = 'pd-new' "
               "WHERE id = CAST(:d AS uuid) RETURNING id", d=card.draft)

    card.sender.during = _moved
    assert await _run(card, "discard") == GONE
    assert _row(card, card.draft).provider_message_id == "pd-new"


async def test_r8_a_save_waits_for_the_discard_and_finds_no_draft(card) -> None:
    inside = asyncio.Event()

    async def _slow(_kw: Any) -> None:
        inside.set()
        await asyncio.sleep(0.5)

    card.sender.during, card.mail.together = _slow, True
    async with h.as_app(card.p, card.org):
        gone = asyncio.create_task(_discard(card))
        await asyncio.wait_for(inside.wait(), 10)
        with pytest.raises(HTTPException) as err:
            await card.raw(draft_id=card.draft, body="Second.")
        assert await gone == GONE
    assert err.value.status_code == 404
    assert [c["call"] for c in card.sender.writes] == ["trash"]


async def test_r8_a_save_past_the_wait_goes_on_beside_a_discard(card) -> None:
    """The wait ends, as for two saves. The save then runs as it did before, and
    its text stays in the row (slice 4c-2)."""
    card.may_overlap = True
    card.patch.setattr(drafting, "SAVE_TURN_WAIT_S", 0.05)
    inside, saved = asyncio.Event(), asyncio.Event()

    async def _slow(kw: Any) -> None:
        if not kw:  # the trash, and not the write of the save
            inside.set()
            await asyncio.wait_for(saved.wait(), 10)

    card.sender.during, card.mail.together = _slow, True
    async with h.as_app(card.p, card.org):
        gone = asyncio.create_task(_discard(card))
        await asyncio.wait_for(inside.wait(), 10)
        assert (await card.raw(draft_id=card.draft, body="Second."))["id"] == card.draft
        saved.set()
        assert await gone == GONE
    assert _row(card, card.draft).body_text == "Second."


# ── 7: who may do it ────────────────────────────────────────────────────────


@pytest.mark.parametrize("by", ["member", "organization"])
@pytest.mark.parametrize("name", READS)
async def test_r8_a_foreign_card_is_404_with_no_sign_in(card, name, by) -> None:
    who = {"who": f"noah{h.SUFFIX}"} if by == "member" else {"org": card.p.org_b}
    with pytest.raises(HTTPException) as err:
        await _run(card, name, **who)
    assert err.value.status_code == 404
    assert card.sender.steps == [] and _row(card, card.draft) is not None


async def test_r8_a_draft_of_another_mailbox_is_not_trashed(card) -> None:
    """Only the mailbox differs: the thread, the text and the organization are
    those of the member's own draft."""
    noah = f"noah{h.SUFFIX}"
    theirs = h.mail(card.p, card.org, h.account(card.p, card.org, noah), folder="drafts")
    h.seed(card.p, "UPDATE email_messages SET thread_id = :t, body_text = :b "
           "WHERE id = CAST(:d AS uuid) RETURNING id", t=card.thread, b=WROTE, d=theirs)
    async with h.as_app(card.p, card.org):
        assert await _discard(card, draft=theirs) == KEPT
        assert await _discard(card, draft="not-an-id") == KEPT
    assert _row(card, theirs) is not None and card.sender.steps == []
