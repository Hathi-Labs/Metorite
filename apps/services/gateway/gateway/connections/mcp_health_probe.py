"""CSY-12: the probe on read of an MCP server whose breaker is open.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.6 rule 5. The chat
skips a server for 2 minutes after 3 failed turns (``acb_common.mcp_health``).
The first turn after the 2 minutes probes it. An org with no chat turn would
keep the breaker open, so a read probes it too.

When the console list or the needs source reads a server with an open
breaker, :func:`schedule` starts ONE background task for it and returns at
once. The response never waits on the task. The task:

1. claims the probe lock of the server through ``mcp_health.gate``. That is
   the same ``SET NX EX 120`` lock that a turn claims, so a turn and all reads
   in all processes give one probe in each window. A breaker younger than 2
   minutes, or a lock that another caller holds, gives no probe.
2. runs the handshake of the console Test (INT-FIX-3, ``mcp_tools.handshake``)
   with the stored headers, under the hard deadline of the handshake.
   A row that is not enabled and connected gets no handshake (:func:`live`).
   The callers pass only such rows too.
3. records the answer (``mcp_health.answered``) or one failed turn
   (``mcp_health.record``), which opens the breaker for 2 more minutes.

A sign-in error, a guard refusal and a list that is too large are not counted,
as in a turn. The reads are the reads of the Test, so an OAuth token can
refresh, as in a Test. The probe does not write the last Test of the row.
No recurring seam runs every 2 minutes or faster (the job queue seeds each
15 minutes), so the probe is on read and adds no scheduler.

Fence: ``TestTheProbeOnRead`` in ``tests/unit/test_mcp_server_health.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import replace

from acb_common import get_logger, mcp_health

_log = get_logger("gateway.mcp_health_probe")

#: The code of a failed handshake (``mcp_probe.CODES``) as a reason of
#: ``mcp_health.REASONS``. A code that is not here is not counted.
COUNTED = {
    "timeout": "timeout",
    "connect_failed": "connect_failed",
    "server_error": "server_error",
    "not_mcp": "no_answer",
}

#: The running probes. A strong reference, so a task is not collected.
_TASKS: set[asyncio.Task[None]] = set()
#: The (org, server) pairs that have a task in this process now.
_INFLIGHT: set[tuple[str, str]] = set()


def live(srv: object) -> bool:
    """True when the registry row *srv* is enabled and connected. Only such a
    server gets a probe. A disabled row, a row in ``needs_reconnect`` and a
    disconnected row get none, so no stored header goes to them. A ``link``
    row (a program that polls) gets none: it has no URL, so a probe would
    only hold the lock that the next turn needs."""
    return (bool(getattr(srv, "enabled", False)) and getattr(srv, "status", "") == "connected"
            and getattr(srv, "transport", "") != "link")


def schedule(org: str, servers: Iterable[str]) -> int:
    """Start one background probe for each server of *servers* that has no
    probe in this process now. The caller read an open breaker for each.

    It never awaits and never raises. With ``MCP_SERVER_HEALTH_ORGS`` off it
    starts nothing. Returns the count of started tasks."""
    if not mcp_health.health_org_allowed(org):
        return 0
    started = 0
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return 0
    for name in dict.fromkeys(str(s) for s in servers):
        key = (org, name)
        if not name or key in _INFLIGHT:
            continue
        _INFLIGHT.add(key)
        task = loop.create_task(_probe(org, name))
        _TASKS.add(task)
        task.add_done_callback(lambda t, key=key: (_TASKS.discard(t), _INFLIGHT.discard(key)))
        started += 1
    return started


async def _probe(org: str, name: str) -> None:
    try:
        gate = (await mcp_health.gate(org, [name])).get(name, mcp_health.CLOSED)
        if gate.state != "probe":
            return
        code = await _handshake(org, name)
        if code is None:
            await mcp_health.answered(org, name)
            outcome = "answered"
        elif code in COUNTED:
            await mcp_health.record(org, {name: COUNTED[code]})
            outcome = "failed"
        else:
            outcome = "not_counted"
        _log.info("mcp.health_probe", name=name, outcome=outcome, code=code)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("mcp.health_probe_fault", name=name, error=type(exc).__name__)


async def _handshake(org: str, name: str) -> str | None:
    """The handshake of the console Test with the stored headers. None when
    the server answered, or a code of ``mcp_probe.CODES``. A server that left
    the registry, a row that is not enabled and connected (:func:`live`), a
    stdio server and an expired token give ``skipped``. These send nothing."""
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import mcp_probe, mcp_tools

    srv = await mcp_registry.get_one(org, name)
    if srv is None or not live(srv) or srv.transport == "stdio" or not srv.url:
        return "skipped"
    headers = dict(srv.headers)
    if srv.oauth:
        bearer, extra = await mcp_registry.oauth_test_header(org, name)
        if bearer == mcp_registry.TEST_BEARER_EXPIRED:
            return "skipped"
        headers.update(extra)
    try:
        await mcp_tools.handshake(replace(srv, headers=headers))
    except Exception as exc:  # the code only: a message can echo a header
        return mcp_probe.failure_code(exc)
    return None


__all__ = ["COUNTED", "live", "schedule"]
