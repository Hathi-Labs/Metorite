"""The delete walk of a generic module (WS-53 task 3870, ``crm_platform.md``
§18.7, CRM-Q6a).

Hermetic: no database, no network. A fake Zoho pages the records of a module
by ``Modified_Time``, as in ``test_crm_module_reread.py``. A fake session
answers the two reads of ``engine._drop_stale``. The fake doors keep the
mirror rows in memory, each with its ``created_at`` and its seen stamp. So
these tests prove the rules of the engine. ``test_crm_module_delete_walk_r8.py``
proves the SQL on Postgres.

What is proved here, each with a positive control on the same fixture, so a
test that says "nothing happens" fails on the code of before task 3870:

* The first complete weekly read that misses a record keeps it (strike one).
  The second complete read that misses it deletes it. The first walk never
  deletes.
* A record that a read lists again loses its strike.
* A read that stops (the reserve, an error, a tie that is too wide), a read
  that finds a record with no ``Modified_Time``, a read of changes, a first
  import and a weekly read from before task 3870 mark and delete nothing. A
  read that runs over two runs keeps its start and its count.
* The guard of the core walk refuses a mass delete and keeps every row. An
  empty read deletes nothing.
* Each walk counts Zoho once, at its start, and keeps that count while it
  pauses. A failed start count never lets it delete. A walk over 25 hours
  deletes, and so does a module that starts after a long walk of another.
  With 1 credit above the reserve a walk does not start. A walk that starts
  again counts again. The flag off makes no count call.
* The flag off and a held key do nothing. Two walks closer than 24 hours are
  one strike. A weekly read that fails three times ends with no delete.
* Each statement names the org. Another module is never touched. No log line
  holds a record id.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.crm_sources.base import (
    BudgetExhausted,
    SourceCursor,
    SourceError,
    SourcePage,
    SourceRecord,
)
from gateway.crm_sync import engine
from gateway.crm_sync.runs import CursorRow

ORG = "00000000-0000-0000-0000-000000000001"
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
LONG_AGO = NOW - timedelta(days=90)
#: The start of each weekly read in these tests, 8 days apart.
W1, W2, W3, W4 = (NOW + timedelta(days=8 * n) for n in range(4))
EPOCH = datetime(2026, 10, 1, tzinfo=UTC)

INVOICES = "module:Invoices"
QUOTES = "module:Quotes"

#: The stale predicate of the core walk. The fake session answers the read
#: that holds it, and fails on any other text, so the fake and the SQL agree.
STALE_PREDICATE = "((ext_seen_at IS NULL AND created_at < :prev) OR ext_seen_at < :prev)"

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"


def _stamp(minute: int) -> str:
    return (EPOCH + timedelta(minutes=minute)).isoformat()


# ── The fakes ────────────────────────────────────────────────────────────────


class _Result:
    def __init__(self, scalar: Any = None, rows: list[Any] | None = None) -> None:
        self._scalar = scalar
        self._rows = rows or []
        self.rowcount = 1

    def scalar(self) -> Any:
        return self._scalar

    def fetchall(self) -> list[Any]:
        return list(self._rows)

    def first(self) -> Any:
        return self._rows[0] if self._rows else None


@dataclass
class Row:
    """One mirror row: its ``created_at`` and its ``ext_seen_at``."""

    created: datetime
    seen: datetime | None = None


@dataclass
class World:
    """The fake Zoho, the fake mirror and what the engine did to them."""

    #: API name -> the records that Zoho holds now.
    zoho: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    #: ``(API name, ext_id)`` -> the mirror row.
    rows: dict[tuple[str, str], Row] = field(default_factory=dict)
    #: cursor module -> the last row that the engine saved.
    saved: dict[str, CursorRow] = field(default_factory=dict)
    reads: list[tuple[str, SourceCursor]] = field(default_factory=list)
    #: ``(sql, params)`` of each statement of the fake session.
    sql: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    #: Each call of the seen door and of the delete door.
    marks: list[dict[str, Any]] = field(default_factory=list)
    deletes: list[dict[str, Any]] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    page_size: int = 50
    flag_on: bool = True
    #: The start of the run in progress. A new row takes it as ``created_at``.
    now: datetime = NOW
    #: ``(API name, page)`` -> how many more reads of that page fail.
    fail: dict[tuple[str, int], int] = field(default_factory=dict)
    fail_code: str = ""
    #: True: each ``count_records`` call fails. The calls are counted.
    count_fails: bool = False
    count_calls: int = 0
    #: What ``count_records`` answers: ``"zoho"`` for the records that Zoho
    #: holds, or a fixed number, or None (Zoho gives no count).
    count_answer: Any = "zoho"
    #: ``(entity, the start of the run)`` of each ``count_records`` call.
    count_log: list[tuple[str, datetime]] = field(default_factory=list)
    #: Task 4254: the ids in an approval process. The list and the count hide
    #: them. A read by ids returns them only with ``any_state``.
    unapproved: set[str] = field(default_factory=set)
    #: ``(entity, ids, any_state)`` of each read by ids, and its error.
    ids_reads: list[tuple[str, tuple[str, ...], bool]] = field(default_factory=list)
    ids_error: Exception | None = None
    #: Task 6467: from this read by ids on (1 is the first), Zoho answers
    #: with no record. And the ids that no such read returns.
    ids_empty_from: int | None = None
    ids_missing: set[str] = field(default_factory=set)

    def stale(self, module: str, prev: datetime) -> list[str]:
        """What the stale read of ``_drop_stale`` answers, done in Python."""
        return sorted(
            ext for (api, ext), row in self.rows.items()
            if api == module and (
                (row.seen is None and row.created < prev)
                or (row.seen is not None and row.seen < prev)
            )
        )


class _Db:
    def __init__(self, world: World) -> None:
        self.world = world

    async def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = str(statement)
        p = dict(params or {})
        self.world.sql.append((sql, p))
        if sql == engine.MODE_SHARE_SQL:
            return _Result(scalar="mirror")
        if sql == engine._MODULE_OURS_SQL or sql.startswith(
            "SELECT count(*) AS n FROM crm_module_records",
        ):
            return _Result(scalar=sum(1 for api, _e in self.world.rows if api == p["module"]))
        if sql.startswith("SELECT ext_id FROM crm_module_records"):
            assert STALE_PREDICATE in sql, sql
            rows = self.world.stale(p["module"], p["prev"])
            return _Result(rows=[SimpleNamespace(ext_id=e) for e in rows])
        assert "crm_module_records" not in sql, f"an unknown statement: {sql}"
        return _Result()


class _Zoho:
    """One provider call. It pages the records of a module by
    ``Modified_Time``, the way the keyset read of the client does."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.credits_used = 0

    async def credits_remaining(self) -> int | None:
        return None

    async def list_users(self) -> tuple[SourceRecord, ...]:
        return ()

    async def count_records(self, entity: str) -> int | None:
        self.credits_used += 1
        self.world.count_calls += 1
        self.world.count_log.append((entity, self.world.now))
        if self.world.count_fails:
            raise SourceError("HTTP 500")
        if self.world.count_answer != "zoho":
            return self.world.count_answer
        return len(self._listable(entity.split(":", 1)[1]))

    def _listable(self, api: str) -> list[dict[str, Any]]:
        return [r for r in self.world.zoho.get(api, [])
                if r["id"] not in self.world.unapproved]

    async def list_by_ids(
        self, entity: str, ext_ids: tuple[str, ...], *, any_state: bool = False,
    ) -> tuple[SourceRecord, ...]:
        self.credits_used += 1
        self.world.ids_reads.append((entity, tuple(ext_ids), any_state))
        if self.world.ids_error is not None:
            raise self.world.ids_error
        nth = len(self.world.ids_reads)
        if self.world.ids_empty_from is not None and nth >= self.world.ids_empty_from:
            return ()
        api = entity.split(":", 1)[1]
        rows = self.world.zoho.get(api, []) if any_state else self._listable(api)
        return tuple(SourceRecord(entity, r["id"], None, dict(r))
                     for r in rows
                     if r["id"] in ext_ids and r["id"] not in self.world.ids_missing)

    async def list_changed(self, entity: str, cursor: SourceCursor) -> SourcePage:
        self.credits_used += 1
        self.world.reads.append((entity, cursor))
        api = entity.split(":", 1)[1]
        if self.world.fail.get((api, cursor.page), 0) > 0:
            self.world.fail[(api, cursor.page)] -= 1
            error = SourceError("HTTP 500")
            error.code = self.world.fail_code
            raise error
        rows = sorted(self._listable(api),
                      key=lambda r: (r.get("Modified_Time") or "", r["id"]))
        since = cursor.since
        if since is not None:
            rows = [r for r in rows if r.get("Modified_Time") and (
                datetime.fromisoformat(r["Modified_Time"]) > since
                or (datetime.fromisoformat(r["Modified_Time"]) == since
                    and r["id"] not in cursor.seen_ids))]
        size = self.world.page_size
        start = (cursor.page - 1) * size
        chunk = rows[start:start + size]
        more = start + size < len(rows)
        nxt = SourceCursor(since=since, page=cursor.page + 1, seen_ids=cursor.seen_ids)
        return SourcePage(
            tuple(
                SourceRecord(
                    entity, r["id"],
                    datetime.fromisoformat(r["Modified_Time"]) if r.get("Modified_Time") else None,
                    dict(r),
                )
                for r in chunk
            ),
            nxt if more else None,
        )


class _Log:
    """The log of the engine: each line as its text."""

    def __init__(self, world: World) -> None:
        self.world = world

    def _line(self, message: str, *args: Any, **_kw: Any) -> None:
        self.world.logs.append(message % args if args else message)

    info = warning = error = debug = _line


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()

    @asynccontextmanager
    async def session(org: str) -> AsyncIterator[_Db]:
        assert org == ORG, "each session is the tenant session of the org"
        yield _Db(w)

    async def save(_ctx: Any, _db: Any, row: CursorRow, _status: str) -> None:
        w.saved[row.module] = row

    async def upsert(
        _db: Any, _src: str, module: str, ext_id: str, _values: dict[str, Any],
    ) -> bool:
        if (module, ext_id) in w.rows:
            return False
        w.rows[(module, ext_id)] = Row(created=w.now + timedelta(minutes=1))
        return True

    async def mark(
        _db: Any, src: str, module: str, ext_ids: list[str], seen_at: datetime,
        *, org: str,
    ) -> int:
        w.marks.append({"src": src, "module": module, "ids": list(ext_ids),
                        "seen": seen_at, "org": org})
        moved = 0
        for ext in ext_ids:
            row = w.rows.get((module, ext))
            if row is not None and (row.seen is None or row.seen < seen_at):
                row.seen = seen_at
                moved += 1
        return moved

    async def delete(
        _db: Any, src: str, module: str, ext_ids: list[str], *, org: str | None = None,
    ) -> int:
        w.deletes.append({"src": src, "module": module, "ids": list(ext_ids), "org": org})
        return sum(1 for ext in ext_ids if w.rows.pop((module, ext), None) is not None)

    async def credential(_org: str) -> object:
        return object()

    monkeypatch.setattr(engine, "tenant_session", session)
    monkeypatch.setattr(engine, "_save_cursor", save)
    monkeypatch.setattr(engine, "upsert_module_records_from_source", upsert)
    # ``raising=False``: this file must fail on its assertions, not on a
    # missing name, when it runs against the code of before task 3870.
    monkeypatch.setattr(engine, "mark_module_records_seen_from_source", mark, raising=False)
    monkeypatch.setattr(engine, "delete_module_records_from_source", delete)
    monkeypatch.setattr(engine, "source_factory", lambda _cred, _budget: _Zoho(w))
    monkeypatch.setattr(engine, "_fresh_credential", credential)
    monkeypatch.setattr(engine, "_enabled", lambda _org: True)
    monkeypatch.setattr(engine, "_now", lambda: w.now + timedelta(minutes=5))
    monkeypatch.setattr(engine, "_log", _Log(w))
    monkeypatch.setattr(
        engine.flags, "module_reread_allowed", lambda _org: w.flag_on, raising=False,
    )
    return w


def _ctx(
    cursors: dict[str, CursorRow], *, started: datetime,
    holds: dict[str, Any] | None = None, budget: int | None = None,
    label: bool = False, entity: str = INVOICES, final: bool = False,
    credits_left: int | None = None,
) -> engine._Ctx:
    handle = engine.RunHandle(
        org=ORG, run_id="r", kind="incremental", connection_id="c",
        reconcile=frozenset(), cursors=dict(cursors), counts=engine._blank_counts(),
        estimate=None, holds=holds or {}, scopes=("ZohoCRM.modules.invoices.READ",),
        final=final,
    )
    ctx = engine._Ctx(handle, should_stop=lambda: False, credit_budget=budget)
    ctx.started = started
    ctx.credits_left = credits_left
    ctx.owners = {}
    ctx.label_rereads = {entity} if label else set()
    return ctx


def _api(entity: str) -> str:
    return entity.split(":", 1)[1]


def _start(
    world: World, entity: str = INVOICES, *, mirror: tuple[str, ...] = ("i1", "i2", "i3"),
    zoho: tuple[str, ...] = ("i1", "i2"), first_import: bool = False,
) -> None:
    """A module that the mirror read in full 8 days before ``W1``. The mirror
    holds *mirror*, made long ago and never stamped. Zoho holds *zoho*. A
    record of *mirror* that is not in *zoho* was deleted in Zoho, and the
    deleted list never named it."""
    api = _api(entity)
    for ext in mirror:
        world.rows[(api, ext)] = Row(created=LONG_AGO)
    world.zoho[api] = [{"id": ext, "Modified_Time": _stamp(n)} for n, ext in enumerate(zoho)]
    module = engine.changed_module(entity)
    if first_import:
        world.saved[module] = CursorRow(module, None, {"in_progress": False}, None, None)
        return
    world.saved[module] = CursorRow(
        module, EPOCH + timedelta(minutes=len(zoho)),
        {
            "in_progress": False, "offset_paged": False, "watermark_ids": [],
            "failed": {}, "retry_from": None,
            "checked_at": (W1 - timedelta(hours=2)).isoformat(),
        },
        LONG_AGO, W1 - timedelta(days=8),
    )


async def _run(
    world: World, *, at: datetime, entity: str = INVOICES, count: Any = "zoho",
    **kw: Any,
) -> engine._Ctx:
    """One changed pass of *entity* at *at*. A walk that starts in it counts
    the module at its start (``count_records``). That count is the number of
    records that Zoho holds, unless *count* says another."""
    world.now = at
    module = engine.changed_module(entity)
    cursors: dict[str, CursorRow] = {module: world.saved[module]}
    ctx = _ctx(cursors, started=at, entity=entity, **kw)
    world.count_answer = count
    try:
        await engine._changed_pass(ctx, entity)
    finally:
        world.count_answer = "zoho"
    return ctx


def _state(world: World, entity: str = INVOICES) -> dict[str, Any]:
    return dict(world.saved[engine.changed_module(entity)].state or {})


def _seen_prev(world: World, entity: str = INVOICES) -> Any:
    return _state(world, entity).get("seen_prev")


def _gone(world: World, ext: str, entity: str = INVOICES) -> bool:
    return (_api(entity), ext) not in world.rows


# ── Two strikes ──────────────────────────────────────────────────────────────


async def test_a_first_miss_keeps_the_row_and_a_second_miss_drops_it(world: World) -> None:
    _start(world)
    first = await _run(world, at=W1)
    assert not _gone(world, "i3"), "the first walk never deletes"
    assert world.rows[("Invoices", "i3")].seen is None, "strike one"
    assert world.rows[("Invoices", "i1")].seen == W1
    assert world.deletes == []
    assert _seen_prev(world) == W1.isoformat()
    assert first.counts[INVOICES]["deleted"] == 0

    second = await _run(world, at=W2)
    assert _gone(world, "i3"), "strike two"
    assert world.deletes == [{"src": "zoho", "module": "Invoices", "ids": ["i3"], "org": ORG}]
    assert second.counts[INVOICES]["deleted"] == 1
    assert _seen_prev(world) == W2.isoformat()
    assert not _gone(world, "i1") and not _gone(world, "i2")


async def test_a_record_seen_again_loses_its_strike(world: World) -> None:
    _start(world)
    await _run(world, at=W1)  # i3 missed: strike one
    world.zoho["Invoices"].append({"id": "i3", "Modified_Time": _stamp(9)})
    await _run(world, at=W2)  # listed again
    assert world.rows[("Invoices", "i3")].seen == W2
    world.zoho["Invoices"] = [r for r in world.zoho["Invoices"] if r["id"] != "i3"]
    await _run(world, at=W3)  # missed once more: strike one only
    assert not _gone(world, "i3")
    await _run(world, at=W4)
    assert _gone(world, "i3")


# ── A read that does not end, or is no complete walk ─────────────────────────


@pytest.mark.parametrize("stop", ["reserve", "error", "tie"])
async def test_a_read_that_stops_drops_nothing_and_goes_on_as_the_walk(
    world: World, stop: str,
) -> None:
    _start(world, mirror=("i1", "i2", "i3", "i4"), zoho=("i1", "i2", "i4"))
    await _run(world, at=W1)  # i3: strike one
    world.page_size = 1
    kw: dict[str, Any] = {}
    if stop == "reserve":
        # The count of the start and one page.
        kw["budget"] = engine.MODULES_RESERVE + 2
    else:
        world.fail[("Invoices", 2)] = 1
        world.fail_code = engine.TIE_TOO_WIDE_CODE if stop == "tie" else ""
    await _run(world, at=W2, **kw)
    assert not _gone(world, "i3"), "a read that stopped deleted a row"
    assert world.deletes == []
    paused = _state(world)
    assert paused["seen_prev"] == W1.isoformat(), "the strikes stay as they were"
    assert paused["seen_start"] == W2.isoformat() and paused["seen_count"] == 1
    assert world.rows[("Invoices", "i1")].seen == W2

    # The next run goes on at page 2 as the same walk, and ends it.
    await _run(world, at=W2 + timedelta(hours=2))
    assert _gone(world, "i3")
    assert world.rows[("Invoices", "i1")].seen == W2, "page 1 kept the stamp of its walk"
    assert world.rows[("Invoices", "i4")].seen == W2
    assert _seen_prev(world) == W2.isoformat()


async def test_a_record_with_no_modified_time_stops_the_delete(world: World) -> None:
    """A read by offset can skip a row when Zoho changes under it."""
    _start(world)
    await _run(world, at=W1)
    world.zoho["Invoices"][0].pop("Modified_Time")
    await _run(world, at=W2)
    assert [m["ids"] for m in world.marks][-1] == ["i1", "i2"], "the walk read the module"
    assert not _gone(world, "i3")
    assert world.deletes == []
    assert _seen_prev(world) == W1.isoformat()


async def test_a_read_of_changes_marks_nothing_and_drops_nothing(world: World) -> None:
    _start(world)
    await _run(world, at=W1)
    marks = len(world.marks)
    world.zoho["Invoices"].append({"id": "i5", "Modified_Time": _stamp(50)})
    await _run(world, at=W1 + timedelta(days=1))
    assert world.reads[-1][1].since is not None, "a read of changes"
    assert len(world.marks) == marks
    assert world.rows[("Invoices", "i5")].seen is None
    assert not _gone(world, "i3")
    assert _seen_prev(world) == W1.isoformat(), "a read of changes keeps the strikes"
    # The next weekly read deletes i3, and stamps i5.
    await _run(world, at=W2)
    assert _gone(world, "i3")
    assert world.rows[("Invoices", "i5")].seen == W2


async def test_a_module_in_its_first_import_is_not_walked(world: World) -> None:
    _start(world, first_import=True)
    await _run(world, at=W1)
    assert world.marks == [] and world.deletes == []
    assert not _gone(world, "i3")
    state = _state(world)
    assert "seen_prev" not in state and "seen_start" not in state
    # After the import, two weekly reads delete it.
    await _run(world, at=W2)
    assert not _gone(world, "i3")
    await _run(world, at=W3)
    assert _gone(world, "i3")


async def test_a_weekly_read_from_before_the_walk_is_no_walk(world: World) -> None:
    """It stamped none of its pages, so a row that it read looks missed."""
    _start(world, mirror=("i1", "i2", "i3"), zoho=("i1", "i2"))
    await _run(world, at=W1)
    module = engine.changed_module(INVOICES)
    done = world.saved[module]
    world.saved[module] = CursorRow(
        module, done.last_pulled_at,
        {**(done.state or {}), "in_progress": True, "reread": True, "full_read": True,
         "since": None, "page": 2, "page_token": None, "seen_ids": []},
        done.initial_done_at, W2 - timedelta(days=8),
    )
    world.page_size = 1
    marks = len(world.marks)
    await _run(world, at=W2)
    assert len(world.marks) == marks and world.deletes == []
    assert not _gone(world, "i3")
    assert _seen_prev(world) == W1.isoformat()
    world.page_size = 50
    await _run(world, at=W3)
    assert _gone(world, "i3")


# ── The guards ───────────────────────────────────────────────────────────────


def _hundred(world: World, missing: int) -> None:
    mirror = tuple(f"zid-{n:04d}" for n in range(100))
    _start(world, mirror=mirror, zoho=mirror[missing:])


@pytest.mark.parametrize("missing", [26, 30])
async def test_a_mass_drop_is_refused_and_keeps_every_row(world: World, missing: int) -> None:
    """More than 20 % and more than 25 rows: the guard of the core walk
    (``REFUSE_FRACTION`` of more than ``REFUSE_MIN_ROWS``) refuses it."""
    assert (engine.REFUSE_FRACTION, engine.REFUSE_MIN_ROWS) == (0.2, 10)
    _hundred(world, missing)
    await _run(world, at=W1)
    refused = await _run(world, at=W2)
    assert len([k for k in world.rows if k[0] == "Invoices"]) == 100
    assert world.deletes == []
    assert refused.counts[INVOICES][engine.DELETE_KEPT_FLAG] == 1
    assert engine.WALK_SHORT_FLAG not in refused.counts[INVOICES]
    assert _seen_prev(world) == W1.isoformat(), "the strikes stay for a person to look"
    line = next(x for x in world.logs if x.startswith("crm.sync.reconcile_refused"))
    assert line == (
        f"crm.sync.reconcile_refused entity={INVOICES} reason=large_delete "
        f"walked={100 - missing} known={100 - missing} local=100 stale={missing}"
    )


async def test_a_small_drop_of_a_large_module_goes(world: World) -> None:
    """The positive control of the guard: 5 of 100 rows go."""
    _hundred(world, 5)
    await _run(world, at=W1)
    done = await _run(world, at=W2)
    assert len([k for k in world.rows if k[0] == "Invoices"]) == 95
    assert done.counts[INVOICES]["deleted"] == 5


async def test_an_empty_read_drops_nothing(world: World) -> None:
    _start(world, mirror=("i1", "i2", "i3", "i4", "i5"), zoho=())
    for at in (W1, W2):
        empty = await _run(world, at=at)
        assert empty.counts[INVOICES][engine.DELETE_KEPT_FLAG] == 1
    assert len(world.rows) == 5 and world.deletes == []
    assert "seen_prev" not in _state(world), "an empty read is no complete walk"
    # Zoho answers again with four of the five: two walks delete the fifth.
    world.zoho["Invoices"] = [
        {"id": e, "Modified_Time": _stamp(n)} for n, e in enumerate(("i1", "i2", "i3", "i4"))
    ]
    await _run(world, at=W3)
    assert not _gone(world, "i5")
    await _run(world, at=W4)
    assert _gone(world, "i5")


async def test_a_read_shorter_than_the_count_or_with_no_count_drops_nothing(
    world: World,
) -> None:
    _start(world)
    await _run(world, at=W1)
    short = await _run(world, at=W2, count=3)  # Zoho counts 3, the read listed 2
    assert not _gone(world, "i3")
    assert short.counts[INVOICES][engine.DELETE_KEPT_FLAG] == 1
    unknown = await _run(world, at=W3, count=None)
    assert not _gone(world, "i3")
    assert unknown.counts[INVOICES][engine.DELETE_KEPT_FLAG] == 1
    assert _seen_prev(world) == W1.isoformat()
    await _run(world, at=W4)
    assert _gone(world, "i3")


# ── The count of the walk (task 3870, round 3: count at walk start) ─────────
#
# Each walk reads its own Zoho count at its start, as the core walk does
# (``engine._safe_count``), and keeps it in its cursor with ``seen_start``.
# Two earlier rounds took the stored count of ``_module_estimate`` and failed
# review: a failed call let a walk delete, and a walk of over 25 hours, or a
# module after a module that walked long, could never delete.


def _refused_for(world: World, reason: str) -> list[str]:
    return [x for x in world.logs
            if x.startswith("crm.sync.reconcile_refused") and f"reason={reason} " in x]


def _counted(world: World, entity: str = INVOICES) -> list[datetime]:
    """The start of each run in which *entity* was counted."""
    return [at for e, at in world.count_log if e == entity]


async def test_the_walk_counts_at_its_start_and_keeps_that_count_while_it_pauses(
    world: World,
) -> None:
    """The walk starts at ``W2``, counts, reads one page and pauses at the
    reserve. It ends 30 hours later, with no count of its own on the way, and
    deletes by the count of its start."""
    _start(world)
    await _run(world, at=W1)  # i3: strike one
    assert _counted(world) == [W1], "the first walk counted at its start"
    world.page_size = 1
    # The count and one page: the run then holds the reserve and pauses.
    await _run(world, at=W2, budget=engine.MODULES_RESERVE + 2)
    paused = _state(world)
    assert paused["seen_start"] == W2.isoformat() and paused["seen_count"] == 1
    assert paused["seen_known"] == 2, "the cursor keeps the count of the start"
    assert _counted(world) == [W1, W2]
    assert not _gone(world, "i3")

    # Each count call fails from now on. A walk that goes on never counts.
    world.count_fails = True
    done = await _run(world, at=W2 + timedelta(hours=30))
    assert _counted(world) == [W1, W2], "a walk that goes on counted again"
    assert _gone(world, "i3"), "a walk over 25 hours did not delete"
    assert done.counts[INVOICES]["deleted"] == 1
    assert _seen_prev(world) == W2.isoformat()
    assert "seen_known" not in _state(world), "a walk that ended keeps no count"


@pytest.mark.parametrize("answer", ["error", "none"])
async def test_a_failed_count_at_the_walk_start_never_lets_it_delete(
    world: World, answer: str,
) -> None:
    """The count at the start fails. A good stored count for Sync health, and
    a good count call later in the walk, do not save it: it refuses."""
    _start(world)
    await _run(world, at=W1)  # i3: strike one
    module = engine.changed_module(INVOICES)
    world.saved[engine.MODULE_COUNTS_ROW] = CursorRow(
        engine.MODULE_COUNTS_ROW, None,
        {"counts": {INVOICES: 2}, "at": {INVOICES: W2.isoformat()}}, LONG_AGO, None,
    )
    world.page_size = 1
    world.count_fails = answer == "error"
    await _run(world, at=W2, count=None if answer == "none" else "zoho",
               budget=engine.MODULES_RESERVE + 2)
    assert _state(world)["seen_known"] is None, "the cursor keeps the unknown count"
    world.count_fails = False
    world.now = W2 + timedelta(hours=1)
    refused_ctx = _ctx(
        {module: world.saved[module],
         engine.MODULE_COUNTS_ROW: world.saved[engine.MODULE_COUNTS_ROW]},
        started=world.now,
    )
    await engine._changed_pass(refused_ctx, INVOICES)
    assert _counted(world) == [W1, W2], "the walk went on and counted again"
    assert not _gone(world, "i3"), "a walk deleted with no count of its start"
    assert world.deletes == []
    assert refused_ctx.counts[INVOICES][engine.DELETE_KEPT_FLAG] == 1
    assert _refused_for(world, "count_unknown"), "the refusal says why"
    assert _seen_prev(world) == W1.isoformat(), "the strikes stay as they were"

    # The positive control: the next walk counts at its start and deletes.
    await _run(world, at=W3)
    assert _counted(world) == [W1, W2, W3]
    assert _gone(world, "i3")


async def _step(
    world: World, *, at: datetime, entities: tuple[str, ...], budget: int | None = None,
) -> engine._Ctx:
    """One run of the module step in the order of ``engine._module_records``:
    while the run holds more than the reserve, each module reads its changed
    pass and then its count for Sync health. The deleted lists are left out."""
    world.now = at
    ctx = _ctx(dict(world.saved), started=at, budget=budget)
    for entity in entities:
        if engine._budget_low(ctx, engine.MODULES_RESERVE):
            break
        await engine._changed_pass(ctx, entity)
        await engine._module_estimate(ctx, entity)
    return ctx


async def test_a_module_after_a_long_walking_module_still_deletes(world: World) -> None:
    """The probe of the round-2 review. Invoices walks over several runs and
    pauses at the reserve each time, so Quotes is reached only after that.
    Quotes counts when its own walk starts, and deletes."""
    invoices = tuple(f"i{n}" for n in range(1, 9))
    _start(world, INVOICES, mirror=invoices, zoho=invoices[:-1])
    _start(world, QUOTES, mirror=("q1", "q2", "q9"), zoho=("q1", "q2"))
    both = (INVOICES, QUOTES)
    await _step(world, at=W1, entities=both)  # i8 and q9: strike one
    assert not _gone(world, "i8") and not _gone(world, "q9", QUOTES)

    world.page_size = 1
    starts: list[datetime] = []
    paused_runs = 0
    for run in range(8):
        at = W2 + timedelta(hours=10 * run)
        reads = len(world.reads)
        await _step(world, at=at, entities=both, budget=engine.MODULES_RESERVE + 4)
        if _state(world).get("seen_start"):
            paused_runs += 1
            assert QUOTES not in {e for e, _c in world.reads[reads:]}, (
                "the step read Quotes while Invoices paused at the reserve"
            )
        start = _state(world, QUOTES).get("seen_start")
        if start and not starts:
            starts.append(datetime.fromisoformat(start))
    assert paused_runs >= 1, "Invoices walked in one run, so the probe proves nothing"
    assert _gone(world, "i8"), "the long walk did not delete"
    assert starts, "the walk of Quotes never started"
    assert starts[0] - W2 >= timedelta(hours=20), "Quotes started before the long walk ended"
    assert starts[0] in _counted(world, QUOTES), "Quotes did not count at its walk start"
    assert _gone(world, "q9", QUOTES), "a module after a long walk could not delete"


@pytest.mark.parametrize("low", ["budget", "floor"])
async def test_a_walk_with_one_credit_above_the_reserve_does_not_start(
    world: World, low: str,
) -> None:
    """The count is 1 credit, and a walk needs its first page after it. With
    1 credit above the reserve the walk neither counts nor reads, and the
    cursor stays as it was. The next run starts the walk and counts."""
    _start(world)
    await _run(world, at=W1)  # i3: strike one
    before = _state(world)
    reads = len(world.reads)
    kw: dict[str, Any] = (
        {"budget": engine.MODULES_RESERVE + 1} if low == "budget"
        else {"credits_left": engine.CREDITS_FLOOR + engine.MODULES_RESERVE + 1}
    )
    await _run(world, at=W2, **kw)
    assert _counted(world) == [W1], "a count that no page could follow"
    assert len(world.reads) == reads, "the walk read a page at the reserve"
    assert _state(world) == before
    await _run(world, at=W2 + timedelta(hours=1))
    assert _counted(world) == [W1, W2 + timedelta(hours=1)]
    assert _gone(world, "i3")


async def test_a_walk_that_starts_again_takes_a_new_start_and_a_new_count(
    world: World,
) -> None:
    """The flag goes off while a walk pauses, and the read stops. When the
    flag is on again, a new walk starts and counts."""
    _start(world)
    await _run(world, at=W1)  # i3: strike one
    world.page_size = 1
    await _run(world, at=W2, budget=engine.MODULES_RESERVE + 2)
    assert _state(world)["seen_start"] == W2.isoformat()
    world.flag_on = False
    await _run(world, at=W2 + timedelta(hours=1))
    assert "seen_start" not in _state(world), "the stopped walk is over"
    world.flag_on = True
    again = W2 + timedelta(hours=3)
    world.page_size = 50
    await _run(world, at=again)
    assert _counted(world) == [W1, W2, again], "the new walk did not count"
    assert world.rows[("Invoices", "i1")].seen == again, "the new walk took a new start"
    assert _gone(world, "i3")


async def test_a_walk_that_a_hold_skips_goes_on_with_the_count_of_its_start(
    world: World,
) -> None:
    """A normal run skips a held key (CRM-Q16) and leaves its cursor as it
    is. When the hold ends, the same walk goes on, as after a pause at the
    reserve, with no count of its own."""
    _start(world)
    await _run(world, at=W1)  # i3: strike one
    world.page_size = 1
    await _run(world, at=W2, budget=engine.MODULES_RESERVE + 2)
    paused = _state(world)
    held = {INVOICES: {"held": True, "by": "admin", "count": 9000, "at": NOW.isoformat()}}
    await _run(world, at=W2 + timedelta(days=2), holds=held)
    assert _state(world) == paused, "a skipped run moved the cursor"
    await _run(world, at=W2 + timedelta(days=3))
    assert _counted(world) == [W1, W2]
    assert world.rows[("Invoices", "i2")].seen == W2, "the walk kept its start"
    assert _gone(world, "i3")


async def test_a_walk_in_progress_with_no_count_key_refuses(world: World) -> None:
    """A cursor of a walk in progress that holds ``seen_start`` but no
    ``seen_known``. It fails closed, and the next walk counts and deletes."""
    _start(world)
    await _run(world, at=W1)  # i3: strike one
    world.page_size = 1
    await _run(world, at=W2, budget=engine.MODULES_RESERVE + 2)
    module = engine.changed_module(INVOICES)
    paused = world.saved[module]
    state = dict(paused.state or {})
    state.pop("seen_known")
    world.saved[module] = CursorRow(
        module, paused.last_pulled_at, state, paused.initial_done_at,
        paused.last_reconciled_at,
    )
    refused = await _run(world, at=W2 + timedelta(hours=1))
    assert _counted(world) == [W1, W2], "a walk that goes on counted again"
    assert not _gone(world, "i3"), "a walk with no count key deleted"
    assert refused.counts[INVOICES][engine.DELETE_KEPT_FLAG] == 1
    assert _refused_for(world, "count_unknown")
    assert _seen_prev(world) == W1.isoformat()
    await _run(world, at=W3)
    assert _gone(world, "i3")


async def test_the_flag_off_makes_no_count_call_and_writes_no_walk_key(
    world: World,
) -> None:
    """Off the flag the read is the read of main: no count of the walk, no
    stamp and no key. The positive control turns the flag on."""
    world.flag_on = False
    _start(world)
    for at in (W1, W2):
        await _run(world, at=at)
    assert world.count_calls == 0, "the flag off made a Zoho call of the walk"
    assert world.marks == [] and world.deletes == []
    assert not [k for k in _state(world) if k.startswith("seen_")]
    world.flag_on = True
    await _run(world, at=W3)
    assert _counted(world) == [W3]


# ── The gates ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("gate", ["flag_off", "held"])
async def test_the_flag_off_and_a_held_key_walk_nothing(world: World, gate: str) -> None:
    _start(world)
    await _run(world, at=W1)
    marks = len(world.marks)
    kw: dict[str, Any] = {}
    if gate == "flag_off":
        world.flag_on = False
    else:
        kw["holds"] = {INVOICES: {"held": True, "by": "admin", "count": 9000,
                                  "at": NOW.isoformat()}}
    await _run(world, at=W2, **kw)
    assert len(world.marks) == marks and world.deletes == []
    assert _counted(world) == [W1], "a gate that is shut made a count call"
    assert not _gone(world, "i3")
    assert _seen_prev(world) == W1.isoformat()
    world.flag_on = True
    await _run(world, at=W2 + timedelta(hours=1))
    assert _gone(world, "i3")


async def test_two_walks_closer_than_a_day_are_one_strike(world: World) -> None:
    """A read for the label list can follow a weekly read by minutes."""
    _start(world)
    await _run(world, at=W1)
    await _run(world, at=W1 + timedelta(minutes=20), label=True)
    assert world.reads[-1][1].since is None, "the label read is a full read"
    assert _counted(world) == [W1], "a walk that cannot be a strike counted"
    assert not _gone(world, "i3")
    assert _seen_prev(world) == W1.isoformat()
    await _run(world, at=W2)
    assert _gone(world, "i3")


# ── Task 4254: the gap from the end of a walk, and the check at Zoho ─────────


async def _paced_first_walk(world: World) -> datetime:
    """A first walk that the reserve paces from ``W1`` to 3 days later. It
    passes, and it strikes i3. Returns the start of its last run."""
    _start(world)
    world.page_size = 1
    await _run(world, at=W1, budget=engine.MODULES_RESERVE + 2)
    assert _state(world)["seen_start"] == W1.isoformat()
    end = W1 + timedelta(days=3)
    await _run(world, at=end)
    assert _seen_prev(world) == W1.isoformat()
    return end


async def test_a_read_minutes_after_the_end_of_a_long_walk_is_no_strike(
    world: World,
) -> None:
    """Task 4254 item 2. The walk took 3 days, so its start is long ago. A label
    read minutes after its END is still one look at the module."""
    end = await _paced_first_walk(world)
    assert _state(world)["seen_prev_end"] == (end + timedelta(minutes=5)).isoformat()
    await _run(world, at=end + timedelta(minutes=20), label=True)
    assert world.reads[-1][1].page > 1 or world.reads[-1][1].since is None
    assert not _gone(world, "i3"), "a read minutes after the walk was strike two"
    assert _seen_prev(world) == W1.isoformat()
    # The control: one gap after the end, the same read is strike two.
    await _run(world, at=end + engine.MODULE_WALK_GAP + timedelta(minutes=5), label=True)
    assert _gone(world, "i3")


async def test_a_cursor_with_no_end_of_its_walk_uses_the_last_full_read(
    world: World,
) -> None:
    """Task 4254: a state that the code of before wrote holds no end."""
    end = await _paced_first_walk(world)
    row = world.saved[engine.changed_module(INVOICES)]
    row.state.pop("seen_prev_end")
    assert row.last_reconciled_at == end + timedelta(minutes=5)
    # A read of changes keeps the strikes, and pins the end that it found.
    await _run(world, at=end + timedelta(hours=2))
    assert _state(world)["seen_prev_end"] == (end + timedelta(minutes=5)).isoformat()
    world.saved[engine.changed_module(INVOICES)].state.pop("seen_prev_end")
    await _run(world, at=end + timedelta(hours=3), label=True)
    assert not _gone(world, "i3"), "a state with no end gave a strike"
    await _run(world, at=end + timedelta(days=2), label=True)
    assert _gone(world, "i3")


async def test_a_record_in_an_approval_process_is_never_deleted(world: World) -> None:
    """Task 4254 item 1. Zoho hides it from the list and from the count."""
    _start(world, zoho=("i1", "i2", "i3"), mirror=("i1", "i2", "i3", "i4"))
    world.unapproved = {"i3"}
    for at in (W1, W2, W3):
        await _run(world, at=at)
    assert not _gone(world, "i3"), "a record that Zoho still holds was deleted"
    assert _gone(world, "i4"), "the control: a record that is gone still goes"
    assert world.ids_reads[0] == (INVOICES, ("i3", "i4"), True)
    assert len(world.ids_reads) == 2, "one call for each walk with a stale row"
    # Then Zoho really deletes it.
    world.zoho["Invoices"] = [r for r in world.zoho["Invoices"] if r["id"] != "i3"]
    await _run(world, at=W4)
    assert _gone(world, "i3")


async def test_an_unapproved_record_that_the_mirror_lacks_is_not_imported(
    world: World,
) -> None:
    _start(world, zoho=("i1", "i2", "new"))
    world.unapproved = {"new"}
    await _run(world, at=W1)
    await _run(world, at=W2)
    assert ("Invoices", "new") not in world.rows
    assert _gone(world, "i3")


@pytest.mark.parametrize("error", [
    SourceError("Zoho answered HTTP 400 on /crm/v2/Invoices (INVALID_DATA)"),
    BudgetExhausted("spent", used=1, budget=1),
])
async def test_a_refused_check_deletes_nothing_and_keeps_the_strikes(
    world: World, error: Exception,
) -> None:
    """Zoho rejects the parameter, or the budget ends: the last page still
    lands, the walk refuses, and the next walk decides."""
    _start(world)
    await _run(world, at=W1)
    world.ids_error = error
    refused = await _run(world, at=W2)
    assert len(world.ids_reads) == 1
    assert world.deletes == [] and not _gone(world, "i3")
    assert refused.counts[INVOICES][engine.DELETE_KEPT_FLAG] == 1
    assert _seen_prev(world) == W1.isoformat()
    assert _state(world)["in_progress"] is False, "the read itself ended"
    world.ids_error = None
    await _run(world, at=W3)
    assert _gone(world, "i3")


async def test_the_check_asks_in_calls_of_the_cap_and_never_into_the_reserve(
    world: World,
) -> None:
    ids = tuple(f"i{n:04d}" for n in range(1000))
    _start(world, mirror=ids, zoho=ids[:850])
    world.page_size = 1000
    await _run(world, at=W1)
    # The count, the page, and 1 credit for a check of 2 calls.
    await _run(world, at=W2, budget=engine.MODULES_RESERVE + 3)
    assert world.ids_reads == [] and world.deletes == []
    # The walk waits, at most SEEN_MAX_PAUSES times (task 6467).
    for run in range(1, engine.SEEN_MAX_PAUSES + 1):
        assert _state(world)["seen_pauses"] == run
        assert world.saved[engine.changed_module(INVOICES)].last_reconciled_at < W2
        await _run(world, at=W2 + timedelta(hours=run), budget=engine.MODULES_RESERVE + 3)
    # Then it refuses and ends. The end time of the read is the proof.
    assert world.ids_reads == [] and world.deletes == []
    assert "seen_pauses" not in _state(world)
    assert world.saved[engine.changed_module(INVOICES)].last_reconciled_at > W2
    await _run(world, at=W3, budget=engine.MODULES_RESERVE + 4)
    assert [len(i) for _e, i, _a in world.ids_reads] == [100, 50]
    assert len(world.rows) == 850


# ── Task 6467: the 20 % counts what Zoho confirms gone, and the pauses ───────


def _large(world: World, total: int, held: int, gone: int) -> tuple[str, ...]:
    """A module of *total* rows. The first *held* are in an approval process,
    and the next *gone* are deleted in Zoho. One page lists the rest."""
    ids = tuple(f"i{n:05d}" for n in range(total))
    _start(world, mirror=ids, zoho=ids[:held] + ids[held + gone:])
    world.unapproved = set(ids[:held])
    world.page_size = total
    return ids


async def test_records_that_zoho_holds_do_not_count_toward_the_guard(world: World) -> None:
    """3 of 12 are in an approval process and 1 is deleted: 4 of 12 stale. The
    code of before refused each walk, so the deleted record stayed."""
    ids = _large(world, 12, held=3, gone=1)
    await _run(world, at=W1)
    done = await _run(world, at=W2)
    assert {e for _m, e in world.rows} == set(ids) - {ids[3]}
    assert done.counts[INVOICES]["deleted"] == 1
    assert engine.DELETE_KEPT_FLAG not in done.counts[INVOICES]
    assert _seen_prev(world) == W2.isoformat()
    # The four, and one record that the walk just listed.
    assert world.ids_reads == [(INVOICES, (*ids[:4], ids[4]), True)]


@pytest.mark.parametrize(("held", "gone"), [(0, 21), (30, 21), (5, 60)])
async def test_more_than_a_fifth_really_gone_is_still_refused(
    world: World, held: int, gone: int,
) -> None:
    _large(world, 100, held=held, gone=gone)
    await _run(world, at=W1)
    refused = await _run(world, at=W2)
    assert len(world.rows) == 100 and world.deletes == []
    assert refused.counts[INVOICES][engine.DELETE_KEPT_FLAG] == 1
    assert _seen_prev(world) == W1.isoformat()
    assert _refused_for(world, "large_delete")


@pytest.mark.parametrize("answer", ["all_empty", "second_empty", "cut", "error"])
async def test_a_wrong_answer_to_a_large_check_deletes_nothing(
    world: World, answer: str,
) -> None:
    """150 of 500 rows are stale, and Zoho holds each one. The last 51 are
    under 20 %, so the count alone would let a wrong empty answer delete them."""
    ids = _large(world, 500, held=150, gone=0)
    await _run(world, at=W1)
    if answer == "error":
        world.ids_error = SourceError("HTTP 500")
    elif answer == "cut":
        # The second answer lacks its last ids, and the control is the last.
        world.ids_missing = {*ids[99:151]}
    else:
        world.ids_empty_from = 1 if answer == "all_empty" else 2
    refused = await _run(world, at=W2)
    assert len(world.rows) == 500 and world.deletes == []
    assert refused.counts[INVOICES][engine.DELETE_KEPT_FLAG] == 1
    assert _seen_prev(world) == W1.isoformat()
    # The control: a right answer passes the walk and deletes nothing.
    world.ids_error, world.ids_empty_from, world.ids_missing = None, None, set()
    passed = await _run(world, at=W3)
    assert len(world.rows) == 500 and _seen_prev(world) == W3.isoformat()
    assert engine.DELETE_KEPT_FLAG not in passed.counts[INVOICES]


async def test_the_large_check_has_a_cap_of_calls(world: World) -> None:
    """99 stale ids and the control in each call, 10 calls at most."""
    cap = engine.WALK_CHECK_MAX_CALLS * (engine.IDS_PER_CALL - 1)
    assert cap == 990
    _large(world, 4000, held=cap, gone=1)
    await _run(world, at=W1)
    await _run(world, at=W2)
    assert world.ids_reads == [], "a set above the cap spent credits"
    assert world.deletes == [] and _refused_for(world, "large_delete")
    # One less: the check runs, and the deleted record goes.
    world.rows.pop(("Invoices", "i00000"))
    await _run(world, at=W3)
    assert [len(i) for _e, i, _a in world.ids_reads] == [100] * 10
    assert len(world.rows) == 3998 and world.deletes[0]["ids"] == [f"i{cap:05d}"]


async def test_the_large_check_stops_at_the_first_proof_of_a_mass_delete(
    world: World,
) -> None:
    _large(world, 1000, held=0, gone=900)
    await _run(world, at=W1)
    await _run(world, at=W2)
    assert len(world.ids_reads) == 3, "297 of 1000 are gone, and that is enough"
    assert len(world.rows) == 1000


async def test_the_delete_itself_refuses_more_than_a_fifth_gone(world: World) -> None:
    """The second lock: ``_drop_stale`` counts the gone rows again, in the
    transaction of the delete, and does not trust the check before it."""
    ids = _large(world, 100, held=0, gone=21)
    await _run(world, at=W1)
    ctx = _ctx({}, started=W2)

    async def drop(gone: frozenset[str]) -> bool:
        return await engine._drop_stale(
            ctx, _Db(world), INVOICES, engine.MODULE_TABLE, W1, 79, 79, set(), gone)

    assert await drop(frozenset(ids[:21])) is False
    assert world.deletes == [] and _refused_for(world, "large_delete")
    assert await drop(frozenset(ids[:20])) is True, "the control: a fifth may go"
    assert world.deletes[0]["ids"] == sorted(ids[:20])


async def test_a_walk_with_no_credit_for_the_check_waits_for_the_next_run(
    world: World,
) -> None:
    """The count and the page take the last 2 credits above the reserve. The
    code of before then lost the walk for a week, and again each week."""
    _start(world)
    await _run(world, at=W1)
    await _run(world, at=W2, budget=engine.MODULES_RESERVE + 2)
    row = world.saved[engine.changed_module(INVOICES)]
    assert row.last_reconciled_at < W2 and row.state["seen_pauses"] == 1
    assert _seen_prev(world) == W1.isoformat() and not _gone(world, "i3")
    done = await _run(world, at=W2 + timedelta(hours=1), budget=engine.MODULES_RESERVE + 3)
    assert _gone(world, "i3") and done.counts[INVOICES]["deleted"] == 1
    assert "seen_pauses" not in _state(world)


async def test_a_long_walk_at_the_reserve_waits_at_its_last_page_and_then_ends(
    world: World,
) -> None:
    """The run that goes on reads the last page with its one credit above the
    reserve. It waits there SEEN_MAX_PAUSES times, then the walk refuses."""
    _start(world)
    await _run(world, at=W1)
    world.page_size = 1
    await _run(world, at=W2, budget=engine.MODULES_RESERVE + 2)
    at = W2
    for pause in range(1, engine.SEEN_MAX_PAUSES + 1):
        at += timedelta(hours=1)
        await _run(world, at=at, budget=engine.MODULES_RESERVE + 1)
        state = _state(world)
        assert (state["seen_pauses"], state["page"], state["seen_count"]) == (pause, 2, 1)
        assert state["seen_start"] == W2.isoformat(), "the walk kept its start"
    await _run(world, at=at + timedelta(hours=1), budget=engine.MODULES_RESERVE + 1)
    state = _state(world)
    assert not state["in_progress"] and "seen_pauses" not in state
    assert not _gone(world, "i3") and _refused_for(world, "unconfirmed")
    assert _seen_prev(world) == W1.isoformat()


async def test_a_weekly_read_that_fails_three_times_ends_with_no_delete(
    world: World,
) -> None:
    _start(world, mirror=("i1", "i2", "i3", "i4"), zoho=("i1", "i2", "i4"))
    await _run(world, at=W1)
    world.page_size = 1
    world.fail[("Invoices", 2)] = 99
    for hours in (0, 2, 4):
        await _run(world, at=W2 + timedelta(hours=hours))
    state = _state(world)
    assert not state.get("in_progress") and not state.get("reread")
    assert world.deletes == [] and not _gone(world, "i3")
    assert "seen_prev" not in state, "an ended read starts the strikes again"
    world.fail.clear()
    world.page_size = 50
    await _run(world, at=W3)
    assert not _gone(world, "i3")
    await _run(world, at=W4)
    assert _gone(world, "i3")


async def test_the_final_sync_of_the_switch_deletes_nothing(world: World) -> None:
    """No read of Zoho follows the switch (CRM-Z10b), so a wrong delete there
    could never heal. The final sync stamps, and keeps the strikes."""
    _start(world)
    await _run(world, at=W1)  # strike one
    await _run(world, at=W2, final=True)
    assert world.reads[-1][1].since is None, "the final sync read the module in full"
    assert _counted(world) == [W1], "the final sync deletes nothing, so it counts nothing"
    assert world.rows[("Invoices", "i1")].seen == W2
    assert not _gone(world, "i3") and world.deletes == []
    assert _seen_prev(world) == W1.isoformat()
    await _run(world, at=W3)
    assert _gone(world, "i3")


async def test_a_module_marked_unavailable_starts_its_strikes_again(world: World) -> None:
    """A read of changes that fails marks the module unavailable. The mark
    drops the walk keys, as for the core walk, so the next walk only strikes."""
    _start(world)
    await _run(world, at=W1)
    world.fail[("Invoices", 1)] = 1
    await _run(world, at=W1 + timedelta(days=1))
    state = _state(world)
    assert state.get("unavailable") and "seen_prev" not in state
    await _run(world, at=W2)
    assert not _gone(world, "i3"), "the first walk after the mark deleted a row"
    await _run(world, at=W3)
    assert _gone(world, "i3")


# ── Tenancy, scope and logs ──────────────────────────────────────────────────


async def test_each_statement_names_the_org_and_the_module(world: World) -> None:
    _start(world)
    _start(world, QUOTES, mirror=("q1", "q9"), zoho=("q1",))
    for at in (W1, W2):
        await _run(world, at=at)
    walk_sql = [(s, p) for s, p in world.sql if "crm_module_records" in s]
    assert walk_sql, "the walk read the mirror"
    for sql, params in walk_sql:
        assert "organization_id = CAST(:org AS uuid)" in sql
        assert "module = :module" in sql and "ext_source = :src" in sql
        assert (params["org"], params["module"], params["src"]) == (ORG, "Invoices", "zoho")
    assert {(m["org"], m["module"]) for m in world.marks} == {(ORG, "Invoices")}
    assert [(d["org"], d["module"]) for d in world.deletes] == [(ORG, "Invoices")]
    # Quotes was not read, and its row that Zoho lacks is untouched.
    assert ("Quotes", "q9") in world.rows
    assert world.rows[("Quotes", "q9")].seen is None


async def test_no_log_line_holds_a_record_id(world: World) -> None:
    _hundred(world, 5)
    await _run(world, at=W1)
    await _run(world, at=W2)
    _hundred(world, 30)
    for at in (W3, W4):
        await _run(world, at=at)
    assert any(x.startswith("crm.sync.module_walk_done") for x in world.logs)
    assert any(x.startswith("crm.sync.reconcile_refused") for x in world.logs)
    assert not any("zid-" in x for x in world.logs), world.logs
    done = [x for x in world.logs if x.startswith("crm.sync.module_walk_done")]
    assert f"crm.sync.module_walk_done entity={INVOICES} walked=95 known=95 dropped=5" in done


# ── The doors and the migration (static) ─────────────────────────────────────


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, statement: Any, params: dict[str, Any]) -> _Result:
        self.calls.append((str(statement), dict(params)))
        return _Result()


async def test_the_seen_door_names_the_org_and_writes_only_the_stamp() -> None:
    from gateway.routes.crm import core

    db = _Recorder()
    await core.mark_module_records_seen_from_source(
        db, "zoho", "Invoices", ["b", "a", "a"], W1, org=ORG,
    )
    ((sql, params),) = db.calls
    assert sql == core.MARK_MODULE_SEEN_SQL
    assert sql.startswith("UPDATE crm_module_records SET ext_seen_at = :seen WHERE")
    assert "organization_id = CAST(:org AS uuid)" in sql
    assert "updated_at" not in sql and "fields" not in sql
    assert "(ext_seen_at IS NULL OR ext_seen_at < :seen)" in sql
    assert params == {"seen": W1, "org": ORG, "ext_source": "zoho",
                      "module": "Invoices", "ext_ids": ["a", "b"]}
    with pytest.raises(ValueError):
        await core.mark_module_records_seen_from_source(db, "zoho", "Invoices", ["a"], W1, org="")
    with pytest.raises(ValueError):
        await core.mark_module_records_seen_from_source(
            db, "zoho", "Bad Name;", ["a"], W1, org=ORG)


async def test_the_delete_door_names_the_org_only_for_the_walk() -> None:
    from gateway.routes.crm import core

    db = _Recorder()
    await core.delete_module_records_from_source(db, "zoho", "Invoices", ["a"], org=ORG)
    await core.delete_module_records_from_source(db, "zoho", "Invoices", ["a"])
    (walk_sql, walk_params), (list_sql, list_params) = db.calls
    assert walk_sql.endswith("AND organization_id = CAST(:org AS uuid)")
    assert walk_params["org"] == ORG
    assert "organization_id" not in list_sql and "org" not in list_params, (
        "the deleted list keeps its statement as before"
    )


def _migration() -> Path:
    found = [
        f for f in sorted(_MIGRATIONS.glob("*.sql"))
        if f.name != "schema.generated.sql" and re.search(
            r"ALTER TABLE crm_module_records ADD COLUMN IF NOT EXISTS ext_seen_at",
            f.read_text(encoding="utf-8"),
        )
    ]
    assert len(found) == 1, [f.name for f in found]
    return found[0]


def test_the_migration_adds_one_nullable_column_and_nothing_else() -> None:
    text = _migration().read_text(encoding="utf-8")
    bare = "\n".join(re.sub(r"--.*$", "", line) for line in text.splitlines())
    assert re.search(r"SET lock_timeout = '\d+s';", bare)
    assert re.search(
        r"ALTER TABLE crm_module_records ADD COLUMN IF NOT EXISTS ext_seen_at "
        r"TIMESTAMPTZ NULL;", bare)
    for word in ("DEFAULT", "NOT NULL", "UPDATE ", "DELETE ", "DROP ", "RENAME",
                 "ROW LEVEL SECURITY", "POLICY", "CREATE TABLE", "INSERT "):
        assert word not in bare.upper(), word
    statements = [s.strip() for s in bare.split(";") if s.strip()]
    assert len(statements) == 3, statements  # the timeout, the column, the comment
