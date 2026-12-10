"""A change of a group, and its remove (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §3 and §7.2.

* ``PATCH /team-chats/{id}``: the title, the whole reader list, the period.
* ``DELETE /team-chats/{id}``: remove the group and its history.

An admin changes a group that they do not read. An admin who names
themselves as a reader leaves the audit row that says so.
"""

from __future__ import annotations

import json
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, Request
from gateway.routes.admin._common import record_admin_change
from gateway.routes.team_chats.core import (
    MANAGE,
    answered,
    chat_row,
    no_chat,
    refuse,
    router,
    title_free,
    write_session,
)
from gateway.routes.team_chats.upload import read_capped
from gateway.team_channels import store
from pydantic import BaseModel, ConfigDict, StrictInt, ValidationError

#: The largest body of a change. 500 readers are about 64 KB.
MAX_CHANGE_BYTES = 128 * 1024


class ChatChange(BaseModel):
    """The body of a PATCH. A key that is absent changes nothing. ``keep_days``
    null means "until I remove the group". An unknown key is a 422."""

    model_config = ConfigDict(extra="forbid")

    title: str = ""
    readers: list[str] = []
    keep_days: StrictInt | None = None


async def _change_of(request: Request) -> ChatChange:
    """The body, read after the flag and the right."""
    raw = await read_capped(request, MAX_CHANGE_BYTES)
    try:
        change = ChatChange.model_validate(json.loads(bytes(raw)))
    except (ValueError, ValidationError, RecursionError):
        change = ChatChange()
    if not change.model_fields_set:
        raise refuse(422, "bad_change", "A change holds a title, readers or keep_days.")
    return change


async def _change(chat_id: str, request: Request, user: UserContext) -> dict[str, Any]:
    by = user.email or ""
    change = await _change_of(request)
    named = change.model_fields_set
    noted: dict[str, Any] = {}
    async with write_session(turn="title" in named) as db:
        found = await store.resolve_channel(db, chat_id)
        if found is None or found.state != "active":
            raise no_chat()
        # Each write gives None for a group that went away since that read.
        done: list[Any] = []
        if "title" in named:
            await title_free(db, change.title, but=found.id)
            done.append(await store.rename_channel(db, found.id, change.title))
            # The audit line reaches the log, so it does not hold the title.
            noted["title_changed"] = True
        if "keep_days" in named:
            done.append(await store.set_keep_days(db, found.id, change.keep_days))
            noted["keep_days"] = change.keep_days
        if "readers" in named:
            people = await store.set_readers(db, found.id, change.readers, changed_by=by)
            done.append(people)
            if people is not None:
                noted.update(readers_added=list(people.added),
                             readers_removed=list(people.removed))
        if None in done:
            raise no_chat()
        chat = await chat_row(db, user, found.id)
    record_admin_change(by, "org.team_chat_changed", f"team_chat:{found.id}", **noted)
    return {"chat": chat}


async def _remove(chat_id: str, user: UserContext) -> dict[str, Any]:
    async with write_session(turn=False) as db:
        gone = await store.archive_channel(db, chat_id)
        if gone is None:
            raise no_chat()
    record_admin_change(
        user.email, "org.team_chat_removed", f"team_chat:{gone.channel_id}",
        messages=gone.messages, imports=gone.imports, readers=gone.readers)
    return {"status": "removed", "id": gone.channel_id}


@router.patch("/{chat_id}", dependencies=[MANAGE], summary="Change a team chat")
async def change_team_chat(
    chat_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await answered(_change(chat_id, request, user))


@router.delete("/{chat_id}", dependencies=[MANAGE], summary="Remove a team chat")
async def remove_team_chat(
    chat_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await answered(_remove(chat_id, user))
