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
6. A Resync whose import does not end keeps its cursor, and a failed folder
   list is no good sync (task 6952).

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
from acb_common.db import clear_tenant, release_tenant

pytest.importorskip("sqlalchemy")

import email_ingestion.providers.gmail as gmail_mod
import email_ingestion.scheduler as sched
from email_ingestion import storage
from email_ingestion.providers.gmail import GmailProvider
from gateway.routes.email.automation import runner
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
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
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _Store
from tests.unit.test_gmail_import import _provider as _gmail_provider
from tests.unit.test_gmail_import import gmail  # noqa: F401
from tests.unit.test_gmail_send_and_drafts import _as_member, _dsn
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


def _account(m: SimpleNamespace) -> Any:
    with m.admin.connect() as c:
        return c.execute(text(
            "SELECT last_synced_at, last_history_id, sync_error "
            "FROM email_accounts WHERE id = CAST(:a AS uuid)"),
            {"a": m.aid}).one()


def _synced(m: SimpleNamespace) -> datetime | None:
    return _account(m).last_synced_at


def _cursor(m: SimpleNamespace) -> str | None:
    return _account(m).last_history_id


def _note(m: SimpleNamespace) -> str | None:
    return _account(m).sync_error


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


def _history(monkeypatch: Any, gmail: Any, *, known: bool) -> list[str]:  # noqa: F811
    """The history of Gmail, and the ids that a sync asks it for. ``100`` is
    the stored cursor. Gmail still knows it, or answers 404. A new seed is
    always known, and nothing changed since."""
    asked: list[str] = []

    async def _page(_self: Any, _client: Any, params: dict[str, Any]) -> dict:
        start = params["startHistoryId"]
        asked.append(start)
        if start != "100":
            return {"historyId": "500"}
        if not known:
            raise gmail_mod._StaleCursor
        return {"historyId": "500", "history": [
            {"id": str(400 + n), "messagesAdded": [{"message": {"id": mid}}]}
            for n, mid in enumerate(gmail.mail) if mid != "g-0000"]}

    monkeypatch.setattr(GmailProvider, "_history_page", _page)
    return asked


async def _until_synced(m: SimpleNamespace, monkeypatch: Any,
                        make: Callable[[], Any]) -> None:
    """Loop cycles until the last good sync moves, 6 at most."""
    before = _synced(m)
    for _ in range(6):
        if _synced(m) != before:
            return
        await _sync(m, monkeypatch, make(), from_loop=True)
    raise AssertionError("the catch-up never ended")


@_PROVIDERS
async def test_a_member_act_after_a_short_pause_loses_no_mail(
        promoted, app_engine, monkeypatch, gmail, provider):  # noqa: F811
    """40 days with no sync, then Process past emails for 7 days. The act moves
    the last good sync, so the days 8 to 40 must come in now."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(40))
    pause = (38, 20, 8, 5, 1)
    try:
        make = _lost_sign_in(m, provider, gmail, _dates(50, *pause), held=1)
        await _sync(m, monkeypatch, make(), deep=True, since=_ago(7))
        # Outlook reads its newest page down to the floor, so it has day 50.
        assert set(_kept(m)) - {50} == set(pause), (
            "the range of the act cut the pause")
        assert _near(_synced(m), _now()) and _held(m) == set()
    finally:
        _drop(m)


@pytest.mark.parametrize(("start", "since", "want"), [
    (None, 7, 180), (30, 7, 30), (30, 100, 100)])
async def test_the_range_of_an_act_never_cuts_its_sweep(
        promoted, app_engine, monkeypatch, start, since, want):  # noqa: F811
    """The import takes the range of the act. The sweep takes the floor of a
    normal cycle, or the range of the act when that goes further back."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=start, synced=_ago(40))
    box = _Mailbox({"a": _ago(2)})
    try:
        await _sync(m, monkeypatch, box, deep=True, since=_ago(since))
        floors = {kind: at for kind, at, _ in box.calls}
        assert _near(floors["import"], _ago(since))
        assert _near(floors["sweep"], _ago(want))
    finally:
        _drop(m)


@pytest.mark.parametrize("provider", ["gmail", "imap"])
async def test_a_member_act_between_two_shares_loses_no_mail(
        promoted, app_engine, monkeypatch, gmail, provider):  # noqa: F811
    """The catch-up of 40 days runs in shares, and the act comes after the
    first share. Outlook reads its catch-up in one cycle."""
    _assert_non_priv(app_engine)
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 100)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(40))
    count = 250 if provider == "gmail" else 1200
    dates = [_ago(39 - n * 38 / count) for n in range(count)]
    try:
        make = _lost_sign_in(m, provider, gmail, [_ago(50), *dates], held=1)
        before = _synced(m)
        await _sync(m, monkeypatch, make(), from_loop=True)
        assert _synced(m) == before and len(_stored(m)) < count
        await _sync(m, monkeypatch, make(), deep=True, since=_ago(7))
        await _until_synced(m, monkeypatch, make)
        assert len(_stored(m)) == count, "mail of the pause is missing"
    finally:
        _drop(m)


@pytest.mark.parametrize("case", ["gmail-live", "gmail-stale", "outlook", "imap"])
async def test_a_plain_resync_after_a_long_pause_loses_no_mail(
        promoted, app_engine, monkeypatch, gmail, case):  # noqa: F811
    """The Resync asks for a cursor reset. Its import reads 180 days, so the
    sweep must read the rest. Gmail still knows the history id, or not."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    provider = case.split("-")[0]
    pause = (238, 200, 182, 90, 3)
    try:
        make = _lost_sign_in(m, provider, gmail, _dates(250, *pause), held=1)
        asked = _history(monkeypatch, gmail, known=case == "gmail-live")
        await _sync(m, monkeypatch, make(), deep=True, reset_cursor=True)
        assert _kept(m) == sorted(pause), "a part of the pause is missing"
        assert _near(_synced(m), _now())
        assert asked == (["100"] if provider == "gmail" else [])
        if provider == "gmail":
            assert _cursor(m) == "500"
    finally:
        _drop(m)


@pytest.mark.parametrize("provider", ["gmail", "imap"])
async def test_a_plain_resync_between_two_shares_loses_no_mail(
        promoted, app_engine, monkeypatch, gmail, provider):  # noqa: F811
    """The reset must not drop the point where the catch-up stands."""
    _assert_non_priv(app_engine)
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 100)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    count = 250 if provider == "gmail" else 1200
    dates = [_ago(239 - n * 238 / count) for n in range(count)]
    try:
        make = _lost_sign_in(m, provider, gmail, [_ago(250), *dates], held=1)
        _history(monkeypatch, gmail, known=False)
        before = _synced(m)
        await _sync(m, monkeypatch, make(), from_loop=True)
        first = _cursor(m)
        assert len(_stored(m)) < count
        await _sync(m, monkeypatch, make(), deep=True, reset_cursor=True)
        second = _cursor(m)
        if _synced(m) == before:
            await _until_synced(m, monkeypatch, make)
        old = sum(at < _ago(180) for at in dates)
        assert len(_stored(m)) == count, "mail of the pause is missing"
        assert len(_held(m)) == old > 0
        assert second != first, "the catch-up started again"
    finally:
        _drop(m)


async def test_a_plain_resync_after_a_short_pause_still_resets(
        promoted, app_engine, monkeypatch, gmail):  # noqa: F811
    """The import of the Resync covers the pause, so the cursor starts new."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(170))
    try:
        make = _lost_sign_in(m, "gmail", gmail, _dates(169, 3), held=0)
        asked = _history(monkeypatch, gmail, known=True)
        await _sync(m, monkeypatch, make(), deep=True, reset_cursor=True)
        assert asked == ["500"] and _kept(m) == [3, 169]
    finally:
        _drop(m)


# ── 6. A Resync whose import does not end (task 6952) ───────────────────────


def _cut_import(monkeypatch: Any, cls: Any, cut: str) -> None:
    """Make the next import of *cls* leave mail unread: its first request
    fails, the storage limit stops it after one mail, or it reaches its cap
    after one page of one mail."""
    if cut == "fails":
        async def _fails(_self: Any, *_a: Any, **_k: Any) -> Any:
            raise RuntimeError("the import did not answer")
            yield []

        monkeypatch.setattr(cls, "import_batches", _fails)
        return
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 1)
    if cut == "limit":
        monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1)
    else:
        monkeypatch.setattr(GmailProvider, "IMPORT_MAX_PAGES", 1)


async def _resync(m: SimpleNamespace, monkeypatch: Any, box: Any,
                  **kw: Any) -> dict:
    """A Resync as the route runs it, or the cycle of *kw*. Its result can
    hold an error."""
    from acb_llm import key_store

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: box)
    token = clear_tenant()
    try:
        async with tenant_engine_scope(_dsn(m.p)):
            return await sched._sync_account(
                m.aid, organization_id=m.org, **(kw or {
                    "deep": True, "if_busy": "skip", "reset_cursor": True}))
    finally:
        release_tenant(token)


@pytest.mark.parametrize("known", [True, False], ids=["live", "stale"])
@pytest.mark.parametrize("cut", ["fails", "limit", "capped"])
async def test_a_resync_whose_import_is_cut_loses_no_mail(
        promoted, app_engine, monkeypatch, gmail, cut, known):  # noqa: F811
    """The example of the task. 40 days with no sync, then a Resync whose
    import does not end. The mail of the 40 days still comes in, from the
    cursor or, when Gmail does not know it, from the last good sync."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(40))
    pause = (38, 20, 8, 5, 1)
    try:
        make = _lost_sign_in(m, "gmail", gmail, _dates(50, *pause), held=1)
        asked = _history(monkeypatch, gmail, known=known)
        _cut_import(monkeypatch, GmailProvider, cut)
        res = await _resync(m, monkeypatch, make())
        assert ("error" in res) == (cut == "fails"), res
        assert asked == ["100"], "the sweep did not read from the old cursor"
        assert set(_kept(m)) == set(pause), "mail of the pause is missing"
        assert _cursor(m) == "500" and _near(_synced(m), _now())
    finally:
        _drop(m)


async def test_a_cut_resync_of_imap_loses_no_mail(
        promoted, app_engine, monkeypatch, gmail):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(40))
    pause = (38, 20, 8, 5, 1)
    try:
        make = _lost_sign_in(m, "imap", gmail, _dates(50, *pause), held=1)
        box = make()
        _cut_import(monkeypatch, type(box), "fails")
        assert "error" in await _resync(m, monkeypatch, box)
        assert set(_kept(m)) == set(pause)
        assert _cursor(m) == "6:7"
    finally:
        _drop(m)


async def test_a_resync_that_dies_in_its_sweep_keeps_a_good_cursor(
        promoted, app_engine, monkeypatch, gmail):  # noqa: F811
    """The import failed, and then the sweep raises. The next loop cycle reads
    the pause from the cursor that stayed."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(40))
    pause = (38, 20, 8, 5, 1)
    try:
        make = _lost_sign_in(m, "gmail", gmail, _dates(50, *pause), held=1)
        _history(monkeypatch, gmail, known=True)

        async def _dies(*_a: Any, **_k: Any) -> Any:
            raise RuntimeError("the sweep did not answer")

        with monkeypatch.context() as mp:
            _cut_import(mp, GmailProvider, "fails")
            box = make()
            box.sync_messages = _dies  # type: ignore[method-assign]
            assert "error" in await _resync(m, mp, box)
        assert _cursor(m) == "100" and _kept(m) == []
        await _sync(m, monkeypatch, make(), from_loop=True)
        assert set(_kept(m)) == set(pause)
    finally:
        _drop(m)


async def test_a_failed_seed_of_a_resync_keeps_the_cursor(
        promoted, app_engine, monkeypatch, gmail):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(40))
    pause = (38, 20, 8, 5, 1)
    try:
        make = _lost_sign_in(m, "gmail", gmail, _dates(50, *pause), held=1)
        asked = _history(monkeypatch, gmail, known=True)

        async def _no_seed(_self: Any) -> Any:
            raise RuntimeError("the profile did not answer")

        monkeypatch.setattr(GmailProvider, "seed_cursor", _no_seed)
        await _resync(m, monkeypatch, make())
        assert asked == ["100"] and set(_kept(m)) == {50, *pause}
        assert _cursor(m) == "500"
    finally:
        _drop(m)


async def test_a_failed_folder_list_is_no_good_sync(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Outlook. The list of the user folders fails after a pause of 40 days.
    The last good sync stays, and the next cycle reads the folder."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(40))
    graph = _FakeGraph({"inbox": _dates(5), "u-1": _dates(38, 2)})
    try:
        before = _synced(m)
        broken = _outlook(graph, ("u-1",))
        broken.list_folders.side_effect = RuntimeError("no list")
        await _sync(m, monkeypatch, broken, from_loop=True)
        assert _synced(m) == before and _kept(m) == [5]
        assert _note(m) is not None and "your own folders" in _note(m)

        await _sync(m, monkeypatch, _outlook(graph, ("u-1",)), from_loop=True)
        assert set(_kept(m)) == {2, 5, 38}
        assert _near(_synced(m), _now()) and _note(m) is None
    finally:
        _drop(m)


async def test_a_resync_with_no_folder_list_says_so(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """The import ends as done only with each user folder."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(40))
    graph = _FakeGraph({"inbox": _dates(5), "u-1": _dates(38)})
    try:
        before = _synced(m)
        broken = _outlook(graph, ("u-1",))
        broken.list_folders.side_effect = RuntimeError("no list")
        res = await _resync(m, monkeypatch, broken)
        assert res["error"] == (
            "Outlook did not give the full list of your folders. "
            "Try again in a few minutes."), res
        assert _synced(m) == before and _kept(m) == [5]
    finally:
        _drop(m)


def test_a_cycle_that_resumes_soon_does_not_count():
    """It comes back after a minute, so six of them are no proof."""
    short = SimpleNamespace(catch_up_folders=[sched.USER_FOLDERS_NAME])
    full = SimpleNamespace(catch_up_folders=[])
    key = sched._lock_key("acc-count")
    try:
        sched._count_missing_folders("acc-count", short, counts=False)
        assert key not in sched._folder_list_misses
        sched._count_missing_folders("acc-count", short, counts=True)
        sched._count_missing_folders("acc-count", short, counts=False)
        assert sched._folder_list_misses[key] == 1
        sched._count_missing_folders("acc-count", full, counts=False)
        assert key not in sched._folder_list_misses
    finally:
        sched._folder_list_misses.pop(key, None)


async def test_a_give_up_of_the_inbox_lets_no_import_skip_a_folder(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """The loop gave up for another reason. The first failed folder list still
    stops the import."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300)
    _set(m, initial_sync_done=False, import_phase="importing",
         last_synced_at=None)
    key = sched._lock_key(m.aid)
    sched._catch_up_abandoned.add(key)
    try:
        box = _outlook(_FakeGraph({"inbox": _dates(5)}))
        box.list_folders.side_effect = RuntimeError("no list")
        res = await _resync(m, monkeypatch, box, from_loop=True)
        assert "full list of your folders" in res["error"]
        assert _row(m).import_phase != "done"
    finally:
        sched._catch_up_abandoned.discard(key)
        sched._folder_list_misses.pop(key, None)
        _drop(m)


async def test_a_folder_that_never_answers_does_not_stop_the_import_for_good(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """The first import waits for the list, and the loop counts its short
    cycles. After the give-up it reads the other folders and ends."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300)
    _set(m, initial_sync_done=False, import_phase="importing",
         last_synced_at=None)
    graph = _FakeGraph({"inbox": _dates(90, 5)})
    key = sched._lock_key(m.aid)
    try:
        def broken() -> Any:
            box = _outlook(graph)
            box.list_folders.side_effect = RuntimeError("no list")
            return box

        for _ in range(sched.CATCH_UP_MAX_MISSES):
            assert _row(m).import_phase != "done" and _synced(m) is None
            res = await _resync(m, monkeypatch, broken(), from_loop=True)
            assert "full list of your folders" in res["error"]
        await _sync(m, monkeypatch, broken(), from_loop=True)
        assert _row(m).import_phase == "done"
        assert set(_kept(m)) == {5, 90}
        await _sync(m, monkeypatch, _outlook(graph), from_loop=True)
        assert key not in sched._folder_list_misses
    finally:
        sched._catch_up_abandoned.discard(key)
        sched._folder_list_misses.pop(key, None)
        _drop(m)


@pytest.mark.parametrize("fault", ["select", "status"])
async def test_an_inbox_that_does_not_open_keeps_the_last_good_sync(
        promoted, app_engine, monkeypatch, fault):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=300, synced=_ago(240))
    pause = (238, 100, 3)
    server = DatedImap(_dates(250, *pause))
    try:
        _set(m, provider="imap", last_history_id="1:7")
        before = _synced(m)
        with monkeypatch.context() as broken:
            if fault == "select":
                broken.setattr(server, "refused", {"INBOX"})
            else:
                broken.setattr(server, "status", lambda *_a: ("NO", [b"busy"]))
            await _sync(m, monkeypatch, _imap_box(server), from_loop=True)
        assert _synced(m) == before, "a sweep that read nothing counted as good"
        assert _cursor(m) == "1:7" and "inbox" in (_note(m) or "")
        await _sync(m, monkeypatch, _imap_box(server), from_loop=True)
        assert _kept(m) == sorted(pause)
        assert _near(_synced(m), _now()) and _note(m) is None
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
