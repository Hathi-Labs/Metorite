"""The reads of Team chats (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §4 and §7.2.

* ``GET /team-chats``: the groups that the caller sees.
* ``POST /team-chats/search``: the messages that hold some words.
* ``GET /team-chats/{id}/messages``: one page of one group.
* ``GET /team-chats/{id}/insights``: what happened in one group (TC-5a).
* ``GET /team-chats/day``: the window of a day in each group that the caller
  reads (TC-9b). The chat tool ``team_chats_day`` asks it with ``messages``,
  and the Daily brief of the page without (§7.13.2).

The search is a POST, and it changes nothing. A URL stands in the access log
and in the history of the browser, and the words and the name must not. So it
needs no right of a write, and it leaves no audit row.

Each message read asks ``readable_channels`` first. No right widens it, so an
admin who is not named for a group gets the 404 of an unknown id.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query, Request
from gateway.db import tenant_session
from gateway.routes.team_chats.core import (
    answered,
    can_manage,
    chat_rows,
    moment,
    readable,
    refuse,
    router,
)
from gateway.routes.team_chats.upload import read_json
from gateway.team_channels import chat_messages, files, insights, wa_link
from gateway.team_channels.chat_messages import ChatMessage
from gateway.team_channels.chat_read import readable_channels
from gateway.team_channels.flags import team_chats_files_allowed
from gateway.team_channels.store import clean_text
from pydantic import BaseModel, ConfigDict, Field, ValidationError

#: The longest id, and the longest time, of a query.
_MAX_ID = 64
#: The longest window of ``GET /team-chats/day``. A day of the member is 23 to
#: 25 hours, and the caller may ask for two (§7.13.2 item 2).
DAY_WINDOW = timedelta(hours=48)
#: The largest body of a search: two texts of 200 characters, two ids and two times.
MAX_SEARCH_BYTES = 8 * 1024


class Search(BaseModel):
    """The body of a search. An unknown key, such as an org, is a 422."""

    model_config = ConfigDict(extra="forbid")

    q: str | None = Field(None, max_length=chat_messages.MAX_QUERY)
    sender: str | None = Field(None, max_length=chat_messages.MAX_QUERY)
    chat: str | None = Field(None, max_length=_MAX_ID)
    after: str | None = Field(None, max_length=_MAX_ID)
    before: str | None = Field(None, max_length=_MAX_ID)
    before_id: str | None = Field(None, max_length=_MAX_ID)
    #: FILES-3a: only the messages with a file, of any kind or of one kind.
    files: Literal["any", "image", "video", "audio", "document"] | None = None


def _no_message() -> HTTPException:
    return refuse(404, "no_message", "This message is not here any more.")


def _row(m: ChatMessage, found: Mapping[str, files.FileFacts]) -> dict[str, Any]:
    """One message. *found* holds the file of each message that has one."""
    f = found.get(m.id)
    return {"id": m.id, "sent_at": m.sent_at, "kind": m.kind, "sender": m.sender,
            "body": m.body, "media_name": m.media_name, "voice": m.voice, "edited": m.edited,
            "file": None if f is None else {"id": f.id, "state": f.state, "kind": f.kind,
                                            "mime": f.mime, "size": f.size}}


@router.get("", summary="The team chats that you see")
async def list_team_chats(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    async def work() -> dict[str, Any]:
        async with tenant_session() as db:
            found = {"chats": await chat_rows(db, user), "can_manage": can_manage(user)}
        # Only an admin gets the key, and only on the flag (§7.15.9). The page and
        # the chat tools then say that Metorite keeps the photos and the files.
        if found["can_manage"] and team_chats_files_allowed(user.organization_id):
            found["files_on"] = True
        return found

    return await answered(work())


async def _search(request: Request, user: UserContext) -> dict[str, Any]:
    body = await read_json(request, MAX_SEARCH_BYTES)
    try:
        asked = Search.model_validate(body)
    except ValidationError:
        asked = None
    if asked is None:
        # Outside the `except`: the text of that error holds the words.
        raise refuse(422, "bad_search", "A search holds q, sender, chat, after, before, "
                                        "before_id and files, with 200 characters at most.")
    # `clean_text` takes a NUL out. Else a search for one NUL has no word left
    # in the statement, and it gives every message.
    q, sender, chat = (clean_text(v or "", chat_messages.MAX_QUERY).strip()
                       for v in (asked.q, asked.sender, asked.chat))
    if not q and not sender and not asked.files:
        raise refuse(422, "no_words", "Type a word or the name of a person.")
    after, before = moment(asked.after), moment(asked.before)
    async with tenant_session() as db:
        channels = ((await readable(db, user, chat),) if chat
                    else await readable_channels(db, user.email or ""))
        found = await chat_messages.search(
            db, channels, q=q, sender=sender, after=after, before=before,
            before_id=asked.before_id or None, files=asked.files)
        if found is None:
            raise _no_message()
        with_file = await files.of_messages(db, channels, (m.id for m in found.messages))
    titles = {c.id: c.title for c in channels}
    return {
        "messages": [{**_row(m, with_file), "chat_id": m.channel_id, "chat_title": titles[m.channel_id]}
                     for m in found.messages],
        "read_back_to": found.read_back_to,
        "more": found.more,
    }


@router.post("/search", summary="Search the team chats that you read")
async def search_team_chats(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The newest messages that hold each word of ``q``. It changes nothing."""
    return await answered(_search(request, user))


@router.get("/{chat_id}/messages", summary="The messages of one team chat")
async def read_team_chat(
    chat_id: str,
    around: str | None = Query(None, max_length=_MAX_ID),
    before: str | None = Query(None, max_length=_MAX_ID),
    after: str | None = Query(None, max_length=_MAX_ID),
    at: str | None = Query(None, max_length=_MAX_ID),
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
                db, channel, around=around, before=before, after=after, at=moment(at),
                limit=limit)
            if page is None:
                raise _no_message()
            holes = await chat_messages.read_holes(
                db, channel, page, before=before, after=after)
            with_file = await files.of_messages(db, (channel,), (m.id for m in page.messages))
        return {
            "chat": {"id": channel.id, "title": channel.title, "kind": channel.kind},
            "messages": [_row(m, with_file) for m in page.messages],
            "has_older": page.has_older, "has_newer": page.has_newer,
            # Where messages may be missing (TC-8a). A closed hole is not here.
            "holes": [{"from": h.from_at, "to": h.to_at} for h in holes],
        }

    return await answered(work())


@router.get("/{chat_id}/insights", summary="What happened in one team chat")
async def read_team_chat_insights(
    chat_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The insights of the last 30 days, newest message first (§6.2)."""

    async def work() -> dict[str, Any]:
        async with tenant_session() as db:
            channel = await readable(db, user, chat_id)
            found = await insights.read(db, channel)
        return {
            "chat": {"id": channel.id, "title": channel.title, "kind": channel.kind},
            "insights": [{
                "id": i.id, "kind": i.kind, "label": i.label, "due_on": i.due_on,
                "sure": i.sure, "state": i.state, "message_id": i.message.id,
                "sent_at": i.message.sent_at, "sender": i.message.sender,
                "body": i.message.body,
            } for i in found],
        }

    return await answered(work())


def _item(i: insights.Insight, *, words: bool) -> dict[str, Any]:
    """One insight of a day. Only the chat tool (*words*) gets the person and
    the text of its message. The page shows the label, and no text."""
    row: dict[str, Any] = {
        "id": i.id, "kind": i.kind, "label": i.label, "sure": i.sure, "state": i.state,
        "due_on": i.due_on, "message_id": i.message.id, "sent_at": i.message.sent_at,
    }
    if words:
        row.update(sender=i.message.sender, body=i.message.body)
    return row


@router.get("/day", summary="The day of the team chats that you read")
async def read_team_chats_day(
    start: str | None = Query(None, max_length=_MAX_ID),
    end: str | None = Query(None, max_length=_MAX_ID),
    messages: bool = Query(False),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Each group that the caller reads, with its count, its people and its
    insights of the window, most messages first. With ``messages`` each one
    also holds its newest 100 messages, oldest first, and the count that it
    left out. An admin who is not named gets no group (D271)."""

    async def work() -> dict[str, Any]:
        since, until = moment(start), moment(end)
        if since is None or until is None or not since < until <= since + DAY_WINDOW:
            raise refuse(422, "bad_window", "Give start and end with their time zone, with "
                                            "48 hours between them at most.")
        async with tenant_session() as db:
            channels = await readable_channels(db, user.email or "")
            days = await chat_messages.read_day(db, channels, since, until, messages=messages)
            found = await insights.read_day(db, channels, since, until)
            with_file = await files.of_messages(
                db, channels, (m.id for d in days.values() for m in d.messages))
            live = set(await wa_link.linked_channels(db)) if channels else set()
        chats: list[dict[str, Any]] = []
        for c in channels:
            day = days[c.id]
            row: dict[str, Any] = {
                "id": c.id, "title": c.title, "kind": c.kind, "live": c.id in live,
                "message_count": day.count, "people": day.people, "newest_at": day.newest,
                "items": [_item(i, words=messages) for i in found.get(c.id, ())],
            }
            if messages:
                row["messages"] = [_row(m, with_file) for m in day.messages]
                row["left_out"] = max(day.count - len(day.messages), 0)
            chats.append(row)
        chats.sort(key=lambda r: (-r["message_count"], r["title"].casefold(), r["id"]))
        return {"start": since, "end": until, "chats": chats}

    return await answered(work())
