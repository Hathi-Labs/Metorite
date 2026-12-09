"""Which process holds a chat run, and is that process still alive.

Incident 2026-10-09, 16:18 UTC. A deploy restarted the gateway while a run
waited on a question card. The ACTIVE flag (``cc:<org>:active:{tid}`` since
slice 2b-2b) lives for an hour, so it outlived the process that held the run.
Every later message in the thread was routed as a STEER into a run that no
longer existed. The steers were stored for a replay that never came, and
nothing answered for up to an hour.

The ACTIVE flag says "a run started and has not said that it ended". It cannot
say "a process still holds the run", because only a live process can say that.
So this module adds two facts, and one of them only a live process can write:

    cc:runowner:{tid}          = <instance id>     written beside the flag
    cc:instance:{instance id}  = "1", TTL 30 s     refreshed every 10 s

A run whose owner has no heartbeat key is dead, whoever asks. Two more keys let
a process find the runs of a process that died:

    cc:instances               = the ids of processes that held a run
    cc:instance-runs:{id}      = hash, thread id -> the run's record

The record holds the org id, the message row id, the agent and the run id. It
holds NO member email: the sweep reads the actor from
``cc:<org>:runactor:{tid}`` with the org of the record. The hash is keyed by
PROCESS, because one process holds the runs of many orgs, so no single tenant
can prefix it.

**Why an instance id and a heartbeat, and not the other two options.** A
heartbeat per RUN would need a writer per run, and a run parked on a question
pushes nothing for an hour. A control-bus ack answers only when a command is
sent, so it cannot find dead runs at startup. A heartbeat per PROCESS is one
key per process, it is written by a task that does nothing else, and it
answers both questions: "is this run alive" and "which runs did a dead process
leave". Several gateway processes can share one Redis. Each has its own id and
answers only for its own key, so a second worker never reads a sibling's live
run as dead.

**A command that no process heard proves nothing by itself.** With more than
one worker, a steer can arrive before the owner's listener subscribes, or after
a listener exits on a Redis error, while the owner is alive. So a run is dead
ONLY when its owner's heartbeat key is gone (or this process owns it and holds
no such run). The route re-checks that after an undelivered steer, and never
decides on the delivery alone.

**One recovery at a time.** ``cc:<org>:recover:{tid}`` is a ``SET NX`` claim
with a short TTL. The sweep and every request take it before they close a dead run. A
request that loses waits for the winner (:func:`wait_out_recovery`), and then
routes as usual, so a second run never starts. A new run on the thread
releases the claim (:func:`claim_run`), because the recovery is then over.

**The sweep.** :func:`sweep_dead_instances` runs at startup and then every
third heartbeat. For each run a dead process left, ONE AT A TIME and while the
run is still marked active: it pushes a ``run_interrupted`` marker into the
stream, folds the stream into the saved reply (the gateway's hook), and only
THEN marks the run inactive and clears the org's live-run entry (#791). A new
run cannot start in between, because the run is still active and the claim is
held. The fold also refuses a stream whose ``RUN_STARTED`` names another run.

**The org of each key (task 4348, MT-1e).** ``cc:runowner`` and the
``cc:instance*`` keys are class ``b``: they name a process, so they stay raw
for good. Design G (slice 2b-1) reads the org of a live run from the
``"org"`` of its process record. ``cc:recover`` and the ``stream_relay`` keys
are class ``a``. Slice 2b-2b (task 4923) moved them under ``cc:<org>:``,
through the tenant-prefix wrapper over the relay pool of 64. Each function
here that reads or writes one takes ``organization_id`` as a required
keyword, with no default. A call with no org touches no class ``a`` key: it
logs ``stream_relay.no_org`` and returns its empty answer. There is no dual
read of the old raw keys.

**The holder fails closed (slice 2b-2a).** A failed holder SET in
:func:`claim_run` refuses the start (``stream_relay.RunHolderFault``).
:func:`run_control_verdict` reads the holder first, and a read fault answers
``unknown``.

**The stale holder (C6, slice 2b-2b).** A holder whose process has no
heartbeat key AND whose record is gone counts as no holder
(:func:`_dead_run_snapshot`). A deploy can kill a run that the drain did not
wait for. The sweep of the next process then skips that run, because its
ACTIVE flag of the old raw shape is not read, and deletes its record. Without
the rule, its holder refused every start on the thread, the same org too, for
up to one hour.

Fences (R7): ``tests/unit/test_chat_deploy_recovery.py``,
``tests/unit/test_run_org_guard.py``, ``tests/unit/test_run_control_tenant.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from acb_common.tenant_redis import TenantKey, organization_scope

from orchestrator import stream_relay

_log = get_logger("orchestrator.run_liveness")

RUN_OWNER_PREFIX = "cc:runowner"
INSTANCE_PREFIX = "cc:instance"
INSTANCES_KEY = "cc:instances"
INSTANCE_RUNS_PREFIX = "cc:instance-runs"
INSTANCE_SWEEP_PREFIX = "cc:instance-sweep"
#: The recovery claim, ``cc:<org>:recover:<thread>`` (slice 2b-2b).
RECOVER_NAMESPACE = "recover"

#: How long one recovery may hold its claim. It closes a run and saves its
#: reply, and a winner request then starts the next run, which releases it.
RECOVER_TTL_SECONDS = int(os.environ.get("RUN_RECOVER_TTL_SECONDS", "15"))

#: How long a process's heartbeat key outlives its last beat. A crash is seen
#: as dead within this bound. A clean stop deletes the key, so it is seen at once.
INSTANCE_HEARTBEAT_TTL = int(os.environ.get("INSTANCE_HEARTBEAT_TTL_SECONDS", "30"))
INSTANCE_HEARTBEAT_EVERY = max(1, INSTANCE_HEARTBEAT_TTL // 3)
#: The sweep runs on every Nth beat (and once at start).
SWEEP_EVERY_BEATS = 3

#: This process. Host and pid make a log line readable. The random tail keeps
#: a reused pid from inheriting a dead process's runs.
INSTANCE_ID = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"

#: The marker a dead run's stream and saved reply carry. The chat reads it to
#: show "The assistant was interrupted by an update" and a Continue button.
INTERRUPTED_EVENT = "run_interrupted"

#: The threads this process marked active and has not marked inactive.
_LOCAL_RUNS: set[str] = set()

_HEARTBEAT_TASK: asyncio.Task[None] | None = None
_ON_INTERRUPTED: Callable[[list[dict[str, Any]]], Awaitable[Any]] | None = None
_SWEEP_ON = False


def run_owner_key(thread_id: str) -> str:
    return f"{RUN_OWNER_PREFIX}:{thread_id}"


def instance_key(instance_id: str) -> str:
    return f"{INSTANCE_PREFIX}:{instance_id}"


def instance_runs_key(instance_id: str) -> str:
    return f"{INSTANCE_RUNS_PREFIX}:{instance_id}"


def recover_key(organization_id: str, thread_id: str) -> TenantKey:
    """``cc:<org>:recover:<thread>``. Build it with the org bound."""
    return TenantKey(organization_id, RECOVER_NAMESPACE, (thread_id,))


async def _client() -> Any:
    # Read through the module so a test's fake client is the one used.
    return await stream_relay._get_client()


async def _tenant_client() -> Any:
    # The relay pool of 64, behind the tenant-prefix wrapper.
    return await stream_relay._tenant_client()


# ---------------------------------------------------------------------------
# The owner and the heartbeat
# ---------------------------------------------------------------------------

async def beat() -> None:
    """Write this process's heartbeat key, and list this process."""
    r = await _client()
    await r.set(instance_key(INSTANCE_ID), "1", ex=INSTANCE_HEARTBEAT_TTL)
    await r.sadd(INSTANCES_KEY, INSTANCE_ID)


async def claim_run(thread_id: str, *, organization_id: str | None) -> None:
    """Record THIS process as the owner of *thread_id*'s run.

    ``stream_relay.mark_active`` calls this, and logs a missing org. It also
    beats once, so a run is never owned by a process with no heartbeat key,
    and it starts the beat loop when none runs.

    Slice 2b-2a (task 4348): a failed holder SET raises
    ``stream_relay.RunHolderFault``, so the start refuses. It keeps the
    thread in ``_LOCAL_RUNS`` and starts the heartbeat, as main did, because
    the SET may have applied. Only the cleanup of ``start_detached`` removes
    the thread (``release_run``). A claim with no start, such as the
    executor's ``keep_run_facts`` call, keeps the run live. A run with no
    holder is invisible to the design G check of another process, so a start
    of another org could pass there. The other writes stay best-effort.
    *organization_id* is the org of the run. The holder stays raw (design G).
    The recovery claim that a new run releases is ``cc:<org>:recover:<t>``
    (slice 2b-2b). With no org, no claim is released.
    """
    # Review P2-1: a failed SET discards nothing here. The SET may have
    # applied before the client lost the reply, and the executor ignores a
    # fault of its own claim (``keep_run_facts``). So the thread stays in
    # ``_LOCAL_RUNS`` and the heartbeat starts, as on main. Only the start's
    # own cleanup in ``start_detached`` removes it (``release_run``).
    _LOCAL_RUNS.add(thread_id)
    try:
        r = await _client()
        await r.set(
            run_owner_key(thread_id), INSTANCE_ID,
            ex=stream_relay.STREAM_TTL_SECONDS,
        )
    except Exception as exc:
        _log.warning("run_liveness.claim_failed", thread_id=thread_id[:12], refused=True)
        ensure_heartbeat()
        raise stream_relay.RunHolderFault(thread_id) from exc
    stream_relay.note_holder_pushed(thread_id)
    try:
        # A run started on this thread, so any recovery of it is over, and
        # the requests that wait on it may route into this run now.
        org = stream_relay._key_org(thread_id, organization_id, "claim_run")
        if org is not None:
            w = await _tenant_client()
            with organization_scope(org):
                await w.delete(recover_key(org, thread_id))
        await beat()
    except Exception:
        _log.warning("run_liveness.claim_failed", thread_id=thread_id[:12])
    ensure_heartbeat()


async def release_run(thread_id: str) -> None:
    """Forget the owner of *thread_id*'s run. ``mark_inactive`` calls this."""
    _LOCAL_RUNS.discard(thread_id)
    stream_relay.forget_holder_pushed(thread_id)
    with contextlib.suppress(Exception):
        r = await _client()
        await r.delete(run_owner_key(thread_id))


async def record_instance_run(thread_id: str, record: dict[str, Any]) -> None:
    """Keep what the sweep needs to close this run if this process dies.

    *record* holds server-side facts only: the org, the row id the run
    persists to, the run id, and the tokens of its live-run index entry. No
    member email: the sweep reads the actor from ``cc:runactor``.
    """
    try:
        r = await _client()
        k = instance_runs_key(INSTANCE_ID)
        await r.hset(k, thread_id, json.dumps(record, default=str))
        await keep_instance_runs(r)
    except Exception:
        _log.warning("run_liveness.record_failed", thread_id=thread_id[:12])


async def keep_instance_runs(r: Any = None) -> None:
    """Push out the life of this process's run records, ``2 * STREAM_TTL``.

    :func:`record_instance_run` calls it, and so does
    ``stream_relay._keep_holder_alive`` with the holder, at most once a
    minute for each thread (MT-1e slice 2b-2b). So the record of a run of
    more than two hours does not lapse while its holder lives. The
    stale-holder rule (C6) reads a holder with no record and no heartbeat as
    absent, so a lapsed record and a late beat must never meet. EXPIRE never
    makes a key. A Redis fault raises.
    """
    client = r if r is not None else await _client()
    await client.expire(instance_runs_key(INSTANCE_ID), 2 * stream_relay.STREAM_TTL_SECONDS)


async def forget_instance_run(thread_id: str) -> None:
    with contextlib.suppress(Exception):
        r = await _client()
        await r.hdel(instance_runs_key(INSTANCE_ID), thread_id)


async def run_liveness(thread_id: str, *, organization_id: str | None) -> str:
    """``"idle"``, ``"live"`` or ``"dead"`` for the run on *thread_id*.

    * ``idle``: no run is marked active.
    * ``dead``: the owner process has no heartbeat key, or this process owns
      it and holds no such run. Nothing else: an undelivered command alone
      never makes a run dead (see the module docstring).
    * ``live``: anything else, including a run with no recorded owner (an
      older build) and every case this function cannot read. A false "dead"
      would start a second run on a live one, so an error answers "live" and
      the caller keeps the old behaviour.

    *organization_id* is the caller's server-side org, a required keyword.
    The flag is the caller's own ``cc:<org>:active:<t>`` (slice 2b-2b), so a
    run of another org reads ``idle`` here. With no org the answer is
    ``idle``. The holder and the heartbeat stay raw (design G).
    """
    org = stream_relay._key_org(thread_id, organization_id, "run_liveness")
    if org is None:
        return "idle"
    try:
        if not await stream_relay.is_active(thread_id, organization_id=org):
            return "idle"
        r = await _client()
        owner = await r.get(run_owner_key(thread_id))
        if owner == INSTANCE_ID:
            return "live" if thread_id in _LOCAL_RUNS else "dead"
        if owner and not await r.exists(instance_key(owner)):
            return "dead"
        return "live"
    except Exception:
        _log.warning("run_liveness.read_failed", thread_id=thread_id[:12])
        return "live"


# ---------------------------------------------------------------------------
# Which org a live run belongs to (task 4831)
# ---------------------------------------------------------------------------

#: The answers of :func:`run_control_verdict`.
RUN_IDLE = "idle"
RUN_OWN = "own"
RUN_FOREIGN = "foreign"
RUN_UNKNOWN = "unknown"


async def run_control_verdict(thread_id: str, organization_id: str | None) -> str:
    """May a caller of *organization_id* control the run on *thread_id*?

    Since slice 2b-2b (task 4923) the run keys carry the org: the caller
    reads its own ``cc:<org>:active:<t>``, and a run of another org writes
    keys the caller never reads. The holder ``cc:runowner:{tid}`` stays raw
    (design G): it names the process, and the ``"org"`` of the record in
    ``cc:instance-runs:{owner}`` names the org of the live run.
    ``stream_relay._keep_holder_alive`` pushes the holder out while the run
    streams or waits (slice 2b-1), at most once a minute (slice 2b-2a).

    The holder decides FIRST (slice 2b-2a). A Stop of org B on a live run of
    org A must never read ``idle``, because ``cancel_run`` then goes on to
    ``mark_inactive``, which deletes A's holder. The rows (2b-2 audit §5a):

    1. A caller with no org (or an org that is not legal) is
       :data:`RUN_FOREIGN`, with no read.
    2. A read fault is :data:`RUN_UNKNOWN`.
    3. A holder whose record names the caller's org: :data:`RUN_OWN` while
       the caller's ACTIVE flag holds, else :data:`RUN_IDLE`.
    4. A holder whose record names another org: :data:`RUN_FOREIGN`.
    5. A holder of THIS process with no org in its record yet (the gap
       before ``record_instance_run``): the caller's run only when the local
       task or start of this process has the caller's org. Then
       :data:`RUN_OWN` while the flag holds, else :data:`RUN_IDLE`.
    6. A holder of a dead process whose record is gone (C6): as row 8.
       ``_dead_run_snapshot`` reads it as no holder.
    7. Any other holder with no record org: :data:`RUN_FOREIGN` (fail
       closed).
    8. No holder: :data:`RUN_OWN` while the caller's own ACTIVE flag holds,
       else :data:`RUN_IDLE`. The live-run index fallback of slices 2b-1 and
       2b-2a is gone (N1): only the caller's org writes its flag.

    *organization_id* comes from the session (R5), never from the request.
    Fences: ``tests/unit/test_run_control_tenant.py``,
    ``tests/unit/test_run_control_tenant_r8.py`` (R8).
    """
    # Each read goes through a reader that already holds its Redis site
    # (`_dead_run_snapshot`, `stream_relay.is_active`), so this check adds no
    # raw site (`tests/unit/test_redis_key_sites.py`). Each raises on a fault.
    org = stream_relay._key_org(thread_id, organization_id, "run_control_verdict")
    if org is None:
        return RUN_FOREIGN
    try:
        snap = await _dead_run_snapshot(
            thread_id, field="org", live_too=True, organization_id=org,
        )
        holder, record_org = snap if snap else ("", "")
        if holder:
            if record_org and record_org != org:
                return RUN_FOREIGN
            if not record_org and not (
                holder == INSTANCE_ID and stream_relay._local_run_org(thread_id) == org
            ):
                return RUN_FOREIGN
        active = await stream_relay.is_active(thread_id, organization_id=org)
    except Exception:
        _log.warning("run_liveness.verdict_read_failed", thread_id=thread_id[:12])
        return RUN_UNKNOWN
    return RUN_OWN if active else RUN_IDLE


async def stream_read_verdict(thread_id: str, organization_id: str | None) -> str:
    """May a caller of *organization_id* read the relay stream of *thread_id*?

    The verdict of :func:`stream_read_check`, with no head.
    """
    return (await stream_read_check(thread_id, organization_id))[0]


async def stream_read_check(
    thread_id: str, organization_id: str | None,
) -> tuple[str, int | None]:
    """The verdict of a READ of the relay stream of *thread_id*, and the head
    (ms) of the stream that the verdict covers.

    The read door's sibling of :func:`run_control_verdict` (task 4838).
    Since slice 2b-2b (task 4923) the stream is ``cc:<org>:stream:<t>``, so
    the caller reads its OWN org's stream only, and only a run of the
    caller's org can write it. The org mark of task 4838 is not read any
    more. Slice 2b-3 deletes it. The rows (2b-2 audit §5b):

    1. A caller with no org: :data:`RUN_FOREIGN`.
    2. A control verdict of :data:`RUN_FOREIGN` or :data:`RUN_UNKNOWN`:
       that verdict, no head. A live run of another org holds the thread.
    3. A fault on the head read: :data:`RUN_UNKNOWN`.
    4. No stream of the caller's org, verdict :data:`RUN_IDLE`:
       :data:`RUN_IDLE`. The reader must read nothing: a run that starts
       after the check is not covered by it.
    5. No stream of the caller's org, verdict :data:`RUN_OWN` (a live run
       with no entry yet): :data:`RUN_OWN`, head None.
    6. A stream of the caller's org: :data:`RUN_OWN`, with its head. The
       reader stops when the stream holds another head, because a run of the
       SAME org reset it (``routes/agent.py`` ``_replay_run_events``).

    *organization_id* comes from the session (R5), never from the request.
    Fences: ``tests/unit/test_run_control_tenant.py``,
    ``tests/unit/test_run_control_tenant_r8.py`` (R8).
    """
    org = stream_relay._key_org(thread_id, organization_id, "stream_read_check")
    if org is None:
        return RUN_FOREIGN, None
    verdict = await run_control_verdict(thread_id, org)
    if verdict not in (RUN_IDLE, RUN_OWN):
        return verdict, None
    # As in run_control_verdict, the read goes through a reader that already
    # holds its site (`stream_head_ms`, on the wrapper), so this adds no raw
    # Redis site.
    try:
        head = await stream_relay.stream_head_ms(thread_id, organization_id=org)
    except Exception:
        _log.warning("run_liveness.stream_verdict_read_failed", thread_id=thread_id[:12])
        return RUN_UNKNOWN, None
    if head is None:
        return verdict, None
    return RUN_OWN, head


# ---------------------------------------------------------------------------
# One recovery at a time
# ---------------------------------------------------------------------------

async def claim_recovery(thread_id: str, *, organization_id: str | None) -> str | None:
    """Take the thread's recovery claim. Returns its token, or None if taken.

    An unreadable Redis answers None: the caller then does not recover, and
    keeps the old behaviour (the steer is stored for replay).
    *organization_id* is a required keyword. The claim is
    ``cc:<org>:recover:<t>`` (slice 2b-2b). With no org the answer is None.
    """
    org = stream_relay._key_org(thread_id, organization_id, "claim_recovery")
    if org is None:
        return None
    token = uuid.uuid4().hex
    try:
        r = await _tenant_client()
        with organization_scope(org):
            ok = await r.set(
                recover_key(org, thread_id), token, ex=RECOVER_TTL_SECONDS, nx=True,
            )
        return token if ok else None
    except Exception:
        _log.warning("run_liveness.claim_recovery_failed", thread_id=thread_id[:12])
        return None


async def release_recovery(
    thread_id: str, token: str, *, organization_id: str | None,
) -> None:
    """Drop the claim, only if it is still this token's. Stops its keeper.
    *organization_id* is a required keyword. With no org only the keeper
    stops (slice 2b-2b)."""
    org = stream_relay._key_org(thread_id, organization_id, "release_recovery")
    _stop_keeper(thread_id, token)
    if org is None:
        return
    with contextlib.suppress(Exception):
        r = await _tenant_client()
        with organization_scope(org):
            if await r.get(recover_key(org, thread_id)) == token:
                await r.delete(recover_key(org, thread_id))


# ── The claim lives as long as its holder works (review of #797, race 2) ────
#
# A fold writes to the database, and a slow database has no upper bound. A
# fixed TTL sized to "the worst case" is therefore a guess, and a fold that
# outlives it lets a second claimant through, so two runs start. So the
# holder RENEWS the claim while it works: a small task pushes the TTL out
# every third of it. The claim then lives exactly as long as its holder:
# when the holder's process dies, the renewals stop, and the claim lapses
# within one TTL. A holder that keeps the claim for the run it starts
# (``hold=True``) renews until that run's ``claim_run`` deletes the key, or
# until ``CLAIM_KEEP_MAX_SECONDS``.
#
# The renewal reads the token and then pushes the TTL, in two calls. A rival
# that took the key in between gets its own claim extended once, which delays
# nothing that matters.

CLAIM_KEEP_MAX_SECONDS = 120.0
_KEEPERS: dict[str, tuple[str, asyncio.Task[None]]] = {}


async def _keep_claim(thread_id: str, token: str, *, organization_id: str | None) -> None:
    org = stream_relay._key_org(thread_id, organization_id, "keep_claim")
    if org is None:
        return
    loop = asyncio.get_running_loop()
    until = loop.time() + CLAIM_KEEP_MAX_SECONDS
    every = max(RECOVER_TTL_SECONDS / 3, 0.05)
    while loop.time() < until:
        await asyncio.sleep(every)
        try:
            r = await _tenant_client()
            with organization_scope(org):
                if await r.get(recover_key(org, thread_id)) != token:
                    return  # released, or taken over by a new run
                await r.expire(recover_key(org, thread_id), RECOVER_TTL_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception:
            _log.warning("run_liveness.claim_renew_failed", thread_id=thread_id[:12])


def _start_keeper(thread_id: str, token: str, *, organization_id: str | None) -> None:
    _stop_keeper(thread_id, None)
    try:
        task = asyncio.get_running_loop().create_task(
            _keep_claim(thread_id, token, organization_id=organization_id),
            name=f"cc-recover-keep-{thread_id[:16]}",
        )
    except RuntimeError:
        return
    _KEEPERS[thread_id] = (token, task)


def _stop_keeper(thread_id: str, token: str | None) -> None:
    held = _KEEPERS.get(thread_id)
    if held is None or (token is not None and held[0] != token):
        return
    _KEEPERS.pop(thread_id, None)
    held[1].cancel()


async def _dead_run_snapshot(
    thread_id: str, *, field: str = "runId", live_too: bool = False,
    organization_id: str | None,
) -> tuple[str, str] | None:
    """``(owner, runId)`` of the run on *thread_id* while it is dead, else None.

    This is the ONE reader of ``cc:runowner`` and ``cc:instance-runs`` for a
    thread (``tests/unit/test_redis_key_sites.py`` counts its three sites,
    with the heartbeat read of the stale-holder rule).
    Task 4831 (:func:`run_control_verdict`) reads the org of the record
    through it with two keywords:

    * *field*: the record field of the second item. ``"org"`` gives
      ``(owner, org)``.
    * *live_too*: read the run whatever its liveness, and let a Redis fault
      raise. A record that does not parse reads as an empty record. The
      owner is ``""`` when ``cc:runowner`` is gone.

    *organization_id* is the caller's org, a required keyword (task 4348
    slice 2b-2a). The holder and the record stay raw (design G).

    The stale-holder rule (C6, slice 2b-2b), with *live_too* only: a holder
    of ANOTHER process that has no heartbeat key, and whose record is gone,
    reads as no holder (owner ``""``). One raw read of
    ``cc:instance:<owner>`` (class ``b``). A holder of a dead process WITH a
    record still counts, until the sweep folds its run and deletes the
    record. A holder of THIS process is never stale here: the local maps of
    ``stream_relay`` decide for it. Fence:
    ``tests/unit/test_chat_deploy_recovery.py``
    (``test_a_dead_run_of_the_old_shape_does_not_block_its_thread``).
    """
    if not live_too and await run_liveness(
        thread_id, organization_id=organization_id,
    ) != "dead":
        return None
    try:
        r = await _client()
        owner = await r.get(run_owner_key(thread_id)) or ""
        raw = await r.hget(instance_runs_key(owner), thread_id) if owner else None
        if (
            live_too and owner and raw is None and owner != INSTANCE_ID
            and not await r.exists(instance_key(owner))
        ):
            _log.info("run_liveness.stale_holder", thread_id=thread_id[:12])
            owner = ""
    except Exception:
        if live_too:
            raise
        return None
    try:
        record = json.loads(raw) if raw else {}
    except (json.JSONDecodeError, TypeError):
        if not live_too:
            return None
        record = {}
    if not isinstance(record, dict):
        if not live_too:
            return None
        record = {}
    return owner, str(record.get(field) or "")


async def claim_dead_run(
    thread_id: str, *, owner: str | None = None, organization_id: str | None,
) -> str | None:
    """Claim the recovery of a DEAD run, and prove it is still the same run.

    Review of #797, race 1. "Is it dead?" and "take the claim" are two steps.
    Between them a rival can finish its own recovery and start a new run, and
    that run's ``claim_run`` deletes the claim. The late claimant then gets
    the claim, and would close the live NEW run. ``expect_run_id`` would not
    save it, because by then the record is the new run's.

    So: look (owner, runId while dead), claim, and look again. Proceed only
    when the run is still dead and the owner and runId have not moved.
    Otherwise release the claim and answer None: the caller then takes the
    steer path. *owner*, when given, must be the dead run's owner (the sweep
    names the process it is sweeping). A winner's claim is kept alive by a
    renewal task until it is released. *organization_id* is a required
    keyword (task 4348 slice 2b-2a).
    """
    org = organization_id
    before = await _dead_run_snapshot(thread_id, organization_id=org)
    if before is None or (owner is not None and before[0] != owner):
        return None
    token = await claim_recovery(thread_id, organization_id=org)
    if token is None:
        return None
    if await _dead_run_snapshot(thread_id, organization_id=org) != before:
        await release_recovery(thread_id, token, organization_id=org)
        _log.info("run_liveness.recovery_moved_on", thread_id=thread_id[:12])
        return None
    _start_keeper(thread_id, token, organization_id=org)
    return token


async def recovery_in_progress(thread_id: str, *, organization_id: str | None) -> bool:
    """True while a party holds the recovery claim of *thread_id*.
    *organization_id* is a required keyword. With no org the answer is
    False (slice 2b-2b)."""
    org = stream_relay._key_org(thread_id, organization_id, "recovery_in_progress")
    if org is None:
        return False
    try:
        r = await _tenant_client()
        with organization_scope(org):
            return bool(await r.exists(recover_key(org, thread_id)))
    except Exception:
        return False


async def wait_out_recovery(
    thread_id: str, *, timeout: float | None = None, poll: float = 0.2,
    organization_id: str | None,
) -> None:
    """Wait while another party recovers this thread, at most the claim's TTL.

    The winner's new run releases the claim when it starts, so a waiter then
    routes INTO that run (a steer) instead of starting a second one.
    *organization_id* is a required keyword (task 4348 slice 2b-2a).
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + (RECOVER_TTL_SECONDS if timeout is None else timeout)
    while await recovery_in_progress(
        thread_id, organization_id=organization_id,
    ) and loop.time() < deadline:
        await asyncio.sleep(poll)


# ---------------------------------------------------------------------------
# Closing a dead run
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


async def interrupt_run(
    thread_id: str,
    *,
    reason: str = "restart",
    persist: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
    organization_id: str | None,
) -> dict[str, Any]:
    """Close a dead run. The caller holds the thread's recovery claim.

    In this order, and the order is the fix for a race:

    1. the marker events go into the stream;
    2. *persist* folds the stream into the saved reply, WHILE the run is still
       marked active, so no new run can start and reset the stream;
    3. the run is marked inactive, the org's live-run entry goes (#791), and
       the dead owner's record goes.

    *organization_id* is the caller's org, a required keyword (task 4348
    slice 2b-2a): the session's org, or the record's org for the sweep.
    Review N5: each call below takes ONE org, ``key_org``: the org of the
    dead run's record, and the caller's org when the record has none. So
    the actor read, the marker, ``RUN_FINISHED`` (and its steer give-back)
    and ``mark_inactive`` agree. Since slice 2b-2b each of them reads or
    writes the keys of ``key_org`` only. With no org at all, none of them
    touches a run key.
    """
    r = await _client()
    owner = None
    record: dict[str, Any] = {}
    actor = None
    with contextlib.suppress(Exception):
        owner = await r.get(run_owner_key(thread_id))
        if owner:
            raw = await r.hget(instance_runs_key(owner), thread_id)
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    record = parsed
    # The org of the dead run, from its own process record (written by
    # ``start_detached`` from its server argument). The terminal event gives
    # back the run's unread steers under it (task 4348).
    run_org = str(record.get("org") or "") or None
    key_org = run_org or organization_id
    with contextlib.suppress(Exception):
        actor = await stream_relay.get_run_actor(thread_id, organization_id=key_org)
    with contextlib.suppress(Exception):
        await stream_relay.push_event(thread_id, {
            "type": "CUSTOM",
            "name": INTERRUPTED_EVENT,
            "value": {"reason": reason, "at": _now_iso()},
        }, organization_id=key_org)
        await stream_relay.push_event(thread_id, {
            "type": "RUN_FINISHED",
            "threadId": thread_id,
            "interrupted": True,
        }, organization_id=key_org)
    rec = {"threadId": thread_id, "owner": owner, **record, "actor": actor}
    if persist is not None:
        try:
            await persist(rec)
        except Exception:
            _log.warning("run_liveness.persist_failed", thread_id=thread_id[:12])
    # Task 4838: the run died before its drain could mark its stream at the
    # end. The run is still marked active here, so no new run has reset the
    # stream, and its head is this run's.
    if record.get("org"):
        await stream_relay.mark_stream_org(thread_id, str(record["org"]))
    with contextlib.suppress(Exception):
        await stream_relay.mark_inactive(thread_id, organization_id=key_org)
    org = record.get("org")
    tokens = [str(t) for t in (record.get("tokens") or []) if t]
    if org and tokens:
        for token in tokens:
            with contextlib.suppress(Exception):
                await stream_relay.unregister_live_run(
                    thread_id, organization_id=org, token=token,
                )
    if owner:
        with contextlib.suppress(Exception):
            await r.hdel(instance_runs_key(owner), thread_id)
    return rec


def _record_org(raw: Any) -> str | None:
    """The ``"org"`` of one raw process record, or None."""
    try:
        record = json.loads(raw) if raw else {}
    except (json.JSONDecodeError, TypeError):
        return None
    org = record.get("org") if isinstance(record, dict) else None
    return str(org) if org else None


async def sweep_dead_instances() -> list[dict[str, Any]]:
    """Close every run that a dead process left marked active.

    One sweeper per dead process: ``SET NX`` on a claim key, so two live
    processes never close the same runs twice. Returns the closed runs'
    records. Logs ``run.interrupted_by_restart`` with the counts.
    """
    r = await _client()
    try:
        ids = await r.smembers(INSTANCES_KEY) or set()
    except Exception:
        _log.warning("run_liveness.sweep_read_failed")
        return []
    closed: list[dict[str, Any]] = []
    dead_instances = 0
    for iid in ids:
        if not iid or iid == INSTANCE_ID:
            continue
        try:
            if await r.exists(instance_key(iid)):
                continue
            claimed = await r.set(
                f"{INSTANCE_SWEEP_PREFIX}:{iid}", INSTANCE_ID, ex=60, nx=True,
            )
            if not claimed:
                continue
            dead_instances += 1
            runs = await r.hgetall(instance_runs_key(iid)) or {}
            for tid in list(runs):
                # The org of each run is the org of its own record. Since
                # slice 2b-2b the ACTIVE flag is the flag of that org. A
                # record with no org (a build before 2b-1) reads no flag, so
                # its run is skipped, and its record goes with the hash
                # below. So does a run of the old raw keys, across the
                # cutover (C3). Its holder then reads as stale (C6).
                run_org = _record_org(runs.get(tid))
                owner = await r.get(run_owner_key(tid))
                active = await stream_relay.is_active(tid, organization_id=run_org)
                if owner != iid or not active:
                    continue  # it ended, or a new run took the thread
                # One run at a time, under the thread's claim. A request that
                # recovers this thread right now holds it, so skip the run.
                # The claim re-checks that the run is still this dead one.
                token = await claim_dead_run(tid, owner=iid, organization_id=run_org)
                if token is None:
                    continue
                try:
                    closed.append(await interrupt_run(
                        tid, persist=_persist_one, organization_id=run_org,
                    ))
                finally:
                    await release_recovery(tid, token, organization_id=run_org)
            await r.delete(instance_runs_key(iid))
            await r.srem(INSTANCES_KEY, iid)
        except Exception:
            _log.warning("run_liveness.sweep_failed", instance=str(iid)[:40])
    if dead_instances or closed:
        _log.info(
            "run.interrupted_by_restart",
            instances=dead_instances, runs=len(closed),
            persisted=sum(1 for c in closed if c.get("messageId")),
        )
    return closed


async def _persist_one(rec: dict[str, Any]) -> None:
    """The gateway's fold for ONE run (``gateway.chat_recovery``)."""
    if _ON_INTERRUPTED is not None:
        await _ON_INTERRUPTED([rec])


# ---------------------------------------------------------------------------
# The beat loop
# ---------------------------------------------------------------------------

_SWEEP_TASK: asyncio.Task[None] | None = None


async def _sweep_quietly() -> None:
    try:
        await sweep_dead_instances()
    except Exception:  # noqa: BLE001
        _log.warning("run_liveness.sweep_crashed")


async def _heartbeat_loop() -> None:
    global _SWEEP_TASK
    n = 0
    while True:
        try:
            await beat()
            # ⚠️ The sweep runs in its OWN task. It folds replies into the
            # database, and a slow database must never delay a beat past the
            # TTL: a sibling would then read this live process as dead, and
            # start a second run on each of its threads. One sweep at a time.
            if (
                _SWEEP_ON and n % SWEEP_EVERY_BEATS == 0
                and (_SWEEP_TASK is None or _SWEEP_TASK.done())
            ):
                _SWEEP_TASK = asyncio.get_running_loop().create_task(
                    _sweep_quietly(), name="cc-instance-sweep",
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            _log.warning("run_liveness.beat_failed")
        n += 1
        await asyncio.sleep(INSTANCE_HEARTBEAT_EVERY)


def ensure_heartbeat() -> None:
    """Start the beat loop when none runs. A no-op outside an event loop."""
    global _HEARTBEAT_TASK
    if _HEARTBEAT_TASK is not None and not _HEARTBEAT_TASK.done():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _HEARTBEAT_TASK = loop.create_task(
        _heartbeat_loop(), name="cc-instance-heartbeat",
    )


def start_instance_heartbeat(
    on_interrupted: Callable[[list[dict[str, Any]]], Awaitable[None]] | None = None,
) -> None:
    """The gateway's startup: beat, sweep now, and sweep every third beat.

    *on_interrupted* persists the closed runs (the gateway's fold). The sweep
    runs inside the loop, so startup never waits on it.
    """
    global _ON_INTERRUPTED, _SWEEP_ON
    _ON_INTERRUPTED = on_interrupted
    _SWEEP_ON = True
    ensure_heartbeat()
    _log.info("run_liveness.started", instance=INSTANCE_ID)


async def stop_instance_heartbeat() -> None:
    """The gateway's shutdown: stop beating and delete this process's key.

    The next process then sees this one's runs as dead at once, rather than
    after the key's TTL. The runs end with this process either way.
    """
    global _HEARTBEAT_TASK, _SWEEP_ON, _SWEEP_TASK
    _SWEEP_ON = False
    sweep, _SWEEP_TASK = _SWEEP_TASK, None
    if sweep is not None and not sweep.done():
        sweep.cancel()
    task, _HEARTBEAT_TASK = _HEARTBEAT_TASK, None
    if task is not None and not task.done():
        task.cancel()
        with contextlib.suppress(BaseException):
            await asyncio.wait_for(asyncio.shield(task), timeout=2)
    with contextlib.suppress(Exception):
        r = await _client()
        await r.delete(instance_key(INSTANCE_ID))
    _log.info("run_liveness.stopped", instance=INSTANCE_ID)
