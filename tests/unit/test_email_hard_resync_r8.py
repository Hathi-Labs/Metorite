"""R8 for WS-17 EM-T6h (task 6919): a Hard resync loses no mail.

Spec: ``email_app_master_plan.md`` §10.4.7 (EM-T6h) and D-EM-84. Each act goes
through the route. The real SQL runs against the two-org catalog of
``test_h3_rls_promotion_rehearsal``, under FORCE RLS, as ``acb_app_h3rls``
(NOSUPERUSER, NOBYPASSRLS). The named providers run their real import and their
real sweep over a server in memory.

1. Nothing goes before the provider gave its first mail.
2. The delete and the state are one transaction.
3. The read goes on after a fault, a restart and a long lost sign-in, and it
   loses no mail of a pause.
4. What stays: older mail, drafts, undated mail, a folder that is not read.
5. The refusals.
6. The marks of history, the rule runs that wait, and the meter.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_hard_resync_r8.py -v -rs
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from email_ingestion import hard_resync, storage
from email_ingestion.import_window import history_sql
from email_ingestion.providers.gmail import GmailProvider
from email_ingestion.providers.imap import IMAPProvider
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import runner
from gateway.routes.email.transport import sync as sync_mod
from sqlalchemy import text

from tests.unit.test_email_history_extend_r8 import (
    _ago,
    _box,
    _drop,
    _env,  # noqa: F401  an autouse fixture: both flags on, no restart
    _ids,
    _Mailbox,
    _near,
    _now,
    _row,
    _seed,
    _stored,
    _sync,
)
from tests.unit.test_email_imap_import import DatedImap
from tests.unit.test_email_import_batches import _FakeGraph, _outlook
from tests.unit.test_email_import_from_choice_r8 import _kept, _remove
from tests.unit.test_email_import_true_start_r8 import _set
from tests.unit.test_email_long_pause_r8 import (
    _account,
    _dates,
    _imap_box,
    _resync,
    _synced,
)
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _Store
from tests.unit.test_gmail_import import _provider as _gmail_provider
from tests.unit.test_gmail_import import _refuse, gmail  # noqa: F401
from tests.unit.test_gmail_send_and_drafts import _as_member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_PROVIDERS = pytest.mark.parametrize("provider", ["gmail", "outlook", "imap"])


class _Box(_Mailbox):
    """The provider of ``_Mailbox``, with what a Hard resync asks it."""

    import_reads_all = False
    import_folders = frozenset({"inbox"})
    import_mailboxes = None

    def __init__(self, mail: dict[str, Any], *, signs_in: bool | None = True,
                 fails_at: int | None = None, **kw: Any) -> None:
        super().__init__(mail, **kw)
        self.signs_in, self.fails_at = signs_in, fails_at
        if fails_at is not None:
            self.before_batch = {fails_at: self._fail}

    async def _fail(self) -> None:
        raise ConnectionError("the connection dropped")

    async def authenticate(self) -> bool:
        if self.signs_in is None:
            raise ConnectionError("the connection dropped")
        return self.signs_in

    async def seed_cursor(self) -> str | None:
        return None


async def _hard(m: SimpleNamespace, monkeypatch: Any, provider: Any,
                who: Any = None) -> Any:
    """The route, as the member of *m* or as *who*."""
    from acb_llm import key_store

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
    async with _as_member(who or m):
        return await sync_mod.resync_account(
            m.aid, BackgroundTasks(), purge=True, user=(who or m).me)


async def _refused(m: SimpleNamespace, monkeypatch: Any, provider: Any,
                   status: int = 409, who: Any = None) -> str:
    with pytest.raises(HTTPException) as err:
        await _hard(m, monkeypatch, provider, who)
    assert err.value.status_code == status, err.value.detail
    return str(err.value.detail)


async def _loop(m: SimpleNamespace, monkeypatch: Any, make: Callable[[], Any],
                most: int = 12) -> int:
    """Loop cycles until the import ended. Returns their count."""
    for n in range(1, most + 1):
        await _sync(m, monkeypatch, make(), from_loop=True)
        row = _row(m)
        if row.initial_sync_done and row.import_phase == "done":
            return n
    raise AssertionError("the import never ended")


def _exec(m: SimpleNamespace, sql: str, **params: Any) -> Any:
    with m.admin.begin() as c:
        return c.execute(text(sql), {"a": m.aid, "o": m.org, **params})


def _put(m: SimpleNamespace, pid: str, at: Any, folder: str = "inbox") -> str:
    """One stored mail. Returns its row id."""
    return str(_exec(m, (
        "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
        "folder, subject, from_address, to_addresses, received_at, organization_id) "
        "VALUES (CAST(:a AS uuid), :p, :p, :f, 'S', '{}'::jsonb, '[]'::jsonb, "
        "CAST(:at AS timestamptz), CAST(:o AS uuid)) RETURNING id"),
        p=pid, f=folder, at=at).scalar_one())


def _mailbox_at(m: SimpleNamespace, provider: str, gmail: Any,  # noqa: F811
                dates: list[Any]) -> Callable[[], Any]:
    """The mailbox *m* with *dates* at *provider*, and a maker of its sign-in."""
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
    _set(m, provider="imap", last_history_id=None)
    return lambda: _imap_box(server)


async def _fill(m: SimpleNamespace, monkeypatch: Any, make: Callable[[], Any],
                synced: Any) -> None:
    """The first import, and then a last good sync at *synced*: each mail that
    came later is not here yet."""
    _set(m, initial_sync_done=False, import_phase=None)
    await _loop(m, monkeypatch, make)
    _exec(m, "DELETE FROM email_messages WHERE account_id = CAST(:a AS uuid) "
             "AND received_at > :at", at=synced)
    _set(m, last_synced_at=synced)


# ── 1. Before the first mail, nothing goes ──────────────────────────────────


@pytest.mark.parametrize(("fault", "says"), [
    ("signin", hard_resync.NO_SIGN_IN), ("signin-error", hard_resync.NO_ANSWER),
    ("first-read", hard_resync.NO_ANSWER), ("empty", hard_resync.NO_MAIL),
    ("no-folder", hard_resync.NO_MAIL)])
async def test_a_lost_sign_in_deletes_nothing(
        promoted, app_engine, monkeypatch, _env, fault, says):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    mail = {"a": _ago(5), "b": _ago(20)}
    box = _Box({} if fault == "empty" else mail,
               signs_in={"signin": False, "signin-error": None}.get(fault, True),
               fails_at=0 if fault == "first-read" else None)
    if fault == "no-folder":
        box.import_folders = frozenset()
    try:
        for pid, at in mail.items():
            _seed(m, pid, at)
        before = _row(m)
        assert await _refused(m, monkeypatch, box) == says
        assert set(_stored(m)) == set(mail), "the act deleted mail"
        assert _row(m) == before and _env == []
    finally:
        _drop(m)


# ── 2. One transaction ──────────────────────────────────────────────────────


@pytest.mark.parametrize("step", ["state", "meter"])
async def test_the_delete_and_the_state_are_one_transaction(
        promoted, app_engine, monkeypatch, step):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    _seed(m, "a", _ago(5))

    async def _fails(*_a: Any) -> None:
        raise RuntimeError("the database went away")

    if step == "state":
        monkeypatch.setattr(hard_resync, "_START_AGAIN", text("SELECT 1/0"))
    else:
        monkeypatch.setattr(storage, "measure_stored_bytes", _fails)
    try:
        before = _row(m)
        with pytest.raises(Exception, match=r"division by zero|went away"):
            await _hard(m, monkeypatch, _Box({"a": _ago(5)}))
        assert set(_stored(m)) == {"a"} and _row(m) == before
    finally:
        _drop(m)


# ── 3. The read goes on ─────────────────────────────────────────────────────


async def test_the_act_starts_the_loop_and_waits_for_no_read(
        promoted, app_engine, monkeypatch, _env):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    _seed(m, "a", _ago(5))
    try:
        res = await _hard(m, monkeypatch, _Box({"a": _ago(5)}))
        assert res["started"] is True and res["messages_synced"] is None
        assert _env == [m.aid] and _stored(m) == {}
        row = _row(m)
        assert row.initial_sync_done is False and row.import_phase is None
        assert row.import_reached_at is None and row.import_count is None
    finally:
        _drop(m)


@pytest.mark.parametrize("stop", ["error", "restart", "signin-60-days"])
async def test_a_hard_resync_resumes(
        promoted, app_engine, monkeypatch, stop):  # noqa: F811
    """The read stops after its first batch. All the mail comes back."""
    _assert_non_priv(app_engine)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 3)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(0.01))
    mail = {f"m-{d}": _ago(d) for d in range(5, 295, 20)}
    try:
        for pid, at in mail.items():
            _seed(m, pid, at)
        _set(m, created_at=_ago(290))
        await _hard(m, monkeypatch, _Box(mail))
        broken = _Box(mail, fails_at=1)
        with pytest.raises(AssertionError, match=r"ConnectionError|dropped"):
            await _sync(m, monkeypatch, broken, from_loop=True)
        assert 0 < len(_stored(m)) < len(mail)
        if stop == "restart":
            _set(m, sync_status="syncing")
        if stop == "signin-60-days":
            # The act and its first batch were 60 days ago. New mail came since.
            _exec(m, "DELETE FROM email_messages WHERE account_id = CAST(:a AS uuid)")
            for day in (65, 85, 105):
                _seed(m, f"m-{day}", mail[f"m-{day}"])
            _set(m, last_synced_at=_ago(60), history_set_at=_ago(60),
                 history_before=_ago(60.1), import_reached_at=mail["m-105"])
        await _loop(m, monkeypatch, lambda: _Box(mail))
        stored = _stored(m)
        assert set(stored) == set(mail) and set(stored.values()) == {1}
    finally:
        _drop(m)


@pytest.mark.parametrize("start", [300, None])
@pytest.mark.parametrize("gap", [40, 240])
@_PROVIDERS
async def test_a_hard_resync_after_a_pause_loses_no_mail(
        promoted, app_engine, monkeypatch, gmail, provider, gap, start):  # noqa: F811
    """No sync for 40 or for 240 days. The act is the first thing after it, and
    the first cycle moves the last good sync to now."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=start, synced=_ago(0.01))
    held = (gap + 5, gap + 30)
    pause = tuple(d for d in (238, 200, 182, 170, 90, 39, 20, 3) if d < gap)
    try:
        _set(m, created_at=_ago(320))
        make = _mailbox_at(m, provider, gmail, _dates(*held, *pause))
        for n, d in enumerate(held):
            _put(m, str(n + 1) if provider == "imap" else f"held-{n}", _dates(d)[0])
        _set(m, last_synced_at=_ago(gap))
        await _hard(m, monkeypatch, make())
        gmail.stale_history = False  # the new cursor is fresh
        await _loop(m, monkeypatch, make)
        kept = _kept(m)
        assert set(kept) >= set(pause), "a part of the pause is missing"
        assert set(kept) >= set(held), "older mail is gone"
        assert _near(_synced(m), _now())
        await _sync(m, monkeypatch, make(), from_loop=True)
        assert set(_kept(m)) == set(kept)
    finally:
        _drop(m)


@_PROVIDERS
async def test_a_lost_sign_in_between_two_shares_loses_no_mail(
        promoted, app_engine, monkeypatch, gmail, provider):  # noqa: F811
    """The act after a pause of 240 days, one share, and then no sign-in for a
    while. The last good sync says "now" already, so only the point of the
    import knows what is missing."""
    _assert_non_priv(app_engine)
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 40)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 20)
    monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 40)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    dates = [_ago(238 - n * 1.5) for n in range(150)]
    try:
        _set(m, created_at=_ago(320))
        make = _mailbox_at(m, provider, gmail, dates)
        await _hard(m, monkeypatch, make())
        gmail.stale_history = False
        await _sync(m, monkeypatch, make(), from_loop=True)
        lost = make()

        async def _no() -> bool:
            return False

        lost.authenticate = _no
        with pytest.raises(AssertionError):
            await _sync(m, monkeypatch, lost, from_loop=True)
        await _loop(m, monkeypatch, make)
        assert len(_stored(m)) == len(dates)
    finally:
        _drop(m)


@_PROVIDERS
async def test_mail_that_was_here_comes_back_once(
        promoted, app_engine, monkeypatch, gmail, provider):  # noqa: F811
    """The rows of a real import go, and the same mails come back."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=100, synced=_ago(0.01))
    days = (90, 60, 30, 10, 2)
    try:
        make = _mailbox_at(m, provider, gmail, _dates(*days))
        await _fill(m, monkeypatch, make, _ago(0.01))
        first = _stored(m)
        assert _kept(m) == sorted(days)
        marker = _exec(m, "SELECT MAX(created_at) FROM email_messages WHERE "
                          "account_id = CAST(:a AS uuid)").scalar_one()
        await _hard(m, monkeypatch, make())
        assert _stored(m) == {}
        # The new cursor of Gmail is from before the delete.
        assert _account(m).last_history_id == ("500" if provider == "gmail" else None)
        gmail.stale_history = False
        await _loop(m, monkeypatch, make)
        assert _stored(m) == first
        assert _exec(m, "SELECT MIN(created_at) FROM email_messages WHERE account_id "
                        "= CAST(:a AS uuid)").scalar_one() > marker
        if provider == "gmail":
            assert _account(m).last_history_id == "500"
    finally:
        _drop(m)


@pytest.mark.parametrize("order", ["same", "new"])
async def test_a_rebuilt_imap_folder_brings_no_mail_twice(
        promoted, app_engine, monkeypatch, order):  # noqa: F811
    """The server built INBOX again before the act, so each mail has a new UID.
    The mail that went comes back once. Only the mail that stayed, here the one
    of the last hour, gets a second row: the sync knows a mail by its UID
    (task 6952)."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=170, synced=_ago(0.01))
    server = DatedImap([*_dates(*range(160, 1, -4)), _ago(0.02)])
    try:
        _set(m, provider="imap", last_history_id=None, initial_sync_done=False,
             import_phase=None)
        await _loop(m, monkeypatch, lambda: _imap_box(server))
        assert len(_stored(m)) == 41
        if order == "new":
            server.renumber()
        else:
            server.boxes["INBOX"] = {
                u + 1000: at for u, at in server.boxes["INBOX"].items()}
            server.validity += 1
        await _hard(m, monkeypatch, _imap_box(server))
        assert len(_stored(m)) == 1, "only the mail of the last hour stays"
        await _loop(m, monkeypatch, lambda: _imap_box(server))
        await _sync(m, monkeypatch, _imap_box(server), from_loop=True)
        counts = [n for (n,) in _exec(m, (
            "SELECT COUNT(*) FROM email_messages WHERE account_id = CAST(:a AS uuid) "
            "GROUP BY received_at ORDER BY received_at")).all()]
        assert counts == [1] * 40 + [2]
    finally:
        _drop(m)


async def test_new_mail_lands_between_two_shares_and_a_second_click_is_refused(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 3)
    monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 3)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    other = _box(promoted, promoted.org_a, synced=_ago(0.01))
    box = _Box({f"m-{d}": _ago(d) for d in range(2, 26, 2)})
    try:
        for pid, at in box.mail.items():
            _seed(m, pid, at)
            _seed(other, pid, at)
        await _hard(m, monkeypatch, box)
        with pytest.raises(AssertionError):
            await _sync(m, monkeypatch, _Box(box.mail, fails_at=1), from_loop=True)
        assert await _refused(m, monkeypatch, box) == hard_resync.STILL_IMPORTS
        box.mail["fresh"] = _now()
        await _sync(m, monkeypatch, box, from_loop=True)
        assert _row(m).initial_sync_done is False and "fresh" in _stored(m)
        await _loop(m, monkeypatch, lambda: box)
        assert set(_stored(m)) == set(box.mail)
        assert set(_stored(other)) == set(box.mail) - {"fresh"}
        assert _row(other).history_before is None
    finally:
        _drop(m, other)


# ── 4. What stays ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("start", [30, None])
async def test_mail_before_the_start_stays(
        promoted, app_engine, monkeypatch, start):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=start, synced=_ago(0.01))
    # A mail of the first day of the range stays too: the edge of the filter.
    ages = [2, 25, 60, 150, 200, 390, (start or 180) - 0.5]
    mail = {f"m-{d}": _ago(d) for d in ages}
    try:
        for pid, at in mail.items():
            _seed(m, pid, at)
        await _hard(m, monkeypatch, _Box(mail))
        old = {f"m-{d}" for d in ages if d > (start or 180) - 1}
        assert set(_stored(m)) == old
        row = _row(m)
        assert _near(row.import_since, _ago(start or 180))
        assert (row.onboarding_done_at is not None) is (start is None)
        await _loop(m, monkeypatch, lambda: _Box(mail))
        assert set(_stored(m)) == set(mail)
    finally:
        _drop(m)


async def test_a_removal_of_older_mail_stays_done(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(0.01))
    mail = {"in": _ago(20), "gone": _ago(80)}
    try:
        _seed(m, "in", mail["in"])
        await _remove(m, _ago(50))
        await _hard(m, monkeypatch, _Box(mail))
        await _loop(m, monkeypatch, lambda: _Box(mail))
        assert set(_stored(m)) == {"in"}
    finally:
        _drop(m)


async def test_drafts_undated_mail_and_the_last_hour_stay(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        draft = _put(m, "draft", _ago(3), "drafts")
        _put(m, "upper", _ago(3), "Drafts")
        _put(m, "undated", None)
        _put(m, "last-hour", _ago(0.02))
        _put(m, "goes", _ago(3), "INBOX")
        _exec(m, (
            "INSERT INTO email_scheduled_sends (organization_id, account_id, "
            "draft_id, owner_email, send_at, expect, subject) VALUES (CAST(:o AS "
            "uuid), CAST(:a AS uuid), CAST(:d AS uuid), :w, now() + interval "
            "'1 day', '{}'::jsonb, 'S')"), d=draft, w=m.owner)
        box = _Box({"goes": _ago(3)})
        box.import_reads_all = True  # as Gmail does, so no folder name helps
        await _hard(m, monkeypatch, box)
        assert set(_stored(m)) == {"draft", "upper", "undated", "last-hour"}
        sends = _exec(m, "SELECT status, draft_id::text AS draft FROM "
                         "email_scheduled_sends WHERE account_id = CAST(:a AS uuid)").one()
        assert tuple(sends) == ("queued", draft)
    finally:
        _drop(m)


class _Threads(_Box):
    """A provider whose mail names its folder and its thread."""

    def __init__(self, mail: dict[str, tuple[Any, str, str]], *, reads_all: bool) -> None:
        super().__init__({pid: at for pid, (at, _, _) in mail.items()})
        self.places = {pid: (folder, thread) for pid, (_, folder, thread) in mail.items()}
        self.import_reads_all = reads_all
        self.import_folders = frozenset(
            () if reads_all else {folder for folder, _ in self.places.values()})

    def _placed(self, msgs: list[Any]) -> list[Any]:
        for msg in msgs:
            msg.folder, msg.thread_id = self.places[msg.provider_message_id]
        return msgs

    async def import_batches(self, **kw: Any) -> Any:
        async for batch in super().import_batches(**kw):
            yield self._placed(batch)

    async def sync_messages(self, **kw: Any) -> Any:
        res = await super().sync_messages(**kw)
        self._placed(res.messages)
        return res


@pytest.mark.parametrize("reads_all", [False, True], ids=["by-folder", "one-list"])
async def test_a_discarded_draft_stays_and_its_thread_still_needs_a_reply(
        promoted, app_engine, monkeypatch, reads_all):  # noqa: F811
    """A discard on Outlook moves the draft to the trash. Only ``draft_kind``
    says that the row is no mail, and no read brings it back. Without it, the
    row is the newest mail of the thread, and the backfill files the thread. A
    trashed mail, with no ``draft_kind``, goes and comes back."""
    from gateway.routes.email.automation import replyzero

    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    mail = {"ask": (_ago(5), "inbox", "t-ask"), "draft": (_ago(4), "trash", "t-ask"),
            "filed": (_ago(6), "archive", "t-filed"),
            "binned": (_ago(6), "trash", "t-binned")}
    try:
        ids = {pid: _put(m, pid, at, folder) for pid, (at, folder, _) in mail.items()}
        for pid, (_, _, thread) in mail.items():
            _exec(m, "UPDATE email_messages SET thread_id = :t WHERE id = CAST(:i AS uuid)",
                  t=thread, i=ids[pid])
        _exec(m, "UPDATE email_messages SET draft_kind = 'reply' WHERE id = CAST(:i AS uuid)",
              i=ids["draft"])
        for thread, pid in (("t-ask", "ask"), ("t-filed", "filed")):
            _exec(m, (
                "INSERT INTO email_thread_status (account_id, thread_id, status, "
                "last_message_id, last_message_at, reason, classified_at, "
                "organization_id) VALUES (CAST(:a AS uuid), :t, 'NEEDS_REPLY', "
                "CAST(:i AS uuid), CAST(:at AS timestamptz), 'Asks', "
                "CAST(:at AS timestamptz), CAST(:o AS uuid))"),
                t=thread, i=ids[pid], at=mail[pid][0])

        await _hard(m, monkeypatch, _Threads(mail, reads_all=reads_all))
        assert set(_stored(m)) == {"draft"}
        await _loop(m, monkeypatch, lambda: _Threads(mail, reads_all=reads_all))
        assert _stored(m) == dict.fromkeys(mail, 1), "a mail is missing or came twice"
        kept = _exec(m, "SELECT id::text AS id, folder, draft_kind FROM email_messages "
                        "WHERE account_id = CAST(:a AS uuid) "
                        "AND provider_message_id = 'draft'").one()
        assert tuple(kept) == (ids["draft"], "trash", "reply")

        async with _as_member(m):
            await replyzero._maybe_classify_threads(m.aid)
        status = dict(_exec(m, "SELECT thread_id, status FROM email_thread_status "
                               "WHERE account_id = CAST(:a AS uuid)").tuples().all())
        # The filed thread proves that the backfill ran.
        assert status["t-filed"] == "FYI"
        assert status["t-ask"] == "NEEDS_REPLY"
    finally:
        _exec(m, "DELETE FROM email_thread_status WHERE account_id = CAST(:a AS uuid)")
        _drop(m)


async def test_imap_mail_of_a_folder_that_is_not_read_stays(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    server = DatedImap(_dates(5), Sent=_dates(6), Projects=_dates(7))
    server.flags["Sent"] = "\\Sent"
    try:
        _set(m, provider="imap")
        for pid, folder in (("901", "inbox"), ("Sent:902", "sent"),
                            ("Projects:903", "Projects"), ("Trash:904", "trash")):
            _put(m, pid, _ago(8), folder)
        await _hard(m, monkeypatch, _imap_box(server))
        assert set(_stored(m)) == {"Projects:903", "Trash:904"}
    finally:
        _drop(m)


async def test_imap_mail_of_another_sent_folder_stays(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """The Sent folder of the server was another one before. The rows of both
    say ``sent``, and only the id names the mailbox. The import reads the one
    with the flag, so the mail of the other one stays. So does each row whose
    id and folder do not name the same mailbox."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    server = DatedImap(_dates(5), **{"Sent": _dates(6), "Sent Items": _dates(8)})
    server.flags["Sent"] = "\\Sent"
    unsure = {"Sent Items:1": "sent", "sent:7": "sent", "77": "sent",
              "Sent:78": "inbox", "Sent:x": "sent", "odd": "inbox",
              "Sent:9:1": "sent"}
    try:
        _set(m, provider="imap")
        _put(m, "1", _ago(5))
        _put(m, "Sent:1", _ago(6), "sent")
        for pid, folder in unsure.items():
            _put(m, pid, _ago(8), folder)
        await _hard(m, monkeypatch, _imap_box(server))
        assert set(_stored(m)) == set(unsure)
        await _loop(m, monkeypatch, lambda: _imap_box(server))
        assert set(_stored(m)) == set(unsure) | {"1", "Sent:1"}
    finally:
        _drop(m)


#: The answers of a refused SELECT. Another import skips the folder on each
#: one after the first.
_REFUSED_SENT = pytest.mark.parametrize("answer", [
    b"[INUSE] Mailbox is busy", b"[SERVERBUG] Internal error", b"[LIMIT] Too many",
    b"Mailbox did not open"], ids=["inuse", "serverbug", "limit", "no-code"])


@_REFUSED_SENT
async def test_a_sent_folder_that_does_not_open_deletes_nothing(
        promoted, app_engine, monkeypatch, answer):  # noqa: F811
    """The server refuses Sent. The act must not go on with the Inbox alone,
    because the import would end with no Sent mail."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    server = DatedImap(_dates(5), Sent=_dates(6))
    server.flags["Sent"] = "\\Sent"
    server.refused, server.refusal = {"Sent"}, answer
    try:
        _set(m, provider="imap")
        _put(m, "1", _ago(5))
        _put(m, "Sent:1", _ago(6), "sent")
        before = _row(m)
        assert await _refused(m, monkeypatch, _imap_box(server)) == hard_resync.NO_ANSWER
        assert set(_stored(m)) == {"1", "Sent:1"} and _row(m) == before
    finally:
        _drop(m)


@pytest.mark.parametrize("before", [0, 1])
@_REFUSED_SENT
async def test_sent_mail_comes_back_after_a_refusal(
        promoted, app_engine, monkeypatch, answer, before):  # noqa: F811
    """The act deleted the Sent mail. Then Sent does not open in one share, the
    first or the second one. The share fails, the point stays, and the next
    share reads the Sent mail above it too."""
    _assert_non_priv(app_engine)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 2)
    monkeypatch.setattr(IMAPProvider, "IMPORT_CYCLE_MAILS", 2)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(0.01))
    server = DatedImap(_dates(4, 9, 30), Sent=_dates(3, 8, 12, 40))
    server.flags["Sent"] = "\\Sent"
    held = {f"{box}{uid}": at for name, box in (("INBOX", ""), ("Sent", "Sent:"))
            for uid, at in server.boxes[name].items()}
    try:
        _set(m, provider="imap")
        for pid, at in held.items():
            _put(m, pid, at, "sent" if pid.startswith("Sent") else "inbox")
        await _hard(m, monkeypatch, _imap_box(server))
        assert _stored(m) == {}
        for _ in range(before):
            await _sync(m, monkeypatch, _imap_box(server), from_loop=True)
        point = _row(m).import_reached_at
        server.refused, server.refusal = {"Sent"}, answer
        res = await _resync(m, monkeypatch, _imap_box(server), from_loop=True)
        assert "Cannot select the sent folder" in res.get("error", ""), res
        row = _row(m)
        assert row.import_reached_at == point and not row.initial_sync_done
        server.refused = set()
        await _loop(m, monkeypatch, lambda: _imap_box(server))
        assert set(_stored(m)) == set(held)
    finally:
        _drop(m)


async def test_gmail_mail_comes_back_after_a_lost_sign_in_in_a_page(
        promoted, app_engine, monkeypatch, gmail):  # noqa: F811
    """The act deleted the mail. In the next share, one mail of a page answers
    401, and the others answer. The page fails, and all its mail comes back."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        make = _mailbox_at(m, "gmail", gmail, _dates(5, 9, 20))
        for pid, raw in gmail.mail.items():
            _put(m, pid, datetime.fromtimestamp(int(raw["internalDate"]) / 1000, UTC))
        await _hard(m, monkeypatch, make())
        gmail.stale_history = False
        assert _stored(m) == {}
        gmail.answers["g-0001"] = [_refuse(401)]
        res = await _resync(m, monkeypatch, make(), from_loop=True)
        assert "error" in res and not _row(m).initial_sync_done, res
        del gmail.answers["g-0001"]
        await _loop(m, monkeypatch, make)
        assert set(_stored(m)) == set(gmail.mail)
    finally:
        _drop(m)


async def test_outlook_mail_of_a_folder_that_is_not_read_stays(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """A folder of the member that holds mail is read again. One that is gone
    (404), one that is empty, a system folder with no mail, and one that has
    the name of a system folder keep their mail."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    graph = _FakeGraph({"inbox": _dates(5), "archive": _dates(6), "own": _dates(7),
                        "empty": []})
    box = _outlook(graph, ("own", "empty", "gone"))
    listed = await box.list_folders()
    # A folder of the member with the name of the Archive. No sweep reads it.
    twin = type(listed[0])(provider_folder_id="twin", name="Archive", type="user")
    box.list_folders.return_value = [*listed, twin]
    try:
        for folder in ("inbox", "archive", "Folder own", "Folder empty",
                       "Folder gone", "sent", "Never heard of"):
            _put(m, f"old-{folder}", _ago(8), folder)
        await _hard(m, monkeypatch, box)
        assert set(_stored(m)) == {
            "old-archive", "old-Folder empty", "old-Folder gone", "old-sent",
            "old-Never heard of"}
    finally:
        _drop(m)


@pytest.mark.parametrize("status", [500, 429])
async def test_an_outlook_folder_that_fails_now_deletes_nothing(
        promoted, app_engine, monkeypatch, status):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    graph = _FakeGraph({"inbox": _dates(5), "own": _dates(7)},
                       fail={("own", n): status for n in range(1, 9)})
    box = _outlook(graph, ("own",))
    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    try:
        _put(m, "old", _ago(8))
        assert await _refused(m, monkeypatch, box) == hard_resync.NO_ANSWER
        box.list_folders.side_effect = ConnectionError("no folder list")
        graph.fail = {}
        assert await _refused(m, monkeypatch, box) == hard_resync.NO_ANSWER
        assert set(_stored(m)) == {"old"}
    finally:
        _drop(m)


@pytest.mark.parametrize("fault", ["list", "subtree"])
async def test_the_read_never_ends_without_a_folder_that_lost_its_mail(
        promoted, app_engine, monkeypatch, fault):  # noqa: F811
    """The act read the folder and deleted its mail. Then the folder list fails
    for more cycles than the give-up of EM-T6j. The import waits, and the mail
    comes back when the list answers. An old count gives no pass."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(0.01))
    graph = _FakeGraph({"inbox": _dates(5, 90), "own": _dates(7, 120)})
    key = sched._lock_key(m.aid)
    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    try:
        for day, folder in ((5, "inbox"), (90, "inbox"), (7, "Folder own"),
                            (120, "Folder own")):
            _put(m, f"old-{day}", _dates(day)[0], folder)
        sched._folder_list_misses[key] = sched.CATCH_UP_MAX_MISSES
        await _hard(m, monkeypatch, _outlook(graph, ("own",)))
        assert _kept(m) == []
        graph.mail["inbox"].insert(0, ("fresh", _now()))
        for _ in range(sched.CATCH_UP_MAX_MISSES + 2):
            box = _outlook(graph)
            if fault == "list":
                box.list_folders.side_effect = ConnectionError("no list")
            else:
                box._folder_list_failures = [503]
            res = await _resync(m, monkeypatch, box, from_loop=True)
            assert "full list of your folders" in res["error"]
            row = _row(m)
            assert row.import_phase != "done" and not row.initial_sync_done
        assert sched._folder_list_misses[key] >= sched.CATCH_UP_MAX_MISSES
        assert set(_stored(m)) == {"fresh"}, "new mail waits for the import"
        await _loop(m, monkeypatch, lambda: _outlook(graph, ("own",)))
        assert set(_kept(m)) >= {5, 7, 90, 120}
        assert key not in sched._folder_list_misses
    finally:
        sched._catch_up_abandoned.discard(key)
        sched._folder_list_misses.pop(key, None)
        _drop(m)


async def _no_sleep(*_a: Any) -> None:
    return None


# ── 5. The refusals ─────────────────────────────────────────────────────────


_REFUSALS = {
    "sync-off": ({"sync_enabled": False}, hard_resync.PAUSED),
    "importing": ({"initial_sync_done": False, "import_phase": "importing"},
                  hard_resync.STILL_IMPORTS),
    "not-started": ({"initial_sync_done": False, "import_phase": None},
                    hard_resync.STILL_IMPORTS),
    "extend": ({"import_phase": "history"}, hard_resync.STILL_IMPORTS),
    "limit": ({"import_phase": "limit"}, hard_resync.STILL_IMPORTS),
    "full": ({"stored_bytes": 10 ** 15}, hard_resync.FULL),
}


@pytest.mark.parametrize("case", [*_REFUSALS, "long-pause", "busy"])
async def test_a_hard_resync_is_refused(
        promoted, app_engine, monkeypatch, case):  # noqa: F811
    """The confirm shows the same reason, and the provider hears nothing."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    box = _Box({"a": _ago(5)})
    cols, says = _REFUSALS.get(case, ({}, hard_resync.BUSY))
    if case == "long-pause":
        # 12 months were chosen, and the flag of the choice went off.
        cols, says = {"last_synced_at": _ago(240), "import_since": _ago(360),
                      "created_at": _ago(1), "window_chosen_at": None}, \
            hard_resync.LONG_PAUSE
        monkeypatch.setattr(hard_resync.window_policy, "window_max_days",
                            lambda _row: 180)
    monkeypatch.setattr(hard_resync, "LOCK_WAIT_SECS", 0.05)
    try:
        _seed(m, "a", _ago(5))
        if cols:
            _set(m, **cols)
        before = _row(m)
        async with _as_member(m):
            seen = await sync_mod.hard_resync_preview(m.aid, user=m.me)
        if case == "busy":
            assert seen.allowed is True
            async with sched.hold_mailbox(m.aid, wait_secs=1):
                assert await _refused(m, monkeypatch, box) == says
        else:
            assert (seen.allowed, seen.reason) == (False, says)
            assert await _refused(m, monkeypatch, box) == says
        assert box.calls == [] and set(_stored(m)) == {"a"} and _row(m) == before
    finally:
        _drop(m)


async def test_a_change_during_the_first_read_is_refused(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """The act asks again on the locked row, right before the delete."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    _seed(m, "a", _ago(5))

    async def _off() -> None:
        _set(m, sync_enabled=False)

    try:
        assert await _refused(m, monkeypatch, _Box(
            {"a": _ago(5)}, before_batch={0: _off})) == hard_resync.PAUSED
        assert set(_stored(m)) == {"a"}
    finally:
        _drop(m)


async def test_only_a_member_who_manages_the_mailbox_can(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    from acb_common import get_settings
    monkeypatch.setattr(get_settings(), "email_shared_mailbox", True, raising=False)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    sender = _box(promoted, promoted.org_b)
    stranger = _box(promoted, promoted.org_a)
    try:
        _seed(m, "a", _ago(5))
        _set(m, shared_since=_now())
        _exec(m, "INSERT INTO email_mailbox_grants (organization_id, account_id, "
                 "subject, level, created_by) VALUES (CAST(:o AS uuid), "
                 "CAST(:a AS uuid), :s, 'send', 'x@x.test')", s=sender.owner)
        for who in (sender, stranger):
            await _refused(m, monkeypatch, _Box({"a": _ago(5)}), 404, who)
            async with _as_member(who):
                with pytest.raises(HTTPException) as err:
                    await sync_mod.hard_resync_preview(m.aid, user=who.me)
            assert err.value.status_code == 404
        assert set(_stored(m)) == {"a"}
        with m.admin.connect() as c:
            row = c.execute(text("SELECT * FROM email_accounts WHERE id = "
                                 "CAST(:a AS uuid)"), {"a": m.aid}).one()
        assert "for each person who uses it" in " ".join(hard_resync.confirm_lines(row))
    finally:
        _exec(m, "DELETE FROM email_mailbox_grants WHERE account_id = CAST(:a AS uuid)")
        _drop(m, sender, stranger)


async def test_the_confirm_says_what_goes_and_what_stays(
        promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        _set(m, provider="imap")
        async with _as_member(m):
            seen = await sync_mod.hard_resync_preview(m.aid, user=m.me)
        start = _row(m).import_since
        said = " ".join(seen.lines)
        assert seen.allowed and seen.reason is None
        for words in (f"since {start.day} {start:%B %Y}", "hours", "drafts",
                      "scheduled mail", "snoozes", "labels", "AI credits",
                      "Only the Inbox and Sent",
                      "Mail that you moved out of the Inbox or Sent in another mail "
                      "app also goes, and it does not come back here."):
            assert words in said, words
        assert "each person" not in said
        assert seen.lines[0] == f"Mailbox: {m.owner}"
        for provider in ("gmail", "microsoft"):
            _set(m, provider=provider)
            async with _as_member(m):
                seen = await sync_mod.hard_resync_preview(m.aid, user=m.me)
            assert "moved out" not in " ".join(seen.lines)
    finally:
        _drop(m)


def test_no_refusal_speaks_for_an_earlier_act() -> None:
    """A slow act can delete after its request ended. The next request then
    meets a refusal, so the refusal speaks for itself only."""
    for name in ("PAUSED", "STILL_IMPORTS", "FULL", "LONG_PAUSE", "BUSY", "NO_SIGN_IN",
                 "NO_ANSWER", "NO_MAIL"):
        said = getattr(hard_resync, name)
        assert "This request deleted nothing." in said, name
        assert "Nothing was deleted" not in said, name


# ── 6. The marks, the runs that wait, and the meter ─────────────────────────


async def test_mail_that_comes_back_runs_no_rule(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """A pause of 240 days. The mail that was here is history, and so is the
    mail of the pause that is older than 180 days. The rest runs the rules."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    mail = {"held": _ago(250), "old": _ago(200), "mid": _ago(170), "week": _ago(7)}
    taken: list[str] = []

    async def _spy(_db, _aid, r, _email, **_kw):
        taken.append(r.provider_message_id)
        raise runner.LLMUnavailable("no model call in this test")

    try:
        _set(m, created_at=_ago(320))
        _seed(m, "held", mail["held"])
        _exec(m, (
            "INSERT INTO email_rules (account_id, name, instructions, enabled, "
            "created_at, organization_id) VALUES (CAST(:a AS uuid), 'r', 'r', "
            "true, :at, CAST(:o AS uuid))"), at=_ago(290))
        await _hard(m, monkeypatch, _Box(mail))
        await _loop(m, monkeypatch, lambda: _Box(mail))
        assert set(_stored(m)) == set(mail)
        assert await _ids(m, "AND " + history_sql("em")) == {"held", "old"}
        monkeypatch.setattr(runner, "read_classification", _spy)
        async with _as_member(m):
            await runner._run_rules_job(m.aid, 50, True, runner._SCHEDULER)
        assert set(taken) == {"mid", "week"}
    finally:
        _drop(m)


@pytest.mark.parametrize("before", [None, 2])
async def test_the_act_keeps_a_later_mark(
        promoted, app_engine, monkeypatch, before):  # noqa: F811
    """An earlier extend set the mark. It never moves back."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(10))
    try:
        _seed(m, "a", _ago(15))
        if before is not None:
            _set(m, history_before=_ago(before), history_set_at=_ago(9))
        await _hard(m, monkeypatch, _Box({"a": _ago(15)}))
        row = _row(m)
        want = _ago(10) - sched.CATCH_UP_MARGIN if before is None else _ago(before)
        assert _near(row.history_before, want)
        assert _near(row.history_set_at, _now() if before is None else _ago(9))
    finally:
        _drop(m)


async def test_a_rule_run_that_waits_closes_with_its_mail(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        goes, stays = _put(m, "goes", _ago(5)), _put(m, "stays", _ago(60))
        for mail_id, status in ((goes, "PENDING"), (goes, "APPLIED"), (stays, "PENDING")):
            _exec(m, "INSERT INTO email_executed_rules (account_id, message_id, "
                     "provider_message_id, status, organization_id) VALUES (CAST(:a AS "
                     "uuid), CAST(:mail AS uuid), :p, :s, CAST(:o AS uuid))",
                  mail=mail_id, p="goes" if mail_id == goes else "stays", s=status)
        await _hard(m, monkeypatch, _Box({"goes": _ago(5)}))
        runs = _exec(m, "SELECT provider_message_id, status, message_id IS NULL "
                        "FROM email_executed_rules WHERE account_id = CAST(:a AS uuid) "
                        "ORDER BY 1, 2").all()
        assert [tuple(r) for r in runs] == [
            ("goes", "APPLIED", True), ("goes", "SKIPPED", True),
            ("stays", "PENDING", False)]
    finally:
        _exec(m, "DELETE FROM email_executed_rules WHERE account_id = CAST(:a AS uuid)")
        _drop(m)


async def test_the_meter_falls_with_the_mail(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """A mailbox near its limit. An old meter would stop the read at once."""
    _assert_non_priv(app_engine)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 1)
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 10 ** 6)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    mail = {f"m-{d}": _ago(d) for d in (3, 4, 5, 6)}
    try:
        for pid, at in mail.items():
            _seed(m, pid, at)
        _set(m, stored_bytes=10 ** 6 - 1)
        await _hard(m, monkeypatch, _Box(mail))
        left = _exec(m, "SELECT stored_bytes FROM email_accounts WHERE id = "
                        "CAST(:a AS uuid)").scalar_one()
        assert left is not None and left < 10 ** 5
        await _loop(m, monkeypatch, lambda: _Box(mail))
        assert set(_stored(m)) == set(mail)
    finally:
        _drop(m)


async def test_a_big_mailbox_goes_in_time(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """The request waits for the delete, and the web app waits 30 seconds."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, synced=_ago(0.01))
    try:
        _exec(m, (
            "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
            "folder, subject, body_text, from_address, to_addresses, received_at, "
            "organization_id) SELECT CAST(:a AS uuid), 'b-' || n, 't-' || n, 'inbox', "
            "'S', repeat(md5(n::text), 60), '{}'::jsonb, '[]'::jsonb, "
            "now() - interval '2 days' - n * interval '1 minute', CAST(:o AS uuid) "
            "FROM generate_series(1, 20000) n"))
        began = _now()
        await _hard(m, monkeypatch, _Box({"b-1": _ago(3)}))
        spent = _now() - began
        print(f"20,000 mails went in {spent.total_seconds():.1f} s")
        assert _stored(m) == {} and spent < timedelta(seconds=30)
    finally:
        _drop(m)


def test_core_is_the_session_seam_of_the_route() -> None:
    """The route opens its reads through the one tenant session."""
    assert sync_mod._tenant_session is core._tenant_session
