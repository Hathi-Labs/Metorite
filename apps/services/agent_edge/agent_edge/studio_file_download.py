"""The download door: one file of a backup of a Studio app (STU-MCP S3a-2).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "S3: the data".

``GET /files/studio``. The link of ``studio_export_data`` is the bearer, and
the answer is the file. A model cannot hold the bytes of a PDF, so the shell of
the agent gets them.

**The link carries no right.** It names one file of one backup
(``acb_auth.agent_download_link``). This door reads the connection again, as
``file_upload`` does, so a revoked connection opens nothing. Then the read goes
to the ONE bytes route of the gateway as a signed request of that connection.
Branch 0 checks the scope, and the route checks the flag, the owner of the app
and the backup. This door copies none of these checks.

**The order.** The flag, no query string, the tag and the end of the link, the
flag of the organization, the signing key, the slot, the connection and the
read. A link works again until its end, so a busy edge costs an agent no link.

**The body.** It goes through in chunks, so the edge never holds a whole file.
The slot and the connection to the gateway go back when the send ends, on every
path. A send that takes longer than :data:`SEND_TIMEOUT_S` is cut, and the
declared ``Content-Length`` then tells the client that the file is not whole.

**No link in a log.** A link is in the ``Authorization`` header only. A line of
this module holds the class of an error.
"""
from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from acb_auth import agent_download_link as links
from acb_auth import agent_oauth, agent_signing
from acb_common import get_logger
from acb_common.brand import branded
from fastapi import Request
from fastapi.responses import Response, StreamingResponse

from agent_edge import file_upload as door
from agent_edge import tools
from agent_edge.gateway_client import GatewayUnreachable, stream

_log = get_logger("agent_edge.studio_file_download")

#: The one path of the door. It holds no link, no id and no file name.
PATH = tools.STUDIO_FILE_DOOR_PATH

#: The most files that the edge sends at once, the most of ONE organization
#: and the most of ONE connection. The gateway streams 3 uploads of an org at
#: once (``routes/studio/files.STREAMS_PER_ORG``), for its members too. So one
#: stream always stays for the members.
SENDS_AT_ONCE = 8
SENDS_PER_ORG = 2
SENDS_PER_CONNECTION = 1
#: The time for one file. 10 MB in 120 s is 0.7 Mbit/s.
SEND_TIMEOUT_S = 120.0

TEXT_LINK_BAD = (
    "This file link does not work, so call studio_export_data with files again for a new one.")
TEXT_NO_QUERY = "The address takes no query, so send the link in the Authorization header."
TEXT_BUSY_SENDS = "Too many files go out now, so run the same command again in a few seconds."
TEXT_CONNECTION_OFF = (
    "This connection can no longer read the data of the app, so sign in again and call"
    " studio_export_data again.")
TEXT_GONE = (
    "The backup has no such file, or the backup has expired, so call studio_export_data to"
    " make a new backup.")
TEXT_LOST = branded(
    "Metorite no longer has the bytes of this file, and a new backup does not bring them back,"
    " so go on without this file and tell the member.")
TEXT_WITHHELD = branded(
    "The app made this PDF from its records and holds a sensitive field, so the file stays in"
    " Metorite, and you go on without it.")

#: The files that the edge sends now, in the form of ``file_upload._HELD``.
_HELD: dict[tuple[str, str], int] = {}


def slots_free() -> bool:
    """True when no download holds a slot. For tests."""
    return not _HELD


class _FileResponse(StreamingResponse):
    """A stream that gives back what *held* holds when the send ends in any
    way: the last chunk, a client that stops, the time limit or a cancel."""

    def __init__(self, held: contextlib.AsyncExitStack, content: Any,
                 ids: dict[str, Any], **kw: Any) -> None:
        super().__init__(content, **kw)
        self._held, self._ids = held, ids

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            async with asyncio.timeout(SEND_TIMEOUT_S):
                await super().__call__(scope, receive, send)
        except Exception as exc:  # the class only: a message can echo a value
            # The status is out. The server cuts the connection, because the
            # body is shorter than its declared length.
            _log.warning("agent_edge.studio_file_cut", error=type(exc).__name__, **self._ids)
        finally:
            await self._held.aclose()


def file_out(held: contextlib.AsyncExitStack, content: Any, length: int,
             media_type: str = "application/octet-stream", *, ids: dict[str, Any]) -> Response:
    """The answer of a download door: the *length* bytes of *content*, which no
    client opens as a page. *held* goes back when the send ends in any way, and
    :data:`SEND_TIMEOUT_S` limits the send. ``studio_app_download`` uses it too, so
    the log line of a cut send names the door and the app in *ids*."""
    return _FileResponse(
        held, content, ids, media_type=media_type,
        headers={**door.NO_STORE, "Content-Length": str(length),
                 "Content-Disposition": "attachment",
                 "X-Content-Type-Options": "nosniff"})


def _refusal(status: int) -> door._Refused:
    """The refusal for an answer of the gateway that is no file."""
    if status in (401, 403):
        return door._Refused(403, TEXT_CONNECTION_OFF)
    if status == 410:
        return door._Refused(410, TEXT_LOST)
    if status == 422:
        return door._Refused(422, TEXT_WITHHELD)
    if status in (404, 409):
        return door._Refused(404, TEXT_GONE)
    return door._busy()


async def _serve(request: Request) -> Response:
    if request.url.query:
        raise door._Refused(400, TEXT_NO_QUERY)
    what = links.read_link(door._bearer(request), agent_signing.usable_keys().values())
    if what is None:
        raise door._Refused(404, TEXT_LINK_BAD)
    if not agent_oauth.studio_handover_allowed(what.organization_id):
        raise door._Refused(403, tools.TEXT_EXPORT_OFF)
    key = agent_signing.signing_key()
    if key is None:
        raise door._busy()
    async with contextlib.AsyncExitStack() as stack:
        stack.enter_context(door._slot(
            what.organization_id, what.connection_id, held=_HELD,
            caps=(SENDS_AT_ONCE, SENDS_PER_ORG, SENDS_PER_CONNECTION), text=TEXT_BUSY_SENDS))
        caller = await door._caller(what.organization_id, what.connection_id,
                                    text=TEXT_CONNECTION_OFF)
        answer = await stack.enter_async_context(stream(
            key, caller.lookup, tools.STUDIO_BACKUP_FILE_ROUTE, path_params={
                "package_id": what.package_id, "backup_id": what.backup_id,
                "file_id": what.file_id}))
        length = answer.headers.get("content-length", "")
        if answer.status_code != 200:
            raise _refusal(answer.status_code)
        if not (length.isascii() and length.isdigit()):
            raise door._busy()
        # One type for each file, so no client opens a file of a member as a page.
        return file_out(stack.pop_all(), answer.aiter_raw(), int(length),
                        ids={"door": "studio_backup", "package_id": what.package_id})


async def download(request: Request) -> Response:
    """``GET /files/studio``."""
    if not agent_oauth.studio_handover_any():
        return door._answer({"detail": "Not Found"}, 404)
    try:
        return await _serve(request)
    except door._Refused as refused:
        return door._answer({"error": refused.text}, refused.status, refused.retry_after)
    except GatewayUnreachable:
        pass
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("agent_edge.studio_file_failed", error=type(exc).__name__)
    return door._answer({"error": tools.TEXT_BUSY}, 503, door.BUSY_RETRY_AFTER_S)


__all__ = ["PATH", "SENDS_AT_ONCE", "SENDS_PER_CONNECTION", "SENDS_PER_ORG", "SEND_TIMEOUT_S",
           "TEXT_BUSY_SENDS", "TEXT_CONNECTION_OFF", "TEXT_GONE", "TEXT_LINK_BAD",
           "TEXT_LOST", "TEXT_NO_QUERY", "TEXT_WITHHELD", "download", "file_out", "slots_free"]
