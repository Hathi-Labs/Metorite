"""The most bytes, and the most time, of a request body of the Console.

Tasks 7061 (bytes) and 7065 (time).

FastAPI reads and parses the body of a route BEFORE the sign-in check of that
route gives its answer. So a limit inside a route is too late, and a caller with
no credential could fill the memory of the one Console process. This layer sits
around the app and counts the bytes as they arrive. No body is kept here.

One default holds for each path. A route that needs more is in :data:`LARGER`,
by its exact path, with its reason. The path alone decides, and no caller can
choose its own limit.

The body must also ARRIVE in time, or a slow caller holds a connection for ever:
uvicorn has no such limit. The time ends with the last byte of the body, so it
never touches the work of a route or an answer that streams.

A small text can hold very many JSON values, and each value costs memory when a
parser reads it. So the counter also counts the marks that start a value (task
7068). Nothing here limits how many bodies come at the same time.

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

#: Each body gets this time, and more for a larger limit: one second for each
#: 256 KiB. A chat body then has 154 seconds and a clip has 130. The callers are
#: on the same box and send a body that is complete, so a correct one takes far less.
BASE_SECONDS = 30.0
_BYTES_PER_SECOND = 256 * 1024

#: What a refusal still reads and drops, so that the caller gets the answer. A
#: socket that closes with unread bytes is reset, and the gateway then loses the
#: 413 and reports the AI Router as down.
DRAIN_BYTES = 64 * _MIB
DRAIN_SECONDS = 5.0

#: The most JSON values of one body, counted by the marks in front of them. A mark
#: inside a string counts too. The largest text that a route accepts is 128 texts
#: of 32,000 characters, and almost half of those characters can be a comma.
MARKS = 2_000_000
_MARKS = (b",", b"[", b"{")

REFUSAL = json.dumps({"detail": "The request is too large."}).encode()
LATE = json.dumps({"detail": "The request took too long to arrive."}).encode()


def limit_for(path: str) -> int:
    """The limit of one path. Every path has one."""
    return LARGER.get(path, DEFAULT_BYTES)


def seconds_for(path: str) -> float:
    """The time that the body of one path may take. It comes from the limit."""
    return BASE_SECONDS + (limit_for(path) - DEFAULT_BYTES) / _BYTES_PER_SECOND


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
    route, and :func:`read_at_most` for a route with a limit of its own. The
    clock starts at the first read. With no *seconds* it does not run. A form is
    not JSON, so its *marks* do not count.
    """

    def __init__(
        self, receive: Receive, limit: int, seconds: float | None = None, *, marks: bool = True
    ) -> None:
        self._receive = receive
        self._limit = limit
        self._seconds = seconds
        self._end: float | None = None
        self._seen = 0
        self._marks = _MARKS if marks else ()
        self._values = 0
        self._whole = False
        self.over = False
        self.late = False

    @property
    def cut(self) -> bool:
        return self.over or self.late

    async def __call__(self) -> Message:
        if self._whole:
            # The body is here. A read now waits for the caller to leave, which
            # a streamed answer does for as long as it runs. No clock.
            return await self._receive()
        if not self.cut:
            now = asyncio.get_running_loop().time()
            if self._end is None and self._seconds is not None:
                self._end = now + self._seconds
            try:
                async with asyncio.timeout_at(self._end):
                    message = await self._receive()
            except TimeoutError:
                self.late = True
            else:
                if message["type"] != "http.request":
                    return message
                body = message.get("body", b"")
                self._seen += len(body)
                self._values += sum(body.count(mark) for mark in self._marks)
                if self._seen <= self._limit and self._values <= MARKS:
                    self._whole = not message.get("more_body", False)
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


async def _refuse(
    send: Send, receive: Receive, status: int = 413, body: bytes = REFUSAL
) -> None:
    """Send the whole answer, drop what still comes, then close."""
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body, "more_body": True})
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
    """Wraps the app. A body over its limit gets a fixed 413, and a late one a 408."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = limit_for(scope["path"])
        headers = Headers(scope=scope)
        if declared_over(headers, limit):
            await _refuse(send, receive)
            return

        form = headers.get("content-type", "").lower().startswith("multipart/")
        counted = Counted(receive, limit, seconds_for(scope["path"]), marks=not form)
        started = False

        async def watched(message: Message) -> None:
            nonlocal started
            if counted.cut and not started:
                return  # The app answers its own cut-off body. Our answer replaces it.
            started = True
            await send(message)

        try:
            await self.app(scope, counted, watched)
        except Exception:
            # A route that reads the raw body raises when the body stops.
            if not counted.cut or started:
                raise
        if started or not counted.cut:
            return
        if counted.over:
            await _refuse(send, receive)
        else:
            await _refuse(send, receive, 408, LATE)
