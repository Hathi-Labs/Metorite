"""The door of one file of a WhatsApp export (FILES-6a, task 6839).

Spec: ``project-docs/specs/team_chats.md`` §7.15.9.

``POST /team-chats/{id}/files/{message_id}`` takes a multipart body with the
``name`` and the ``file``. The answer of an import (``imports.py``) says which
messages want one. The page then sends one request for each file.

Rules that must stay true:

* **Three checks**: the right of an import, the flag of the files, and
  ``readable``. An admin who does not read the group brings nothing.
* **The message chooses, and never the caller.** ``files.export_target``
  gives the one name that the message still wants. Each other message gives the one
  404 ``no_file``, and so does another name.
* **The message is checked before the body is read**, and once more under the
  lock of the group, before the row.
* **It writes a row for a stored file only.** So the same export can bring each
  other file later.
* **A place** holds one file for each org and :data:`PLACES` in the process,
  because a file is about 48 MB in memory while its form is read.
* **No log line holds a name of a file, a sender or a key.** The audit line alone
  names the admin, the group and the message.

Fence: ``tests/unit/test_team_chats_files_export_r8.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger, object_store
from fastapi import Depends, HTTPException, Request
from gateway.db import tenant_session
from gateway.jobs import daily_cap
from gateway.routes.admin._common import record_admin_change
from gateway.routes.team_chats import group_files
from gateway.routes.team_chats.core import (
    MANAGE,
    answered,
    readable,
    refuse,
    router,
    write_session,
)
from gateway.routes.team_chats.upload import UploadForm, read_form
from gateway.team_channels import files, ingest
from gateway.team_channels.flags import team_chats_files_allowed
from gateway.team_channels.store import TeamChannelError, clean_text

_log = get_logger("gateway.routes.team_chats.export_files")

#: The files of one org in one UTC day, apart from the ones of the live number.
FILES_A_DAY = 1000
CAP = "team_chats.export_files"

#: The files that come in at one time in the process. Each org has one place.
PLACES = 2
#: The most seconds that a request waits for its place.
PLACE_WAIT_S = 10.0
_STEP_S = 0.05
#: The most seconds for the body of one file. It is under the 180 seconds of
#: the proxy, and it ends a body that stops in the middle.
BODY_S = 120.0

#: The orgs with a file that comes in now.
_in: set[str] = set()


@asynccontextmanager
async def _place(org: str) -> AsyncIterator[None]:
    loop = asyncio.get_running_loop()
    end = loop.time() + PLACE_WAIT_S
    while org in _in or len(_in) >= PLACES:
        if loop.time() >= end:
            raise refuse(503, "busy", "Another file comes in right now. Try again in a moment.")
        await asyncio.sleep(_STEP_S)
    _in.add(org)
    try:
        yield
    finally:
        _in.discard(org)


def _no_file() -> HTTPException:
    return refuse(404, "no_file", "No message of this group waits for this file.")


def _too_large() -> HTTPException:
    return refuse(413, "too_large", "This file is over 16 MB, so it is not kept here.")


def _failed() -> HTTPException:
    return refuse(503, "store_failed", "This did not work. Try again in a minute.")


async def _target(db: Any, user: UserContext, chat_id: str, message_id: str,
                  ) -> tuple[str, str, str] | None:
    """The group, the message and the name of the file that it wants from this
    caller, or None. Both ids are the ones of the rows."""
    if not team_chats_files_allowed(user.organization_id):
        return None
    channel = await readable(db, user, chat_id)
    found = await files.export_target(db, channel, message_id)
    return None if found is None else (channel.id, *found)


async def _form(request: Request) -> UploadForm:
    try:
        async with asyncio.timeout(BODY_S):
            return await read_form(request, max_file=files.MAX_BYTES, over=_too_large)
    except TimeoutError:
        pass
    raise refuse(400, "bad_form", "The upload did not arrive. Try again.")


async def _reserve(org: str) -> None:
    try:
        free = await daily_cap.reserve(CAP, org, daily_cap.utc_date(), FILES_A_DAY)
    except Exception as exc:  # no count, no file
        _log.warning("team_chats.files_cap_unavailable", error=type(exc).__name__)
        free = None
    if free is None:
        raise _failed()
    if not free:
        raise refuse(429, "daily_cap", "Your company added many files today. "
                                       "Bring the same file again tomorrow.")


async def _take(user: UserContext, chat_id: str, message_id: str,
                request: Request) -> dict[str, Any]:
    org = str(user.organization_id)
    async with tenant_session() as db:
        target = await _target(db, user, chat_id, message_id)
    if target is None:
        raise _no_file()
    chat, message, name = target  # and never the two ids of the request again
    form = await _form(request)
    if clean_text(form.one("name") or "", ingest.MAX_MEDIA_NAME) != name:
        raise _no_file()
    data = form.file
    cap = (files.ORG_BYTES_STORE if object_store.enabled() else files.EXPORT_BYTES_POSTGRES)
    async with tenant_session() as db:
        used = await files.used_bytes(db)
    if used + len(data) > cap:
        raise refuse(409, "org_full", "There is no more room for the files of your company.")
    await _reserve(org)
    new = await asyncio.to_thread(files.facts, data, name)

    async def record(key: str | None, content: bytes | None) -> bool:
        """The lock of the group, each check once more, and the row."""
        async with write_session(turn=False) as db:
            try:
                await ingest.lock_open(db, chat)
                if await _target(db, user, chat, message) != target:
                    return False
            except TeamChannelError as exc:
                if exc.code != "no_channel":
                    raise
                return False  # an admin removed the group
            except HTTPException:
                return False  # this person lost the group
            return await files.put(db, chat, message, "stored", name=name, new=new,
                                   object_key=key, content=content)

    failed = None
    try:
        kept = await group_files.keep(org, data, new, record)
    except object_store.ObjectStoreError as exc:
        failed = type(exc).__name__
    if failed is not None:  # outside the except, so no traceback prints the key
        _log.warning("team_chats.files_put_failed", error=failed)
        raise _failed()
    if not kept:
        raise _no_file()
    # Who brought the bytes. The page shows them under the name of the sender.
    record_admin_change(user.email, "org.team_chat_file_added", f"team_chat:{chat}",
                        message=message, bytes=new.size)
    _log.info("team_chats.export_file_stored", organization_id=org, bytes=new.size)
    return {"stored": True}


@router.post("/{chat_id}/files/{message_id}", status_code=201, dependencies=[MANAGE],
             summary="Add one file of an export to its message")
async def add_team_chat_file(
    chat_id: str, message_id: str, request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async def work() -> dict[str, Any]:
        async with _place(str(user.organization_id)):
            return await _take(user, chat_id, message_id, request)

    return await answered(work())
