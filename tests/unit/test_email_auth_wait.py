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
  An error of the wait never ends the loop.
* A fault of the sign-in check (review P1): a real Outlook provider whose
  probe gets a 503, a DNS error or a timeout writes its own text. That text
  gives no wait and no reconnect. A 429 is a soft delay, and a 403 still
  writes ``Provider authentication failed``.

**R8.** On the promoted two-org catalog as ``acb_app_h3rls``: a real failed
sync writes the rows that the read turns into a wait of 1 hour, the read
climbs the ladder, a success ends it, and the other organization reads no
wait. A fault of the check writes its own text, and the read gives no wait.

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

import httpx
import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_common.db import clear_tenant, release_tenant

# Imported before any test replaces ``httpx.AsyncClient``: ``acb_llm``
# imports a client that subclasses it.
from acb_llm import key_store
from email_ingestion import auth_failure
from email_ingestion.auth_failure import (
    auth_failures_in_a_row,
    auth_wait_left,
    auth_wait_secs,
    is_auth_failure,
    needs_reconnect,
)
from email_ingestion.providers.base import (
    ProviderSignInThrottled,
    ProviderSignInUnchecked,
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
    ("Client error '401 Unauthorized' for url "
     "'https://oauth2.googleapis.com/token'", True),
    ("Server error '503 Service Unavailable' for url "
     "'https://graph.microsoft.com/v1.0/me/messages'", False),
    ("Client error '429 Too Many Requests'", False),
    # A fault of the token endpoint is no refusal (review P1).
    ("Server error '503 Service Unavailable' for url "
     "'https://login.microsoftonline.com/common/oauth2/v2.0/token'", False),
    ("Client error '429 Too Many Requests' for url "
     "'https://oauth2.googleapis.com/token'", False),
    # The texts of a sign-in check that got no answer (ProviderSignInUnchecked).
    (str(ProviderSignInUnchecked("Microsoft", "token endpoint", "HTTP 503")), False),
    (str(ProviderSignInUnchecked(
        "Microsoft", "profile check", "ConnectError: [Errno -3] Temporary "
        "failure in name resolution")), False),
    (str(ProviderSignInUnchecked("Gmail", "profile check", "ReadTimeout")), False),
    (str(ProviderSignInThrottled("Gmail", "token endpoint")), False),
    (str(ProviderSignInUnchecked(
        "IMAP", "login", "OSError: imap.example.test did not answer in time")), False),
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
    assert _left([_log("success", None, 60), *rows], status="idle",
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
        item = waits.pop(0) if waits else None
        if isinstance(item, BaseException):
            raise item
        return item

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


async def test_an_error_of_the_wait_never_ends_the_loop(monkeypatch):
    """Review fix: the wait runs inside the try of the loop. An error of the
    wait backs off as a failure, and the next tick syncs."""
    seen = _drive(monkeypatch, waits=[RuntimeError("the wait broke"), None],
                  result={"synced": 0}, sleeps_before_stop=2)
    with pytest.raises(_StopLoop):
        await sched._account_sync_loop("acc-1", 300, organization_id="org-1")
    assert seen["slept"] == [600, 300]
    assert seen["reads"] == 2 and len(seen["syncs"]) == 1


# ── a fault of the sign-in check (review P1) ────────────────────────────────


class _CycleDb:
    """A ``tenant_session`` double for one failed cycle. It logs each
    statement and its parameters."""

    def __init__(self, log: list) -> None:
        self.log = log

    async def execute(self, stmt, params=None, *_a, **_k):
        self.log.append((" ".join(str(stmt).split()), dict(params or {})))
        return SimpleNamespace(fetchone=lambda: SimpleNamespace(
            id="log-1", provider="microsoft", credentials_encrypted="x",
            last_history_id=None))


def _cycle_sessions(log: list):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _ts(_org=None):
        yield _CycleDb(log)

    return _ts


def _account_error(log: list) -> str | None:
    """The ``sync_error`` that the failed cycle wrote, or None."""
    for sql, params in log:
        if "SET sync_status = 'error', sync_error = :error" in sql:
            return params["error"]
    return None


def _wired_outlook(monkeypatch, probe) -> object:
    """A real Outlook provider whose probe of ``/me`` gets *probe*."""
    from email_ingestion.providers.app_credentials import OAuthApp
    from email_ingestion.providers.outlook import GRAPH_API_BASE, OutlookProvider

    real = httpx.AsyncClient

    def _handle(request):
        assert str(request.url) == f"{GRAPH_API_BASE}/me", request.url
        return probe(request)

    def _client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(_handle)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _client)
    return OutlookProvider({"access_token": "at", "refresh_token": "rt"},
                           app=OAuthApp(client_id="cid", client_secret="s"))


def _fail_cycle(monkeypatch, provider) -> list:
    log: list = []
    monkeypatch.setattr(sched, "tenant_session", _cycle_sessions(log))
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
    return log


@pytest.mark.parametrize("probe", [
    pytest.param(lambda r: httpx.Response(503), id="503"),
    pytest.param(lambda r: (_ for _ in ()).throw(
        httpx.ConnectError("[Errno -3] Temporary failure in name resolution",
                           request=r)), id="dns"),
    pytest.param(lambda r: (_ for _ in ()).throw(
        httpx.ReadTimeout("timed out", request=r)), id="timeout"),
])
async def test_a_fault_of_the_check_gives_no_wait_and_no_reconnect(
    monkeypatch, probe,
):
    """A real provider, a real cycle: the fault writes its own text. The
    classifier does not match it, so the loop starts no sign-in wait, the
    banner asks for no reconnect, and the exponential backoff applies."""
    log = _fail_cycle(monkeypatch, _wired_outlook(monkeypatch, probe))
    res = await sched._sync_account("acc-f", organization_id="org-1")

    error = _account_error(log)
    assert error is not None and res == {"error": error}
    assert error.startswith("Microsoft did not answer the sign-in check"), error
    assert error != AUTH and not is_auth_failure(error)
    assert needs_reconnect("error", error) is False
    rows = [_log("error", error, 60), _log("error", error, 7200)]
    assert auth_wait_left("error", error, rows, NOW) is None


async def test_a_429_of_the_check_is_a_soft_delay(monkeypatch):
    """A 429 of the check is a rate limit: the cycle comes back soon, and the
    account shows no error (``_raised_limit_is_soft``)."""
    provider = _wired_outlook(monkeypatch, lambda r: httpx.Response(429))
    log = _fail_cycle(monkeypatch, provider)
    sched._rate_limit_since.clear()
    res = await sched._sync_account("acc-429", organization_id="org-1")

    assert res == {"synced": 0, "resume_soon": True}
    assert _account_error(log) is None
    assert any("sync_error = NULL" in sql for sql, _ in log)


async def test_a_refusal_of_the_check_still_writes_the_old_text(monkeypatch):
    """A 403 of the probe is a refusal: the scheduler writes ``Provider
    authentication failed``, so the five production rows and the ladder
    keep their meaning."""
    provider = _wired_outlook(monkeypatch, lambda r: httpx.Response(403))
    log = _fail_cycle(monkeypatch, provider)
    res = await sched._sync_account("acc-r", organization_id="org-1")

    assert res == {"error": AUTH} and _account_error(log) == AUTH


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


_FAULT_TEXT = str(ProviderSignInUnchecked("Microsoft", "profile check", "HTTP 503"))


class _Faults:
    quota_mailbox = None

    async def authenticate(self) -> bool:
        raise ProviderSignInUnchecked("Microsoft", "profile check", "HTTP 503")

    def credentials_dirty(self) -> bool:
        return False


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

    async def test_a_fault_of_the_check_writes_its_text_and_no_wait(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Review P1: a check that got no answer writes its own text, and
        the read of the database gives no wait."""
        _assert_non_priv(app_engine)
        p = promoted
        account_id = _seed_account(p.admin_engine, org=p.org_b,
                                   status="idle", error=None)
        monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
        monkeypatch.setattr(sched, "build_provider",
                            lambda name, creds: _Faults())
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(app_dsn):
                for _ in range(3):
                    res = await sched._sync_account(account_id,
                                                    organization_id=p.org_b)
                    assert res.get("error") == _FAULT_TEXT, res
                assert await sched._auth_wait_left(account_id, p.org_b) is None
            with p.admin_engine.connect() as c:
                row = c.execute(text(
                    "SELECT sync_status, sync_error FROM email_accounts "
                    "WHERE id = CAST(:a AS uuid)"), {"a": account_id}).one()
            assert (row.sync_status, row.sync_error) == ("error", _FAULT_TEXT)
            assert needs_reconnect(row.sync_status, row.sync_error) is False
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
