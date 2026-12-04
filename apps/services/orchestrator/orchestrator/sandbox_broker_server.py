"""The server of the broker socket (BH-3a and BH-3b, ``box_hardening.md`` §5 BH-3).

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
4. The verbs ``status`` and ``compute_run`` (BH-3a). ``compute_run`` checks
   the org with :func:`compute_enabled` and the settings of THIS process,
   then runs :meth:`SandboxBroker.run_compute_bound`.
5. The verbs of the ``tools`` target (BH-3b): ``tool_acquire``,
   ``tool_exec``, ``tool_release``, ``grant_egress``, ``revoke_egress`` and
   ``end_run``. ``tool_acquire`` and ``end_run`` carry the six keys of the
   run binding, and :func:`tool_binding_for` checks them, so a working dir
   outside the sandbox roots or of another org is refused. ``tool_acquire``,
   ``tool_exec`` and ``grant_egress`` check :func:`tools_enabled` with the
   settings of THIS process. Through the socket the ``tools`` target runs
   on ``docker-remote`` only, so this process mounts no host dir and the
   copies travel in the frame.
6. A lease id is 32 random bytes, and it is bound to the org that acquired
   it. A request with an unknown id, or with the id of another org, is
   refused before any Docker call. Three rules end a lease that the gateway
   lost. ``end_run`` releases each lease of its (org, thread). The verb
   ``hello`` (the gateway's start) releases each lease of another boot id.
   A lease that no request used for :func:`lease_idle_seconds` ends.
7. When the client closes the connection during an acquire, a command or a
   grant, it cancels that work, and the broker cleans up as it does for a
   cancel in process. Each other verb runs to its end.
8. At most :func:`connection_limit` connections run at once. A connection
   past the limit gets ``busy`` at once.
9. An error that is not a sandbox error gives the kind ``failed``, so the
   client keeps the accounting of the in-process path.

The tenant comes from the gateway's run binding. The server checks each key
(:func:`compute_binding_for`) and the org again. It opens no database
connection (R5).

Fence: ``tests/unit/test_sandbox_broker_socket.py``.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import math
import os
import re
import secrets
import signal
import socket
import stat
import struct
import sys
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Any

from acb_common import configure_logging, get_logger, get_settings

from orchestrator.sandbox_broker import (
    BACKEND_REMOTE,
    TOOLS_TARGET,
    RunBinding,
    SandboxBroker,
    SandboxError,
    SandboxHandle,
    SandboxRefused,
    WireCopy,
    broker_socket_path,
    check_exec_env,
    compute_binding_for,
    compute_enabled,
    get_broker,
    tool_binding_for,
    tools_enabled,
)
from orchestrator.sandbox_broker_client import (
    FAILED,
    KIND_BUSY,
    KIND_FAILED,
    KIND_REFUSED,
    KIND_UNAVAILABLE,
    REPLY_MAX_BYTES,
    REQUEST_MAX_BYTES,
    VERB_COMPUTE_RUN,
    VERB_END_RUN,
    VERB_GRANT_EGRESS,
    VERB_HELLO,
    VERB_KEYS,
    VERB_REVOKE_EGRESS,
    VERB_STATUS,
    VERB_TOOL_ACQUIRE,
    VERB_TOOL_EXEC,
    VERB_TOOL_RELEASE,
    FrameError,
    decode_files,
    encode_frame,
    exec_to_wire,
    grant_to_wire,
    kind_of,
    read_frame,
    read_stream,
    result_to_wire,
    write_stream,
)

_log = get_logger("orchestrator.sandbox_broker_server")

#: The socket file is read and written by its owner and its group only.
SOCKET_MODE = 0o660
#: The longest wait for the request frame of a new connection.
_READ_WAIT_S = 30.0
_MESSAGE_MAX = 500
_PEER_REFUSED = "This peer may not use the sandbox broker."
_BUSY = "The sandbox broker serves its maximum of connections. Try again in a minute."
_LEASE_REFUSED = "This sandbox lease is not known. Acquire the sandbox again."
_TOOLS_OFF = "The tools target is off for this organization."
_REMOTE_ONLY = (
    "Through the broker socket the tools target runs on docker-remote only, so "
    "no sandbox starts."
)
#: The connections past the two caps: status, release and the ends of runs.
CONNECTION_MARGIN = 8
#: The longest wait for the copy-in stream of a command.
_STREAM_WAIT_S = 120.0
#: The longest discard of a refused stream.
_DROP_WAIT_S = 10.0
_MIB = 1024 * 1024
#: The longest command, reason, run id and approver of a tools request.
#: The longest command. The in-process broker has no limit of its own, and
#: the longest caller (the session ``run_command``) sends 20 000 characters.
_COMMAND_MAX = 100_000
#: The longest idle time of a lease (BH-3b fix round 1): the longest lease
#: that the SBX-7b meter admits (``sandbox_meter.SANDBOX_MAX_BUDGET_S``) plus
#: its record slack. A build waits for a held card with no request, so the
#: limit is not shorter.
LEASE_IDLE_S = 3600 + 60
_BOOT = re.compile(r"^[0-9a-f]{32}$")
_REASON_MAX = 2000
_RUN_MAX = 512
_APPROVER_MAX = 320
_HOSTS_MAX = 32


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


def connection_limit(settings: Any) -> int:
    """The connections that run at once (BH-3b review P3).

    Two for each compute slot (a run, and a client that waits), two for each
    tools slot (a command, and a grant or a file call), and
    :data:`CONNECTION_MARGIN`.
    """
    def cap(name: str) -> int:
        try:
            return max(1, int(getattr(settings, name, 1)))
        except (TypeError, ValueError):
            return 1

    return 2 * cap("compute_max_total") + 2 * cap("user_tool_max_total") + CONNECTION_MARGIN


def _text(value: object, limit: int, *, what: str, empty: bool = False) -> str:
    if (
        not isinstance(value, str) or len(value) > limit or (not empty and not value)
        or not value.isprintable()
    ):
        raise SandboxRefused(f"The {what} of this request is not valid.")
    return value


def _seconds(value: object) -> float:
    if (
        isinstance(value, bool) or not isinstance(value, int | float)
        or not math.isfinite(value)
    ):
        raise SandboxRefused("The timeout of a command is not a number.")
    return float(value)


def _command(value: object) -> str:
    """The command of ``tool_exec``. A newline and a tab pass, as in process.

    Only the type, the length and a NUL byte are refused here. The broker
    refuses an empty command itself."""
    if not isinstance(value, str) or len(value) > _COMMAND_MAX or "\x00" in value:
        raise SandboxRefused("The command of this request is not valid.")
    return value


def _boot(value: object) -> str:
    if not isinstance(value, str) or not _BOOT.fullmatch(value):
        raise SandboxRefused("The boot id of this request is not valid.")
    return value


def lease_idle_seconds(settings: Any) -> float:
    """:data:`LEASE_IDLE_S`, and never more than ``sandbox_max_lifetime_seconds``."""
    try:
        lifetime = float(getattr(settings, "sandbox_max_lifetime_seconds", 7200))
    except (TypeError, ValueError):
        lifetime = 7200.0
    return min(float(LEASE_IDLE_S), lifetime)


def _env(value: object) -> dict[str, str] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise SandboxRefused("The env of a command is not a map of names to text.")
    return check_exec_env(value)


def _hosts(value: object) -> list[str]:
    if (
        not isinstance(value, list) or len(value) > _HOSTS_MAX
        or not all(isinstance(h, str) and len(h) <= 253 for h in value)
    ):
        raise SandboxRefused("The hosts of a grant are not a list of names.")
    return list(value)


@dataclass
class _Lease:
    """One ``tools`` handle that the gateway holds (BH-3b)."""

    org: str
    handle: SandboxHandle
    seen: float
    #: The boot id of the gateway process that took the lease.
    boot: str = ""
    busy: int = 0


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
        #: BH-3b: each lease id of a ``tools`` handle, with its org.
        self._leases: dict[str, _Lease] = {}
        #: The bytes that the last refused command still sent (a test reads it).
        self.dropped = 0
        #: BH-3b review P3: the connections that run at once.
        self._gate = asyncio.Semaphore(connection_limit(get_settings()))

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
            if self._gate.locked():
                # Full: refuse at once, and hold no slot of the semaphore.
                _log.warning("sandbox_broker_server.busy")
                await _reply_error(writer, KIND_BUSY, _BUSY)
                return
            async with self._gate:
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
            self._expire_leases()
            await _reply(writer, {"ok": True, "result": self._status()})
        elif verb == VERB_COMPUTE_RUN:
            await self._compute(request, reader, writer)
        else:
            await self._tools(verb, request, reader, writer)

    def _status(self) -> dict[str, Any]:
        """The ``status`` verb. It makes no Docker call."""
        return {
            "serving": True,
            "compute_live": len(self.broker._compute_live),
            "tools_live": sum(
                1 for h in self.broker._live.values() if h.binding.target == TOOLS_TARGET
            ),
            "leases": len(self._leases),
            **self.broker._backend_fields(),
        }

    async def _watched(
        self, work: Awaitable[Any], reader: asyncio.StreamReader,
    ) -> tuple[asyncio.Task[Any], bool]:
        """Run *work* while the client stays. Gives back the task and True
        when the client left. A client that leaves first cancels the work."""
        run = asyncio.ensure_future(work)
        self._runs.add(run)
        run.add_done_callback(self._runs.discard)
        gone = asyncio.create_task(reader.read(1))
        try:
            await asyncio.wait({run, gone}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            if not run.done():
                # The client left, or this server stops: the broker cleans
                # up in the finally of the work.
                run.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await run
                _log.info("sandbox_broker_server.client_gone")
            left = gone.done()
            gone.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await gone
        return run, left

    async def _reply_failure(self, writer: asyncio.StreamWriter, error: BaseException) -> None:
        """The reply of a failed work. A sandbox error keeps its class (BH-3a).
        Each other error is ``failed`` (BH-3b review P3)."""
        kind = kind_of(error)
        if kind == KIND_FAILED:
            _log.warning("sandbox_broker_server.work_failed", error=type(error).__name__)
            await _reply_error(writer, KIND_FAILED, FAILED)
        else:
            await _reply_error(writer, kind, str(error))

    # ── BH-3b: the tools verbs ──────────────────────────────────────────────

    def _expire_leases(self) -> None:
        """End each idle lease that no request used for the lifetime of a container."""
        now, lifetime = self.broker._clock(), lease_idle_seconds(get_settings())
        for lease_id, entry in list(self._leases.items()):
            if entry.busy or now - entry.seen <= lifetime:
                continue
            self._leases.pop(lease_id, None)
            _log.info("sandbox_broker_server.lease_expired", org=entry.org)
            self.broker._spawn_background(self.broker.release_tool(entry.handle))

    async def _release_where(self, keep: Any, why: str) -> int:
        """Release each lease for which *keep* is False. Returns the count."""
        gone = [(i, e) for i, e in list(self._leases.items()) if not keep(e)]
        for lease_id, entry in gone:
            self._leases.pop(lease_id, None)
            _log.info("sandbox_broker_server.lease_released", org=entry.org, why=why)
            await self.broker.release_tool(entry.handle)
        return len(gone)

    def _resolve(self, request: dict[str, Any]) -> _Lease:
        """The lease of *request*. Raises :class:`SandboxRefused` for an
        unknown id, or for the id of another org. Both give one text."""
        lease_id, org = request["lease"], request["org"]
        entry = self._leases.get(lease_id) if isinstance(lease_id, str) else None
        if entry is None or not isinstance(org, str) or not secrets.compare_digest(
            entry.org.encode("utf-8"), org.encode("utf-8"),
        ):
            _log.warning(
                "sandbox_broker_server.lease_refused",
                reason="unknown" if entry is None else "other_org",
            )
            raise SandboxRefused(_LEASE_REFUSED)
        entry.seen = self.broker._clock()
        return entry

    @staticmethod
    def _check_tools_org(org: str) -> None:
        """The scope of the tools target, with the settings of THIS process."""
        if not tools_enabled(org):
            _log.info("sandbox_broker_server.org_refused", org=org)
            raise SandboxRefused(_TOOLS_OFF)

    @staticmethod
    def _binding(request: dict[str, Any]) -> RunBinding:
        return tool_binding_for(*(request[key] for key in (
            "org", "agent", "thread", "instance", "workspace", "member",
        )))

    async def _tools(
        self, verb: str, request: dict[str, Any], reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        self._expire_leases()
        if verb == VERB_TOOL_EXEC:
            await self._tool_exec(request, reader, writer)
            return
        try:
            if verb == VERB_TOOL_ACQUIRE:
                await self._tool_acquire(request, reader, writer)
            elif verb == VERB_TOOL_RELEASE:
                entry = self._resolve(request)
                self._leases.pop(request["lease"], None)
                await self.broker.release_tool(entry.handle)
                await _reply(writer, {"ok": True, "result": True})
            elif verb == VERB_GRANT_EGRESS:
                await self._grant(request, reader, writer)
            elif verb == VERB_REVOKE_EGRESS:
                entry = self._resolve(request)
                entry.busy += 1
                try:
                    revoked = await self.broker.revoke_egress(entry.handle)
                finally:
                    entry.busy -= 1
                await _reply(writer, {"ok": True, "result": revoked})
            elif verb == VERB_END_RUN:
                binding = self._binding(request)
                # A lease that the gateway lost (a cancel after the reply)
                # still holds the container. The run's end releases it first,
                # so end_run_for can remove the idle container.
                released = await self._release_where(
                    lambda e: not (
                        e.org == binding.org and e.handle.binding.thread == binding.thread
                    ),
                    "end_run",
                )
                ended = await self.broker.end_run_for(binding.workspace, binding.thread)
                await _reply(writer, {"ok": True, "result": ended or bool(released)})
            elif verb == VERB_HELLO:
                boot = _boot(request["boot"])
                # The gateway started again: no lease of an older boot has a holder.
                released = await self._release_where(lambda e: e.boot == boot, "new_boot")
                await _reply(writer, {"ok": True, "result": released})
        except SandboxRefused as exc:
            _log.info("sandbox_broker_server.request_refused", verb=verb, reason=str(exc)[:200])
            await _reply_error(writer, KIND_REFUSED, str(exc))
        except Exception as exc:
            await self._reply_failure(writer, exc)

    async def _tool_acquire(
        self, request: dict[str, Any], reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        binding = self._binding(request)
        boot = _boot(request["boot"])
        self._check_tools_org(binding.org)
        if self.broker._backend() != BACKEND_REMOTE:
            raise SandboxRefused(_REMOTE_ONLY)
        run, left = await self._watched(self.broker.acquire_tool_bound(binding), reader)
        if run.cancelled():
            return
        error = run.exception()
        if error is not None:
            await self._reply_failure(writer, error)
            return
        handle: SandboxHandle = run.result()
        if left:
            # The client left as the start ended. No one holds this lease.
            await self.broker.release_tool(handle)
            return
        lease_id = secrets.token_urlsafe(32)
        self._leases[lease_id] = _Lease(
            org=binding.org, handle=handle, seen=self.broker._clock(), boot=boot,
        )
        await _reply(writer, {"ok": True, "result": {
            "lease": lease_id, "name": handle.name, "remote": handle.remote,
        }})

    async def _grant(
        self, request: dict[str, Any], reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        entry = self._resolve(request)
        self._check_tools_org(entry.org)
        inputs = (
            _text(request["run"], _RUN_MAX, what="run"),
            _text(request["approver"], _APPROVER_MAX, what="approver"),
        )
        reason = _text(request["reason"], _REASON_MAX, what="reason", empty=True)
        hosts = _hosts(request["hosts"])
        entry.busy += 1
        try:
            run, _left = await self._watched(
                self.broker.grant_egress_bound(entry.handle, reason, hosts, inputs=inputs),
                reader,
            )
        finally:
            entry.busy -= 1
        if run.cancelled():
            return
        error = run.exception()
        if error is not None:
            await self._reply_failure(writer, error)
            return
        await _reply(writer, {"ok": True, "result": grant_to_wire(run.result())})

    async def _drop_rest(self, reader: asyncio.StreamReader) -> int:
        """Discard what the client still sends after a refusal. Returns the bytes.

        A close with unread input resets the socket, and the client then loses
        the reply. The client stops at the reply, so only the bytes in flight
        come here. It stops at the push cap, or after :data:`_DROP_WAIT_S`.
        """
        dropped = 0
        with contextlib.suppress(Exception):
            cap = self._push_cap()
            async with asyncio.timeout(_DROP_WAIT_S):
                while chunk := await reader.read(2**16):
                    dropped += len(chunk)
                    if dropped > cap:
                        break
        self.dropped = dropped
        return dropped

    def _push_cap(self) -> int:
        """The largest copy-in stream: as the copy-out limit of ``_pull``."""
        return 2 * self.broker._remote_size_mb() * _MIB + 16 * _MIB

    async def _tool_exec(
        self, request: dict[str, Any], reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        with self.broker._spool() as source, self.broker._spool() as sink:
            try:
                # Each check comes BEFORE the stream, so a refused request
                # costs no read of its archive. The client ignores the error
                # of its write, and reads this reply.
                entry = self._resolve(request)
                self._check_tools_org(entry.org)
                command = _command(request["command"])
                seconds = _seconds(request["timeout_s"])
                env = _env(request["env"])
                await asyncio.wait_for(
                    read_stream(reader, source, cap=self._push_cap()), _STREAM_WAIT_S,
                )
            except (FrameError, SandboxRefused) as exc:
                _log.info(
                    "sandbox_broker_server.request_refused", verb=VERB_TOOL_EXEC,
                    reason=str(exc)[:200],
                )
                await _reply_error(writer, KIND_REFUSED, str(exc))
                await self._drop_rest(reader)
                return
            except SandboxError as exc:
                await _reply_error(writer, kind_of(exc), str(exc))
                await self._drop_rest(reader)
                return
            except (asyncio.IncompleteReadError, TimeoutError, OSError):
                return
            copy = WireCopy(source=source, sink=sink)
            entry.busy += 1
            try:
                run, _left = await self._watched(
                    self.broker.exec(entry.handle, command, seconds, env_file=env, copy=copy),
                    reader,
                )
            finally:
                entry.busy -= 1
                entry.seen = self.broker._clock()
            if run.cancelled():
                return
            error = run.exception()
            if error is not None:
                await self._reply_failure(writer, error)
                return
            await _reply(writer, {"ok": True, "result": exec_to_wire(run.result(), copy.state)})
            if copy.state == "pulled":
                with contextlib.suppress(OSError):
                    await write_stream(writer, sink)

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
        else:
            # BH-3b review P3: an error that is not a sandbox error is
            # `failed`, so compute_run keeps the cap slot as in process.
            await self._reply_failure(writer, error)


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
