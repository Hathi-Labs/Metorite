"""WS-17 EM-S7 and HIST-1 — the import estimate (task 5262).

Spec: ``project-docs/specs/email_app_master_plan.md`` §14.4.5 item 3 and
§14.6.7. Owner decision D-EM-57.

R7 fences named here:

* The provider counts: the Graph request holds ``$count=true``, ``$top=1``
  and ``ConsistencyLevel: eventual``, and reads each user folder. The Gmail
  request holds ``maxResults=1``. The IMAP count is ``UID SEARCH SINCE`` on
  INBOX and Sent. Each takes an optional ``until``.
* The route: 404 while ``EMAIL_SYNC_WINDOW_CHOICE`` is off, and for a
  mailbox of another member. No session is open while a provider call runs.
  The counts run 4 at a time at most, and a slow count gives
  ``messages: null``. With ``hot_only()`` false, no choice over 6 months is
  in the answer. The cache key goes through the tenant wrapper, and a second
  call makes no provider call.
* R8: a member of org A gets 404 for a mailbox of org B.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_import_estimate.py -v -rs
"""
from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.roles import UserContext, UserRole
from acb_common.db import bind_tenant, release_tenant
from acb_common.settings import get_settings
from acb_common.tenant_redis import TenantRedis
from email_ingestion.import_window import (
    CEILING_DAYS,
    DAYS_PER_MONTH,
    MAX_WINDOW_DAYS,
    WINDOW_PRESET_MONTHS,
)
from email_ingestion.providers.gmail import GmailProvider
from email_ingestion.providers.outlook import SWEEP_SYSTEM_FOLDERS, OutlookProvider
from fastapi import HTTPException
from gateway.routes.email.transport import import_estimate as ie
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_imap_import import DatedImap, _ago, _daily
from tests.unit.test_email_imap_import import _provider as imap_provider

# ``promoted`` and ``app_engine`` are used by name for fixture injection, so
# the import is load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ORG_A = "0f0e0d0c-0b0a-4909-8807-060504030201"
OWNER = "owner@hist-1.test"
STRANGER = "stranger@hist-1.test"
ACCOUNT = "7a7a7a7a-1111-4222-8333-444455556666"


def _now() -> datetime:
    return datetime.now(UTC)


def _flags(monkeypatch, *, choice: bool = True, hot: bool = True) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "email_sync_window_choice", choice, raising=False)
    monkeypatch.setattr(s, "email_html_from_provider", hot, raising=False)
    monkeypatch.setattr(s, "email_html_hot_only", hot, raising=False)


def _user(email: str = OWNER, org: str | None = ORG_A) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org)


# ── 1. The provider counts ─────────────────────────────────────────────────


def _graph_count(n: int) -> MagicMock:
    resp = MagicMock()
    resp.json.return_value = {"@odata.count": n, "value": []}
    resp.raise_for_status.return_value = None
    return resp


def _graph_404() -> MagicMock:
    resp = MagicMock()
    request = httpx.Request("GET", "https://graph.example.test/x")
    resp.raise_for_status.side_effect = httpx.HTTPStatusError(
        "404", request=request, response=httpx.Response(404, request=request))
    return resp


def _outlook(client: Any, user_folders: list[tuple[str, str]],
             complete: bool = True) -> OutlookProvider:
    p = OutlookProvider({"access_token": "x", "refresh_token": "y"})
    p._get_client = AsyncMock(return_value=client)  # type: ignore[method-assign]
    p._user_sweep_folder_list = AsyncMock(  # type: ignore[method-assign]
        return_value=(user_folders, complete))
    return p


async def test_the_outlook_count_reads_each_folder_with_count_and_top_one() -> None:
    client = AsyncMock()
    client.get = AsyncMock(return_value=_graph_count(3))
    p = _outlook(client, [("user-folder-1", "projects"), ("user-folder-2", "clients")])
    since = _now() - timedelta(days=90)
    assert await p.estimate_window(since) == 3 * (len(SWEEP_SYSTEM_FOLDERS) + 2)
    urls = [c.args[0] for c in client.get.await_args_list]
    assert any("user-folder-1" in u for u in urls)
    assert any("user-folder-2" in u for u in urls)
    for call in client.get.await_args_list:
        params = call.kwargs["params"]
        assert params["$count"] == "true" and params["$top"] == 1
        assert params["$select"] == "id"
        assert params["$filter"].startswith("receivedDateTime ge ")
        assert "lt" not in params["$filter"]
        assert call.kwargs["headers"] == {"ConsistencyLevel": "eventual"}
    # A second count of the same provider reads the folder list once.
    await p.estimate_window(since)
    assert p._user_sweep_folder_list.await_count == 1


async def test_the_outlook_count_takes_until_and_skips_a_missing_archive() -> None:
    client = AsyncMock()

    async def _get(url, params=None, headers=None):
        return _graph_404() if "archive" in url else _graph_count(2)

    client.get = AsyncMock(side_effect=_get)
    p = _outlook(client, [])
    until = _now() - timedelta(days=180)
    got = await p.estimate_window(_now() - timedelta(days=365), until)
    assert got == 2 * (len(SWEEP_SYSTEM_FOLDERS) - 1)
    assert all(" lt " in c.kwargs["params"]["$filter"]
               for c in client.get.await_args_list)


async def test_the_outlook_count_is_unknown_with_a_partial_folder_list() -> None:
    client = AsyncMock()
    client.get = AsyncMock(return_value=_graph_count(1))
    p = _outlook(client, [], complete=False)
    assert await p.estimate_window(_now() - timedelta(days=30)) is None
    assert client.get.await_count == 0


async def test_the_gmail_count_is_one_list_with_max_results_one() -> None:
    p = GmailProvider({"access_token": "x", "refresh_token": "y"})
    resp = MagicMock()
    resp.json.return_value = {"resultSizeEstimate": 412, "messages": [{"id": "m"}]}
    resp.raise_for_status.return_value = None
    client = AsyncMock()
    client.get = AsyncMock(return_value=resp)
    p._get_client = AsyncMock(return_value=client)  # type: ignore[method-assign]
    since = _now() - timedelta(days=30)
    assert await p.estimate_window(since) == 412
    params = client.get.await_args.kwargs["params"]
    assert params["maxResults"] == 1
    assert params["q"] == f"after:{int(since.timestamp())}"
    until = _now() - timedelta(days=10)
    await p.estimate_window(since, until)
    assert "before:" in client.get.await_args.kwargs["params"]["q"]
    assert GmailProvider.ESTIMATE_EXACT is False


async def test_the_imap_count_searches_inbox_and_sent_since_the_day() -> None:
    server = DatedImap(_daily(200), Sent=_daily(50), Drafts=[_ago(1)])
    server.deleted.add(("Sent", 50))
    p = imap_provider(server)
    since = _ago(30)
    got = await p.estimate_window(since)
    want_inbox = sum(1 for at in server.boxes["INBOX"].values()
                     if at.date() >= since.date())
    want_sent = sum(1 for u, at in server.boxes["Sent"].items()
                    if at.date() >= since.date() and u != 50)
    assert got == want_inbox + want_sent
    assert all(s[0] == "SINCE" for s in server.searches)
    assert "Drafts" not in server.selects, "the count reads no Drafts"
    assert ("UNDELETED" in server.searches[-1]) is True
    assert server.fetched_full == [], "the count fetches no mail"


async def test_the_imap_count_of_a_range_stops_before_until() -> None:
    server = DatedImap(_daily(200))
    p = imap_provider(server)
    since, until = _ago(120), _ago(60)
    got = await p.estimate_window(since, until)
    want = sum(1 for at in server.boxes["INBOX"].values()
               if since.date() <= at.date() < until.date())
    assert got == want and "BEFORE" in server.searches[0]


# ── 2. The route (hermetic) ────────────────────────────────────────────────


class _TextRedis:
    """A redis-py stand-in for the pool that decodes. It records each call."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.calls: list[tuple[str, str]] = []

    async def get(self, name: str) -> str | None:
        self.calls.append(("get", name))
        return self.store.get(name)

    async def setex(self, name: str, seconds: int, value: str) -> bool:
        self.calls.append(("setex", name))
        self.store[name] = value
        return True


class _Harness:
    """Patches the seams of the route. The fake session records when it is
    open, and the fake provider fails when a session is open during its
    call. The fake session honours the owner predicate as text."""

    def __init__(self, monkeypatch, *, owners: frozenset[str] = frozenset({OWNER}),  # noqa: C901
                 count: Any = 10, opt_in: bool = False) -> None:
        self.redis = _TextRedis()
        self.session_open = False
        self.sessions_opened = 0
        self.sql: list[str] = []
        self.count = count
        self.provider_calls = 0
        self.running = 0
        self.most_at_once = 0
        self.rotate = False
        self.auth_ok = True
        self.counts_at_once: int | None = None
        self.exact = True
        self.released = 0
        self.row = SimpleNamespace(
            id=ACCOUNT, provider="microsoft", credentials_encrypted="blob",
            insights_opt_in=opt_in)
        h = self

        class _Db:
            async def execute(self, statement: Any, params: dict[str, Any]) -> Any:
                sql = str(statement)
                h.sql.append(sql)
                owned = (params.get("uid") in owners
                         or "ea.user_id = :uid" not in sql)
                return SimpleNamespace(fetchone=lambda: h.row if owned else None)

        @asynccontextmanager
        async def _tenant_session():
            h.sessions_opened += 1
            h.session_open = True
            try:
                yield _Db()
            finally:
                h.session_open = False

        class _Provider:
            def __init__(self) -> None:
                self._dirty = False
                if h.counts_at_once is not None:
                    self.ESTIMATE_COUNTS_AT_ONCE = h.counts_at_once
                self.ESTIMATE_EXACT = h.exact

            async def authenticate(self) -> bool:
                assert not h.session_open, "a session is open across authenticate"
                self._dirty = h.rotate
                if isinstance(h.auth_ok, BaseException):
                    raise h.auth_ok
                return h.auth_ok

            async def estimate_window(self, since, until=None):
                assert not h.session_open, "a session is open across a count"
                h.provider_calls += 1
                h.running += 1
                h.most_at_once = max(h.most_at_once, h.running)
                try:
                    value = h.count
                    if callable(value):
                        value = value(since)
                    if asyncio.iscoroutine(value):
                        value = await value
                    if isinstance(value, BaseException):
                        raise value
                    await asyncio.sleep(0)
                    return value
                finally:
                    h.running -= 1

            def credentials_dirty(self) -> bool:
                return self._dirty

            def export_credentials(self) -> dict[str, str]:
                return {"access_token": "new"}

            async def close_open_connection(self) -> None:
                assert not h.session_open, "a session is open across the close"
                h.released += 1

        class _Store:
            def encrypt(self, value: str) -> str:
                return "enc:" + value

        def _get_tenant_redis(*, binary: bool = False) -> TenantRedis:
            assert binary is False
            return TenantRedis(h.redis)

        monkeypatch.setattr(ie, "_tenant_session", _tenant_session)
        monkeypatch.setattr(ie, "_decrypt_credentials", lambda _blob: ({}, _Store()))
        monkeypatch.setattr(ie, "_instantiate_provider", lambda _n, _c: _Provider())
        monkeypatch.setattr(ie, "get_tenant_redis", _get_tenant_redis)

    def writes(self) -> list[str]:
        return [s for s in self.sql if "UPDATE" in s.upper()]


async def _estimate(*, email: str = OWNER, org: str | None = ORG_A,
                    since: date | None = None, account: str = ACCOUNT):
    return await ie.import_estimate(account, since=since, user=_user(email, org))


def _months(answer) -> list[int | None]:
    return [c.months for c in answer.choices]


async def test_the_flag_off_is_404_with_no_session(monkeypatch) -> None:
    h = _Harness(monkeypatch)
    _flags(monkeypatch, choice=False)
    with pytest.raises(HTTPException) as err:
        await _estimate()
    assert err.value.status_code == 404
    assert h.sessions_opened == 0 and h.provider_calls == 0 and h.redis.calls == []


async def test_a_mailbox_of_another_member_is_404_with_no_cache_read(monkeypatch) -> None:
    h = _Harness(monkeypatch)
    _flags(monkeypatch)
    await _estimate()
    h.redis.calls.clear()
    calls = h.provider_calls
    with pytest.raises(HTTPException) as err:
        await _estimate(email=STRANGER)
    assert err.value.status_code == 404
    assert h.redis.calls == [] and h.provider_calls == calls
    assert all("ea.user_id = :uid" in s for s in h.sql), "the owner predicate"


async def test_a_bad_id_is_404_with_no_session(monkeypatch) -> None:
    h = _Harness(monkeypatch)
    _flags(monkeypatch)
    with pytest.raises(HTTPException) as err:
        await _estimate(account="not-a-uuid")
    assert err.value.status_code == 404 and h.sessions_opened == 0


async def test_each_choice_has_its_count_and_its_ai_calls(monkeypatch) -> None:
    h = _Harness(monkeypatch, count=lambda since: 100)
    _flags(monkeypatch)
    answer = await _estimate()
    assert _months(answer) == list(WINDOW_PRESET_MONTHS)
    assert answer.max_days == MAX_WINDOW_DAYS
    for choice in answer.choices:
        assert choice.messages == 100 and choice.rules_calls == 100
        assert choice.insights_calls == 0, "Insights is off for the mailbox"
        assert choice.exact is True
    assert h.sessions_opened == 1, "one read, and no write without a rotated token"


async def test_insights_calls_follow_the_cost_model_when_insights_is_on(monkeypatch) -> None:
    _Harness(monkeypatch, count=1000, opt_in=True)
    _flags(monkeypatch)
    s = get_settings()
    monkeypatch.setattr(s, "email_insights", True, raising=False)
    monkeypatch.setattr(s, "email_insights_orgs", ORG_A, raising=False)
    token = bind_tenant(ORG_A)
    try:
        answer = await _estimate()
    finally:
        release_tenant(token)
    rules, insights = ie.ai_calls(1000, insights_on=True)
    assert (rules, insights) == (1000, 490)
    assert {c.insights_calls for c in answer.choices} == {insights}
    assert ie.ai_calls(None, insights_on=True) == (None, None)
    assert ie.ai_calls(5, insights_on=False) == (5, 0)


async def test_while_hot_only_is_false_no_choice_is_over_six_months(monkeypatch) -> None:
    h = _Harness(monkeypatch)
    _flags(monkeypatch, hot=False)
    answer = await _estimate()
    assert answer.max_days == CEILING_DAYS
    assert all(DAYS_PER_MONTH * m <= CEILING_DAYS for m in _months(answer))
    assert max(_months(answer)) == CEILING_DAYS // DAYS_PER_MONTH
    old = (_now() - timedelta(days=CEILING_DAYS + 5)).date()
    calls = h.provider_calls
    with pytest.raises(HTTPException) as err:
        await _estimate(since=old)
    assert err.value.status_code == 409 and h.provider_calls == calls


async def test_a_custom_date_adds_one_choice_and_is_bounded(monkeypatch) -> None:
    _Harness(monkeypatch)
    _flags(monkeypatch)
    day = (_now() - timedelta(days=400)).date()
    answer = await _estimate(since=day)
    assert answer.choices[-1].months is None
    assert answer.choices[-1].since.startswith(day.isoformat())
    for bad in ((_now() + timedelta(days=2)).date(),
                (_now() - timedelta(days=MAX_WINDOW_DAYS + 2)).date()):
        with pytest.raises(HTTPException) as err:
            await _estimate(since=bad)
        assert err.value.status_code == 422


async def test_no_session_is_open_across_a_provider_call(monkeypatch) -> None:
    h = _Harness(monkeypatch)
    h.rotate = True
    _flags(monkeypatch)
    await _estimate()
    assert h.provider_calls == len(WINDOW_PRESET_MONTHS)
    # Block A reads, and block B writes the rotated token only.
    assert h.sessions_opened == 2
    assert len(h.writes()) == 1 and "credentials_encrypted" in h.writes()[0]


async def test_the_counts_run_four_at_a_time_at_most(monkeypatch) -> None:
    async def _slow():
        await asyncio.sleep(0.02)
        return 7

    h = _Harness(monkeypatch, count=lambda since: _slow())
    _flags(monkeypatch)
    answer = await _estimate(since=(_now() - timedelta(days=45)).date())
    assert len(answer.choices) == len(WINDOW_PRESET_MONTHS) + 1
    assert h.most_at_once == ie.ESTIMATE_COUNTS_AT_ONCE == 4
    # A provider with one connection lowers it.
    h2 = _Harness(monkeypatch, count=lambda since: _slow())
    h2.counts_at_once = 1
    await _estimate()
    assert h2.most_at_once == 1


async def test_a_slow_count_gives_null_and_the_choice_still_shows(monkeypatch) -> None:
    cut = _now() - timedelta(days=200)

    async def _hang():
        await asyncio.sleep(60)
        return 1

    def _count(since):
        return _hang() if since < cut else 5

    h = _Harness(monkeypatch, count=_count)
    _flags(monkeypatch)
    monkeypatch.setattr(ie, "ESTIMATE_TIMEOUT_S", 0.2)
    answer = await _estimate()
    by_months = {c.months: c for c in answer.choices}
    assert by_months[1].messages == 5 and by_months[6].messages == 5
    for months in (12, 24):
        assert by_months[months].messages is None
        assert by_months[months].rules_calls is None
    assert h.redis.store == {}, "an answer with a null count is not cached"


async def test_the_total_timeout_is_twenty_seconds() -> None:
    assert ie.ESTIMATE_TIMEOUT_S == 20.0
    assert ie.ESTIMATE_CACHE_TTL_SECS == 600


async def test_a_failed_count_gives_null_for_that_choice(monkeypatch) -> None:
    def _count(since):
        return RuntimeError("graph said 500") if since < _now() - timedelta(days=100) else 3

    _Harness(monkeypatch, count=_count)
    _flags(monkeypatch)
    answer = await _estimate()
    got = {c.months: c.messages for c in answer.choices}
    assert got[1] == 3 and got[3] == 3 and got[6] is None


async def test_a_failed_sign_in_gives_null_for_each_choice(monkeypatch) -> None:
    h = _Harness(monkeypatch)
    h.auth_ok = False
    _flags(monkeypatch)
    answer = await _estimate()
    assert answer.choices and all(c.messages is None for c in answer.choices)
    assert h.provider_calls == 0
    h.auth_ok = httpx.ConnectError("no route")
    answer = await _estimate()
    assert answer.choices and all(c.messages is None for c in answer.choices)
    assert h.provider_calls == 0


async def test_a_second_call_within_ten_minutes_makes_no_provider_call(monkeypatch) -> None:
    h = _Harness(monkeypatch)
    _flags(monkeypatch)
    first = await _estimate()
    calls = h.provider_calls
    second = await _estimate()
    assert h.provider_calls == calls
    assert second.source == "cache" and second.choices == first.choices
    [(_op, name)] = [c for c in h.redis.calls if c[0] == "setex"]
    assert name == (f"cc:{ORG_A}:email-import-estimate:{ACCOUNT}:"
                    f"{MAX_WINDOW_DAYS}:-:no-insights")
    assert h.released == 1, "the route closes the provider after its counts"
    # The bound is in the key: an answer of a wider bound never serves a
    # request after hot_only() became false.
    _flags(monkeypatch, hot=False)
    narrow = await _estimate()
    assert narrow.source == "provider" and narrow.max_days == CEILING_DAYS


async def test_gmail_says_the_count_is_rough(monkeypatch) -> None:
    h = _Harness(monkeypatch)
    h.exact = False
    _flags(monkeypatch)
    answer = await _estimate()
    assert {c.exact for c in answer.choices} == {False}


async def test_a_change_of_insights_is_not_served_from_the_cache(monkeypatch) -> None:
    h = _Harness(monkeypatch, count=1000, opt_in=True)
    _flags(monkeypatch)
    s = get_settings()
    monkeypatch.setattr(s, "email_insights_orgs", ORG_A, raising=False)
    token = bind_tenant(ORG_A)
    try:
        monkeypatch.setattr(s, "email_insights", False, raising=False)
        off = await _estimate()
        calls = h.provider_calls
        monkeypatch.setattr(s, "email_insights", True, raising=False)
        on = await _estimate()
    finally:
        release_tenant(token)
    assert {c.insights_calls for c in off.choices} == {0}
    assert on.source == "provider" and h.provider_calls > calls
    assert {c.insights_calls for c in on.choices} == {490}


@pytest.mark.parametrize(("days_back", "status"), [(CEILING_DAYS, 200),
                                                    (CEILING_DAYS + 1, 409)])
async def test_a_custom_date_on_the_bound_is_inside_it(
    monkeypatch, days_back: int, status: int,
) -> None:
    """Whole days: a date exactly 180 days back is inside the bound, as the
    6-month preset is, while ``hot_only()`` is false (review round 1)."""
    h = _Harness(monkeypatch)
    _flags(monkeypatch, hot=False)
    day = _now().date() - timedelta(days=days_back)
    if status == 200:
        answer = await _estimate(since=day)
        assert answer.choices[-1].months is None
        assert answer.choices[-1].since.startswith(day.isoformat())
        assert max(m for m in _months(answer) if m) == 6
    else:
        calls = h.provider_calls
        with pytest.raises(HTTPException) as err:
            await _estimate(since=day)
        assert err.value.status_code == 409 and h.provider_calls == calls


# ── 2b. IMAP logs out after a count that timed out or failed ───────────────


class _CountingImap(DatedImap):
    """A fake IMAP whose search can block or fail, and that records LOGOUT."""

    def __init__(self, mode: str) -> None:
        super().__init__(_daily(30))
        self.mode = mode
        self.go = __import__("threading").Event()
        self.logouts = 0
        self.searching = False

    def uid(self, command: str, *args: Any):
        if command == "SEARCH" and self.mode == "hang":
            self.searching = True
            self.go.wait(5)
            self.searching = False
        if command == "SEARCH" and self.mode == "fail":
            raise RuntimeError("server dropped the search")
        return super().uid(command, *args)

    def logout(self):
        assert not self.searching, "LOGOUT ran during a count"
        self.logouts += 1
        return ("BYE", [b""])


async def _wait_for(check, seconds: float = 3.0) -> bool:
    end = asyncio.get_running_loop().time() + seconds
    while asyncio.get_running_loop().time() < end:
        if check():
            return True
        await asyncio.sleep(0.02)
    return check()


@pytest.mark.parametrize("mode", ["hang", "fail"])
async def test_imap_logs_out_after_a_count_that_timed_out_or_failed(
    monkeypatch, mode: str,
) -> None:
    from email_ingestion.providers.imap import IMAPProvider

    _Harness(monkeypatch)
    _flags(monkeypatch)
    server = _CountingImap(mode)
    provider = IMAPProvider({})
    provider._connect_imap = AsyncMock(return_value=server)  # type: ignore[method-assign]
    provider.authenticate = AsyncMock(return_value=True)  # type: ignore[method-assign]
    monkeypatch.setattr(ie, "_instantiate_provider", lambda _n, _c: provider)
    monkeypatch.setattr(ie, "ESTIMATE_TIMEOUT_S", 0.3)
    try:
        answer = await _estimate()
    finally:
        server.go.set()
    assert answer.choices and all(c.messages is None for c in answer.choices)
    assert provider._imap is None, "the route left the connection open"
    assert await _wait_for(lambda: server.logouts == 1), "no LOGOUT after the count"


async def test_imap_close_does_not_wait_for_a_running_count() -> None:
    from email_ingestion.providers.imap import IMAPProvider

    server = _CountingImap("hang")
    provider = IMAPProvider({})
    provider._connect_imap = AsyncMock(return_value=server)  # type: ignore[method-assign]
    count = asyncio.create_task(provider.estimate_window(_ago(10)))
    assert await _wait_for(lambda: server.searching)
    loop = asyncio.get_running_loop()
    began = loop.time()
    await provider.close_open_connection()
    assert loop.time() - began < 0.5, "the close waited for the count"
    assert server.logouts == 0, "LOGOUT ran during the count"
    server.go.set()
    await count
    assert await _wait_for(lambda: server.logouts == 1)


# ── 3. R8: the owner check on a real database ──────────────────────────────


@contextmanager
def _bound(org: str):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role — RLS is bypassed"
    )


@pytest.fixture()
def fake_provider(monkeypatch) -> dict[str, Any]:
    """The provider and the cache are fakes. The owner SQL is real."""
    state: dict[str, Any] = {"calls": 0, "redis": _TextRedis()}

    class _Provider:
        async def authenticate(self) -> bool:
            return True

        async def estimate_window(self, since, until=None) -> int:
            state["calls"] += 1
            return 11

        def credentials_dirty(self) -> bool:
            return False

    monkeypatch.setattr(ie, "_decrypt_credentials", lambda _blob: ({}, object()))
    monkeypatch.setattr(ie, "_instantiate_provider", lambda _n, _c: _Provider())
    monkeypatch.setattr(ie, "get_tenant_redis",
                        lambda *, binary=False: TenantRedis(state["redis"]))
    return state


@_DB_GATE
class TestTheOwnerCheckOnARealDatabase:

    async def test_org_a_gets_404_for_a_mailbox_of_org_b(
        self, promoted, app_engine, fake_provider, monkeypatch,  # noqa: F811
    ) -> None:
        _assert_non_priv(app_engine)
        _flags(monkeypatch)
        p = promoted
        owner = f"b-{uuid.uuid4().hex[:8]}@hist-1.test"
        other = f"b2-{uuid.uuid4().hex[:8]}@hist-1.test"
        with p.admin_engine.begin() as c:
            account_id = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'gmail', "
                ":m, 'x', CAST(:o AS uuid)) RETURNING id"),
                {"u": owner, "m": f"box-{uuid.uuid4().hex[:8]}@hist-1.test",
                 "o": p.org_b}).scalar_one())
        app_dsn = p.app_url.render_as_string(hide_password=False)
        try:
            async with tenant_engine_scope(app_dsn):
                with _bound(p.org_b):
                    owned = await ie.import_estimate(
                        account_id, since=None, user=_user(owner, p.org_b))
                    assert [c.messages for c in owned.choices] == [11] * len(
                        WINDOW_PRESET_MONTHS)
                    with pytest.raises(HTTPException) as err:
                        await ie.import_estimate(
                            account_id, since=None, user=_user(other, p.org_b))
                    assert err.value.status_code == 404, "another member of org B"
                with _bound(p.org_a):
                    with pytest.raises(HTTPException) as err:
                        await ie.import_estimate(
                            account_id, since=None, user=_user(owner, p.org_a))
                    assert err.value.status_code == 404, (
                        "a session of org A read a mailbox of org B")
            assert fake_provider["calls"] == len(WINDOW_PRESET_MONTHS), (
                "only the owner reaches the provider")
            assert all(k.startswith(f"cc:{p.org_b}:") for k in fake_provider["redis"].store)
        finally:
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                          {"a": account_id})
