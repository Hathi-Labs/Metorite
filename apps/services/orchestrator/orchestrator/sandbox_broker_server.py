"""The server of the broker socket (BH-3a, ``box_hardening.md`` §5 BH-3).

Start it with ``python -m orchestrator.sandbox_broker_server [--socket PATH]``.
With no ``--socket`` it listens on ``sandbox_broker_socket``, the path that
the gateway sends to. It wraps the one broker of this process
(``sandbox_broker.get_broker()``). That broker runs ``docker``, and this module
starts no process of its own (fence ``tests/unit/test_sandbox_broker_seam.py``).

**What it does.**

1. At its start it marks its broker as the server's
   (:meth:`SandboxBroker.serve_socket`), and runs ``start()`` once. That is
   the startup sweep of WS-43 §7.1 rule 13. The gateway in client mode does
   not sweep, so only this process removes the labelled containers.
2. It takes a connection only from a uid of ``sandbox_broker_peer_uids``, by
   ``SO_PEERCRED``. The default is its own uid. It refuses each other peer,
   and logs ``sandbox_broker_server.peer_refused`` with the uid.
3. It reads one frame (the format is in ``sandbox_broker_client``). It refuses
   a frame over the cap, an unknown verb and an extra key before any Docker
   call. No caller sends a Docker argument.
4. Two verbs: ``status`` and ``compute_run``. ``compute_run`` checks the org
   with :func:`compute_enabled` and the settings of THIS process, then runs
   :meth:`SandboxBroker.run_compute_bound`.
5. When the client closes the connection during a run, it cancels the run,
   and the broker removes the container.

The tenant comes from the gateway's run binding. The server checks each key
(:func:`compute_binding_for`) and the org again. It opens no database
connection (R5).

Fence: ``tests/unit/test_sandbox_broker_socket.py``.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import re
import signal
import socket
import stat
import struct
import sys
from typing import Any

from acb_common import configure_logging, get_logger, get_settings

from orchestrator.sandbox_broker import (
    SandboxBroker,
    SandboxError,
    SandboxRefused,
    broker_socket_path,
    compute_binding_for,
    compute_enabled,
    get_broker,
)
from orchestrator.sandbox_broker_client import (
    KIND_REFUSED,
    KIND_UNAVAILABLE,
    REPLY_MAX_BYTES,
    REQUEST_MAX_BYTES,
    VERB_COMPUTE_RUN,
    VERB_KEYS,
    VERB_STATUS,
    FrameError,
    decode_files,
    encode_frame,
    kind_of,
    read_frame,
    result_to_wire,
)

_log = get_logger("orchestrator.sandbox_broker_server")

#: The socket file is read and written by its owner and its group only.
SOCKET_MODE = 0o660
#: The longest wait for the request frame of a new connection.
_READ_WAIT_S = 30.0
_MESSAGE_MAX = 500
_PEER_REFUSED = "This peer may not use the sandbox broker."


def allowed_uids(settings: Any) -> frozenset[int] | None:
    """The uids of ``sandbox_broker_peer_uids``, or the own uid when it is empty.

    ``None`` when a value does not parse, so every peer is refused.
    """
    raw = str(getattr(settings, "sandbox_broker_peer_uids", "") or "").strip()
    if not raw:
        getuid = getattr(os, "getuid", None)
        return frozenset({getuid()}) if getuid is not None else None
    uids: set[int] = set()
    for item in re.split(r"[,\s]+", raw):
        if not item:
            continue
        if not item.isdigit():
            return None
        uids.add(int(item))
    return frozenset(uids) or None


def peer_uid(writer: asyncio.StreamWriter) -> int | None:
    """The uid of the peer by ``SO_PEERCRED``, or ``None`` when it cannot be read."""
    sock = writer.get_extra_info("socket")
    option = getattr(socket, "SO_PEERCRED", None)
    if sock is None or option is None:
        return None
    try:
        raw = sock.getsockopt(socket.SOL_SOCKET, option, struct.calcsize("3i"))
        _pid, uid, _gid = struct.unpack("3i", raw)
    except (OSError, struct.error):
        return None
    return int(uid)


def _int_value(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SandboxRefused("The timeout of a compute run is not a number.")
    return value


def check_request(request: dict[str, Any]) -> str:
    """The verb of *request*. Raises :class:`SandboxRefused` before any Docker call.

    It refuses an unknown verb and each key that the verb does not take.
    """
    verb = request.get("verb")
    if not isinstance(verb, str) or verb not in VERB_KEYS:
        raise SandboxRefused("The sandbox broker does not know this verb.")
    if set(request) != VERB_KEYS[verb]:
        raise SandboxRefused("The request has a key that this verb does not take.")
    return verb


class BrokerServer:
    """The Unix socket server of one broker (BH-3a)."""

    def __init__(self, path: str, *, broker: SandboxBroker | None = None) -> None:
        if not path:
            raise ValueError("The broker server needs a socket path.")
        self.path = path
        self.broker = broker if broker is not None else get_broker()
        self._server: asyncio.AbstractServer | None = None
        self._runs: set[asyncio.Task[Any]] = set()

    async def start(self) -> None:
        """Sweep once, then listen. Raises :class:`OSError` for a path that is not free."""
        self.broker.serve_socket()
        self.broker.start()  # the startup sweep, once (§7.1 rule 13)
        _free_path(self.path)
        self._server = await asyncio.start_unix_server(
            self._handle, path=self.path, limit=2**16,
        )
        os.chmod(self.path, SOCKET_MODE)
        _log.info("sandbox_broker_server.listening", path=self.path)

    async def close(self) -> None:
        """Stop listening, end each run, and stop the broker's own tasks."""
        if self._server is not None:
            self._server.close()
        for task in list(self._runs):
            task.cancel()
        for task in list(self._runs):
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        if self._server is not None:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._server.wait_closed(), 5.0)
            self._server = None
        await self.broker.settle()
        await self.broker.stop()
        with contextlib.suppress(OSError):
            if stat.S_ISSOCK(os.lstat(self.path).st_mode):
                os.unlink(self.path)

    # ── one connection ──────────────────────────────────────────────────────

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await self._serve_one(reader, writer)
        except Exception as exc:  # one bad connection never stops the server
            _log.warning("sandbox_broker_server.connection_failed", error=type(exc).__name__)
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _serve_one(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
    ) -> None:
        uid = peer_uid(writer)
        allowed = allowed_uids(get_settings())
        if uid is None or allowed is None or uid not in allowed:
            _log.warning("sandbox_broker_server.peer_refused", uid=uid)
            await _reply_error(writer, KIND_REFUSED, _PEER_REFUSED)
            return
        try:
            request = await asyncio.wait_for(
                read_frame(reader, cap=REQUEST_MAX_BYTES), _READ_WAIT_S,
            )
            verb = check_request(request)
        except (FrameError, SandboxRefused) as exc:
            _log.info("sandbox_broker_server.request_refused", reason=str(exc)[:200])
            await _reply_error(writer, KIND_REFUSED, str(exc))
            return
        except (asyncio.IncompleteReadError, TimeoutError, OSError):
            return
        if verb == VERB_STATUS:
            await _reply(writer, {"ok": True, "result": self._status()})
        elif verb == VERB_COMPUTE_RUN:
            await self._compute(request, reader, writer)

    def _status(self) -> dict[str, Any]:
        """The ``status`` verb. It makes no Docker call."""
        return {
            "serving": True,
            "compute_live": len(self.broker._compute_live),
            **self.broker._backend_fields(),
        }

    async def _compute(
        self, request: dict[str, Any], reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            binding = compute_binding_for(request["org"], request["member"], request["thread"])
            files = decode_files(request["files"])
            seconds = _int_value(request["timeout_s"])
            if not compute_enabled(binding.org):
                # The settings of THIS process decide, whatever the gateway allowed.
                _log.info("sandbox_broker_server.org_refused", org=binding.org)
                raise SandboxRefused("Compute is not enabled for this organization.")
        except (FrameError, SandboxRefused) as exc:
            _log.info("sandbox_broker_server.request_refused", reason=str(exc)[:200])
            await _reply_error(writer, KIND_REFUSED, str(exc))
            return
        run = asyncio.create_task(
            self.broker.run_compute_bound(binding, files, timeout_s=seconds),
        )
        self._runs.add(run)
        run.add_done_callback(self._runs.discard)
        gone = asyncio.create_task(reader.read(1))
        try:
            await asyncio.wait({run, gone}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            if not run.done():
                # The client left, or this server stops: the broker removes
                # the container in the finally of the run.
                run.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await run
                _log.info("sandbox_broker_server.client_gone", org=binding.org)
            gone.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await gone
        if run.cancelled():
            return
        error = run.exception()
        if error is None:
            await _reply(writer, {"ok": True, "result": result_to_wire(run.result())})
        elif isinstance(error, SandboxError):
            await _reply_error(writer, kind_of(error), str(error))
        else:
            _log.warning("sandbox_broker_server.compute_failed", error=type(error).__name__)
            await _reply_error(writer, KIND_UNAVAILABLE, "The compute run failed in the broker.")


def _free_path(path: str) -> None:
    """Remove an old socket at *path*. Refuse any other kind of file there."""
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(mode):
        raise OSError(f"The broker socket path holds a file that is not a socket: {path}")
    os.unlink(path)


async def _reply(writer: asyncio.StreamWriter, message: dict[str, Any]) -> None:
    try:
        frame = encode_frame(message, cap=REPLY_MAX_BYTES)
    except FrameError:
        frame = encode_frame(
            {"ok": False, "error": KIND_UNAVAILABLE, "message": "The reply is too large."},
            cap=REPLY_MAX_BYTES,
        )
    with contextlib.suppress(OSError):
        writer.write(frame)
        await writer.drain()


async def _reply_error(writer: asyncio.StreamWriter, kind: str, message: str) -> None:
    await _reply(writer, {"ok": False, "error": kind, "message": message[:_MESSAGE_MAX]})


# ── the entry point ──────────────────────────────────────────────────────────


async def _serve(path: str) -> None:
    server = BrokerServer(path)
    await server.start()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop.set)
    await stop.wait()
    _log.info("sandbox_broker_server.stopping")
    await server.close()


def main(argv: list[str] | None = None) -> int:
    """``python -m orchestrator.sandbox_broker_server``. Linux only."""
    parser = argparse.ArgumentParser(prog="python -m orchestrator.sandbox_broker_server")
    parser.add_argument("--socket", default="", help="the socket path")
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(str(getattr(settings, "log_level", "INFO") or "INFO"))
    path = str(args.socket or "").strip() or broker_socket_path(settings)
    if not path:
        _log.error("sandbox_broker_server.no_socket_path")
        return 2
    if not sys.platform.startswith("linux"):
        _log.error("sandbox_broker_server.linux_only")
        return 2
    asyncio.run(_serve(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
