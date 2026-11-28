"""Task 4211 — the wait of the sync loop after a sign-in failure.

Production, 2026-11. Five mailboxes showed ``Provider authentication
failed`` for 1 to 3 weeks. The loop backed off in memory only, up to 1 hour,
so it tried each dead mailbox once an hour for ever. A gateway restart
started it again at the normal interval.

R7 fence named here: ``email-auth-wait``.

**Hermetic.**

* The ladder: 1 hour after the first sign-in failure in a row, then 6 hours,
  then 24 hours for each later one. A success ends it. A reconnect, which
  clears ``sync_error``, ends it. A row of another error neither counts nor
  ends it. A rate limit or another failure gives no wait, so the loop keeps
  its exponential backoff.
* One classifier: the Email app (``accounts.needs_reconnect``) is the
  function of ``email_ingestion.auth_failure``, and no other code file holds
  the pattern.
* The loop: while the wait runs it calls no sync and no hook, logs one
  ``sync.auth_wait`` line for each tick and sleeps at most one interval. A
  manual sync (``_sync_account`` with no ``from_loop``) never reads the wait.

**R8.** On the promoted two-org catalog as ``acb_app_h3rls``: a real failed
sync writes the rows that the read turns into a wait of 1 hour, the read
climbs the ladder, a success ends it, and the other organization reads no
wait.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_auth_wait.py -v -rs
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_common.db import clear_tenant, release_tenant
from email_ingestion import auth_failure
from email_ingestion.auth_failure import (
    auth_failures_in_a_row,
    auth_wait_left,
    auth_wait_secs,
    is_auth_failure,
)
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` and ``app_engine`` are used by name for fixture injection, so
# the import is load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
AUTH = "Provider authentication failed"
HOUR = 3600


def _log(status: str, error: str | None, ago_secs: float) -> SimpleNamespace:
    return SimpleNamespace(status=status, error_message=error,
                           started_at=NOW - timedelta(seconds=ago_secs))


def _left(rows, *, status="error", error=AUTH):
    return auth_wait_left(status, error, rows, NOW)


# ── the classifier ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(("error", "want"), [
    (AUTH, True),
    ("Client error '400 Bad Request' for url "
     "'https://login.microsoftonline.com/common/oauth2/v2.0/token'", True),
    ("Client error '400 Bad Request' for url "
     "'https://oauth2.googleapis.com/token'", True),
    ("Missing OAuth credentials for token refresh", True),
    ("invalid_grant: AADSTS70008 the refresh token has expired", True),
    ("Server error '503 Service Unavailable' for url "
     "'https://graph.microsoft.com/v1.0/me/messages'", False),
    ("Client error '429 Too Many Requests'", False),
    (sched._RATE_LIMIT_ERROR, False),
    ("interrupted by scheduler restart", False),
    ("", False),
    (None, False),
])
def test_the_classifier(error, want) -> None:
    assert is_auth_failure(error) is want


def test_the_email_app_reads_the_same_classifier() -> None:
    """One classifier, so the loop waits exactly when the banner asks for a
    reconnect."""
    from gateway.routes.email.transport import accounts

    assert accounts.needs_reconnect is auth_failure.needs_reconnect
    assert not hasattr(accounts, "_AUTH_FAILURE")


def test_no_other_code_file_holds_the_pattern() -> None:
    owner = _ROOT / "apps/services/email_ingestion/email_ingestion/auth_failure.py"
    found = []
    for top in ("apps", "packages"):
        for path in (_ROOT / top).rglob("*.py"):
            if set(path.parts) & {"tests", "node_modules", ".venv"}:
                continue
            if "AADSTS(?:" in path.read_text(encoding="utf-8"):
                found.append(path)
    assert found == [owner]


# ── the ladder ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("failures", "want"), [
    (0, 0), (1, HOUR), (2, 6 * HOUR), (3, 24 * HOUR), (9, 24 * HOUR),
])
def test_the_ladder(failures, want) -> None:
    assert auth_wait_secs(failures) == want


def test_one_failure_waits_one_hour_from_its_start() -> None:
    assert _left([_log("error", AUTH, 600)]) == HOUR - 600
    assert _left([_log("error", AUTH, HOUR + 1)]) is None


def test_two_failures_wait_six_hours() -> None:
    rows = [_log("error", AUTH, 2 * HOUR), _log("error", AUTH, 4 * HOUR)]
    assert _left(rows) == 4 * HOUR


def test_three_and_more_failures_wait_a_day() -> None:
    rows = [_log("error", AUTH, HOUR * i) for i in (1, 7, 31, 55)]
    assert _left(rows) == 23 * HOUR
    assert _left(rows[:3]) == 23 * HOUR


def test_a_success_starts_the_ladder_again() -> None:
    rows = [_log("error", AUTH, 600), _log("success", None, 700),
            _log("error", AUTH, 800), _log("error", AUTH, 900)]
    assert auth_failures_in_a_row(rows) == (1, rows[0].started_at)
    assert _left(rows) == HOUR - 600
    # A success as the newest row: the account shows no error any more.
    assert _left([_log("success", None, 60)] + rows, status="idle",
                 error=None) is None


def test_a_reconnect_ends_the_wait() -> None:
    """The OAuth callback sets ``sync_status = 'idle'``, ``sync_error =
    NULL``. The log rows stay, and the wait ends."""
    rows = [_log("error", AUTH, 60)] * 3
    assert _left(rows) is not None
    assert _left(rows, status="idle", error=None) is None


def test_another_error_neither_counts_nor_ends_the_count() -> None:
    rows = [_log("error", AUTH, 60), _log("running", None, 90),
            _log("error", "interrupted by scheduler restart", 120),
            _log("error", AUTH, 2 * HOUR)]
    assert auth_failures_in_a_row(rows) == (2, rows[0].started_at)
    assert _left(rows) == 6 * HOUR - 60


@pytest.mark.parametrize("error", [
    sched._RATE_LIMIT_ERROR,
    "Server error '503 Service Unavailable'",
    "Client error '429 Too Many Requests'",
])
def test_another_failure_gives_no_wait(error) -> None:
    """The rate limit and the other failures keep the exponential path."""
    rows = [_log("error", error, 60), _log("error", AUTH, 120)]
    assert _left(rows, error=error) is None


def test_no_failure_in_the_log_gives_no_wait() -> None:
    assert _left([]) is None
    assert _left([_log("success", None, 60)]) is None


# ── the loop ────────────────────────────────────────────────────────────────


class _StopLoop(Exception):
    """Raised by the fake sleep, to end the forever loop of a test."""


class _Asyncio:
    """``sched.asyncio`` with a fake ``sleep``."""

    def __init__(self, sleep) -> None:
        import asyncio
        self._real = asyncio
        self.sleep = sleep

    def __getattr__(self, name):
        return getattr(self._real, name)


def _drive(monkeypatch, *, waits, result, sleeps_before_stop):
    """Run the loop with the wait reads *waits* (one for each read) and a
    sync that returns *result*. The fake sleep stops the loop after
    *sleeps_before_stop* sleeps."""
    seen: dict = {"syncs": [], "hooks": 0, "slept": [], "reads": 0}
    waits = list(waits)

    async def _wait(account_id, organization_id):
        seen["reads"] += 1
        return waits.pop(0) if waits else None

    async def _sync(account_id, **kw):
        seen["syncs"].append(kw)
        return result

    async def _hook(hook, account_id):
        seen["hooks"] += 1

    async def _interval(account_id, organization_id):
        return 300

    async def _sleep(secs):
        seen["slept"].append(secs)
        if len(seen["slept"]) >= sleeps_before_stop:
            raise _StopLoop

    monkeypatch.setattr(sched, "_auth_wait_left", _wait)
    monkeypatch.setattr(sched, "_sync_account", _sync)
    monkeypatch.setattr(sched, "run_hook", _hook)
    monkeypatch.setattr(sched, "_get_account_sync_interval", _interval)
    monkeypatch.setattr(sched, "asyncio", _Asyncio(_sleep))
    return seen


async def test_the_loop_waits_without_a_sync_then_tries(monkeypatch, caplog):
    seen = _drive(monkeypatch, waits=[5000.0, 120.0, None],
                  result={"error": AUTH}, sleeps_before_stop=3)
    caplog.set_level(logging.INFO, logger=sched.__name__)
    with pytest.raises(_StopLoop):
        await sched._account_sync_loop("acc-1", 300, organization_id="org-1")
    # Two ticks of the wait: an interval, then the rest of the wait.
    assert seen["slept"][:2] == [300, 120.0]
    # Then ONE sync, from the loop, and the backoff of a failure.
    assert len(seen["syncs"]) == 1 and seen["syncs"][0]["from_loop"] is True
    assert seen["slept"][2] == 600
    lines = [r.getMessage() for r in caplog.records
             if r.getMessage().startswith("sync.auth_wait ")]
    assert lines == ["sync.auth_wait account_id=acc-1 next_try_in=5000",
                     "sync.auth_wait account_id=acc-1 next_try_in=120"]


async def test_a_waiting_tick_runs_no_hook(monkeypatch):
    seen = _drive(monkeypatch, waits=[5000.0], result={"synced": 0},
                  sleeps_before_stop=1)
    with pytest.raises(_StopLoop):
        await sched._account_sync_loop("acc-1", 300, organization_id="org-1")
    assert seen["syncs"] == [] and seen["hooks"] == 0


async def test_with_no_wait_the_loop_is_unchanged(monkeypatch):
    """A non-auth failure keeps the exponential backoff: 600, then 1200."""
    seen = _drive(monkeypatch, waits=[], result={"error": "503"},
                  sleeps_before_stop=2)
    with pytest.raises(_StopLoop):
        await sched._account_sync_loop("acc-1", 300, organization_id="org-1")
    assert seen["slept"] == [600, 1200]
    assert len(seen["syncs"]) == 2 and seen["reads"] == 2


async def test_a_manual_sync_never_reads_the_wait(monkeypatch):
    async def _no_wait(*_a, **_k):
        raise AssertionError("a manual sync read the sign-in wait")

    async def _cycle(account_id, **kw):
        return {"synced": 1, "from_loop": kw.get("from_loop")}

    monkeypatch.setattr(sched, "_auth_wait_left", _no_wait)
    monkeypatch.setattr(sched, "_sync_cycle", _cycle)
    res = await sched._sync_account("acc-manual", organization_id="org-1",
                                    if_busy="skip")
    assert res == {"synced": 1, "from_loop": False}


async def test_a_failed_read_syncs_as_before(monkeypatch, caplog):
    class _Broken:
        async def __aenter__(self):
            raise RuntimeError("no database")

        async def __aexit__(self, *_a):
            return False

    monkeypatch.setattr(sched, "tenant_session", lambda _org: _Broken())
    caplog.set_level(logging.WARNING, logger=sched.__name__)
    assert await sched._auth_wait_left("acc-1", "org-1") is None
    assert "sync.auth_wait_read_failed" in caplog.text


# ── R8: the read against a real database ────────────────────────────────────


def _seed_account(admin_engine, *, org: str, status: str, error: str | None) -> str:
    with admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, sync_status, sync_error, organization_id) "
            "VALUES ('a@auth-wait.test', 'gmail', :m, 'x', :s, :e, "
            "CAST(:o AS uuid)) RETURNING id"),
            {"m": f"box-{uuid.uuid4().hex[:8]}@auth-wait.test", "s": status,
             "e": error, "o": org}).scalar_one())


def _add_log(admin_engine, *, org: str, account_id: str, status: str,
             error: str | None, ago_secs: int) -> None:
    with admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_sync_log (account_id, started_at, status, "
            "error_message, organization_id) VALUES (CAST(:a AS uuid), "
            "now() - make_interval(secs => :ago), :s, :e, CAST(:o AS uuid))"),
            {"a": account_id, "ago": ago_secs, "s": status, "e": error,
             "o": org})


def _set_account(admin_engine, account_id: str, status: str,
                 error: str | None) -> None:
    with admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_accounts SET sync_status = :s, sync_error = :e "
            "WHERE id = CAST(:a AS uuid)"),
            {"s": status, "e": error, "a": account_id})


def _purge(admin_engine, account_id: str) -> None:
    with admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_sync_log WHERE account_id = "
                       "CAST(:a AS uuid)"), {"a": account_id})
        c.execute(text("DELETE FROM email_accounts WHERE id = "
                       "CAST(:a AS uuid)"), {"a": account_id})


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role — RLS is bypassed"
    )


class _Store:
    def decrypt(self, raw: str) -> str:
        return json.dumps({"access_token": "at"})

    def encrypt(self, raw: str) -> str:
        return f"enc:{raw}"


class _Refuses:
    quota_mailbox = None

    async def authenticate(self) -> bool:
        return False

    def credentials_dirty(self) -> bool:
        return False


def _near(got, want, slack=120) -> bool:
    return got is not None and want - slack <= got <= want


@_DB_GATE
class TestTheReadOfTheWait:

    async def test_a_real_failed_sync_waits_one_hour(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """The text that the sync writes is the text that the read counts."""
        _assert_non_priv(app_engine)
        p = promoted
        account_id = _seed_account(p.admin_engine, org=p.org_b,
                                   status="idle", error=None)
        from acb_llm import key_store

        monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
        monkeypatch.setattr(sched, "build_provider",
                            lambda name, creds: _Refuses())
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(app_dsn):
                assert await sched._auth_wait_left(account_id, p.org_b) is None
                res = await sched._sync_account(account_id,
                                                organization_id=p.org_b)
                assert res.get("error") == AUTH, res
                assert _near(await sched._auth_wait_left(account_id, p.org_b),
                             HOUR)
                # The other organization reads no row, so no wait.
                assert await sched._auth_wait_left(account_id, p.org_a) is None
        finally:
            release_tenant(token)
            _purge(p.admin_engine, account_id)

    async def test_the_read_climbs_the_ladder_and_a_success_ends_it(
        self, promoted, app_engine,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p = promoted
        account_id = _seed_account(p.admin_engine, org=p.org_a,
                                   status="error", error=AUTH)
        add = lambda status, error, ago: _add_log(  # noqa: E731
            p.admin_engine, org=p.org_a, account_id=account_id,
            status=status, error=error, ago_secs=ago)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(app_dsn):
                read = lambda: sched._auth_wait_left(account_id, p.org_a)  # noqa: E731
                add("success", None, 30 * 24 * HOUR)
                add("error", AUTH, 3 * HOUR)
                assert await read() is None  # 1 failure, 3 h ago: due
                add("error", "interrupted by scheduler restart", 2 * HOUR)
                add("running", None, 90 * 60)
                add("error", AUTH, HOUR)
                assert _near(await read(), 5 * HOUR)  # 2 failures
                add("error", AUTH, 60)
                assert _near(await read(), 24 * HOUR - 60)  # 3 failures
                # A rate limit is no sign-in failure: no wait.
                _set_account(p.admin_engine, account_id, "error",
                             sched._RATE_LIMIT_ERROR)
                assert await read() is None
                # A reconnect clears the error: no wait.
                _set_account(p.admin_engine, account_id, "idle", None)
                assert await read() is None
                # A success, then one new failure: the ladder starts again.
                add("success", None, 30)
                add("error", AUTH, 10)
                _set_account(p.admin_engine, account_id, "error", AUTH)
                assert _near(await read(), HOUR - 10)
        finally:
            release_tenant(token)
            _purge(p.admin_engine, account_id)
