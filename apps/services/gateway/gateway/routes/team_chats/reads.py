"""The reads of Team chats (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §4 and §7.2.

* ``GET /team-chats``: the groups that the caller sees.
* ``GET /team-chats/search``: the messages that hold some words.
* ``GET /team-chats/{id}/messages``: one page of one group.

Each message read asks ``readable_channels`` first. No right widens it, so an
admin who is not named for a group gets the 404 of an unknown id.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, Query
from gateway.db import tenant_session
from gateway.routes.team_chats.core import (
    answered,
    can_manage,
    chat_rows,
    readable,
    refuse,
    router,
)
from gateway.team_channels import chat_messages
from gateway.team_channels.chat_messages import ChatMessage
from gateway.team_channels.chat_read import readable_channels

#: The longest id of a query.
_MAX_ID = 64


def _utc(at: datetime | None) -> datetime | None:
    """A time with no zone reads as UTC."""
    return at.replace(tzinfo=UTC) if at is not None and at.tzinfo is None else at


def _row(m: ChatMessage) -> dict[str, Any]:
    return {"id": m.id, "sent_at": m.sent_at, "kind": m.kind, "sender": m.sender,
            "body": m.body, "media_name": m.media_name, "edited": m.edited}


@router.get("", summary="The team chats that you see")
async def list_team_chats(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    async def work() -> dict[str, Any]:
        async with tenant_session() as db:
            return {"chats": await chat_rows(db, user), "can_manage": can_manage(user)}

    return await answered(work())


@router.get("/search", summary="Search the team chats that you read")
async def search_team_chats(
    q: str = Query("", max_length=chat_messages.MAX_QUERY),
    chat: str = Query("", max_length=_MAX_ID),
    sender: str = Query("", max_length=chat_messages.MAX_QUERY),
    after: datetime | None = None,
    before: datetime | None = None,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The newest messages that hold each word of ``q``."""
    if not q.strip() and not sender.strip():
        raise refuse(422, "no_words", "Type a word or the name of a person.")

    async def work() -> dict[str, Any]:
        async with tenant_session() as db:
            channels = ((await readable(db, user, chat),) if chat.strip()
                        else await readable_channels(db, user.email or ""))
            found = await chat_messages.search(
                db, channels, q=q, sender=sender, after=_utc(after), before=_utc(before))
        titles = {c.id: c.title for c in channels}
        return {
            "messages": [{**_row(m), "chat_id": m.channel_id,
                          "chat_title": titles[m.channel_id]} for m in found.messages],
            "read_back_to": found.read_back_to,
            "more": found.more,
        }

    return await answered(work())


@router.get("/{chat_id}/messages", summary="The messages of one team chat")
async def read_team_chat(
    chat_id: str,
    around: str | None = Query(None, max_length=_MAX_ID),
    before: str | None = Query(None, max_length=_MAX_ID),
    after: str | None = Query(None, max_length=_MAX_ID),
    at: datetime | None = None,
    limit: int = Query(chat_messages.PAGE, ge=1, le=chat_messages.MAX_PAGE),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One page, oldest first. With no place it is the newest page."""

    async def work() -> dict[str, Any]:
        async with tenant_session() as db:
            channel = await readable(db, user, chat_id)
            if sum(x is not None for x in (around, before, after, at)) > 1:
                raise refuse(422, "bad_page", "Give one of around, before, after and at.")
            page = await chat_messages.read_page(
                db, channel, around=around, before=before, after=after, at=_utc(at),
                limit=limit)
            if page is None:
                raise refuse(404, "no_message", "This message is not here any more.")
        return {
            "chat": {"id": channel.id, "title": channel.title, "kind": channel.kind},
            "messages": [_row(m) for m in page.messages],
            "has_older": page.has_older, "has_newer": page.has_newer,
        }

    return await answered(work())
