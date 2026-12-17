"""A change of a group, and its remove (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §3, §4 and §7.2.

* ``PATCH /team-chats/{id}``: the title and the period, or the readers.
* ``DELETE /team-chats/{id}``: remove the group and its history.

An admin changes a group that they do not read. An admin who names
themselves as a reader leaves the audit row that says so.

**The readers.** A change names who comes and who goes, and never the whole
list. A page that is out of date would give a removed person the read again.
A person who goes loses the read at once (§4). So this part takes no lock on
the group, and an import of the group does not hold it up. The title and the
period do wait for an import, so one request cannot hold both parts.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Request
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
from gateway.routes.team_chats.upload import read_json
from gateway.team_channels import store
from pydantic import BaseModel, ConfigDict, StrictInt, ValidationError

#: The largest body of a change. 500 readers are about 64 KB.
MAX_CHANGE_BYTES = 128 * 1024


class ChatChange(BaseModel):
    """The body of a PATCH. A key that is absent changes nothing. ``keep_days``
    null means "until I remove the group". An unknown key is a 422, and the
    old ``readers`` is one."""

    model_config = ConfigDict(extra="forbid")

    title: str = ""
    keep_days: StrictInt | None = None
    add_readers: list[str] = []
    remove_readers: list[str] = []


_READERS = frozenset({"add_readers", "remove_readers"})


def _bad_change(message: str) -> HTTPException:
    return refuse(422, "bad_change", message)


async def _change_of(request: Request) -> ChatChange:
    """The body, read after the flag and the right."""
    body = await read_json(request, MAX_CHANGE_BYTES)
    try:
        change = ChatChange.model_validate(body)
    except ValidationError:
        change = ChatChange()
    named = change.model_fields_set
    if not named:
        raise _bad_change(
            "A change holds a title, keep_days, add_readers or remove_readers.")
    if named & _READERS and named - _READERS:
        raise _bad_change("Change the people in a request of their own.")
    both = {e.strip().lower() for e in change.add_readers}
    both &= {e.strip().lower() for e in change.remove_readers}
    if both or (named <= _READERS and not change.add_readers + change.remove_readers):
        raise _bad_change("Name each person once, to add or to remove.")
    return change


async def _change_group(db: Any, chat_id: str, change: ChatChange) -> dict[str, Any]:
    """The title and the period. Gives what the audit row says."""
    noted: dict[str, Any] = {}
    # Each write gives None for a group that went away since the first read.
    done: list[Any] = []
    if "title" in change.model_fields_set:
        await title_free(db, change.title, but=chat_id)
        done.append(await store.rename_channel(db, chat_id, change.title))
        # The audit line reaches the log, so it does not hold the title.
        noted["title_changed"] = True
    if "keep_days" in change.model_fields_set:
        done.append(await store.set_keep_days(db, chat_id, change.keep_days))
        noted["keep_days"] = change.keep_days
    if None in done:
        raise no_chat()
    return noted


async def _change_readers(
    db: Any, chat_id: str, change: ChatChange, by: str,
) -> dict[str, Any]:
    """Who goes and who comes, in one transaction and with no lock on the
    group. Gives what the audit row says."""
    gone: tuple[str, ...] = ()
    new: tuple[str, ...] = ()
    if change.remove_readers:
        gone = await store.remove_readers(db, chat_id, change.remove_readers)
    if change.add_readers:
        new = await store.add_readers(db, chat_id, change.add_readers, added_by=by)
    return {"readers_added": list(new), "readers_removed": list(gone)}


async def _change(chat_id: str, request: Request, user: UserContext) -> dict[str, Any]:
    by = user.email or ""
    change = await _change_of(request)
    async with write_session(turn="title" in change.model_fields_set) as db:
        found = await store.resolve_channel(db, chat_id)
        if found is None or found.state != "active":
            raise no_chat()
        if change.model_fields_set & _READERS:
            noted = await _change_readers(db, found.id, change, by)
        else:
            noted = await _change_group(db, found.id, change)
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
