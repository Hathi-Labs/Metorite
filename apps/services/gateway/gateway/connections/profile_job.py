"""The trigger of the profiler of a connection (WS-SEM SEM-13e-3, task 4509).

Spec: ``project-docs/specs/semantic_model.md`` §10.10. Dark behind
``CONNECTION_MODEL_ORGS`` and ``JOB_QUEUE``. Both are off by default.

One job kind, :data:`KIND`, on the one queue (``docs/job_queue.md``) runs
``profiler.profile`` for one connection. Four starts queue it:

1. **A connect.** The register route and the OAuth callback call
   ``profile_trigger.queue_profile`` with :data:`CONNECT`, and it calls
   :func:`after_save`. The job is due :data:`SETTLE` (90 s) later. The three
   connect paths of an API template call ``profile_trigger.queue_api_profile``
   (SEM-18b-1), and it calls :func:`request` with :data:`CONNECT`. The job of
   an ``api:`` row runs ``profiler.profile`` with no change, because
   :func:`_server_of` gives None for it.
2. **An approval.** The approve route does the same with :data:`APPROVE`.
   The job is due 90 s later.
3. **The week.** :func:`seed_week` is a hook of ``worker.seed_hooks``. It
   queues one :data:`WEEK` job for each connected ``mcp:`` org row and ISO
   week, at the slot of the connection.
4. **"Read it again".** :func:`request` with :data:`ADMIN` queues a job that
   is due now. SEM-16 owns the route and the button.

**The job contract (§10.10 decision 4).** The payload is EXACTLY
``connection_id``, ``reason`` and ``try``. It never holds an org: the worker
gives the org of the claim. The dedupe key is ``profile:<id>`` for an event,
``profile:<id>:admin`` for "Read it again", and ``profile:<id>:<YYYY-Www>``
for the week. Each enqueue goes through :func:`_enqueue`, with
``max_attempts=1``.

**One try (§10.10 decision 2).** The kind is ``detached`` and not
idempotent. A worker that dies after the decide step spent credits, so the
queue never runs a job a second time. A follow-up is a NEW job.

**The settle (§10.10 "The spend rules").** The handler runs ``hold``,
``complete`` and at most one ``enqueue`` in one last session. When ``hold``
is False, or ``complete`` changes no row, the handler queues nothing. When
``CONNECTION_MODEL_ORGS`` went off during the run, it queues nothing.

- The spend table: ``stopped:limited`` and ``stopped:cache`` queue the next
  try after 90, 300 or 900 s, until try 4. ``failed:*`` at try 1 queues try 2
  after 900 s. The follow-up keeps the reason and the key of its job.
- An approval during the run: the handler reads the approval hashes of THIS
  server before the run, and again in the settle session. When they differ,
  it queues the job that the dedupe key dropped: reason ``approve``, key
  ``profile:<id>``, try 1. A due spend-table follow-up comes first, because
  its run reads the approvals again.

**Tenancy (R5).** *org* comes from the claim of the worker, the session of
the member, or the org loop of the worker. Never from request input. Each
read and write runs in ``tenant_session(org)``. No session stays open over
the run of the profiler. This module adds no table and no Redis key. The
seed cache is a dict in memory.

**The producers.** :func:`after_save` runs only on the success path of a
route, after the write of the member committed. It opens its own session.
A route reaches it only through ``connections/profile_trigger.py``. That
module imports this one and calls :func:`after_save` inside ONE guard that
logs the class of a fault only. So neither a fault nor a failed import of
this module changes the answer of the member.

Fences: ``tests/unit/test_connection_profile_job.py`` and
``tests/unit/test_connection_profile_job_r8.py`` (R8).
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common import get_logger

from gateway.connections import mcp as mcp_registry
from gateway.connections import profiler, semantic_model, store
from gateway.db import tenant_session
from gateway.jobs import queue, worker
from gateway.studio import mcp_approvals

_log = get_logger("connections.profile_job")

__all__ = [
    "ADMIN",
    "APPROVE",
    "CONNECT",
    "KIND",
    "MAX_TRY",
    "SETTLE",
    "WEEK",
    "after_save",
    "follow_up",
    "register_jobs",
    "request",
    "run_job",
    "seed_week",
    "slot_at",
    "week_label",
]

#: The job kind on the shared queue.
KIND = "connection.profile"

#: The four reasons of a job (§10.10 decision 4).
CONNECT = "connect"
APPROVE = "approve"
WEEK = "week"
ADMIN = "admin"
REASONS: tuple[str, ...] = (CONNECT, APPROVE, WEEK, ADMIN)

#: The highest ``try`` of a job. A try 4 run queues no follow-up.
MAX_TRY = 4
#: The wait of a job that an event queues. It is longer than
#: ``mcp_tools.RATE_WINDOW_S``, so a full org window is empty again.
SETTLE = timedelta(seconds=90)
#: The wait before the next try after ``stopped:limited`` or
#: ``stopped:cache``, by the try that stopped. Try 4 has no entry.
LIMITED_WAITS: dict[int, timedelta] = {
    1: timedelta(seconds=90), 2: timedelta(seconds=300), 3: timedelta(seconds=900)}
#: The wait before try 2 after a ``failed:*`` run at try 1.
FAILED_WAIT = timedelta(seconds=900)
#: The outcomes that queue the next try (§10.10 "The spend rules").
LIMITED: frozenset[str] = frozenset({"stopped:limited", "stopped:cache"})

#: The quarters of an hour in one week. The slot of a connection is one of
#: them (§10.10 "The week").
WEEK_SLOTS = 672
SLOT = timedelta(minutes=15)


def _now() -> datetime:
    """The clock of this module. A test replaces it."""
    return datetime.now(UTC)


def _allowed(org: Any) -> bool:
    """True when the worker is on and ``CONNECTION_MODEL_ORGS`` holds *org*.
    Each start reads this first (§10.10 decision 6)."""
    return (bool(org) and worker.worker_enabled()
            and semantic_model.connection_model_allowed(str(org)))


# ── The keys and the slot ───────────────────────────────────────────────────


def _id(connection_id: Any) -> str:
    """The canonical text of a connection id. A bad id raises ValueError."""
    return str(uuid.UUID(str(connection_id)))


def event_key(connection_id: str) -> str:
    """The dedupe key of a job that a connect or an approval queues."""
    return f"profile:{connection_id}"


def admin_key(connection_id: str) -> str:
    """The dedupe key of the admin's "Read it again"."""
    return f"profile:{connection_id}:admin"


def week_label(now: datetime) -> str:
    """The ISO year and week of *now* in UTC, as ``YYYY-Www`` (``%G-W%V``).
    So 2027-01-01 is ``2026-W53``."""
    iso = now.astimezone(UTC).isocalendar()
    return f"{iso.year:04d}-W{iso.week:02d}"


def week_key(connection_id: str, label: str) -> str:
    """The dedupe key of the weekly job of a connection."""
    return f"profile:{connection_id}:{label}"


def slot_at(connection_id: str, now: datetime) -> datetime:
    """The time of the slot of *connection_id* in the ISO week of *now*. The
    slot is the SHA-256 of the id, modulo :data:`WEEK_SLOTS` quarters of an
    hour from Monday 00:00 UTC."""
    at = now.astimezone(UTC)
    iso = at.isocalendar()
    monday = datetime.fromisocalendar(iso.year, iso.week, 1).replace(tzinfo=UTC)
    digest = hashlib.sha256(connection_id.encode("ascii")).digest()
    return monday + SLOT * (int.from_bytes(digest, "big") % WEEK_SLOTS)


# ── The one enqueue ─────────────────────────────────────────────────────────


async def _enqueue(db: Any, connection_id: str, reason: str, tries: int, key: str,
                   run_at: datetime, *, now: datetime) -> queue.Enqueued:
    """The ONE enqueue of this module. The payload holds exactly
    ``connection_id``, ``reason`` and ``try``, and never an org."""
    payload = {"connection_id": connection_id, "reason": reason, "try": tries}
    return await queue.enqueue(db, KIND, payload, run_at=run_at, dedupe_key=key,
                               max_attempts=1, now=now)


# ── The producers ───────────────────────────────────────────────────────────


async def after_save(org: Any, server: str, reason: str) -> bool:
    """Queue a profile of the MCP server *server* of *org*, due
    :data:`SETTLE` later. True when a new job was queued.

    *org* comes from the session of the member. A second start while a job
    of the key is live adds no job. ⚠️ A fault raises here. A route never
    calls this function itself. It calls ``profile_trigger.queue_profile``,
    which imports this module and calls it inside ONE guard."""
    if reason not in (CONNECT, APPROVE):
        raise ValueError("a producer queues connect or approve")
    if not _allowed(org):
        return False
    at = _now()
    async with tenant_session(str(org)) as db:
        row = await store.get(db, str(org), mcp_registry.provider_for(server),
                              mcp_registry.OWNING_APP)
        if row is None:
            return False
        done = await _enqueue(db, row.id, reason, 1, event_key(row.id), at + SETTLE,
                              now=at)
    return done.created


async def request(org: str, connection_id: Any, reason: str = ADMIN, *,
                  now: datetime | None = None) -> queue.Enqueued | None:
    """Queue a profile of the connection *connection_id* of *org*.

    :data:`ADMIN` is the admin's "Read it again". It is due now, with the
    key ``profile:<id>:admin``. :data:`CONNECT` and :data:`APPROVE` are due
    :data:`SETTLE` later, with the key ``profile:<id>``. None when the
    worker or the flag is off, or when *org* holds no such connection. The
    caller takes *org* from the session, never from request input (R5)."""
    if reason not in (CONNECT, APPROVE, ADMIN):
        raise ValueError("reason must be connect, approve or admin")
    cid = _id(connection_id)
    if not _allowed(org):
        return None
    at = now if now is not None else _now()
    key, due = (admin_key(cid), at) if reason == ADMIN else (event_key(cid), at + SETTLE)
    async with tenant_session(org) as db:
        if await store.get_by_id(db, org, cid) is None:
            return None
        return await _enqueue(db, cid, reason, 1, key, due, now=at)


#: The ISO week that :func:`seed_week` last queued or found, by org and
#: connection. A restart empties it, and ``queue.seen_key`` stops a second job.
_WEEK_SEEDED: dict[tuple[str, str], str] = {}


async def seed_week(org: str, now: datetime) -> None:
    """The weekly hook of ``worker.seed_hooks``. One :data:`WEEK` job for each
    connected ``mcp:`` org row and ISO week, from the slot of the row.

    It queues only when no job of the week key exists in ANY state
    (``queue.seen_key``). So a restart after the slot never runs a second
    job in the week."""
    if not _allowed(org):
        return
    at = now.astimezone(UTC)
    label = week_label(at)
    seeded: list[tuple[str, str]] = []
    async with tenant_session(org) as db:
        rows = await store.list_by_prefix(db, org, mcp_registry.PREFIX,
                                          mcp_registry.OWNING_APP)
        for row in rows:
            if row.status != store.STATUS_CONNECTED:
                continue
            if _WEEK_SEEDED.get((org, row.id)) == label or slot_at(row.id, at) > at:
                continue
            key = week_key(row.id, label)
            if not await queue.seen_key(db, KIND, key):
                await _enqueue(db, row.id, WEEK, 1, key, at, now=at)
            seeded.append((org, row.id))
    # The cache changes only after the session committed.
    for item in seeded:
        _WEEK_SEEDED[item] = label


# ── The handler ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Follow:
    """One follow-up job: its reason, its try, its key and its wait."""

    reason: str
    tries: int
    key: str
    wait: timedelta


def follow_up(outcome: str, tries: int) -> tuple[int, timedelta] | None:
    """The next try and its wait after a run that ended *outcome* at try
    *tries*, or None (§10.10 "The spend rules"). Pure.

    Only ``stopped:limited``, ``stopped:cache`` and a ``failed:*`` at try 1
    queue a next try. These runs end before the decide step, so they spent
    nothing. ``refused:model:*`` queues none: its body is the same on each
    run, or the flag or the connection changed after the decide step."""
    if outcome in LIMITED:
        wait = LIMITED_WAITS.get(tries)
        return None if wait is None else (tries + 1, wait)
    if outcome.startswith("failed:") and tries == 1:
        return 2, FAILED_WAIT
    return None


def _parse(payload: dict[str, Any]) -> tuple[str, str, int]:
    """The connection id, the reason and the try of a payload, or ValueError.
    The worker then fails the job, and nothing follows it."""
    reason, tries = payload.get("reason"), payload.get("try")
    if reason not in REASONS:
        raise ValueError("the payload holds no known reason")
    if isinstance(tries, bool) or not isinstance(tries, int) or not 1 <= tries <= MAX_TRY:
        raise ValueError("the payload holds no try from 1 to 4")
    return _id(payload.get("connection_id")), str(reason), tries


def _server_of(row: Any) -> str | None:
    """The server name of an ``mcp:`` row of ``integrations``, or None."""
    if (row is None or row.owning_app != mcp_registry.OWNING_APP
            or not row.provider.startswith(mcp_registry.PREFIX)):
        return None
    return str(row.provider[len(mcp_registry.PREFIX):])


def _hashes_of(hashes: dict[tuple[str, str], str], server: str) -> dict[str, str]:
    """The approved hash of each tool of *server* only (§10.10 B12)."""
    return {tool: h for (name, tool), h in hashes.items() if name == server}


async def run_job(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The ``detached`` handler of :data:`KIND`. The worker opens no session.

    With the flag off, it settles the job and reads nothing else. Else one
    short session reads the server name and its approval hashes. Then
    ``profiler.profile`` runs with its own sessions. Then :func:`_settle`."""
    cid, reason, tries = _parse(payload)
    if not semantic_model.connection_model_allowed(org):
        await _settle(org, claim, cid, reason, tries, profiler.Profile(profiler.OFF),
                      None, None)
        return
    async with tenant_session(org) as db:
        server = _server_of(await store.get_by_id(db, org, cid))
        before = (None if server is None
                  else _hashes_of(await mcp_approvals.approved_hashes(db), server))
    result = await profiler.profile(org, cid, again=reason == ADMIN)
    await _settle(org, claim, cid, reason, tries, result, server, before)


async def _settle(org: str, claim: queue.Claim, cid: str, reason: str, tries: int,
                  result: profiler.Profile, server: str | None,
                  before: dict[str, str] | None) -> None:
    """``hold``, ``complete`` and at most one follow-up, in one session."""
    async with tenant_session(org) as db:
        if not await queue.hold(db, claim):
            _log.info("connections.profile_job.lease_lost")
            return
        at = _now()
        if await queue.complete(db, claim, now=at) != 1:
            _log.info("connections.profile_job.complete_lost")
            return
        follow: _Follow | None = None
        if semantic_model.connection_model_allowed(org):
            nxt = follow_up(result.outcome, tries)
            if nxt is not None:
                row = await queue.get_job(db, claim.id)
                key = getattr(row, "dedupe_key", None) or event_key(cid)
                follow = _Follow(reason, nxt[0], str(key), nxt[1])
            elif server is not None and before is not None:
                after = _hashes_of(await mcp_approvals.approved_hashes(db), server)
                if after != before:
                    # The approval that the dedupe key dropped (§10.10 (a)).
                    follow = _Follow(APPROVE, 1, event_key(cid), SETTLE)
        if follow is not None:
            await _enqueue(db, cid, follow.reason, follow.tries, follow.key,
                           at + follow.wait, now=at)
    _log.info("connections.profile_job.done", reason=reason, tries=tries,
              outcome=result.outcome, requests=result.requests,
              follow_up=follow.reason if follow is not None else "")


# ── The registry ────────────────────────────────────────────────────────────


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind and the weekly seed hook. Safe to call twice. One
    try only (not idempotent): a second try could spend credits again.

    The weekly seed has its own line, so a "no" to the weekly run
    (SEM-Q-13e-2) removes one line."""
    worker.register(KIND, run_job, mode="detached", idempotent=False, replace=replace,
                    effect="own_rows")
    if seed_week not in worker.seed_hooks:
        worker.seed_hooks.append(seed_week)


register_jobs()
