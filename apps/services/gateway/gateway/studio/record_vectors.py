"""The sweep of the vectors of the Studio records (WS-STU BRAIN-10b, task 6772).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``. A tick starts each
:data:`TICK_SECONDS`. It has two passes, in this order.

**1. The erase, for each org.** It makes no vendor call, and it needs no Redis.

* An org on the flag loses each vector of a field that the live version of no app opts in, and of a
  field that is not one ``normal`` text now. An archived app opts nothing in. A paused app does.
* Then the md5 of :data:`STALE_PAGES` pages of rows is compared with the text of now, also in a
  paused app. A row of another text goes, and so does a row of a text that is gone. Each page is a
  short transaction, because the record delete of a member waits for a row that the sweep deletes.
  Each statement has a time limit (``objects_store.vector_limit``). :func:`_sized` makes the next
  page smaller after a late one, so an org with slow texts still goes on.
* An org off the flag loses all its vectors after :data:`OFF_WAIT_S`. This reads no record.

**2. The embed, for each org on the flag**, until :data:`TICK_SEND_S`. It finds the texts with no
vector and sends them through ``kb_index.embed.embed``, as the owner of the app.

**No sensitive text reaches the vendor.** The scan of the records gives ids only.
``objects_store.read_vector_texts`` reads the texts right before each call, and the level, the
state, the version and the owner of the app are in the same statement. It is the one source of a
text that goes out. Its session closes, and :func:`_ask` then reads the flag again and calls.

**The time off the flag is in the memory of the process** (``_off_since``). So a fault of Redis
changes nothing. A restart starts the wait again, so the vectors go at most :data:`OFF_WAIT_S` and
one tick after the last restart. That is the safe side: the first tick off the flag sends nothing,
and only the delete waits. A key in Redis with an expiry could end early, or never start.

**The bounds.** The caps of an org are :data:`DAILY_REQUESTS` and :data:`MAX_VECTORS`. A tick reads
at most :data:`SCAN_PAGE` records of an org, and :data:`SCAN_MIN` more for each object after that,
and sends at most :data:`TICK_TEXTS`. The objects take turns, and a cursor for each object goes on in
the next tick. So an org with more records finds an edit after more than one tick.
``studio_records.updated_at`` is no help: ``_FOLLOW_SQL`` changes a text and leaves the time.

**A small request waits.** A request of fewer than :data:`embed_door.BATCH` texts waits until
:data:`SMALL_WAIT_S` after the last small one of the same owner in the same org. A full one goes at
once, and so does the first small one. So one busy owner makes about 144 small requests a day. A
cursor stays while its texts wait. After the day cap, the org has no scan until midnight UTC.
The cursors and these times live in memory. After a restart, one small request goes at once, and an
org at the cap has one more scan. Redis holds the count, so nothing more goes out.

**A Redis that does not answer** is a fault after :data:`REDIS_TIMEOUT_S`. The embed of each org
then stops for this tick, because all use one Redis. Redis can have done the command. A count is then
one too high, never too low. A lease then stays until :data:`LEASE_S`, and the org sends nothing.

**One tick at a time.** The loop waits for its tick. A lease in Redis (:func:`_lease`) keeps a
second process out of the embed of one org. The deletes need no lease: they skip a locked row.

**A failure and an outage.** The door gives None for both. After a request with no vector at all,
the sweep asks for the vector of :data:`PROBE`, a fixed word. No answer is an outage: it counts no
failure, and the OWNER waits :data:`OUTAGE_WAIT_S`, because a refusal can be of one owner. The next
owner goes on. After :data:`MAX_SILENT_IN_A_ROW` owners, each owner of the org waits. A late read of
the texts counts as no answer: the request is counted before the read, because nothing may be
between the read of a level and the call. So a read that is late again takes a request in each wait,
and not in each tick. With an answer,
one text of the request is bad, so the sweep halves the request until it finds that text. Three
failures park it.

**The cost.** An embed draws 0 credits (D19.2). The Router writes one ``usage_event`` for each
request, with the app ``studio``. A log line holds ids and counts only, and the type of an error.

Fences: ``tests/unit/test_studio_vector_sweep.py`` and ``test_studio_vector_sweep_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger, tenant_redis
from acb_common.db import mark_background
from acb_common.studio_flags import search_meaning_on
from acb_common.tenant_redis import key, organization_scope

from gateway.db import tenant_session
from gateway.kb_index import embed as embed_door
from gateway.studio import objects_store, packages_store
from gateway.studio.objects_store import VectorText
from gateway.studio.search import search_objects

_log = get_logger("gateway.studio.record_vectors")

#: Seconds between the end of a tick and the next one, and from the start to the first tick.
TICK_SECONDS = 120.0
#: Seconds to wait for a tick in progress when the gateway stops. More than one vendor call.
STOP_GRACE_SECONDS = 30.0
#: Seconds that an org must be off the flag before its vectors go. A short mistake of an operator
#: then costs no new embed of each record.
OFF_WAIT_S = 600.0
#: The caps of one org: the requests of one UTC day, and the rows of vectors.
DAILY_REQUESTS = 400
MAX_VECTORS = 50_000
#: The work of one org in one tick: the texts, the requests and the records that the scan reads.
TICK_TEXTS = 8 * embed_door.BATCH
TICK_REQUESTS = 16
SCAN_PAGE = 20_000
#: The page of an object after the others took all of :data:`SCAN_PAGE`.
SCAN_MIN = 1_000
#: The tries of one step in one tick, each with a quarter of the size, and the good steps after
#: which a smaller size grows again.
SIZE_TRIES, GROW_AFTER = 3, 3
#: The rows of one compare of the md5, which is one transaction, and the most of these in one tick.
STALE_PAGE, STALE_PAGES = 5_000, 4
#: The most rows of one delete by field, and the most of these deletes in one tick.
DROP_CHUNK, DROP_CHUNKS = 5_000, 10
#: Seconds after which one org, and one whole tick, start no new request.
ORG_SEND_S = 90.0
TICK_SEND_S = 300.0
#: The life of the lease. More than :data:`ORG_SEND_S`, one call and the writes of its vectors.
LEASE_S = 600
#: Seconds that an owner waits after no answer, and the owners in a row that make the org wait.
OUTAGE_WAIT_S = 900.0
MAX_SILENT_IN_A_ROW = 2
#: Seconds between two small requests of one owner in one org.
SMALL_WAIT_S = 600.0
#: The time of one command of Redis. The shared pool has no limit of its own.
REDIS_TIMEOUT_S = 2.0
#: The life of the counter of one day.
COUNTER_TTL_S = 26 * 3600
#: The Redis namespace, and the app and the job of each call.
NAMESPACE = "studio_vectors"
MODULE_SLUG, FEATURE = "studio", "studio.record_vectors"
#: A text of no tenant, that asks if the door answers.
PROBE = "hello"

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()
_clock = time.monotonic

#: The time when each org was first seen off the flag, or None when it holds no vector.
_off_since: dict[str, float | None] = {}
#: Where the next compare of the md5 starts, for each org.
_stale_after: dict[str, tuple[str, str, str]] = {}
#: The size that ended in time, and the good steps since, for each step that was late: the org, the
#: name of the step and what it reads. It has no entry for a step at its full size.
_sizes: dict[tuple[str, ...], tuple[int, int]] = {}
#: Where the next scan of the records starts, for each ``(org, object id)``.
_scan_after: dict[tuple[str, str], str] = {}
#: The count of the ticks of each org. It turns the order of the objects.
_turn: dict[str, int] = {}
#: When an ``(org, owner)`` may ask the door again after no answer, and send a small request again.
_outage_until: dict[tuple[str, str], float] = {}
_small_until: dict[tuple[str, str], float] = {}
#: The UTC day on which each org met the day cap.
_capped_on: dict[str, str] = {}


@dataclass(frozen=True)
class Unit:
    """One object that the live version of one running app opts in."""

    object_id: str
    keys: tuple[str, ...]
    version: int
    owner: str


@dataclass
class TickResult:
    """What one tick did. A test reads it, and the log line prints it."""

    orgs: int = 0
    off: int = 0
    dropped: int = 0
    requests: int = 0
    embedded: int = 0
    failures: int = 0
    skipped: int = 0
    failed: int = 0
    stops: dict[str, int] = field(default_factory=dict)

    def stop(self, reason: str) -> None:
        self.stops[reason] = self.stops.get(reason, 0) + 1


class _Stop(Exception):
    """The org sends no more in this tick. The one argument is the reason, a fixed word."""


class _Silent(Exception):
    """The door gave no answer for one owner, also not to :data:`PROBE`."""


@contextlib.asynccontextmanager
async def _timed_session(org: str, *, delete: bool = False) -> AsyncIterator[Any]:
    """A session of *org* with a time limit on each statement, for a read or a *delete*."""
    ms = objects_store.VECTOR_DELETE_MS if delete else objects_store.VECTOR_READ_MS
    async with tenant_session(org) as db, objects_store.vector_limit(db, ms):
        yield db


async def _sized(at: tuple[str, ...], full: int, result: TickResult,
                 work: Callable[[Any, int], Awaitable[Any]], *, delete: bool = False) -> Any:
    """``(size, answer)`` of ``work(session, size)``, or None when it was late :data:`SIZE_TRIES`
    times. After a late one, the next try takes a quarter, also in the next tick. ``at`` is the org,
    the name of the step and what it reads."""
    for _ in range(SIZE_TRIES):
        kept, good = _sizes.get(at, (full, 0))
        size = min(kept, full)
        try:
            async with _timed_session(at[0], delete=delete) as db:
                answer = await work(db, size)
        except objects_store.QueryError:
            result.stop(f"{at[1]}_late")
            _sizes[at] = max(1, size // 4), 0
            continue
        if at in _sizes:
            _sizes[at] = (kept, good + 1) if good + 1 < GROW_AFTER else (kept * 4, 0)
            if _sizes[at][0] >= full:
                del _sizes[at]
        return size, answer
    return None


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


# --- the apps, and the erase -------------------------------------------------


def opted_in(manifest: Any) -> dict[str, tuple[str, ...]]:
    """The keys of ``search.fields`` of each object that opts in and that ``shell.search`` names
    (C5a, ``search.search_objects``). It fails closed."""
    listed = set(search_objects(manifest))
    out: dict[str, tuple[str, ...]] = {}
    objects = manifest.get("objects") if isinstance(manifest, dict) else None
    for entry in objects if isinstance(objects, list) else []:
        name, search = (entry.get("name"), entry.get("search")) if isinstance(entry, dict) else (None, None)
        if name not in listed or not isinstance(search, dict) or search.get("semantic") is not True:
            continue
        keys = search.get("fields")
        out[name] = tuple(k for k in keys if isinstance(k, str)) if isinstance(keys, list) else ()
    return out


def newly_sent(live: Any, after: Any) -> dict[str, list[list[str]]]:
    """BRAIN-10g. ``sent``: each object and field whose text goes to the vendor with the manifest
    *after*, and did not with *live*, the live version (None is "no version"). A publish, a prepared
    version and a restore answer it, and with no row the key is absent. The versions of the installs do
    not count, because only the live version decides what the sweep sends. Pure. The twin for the
    publish dialog is ``diffSent`` of ``manifestDiff.ts``."""
    held = opted_in(live)
    rows = sorted({(name, k) for name, keys in opted_in(after).items()
                   for k in keys if k not in held.get(name, ())})
    return {"sent": [list(row) for row in rows]} if rows else {}


async def _units(db: Any) -> tuple[list[Unit], list[tuple[str, str]]]:
    """The objects that may be sent now, and each ``(object id, key)`` that keeps its vectors. An
    app that is paused is in the second only."""
    apps = await packages_store.list_meaning_apps(db)
    ready = await objects_store.vector_fields(db, [a.id for a in apps])
    units: list[Unit] = []
    keep: list[tuple[str, str]] = []
    for app in apps:
        for name, keys in opted_in(app.manifest).items():
            by_id: dict[str, list[str]] = {}
            for k in keys:
                if (oid := ready.get((app.id, name, k))) is not None:
                    by_id.setdefault(oid, []).append(k)
            for oid, open_keys in by_id.items():
                keep += [(oid, k) for k in open_keys]
                if not app.paused:
                    units.append(Unit(oid, tuple(open_keys), app.version, app.owner_email))
    return units, keep


async def _drop_others(org: str, keep: Sequence[tuple[str, str]], result: TickResult) -> bool:
    """Delete each vector that *keep* does not name, in short transactions. True when the org can
    still hold a vector."""
    for _ in range(DROP_CHUNKS):
        done = await _sized((org, "drop"), DROP_CHUNK, result, lambda db, size:
                            objects_store.drop_other_vectors(db, keep, limit=size), delete=True)
        if done is None:
            return True
        size, gone = done
        result.dropped += gone
        if gone < size:
            break
    async with _timed_session(org) as db:
        return bool(await objects_store.count_vectors(db))


async def _erase_off(org: str, result: TickResult) -> None:
    """An org off the flag. It reads the table of the vectors only, and that after the wait."""
    since = _off_since.setdefault(org, _clock())
    if since is None or _clock() - since < OFF_WAIT_S:
        return
    if not await _drop_others(org, (), result):
        _off_since[org] = None


async def _erase_on(org: str, result: TickResult) -> list[Unit]:
    """The erase of an org on the flag. Answers what may be sent. A late delete stops no later step,
    because the units come from the live versions."""
    _off_since.pop(org, None)
    async with _timed_session(org) as db:
        units, keep = await _units(db)
    if not await _drop_others(org, keep, result):
        _stale_after.pop(org, None)
        return units
    for _ in range(STALE_PAGES):
        done = None if _stopping.is_set() else await _sized(
            (org, "stale"), STALE_PAGE, result, lambda db, size: objects_store.drop_stale_vectors(
                db, _stale_after.get(org), page=size), delete=True)
        if done is None:
            break
        gone, after = done[1]
        result.dropped += gone
        if after is None:
            _stale_after.pop(org, None)
            break
        _stale_after[org] = after
    return units


# --- Redis: the lease and the counter ----------------------------------------


async def _redis(org: str, work: Callable[[tenant_redis.TenantRedis], Awaitable[Any]]) -> Any:
    """One command of Redis for *org*, in :data:`REDIS_TIMEOUT_S`. A fault or a late answer raises
    :class:`_Stop`. ⚠️ Redis can have done a command that is late."""
    try:
        async with asyncio.timeout(REDIS_TIMEOUT_S):
            with organization_scope(org):
                return await work(tenant_redis.get_tenant_redis())
    except Exception:
        raise _Stop("no_redis") from None


@contextlib.asynccontextmanager
async def _lease(org: str) -> AsyncIterator[bool]:
    """True while this process is the one that sends for *org*. A fault of Redis raises
    :class:`_Stop`, so nothing goes out. The lease ends by itself when a process dies."""
    token = uuid.uuid4().hex
    got = await _redis(org, lambda r: r.set(key(NAMESPACE, "lease"), token, nx=True, ex=LEASE_S))
    try:
        yield bool(got)
    finally:
        if got:
            with contextlib.suppress(_Stop):
                await _redis(org, lambda r: r.delete_if(key(NAMESPACE, "lease"), token))


async def _count_request(org: str) -> None:
    """Count one request of today BEFORE it goes out. The first command gives the key its expiry,
    so no counter stays for ever. Past the cap, or after a fault of Redis, it raises
    :class:`_Stop`, and nothing goes out."""
    day = _today()
    await _redis(org, lambda r: r.set(key(NAMESPACE, "requests", day), 0, nx=True, ex=COUNTER_TTL_S))
    used = int(await _redis(org, lambda r: r.incr(key(NAMESPACE, "requests", day), 1)))
    if used > DAILY_REQUESTS:
        _capped_on[org] = day
        raise _Stop("daily_cap")


# --- the embed ---------------------------------------------------------------


@dataclass
class _Run:
    """The embed of one org in one tick."""

    org: str
    result: TickResult
    until: float
    requests: int = 0
    #: True after the door gave a vector since the start of this chunk, so a request with none
    #: holds a bad text.
    answers: bool = False


async def _may_pay(org: str, owner: str) -> bool:
    """True when *owner* is an active member of *org* now. An owner who left would bill another
    org, or none. A ``system:`` owner is no member. A failed read proves nothing, so it is False."""
    from gateway import my_day_loop

    if "@" not in owner:
        return False
    try:
        return await my_day_loop.departed(org, owner) is None
    except Exception:
        return False


async def _ask(run: _Run, owner: str, load: Callable[[], Awaitable[list[Any]]],
               text_of: Callable[[Any], str]) -> list[tuple[Any, list[float] | None]]:
    """ONE request: count it, *load* the texts, read the flag again and call the door. Nothing is
    between the read of the texts and the call but that flag. No session is open during the call."""
    from acb_common._log import job_member_scope

    if _stopping.is_set() or _clock() >= run.until or run.requests >= TICK_REQUESTS:
        raise _Stop("bound")
    await _count_request(run.org)
    run.requests += 1
    items = await load()
    if not items:
        return []
    if not search_meaning_on(run.org):
        raise _Stop("off")
    run.result.requests += 1
    with job_member_scope(owner, app=MODULE_SLUG, agent=FEATURE):
        got = list(await embed_door.embed([text_of(i) for i in items], org=run.org))
    # The store refuses a number that is not finite, so such a vector is a failure of its text.
    vectors = [v if v is not None and all(map(math.isfinite, v)) else None
               for v in (got + [None] * len(items))[:len(items)]]
    run.answers = run.answers or any(v is not None for v in vectors)
    return list(zip(items, vectors, strict=True))


async def _write(run: _Run, item: VectorText, vector: list[float] | None) -> None:
    """One row, in a transaction of its own (``objects_store.write_record_vector``)."""
    where = {"object_id": item.object_id, "record_id": item.record_id, "key": item.key,
             "content_md5": item.content_md5}
    async with tenant_session(run.org) as db:
        if vector is not None:
            wrote = await objects_store.write_record_vector(db, **where, embedding=vector)
            run.result.embedded += wrote
        else:
            wrote = await objects_store.write_vector_failure(db, **where)
            run.result.failures += wrote
    run.result.skipped += not wrote


async def _send(run: _Run, owner: str, wanted: Sequence[VectorText]) -> None:
    """The vectors of *wanted*, at most one request of the door, and their rows."""
    async def load() -> list[VectorText]:
        async with _timed_session(run.org) as db:
            return await objects_store.read_vector_texts(db, wanted, owner=owner)

    async def probe() -> list[str]:
        return [PROBE]

    pairs = await _ask(run, owner, load, lambda item: item.text)
    if pairs and not any(v is not None for _, v in pairs):
        # One text alone counts a failure below. So the door must answer now, not a while ago.
        if len(pairs) == 1 or not run.answers:
            run.answers = False
            await _ask(run, owner, probe, str)
        if not run.answers:
            raise _Silent
        if len(pairs) > 1:
            items = [i for i, _ in pairs]
            half = len(items) // 2
            await _send(run, owner, items[:half])
            await _send(run, owner, items[half:])
            return
    busy: set[str] = set()
    for item, vector in pairs:
        if item.object_id in busy:
            run.result.skipped += 1
            continue
        try:
            await _write(run, item, vector)
        except objects_store.StoreBusy:
            busy.add(item.object_id)  # a publish holds it, and the next tick tries again
            run.result.skipped += 1


async def _scan(org: str, units: Sequence[Unit], result: TickResult) -> tuple[list[VectorText], dict[str, str | None]]:
    """The ids of the texts of *units* that need a vector, inside the cap of the vectors, and
    where the next scan of each object starts. Each object gets an equal part of the texts that are
    left. An object reads all the records that are left, so an org below :data:`SCAN_PAGE` has each
    record in each tick. The turn of the objects shares them in a larger org. A late scan ends it."""
    found: list[VectorText] = []
    after: dict[str, str | None] = {}
    records = SCAN_PAGE
    async with _timed_session(org) as db:
        room = MAX_VECTORS - await objects_store.count_vectors(db)
    if room <= 0:
        raise _Stop("vector_cap")
    texts = min(TICK_TEXTS, room)
    for at, unit in enumerate(units):
        limit = min(texts, max(embed_door.BATCH, texts // (len(units) - at)))
        if limit <= 0:
            break
        done = await _sized((org, "scan", unit.object_id), max(SCAN_MIN, records), result,
                            lambda db, size, unit=unit, limit=limit: objects_store.waiting_texts(
                                db, unit.object_id, unit.keys, unit.version,
                                _scan_after.get((org, unit.object_id)), page=size, limit=limit))
        if done is None:
            break
        more, after[unit.object_id], read = done[1]
        records -= read
        texts -= len(more)
        found += more
    return found, after


async def _send_owner(run: _Run, owner: str, items: Sequence[VectorText]) -> Sequence[VectorText]:
    """The requests of one owner. Answers the texts that had their turn. A small request waits
    until :data:`SMALL_WAIT_S` after the last one."""
    who = (run.org, owner)
    for at in range(0, len(items), embed_door.BATCH):
        chunk = items[at:at + embed_door.BATCH]
        small = len(chunk) < embed_door.BATCH
        if (small and _small_until.get(who, 0.0) > _clock()) or not await _may_pay(run.org, owner):
            return items[:at]
        run.answers, before = False, run.requests
        try:
            await _send(run, owner, chunk)
        finally:
            if small and run.requests > before:
                _small_until[who] = _clock() + SMALL_WAIT_S
    return items


async def _embed_org(org: str, units: Sequence[Unit], run: _Run) -> None:
    """The embed of one org, under the lease."""
    owners: dict[str, bool] = {}
    for unit in units:
        if unit.owner not in owners:
            owners[unit.owner] = await _may_pay(org, unit.owner)
    ready = [u for u in units if owners[u.owner]]
    if not ready:
        raise _Stop("no_payer")
    turn = _turn[org] = _turn.get(org, -1) + 1
    start = turn % len(ready)
    ready = ready[start:] + ready[:start]
    found, after = await _scan(org, ready, run.result)
    owner_of = {u.object_id: u.owner for u in ready}
    by_owner: dict[str, list[VectorText]] = {}
    for item in found:
        by_owner.setdefault(owner_of[item.object_id], []).append(item)
    open_items = {oid: sum(i.object_id == oid for i in found) for oid in after}
    silent = 0
    try:
        for owner, items in by_owner.items():
            try:
                for item in await _send_owner(run, owner, items):
                    open_items[item.object_id] -= 1
                    silent = 0
            except (_Silent, objects_store.QueryError) as exc:
                run.result.stop("outage" if isinstance(exc, _Silent) else "read_late")
                silent += 1
                stop = silent >= MAX_SILENT_IN_A_ROW
                for who in {u.owner for u in units} if stop else {owner}:
                    _outage_until[org, who] = _clock() + OUTAGE_WAIT_S
                if stop:
                    return
    finally:
        # A cursor moves only past the texts that had their turn.
        for oid, cursor in after.items():
            if open_items[oid] > 0:
                continue
            if cursor is None:
                _scan_after.pop((org, oid), None)
            else:
                _scan_after[org, oid] = cursor


async def _embed(org: str, units: Sequence[Unit], result: TickResult, until: float) -> None:
    """Pass 2 for one org. The reason of a stop is a count of the log line."""
    units = [u for u in units if _outage_until.get((org, u.owner), 0.0) <= _clock()]
    if not units or _capped_on.get(org) == _today():
        return
    run = _Run(org, result, min(until, _clock() + ORG_SEND_S))
    reason = ""
    try:
        async with _lease(org) as mine:
            if mine:
                await _embed_org(org, units, run)
            else:
                reason = "lease"
    except _Stop as stop:
        reason = str(stop)
    if reason:
        result.stop(reason)
        _log.info("studio.record_vectors.stop", organization_id=org, reason=reason,
                  requests=run.requests)


# --- the tick and the loop ---------------------------------------------------


async def run_tick() -> TickResult:
    """One pass of the erase over each org, and then one of the embed. One org never hides another."""
    # The one unbound read of the Studio loops. The team chats borrow a read in the same way.
    from gateway.studio.backups_loop import _organization_ids

    result = TickResult()
    orgs = await _organization_ids()
    ready: list[tuple[str, list[Unit]]] = []

    async def guard(org: str, work: Awaitable[Any]) -> Any:
        try:
            return await work
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            result.failed += 1
            _log.warning("studio.record_vectors.org_failed", organization_id=org,
                         error=type(exc).__name__)
            return None

    for org in orgs:
        if _stopping.is_set():
            return result
        if search_meaning_on(org):
            result.orgs += 1
            units = await guard(org, _erase_on(org, result))
            if units:
                ready.append((org, units))
        else:
            result.off += 1
            await guard(org, _erase_off(org, result))
    if ready:
        turn = _turn[""] = _turn.get("", -1) + 1
        start = turn % len(ready)
        until = _clock() + TICK_SEND_S
        for org, units in ready[start:] + ready[:start]:
            if _stopping.is_set() or _clock() >= until:
                break
            await guard(org, _embed(org, units, result, until))
            if "no_redis" in result.stops:
                break  # one Redis for all, so each org more would wait for the same fault
    if result.dropped or result.requests or result.failed or result.stops:
        _log.info("studio.record_vectors.tick", **asdict(result))
    return result


async def _wait(seconds: float) -> None:
    """Wait *seconds*, or less when the gateway stops."""
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(_stopping.wait(), timeout=seconds)


async def _loop() -> None:
    mark_background()  # its sessions never take the connection of a member
    await _wait(TICK_SECONDS)
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let one bad tick end the loop
            _log.warning("studio.record_vectors.loop_error", error=type(exc).__name__)
        await _wait(TICK_SECONDS)


async def start_record_vectors() -> bool:
    """Start the loop. Idempotent. Each tick reads the flag itself, because an org that leaves the
    flag must lose its vectors."""
    global _task
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="studio-record-vectors")
    _log.info("studio.record_vectors.started", tick_secs=TICK_SECONDS)
    return True


async def stop_record_vectors() -> None:
    """Stop the loop and wait for a tick in progress. Safe when it never started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for still in pending:
        _log.warning("studio.record_vectors.stop_timed_out")
        still.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await still


__all__ = ["TICK_SECONDS", "TickResult", "Unit", "opted_in", "run_tick", "start_record_vectors",
           "stop_record_vectors"]
