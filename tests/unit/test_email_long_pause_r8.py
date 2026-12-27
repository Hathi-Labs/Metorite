"""R8 for WS-17 EM-T6i (task 6937): a pause of more than 180 days loses no
new mail.

Spec: ``email_app_master_plan.md`` §10.4.7 (EM-T6i), §14.4.5b and D-EM-86. The
real SQL runs against the two-org catalog of
``test_h3_rls_promotion_rehearsal``, under FORCE RLS, as ``acb_app_h3rls``
(NOSUPERUSER, NOBYPASSRLS). The named providers run their real
``sync_messages`` over a server in memory.

1. The sweep goes back to the last good sync, for a first import that stood
   still and for a mailbox that is done.
2. IMAP keeps the last good sync until it read all the new mail.
3. A removal, 730 days and the start of an extend bind the sweep.
4. The mail of the pause that is older than the window starts no rule.
5. A normal cycle keeps its floor.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_long_pause_r8.py -v -rs
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from email_ingestion import storage
from email_ingestion.providers.gmail import GmailProvider
from gateway.routes.email.automation import runner
from sqlalchemy import text

from tests.unit.test_email_history_extend_r8 import (
    _ago,
    _box,
    _drop,
    _env,  # noqa: F401  an autouse fixture: both flags on, no restart
    _extend,
    _Mailbox,
    _near,
    _now,
    _row,
    _seed,
    _stop,
    _stored,
    _sync,
)
from tests.unit.test_email_imap_import import DatedImap
from tests.unit.test_email_imap_import import _provider as _imap
from tests.unit.test_email_import_batches import _FakeGraph, _outlook
from tests.unit.test_email_import_from_choice_r8 import _kept, _remove
from tests.unit.test_email_import_true_start_r8 import _imap_sign_in, _set
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv
from tests.unit.test_gmail_import import _provider as _gmail_provider
from tests.unit.test_gmail_import import gmail  # noqa: F401
from tests.unit.test_gmail_send_and_drafts import _as_member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_PROVIDERS = pytest.mark.parametrize("provider", ["gmail", "outlook", "imap"])


def _dates(*days: int) -> list[datetime]:
    """One mail in the middle of each day, the oldest first."""
    return [_ago(d + 0.5) for d in sorted(days, reverse=True)]


def _imap_box(server: DatedImap) -> Any:
    box = _imap(server)
    box.authenticate = _imap_sign_in  # type: ignore[method-assign]
    return box


def _lost_sign_in(m: SimpleNamespace, provider: str, gmail: Any,  # noqa: F811
                  dates: list[datetime], held: int) -> Callable[[], Any]:
    """The mailbox *m* at *provider*, and a maker of its sign-in. The cursor
    stands after the first *held* mails. The one of Gmail is too old by now,
    and Outlook has none."""
    if provider == "outlook":
        graph = _FakeGraph({"inbox": dates})
        return lambda: _outlook(graph)
    if provider == "gmail":
        for n, at in enumerate(dates):
            gmail.add(f"g-{n:04d}", at, "INBOX")
        gmail.stale_history = True
        _set(m, provider="gmail", last_history_id="100")
        return _gmail_provider
    server = DatedImap(dates)
    _set(m, provider="imap", last_history_id=f"{held}:7")
    return lambda: _imap_box(server)


def _synced(m: SimpleNamespace) -> datetime | None:
    with m.admin.connect() as c:
        return c.execute(text(
            "SELECT last_synced_at FROM email_accounts "
            "WHERE id = CAST(:a AS uuid)"), {"a": m.aid}).scalar_one()


def _held(m: SimpleNamespace) -> set[str]:
    with m.admin.connect() as c:
        return set(c.execute(text(
            "SELECT provider_message_id FROM email_messages WHERE account_id = "
            "CAST(:a AS uuid) AND rules_held_back_at IS NOT NULL"),
            {"a": m.aid}).scalars())


# ── 1. The pause ────────────────────────────────────────────────────────────


@_PROVIDERS
async def test_a_pause_of_eight_months_loses_no_mail(
        promoted, app_engine, monkeypatch, gmail, provider):  # noqa: F811
    """The example of the task. 1 month chosen on 1 January, the import reached
    20 December, and the sign-in was lost on 2 January. It is back on 1
    September, 243 days after the connect."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=273)
    pause = (241, 230, 210, 190, 181, 170, 100, 20, 1)
    dates = _dates(280, 270, 260, *pause)
    try:
        make = _lost_sign_in(m, provider, gmail, dates, held=3)
        _set(m, created_at=_ago(243), initial_sync_done=False,
             import_phase="importing", import_reached_at=_ago(255), import_count=1)
        start = _row(m).import_since
        await _sync(m, monkeypatch, make(), from_loop=True)
        row = _row(m)
        assert row.import_phase == "done" and row.import_since == start
        want = sorted([*pause, 260, 270])
        assert _kept(m) == want, "a part of the pause is missing"
        assert _near(_synced(m), _now())

        # The next cycles are normal again, and they take nothing away.
        gmail.stale_history = False
        await _sync(m, monkeypatch, make(), from_loop=True)
        assert _kept(m) == want and set(_stored(m).values()) == {1}
    finally:
        _drop(m)


@_PROVIDERS
async def test_a_done_mailbox_reads_back_to_its_last_sync(
        promoted, app_engine, monkeypatch, gmail, provider):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    pause = (238, 200, 182, 90, 3)
    try:
        make = _lost_sign_in(m, provider, gmail, _dates(250, *pause), held=1)
        await _sync(m, monkeypatch, make(), from_loop=True)
        assert _kept(m) == sorted(pause), "250 days is before the last sync"
        assert _near(_synced(m), _now())
    finally:
        _drop(m)


@pytest.mark.parametrize("since", [None, 20])
async def test_a_member_act_after_a_long_pause_loses_no_mail(
        promoted, app_engine, monkeypatch, since):  # noqa: F811
    """The act moves the last good sync, so its sweep must read the pause. Its
    own import keeps the range of the act."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    box = _Mailbox({"a": _ago(230), "b": _ago(100), "c": _ago(5)})
    try:
        await _sync(m, monkeypatch, box, deep=True,
                    since=None if since is None else _ago(since))
        floors = {kind: at for kind, at, _ in box.calls}
        assert _near(floors["import"], _ago(since or 180))
        assert _near(floors["sweep"], _ago(240) - sched.CATCH_UP_MARGIN)
        assert set(_stored(m)) == {"a", "b", "c"}
    finally:
        _drop(m)


async def test_a_gmail_reset_in_shares_keeps_the_old_floor(
        promoted, app_engine, monkeypatch, gmail):  # noqa: F811
    """The history id is too old, so Gmail sweeps by date, one share for each
    cycle. The last good sync stays until the end."""
    _assert_non_priv(app_engine)
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 100)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    dates = [_ago(239 - n * 0.95) for n in range(250)]
    try:
        make = _lost_sign_in(m, "gmail", gmail, dates, held=0)
        before, cycles = _synced(m), 0
        while _synced(m) == before and cycles < 6:
            cycles += 1
            await _sync(m, monkeypatch, make(), from_loop=True)
        assert cycles >= 3 and len(_stored(m)) == len(dates)
        old = {f"g-{n:04d}" for n, at in enumerate(dates) if at < _ago(180)}
        assert old and _held(m) == old
    finally:
        _drop(m)


# ── 2. IMAP keeps the last good sync until it caught up ─────────────────────


@pytest.mark.parametrize("rebuilt", ["no", "same-order", "new-order"])
async def test_imap_keeps_the_watermark_until_it_caught_up(
        promoted, app_engine, monkeypatch, rebuilt):  # noqa: F811
    """1,200 new mails over 8 months, and 500 for each cycle. A rebuild
    gives a new UIDVALIDITY, so the cursor names nothing. The UIDs can keep the
    order of the dates, or not."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    server = DatedImap([_ago(250), *[_ago(239 - n * 0.199) for n in range(1200)]])
    try:
        _set(m, provider="imap", last_history_id="1:7")
        if rebuilt == "same-order":
            server.validity += 1
        elif rebuilt == "new-order":
            server.renumber()
        before = _synced(m)
        for want in (500, 1000):
            res = await _sync(m, monkeypatch, _imap_box(server), from_loop=True)
            assert len(_stored(m)) == want and res.get("resume_soon") is True
            assert _synced(m) == before, "the last good sync moved too early"
        res = await _sync(m, monkeypatch, _imap_box(server), from_loop=True)
        assert len(_stored(m)) == 1200, "mail of the pause is missing"
        assert "resume_soon" not in res and _near(_synced(m), _now())
    finally:
        _drop(m)


# ── 3. What still binds ─────────────────────────────────────────────────────


async def test_a_removal_binds_the_catch_up(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    try:
        await _remove(m, _ago(200))
        await _sync(m, monkeypatch, _Mailbox(
            {"gone": _ago(210), "in": _ago(190), "new": _ago(2)},
            ignore_since=True))
        assert set(_stored(m)) == {"in", "new"}
    finally:
        _drop(m)


async def test_the_catch_up_stops_at_two_years(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=None, synced=_ago(1095))
    box = _Mailbox({"before": _ago(740), "in": _ago(720)}, ignore_since=True)
    try:
        await _sync(m, monkeypatch, box)
        assert _near(box.calls[0][1], _ago(730))
        assert set(_stored(m)) == {"in"}
    finally:
        _drop(m)


@pytest.mark.parametrize("cut", ["stop", "limit"])
async def test_a_stop_after_a_removal_keeps_the_pause(
        promoted, app_engine, monkeypatch, cut):  # noqa: F811
    """An old mailbox with no start, 40 days with no sync, an extend, a removal
    and then a cut. The mail of the 40 days is new mail."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=None, synced=_ago(40))
    box = _Mailbox({"new": _ago(5), "late": _ago(39), "before": _ago(45)})
    try:
        await _extend(m, months=12)
        mark = _row(m).history_before
        assert _near(mark, _ago(40) - sched.CATCH_UP_MARGIN)
        await _remove(m, _ago(300))
        assert _row(m).import_phase == "history"
        if cut == "stop":
            await _stop(m)
        else:
            monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 1)
            monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1)
        await _sync(m, monkeypatch, box)
        row = _row(m)
        assert row.import_phase == "done"
        assert row.import_since == row.import_reached_at == mark
        assert set(_stored(m)) == {"new", "late"}
    finally:
        _drop(m)


async def test_a_stop_never_goes_below_the_removal(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=None, synced=_ago(40))
    try:
        await _extend(m, months=12)
        await _remove(m, _ago(20))
        await _stop(m)
        row = _row(m)
        assert _near(row.import_since, _ago(20))
        assert row.import_reached_at == row.import_since
        await _sync(m, monkeypatch, _Mailbox(
            {"in": _ago(10), "gone": _ago(30)}, ignore_since=True))
        assert set(_stored(m)) == {"in"}
    finally:
        _drop(m)


# ── 4. The rules, and the second organization ───────────────────────────────


async def test_the_old_mail_of_a_pause_runs_no_rule(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Mail that is older than 180 days gets the hold mark, so the rules job
    never takes it. A row that was here before keeps its state, and so does
    the mailbox of another organization with the same message ids."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    other = _box(promoted, promoted.org_a, since_days=300, synced=_ago(240))
    mail = {"held": _ago(235), "old": _ago(200), "mid": _ago(170), "week": _ago(7)}
    taken: list[str] = []

    async def _spy(_db, _aid, r, _email, **_kw):
        taken.append(r.provider_message_id)
        raise runner.LLMUnavailable("no model call in this test")

    try:
        _seed(m, "held", mail["held"])
        for pid, at in mail.items():
            _seed(other, pid, at)
        await _sync(m, monkeypatch, _Mailbox(mail))
        assert set(_stored(m)) == set(mail)
        assert _held(m) == {"old"} and _held(other) == set()

        # The automatic run takes only mail after its first enabled rule.
        with m.admin.begin() as c:
            c.execute(text(
                "INSERT INTO email_rules (account_id, name, instructions, enabled, "
                "created_at, organization_id) VALUES (CAST(:a AS uuid), 'r', 'r', "
                "true, :at, CAST(:o AS uuid))"),
                {"a": m.aid, "at": _ago(290), "o": m.org})
        monkeypatch.setattr(runner, "read_classification", _spy)
        async with _as_member(m):
            await runner._run_rules_job(m.aid, 50, True, runner._SCHEDULER)
        assert set(taken) == {"held", "mid", "week"}
        assert _near(_synced(other), _ago(240))
    finally:
        _drop(m, other)


# ── 5. A normal cycle ───────────────────────────────────────────────────────


@pytest.mark.parametrize("gap", [0.01, 40, 179])
@pytest.mark.parametrize("start", [None, 30, 300])
async def test_a_normal_cycle_keeps_the_rolling_floor(
        promoted, app_engine, monkeypatch, gap, start):  # noqa: F811
    """A gap inside the window reads no more than before. A mail below the
    floor that the provider names all the same stays out, as an old Gmail
    history record does."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=start, synced=_ago(gap))
    box = _Mailbox({"old": _ago(200), "new": _ago(1)}, ignore_since=True)
    try:
        await _sync(m, monkeypatch, box)
        assert [kind for kind, _, _ in box.calls] == ["sweep"]
        assert _near(box.calls[0][1], _ago(min(start or 180, 180)))
        assert set(_stored(m)) == {"new"} and _held(m) == set()
    finally:
        _drop(m)
