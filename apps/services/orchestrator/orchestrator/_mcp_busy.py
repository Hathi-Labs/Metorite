"""The pace of the calls to one MCP server (task 7193).

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.5, "The pace of the
calls". The flag is ``MCP_CALL_PACE_ORGS`` (:func:`pace_org_allowed`).

**The fault.** The MCP SDK runs each POST in one task group. A 429 raises
there (``raise_for_status``), so the group ends, and with it the session and
each other call in flight. MAF then waits 30 seconds for answers that never
come. On 2026-12-29, one chat turn lost six reads of Odoo in this way.

**The repair.** :func:`install` wraps ``send`` of the client of one server, so
the SDK never sees the 429 of a ``tools/call``:

1. A READ waits and goes again, at most :data:`READ_TRIES` requests in
   :data:`CALL_S` seconds. The wait follows ``Retry-After``.
2. A WRITE goes out one time. Its 429 is an answer, so nothing sends it again.
   A call of a generic tool is a write, until the gate classes its operation as
   a read (:meth:`Pace.note_read`, task 7321).
3. When the tries end, the SDK gets a JSON-RPC error, so the session and the
   other calls live. The gate reads it (:meth:`Pace.failure`).

:meth:`Pace.slot` limits the calls of the gate: :data:`MAX_PARALLEL` at a time,
and one at a time for a server that answered 429. Such a server also gets
:data:`SPACE_S` seconds between two requests. The process remembers it for
:data:`KEEP_S` seconds, so the next turn starts slowly too.

:meth:`Pace.slot` also waits for a busy server BEFORE the call starts. So the
timer of a write starts at most :data:`WRITE_WAIT_S` seconds before its request.
The ``describe_operation`` call of the gate takes no place. It gets the wait and
the new tries of a read. No request holds a lock while it runs, so a
server that never answers one call does not stop the next one.

⚠️ The error that this module writes holds a random mark of the run. A server
cannot write it, so no text of a server reads as our own failure.

Each other request (``initialize``, ``tools/list``, a notification) passes with
no change. Fence: ``tests/unit/test_mcp_call_pace.py``."""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import re
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.outside_failures import OutsideFailure, retry_after_seconds

from orchestrator.mcp_op_class import op_id_of

_log = get_logger(__name__)

#: The calls of one run to one server at the same time.
MAX_PARALLEL = 4
#: The seconds between two requests to a server that answered 429. Odoo
#: accepts about one call each second (https://www.odoo.com/acceptable-use).
SPACE_S = 1.0
#: The requests of one read in all.
READ_TRIES = 4
#: The first wait with no ``Retry-After``. Each later wait is twice as long.
FIRST_WAIT_S = 2.0
#: The last second of a call at which a request may start. It is below the
#: ``REQUEST_TIMEOUT_S`` (30) of ``_maf_mcp``, so the last request has time.
CALL_S = 24.0
#: The most seconds that a WRITE waits after its timer started. A write that
#: waits longer does not go out, because a late start can cut its answer off. It
#: is above :data:`FIRST_WAIT_S`, the wait after a 429 with no ``Retry-After``.
WRITE_WAIT_S = 4.0
#: The seconds of waits after a 429 that one run gives to one server.
RUN_WAIT_S = 60.0
#: How long the process remembers that a server answered 429.
KEEP_S = 600.0
#: The most servers that the memory holds.
_KEEP_MAX = 1_000
#: The longest wait that the text names.
_WAIT_HINT_MAX_S = 2 * 24 * 60 * 60

#: The connection id of each server that answered 429, and when that ends. The
#: id is a UUID of one connection of one org, so no org reads another's.
_BUSY: dict[str, float] = {}


def pace_org_allowed(organization_id: str | None) -> bool:
    """True when ``MCP_CALL_PACE_ORGS`` allows *organization_id*. No org is false."""
    org = str(organization_id or "").strip().lower()
    raw = str(getattr(get_settings(), "mcp_call_pace_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return bool(org) and ("*" in listed or org in listed)


def _now() -> float:
    return time.monotonic()


async def _sleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


def _tool_call(request: Any) -> tuple[str, Any, Any] | None:
    """The tool name, the JSON-RPC id and the arguments of a ``tools/call``, or
    None."""
    if getattr(request, "method", "") != "POST":
        return None
    try:
        body = json.loads(request.content)
    except Exception:  # a stream or no JSON: not a call of ours
        return None
    if not isinstance(body, dict) or body.get("method") != "tools/call" or body.get("id") is None:
        return None
    params = body.get("params")
    name = params.get("name") if isinstance(params, dict) else None
    return (name, body["id"], params.get("arguments")) if isinstance(name, str) else None


class _NotSent(Exception):
    """The server is busy for too long, so the call did not start."""

    def __init__(self, failure: OutsideFailure) -> None:
        super().__init__("not sent")
        self.failure = failure


class Pace:
    """The pace of one server in one run. *reads* says if a tool only reads."""

    def __init__(self, server: str, key: str, reads: Callable[[str], bool]) -> None:
        self.server, self.key, self._reads = server, key, reads
        self._saw_busy = False
        self._active = 0
        self._waiters: list[asyncio.Future[None]] = []
        self._next_at = 0.0
        self._waited = 0.0
        self._mark = secrets.token_hex(12)
        self._read_ops: set[str] = set()

    @property
    def busy(self) -> bool:
        """The server answered 429 in this run, or in the last :data:`KEEP_S`."""
        return self._saw_busy or _BUSY.get(self.key, 0.0) > _now()

    def note_read(self, tool: str, arguments: Any) -> None:
        """The gate classed THIS operation of a generic tool as a read (task
        6229). The same answer of the server lets the call run with no card."""
        op = op_id_of(tool, arguments)
        if op is not None:
            self._read_ops.add(op)

    def _only_reads(self, name: str, arguments: Any) -> bool:
        try:
            return self._reads(name) is True or op_id_of(name, arguments) in self._read_ops
        except Exception:  # an unknown tool can write
            return False

    def _note_busy(self) -> None:
        self._saw_busy = True
        if not self.key:
            return
        now = _now()
        if len(_BUSY) >= _KEEP_MAX:
            for old in [k for k, end in _BUSY.items() if end <= now]:
                del _BUSY[old]
        if len(_BUSY) < _KEEP_MAX or self.key in _BUSY:
            _BUSY[self.key] = now + KEEP_S

    @contextlib.asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        """One place of the gate for one call. The time in the queue does not
        count for the timeout of the call, because the call starts after it.
        A busy server gets its wait here. Raises :class:`_NotSent`."""
        while self._active >= (1 if self.busy else MAX_PARALLEL):
            waiter = asyncio.get_running_loop().create_future()
            self._waiters.append(waiter)
            try:
                await waiter
            finally:
                self._waiters.remove(waiter)
        self._active += 1
        try:
            await self._wait_before_call()
            yield
        finally:
            # No await here, so a Stop of one call always wakes the others.
            self._active -= 1
            for waiter in self._waiters:
                if not waiter.done():
                    waiter.set_result(None)

    async def _wait_before_call(self) -> None:
        """Wait until a busy server can take a request, inside the caps."""
        end = _now() + CALL_S
        while self.busy and (left := self._next_at - _now()) > 0:
            # The second between two requests is no wait after a 429.
            counted = left if left > SPACE_S else 0.0
            if self._next_at > end or self._waited + counted > RUN_WAIT_S:
                _log.warning("mcp.busy_not_sent", server=self.server, wait_s=round(left, 1))
                raise _NotSent(OutsideFailure(
                    "busy", tries=0, wait_s=math.ceil(min(left, _WAIT_HINT_MAX_S))))
            self._waited += counted
            await _sleep(left)

    async def _take_turn(self, end: float) -> bool:
        """Wait for the next free second of a busy server, and take it. False
        when a request cannot start before *end*."""
        while (left := self._next_at - _now()) > 0:
            if self._next_at > end:
                return False
            await _sleep(left)  # another call can take the second first
        if _now() > end:
            return False
        self._next_at = _now() + SPACE_S
        return True

    async def send(self, inner: Callable[..., Awaitable[Any]], request: Any,
                   *args: Any, **kwargs: Any) -> Any:
        """``client.send`` of the server. See the module docstring."""
        call = _tool_call(request)
        if call is None:
            return await inner(request, *args, **kwargs)
        name, rid, arguments = call
        read = self._only_reads(name, arguments)
        started = _now()
        end, sent, asked = started + CALL_S, 0, None
        while True:
            if self.busy and not await self._take_turn(end if read else started + WRITE_WAIT_S):
                return self._give_up(request, rid, name, sent, started, write=False,
                                     asked=asked if sent else self._next_at - _now())
            response = await inner(request, *args, **kwargs)
            if getattr(response, "status_code", 0) != 429:
                return response
            sent += 1
            asked = retry_after_seconds(response.headers.get("retry-after"))
            await response.aclose()
            self._note_busy()
            wait = FIRST_WAIT_S * 2 ** (sent - 1) if asked is None else max(SPACE_S, asked)
            now = _now()
            more = max(0.0, now + wait - max(self._next_at, now))
            self._next_at = max(self._next_at, now + wait)
            if (not read or sent >= READ_TRIES or now + wait > end
                    or self._waited + more > RUN_WAIT_S):
                return self._give_up(request, rid, name, sent, started, write=not read,
                                     asked=asked)
            self._waited += more
            _log.info("mcp.busy_wait", server=self.server, tool=name, sent=sent,
                      wait_s=round(wait, 1))

    def _give_up(self, request: Any, rid: Any, name: str, sent: int, started: float, *,
                 write: bool, asked: float | None) -> Any:
        """The answer that the SDK gets in place of the 429: a JSON-RPC error."""
        import httpx

        seconds = math.ceil(_now() - started)
        wait = -1 if asked is None else math.ceil(min(max(0.0, asked), _WAIT_HINT_MAX_S))
        _log.warning("mcp.busy_gave_up", server=self.server, tool=name, sent=sent,
                     seconds=seconds, write=write)
        return httpx.Response(200, request=request, json={
            "jsonrpc": "2.0", "id": rid, "error": {
                "code": 429,
                "message": f"{self._mark} {sent} {seconds} {wait} {int(write)}"}})

    def failure(self, exc: BaseException) -> OutsideFailure | None:
        """The failure of :meth:`slot`, or the one that :meth:`_give_up` wrote,
        when *exc* carries it.

        A write that met a 429 keeps ``may_have_run``: no rule says that a
        server did nothing before it answered 429. A write that never went
        out did nothing."""
        if isinstance(exc, _NotSent):
            return exc.failure
        message = getattr(getattr(exc.__cause__, "error", None), "message", None)
        found = re.fullmatch(rf"{self._mark} (\d+) (\d+) (-?\d+) ([01])", str(message or ""))
        if found is None:
            return None
        sent, seconds, wait, write = (int(g) for g in found.groups())
        return OutsideFailure("busy", tries=sent, seconds=seconds, status=429 if sent else None,
                              wait_s=None if wait < 0 else wait, may_have_run=bool(write))


def install(client: Any, *, server: str, key: str, reads: Callable[[str], bool]) -> Pace | None:
    """Wrap ``send`` of *client*, and give its :class:`Pace`. None when the
    client refuses the wrap, and then nothing changes."""
    inner = getattr(client, "send", None)
    if inner is None:
        return None
    pace = Pace(server, key, reads)

    async def _send(request: Any, *args: Any, **kwargs: Any) -> Any:
        return await pace.send(inner, request, *args, **kwargs)

    try:
        client.send = _send
    except Exception:
        return None
    return pace
