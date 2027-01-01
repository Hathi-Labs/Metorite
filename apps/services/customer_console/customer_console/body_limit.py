"""The most bytes, and the most time, of a request body of the Console.

Tasks 7061 (bytes) and 7065 (time).

A limit inside a route is too late, because FastAPI reads the body first. So this
layer sits around the app and counts the bytes as they arrive. No body is kept here.

One default holds for each path. A route that needs more is in :data:`LARGER`,
by its exact path, with its reason. The path alone decides, and no caller can
choose its own limit.

The body must also ARRIVE in time, or a slow caller holds a connection for ever:
uvicorn has no such limit. The time ends with the last byte of the body, so it
never touches the work of a route or an answer that streams. A route can also
answer before it reads the body. The rest is then dropped, and the connection closes.
That is also so for a complete body that the route never reads.

The counter also counts the marks that start a JSON value (task 7068).

Fence: ``tests/unit/test_customer_console_body_limit.py``. It walks the route
table of the running app.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping

from starlette.datastructures import Headers
from starlette.requests import ClientDisconnect, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_log = logging.getLogger("platform.body_limit")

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
    # With 6 bytes for one character that is 13 MiB. Our callers send UTF-8.
    "/v1/decide": 16 * _MIB,
    "/catalog/decide/try": 16 * _MIB,
    # The day of a box: 500 people, at most 10 MiB (`usage_days.MAX_BODY`). The
    # door has the smaller limit, so the answer above it is its own 422.
    "/registry/usage/days": 11 * _MIB,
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
#: 413 and reports the AI Router as down. A body that is still larger gets the reset.
DRAIN_BYTES = 64 * _MIB
DRAIN_SECONDS = 5.0

#: The most JSON values of one body, counted by the marks in front of them. A
#: ``{`` counts more than the others. ``&`` is the mark of a form in an address. A
#: mark inside a string counts too, so a table of ``1234,`` passes up to 10 million
#: characters and a text of only commas up to 2 million. The task has the numbers.
MARKS = 2_000_000
_MARKS = ((b",", 1), (b"[", 1), (b"&", 1), (b"{", 5))
#: The same marks in the long form of JSON, in small letters. Each has 6 bytes.
_LONG_MARKS = ((b"\\u002c", 1), (b"\\u005b", 1), (b"\\u007b", 5))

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


def values_in(part: bytes, before: bytes = b"") -> int:
    """The marks of *part*. *before* is the end of the last part, 5 bytes at most."""
    count = sum(part.count(mark) * cost for mark, cost in _MARKS)
    whole = before + part
    if b"\\u00" in whole:
        whole = whole.lower()
        count += sum(whole.count(mark) * cost for mark, cost in _LONG_MARKS)
    return count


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
        self._marks = marks
        self._values = 0
        self._before = b""
        self._whole = False
        self.over = False
        self.late = False

    @property
    def whole(self) -> bool:
        """The last byte of the body is here."""
        return self._whole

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
                if self._marks:
                    self._values += values_in(body, self._before)
                    self._before = (self._before + body)[-5:]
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


async def _drain(receive: Receive, left: int) -> None:
    """Drop what still comes, up to *left* bytes and a fixed time."""
    try:
        async with asyncio.timeout(DRAIN_SECONDS):
            while left > 0:
                message = await receive()
                left -= len(message.get("body", b""))
                if not message.get("more_body", False):
                    break
    except TimeoutError:
        pass


async def _refuse(
    path: str, send: Send, receive: Receive, status: int = 413, body: bytes = REFUSAL
) -> None:
    """Send the whole answer, drop what still comes, then close."""
    # A caller of ours can lose its report here, so the refusal leaves a line.
    _log.warning("body.refused status=%d path=%r", status, path)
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
    await _drain(receive, DRAIN_BYTES)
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
            await _refuse(scope["path"], send, receive)
            return

        form = headers.get("content-type", "").lower().startswith("multipart/")
        counted = Counted(receive, limit, seconds_for(scope["path"]), marks=not form)
        has_body = "transfer-encoding" in headers or headers.get("content-length", "0") != "0"
        started = False
        unread = False

        async def watched(message: Message) -> None:
            nonlocal started, unread
            if counted.cut and not started:
                return  # The app answers its own cut-off body. Our answer replaces it.
            if not started and has_body and not counted.whole:
                unread = True
                kept = [h for h in message.get("headers", []) if h[0].lower() != b"connection"]
                message = {**message, "headers": [*kept, (b"connection", b"close")]}
            started = True
            if unread and message["type"] == "http.response.body" and not message.get("more_body"):
                await send({**message, "more_body": True})
                if not counted.whole:
                    await _drain(receive, limit)  # A correct body is not larger.
                message = {"type": "http.response.body", "body": b""}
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
            await _refuse(scope["path"], send, receive)
        else:
            await _refuse(scope["path"], send, receive, 408, LATE)
