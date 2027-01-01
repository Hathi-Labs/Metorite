"""The upload door of a whole Studio app: the zip of a ``studio_push`` or a
``studio_check`` link (STU-CAP-2 slice B1, task 7360).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "STU-CAP-2: a large app over the
MCP".

``POST /files/studio-app``. The link is the bearer, and the body is the zip. One
call of the MCP holds at most 1 MiB, and a model must type each byte of it. So
the tool gives one link, and the shell of the agent sends the zip.

**The link carries no right.** It names what one call of the tool asked for
(``acb_auth.studio_upload_link``). The door reads the connection again as it is
now (``file_upload._caller``). Then the files go to the ONE save or check of the
gateway as one signed write (``tools.studio_zip_sent``). Branch 0 checks the
scope and the seat of the member. The route checks the owner, the code right
and the limits. This door copies none of these checks.

**The order.** The flag, no query string, the tag and the end of the link, the
flags of the organization, the writes switch, the signing key, the declared
length, the slot, the spend of the link, the size, the connection, the read of
the body, the SHA-256, the zip, the read of the stored draft, the slot of the
key and the one save. Each check
before the spend leaves the link alive. A refusal of the zip comes before the
claim, so it never takes a key.

**One zip reader.** ``acb_common.app_release.read_zip`` reads the zip, in a
thread. It holds the size, the count and the paths, and a zip bomb stops at the
cap. A plain folder entry is no file, so the door skips it. Each reason code has
one sentence of :data:`ZIP_TEXTS`.

**The bytes stay in memory**, so the edge holds :data:`UPLOADS_AT_ONCE` zips at
once, :data:`UPLOADS_PER_ORG` of one organization and
:data:`UPLOADS_PER_CONNECTION` of one connection. These slots are not the slots
of ``POST /files/upload``.

**No link and no file text in a log.** A line of this module holds the class of
an error. Fences: ``tests/unit/test_mcp_edge_studio_app_upload.py`` and
``tests/unit/test_studio_app_upload_r8.py``.
"""
from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Mapping
from typing import Any

from acb_auth import agent_oauth, agent_signing
from acb_auth import studio_upload_link as links
from acb_common import get_logger
from acb_common.app_release import (
    MAX_ENTRIES,
    MAX_UNPACKED_BYTES,
    MAX_ZIP_BYTES,
    ReleaseRefused,
    read_zip,
)
from acb_common.studio_limits import MIB
from fastapi import Request
from fastapi.responses import Response

from agent_edge import file_upload as door
from agent_edge import tools

_log = get_logger("agent_edge.studio_app_upload")

#: The one path of the door. It holds no link and no id.
PATH = tools.STUDIO_APP_DOOR_PATH

#: The most zips that the edge holds at once, the most of ONE organization and
#: the most of ONE connection.
UPLOADS_AT_ONCE = 2
UPLOADS_PER_ORG = 1
UPLOADS_PER_CONNECTION = 1

_AGAIN = "so call the tool again for a new one."
TEXT_LINK_BAD = f"This upload link does not work, {_AGAIN}"
TEXT_NO_QUERY = "The address takes no query, so run the command as the tool gave it."
TEXT_OFF = "The upload of an app as a zip is turned off for this organization."
TEXT_BUSY_ZIPS = "Too many apps arrive now, so run the same command again in a few seconds."
TEXT_ZIP_SIZE = (
    "The zip does not have the size that size_bytes named, so call the tool again with the"
    " right size.")
TEXT_ZIP_SHA256 = (
    "The zip is not the one that sha256 named, so call the tool again with the SHA-256 of"
    " this zip.")
TEXT_CONNECTION_OFF = (
    "This connection can no longer save a Studio app, so sign in again and call the tool"
    " again.")
TEXT_NO_APP = (
    "The zip has no app.json at its root, so nothing was saved. The common cause is a parent"
    " folder in the zip. Make the zip inside the folder that holds app.json.")
_NOT_SAVED = " Nothing was saved."

#: The reason codes that are about one entry, so the sentence names its path.
_ONE_FILE = frozenset({
    "zip_path_unsafe", "zip_link", "zip_special_file", "zip_nested_archive",
    "zip_duplicate_name", "zip_encrypted", "zip_method", "zip_header_mismatch", "zip_not_text",
    "zip_flag_unknown", "zip_name_ambiguous"})

#: One sentence for each reason code of ``read_zip``.
ZIP_TEXTS: Mapping[str, str] = {
    "zip_too_large": f"The zip is larger than {MAX_ZIP_BYTES // MIB} MiB.",
    "zip_invalid": "The file is not a zip that the server can read.",
    "zip_too_many_entries": f"The zip holds more than {MAX_ENTRIES:,} entries.",
    "zip_unpacked_too_large": f"The files hold more than {MAX_UNPACKED_BYTES // MIB} MiB.",
    "zip_path_unsafe": (
        "A path in the zip is not allowed. A path takes only letters, digits, dots, dashes and"
        " underscores, with / between folders. No part starts with a dot. Compress-Archive of"
        " PowerShell 5.1 writes \\ in a path, so use the command that studio_push gives."),
    "zip_link": "The zip holds a link. Put only files in it.",
    "zip_special_file": "The zip holds an entry that is no plain file. Put only files in it.",
    "zip_nested_archive": "The zip holds another archive. Leave it out.",
    "zip_duplicate_name": "Two paths in the zip are equal, or differ only in case.",
    "zip_encrypted": "The zip has a password. Make it again with no password.",
    "zip_method": "The zip uses a compression that the server does not read. Use deflate.",
    "zip_header_mismatch": "The zip does not agree with its own directory. Make it again.",
    "zip_not_text": "A file in the zip is not UTF-8 text. Put only the text files of the app in it.",
    "zip_layout": "The zip has bytes outside its files, or a comment. Make it again.",
    "zip_zip64": "The zip uses ZIP64, and an app does not need it. Make it again without it.",
    "zip_flag_unknown": "The zip sets an option that the server does not read. Make it again.",
    "zip_name_ambiguous": "A file in the zip has two names. Make the zip again.",
}

_WORDS = door.Words(
    link_bad=TEXT_LINK_BAD, size=TEXT_ZIP_SIZE, cap=MAX_ZIP_BYTES,
    too_large=ZIP_TEXTS["zip_too_large"],
    no_length="The upload must say its size in Content-Length, so run the command as the tool gave it.",
    slow="The zip took too long to arrive, so call the tool again.")

#: The zips that the edge holds now (``file_upload._slot``).
_HELD: dict[tuple[str, str], int] = {}


def slots_free() -> bool:
    """True when no upload holds a slot. For tests."""
    return not _HELD


def _refusal(exc: ReleaseRefused) -> str:
    """The sentence of *exc*. For a code of :data:`_ONE_FILE`, it names the
    entry, only when the path has the shape of a file of an app."""
    text = ZIP_TEXTS.get(exc.code, ZIP_TEXTS["zip_invalid"])
    named = tools.studio_path(exc.entry) if exc.code in _ONE_FILE else None
    return text + (f" The file: {named}" + "." if named else "") + _NOT_SAVED


def files_of(data: bytes, sha256: str) -> dict[str, str]:
    """The files of the zip *data*, path to text, or raise. Pure, and slow for a
    large zip, so the door runs it in a thread."""
    if hashlib.sha256(data).hexdigest() != sha256:
        raise door._Refused(400, TEXT_ZIP_SHA256)
    try:
        files = read_zip(data, skip_folders=True)
    except ReleaseRefused as exc:
        raise door._Refused(400, _refusal(exc)) from None
    if "app.json" not in files:
        raise door._Refused(400, TEXT_NO_APP)
    return {path: body.decode("utf-8") for path, body in files.items()}


async def _serve(request: Request) -> dict[str, Any]:
    if request.url.query:
        raise door._Refused(400, TEXT_NO_QUERY)
    link, whose = door._link_of(request, words=_WORDS, read=links.read_link)
    organization_id = whose.organization_id
    if not agent_oauth.studio_large_push_allowed(organization_id):
        raise door._Refused(403, TEXT_OFF)
    if not agent_oauth.writes_enabled():
        raise door._Refused(403, tools.TEXT_WRITES_OFF)
    key = agent_signing.signing_key()
    if key is None:
        raise door._busy()
    declared = door._declared(request, _WORDS)
    with door._slot(organization_id, whose.connection_id, held=_HELD,
                    caps=(UPLOADS_AT_ONCE, UPLOADS_PER_ORG, UPLOADS_PER_CONNECTION),
                    text=TEXT_BUSY_ZIPS):
        ticket = await links.take(organization_id, link)
        if ticket is None:
            raise door._Refused(404, TEXT_LINK_BAD)
        if declared != ticket.size_bytes:
            raise door._Refused(400, TEXT_ZIP_SIZE)
        caller = await door._caller(organization_id, ticket.connection_id,
                                    text=TEXT_CONNECTION_OFF)
        files = await asyncio.to_thread(
            files_of, await door._read(request, ticket.size_bytes, _WORDS), ticket.sha256)
        return await tools.studio_zip_sent(
            tools.Context(caller=caller, key=key, session=ticket.session), ticket, files)


async def upload(request: Request) -> Response:
    """``POST /files/studio-app``."""
    if not agent_oauth.studio_large_push_any():
        return door._answer({"detail": "Not Found"}, 404)
    try:
        return door._answer(await _serve(request))
    except door._Refused as refused:
        return door._answer({"error": refused.text}, refused.status, refused.retry_after)
    except tools.ToolError as exc:
        status = 503 if exc.text == tools.TEXT_BUSY else 400
        return door._answer({"error": exc.text}, status, exc.retry_after)
    except tools.GatewayUnauthorized:
        return door._answer({"error": TEXT_CONNECTION_OFF}, 403)
    except links.StoreUnavailable:
        pass
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("agent_edge.studio_zip_failed", error=type(exc).__name__)
    return door._answer({"error": tools.TEXT_BUSY}, 503, door.BUSY_RETRY_AFTER_S)


__all__ = [
    "PATH",
    "TEXT_BUSY_ZIPS",
    "TEXT_CONNECTION_OFF",
    "TEXT_LINK_BAD",
    "TEXT_NO_APP",
    "TEXT_NO_QUERY",
    "TEXT_OFF",
    "TEXT_ZIP_SHA256",
    "TEXT_ZIP_SIZE",
    "UPLOADS_AT_ONCE",
    "UPLOADS_PER_CONNECTION",
    "UPLOADS_PER_ORG",
    "ZIP_TEXTS",
    "files_of",
    "slots_free",
    "upload",
]
