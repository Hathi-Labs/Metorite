"""WS-55 EA-7a (task 7198): request counts on the OAuth routes of the edge.

Spec: ``project-docs/specs/external_agent_access.md`` §15, row EA-7a. The code
is ``agent_edge/oauth_limit.py`` over ``acb_common.door_limiter``.

It runs the real edge app. The raw Redis client is a fake under the REAL
``TenantRedis`` wrapper, and the store functions are stubs. The cases on a real
Redis are in ``tests/unit/test_public_door_r8.py``.

What it pins:

* The answer with the setting off, and the answer on a store fault.
* Past a source limit: 429, ``Retry-After``, ``no-store`` and one fixed body.
* The count comes before the body read and before each store call, so a refused
  refresh keeps its token.
* An IPv6 source counts by its /64 and by its /48. Two sources never share a
  count, and neither do the two routes.
* The count of all sources is for the operator.
* A refused request takes no room in a window. The memo answers it, and the
  count holds at most four connections.
* An office behind one address passes.
* No log line holds a token, a code, a hash or an address.
* The reserved scope of the limiter is no organization id. The scan for its
  name is ``tests/unit/test_door_limiter_scope.py``.
* The counted source is the last address that a loopback Caddy wrote. The
  Google Cloud half is ``tests/unit/test_agent_edge_client_address_gcp.py``.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import structlog
import uvicorn
from acb_auth import agent_tokens, foreman_enroll
from acb_auth.agent_tokens import IssuedTokens
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.settings import Settings
from acb_common.tenant_redis import TenantRedis
from agent_edge import app as edge_app
from agent_edge import oauth_limit, oauth_turn
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from tests.unit._door_clock import hold_door_clock

_ROOT = Path(__file__).resolve().parents[2]
_HOSTINGER = _ROOT / "deploy" / "hostinger"

TOKEN = "/oauth/token"
REVOKE = "/oauth/revoke"
TOO_MANY = (b'{"error":"too_many_requests","error_description":'
            b'"Too many requests. Try again after the time in Retry-After."}')
ROUTES = (TOKEN, REVOKE)
CLIENT = "https://client.example/oauth/metadata.json"
SOURCE = "203.0.113.9"
#: Fake values of the right length. Each is one letter, so none is a secret.
REFRESH = "r" * 43
CODE = "c" * 43

#: The store functions that the two handlers can reach.
STORE = ("get_client", "consume_code", "revoke_replayed_code", "issue_tokens",
         "rotate_refresh", "lookup_token", "revoke_connection", "_session")


#: The time limit of the count. The fixture below gives each test a long one, so
#: a stall of the machine changes no answer. The tests of the limit set it back.
TIME_LIMIT_S = oauth_limit.COUNT_TIMEOUT_S


class _Pipe:
    def __init__(self, owner: _FakeRedis) -> None:
        self.owner = owner
        self.ops: list[tuple[str, int]] = []

    def incr(self, key: str, amount: int = 1) -> _Pipe:
        self.ops.append((key, amount))
        return self

    def expireat(self, key: str, when: int) -> _Pipe:
        assert self.ops[-1][0] == key, "each count has its end"
        self.owner.ends[key] = when
        return self

    async def execute(self) -> list[Any]:
        owner = self.owner
        owner.running += 1
        owner.peak = max(owner.peak, owner.running)
        try:
            await asyncio.sleep(owner.hang_s)
            if owner.fault is not None:
                raise owner.fault
            out: list[Any] = []
            for key, amount in self.ops:
                owner.data[key] = owner.data.get(key, 0) + amount
                out += [owner.data[key], True]
            return out
        finally:
            owner.running -= 1


class _FakeRedis:
    """The raw client under the real wrapper. It keeps the keys on the wire."""

    def __init__(self) -> None:
        self.data: dict[str, int] = {}
        self.ends: dict[str, int] = {}
        self.calls = 0
        self.running = 0
        self.peak = 0
        self.fault: BaseException | None = None
        self.hang_s = 0.0

    def pipeline(self, transaction: bool = False) -> _Pipe:
        assert transaction, "each count is one MULTI block"
        self.calls += 1
        return _Pipe(self)

    def counts(self, action: str, window: str) -> dict[str, int]:
        """The counts of one action and one window, by the last key part."""
        part = f":{oauth_limit.DOOR_ID}:{action}:{window}:"
        return {k.rsplit(":", 1)[1]: v for k, v in self.data.items() if part in k}


def _hash(address: str) -> str:
    return door_limiter.address_hash(oauth_limit.DOOR_ID, address)


@pytest.fixture
def redis(monkeypatch) -> _FakeRedis:
    fake = _FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    return fake


@pytest.fixture(autouse=True)
def _on(monkeypatch) -> None:
    """The edge serves, the setting is on, and the process is fresh."""
    monkeypatch.setattr(get_settings(), "agent_access_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_oauth_limit_enabled", True)
    monkeypatch.setattr(oauth_limit, "_last_line", {})
    monkeypatch.setattr(oauth_limit, "_refused", {})
    # A semaphore belongs to the loop of its first wait, and each test has a loop.
    monkeypatch.setattr(oauth_limit, "_slots", asyncio.Semaphore(oauth_limit.REDIS_AT_ONCE))
    monkeypatch.setattr(oauth_limit, "_give_backs", set())
    monkeypatch.setattr(oauth_limit, "COUNT_TIMEOUT_S", 60.0)
    monkeypatch.setattr(oauth_turn, "_turn", asyncio.Semaphore(1))
    monkeypatch.setattr(oauth_turn, "_waiting", 0)
    monkeypatch.setattr(oauth_turn, "_places", {})
    monkeypatch.setattr(oauth_turn, "WAIT_S", 60.0)


async def _settle() -> None:
    """Wait for the end of each give-back. ``gather`` of tasks that ended does not
    give the loop a turn, and their callbacks need one."""
    while oauth_limit._give_backs:
        await asyncio.gather(*oauth_limit._give_backs)
        await asyncio.sleep(0)


@pytest.fixture
def no_store(monkeypatch) -> None:
    """Each store call fails the test."""
    async def _touched(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the store was reached")

    for name in STORE:
        monkeypatch.setattr(agent_tokens, name, _touched)


@pytest.fixture
def store(monkeypatch) -> SimpleNamespace:
    """A store that knows CLIENT and spends each refresh token once."""
    seen = SimpleNamespace(calls=0, spent=[])

    async def get_client(client_id: str) -> Any:
        seen.calls += 1
        return SimpleNamespace(client_id=client_id) if client_id == CLIENT else None

    async def rotate_refresh(raw: str, **_: Any) -> IssuedTokens:
        seen.calls += 1
        assert raw not in seen.spent, "the token was spent twice"
        seen.spent.append(raw)
        return IssuedTokens(
            access_token="a" * 43, refresh_token="n" * 43, expires_in=3600,
            connection_id=str(uuid.uuid4()), organization_id=str(uuid.uuid4()),
            client_id=CLIENT, scope="projects:read")

    async def lookup_token(raw: str, **_: Any) -> None:
        seen.calls += 1

    monkeypatch.setattr(agent_tokens, "get_client", get_client)
    monkeypatch.setattr(agent_tokens, "rotate_refresh", rotate_refresh)
    monkeypatch.setattr(agent_tokens, "lookup_token", lookup_token)
    return seen


def _minute(limit: int) -> tuple[door_limiter.Window, ...]:
    return (door_limiter.Window("minute", 60, limit),)


def _limits(monkeypatch, *, source: int = 1_000, site: int = 1_000, every: int = 1_000) -> None:
    """Small numbers for the tests that fill a window."""
    monkeypatch.setattr(oauth_limit, "SOURCE_WINDOWS", _minute(source))
    monkeypatch.setattr(oauth_limit, "SITE_WINDOWS", _minute(site))
    monkeypatch.setattr(oauth_limit, "ALL_WINDOWS", _minute(every))


class _Clock:
    """One clock for the windows and for the memo."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, at: float) -> None:
        self.at = at
        monkeypatch.setattr(door_limiter, "time", SimpleNamespace(time=lambda: self.at))
        monkeypatch.setattr(oauth_limit, "time", SimpleNamespace(monotonic=lambda: self.at))


#: The start of a minute and of an hour.
START = 1_800_000_000.0


async def _ask(address: str = SOURCE, route: str = oauth_limit.TOKEN) -> int:
    """One request to the count alone: 0, or the seconds of ``Retry-After``."""
    request: Any = SimpleNamespace(client=SimpleNamespace(host=address))
    got = await oauth_limit.refusal(request, route)
    if got is None:
        return 0
    assert (got.status_code, got.body) == (429, TOO_MANY)
    return int(got.headers["retry-after"])


def _http(app: Any, address: str = SOURCE) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(address, 0)),
        base_url="https://mcp.metorite.com")


def _form(path: str, **more: str) -> dict[str, str]:
    if path == REVOKE:
        return {"client_id": CLIENT, "token": REFRESH, **more}
    return {"grant_type": "refresh_token", "client_id": CLIENT,
            "refresh_token": REFRESH, **more}


async def _post(app: Any, path: str = TOKEN, address: str = SOURCE,
                headers: dict[str, str] | None = None, **more: str) -> httpx.Response:
    async with _http(app, address) as http:
        return await http.post(path, data=_form(path, **more), headers=headers)


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_default_of_the_setting() -> None:
    assert Settings.model_fields["agent_oauth_limit_enabled"].default is False


@pytest.mark.parametrize(("path", "form", "status", "body"), [
    (TOKEN, {"client_id": "https://other.example/m.json"}, 401,
     b'{"error":"invalid_client","error_description":"unknown client"}'),
    (TOKEN, {"grant_type": "password"}, 400, b'{"error":"unsupported_grant_type"}'),
    (REVOKE, {}, 200, b""),
])
async def test_the_answers_with_the_setting_off(
    monkeypatch, store, path, form, status, body,
) -> None:
    def _touched(**_: Any) -> Any:
        raise AssertionError("Redis was reached")

    monkeypatch.setattr(tenant_redis, "get_tenant_redis", _touched)
    monkeypatch.setattr(get_settings(), "agent_oauth_limit_enabled", False)
    _limits(monkeypatch, source=0)
    with structlog.testing.capture_logs() as logs:
        got = await _post(edge_app.create_app(), path, **form)
    assert (got.status_code, got.content) == (status, body)
    assert got.headers["cache-control"] == "no-store"
    assert got.headers["pragma"] == "no-cache"
    assert "retry-after" not in got.headers
    assert logs == []


async def test_a_request_under_the_limit_gets_the_answer_of_the_route(redis, store) -> None:
    app = edge_app.create_app()
    ok = await _post(app)
    assert ok.status_code == 200 and ok.json()["refresh_token"] == "n" * 43
    assert (await _post(app, REVOKE)).status_code == 200
    for route in ("token", "revoke"):
        assert redis.counts(route, "minute") == {_hash(SOURCE): 1}
        assert redis.counts(route, "hour") == {_hash(SOURCE): 1}
        assert redis.counts(f"{route}-site", "minute") == {}, "IPv4 has no site"
    assert redis.counts("all", "minute") == {"all": 2}


# ── The answer past the limit ───────────────────────────────────────────────


def test_the_numbers() -> None:
    source = (door_limiter.Window("minute", 60, 3_000), door_limiter.Window("hour", 3_600, 30_000))
    assert source == oauth_limit.SOURCE_WINDOWS
    assert _minute(12_000) == oauth_limit.SITE_WINDOWS
    assert _minute(9_000) == oauth_limit.ALL_WINDOWS
    assert (TIME_LIMIT_S, oauth_limit.REDIS_AT_ONCE) == (0.25, 4)
    assert oauth_limit.MEMO_MAX == 10_000


@pytest.mark.parametrize("path", ROUTES)
async def test_past_the_limit_the_answer_is_one_429(monkeypatch, redis, no_store, path) -> None:
    _Clock(monkeypatch, START)
    _limits(monkeypatch, source=0)
    app = edge_app.create_app()
    # The shared count answers the first one, and the memo the second one.
    # Another client, another token and another source get the same bytes.
    answers = [await _post(app, path), await _post(app, path), await _post(
        app, path, "198.51.100.7", client_id="https://o.example/m.json",
        refresh_token="z" * 43, token="z" * 43)]
    for got in answers:
        assert (got.status_code, got.content) == (429, TOO_MANY)
        assert got.headers["retry-after"] == "60"
        assert got.headers["cache-control"] == "no-store"
        assert dict(got.headers) == dict(answers[0].headers)


async def test_retry_after_is_the_time_to_the_end_of_the_window(
    monkeypatch, redis, no_store,
) -> None:
    clock = _Clock(monkeypatch, START + 18)
    _limits(monkeypatch, source=0)
    assert await _ask() == 42
    clock.at = START + 30.5
    assert await _ask() == 30, "the memo counts the time down"
    clock.at = START + 59.99
    assert await _ask() == 1
    assert await _ask("198.51.100.7") == 1


# ── The order ───────────────────────────────────────────────────────────────


async def _raw_post(app: Any, path: str, receive: Any, address: str = SOURCE) -> int:
    """One request with a body source of the test's own. The status."""
    status: list[int] = []

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            status.append(message["status"])

    await app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "POST", "scheme": "https", "path": path, "raw_path": path.encode(),
        "query_string": b"", "root_path": "", "client": (address, 0),
        "server": ("mcp.metorite.com", 443),
        "headers": [(b"content-type", b"application/x-www-form-urlencoded")],
    }, receive, send)
    return status[0]


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("limit", [{"source": 0}, {"site": 0}])
async def test_the_count_comes_before_the_body_and_the_store(
    monkeypatch, redis, no_store, path, limit,
) -> None:
    hold_door_clock(monkeypatch)
    _limits(monkeypatch, **limit)

    async def receive() -> dict[str, Any]:
        raise AssertionError("the body was read")

    assert await _raw_post(edge_app.create_app(), path, receive, "2001:db8:1:2::1") == 429


async def test_a_refused_refresh_keeps_its_token(monkeypatch, redis, store) -> None:
    clock = _Clock(monkeypatch, START)
    _limits(monkeypatch, source=1)
    app = edge_app.create_app()
    assert (await _post(app, refresh_token="f" * 43)).status_code == 200
    store.calls, store.spent = 0, []
    assert (await _post(app)).status_code == 429
    assert (store.calls, store.spent) == (0, [])
    # In the next window, the same token still works.
    clock.at += 60
    assert (await _post(app)).status_code == 200
    assert store.spent == [REFRESH]


# ── The source ──────────────────────────────────────────────────────────────


async def test_an_ipv6_source_counts_by_its_64(monkeypatch, redis, store) -> None:
    hold_door_clock(monkeypatch)
    _limits(monkeypatch, source=1)
    app = edge_app.create_app()
    assert (await _post(app, REVOKE, "2001:db8:1:2::1")).status_code == 200
    assert (await _post(app, REVOKE, "2001:db8:1:2:dead:beef:0:9")).status_code == 429
    assert (await _post(app, REVOKE, "2001:db8:1:3::1")).status_code == 200


async def test_an_ipv6_source_counts_by_its_48_too(monkeypatch, redis) -> None:
    _Clock(monkeypatch, START)
    _limits(monkeypatch, source=2, site=3)
    got = [await _ask(f"2001:db8:1:{n}::1") for n in range(1, 5)]
    assert got == [0, 0, 0, 60]
    # The refused request took no room in the window of its /64 either.
    await _settle()
    assert redis.counts("token", "minute")[_hash("2001:db8:1:4::1")] == 0
    # The memo holds the /48, so a new /64 of it asks no Redis.
    calls = redis.calls
    assert await _ask("2001:db8:1:5::1") == 60
    assert redis.calls == calls
    assert await _ask("2001:db8:2:1::1") == 0, "another /48 has its own count"


def test_the_site_of_an_address() -> None:
    site = door_limiter.normalize_site
    assert site("2001:DB8:1:2::1") == "2001:db8:1::/48" == site("2001:db8:1:ffff::9")
    assert site("2001:db8:2::1") != site("2001:db8:1::1")
    for other in ("192.0.2.1", "::ffff:192.0.2.1", oauth_limit.NO_ADDRESS, ""):
        assert site(other) is None, other


async def test_the_two_routes_do_not_share_a_count(monkeypatch, redis, store) -> None:
    _Clock(monkeypatch, START)
    _limits(monkeypatch, source=1)
    app = edge_app.create_app()
    assert (await _post(app)).status_code == 200
    assert (await _post(app, refresh_token="s" * 43)).status_code == 429
    assert (await _post(app, REVOKE)).status_code == 200
    assert (await _post(app, REVOKE)).status_code == 429


async def test_the_trade_of_a_machine_code_has_the_limits_of_the_sign_in_routes(
    monkeypatch, redis, store,
) -> None:
    """SRV-2a (``metorite_forge.md`` §23.3 B). ``POST /foreman/enroll`` has a
    count of its own, with the same numbers. Past it, no code is read.
    Mutation: drop the ``oauth_limit.refusal`` of ``foreman_enroll_door``, or
    give it the route ``token`` -> red."""
    traded: list[Any] = []

    async def trade(raw: Any) -> None:
        traded.append(raw)

    hold_door_clock(monkeypatch)
    _limits(monkeypatch, source=2)
    monkeypatch.setattr(foreman_enroll, "trade", trade)
    monkeypatch.setattr(get_settings(), "forge_enroll_orgs", "*")
    app = edge_app.create_app()

    async def ask(address: str = SOURCE) -> httpx.Response:
        async with _http(app, address) as http:
            return await http.post("/foreman/enroll", json={"code": "x"})

    assert [(await ask()).status_code for _ in range(2)] == [400, 400]
    refused = [await ask(), await ask()]
    assert {(r.status_code, r.content) for r in refused} == {(429, TOO_MANY)}
    assert all(int(r.headers["retry-after"]) > 0 for r in refused)
    await _settle()
    assert redis.counts("enroll", "minute") == {_hash(SOURCE): 2}
    assert redis.counts("token", "minute") == {}
    assert len(traded) == 2
    assert (await ask("198.51.100.7")).status_code == 400
    assert (await _post(app)).status_code == 200, "a sign-in has its own count"


async def test_two_sources_do_not_share_a_count(monkeypatch, redis, store) -> None:
    hold_door_clock(monkeypatch)
    _limits(monkeypatch, source=1)
    app = edge_app.create_app()
    assert (await _post(app, REVOKE)).status_code == 200
    assert (await _post(app, REVOKE)).status_code == 429
    assert (await _post(app, REVOKE, "198.51.100.7")).status_code == 200


async def test_a_request_with_no_client_address_counts_in_one_bucket(
    monkeypatch, redis,
) -> None:
    hold_door_clock(monkeypatch)
    _limits(monkeypatch, source=1)
    request: Any = SimpleNamespace(client=None)
    assert await oauth_limit.refusal(request, oauth_limit.TOKEN) is None
    refused = await oauth_limit.refusal(request, oauth_limit.TOKEN)
    assert refused is not None and refused.status_code == 429
    await _settle()
    assert redis.counts("token", "minute") == {_hash(oauth_limit.NO_ADDRESS): 1}


# ── The alarm of all sources ────────────────────────────────────────────────


async def test_the_count_of_all_sources(
    monkeypatch, redis, store,
) -> None:
    _Clock(monkeypatch, START)
    _limits(monkeypatch, source=2, every=3)
    app = edge_app.create_app()
    with structlog.testing.capture_logs() as logs:
        got = [(await _post(app, REVOKE, f"198.51.100.{n}")).status_code for n in range(20)]
    assert got == [200] * 20
    # One line, of the level error, with the number and no source.
    assert logs == [{"event": "agent_edge.oauth_limit_alarm", "log_level": "error", "number": 3}]


async def test_a_refused_request_does_not_reach_the_alarm(monkeypatch, redis) -> None:
    _Clock(monkeypatch, START)
    _limits(monkeypatch, source=2, every=100)
    got = [await _ask() for _ in range(9)]
    assert got == [0] * 2 + [60] * 7
    assert redis.counts("all", "minute") == {"all": 2}


# ── A refused request takes no room ─────────────────────────────────────────


async def test_a_window_holds_only_the_requests_that_passed(monkeypatch, redis) -> None:
    clock = _Clock(monkeypatch, START)
    monkeypatch.setattr(oauth_limit, "SOURCE_WINDOWS", (
        door_limiter.Window("minute", 60, 2), door_limiter.Window("hour", 3_600, 5)))
    # The memo stays empty here, so the shared counter answers each request.
    monkeypatch.setattr(oauth_limit, "_remember", lambda *_: None)

    async def ask(times: int) -> list[int]:
        got = []
        for _ in range(times):
            got.append(await _ask())
            await _settle()
        return got

    for minute, passed in ((0, 2), (1, 4)):
        clock.at = START + minute * 60
        assert await ask(12) == [0] * 2 + [60] * 10
        assert redis.counts("token", "hour") == {_hash(SOURCE): passed}
    # Only the fifth request that passes fills the hour.
    clock.at = START + 120
    assert await ask(3) == [0, 3_480, 3_480]
    assert redis.counts("token", "hour") == {_hash(SOURCE): 5}


async def test_6000_requests_at_once_all_pass_in_a_few_minutes(monkeypatch, redis) -> None:
    """One address, the real numbers. A refused client tries again each 10
    seconds, also before the time of its ``Retry-After``."""
    clock = _Clock(monkeypatch, START + 12)
    left, passed = 6_000, []
    while left and clock.at < START + 12 + 360:
        waits = await asyncio.gather(*(_ask() for _ in range(left)))
        assert max(waits) <= 60
        passed.append(waits.count(0))
        left -= waits.count(0)
        clock.at += 10
    assert left == 0
    assert [n for n in passed if n] == [3_000, 3_000]
    await _settle()
    assert redis.counts("token", "hour") == {_hash(SOURCE): 6_000}


# ── The memo and the connections ────────────────────────────────────────────


async def test_500_requests_at_once_ask_redis_a_few_times(monkeypatch, redis) -> None:
    clock = _Clock(monkeypatch, START)
    _limits(monkeypatch, source=10)
    waits = await asyncio.gather(*(_ask() for _ in range(500)))
    assert (waits.count(0), waits.count(60)) == (10, 490)
    assert redis.peak == 4
    # Each request that passed asks two times. A refusal asks two times, and
    # only the four requests that ran at the same time can each get one.
    await _settle()
    assert redis.peak == 4, "a give-back keeps the place of its count"
    assert redis.calls <= 2 * 10 + 2 * 4
    calls = redis.calls
    assert await asyncio.gather(*(_ask() for _ in range(100))) == [60] * 100
    assert redis.calls == calls, "the memo answers a refused source"
    # At its end the shared counter answers again.
    clock.at += 60
    assert await _ask() == 0
    assert redis.calls == calls + 2


async def test_the_memo_answers_while_the_store_has_a_fault(monkeypatch, redis) -> None:
    _Clock(monkeypatch, START)
    _limits(monkeypatch, source=0)
    assert await _ask() == 60
    redis.fault = ConnectionError("down")
    assert await _ask() == 60


def test_the_memo_has_a_size_and_drops_the_oldest(monkeypatch) -> None:
    _Clock(monkeypatch, START)
    monkeypatch.setattr(oauth_limit, "MEMO_MAX", 3)
    one, two, three, four = (door_limiter.Count("token", c, ()) for c in "abcd")
    for count in (one, two, three, one, four):
        oauth_limit._remember(count, 60)
    assert list(oauth_limit._refused) == [("token", c) for c in "cad"]
    assert oauth_limit._remembered((two,)) == 0
    assert oauth_limit._remembered((two, one)) == 60


async def test_the_answer_is_there_before_the_give_back(monkeypatch, redis) -> None:
    """Each block takes 0.3 s, so the count and the give-back together are
    longer than the time limit of this test."""
    monkeypatch.setattr(oauth_limit, "COUNT_TIMEOUT_S", 0.5)
    _Clock(monkeypatch, START)
    _limits(monkeypatch, source=0)
    redis.hang_s = 0.3
    assert await _ask() == 60
    assert list(oauth_limit._refused) == [("token", _hash(SOURCE))]
    assert await _ask() == 60
    assert redis.calls <= 2, "the count and the give-back, and no call of the second request"
    await _settle()
    assert redis.calls == 2
    assert redis.counts("token", "minute") == {_hash(SOURCE): 0}


async def test_a_give_back_that_hangs_frees_its_place(monkeypatch, redis) -> None:
    _Clock(monkeypatch, START)
    _limits(monkeypatch, source=0)
    monkeypatch.setattr(oauth_limit, "GIVE_BACK_TIMEOUT_S", 0.05)

    async def hang(*_: Any, **__: Any) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr(door_limiter, "give_back_public", hang)
    assert await _ask() == 60
    assert oauth_limit._slots._value == 3
    await _settle()
    await asyncio.sleep(0)
    assert oauth_limit._slots._value == 4


async def test_the_wait_for_a_place(monkeypatch, redis) -> None:
    monkeypatch.setattr(oauth_limit, "COUNT_TIMEOUT_S", TIME_LIMIT_S)
    for _ in range(oauth_limit.REDIS_AT_ONCE):
        await oauth_limit._slots.acquire()
    began = time.monotonic()
    assert await _ask() == 0
    assert 0.2 < time.monotonic() - began < 1.0
    assert redis.calls == 0
    # While it waits, another request of its source can learn the answer.
    waiting = asyncio.create_task(_ask())
    await asyncio.sleep(0.05)
    oauth_limit._remember(door_limiter.Count("token", _hash(SOURCE), ()), 30)
    assert await waiting == 30


# ── A normal client ─────────────────────────────────────────────────────────


async def test_an_office_that_refreshes_in_one_minute_passes(
    monkeypatch, redis, store,
) -> None:
    """3,000 connections behind one address, all in the same minute."""
    hold_door_clock(monkeypatch)
    async with _http(edge_app.create_app()) as http:
        codes = [(await http.post(TOKEN, data=_form(TOKEN, refresh_token=f"{n:043d}"))).status_code
                 for n in range(3_000)]
    assert codes == [200] * 3_000
    assert redis.counts("token", "minute") == {_hash(SOURCE): 3_000}


async def test_400_refreshes_at_once_from_one_address_all_pass(
    monkeypatch, redis,
) -> None:
    """The whole app, with the count and the turn on. Each store call takes
    5 ms."""
    _Clock(monkeypatch, START)
    seen = SimpleNamespace(inside=0, peak=0, spent=set())

    async def _call() -> None:
        seen.inside += 1
        seen.peak = max(seen.peak, seen.inside)
        await asyncio.sleep(0.005)
        seen.inside -= 1

    async def get_client(client_id: str) -> Any:
        await _call()
        return SimpleNamespace(client_id=client_id)

    async def rotate_refresh(raw: str, **_: Any) -> IssuedTokens:
        await _call()
        seen.spent.add(raw)
        return IssuedTokens(
            access_token="a" * 43, refresh_token="n" * 43, expires_in=3600,
            connection_id=str(uuid.uuid4()), organization_id=str(uuid.uuid4()),
            client_id=CLIENT, scope="projects:read")

    monkeypatch.setattr(agent_tokens, "get_client", get_client)
    monkeypatch.setattr(agent_tokens, "rotate_refresh", rotate_refresh)
    app = edge_app.create_app()
    got = await asyncio.gather(*(_post(app, refresh_token=f"{n:043d}") for n in range(400)))
    assert [r.status_code for r in got] == [200] * 400
    assert (seen.peak, len(seen.spent)) == (1, 400)
    assert redis.counts("token", "minute") == {_hash(SOURCE): 400}, "the count was on"


async def test_200_users_with_3_connections_each_pass_for_an_hour(
    monkeypatch, redis, store,
) -> None:
    """Each connection refreshes once in the hour, all from one address."""
    clock = _Clock(monkeypatch, START)
    calls = 200 * 3
    async with _http(edge_app.create_app()) as http:
        for n in range(calls):
            clock.at = START + n * 3_600 / calls
            got = await http.post(TOKEN, data=_form(TOKEN, refresh_token=f"{n:043d}"))
            assert got.status_code == 200, n
    assert redis.counts("token", "hour") == {_hash(SOURCE): calls}


# ── A store fault ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("fault", [ConnectionError("down"), ValueError("bad url")])
async def test_the_answer_on_a_store_fault(
    monkeypatch, redis, store, path, fault,
) -> None:
    redis.fault = fault
    app = edge_app.create_app()
    with structlog.testing.capture_logs() as logs:
        got = [(await _post(app, path, refresh_token=c * 43)).status_code for c in "de"]
    assert got == [200, 200]
    lines = [e for e in logs if e["event"] == "agent_edge.oauth_limit_unavailable"]
    assert [(e["log_level"], e["error"]) for e in lines] == [
        ("warning", type(fault).__name__)], "one line a minute, with the class"


async def test_the_time_limit_of_the_count(monkeypatch, redis, store) -> None:
    monkeypatch.setattr(oauth_limit, "COUNT_TIMEOUT_S", TIME_LIMIT_S)
    redis.hang_s = 5.0
    began = time.monotonic()
    assert (await _post(edge_app.create_app())).status_code == 200
    assert 0.2 < time.monotonic() - began < 1.0
    assert store.spent == [REFRESH]


async def test_a_silent_store_does_not_hold_a_request(monkeypatch, store) -> None:
    """The real redis-py client on a real socket: its clean-up after the
    timeout does not hold the request, and it keeps no open connection."""
    import redis.asyncio as aioredis

    monkeypatch.setattr(oauth_limit, "COUNT_TIMEOUT_S", TIME_LIMIT_S)
    writers: list[asyncio.StreamWriter] = []

    async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writers.append(writer)
        while await reader.read(1024):
            pass

    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    client = aioredis.from_url(f"redis://127.0.0.1:{port}/0", decode_responses=True)
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(client))
    try:
        began = time.monotonic()
        assert (await _post(edge_app.create_app())).status_code == 200
        assert time.monotonic() - began < 1.0
        assert writers, "the client did reach the socket"
        pool = client.connection_pool
        assert not pool._in_use_connections
    finally:
        await client.aclose()
        for writer in writers:
            writer.close()
        server.close()
        await server.wait_closed()


async def test_a_line_comes_back_after_a_minute(monkeypatch) -> None:
    now = {"at": 100.0}
    monkeypatch.setattr(oauth_limit, "time", SimpleNamespace(monotonic=lambda: now["at"]))
    assert [oauth_limit._due("fault"), oauth_limit._due("fault")] == [True, False]
    assert oauth_limit._due("alarm"), "each event has its own time"
    now["at"] += oauth_limit.LOG_EVERY_S
    assert oauth_limit._due("fault")


# ── The log ─────────────────────────────────────────────────────────────────


async def test_no_log_line_holds_a_token_a_code_a_hash_or_an_address(
    monkeypatch, redis, store,
) -> None:
    hold_door_clock(monkeypatch)
    app = edge_app.create_app()
    code_form = {"grant_type": "authorization_code", "code": CODE}
    with structlog.testing.capture_logs() as logs:
        _limits(monkeypatch, source=0)
        for path in ROUTES:
            assert (await _post(app, path, **code_form)).status_code == 429
        oauth_limit._refused.clear()
        _limits(monkeypatch, every=0)
        assert (await _post(app, REVOKE)).status_code == 200
        redis.fault = ConnectionError(f"{SOURCE} {REFRESH}")
        assert (await _post(app)).status_code == 200
    assert {e["event"] for e in logs} >= {
        "agent_edge.oauth_limit_alarm", "agent_edge.oauth_limit_unavailable"}
    text = repr(logs)
    for value in (REFRESH, CODE, SOURCE, _hash(SOURCE), agent_tokens.hash_token(REFRESH)):
        assert value not in text
    assert not any(SOURCE in k for k in redis.data), "no key holds a plain address"


# ── The reserved scope of the limiter ───────────────────────────────────────


async def test_the_public_scope_is_no_organization_id(redis) -> None:
    with pytest.raises(ValueError):
        uuid.UUID(door_limiter.PUBLIC_SCOPE)
    org = str(uuid.uuid4())
    await door_limiter.take_public(
        "d", (door_limiter.Count("source", "x", _minute(5)),), now=START)
    await door_limiter.take(org, "d", "source", "x", _minute(5), now=START)
    assert sorted(redis.data.values()) == [1, 1], "the two entries never share a key"
    assert {k.split(":")[1] for k in redis.data} == {door_limiter.PUBLIC_SCOPE, org}
    assert not tenant_redis.organization_bound(), "the scope ends with the count"
    assert all(redis.ends[k] == START + 60 + 5 for k in redis.data), "each key has an end"


# ── The client address behind Caddy ─────────────────────────────────────────


def _served(monkeypatch) -> Any:
    """The edge app inside uvicorn, with the defaults that the unit uses."""
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    config = uvicorn.Config(edge_app.create_app(), log_config=None)
    config.load()
    assert isinstance(config.loaded_app, ProxyHeadersMiddleware)
    return config.loaded_app


async def test_the_counted_source_is_the_last_address_of_the_proxy(
    monkeypatch, redis, store,
) -> None:
    """Caddy writes the peer that it saw at the end. An address that the client
    wrote before it, and each other header, counts for nothing."""
    app = _served(monkeypatch)
    for first in ("198.51.100.66", "192.0.2.1", "127.0.0.1"):
        got = await _post(app, REVOKE, "127.0.0.1", headers={
            "X-Forwarded-For": f"{first}, {SOURCE}", "X-Real-IP": first,
            "Forwarded": f"for={first}"})
        assert got.status_code == 200
    assert redis.counts("revoke", "minute") == {_hash(SOURCE): 3}


async def test_an_ipv6_address_of_the_proxy_counts_by_its_64(
    monkeypatch, redis, store,
) -> None:
    app = _served(monkeypatch)
    for last in ("2001:db8:1:2::1", "2001:db8:1:2::2"):
        await _post(app, REVOKE, "127.0.0.1", headers={"X-Forwarded-For": last})
    assert redis.counts("revoke", "minute") == {_hash("2001:db8:1:2::9"): 2}


async def test_a_peer_that_is_not_loopback_counts_as_itself(
    monkeypatch, redis, store,
) -> None:
    await _post(_served(monkeypatch), REVOKE, "198.51.100.7",
                headers={"X-Forwarded-For": SOURCE})
    assert redis.counts("revoke", "minute") == {_hash("198.51.100.7"): 1}


def test_no_file_of_the_hostinger_box_changes_the_trusted_proxy() -> None:
    caddy = (_HOSTINGER / "caddy" / "Caddyfile").read_text(encoding="utf-8")
    assert "reverse_proxy 127.0.0.1:8091 {" in caddy
    assert "trusted_proxies" not in caddy
    unit = _HOSTINGER / "acb-agent-edge.service"
    files = [unit, *sorted((_HOSTINGER / "acb-agent-edge.service.d").glob("*.conf"))]
    assert len(files) >= 2
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "FORWARDED_ALLOW_IPS" not in text, path.name
        assert "--forwarded-allow-ips" not in text, path.name
        assert "--no-proxy-headers" not in text, path.name
    assert "--host 127.0.0.1 --port 8091" in unit.read_text(encoding="utf-8")
