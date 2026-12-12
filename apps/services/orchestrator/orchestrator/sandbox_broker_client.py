"""The client of the broker socket (BH-3a, BH-3b and BH-3b2, ``box_hardening.md`` §5 BH-3).

When ``sandbox_broker_socket`` names a path, the gateway sends its sandbox
work to the broker unit through this module. The server is
``orchestrator.sandbox_broker_server``. This module starts no process, and it
imports no ``subprocess`` (fence ``tests/unit/test_sandbox_broker_seam.py``).

**The frame.** Each message is one frame: a 4-byte big-endian length, then
that many bytes of one UTF-8 JSON object. One connection carries one request
and one reply. A request names a ``verb`` and only the keys of that verb. A
reply is ``{"ok": true, "result": ...}`` or ``{"ok": false, "error": <kind>,
"message": <text>}``. The kinds ``refused``, ``busy`` and ``unavailable``
map back to the class of the same name. The kind ``failed`` (BH-3b) is an
error that is not a sandbox error, as the in-process path raises it. The
client raises :class:`BrokerRunFailed`, which is not a :class:`SandboxError`,
so a caller keeps the accounting of the in-process path.

**The byte stream (BH-3b).** The ``tool_exec`` request frame is followed by
one byte stream: chunks of a 4-byte length and that many raw bytes, ended by
a chunk of length 0. It holds the copy-in archive, which this process built
from its own host dir. When the reply says ``"copy": "pulled"``, one more
stream follows the reply with the copy-out archive, and this process applies
it. So only the broker unit runs ``docker``, and only this process reads and
writes the host dir.

**The tools verbs (BH-3b).** :func:`lease_tool` gives a
:class:`SandboxHandle` with a ``lease``. Only
:meth:`SandboxBroker.acquire_tool` calls it. :class:`SandboxBroker` sends each
call on such a handle here: ``exec``, ``host_files``, ``release_tool``, ``release``,
``grant_egress``, ``revoke_egress`` and the end of the run. So the step
engine (``acb_skills/user_tool_build.py``) and the meter of SBX-7b
(``acb_skills/sandbox_meter.py``) do not change, and the meter stays in this
process.

**The sandbox verbs (BH-3b2).** :func:`lease_sandbox` gives the handle of
:meth:`SandboxBroker.acquire` for the ``code_task`` and ``projects`` targets,
with a ``lease``. The verb is ``acquire``, with the six keys of the run
binding. A command, a grant and a revoke on that handle use the lease verbs
of the ``tools`` target, and ``release`` ends the lease. :func:`covers` asks
the broker unit for conditions 1 and 2 of :meth:`SandboxBroker.covers`.
Through the socket each target runs on ``docker-remote`` only, so the files
cross the socket as streams, and the callers do not change.

**No fallback.** When the socket does not answer, the client raises
:class:`SandboxUnavailable`. It never runs the work in this process.

Fence: ``tests/unit/test_sandbox_broker_socket.py``.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import dataclasses
import json
import struct
import tarfile
import time
import uuid
from collections.abc import Mapping, Sequence
from typing import Any, BinaryIO

from acb_common import get_logger

from orchestrator.sandbox_broker import (
    COMPUTE_MAX_INPUT_BYTES,
    COMPUTE_MAX_TIMEOUT_S,
    REMOTE_COPY_FAILED,
    TOOLS_TARGET,
    ComputeResult,
    EgressGrant,
    ExecResult,
    SandboxBroker,
    SandboxBusy,
    SandboxError,
    SandboxHandle,
    SandboxLost,
    SandboxRefused,
    SandboxUnavailable,
    apply_pull_archive,
    broker_socket_path,
    check_exec_env,
    copy_layout,
    prepare_tool_dirs,
    read_run_binding,
    read_tool_binding,
    run_keys,
    stray_note,
    unsent_note,
    write_push_archive,
)

_log = get_logger("orchestrator.sandbox_broker_client")

_MIB = 1024 * 1024

#: The length prefix of a frame: 4 bytes, big-endian, unsigned.
HEADER = struct.Struct(">I")
#: The largest request frame of each verb but ``compute_run``.
REQUEST_MAX_BYTES = 12 * 1024 * 1024
#: Task 5399: the largest ``compute_run`` request frame. The inputs are at most
#: ``COMPUTE_MAX_INPUT_BYTES`` (128 MiB), base64 makes them 4/3 larger, and
#: 1 MiB holds the names and the keys. The server reads a frame up to this
#: cap, and refuses each other verb over :data:`REQUEST_MAX_BYTES`.
COMPUTE_REQUEST_MAX_BYTES = 4 * ((COMPUTE_MAX_INPUT_BYTES + 2) // 3) + _MIB
#: The largest reply frame: two capped streams and at most 3 MB of files.
REPLY_MAX_BYTES = 16 * 1024 * 1024

#: The largest chunk of a byte stream (BH-3b).
CHUNK_MAX_BYTES = 1024 * 1024

VERB_STATUS = "status"
VERB_COMPUTE_RUN = "compute_run"
#: BH-3b: the verbs of the ``tools`` target.
VERB_TOOL_ACQUIRE = "tool_acquire"
VERB_TOOL_EXEC = "tool_exec"
VERB_TOOL_RELEASE = "tool_release"
VERB_GRANT_EGRESS = "grant_egress"
VERB_REVOKE_EGRESS = "revoke_egress"
VERB_END_RUN = "end_run"
#: BH-3b fix round 1: the gateway's start. It names the boot id, and the
#: server releases each lease of another boot id.
VERB_HELLO = "hello"
#: BH-3b2: the verbs of the ``code_task`` and ``projects`` targets. The
#: commands, the grants and the end of the run use the lease verbs above.
VERB_ACQUIRE = "acquire"
VERB_RELEASE = "release"
VERB_COVERS = "covers"
#: The boot id of this process, made once at import. Each lease carries it.
BOOT_ID = uuid.uuid4().hex
#: The six keys of the run binding (``sandbox_broker.run_keys``).
RUN_KEYS = frozenset({"org", "agent", "thread", "instance", "workspace", "member"})
#: The keys of each verb. The server refuses a frame with another key.
VERB_KEYS: dict[str, frozenset[str]] = {
    VERB_STATUS: frozenset({"verb"}),
    VERB_COMPUTE_RUN: frozenset({"verb", "org", "member", "thread", "files", "timeout_s"}),
    VERB_TOOL_ACQUIRE: frozenset({"verb", "boot"}) | RUN_KEYS,
    VERB_TOOL_EXEC: frozenset({"verb", "org", "lease", "command", "timeout_s", "env"}),
    VERB_TOOL_RELEASE: frozenset({"verb", "org", "lease"}),
    VERB_GRANT_EGRESS: frozenset(
        {"verb", "org", "lease", "run", "approver", "reason", "hosts"}
    ),
    VERB_REVOKE_EGRESS: frozenset({"verb", "org", "lease"}),
    VERB_END_RUN: frozenset({"verb"}) | RUN_KEYS,
    VERB_HELLO: frozenset({"verb", "boot"}),
    VERB_ACQUIRE: frozenset({"verb", "boot"}) | RUN_KEYS,
    VERB_RELEASE: frozenset({"verb", "org", "lease"}),
    VERB_COVERS: frozenset({"verb", "agent", "org"}),
}

KIND_REFUSED = "refused"
KIND_BUSY = "busy"
KIND_UNAVAILABLE = "unavailable"
#: BH-3b: an error that is not a sandbox error, as the in-process path raises it.
KIND_FAILED = "failed"
_KIND_CLASS: dict[str, type[SandboxError]] = {
    KIND_REFUSED: SandboxRefused,
    KIND_BUSY: SandboxBusy,
    KIND_UNAVAILABLE: SandboxUnavailable,
}

#: The ``copy`` value of a ``tool_exec`` reply.
COPY_NONE = "none"
COPY_PULLED = "pulled"
COPY_FAILED = "failed"
_COPY_STATES = frozenset({COPY_NONE, COPY_PULLED, COPY_FAILED})

NOT_ANSWERING = "The sandbox broker does not answer, so nothing ran."
BAD_REPLY = "The sandbox broker gave a reply that does not parse."
#: Task 6028: the broker took the request, so the work may have run.
NO_REPLY = "The sandbox broker gave no reply."
FAILED = "The sandbox work failed in the broker."

#: The wait for a short verb, and the wait added to a compute run's own limit.
_STATUS_WAIT_S = 10.0
_RUN_GRACE_S = 300.0
#: BH-3b: the wait of a verb that can start or remove a container.
_START_WAIT_S = 600.0
#: BH-3b: the wait added to the limit of one command. Two copies of 120 s,
#: a restart and the grace of a compute run.
_EXEC_GRACE_S = 2 * 120.0 + _RUN_GRACE_S
_MESSAGE_MAX = 500


class FrameError(ValueError):
    """A frame that breaks the format: over the cap, short, or not one JSON object."""


class BrokerRunFailed(RuntimeError):
    """The kind ``failed`` (BH-3b): the work failed in the broker unit with an
    error that is not a sandbox error.

    It is NOT a :class:`SandboxError`, as in the in-process path. So
    ``compute_run`` does not give back the cap slot for it, and the meter
    bills the step (``acb_skills/compute_run.py``)."""


def kind_of(exc: BaseException) -> str:
    """The error kind of a reply for *exc*.

    A :class:`SandboxError` keeps its class. Each other error is ``failed``.
    """
    if isinstance(exc, SandboxRefused):
        return KIND_REFUSED
    if isinstance(exc, SandboxBusy):
        return KIND_BUSY
    if isinstance(exc, SandboxError):
        return KIND_UNAVAILABLE
    return KIND_FAILED


def error_for(kind: object, message: object) -> Exception:
    """The exception for an error reply. An unknown kind is :class:`SandboxUnavailable`.

    The kind ``failed`` is :class:`BrokerRunFailed`.
    """
    text = str(message or "")[:_MESSAGE_MAX] or NOT_ANSWERING
    if kind == KIND_FAILED:
        return BrokerRunFailed(text)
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
    value, _size = await read_frame_sized(reader, cap=cap)
    return value


async def read_frame_sized(
    reader: asyncio.StreamReader, *, cap: int,
) -> tuple[dict[str, Any], int]:
    """:func:`read_frame`, and the size of the body in bytes (task 5399).

    The server reads with the compute cap, then refuses each other verb over
    :data:`REQUEST_MAX_BYTES`.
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
    return value, size


async def write_stream(writer: asyncio.StreamWriter, source: BinaryIO) -> int:
    """Send *source* from its start as one byte stream (BH-3b). Returns the bytes."""
    total = 0
    await asyncio.to_thread(source.seek, 0)
    while chunk := await asyncio.to_thread(source.read, CHUNK_MAX_BYTES):
        writer.write(HEADER.pack(len(chunk)) + chunk)
        await writer.drain()
        total += len(chunk)
    writer.write(HEADER.pack(0))
    await writer.drain()
    return total


async def read_stream(reader: asyncio.StreamReader, sink: BinaryIO, *, cap: int) -> int:
    """Read one byte stream into *sink* (BH-3b). Returns the bytes.

    Raises :class:`FrameError` for a chunk over :data:`CHUNK_MAX_BYTES` or a
    stream over *cap*, before it reads that chunk. Raises
    :class:`asyncio.IncompleteReadError` when the peer closes early.
    """
    total = 0
    while True:
        (size,) = HEADER.unpack(await reader.readexactly(HEADER.size))
        if size == 0:
            return total
        total += size
        if size > CHUNK_MAX_BYTES or total > cap:
            raise FrameError("The byte stream is over its size cap.")
        chunk = await reader.readexactly(size)
        await asyncio.to_thread(sink.write, chunk)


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


async def call(
    path: str, request: dict[str, Any], *, wait_s: float, cap: int = REQUEST_MAX_BYTES,
) -> Any:
    """Send *request* to the socket at *path*, and give back the ``result``.

    *cap* is the size cap of the request frame. Only ``compute_run`` passes
    :data:`COMPUTE_REQUEST_MAX_BYTES`.

    Raises the class of the error kind of the reply. A socket that does not
    answer, closes early, or gives a reply that does not parse raises
    :class:`SandboxUnavailable`.
    """
    if not path:
        raise SandboxUnavailable(NOT_ANSWERING)
    return await _exchange(path, [_encode_request(request, cap)], wait_s=wait_s)


def _encode_request(request: dict[str, Any], cap: int) -> bytes:
    try:
        return encode_frame(request, cap=cap)
    except FrameError:
        raise SandboxRefused("The request is too large for the sandbox broker.") from None


async def _exchange(path: str, held: list[bytes], *, wait_s: float) -> Any:
    """Send the one frame in *held*, and give back the ``result`` of the reply.

    Task 5399: *held* is a list so that the send can drop the frame. After the
    drain no name holds it, and a compute frame (up to about 172 MiB) is
    freed before the long wait for the reply.
    """
    if not path:
        raise SandboxUnavailable(NOT_ANSWERING)
    writer: asyncio.StreamWriter | None = None
    try:
        async with asyncio.timeout(wait_s):
            reader, writer = await asyncio.open_unix_connection(path, limit=2**16)
            writer.write(held.pop())
            await writer.drain()
            reply = await read_frame(reader, cap=REPLY_MAX_BYTES)
    except FrameError:
        raise SandboxLost(BAD_REPLY) from None
    except (OSError, EOFError, TimeoutError, asyncio.IncompleteReadError):
        if writer is None:
            raise SandboxUnavailable(NOT_ANSWERING) from None
        raise SandboxLost(NO_REPLY) from None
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
    if not path:
        raise SandboxUnavailable(NOT_ANSWERING)
    if any(not isinstance(data, bytes) for data in files.values()):
        raise SandboxRefused("A compute input must be bytes.")
    request = {
        "verb": VERB_COMPUTE_RUN, "org": org, "member": member, "thread": thread,
        "files": encode_files(files), "timeout_s": seconds,
    }
    held = [_encode_request(request, COMPUTE_REQUEST_MAX_BYTES)]
    # Task 5399: the base64 text ends here, and _exchange drops the frame
    # after the send. Only the caller's input bytes stay for the run.
    del request
    wait_s = max(1, min(seconds, COMPUTE_MAX_TIMEOUT_S)) + _RUN_GRACE_S
    result = await _exchange(path, held, wait_s=wait_s)
    try:
        return result_from_wire(result)
    except FrameError:
        raise SandboxLost(BAD_REPLY) from None


# ── BH-3b: the tools target through the socket ──────────────────────────────


def _socket(broker: SandboxBroker) -> str:
    path = broker_socket_path(broker._settings())
    if not path:
        raise SandboxUnavailable(NOT_ANSWERING)
    return path


async def call_exec(
    path: str, request: dict[str, Any], *, source: BinaryIO, sink: BinaryIO,
    sink_cap: int, wait_s: float,
) -> tuple[Any, bool]:
    """Send a ``tool_exec`` request and the copy-in stream (BH-3b).

    Gives back the ``result`` of the reply, and True when the copy-out
    stream that follows it came in whole. A copy-out stream that breaks
    gives False, and the caller keeps no change of the container, as the
    in-process path does. Raises as :func:`call` does.
    """
    try:
        frame = encode_frame(request, cap=REQUEST_MAX_BYTES)
    except FrameError:
        raise SandboxRefused("The request is too large for the sandbox broker.") from None
    writer: asyncio.StreamWriter | None = None
    try:
        async with asyncio.timeout(wait_s):
            reader, writer = await asyncio.open_unix_connection(path, limit=2**16)
            # The reply is read WHILE the stream goes out. A server that
            # refuses the request answers before it reads the stream, and
            # this side then stops sending at once.
            send = asyncio.create_task(_send_exec(writer, frame, source))
            try:
                reply = await read_frame(reader, cap=REPLY_MAX_BYTES)
            finally:
                if not send.done():
                    send.cancel()
                with contextlib.suppress(asyncio.CancelledError, OSError):
                    await send
            if reply.get("ok") is not True:
                raise error_for(reply.get("error"), reply.get("message"))
            result = reply.get("result")
            whole = False
            if isinstance(result, dict) and result.get("copy") == COPY_PULLED:
                try:
                    await read_stream(reader, sink, cap=sink_cap)
                    whole = True
                except (FrameError, OSError, EOFError, asyncio.IncompleteReadError):
                    whole = False
            return result, whole
    except FrameError:
        raise SandboxLost(BAD_REPLY) from None
    except (OSError, EOFError, TimeoutError, asyncio.IncompleteReadError):
        if writer is None:
            raise SandboxUnavailable(NOT_ANSWERING) from None
        raise SandboxLost(NO_REPLY) from None
    finally:
        if writer is not None:
            # Closing early tells the server that this client left, and the
            # server then stops the command.
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()


async def _send_exec(writer: asyncio.StreamWriter, frame: bytes, source: BinaryIO) -> None:
    """The frame of a ``tool_exec`` and its copy-in stream. A write error
    ends the send, and the reader of the reply decides."""
    with contextlib.suppress(OSError):
        writer.write(frame)
        await writer.drain()
        await write_stream(writer, source)


def _text(raw: dict[str, Any], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str):
        raise FrameError(f"The {key} of the reply is not text.")
    return value


def _flag(raw: dict[str, Any], key: str) -> bool:
    value = raw.get(key)
    if not isinstance(value, bool):
        raise FrameError(f"The {key} of the reply is not true or false.")
    return value


def _count(raw: dict[str, Any], key: str) -> int:
    value = raw.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise FrameError(f"The {key} of the reply is not a number.")
    return value


def exec_to_wire(result: ExecResult, copy: str) -> dict[str, Any]:
    return {**dataclasses.asdict(result), "copy": copy}


def exec_from_wire(raw: object) -> tuple[ExecResult, str]:
    """An :class:`ExecResult` and the ``copy`` state from a reply. Raises :class:`FrameError`."""
    if not isinstance(raw, dict):
        raise FrameError("The result is not an object.")
    exit_code = raw.get("exit_code")
    if exit_code is not None and (not isinstance(exit_code, int) or isinstance(exit_code, bool)):
        raise FrameError("The exit code is not a number.")
    duration = raw.get("duration_s")
    if not isinstance(duration, int | float) or isinstance(duration, bool):
        raise FrameError("The duration is not a number.")
    copy = raw.get("copy")
    if copy not in _COPY_STATES:
        raise FrameError("The copy state is not known.")
    result = ExecResult(
        exit_code=exit_code, output=_text(raw, "output"),
        output_bytes=_count(raw, "output_bytes"), truncated=_flag(raw, "truncated"),
        duration_s=float(duration), timed_out=_flag(raw, "timed_out"),
        restarted=_flag(raw, "restarted"), message=_text(raw, "message"),
    )
    return result, str(copy)


def grant_to_wire(grant: EgressGrant) -> dict[str, Any]:
    """A grant for the gateway. The token stays in the broker unit."""
    return {
        "org": grant.org, "run": grant.run, "agent": grant.agent,
        "approver": grant.approver, "hosts": list(grant.hosts),
        "expires_at": grant.expires_at, "network": grant.network,
    }


def grant_from_wire(raw: object) -> EgressGrant:
    """An :class:`EgressGrant` with no token. Raises :class:`FrameError`."""
    if not isinstance(raw, dict):
        raise FrameError("The grant is not an object.")
    hosts = raw.get("hosts")
    if not isinstance(hosts, list) or not all(isinstance(h, str) for h in hosts):
        raise FrameError("The hosts of the grant are not a list of text.")
    expires = raw.get("expires_at")
    if not isinstance(expires, int | float) or isinstance(expires, bool):
        raise FrameError("The expiry of the grant is not a number.")
    return EgressGrant(
        token="", org=_text(raw, "org"), run=_text(raw, "run"), agent=_text(raw, "agent"),
        approver=_text(raw, "approver"), hosts=tuple(hosts), expires_at=float(expires),
        network=_text(raw, "network"),
    )


async def lease_tool(broker: SandboxBroker) -> SandboxHandle:
    """:meth:`SandboxBroker.acquire_tool` in the broker unit (BH-3b).

    The six keys come from the run binding alone (R5), and this process runs
    the checks of :func:`read_tool_binding` too. The broker unit checks each
    key again, and the scope, with its own settings. The handle holds the
    lease id and this process's own binding, so ``handle.binding.tool_data``
    is the host dir of this process.
    """
    path = _socket(broker)
    keys = run_keys()
    binding = read_tool_binding()
    # Recorded BEFORE the start, as the in-process path records it, so the
    # end of the run deletes the dir and ends the run in the broker unit.
    broker._note_run_data(binding)
    broker._proxy_runs.add((binding.workspace, binding.thread))
    request = {"verb": VERB_TOOL_ACQUIRE, "boot": BOOT_ID, **keys}
    try:
        result = await call(path, request, wait_s=_START_WAIT_S)
    except BrokerRunFailed as exc:
        # Task 6028: a lease runs no user code, so a fault of the broker here
        # is a sandbox that did not start, and run_tool and run_module say so.
        raise SandboxUnavailable("The sandbox broker could not start the sandbox.") from exc
    try:
        if not isinstance(result, dict):
            raise FrameError("The result is not an object.")
        lease, name, remote = _text(result, "lease"), _text(result, "name"), _flag(result, "remote")
    except FrameError:
        raise SandboxUnavailable(BAD_REPLY) from None
    handle = SandboxHandle(
        binding=binding, lock=broker._lock_for(binding.mount_root), leases=1,
        starting=False, remote=remote, lease=lease,
    )
    try:
        if name != binding.name or not lease:
            raise SandboxUnavailable(BAD_REPLY)
        await asyncio.to_thread(prepare_tool_dirs, binding)
        await asyncio.to_thread(broker._record_dir, binding.mount_root)
    except BaseException:
        await release_lease(broker, handle)
        raise
    broker._leased[lease] = handle
    handle.ready.set()
    return handle


async def lease_sandbox(broker: SandboxBroker) -> SandboxHandle:
    """:meth:`SandboxBroker.acquire` in the broker unit (BH-3b2).

    The six keys come from the run binding alone (R5), and this process runs
    the checks of :func:`read_run_binding` too. The broker unit checks each
    key again, and the scope of the target, with its own settings. The
    handle holds the lease id and this process's own binding, so the copy of
    each command reads and writes the host dir of this process.
    """
    path = _socket(broker)
    keys = run_keys()
    binding = read_run_binding()
    # Recorded BEFORE the start, as for lease_tool, so the end of the run
    # reaches the broker unit even when the reply is lost.
    broker._proxy_runs.add((binding.workspace, binding.thread))
    request = {"verb": VERB_ACQUIRE, "boot": BOOT_ID, **keys}
    result = await call(path, request, wait_s=_START_WAIT_S)
    try:
        if not isinstance(result, dict):
            raise FrameError("The result is not an object.")
        lease, name, remote = _text(result, "lease"), _text(result, "name"), _flag(result, "remote")
    except FrameError:
        raise SandboxUnavailable(BAD_REPLY) from None
    handle = SandboxHandle(
        binding=binding, lock=broker._lock_for(binding.mount_root), leases=1,
        starting=False, remote=remote, lease=lease,
    )
    try:
        if name != binding.name or not lease or not remote:
            raise SandboxUnavailable(BAD_REPLY)
        # Host git of this process must refuse the dir, as after an
        # in-process start (§7.5 rule A).
        await asyncio.to_thread(broker._record_dir, binding.mount_root)
    except BaseException:
        await release_lease(broker, handle)
        raise
    broker._leased[lease] = handle
    handle.ready.set()
    return handle


async def covers(broker: SandboxBroker, agent: str, org: str) -> bool:
    """The ``covers`` verb (BH-3b2): conditions 1 and 2 of
    :meth:`SandboxBroker.covers`, with the settings of the broker unit.

    A broker unit that does not answer, or a reply that is not true or
    false, gives False. Never raises.
    """
    try:
        request = {"verb": VERB_COVERS, "agent": agent, "org": org}
        result = await call(_socket(broker), request, wait_s=_STATUS_WAIT_S)
    except Exception as exc:  # a cover fails closed
        _log.info("sandbox_broker_client.covers_failed", error=str(exc)[:300])
        return False
    return result is True


async def release_lease(broker: SandboxBroker, handle: SandboxHandle) -> None:
    """End the lease of *handle* in the broker unit (BH-3b). Never raises.

    A cancel of the caller does not stop the release. BH-3b2: a ``tools``
    lease sends ``tool_release``, and each other lease sends ``release``.
    """
    handle.leases = 0
    try:
        path = _socket(broker)
        verb = VERB_TOOL_RELEASE if handle.binding.target == TOOLS_TARGET else VERB_RELEASE
        request = {"verb": verb, "org": handle.org, "lease": handle.lease}
        await asyncio.shield(call(path, request, wait_s=_START_WAIT_S))
    except Exception as exc:  # the end of a build must never fail
        _log.warning("sandbox_broker_client.release_failed", error=str(exc)[:300])
    finally:
        if broker._leased.get(handle.lease) is handle:
            del broker._leased[handle.lease]
        source = handle.binding.mount_root
        # BH-3b2: two leases of one working dir share its lock, as two
        # containers on one dir do (``SandboxBroker._drop``).
        shared = any(h.binding.mount_root == source for h in broker._leased.values())
        if (
            not shared and broker._dir_locks.get(source) is handle.lock
            and not handle.lock.locked()
        ):
            del broker._dir_locks[source]


async def tool_exec(
    broker: SandboxBroker, handle: SandboxHandle, command: str, timeout_s: float,
    *, env_file: Mapping[str, str] | None = None,
) -> ExecResult:
    """:meth:`SandboxBroker.exec` of a leased handle (BH-3b).

    Under the lock of the host dir, this process checks the quota, builds the
    copy-in archive and sends it. The broker unit runs the command and its
    two copies. This process applies the copy-out archive, and measures the
    host dir. A cancel closes the socket, and the broker unit stops the
    command. The checks and the notes are those of the in-process path.
    """
    if not isinstance(command, str) or not command.strip():
        raise SandboxRefused("The command is empty.")
    env = check_exec_env(env_file) if env_file is not None else None
    timeout = broker._clamp_timeout(timeout_s)
    path = _socket(broker)
    size = broker._remote_size_mb() * _MIB
    layout = copy_layout(handle.binding.target)
    request = {
        "verb": VERB_TOOL_EXEC, "org": handle.org, "lease": handle.lease,
        "command": command, "timeout_s": timeout, "env": env,
    }
    async with handle.lock:
        await broker._check_quota(handle)
        with broker._spool() as push, broker._spool() as pull:
            try:
                done = await asyncio.to_thread(
                    write_push_archive, handle.binding.mount_root, push,
                    max_bytes=size, max_entries=broker._remote_entries(), layout=layout,
                )
            except OSError as exc:
                raise SandboxUnavailable(
                    "The files of the working dir could not be read, so nothing ran."
                ) from exc
            raw, whole = await call_exec(
                path, request, source=push, sink=pull, sink_cap=2 * size + 16 * _MIB,
                wait_s=timeout + _EXEC_GRACE_S,
            )
            try:
                ran, copy = exec_from_wire(raw)
            except FrameError:
                raise SandboxUnavailable(BAD_REPLY) from None
            handle.pushed, handle.unsent = done.sent, done.unsent
            notes = [ran.message]
            if copy == COPY_PULLED:
                notes.append(await _apply_pull(broker, handle, pull, whole=whole))
            if copy != COPY_NONE:
                notes.append(unsent_note(handle.unsent))
        if copy != COPY_NONE:
            await broker.measure_workspace(handle)
    return dataclasses.replace(ran, message=" ".join(note for note in notes if note))


async def _apply_pull(
    broker: SandboxBroker, handle: SandboxHandle, pull: BinaryIO, *, whole: bool,
) -> str:
    """Write the copy-out archive to the host dir, as ``_pull`` does. Returns a note."""
    if not whole:
        return REMOTE_COPY_FAILED
    started = time.monotonic()
    try:
        nbytes = await asyncio.to_thread(pull.tell)
        await asyncio.to_thread(pull.seek, 0)
        done = await asyncio.to_thread(
            apply_pull_archive, handle.binding.mount_root, pull,
            pushed=handle.pushed, max_bytes=broker._remote_size_mb() * _MIB,
            max_entries=2 * broker._remote_entries(),
            layout=copy_layout(handle.binding.target),
        )
    except (SandboxError, OSError, tarfile.TarError) as exc:
        _log.warning(
            "sandbox_broker.pull_failed", name=handle.name,
            error=f"{type(exc).__name__}: {str(exc)[:200]}",
        )
        return REMOTE_COPY_FAILED
    _log.info(
        "sandbox_broker.pulled", name=handle.name, written=done.written,
        deleted=done.deleted, skipped=done.skipped, strays=len(done.strays),
        bytes=nbytes, ms=int((time.monotonic() - started) * 1000),
    )
    return stray_note(done.strays)


async def grant_egress(
    broker: SandboxBroker, handle: SandboxHandle, reason: str, hosts: Sequence[str],
) -> EgressGrant:
    """:meth:`SandboxBroker.grant_egress` of a leased handle (BH-3b).

    The run and the approver come from the run binding of this process
    (``_grant_inputs``, R5). The broker unit makes the token, and it never
    leaves there, so the grant here has an empty token.
    """
    run, approver = broker._grant_inputs(handle)
    if isinstance(hosts, str) or not all(isinstance(h, str) for h in hosts):
        raise SandboxRefused("The hosts of a grant are not a list of names.")
    request = {
        "verb": VERB_GRANT_EGRESS, "org": handle.org, "lease": handle.lease,
        "run": run, "approver": approver, "reason": str(reason or "")[:_MESSAGE_MAX],
        "hosts": list(hosts),
    }
    result = await call(_socket(broker), request, wait_s=_START_WAIT_S)
    try:
        grant = grant_from_wire(result)
    except FrameError:
        raise SandboxUnavailable(BAD_REPLY) from None
    handle.egress = grant
    return grant


async def revoke_egress(broker: SandboxBroker, handle: SandboxHandle) -> bool:
    """:meth:`SandboxBroker.revoke_egress` of a leased handle (BH-3b).

    It always asks the broker unit, because a grant can open there after a
    cancel of this side. A cancel of the caller does not stop the revoke.
    """
    request = {"verb": VERB_REVOKE_EGRESS, "org": handle.org, "lease": handle.lease}
    result = await asyncio.shield(call(_socket(broker), request, wait_s=_START_WAIT_S))
    handle.egress = None
    return result is True


async def end_run(broker: SandboxBroker) -> bool:
    """The end of the bound run in the broker unit (BH-3b). Never raises.

    The broker unit revokes the grants of the run, deletes its run data and
    removes its idle ``tools`` container.
    """
    try:
        request = {"verb": VERB_END_RUN, **run_keys()}
        result = await asyncio.shield(call(_socket(broker), request, wait_s=_START_WAIT_S))
    except Exception as exc:  # the run's own finally must never fail
        _log.warning("sandbox_broker_client.end_run_failed", error=str(exc)[:300])
        return False
    return result is True


async def hello(path: str) -> int:
    """The ``hello`` verb at the start of the gateway (BH-3b fix round 1).

    The broker unit releases each lease of an older boot id, because no
    process holds it now. Gives back the count. Never raises.
    """
    try:
        result = await call(path, {"verb": VERB_HELLO, "boot": BOOT_ID}, wait_s=_STATUS_WAIT_S)
    except Exception as exc:  # the start of the gateway must never fail
        _log.warning("sandbox_broker_client.hello_failed", error=str(exc)[:300])
        return 0
    return result if isinstance(result, int) and not isinstance(result, bool) else 0
