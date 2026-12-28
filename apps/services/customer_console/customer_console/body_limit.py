"""The most bytes that a request body of the Console may have (task 7061).

FastAPI reads and parses the body of a route BEFORE the sign-in check of that
route gives its answer. So a limit inside a route is too late, and a caller with
no credential could fill the memory of the one Console process. This layer sits
around the app and counts the bytes as they arrive. No body is kept here.

One default holds for each path. A route that needs more is in :data:`LARGER`,
by its exact path, with its reason. The path alone decides, and no caller can
choose its own limit.

This bounds the bytes of one body. It does not bound what a parser makes of them
(JSON of empty lists can take 25 times its size), or how many bodies come at the
same time.

Fence: ``tests/unit/test_customer_console_body_limit.py``. It walks the route
table of the running app.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping

from starlette.datastructures import Headers
from starlette.requests import ClientDisconnect, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_MIB = 1024 * 1024

#: Each path that is not in :data:`LARGER`, also a path with no route.
DEFAULT_BYTES = 1 * _MIB

#: The routes that need more than :data:`DEFAULT_BYTES`, each with its reason.
LARGER: Mapping[str, int] = {
    # A mail draft sends 3 pictures of 4 MiB (`draft_files.MAX_IMAGES`). Base64
    # makes them 16 MiB. The rest is for a long conversation and its tools.
    "/v1/chat/completions": 32 * _MIB,
    # 128 texts of 32,000 characters (`_MAX_EMBED_INPUTS`). JSON can use 6 bytes
    # for one character, which gives 24 MiB. Our callers send UTF-8, at most 4.
    "/v1/embeddings": 32 * _MIB,
    # 16 questions and one state, each up to 128,000 characters (`decide.py`).
    # With 6 bytes for one character that is 13 MiB.
    "/v1/decide": 16 * _MIB,
    "/catalog/decide/try": 16 * _MIB,
    # The clip of 25 MiB (`_MAX_AUDIO_BYTES`) and the form around it.
    "/v1/audio/transcriptions": 26 * _MIB,
    # The clip of 10 MiB (`_TRY_AUDIO_BYTES`) and the form around it.
    "/catalog/transcribe/try": 11 * _MIB,
    # The picture of 4 MiB (`_TRY_IMAGE_BYTES`) and the form around it.
    "/catalog/vision/try": 5 * _MIB,
}

#: What a refusal still reads and drops, so that the caller gets the answer. A
#: socket that closes with unread bytes is reset, and the gateway then loses the
#: 413 and reports the AI Router as down.
DRAIN_BYTES = 64 * _MIB
DRAIN_SECONDS = 5.0

REFUSAL = json.dumps({"detail": "The request is too large."}).encode()


def limit_for(path: str) -> int:
    """The limit of one path. Every path has one."""
    return LARGER.get(path, DEFAULT_BYTES)


def declared_over(headers: Headers, limit: int) -> bool:
    """True when ``Content-Length`` itself says that the body is too long.

    A missing or false header proves nothing, so the count decides then.
    """
    said = headers.get("content-length", "")
    # More than 12 digits is over each limit, and it never reaches `int`.
    return said.isdecimal() and (len(said) > 12 or int(said) > limit)


class Counted:
    """A ``receive`` that counts the body, and ends it at the limit.

    This is the ONE counter of the Console. :class:`BodyLimit` uses it for each
    route, and :func:`read_at_most` for a route with a limit of its own.
    """

    def __init__(self, receive: Receive, limit: int) -> None:
        self._receive = receive
        self._limit = limit
        self._seen = 0
        self.over = False

    async def __call__(self) -> Message:
        if not self.over:
            message = await self._receive()
            if message["type"] != "http.request":
                return message
            self._seen += len(message.get("body", b""))
            if self._seen <= self._limit:
                return message
            self.over = True
        # Each reader stops on this message, and the bytes go no further.
        return {"type": "http.disconnect"}


async def read_at_most(request: Request, limit: int) -> bytes | None:
    """The body, or ``None`` when it is too long or the caller went away.

    For a route that needs a SMALLER limit, or an answer of its own.
    """
    if declared_over(request.headers, limit):
        return None
    try:
        return await Request(request.scope, Counted(request.receive, limit)).body()
    except ClientDisconnect:
        return None


async def _refuse(send: Send, receive: Receive) -> None:
    """Send the whole answer, drop what still comes, then close."""
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(REFUSAL)).encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": REFUSAL, "more_body": True})
    try:
        async with asyncio.timeout(DRAIN_SECONDS):
            left = DRAIN_BYTES
            while left > 0:
                message = await receive()
                left -= len(message.get("body", b""))
                if not message.get("more_body", False):
                    break
    except TimeoutError:
        pass
    # The server closes the connection on this message.
    await send({"type": "http.response.body", "body": b""})


class BodyLimit:
    """Wraps the app. A body over its limit gets one fixed 413."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = limit_for(scope["path"])
        if declared_over(Headers(scope=scope), limit):
            await _refuse(send, receive)
            return

        counted = Counted(receive, limit)
        started = False

        async def watched(message: Message) -> None:
            nonlocal started
            if counted.over and not started:
                return  # The app answers its own cut-off body. The 413 replaces it.
            started = True
            await send(message)

        try:
            await self.app(scope, counted, watched)
        except Exception:
            # A route that reads the raw body raises when the body stops.
            if not counted.over or started:
                raise
        if counted.over and not started:
            await _refuse(send, receive)
