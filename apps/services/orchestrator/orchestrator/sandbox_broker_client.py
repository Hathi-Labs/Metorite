"""The client of the broker socket (BH-3a, ``box_hardening.md`` §5 BH-3).

When ``sandbox_broker_socket`` names a path, the gateway sends its sandbox
work to the broker unit through this module. The server is
``orchestrator.sandbox_broker_server``. This module starts no process, and it
imports no ``subprocess`` (fence ``tests/unit/test_sandbox_broker_seam.py``).

**The frame.** Each message is one frame: a 4-byte big-endian length, then
that many bytes of one UTF-8 JSON object. One connection carries one request
and one reply. A request names a ``verb`` and only the keys of that verb. A
reply is ``{"ok": true, "result": ...}`` or ``{"ok": false, "error": <kind>,
"message": <text>}``. The kinds are ``refused``, ``busy`` and
``unavailable``, and each maps back to the class of the same name.

**No fallback.** When the socket does not answer, the client raises
:class:`SandboxUnavailable`. It never runs the work in this process.

Fence: ``tests/unit/test_sandbox_broker_socket.py``.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import struct
from typing import Any

from orchestrator.sandbox_broker import (
    COMPUTE_MAX_TIMEOUT_S,
    ComputeResult,
    SandboxBusy,
    SandboxError,
    SandboxRefused,
    SandboxUnavailable,
)

#: The length prefix of a frame: 4 bytes, big-endian, unsigned.
HEADER = struct.Struct(">I")
#: The largest request frame. The compute inputs are at most 8 MiB, and
#: base64 makes them 4/3 larger.
REQUEST_MAX_BYTES = 12 * 1024 * 1024
#: The largest reply frame: two capped streams and at most 3 MB of files.
REPLY_MAX_BYTES = 16 * 1024 * 1024

VERB_STATUS = "status"
VERB_COMPUTE_RUN = "compute_run"
#: The keys of each verb. The server refuses a frame with another key.
VERB_KEYS: dict[str, frozenset[str]] = {
    VERB_STATUS: frozenset({"verb"}),
    VERB_COMPUTE_RUN: frozenset({"verb", "org", "member", "thread", "files", "timeout_s"}),
}

KIND_REFUSED = "refused"
KIND_BUSY = "busy"
KIND_UNAVAILABLE = "unavailable"
_KIND_CLASS: dict[str, type[SandboxError]] = {
    KIND_REFUSED: SandboxRefused,
    KIND_BUSY: SandboxBusy,
    KIND_UNAVAILABLE: SandboxUnavailable,
}

NOT_ANSWERING = "The sandbox broker does not answer, so nothing ran."
BAD_REPLY = "The sandbox broker gave a reply that does not parse, so nothing ran."

#: The wait for a short verb, and the wait added to a compute run's own limit.
_STATUS_WAIT_S = 10.0
_RUN_GRACE_S = 300.0
_MESSAGE_MAX = 500


class FrameError(ValueError):
    """A frame that breaks the format: over the cap, short, or not one JSON object."""


def kind_of(exc: BaseException) -> str:
    """The error kind of a reply for *exc*. Each other error is ``unavailable``."""
    if isinstance(exc, SandboxRefused):
        return KIND_REFUSED
    if isinstance(exc, SandboxBusy):
        return KIND_BUSY
    return KIND_UNAVAILABLE


def error_for(kind: object, message: object) -> SandboxError:
    """The exception for an error reply. An unknown kind is :class:`SandboxUnavailable`."""
    text = str(message or "")[:_MESSAGE_MAX] or NOT_ANSWERING
    cls = _KIND_CLASS.get(kind, SandboxUnavailable) if isinstance(kind, str) else SandboxUnavailable
    return cls(text)


def encode_frame(message: dict[str, Any], *, cap: int) -> bytes:
    """One frame of *message*. Raises :class:`FrameError` over *cap*."""
    body = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(body) > cap:
        raise FrameError("The frame is over the size cap.")
    return HEADER.pack(len(body)) + body


async def read_frame(reader: asyncio.StreamReader, *, cap: int) -> dict[str, Any]:
    """Read one frame. Raises :class:`FrameError` over *cap* before it reads the body.

    Raises :class:`asyncio.IncompleteReadError` when the peer closes early.
    """
    head = await reader.readexactly(HEADER.size)
    (size,) = HEADER.unpack(head)
    if size > cap:
        raise FrameError("The frame is over the size cap.")
    body = await reader.readexactly(size)
    try:
        value = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise FrameError("The frame is not JSON.") from None
    if not isinstance(value, dict):
        raise FrameError("The frame is not one JSON object.")
    return value


def encode_files(files: dict[str, bytes]) -> dict[str, str]:
    """The files of a frame: name to base64 text."""
    return {str(name): base64.b64encode(data).decode("ascii") for name, data in files.items()}


def decode_files(raw: object) -> dict[str, bytes]:
    """The files of a frame. Raises :class:`FrameError` for a value that is not valid."""
    if not isinstance(raw, dict):
        raise FrameError("The files are not an object.")
    out: dict[str, bytes] = {}
    for name, text in raw.items():
        if not isinstance(name, str) or not isinstance(text, str):
            raise FrameError("A file is not a name and base64 text.")
        try:
            out[name] = base64.b64decode(text.encode("ascii"), validate=True)
        except (binascii.Error, UnicodeEncodeError):
            raise FrameError("A file is not valid base64.") from None
    return out


def result_to_wire(result: ComputeResult) -> dict[str, Any]:
    return {
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "timed_out": result.timed_out,
        "files": encode_files(result.files),
        "duration_ms": result.duration_ms,
    }


def result_from_wire(raw: object) -> ComputeResult:
    """A :class:`ComputeResult` from a reply. Raises :class:`FrameError`."""
    if not isinstance(raw, dict):
        raise FrameError("The result is not an object.")
    exit_code = raw.get("exit_code")
    duration = raw.get("duration_ms")
    if exit_code is not None and (not isinstance(exit_code, int) or isinstance(exit_code, bool)):
        raise FrameError("The exit code is not a number.")
    if not isinstance(duration, int) or isinstance(duration, bool):
        raise FrameError("The duration is not a number.")
    stdout, stderr, timed_out = raw.get("stdout"), raw.get("stderr"), raw.get("timed_out")
    if not isinstance(stdout, str) or not isinstance(stderr, str) or not isinstance(timed_out, bool):
        raise FrameError("The result has a field of the wrong type.")
    return ComputeResult(
        exit_code=exit_code, stdout=stdout, stderr=stderr, timed_out=timed_out,
        files=decode_files(raw.get("files")), duration_ms=duration,
    )


async def call(path: str, request: dict[str, Any], *, wait_s: float) -> Any:
    """Send *request* to the socket at *path*, and give back the ``result``.

    Raises the class of the error kind of the reply. A socket that does not
    answer, closes early, or gives a reply that does not parse raises
    :class:`SandboxUnavailable`.
    """
    if not path:
        raise SandboxUnavailable(NOT_ANSWERING)
    try:
        frame = encode_frame(request, cap=REQUEST_MAX_BYTES)
    except FrameError:
        raise SandboxRefused("The request is too large for the sandbox broker.") from None
    writer: asyncio.StreamWriter | None = None
    try:
        async with asyncio.timeout(wait_s):
            reader, writer = await asyncio.open_unix_connection(path, limit=2**16)
            writer.write(frame)
            await writer.drain()
            reply = await read_frame(reader, cap=REPLY_MAX_BYTES)
    except FrameError:
        raise SandboxUnavailable(BAD_REPLY) from None
    except (OSError, EOFError, TimeoutError, asyncio.IncompleteReadError):
        raise SandboxUnavailable(NOT_ANSWERING) from None
    finally:
        if writer is not None:
            # Closing early tells the server that this client left, and the
            # server then removes the container of the run.
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()
    if reply.get("ok") is True:
        return reply.get("result")
    raise error_for(reply.get("error"), reply.get("message"))


async def status(path: str) -> dict[str, Any]:
    """The ``status`` verb. Raises :class:`SandboxUnavailable` when the broker is down."""
    result = await call(path, {"verb": VERB_STATUS}, wait_s=_STATUS_WAIT_S)
    if not isinstance(result, dict):
        raise SandboxUnavailable(BAD_REPLY)
    return result


async def run_compute(
    path: str, *, org: str, member: str, thread: str,
    files: dict[str, bytes], timeout_s: int,
) -> ComputeResult:
    """The ``compute_run`` verb: :meth:`SandboxBroker.run_compute` in the broker unit.

    The caller reads *org*, *member* and *thread* from its run binding (R5).
    The server checks them again with its own settings.
    """
    try:
        seconds = int(timeout_s)
    except (TypeError, ValueError):
        seconds = COMPUTE_MAX_TIMEOUT_S  # as the in-process path reads it
    if any(not isinstance(data, bytes) for data in files.values()):
        raise SandboxRefused("A compute input must be bytes.")
    request = {
        "verb": VERB_COMPUTE_RUN, "org": org, "member": member, "thread": thread,
        "files": encode_files(files), "timeout_s": seconds,
    }
    wait_s = max(1, min(seconds, COMPUTE_MAX_TIMEOUT_S)) + _RUN_GRACE_S
    result = await call(path, request, wait_s=wait_s)
    try:
        return result_from_wire(result)
    except FrameError:
        raise SandboxUnavailable(BAD_REPLY) from None
