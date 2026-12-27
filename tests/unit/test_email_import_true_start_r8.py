"""R8 for WS-17 EM-T6g part B (task 6929): ``done`` means read with no gap.

Spec: ``email_app_master_plan.md`` §10.4.7 (EM-T6g) and D-EM-83. The real SQL
runs against the two-org catalog of ``test_h3_rls_promotion_rehearsal``, under
FORCE RLS, as ``acb_app_h3rls`` (NOSUPERUSER, NOBYPASSRLS).

1. An import that its bound cut ends with the start that it really reached: a
   first import, a resume at the storage limit and an extend, for the floor
   of the scheduler and for the floor that IMAP counts again.
2. A floor newer than the reached point gives the reached point.
3. A NULL start stays NULL, and a start that nothing cut stays as it is.
4. A chosen window keeps its length, and its day is never in the future.
5. One second with more mails than a share, or a share that adds no row,
   never repeats a share.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_import_true_start_r8.py -v -rs
"""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from email_ingestion import import_window, window_policy
from email_ingestion.providers.base import EmailMessage
from email_ingestion.providers.gmail import GmailProvider
from email_ingestion.providers.imap import IMAPProvider
from sqlalchemy import text

from tests.unit.test_email_history_extend_r8 import (
    _ago,
    _box,
    _drop,
    _env,  # noqa: F401  an autouse fixture: both flags on, no restart
    _Mailbox,
    _near,
    _now,
    _row,
    _stored,
    _sync,
)
from tests.unit.test_email_imap_import import DatedImap
from tests.unit.test_email_imap_import import _provider as _imap
from tests.unit.test_email_import_floor import _window_flags
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv
from tests.unit.test_gmail_import import _provider as _gmail_provider
from tests.unit.test_gmail_import import gmail  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


def _set(m: SimpleNamespace, **cols: Any) -> None:
    sets = ", ".join(f"{name} = :{name}" for name in cols)
    with m.admin.begin() as c:
        c.execute(text(f"UPDATE email_accounts SET {sets} "
                       "WHERE id = CAST(:a AS uuid)"), {"a": m.aid, **cols})


def _paused(m: SimpleNamespace, kind: str, *, start: float, reached: float,
            chosen: float | None = None) -> None:
    """The row of an import that stood still. Each number is in days ago."""
    phase, done = {"first": ("importing", False), "limit": ("limit", True),
                   "extend": ("history", True)}[kind]
    now = _now()  # one clock, so the window is a whole number of days

    def ago(days: float) -> datetime:
        return now - timedelta(days=days)

    _set(m, import_phase=phase, initial_sync_done=done, stored_bytes=0,
         import_count=1, import_since=ago(start), import_reached_at=ago(reached),
         window_chosen_at=ago(chosen) if chosen is not None and kind == "extend"
         else None)
    if chosen is not None:  # A first connect writes no day of the choice.
        _set(m, created_at=ago(chosen))
    if kind == "extend":
        _set(m, history_before=ago(30), history_set_at=ago(chosen or 0))


def _days(first: int, last: int) -> dict[str, datetime]:
    return {f"d-{d}": _ago(d + 0.5) for d in range(first, last, 10)}


async def _imap_sign_in() -> bool:
    return True


def _cut(m: SimpleNamespace) -> bool:
    with m.admin.connect() as c:
        return c.execute(text(
            f"SELECT {import_window.history_cut_sql('ea')} FROM email_accounts ea "
            "WHERE ea.id = CAST(:a AS uuid)"), {"a": m.aid}).scalar_one()


# ── 1. The true start ───────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["first", "limit", "extend"])
@pytest.mark.parametrize("provider", ["given", "imap"])
async def test_an_end_above_the_start_moves_the_start(
        promoted, app_engine, monkeypatch, kind, provider):  # noqa: F811
    """A start of 240 days before the choice, and a bound of 180 days, because
    the flag went off. The choice is 60 days old. The run reads 180 days and
    the day of margin back from the choice, and the start says so."""
    _assert_non_priv(app_engine)
    monkeypatch.setattr(sched, "_storage_resume_at", None)
    _window_flags(monkeypatch, choice=False, hot=True)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    mail = _days(150, 300)
    if provider == "imap":
        _set(m, provider="imap")
        box: Any = _imap(DatedImap(sorted(mail.values())))
        box.authenticate = _imap_sign_in
    else:
        box = _Mailbox(mail)
    try:
        _paused(m, kind, start=300, reached=149, chosen=60)
        await _sync(m, monkeypatch, box, from_loop=True)
        row = _row(m)
        assert (row.import_phase, row.initial_sync_done) == ("done", True)
        assert _near(row.import_since, _ago(241)), "not the chosen start"
        assert len(_stored(m)) == 10, "150.5 to 240.5 days"
        if provider == "imap":
            assert row.import_since == box.import_floor, "the floor that IMAP read to"
        assert not _cut(m)
    finally:
        _drop(m)


@pytest.mark.parametrize("kind", ["first", "extend"])
async def test_a_floor_newer_than_the_reached_point_gives_the_point(
        promoted, app_engine, monkeypatch, kind):  # noqa: F811
    """The flag goes off after the run passed the bound of 180 days, so the
    last run reads nothing. The mailbox still holds each mail down to the
    reached point."""
    _assert_non_priv(app_engine)
    _window_flags(monkeypatch, choice=False, hot=True)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        _paused(m, kind, start=300, reached=200, chosen=10)
        await _sync(m, monkeypatch, _Mailbox(_days(210, 290)))
        row = _row(m)
        assert row.import_phase == "done" and _stored(m) == {}
        assert row.import_since == row.import_reached_at
        assert _near(row.import_since, _ago(200))
        assert _cut(m) is (kind == "extend"), "it ended before its date"
    finally:
        _drop(m)


@pytest.mark.parametrize("start", [None, 30, 90, 180])
async def test_a_start_that_nothing_cut_stays(
        promoted, app_engine, monkeypatch, start):  # noqa: F811
    """180 is a connect with 6 months. ``import_since`` is some moments older
    than ``created_at`` less 180 days, so only the day of margin keeps it."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=start, synced=_ago(0.01))
    try:
        _set(m, initial_sync_done=False, import_phase=None)
        before = _row(m)
        await _sync(m, monkeypatch, _Mailbox({"a": _ago(5), "b": _ago(170)}))
        row = _row(m)
        assert row.import_phase == "done"
        assert row.import_since == before.import_since, "NULL stays NULL"
        assert row.window_chosen_at is None
        assert set(_stored(m)) == ({"a", "b"} if start in (None, 180) else {"a"})
    finally:
        _drop(m)


# ── 2. The length of a chosen window ────────────────────────────────────────


async def test_a_chosen_window_keeps_its_length(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """200 days, chosen 40 days ago, and the flag is off for the last run. When
    it is on again, a Resync still reads 200 days back."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        _paused(m, "extend", start=240, reached=200, chosen=40)
        assert window_policy.window_max_days(_row(m)) == 200
        _window_flags(monkeypatch, choice=False, hot=True)
        await _sync(m, monkeypatch, _Mailbox(_days(150, 300)))
        _window_flags(monkeypatch, choice=True, hot=True)
        row = _row(m)
        assert _near(row.import_since, _ago(221))
        assert window_policy.window_max_days(row) == 200
        assert row.window_chosen_at <= _now()
        box = _Mailbox(_days(150, 300))
        await _sync(m, monkeypatch, box, deep=True)
        assert _near(box.calls[0][1], _ago(200)), "the Resync lost no day"
    finally:
        _drop(m)


async def test_a_flag_that_cut_the_run_gives_the_true_start(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """``EMAIL_SYNC_WINDOW_CHOICE`` goes off during an extend of 12 months.
    The run stops at 180 days and the day of margin, and the day of the choice is not in the future."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        _paused(m, "extend", start=365, reached=100, chosen=0)
        _window_flags(monkeypatch, choice=False, hot=True)
        await _sync(m, monkeypatch, _Mailbox(_days(100, 360)))
        row = _row(m)
        assert row.import_phase == "done" and _near(row.import_since, _ago(181))
        assert _near(row.window_chosen_at, _now()) and row.window_chosen_at <= _now()
    finally:
        _drop(m)


# ── 3. A share moves, or it goes on ─────────────────────────────────────────


async def _until_done(m: SimpleNamespace, monkeypatch, make: Any, most: int = 8) -> int:
    for cycle in range(1, most + 1):
        await _sync(m, monkeypatch, make())
        if _row(m).import_phase == "done":
            return cycle
    raise AssertionError(f"the import did not end in {most} cycles")


@pytest.mark.parametrize("provider", ["gmail", "gmail-fractions", "imap"])
async def test_a_full_second_never_repeats_a_share(
        promoted, app_engine, monkeypatch, gmail, provider):  # noqa: F811
    """12 mails of one second, a share of 5 and batches of 2. The next share
    starts at that second again, so it must go on past its cap."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    second = _ago(10).replace(microsecond=0)
    dates = [_ago(9), *[second] * 12, *[_ago(11 + d) for d in range(4)]]
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 2)
    monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 5)
    if provider.startswith("gmail"):
        monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 5)
        for n, at in enumerate(dates):
            # Gmail gives milliseconds, and its query reads whole seconds.
            part = n if provider == "gmail-fractions" else 0
            gmail.add(f"g-{n:03d}", at + timedelta(milliseconds=part), "INBOX")
        make: Any = _gmail_provider
    else:
        monkeypatch.setattr(IMAPProvider, "IMPORT_CYCLE_MAILS", 5)
        server = DatedImap(sorted(dates))

        def make() -> IMAPProvider:
            box = _imap(server)
            box.authenticate = _imap_sign_in  # type: ignore[method-assign]
            return box

    try:
        _set(m, provider=provider.split("-")[0], initial_sync_done=False, import_phase=None)
        cycles = await _until_done(m, monkeypatch, make)
        assert 2 <= cycles <= 4, "it still ran in shares"
        stored = _stored(m)
        assert len(stored) == len(dates) and set(stored.values()) == {1}
    finally:
        _drop(m)


async def test_a_share_of_empty_shells_never_repeats(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """A refused mail adds no row and moves no point (task 5248, DIG-1). A
    whole share of them must not start again and again."""
    _assert_non_priv(app_engine)

    class _Shells(_Mailbox):
        async def import_batches(self, *, since, until=None, size=100, on_estimate=None):
            for n in range(0, 12, size):
                yield [EmailMessage(provider_message_id=f"s-{i}", thread_id="",
                                    folder="inbox", received_at=None)
                       for i in range(n, n + size)]
            async for batch in super().import_batches(
                    since=since, until=until, size=size):
                yield batch

    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 2)
    monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 4)
    try:
        _paused(m, "first", start=30, reached=10)
        await _until_done(m, monkeypatch, lambda: _Shells({"real": _ago(20)}))
        assert set(_stored(m)) == {"real"}
    finally:
        _drop(m)

