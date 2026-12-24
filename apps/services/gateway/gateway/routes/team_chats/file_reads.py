"""The files of a team chat, for its named readers (FILES-2, task 6748).

Spec: ``project-docs/specs/team_chats.md`` §7.15.6.

* ``GET /team-chats/{id}/files``: one page of the files of a group.
* ``GET /team-chats/{id}/files/{file_id}/content``: the bytes of one file.

Rules that must stay true:

* **Each request asks** ``readable``, the one rule of the messages. No right
  widens it. Nothing here keeps the answer of that check for a later request,
  and no answer gives a URL of the bucket. So a person who loses the group
  opens no file after that.
* **The session ends before the bucket is read.** A slow bucket then holds no
  connection of the database.
* **A request holds a place** from before its session until its last part went
  out. One file is 16 MB in memory, so :data:`PLACES` of them is the most. The
  answer goes in parts, because the server takes one large part at once and
  keeps it for a slow reader. After :data:`SEND_S` the answer ends.
* **A type that a browser can run never shows in the page.** ``files.type_of``
  names the types, and :data:`_SHOWN` picks the ones that may show.
* **No name of a person is in a query**, because a URL stands in the access log.
* **No log line holds a name, a person, a group or a key.**

Fence: ``tests/unit/test_team_chats_files_read_r8.py``.
"""

from __future__ import annotations

import asyncio
import weakref
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import get_logger, object_store
from fastapi import Depends, HTTPException, Query, Response
from gateway.db import tenant_session
from gateway.pdf_render import attachment_disposition
from gateway.routes.team_chats.core import answered, moment, readable, refuse, router
from gateway.team_channels import files

_log = get_logger("gateway.routes.team_chats.file_reads")

_MAX_ID = 64

# ── The places ──────────────────────────────────────────────────────────────

#: The files that go out at one time, for one member, for one org and in the
#: process. The gateway runs one worker, so the count of the process is the one
#: of the box.
PLACES_A_MEMBER = 2
PLACES_AN_ORG = 4
PLACES = 8
#: The most seconds that a request waits for its place.
PLACE_WAIT_S = 10.0
_STEP_S = 0.05

#: The most seconds of one answer. It is under the 180 seconds of the proxy.
SEND_S = 120.0
#: One part of an answer.
_PART = 256 * 1024

#: The org and the member of each file that goes out now.
_out: list[tuple[str, str]] = []


class _Place:
    """One place. It goes back once, by the first of :meth:`free` and the end of
    the object."""

    def __init__(self, who: tuple[str, str]) -> None:
        _out.append(who)
        self.free = weakref.finalize(self, _out.remove, who)


def _full(who: tuple[str, str]) -> bool:
    return (len(_out) >= PLACES or _out.count(who) >= PLACES_A_MEMBER
            or sum(org == who[0] for org, _ in _out) >= PLACES_AN_ORG)


async def _place(org: str, member: str) -> _Place:
    who = (org, member)
    loop = asyncio.get_running_loop()
    end = loop.time() + PLACE_WAIT_S
    while _full(who):
        if loop.time() >= end:
            raise refuse(503, "busy", "Many files open right now. Try again in a moment.")
        await asyncio.sleep(_STEP_S)
    return _Place(who)


class _FileResponse(Response):
    """The bytes of one file, in parts. The server takes the next part when the
    reader took the one before, or stopped. So the place goes back when only one
    part can still wait."""

    place: _Place

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            async with asyncio.timeout(SEND_S):
                await send({"type": "http.response.start", "status": self.status_code,
                            "headers": self.raw_headers})
                for at in range(0, len(self.body), _PART):
                    await send({"type": "http.response.body", "more_body": True,
                                "body": self.body[at:at + _PART]})
                await send({"type": "http.response.body", "body": b"", "more_body": False})
        except TimeoutError:
            # The answer is not complete, so the server closes the connection.
            _log.info("team_chats.file_send_slow")
        finally:
            self.place.free()


# ── What a browser may show ─────────────────────────────────────────────────

_PDF = "application/pdf"
_SHOWN = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp", _PDF})
#: The end of the name of a file that came with no name.
_ENDS = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp",
    "image/heic": ".heic", "image/avif": ".avif", _PDF: ".pdf", "application/zip": ".zip",
    "video/mp4": ".mp4", "video/3gpp": ".3gp", "video/webm": ".webm", "audio/mp4": ".m4a",
    "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/flac": ".flac", "audio/amr": ".amr",
    "audio/aac": ".aac", "audio/mpeg": ".mp3", "text/plain": ".txt", "text/csv": ".csv",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
}


def headers_of(mime: str, name: str | None) -> dict[str, str]:
    """The headers of the bytes. The viewer of a browser does not run in a
    sandbox, so a PDF has no Content-Security-Policy."""
    shown = mime in _SHOWN or mime.startswith(("audio/", "video/"))
    headers = {
        "Content-Disposition": attachment_disposition(
            name or f"file{_ENDS.get(mime, '')}", inline=shown),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    if mime != _PDF:
        headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return headers


# ── The routes ──────────────────────────────────────────────────────────────

def _no_file() -> HTTPException:
    return refuse(404, "no_file", "This file is not here any more.")


def _listed(f: files.ListedFile) -> dict[str, Any]:
    return {"id": f.facts.id, "message_id": f.message_id, "sent_at": f.sent_at,
            "sender": f.sender, "state": f.facts.state, "kind": f.facts.kind,
            "mime": f.facts.mime, "name": f.name, "size": f.facts.size}


@router.get("/{chat_id}/files", summary="The files of one team chat")
async def list_team_chat_files(
    chat_id: str,
    kind: Literal["image", "video", "audio", "document"] | None = Query(None),
    after: str | None = Query(None, max_length=_MAX_ID),
    before: str | None = Query(None, max_length=_MAX_ID),
    before_id: str | None = Query(None, max_length=_MAX_ID),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One page, the file of the newest message first."""

    async def work() -> dict[str, Any]:
        async with tenant_session() as db:
            channel = await readable(db, user, chat_id)
            page = await files.list_page(
                db, channel, kind=kind, after=moment(after), before=moment(before),
                before_id=before_id or None)
        if page is None:
            raise _no_file()
        found, more = page
        return {"files": [_listed(f) for f in found], "more": more}

    return await answered(work())


async def _bytes(org: str, found: files.OpenedFile) -> bytes:
    if found.content is not None:
        return found.content
    try:
        return await object_store.get_bytes(
            found.object_key or "", organization_id=org, max_bytes=files.MAX_BYTES)
    except object_store.ObjectNotFound:
        # A person deleted the message a moment ago, and the sweep came by.
        failed = _no_file()
    except object_store.ObjectStoreError as exc:
        _log.warning("team_chats.file_read_failed", organization_id=org,
                     error=type(exc).__name__)
        failed = refuse(503, "store_failed", "This did not work. Try again in a minute.")
    raise failed  # outside the except, so no traceback prints the key


async def _open(user: UserContext, chat_id: str, file_id: str) -> Response:
    org = str(user.organization_id)
    place = await _place(org, (user.email or "").lower())
    try:
        async with tenant_session() as db:
            channel = await readable(db, user, chat_id)
            found = await files.open_file(db, channel, file_id)
        if found is None:
            raise _no_file()
        if found.facts.state != "stored":
            raise refuse(409, "no_bytes", "This file was not kept. Look for it in WhatsApp.",
                         state=found.facts.state)
        mime = found.facts.mime or files.OCTETS
        answer = _FileResponse(await _bytes(org, found), headers=headers_of(mime, found.name))
        # Not `media_type`: Starlette adds a charset to a text type.
        answer.headers["Content-Type"] = mime
        answer.place = place
        return answer
    except BaseException:
        place.free()
        raise


@router.get("/{chat_id}/files/{file_id}/content", summary="The bytes of one file")
async def open_team_chat_file(
    chat_id: str, file_id: str, user: UserContext = Depends(get_current_user),
) -> Response:
    """The bytes, with the type that they have. A file that a browser could run
    is a download."""
    return await answered(_open(user, chat_id, file_id))
