"""The stored claim of one send of a saved draft (EM-T4a-4 slice 5, task 599).

``POST /email/drafts/send`` holds no database session while the mail provider
answers, so a lock of a transaction cannot keep a second send out. One row of
``email_draft_sends`` does it. :func:`claim_draft_send` writes the row in the
session of the checks, :func:`start_sending` moves it just before the provider
call, and the send deletes it with the draft row.

**The crash rule.** Only a send that stopped part way leaves a claim. The age
counts from the last change of the stage, on the clock of the database.

* ``checking`` or ``sending``, younger than :data:`CLAIM_LIVE_S`: that send can
  run now, so a second one answers 409.
* ``checking``, older: nothing went, so a new send takes the claim over.
* ``sending`` and older, or ``unsure``: the mail can have gone. When the draft
  row still names the provider draft that the send tried, a new send takes
  over, because Gmail and Outlook refuse a draft that went. Else (IMAP, or a
  row with a new provider draft) nobody can prove it. The send then answers
  :data:`DRAFT_UNSURE_DETAIL` once, and the next press of the member sends.

Every statement names the token, so a send that lost its claim sends nothing.
Fence: ``tests/unit/test_email_draft_send_no_session_r8.py``.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import httpx
from email_ingestion.providers.base import ProviderMailTooLarge, ProviderTooSlow
from fastapi import HTTPException
from gateway.routes.email.core import _log, _tenant_session
from sqlalchemy import text

#: The 409 of a second send of a draft while the first one runs.
DRAFT_SENDING_DETAIL = "This draft is sending now. Check Sent in a moment."
#: The 409 of a draft whose last send ended with no clear answer.
DRAFT_UNSURE_DETAIL = (
    "This draft may have gone out already. Check Sent. "
    "If it is not there, send it again.")

#: A claim younger than this belongs to a send that can run now. It is longer
#: than the longest send (``SEND_MAX_S``, 112 s).
CLAIM_LIVE_S = 180.0
#: A press this soon after the warning is a double click, not an answer.
WARNED_WAIT_S = 5.0
#: The limit of a write on the claim after a fault. The member waits for it.
SETTLE_LIMIT_S = 5.0

CLAIM_READ_SQL = (
    "SELECT token, stage, provider_message_id, "
    "EXTRACT(EPOCH FROM clock_timestamp() - stage_at) AS age "
    "FROM email_draft_sends WHERE draft_id = CAST(:id AS uuid)")
CLAIM_NEW_SQL = (
    "INSERT INTO email_draft_sends (draft_id, account_id, token) "
    "VALUES (CAST(:id AS uuid), CAST(:aid AS uuid), CAST(:token AS uuid)) "
    "ON CONFLICT (organization_id, draft_id) DO NOTHING RETURNING token")
#: The old token, stage and provider draft: the send that holds the claim can move
#: it between the read and this write. A signed IMAP send writes ``sending`` twice.
CLAIM_TAKE_SQL = (
    "UPDATE email_draft_sends SET token = CAST(:token AS uuid), "
    "account_id = CAST(:aid AS uuid), stage = 'checking', "
    "provider_message_id = NULL, stage_at = clock_timestamp() "
    "WHERE draft_id = CAST(:id AS uuid) AND token = CAST(:old AS uuid) "
    "AND stage = CAST(:stage AS text) "
    "AND provider_message_id IS NOT DISTINCT FROM CAST(:old_pid AS text) RETURNING token")
CLAIM_STAGE_SQL = (
    "UPDATE email_draft_sends SET stage = CAST(:to AS text), "
    "provider_message_id = CASE WHEN CAST(:to AS text) = 'sending' THEN CAST(:pid AS text) "
    "ELSE provider_message_id END, stage_at = clock_timestamp() "
    "WHERE draft_id = CAST(:id AS uuid) AND token = CAST(:token AS uuid) "
    "RETURNING token")
CLAIM_DROP_SQL = (
    "DELETE FROM email_draft_sends "
    "WHERE draft_id = CAST(:id AS uuid) AND token = CAST(:token AS uuid)")
#: A claim whose draft row is gone serves nobody.
CLAIM_SWEEP_SQL = (
    "DELETE FROM email_draft_sends c WHERE c.account_id = CAST(:aid AS uuid) "
    "AND c.stage_at < now() - interval '7 days' "
    "AND NOT EXISTS (SELECT 1 FROM email_messages m WHERE m.id = c.draft_id)")


async def read_claim(db: Any, draft_id: str) -> Any:
    """The claim of the draft now, or None.

    🔴 Read it BEFORE the draft row. A send that ends deletes the row and the
    claim in one commit, and each statement here sees its own moment. In the
    other order, a second send could read the row, then find no claim, and
    send the same mail again."""
    return (await db.execute(text(CLAIM_READ_SQL), {"id": draft_id})).fetchone()


async def claim_draft_send(
    db: Any, held: Any, *, account_id: str, draft_id: str, provider_message_id: str,
    warn: bool = True,
) -> str | None:
    """Claim the draft on the session *db*, and give the token. *held* is the
    answer of :func:`read_claim`.

    None means: the member must read :data:`DRAFT_UNSURE_DETAIL`. The caller
    then lets *db* commit, and answers that 409. A raise inside the block would
    lose the warning, and no later press could send. With *warn* False (a job)
    the claim stays as it is and a ``warned`` one is never taken over, because no
    member reads the answer or presses again. *db* holds
    the advisory lock of the draft, so two claims never run at one time."""
    await db.execute(text(CLAIM_SWEEP_SQL), {"aid": account_id})
    token = str(uuid4())
    ids = {"id": draft_id, "aid": account_id, "token": token}
    if held is None:
        made = (await db.execute(text(CLAIM_NEW_SQL), ids)).fetchone()
        if made is None:
            raise HTTPException(status_code=409, detail=DRAFT_SENDING_DETAIL)
        return token
    age = float(held.age)
    if held.stage in ("checking", "sending") and age < CLAIM_LIVE_S:
        raise HTTPException(status_code=409, detail=DRAFT_SENDING_DETAIL)
    if held.stage == "warned" and (age < WARNED_WAIT_S or not warn):
        raise HTTPException(status_code=409, detail=DRAFT_UNSURE_DETAIL)
    provable = (held.provider_message_id is not None
                and held.provider_message_id == provider_message_id)
    if held.stage in ("sending", "unsure") and not provable:
        if warn:
            await db.execute(text(CLAIM_STAGE_SQL), {
                "id": draft_id, "token": str(held.token), "to": "warned", "pid": None})
        _log.warning("email.draft_send_unsure", draft_id=draft_id, was=held.stage)
        return None
    taken = (await db.execute(text(CLAIM_TAKE_SQL), {
        **ids, "old": str(held.token), "stage": held.stage,
        "old_pid": held.provider_message_id})).fetchone()
    if taken is None:
        raise HTTPException(status_code=409, detail=DRAFT_SENDING_DETAIL)
    _log.info("email.draft_send_claim_taken", draft_id=draft_id, was=held.stage)
    return token


def nothing_went(exc: BaseException, provider: Any) -> bool:
    """True when the fault *exc* of a provider send proves that no mail went."""
    from gateway.routes.email.transport.send import smtp_said_no

    if isinstance(exc, HTTPException):  # our own refusals: 409, 413 and 504
        return exc.status_code in (401, 409, 413, 422, 504)
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return 400 <= code < 500 and code != 408
    # No time was left, or the server refused the size of the mail.
    if isinstance(exc, (ProviderTooSlow, ProviderMailTooLarge)) or smtp_said_no(exc):
        return True
    return getattr(provider, "mail_started", None) is False


class DraftClaim:
    """One claim of one send. ``sending`` is True from the stage step on, and
    the route sets ``gone`` when the provider took the mail."""

    def __init__(self, draft_id: str, token: str) -> None:
        self.draft_id, self.token = draft_id, token
        self.sending = self.gone = False

    @asynccontextmanager
    async def held(self, provider: Any) -> AsyncIterator[None]:
        """Settle the claim when the block fails before the mail went."""
        try:
            yield
        except BaseException as exc:
            if not self.gone:
                await self.settle(exc, provider)
            raise

    async def start_sending(self, provider_message_id: str | None) -> None:
        """Say that the provider call starts, or answer 409 when another send
        took the claim over. *provider_message_id* is the draft of a native
        send, and None for a new mail. It opens its own session."""
        async with _tenant_session() as db:
            mine = (await db.execute(text(CLAIM_STAGE_SQL), {
                "id": self.draft_id, "token": self.token, "to": "sending",
                "pid": provider_message_id})).fetchone()
        if mine is None:
            raise HTTPException(status_code=409, detail=DRAFT_SENDING_DETAIL)
        self.sending = True

    async def drop(self, db: Any) -> None:
        """Delete the claim on the session *db*."""
        await db.execute(text(CLAIM_DROP_SQL),
                         {"id": self.draft_id, "token": self.token})

    async def _write(self, unsure: bool) -> None:
        async with asyncio.timeout(SETTLE_LIMIT_S), _tenant_session() as db:
            if unsure:
                await db.execute(text(CLAIM_STAGE_SQL), {
                    "id": self.draft_id, "token": self.token,
                    "to": "unsure", "pid": None})
            else:
                await self.drop(db)

    async def settle(self, exc: BaseException, provider: Any) -> None:
        """Leave the claim right after the fault *exc*. It never raises.

        🔴 A cancel in ``sending`` writes nothing. The SMTP send runs in a
        thread, and a cancel does not stop it, so the mail can still go."""
        stopped = not isinstance(exc, Exception)
        if self.sending and stopped:
            return
        unsure = self.sending and not nothing_went(exc, provider)
        work = asyncio.ensure_future(self._write(unsure))
        try:
            await asyncio.shield(work)
        except asyncio.CancelledError:
            work.add_done_callback(lambda t: t.cancelled() or t.exception())
            raise
        except Exception as fault:  # the claim then ends by its age
            _log.warning("email.draft_claim_left", error=type(fault).__name__)
