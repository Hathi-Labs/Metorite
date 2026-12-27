"""Transport · send — outbound messages, window-aware.

The raw send transport. Inside the 24h customer-service window a free-form text
send is allowed; outside it, only an approved template. This module enforces that
regime and records the outbound row.

HITL note: the plan gates outward sends behind the Action Broker approval flow
(W1). This endpoint is the transport the approval flow will call; until then it
is intended for the founder's own explicit "Send" tap in the dashboard, which is
itself the human in the loop.
"""

from __future__ import annotations

import functools
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.routes.whatsapp import reauth
from gateway.routes.whatsapp.core import _provider_for_account, _tenant_session, router
from gateway.sent_anyway import keeps_the_send, took
from pydantic import BaseModel
from sqlalchemy import text


class SendRequest(BaseModel):
    # Provide EITHER text (session send, window must be open) OR a template.
    text: str | None = None
    template_name: str | None = None
    template_language: str = "en"
    reply_to_wa_message_id: str | None = None


def window_is_open(expires_at: datetime | None, now: datetime | None = None) -> bool:
    """Pure: is the 24h service window still open at ``now``? (unit-testable)."""
    if expires_at is None:
        return False
    now = now or datetime.now(UTC)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at > now


def choose_regime(req: SendRequest, window_open: bool) -> str:
    """Decide the send regime or raise a 4xx describing why the send is blocked.

    - text + open window  → 'session'
    - template            → 'template' (always allowed)
    - text + closed window → blocked (must use a template)
    """
    if req.template_name:
        return "template"
    if req.text:
        if not window_open:
            raise HTTPException(
                status_code=409,
                detail="24h window closed — send an approved template instead",
            )
        return "session"
    raise HTTPException(status_code=400, detail="text or template_name required")


@router.post("/chats/{chat_id}/send", response_model=dict)
@keeps_the_send
async def send_message(
    chat_id: str,
    req: SendRequest,
    user: UserContext = Depends(get_current_user),
):
    """Send a message to a chat, respecting the 24h window, and store the row.

    WS-20 WA-C4a: when Meta refuses the stored token, the answer is a 409 with
    fixed words. The mark runs here, after the session of the send rolled
    back, so the rollback cannot take it."""
    used: list[Any] = []
    try:
        return await _send_in_session(chat_id, req, user, used)
    except reauth.NumberNeedsReauth:
        raise HTTPException(status_code=409, detail=reauth.WORDS_SEND) from None
    except Exception as exc:
        outcome = await reauth.note_refusal(exc, used[0] if used else None)
        if outcome == reauth.NOT_REFUSED:
            raise
    raise HTTPException(status_code=409, detail=(
        reauth.WORDS_SEND_STALE if outcome == reauth.STALE else reauth.WORDS_SEND))


async def _send_in_session(
    chat_id: str, req: SendRequest, user: UserContext, used: list[Any],
) -> dict[str, Any]:
    """The send in the one session of the request. It puts the driver in
    *used*, so the caller can say which stored token a failure used."""
    async with _tenant_session() as db:
        chat = (await db.execute(
            text("""SELECT c.id, c.account_id, c.wa_chat_id,
                           c.service_window_expires_at
                    FROM wa_chats c
                    JOIN wa_accounts a ON a.id = c.account_id
                    WHERE c.id = :cid AND a.user_id = :uid"""),
            {"cid": chat_id, "uid": user.email or "anonymous"},
        )).fetchone()
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")

        # The provider comes first. A retired number answers that it is
        # retired, and never "send an approved template instead" (FO-70d).
        provider, _store, _acc = await _provider_for_account(db, str(chat.account_id))
        used.append(provider)
        regime = choose_regime(req, window_is_open(chat.service_window_expires_at))

        if regime == "template":
            wamid = await provider.send_template(
                chat.wa_chat_id, req.template_name, req.template_language,
            )
            body = f"[template: {req.template_name}]"
            template_name: str | None = req.template_name
        else:
            wamid = await provider.send_text(
                chat.wa_chat_id, req.text or "",
                reply_to_wa_message_id=req.reply_to_wa_message_id,
            )
            body = req.text or ""
            template_name = None

        # Task 6754: from here Meta has the message. The row can be written
        # again, because a chat that does not show it invites a second send.
        store = functools.partial(_store_sent, chat_id=chat_id, row={
            "id": str(uuid4()), "aid": str(chat.account_id), "cid": chat_id,
            "wamid": wamid, "body": body, "regime": regime,
            "template": template_name, "sent_at": datetime.now(UTC)})
        answer = {"wa_message_id": wamid, "send_regime": regime}
        took(answer, functools.partial(_store_again, store))
        await store(db)
        return answer


async def _store_again(store: Any) -> None:
    """The same rows in their own session, after the first write was lost."""
    async with _tenant_session() as db:
        await store(db)


async def _store_sent(db: Any, *, chat_id: str, row: dict[str, Any]) -> None:
    """The row of the message that went out, and the time of its chat."""
    await db.execute(
        text("""INSERT INTO wa_messages
                  (id, account_id, chat_id, wa_message_id, direction, sender,
                   kind, body_text, send_regime, template_name, sent_at)
                VALUES
                  (:id, :aid, :cid, :wamid, 'out', '{}'::jsonb,
                   'text', :body, :regime, :template, :sent_at)
                ON CONFLICT (account_id, wa_message_id) DO NOTHING"""),
        row,
    )
    await db.execute(
        text("""UPDATE wa_chats SET last_message_at = :now, updated_at = now()
                WHERE id = :cid"""),
        {"now": row["sent_at"], "cid": chat_id},
    )
