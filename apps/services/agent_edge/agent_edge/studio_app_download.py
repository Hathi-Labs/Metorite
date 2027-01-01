"""The download door of a whole Studio app: the zip of a ``studio_pull`` link
(STU-CAP-2 slice B2, task 7360).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "STU-CAP-2: a large app over the
MCP", "B2, the pull".

``GET /files/studio-app``. The link of ``studio_pull`` with ``as_zip`` is the
bearer, and the answer is the zip. A model would have to read each byte of a
large app two times, so the shell of the agent gets it.

**The link carries no right.** It names one draft at one ``tree_sha``
(``acb_auth.studio_download_link``). This door reads the connection again as it is
now (``file_upload._caller``). Then the ONE read of a draft goes to the gateway as
a signed request of that connection. Branch 0 checks the scope and the seat, and
the route checks the Studio flags and the owner. This door copies none of these
checks.

**The order.** The flag, no query string, the tag and the end of the link, the
flags of the organization, the signing key, the slot, the connection, the read,
the ``tree_sha`` and the zip. A link works again until its end, so a busy edge
costs an agent no link.

**A draft that moved** is a 409 with no bytes. So the ``tree_sha`` of the tool
answer is always the ``base`` of the files on the disk of the agent.

**The bytes stay in memory**, so the edge holds :data:`SENDS_AT_ONCE` apps at once,
:data:`SENDS_PER_ORG` of one organization and :data:`SENDS_PER_CONNECTION` of one
connection. ``gateway_client`` reads a large answer in a thread, and the zip is
made in one. ``studio_file_download.file_out`` sends it, with its time limit, and
it gives the slot back on every path.

**No link and no file text in a log.** A line of this module holds ids, a byte count
or the class of an error. Fences:
``tests/unit/test_mcp_edge_studio_app_download.py`` and
``tests/unit/test_studio_app_download_r8.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator

from acb_auth import agent_oauth, agent_signing
from acb_auth import studio_download_link as links
from acb_common import get_logger
from fastapi import Request
from fastapi.responses import Response

from agent_edge import file_upload as door
from agent_edge import studio_file_download, tools

_log = get_logger("agent_edge.studio_app_download")

#: The one path of the door. It holds no link and no id. A POST there is
#: ``studio_app_upload``.
PATH = tools.STUDIO_APP_DOOR_PATH

#: The most apps that the edge sends at once, the most of ONE organization and
#: the most of ONE connection.
SENDS_AT_ONCE = 2
SENDS_PER_ORG = 1
SENDS_PER_CONNECTION = 1
_CHUNK = 64 * 1024

TEXT_LINK_BAD = (
    "This download link does not work, so call studio_pull with as_zip again for a new one.")
TEXT_NO_QUERY = "The address takes no query, so run the command as studio_pull gave it."
TEXT_OFF = "The download of an app as a zip is turned off for this organization."
TEXT_BUSY_SENDS = "Too many apps go out now, so run the same command again in a few seconds."
TEXT_CONNECTION_OFF = (
    "This connection can no longer read a Studio app, so sign in again and call studio_pull"
    " again.")
TEXT_MOVED = (
    "The draft changed after studio_pull gave this link, so nothing was sent. Call studio_pull"
    " with as_zip again.")

#: The apps that the edge sends now (``file_upload._slot``).
_HELD: dict[tuple[str, str], int] = {}


def slots_free() -> bool:
    """True when no download holds a slot. For tests."""
    return not _HELD


async def _chunks(data: bytes) -> AsyncIterator[bytes]:
    for at in range(0, len(data), _CHUNK):
        yield data[at:at + _CHUNK]


async def _serve(request: Request) -> Response:
    if request.url.query:
        raise door._Refused(400, TEXT_NO_QUERY)
    what = links.read_link(door._bearer(request), agent_signing.usable_keys().values())
    if what is None:
        raise door._Refused(404, TEXT_LINK_BAD)
    if not agent_oauth.studio_large_push_allowed(what.organization_id):
        raise door._Refused(403, TEXT_OFF)
    key = agent_signing.signing_key()
    if key is None:
        raise door._busy()
    async with contextlib.AsyncExitStack() as stack:
        stack.enter_context(door._slot(
            what.organization_id, what.connection_id, held=_HELD,
            caps=(SENDS_AT_ONCE, SENDS_PER_ORG, SENDS_PER_CONNECTION), text=TEXT_BUSY_SENDS))
        caller = await door._caller(what.organization_id, what.connection_id,
                                    text=TEXT_CONNECTION_OFF)
        body = await tools.read_studio_tree(
            tools.Context(caller=caller, key=key, session=None), what.package_id)
        if tools.tree_sha_of(body) != what.tree_sha:
            raise door._Refused(409, TEXT_MOVED)
        made = await asyncio.to_thread(tools.studio_tree_zip, body)
        _log.info("agent_edge.studio_app_sent", package_id=what.package_id,
                  bytes=len(made.data), connection_id=what.connection_id)
        return studio_file_download.file_out(
            stack.pop_all(), _chunks(made.data), len(made.data), "application/zip",
            ids={"door": "studio_app", "package_id": what.package_id})
    raise door._busy()  # pragma: no cover - the block returns or raises


#: The status of a refusal of the read, by its text. Any other text is a 400.
_STATUS_OF = {tools.TEXT_BUSY: 503, tools.TEXT_STUDIO_NOT_FOUND: 404, tools.TEXT_FORBIDDEN: 403}


async def download(request: Request) -> Response:
    """``GET /files/studio-app``."""
    if not agent_oauth.studio_large_push_any():
        return door._answer({"detail": "Not Found"}, 404)
    try:
        return await _serve(request)
    except door._Refused as refused:
        return door._answer({"error": refused.text}, refused.status, refused.retry_after)
    except tools.ToolError as exc:
        return door._answer({"error": exc.text}, _STATUS_OF.get(exc.text, 400), exc.retry_after)
    except tools.GatewayUnauthorized:
        return door._answer({"error": TEXT_CONNECTION_OFF}, 403)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("agent_edge.studio_app_send_failed", error=type(exc).__name__)
    return door._answer({"error": tools.TEXT_BUSY}, 503, door.BUSY_RETRY_AFTER_S)


__all__ = [
    "PATH",
    "SENDS_AT_ONCE",
    "SENDS_PER_CONNECTION",
    "SENDS_PER_ORG",
    "TEXT_BUSY_SENDS",
    "TEXT_CONNECTION_OFF",
    "TEXT_LINK_BAD",
    "TEXT_MOVED",
    "TEXT_NO_QUERY",
    "TEXT_OFF",
    "download",
    "slots_free",
]
