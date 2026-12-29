"""WS-17 HIST-2 — the mail history of a mailbox (task 5263), hermetic half.

Spec: ``project-docs/specs/email_app_master_plan.md`` §14.4.5b. Owner
decision D-EM-74. The SQL half is ``test_email_history_extend_r8.py`` (R8).

R7 fences named here:

* The extend refuses a start that is not earlier, a start past the bound,
  and a busy or full mailbox.
* The PATCH with ``import_months`` and the POST call one function.
* With ``EMAIL_HISTORY_EXTEND`` off, both routes answer 404, the PATCH
  writes the range of today, and the scheduler runs no history share.
* The history run reads newest first from the old start, in shares, for
  IMAP, Gmail and Outlook. It marks no invite and learns no label.
* New mail syncs between the shares, above ``history_before``.
* The extend restarts the sync loop.
* One predicate, ``import_window.history_sql``, with no second copy.
* The migration is expand-only.
"""
from __future__ import annotations

import ast
import re
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_auth.roles import UserContext, UserRole
from acb_common.settings import get_settings
from email_ingestion import import_window, window_policy
from email_ingestion.import_window import CEILING_DAYS, DAYS_PER_MONTH
from fastapi import HTTPException
from gateway.routes.email import mailbox_access
from gateway.routes.email.transport import accounts, import_history

from tests.unit.test_email_imap_import import DatedImap, _daily, _provider
from tests.unit.test_email_import_batches import _FakeGraph, _interleaved, _outlook
from tests.unit.test_email_import_floor import _fake_sessions, _Recorder, _Store
from tests.unit.test_gmail_import import _provider as _gmail_provider
from tests.unit.test_gmail_import import gmail  # noqa: F401  (a fixture)

REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = REPO / "infra/postgres"
ME = UserContext(email="m@hist-2.test", role=UserRole.EMPLOYEE,
                 organization_id="00000000-0000-0000-0000-0000000000a1")
AID = "a0000000-0000-4000-8000-000000000002"


def _now() -> datetime:
    return datetime.now(UTC)


def _PROOF() -> import_history.OwnerProof:  # noqa: N802 — reads as a constant
    """The owner proof that a handler builds."""
    return import_history.owner_proof(
        mailbox_access.mailbox_predicate(uid="uid", level="manage"))


@pytest.fixture()
def history_flag(monkeypatch: pytest.MonkeyPatch):
    def _set(on: bool) -> None:
        monkeypatch.setattr(get_settings(), "email_history_extend", on, raising=False)
    _set(True)
    return _set


# ── 1. The checks of the extend ─────────────────────────────────────────────


def _owned(**over: Any) -> SimpleNamespace:
    row = {"import_since": _now() - timedelta(days=30), "initial_sync_done": True,
           "import_phase": "done", "stored_bytes": 0, "window_chosen_at": None}
    row.update(over)
    return SimpleNamespace(**row)


@pytest.mark.parametrize("days", [30, 10, 0])
def test_extend_refuses_a_start_that_is_not_earlier(days: int) -> None:
    row = _owned()
    start = row.import_since + timedelta(days=days)
    with pytest.raises(HTTPException) as caught:
        import_history._check_state(row, start, _now())
    assert caught.value.status_code == 422
    import_history._check_state(row, row.import_since - timedelta(days=1), _now())


@pytest.mark.parametrize("days", [30, 120, CEILING_DAYS])
def test_extend_never_shrinks_a_row_with_no_start(days: int) -> None:
    """A row with ``import_since`` NULL holds 180 days already (``sync_floor``
    with no start). A start inside that floor answers 422 (review item 5)."""
    now = _now()
    row = _owned(import_since=None)
    with pytest.raises(HTTPException) as caught:
        import_history._check_state(row, now - timedelta(days=days), now)
    assert caught.value.status_code == 422
    import_history._check_state(row, now - timedelta(days=CEILING_DAYS + 1), now)
    assert import_history.current_start(row, now) == now - timedelta(days=CEILING_DAYS)


def test_extend_binds_the_window(monkeypatch) -> None:
    now = _now()
    monkeypatch.setattr(window_policy, "window_max_days", lambda _row: CEILING_DAYS)
    import_history._check_bound(now - timedelta(days=CEILING_DAYS), now)
    with pytest.raises(HTTPException) as past_bound:
        import_history._check_bound(now - timedelta(days=CEILING_DAYS + 1), now)
    assert past_bound.value.status_code == 409
    with pytest.raises(HTTPException) as too_old:
        import_history._check_bound(now - timedelta(days=731), now)
    assert too_old.value.status_code == 422
    monkeypatch.setattr(window_policy, "window_max_days", lambda _row: 730)
    import_history._check_bound(now - timedelta(days=12 * DAYS_PER_MONTH), now)


@pytest.mark.parametrize(("months", "since"), [
    (None, None), (3, date(2026, 1, 1)), (0, None), (25, None), (True, None)])
def test_the_start_has_one_shape(months, since) -> None:
    with pytest.raises(HTTPException) as caught:
        import_history._start_of(months, since, _now())
    assert caught.value.status_code == 422


def test_a_start_in_the_future_is_refused() -> None:
    with pytest.raises(HTTPException) as caught:
        import_history._start_of(None, (_now() + timedelta(days=2)).date(), _now())
    assert caught.value.status_code == 422


@pytest.mark.parametrize("over", [
    {"initial_sync_done": False, "import_phase": None},
    {"import_phase": "awaiting_range"},
    {"import_phase": "limit"},
    {"import_phase": "history"},
    {"stored_bytes": 10**15},
])
def test_extend_refuses_a_busy_or_full_mailbox(over) -> None:
    row = _owned(**over)
    with pytest.raises(HTTPException) as caught:
        import_history._check_state(row, row.import_since - timedelta(days=30), _now())
    assert caught.value.status_code == 409


async def test_extend_refuses_a_mailbox_that_a_sync_holds(monkeypatch, history_flag) -> None:
    row = _owned()

    class _Db:
        async def execute(self, *_a, **_k):
            return SimpleNamespace(fetchone=lambda: row)

    @asynccontextmanager
    async def _session(*_a, **_k):
        yield _Db()

    @asynccontextmanager
    async def _busy(_aid, *, wait_secs):
        raise sched.MailboxBusy(_aid)
        yield  # pragma: no cover

    monkeypatch.setattr(import_history, "_tenant_session", _session)
    monkeypatch.setattr(sched, "hold_mailbox", _busy)
    with pytest.raises(HTTPException) as caught:
        await import_history.extend_window(AID, ME.email, ME.organization_id,
        owned=_PROOF(), months=3)
    assert caught.value.status_code == 409


# ── 2. One function, the flag, and the restart ──────────────────────────────


def test_patch_import_months_calls_the_extend_function() -> None:
    src = (REPO / "apps/services/gateway/gateway/routes/email/transport/"
           "accounts.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fns = {n.name: n for n in tree.body if isinstance(n, ast.AsyncFunctionDef)}

    def _calls(name: str) -> set[str]:
        return {c.func.id for c in ast.walk(fns[name]) if isinstance(c, ast.Call)
                and isinstance(c.func, ast.Name)}

    assert "_extend_if_on" in _calls("update_account")
    assert "extend_window" in _calls("_extend_if_on")
    route = ast.parse(
        (REPO / "apps/services/gateway/gateway/routes/email/transport/"
         "import_history.py").read_text(encoding="utf-8"))
    ext = next(n for n in route.body if isinstance(n, ast.AsyncFunctionDef)
               and n.name == "extend_import")
    assert "extend_window" in {c.func.id for c in ast.walk(ext)
                               if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}


async def test_patch_with_the_flag_on_extends(monkeypatch, history_flag) -> None:
    seen: list[dict] = []

    async def _check(aid, owner):
        return aid, None

    async def _extend(aid, owner, org, *, owned, months=None, since=None):
        assert owned == _PROOF()
        seen.append({"aid": aid, "owner": owner, "org": org, "months": months})
        raise HTTPException(status_code=418, detail="stop here")

    monkeypatch.setattr(accounts, "_check_import_range", _check)
    monkeypatch.setattr(import_history, "extend_window", _extend)
    with pytest.raises(HTTPException) as caught:
        await accounts.update_account(
            AID, accounts.AccountUpdateModel(import_months=3), user=ME)
    assert caught.value.status_code == 418
    assert seen == [{"aid": AID, "owner": ME.email, "org": ME.organization_id,
                     "months": 3}]


async def test_flag_off_keeps_the_behaviour_of_today(monkeypatch, history_flag) -> None:
    history_flag(False)
    for call in (import_history.extend_import(
                     AID, import_history.ExtendRequest(months=3), user=ME),
                 import_history.stop_import(AID, user=ME)):
        with pytest.raises(HTTPException) as caught:
            await call
        assert caught.value.status_code == 404
    # The PATCH keeps the range clauses of today.
    clauses, params = accounts._account_set_clauses(
        accounts.AccountUpdateModel(import_months=3))
    assert "initial_sync_done = false" in clauses and "import_since" in params
    # A row in the phase ``history`` runs no history share.
    provider = await _cycle(monkeypatch, phase="history")
    assert [c for c in provider.calls if c.get("import")] == []


def _extend_db(monkeypatch, answers: list[Any]) -> list[tuple[str, str | None]]:
    """A session that answers each read in turn, and a recorded restart."""
    it = iter(answers)

    class _Db:
        async def execute(self, *_a, **_k):
            got = next(it)
            return SimpleNamespace(fetchone=lambda: got)

    @asynccontextmanager
    async def _session(*_a, **_k):
        yield _Db()

    restarted: list[tuple[str, str | None]] = []

    async def _refresh(aid, *, organization_id=None):
        restarted.append((aid, organization_id))

    monkeypatch.setattr(import_history, "_tenant_session", _session)
    monkeypatch.setattr(sched, "refresh_account_sync", _refresh)
    return restarted


def _written(row: SimpleNamespace, sync_enabled: bool = True) -> SimpleNamespace:
    """The row that the guarded UPDATE returns, under the lock."""
    return SimpleNamespace(id=AID, import_since=_now(), import_phase="history",
                           import_reached_at=row.import_since, import_count=0,
                           sync_enabled=sync_enabled)


async def test_extend_restarts_the_sync_loop(monkeypatch, history_flag) -> None:
    row = _owned()
    restarted = _extend_db(monkeypatch, [row, _written(row)])
    state = await import_history.extend_window(
        AID, ME.email, ME.organization_id,
        owned=_PROOF(), months=3)
    assert state.import_phase == "history"
    assert restarted == [(AID, ME.organization_id)]


async def test_a_paused_mailbox_stays_paused_after_an_extend(
        monkeypatch, history_flag) -> None:
    row = _owned()
    restarted = _extend_db(monkeypatch, [row, _written(row, sync_enabled=False)])
    await import_history.extend_window(AID, ME.email, ME.organization_id,
        owned=_PROOF(), months=3)
    assert restarted == [], "an extend never starts a paused mailbox"


@pytest.mark.parametrize("returned", [True, False])
async def test_the_restart_follows_the_value_that_the_update_returned(
        monkeypatch, history_flag, returned) -> None:
    """Review race: a pause can commit between the read and the lock. The
    restart reads ``sync_enabled`` from the UPDATE, never from the read."""
    row = SimpleNamespace(**{k: v for k, v in vars(_owned()).items()
                             if k != "sync_enabled"})
    restarted = _extend_db(monkeypatch, [row, _written(row, sync_enabled=returned)])
    await import_history.extend_window(AID, ME.email, ME.organization_id,
        owned=_PROOF(), months=3)
    assert bool(restarted) is returned


@pytest.mark.parametrize(("again", "status", "detail"), [
    ({"import_phase": "history"}, 409, import_history.OPEN_RUN_DETAIL),
    # Another extend moved the start earlier than this one.
    ({"import_since": _now() - timedelta(days=120)}, 422,
     import_history.NOT_EARLIER_DETAIL),
    ({}, 409, import_history.CHANGED_DETAIL),
])
async def test_a_row_that_changed_under_the_lock_names_the_case(
        monkeypatch, history_flag, again, status, detail) -> None:
    """Review item 6: the guarded UPDATE found no row. The answer comes from
    the checks on the row as it is now."""
    restarted = _extend_db(monkeypatch, [_owned(), None, _owned(**again)])
    with pytest.raises(HTTPException) as caught:
        await import_history.extend_window(
            AID, ME.email, ME.organization_id,
        owned=_PROOF(), months=3)
    assert (caught.value.status_code, caught.value.detail) == (status, detail)
    assert restarted == []


# ── 3. The history run (each provider) ──────────────────────────────────────


class _Meter:
    full_meters = 0

    def __init__(self, fits: int) -> None:
        self.fits = fits

    async def before_write(self, _db, _pids) -> None:
        return None

    async def after_write(self, _db, _pids) -> int:
        self.fits -= 1
        return 10**15 if self.fits < 0 else 0


async def _history(monkeypatch, provider: Any, *, floor: datetime,
                   reached: datetime | None, count: int = 0, fits: int = 10**6,
                   rows: int = 1) -> tuple[list[Any], list[tuple[str, dict]], dict]:
    """Run one share of the history run on a fake session."""
    written: list[Any] = []
    log: list[tuple[str, dict]] = []

    class _Db:
        async def execute(self, stmt, params=None):
            log.append((" ".join(str(stmt).split()), dict(params or {})))
            return SimpleNamespace(rowcount=rows)

    @asynccontextmanager
    async def _session(_org=None):
        yield _Db()

    async def _write(_db, _aid, batch, _floor, **kw):
        log.append(("write", kw))
        written.extend(batch)
        return batch, 0, 0

    monkeypatch.setattr(sched, "tenant_session", _session)
    monkeypatch.setattr(sched, "_write_messages", _write)
    monkeypatch.setattr(sched.storage, "ImportMeter", lambda _aid: _Meter(fits))
    monkeypatch.setattr(sched.mail_invites, "wanted", lambda _org: True)
    tally: dict[str, Any] = {"written": 0, "limit": False}
    row = SimpleNamespace(import_reached_at=reached, import_count=count)
    await sched._run_import("org", AID, provider, row, floor=floor,
                            progress=False, tally=tally, history=True)
    return written, log, tally


def _assert_history_writes(log: list[tuple[str, dict]]) -> None:
    sql = [s for s, _ in log if s != "write"]
    assert all("import_phase = 'history'" in s for s in sql), sql
    assert not any("initial_sync_done" in s or "'counting'" in s
                   or "'importing'" in s for s in sql)
    assert all(kw.get("mark_invites") is False for s, kw in log if s == "write")


async def test_history_run_reads_newest_first_and_resumes(monkeypatch) -> None:
    """IMAP: the date import of task 5225 below the old start."""
    server = DatedImap(_daily(150))
    old_start = _now() - timedelta(days=30)
    floor = _now() - timedelta(days=120)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 20)
    monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 40)
    first, log, tally = await _history(monkeypatch, _provider(server),
                                       floor=floor, reached=old_start)
    assert tally.get("paused") is True and len(first) == 40
    dates = [m.received_at for m in first]
    assert dates == sorted(dates, reverse=True) and max(dates) <= old_start
    _assert_history_writes(log)
    assert not any("'done'" in s for s, _ in log), "a paused share does not end"
    reached = [p["reached"] for s, p in log if "reached" in p][-1]
    counts = [p["count"] for s, p in log if "count" in p]
    assert reached == min(dates) and counts == [20, 40]

    got = list(first)
    for _share in range(5):
        rest, log, tally = await _history(monkeypatch, _provider(server),
                                          floor=floor, reached=reached,
                                          count=len(got))
        got += rest
        _assert_history_writes(log)
        if not tally.get("paused"):
            break
        reached = [p["reached"] for s, p in log if "reached" in p][-1]
    want = {at for at in server.boxes["INBOX"].values() if floor <= at <= old_start}
    assert {m.received_at for m in got} == want
    assert any("SET import_phase = 'done'" in s for s, _ in log)


async def test_history_run_on_gmail_reads_below_the_old_start(
        monkeypatch, gmail) -> None:  # noqa: F811
    old_start = datetime(2026, 9, 1, 12, tzinfo=UTC)
    floor = old_start - timedelta(days=60)
    gmail.add("new", old_start + timedelta(days=3), "INBOX")
    gmail.add("at_start", old_start, "INBOX")
    gmail.add("older", old_start - timedelta(days=20), "INBOX")
    gmail.add("past_floor", floor - timedelta(days=1), "INBOX")
    got, log, _ = await _history(monkeypatch, _gmail_provider(),
                                 floor=floor, reached=old_start)
    assert [m.provider_message_id for m in got] == ["at_start", "older"]
    [params] = gmail.lists
    assert params["q"] == [f"after:{int(floor.timestamp())} "
                           f"before:{int(old_start.timestamp()) + 1}"]
    _assert_history_writes(log)


async def test_history_run_on_outlook_reads_below_the_old_start(monkeypatch) -> None:
    t0 = datetime(2026, 10, 2, 12, tzinfo=UTC)
    graph = _FakeGraph(_interleaved(t0, 6, ("inbox", "sentitems")), page_size=3)
    old_start = t0 - timedelta(minutes=7 * 4)
    floor = t0 - timedelta(minutes=7 * 9)
    got, log, _ = await _history(monkeypatch, _outlook(graph),
                                 floor=floor, reached=old_start)
    dates = [m.received_at for m in got]
    assert dates and dates == sorted(dates, reverse=True)
    assert floor <= min(dates) and max(dates) <= old_start
    assert len(dates) == 6, "from the old start down to the floor"
    _assert_history_writes(log)


async def test_stop_ends_the_share_and_rolls_the_batch_back(monkeypatch) -> None:
    server = DatedImap(_daily(60))
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 10)
    _, log, tally = await _history(
        monkeypatch, _provider(server), floor=_now() - timedelta(days=50),
        reached=_now() - timedelta(days=5), rows=0)
    assert tally.get("ended") is True
    assert sum(1 for s, _ in log if s == "write") == 1, "no batch after the end"
    assert not any("SET import_phase = 'done'" in s for s, _ in log)


async def test_history_run_ends_at_the_storage_limit(monkeypatch) -> None:
    server = DatedImap(_daily(60))
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 10)
    _, log, tally = await _history(
        monkeypatch, _provider(server), floor=_now() - timedelta(days=50),
        reached=_now() - timedelta(days=5), fits=1)
    assert tally["limit"] is True
    ends = [s for s, _ in log if "'done'" in s]
    assert ends == [" ".join(str(sched._HISTORY_CUT).split())]
    assert import_window.cut_start_sql() in ends[0]
    from gateway.routes.email.transport import import_history

    assert import_window.cut_start_sql() in import_history._STOP_SQL, "one owner"
    assert not any("'limit'" in s for s, _ in log)


# ── 4. The cycle: a share, then the sweep of new mail ───────────────────────


async def _cycle(monkeypatch, *, phase: str, history_before: datetime | None = None,
                 messages: list | None = None) -> _Recorder:
    from acb_llm import key_store

    provider = _Recorder(messages)

    async def _noop(*_a, **_k):
        return None

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
    monkeypatch.setattr(sched, "upsert_message", _noop)
    monkeypatch.setattr(sched, "run_label_learn_hook", _noop)
    row = SimpleNamespace(
        id="log-1", provider="microsoft", credentials_encrypted="x",
        last_history_id="h", sync_interval_secs=300, initial_sync_done=True,
        import_since=_now() - timedelta(days=90), import_phase=phase,
        import_reached_at=_now() - timedelta(days=30), import_count=0,
        window_chosen_at=None, history_before=history_before)
    monkeypatch.setattr(sched, "tenant_session", _fake_sessions(row))
    res = await sched._sync_account(AID, organization_id=ME.organization_id)
    assert "error" not in res, res
    return provider


async def test_new_mail_syncs_between_history_shares(monkeypatch, history_flag) -> None:
    mark = _now() - timedelta(days=30)
    provider = await _cycle(monkeypatch, phase="history", history_before=mark)
    kinds = ["import" if c.get("import") else "sweep" for c in provider.calls]
    assert kinds == ["import", "sweep"], "a share, then the new mail"
    share, sweep = provider.calls
    assert abs((share["since"] - (_now() - timedelta(days=90))).total_seconds()) < 60
    assert abs((share["until"] - mark).total_seconds()) < 1
    assert sweep["since"] == mark, "the sweep stays above the old start"


async def test_sweep_floor_stops_at_history_before(monkeypatch, history_flag) -> None:
    mark = _now() - timedelta(days=30)
    provider = await _cycle(monkeypatch, phase="done", history_before=mark)
    assert [c["since"] for c in provider.calls] == [mark]
    assert import_window.sweep_floor(mark - timedelta(days=1), None) == mark - timedelta(days=1)
    assert import_window.sweep_floor(mark + timedelta(days=1), mark) == mark + timedelta(days=1)


async def test_history_run_marks_no_invite_and_learns_no_label(monkeypatch) -> None:
    server = DatedImap(_daily(20))
    _, log, _ = await _history(monkeypatch, _provider(server),
                               floor=_now() - timedelta(days=15),
                               reached=_now() - timedelta(days=2))
    writes = [kw for s, kw in log if s == "write"]
    assert writes and all(kw.get("mark_invites") is False for kw in writes)
    assert not any(kw.get("learn_labels") for kw in writes)


# ── 5. One predicate, and the migration ─────────────────────────────────────


#: The only code that may name ``history_before`` or ``history_set_at``:
#: (file, top-level definition). Comments and docstrings do not count.
_HISTORY_COLUMN_OWNERS = {
    ("apps/services/email_ingestion/email_ingestion/hard_resync.py", "_ROW"),
    ("apps/services/email_ingestion/email_ingestion/hard_resync.py", "_START_AGAIN"),
    ("apps/services/email_ingestion/email_ingestion/hard_resync.py", "plan_of"),
    ("apps/services/email_ingestion/email_ingestion/import_window.py", "cut_start_sql"),
    ("apps/services/email_ingestion/email_ingestion/import_window.py", "history_cut_sql"),
    ("apps/services/email_ingestion/email_ingestion/import_window.py", "history_sql"),
    ("apps/services/email_ingestion/email_ingestion/import_window.py", "sweep_floor"),
    ("apps/services/email_ingestion/email_ingestion/scheduler.py", "_ACCOUNT_ROW"),
    ("apps/services/email_ingestion/email_ingestion/scheduler.py", "_sync_cycle"),
    ("apps/services/email_ingestion/email_ingestion/scheduler.py", "_waits_for_folders"),
    ("apps/services/gateway/gateway/routes/email/transport/import_history.py",
     "_EXTEND_SQL"),
}
_HISTORY_COLUMNS = ("history_before", "history_set_at")


def _top_name(node: ast.stmt) -> str:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return node.name
    targets = (node.targets if isinstance(node, ast.Assign)
               else [node.target] if isinstance(node, ast.AnnAssign) else [])
    names = [t.id for t in targets if isinstance(t, ast.Name)]
    return names[0] if names else f"<line {node.lineno}>"


def history_column_sites(path: Path, root: Path = REPO) -> set[tuple[str, str]]:
    """Each (file, top-level definition) whose code names a history column.
    A docstring, a bare string statement and a comment are not code."""
    text_ = path.read_text(encoding="utf-8")
    if not any(c in text_ for c in _HISTORY_COLUMNS):
        return set()
    tree = ast.parse(text_)
    skip = {id(n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    rel = str(path.relative_to(root))
    sites: set[tuple[str, str]] = set()
    for top in tree.body:
        for n in ast.walk(top):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                word = id(n) not in skip and n.value
            elif isinstance(n, ast.Name):
                word = n.id
            elif isinstance(n, ast.Attribute):
                word = n.attr
            elif isinstance(n, ast.arg):
                word = n.arg
            else:
                continue
            if word and any(c in word for c in _HISTORY_COLUMNS):
                sites.add((rel, _top_name(top)))
    return sites


def _all_history_column_sites() -> set[tuple[str, str]]:
    sites: set[tuple[str, str]] = set()
    for root in (REPO / "apps", REPO / "packages"):
        for p in root.rglob("*.py"):
            parts = set(p.relative_to(REPO).parts)
            if parts & {"tests", "node_modules", ".venv", "__pycache__"}:
                continue
            sites |= history_column_sites(p)
    return sites


def test_history_predicate_has_one_owner() -> None:
    """Only ``import_window.history_sql`` holds the predicate (§14.4.5b).

    No code in ``apps/`` or ``packages/`` names ``history_before`` or
    ``history_set_at``, except the predicate, ``sweep_floor``, the row read
    and the sweep call of the scheduler, the write of the extend, and the Hard
    resync, which marks the mail that it reads again as history (EM-T6h).
    ``scheduler._waits_for_folders`` reads the mark to know the open import of
    a Hard resync. It is no predicate of a mail.
    Each consumer calls ``history_sql``."""
    sites = _all_history_column_sites()
    assert sites == _HISTORY_COLUMN_OWNERS, sorted(sites ^ _HISTORY_COLUMN_OWNERS)
    pred = import_window.history_sql("em")
    assert "em.received_at < hist_ea.history_before" in pred
    assert "em.created_at >= hist_ea.history_set_at" in pred
    with pytest.raises(ValueError):
        import_window.history_sql("em; DROP")
    for path, alias in _HISTORY_CONSUMERS:
        src = (REPO / path).read_text(encoding="utf-8")
        assert re.search(rf"""history_sql\(["']{alias}["']\)""", src), path


#: Each consumer of the history predicate, and the alias that it passes
#: (§14.4.5b). HIST-2 wired the first two, HIST-2b the next three, and
#: HIST-2c the follow-up scan.
_HISTORY_CONSUMERS = (
    ("apps/services/gateway/gateway/routes/email/automation/runner.py", "em"),
    ("apps/services/gateway/gateway/routes/email/automation/replyzero.py", "l"),
    ("apps/services/gateway/gateway/routes/email/automation/cleanup.py", "em"),
    ("apps/services/gateway/gateway/routes/email/automation/senders.py", "em"),
    ("apps/services/gateway/gateway/routes/crm/auto_lead.py", "email_messages"),
    # HIST-2c (task 5400): the follow-up scan reads the latest message.
    ("apps/services/gateway/gateway/routes/email/automation/followups.py", "em"),
)


def _keywords(fn: Any, callee: str) -> list[dict[str, Any]]:
    """The keywords of each call of ``callee`` inside ``fn``, as values."""
    import inspect
    import textwrap

    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    return [{k.arg: getattr(k.value, "value", k.value) for k in c.keywords}
            for c in ast.walk(tree) if isinstance(c, ast.Call)
            and getattr(c.func, "id", getattr(c.func, "attr", None)) == callee]


def test_the_sync_hook_marks_its_runs_automatic() -> None:
    """HIST-2b: the sync hook is the one automatic caller. It passes
    ``obey_auto_run=True`` to the sweep and ``automatic=True`` to the sender
    categories, so both skip history. Each run that the member starts, and
    "Clean older mail", passes neither, so it reaches history."""
    from gateway.routes.email import scheduler_hooks
    from gateway.routes.email.automation import cleanup, senders

    hook = scheduler_hooks.process_new_mail.__wrapped__
    assert _keywords(hook, "sweep_uncategorized") == [
        {"owner": "scheduler", "dry_run": False, "max_apply": 100,
         "obey_auto_run": True}]
    assert _keywords(hook, "_categorize_senders_job") == [{"automatic": True}]
    for fn in (cleanup._sweep_job, cleanup._backfill_and_clean_job,
               cleanup.auto_categorize_inbox):
        calls = _keywords(fn, "sweep_uncategorized")
        assert calls and all("obey_auto_run" not in kws for kws in calls), \
            fn.__name__
    route = _keywords(senders.categorize_senders, "add_task")
    assert route == [{}], "the member run counts history"


def test_the_fence_sees_a_copy_that_names_only_history_before(tmp_path) -> None:
    """A copy of half the predicate, in code, is a site. A comment and a
    docstring are not. The probe lives in ``tmp_path``, never in the tree."""
    probe = tmp_path / "probe.py"
    probe.write_text(
        '"""Names history_before in a docstring."""\n'
        "# history_before in a comment\n"
        'COPY = "em.received_at < ea.history_before"\n', encoding="utf-8")
    assert history_column_sites(probe, tmp_path) == {("probe.py", "COPY")}


def _history_migration() -> Path:
    """Found by CONTENT, never by number: R1 can renumber it at merge."""
    found = [p for p in _MIGRATIONS.glob("[0-9]*_*.sql")
             if "ADD COLUMN IF NOT EXISTS history_before"
             in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


def test_the_history_migration_is_expand_only() -> None:
    sql = _history_migration().read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines()
                     if not line.lstrip().startswith("--"))
    assert "SET lock_timeout" in body
    assert "ADD COLUMN IF NOT EXISTS history_set_at TIMESTAMPTZ" in body
    for word in ("DEFAULT", "NOT NULL", "CHECK", "UPDATE ", "DROP "):
        assert word not in body.upper(), word
    assert "window_chosen_at" not in body, "HIST-2 reuses the column of HIST-1"


async def test_extend_takes_only_the_owner_predicate(history_flag) -> None:
    """A caller cannot pass a weaker owner check (owner scope fence). A plain
    text, a proof with no key, and a copy by ``dataclasses.replace`` all
    raise. ``owner_proof`` refuses a text that ``mailbox_predicate`` does
    not give, with the flag off or on."""
    import dataclasses

    real = _PROOF()
    copied = dataclasses.replace(real, sql="true")
    same = dataclasses.replace(real)
    for owned in ("true", import_history.OwnerProof("true"), copied, same):
        with pytest.raises(ValueError):
            await import_history.extend_window(
                AID, ME.email, ME.organization_id, owned=owned, months=3)
    for weak in ("true", "user_id = :other", "1 = 1 OR user_id = :uid"):
        with pytest.raises(ValueError):
            import_history.owner_proof(weak)
    for state in (False, True):
        text_ = mailbox_access.mailbox_predicate(
            uid="uid", level="manage", shared=state)
        assert import_history.owner_proof(text_).sql == text_


@pytest.mark.parametrize("route", ["post", "patch"])
async def test_a_flag_reload_between_two_builds_answers_no_500(
        monkeypatch, history_flag, route) -> None:
    """HIST-2b (task 5363): the text of ``mailbox_predicate`` follows the flag
    of the shared mailbox. Before, the route built the text and
    ``extend_window`` built it again, to compare. A reload of the flag
    between the two builds made them differ, so ``extend_window`` raised
    ValueError and the request answered 500. Now the route builds the proof
    once, and the read and the UPDATE both use that one text."""
    from gateway.routes.email import mailbox_access

    builds: list[bool] = []

    def _reloads() -> bool:  # off at the first build, on after a reload
        builds.append(not builds)
        return not builds[-1]

    monkeypatch.setattr(mailbox_access, "shared_enabled", _reloads)
    row = _owned()
    answers = iter([row, _written(row)])
    seen: list[str] = []

    class _Db:
        async def execute(self, stmt, *_a, **_k):
            seen.append(str(stmt))
            got = next(answers)
            return SimpleNamespace(fetchone=lambda: got)

    @asynccontextmanager
    async def _session(*_a, **_k):
        yield _Db()

    @asynccontextmanager
    async def _lock(_aid, *, wait_secs):
        yield

    async def _resolve(_db, aid, _owner, **_kw):
        return aid

    async def _refresh(_aid, *, organization_id=None):
        return None

    monkeypatch.setattr(import_history, "_tenant_session", _session)
    monkeypatch.setattr(import_history, "resolve_account_filter", _resolve)
    monkeypatch.setattr(sched, "hold_mailbox", _lock)
    monkeypatch.setattr(sched, "refresh_account_sync", _refresh)
    if route == "post":
        state = await import_history.extend_import(
            AID, import_history.ExtendRequest(months=3), user=ME)
        assert state.import_phase == "history"
    else:
        _lock_back, extended = await accounts._extend_if_on(
            AID, ME.email, ME, 3, asynccontextmanager(lambda: (yield))())
        assert extended is True
    assert builds == [True], "the owner text is built once"
    assert len(seen) == 2
    assert all("user_id = :uid" in s and "shared_since" not in s for s in seen)
