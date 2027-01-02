"""EM-T4a-4 slice 6 (task 599): "send the digest now", the mail of a meeting note
and the reply to an invite hold no database session at the mail provider
(``email_app_master_plan.md`` §10.4.6).

A real database (R8): it needs ``TENANT_LADDER_DATABASE_URL``, and a skip is not
a pass. Every name and address is made up.

Mutations (R7). Each one turns the named tests red:

* Put the ``signed_in_provider`` block inside the session above it: ``no_session``.
* Drop the ``once_more`` of the stamp, or its ``except``: ``after_the_send``.
* Set ``done["ref"]`` after the block of the sign-in: ``a_cancel_in_the_token_store``.
* Load with no owner in ``invite_reply``: ``another_member``. The digest and the
  note refuse before that load.

Run: ``uv run pytest tests/unit/test_email_small_sends_no_session_r8.py -q``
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
from gateway.routes.email import core, digest
from gateway.routes.notes import dispatch
from gateway.routes.tasks import invite_reply
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as PoolTimeout

from tests.unit import _miq_mail_files as h
from tests.unit.test_email_attachment_no_session_r8 import (  # noqa: F401
    FAULTS,
    RAVI,
    _idle,
    _token,
    box,
    post,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

DOWN = httpx.ConnectError("the provider is down")


class _Box:
    """The mail provider. Each step fails when a session is open."""

    last_refused: frozenset[str] = frozenset()

    def __init__(self, w: Any) -> None:
        self.w, self.steps, self.sent = w, [], []
        self.signs_in: Any = True
        self.error: Exception | None = None
        #: What to do when the mail has gone.
        self.then: Any = None

    def _step(self, name: str) -> None:
        _idle(self.w, name)
        self.steps.append(name)

    async def authenticate(self) -> bool:
        self._step("sign-in")
        if isinstance(self.signs_in, Exception):
            raise self.signs_in
        return self.signs_in

    async def _take(self, name: str, kw: dict[str, Any]) -> str:
        self._step(name)
        if self.error is not None:
            raise self.error
        self.sent.append(kw)
        if self.then is not None:
            self.then()
        return "m-1"

    async def send_message(self, **kw: Any) -> str:
        return await self._take("send", kw)

    async def create_draft(self, **kw: Any) -> str:
        return await self._take("draft", kw)

    async def close_open_connection(self) -> None:
        return None

    def credentials_dirty(self) -> bool:
        return self.w.mail.credentials_dirty()

    def export_credentials(self) -> dict[str, str]:
        return self.w.mail.export_credentials()


@pytest.fixture
def w(post, monkeypatch):  # noqa: F811 — the fixture of slice 3
    w = post
    w.patch, w.sender, w.faults, w.done = monkeypatch, _Box(w), [], {}
    for module in (digest, dispatch, invite_reply):
        real = module._tenant_session

        @asynccontextmanager
        async def _counted(*a: Any, _real: Any = real, **kw: Any):
            if w.faults:
                raise w.faults.pop(0)
            async with _real(*a, **kw) as db:
                w.mail.open_sessions += 1
                try:
                    yield db
                finally:
                    w.mail.open_sessions -= 1

        monkeypatch.setattr(module, "_tenant_session", _counted)

    async def _finish(_aid: str, _facts: Any) -> dict[str, str]:
        return {"markdown": "Two mails wait.", "html": "<p>Two mails wait.</p>"}

    async def _draft(*_a: Any) -> dict[str, str]:
        return {"subject": "Price list", "body": "Here is the price list."}

    monkeypatch.setattr(digest, "_finish_digest", _finish)
    monkeypatch.setattr(dispatch, "_draft_email", _draft)
    h.seed(w.p, "INSERT INTO email_assistant_settings (account_id, organization_id) "
           "VALUES (CAST(:a AS uuid), CAST(:o AS uuid)) ON CONFLICT (account_id) DO NOTHING",
           a=w.aid, o=w.org)
    return w


def _stamped(w: Any) -> bool:
    [row] = h.rows(w.p, "SELECT last_digest_at FROM email_assistant_settings "
                   "WHERE account_id = CAST(:a AS uuid)", a=w.aid)
    return row[0] is not None


async def _digest(w: Any, who: str) -> Any:
    return await digest.send_digest(
        digest.DigestSendRequest(account_id=w.aid), user=h.user(who, w.org))


async def _note(w: Any, who: str, *, background: bool = False) -> Any:
    action = SimpleNamespace(
        id="a-1", meeting_id="m-1", description="Send Ravi the price list",
        segment_ids=[], kind="email", payload={"email_to": RAVI})
    meeting = SimpleNamespace(
        id="m-1", owner_email=who, title="Pricing", start_at=None, summary_md="",
        attendees=[{"name": "Ravi", "email": RAVI}])
    return await dispatch._dispatch_email(
        action, meeting, who, who, background=background, done=w.done)


async def _note_draft(w: Any, who: str) -> Any:
    return await _note(w, who, background=True)


async def _invite(w: Any, who: str) -> Any:
    return await invite_reply._send(
        h.user(who, w.org), who, w.aid, RAVI, "Accepted: Review", "BEGIN:VCALENDAR")


#: name → (the call, the last step, the good answer).
ACTS = {
    "digest": (_digest, "send", None),
    "note": (_note, "send", "sent:m-1"),
    "note_draft": (_note_draft, "draft", "draft:m-1"),
    "invite": (_invite, "send", None),
}


async def _run(w: Any, name: str, *, who: str | None = None) -> Any:
    async with h.as_app(w.p, w.org):
        return await ACTS[name][0](w, who or w.owner)


def _good(w: Any, name: str, got: Any) -> None:
    if name == "digest":
        [row] = h.rows(w.p, "SELECT email_address FROM email_accounts "
                       "WHERE id = CAST(:a AS uuid)", a=w.aid)
        assert got == {"sent": True, "to": row[0]} and w.sender.sent[0]["to"] == [row[0]]
    else:
        assert got == ACTS[name][2] and w.sender.sent[0]["to"] == [RAVI]


@pytest.mark.parametrize("name", ACTS)
async def test_r8_no_session_is_open_at_the_provider(w, name) -> None:
    w.mail.dirty = True
    _good(w, name, await _run(w, name))
    assert w.sender.steps == ["sign-in", ACTS[name][1]] and len(w.sender.sent) == 1
    assert "rotated" in _token(w) and _stamped(w) is (name == "digest")
    if name.startswith("note"):
        assert w.done["ref"] == ACTS[name][2]


@pytest.mark.parametrize("name", ACTS)
async def test_r8_the_fence_can_fail(w, name) -> None:
    """The companion: with a session of the caller open, no mail goes."""
    said = ""
    async with h.as_app(w.p, w.org), tenant_session() as db:
        await db.execute(text("SELECT 1"))
        try:
            await ACTS[name][0](w, w.owner)
        except (AssertionError, HTTPException) as exc:
            said = str(exc.detail if isinstance(exc, HTTPException) else exc)
    # The reply to an invite gives one code for each fault before the send.
    assert said == "needs_reconnect" or "connections are out across the" in said
    assert w.sender.steps == [] and w.sender.sent == []


@pytest.mark.parametrize("answer", [
    False, ProviderSignInUnchecked("microsoft", "token", "no answer")],
    ids=["refused", "unchecked"])
@pytest.mark.parametrize("name", ACTS)
async def test_r8_no_sign_in_answers_as_before(w, name, answer) -> None:
    w.sender.signs_in, w.mail.dirty = answer, True
    with pytest.raises((
            HTTPException, ProviderSignInUnchecked, dispatch.DispatchError)) as err:
        await _run(w, name)
    if name == "digest":
        assert (err.value.status_code, err.value.detail) == (502, "Provider auth failed")
    elif name == "invite":
        assert (err.value.status_code, err.value.detail) == (409, "needs_reconnect")
    elif answer is False:
        # The meeting page shows this text on the row.
        assert type(err.value) is dispatch.DispatchError
        assert str(err.value) == core.SIGN_IN_REFUSED
    else:
        assert err.value is answer
    # A note claim that did not start to send is given back, so a retry works.
    assert w.sender.steps == ["sign-in"] and w.done == {} and not _stamped(w)
    assert "rotated" in _token(w)


@pytest.mark.parametrize("name", ACTS)
async def test_r8_a_fault_of_the_send_still_stores_the_token(w, name) -> None:
    w.sender.error, w.mail.dirty = DOWN, True
    with pytest.raises((HTTPException, httpx.ConnectError)) as err:
        await _run(w, name)
    assert name != "invite" or (err.value.status_code, err.value.detail) == (502, "unknown")
    assert w.done == ({"sending": True} if name == "note" else {})
    assert "rotated" in _token(w) and not _stamped(w) and w.sender.sent == []


@pytest.mark.parametrize("name", ACTS)
async def test_r8_another_member_reaches_no_provider(w, name) -> None:
    with pytest.raises((HTTPException, dispatch.DispatchError)):
        await _run(w, name, who=f"noah{h.SUFFIX}")
    assert w.sender.steps == []


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("name", ACTS)
async def test_r8_a_lost_database_after_the_send_keeps_the_answer(w, name, fault) -> None:
    """The mail went. A lost token store and a lost stamp change no "sent"."""
    w.mail.dirty = True

    def _gone() -> None:
        w.faults.append(FAULTS[fault]())

        async def _no_store(*_a: Any, **_k: Any) -> None:
            raise FAULTS[fault]()

        w.patch.setattr(core, "_persist_rotated_creds", _no_store)

    w.sender.then = _gone
    got = await _run(w, name)
    if name == "digest":
        assert got.pop("recorded") is False
    _good(w, name, got)
    assert len(w.sender.sent) == 1 and not _stamped(w)


async def test_r8_a_busy_pool_after_the_send_still_stamps_the_digest(w) -> None:
    w.sender.then = lambda: w.faults.append(PoolTimeout("QueuePool limit"))
    _good(w, "digest", await _run(w, "digest"))
    assert w.faults == [] and _stamped(w)


async def test_r8_a_cancel_in_the_token_store_keeps_the_ref_of_a_note(w) -> None:
    """The mail has gone, so ``done`` names it before the token store starts."""
    w.mail.dirty = True

    async def _stop(*_a: Any, **_k: Any) -> None:
        raise asyncio.CancelledError

    w.patch.setattr(core, "_persist_rotated_creds", _stop)
    with pytest.raises(asyncio.CancelledError):
        await _run(w, "note")
    assert w.done == {"sending": True, "ref": "sent:m-1"}
