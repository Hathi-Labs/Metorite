"""R8 for WS-17 HIST-2 (task 5263): the SQL of the mail history.

The hermetic half is ``test_email_history_extend.py``. This half runs the
real SQL against the phase-4-promoted two-org catalog of
``test_h3_rls_promotion_rehearsal``, under FORCE RLS, as the role
``acb_app_h3rls`` (NOSUPERUSER, NOBYPASSRLS). Spec:
``email_app_master_plan.md`` §14.4.5b.

1. An extend from 1 to 12 months imports the older mail once. New mail
   lands between the shares, and ``initial_sync_done`` stays true.
2. Stop wins over a batch in flight. The storage limit ends the run with
   ``done``, never ``limit``.
3. A stranger, and a member of another organization, get 404 on both routes
   and change nothing.
4. ``import_window.history_sql`` marks only a later arrival below the mark.
   The automatic rules skip it, and a row from before the first extend keeps
   its treatment. A purge Resync keeps the mark.
5. The sweep inserts nothing below ``history_before``. A removal ends the
   run only when no gap is left (HIST-4, task 6928, D-EM-85). The one UPDATE
   of the extend keeps the marks.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_history_extend_r8.py -v -rs
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_auth.roles import UserContext, UserRole
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from acb_common.settings import get_settings
from email_ingestion import import_window, storage
from email_ingestion.import_window import DAYS_PER_MONTH
from email_ingestion.providers.base import EmailAddress, EmailMessage, SyncResult
from fastapi import HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import runner
from gateway.routes.email.transport import import_history
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_import_floor import _window_flags
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _Store
from tests.unit.test_gmail_import import gmail  # noqa: F401
from tests.unit.test_gmail_send_and_drafts import _as_member, _dsn, _statements
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    s = get_settings()
    monkeypatch.setattr(s, "email_semantic_search_enabled", False, raising=False)
    monkeypatch.setattr(s, "email_history_extend", True, raising=False)
    _window_flags(monkeypatch, choice=True, hot=True)
    restarted: list[str] = []

    async def _refresh(account_id, *, organization_id=None):
        restarted.append(account_id)

    monkeypatch.setattr(sched, "refresh_account_sync", _refresh)
    return restarted


def _now() -> datetime:
    return datetime.now(UTC)


def _ago(days: float) -> datetime:
    return _now() - timedelta(days=days)


def _near(a: datetime | None, b: datetime, secs: float = 60) -> bool:
    return a is not None and abs((a - b).total_seconds()) <= secs


def _msg(pid: str, at: datetime, subject: str = "s") -> EmailMessage:
    return EmailMessage(
        provider_message_id=pid, thread_id=f"t-{pid}", folder="inbox",
        from_address=EmailAddress(name="S", email="s@sender.test"),
        subject=subject, received_at=at)


def _box(p: Any, org: str, *, since_days: float | None = 30,
         synced: datetime | None = None) -> SimpleNamespace:
    owner = f"h2-{uuid.uuid4().hex[:8]}@hist-2.test"
    with p.admin_engine.begin() as c:
        aid = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, sync_enabled, sync_interval_secs, "
            "sync_status, initial_sync_done, import_phase, import_since, "
            "last_synced_at, organization_id) VALUES (:u, 'microsoft', :u, "
            "'x', true, 300, 'idle', true, 'done', :since, :synced, "
            "CAST(:o AS uuid)) RETURNING id"),
            {"u": owner, "o": org, "synced": synced,
             "since": None if since_days is None else _ago(since_days)}
        ).scalar_one())
    return SimpleNamespace(
        p=p, admin=p.admin_engine, org=org, aid=aid, owner=owner,
        me=UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=org))


def _seed(m: SimpleNamespace, pid: str, at: datetime) -> None:
    with m.admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, subject, from_address, to_addresses, "
            "received_at, organization_id) VALUES (CAST(:a AS uuid), :p, :t, "
            "'inbox', 'S', '{}'::jsonb, '[]'::jsonb, :at, CAST(:o AS uuid))"),
            {"a": m.aid, "p": pid, "t": f"t-{pid}", "at": at, "o": m.org})


def _row(m: SimpleNamespace) -> Any:
    with m.admin.connect() as c:
        return c.execute(text(
            "SELECT import_since, initial_sync_done, import_phase, "
            "import_reached_at, import_count, import_estimate, history_before, "
            "history_set_at, window_chosen_at, onboarding_done_at "
            "FROM email_accounts WHERE id = CAST(:a AS uuid)"), {"a": m.aid}).one()


def _stored(m: SimpleNamespace) -> dict[str, int]:
    with m.admin.connect() as c:
        rows = c.execute(text(
            "SELECT provider_message_id, COUNT(*) AS n FROM email_messages "
            "WHERE account_id = CAST(:a AS uuid) GROUP BY 1"), {"a": m.aid}).all()
    return {r.provider_message_id: r.n for r in rows}


def _drop(*boxes: SimpleNamespace) -> None:
    for m in boxes:
        with m.admin.begin() as c:
            for table in ("email_rules", "email_messages", "email_sync_log"):
                c.execute(text(f"DELETE FROM {table} WHERE account_id = "
                               "CAST(:a AS uuid)"), {"a": m.aid})
            c.execute(text("DELETE FROM email_accounts WHERE id = "
                           "CAST(:a AS uuid)"), {"a": m.aid})


class _Mailbox:
    """A provider over one dict of mail. The import honours ``since`` and
    ``until``, newest first. The sweep returns each mail at or after its
    ``since``, or every mail with ``ignore_since``. ``before_batch`` runs
    before the batch of that index is given."""

    def __init__(self, mail: dict[str, datetime], *, ignore_since: bool = False,
                 before_batch: dict[int, Callable[[], Any]] | None = None) -> None:
        self.mail = dict(mail)
        self.ignore_since = ignore_since
        self.before_batch = before_batch or {}
        self.calls: list[tuple[str, datetime | None, datetime | None]] = []

    async def authenticate(self) -> bool:
        return True

    def credentials_dirty(self) -> bool:
        return False

    def export_credentials(self) -> dict:
        return {}

    async def import_batches(self, *, since, until=None, size=100, on_estimate=None):
        self.calls.append(("import", since, until))
        picked = sorted(((at, pid) for pid, at in self.mail.items()
                         if at >= since and (until is None or at <= until)),
                        reverse=True)
        if on_estimate is not None:
            await on_estimate(len(picked))
        for n, start in enumerate(range(0, len(picked), size)):
            hook = self.before_batch.get(n)
            if hook is not None:
                await hook()
            yield [_msg(pid, at) for at, pid in picked[start:start + size]]

    async def sync_messages(self, *, since=None, **_kw) -> SyncResult:
        self.calls.append(("sweep", since, None))
        return SyncResult(messages=[
            _msg(pid, at) for pid, at in self.mail.items()
            if self.ignore_since or at >= since], new_history_id=None)

    async def get_message(self, _pid):
        raise RuntimeError("no body backfill here")


async def _sync(m: SimpleNamespace, monkeypatch, provider: _Mailbox,
                **kw: Any) -> dict:
    from acb_llm import key_store

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
    token = clear_tenant()
    try:
        async with tenant_engine_scope(_dsn(m.p)):
            res = await sched._sync_account(m.aid, organization_id=m.org, **kw)
    finally:
        release_tenant(token)
    assert "error" not in res, res
    return res


async def _extend(m: SimpleNamespace, who: SimpleNamespace | None = None,
                  **body: Any) -> Any:
    who = who or m
    async with _as_member(who):
        return await import_history.extend_import(
            m.aid, import_history.ExtendRequest(**body), user=who.me)


async def _stop(m: SimpleNamespace, who: SimpleNamespace | None = None) -> Any:
    who = who or m
    async with _as_member(who):
        return await import_history.stop_import(m.aid, user=who.me)


# ── 1. The run ──────────────────────────────────────────────────────────────


async def test_extend_from_one_to_twelve_months_imports_the_older_mail_once(
        promoted, app_engine, monkeypatch, _env):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    held = {f"held-{d}": _ago(d) for d in (1, 10, 25)}
    older = {f"old-{d}": _ago(d) for d in (35, 60, 100, 150, 200, 250, 300, 350)}
    for pid, at in held.items():
        _seed(m, pid, at)
    box = _Mailbox({**held, **older, "too-old": _ago(400)})
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 2)
    monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 3)
    try:
        state = await _extend(m, months=12)
        assert state.import_phase == "history" and _env == [m.aid]
        cycles = 0
        while _row(m).import_phase == "history" and cycles < 10:
            cycles += 1
            if cycles == 2:
                box.mail["fresh"] = _now()  # new mail during the run
            await _sync(m, monkeypatch, box)
            assert _row(m).initial_sync_done is True
        row = _row(m)
        assert row.import_phase == "done" and cycles >= 3, "it ran in shares"
        stored = _stored(m)
        assert set(stored) == set(held) | set(older) | {"fresh"}
        assert set(stored.values()) == {1}, "no duplicate row"
        assert _near(row.import_since, _ago(12 * DAYS_PER_MONTH))
        assert row.import_count >= len(older)
        # Each sweep of the run stayed above the old start.
        sweeps = [since for kind, since, _ in box.calls if kind == "sweep"]
        assert sweeps and all(_near(s, row.history_before, 1) for s in sweeps)
    finally:
        _drop(m)


async def test_stop_is_not_overwritten_by_a_batch(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    older = {f"old-{d}": _ago(d) for d in range(40, 160, 10)}
    stopped: list[Any] = []

    async def _press_stop() -> None:
        token = bind_tenant(m.org)
        try:
            stopped.append(await import_history.stop_import(m.aid, user=m.me))
        finally:
            release_tenant(token)

    box = _Mailbox(older, before_batch={1: _press_stop})
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 3)
    try:
        await _extend(m, months=6)
        await _sync(m, monkeypatch, box)
        row = _row(m)
        first = sorted(older.values(), reverse=True)[:3]
        assert stopped and row.import_phase == "done"
        assert row.import_since == row.import_reached_at == min(first)
        assert set(_stored(m)) == {p for p, at in older.items() if at in first}, \
            "the batch after Stop rolled back"
        assert row.initial_sync_done is True
    finally:
        _drop(m)


async def test_history_run_ends_at_the_storage_limit(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    box = _Mailbox({f"old-{d}": _ago(d) for d in range(40, 160, 10)})
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 3)
    try:
        await _extend(m, months=6)
        monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1)
        res = await _sync(m, monkeypatch, box)
        row = _row(m)
        assert res.get("limit") is True
        assert row.import_phase == "done", "never the phase limit"
        assert row.import_since == row.import_reached_at
        assert row.initial_sync_done is True
        assert len(_stored(m)) == 3
    finally:
        _drop(m)


# ── 2. The owner ────────────────────────────────────────────────────────────


async def test_extend_and_stop_check_the_owner(
        promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    neighbour = _box(promoted, promoted.org_b)
    other_org = _box(promoted, promoted.org_a)
    try:
        before = _row(m)
        for who in (neighbour, other_org):
            for act in (lambda w: _extend(m, w, months=3), lambda w: _stop(m, w)):
                with pytest.raises(HTTPException) as caught:
                    await act(who)
                assert caught.value.status_code == 404
        assert _row(m) == before
        await _extend(m, months=3)
        # A member of the other organization reads none of its rows.
        _seed(m, "hist", _ago(50))
        async with _as_member(other_org), core._tenant_session() as db:
            seen = (await db.execute(text(
                "SELECT COUNT(*) FROM email_messages em WHERE "
                + import_window.history_sql("em")))).scalar_one()
        assert seen == 0
        with pytest.raises(HTTPException) as caught:
            await _stop(m, other_org)
        assert caught.value.status_code == 404
        assert (await _stop(m)).import_phase == "done"
        with pytest.raises(HTTPException) as again:
            await _stop(m)
        assert again.value.status_code == 409
    finally:
        _drop(m, neighbour, other_org)


# ── 3. The predicate and its consumers ──────────────────────────────────────


async def _ids(m: SimpleNamespace, where: str) -> set[str]:
    async with _as_member(m), core._tenant_session() as db:
        rows = (await db.execute(text(
            "SELECT em.provider_message_id FROM email_messages em "
            "WHERE em.account_id = :aid " + where), {"aid": m.aid})).scalars()
        return set(rows)


async def test_history_sql_marks_only_later_arrivals_below_the_mark(
        promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        _seed(m, "kept", _ago(60))  # held before the first extend
        _seed(m, "recent", _ago(5))
        with m.admin.begin() as c:
            # A rule older than the mark: the floor of today lets history in.
            c.execute(text(
                "INSERT INTO email_rules (account_id, name, enabled, created_at, "
                "organization_id) VALUES (CAST(:a AS uuid), 'r', true, :at, "
                "CAST(:o AS uuid))"), {"a": m.aid, "at": _ago(400), "o": m.org})
        await _extend(m, months=3)
        _seed(m, "hist", _ago(50))
        _seed(m, "fresh", _ago(0.01))
        pred = import_window.history_sql("em")
        assert await _ids(m, "AND " + pred) == {"hist"}
        # test_auto_rules_skip_history: the automatic run, with an older rule.
        assert await _ids(m, runner._NEW_MAIL_ONLY) == {"kept", "recent", "fresh"}
        # test_purge_resync_rows_stay_history: a row stored again is history.
        with m.admin.begin() as c:
            c.execute(text("DELETE FROM email_messages WHERE account_id = "
                           "CAST(:a AS uuid) AND provider_message_id = 'kept'"),
                      {"a": m.aid})
        _seed(m, "kept", _ago(60))
        assert await _ids(m, "AND " + pred) == {"hist", "kept"}
    finally:
        _drop(m)


async def test_sweep_floor_stops_at_history_before(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        await _extend(m, months=6)
        with m.admin.begin() as c:  # the run read down to the date
            c.execute(text("UPDATE email_accounts SET import_phase = 'done' "
                           "WHERE id = CAST(:a AS uuid)"), {"a": m.aid})
        _seed(m, "stored-old", _ago(45))
        box = _Mailbox({"new": _ago(0.01), "below-mark": _ago(40),
                        "stored-old": _ago(45)}, ignore_since=True)
        await _sync(m, monkeypatch, box)
        assert set(_stored(m)) == {"new", "stored-old"}
        assert [s for k, s, _ in box.calls] == [_row(m).history_before]
    finally:
        _drop(m)


# ── 4. The writes of the extend ─────────────────────────────────────────────


async def test_extend_writes_one_update_and_keeps_history_marks(
        promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        start = _row(m).import_since
        async with _as_member(m), _statements("history_before") as seen:
            await import_history.extend_import(
                m.aid, import_history.ExtendRequest(months=3), user=m.me)
        assert len(seen) == 1, seen
        row = _row(m)
        assert (row.import_phase, row.import_count, row.import_estimate,
                row.initial_sync_done) == ("history", 0, None, True)
        assert row.import_reached_at == start == row.history_before
        assert _near(row.import_since, _ago(90)) and _near(row.window_chosen_at, _now())
        set_at = row.history_set_at
        assert _near(set_at, _now())

        # A removal ends the run (test_removal_ends_the_history_run), then
        # an extend again.
        async with _as_member(m), core._tenant_session() as db:
            await storage.advance_import_since(db, m.aid, _ago(10))
        row = _row(m)
        assert row.import_phase == "done" and _near(row.import_since, _ago(10))
        await _extend(m, months=3)
        row = _row(m)
        assert _near(row.history_before, _ago(10)), "the later old start"
        assert row.history_set_at == set_at, "set once"
        # test_mail_returned_after_removal_is_history
        _seed(m, "returned", _ago(20))
        assert await _ids(m, "AND " + import_window.history_sql("em")) == {"returned"}
        # A Stop, then an extend with an earlier stored mark: it stays.
        await _stop(m)
        with m.admin.begin() as c:
            c.execute(text("UPDATE email_accounts SET import_since = :s "
                           "WHERE id = CAST(:a AS uuid)"), {"a": m.aid, "s": _ago(30)})
        await _extend(m, months=4)
        assert _near(_row(m).history_before, _ago(10))
    finally:
        _drop(m)


@pytest.mark.parametrize("synced_hours", [2.0, None])
async def test_extend_of_a_row_with_no_start(
        promoted, app_engine, synced_hours):  # noqa: F811
    _assert_non_priv(app_engine)
    synced = None if synced_hours is None else _now() - timedelta(hours=synced_hours)
    m = _box(promoted, promoted.org_b, since_days=None, synced=synced)
    connected = _now() - timedelta(hours=3)
    with m.admin.begin() as c:
        c.execute(text("UPDATE email_accounts SET created_at = :at "
                       "WHERE id = CAST(:a AS uuid)"), {"a": m.aid, "at": connected})
    try:
        await _extend(m, months=12)
        row = _row(m)
        # The catch-up watermark of the sweep: the last sync less the
        # margin, else the connect.
        want = connected if synced is None else synced - sched.CATCH_UP_MARGIN
        assert _near(row.history_before, want)
        assert row.import_reached_at is None and row.onboarding_done_at is not None
        assert _near(row.import_since, _ago(12 * DAYS_PER_MONTH))
        # Unsynced mail that lands now is not history.
        _seed(m, "unsynced", _now() - timedelta(minutes=30))
        assert await _ids(m, "AND " + import_window.history_sql("em")) == set()
        # Stop with no point reached gives the row no start again.
        assert (await _stop(m)).import_since is None
        assert _row(m).history_before == row.history_before
    finally:
        _drop(m)


async def test_an_extend_never_shrinks_a_row_with_no_start(
        promoted, app_engine):  # noqa: F811
    """Review item 5: a row with ``import_since`` NULL holds 180 days. An
    extend to 1 month answers 422 and writes nothing."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=None, synced=_ago(0.01))
    try:
        before = _row(m)
        for months in (1, 6):
            with pytest.raises(HTTPException) as caught:
                await _extend(m, months=months)
            assert caught.value.status_code == 422
        assert _row(m) == before
    finally:
        _drop(m)


async def test_a_paused_mailbox_stays_paused_after_an_extend(
        promoted, app_engine, _env):  # noqa: F811
    """Review item 4: the extend restarts no sync loop of a paused mailbox."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        with m.admin.begin() as c:
            c.execute(text("UPDATE email_accounts SET sync_enabled = false "
                           "WHERE id = CAST(:a AS uuid)"), {"a": m.aid})
        assert (await _extend(m, months=3)).import_phase == "history"
        assert _env == [], "no loop started"
        with m.admin.connect() as c:
            assert c.execute(text(
                "SELECT sync_enabled FROM email_accounts WHERE id = "
                "CAST(:a AS uuid)"), {"a": m.aid}).scalar_one() is False
    finally:
        _drop(m)


async def test_removal_ends_the_history_run(
        promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        await _extend(m, months=3)
        async with _as_member(m), core._tenant_session() as db:
            await storage.advance_import_since(db, m.aid, _ago(10))
        row = _row(m)
        assert row.import_phase == "done" and _near(row.import_since, _ago(10))
    finally:
        _drop(m)


async def test_a_removal_above_a_gap_keeps_the_history_run(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """HIST-4 (task 6928). The extend reached 60 days, and the member removes
    the mail before 120 days. The days between come in, the end is the date
    of the removal, and no removed mail comes back."""
    from gateway.routes.email.transport.storage import _remove_under_lock

    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    _seed(m, "stray", _ago(150))  # a mail that Load older brought in
    mail = {f"d-{d}": _ago(d) for d in range(35, 175, 10)}
    box = _Mailbox(mail)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 3)
    monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 3)
    try:
        await _extend(m, months=6)
        await _sync(m, monkeypatch, box)
        reached = _row(m).import_reached_at
        assert reached == mail["d-55"]
        cutoff = _ago(120)
        async with _as_member(m):
            removed, _ = await _remove_under_lock(m.aid, m.org, cutoff)
        row = _row(m)
        assert removed == 1 and row.import_phase == "history", "a gap is left"
        assert (row.import_since, row.import_reached_at) == (cutoff, reached)
        for _ in range(8):
            if _row(m).import_phase == "done":
                break
            await _sync(m, monkeypatch, box)
        row = _row(m)
        assert (row.import_phase, row.import_since) == ("done", cutoff)
        assert set(_stored(m)) == {p for p, at in mail.items() if at >= cutoff}
        with m.admin.connect() as c:
            assert c.execute(text(
                f"SELECT {import_window.history_cut_sql('ea')} FROM email_accounts ea "
                "WHERE ea.id = CAST(:a AS uuid)"), {"a": m.aid}).scalar_one() is False
    finally:
        _drop(m)


@pytest.mark.parametrize(("offset", "phase"), [(0, "history"), (1, "done"), (-1, "history")])
async def test_a_removal_after_the_reached_point_ends_the_run(
        promoted, app_engine, offset, phase):  # noqa: F811
    """At the exact point, mails of that second can still be unread."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        await _extend(m, months=6)
        point = _row(m).import_reached_at
        cutoff = point + timedelta(seconds=offset)
        async with _as_member(m), core._tenant_session() as db:
            await storage.advance_import_since(db, m.aid, cutoff)
        row = _row(m)
        assert (row.import_phase, row.import_since) == (phase, cutoff)
        assert row.import_reached_at == point
    finally:
        _drop(m)


@pytest.mark.parametrize("provider", ["gmail", "imap"])
@pytest.mark.parametrize("rest", [0, 3])
async def test_a_removal_at_a_second_that_a_share_left_open(
        promoted, app_engine, monkeypatch, gmail, provider, rest):  # noqa: F811
    """A share pauses inside the second S, and the member removes the mail
    before S. The rest of S comes in, no older mail does, and the run ends in
    one share, also when nothing is left of S."""
    from email_ingestion.providers.gmail import GmailProvider

    from tests.unit.test_email_imap_import import DatedImap
    from tests.unit.test_email_imap_import import _provider as imap_provider
    from tests.unit.test_gmail_import import _provider as gmail_provider

    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    second = _ago(60).replace(microsecond=0)
    kept = [_ago(40), _ago(50), _ago(55), *[second] * (1 + rest)]
    dates = [*kept, *[_ago(70 + d) for d in range(5)]]
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 2)
    monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 4)
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 4)
    for n, at in enumerate(dates):
        gmail.add(f"g-{n:03d}", at, "INBOX")
    server = DatedImap(sorted(dates))

    async def _signed_in() -> bool:
        return True

    def _make() -> Any:
        box = gmail_provider() if provider == "gmail" else imap_provider(server)
        box.authenticate = _signed_in
        return box

    try:
        with m.admin.begin() as c:
            c.execute(text("UPDATE email_accounts SET provider = :p "
                           "WHERE id = CAST(:a AS uuid)"), {"a": m.aid, "p": provider})
        await _extend(m, months=6)
        await _sync(m, monkeypatch, _make())
        row = _row(m)
        assert (row.import_phase, row.import_reached_at) == ("history", second)
        assert len(_stored(m)) == 4, "the share paused with S as its last mail"
        async with _as_member(m), core._tenant_session() as db:
            await storage.advance_import_since(db, m.aid, second)
        assert _row(m).import_phase == "history", "the rest of S can be unread"
        await _sync(m, monkeypatch, _make())
        row = _row(m)
        assert (row.import_phase, row.import_since) == ("done", second)
        assert len(_stored(m)) == len(kept), "the rest of S, and no older mail"
    finally:
        _drop(m)


async def test_a_removal_and_a_stop_before_the_first_batch_keep_a_start(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """HIST-4 and task 6934: nobody knows what a mailbox with no start holds, so
    its point is the day of the extend. A removal keeps the run, and a Stop
    then names the last sync before it (EM-T6i) and never NULL. With no Stop,
    the run reads from that day down to the removal."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=None, synced=_ago(0.01))
    near = _box(promoted, promoted.org_b, since_days=None, synced=_ago(0.01))
    try:
        for box, days in ((m, 300), (near, 100)):
            await _extend(box, months=12)
            assert _row(box).import_reached_at is None
            async with _as_member(box), core._tenant_session() as db:
                await storage.advance_import_since(db, box.aid, _ago(days))
        row = _row(m)
        assert row.import_phase == "history" and _near(row.import_since, _ago(300))
        assert row.import_reached_at == row.window_chosen_at
        await _stop(m)
        row = _row(m)
        assert row.import_phase == "done"
        assert row.import_since == row.import_reached_at == row.history_before
        await _sync(m, monkeypatch, _Mailbox({"old": _ago(170)}), deep=True)
        assert _stored(m) == {}, "the member stopped it"

        row = _row(near)
        assert row.import_phase == "history" and _near(row.import_since, _ago(100))
        assert row.import_reached_at == row.window_chosen_at
        await _sync(m=near, monkeypatch=monkeypatch, provider=_Mailbox(
            {"in": _ago(50), "gone": _ago(110)}))
        row = _row(near)
        assert row.import_phase == "done" and _near(row.import_since, _ago(100))
        assert set(_stored(near)) == {"in"}, "the held days are read again"
    finally:
        _drop(m, near)


async def test_resync_writes_no_progress_during_history(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """A Resync (a deep sync of a member act) in the phase ``history`` reads
    to ``import_since`` and writes no progress of the run."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        await _extend(m, months=6)
        before = _row(m)
        box = _Mailbox({"new": _ago(0.01), "old": _ago(100)})
        await _sync(m, monkeypatch, box, deep=True)
        after = _row(m)
        assert (after.import_phase, after.import_count, after.import_reached_at,
                after.initial_sync_done) == ("history", 0,
                                             before.import_reached_at, True)
        assert set(_stored(m)) == {"new", "old"}
        assert box.calls[0][0] == "import" and box.calls[0][2] is None
    finally:
        _drop(m)


async def test_reply_zero_skips_history(promoted, app_engine):  # noqa: F811
    """The Reply Zero backfill selects a new thread and leaves out a thread
    whose latest message is history, also with a rule older than the mark
    (replyzero ``_backfill_candidates_sql``)."""
    from gateway.routes.email.automation import replyzero

    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        with m.admin.begin() as c:
            c.execute(text(
                "INSERT INTO email_rules (account_id, name, enabled, created_at, "
                "organization_id) VALUES (CAST(:a AS uuid), 'r', true, :at, "
                "CAST(:o AS uuid))"), {"a": m.aid, "at": _ago(400), "o": m.org})
        _seed(m, "held", _ago(60))  # stored before the first extend
        await _extend(m, months=3)
        _seed(m, "hist", _ago(50))
        _seed(m, "new", _ago(0.01))
        async with _as_member(m), core._tenant_session() as db:
            rows = (await db.execute(text(replyzero._backfill_candidates_sql()),
                                     {"aid": m.aid})).fetchall()
        assert {r.thread_id for r in rows} == {"t-held", "t-new"}
    finally:
        _drop(m)
