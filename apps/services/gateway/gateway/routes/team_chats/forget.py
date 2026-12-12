"""Remove the messages of one person from a team chat (TC-L3, task 6163).

Spec: ``project-docs/specs/team_chats.md`` §5.1 and §7.2.

* ``POST /team-chats/{id}/senders``: the people who wrote in the group, with
  a count for each one. It is a read. It is a POST, so no name stands in a
  URL or in the access log.
* ``POST /team-chats/{id}/forget-sender``: remove each message of one person,
  and keep that person out of each later import.

Rules that must stay true:

* **An admin who reads the group.** Each route holds :data:`MANAGE`, and each
  asks ``readable`` too. An admin who is not a reader gets the bytes of an
  unknown id (D-TCH-3). Such an admin must not learn who writes in the group.
  An admin may name themselves a reader first, and that leaves an audit row.
* **No name in a log, an audit row or an error.** The audit row holds the id
  of the group and the count. An admin who does not read the group reads the
  audit log.
* The org and the member come from the session, never from the request (R5).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Request
from gateway.db import tenant_session
from gateway.routes.admin._common import record_admin_change
from gateway.routes.team_chats.core import (
    MANAGE,
    answered,
    readable,
    refuse,
    router,
    write_session,
)
from gateway.routes.team_chats.upload import read_json
from gateway.team_channels import chat_admin, chat_messages
from gateway.team_channels.ingest import MAX_LABEL, _digits
from gateway.team_channels.store import clean_text
from pydantic import BaseModel, ConfigDict, StrictStr, ValidationError

#: The largest body of a remove: a label of 200 characters and a phone.
MAX_FORGET_BYTES = 4 * 1024
#: The longest phone that a request may hold, with its marks.
_MAX_ADDRESS = 40


class ForgetSender(BaseModel):
    """The body of a remove. An unknown key is a 422."""

    model_config = ConfigDict(extra="forbid")

    sender: StrictStr
    address: StrictStr | None = None


def _bad_sender() -> HTTPException:
    return refuse(422, "bad_sender", "Choose a person from the list of this group.")


async def _asked(request: Request) -> tuple[str, str | None]:
    """The label and the digits of the phone, read after the flag and the
    right. 422 ``bad_sender`` for an empty or a long label, and for a phone
    with no digits."""
    body = await read_json(request, MAX_FORGET_BYTES)
    try:
        asked = ForgetSender.model_validate(body)
    except ValidationError:
        asked = None
    if asked is None:
        # Outside the `except`: the text of that error holds the name.
        raise _bad_sender()
    label = clean_text(asked.sender, MAX_LABEL + 1).strip()
    if not label or len(label) > MAX_LABEL:
        raise _bad_sender()
    address = None
    if asked.address is not None and asked.address.strip():
        address = _digits(asked.address) if len(asked.address) <= _MAX_ADDRESS else None
        if address is None:
            raise _bad_sender()
    return label, address


async def _senders(chat_id: str, user: UserContext) -> dict[str, Any]:
    async with tenant_session() as db:
        channel = await readable(db, user, chat_id)
        found = await chat_messages.senders(db, channel)
    return {"senders": [{"sender": s.label, "address": s.address, "count": s.count}
                        for s in found]}


async def _forget(chat_id: str, request: Request, user: UserContext) -> dict[str, Any]:
    async with tenant_session() as db:
        # The read rule first, so an admin who does not read the group gets
        # the 404 of an unknown id before any word of the body counts.
        await readable(db, user, chat_id)
    label, address = await _asked(request)
    async with write_session(turn=False) as db:
        channel = await readable(db, user, chat_id)
        removed = await chat_admin.forget_sender(db, channel, label, address)
    # The audit row holds the id and the count, and never the name or the phone.
    record_admin_change(user.email, "org.team_chat_sender_removed",
                        f"team_chat:{channel.id}", messages=removed)
    return {"removed": removed}


@router.post("/{chat_id}/senders", dependencies=[MANAGE],
             summary="The people who wrote in one team chat")
async def team_chat_senders(
    chat_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Each person, most messages first. It changes nothing."""
    return await answered(_senders(chat_id, user))


@router.post("/{chat_id}/forget-sender", dependencies=[MANAGE],
             summary="Remove the messages of one person from a team chat")
async def forget_team_chat_sender(
    chat_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await answered(_forget(chat_id, request, user))
