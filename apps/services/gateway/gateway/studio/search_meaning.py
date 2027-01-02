"""Company search over Studio records by meaning (WS-STU BRAIN-10c, task 6773).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``. The ``studio`` source of
``retrieval/sources.py`` calls :func:`search_by_meaning` beside the word search of
``search.py``. ``retrieval/company.py`` makes the one embed of the turn, and *vector* waits for it.

**A vector only chooses record ids.** ``objects_store.nearest_records`` finds them with the row
rules, the stored level and the text of now. ``objects_store.read_records_by_id`` then reads the
values as the member, on the surface ``search``. This module writes no SQL and builds no rule.

**Two yeses.** The version that the member runs must opt the object in (``record_vectors.opted_in``),
and it must declare the field. The sweep keeps vectors only for what the live version opts in.

**The apps are read twice**, before the wait for the vector and after it. The first read finds
whether any vector is there, so a member with none waits for nothing. The second one decides. So an
app that is paused or uninstalled during the embed gives no hit. No session is open in the wait.

**Limits.** The caps of ``search.py`` on packages, objects and records. An app with no search by
meaning takes no place. The hits of all apps are in the order of the distance.

**Time.** *budget_s* is the time until the caller cancels this search, and it holds the wait for
the embed too. Each of the two reads takes at most ``search.BUDGET_S`` of it. The nearest read of
one object takes at most half of the time left for all, and the read of the values has its own
:data:`READ_S`. So one late or failed object removes its own hits only. Several late ones can leave
no time for the next.

**A fault that stops the whole search is said (BRAIN-10e).** When no object answered and a read
failed, :func:`search_by_meaning` raises :class:`MeaningFailed`, or ``TimeoutError`` for a late one.
``retrieval/company.py`` then says ``failed`` or ``timed_out``. The word hits stay. When one object
answered, also with no hit, the search ran, and the faults of the others are in the log only.

Fences: ``tests/unit/test_studio_search_meaning.py`` and ``test_studio_search_meaning_r8.py`` (R8).
"""

from __future__ import annotations

import dataclasses
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from acb_common.studio_access import SURFACE_SEARCH, Viewer
from acb_common.studio_flags import search_meaning_on
from acb_common.studio_query import TIMEOUT as QUERY_TIMEOUT

from gateway.db import tenant_session as _tenant_session
from gateway.studio import objects_store, search
from gateway.studio.record_vectors import opted_in

_log = get_logger("gateway.studio.search_meaning")

#: The farthest cosine distance of a hit. It is the floor of 0.30 of Email
#: (``VECTOR_MIN_SIM``), which has the same model. The nearest record to any words is always
#: there, so without a limit words with no relation find a record.
MAX_DISTANCE = 0.70
#: Seconds at the end of the time of the caller, for the commit.
RESERVE_S = 0.3
#: Seconds that only the read of the values can use. A late nearest read cannot take them.
READ_S = 0.3


class MeaningFailed(RuntimeError):
    """No object of the member answered the search by meaning, because a read failed."""


@dataclass
class _Reads:
    """What became of the reads of one pass (BRAIN-10e)."""

    #: True once one object answered, also with no hit.
    answered: bool = False
    failed: bool = False
    late: bool = False

    def fault(self, exc: Exception) -> None:
        if isinstance(exc, TimeoutError) or getattr(exc, "code", None) == QUERY_TIMEOUT:
            self.late = True
        else:
            self.failed = True

    def check(self) -> None:
        """Raise when a fault or the clock stopped every read. A late one wins, as in
        ``turn_vector.note_read``."""
        if self.answered:
            return
        if self.late:
            raise TimeoutError("the search by meaning of Studio was late")
        if self.failed:
            raise MeaningFailed("the search by meaning of Studio failed")


@dataclass(frozen=True)
class _Spot:
    """One object of one app that the member may search by meaning, and the fields to ask."""

    package: Any
    is_viewer: bool
    obj: Any
    keys: tuple[str, ...]
    who: Viewer


def _objects(manifest: Any) -> list[str]:
    """The objects of *manifest* that a search by meaning reads, in the order of ``shell.search``."""
    ready = opted_in(manifest)
    return [n for n in search.search_objects(manifest) if ready.get(n)][:search.MAX_OBJECTS]


async def _spots(db: Any, member: str, org: str | None, until: float,
                 reads: _Reads) -> list[_Spot]:
    """Each :class:`_Spot` of *member* now. An error of one app or one object skips it, and
    *reads* keeps it."""
    from gateway.package_host.viewer import row_viewer

    try:
        async with db.begin_nested():
            apps = await search._candidates(db, member, org, names=_objects)
    except Exception as exc:
        search._stop_if_cancelled(exc)
        _log.warning("studio.search_meaning.candidates_failed", error=type(exc).__name__)
        reads.fault(exc)
        return []
    out: list[_Spot] = []
    for package, is_viewer in apps:
        ready = opted_in(package.manifest)
        for name in _objects(package.manifest):
            if time.monotonic() >= until:
                reads.late = True
                return out
            obj = await search._open_object(db, package, is_viewer, name, fault=reads.fault)
            if obj is None:
                continue
            keys = tuple(f.key for f in obj.fields if f.key in ready[name])
            if keys:
                # SHARE-1a: the roles of a member belong to one install.
                out.append(_Spot(package, is_viewer, obj, keys, row_viewer(
                    member, package, org, surface=SURFACE_SEARCH)))
    return out


async def _near(db: Any, spots: list[_Spot], vector: list[float], total: int,
                until: float, reads: _Reads) -> list[tuple[_Spot, objects_store.NearRecord]]:
    """The nearest records of all *spots*, at most ``PER_PACKAGE`` of one app and *total* in all.
    A spot that is not the last one gets half of the time left, so it cannot stop the next ones."""
    near: list[tuple[_Spot, objects_store.NearRecord]] = []
    for i, spot in enumerate(spots, 1):
        left = until - time.monotonic()
        if left <= 0:
            reads.late = True
            break
        try:
            async with db.begin_nested():
                rows = await objects_store.nearest_records(
                    db, spot.obj.id, vector, spot.keys, package_id=spot.package.id,
                    viewer=spot.who, limit=search.PER_PACKAGE, max_distance=MAX_DISTANCE,
                    budget_s=left if i == len(spots) else left / 2)
            near += [(spot, n) for n in rows]
            # An object with a near record answers when `_read` reads its values.
            reads.answered = reads.answered or not rows
        except Exception as exc:  # one object never fails the search
            search._stop_if_cancelled(exc)
            reads.fault(exc)
            _log.warning("studio.search_meaning.near_failed", error=type(exc).__name__,
                         timeout=getattr(exc, "code", None) == QUERY_TIMEOUT)
    taken: dict[str, int] = {}
    out = []
    for spot, n in sorted(near, key=lambda pair: pair[1].distance):
        pid = str(spot.package.id)
        taken[pid] = taken.get(pid, 0) + 1
        if taken[pid] <= search.PER_PACKAGE:
            out.append((spot, n))
    return out[:total]


async def _read(db: Any, near: list[tuple[_Spot, objects_store.NearRecord]],
                until: float, org: str | None, reads: _Reads) -> list[search.Found]:
    """The hits of *near*, in its order, as each viewer reads the records. A record that does not
    show the text that matched gives no hit."""
    groups: dict[tuple[str, str], tuple[_Spot, dict[str, str]]] = {}
    for spot, n in near:
        groups.setdefault((str(spot.package.id), spot.obj.id), (spot, {}))[1][n.record_id] = n.key
    found: dict[tuple[str, str], search.Found] = {}
    for (_pid, oid), (spot, keys) in groups.items():
        left = until - time.monotonic()
        if left <= 0:
            reads.late = True
            break
        try:
            async with db.begin_nested():
                records = await objects_store.read_records_by_id(
                    db, oid, list(keys), package_id=spot.package.id, viewer=spot.who, budget_s=left)
            reads.answered = True
        except Exception as exc:
            search._stop_if_cancelled(exc)
            reads.fault(exc)
            _log.warning("studio.search_meaning.read_failed", error=type(exc).__name__,
                         timeout=getattr(exc, "code", None) == QUERY_TIMEOUT)
            continue
        titles = [f.key for f in search._text_fields(spot.obj)]
        for rec in records:
            if spot.is_viewer:
                rec = spot.package.project_record(spot.obj.name, rec)
            matched = keys[str(rec.id)]
            if not search._flat(rec.data.get(matched)):
                continue
            # The title, then the text that matched, then the other texts.
            title = next((k for k in titles if search._flat(rec.data.get(k))), None)
            hit = search._found(spot.package, spot.obj, rec, list(dict.fromkeys(
                [*([title] if title else []), matched, *titles])), org=org,
                is_viewer=spot.is_viewer)
            if title is None:  # only a long text shows, and it can hold 20,000 characters
                hit = dataclasses.replace(hit, title="", snippet=hit.title)
            found[(oid, str(rec.id))] = hit
    order = [(spot.obj.id, n.record_id) for spot, n in near]
    return [found[key] for key in order if key in found]


async def search_by_meaning(
    user: Any, q: str, k: int, *, vector: Callable[[str], Awaitable[list[float] | None]],
    budget_s: float | None = None,
) -> list[search.Found]:
    """At most *k* records near *q* in meaning, that *user* reads, the nearest first.

    *vector* gives the vector of *q*, or None. It is not awaited when no object of the member holds
    a vector. The member and the org come from the session, never from request input (R5).

    It raises when a fault or the clock stopped every read (:meth:`_Reads.check`)."""
    org = getattr(user, "organization_id", None)
    member = str(getattr(user, "email", "") or "").strip().lower()
    total = max(0, min(int(k), search.MAX_TOTAL))
    if not search_meaning_on(org) or "@" not in member or not search._flat(q) or not total:
        return []
    end = None if budget_s is None else time.monotonic() + budget_s - RESERVE_S

    def clock() -> float:
        until = time.monotonic() + search.BUDGET_S
        return until if end is None else min(until, end)

    reads = _Reads()
    async with _tenant_session() as db:
        spots = await _spots(db, member, org, clock(), reads)
        ready = bool(spots) and await objects_store.has_vectors(db, [s.obj.id for s in spots])
    reads.answered = bool(spots)
    reads.check()
    if not ready:
        return []
    found = await vector(q)
    if found is None or not search_meaning_on(org):
        return []
    until = clock()
    reads = _Reads()
    async with _tenant_session() as db:
        spots = await _spots(db, member, org, until - READ_S, reads)
        near = await _near(db, spots, found, total, until - READ_S, reads)
        hits = await _read(db, near, until, org, reads)
    reads.check()
    return hits
