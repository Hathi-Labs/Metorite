"""R8 for WS-17 EM-T6g part A (task 6929) and task 6934: the months of an
import count from the day of the choice.

Spec: ``email_app_master_plan.md`` §10.4.7 (EM-T6g) and D-EM-83, with the
answer of the owner of 2026-12-27. The real SQL runs against the two-org
catalog of ``test_h3_rls_promotion_rehearsal``, under FORCE RLS, as
``acb_app_h3rls`` (NOSUPERUSER, NOBYPASSRLS). Each import runs the real
``import_batches`` of its provider.

1. An import that stood still for 60 days reads down to the chosen start: a
   first import, a resume at the storage limit and an extend.
2. The normal cycles and a Resync after the end keep that mail.
3. The sweep, a member act and a mailbox with no choice keep the floor that
   rolls.
4. A pause of a year opens nothing before the chosen start.
5. A removal at the exact point of the storage limit, and an extend whose
   flag goes off (task 6934).

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_import_from_choice_r8.py -v -rs
"""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_common.settings import get_settings
from email_ingestion import storage
from gateway.routes.email import core
from sqlalchemy import text

from tests.unit.test_email_history_extend_r8 import (
    _ago,
    _box,
    _drop,
    _env,  # noqa: F401  an autouse fixture: both flags on, no restart
    _Mailbox,
    _near,
    _row,
    _seed,
    _stored,
    _sync,
)
from tests.unit.test_email_imap_import import DatedImap
from tests.unit.test_email_imap_import import _provider as _imap
from tests.unit.test_email_import_batches import _FakeGraph, _outlook
from tests.unit.test_email_import_true_start_r8 import (
    _days,
    _imap_sign_in,
    _paused,
    _set,
)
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


@pytest.fixture(autouse=True)
def _turn(monkeypatch: pytest.MonkeyPatch) -> None:
    """The resume of a full mailbox takes a turn. Each test has its own."""
    monkeypatch.setattr(sched, "_storage_resume_at", None)


def _kept(m: SimpleNamespace) -> list[int]:
    """The age in days of each stored mail that is not in the trash."""
    with m.admin.connect() as c:
        rows = c.execute(text(
            "SELECT received_at FROM email_messages WHERE account_id = "
            "CAST(:a AS uuid) AND folder <> 'trash'"), {"a": m.aid}).scalars()
        return sorted(round((_ago(0) - at).total_seconds() / 86400 - 0.5)
                      for at in rows)


async def _remove(m: SimpleNamespace, before: Any) -> None:
    """What a removal of older mail writes to the account row."""
    async with _as_member(m), core._tenant_session() as db:
        await storage.advance_import_since(db, m.aid, before)
        await storage.end_limit_phase(db, m.aid, 0)


# ── 1 and 2. The chosen start, and the cycles after it ──────────────────────


@pytest.mark.parametrize("kind", ["first", "limit", "extend"])
@pytest.mark.parametrize("provider", ["gmail", "outlook", "imap"])
async def test_a_standstill_loses_no_month(
        promoted, app_engine, monkeypatch, gmail, provider, kind):  # noqa: F811
    """6 months, chosen 60 days ago. The import stopped 90 days before the
    choice, and it goes on today. The first month is 210 to 240 days ago."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    dates = sorted(_days(150, 280).values())
    if provider == "gmail":
        for n, at in enumerate(dates):
            gmail.add(f"g-{n:03d}", at, "INBOX")
        make: Any = _gmail_provider
    elif provider == "outlook":
        graph = _FakeGraph({"inbox": dates})

        def make() -> Any:
            return _outlook(graph)
    else:
        server = DatedImap(dates)

        def make() -> Any:
            box = _imap(server)
            box.authenticate = _imap_sign_in  # type: ignore[method-assign]
            return box

    want = list(range(150, 240, 10))
    try:
        if provider != "outlook":
            _set(m, provider=provider)
        _paused(m, kind, start=240, reached=149, chosen=60)
        before = _row(m)
        await _sync(m, monkeypatch, make(), from_loop=True)
        row = _row(m)
        assert (row.import_phase, row.initial_sync_done) == ("done", True)
        assert row.import_since == before.import_since, "the chosen start"
        assert row.window_chosen_at == before.window_chosen_at
        assert _kept(m) == want, "a month is missing"

        # The sweep now rolls again, 180 days back. It keeps the older mail.
        for _ in range(2):
            await _sync(m, monkeypatch, make(), from_loop=True)
        await _sync(m, monkeypatch, make(), deep=True)
        assert _kept(m) == want, "a later cycle took mail away"
        assert set(_stored(m).values()) == {1}
        assert _row(m).import_since == before.import_since
    finally:
        _drop(m)


async def test_a_removal_during_an_old_extend_reads_down_to_its_date(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """12 months, chosen 20 days ago, and a removal at 300 days. The window is
    then 280 days long, and today less 280 days left a gap of 20 days."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        _paused(m, "extend", start=380, reached=149, chosen=20)
        await _remove(m, _ago(300))
        assert _row(m).import_phase == "history"
        await _sync(m, monkeypatch, _Mailbox(_days(150, 370)))
        row = _row(m)
        assert row.import_phase == "done" and _near(row.import_since, _ago(300))
        assert _kept(m) == list(range(150, 300, 10))
    finally:
        _drop(m)


# ── 3 and 4. What still rolls, and what still binds ─────────────────────────


async def test_the_sweep_and_a_member_act_still_roll(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        _paused(m, "first", start=240, reached=100, chosen=60)
        act = _Mailbox({})
        await _sync(m, monkeypatch, act, deep=True)
        assert [c[0] for c in act.calls] == ["import", "sweep"]
        assert all(_near(since, _ago(180)) for _, since, _ in act.calls)
        assert act.import_anchor is None

        box = _Mailbox({})
        await _sync(m, monkeypatch, box)
        floors = {kind: since for kind, since, _ in box.calls}
        assert floors["import"] == _row(m).import_since
        assert _near(floors["sweep"], _ago(180))

        after = _Mailbox({})
        await _sync(m, monkeypatch, after)
        assert after.import_anchor is None, "the import ended"
    finally:
        _drop(m)


@pytest.mark.parametrize("start", [None, 395])
async def test_a_pause_of_a_year_opens_nothing_before_the_start(
        promoted, app_engine, monkeypatch, start):  # noqa: F811
    """A mailbox of a year ago that never read a batch. With a start of one
    month before the connect, it reads down to that start. With no start, it
    made no choice, so it reads 180 days."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=start)
    try:
        _set(m, created_at=_ago(365), initial_sync_done=False, import_phase=None)
        box = _Mailbox({"new": _ago(5), "in": _ago(390), "before": _ago(400)})
        await _sync(m, monkeypatch, box)
        assert _near(box.calls[0][1], _ago(start or 180))
        assert set(_stored(m)) == ({"new", "in"} if start else {"new"})
        assert _row(m).import_phase == "done"
    finally:
        _drop(m)


# ── 5. The two rare cases, and the flag (task 6934) ─────────────────────────


async def test_a_removal_at_the_exact_point_of_the_limit_loses_no_mail(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """The limit stopped the import inside a second. A removal at exactly that
    point keeps the phase, and the resume reads the rest of that second. A
    removal past the point still ends the phase."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    past = _box(promoted, promoted.org_b, synced=_ago(0.01))
    second = _ago(100).replace(microsecond=0)
    try:
        for box in (m, past):
            _paused(box, "limit", start=150, reached=100, chosen=5)
            _set(box, import_reached_at=second)
        _seed(m, "held", second)
        await _remove(past, second + timedelta(seconds=1))
        assert _row(past).import_phase == "done"

        await _remove(m, second)
        assert _row(m).import_phase == "limit", "a part of the second is not here"
        await _sync(m, monkeypatch, _Mailbox(
            {"held": second, "rest": second, "gone": _ago(120)}), from_loop=True)
        row = _row(m)
        assert (row.import_phase, row.import_since) == ("done", second)
        assert _stored(m) == {"held": 1, "rest": 1}
    finally:
        _drop(m, past)


async def test_an_extend_waits_while_its_flag_is_off(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """``EMAIL_HISTORY_EXTEND`` goes off, and a removal above a gap keeps the
    extend open. Nothing false is stored, and the run goes on after the flag."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        _paused(m, "extend", start=360, reached=149, chosen=20)
        monkeypatch.setattr(get_settings(), "email_history_extend", False,
                            raising=False)
        await _remove(m, _ago(250))
        before = _row(m)
        box = _Mailbox(_days(150, 300))
        await _sync(m, monkeypatch, box)
        assert _row(m) == before and before.import_phase == "history"
        assert [c[0] for c in box.calls] == ["sweep"] and _stored(m) == {}

        monkeypatch.setattr(get_settings(), "email_history_extend", True,
                            raising=False)
        await _sync(m, monkeypatch, box)
        assert _row(m).import_phase == "done"
        assert _kept(m) == list(range(150, 250, 10))
    finally:
        _drop(m)
