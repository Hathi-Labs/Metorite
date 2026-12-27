"""The embed sweep of Knowledge (WS-61 KB-3c, ``knowledge_base.md`` §6.4).

A page gets its vectors from the job that its write schedules. Some chunks
miss that job: a page published before ``KNOWLEDGE_EMBED`` named its org, a
job that the door refused, a page larger than ``index.MAX_PENDING``. Every
:data:`TICK_SECONDS` this loop indexes them, so the whole knowledge base can
be found by meaning.

**The pages with no chunks** (task 5717). A write makes the chunks of a
page. So a page that was published before the index existed has none, until
somebody edits it. Before the vectors, each tick reads at most
:data:`MAX_PAGES` published pages with no chunk, for each org. It locks each
page row and runs ``index.reindex_page``. A page that a write holds is left
for the next tick. Each page gives one chunk at least, so no page comes back.
The new chunks wait :data:`MIN_AGE_S` like all others.

**One tick.**

1. With no org on ``KNOWLEDGE_EMBED`` (``flags.knowledge_embed_named``), the
   tick ends before it reads anything.
2. It lists the orgs from the RLS-EXEMPT ``organization`` table and keeps
   each org where ``flags.knowledge_embed_allowed`` is true.
3. For each org it reads at most :data:`MAX_CHUNKS` chunks with a NULL
   vector, of a published page, older than :data:`MIN_AGE_S`, in one short
   ``tenant_session(org)``. It groups them by page.
4. For each page it calls the door with NO session open, inside
   ``job_member_scope(member)``. The member is the page's author, or else
   the member of its newest version, and only while that member is still
   active in THIS org (``my_day_loop.departed``). So the Router's member
   proof holds, and no member bills another org.
5. It writes with ``index.write_vectors``: the ``content_sha`` and
   ``embedding IS NULL`` guard, in a new short session.

**Each chunk once.** A request-time job embeds only the shas that its write
inserted (H-330). The sweep takes only chunks older than :data:`MIN_AGE_S`.
That is more than the longest request-time job, four requests of
``embed.TIMEOUT_S``. So the sweep never takes a chunk that a job still holds.

**Flat cost.** At most :data:`MAX_CHUNKS` chunks for each org in a tick. A
chunk that the door refused, or a page with no member to bind, waits
:data:`RETRY_AFTER_S` before the sweep takes it again, so one bad chunk
cannot hold every tick.

**A page with no vector at all** (KB-3c fix round 1). The door answers
``None`` for every text of a refusal, an outage, a count mismatch or a
vector of the wrong size, and the sweep cannot tell them apart. So a page
of two or more chunks with no vector waits :data:`OUTAGE_BACKOFF_S`, and
the sweep goes on to the next page. After :data:`MAX_EMPTY_IN_A_ROW`
groups in a row with no vector, the org stops for this tick. So a real
outage costs at most two calls for each org in a tick, and one bad page
never holds the pages after it. A failed identity read parks nothing: the
page is tried again in the next tick.

**The log.** One line for each tick: the org count, the chunk count, the
vectors written. Never page text, never a member.

**Dark.** ``KNOWLEDGE_EMBED_SWEEP`` (default on) gates the START inside
:func:`start_kb_embed_sweep`, never in ``main.py``. With it on, the loop
does no work until ``KNOWLEDGE_EMBED`` names an org. ``_organization_ids``
is the one unbound read, a tenant-discovery site registered in
``tests/unit/test_db_engine_seam.py``. Fences:
``tests/unit/test_kb_embed_sweep.py`` and, R8,
``tests/unit/test_kb_search_r8.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass

from acb_common import get_logger
from sqlalchemy import text

from gateway.db import get_db, tenant_session
from gateway.kb_index import embed as embed_door
from gateway.kb_index import index as kb_index
from gateway.kb_index.chunk import embed_text
from gateway.routes.knowledge import flags

_log = get_logger("gateway.kb_index.sweep")

#: Seconds between two ticks.
TICK_SECONDS = 120.0

#: The most chunks of one org in one tick.
MAX_CHUNKS = 128

#: The most pages with no chunk that one tick chunks for one org.
MAX_PAGES = 16

#: The age a chunk must have before the sweep takes it. More than the
#: longest request-time job: ``index.MAX_PENDING / embed.BATCH`` requests of
#: ``embed.TIMEOUT_S`` each, so 80 s.
MIN_AGE_S = 120

#: Seconds a refused chunk waits before the sweep takes it again.
RETRY_AFTER_S = 3600.0

#: Seconds a page of two or more chunks with no vector at all waits. It can
#: be an outage, so the wait is short: two ticks.
OUTAGE_BACKOFF_S = 2 * TICK_SECONDS

#: Groups in a row with no vector that stop the org for this tick.
MAX_EMPTY_IN_A_ROW = 2

#: Seconds to wait for a tick in progress when the gateway stops.
STOP_GRACE_SECONDS = 30.0

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()

#: ``(org, chunk id) -> monotonic time`` after which the sweep takes the
#: chunk again. The gateway is one process, so in-process state is enough.
_waiting: dict[tuple[str, int], float] = {}


@dataclass(frozen=True)
class Waiting:
    """One chunk with no vector, and the members who may pay for it."""

    pending: kb_index.Pending
    page_id: str
    members: tuple[str, ...]


@dataclass
class TickResult:
    """What one tick did. A test reads it, and the log line prints it."""

    orgs: int = 0
    chunked: int = 0
    chunks: int = 0
    written: int = 0
    no_member: int = 0
    unverified: int = 0
    refused: int = 0
    outages: int = 0


def sweep_enabled() -> bool:
    """True when ``KNOWLEDGE_EMBED_SWEEP`` is on. The one reader is ``flags``."""
    return flags.knowledge_embed_sweep_enabled()


async def _organization_ids() -> list[str]:
    """Every organization id, from the RLS-EXEMPT ``organization`` table.

    The one unbound read of this loop (a tenant-discovery site).
    """
    db = await get_db()
    try:
        rows = (await db.execute(text("SELECT id FROM organization ORDER BY id"))).fetchall()
    finally:
        await db.close()
    return [str(r.id) for r in rows]


def _skipped(org: str, now: float) -> list[int]:
    """The chunk ids of *org* that still wait. Drops the ids whose wait is over."""
    for key in [k for k, until in _waiting.items() if until <= now]:
        _waiting.pop(key, None)
    return [cid for (o, cid) in _waiting if o == org]


def _park(org: str, chunk_ids: list[int], now: float, wait: float = RETRY_AFTER_S) -> None:
    for cid in chunk_ids:
        _waiting[(org, cid)] = now + wait


class _Unverified(Exception):
    """The identity read failed, so no member is proven or refused."""


async def chunk_missing(org: str, limit: int) -> int:
    """Chunk at most *limit* published pages of *org* that have no chunk.

    An integrity write, listed in the visibility fence with its reason. The
    rows stay in the database, and the answer is a count. ``FOR UPDATE SKIP
    LOCKED`` keeps a page write and this pass apart: the write holds the page
    row, so the pass never chunks a body that is being replaced.
    """
    async with tenant_session(org) as db:
        pages = (await db.execute(
            text("SELECT p.id, p.space_id, p.state, p.title, p.body_md "
                 "FROM kb_pages p "
                 "WHERE p.organization_id = CAST(:org AS uuid) "
                 "AND p.state = 'published' "
                 "AND NOT EXISTS (SELECT 1 FROM kb_chunks c "
                 " WHERE c.organization_id = p.organization_id "
                 " AND c.source_kind = 'page' AND c.source_id = p.id) "
                 "ORDER BY p.id LIMIT :n FOR UPDATE OF p SKIP LOCKED"),
            {"org": org, "n": int(limit)},
        )).fetchall()
        for page in pages:
            await kb_index.reindex_page(db, page, organization_id=org)
    return len(pages)


async def select_waiting(org: str, limit: int, skip: list[int]) -> list[Waiting]:
    """The oldest chunks of *org* with no vector, of a published page.

    An integrity read, listed in the visibility fence with its reason. It
    runs for the sweep, with no member, and it hands the text to the embed
    door only, never to a person. The two member columns name who may pay.
    """
    async with tenant_session(org) as db:
        rows = (await db.execute(
            text("SELECT c.id, c.content_sha, c.heading_path, c.raw, "
                 "c.source_id::text AS page_id, p.author_email, "
                 "(SELECT v.author_email FROM kb_page_versions v "
                 " WHERE v.organization_id = p.organization_id AND v.page_id = p.id "
                 " ORDER BY v.version DESC LIMIT 1) AS editor_email "
                 "FROM kb_chunks c "
                 "JOIN kb_pages p ON p.id = c.source_id "
                 "AND p.organization_id = c.organization_id AND p.state = 'published' "
                 "WHERE c.organization_id = CAST(:org AS uuid) "
                 "AND c.source_kind = 'page' AND c.embedding IS NULL "
                 "AND c.created_at < now() - make_interval(secs => :age) "
                 "AND NOT (c.id = ANY(CAST(:skip AS bigint[]))) "
                 "ORDER BY c.created_at, c.id LIMIT :n"),
            {"org": org, "age": int(MIN_AGE_S), "skip": [int(s) for s in skip],
             "n": int(limit)},
        )).fetchall()
    out: list[Waiting] = []
    for r in rows:
        members = tuple(dict.fromkeys(
            m for m in (str(r.author_email or "").strip(), str(r.editor_email or "").strip())
            if "@" in m
        ))
        out.append(Waiting(
            pending=kb_index.Pending(id=int(r.id), content_sha=str(r.content_sha),
                                     text=embed_text(r.heading_path, r.raw)),
            page_id=str(r.page_id), members=members,
        ))
    return out


async def _payer(
    org: str, members: tuple[str, ...], known: dict[str, bool | None],
) -> str | None:
    """The first of *members* who is still active in *org*, or ``None``.

    The one departed rule of the gateway (``my_day_loop.departed``). *known*
    holds the answers of this tick, so each member costs one read. A failed
    read proves nothing, so that member does not pay. When no member is
    proven and a read failed, it raises :class:`_Unverified`, and the caller
    parks nothing (fix round 1, P3-a).
    """
    from gateway import my_day_loop

    failed = False
    for member in members:
        if member not in known:
            try:
                known[member] = await my_day_loop.departed(org, member) is None
            except Exception:  # a failed read does not prove the member
                known[member] = None
        if known[member]:
            return member
        failed = failed or known[member] is None
    if failed:
        raise _Unverified
    return None


def _by_page(found: list[Waiting]) -> dict[str, list[Waiting]]:
    pages: dict[str, list[Waiting]] = {}
    for w in found:
        pages.setdefault(w.page_id, []).append(w)
    return pages


async def run_org(org: str, result: TickResult) -> None:
    """One org's share of a tick. Raises nothing that the tick must see."""
    from acb_common._log import job_member_scope

    now = time.monotonic()
    result.chunked += await chunk_missing(org, MAX_PAGES)
    found = await select_waiting(org, MAX_CHUNKS, _skipped(org, now))
    result.chunks += len(found)
    known: dict[str, bool | None] = {}
    empty_in_a_row = 0
    for group in _by_page(found).values():
        if _stopping.is_set():
            return
        ids = [w.pending.id for w in group]
        try:
            member = await _payer(org, group[0].members, known)
        except _Unverified:
            # A failed read says nothing about the member: try again next tick.
            result.unverified += len(group)
            continue
        if member is None:
            result.no_member += len(group)
            _park(org, ids, now)
            continue
        # No session is open here: the read has closed, the write opens its own.
        with job_member_scope(member, app=embed_door.DEFAULT_MODULE):
            vectors = await embed_door.embed([w.pending.text for w in group], org=org)
        vectors = (list(vectors) + [None] * len(group))[:len(group)]
        if not any(v is not None for v in vectors):
            empty_in_a_row += 1
            if len(group) > 1:
                # A refusal, an outage or a bad answer: they look the same.
                # A short wait, then the next page.
                result.outages += 1
                _park(org, ids, now, OUTAGE_BACKOFF_S)
            else:
                result.refused += 1
                _park(org, ids, now)
            if empty_in_a_row >= MAX_EMPTY_IN_A_ROW:
                return  # most likely an outage: stop this org for this tick
            continue
        empty_in_a_row = 0
        rows = [(w.pending, v) for w, v in zip(group, vectors, strict=True) if v is not None]
        lost = [w.pending.id for w, v in zip(group, vectors, strict=True) if v is None]
        if lost:
            result.refused += len(lost)
            _park(org, lost, now)
        if rows:
            result.written += await kb_index.write_vectors(org, rows)


async def run_tick() -> TickResult:
    """One pass over the orgs on ``KNOWLEDGE_EMBED``. One log line."""
    result = TickResult()
    if not flags.knowledge_embed_named():
        return result
    orgs = [o for o in await _organization_ids() if flags.knowledge_embed_allowed(o)]
    result.orgs = len(orgs)
    for org in orgs:
        if _stopping.is_set():
            break
        try:
            await run_org(org, result)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one org must not hide the others
            _log.warning("knowledge.embed_sweep.org_failed", error=type(exc).__name__)
    _log.info("knowledge.embed_sweep.tick", orgs=result.orgs, chunked=result.chunked,
              chunks=result.chunks,
              written=result.written, no_member=result.no_member,
              unverified=result.unverified, refused=result.refused,
              outages=result.outages)
    return result


async def _loop() -> None:
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let one bad tick end the loop
            _log.warning("knowledge.embed_sweep.loop_error", error=type(exc).__name__)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(_stopping.wait(), timeout=TICK_SECONDS)


async def start_kb_embed_sweep() -> bool:
    """Start the sweep when ``KNOWLEDGE_EMBED_SWEEP`` is on. Idempotent.

    With the switch off it starts no task, logs once, and returns False.
    """
    global _task
    if not sweep_enabled():
        _log.info("knowledge.embed_sweep.disabled")
        return False
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="kb-embed-sweep")
    _log.info("knowledge.embed_sweep.started", tick_secs=TICK_SECONDS,
              max_chunks=MAX_CHUNKS)
    return True


async def stop_kb_embed_sweep() -> None:
    """Stop the sweep and wait for a tick in progress. Safe when it never started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for still in pending:
        _log.warning("knowledge.embed_sweep.stop_timed_out")
        still.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await still


def loop_running() -> bool:
    return _task is not None and not _task.done()


__all__ = [
    "MAX_CHUNKS",
    "MAX_EMPTY_IN_A_ROW",
    "MAX_PAGES",
    "MIN_AGE_S",
    "OUTAGE_BACKOFF_S",
    "RETRY_AFTER_S",
    "TICK_SECONDS",
    "TickResult",
    "Waiting",
    "chunk_missing",
    "run_org",
    "run_tick",
    "select_waiting",
    "start_kb_embed_sweep",
    "stop_kb_embed_sweep",
    "sweep_enabled",
]
