"""R8 for task 5595: the mail history run holds one connection at most, and
it never takes one that a request needs.

On 2026-12-07 production logged ``EMAXCONNSESSION`` (the session pooler
allows 15 clients) while the first history run read 55,843 mails. The run
went through the background gate, but two runs could hold two connections,
it took a connection when the pool was busy, and each share started the
new-mail pipeline for old mail. These tests run the real scheduler against
the phase-4-promoted catalog of ``test_h3_rls_promotion_rehearsal``, as the
role ``acb_app_h3rls`` (NOSUPERUSER, NOBYPASSRLS). They count connections
with the pool events of the real engine and with ``pg_stat_activity``.

R7, the mutation that turns each test red:

1. Two history runs at once hold two connections. Mutation: drop the
   ``_enter_history_lane`` check of ``_import_in_batches`` ->
   ``test_two_history_runs_hold_one_connection_and_a_request_gets_one``.
2. A history share takes a connection while the pool is busy. Mutation:
   make ``acb_common.db.pool_pressure`` return None, or drop a
   ``_history_may_open`` call of ``_run_import`` or ``on_estimate`` ->
   ``test_a_history_share_takes_no_connection_while_the_pool_is_busy``.
   No test guards the same call in ``_end_history`` (advisory).
3. A history share starts the new-mail pipeline. Mutation: count
   ``imported`` in ``changed_count`` for a history run -> the same test.

Measured 2026-12-08 on the scratch database: each test FAILS against the
scheduler and ``acb_common.db`` of ``main`` at ``28362a147c`` ("pg_stat_activity
shows 2 history batches open", "the history share took 5 connections before
its first batch while the pool was busy"), and passes with the fix.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_history_pool_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import contextvars
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_common import db as shared
from acb_common import db_busy
from acb_common.db import clear_tenant, release_tenant
from email_ingestion import storage
from sqlalchemy import event, text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_history_extend_r8 import (  # noqa: F401
    _ago,
    _box,
    _drop,
    _env,
    _Mailbox,
    _row,
)
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _Store
from tests.unit.test_gmail_send_and_drafts import _dsn
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

#: The functions whose ``tenant_session`` is a session of the history share.
_SHARE = frozenset({"_run_import", "on_estimate", "_end_history"})

#: The statement of a history batch, as ``pg_stat_activity`` shows it.
_BATCH_SQL = "UPDATE email_accounts SET import_reached_at%"


def _history(m: Any, mails: int = 40) -> dict[str, datetime]:
    """Put mailbox *m* in the phase ``history``, and give its mail."""
    with m.admin.begin() as c:
        c.execute(text(
            "UPDATE email_accounts SET provider = 'imap', import_phase = 'history', "
            "import_since = :since, import_reached_at = :reached, "
            "history_before = :reached, history_set_at = now(), import_count = 0 "
            "WHERE id = CAST(:a AS uuid)"),
            {"a": m.aid, "since": _ago(170), "reached": _ago(30)})
    return {f"{m.aid[:8]}-{i}": _ago(31 + i) for i in range(mails)}


class _Watch:
    """Counts the connections of the history share with the pool events.

    ``sched.tenant_session`` is wrapped. A call from a function in
    ``_SHARE`` marks its task while the session is open. The ``checkout``
    event of the real engine then counts the connection for that task."""

    def __init__(self) -> None:
        self.tasks: set[Any] = set()
        self.held: set[int] = set()
        self.peak = 0
        self.busy = False
        self.taken_while_busy = 0

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        real = sched.tenant_session
        watch = self

        @asynccontextmanager
        async def _cm(org: Any, share: bool):
            task = asyncio.current_task()
            if share:
                watch.tasks.add(task)
            try:
                async with real(org) as db:
                    yield db
            finally:
                watch.tasks.discard(task)

        def watched(org: Any = None):
            return _cm(org, sys._getframe(1).f_code.co_name in _SHARE)

        monkeypatch.setattr(sched, "tenant_session", watched)
        eng = shared.get_engine().sync_engine

        def _out(_dbapi: Any, rec: Any, _proxy: Any) -> None:
            if asyncio.current_task() in watch.tasks:
                watch.held.add(id(rec))
                watch.peak = max(watch.peak, len(watch.held))
                if watch.busy:
                    watch.taken_while_busy += 1

        def _in(_dbapi: Any, rec: Any) -> None:
            watch.held.discard(id(rec))

        event.listen(eng, "checkout", _out)
        event.listen(eng, "checkin", _in)


def _in_batch(m: Any) -> int:
    """The open transactions of the app role whose last statement is the
    UPDATE of a history batch, from ``pg_stat_activity``."""
    with m.admin.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM pg_stat_activity WHERE usename = :r "
            "AND datname = current_database() AND xact_start IS NOT NULL "
            "AND regexp_replace(query, '\\s+', ' ', 'g') LIKE :q"),
            {"r": m.p.app_url.username, "q": _BATCH_SQL}).scalar_one())


def _providers(monkeypatch: pytest.MonkeyPatch,
               boxes: dict[str, _Mailbox]) -> None:
    from acb_llm import key_store

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    # Two cycles run at once, each in its own task. A context variable of
    # the task names the mailbox, so each cycle builds its own provider.
    current: contextvars.ContextVar[str] = contextvars.ContextVar("box")

    def _build(_name: str, _creds: Any) -> _Mailbox:
        return boxes[current.get()]

    real_cycle = sched._sync_cycle

    async def _cycle(account_id: str, **kw: Any) -> Any:
        current.set(account_id)
        return await real_cycle(account_id, **kw)

    monkeypatch.setattr(sched, "build_provider", _build)
    monkeypatch.setattr(sched, "_sync_cycle", _cycle)


async def _cycle(m: Any) -> dict:
    token = clear_tenant()
    try:
        return await sched._sync_account(
            m.aid, organization_id=m.org, if_busy="skip", from_loop=True)
    finally:
        release_tenant(token)


async def _member_read(org: str) -> float:
    """A member read with no background mark. Returns its wait in seconds."""
    t0 = time.monotonic()
    async with shared.tenant_session(org) as db:
        await db.execute(text("SELECT 1"))
    return time.monotonic() - t0


async def _member_wait(org: str) -> float:
    """The wait of a member read, or ``inf`` when it got no session in 5 s.
    A failed read is a failed assertion, never a test that hangs."""
    try:
        return await asyncio.wait_for(_member_read(org), timeout=5)
    except Exception:  # a refused or a slow read both fail below
        return float("inf")


async def _until(cond: Any, secs: float = 20.0) -> bool:
    deadline = time.monotonic() + secs
    while time.monotonic() < deadline:
        if cond():
            return True
        await asyncio.sleep(0.02)
    return cond()


# -- 1. Two runs, one connection ---------------------------------------------


async def test_two_history_runs_hold_one_connection_and_a_request_gets_one(
        promoted, app_engine, monkeypatch, _env):  # noqa: F811
    _assert_non_priv(app_engine)
    a = _box(promoted, promoted.org_b, synced=_ago(0.01))
    b = _box(promoted, promoted.org_a, synced=_ago(0.01))
    boxes = {a.aid: _Mailbox(_history(a)), b.aid: _Mailbox(_history(b))}
    _providers(monkeypatch, boxes)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 10)
    monkeypatch.setattr(sched, "HISTORY_YIELD_POLL_SECS", 0.02, raising=False)

    # Each history batch waits after its writes, with its session open,
    # until the test lets it go. So a second run that writes is seen.
    go = asyncio.Event()
    waiting: list[str] = []
    real_after = storage.ImportMeter.after_write

    async def _after(self: Any, db: Any, pids: list[str]) -> Any:
        waiting.append(self.account_id)
        await go.wait()
        return await real_after(self, db, pids)

    monkeypatch.setattr(storage.ImportMeter, "after_write", _after)
    watch = _Watch()
    try:
        async with tenant_engine_scope(_dsn(promoted)):
            watch.install(monkeypatch)
            run_a = asyncio.create_task(_cycle(a))
            assert await _until(lambda: a.aid in waiting), "run A never wrote"
            run_b = asyncio.create_task(_cycle(b))
            # B either ends its cycle (it found the lane taken) or waits in
            # a batch of its own (two runs at once).
            await _until(lambda: run_b.done() or b.aid in waiting)
            await asyncio.sleep(0.2)
            in_batch = _in_batch(a)
            # A request still gets a session while the run holds one.
            wait = await _member_wait(a.org)
            go.set()
            res_a = await asyncio.wait_for(run_a, timeout=60)
            res_b = await asyncio.wait_for(run_b, timeout=60)
            peak = watch.peak
            # The lane is free again, so B's next share runs.
            res_b2 = await asyncio.wait_for(_cycle(b), timeout=60)
    finally:
        go.set()
        _drop(a, b)

    assert in_batch == 1, f"pg_stat_activity shows {in_batch} history batches open"
    assert peak == 1, f"the history runs held {peak} connections at once"
    assert wait < 2.0, f"a member read waited {wait:.2f} s"
    assert "error" not in res_a and "error" not in res_b, (res_a, res_b)
    assert res_b.get("resume_soon") is True, "B comes back soon for its share"
    assert "error" not in res_b2 and res_b2.get("synced", 0) > 0, res_b2


# -- 2. A busy pool --------------------------------------------------------


async def test_a_history_share_takes_no_connection_while_the_pool_is_busy(
        promoted, app_engine, monkeypatch, _env):  # noqa: F811
    """Members hold the background share of the pool twice: before the share
    starts (the estimate waits), and between its first and second batch (a
    batch waits). The share takes no connection in either wait."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    mail = _history(m, mails=30)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 10)
    monkeypatch.setattr(sched, "HISTORY_YIELD_POLL_SECS", 0.02, raising=False)
    db_busy.reset()
    watch = _Watch()
    holds: list[asyncio.Event] = []
    tasks: list[asyncio.Task] = []

    async def _press() -> None:
        """Members hold ``background_slots()`` connections, so one more
        would cut into what the members keep. Returns when all hold one."""
        hold = asyncio.Event()
        opened: list[int] = []

        async def _member_holds() -> None:
            async with shared.tenant_session(m.org) as db:
                await db.execute(text("SELECT 1"))
                opened.append(1)
                await hold.wait()

        n = shared.background_slots()
        holds.append(hold)
        # A fresh context: a member task carries no background mark, even
        # when the run task starts it from inside its provider.
        tasks.extend(asyncio.create_task(_member_holds(), context=contextvars.Context())
                     for _ in range(n))
        assert await _until(lambda: len(opened) == n)
        watch.busy = True

    async def _release() -> None:
        """Every member lets go. Each hold is set, not only the last one: a
        run with no wait (``main`` before task 5595) can press twice before
        the test releases once, and a held task must never hang the test."""
        watch.busy = False
        for hold in holds:
            hold.set()
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=15)
        tasks.clear()

    pressed_again = asyncio.Event()

    async def _press_before_second_batch() -> None:
        await _press()
        pressed_again.set()

    box = _Mailbox(mail, before_batch={1: _press_before_second_batch})
    _providers(monkeypatch, {m.aid: box})
    try:
        async with tenant_engine_scope(_dsn(promoted)):
            watch.install(monkeypatch)
            await _press()
            run = asyncio.create_task(_cycle(m))
            # The share has started: the provider was asked for its batches.
            assert await _until(lambda: any(k == "import" for k, *_ in box.calls))
            await asyncio.sleep(0.5)
            taken_first = watch.taken_while_busy
            # A request still gets a session while the run waits.
            wait = await _member_wait(m.org)
            await _release()
            # The first batch lands. Then the members press again.
            assert await _until(pressed_again.is_set)
            await asyncio.sleep(0.5)
            taken_second = watch.taken_while_busy - taken_first
            await _release()
            res = await asyncio.wait_for(run, timeout=60)
    finally:
        for hold in holds:
            hold.set()
        row = _row(m)
        _drop(m)

    assert taken_first == 0, (
        f"the history share took {taken_first} connections before its first batch "
        "while the pool was busy")
    assert taken_second == 0, (
        f"the history share took {taken_second} connections between its batches "
        "while the pool was busy")
    assert wait < 2.0, f"a member read waited {wait:.2f} s"
    assert "error" not in res, res
    assert row.import_count == len(mail) and row.import_phase == "done", row
    # Old mail is not new mail: the share starts no new-mail pipeline.
    assert res.get("changed") == 0, res
    assert sched._pipeline_due(res, time.monotonic()) is False
