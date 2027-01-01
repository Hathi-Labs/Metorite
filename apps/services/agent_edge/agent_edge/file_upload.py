"""The upload door: the file of an ``attach_task_file`` link (FORGE-W6).

Spec: ``project-docs/specs/metorite_forge.md`` §11.7.

``POST /files/upload``. The link is the bearer, and the body is the file. An
outside agent gets the link from the MCP tool, and its shell sends the bytes,
because a model cannot write a PDF as text.

**The link carries no right.** It only names what one call of the tool asked
for (``acb_auth.agent_upload_link``). When the file comes, this door reads the
connection again (``agent_tokens.read_live_connection``, the read of branch
0). Then the file goes to the ONE upload route of the gateway as one signed
write. Branch 0 checks the scope, the caps and the seat of the member, and the
route checks the pins, the left-out projects, the write fence and the project.
This door copies none of these checks.

**The order.** The flag, no query string, the tag and the end of the link, the flag of
the organization and the writes switch, the signing key, the declared length,
the slot, the spend of the link, the size, the connection, the read of the
body, the type of the bytes, the slot of the key and the one write. Each check
before the spend leaves the link alive, so a busy edge costs an agent no link.
From the spend on, the link is gone, whatever follows: one use is one use. The
agent calls the tool again with the same key.

**The body.** It must declare its length, and the length must equal
``size_bytes`` of the call. So a chunked body, and a body of another size, are
refused before one byte is read. The first bytes come in
:data:`FIRST_BYTES_TIMEOUT_S`. The read stops at that size and ends in
:data:`BODY_TIMEOUT_S`. The bytes stay in memory, because the signature of the
gateway call covers their hash and goes out before them. So the edge holds
:data:`UPLOADS_AT_ONCE` files at once, :data:`UPLOADS_PER_ORG` of one
organization and :data:`UPLOADS_PER_CONNECTION` of one connection. So no
organization takes every slot.

**One sentence.** Each refusal is ``{"error": "<one plain sentence>"}``. A
used, a late, an unknown and a forged link all get :data:`TEXT_LINK_BAD`.

**No link in a log.** A link is in the ``Authorization`` header only. The
access log of the edge holds the path, and Caddy writes that header as
REDACTED. A line of this module holds an id or the class of an error.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from acb_auth import agent_oauth, agent_signing, agent_tokens
from acb_auth import agent_upload_link as links
from acb_common import get_logger
from fastapi import Request
from fastapi.responses import Response
from starlette.requests import ClientDisconnect

from agent_edge import tools
from agent_edge.bearer import Caller

_log = get_logger("agent_edge.file_upload")

#: The one path of the door. It holds no link, no id and no file name.
PATH = tools.FILE_DOOR_PATH

#: The most files that the edge reads at once, the most of ONE organization
#: and the most of ONE connection. The idiom of ``mcp.LARGE_BODIES_AT_ONCE``
#: and ``mcp.LARGE_BODIES_PER_CONNECTION`` (CIV-14b).
UPLOADS_AT_ONCE = 4
UPLOADS_PER_ORG = 2
UPLOADS_PER_CONNECTION = 1
BUSY_RETRY_AFTER_S = 5

#: The time for the first bytes of the body. A client that has the file sends
#: them at once, so one that sends nothing gives its slot back soon.
FIRST_BYTES_TIMEOUT_S = 10.0
#: The time for the whole body. 10 MB in 60 s is 1.4 Mbit/s.
BODY_TIMEOUT_S = 60.0

NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}

TEXT_LINK_BAD = "This upload link does not work, so call attach_task_file again for a new one."
TEXT_NO_QUERY = "The address takes no query, so run the command as attach_task_file gave it."
TEXT_NO_LENGTH = (
    "The upload must say its size in Content-Length, so run the command as"
    " attach_task_file gave it.")
TEXT_FILE_SIZE = (
    "The file does not have the size that size_bytes named, so call attach_task_file"
    " again with the right size.")
TEXT_FILE_SLOW = "The file took too long to arrive, so call attach_task_file again."
TEXT_FILES_BUSY = "Too many files arrive now, so run the same command again in a few seconds."
TEXT_CONNECTION_OFF = (
    "This connection can no longer write to the task, so sign in again and call"
    " attach_task_file again.")


@dataclass(frozen=True)
class Words:
    """The sentences of a door that reads a body, and the most bytes of it.
    ``studio_app_upload`` has its own (STU-CAP-2 slice B1). *cap* ``None`` is
    the cap of a task file."""

    link_bad: str
    no_length: str
    too_large: str
    size: str
    slow: str
    cap: int | None = None


#: The words of ``POST /files/upload``.
_WORDS = Words(link_bad=TEXT_LINK_BAD, no_length=TEXT_NO_LENGTH,
               too_large=tools.TEXT_FILE_TOO_LARGE, size=TEXT_FILE_SIZE, slow=TEXT_FILE_SLOW)


class _Refused(Exception):
    def __init__(self, status: int, text: str, retry_after: int | None = None) -> None:
        super().__init__(text)
        self.status = status
        self.text = text
        self.retry_after = retry_after


def _answer(body: dict[str, Any], status: int = 200,
            retry_after: int | None = None) -> Response:
    headers = dict(NO_STORE)
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    content = json.dumps(body, ensure_ascii=True, separators=(",", ":"))
    return Response(content=content.encode("ascii"), status_code=status,
                    media_type="application/json", headers=headers)


def _busy() -> _Refused:
    """The one answer of an outage. It says nothing about the cause."""
    return _Refused(503, tools.TEXT_BUSY, BUSY_RETRY_AFTER_S)


# ── The slots ───────────────────────────────────────────────────────────────

#: The files that the edge reads now: all of them, those of each organization
#: and those of each connection. The edge runs one event loop, and no ``await``
#: sits between a check and its change, so a plain count needs no lock.
_HELD: dict[tuple[str, str], int] = {}


def slots_free() -> bool:
    """True when no upload holds a slot. For tests."""
    return not _HELD


@contextlib.contextmanager
def _slot(organization_id: str, connection_id: str, *, held: dict[tuple[str, str], int],
          caps: tuple[int, int, int], text: str) -> Iterator[None]:
    """One slot of *held* for a file of the connection, or raise 503. It goes
    back when the block ends, on every path. *caps* are the most at once, of
    one organization and of one connection. ``studio_file_download`` uses it
    too, with its own *held*."""
    names = (("every", ""), ("company", organization_id), ("connection", connection_id))
    if any(held.get(name, 0) >= cap for name, cap in zip(names, caps, strict=True)):
        raise _Refused(503, text, BUSY_RETRY_AFTER_S)
    for name in names:
        held[name] = held.get(name, 0) + 1
    try:
        yield
    finally:
        for name in names:
            held[name] -= 1
            if not held[name]:
                del held[name]


# ── The request ─────────────────────────────────────────────────────────────


def _bearer(request: Request) -> str:
    """The value of the one ``Authorization: Bearer`` header, or an empty text."""
    sent = request.headers.getlist("authorization")
    scheme, _, raw = (sent[0] if len(sent) == 1 else "").partition(" ")
    return raw.strip() if scheme.lower() == "bearer" else ""


def _link_of(request: Request, *, words: Words = _WORDS,
             read: Callable[[object, Iterable[str]], links.Link | None] = links.read_link,
             ) -> tuple[str, links.Link]:
    """The link and whose it is, or raise the ``link_bad`` of *words*. *read*
    is the reader of the kind of link that the door takes.

    One ``Authorization: Bearer`` header, and nothing else. The organization
    and the connection are the ones that the server signed into the link (R5).
    A forged link and a late link end here."""
    link = _bearer(request)
    whose = read(link, agent_signing.usable_keys().values())
    if whose is None:
        raise _Refused(404, words.link_bad)
    return link, whose


def _declared(request: Any, words: Words = _WORDS) -> int:
    """The one ``Content-Length``, at most the cap of *words*, or raise. It reads the headers only, so a
    chunked body never reaches the read."""
    sent = request.headers.getlist("content-length")
    if len(sent) != 1 or not (sent[0].isascii() and sent[0].isdigit()):
        raise _Refused(411, words.no_length)
    length = int(sent[0])
    if length > (agent_oauth.AGENT_FILE_MAX_BYTES if words.cap is None else words.cap):
        raise _Refused(413, words.too_large)
    if length < 1:
        raise _Refused(400, words.size)
    return length


async def _read(request: Request, size: int, words: Words = _WORDS) -> bytes:
    """Exactly *size* bytes of the body, or raise. The read stops at the
    first byte past *size*. Its first bytes come in
    :data:`FIRST_BYTES_TIMEOUT_S`, and it ends in :data:`BODY_TIMEOUT_S`."""
    body = bytearray()
    try:
        async with (asyncio.timeout(BODY_TIMEOUT_S),
                    asyncio.timeout(FIRST_BYTES_TIMEOUT_S) as first):
            async for chunk in request.stream():
                first.reschedule(None)
                body += chunk
                if len(body) > size:
                    raise _Refused(400, words.size)
    except TimeoutError:
        raise _Refused(408, words.slow) from None
    except ClientDisconnect:
        raise _Refused(400, words.size) from None
    if len(body) != size:
        raise _Refused(400, words.size)
    return bytes(body)


async def _caller(organization_id: str, connection_id: str,
                  text: str = TEXT_CONNECTION_OFF) -> Caller:
    """The connection of the link as it is NOW, or raise *text*.

    ``read_live_connection`` is the read of branch 0: the connection is not
    revoked and not past its end, its organization is on the list, and a box
    connection needs the box flag. The organization of the row must be the one
    of the link, as in branch 0. The lookup holds only what the signed request
    reads: the two ids and the parts of the client stamp. Branch 0 reads the
    row again for the scopes, the pins and the member."""
    live = await agent_tokens.read_live_connection(organization_id, connection_id)
    if live is None or live.organization_id != organization_id:
        raise _Refused(403, text)
    return Caller(scopes=frozenset(), lookup=agent_tokens.TokenLookup(
        connection_id=live.connection_id, organization_id=live.organization_id,
        kind=agent_tokens.ACCESS, client_id=None, resource=None, scope=None,
        expires_at=datetime.now(UTC), client_origin=live.client_origin,
        connection_client_id=live.client_id, credential=live.credential,
        client_name=live.client_name))


async def _serve(request: Request) -> dict[str, Any]:
    if request.url.query:
        raise _Refused(400, TEXT_NO_QUERY)
    link, whose = _link_of(request)
    organization_id = whose.organization_id
    if not agent_oauth.file_upload_allowed(organization_id):
        raise _Refused(403, tools.TEXT_FILES_OFF)
    if not agent_oauth.writes_enabled():
        raise _Refused(403, tools.TEXT_WRITES_OFF)
    key = agent_signing.signing_key()
    if key is None:
        raise _busy()
    declared = _declared(request)
    with _slot(organization_id, whose.connection_id, held=_HELD,
               caps=(UPLOADS_AT_ONCE, UPLOADS_PER_ORG, UPLOADS_PER_CONNECTION),
               text=TEXT_FILES_BUSY):
        ticket = await links.take(organization_id, link)
        if ticket is None:
            raise _Refused(404, TEXT_LINK_BAD)
        if declared != ticket.size_bytes:
            raise _Refused(400, TEXT_FILE_SIZE)
        caller = await _caller(organization_id, ticket.connection_id)
        data = await _read(request, ticket.size_bytes)
        return await tools.attach_sent_file(
            tools.Context(caller=caller, key=key, session=ticket.session), ticket, data)


#: The status of a refusal of :func:`tools.attach_sent_file`, by its text. Any
#: other text is a 400. The shell of the agent reads the sentence.
_STATUS_OF = {tools.TEXT_BUSY: 503, tools.TEXT_FILE_BYTES: 415, tools.TEXT_FILE_DAY: 429}


async def upload(request: Request) -> Response:
    """``POST /files/upload``."""
    if not agent_oauth.file_upload_any():
        return _answer({"detail": "Not Found"}, 404)
    try:
        done = await _serve(request)
    except _Refused as refused:
        return _answer({"error": refused.text}, refused.status, refused.retry_after)
    except tools.ToolError as exc:
        return _answer({"error": exc.text}, _STATUS_OF.get(exc.text, 400), exc.retry_after)
    except tools.GatewayUnauthorized:
        return _answer({"error": TEXT_CONNECTION_OFF}, 403)
    except links.StoreUnavailable:
        return _answer({"error": tools.TEXT_BUSY}, 503, BUSY_RETRY_AFTER_S)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("agent_edge.file_upload_failed", error=type(exc).__name__)
        return _answer({"error": tools.TEXT_BUSY}, 503, BUSY_RETRY_AFTER_S)
    return _answer({"attached": True, **done})


__all__ = [
    "BODY_TIMEOUT_S",
    "BUSY_RETRY_AFTER_S",
    "FIRST_BYTES_TIMEOUT_S",
    "NO_STORE",
    "PATH",
    "TEXT_CONNECTION_OFF",
    "TEXT_FILES_BUSY",
    "TEXT_FILE_SIZE",
    "TEXT_FILE_SLOW",
    "TEXT_LINK_BAD",
    "TEXT_NO_LENGTH",
    "TEXT_NO_QUERY",
    "UPLOADS_AT_ONCE",
    "UPLOADS_PER_CONNECTION",
    "UPLOADS_PER_ORG",
    "slots_free",
    "upload",
]
