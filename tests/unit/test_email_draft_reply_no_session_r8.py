"""EM-T4a-4 slice 4c-3 (task 599): ``POST /email/draft-reply`` holds no database
session while the mailbox gives the mail, and none while the model writes
(``email_app_master_plan.md`` §10.4.6).

The context builder, the files, the drafter and the stores are real. The mail
provider, the embed and the model call are fakes that fail with a session open.
A real database (R8): it needs ``TENANT_LADDER_DATABASE_URL``, and a skip is not
a pass. Every name and address is made up.

Mutations (R7). Each one turns the named tests red:

* Call ``_build_reply_context`` with no ``phased``: ``no_session``.
* Put the files or the model inside a session: ``no_session``.
* Drop the store of the fetch: ``keeps_the_body``, ``survives``.
* Store the fetch after the refusal: ``a_refused_mail``.
* Let a failed store go up: ``a_store_that_fails``.
* Drop the refusal: ``a_refused_mail``.
* Drop block 2 of the context: ``the_memory_reads_the_fetched_body``.
* Drop the owner check, or ask for ``read`` only: ``a_reader_of_a_shared_mailbox``.
* Give the fetch the bound of a side step: ``the_fetch_keeps_its_own_limit``.
* Read the voice before the fetch: ``the_voice_reads_the_fetched_body``.

Run: ``uv run pytest tests/unit/test_email_draft_reply_no_session_r8.py -q``
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("asyncpg")

import httpx
from email_ingestion import email_embeddings
from email_ingestion.providers.base import ProviderFileRefused
from fastapi import HTTPException
from gateway.routes.email import core, mailbox_access
from gateway.routes.email.automation import drafting
from structlog.testing import capture_logs

from tests.unit import _miq_mail_files as h
from tests.unit.test_email_attachment_no_session_r8 import (  # noqa: F401
    WORDS,
    _token,
    box,
    post,
)
from tests.unit.test_email_card_no_session_r8 import (  # noqa: F401
    OTHER,
    WROTE,
    _Cards,
    _me,
    card,
)
from tests.unit.test_email_draft_save_no_session_r8 import w  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

FULL = "Hello. Can you send the twelve drums on Monday? I need them for the new line."
SAYS = "Yes, they go out on Monday."


class _Box(_Cards):
    """The mailbox of the mail that the draft answers."""

    def __init__(self, w: Any) -> None:  # noqa: F811
        super().__init__(w)
        self.mail_body: Any = FULL
        self.slow_sign_in = 0.0

    async def get_message_body(self, _pmid: str) -> Any:
        self._step("read")
        if isinstance(self.mail_body, Exception):
            raise self.mail_body
        if self.mail_body is None:
            await asyncio.sleep(60)
        return SimpleNamespace(body_text=self.mail_body, body_html="")

    async def authenticate(self) -> bool:
        await asyncio.sleep(self.slow_sign_in)
        return await super().authenticate()

    async def get_attachment(self, _mail: str, pid: str) -> bytes:
        self._step(f"file {pid}")
        return WORDS


@pytest.fixture
def ask(card):  # noqa: F811 — the fixture of slice 4c-1
    """A mail whose text the sync did not store, with one text file."""
    w = card  # noqa: F811
    w.sender, w.model, w.seen, w.embedded = _Box(w), SAYS, [], []
    h.seed(w.p, "UPDATE email_messages SET body_text = '', snippet = 'Hello. Can you' "
           "WHERE id = CAST(:m AS uuid) RETURNING id", m=w.mid)

    async def _embed(words: str) -> None:
        w.embedded.append(words)
        w.sender._step("embed")

    async def _llm(email: dict[str, Any], *_a: Any, **_k: Any) -> str:
        w.sender._step("model")
        w.told = _k.get("instructions", "")
        w.seen.append(dict(email))
        if isinstance(w.model, Exception):
            raise w.model
        return w.model

    async def _none(*_a: Any, **_k: Any) -> list[Any]:
        return []

    w.patch.setattr(email_embeddings, "embed_query", _embed)
    w.patch.setattr(drafting, "_llm_draft_reply", _llm)
    w.patch.setattr(drafting, "_draft_consult_plan", _none)
    return w


def _stored(w: Any) -> str:  # noqa: F811
    return h.rows(w.p, "SELECT body_text FROM email_messages WHERE id = CAST(:m AS uuid)",
                  m=w.mid)[0][0]


def _no_file(w: Any) -> None:  # noqa: F811
    h.seed(w.p, "DELETE FROM email_attachments WHERE id = CAST(:a AS uuid) RETURNING id",
           a=w.att)


def _store_text(w: Any) -> None:  # noqa: F811
    h.seed(w.p, "UPDATE email_messages SET body_text = :b WHERE id = CAST(:m AS uuid) "
           "RETURNING id", b=FULL, m=w.mid)


async def _raw(w: Any, *, save: bool = False, fields: Any = None, **by: Any) -> Any:  # noqa: F811
    return await drafting.draft_reply_smart(drafting.DraftReplyRequest(
        account_id=w.aid, message_id=w.mid, create_draft=save, remember=False,
        **(fields or {})), user=_me(w, **by))


async def _ask(w: Any, **by: Any) -> Any:  # noqa: F811
    async with h.as_app(w.p, by.get("org") or w.org):
        return await _raw(w, **by)


async def test_r8_no_session_is_open_while_it_reads_and_writes(ask) -> None:
    """Each fake step fails with a session open, and so does the file read."""
    ask.mail.dirty = True
    out = await _ask(ask, save=True)
    assert out["created"] is True and out["draft"].startswith(SAYS)
    assert ask.sender.steps == ["sign-in", "read", "embed", "sign-in", "file a1", "model",
                                "sign-in", "reply-to", "sign-in", "read", "create"]
    assert out["files_read"] == ["a.txt"]
    [email] = ask.seen
    assert email["body"] == FULL and WORDS.decode() in str(email["_files"].texts)
    assert ask.mail.open_sessions == 0


async def test_r8_the_fence_finds_an_open_session(ask) -> None:
    async with h.as_app(ask.p, ask.org), drafting._tenant_session():
        with pytest.raises(AssertionError, match="open across the"):
            await _raw(ask)


async def test_r8_it_keeps_the_body_and_the_token(ask) -> None:
    ask.mail.dirty = True
    await _ask(ask)
    assert _stored(ask) == FULL and "rotated" in _token(ask)
    ask.sender.steps.clear()
    await _ask(ask)  # the body is stored now, so no second fetch
    assert ask.sender.steps == ["embed", "model"]  # the file is in the cache
    assert ask.seen[1]["body"] == FULL


@pytest.mark.parametrize("fault", ["model", "body", "slow", "voice"])
async def test_r8_a_rotated_token_survives_a_fault(ask, fault) -> None:
    """Microsoft revokes the old refresh token on use (task 3541). With no file,
    no later sign-in stores it."""
    _no_file(ask)
    ask.mail.dirty = True
    if fault == "model":
        ask.model = HTTPException(503, drafting.DRAFT_FAILED_COPY)
        with pytest.raises(HTTPException) as err:
            await _ask(ask)
        assert (err.value.status_code, err.value.detail) == (503, drafting.DRAFT_FAILED_COPY)
    elif fault == "voice":
        async def _down(*_a: Any, **_k: Any) -> Any:
            raise ConnectionRefusedError("the database is away")

        ask.patch.setattr(drafting, "_load_assistant_about", _down)
        with pytest.raises(ConnectionRefusedError):
            await _ask(ask)
    else:
        ask.patch.setattr(drafting, "BODY_FETCH_TIMEOUT_S", 0.1)
        ask.sender.mail_body = None if fault == "slow" else httpx.ConnectError("down")
        assert (await _ask(ask))["draft"].startswith(SAYS)
        assert ask.seen[0]["body"] == "Hello. Can you" and _stored(ask) == ""
    assert "rotated" in _token(ask)


async def test_r8_a_sign_in_that_is_too_slow_gives_the_preview(ask) -> None:
    ask.patch.setattr(drafting, "BODY_FETCH_TIMEOUT_S", 0.05)
    ask.sender.slow_sign_in = 0.3
    assert (await _ask(ask))["draft"].startswith(SAYS)
    assert ask.seen[0]["body"] == "Hello. Can you"


async def test_r8_a_store_that_fails_does_not_stop_the_draft(ask) -> None:
    """One try, as each other token store: the rotated token is lost. With no
    file, no later sign-in stores it again."""
    _no_file(ask)
    ask.mail.dirty = True

    async def _lost(*_a: Any, **_k: Any) -> None:
        raise ConnectionRefusedError("a token that no log may hold")

    ask.patch.setattr(core.BodyFetch, "store", _lost)
    with capture_logs() as logs:
        assert (await _ask(ask))["draft"].startswith(SAYS)
    [log] = [e for e in logs if e["event"] == "email.draft_body_store_failed"]
    assert log["error_type"] == "ConnectionRefusedError" and "no log may hold" not in str(logs)
    assert ask.seen[0]["body"] == FULL and _stored(ask) == ""
    assert "rotated" not in _token(ask)


async def test_r8_a_refused_mail_gives_its_words_and_keeps_the_token(ask) -> None:
    """Nothing proves which mail the mailbox holds (task 6066)."""
    ask.mail.dirty = True
    ask.sender.mail_body = ProviderFileRefused("moved", "I cannot find this mail.", 404)
    with pytest.raises(HTTPException) as err:
        await _ask(ask)
    assert (err.value.status_code, err.value.detail) == (404, "I cannot find this mail.")
    assert ask.seen == [] and "rotated" in _token(ask)


async def test_r8_the_voice_reads_the_fetched_body(ask) -> None:
    """The knowledge of the member is ranked by the whole mail."""
    asked: list[str] = []
    real = drafting._load_assistant_about

    async def _about(db: Any, aid: str, *, query: str = "") -> Any:
        asked.append(query)
        return await real(db, aid, query=query)

    ask.patch.setattr(drafting, "_load_assistant_about", _about)
    await _ask(ask)
    assert asked == [f"Our order {FULL}"]


async def test_r8_the_memory_reads_the_fetched_body(ask) -> None:
    """The word of the memory stands only in the text that the mailbox gave."""
    h.seed(ask.p, "INSERT INTO email_learned_patterns (account_id, pattern, kind, scope_type, "
           "scope_value, organization_id) VALUES (CAST(:a AS uuid), 'Drums ship on pallets.', "
           "'PREFERENCE', 'TOPIC', 'drums', CAST(:o AS uuid)) RETURNING id",
           a=ask.aid, o=ask.org)
    await _ask(ask)
    assert "Drums ship on pallets." in ask.seen[0]["reply_memories"]
    assert FULL in ask.embedded[0]


async def test_r8_the_fetch_keeps_its_own_limit(ask) -> None:
    """A slow mailbox has ``BODY_FETCH_TIMEOUT_S``, not the limit of a side step."""
    ask.patch.setattr(drafting, "SIDE_STEP_BOUND_S", 0.05)
    plain = ask.sender.get_message_body

    async def _slow(pmid: str) -> Any:
        await asyncio.sleep(0.3)
        return await plain(pmid)

    ask.sender.get_message_body = _slow
    await _ask(ask)
    assert ask.seen[0]["body"] == FULL


@pytest.mark.parametrize("level", ["read", "send"])
async def test_r8_a_reader_of_a_shared_mailbox_gets_no_draft(ask, level) -> None:
    """A draft speaks as the mailbox, so it needs the ``send`` level. The text is
    stored: the fetch of a missing text asks for ``manage``, as before."""
    _store_text(ask)
    friend = f"noah{h.SUFFIX}"
    h.seed(ask.p, "UPDATE email_accounts SET shared_since = now() "
           "WHERE id = CAST(:a AS uuid) RETURNING id", a=ask.aid)
    h.seed(ask.p, "INSERT INTO email_mailbox_grants (organization_id, account_id, subject, "
           "level, created_by) VALUES (CAST(:o AS uuid), CAST(:a AS uuid), :s, :l, :b) "
           "RETURNING account_id", o=ask.org, a=ask.aid, s=friend, l=level, b=ask.owner)
    ask.patch.setattr(mailbox_access, "shared_enabled", lambda: True)
    if level == "send":
        assert (await _ask(ask, who=friend))["draft"].startswith(SAYS)
        return
    with pytest.raises(HTTPException) as err:
        await _ask(ask, who=friend)
    assert err.value.status_code == 404 and ask.sender.steps == [] and ask.seen == []


@pytest.mark.parametrize("by", ["member", "organization"])
async def test_r8_a_foreign_mail_is_404_with_no_sign_in(ask, by) -> None:
    """The text is stored, so only the owner check can refuse."""
    _store_text(ask)
    who = {"who": f"noah{h.SUFFIX}"} if by == "member" else {"org": ask.p.org_b}
    with pytest.raises(HTTPException) as err:
        await _ask(ask, **who)
    assert err.value.status_code == 404
    assert ask.sender.steps == [] and ask.seen == []


async def test_r8_a_mail_that_is_gone_is_404(ask) -> None:
    h.seed(ask.p, "DELETE FROM email_messages WHERE id = CAST(:m AS uuid) RETURNING id",
           m=ask.mid)
    with pytest.raises(HTTPException) as err:
        await _ask(ask)
    assert err.value.status_code == 404 and ask.sender.steps == []


async def test_r8_a_declined_draft_saves_nothing(ask) -> None:
    ask.model = "NO_DRAFT"
    out = await _ask(ask, save=True)
    assert (out["draft"], out["skipped"]) == ("", "low_confidence")
    assert out["files_read"] == ["a.txt"] and ask.sender.writes == []


# ── what the member asked for, and what the answer names (slice 4e) ─────────


@pytest.mark.parametrize("follow_up", [False, True], ids=["reply", "follow-up"])
async def test_r8_the_model_gets_what_the_member_asked_for(ask, follow_up) -> None:
    """The record of a reply is for the learning. A follow-up writes none."""
    await _ask(ask, fields={"instruction": "Decline politely.", "follow_up": follow_up})
    assert "Decline politely." in ask.told
    assert (drafting._FOLLOW_UP_INSTRUCTION in ask.told) is follow_up
    [(kept,)] = h.rows(ask.p, "SELECT draft_text FROM email_ai_drafts "
                       "WHERE account_id = CAST(:a AS uuid)", a=ask.aid)
    assert kept.startswith(WROTE if follow_up else SAYS)


@pytest.mark.parametrize("to_all", [False, True], ids=["sender", "all"])
async def test_r8_the_answer_names_who_gets_the_draft(ask, to_all) -> None:
    async def _everyone(*_a: Any) -> tuple[list[str], list[str]]:
        return ["ravi@acme.example"], ["meera@acme.example"]

    ask.patch.setattr(drafting, "_auto_reply_lists", _everyone)
    out = await _ask(ask, save=True, fields={"auto_reply_all": to_all})
    assert (out["to"], out["cc"]) == (
        (["ravi@acme.example"], ["meera@acme.example"]) if to_all else ([OTHER], []))
