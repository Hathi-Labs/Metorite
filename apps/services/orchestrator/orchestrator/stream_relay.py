"""Per-thread Redis Stream relay for durable agent event buffering.

Enables fire-and-forget agent runs with live reconnection: every SSE event
the agent emits is pushed to a Redis Stream keyed by ``thread_id``.  When a
client reconnects after a disconnect it can replay missed events from its
last-known event ID and then subscribe to new events live.

Stream naming
-------------
    cc:<org>:stream:{thread_id}   — ordered event log (MAXLEN ~50 000)
    cc:<org>:active:{thread_id}   — "1" while running, deleted on finish

These are class ``a`` keys of task 4348 (MT-1e). Slice 2b-2b (task 4923) moved
them, with ``runactor``, ``runsource``, ``runfloor`` and ``control``, under
``cc:<org>:`` through the tenant-prefix wrapper (``acb_common.tenant_redis``)
over the relay pool of 64 (:func:`_tenant_client`). Each function that reads
or writes one takes ``organization_id`` as a required keyword. A call with no
org, or with an org that is not a legal org id, touches no run key: it logs
``stream_relay.no_org`` and returns its empty answer. There is no dual read
of the old raw keys. ``cc:runowner`` names a process, so it stays raw
(design G), and so does ``cc:ctrl-ack``.

Event IDs
---------
Each event pushed gets a Redis auto-generated ID (``<ms>-<seq>``).
The frontend tracks the last ID it received and passes it to the reconnect
endpoint so only events *after* that ID are replayed.

TTL
---
Streams expire after 1 hour (configurable via ``STREAM_TTL_SECONDS``).
If a client reconnects after the stream expired, it falls back to the
existing Postgres polling recovery path.

D-RES-7 (``chat_run_continuity.md`` §4.12.8, RESUME-2b): the stream of a run
that a park ended lives 24 hours (``PARKED_STREAM_TTL_SECONDS``,
:func:`keep_parked_stream`). So a late Approve can go on in the same reply.

Usage::

    from orchestrator.stream_relay import (
        push_event, replay_events, subscribe_events,
        mark_active, mark_inactive,
    )

    await mark_active(thread_id, organization_id=org)
    async for sse_line in run_agent_stream(...):
        await push_event(thread_id, sse_line, organization_id=org)
        yield sse_line
    await mark_inactive(thread_id, organization_id=org)
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, AsyncIterator

import redis.asyncio as aioredis

from acb_common import get_logger, get_settings
from acb_common.tenant_redis import TenantKey, organization_scope

_log = get_logger("orchestrator.stream_relay")

# The namespaces of the run keys, under ``cc:<org>:`` (slice 2b-2b, task
# 4923). The wrapper writes the ``cc:<org>:`` root, never this module.
STREAM_NAMESPACE = "stream"
ACTIVE_NAMESPACE = "active"
# Who started the in-flight run on a thread. Kept in its own key rather than in
# the ACTIVE value because ``is_active``/``touch_active``/``push_event`` all
# compare or rewrite that value as the literal "1"; overloading it would make
# every one of those sites actor-aware for no benefit.
#
# This exists so a SECOND person cannot destroy a FIRST person's run. A new run
# on an already-active thread cancels the previous one and wipes its event log
# (``run_detached`` → ``mark_active(reset=True)``) — correct when you supersede
# your own run (steer/retry/Quick action), catastrophic the moment two people
# share a thread. See docs/multiplayer/README.md §3.3 / §5.2.
RUN_ACTOR_NAMESPACE = "runactor"
# What KIND of turn is in flight, recorded from the run's ``source`` (the string
# the executor already correlates every run by: "chat" for a person, "workflow"
# / "schedule" / "webhook" / "event" for something that fired on its own).
# Steering reads it for §QM-1's one carve-out: a human message arriving during
# an automation turn starts its OWN run rather than folding into a cron.
RUN_SOURCE_NAMESPACE = "runsource"
# The participant roster this run's authority intersection was folded over at
# run start (groups_sessions_authority.md §3). A steer is admitted only from
# somebody already inside it — see ``orchestrator.steer.is_inside_run_floor``
# for why a participant added mid-run must wait for the turn to end.
RUN_FLOOR_NAMESPACE = "runfloor"
# Cap on entries per thread stream. Every SSE frame is one entry — reasoning
# models emit one entry per token delta, so a long tool-heavy turn can run to
# tens of thousands of entries. Trimming evicts the OLDEST entries (RUN_STARTED
# + the head of the answer), which truncates both reconnect replay and the
# run-end fold that persists the turn to Postgres (audit R1) — so the cap is
# generous and env-tunable rather than tight. ~200B/entry → 50k ≈ 10MB per
# live thread, bounded by the 1h TTL.
STREAM_MAXLEN = int(os.environ.get("STREAM_RELAY_MAXLEN", "50000"))
STREAM_TTL_SECONDS = 3600  # 1 hour

#: D-RES-7 (``chat_run_continuity.md`` §4.12.8, RESUME-2b): the stream of a
#: parked run lives 24 hours after the park. A late Approve in that time goes
#: on in the same reply (case A). After it, the Approve opens a new reply.
PARKED_STREAM_TTL_SECONDS = 24 * 3600
#: The threads whose stream a park in THIS process ended, oldest first.
#: :func:`mark_inactive` keeps their 24 hours, and the next
#: :func:`mark_active` of the thread drops the entry. The park and both
#: ``mark_inactive`` calls of the run (the executor's and the drain's) run in
#: one process, so the map needs no Redis.
_PARKED_STREAMS: dict[str, None] = {}
_PARKED_STREAMS_KEEP = 1000
#: How many entries at the head of a stream :func:`parked_end_of` reads to
#: find the run's ``RUN_STARTED``. The executor sends it as its first event.
_PARKED_HEAD_SCAN = 20


# Each builder below gives a key of the wrapper, ``cc:<org>:<namespace>:<thread>``.
# Call it only inside ``organization_scope(organization_id)``: a key for an
# org that is not bound refuses to build (``TenantMismatch``).


def _stream_key(organization_id: str, thread_id: str) -> TenantKey:
    return TenantKey(organization_id, STREAM_NAMESPACE, (thread_id,))


def _active_key(organization_id: str, thread_id: str) -> TenantKey:
    return TenantKey(organization_id, ACTIVE_NAMESPACE, (thread_id,))


def _run_actor_key(organization_id: str, thread_id: str) -> TenantKey:
    return TenantKey(organization_id, RUN_ACTOR_NAMESPACE, (thread_id,))


def _run_source_key(organization_id: str, thread_id: str) -> TenantKey:
    return TenantKey(organization_id, RUN_SOURCE_NAMESPACE, (thread_id,))


def _run_floor_key(organization_id: str, thread_id: str) -> TenantKey:
    return TenantKey(organization_id, RUN_FLOOR_NAMESPACE, (thread_id,))


class SupersedeRefused(RuntimeError):
    """Raised when a run start would destroy a transcript it does not own.

    The §5.2 correctness fix has two layers and this is the inner one. The route
    (``_refuse_if_another_run_is_active``) turns the situation into a 409 with a
    product choice; this exception exists so the *destructive statement itself*
    — ``mark_active(reset=True)``, which DELETEs ``cc:stream:{thread_id}`` — is
    unreachable by a party who is not the legitimate superseder, no matter which
    call site reaches ``run_detached``.

    Defense in depth rather than belt-and-braces: ``run_detached`` has more than
    one caller (``/agent/run/stream`` and ``/copilot/chat``), and a future third
    one that forgets the route guard would otherwise re-open a silent data-loss
    bug. A guard at the route is a policy; a guard here is an invariant.
    """

    def __init__(self, thread_id: str, owner: str, actor: str) -> None:
        super().__init__(
            f"{owner} owns the run in flight on this thread; "
            f"{actor or 'an anonymous caller'} may not supersede it."
        )
        self.thread_id = thread_id
        self.owner = owner
        self.actor = actor


class ParkedStreamGone(SupersedeRefused):
    """RESUME-2b: ``start_detached(keep_stream=True)`` found no parked end.

    The stream of the parked run expired, a Stop added another end, or a new
    run reset it, after the gateway chose the same reply (case A). It raises
    BEFORE any state changes. The gateway then starts the continuation as a
    new reply (case B), under the same claim. A subclass of
    :class:`SupersedeRefused`, so a caller that knows only the parent still
    reads it as a refusal (fail closed)."""


class RunOrgMissing(SupersedeRefused):
    """Task 4348 slice 2b-1: :func:`start_detached` got no server-side org.

    A detached run with no org has no tenant for its keys, its live-run entry
    or its process record. So the start refuses as its FIRST statement,
    before any state changes, and the generator never runs. A subclass of
    :class:`SupersedeRefused`, because each caller already turns that into a
    refusal answer. Any other exception sends the run routes into the direct
    stream, and the agent would run anyway. Fence:
    ``tests/unit/test_run_org_guard.py``."""

    def __init__(self, thread_id: str, actor: str = "") -> None:
        super().__init__(thread_id, "nobody", actor)
        self.args = (
            "A detached run needs the server-side org of its caller. "
            "The caller gave none, so the run did not start.",
        )


class RunHolderFault(SupersedeRefused):
    """Task 4348 slice 2b-2a: a start could not read or write the holder
    ``cc:runowner:<thread>``.

    The holder is the one guard across processes of design G. So a fault on
    its read, or on its write in ``run_liveness.claim_run``, refuses the
    start (fail closed). A subclass of :class:`SupersedeRefused`, so each
    route already answers a refusal and never the direct stream. Fence:
    ``tests/unit/test_run_org_guard_design_g.py``."""

    def __init__(self, thread_id: str, actor: str = "") -> None:
        super().__init__(thread_id, "an unreadable run holder", actor)


def _key_org(thread_id: str, organization_id: str | None, where: str) -> str | None:
    """The org of the run keys of *thread_id*, or None (slice 2b-2b, task 4923).

    None when *organization_id* is empty or not a legal org id of the
    wrapper, or when *thread_id* is not a legal key part. The wrapper's own
    validators decide, so this module keeps no second rule. Then the caller
    touches no run key and returns its empty answer. The call logs
    ``stream_relay.no_org``, one line for each call. The line names no org,
    and it cuts the thread id to 12 characters. The org always comes from
    the server side (R5): the session, the run's own argument, or the
    process record. Never from a request field."""
    from acb_common.tenant_redis import _validated_org, _validated_parts  # noqa: PLC0415

    invalid = bool(organization_id)
    try:
        org = _validated_org(organization_id)
        _validated_parts((thread_id,))
        return org
    except (TypeError, ValueError):
        pass
    _log.warning(
        "stream_relay.no_org", thread_id=str(thread_id or "")[:12], where=where,
        invalid=invalid,
    )
    return None


# Shared, process-wide async Redis client with an internal connection pool.
# A single agent run emits hundreds of events; opening/closing a TCP connection
# per call (the old behaviour) churns ephemeral ports and can exhaust Redis
# maxclients under load.  redis.asyncio multiplexes concurrent commands over the
# pool and is safe to share across coroutines, so we create it once and never
# close it per-call (process exit tears it down).
_client: aioredis.Redis | None = None


async def _get_client() -> aioredis.Redis:
    """Return the shared pooled async Redis client (created once)."""
    global _client
    if _client is None:
        settings = get_settings()
        _client = aioredis.from_url(
            settings.redis_url,
            decode_responses=True,
            max_connections=64,
            health_check_interval=30,
        )
    return _client


#: The events that end a run's stream. A subscriber stops at either one.
_TERMINAL_EVENTS: frozenset[str] = frozenset({"RUN_FINISHED", "RUN_ERROR"})


async def _give_back_steers(thread_id: str, organization_id: str | None) -> None:
    """Before a run's terminal event lands, return the steers it never read.

    Ordered BEFORE the write on purpose: the chat reads the terminal event
    and then asks for the steer follow-up, so the durable store must already
    hold the steer when the event becomes visible (owner, 2026-10-12). One
    seam for every path that ends a run, because every one of them writes
    its terminal event here. Never raises.

    The steer store is keyed by the org (task 4348). *organization_id* is the
    caller's server-side org. With none, the bound tenant of the run is used:
    ``start_detached`` binds it from its server argument, and the auth of a
    request binds the session's org. With neither, the notes stay buffered
    for ``steer.end_of_run``, and ``steer`` logs it.
    """
    try:
        from orchestrator.steer import return_unconsumed  # noqa: PLC0415

        org = organization_id
        if not org:
            from acb_common.db import current_tenant  # noqa: PLC0415

            org = current_tenant()
        await return_unconsumed(thread_id, organization_id=org)
    except Exception:  # noqa: BLE001 — a run must end whatever happens here
        _log.warning("stream_relay.steer_give_back_failed", thread_id=thread_id[:12])


async def push_event(
    thread_id: str, event: dict[str, Any], *, organization_id: str | None,
) -> str:
    """Append a single event to the per-thread stream ``cc:<org>:stream:<t>``.

    Args:
        thread_id: Conversation thread ID.
        event:     Dict with at least ``"type"``; serialised as JSON.
        organization_id: The server-side org of the run, a required keyword.
            The steer give-back of a terminal event uses it, and ``None``
            reads the bound tenant there. With no org (or an org that is not
            legal) the event is NOT written (slice 2b-2b): the call logs
            ``stream_relay.no_org`` and answers ``""``.

    Returns:
        The Redis entry ID (e.g. ``"1719123456789-0"``), or ``""``.
    """
    org = _key_org(thread_id, organization_id, "push_event")
    if isinstance(event, dict) and event.get("type") in _TERMINAL_EVENTS:
        await _give_back_steers(thread_id, organization_id)
    if org is None:
        return ""
    r = await _tenant_client()
    with organization_scope(org):
        k = _stream_key(org, thread_id)
        # ONE round trip (slice 2b-2b): the XADD, the stream TTL and the
        # ACTIVE flag go in one pipeline of the wrapper. The TTL is pushed
        # out at each write so an active stream does not expire. The ACTIVE
        # flag is set once with ex=STREAM_TTL and, without the refresh,
        # lapses mid-run on any run longer than the TTL (easy with tool/HITL
        # budgets): subscribers then end, and a reconnect reports a running
        # agent as finished. ``xx=True``: a cancelled or finished run is
        # never resurrected by a late in-flight push.
        pipe = r.pipeline()
        pipe.xadd(
            k, {"event": json.dumps(event, default=str)},
            maxlen=STREAM_MAXLEN, approximate=True,
        )
        pipe.expire(k, STREAM_TTL_SECONDS)
        pipe.set(_active_key(org, thread_id), "1", ex=STREAM_TTL_SECONDS, xx=True)
        results = await pipe.execute()
    await _keep_holder_alive(thread_id)
    return results[0]


#: Task 4348 slice 2b-2a: when the holder of each thread last got its full
#: life, on :func:`_holder_clock`. ``run_liveness.claim_run`` and
#: :func:`_keep_holder_alive` set the entry. ``run_liveness.release_run``
#: removes it.
_HOLDER_PUSHED: dict[str, float] = {}
_HOLDER_PUSHED_KEEP = 4096
#: The holder EXPIRE goes out at most once in this many seconds for a thread.
#: The holder lives :data:`STREAM_TTL_SECONDS`, so a minute is far inside it.
HOLDER_PUSH_EVERY_SECONDS = 60.0


def _holder_clock() -> float:
    """The clock of the holder throttle. A test can put a fake one in place."""
    return time.monotonic()


def note_holder_pushed(thread_id: str) -> None:
    """Record that the holder of *thread_id* got its full life just now."""
    _HOLDER_PUSHED.pop(thread_id, None)
    _HOLDER_PUSHED[thread_id] = _holder_clock()
    while len(_HOLDER_PUSHED) > _HOLDER_PUSHED_KEEP:
        _HOLDER_PUSHED.pop(next(iter(_HOLDER_PUSHED)))


def forget_holder_pushed(thread_id: str) -> None:
    """Drop the throttle entry of *thread_id* (the run ended)."""
    _HOLDER_PUSHED.pop(thread_id, None)


async def _keep_holder_alive(thread_id: str) -> None:
    """Push out the life of a live run's holder ``cc:runowner:<thread>``.

    :func:`push_event` and :func:`touch_active` call it, after the pipeline
    that pushes out the ACTIVE flag of the run's org. The holder
    (``run_liveness.claim_run``) gets the life of the flag (task 4348 slice
    2b-1). It was set once for :data:`STREAM_TTL_SECONDS` and lapsed on a run
    of more than an hour, while the ACTIVE flag lived on. EXPIRE never makes
    a key, so a holder that ``mark_inactive`` removed stays removed, and the
    value (the process id) never changes. Fence:
    ``tests/unit/test_run_org_guard.py`` (``test_the_holder_*``).

    Slice 2b-2a: the holder EXPIRE goes out at most once in
    :data:`HOLDER_PUSH_EVERY_SECONDS` for each thread, not at each event.
    The holder is a raw class ``b`` key (design G): its value names a
    process, and it is the one guard across processes, so it has no org.
    """
    from orchestrator.run_liveness import run_owner_key

    last = _HOLDER_PUSHED.get(thread_id)
    if last is not None and _holder_clock() - last < HOLDER_PUSH_EVERY_SECONDS:
        return
    r = await _get_client()
    await r.expire(run_owner_key(thread_id), STREAM_TTL_SECONDS)
    note_holder_pushed(thread_id)
    # The record of the run in this process's ``cc:instance-runs`` gets the
    # same push (MT-1e slice 2b-2b), so a run of more than two hours keeps it
    # and the stale-holder rule never reads its live holder as absent.
    from orchestrator.run_liveness import keep_instance_runs

    await keep_instance_runs()


async def replay_events(
    thread_id: str,
    since_id: str = "0-0",
    count: int = 500,
    *,
    drain: bool = False,
    organization_id: str | None,
) -> list[dict[str, Any]]:
    """Read events from *since_id* (exclusive) to the current stream tail.

    Args:
        thread_id: Conversation thread ID.
        since_id:  Redis stream ID to start AFTER (use ``"0-0"`` for all).
        count:     Max events per Redis batch. With ``drain=False`` this is also
                   the hard cap on the total returned (single XREAD).
        drain:     When ``True``, keep reading successive batches (advancing the
                   cursor past the last-seen ID) until the stream is exhausted,
                   so the FULL run is returned regardless of length. Use this for
                   run-boundary persistence — a long reasoning stream emits one
                   Redis event per delta and can exceed any single-batch cap, so
                   without draining the tail (final answer / late tool events /
                   trailing chain-of-thought) would be silently dropped from the
                   persisted message. ``count`` still bounds each batch (memory),
                   just not the total.
        organization_id: The server-side org of the run or of the caller,
                   a required keyword. It reads ``cc:<org>:stream:<t>`` only.
                   With no org the answer is ``[]`` (slice 2b-2b), and the
                   call logs ``stream_relay.no_org``.

    Returns:
        List of parsed event dicts, oldest first.
    """
    org = _key_org(thread_id, organization_id, "replay_events")
    if org is None:
        return []
    r = await _tenant_client()
    try:
        events: list[dict[str, Any]] = []
        cursor = since_id
        while True:
            # No BLOCK argument: XREAD then returns at once when no entry
            # follows the cursor. `block=0` sent BLOCK 0, which waits
            # forever, so a read past the last entry (a missing stream, or a
            # stream of exactly `count` entries) never returned (HRD-17a).
            with organization_scope(org):
                raw = await r.xread(
                    {_stream_key(org, thread_id): cursor},
                    count=count,
                )
            if not raw:
                break

            batch = 0
            for _stream_name, entries in raw:
                for eid, fields in entries:
                    batch += 1
                    cursor = eid  # advance past this entry for the next batch
                    try:
                        evt = json.loads(fields.get("event", "{}"))
                        # Attach Redis stream ID for cursor tracking.
                        evt["_stream_id"] = eid
                        events.append(evt)
                    except (json.JSONDecodeError, TypeError):
                        _log.warning(
                            "stream_relay.bad_event",
                            thread_id=thread_id[:12],
                            eid=eid[:20],
                        )
            # Stop unless draining AND the batch was full (more may remain).
            if not drain or batch < count:
                break
        return events
    except aioredis.ResponseError:
        # Stream doesn't exist (expired or never created).
        return []
    finally:
        pass  # shared pooled client — never closed per-call


def _read_events(raw: Any) -> list[dict[str, Any]]:
    """The events of one XREAD answer, each with its ``_stream_id``. An
    entry that does not parse to an object is skipped."""
    out: list[dict[str, Any]] = []
    for _sn, entries in raw or []:
        for eid, fields in entries:
            try:
                evt = json.loads(fields.get("event", "{}"))
                evt["_stream_id"] = eid
            except (json.JSONDecodeError, TypeError):
                continue
            out.append(evt)
    return out


async def _still_same(
    same_stream: Callable[[str], Awaitable[bool]] | None, cursor: str,
) -> bool:
    """The answer of a reader's *same_stream* check (task 4838). True with no
    check."""
    return same_stream is None or await same_stream(cursor)


async def subscribe_events(
    thread_id: str,
    since_id: str = "$",
    block_ms: int = 30_000,
    *,
    same_stream: Callable[[str], Awaitable[bool]] | None = None,
    organization_id: str | None,
) -> AsyncIterator[dict[str, Any]]:
    """Subscribe to new events on the per-thread stream, blocking for up to
    *block_ms* between events.  Yields parsed event dicts as they arrive.

    Exits when the stream is marked inactive AND no new events arrive within
    *block_ms*, when a terminal event (RUN_FINISHED / RUN_ERROR) is yielded,
    or when the stream expires.

    Args:
        thread_id: Conversation thread ID.
        since_id:  Stream ID (``"$"`` = new only, ``"0"`` = all).
        block_ms:  Max milliseconds to block waiting for a new event.
        same_stream: Task 4838. Called after each read that returned
                   entries, with the cursor from before that read. False
                   ends the subscription before the entries are yielded,
                   because another run reset the stream after the reader's
                   check (the reconnect route, ``_replay_run_events``).
        organization_id: The server-side org of the run or of the caller,
                   a required keyword. It reads the keys of that org only.
                   With no org the subscription ends at once (slice 2b-2b),
                   and the call logs ``stream_relay.no_org``.

    Yields:
        Parsed event dicts with ``_stream_id`` attached.

    ⚠️ This is an async generator. No ``organization_scope`` stays open
    across a ``yield`` (slice 2b-2b, plan item 9): each read binds the org in
    its own helper and releases it before the next ``yield``. A token that
    crosses contexts falls back to ``set(None)`` in
    ``tenant_redis.release_organization``, and that would unbind the
    reader's tenant. Fence: ``tests/unit/test_run_control_tenant.py``
    (``test_subscribe_events_leaves_the_callers_binding``).
    """
    org = _key_org(thread_id, organization_id, "subscribe_events")
    if org is None:
        return
    r = await _tenant_client()

    async def _active_flag() -> Any:
        with organization_scope(org):
            return await r.get(_active_key(org, thread_id))

    async def _read(cursor: str, block: int) -> Any:
        with organization_scope(org):
            return await r.xread(
                {_stream_key(org, thread_id): cursor}, count=100, block=block,
            )

    async def _stream_there() -> Any:
        with organization_scope(org):
            return await r.exists(_stream_key(org, thread_id))

    try:
        cursor = since_id
        while True:
            # Check if the agent is still active before blocking.
            active = await _active_flag()
            if active != "1":
                # Agent finished — drain any remaining events, then exit.
                try:
                    raw = await _read(cursor, 1000)  # short block to drain tail
                    if raw and not await _still_same(same_stream, cursor):
                        return
                    for evt in _read_events(raw):
                        yield evt
                        cursor = evt["_stream_id"]
                except aioredis.ResponseError:
                    pass
                return  # stream finished

            # Block for new events.
            try:
                raw = await _read(cursor, block_ms)
                if raw and not await _still_same(same_stream, cursor):
                    return
                if raw:
                    for evt in _read_events(raw):
                        yield evt
                        cursor = evt["_stream_id"]
                        # Terminal event: the run is over — close
                        # the subscription NOW instead of blocking
                        # another XREAD cycle (the HTTP response
                        # would otherwise linger ~30s, leaving the
                        # UI "loading" and queueing new messages).
                        if evt.get("type") in (
                            "RUN_FINISHED", "RUN_ERROR",
                        ):
                            return
                else:
                    # Timeout — re-check active status next loop.
                    # If stream expired, xread returns empty; exit.
                    exists = await _stream_there()
                    if not exists:
                        return
            except aioredis.ResponseError:
                # Stream disappeared.
                return
    finally:
        pass  # shared pooled client — never closed per-call


async def mark_active(
    thread_id: str,
    *,
    reset: bool = False,
    actor: str | None = None,
    source: str | None = None,
    floor: list[str] | None = None,
    keep_run_facts: bool = False,
    organization_id: str | None,
) -> None:
    """Mark a thread's agent as currently running.

    Args:
        thread_id: Conversation thread ID.
        reset:     When True, delete any existing event stream first so the
                   stream contains ONLY the current run's events.  This
                   makes ``replay_events(since_id="0-0")`` always correct
                   for the run in progress (previous turns live in
                   Postgres, not Redis).
        actor:     Who started this run (an email).  Recorded so a later
                   caller can tell whether superseding this run would be
                   somebody destroying their OWN work or somebody else's —
                   see :func:`get_run_actor`.  Omitted/empty leaves no actor
                   recorded, which callers must treat as "unknown, allow".
        source:    The run's correlation source ("chat", "workflow",
                   "schedule", "webhook", …).  Recorded so a message arriving
                   mid-run can tell a conversation from a cron and take
                   §QM-1's automation carve-out.  See :func:`get_run_source`.
        floor:     The participant roster this run's authority intersection was
                   folded over.  Recorded so a steer from somebody who was not
                   in that fold can be refused rather than silently moving the
                   floor under a turn already executing.
        keep_run_facts: Mark the SAME run again, and leave its actor, source
                   and floor as they are. Only the executor's own call inside
                   a run passes it (``run_agent_stream``). Any other call
                   clears an omitted fact, so a new run never inherits the
                   previous run's actor (``test_concurrent_run_guard.py``).
        organization_id: The server-side org of the run, a required keyword.
                   Each key is ``cc:<org>:<namespace>:<thread>``. With no
                   org nothing is written and no holder is claimed (slice
                   2b-2b), and the call logs ``stream_relay.no_org``.

    Raises:
        RunHolderFault: the holder SET of ``run_liveness.claim_run`` failed
                   (slice 2b-2a). The start then refuses.
    """
    org = _key_org(thread_id, organization_id, "mark_active")
    if org is None:
        return
    r = await _tenant_client()
    # D-RES-7: a run on the thread ends the 24 hours of a parked stream. The
    # stream then follows the life of a live run again.
    _PARKED_STREAMS.pop(thread_id, None)
    with organization_scope(org):
        if reset:
            await r.delete(_stream_key(org, thread_id))
        await r.set(_active_key(org, thread_id), "1", ex=STREAM_TTL_SECONDS)
        # ⚠️ An omitted fact is CLEARED, except when the caller marks the
        # same run again (``keep_run_facts``). The executor makes that call
        # inside every detached run (``run_agent_stream``). Before the fix it
        # passed nothing, and deleted the actor, the source and the floor
        # that ``run_detached`` had just written. The steer floor then failed
        # open, the supersede guard never answered 409, and a cron run read as
        # a person's. Fences: ``test_chat_deploy_recovery.py::
        # test_the_executor_prologue_keeps_the_run_facts`` (same run) and
        # ``test_concurrent_run_guard.py`` (a new run inherits nothing).
        if actor:
            await r.set(_run_actor_key(org, thread_id), actor, ex=STREAM_TTL_SECONDS)
        elif not keep_run_facts:
            # A run with no known actor must not inherit the previous one's,
            # or an anonymous/internal run would look like it belongs to
            # whoever ran last and could be refused on their behalf.
            await r.delete(_run_actor_key(org, thread_id))
        # Same reasoning for both of these: a fresh run must never inherit the
        # previous one's kind or roster, or a chat turn following a cron would
        # be read as a cron, and a steer would be checked against a floor that
        # belonged to a run that has already ended.
        if source:
            await r.set(
                _run_source_key(org, thread_id), source, ex=STREAM_TTL_SECONDS,
            )
        elif not keep_run_facts:
            await r.delete(_run_source_key(org, thread_id))
        if floor:
            await r.set(
                _run_floor_key(org, thread_id),
                json.dumps(sorted({str(m) for m in floor})),
                ex=STREAM_TTL_SECONDS,
            )
        elif not keep_run_facts:
            await r.delete(_run_floor_key(org, thread_id))
    # Which PROCESS holds this run, so a run whose process died is never
    # read as live again (orchestrator.run_liveness, incident 2026-10-09).
    from orchestrator.run_liveness import claim_run  # noqa: PLC0415

    await claim_run(thread_id, organization_id=org)


async def get_run_actor(thread_id: str, *, organization_id: str | None) -> str | None:
    """Who owns the in-flight run on *thread_id*, or None if unknown.

    None means "no run, or a run we can't attribute" — never "nobody owns it".
    Callers must fail OPEN on None (allow the supersede), matching
    ``_thread_owner_ok``'s permissive contract: a Redis hiccup or a legacy run
    started before actors were recorded must not block a legitimate retry.
    *organization_id* is a required keyword. It reads
    ``cc:<org>:runactor:<thread>`` only, and with no org the answer is None.
    """
    org = _key_org(thread_id, organization_id, "get_run_actor")
    if org is None:
        return None
    try:
        r = await _tenant_client()
        with organization_scope(org):
            return await r.get(_run_actor_key(org, thread_id)) or None
    except Exception:  # attribution is advisory, never a blocker
        _log.warning("stream_relay.get_run_actor_failed", thread_id=thread_id[:12])
        return None


async def get_run_source(thread_id: str, *, organization_id: str | None) -> str:
    """The in-flight run's correlation source, or ``""`` when unknown.

    ``""`` and ``"chat"`` both mean "treat this as a conversation": an
    unattributable run must never be mistaken for a cron, because that would
    silently turn a steer into a second concurrent run.
    *organization_id* is a required keyword. With no org the answer is ``""``.
    """
    org = _key_org(thread_id, organization_id, "get_run_source")
    if org is None:
        return ""
    try:
        r = await _tenant_client()
        with organization_scope(org):
            return await r.get(_run_source_key(org, thread_id)) or ""
    except Exception:  # noqa: BLE001 — advisory, never a blocker
        _log.warning("stream_relay.get_run_source_failed",
                     thread_id=thread_id[:12])
        return ""


async def get_run_floor(thread_id: str, *, organization_id: str | None) -> list[str] | None:
    """The participant roster the in-flight run's authority was folded over.

    ``None`` means "not recorded" — a solo run, a run predating this key, or a
    Redis miss — and every caller must fail OPEN on it, matching
    :func:`get_run_actor`'s contract. *organization_id* is a required
    keyword. With no org the answer is None.
    """
    org = _key_org(thread_id, organization_id, "get_run_floor")
    if org is None:
        return None
    try:
        r = await _tenant_client()
        with organization_scope(org):
            raw = await r.get(_run_floor_key(org, thread_id))
        if not raw:
            return None
        parsed = json.loads(raw)
        return [str(m) for m in parsed] if isinstance(parsed, list) else None
    except Exception:  # noqa: BLE001
        _log.warning("stream_relay.get_run_floor_failed",
                     thread_id=thread_id[:12])
        return None


async def mark_inactive(thread_id: str, *, organization_id: str | None) -> None:
    """Mark a thread's agent as finished.

    *organization_id* is the org of the run or of the caller, a required
    keyword. It deletes the keys of that org only. With no org it touches
    nothing, the holder too (slice 2b-2b), and logs ``stream_relay.no_org``.
    """
    org = _key_org(thread_id, organization_id, "mark_inactive")
    if org is None:
        return
    r = await _tenant_client()
    with organization_scope(org):
        await r.delete(_active_key(org, thread_id))
        # Drop the actor with the active flag: a finished run has no owner, so
        # the next caller must not be refused against a stale one.
        await r.delete(_run_actor_key(org, thread_id))
        # Kind and roster are facts about a RUN, not about a thread — a
        # finished run must not lend either to whatever starts next.
        await r.delete(_run_source_key(org, thread_id))
        await r.delete(_run_floor_key(org, thread_id))
    from orchestrator.run_liveness import release_run  # noqa: PLC0415

    await release_run(thread_id)
    # Also refresh the stream TTL so late reconnectors can still replay.
    # D-RES-7: a stream that a park ended keeps its 24 hours. The run
    # calls this twice after a park (the executor, then the drain), so
    # each call must keep it.
    with organization_scope(org):
        await r.expire(_stream_key(org, thread_id), _stream_ttl(thread_id))


def _stream_ttl(thread_id: str) -> int:
    """The life of *thread_id*'s stream after its run ends: 24 hours when a
    park in this process ended it (D-RES-7), else :data:`STREAM_TTL_SECONDS`."""
    return PARKED_STREAM_TTL_SECONDS if thread_id in _PARKED_STREAMS else STREAM_TTL_SECONDS


async def keep_parked_stream(thread_id: str, *, organization_id: str | None) -> None:
    """D-RES-7 (RESUME-2b): a park ended the stream of *thread_id*, so it
    lives :data:`PARKED_STREAM_TTL_SECONDS`.

    ``orchestrator.pending_ask.park`` is the one caller, right after it sends
    the parked ``RUN_FINISHED``, and only when ``CHAT_RESUME_ORGS`` and
    ``CHAT_LATE_APPROVE_ORGS`` both name the org of the run. The map keeps
    the thread, so the two :func:`mark_inactive` calls that follow keep the
    24 hours too. The next :func:`mark_active` of the thread ends it. A Redis
    fault raises, and the caller suppresses it. Fences:
    ``tests/unit/test_resume_continuation.py``,
    ``tests/unit/test_resume_continuation_r8.py`` (R8). *organization_id*
    is the org of the run, a required keyword. With no org it touches
    nothing (slice 2b-2b)."""
    if not thread_id:
        return
    org = _key_org(thread_id, organization_id, "keep_parked_stream")
    if org is None:
        return
    _PARKED_STREAMS.pop(thread_id, None)
    _PARKED_STREAMS[thread_id] = None
    while len(_PARKED_STREAMS) > _PARKED_STREAMS_KEEP:
        _PARKED_STREAMS.pop(next(iter(_PARKED_STREAMS)))
    r = await _tenant_client()
    with organization_scope(org):
        await r.expire(_stream_key(org, thread_id), PARKED_STREAM_TTL_SECONDS)


def _event_of(fields: Any) -> dict[str, Any]:
    """The event of one stream entry, or ``{}``."""
    try:
        evt = json.loads((fields or {}).get("event", "{}"))
    except (json.JSONDecodeError, TypeError, AttributeError):
        return {}
    return evt if isinstance(evt, dict) else {}


async def parked_end_of(
    thread_id: str, run_id: str, *, organization_id: str | None,
) -> str | None:
    """The entry id of the parked ``RUN_FINISHED`` of run *run_id*, when it
    is the LAST entry of *thread_id*'s stream (RESUME-2b), else None.

    Case A goes on in this stream only when both hold. The last entry is a
    ``RUN_FINISHED`` with ``parked: true``, so no Stop, no new run and no
    other end came after the park. The head holds part one's own start
    (:func:`part_one_at_head`), so the stream is the parked run's own and no
    trim took part one. A stream that expired, a trimmed head, and each other
    shape give None. The two reads cost O(1) and
    O(:data:`_PARKED_HEAD_SCAN`). A Redis fault raises. *organization_id*
    is a required keyword. It reads ``cc:<org>:stream:<t>`` only, and with
    no org the answer is None. A parked stream of the old raw key is not
    read (slice 2b-2b): its late Approve opens a new reply (case B)."""
    if not thread_id or not run_id:
        return None
    org = _key_org(thread_id, organization_id, "parked_end_of")
    if org is None:
        return None
    r = await _tenant_client()
    with organization_scope(org):
        key = _stream_key(org, thread_id)
        tail = await r.xrevrange(key, count=1)
        if not tail:
            return None
        end_id, end_fields = tail[0]
        end = _event_of(end_fields)
        if end.get("type") != "RUN_FINISHED" or end.get("parked") is not True:
            return None
        head = [
            _event_of(fields)
            for _eid, fields in await r.xrange(key, count=_PARKED_HEAD_SCAN)
        ]
    return str(end_id) if part_one_at_head(head, run_id) else None


def part_one_at_head(events: list[dict[str, Any]], run_id: str) -> bool:
    """True when the first ``RUN_STARTED`` in the head of *events* is part
    one's own start: the run *run_id*, with no ``resumed`` mark (RESUME-2b,
    review round 2, P2-a).

    A continuation of case A keeps the run id, and the executor marks its
    start ``resumed``. So a head whose first start carries the mark lost part
    one to a trim. The head is the first :data:`_PARKED_HEAD_SCAN` events.
    ``parked_end_of`` and ``gateway.chat_fold.same_reply_events`` both ask
    this one rule."""
    for evt in events[:_PARKED_HEAD_SCAN]:
        if evt.get("type") == "RUN_STARTED":
            return bool(run_id) and str(evt.get("runId") or "") == run_id \
                and evt.get("resumed") is not True
    return False


async def stream_head_ms(thread_id: str, *, organization_id: str | None) -> int | None:
    """The start of the run in *thread_id*'s stream, in epoch ms, or None.

    RESUME-2d (D-RES-10, ``chat_run_continuity.md`` §4.12.7). Each run
    resets the stream (``mark_active(reset=True)``), and a continuation of
    case A keeps the run id and the stream. So one stream holds one run, and
    the id of its first entry (``<ms>-<seq>``) gives the start of the run.
    The clock is the clock of the Redis server. ``None`` means no stream, or
    an entry id of another shape. ⚠️ ``STREAM_MAXLEN`` trims the oldest
    entries of a very long run. The first entry that stays is then later than
    the true start. One read, O(1). A Redis fault raises. *organization_id*
    is a required keyword. It reads ``cc:<org>:stream:<t>`` only, so a
    stream of another org is never the caller's head. With no org the
    answer is None.
    """
    org = _key_org(thread_id, organization_id, "stream_head_ms")
    if org is None:
        return None
    r = await _tenant_client()
    with organization_scope(org):
        head = await r.xrange(_stream_key(org, thread_id), count=1)
    if not head:
        return None
    ms, _, _seq = str(head[0][0]).partition("-")
    return int(ms) if ms.isdigit() else None


async def is_active(thread_id: str, *, organization_id: str | None) -> bool:
    """Check whether an agent is still running for *thread_id*.

    *organization_id* is the caller's server-side org, a required keyword.
    It reads ``cc:<org>:active:<t>`` only: a run of another org reads False
    here (slice 2b-2b). The holder of design G (``run_liveness``) is the
    guard across orgs. With no org the answer is False. A Redis fault raises.
    """
    org = _key_org(thread_id, organization_id, "is_active")
    if org is None:
        return False
    r = await _tenant_client()
    with organization_scope(org):
        val = await r.get(_active_key(org, thread_id))
    return val == "1"


async def touch_active(thread_id: str, *, organization_id: str | None) -> None:
    """Refresh the ACTIVE flag + stream TTL WITHOUT pushing an event.

    ``push_event`` refreshes both on every write, but a run parked on a HITL
    question pushes nothing for up to the whole ask_user budget (3600s == the
    TTL), so the flag lapsed mid-park: live subscribers terminated and
    reconnect reported the still-parked run as finished, clearing the question
    card (audit R3). HITL waits heartbeat through here instead. ``xx=True`` so
    a finished/cancelled run is never resurrected. Best-effort. The holder
    ``cc:runowner`` gets the same life (:func:`_keep_holder_alive`, task 4348
    slice 2b-1). *organization_id* is the org of the run, a required keyword.
    The ACTIVE SET and the stream EXPIRE go in one pipeline of the wrapper.
    With no org it touches nothing (slice 2b-2b).
    """
    org = _key_org(thread_id, organization_id, "touch_active")
    if org is None:
        return
    try:
        r = await _tenant_client()
        with organization_scope(org):
            pipe = r.pipeline()
            pipe.set(_active_key(org, thread_id), "1", ex=STREAM_TTL_SECONDS, xx=True)
            pipe.expire(_stream_key(org, thread_id), STREAM_TTL_SECONDS)
            await pipe.execute()
        await _keep_holder_alive(thread_id)
    except Exception:  # noqa: BLE001 — heartbeat must never break a wait
        _log.warning("stream_relay.touch_active_failed", thread_id=thread_id[:12])


# ---------------------------------------------------------------------------
# The live-run index: which runs are in flight, PER ORGANIZATION
# ---------------------------------------------------------------------------
#
# ``GET /chat/active-sessions`` used to SCAN ``cc:active:*``. That key carries
# no tenant, so the scan listed the live thread ids of EVERY organization, and
# the route's "no session row yet" fallback then handed them to the caller: the
# other org's ``chat_session`` row is invisible under FORCE RLS, so it looked
# like a row that did not exist yet. The scan was also O(every key in Redis),
# every 5 s, per open chat surface.
#
# This index replaces the scan. It is ONE hash per organization, built through
# the tenant-prefix wrapper (``acb_common.tenant_redis``, R5c), so the key is
# ``cc:<org>:liveruns`` and a key without a tenant cannot be built:
#
#     field = thread_id
#     value = {"actor": <email or "">, "startedAt": <ISO-8601>, "token": <run>}
#
# The org of a run is therefore WHICH HASH it is in, written at run start from
# the server-side ``organization_id`` (never from the payload, R11). The actor
# is recorded HERE and not read from ``cc:runactor``, because the executor's own
# ``mark_active(thread_id)`` call used to clear ``cc:runactor`` mid-run. That
# call keeps it now (``mark_active`` clears only on ``reset=True``), and the
# index still records its own copy.
#
# Why per organization and not per member: a shared room shows the green dot to
# every participant, and the run belongs to only one of them. A per-member set
# cannot answer "which live runs may this member SEE"; the org hash can, and
# Postgres (``SESSION_VISIBLE_SQL`` under RLS) answers the rest.
#
# Liveness stays with ``cc:active:{tid}``. A field whose flag is gone is a run
# that ended without its ``finally`` (a crash, a restart), and the reader prunes
# it. The hash TTL only bounds that garbage. It is twice the stream TTL, so a
# run parked on a HITL question for the whole ask_user budget, which pushes no
# event, still outlives one TTL from its last refresh.
#
# Fence (R7): ``tests/unit/test_active_sessions_tenant.py``.

LIVE_RUNS_NAMESPACE = "liveruns"
LIVE_RUNS_TTL_SECONDS = 2 * STREAM_TTL_SECONDS
#: The run cap's reservations (WS-51 D-3, ``orchestrator.run_cap``):
#: ``cc:<org>:runslots``, thread id -> ``{actor, at}``. A run that registers
#: in the live-run index drops its reservation, because the index entry now
#: holds its slot.
RUN_SLOTS_NAMESPACE = "runslots"


def _live_runs_key(organization_id: str):
    """``cc:<org>:liveruns``. Call only inside ``organization_scope(org)``.

    The key refuses to build when *organization_id* is not the bound tenant.
    """
    from acb_common.tenant_redis import TenantKey  # noqa: PLC0415

    return TenantKey(organization_id, LIVE_RUNS_NAMESPACE)


async def _tenant_client():
    """The relay's pooled client, behind the tenant-prefix wrapper.

    Each class ``a`` run key goes through it since slice 2b-2b (task 4923).
    It wraps the relay pool of 64 (:func:`_get_client`), not the pool of 16
    of ``get_tenant_redis()``: each owned run holds one pub/sub connection,
    and each live reader holds one ``XREAD BLOCK``."""
    from acb_common.tenant_redis import TenantRedis  # noqa: PLC0415

    return TenantRedis(await _get_client())


async def register_live_run(
    thread_id: str,
    *,
    organization_id: str | None,
    actor: str | None,
    token: str,
    run_id: str | None = None,
    keep_run_facts: bool = False,
    message_id: str | None = None,
) -> None:
    """Record a starting run in its organization's live-run index.

    *organization_id* and *actor* come from the authenticated session, server
    side. With no organization nothing is written, so the run is never listed.
    That is the fail-closed answer, because a run with no org has no tenant to
    be listed under. Best-effort: Redis trouble never blocks a run.

    *run_id* is the run's own id (the gateway's ``run_id``, which the executor
    also uses). The entry carries it as ``runId``: the browser keys a run by it
    (``lib/runStatus.ts`` ``runKeyOf``, chat_run_continuity.md §4.10).

    *keep_run_facts*: the SAME run registers again (the executor, after
    ``run_detached``). The token is replaced, so the executor's ``finally``
    removes its own entry, but ``startedAt`` and ``runId`` stay as the first
    register wrote them. A ``startedAt`` that moved mid-run read as a NEW run
    in the browser (re-review of #1171). An entry of ANOTHER run (its
    ``runId`` differs) is never kept.

    *message_id* (RESUME-3d): the reply row of a continuation run. Only the
    continuation start of RESUME-2a gives it (``start_detached``). The entry
    carries it as ``messageId``, so a tab that did not get the 200 replays
    the run into that row. A plain run gives none, and its entry stays as
    before. A re-register of the same run keeps it.
    """
    if not organization_id or not thread_id:
        return
    try:
        from datetime import UTC, datetime

        from acb_common.tenant_redis import (  # noqa: PLC0415
            TenantKey,
            organization_scope,
        )

        with organization_scope(organization_id):
            r = await _tenant_client()
            k = _live_runs_key(organization_id)
            started = datetime.now(UTC).isoformat()
            rid = (run_id or "").strip() or None
            mid = (message_id or "").strip() or None
            if keep_run_facts:
                held: dict = {}
                with contextlib.suppress(Exception):
                    raw = await r.hget(k, thread_id)
                    held = json.loads(raw) if raw else {}
                    if not isinstance(held, dict):
                        held = {}
                held_rid = held.get("runId") or None
                if held and (held_rid is None or rid is None or held_rid == rid):
                    started = str(held.get("startedAt") or started)
                    rid = held_rid or rid
                    held_mid = held.get("messageId")
                    if mid is None and isinstance(held_mid, str) and held_mid:
                        mid = held_mid
            fields: dict = {
                "actor": (actor or "").strip().lower(),
                "startedAt": started,
                "token": token,
            }
            if rid:
                fields["runId"] = rid
            if mid:
                fields["messageId"] = mid
            await r.hset(k, thread_id, json.dumps(fields))
            await r.expire(k, LIVE_RUNS_TTL_SECONDS)
            # The run cap's reservation for this thread is done: the entry
            # above holds the slot now (orchestrator.run_cap).
            await r.hdel(TenantKey(organization_id, RUN_SLOTS_NAMESPACE), thread_id)
    except Exception:  # noqa: BLE001 — the index is advisory, never a blocker
        _log.warning("stream_relay.register_live_run_failed",
                     thread_id=thread_id[:12])


async def drop_run_slot(organization_id: str | None, thread_id: str) -> None:
    """Remove the run cap's reservation for *thread_id*. Best-effort."""
    if not organization_id or not thread_id:
        return
    try:
        from acb_common.tenant_redis import TenantKey, organization_scope  # noqa: PLC0415

        with organization_scope(organization_id):
            r = await _tenant_client()
            await r.hdel(TenantKey(organization_id, RUN_SLOTS_NAMESPACE), thread_id)
    except Exception:  # noqa: BLE001
        _log.warning("stream_relay.drop_run_slot_failed", thread_id=thread_id[:12])


async def unregister_live_run(
    thread_id: str, *, organization_id: str | None, token: str,
) -> None:
    """Remove a finished run from the index, ONLY if the entry is still its own.

    A superseded run's ``finally`` can run after the new run registered. The
    token check stops it from deleting the new run's entry.
    """
    if not organization_id or not thread_id:
        return
    try:
        from acb_common.tenant_redis import organization_scope  # noqa: PLC0415

        with organization_scope(organization_id):
            r = await _tenant_client()
            k = _live_runs_key(organization_id)
            raw = await r.hget(k, thread_id)
            if raw is None:
                return
            try:
                held = json.loads(raw).get("token")
            except (json.JSONDecodeError, TypeError, AttributeError):
                held = None
            if held == token:
                await r.hdel(k, thread_id)
    except Exception:  # noqa: BLE001
        _log.warning("stream_relay.unregister_live_run_failed",
                     thread_id=thread_id[:12])


async def refresh_live_runs(organization_id: str | None) -> None:
    """Push the index's TTL out again. A long run calls this as it streams."""
    if not organization_id:
        return
    try:
        from acb_common.tenant_redis import organization_scope  # noqa: PLC0415

        with organization_scope(organization_id):
            r = await _tenant_client()
            await r.expire(_live_runs_key(organization_id), LIVE_RUNS_TTL_SECONDS)
    except Exception:  # noqa: BLE001
        pass


async def list_live_runs(organization_id: str) -> list[dict[str, str]]:
    """The live runs of ONE organization: ``threadId``, ``actor``, ``startedAt``, ``runId``.

    An entry of a continuation run also gives ``messageId``, its reply row
    (RESUME-3d). Every other entry has no such key. The caller decides who
    may read it (``routes/chat.py`` ``list_active_sessions``).

    Reads one hash. It never scans the keyspace. A field whose ``cc:active``
    flag is gone is pruned and left out. Raises on a Redis error, so the caller
    can tell "no runs" from "could not ask".
    """
    out: list[dict[str, str]] = []
    with organization_scope(organization_id):
        r = await _tenant_client()
        k = _live_runs_key(organization_id)
        entries = await r.hgetall(k) or {}
        dead: list[str] = []
        for tid, raw in entries.items():
            if not tid:
                continue
            # The org's own ACTIVE flag (slice 2b-2b). A field of a thread
            # id that is not a legal key part reads as dead.
            try:
                flag = await r.get(_active_key(organization_id, tid))
            except ValueError:
                flag = None
            if flag != "1":
                dead.append(tid)
                continue
            try:
                meta = json.loads(raw) if raw else {}
                if not isinstance(meta, dict):
                    meta = {}
            except (json.JSONDecodeError, TypeError):
                meta = {}
            entry = {
                "threadId": tid,
                "actor": str(meta.get("actor") or ""),
                "startedAt": str(meta.get("startedAt") or ""),
                "runId": str(meta.get("runId") or ""),
            }
            mid = meta.get("messageId")
            if isinstance(mid, str) and mid:
                entry["messageId"] = mid
            out.append(entry)
        if dead:
            with contextlib.suppress(Exception):
                await r.hdel(k, *dead)
    return out


# ---------------------------------------------------------------------------
# The org mark of an ended run's stream (task 4838)
# ---------------------------------------------------------------------------
#
# Before slice 2b-2b, the run stream ``cc:stream:<thread>`` carried no tenant,
# so the mark kept the org of an ended run's stream:
# ``cc:<org>:runstream:<thread>``, through the tenant-prefix wrapper. Its value
# is the id (ms) of the head entry of the stream. That was the narrow fix of
# the read leak of task 4838. Since slice 2b-2b (task 4923) the stream is
# ``cc:<org>:stream:<thread>``, so only the caller's org can write the stream
# that the caller reads, and ``run_liveness.stream_read_check`` reads no mark.
# The writes stay for one release. Slice 2b-3 (task 4924) deletes the mark,
# its writes and :func:`stream_marked_by`, which has no production caller now.

RUN_STREAM_NAMESPACE = "runstream"
#: The mark outlives its stream by this margin, so the stream never reads as
#: unmarked while it lives.
STREAM_MARK_GRACE_SECONDS = 60


async def mark_stream_org(
    thread_id: str, organization_id: str | None, *, only_head: int | None = None,
) -> int | None:
    """Mark the stream of *thread_id* as the stream of *organization_id*.
    Returns the head (ms) that the mark names, or None when nothing is
    written.

    The drain task of :func:`start_detached` calls it while the run streams,
    and again as the run ends, before :func:`mark_inactive`. The last call
    sets the life of the mark from the life of the stream (24 hours after a
    park). The org is the server-side org of the run (R5). With no org, or no
    stream, nothing is written. Best-effort: a fault only logs, and the
    stream then fails closed for every reader on a thread with no row.

    *only_head* (review of task 4838, P2): the head that this run marked
    first. A drain gives it on each later call, so a drain that outlives a
    reset never puts its org on the next run's stream. A head that differs
    writes nothing. ⚠️ A trim of ``STREAM_MAXLEN`` also moves the head, so a
    run of more than ``STREAM_MAXLEN`` events keeps its first mark, and its
    stream fails closed after the run on a thread with no row.
    """
    if not organization_id or not thread_id:
        return None
    try:
        head = await stream_head_ms(thread_id, organization_id=organization_id)
        if head is None or (only_head is not None and head != only_head):
            return None
        from acb_common.tenant_redis import TenantKey, organization_scope

        with organization_scope(organization_id):
            r = await _tenant_client()
            await r.set(
                TenantKey(organization_id, RUN_STREAM_NAMESPACE, (thread_id,)),
                str(head),
                ex=_stream_ttl(thread_id) + STREAM_MARK_GRACE_SECONDS,
            )
    except Exception:  # never fail a run, or its finally
        _log.warning("stream_relay.mark_stream_org_failed", thread_id=thread_id[:12])
        return None
    return head


class _StreamOrgMark:
    """The org mark that ONE drain of :func:`start_detached` writes (task
    4838, review P2).

    :meth:`tick` runs at each line of the run. It marks once a second until
    the stream has a head, then once a minute. :meth:`end` marks once more
    as the run ends, so the mark lives as long as the stream (24 hours after
    a park). Both write only while *owns* says this drain still holds the
    thread (its token in ``_RUN_TOKENS``), and only the head that the drain
    marked first. So a drain that outlives a reset never puts its org on the
    next run's stream. Fences: ``tests/unit/test_run_control_tenant.py``
    (``test_a_drain_that_lost_its_thread_*``).
    """

    def __init__(
        self, thread_id: str, organization_id: str | None, owns: Callable[[], bool],
    ) -> None:
        self.thread_id = thread_id
        self.organization_id = organization_id
        self.owns = owns
        self.head: int | None = None
        self.tried = float("-inf")

    def _may(self) -> bool:
        return bool(self.organization_id) and self.owns()

    async def tick(self, now: float) -> None:
        if not self._may() or now - self.tried < (60 if self.head is not None else 1):
            return
        self.tried = now
        written = await mark_stream_org(
            self.thread_id, self.organization_id, only_head=self.head,
        )
        if self.head is None:
            self.head = written

    async def end(self) -> None:
        if self._may():
            await mark_stream_org(
                self.thread_id, self.organization_id, only_head=self.head,
            )


async def stream_marked_by(organization_id: str, thread_id: str, head: int) -> bool:
    """True when *organization_id* marked the stream of *thread_id* whose
    head entry is *head* (ms). One GET through the tenant-prefix wrapper.
    Raises on a Redis error, so the caller can tell "not marked" from "could
    not ask". No production caller since slice 2b-2b. Slice 2b-3 deletes
    it."""
    from acb_common.tenant_redis import TenantKey, organization_scope

    with organization_scope(organization_id):
        r = await _tenant_client()
        mark = await r.get(TenantKey(organization_id, RUN_STREAM_NAMESPACE, (thread_id,)))
    if isinstance(mark, bytes):
        mark = mark.decode()
    return mark is not None and str(mark) == str(head)


# ---------------------------------------------------------------------------
# The live step of a run (WS-51 S3)
# ---------------------------------------------------------------------------
#
# The activity panel shows "Running · 2 min · <step>". The step is read from the
# TAIL of the run's own stream: one XREVRANGE with a small COUNT, never the whole
# stream and never a new key. The caller reads it only for a thread that it has
# already shown the member may see.
#
# ⚠️ The step comes ONLY from a tool NAME or a fixed label (review of #815). The
# text of a progress update, a result or an argument is never used. A Copilot
# partial result with no tool id becomes a PROGRESS_UPDATE that carries raw
# tool OUTPUT, for example lines of a `.env` file from a shell tool, and every
# member of the room would see it. A tool name must also look like an
# identifier, so a free-text "intent" name is not shown either.
#
# The step is plain text. `plain_step` takes out tags, angle brackets and
# control characters, folds whitespace and caps the length. The browser draws
# it as a text node, never as HTML. The route reads the step only when the
# browser asks (`?steps=1`, while the panel is open), so the 5 s badge poll
# reads no stream at all.
#
# Fence (R7): ``tests/unit/test_run_last_step.py``.

LAST_STEP_MAX_CHARS = 60
#: The newest events read from the stream. A long reply pushes many text
#: deltas, so a small window answers "Writing a reply" and stays cheap.
LAST_STEP_SCAN = 12

_TAG_RE = re.compile(r"<[^>]*>")
#: Bidi marks and zero-width characters: a label must not hide or reorder text.
_INVISIBLE_RE = re.compile("[​-‏‪-‮⁠-⁤﻿]")


def plain_step(text: Any, limit: int = LAST_STEP_MAX_CHARS) -> str | None:
    """*text* as one short line of plain text, or None when nothing is left."""
    if not isinstance(text, str):
        return None
    s = _INVISIBLE_RE.sub("", _TAG_RE.sub(" ", text))
    s = "".join(" " if (ord(c) < 32 or ord(c) == 127 or c in "<>") else c for c in s)
    s = " ".join(s.split())
    if not s:
        return None
    if len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return s


#: A tool name is an identifier: letters, digits and ``_ - . :``, no spaces.
_TOOL_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,79}$")
#: An MCP tool name carries its server: ``mcp__github__list_issues`` or
#: ``mcp_github_list_issues``. The server is not a step.
_MCP_PREFIX_RE = re.compile(r"^mcp(?:__[A-Za-z0-9-]+__|_[A-Za-z0-9-]+_)")

#: The fixed labels. Nothing else but a tool name reaches the step.
STEP_WRITING = "Writing a reply"
STEP_THINKING = "Thinking"


def tool_step(name: Any) -> str | None:
    """A tool NAME as a short label: ``search_tasks`` → ``Search tasks``.

    None for anything that is not an identifier, so free text never passes.
    """
    if not isinstance(name, str):
        return None
    name = name.strip()
    if not _TOOL_NAME_RE.match(name) or name == "tool":
        return None
    name = _MCP_PREFIX_RE.sub("", name) or name
    words = " ".join(re.split(r"[_.:-]+", name)).strip()
    if not words:
        return None
    return plain_step(words[:1].upper() + words[1:])


#: CSY-10 (``chat_connected_systems.md`` §3.8): the most characters of a server
#: label in a step. The whole step still caps at ``LAST_STEP_MAX_CHARS``.
SERVER_LABEL_MAX_CHARS = 24


def mcp_tool_step(ev: dict[str, Any]) -> str | None:
    """``<server label>: <tool in words>`` for a tool start that the server
    stamped with ``mcp`` (``event_translator.function_call_events``).

    The label is the registry row's label, and the words come from the tool
    NAME. The stamp holds no argument and no result, and this reads none. The
    name must still start with the stamped server, so a wrong stamp is no step.
    None gives the caller the plain :func:`tool_step`.
    """
    from orchestrator.event_translator import mcp_server_of

    stamp = ev.get("mcp")
    name = ev.get("toolCallName")
    if not isinstance(stamp, dict) or not isinstance(name, str):
        return None
    server, label = stamp.get("server"), stamp.get("label")
    if not isinstance(server, str) or not isinstance(label, str):
        return None
    name = name.strip()
    if not _TOOL_NAME_RE.match(name) or name == "tool":
        return None
    found = mcp_server_of(name, {server: label})
    shown = plain_step(label, SERVER_LABEL_MAX_CHARS)
    if not found or not shown:
        return None
    return plain_step(f"{shown}: {found[2]}")


def step_from_events(events: list[dict[str, Any]]) -> str | None:
    """The latest step in *events*, which are NEWEST FIRST.

    The first event that names a step wins. A tool start gives its tool name
    as a label (an MCP tool also gives its server's label, CSY-10), a text
    delta gives "Writing a reply" and a thinking delta gives "Thinking". A
    progress update, a result, an argument and every other event are skipped,
    because their TEXT can be tool output.
    """
    for ev in events:
        if not isinstance(ev, dict):
            continue
        kind = ev.get("type")
        if kind in ("TOOL_CALL_START", "SUB_AGENT_TOOL_CALL_START"):
            step = mcp_tool_step(ev) or tool_step(ev.get("toolCallName"))
            if step:
                return step
        elif kind in ("TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT"):
            return STEP_WRITING
        elif kind == "THINKING_TEXT_MESSAGE_CONTENT":
            return STEP_THINKING
    return None


async def latest_step(thread_id: str, *, organization_id: str | None) -> str | None:
    """The live step of *thread_id*, from the tail of its stream. Best-effort.

    *organization_id* is a required keyword. It reads the stream of that org
    only, and with no org the answer is None (slice 2b-2b)."""
    if not thread_id:
        return None
    org = _key_org(thread_id, organization_id, "latest_step")
    if org is None:
        return None
    try:
        r = await _tenant_client()
        with organization_scope(org):
            entries = await r.xrevrange(
                _stream_key(org, thread_id), "+", "-", count=LAST_STEP_SCAN,
            )
    except Exception:  # noqa: BLE001 — a missing step never fails the list
        return None
    events: list[dict[str, Any]] = []
    for entry in entries or []:
        try:
            _eid, fields = entry
            raw = fields.get("event") if isinstance(fields, dict) else None
            ev = json.loads(raw) if raw else None
        except (ValueError, TypeError, AttributeError):
            continue
        if isinstance(ev, dict):
            events.append(ev)
    return step_from_events(events)


async def stream_head(
    thread_id: str, count: int = 5, *, organization_id: str | None,
) -> list[dict[str, Any]]:
    """The first *count* events of the thread's stream, oldest first.

    ONE ``XRANGE``, which never blocks. A missing stream gives ``[]``. The
    send-once check (``orchestrator.send_once``, HRD-17a) reads the
    ``RUN_STARTED`` of the run that the stream holds here. *organization_id*
    is a required keyword. With no org the answer is ``[]`` (slice 2b-2b).
    """
    org = _key_org(thread_id, organization_id, "stream_head")
    if org is None:
        return []
    r = await _tenant_client()
    try:
        with organization_scope(org):
            entries = await r.xrange(_stream_key(org, thread_id), "-", "+", count=count)
    except aioredis.ResponseError:
        return []
    events: list[dict[str, Any]] = []
    for eid, fields in entries or []:
        try:
            evt = json.loads(fields.get("event", "{}"))
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(evt, dict):
            evt["_stream_id"] = eid
            events.append(evt)
    return events


async def stream_exists(thread_id: str, *, organization_id: str | None) -> bool:
    """Check whether the event stream still exists (not expired).

    *organization_id* is a required keyword. With no org the answer is
    False (slice 2b-2b)."""
    org = _key_org(thread_id, organization_id, "stream_exists")
    if org is None:
        return False
    r = await _tenant_client()
    with organization_scope(org):
        return bool(await r.exists(_stream_key(org, thread_id)))


async def push_sse_event(
    thread_id: str, sse_line: str, *, organization_id: str | None,
) -> str:
    """Parse an SSE frame and push the JSON payload to the per-thread stream.

    Handles both bare ``data: {...}\\n\\n`` frames (executor format) and
    multi-line frames such as ``event: X\\ndata: {...}\\n\\n`` (AG-UI
    ``EventEncoder`` format).

    Returns the Redis entry ID, or ``""`` if the frame couldn't be parsed.
    *organization_id* is the org of the run, a required keyword (task 4348
    slice 2b-2a). :func:`push_event` logs a missing org.
    """
    raw = ""
    for part in sse_line.split("\n"):
        part = part.strip()
        if part.startswith("data:"):
            raw = part[5:].strip()
            break
    if not raw:
        return ""
    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        return ""
    return await push_event(thread_id, event, organization_id=organization_id)


# ---------------------------------------------------------------------------
# Cross-worker control bus (P1-2) — deliver cancel / HITL-answer commands to
# the worker that actually owns a run
# ---------------------------------------------------------------------------
#
# A run's asyncio task and its ask_user Future live in ONE worker's process.
# Control commands (Stop → cancel_run, respond-input → resolve_user_input)
# arrive over HTTP and may land on a DIFFERENT worker.  The in-process lookup
# then misses and the command silently no-ops: the run keeps burning tokens, or
# the user's HITL answer is dropped and the agent times out.
#
# Fix: a thin Redis pub/sub bus.  The owning worker registers a LOCAL handler
# (which resolves its own Future / cancels its own task) and subscribes to a
# per-thread control channel.  A command tries the local handler first (same
# worker → no round-trip); on a miss it is PUBLISHED, and the owning worker's
# subscriber applies it.  Best-effort and idempotent: a command for a
# finished/unknown run is a harmless no-op on every worker.

#: The control channel of a run, ``cc:<org>:control:<thread>`` (slice 2b-2b).
#: A listener of org A subscribes to its own org's channel only, so a publish
#: of org B never reaches it.
CONTROL_NAMESPACE = "control"
#: The ack key stays raw (class ``b``): a random id of one command that holds
#: "1" for 60 s. It names no org, no member and no thread.
CONTROL_ACK_PREFIX = "cc:ctrl-ack"
# How long a dispatcher waits for the owning worker to acknowledge a relayed
# command before reporting failure. Redis pub/sub is fire-and-forget: without
# the ack, an answer/cancel published into the subscribe race (or after the
# owning worker restarted) was silently lost while the API reported success —
# the HITL card cleared and the agent stayed parked for the full budget
# (audit R2).
CONTROL_ACK_TIMEOUT = float(os.environ.get("CONTROL_ACK_TIMEOUT_SECONDS", "2.0"))


def _control_channel(organization_id: str, thread_id: str) -> TenantKey:
    """``cc:<org>:control:<thread>``. Build it with the org bound."""
    return TenantKey(organization_id, CONTROL_NAMESPACE, (thread_id,))


def _ack_key(ack_id: str) -> str:
    return f"{CONTROL_ACK_PREFIX}:{ack_id}"


async def _write_control_ack(ack_id: str) -> None:
    """Record that a relayed control command was applied (owner side)."""
    try:
        r = await _get_client()
        await r.set(_ack_key(ack_id), "1", ex=60)
    except Exception:  # noqa: BLE001 — ack is confirmation, never a blocker
        _log.warning("stream_relay.control_ack_write_failed", ack_id=ack_id[:12])


async def wait_control_ack(
    ack_id: str, timeout: float = CONTROL_ACK_TIMEOUT,
) -> bool:
    """Poll for the owner's ack of a relayed command (dispatcher side)."""
    try:
        r = await _get_client()
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            if await r.get(_ack_key(ack_id)):
                with contextlib.suppress(Exception):
                    await r.delete(_ack_key(ack_id))
                return True
            if asyncio.get_running_loop().time() >= deadline:
                return False
            await asyncio.sleep(0.05)
    except Exception:  # noqa: BLE001
        return False


# thread_id → {cmd → (applier, org)}.  Present only on the worker that owns
# the run. Each applier takes the command dict and returns True if it acted on
# it. Keyed by command so independent subsystems (run cancel in stream_relay,
# HITL answer in executor) each register their own without clobbering the
# other. The org is the server-side org of the run that registered the
# applier (task 4348 slice 2b-1). A command applies only when it carries that
# same org (:func:`_apply_control_local`).
_LOCAL_CONTROL_HANDLERS: dict[str, dict[str, tuple["Any", str | None]]] = {}
# thread_id → the pub/sub listener task for that owned run.
_CONTROL_LISTENERS: dict[str, asyncio.Task[None]] = {}


def register_control_command(
    thread_id: str, cmd: str, applier: "Any", *, organization_id: str | None,
) -> None:
    """Register a LOCAL *applier* for control command *cmd* on *thread_id*.

    Called on the worker that owns the run.  ``applier(command: dict) -> bool``
    is invoked both for commands issued on THIS worker (direct, via
    :func:`dispatch_control`) and for commands relayed from another worker (via
    the pub/sub listener).  It must be idempotent.  Multiple subsystems can
    register different ``cmd`` keys for the same thread.

    *organization_id* is the server-side org of the run (task 4348 slice
    2b-1): ``start_detached``'s argument, or the executor's run org. It is a
    required keyword, so a caller that forgets it fails at once. A command of
    another org never reaches the applier. An applier with no org takes no
    command, and logs ``stream_relay.no_org``.
    """
    if not organization_id:
        _log.warning("stream_relay.no_org", thread_id=thread_id[:12], cmd=cmd,
                     where="register_control_command")
    _LOCAL_CONTROL_HANDLERS.setdefault(thread_id, {})[cmd] = (
        applier, organization_id or None,
    )


def unregister_control_command(thread_id: str, cmd: str) -> None:
    """Drop one command applier; clean up the thread entry when empty."""
    handlers = _LOCAL_CONTROL_HANDLERS.get(thread_id)
    if handlers is None:
        return
    handlers.pop(cmd, None)
    if not handlers:
        _LOCAL_CONTROL_HANDLERS.pop(thread_id, None)


def unregister_control_handler(thread_id: str) -> None:
    """Drop ALL local control appliers for *thread_id* (run boundary)."""
    _LOCAL_CONTROL_HANDLERS.pop(thread_id, None)


def _apply_control_local(
    thread_id: str, command: dict[str, Any], *, organization_id: str | None,
) -> bool:
    """Apply *command* via the matching local applier if this worker owns it.

    *organization_id* is the org of the caller of the command, from the
    server side (task 4348 slice 2b-1). The applier runs only when the run
    that registered it has the same org. A command of another org is refused
    (``stream_relay.control_refused_other_org``), so it never cancels, steers
    or answers a run of another org. That holds even when the run check of
    task 4831 reads ``idle``. A command with no org touches nothing and logs
    ``stream_relay.no_org``. Fence: ``tests/unit/test_run_org_guard.py``.
    """
    handlers = _LOCAL_CONTROL_HANDLERS.get(thread_id)
    if not handlers:
        return False
    held = handlers.get(str(command.get("cmd")))
    if held is None:
        return False
    applier, run_org = held
    if not organization_id:
        _log.warning("stream_relay.no_org", thread_id=thread_id[:12],
                     cmd=str(command.get("cmd")), where="apply_control")
        return False
    if run_org != organization_id:
        _log.warning("stream_relay.control_refused_other_org",
                     thread_id=thread_id[:12], cmd=str(command.get("cmd")))
        return False
    try:
        return bool(applier(command))
    except Exception:  # noqa: BLE001 — a control applier must never crash a caller
        _log.exception(
            "stream_relay.control_apply_failed",
            thread_id=thread_id[:12],
            cmd=str(command.get("cmd")),
        )
        return False


#: The wire field that carried the caller's org in slices 2b-1 and 2b-2a.
#: Since slice 2b-2b the channel name carries the org, so the publisher
#: writes no such field. The listener still takes it out for one release,
#: so an applier never sees it. Slice 2b-3 can drop the ``pop``.
_CONTROL_ORG_FIELD = "_org"


async def publish_control(
    thread_id: str, command: dict[str, Any], *, organization_id: str | None,
) -> int:
    """Publish a control *command* to the run's channel of the caller's org.

    Returns the number of Redis subscribers that received it (0 when no worker
    is currently listening for this thread).

    *organization_id* is the caller's server-side org (task 4348 slice 2b-1).
    The channel is ``cc:<org>:control:<thread>`` (slice 2b-2b), so only a
    listener of a run of that org hears it. The wire carries the command
    only. With no org, nothing is published, and the answer is 0.
    """
    org = _key_org(thread_id, organization_id, "publish_control")
    if org is None:
        return 0
    wire = {k: v for k, v in command.items() if k != _CONTROL_ORG_FIELD}
    r = await _tenant_client()
    try:
        with organization_scope(org):
            return int(
                await r.publish(_control_channel(org, thread_id), json.dumps(wire))
            )
    except Exception:  # noqa: BLE001
        _log.warning(
            "stream_relay.control_publish_failed", thread_id=thread_id[:12],
        )
        return 0


async def dispatch_control(
    thread_id: str, command: dict[str, Any], *, organization_id: str | None,
) -> bool:
    """Deliver a control *command* to whichever worker owns the run.

    *organization_id* is the caller's org, from the server side: the
    session, or the run's own org (task 4348 slice 2b-1). It is a required
    keyword. The command reaches only a run of that org, on this worker or on
    another one. With no org, the command goes nowhere: the answer is False,
    and :func:`delivery_of` says ``"unacked"``, because a command that was
    not sent proves nothing about the run.

    Tries the local handler first (owning run on THIS worker → applied inline,
    no Redis round-trip).  On a local miss, publishes to the control channel
    with an ``ack_id`` and waits for the owning worker's listener to confirm it
    APPLIED the command.  Returns True only on confirmed application — never on
    "the run looks active somewhere", which previously reported success for
    answers lost in the pub/sub subscribe race or after an owner restart
    (audit R2: the card cleared while the agent stayed parked for an hour).
    A zero-subscriber publish is retried once (~0.3s) to ride out the short
    listener-startup race at run boundaries.

    After the call, :func:`delivery_of` says what happened (incident
    2026-10-09):

    * ``"applied"``: a worker that owns the run applied it.
    * ``"unacked"``: a listener heard it and sent no ack. A process still
      holds the run.
    * ``"undelivered"``: no subscriber anywhere, twice. ``run_liveness``
      reads a run as dead only when its owner's heartbeat is ALSO gone.

    The status is kept BESIDE the command, never written into it: an applier
    may hold the command dict, and it must see only what the caller sent
    (``evals/trajectories/test_stream_replay_trajectory.py``).
    """
    status = await _deliver_control(thread_id, command, organization_id)
    if len(_DELIVERY) > 1024:  # a caller that never asked; keep it bounded
        _DELIVERY.clear()
    _DELIVERY[id(command)] = status
    return status == "applied"


#: id(command) -> what dispatch_control did with it, until delivery_of reads it.
_DELIVERY: dict[int, str] = {}


def delivery_of(command: dict[str, Any]) -> str:
    """What :func:`dispatch_control` did with *command*. Read it once.

    ``"unacked"`` when nothing recorded it (a stub, or a dispatch that
    raised): a delivery nobody can describe proves nothing about the run, so
    it is never read as "undelivered".
    """
    return _DELIVERY.pop(id(command), "unacked")


async def _deliver_control(
    thread_id: str, command: dict[str, Any], organization_id: str | None,
) -> str:
    if not organization_id:
        _log.warning("stream_relay.no_org", thread_id=thread_id[:12],
                     cmd=str(command.get("cmd")), where="dispatch_control")
        return "unacked"
    if _apply_control_local(thread_id, command, organization_id=organization_id):
        return "applied"
    # Not ours — relay to the owner and wait for its applied-ack.
    ack_id = command.setdefault("ack_id", uuid.uuid4().hex)
    delivered = await publish_control(
        thread_id, command, organization_id=organization_id,
    )
    if delivered <= 0:
        await asyncio.sleep(0.3)
        delivered = await publish_control(
            thread_id, command, organization_id=organization_id,
        )
    if delivered <= 0:
        _log.warning(
            "stream_relay.control_undelivered",
            thread_id=thread_id[:12], cmd=str(command.get("cmd")),
        )
        return "undelivered"
    if await wait_control_ack(ack_id):
        return "applied"
    _log.warning(
        "stream_relay.control_unacked",
        thread_id=thread_id[:12], cmd=str(command.get("cmd")),
    )
    return "unacked"


async def _control_listener(thread_id: str, *, organization_id: str) -> None:
    """Subscribe to the run's control channel and apply relayed commands.

    Runs for the lifetime of an owned run.  Applies each inbound command via
    the local handler; commands for a thread this worker doesn't own (handler
    already gone) are ignored.

    Slice 2b-2b (task 4923): the channel is ``cc:<org>:control:<thread>`` of
    the run's own org (*organization_id*, the run's server argument). So a
    message on it was published by a caller of that org, and the listener
    applies it under that org. The org check of :func:`_apply_control_local`
    stays as a second check. The listener binds the org only around the
    subscribe, through ``TenantRedis.subscribe`` on the relay pool of 64. It
    ends with ``unsubscribe()`` and ``aclose()``, so no raw channel name is
    left in this module.
    """
    org = _key_org(thread_id, organization_id, "control_listener")
    if org is None:
        return
    pubsub = None
    try:
        r = await _tenant_client()
        with organization_scope(org):
            pubsub = await r.subscribe(_control_channel(org, thread_id))
        async for msg in pubsub.listen():
            if msg.get("type") != "message":
                continue
            raw = msg.get("data")
            if not raw:
                continue
            try:
                command = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(command, dict):
                # The channel names the org now. A field of the old wire
                # shape goes for one release, so the applier never sees it.
                command.pop(_CONTROL_ORG_FIELD, None)
                applied = _apply_control_local(
                    thread_id, command, organization_id=org,
                )
                ack_id = command.get("ack_id")
                if applied and ack_id:
                    await _write_control_ack(str(ack_id))
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 — never let the bus kill anything
        _log.warning(
            "stream_relay.control_listener_error", thread_id=thread_id[:12],
        )
    finally:
        if pubsub is not None:
            with contextlib.suppress(Exception):
                await pubsub.unsubscribe()
            with contextlib.suppress(Exception):
                await pubsub.aclose()


def _start_control_listener(thread_id: str, *, organization_id: str) -> None:
    """Start (or restart) the pub/sub control listener for an owned run.

    *organization_id* is the run's server-side org (slice 2b-2b). The
    listener hears the channel of that org only."""
    prev = _CONTROL_LISTENERS.get(thread_id)
    if prev is not None and not prev.done():
        prev.cancel()
    task = asyncio.create_task(
        _control_listener(thread_id, organization_id=organization_id),
        name=f"cc-ctl-{thread_id[:24]}",
    )
    _CONTROL_LISTENERS[thread_id] = task


def _stop_control_listener(thread_id: str) -> None:
    """Stop the pub/sub control listener for *thread_id* (fire-and-forget)."""
    task = _CONTROL_LISTENERS.pop(thread_id, None)
    if task is not None and not task.done():
        task.cancel()


async def _stop_control_listener_wait(thread_id: str) -> None:
    """Stop the listener AND await its teardown so the pub/sub connection is
    closed before the caller (a run boundary) returns — avoids a dangling
    connection cleaning up after the event loop is gone."""
    task = _CONTROL_LISTENERS.pop(thread_id, None)
    if task is None or task.done():
        return
    task.cancel()
    with contextlib.suppress(BaseException):
        await asyncio.wait_for(asyncio.shield(task), timeout=2)


# ---------------------------------------------------------------------------
# Detached execution — decouple agent runs from the HTTP response lifecycle
# ---------------------------------------------------------------------------

# Strong references to in-flight detached run tasks, keyed by thread_id.
# Prevents garbage collection and enforces one run per thread.
_DETACHED_TASKS: dict[str, asyncio.Task[None]] = {}

#: The server-side org of each task in ``_DETACHED_TASKS`` (task 4348 slice
#: 2b-1). It is set and removed with its task, always as a pair. A thread id
#: carries no org, so :func:`cancel_run` reads this before it touches the
#: local task: a Stop of another org never cancels it.
_DETACHED_ORGS: dict[str, str] = {}


#: DESIGN G: the starts of this process that passed
#: :func:`_refuse_start_over_another_org` and have not yet set their task.
#: thread id -> (org, the keys of those starts). The check sets an entry with
#: no await after its last read, and :func:`_release_start` removes it in the
#: ``finally`` of :func:`start_detached`. So two starts of two orgs in ONE
#: process can never both pass, and a start that fails strands no
#: reservation. A start cancelled after ``mark_active`` still leaves
#: ``cc:active``, ``cc:runactor`` and the holder, as main does: the thread
#: stays stuck for up to ``STREAM_TTL_SECONDS``, because
#: ``_route_incoming_turn`` sends each new message to steer while
#: ``cc:active`` holds.
_STARTING_ORGS: dict[str, tuple[str, set[object]]] = {}


def _local_run_org(thread_id: str) -> str | None:
    """The org of the live local task of *thread_id*, else the org of a start
    of this process that holds the thread (design G), else None.

    A live task with no org entry answers ``""``. That shape is not made by
    :func:`start_detached`, and every caller reads it as another org (fail
    closed)."""
    task = _DETACHED_TASKS.get(thread_id)
    if task is not None and not task.done():
        return _DETACHED_ORGS.get(thread_id, "")
    starting = _STARTING_ORGS.get(thread_id)
    return starting[0] if starting else None


def _forget_task(thread_id: str, task: Any) -> None:
    """Remove *task* and its org, only while *task* still holds the thread."""
    if _DETACHED_TASKS.get(thread_id) is task:
        _DETACHED_TASKS.pop(thread_id, None)
        _DETACHED_ORGS.pop(thread_id, None)

#: The run that holds each thread for the org mark of its stream (task 4838,
#: review round 2). A start sets a new token BEFORE it cancels the run before
#: it, and ``_DETACHED_TASKS`` changes only after the reset. So a drain that
#: still runs in that window never marks the stream of the next run.
_RUN_TOKENS: dict[str, object] = {}

# Background sub-agent tasks spawned during a run (call_agent_background),
# keyed by the PARENT thread_id.  Cancelling the run cascades to these so a
# stopped parent doesn't leave orphaned sub-agents burning tokens.
_BACKGROUND_CHILDREN: dict[str, set[asyncio.Task]] = {}


def register_background_child(thread_id: str, task: asyncio.Task) -> None:
    """Register a background sub-agent task against its parent thread.

    ``cancel_run(thread_id)`` cancels every registered child alongside the
    main detached run.  Tasks deregister themselves on completion.
    """
    children = _BACKGROUND_CHILDREN.setdefault(thread_id, set())
    children.add(task)

    def _discard(t: asyncio.Task) -> None:
        kids = _BACKGROUND_CHILDREN.get(thread_id)
        if kids is not None:
            kids.discard(t)
            if not kids:
                _BACKGROUND_CHILDREN.pop(thread_id, None)

    task.add_done_callback(_discard)


def live_run_count(skip: set[str] | frozenset[str] = frozenset()) -> int:
    """How many detached runs in THIS process have not ended.

    A restart ends every one of them, so the gateway's stop step asks this
    number first and waits for it to reach zero (``GET /internal/drain``).
    ``skip`` names threads not to count, such as a run that waits on a person.
    """
    return sum(
        1 for thread_id, task in list(_DETACHED_TASKS.items())
        if not task.done() and thread_id not in skip
    )


def get_detached_task(thread_id: str) -> asyncio.Task[None] | None:
    """Return the in-flight detached run task for *thread_id*, if any."""
    task = _DETACHED_TASKS.get(thread_id)
    if task is not None and task.done():
        return None
    return task


async def _refuse_start_over_another_org(
    thread_id: str, organization_id: str, actor: str | None,
) -> object:
    """DESIGN G (task 4348 slice 2b-1, owner answer 70025e60): one live run per
    thread id across the deployment. Raise :class:`SupersedeRefused` when a
    live run of another org holds *thread_id*.

    It holds even when ``run_liveness.run_control_verdict`` reads ``idle``,
    which is the state since slice 2b-2b moved the run keys under the org.
    Two reads decide:

    * another process: the holder ``cc:runowner`` (a raw class ``b`` key)
      and the ``"org"`` of its process record. A record with no org refuses
      (fail closed): slice 2b-2b dropped the live-run index fallback. A
      holder whose process died refuses too, until the sweep closes its
      run. The stale-holder rule (C6, slice 2b-2b) reads a holder of a dead
      process whose record is gone as no holder
      (``run_liveness._dead_run_snapshot``), so a run that a deploy killed
      never blocks its thread. A Redis fault on this read refuses the start
      with :class:`RunHolderFault` (slice 2b-2a, fail closed). The start then
      writes no key, sets no task and never runs its generator;
    * this process: the org of the local task, or of a start of this
      process that passed this check (:func:`_local_run_org`). It is read
      after the last await of this check.

    When the check passes, it reserves the thread for *organization_id* in
    ``_STARTING_ORGS`` with no await between the read and the write, and
    returns the key of the reservation. :func:`start_detached` releases it
    in a ``finally`` (:func:`_release_start`). So in ONE process, two starts
    of two orgs never both pass. A second start of the same org adds its key
    and passes, as a supersede.

    A holder that THIS process wrote, with no org in its record yet (the gap
    before ``record_instance_run``), counts as the caller's org only when
    the local task or start of this process has the caller's org. A holder
    of another process with no org refuses (fail closed).

    ⚠️ Across processes, the holder read and the holder write of
    ``mark_active`` are two steps, not one atomic step. So two starts of two
    orgs in two processes at the same moment can both pass. Fence:
    ``tests/unit/test_run_org_guard_design_g.py``.
    """
    from orchestrator.run_liveness import INSTANCE_ID, _dead_run_snapshot

    holder = ""
    holder_org: str | None = None
    try:
        snap = await _dead_run_snapshot(
            thread_id, field="org", live_too=True, organization_id=organization_id,
        )
        if snap and snap[0]:
            holder, holder_org = snap[0], snap[1]
    except Exception as exc:  # fail closed (slice 2b-2a), see the docstring
        _log.warning(
            "stream_relay.holder_read_failed", thread_id=thread_id[:12], refused=True,
        )
        raise RunHolderFault(thread_id, actor or "") from exc
    # No await from here to the reservation below.
    local_org = _local_run_org(thread_id)
    if holder_org == "" and holder == INSTANCE_ID and local_org == organization_id:
        holder_org = organization_id
    for other in (holder_org, local_org):
        if other is not None and other != organization_id:
            _log.warning(
                "stream_relay.supersede_refused_other_org",
                thread_id=thread_id[:12],
            )
            raise SupersedeRefused(thread_id, "a run of another organization", actor or "")
    key = object()
    _org, keys = _STARTING_ORGS.setdefault(thread_id, (organization_id, set()))
    keys.add(key)
    return key


def _release_start(thread_id: str, key: object) -> None:
    """Drop the reservation *key* of a start that ended, set its task, or
    failed. The entry goes with its last key."""
    held = _STARTING_ORGS.get(thread_id)
    if held is None:
        return
    held[1].discard(key)
    if not held[1]:
        _STARTING_ORGS.pop(thread_id, None)


async def run_detached(
    thread_id: str,
    gen: AsyncIterator[str],
    *,
    tee: bool = False,
    on_complete: Any = None,
    actor: str | None = None,
    source: str | None = None,
    floor: list[str] | None = None,
    organization_id: str | None,
    record: dict[str, Any] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run *gen* (an SSE-line async generator) in a DETACHED background task
    and yield its events from the Redis stream.

    :func:`start_detached` starts the task, and this generator then reads the
    stream, as a reconnecting client does. The arguments are the arguments of
    :func:`start_detached`.

    Yields:
        Parsed event dicts with ``_stream_id`` (Redis entry ID) attached.
    """
    await start_detached(
        thread_id, gen, tee=tee, on_complete=on_complete, actor=actor,
        source=source, floor=floor, organization_id=organization_id,
        record=record,
    )
    # Serve events from Redis — the SAME path a reconnecting client uses.
    async for evt in subscribe_events(
        thread_id, since_id="0", organization_id=organization_id,
    ):
        yield evt


async def start_detached(  # noqa: C901 — the body of run_detached before RESUME-2a
    thread_id: str,
    gen: AsyncIterator[str],
    *,
    tee: bool = False,
    on_complete: Any = None,
    actor: str | None = None,
    source: str | None = None,
    floor: list[str] | None = None,
    organization_id: str | None,
    record: dict[str, Any] | None = None,
    exclusive: bool = False,
    keep_stream: bool = False,
    continuation: bool = False,
) -> asyncio.Task[None]:
    """Start *gen* (an SSE-line async generator) in a DETACHED background
    task, and return the task. It needs no HTTP reader.

    The ONE starter of a detached run. :func:`run_detached` calls it for a
    request that reads the stream. RESUME-2a calls it through the gateway's
    run route for a continuation run, which no request reads
    (``chat_run_continuity.md`` §4.12.4 item 2).

    This decouples agent execution from the HTTP response: if the client
    disconnects, uvicorn cancels THIS generator (the subscriber) but the
    background task keeps draining the agent and pushing events to Redis.
    A reconnecting client replays from its cursor and resumes live.

    Args:
        thread_id: Conversation thread ID (stream key).
        gen:       Async generator yielding SSE-formatted strings.
        tee:       When True, this helper pushes each yielded line to Redis
                   (use for generators that don't self-tee, e.g. AG-UI
                   ``/copilot/chat``).  When False the generator is expected
                   to tee its own events (executor ``_sse`` contextvar path).
        on_complete: Optional zero-arg async callback invoked in the drain
                   task's ``finally`` — after ``mark_inactive``, on every
                   exit path (finished, errored, cancelled).  This is the
                   run-boundary lifecycle hook; the gateway attaches the
                   authoritative fold-and-persist here (core_loop_unification
                   Phase 1).  Best-effort: exceptions are swallowed.
        actor:     Who is starting this run.  Recorded on the thread so a later
                   caller can be told whose run they would destroy.  The 409
                   lives at the route (``/agent/run/stream``); the INVARIANT
                   lives here — see :class:`SupersedeRefused`.
        source:    Correlation source of this run ("chat", "workflow",
                   "schedule", …).  Recorded so a message arriving mid-run can
                   tell a conversation from an automation turn.
        floor:     Participant roster whose access intersection this run acts
                   at.  Recorded so a mid-run steer can be checked against it.
        organization_id: The caller's tenant, stamped SERVER-SIDE by the gateway
                   chat route from the authenticated ``UserContext`` — NEVER from
                   the client/agent-visible event payload (R11). Bound for the
                   life of the DETACHED drain task so writes on the run's own
                   event loop (including the ``on_complete`` persist hook, which
                   runs AFTER the generator's own binding has been released) see
                   the right tenant. WS-29 MT-1d (H4), slice 2 — DARK.
                   A required keyword (task 4348 slice 2b-1). With no org the
                   start raises :class:`RunOrgMissing` before anything else.
        record:    What the restart sweep needs to persist this run if its
                   process dies (``orchestrator.run_liveness``): the message
                   row id, the agent, the run id. Server-side facts only.
        exclusive: RESUME-2a review, P2. True for a continuation run: it
                   refuses while ANY run is in flight on this thread, of any
                   party, and when the check fails. A continuation is no
                   member turn, so it never supersedes a run.
        keep_stream: RESUME-2b, case A. The continuation goes on in the
                   stream of the parked run ``record["runId"]``: no reset.
                   It first checks that the stream still ends in that run's
                   parked ``RUN_FINISHED`` (:func:`parked_end_of`). Then it
                   deletes that entry (XDEL) BEFORE it marks the thread
                   active, so a tab that attaches reads one run with a pause
                   in it. It implies *exclusive*. It writes the id of the
                   deleted end into *record* (``parkedEndId``), so the fold
                   can cut the stream there.
        continuation: RESUME-3d. True for a continuation run (RESUME-2a).
                   Its live-run entry then names its reply row, the
                   ``messageId`` of *record*. In case A that is the parked
                   reply, and in case B the new one. A plain run's entry
                   names no reply row.

    Raises:
        RunOrgMissing: when *organization_id* is empty. It is the FIRST
            statement, so no key is written and *gen* never runs (task 4348
            slice 2b-1, ``stream_relay.detached_run_missing_org`` with
            ``refused=true``).
        SupersedeRefused: when a DIFFERENT party's run is in flight on this
            thread.  Starting would delete a transcript this caller does not
            own, so it does not start. With *exclusive*, when any run is in
            flight. It raises before any state changes.
        ParkedStreamGone: with *keep_stream*, when the stream has no parked
            end of the run, when the XDEL does not delete exactly that one
            entry, or when a check fails. It raises before the thread reads
            as active.
    """
    # Task 4348 slice 2b-1: a detached run has a server-side org, or it does
    # not start. FIRST, before any read or write.
    # Slice 2b-2b: an org that is not a legal org id of the wrapper, or a
    # thread id that is not a legal key part, cannot name the run's keys, so
    # it refuses the same way.
    if (
        not organization_id or not isinstance(organization_id, str)
        or _key_org(thread_id, organization_id, "start_detached") is None
    ):
        _log.warning(
            "stream_relay.detached_run_missing_org",
            thread_id=str(thread_id or "")[:12], source=source, refused=True,
        )
        raise RunOrgMissing(str(thread_id or ""), actor or "")
    # ── §5.2, the inner layer: the destructive reset is UNREACHABLE by anyone
    # but a legitimate superseder. ────────────────────────────────────────────
    #
    # The rule, stated once: *you may supersede a run you own, and no other.*
    # "Own" is `cc:runactor:{thread_id}`, stamped when the run began.
    #
    # Fails OPEN in exactly the two cases ``get_run_actor`` documents — no
    # recorded owner (a legacy run, a Redis hiccup) or an anonymous caller
    # (cron, service-to-service) — because a false refusal blocks legitimate
    # work while a false allow merely restores the behaviour we already had.
    # Everything else is refused, and the caller routes to steer instead.
    if actor:
        try:
            _owner = await get_run_actor(thread_id, organization_id=organization_id)
            _live = await is_active(thread_id, organization_id=organization_id)
        except Exception:  # noqa: BLE001 — never block a run on a check failing
            _owner, _live = None, False
        if _live and _owner and _owner != actor:
            _log.warning(
                "stream_relay.supersede_refused",
                thread_id=thread_id[:12],
                owner=_owner[:20], actor=actor[:20],
            )
            raise SupersedeRefused(thread_id, _owner, actor)
    _parked_end: str | None = None
    if keep_stream:
        # RESUME-2b: the check of the parked end comes BEFORE the exclusive
        # check, so no await falls between that check and the cancel below.
        _run_key = str((record or {}).get("runId") or "")
        try:
            _parked_end = await parked_end_of(
                thread_id, _run_key, organization_id=organization_id,
            )
        except Exception:  # fail closed: the gateway starts a new reply
            _parked_end = None
        if _parked_end is None:
            _log.info("stream_relay.parked_stream_gone", thread_id=thread_id[:12])
            raise ParkedStreamGone(thread_id, "no parked stream", actor or "")
    if exclusive or keep_stream:
        try:
            _busy = await is_active(thread_id, organization_id=organization_id)
        except Exception:  # fail closed: start nothing
            _busy = True
        # Read the task AFTER the await, so a run that registered during the
        # await refuses too (RESUME-2a follow-up). The design G check below
        # awaits, so the exclusive case reads the task AGAIN after it, and no
        # await follows that second read before the cancel below.
        _prev = _DETACHED_TASKS.get(thread_id)
        if _busy or (_prev is not None and not _prev.done()):
            _log.info("stream_relay.exclusive_refused", thread_id=thread_id[:12])
            raise SupersedeRefused(thread_id, "a run in flight", actor or "")

    # DESIGN G (task 4348, answer 70025e60): one live run per thread id across
    # the deployment. A run of another org is never superseded.
    # The reservation of this start goes in the finally below, so a start
    # that fails or is cancelled strands no thread.
    _start_key = await _refuse_start_over_another_org(thread_id, organization_id, actor)
    try:
        if exclusive or keep_stream:
            # The second read of the RESUME-2a rule. A run of this process
            # that set its task during the design G awaits, or that holds a
            # reservation of its own start, refuses the continuation. No
            # await follows this read before the cancel below.
            _prev = _DETACHED_TASKS.get(thread_id)
            _others = _STARTING_ORGS.get(thread_id, ("", set()))[1] - {_start_key}
            if (_prev is not None and not _prev.done()) or _others:
                _log.info("stream_relay.exclusive_refused", thread_id=thread_id[:12])
                raise SupersedeRefused(thread_id, "a run in flight", actor or "")

        # Task 4838: from here this start holds the thread for the org mark.
        _run_token = object()
        _RUN_TOKENS[thread_id] = _run_token

        # One run per thread: cancel any stale run still attached to this thread.
        prev = _DETACHED_TASKS.get(thread_id)
        if prev is not None and not prev.done():
            prev.cancel()
            try:
                await asyncio.wait_for(asyncio.shield(prev), timeout=2)
            except BaseException:  # noqa: BLE001
                pass

        if _parked_end is not None:
            # RESUME-2b, case A: delete the parked end BEFORE the thread reads as
            # active. A subscriber stops at the first RUN_FINISHED, so a tab that
            # attaches once the run is active must not find it. The XDEL must
            # delete exactly that one entry (review of 2026-11-17, P2-1). A count
            # of 0 means that a trim or another party took it after the check,
            # so the stream is not the parked run's any more. That, and a fault,
            # refuse before the thread reads as active: the gateway starts a new
            # reply.
            try:
                r = await _tenant_client()
                with organization_scope(organization_id):
                    _deleted = await r.xdel(
                        _stream_key(organization_id, thread_id), _parked_end,
                    )
            except Exception:
                _deleted = 0
            if _deleted != 1:
                _log.info("stream_relay.parked_end_taken", thread_id=thread_id[:12])
                raise ParkedStreamGone(thread_id, "no parked stream", actor or "")
            # Review round 3, P2-1: the id of the deleted end goes into the
            # caller's run record (``parkedEndId``), so the record of the run
            # below carries it too. Each event of this run has a larger id. The
            # fold of the run and the restart sweep cut the stream there when no
            # start of this run landed (``gateway.chat_fold.same_reply_events``).
            if record is not None:
                record["parkedEndId"] = _parked_end

        # Fresh run boundary: clear previous events so replay-from-0 is exact.
        # NOTE this DELETES the previous run's event log — reaching this line means
        # the guard above has confirmed the caller owns what it is about to erase.
        # RESUME-2b, case A (*keep_stream*): no reset. The continuation goes on in
        # the parked run's stream, and the fold reads the whole run from it.
        try:
            await mark_active(
                thread_id, reset=not keep_stream, actor=actor, source=source,
                floor=floor, organization_id=organization_id,
            )
        except RunHolderFault:
            # Slice 2b-2a: the holder SET failed, so the start refuses. The
            # flags that mark_active wrote go, so the thread does not read as
            # busy for an hour. Best-effort: Redis is likely down.
            with contextlib.suppress(Exception):
                await mark_inactive(thread_id, organization_id=organization_id)
            # Review P2-1: claim_run keeps the thread in _LOCAL_RUNS, so this
            # cleanup removes it. mark_inactive reaches release_run only
            # after its deletes, and a delete can raise. release_run discards
            # the thread first, before any Redis call, so call it again here.
            from orchestrator.run_liveness import release_run

            with contextlib.suppress(Exception):
                await release_run(thread_id)
            if _RUN_TOKENS.get(thread_id) is _run_token:
                _RUN_TOKENS.pop(thread_id, None)
            raise
        # The org's live-run index (``/chat/active-sessions``). Server-side org and
        # actor only. The token lets this run's ``finally`` remove its OWN entry.
        _live_token = uuid.uuid4().hex
        await register_live_run(
            thread_id, organization_id=organization_id, actor=actor,
            token=_live_token,
            # The run's own id, written once here. The executor's re-register
            # keeps it and startedAt (`keep_run_facts`, chat_run_continuity §4.10).
            run_id=str((record or {}).get("runId") or "") or None,
            # RESUME-3d: a continuation's live entry names its reply row, from
            # the run record. A plain run's entry stays as before.
            message_id=(str((record or {}).get("messageId") or "") or None) if continuation else None,
        )
        # What a later process needs to close this run if THIS process dies
        # (orchestrator.run_liveness, incident 2026-10-09). The executor
        # re-registers the index entry with the run id as its token, so both
        # tokens travel. No member email: the sweep reads cc:runactor instead.
        from orchestrator.run_liveness import (  # noqa: PLC0415
            forget_instance_run, record_instance_run,
        )

        _rec = dict(record or {})
        await record_instance_run(thread_id, {
            **_rec,
            "org": organization_id,
            "source": source,
            "tokens": [t for t in (_live_token, _rec.get("runId")) if t],
        })

        # A note buffered for a run that never got to a tool boundary must not leak
        # into the next one; the durable store (cc:steer:) is what carries anything
        # still owed forward, and the route replays it into the run's input.
        try:
            from orchestrator.steer import clear_guidance, clear_stopped  # noqa: PLC0415
            clear_guidance(thread_id)
            # A Stop of an earlier run says nothing about this one.
            await clear_stopped(thread_id, organization_id=organization_id)
        except Exception:  # noqa: BLE001
            pass

        async def _drain() -> None:
            # Bind the caller's tenant for the whole life of THIS detached task
            # (WS-29 MT-1d / H4, slice 2 — DARK). The generator sets its own binding
            # too, but that is released in the generator's finally BEFORE this task's
            # finally runs on_complete — so the persist hook, and any other work this
            # task does around the generator, needs its own binding here. Sourced
            # ONLY from the server-side ``organization_id`` argument, never the event
            # payload (R11). No DB write is converted this slice, so this is inert.
            # A start with no org never gets here: the guard at the top of
            # start_detached refuses it (task 4348 slice 2b-1).
            _tenant_token = None
            with contextlib.suppress(Exception):
                from acb_common.db import bind_tenant
                _tenant_token = bind_tenant(organization_id)
            _live_refreshed = asyncio.get_running_loop().time()
            # Task 4838: the org mark of this run's stream.
            _org_mark = _StreamOrgMark(
                thread_id, organization_id,
                lambda: _RUN_TOKENS.get(thread_id) is _run_token,
            )
            try:
                async for line in gen:
                    # Keep the org's live-run index alive on a long run, at most
                    # once a minute. One EXPIRE, never one per token delta.
                    _now = asyncio.get_running_loop().time()
                    if organization_id and _now - _live_refreshed >= 60:
                        _live_refreshed = _now
                        await refresh_live_runs(organization_id)
                    if tee:
                        try:
                            await push_sse_event(
                                thread_id, line, organization_id=organization_id,
                            )
                        except Exception:  # noqa: BLE001
                            pass  # never let Redis issues kill the agent run
                    # Task 4838: mark the stream with the run's org while the run
                    # streams, so the short gap after the executor's own
                    # mark_inactive never reads as unmarked. After the tee push,
                    # so a teed run marks at its first line.
                    await _org_mark.tick(_now)
            except asyncio.CancelledError:
                # Do NOT push RUN_ERROR into the stream here.  This task was
                # cancelled by a new run_detached() call for the same thread
                # (steer, retry, Quick action).  mark_active(reset=True)
                # runs in the canceller and wipes the stream — if a RUN_ERROR
                # lands after that reset, it leaks into the fresh stream and
                # the frontend treats the new run as a hard failure.
                #
                # The canceller already awaits a shielded timeout on this
                # task, so the `finally` (mark_inactive + pop) will still
                # execute; the new run takes over cleanly.
                raise
            except Exception as exc:  # noqa: BLE001
                _log.exception(
                    "stream_relay.detached_run_error",
                    thread_id=thread_id[:12],
                )
                try:
                    # A code from the run-error vocabulary and a ref the log
                    # carries (acb_llm.run_errors, owner report 2026-10-08).
                    from acb_llm.run_errors import run_error_event
                    await push_event(thread_id, run_error_event(
                        exc, where="stream_relay.detached_run",
                    ), organization_id=organization_id)
                except Exception:  # noqa: BLE001
                    pass
            finally:
                # Task 4838: the org of the run stays on its stream after the run
                # ends. Before mark_inactive, so the stream never reads as idle
                # and unmarked while it lives.
                with contextlib.suppress(BaseException):
                    await _org_mark.end()
                # Task 6228: a run that a member stopped, with no answer text,
                # ends with one line of what it did so far. Only while this run
                # still holds the thread, so a new run's stream gets no line.
                # Before mark_inactive, so a live reader still takes it, and
                # before on_complete, so the save folds it. Never raises.
                if _RUN_TOKENS.get(thread_id) is _run_token:
                    with contextlib.suppress(BaseException):
                        from orchestrator.run_end_line import push_stopped_line

                        await asyncio.shield(push_stopped_line(
                            thread_id, organization_id=organization_id,
                            holds_thread=lambda: _RUN_TOKENS.get(thread_id) is _run_token))
                try:
                    await mark_inactive(thread_id, organization_id=organization_id)
                except Exception:  # noqa: BLE001
                    pass
                with contextlib.suppress(BaseException):
                    await unregister_live_run(
                        thread_id, organization_id=organization_id,
                        token=_live_token,
                    )
                # Tear down the cross-worker control bus for this run (P1-2).
                # Await the listener's shutdown so its pub/sub connection closes
                # before this run boundary returns (no post-loop cleanup dangle).
                with contextlib.suppress(BaseException):
                    await _stop_control_listener_wait(thread_id)
                unregister_control_handler(thread_id)
                # A steer this run never read goes back to the durable store, so
                # the follow-up turn answers it (owner, 2026-10-12). The terminal
                # event already did this. This catches a run that sent none.
                with contextlib.suppress(BaseException):
                    from orchestrator.steer import end_of_run as _steer_end  # noqa: PLC0415

                    await asyncio.shield(
                        _steer_end(thread_id, organization_id=organization_id),
                    )
                # WS-51 S2: a card this run left open, and no wait settled, is
                # closed now. A parked card stays open (orchestrator.pending_ask).
                with contextlib.suppress(BaseException):
                    from orchestrator.pending_ask import end_of_run  # noqa: PLC0415

                    await asyncio.shield(end_of_run(thread_id))
                if on_complete is not None:
                    # Shield: this finally also runs on task cancellation (Stop /
                    # steer), where the first await would otherwise re-raise
                    # CancelledError before persistence gets to run.
                    with contextlib.suppress(BaseException):
                        await asyncio.shield(on_complete())
                # The run is persisted, so the restart sweep has nothing to do
                # for it. After on_complete, so a death before the persist still
                # leaves the record for the next process.
                with contextlib.suppress(BaseException):
                    await forget_instance_run(thread_id)
                # Release this task's tenant binding LAST — after on_complete, which
                # is the write that most needs it (WS-29 MT-1d / H4).
                if _tenant_token is not None:
                    with contextlib.suppress(Exception):
                        from acb_common.db import release_tenant
                        release_tenant(_tenant_token)
                _forget_task(thread_id, task)
                if _RUN_TOKENS.get(thread_id) is _run_token:
                    _RUN_TOKENS.pop(thread_id, None)

        task = asyncio.create_task(_drain(), name=f"cc-run-{thread_id[:24]}")
        # The task and its org are set together, with no await between them.
        _DETACHED_TASKS[thread_id] = task
        _DETACHED_ORGS[thread_id] = organization_id
    finally:
        _release_start(thread_id, _start_key)

    # Register the cross-worker control bus for this owned run (P1-2): a local
    # applier for the "cancel" command that cancels THIS task (Stop from any
    # worker reaches it), plus a pub/sub listener so a command issued on another
    # worker is relayed here.  HITL answers register their own "respond_input"
    # applier from the executor (executor owns the ask_user Futures).
    def _cancel_apply(_command: dict[str, Any]) -> bool:
        live = _DETACHED_TASKS.get(thread_id)
        if live is not None and not live.done():
            live.cancel()
        return True

    register_control_command(
        thread_id, "cancel", _cancel_apply, organization_id=organization_id,
    )

    # ── The steer applier (§4.6 step 2) ──────────────────────────────────────
    # "A new applier, not new infrastructure": the bus already relays a command
    # from any worker to the one that owns the run and confirms it applied. All
    # steer adds is what to DO on arrival — buffer the note for the run's next
    # model call (a user turn, task 2494), and tell everyone watching that the run was redirected and
    # by whom.
    #
    # Returning True is the applied-ack, and it is honest here: the note is in
    # the owning worker's buffer. If the run then dies before a tool boundary,
    # the durable signal (cc:steer:) is what carries the sentence into the next
    # run — the applier never claims the model has *acted* on it, only that the
    # right worker has it.
    def _steer_apply(command: dict[str, Any]) -> bool:
        text = str(command.get("text") or "").strip()
        if not text:
            return False
        author = str(command.get("author") or "someone")
        sid = str(command.get("signal_id") or "")
        # PZ-31: only a real True is typed. A command from a process that
        # predates the flag has none, so its steer grounds nothing.
        typed = command.get("typed") is True
        try:
            from orchestrator.steer import buffer_guidance  # noqa: PLC0415
            buffered = buffer_guidance(
                thread_id, author, text, signal_id=sid, typed=typed,
                # ASK-1: the picks of a question card, when the sender had any.
                card_picks=command.get("card_picks"),
            )
        except Exception:  # noqa: BLE001
            return False
        if not buffered:
            # The run has sent its terminal event and reads no more notes.
            # The owner still has the steer: its durable copy stays, and the
            # follow-up turn answers it (owner, 2026-10-12). So this is an
            # ack, and the signal is NOT discarded.
            return True
        # NOTE the visible half of this — the ``STEER_INJECTED`` event everyone
        # in the room sees — is published by the SENDER onto ``cc:room:``, not
        # here onto ``cc:stream:``. Two reasons, both deliberate:
        #   * layering: ``cc:room:`` belongs to the gateway (room_stream.py) and
        #     the orchestrator must not reach up into it;
        #   * parity: ``cc:stream:`` events are folded into the transcript by
        #     BOTH ``gateway/chat_fold.py`` and ``lib/chatStream.ts``, so a new
        #     run-event type is a two-sided change. A steer is a room fact, not
        #     a turn fact — §4.4 puts ``STEER_INJECTED`` on the room stream for
        #     exactly this reason.
        # The durable copy stays until a model call reads the note as a
        # user turn (``steer.take_steer_turns``, task 2494). A note in this
        # buffer must survive this process dying.
        return True

    register_control_command(
        thread_id, "steer", _steer_apply, organization_id=organization_id,
    )
    _start_control_listener(thread_id, organization_id=organization_id)
    return task


async def cancel_run(thread_id: str, *, organization_id: str | None) -> bool:
    """Cancel the in-flight detached agent run for *thread_id*.

    This actually stops backend execution (vs. merely disconnecting the SSE
    subscriber): it cancels the background asyncio task draining the agent
    generator, marks the thread inactive, and pushes a terminal RUN_FINISHED
    event so any live subscribers (and reconnecting clients) close cleanly.

    Returns True if a running task was found (locally or on another worker) and
    cancellation was dispatched, False otherwise.  Safe to call when no run is
    active (idempotent) — it still marks the thread inactive and emits the
    terminal event so a stuck UI recovers.

    *organization_id* is the org of the session that asks for the Stop, never
    a request field. It is a required keyword with no default (task 4348
    slice 2b-2a, owner answer 70025e60). So each call runs the run check.
    The unchecked default of slices 2a and 2b-1 is gone.

    * A live run that ``run_liveness.run_control_verdict`` calls ``foreign``
      is not touched, and the answer is False (task 4831). ``unknown`` (Redis
      did not answer) does not refuse here: the routes answer 503 first for a
      thread with no row (``gateway.rooms.refuse_run_of_another_org``). A
      saved room has a member that the database names, so its Stop still
      cancels the local task when Redis is down.
    * A LOCAL task of another org (``_DETACHED_ORGS``) is refused too, even
      when the verdict reads ``idle`` (slice 2b-1). ``None`` never matches a
      run.
    * ``None`` (or an org that is not legal): the verdict reads ``foreign``
      with no read (slice 2b-2b), so the call returns False at once. It
      cancels nothing, and writes no mark and no terminal event, with a live
      run or with none.
    * A ``str``: a run that is not ``foreign`` is stopped, and the Stop mark
      is ``cc:<org>:steer-stopped:<thread>``.

    A relayed cancel carries the org, and the owner applies it only for a
    run of that org (:func:`_apply_control_local`). With ``None``, ``steer``
    logs ``steer.no_org``, and the give-back reads the bound tenant, as
    ``push_event`` does with no org. Fences:
    ``tests/unit/test_run_control_tenant.py`` (``test_cancel_run_union_*``),
    ``tests/unit/test_run_org_guard.py``.
    """
    # The org of the Stop mark and of the terminal give-back: only a real org.
    mark_org: str | None = organization_id if isinstance(organization_id, str) else None
    from orchestrator.run_liveness import (
        RUN_FOREIGN,
        run_control_verdict,
    )

    verdict = await run_control_verdict(thread_id, organization_id)
    if verdict == RUN_FOREIGN:
        _log.warning(
            "stream_relay.cancel_refused_other_org",
            thread_id=thread_id[:12], verdict=verdict,
        )
        return False
    # Task 4348 slice 2b-1: the org of the LOCAL task decides too. Read
    # before the Stop mark, so a refused Stop writes no mark, and read
    # again at the cancel below, after the last await.
    local_org = _local_run_org(thread_id)
    if local_org is not None and local_org != mark_org:
        _log.warning(
            "stream_relay.cancel_refused_other_org",
            thread_id=thread_id[:12], verdict="local",
        )
        return False
    # A Stop asks for no follow-up, from any tab or member. Recorded FIRST:
    # the cancelled run's own end gives its unread steers back, maybe on
    # another worker and later than this (review of #920, round 2).
    with contextlib.suppress(Exception):
        from orchestrator.steer import mark_stopped  # noqa: PLC0415

        await mark_stopped(thread_id, organization_id=mark_org)
    task = _DETACHED_TASKS.get(thread_id)
    found = task is not None and not task.done()
    if found and _local_run_org(thread_id) != mark_org:
        # A run of another org took the thread during the await above.
        _log.warning(
            "stream_relay.cancel_refused_other_org",
            thread_id=thread_id[:12], verdict="local",
        )
        return False

    if found and task is not None:
        task.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=3)
        except BaseException:  # noqa: BLE001
            pass
        _forget_task(thread_id, task)
    else:
        # Not ours: the run may be owned by another worker (P1-2).  Relay the
        # cancel over the control bus and require the owner's applied-ack —
        # a bare publish into the subscribe race (or after an owner restart)
        # reported "stopped" while the detached task kept running and
        # spending (audit R2/R3 sibling).  dispatch_control retries the
        # zero-subscriber case once and returns True only on confirmed
        # application.  When it fails BUT the ACTIVE flag is still set, the
        # owner is unreachable (listener died / worker gone): the teardown
        # below still clears the flag so the UI recovers, but we log it and
        # report found=False so the caller can surface "stop not confirmed"
        # instead of claiming the backend stopped.
        found = await dispatch_control(
            thread_id, {"cmd": "cancel"}, organization_id=mark_org,
        )
        if not found:
            # Diagnostic only — Redis being down must not break the teardown
            # below (every other Redis call here is equally best-effort).
            with contextlib.suppress(Exception):
                if await is_active(thread_id, organization_id=mark_org):
                    _log.warning(
                        "stream_relay.cancel_unconfirmed_owner_unreachable",
                        thread_id=thread_id[:12],
                    )

    # Cancel-cascade: stop any background sub-agents spawned by this run
    # (call_agent_background) so they don't keep executing after a Stop.
    children = _BACKGROUND_CHILDREN.pop(thread_id, None)
    if children:
        live = [t for t in children if not t.done()]
        for t in live:
            t.cancel()
        if live:
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(
                    asyncio.shield(asyncio.gather(*live, return_exceptions=True)),
                    timeout=3,
                )
            _log.info(
                "stream_relay.cancel_run.children_cancelled",
                thread_id=thread_id[:12],
                count=len(live),
            )

    # Mark inactive and emit a terminal event so subscribers stop blocking.
    try:
        await mark_inactive(thread_id, organization_id=mark_org)
    except Exception:  # noqa: BLE001
        pass
    try:
        await push_event(
            thread_id, {"type": "RUN_FINISHED", "cancelled": True},
            organization_id=mark_org,
        )
    except Exception:  # noqa: BLE001
        pass

    _log.info("stream_relay.cancel_run", thread_id=thread_id[:12], found=found)
    return found
