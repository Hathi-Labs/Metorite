"""Automation · outbound — approval-gated sends via the Action Broker.

The founder's own explicit "Send" tap in a conversation is itself the human in
the loop, so it goes direct (transport/send.py). But a ONE-TO-MANY broadcast —
"send this monsoon-delay update to all 18 dealer groups" — is exactly the kind of
outward write the spec says must always pass through the Action Broker approval
queue. This module routes it there: a broadcast is proposed with SUGGEST
authority (which the broker maps to NEEDS_APPROVAL) and enqueued — nothing is
sent until a human approves, at which point the registered ``whatsapp.broadcast``
handler performs the sends.

The actual provider write lives ONLY in the registered handlers, so the broker
is the one component that can send WhatsApp on the system's behalf (root
AGENTS.md non-negotiable #4).
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException
from gateway.routes.whatsapp import reauth
from gateway.routes.whatsapp.core import (
    _provider_for_account,
    _tenant_session,
    router,
)
from pydantic import BaseModel
from sqlalchemy import text
from whatsapp_ingestion.providers.failure import SEND_UNSURE, send_failure

_log = get_logger("gateway.whatsapp.outbound")

WA_BROADCAST = "whatsapp.broadcast"


# ── broker handlers (the ONLY place a real WhatsApp send happens) ─────────────

#: Two tries of each row write, and the time after which a try is cancelled. A write
#: can wait on a database that died, and the other people wait behind it. ⚠️ On a dead
#: network link the driver can need up to a minute more to end the cancelled try.
_WRITE_TRIES = 2
_WRITE_SECS = 5.0

WORDS_WINDOW_CLOSED = (
    "Nothing was sent. WhatsApp takes a free text only within 24 hours of the last "
    "message of a person, and nobody in this broadcast wrote in that time."
)
WORDS_NOBODY = "Nothing was sent. WhatsApp did not take the message for anybody in this broadcast."
WORDS_UNSURE = (
    "WhatsApp gave no clear answer, so some people can have this message. "
    "Check the chats before you send it again."
)


async def _record_outbound(
    account_id: str, chat_id: str, wamid: str, body: str,
) -> bool:
    """Store one sent message, in its own short session. False when it did not
    store. It never raises, because the message is gone already (task 6760)."""
    params = {"id": str(uuid4()), "aid": account_id, "cid": chat_id,
              "wamid": wamid, "body": body}

    async def write() -> None:
        async with _tenant_session() as db:
            await db.execute(
                text("""INSERT INTO wa_messages
                          (id, account_id, chat_id, wa_message_id, direction, sender,
                           kind, body_text, send_regime, sent_at)
                        VALUES (:id, :aid, :cid, :wamid, 'out', '{}'::jsonb, 'text',
                                :body, 'session', now())
                        ON CONFLICT (account_id, wa_message_id) DO NOTHING"""),
                params)

    for _ in range(_WRITE_TRIES):
        try:
            await asyncio.wait_for(write(), _WRITE_SECS)
            return True
        except Exception as exc:  # the class only: a database text can hold the message
            _log.error("whatsapp.broadcast.not_recorded", chat_id=chat_id,
                       error_class=type(exc).__name__)
    return False


def _nothing_sent(words: str, total: int, **more: int) -> dict[str, Any]:
    """The refusal that the broker reads: the row ends ``failed``."""
    return {"ok": False, "error": words, "sent": 0, "failed": total, "total": total, **more}


async def _open_chats(db: Any, account_id: str, targets: list[dict[str, Any]]) -> set[str]:
    """The chats of *targets* whose 24-hour window is open now."""
    from gateway.routes.whatsapp.transport.send import window_is_open

    rows = (await db.execute(
        text("""SELECT id, service_window_expires_at FROM wa_chats
                WHERE account_id = :aid AND id::text = ANY(:ids)"""),
        {"aid": account_id, "ids": [str(t.get("chat_id") or "") for t in targets]},
    )).fetchall()
    return {str(r.id) for r in rows if window_is_open(r.service_window_expires_at)}


async def _wa_broadcast_handler(proposal: Any) -> dict[str, Any]:
    """Perform an approved broadcast: send the message to each target chat.

    Runs at approval time (or auto-apply, which broadcast never is). One failed
    recipient never aborts the rest. The result counts each target once:

    * ``sent``: Meta took the message. A lost row changes nothing here, and
      ``not_recorded`` counts it. A person never sends it again for that.
    * ``unsure``: Meta may have the message (a timeout or a 5xx).
    * ``failed``: the message did not go out. ``window_closed`` says how many of
      them had a closed 24-hour window.

    ``not_recorded``, ``unsure`` and ``window_closed`` are there only above zero.

    One case stops the rest (WS-20 WA-C4a): Meta refuses the token of the
    number. Each other target would fail the same way, so they count as failed.
    With nobody in ``sent``, the result says ``ok: False`` with words for the
    approver, and the broker marks the row ``failed``. ⚠️ Raise nothing for a refusal: the approver of a raise reads
    "It may have run".

    Each step has its own session of the bound tenant (WA-C1b). ``_tenant_session``
    raises with no bound tenant, and row security hides the number of another
    company. No session stays open while Meta answers.
    """
    payload = proposal.payload or {}
    account_id = payload["account_id"]
    text_body = payload["text"]
    targets = payload.get("targets", [])  # [{wa_chat_id, chat_id}]
    total = len(targets)

    try:
        async with _tenant_session() as db:
            provider, _store, _row = await _provider_for_account(db, account_id)
            reachable = await _open_chats(db, account_id, targets)
    except reauth.NumberNeedsReauth:
        return _nothing_sent(reauth.WORDS_SEND, total)
    except HTTPException as exc:  # the number is gone or retired, or its sign-in does not decrypt
        return _nothing_sent(str(exc.detail), total)
    if total and not reachable:
        return _nothing_sent(WORDS_WINDOW_CLOSED, total, window_closed=total)

    refused: Exception | None = None
    sent = unsure = closed = not_recorded = 0
    for t in targets:
        chat_id = str(t.get("chat_id") or "")
        if chat_id not in reachable:
            closed += 1
            continue
        try:
            wamid = await provider.send_text(t["wa_chat_id"], text_body)
        except Exception as exc:
            if reauth.is_refusal(exc, provider):
                refused = exc
                break
            why = send_failure(exc)
            unsure += why == SEND_UNSURE
            _log.warning("whatsapp.broadcast.target_failed", chat_id=chat_id,
                         reason=why, error_class=type(exc).__name__)
            continue
        sent += 1
        if not await _record_outbound(account_id, chat_id, wamid, text_body):
            not_recorded += 1
    if refused is not None:
        outcome = await reauth.note_refusal(refused, provider)
        if not sent and not unsure:
            return _nothing_sent(
                reauth.WORDS_SEND_STALE if outcome == reauth.STALE
                else reauth.WORDS_SEND, total)
    more = {"unsure": unsure, "window_closed": closed, "not_recorded": not_recorded}
    out = {"sent": sent, "failed": total - sent - unsure, "total": total,
           **{k: v for k, v in more.items() if v}}
    if total and not sent:
        return {"ok": False, "error": WORDS_UNSURE if unsure else WORDS_NOBODY, **out}
    return out


def register_whatsapp_handlers() -> None:
    """Register the WhatsApp write handlers with the Action Broker. Idempotent."""
    from action_broker.broker import register_action_handler
    register_action_handler(WA_BROADCAST, _wa_broadcast_handler)
    _log.info("whatsapp.broker_handlers_registered")


# ── broadcast composer route (always approval-gated) ──────────────────────────

class BroadcastRequest(BaseModel):
    account_id: str
    text: str
    # Target either an explicit set of chats, or every chat in a category.
    chat_ids: list[str] = []
    category: str | None = None


class BroadcastResponse(BaseModel):
    status: str                 # 'pending' — always, a broadcast never auto-sends
    action_id: str | None = None
    target_count: int = 0


@router.post("/broadcast", response_model=BroadcastResponse)
async def broadcast(
    req: BroadcastRequest, user: UserContext = Depends(get_current_user),
):
    """Stage a broadcast for approval — NEVER sends directly. Resolves the target
    chats, builds one Action Broker proposal (SUGGEST → NEEDS_APPROVAL), enqueues
    it, and returns the pending action id for the approvals inbox."""
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="broadcast text required")
    if not req.chat_ids and not req.category:
        raise HTTPException(status_code=400, detail="chat_ids or category required")

    async with _tenant_session() as db:
        # Resolve targets, owner-scoped.
        params: dict[str, Any] = {
            "uid": user.email or "anonymous", "aid": req.account_id,
        }
        where = ["c.account_id = :aid",
                 "c.account_id IN (SELECT id FROM wa_accounts WHERE user_id = :uid)"]
        if req.chat_ids:
            where.append("c.id = ANY(:ids)")
            params["ids"] = req.chat_ids
        if req.category:
            where.append("c.category = :cat")
            params["cat"] = req.category
        rows = (await db.execute(
            text(f"SELECT c.id, c.wa_chat_id FROM wa_chats c "
                 f"WHERE {' AND '.join(where)}"),
            params,
        )).fetchall()
        targets = [{"chat_id": str(r.id), "wa_chat_id": r.wa_chat_id} for r in rows]
        if not targets:
            raise HTTPException(status_code=404, detail="no matching chats")

    # Always propose with SUGGEST authority → the broker holds it for a human.
    from action_broker.broker import (
        ActionProposal,
        AuthorityTier,
        Disposition,
        submit,
    )
    proposal = ActionProposal(
        id=uuid4(),
        actor=f"user:{user.email or 'anonymous'}",
        action=WA_BROADCAST,
        target=f"account:{req.account_id}",
        payload={"account_id": req.account_id, "text": req.text,
                 "targets": targets},
        authority=AuthorityTier.SUGGEST,   # never auto-applies
        destructive=True,
    )
    result = await submit(proposal)
    # Safety invariant: a broadcast must never come back applied without a human.
    if result.get("disposition") != Disposition.NEEDS_APPROVAL.value:
        _log.error("whatsapp.broadcast.not_gated", result=result)
        raise HTTPException(status_code=500, detail="broadcast was not approval-gated")
    return BroadcastResponse(
        status="pending", action_id=result.get("action_id"),
        target_count=len(targets))
