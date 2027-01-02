"""WS-MCP EA-7b (task 7290): request counts on ``/mcp`` and the pairing poll.

Spec: ``project-docs/specs/external_agent_access.md`` §15, row EA-7b. The code
is ``agent_edge/door_count.py`` over ``acb_common.door_limiter``.

It runs the real edge app. The raw Redis client is the fake of
``test_agent_oauth_limit.py`` under the REAL ``TenantRedis`` wrapper, and the
token lookup is a stub. The case on a real Redis is in
``tests/unit/test_public_door_r8.py``.

What it pins:

* With the setting off, each answer is the one of before, and nothing counts.
* The count comes before the lookup, and only when a lookup follows.
* Past the limit ``/mcp`` answers 429 and the poll answers 400 ``slow_down``.
* A live token leaves the count, and a refused token stays in it.
* A full address does not stop a token that was live a short time ago, and the
  memo of such tokens grants nothing.
* A token that the edge issues is in the memo at once.
* An outage gives the hour back and keeps the minute.
* The answer on a store fault, in a short time.
* No log line and no key holds a token, a code or an address.
"""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import structlog
from acb_auth import agent_oauth, agent_tokens, connector_pairing
from acb_auth.agent_tokens import IssuedTokens, TokenLookup
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.settings import Settings
from acb_common.tenant_redis import TenantRedis
from agent_edge import app as edge_app
from agent_edge import bearer, door_count, mcp, oauth_limit, token_endpoint
from fastapi import Request

from tests.unit._door_clock import hold_door_clock
from tests.unit.test_agent_oauth_limit import _FakeRedis

MCP = "/mcp"
READONLY = "/mcp/readonly"
POLL = "/connectors/pair/poll"
SOURCE = "203.0.113.9"
OTHER = "198.51.100.7"
#: Fake values of the right length. Each is one letter, so none is a secret.
GOOD = "g" * 43
GOOD_2 = "h" * 43
BAD = "b" * 43
CODE = "c" * 43
ORG = "00000000-0000-4000-8000-000000000001"
PING = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
START = 1_800_000_000.0
TIME_LIMIT_S = door_count.COUNT_TIMEOUT_S


class _Outage(Exception):
    """An error that :func:`is_db_outage` reads as an outage (see the stub)."""


def _found(**over: Any) -> TokenLookup:
    values: dict[str, Any] = dict(
        connection_id="00000000-0000-4000-8000-0000000000c1", organization_id=ORG,
        kind=agent_tokens.ACCESS, client_id="https://client.example/m.json",
        scope="projects:read", scopes=("projects:read",),
        expires_at=datetime(2030, 1, 1, tzinfo=UTC), resource=agent_oauth.resource())
    return TokenLookup(**{**values, **over})


@pytest.fixture
def redis(monkeypatch) -> _FakeRedis:
    fake = _FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    return fake


@pytest.fixture(autouse=True)
def _on(monkeypatch) -> None:
    """The edge serves, the setting is on, and the process is fresh."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_access_enabled", True)
    monkeypatch.setattr(settings, "agent_access_orgs", "*")
    monkeypatch.setattr(settings, "agent_edge_signing_key", "k" * 48)
    monkeypatch.setattr(settings, "link_connector_orgs", ORG)
    monkeypatch.setattr(settings, "agent_door_limit_enabled", True)
    monkeypatch.setattr(oauth_limit, "_last_line", {})
    monkeypatch.setattr(oauth_limit, "_refused", {})
    monkeypatch.setattr(door_count, "_live", {})
    monkeypatch.setattr(door_count, "_give_backs", set())
    monkeypatch.setattr(door_count, "_mcp", door_count._Door(
        "mcp", asyncio.Semaphore(door_count.MCP_AT_ONCE)))
    monkeypatch.setattr(door_count, "_poll", door_count._Door(
        "pair-poll", asyncio.Semaphore(door_count.POLL_AT_ONCE)))
    monkeypatch.setattr(door_count, "COUNT_TIMEOUT_S", 60.0)
    monkeypatch.setattr(door_count, "GIVE_BACK_TIMEOUT_S", 60.0)
    hold_door_clock(monkeypatch)


@pytest.fixture
def store(monkeypatch) -> SimpleNamespace:
    """The token lookup and the pairing poll, with their calls."""
    seen = SimpleNamespace(calls=0, polls=0, tokens={GOOD: _found(), GOOD_2: _found()},
                           fault=None)

    async def lookup_token(raw: str, **_: Any) -> TokenLookup | None:
        seen.calls += 1
        if seen.fault is not None:
            raise seen.fault
        return seen.tokens.get(raw)

    async def poll(_code: Any) -> str:
        seen.polls += 1
        return connector_pairing.PENDING

    monkeypatch.setattr(agent_tokens, "lookup_token", lookup_token)
    monkeypatch.setattr(connector_pairing, "poll", poll)
    monkeypatch.setattr(bearer, "is_db_outage", lambda exc: isinstance(exc, _Outage))
    return seen


def _limits(monkeypatch, *, minute: int = 1_000, hour: int = 1_000,
            site: int = 1_000, every: int = 1_000) -> None:
    window = door_limiter.Window
    monkeypatch.setattr(door_count, "SOURCE_WINDOWS", (
        window("minute", 60, minute), window("hour", 3_600, hour)))
    monkeypatch.setattr(door_count, "SITE_WINDOWS", (window("minute", 60, site),))
    monkeypatch.setattr(door_count, "ALL_WINDOWS", (window("minute", 60, every),))


async def _settle() -> None:
    while door_count._give_backs:
        await asyncio.gather(*door_count._give_backs)
        await asyncio.sleep(0)


def _counts(redis: _FakeRedis, action: str, window: str = "minute") -> int:
    part = f":{door_count.DOOR_ID}:{action}:{window}:"
    return sum(v for k, v in redis.data.items() if part in k)


async def _mcp(token: str | None = GOOD, *, address: str = SOURCE, path: str = MCP,
               body: Any = PING, headers: list[tuple[str, str]] | None = None,
               app: Any = None) -> httpx.Response:
    sent = [("content-type", "application/json"), *(headers or [])]
    if token is not None:
        sent.append(("authorization", f"Bearer {token}"))
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    transport = httpx.ASGITransport(app=app or edge_app.create_app(), client=(address, 0))
    async with httpx.AsyncClient(transport=transport, base_url="https://mcp.metorite.com") as http:
        return await http.post(path, content=content, headers=sent)


async def _poll(address: str = SOURCE, *, content: bytes | None = None,
                kind: str = "application/json", query: str = "") -> httpx.Response:
    transport = httpx.ASGITransport(app=edge_app.create_app(), client=(address, 0))
    async with httpx.AsyncClient(transport=transport, base_url="https://mcp.metorite.com") as http:
        return await http.post(
            POLL + query, content=content or json.dumps({"device_code": CODE}).encode(),
            headers={"content-type": kind})


# ── The setting ─────────────────────────────────────────────────────────────


def test_the_default_and_the_numbers() -> None:
    assert Settings.model_fields["agent_door_limit_enabled"].default is False
    window = door_limiter.Window
    assert (
        window("minute", 60, 3_000), window("hour", 3_600, 30_000)) == door_count.SOURCE_WINDOWS
    assert (window("minute", 60, 12_000),) == door_count.SITE_WINDOWS
    assert (window("minute", 60, 9_000),) == door_count.ALL_WINDOWS
    assert TIME_LIMIT_S == 0.25
    assert (door_count.LIVE_MAX, door_count.LIVE_FOR_S) == (10_000, 3_600.0)
    # The shared pool has 16 connections, and other edge writes need some.
    assert door_count.MCP_AT_ONCE + door_count.POLL_AT_ONCE + oauth_limit.REDIS_AT_ONCE <= 10


async def test_with_the_setting_off_nothing_counts_and_no_answer_changes(
    monkeypatch, store,
) -> None:
    reached: list[int] = []

    def _touched(**_: Any) -> Any:
        # A raise alone is not enough: a fault of the counter passes (rule 9).
        reached.append(1)
        raise AssertionError("Redis was reached")

    monkeypatch.setattr(tenant_redis, "get_tenant_redis", _touched)
    monkeypatch.setattr(get_settings(), "agent_door_limit_enabled", False)
    _limits(monkeypatch, minute=0)
    for path in (MCP, READONLY):
        ok, bad, none = await _mcp(path=path), await _mcp(BAD, path=path), await _mcp(
            None, path=path)
        assert (ok.status_code, ok.json()) == (200, {"jsonrpc": "2.0", "id": 1, "result": {}})
        assert (bad.status_code, none.status_code) == (401, 401)
        assert 'error="invalid_token"' in bad.headers["www-authenticate"]
        assert "error" not in none.headers["www-authenticate"]
        for got in (ok, bad, none):
            assert "retry-after" not in got.headers
    polled = await _poll()
    assert (polled.status_code, polled.json()) == (400, {"error": "authorization_pending"})
    assert (door_count._live, door_count._mcp.refused, door_count._give_backs) == ({}, {}, set())
    assert reached == []


# ── /mcp ────────────────────────────────────────────────────────────────────


async def test_past_the_limit_mcp_answers_429_with_no_lookup(monkeypatch, redis, store) -> None:
    _limits(monkeypatch, minute=2)
    assert [(await _mcp(BAD)).status_code for _ in range(2)] == [401, 401]
    store.calls = 0
    for path in (MCP, READONLY):  # both paths share one count
        got = await _mcp(BAD, path=path)
        assert got.status_code == 429
        assert got.headers["retry-after"] == "60"
        assert got.headers["cache-control"] == "no-store"
        assert "www-authenticate" not in got.headers
        assert got.json() == {"jsonrpc": "2.0", "id": None, "error": {
            "code": -32600, "message": "Too many requests. Try again later."}}
    assert store.calls == 0
    assert (await _mcp(BAD, address=OTHER)).status_code == 401, "another source has its own"


async def test_a_large_body_meets_the_count_before_its_read(monkeypatch, redis, store) -> None:
    _limits(monkeypatch, minute=0)
    got = await _mcp(BAD, body=b"x" * (mcp.MAX_BODY_BYTES + 1))
    assert (got.status_code, store.calls) == (429, 0)


@pytest.mark.parametrize(("token", "headers"), [
    (None, None), ("x" * (bearer.MAX_TOKEN_CHARS + 1), None),
    (GOOD, [("authorization", f"Bearer {GOOD}")]),
], ids=["no token", "too long", "two tokens"])
async def test_a_request_with_no_lookup_takes_no_count(
    monkeypatch, redis, store, token, headers,
) -> None:
    _limits(monkeypatch, minute=0)
    assert (await _mcp(token, headers=headers)).status_code == 401
    assert (redis.calls, store.calls) == (0, 0)


async def test_a_live_token_leaves_the_count_and_then_takes_none(redis, store) -> None:
    assert (await _mcp()).status_code == 200
    await _settle()
    for action, window in (("mcp", "minute"), ("mcp", "hour"), ("mcp-all", "minute")):
        assert _counts(redis, action, window) == 0
    calls = redis.calls
    assert calls == 2
    assert (await _mcp()).status_code == 200
    assert (redis.calls, store.calls) == (calls, 2), "the lookup still runs"


@pytest.mark.parametrize("over", [
    None, {"resource": "https://other.example/mcp"}, {"credential": agent_tokens.BOX}])
async def test_a_refused_token_stays_in_the_count(monkeypatch, redis, store, over) -> None:
    monkeypatch.setattr(get_settings(), "agent_box_tokens_enabled", False)
    store.tokens[BAD] = None if over is None else _found(**over)
    assert (await _mcp(BAD)).status_code == 401
    await _settle()
    assert (_counts(redis, "mcp"), _counts(redis, "mcp", "hour")) == (1, 1)
    assert door_count._live == {}


async def test_an_organization_off_the_list_stays_in_the_count(monkeypatch, redis, store) -> None:
    monkeypatch.setattr(get_settings(), "agent_access_orgs", "")
    assert (await _mcp()).status_code == 401
    await _settle()
    assert (_counts(redis, "mcp"), _counts(redis, "mcp", "hour")) == (1, 1)
    assert door_count._live == {}


async def test_a_full_address_does_not_stop_a_token_that_was_live(
    monkeypatch, redis, store,
) -> None:
    _limits(monkeypatch, minute=3)
    assert (await _mcp()).status_code == 200
    await _settle()
    assert [(await _mcp(BAD)).status_code for _ in range(4)] == [401, 401, 401, 429]
    assert (await _mcp()).status_code == 200
    assert (await _mcp(GOOD_2)).status_code == 429, "the memo does not hold this one"
    # The memo grants nothing. A token that ends gets its 401, and loses its entry.
    del store.tokens[GOOD]
    assert (await _mcp()).status_code == 401
    assert (await _mcp()).status_code == 429


async def test_a_token_that_the_edge_issues_keeps_its_client_in(
    monkeypatch, redis, store,
) -> None:
    """A client gets a new access token each hour. A full address must not stop
    that token at its first call."""
    _limits(monkeypatch, minute=0)
    issued = IssuedTokens(
        access_token=GOOD, refresh_token="n" * 43, expires_in=3_600, connection_id="c",
        organization_id=ORG, client_id="x", scope="projects:read")
    token_endpoint._token_response(issued)
    assert (await _mcp()).status_code == 200
    assert (await _mcp(GOOD_2)).status_code == 429
    door_count._live.clear()
    monkeypatch.setattr(get_settings(), "agent_door_limit_enabled", False)
    token_endpoint._token_response(issued)
    assert door_count._live == {}, "off, the edge keeps nothing"


async def test_an_outage_gives_the_hour_back_and_keeps_the_entry(redis, store) -> None:
    assert (await _mcp()).status_code == 200
    store.fault = _Outage()
    assert (await _mcp()).status_code == 503
    assert len(door_count._live) == 1, "a 503 says nothing on the token"
    assert (await _mcp(BAD)).status_code == 503
    await _settle()
    assert (_counts(redis, "mcp"), _counts(redis, "mcp", "hour")) == (1, 0)
    store.fault = RuntimeError("x")  # no outage, and no answer on the token either
    assert (await _mcp()).status_code == 401
    assert len(door_count._live) == 1, "this 401 says nothing on the token"
    assert (await _mcp(BAD)).status_code == 401
    await _settle()
    assert (_counts(redis, "mcp"), _counts(redis, "mcp", "hour")) == (2, 0)


async def test_a_give_back_goes_to_the_window_of_its_count(monkeypatch, redis, store) -> None:
    """The check can end after the minute of its count. The new minute keeps its
    own requests."""
    clock = SimpleNamespace(at=START)
    monkeypatch.setattr(door_limiter, "time", SimpleNamespace(time=lambda: clock.at))
    request: Any = SimpleNamespace(client=SimpleNamespace(host=SOURCE))
    entry = await door_count.enter_mcp(request, GOOD)
    clock.at += 60
    assert (await door_count.enter_mcp(request, BAD)).wait == 0
    entry.passed()
    await _settle()
    minutes = [v for k, v in sorted(redis.data.items())
               if f":{door_count.DOOR_ID}:mcp:minute:" in k]
    assert minutes == [0, 1]


@pytest.mark.parametrize("error", [ValueError("x"), asyncio.CancelledError()],
                         ids=["another error", "cancelled"])
async def test_a_check_with_no_end_stays_in_the_count(
    monkeypatch, redis, store, error,
) -> None:
    async def authenticate(*_: Any) -> Any:
        raise error

    monkeypatch.setattr(bearer, "authenticate", authenticate)
    request = Request({"type": "http", "client": (SOURCE, 0), "headers": [
        (b"authorization", f"Bearer {GOOD}".encode())]})
    with pytest.raises(type(error)):
        await mcp._caller_of(request)
    await _settle()
    assert (_counts(redis, "mcp"), _counts(redis, "mcp", "hour")) == (1, 1)
    assert door_count._live == {}


async def test_the_memo_of_live_tokens_has_an_end_and_a_size(monkeypatch) -> None:
    clock = SimpleNamespace(at=START)
    monkeypatch.setattr(door_count, "time", SimpleNamespace(monotonic=lambda: clock.at))
    monkeypatch.setattr(door_count, "LIVE_MAX", 2)
    for name in ("a", "b", "a", "c"):
        door_count.Entry(token_hash=name).passed()
    assert list(door_count._live) == ["a", "c"], "the one with the oldest pass goes first"
    clock.at += door_count.LIVE_FOR_S
    assert not door_count._is_live("a")
    assert list(door_count._live) == ["c"]


async def test_an_ipv6_site_has_a_count_too(monkeypatch, redis, store) -> None:
    _limits(monkeypatch, site=2)
    got = [(await _mcp(BAD, address=f"2001:db8:1:{n}::1")).status_code for n in range(3)]
    assert got == [401, 401, 429]
    assert (await _mcp(BAD, address="2001:db8:2::1")).status_code == 401


async def test_a_refused_request_takes_no_room(monkeypatch, redis, store) -> None:
    _limits(monkeypatch, minute=1)
    assert [(await _mcp(BAD)).status_code for _ in range(3)] == [401, 429, 429]
    await _settle()
    assert (_counts(redis, "mcp"), _counts(redis, "mcp-all")) == (1, 1)
    assert redis.calls == 3, "the memo answers the third one"


async def test_a_normal_load_behind_one_address_passes(redis, store) -> None:
    """200 agents with 60 calls each in one minute, 12,000 calls for a limit of
    3,000. The clock of the count stands still."""
    request: Any = SimpleNamespace(client=SimpleNamespace(host=SOURCE))

    async def agent(n: int) -> int:
        refused = 0
        for _ in range(60):
            entry = await door_count.enter_mcp(request, f"token-{n}")
            if entry.wait:
                refused += 1
            else:
                entry.passed()
        return refused

    assert sum(await asyncio.gather(*(agent(n) for n in range(200)))) == 0
    await _settle()
    assert (_counts(redis, "mcp"), redis.calls) == (0, 400)
    assert redis.peak <= door_count.MCP_AT_ONCE


# ── The poll ────────────────────────────────────────────────────────────────


async def test_past_the_limit_the_poll_answers_slow_down(monkeypatch, redis, store) -> None:
    _limits(monkeypatch, minute=2)
    assert [(await _poll()).json()["error"] for _ in range(2)] == ["authorization_pending"] * 2
    for got in (await _poll(), await _poll(content=b"no json"), await _poll(kind="text/plain"),
                await _poll(query="?a=1"), await _poll(content=b"x" * 5_000)):
        # The count is the first act, so the body and its checks change nothing.
        assert (got.status_code, got.json()) == (400, {"error": "slow_down"})
        assert got.headers["cache-control"] == "no-store"
        assert "retry-after" not in got.headers
    assert store.polls == 2
    assert (await _poll(OTHER)).json() == {"error": "authorization_pending"}
    # The two doors share no count.
    assert (await _mcp(BAD)).status_code == 401


async def test_a_poll_with_the_pairing_off_is_a_404_with_no_count(
    monkeypatch, redis, store,
) -> None:
    monkeypatch.setattr(get_settings(), "link_connector_orgs", "")
    _limits(monkeypatch, minute=0)
    assert ((await _poll()).status_code, redis.calls) == (404, 0)


# ── A fault, the operator and the logs ──────────────────────────────────────


@pytest.mark.parametrize("how", ["error", "hang", "slots"])
async def test_a_fault_of_the_counter_lets_each_request_pass(
    monkeypatch, redis, store, how,
) -> None:
    monkeypatch.setattr(door_count, "COUNT_TIMEOUT_S", 0.05)
    _limits(monkeypatch, minute=0)
    if how == "error":
        redis.fault = ConnectionError(f"{SOURCE} {GOOD}")
    elif how == "hang":
        redis.hang_s = 30.0
    else:
        monkeypatch.setattr(door_count._mcp, "slots", asyncio.Semaphore(0))
        monkeypatch.setattr(door_count._poll, "slots", asyncio.Semaphore(0))
    with structlog.testing.capture_logs() as logs:
        assert [(await _mcp()).status_code, (await _mcp(BAD)).status_code,
                (await _mcp(BAD)).status_code] == [200, 401, 401]
        assert [(await _poll()).json()["error"] for _ in range(2)] == [
            "authorization_pending"] * 2
    lines = [line for line in logs if line["event"] == "agent_edge.door_count_unavailable"]
    assert [line["door"] for line in lines] == ["mcp", "pair-poll"], "one line for each door"
    # It is unknown if the count ran, so nothing goes back.
    assert door_count._give_backs == set()
    assert all(v >= 0 for v in redis.data.values())


async def test_past_the_number_of_all_sources_the_edge_logs_one_line(
    monkeypatch, redis, store,
) -> None:
    _limits(monkeypatch, every=1)
    with structlog.testing.capture_logs() as logs:
        got = [(await _mcp(BAD, address=f"198.51.100.{n}")).status_code for n in range(4)]
    assert got == [401] * 4, "it refuses nothing"
    assert [line for line in logs if line["event"] == "agent_edge.door_count_alarm"] == [
        {"event": "agent_edge.door_count_alarm", "log_level": "error", "door": "mcp",
         "number": 1}]


async def test_no_line_and_no_key_holds_a_token_a_code_or_an_address(
    monkeypatch, redis, store,
) -> None:
    _limits(monkeypatch, minute=2, every=0)
    with structlog.testing.capture_logs() as logs:
        for token in (GOOD, BAD, BAD, BAD):
            await _mcp(token)
        for _ in range(3):
            await _poll()
        redis.fault = ConnectionError(f"{SOURCE} {GOOD}")
        await _mcp(GOOD_2, address=OTHER)

        def _broken(**_: Any) -> Any:
            raise RuntimeError(f"{SOURCE} {GOOD}")

        monkeypatch.setattr(tenant_redis, "get_tenant_redis", _broken)
        monkeypatch.setattr(oauth_limit, "_last_line", {})
        await _mcp(BAD, address=OTHER)
    assert [line["error"] for line in logs if line["event"].endswith("unavailable")] == [
        "ConnectionError", "RuntimeError"]
    await _settle()
    text = json.dumps([logs, list(redis.data)], default=str)
    for value in (GOOD, GOOD_2, BAD, CODE, SOURCE, OTHER,
                  *(agent_tokens.hash_token(t) for t in (GOOD, GOOD_2, BAD))):
        assert value not in text


async def test_the_counts_share_nothing_with_the_oauth_routes(monkeypatch, redis, store) -> None:
    _limits(monkeypatch, minute=0)
    assert (await _mcp(BAD)).status_code == 429
    assert oauth_limit._refused == {}
    assert door_count.DOOR_ID != oauth_limit.DOOR_ID
    assert door_count._mcp.slots is not oauth_limit._slots
    assert door_count._mcp.refused and not door_count._poll.refused
