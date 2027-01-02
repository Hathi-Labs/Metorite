"""WS-MCP EA-7c (task 7560): the request count on the three routes of a machine.

Spec: ``project-docs/specs/external_agent_access.md`` §15, row EA-7c. The count
is ``agent_edge/door_count.py``, and ``foreman_door._caller`` is the one place
that uses it for ``/foreman/sync``, ``/foreman/map`` and ``/foreman/log``.

It runs the real edge app over the fakes of ``test_foreman_door.py`` (the store
and the gateway) and of ``test_agent_oauth_limit.py`` (Redis, under the real
``TenantRedis``). The case on a real Redis is in ``test_public_door_r8.py``.

What it pins:

* With the setting off, each answer is the one of before, and nothing counts.
* Past the limit each route answers 429 ``rate_limited`` with ``Retry-After``,
  60 seconds at most, with no lookup and no read of the body.
* The three routes share one count, and ``/mcp`` has another.
* A live token leaves the count, and a full address does not stop it.
* ``revoked`` keeps the place of its token, for a short time and not longer.
* One request takes one count, also with a second lookup.
* An outage of either lookup gives the hour back and keeps the minute.
* No log line and no key holds a token, a hash or an address.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import structlog
from acb_auth import agent_tokens
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from agent_edge import app as edge_app
from agent_edge import bearer, door_count, foreman_door, oauth_limit

from tests.unit._door_clock import hold_door_clock
from tests.unit.test_agent_oauth_limit import _FakeRedis
from tests.unit.test_foreman_door import DEAD, ORG, TOKEN, door  # noqa: F401

SYNC, MAP, LOG = "/foreman/sync", "/foreman/map", "/foreman/log"
ROUTES = (SYNC, MAP, LOG)
SOURCE, OTHER = "203.0.113.9", "198.51.100.7"
#: A token with the box prefix that the store does not know.
BAD = "mbt_" + "Z" * 43
REVOKED, INVALID = (401, "revoked"), (401, "invalid_token")
LIMITED, OUTAGE = (429, "rate_limited"), (503, "temporarily_unavailable")


class _Outage(Exception):
    """An error that the edge reads as an outage of the database."""


@pytest.fixture
def redis(monkeypatch) -> _FakeRedis:
    fake = _FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    return fake


@pytest.fixture(autouse=True)
def _on(monkeypatch, door) -> None:  # noqa: F811
    """The setting and the three routes are on, and the process is fresh."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_door_limit_enabled", True)
    monkeypatch.setattr(settings, "foreman_map_orgs", ORG)
    monkeypatch.setattr(settings, "forge_log_orgs", ORG)
    monkeypatch.setattr(oauth_limit, "_last_line", {})
    monkeypatch.setattr(door_count, "_live", {})
    monkeypatch.setattr(door_count, "_give_backs", set())
    slots = asyncio.Semaphore(door_count.MCP_AT_ONCE)
    monkeypatch.setattr(door_count, "_mcp", door_count._Door("mcp", slots))
    monkeypatch.setattr(door_count, "_machine", door_count._Door("machine", slots))
    monkeypatch.setattr(door_count, "COUNT_TIMEOUT_S", 60.0)
    monkeypatch.setattr(door_count, "GIVE_BACK_TIMEOUT_S", 60.0)
    for module in (bearer, foreman_door):
        monkeypatch.setattr(module, "is_db_outage", lambda exc: isinstance(exc, _Outage))
    hold_door_clock(monkeypatch)


@pytest.fixture
def lookups(monkeypatch, door) -> SimpleNamespace:  # noqa: F811
    """The first lookup with its calls. ``fault`` breaks it, and ``again_fault``
    breaks the second one."""
    seen = SimpleNamespace(calls=0, fault=None, again_fault=None)
    first, second = agent_tokens.lookup_token, agent_tokens.box_revoked_by_person

    async def lookup(raw: str, **kw: Any) -> Any:
        seen.calls += 1
        if seen.fault is not None:
            raise seen.fault
        return await first(raw, **kw)

    async def again(raw: str) -> Any:
        if seen.again_fault is not None:
            raise seen.again_fault
        return await second(raw)

    monkeypatch.setattr(agent_tokens, "lookup_token", lookup)
    monkeypatch.setattr(agent_tokens, "box_revoked_by_person", again)
    return seen


def _limits(monkeypatch, *, minute: int = 1_000, hour: int = 1_000) -> None:
    window = door_limiter.Window
    monkeypatch.setattr(door_count, "SOURCE_WINDOWS", (
        window("minute", 60, minute), window("hour", 3_600, hour)))


async def _settle() -> None:
    while door_count._give_backs:
        await asyncio.gather(*door_count._give_backs)
        await asyncio.sleep(0)


def _counts(redis: _FakeRedis, action: str = "machine") -> tuple[int, int]:
    """What the source of *action* has in the minute and in the hour."""
    return tuple(  # type: ignore[return-value]
        sum(v for k, v in redis.data.items() if f":{door_count.DOOR_ID}:{action}:{w}:" in k)
        for w in ("minute", "hour"))


async def _raw(path: str = SYNC, token: str | None = TOKEN, *, address: str = SOURCE,
               content: Any = b"{}", headers: list[tuple[str, str]] | None = None,
               ) -> httpx.Response:
    sent = [("content-type", "application/json"), *(headers or [])]
    if token is not None:
        sent.append(("authorization", f"Bearer {token}"))
    transport = httpx.ASGITransport(app=edge_app.create_app(), client=(address, 0))
    async with httpx.AsyncClient(transport=transport, base_url="http://edge.test") as http:
        return await http.request(
            "GET" if path == MAP else "POST", path, headers=sent,
            content=None if path == MAP else content)


async def _ask(token: str | None = BAD, path: str = SYNC, **kw: Any) -> tuple[int, str | None]:
    got = await _raw(path, token, **kw)
    return got.status_code, got.json().get("error")


async def _mcp(token: str, address: str = SOURCE) -> int:
    transport = httpx.ASGITransport(app=edge_app.create_app(), client=(address, 0))
    async with httpx.AsyncClient(
            transport=transport, base_url="https://mcp.metorite.com") as http:
        got = await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                              headers={"authorization": f"Bearer {token}"})
    return got.status_code


# ── The setting and the numbers ─────────────────────────────────────────────


def test_the_machine_routes_add_no_slot(monkeypatch) -> None:
    """The shared pool has 16 connections, so the routes use the slots of /mcp."""
    spec = importlib.util.find_spec("agent_edge.door_count")
    assert spec is not None and spec.loader is not None
    fresh = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, fresh)  # the dataclasses need it
    spec.loader.exec_module(fresh)
    assert fresh._machine.slots is fresh._mcp.slots
    assert fresh._machine.slots is not fresh._poll.slots
    assert fresh._machine.refused is not fresh._mcp.refused
    assert (fresh.MACHINE_WAIT_MAX_S, fresh.REVOKED_FOR_S) == (60, 600.0)


@pytest.mark.parametrize("path", ROUTES)
async def test_with_the_setting_off_nothing_counts_and_no_answer_changes(
    monkeypatch, door, path,  # noqa: F811
) -> None:
    reached: list[int] = []

    def _touched(**_: Any) -> Any:
        reached.append(1)
        raise AssertionError("Redis was reached")

    monkeypatch.setattr(tenant_redis, "get_tenant_redis", _touched)
    monkeypatch.setattr(get_settings(), "agent_door_limit_enabled", False)
    _limits(monkeypatch, minute=0)
    door.answer = httpx.Response(404, json={"detail": "Not Found"})
    assert (await _raw(path)).status_code == 404 and len(door.sent) == 1
    assert [await _ask(t, path) for t in (BAD, DEAD, None)] == [INVALID, REVOKED, INVALID]
    assert (door_count._live, door_count._machine.refused, door_count._give_backs) == (
        {}, {}, set())
    assert reached == []


# ── Past the limit ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", ROUTES)
async def test_past_the_limit_a_route_answers_429_with_no_lookup(
    monkeypatch, redis, door, lookups, path,  # noqa: F811
) -> None:
    _limits(monkeypatch, minute=2)
    assert [await _ask(path=path) for _ in range(2)] == [INVALID] * 2
    lookups.calls, door.read_again[:] = 0, []
    read: list[int] = []

    async def body():
        read.append(1)
        yield b"{}"

    for token in (BAD, DEAD):
        got = await _raw(path, token, content=body())
        assert (got.status_code, got.json()) == (429, {"error": "rate_limited"})
        assert got.headers["retry-after"] == "60"
        assert got.headers["cache-control"] == "no-store"
    assert (lookups.calls, door.read_again, door.sent, read) == (0, [], [], [])
    assert await _ask(path=path, address=OTHER) == INVALID, "another source has its own"


async def test_a_full_hour_asks_for_60_seconds_at_most(monkeypatch, redis, lookups) -> None:
    """A machine that waits for the end of the hour gets its orders too late."""
    _limits(monkeypatch, hour=1)
    assert await _ask() == INVALID
    for _ in range(2):  # the count first, then the memo of refusals
        got = await _raw(SYNC, BAD)
        assert (got.status_code, got.headers["retry-after"]) == (429, "60")
    assert max(door_count._machine.refused.values()) > 0


async def test_the_three_routes_share_one_count_apart_from_mcp(
    monkeypatch, redis, lookups,
) -> None:
    _limits(monkeypatch, minute=3)
    assert [await _ask(path=p) for p in ROUTES] == [INVALID] * 3
    assert [await _ask(path=p) for p in ROUTES] == [LIMITED] * 3
    assert await _mcp(BAD) == 401, "/mcp has room"
    assert [await _mcp(BAD) for _ in range(3)] == [401, 401, 429]
    assert await _ask(address=OTHER) == INVALID
    await _settle()
    assert (_counts(redis)[0], _counts(redis, "mcp")[0]) == (4, 3)


async def test_a_full_mcp_does_not_stop_a_machine(monkeypatch, redis, lookups) -> None:
    _limits(monkeypatch, minute=1)
    assert [await _mcp(BAD) for _ in range(2)] == [401, 429]
    assert await _ask() == INVALID


@pytest.mark.parametrize(("token", "headers"), [
    (None, None), ("x" * (bearer.MAX_TOKEN_CHARS + 1), None),
    (TOKEN, [("authorization", f"Bearer {TOKEN}")]),
], ids=["no token", "too long", "two tokens"])
async def test_a_request_with_no_lookup_takes_no_count(
    monkeypatch, redis, lookups, token, headers,
) -> None:
    _limits(monkeypatch, minute=0)
    assert await _ask(token, headers=headers) == INVALID
    assert (redis.calls, lookups.calls) == (0, 0)


# ── A live token ────────────────────────────────────────────────────────────


async def test_a_live_token_leaves_the_count_and_passes_a_full_address(
    monkeypatch, redis, door, lookups,  # noqa: F811
) -> None:
    _limits(monkeypatch, minute=2)
    assert (await _raw()).status_code == 200
    await _settle()
    assert _counts(redis) == (0, 0)
    assert [await _ask() for _ in range(3)] == [INVALID, INVALID, LIMITED]
    assert (await _raw()).status_code == 200
    assert lookups.calls == 4, "the lookup still runs"


async def test_a_live_token_of_an_organization_with_a_route_off_leaves_it_too(
    monkeypatch, redis, lookups,
) -> None:
    """The token is good, so the 404 of the flag says nothing on it."""
    monkeypatch.setattr(get_settings(), "forge_log_orgs", "")
    assert (await _raw(LOG)).status_code == 404
    await _settle()
    assert _counts(redis) == (0, 0) and len(door_count._live) == 1


async def test_mcp_and_the_machine_routes_share_the_memo_of_live_tokens(
    monkeypatch, redis, lookups,
) -> None:
    assert await _mcp(TOKEN) == 200
    _limits(monkeypatch, minute=0)
    assert (await _raw()).status_code == 200
    door_count._live.clear()
    assert await _ask(TOKEN) == LIMITED


# ── `revoked` ───────────────────────────────────────────────────────────────


async def test_a_revoked_machine_hears_it_two_times_at_a_full_address(
    monkeypatch, redis, door, lookups,  # noqa: F811
) -> None:
    """A Foreman stops its jobs after two `revoked` answers in a row, and a 429
    between them starts its count again (`forge.mjs`)."""
    door.live[DEAD] = door.live[TOKEN]
    _limits(monkeypatch, minute=2)
    assert (await _raw(SYNC, DEAD)).status_code == 200
    await _settle()
    assert [await _ask() for _ in range(3)] == [INVALID, INVALID, LIMITED]
    del door.live[DEAD]  # a person revokes the connection
    assert [await _ask(DEAD) for _ in range(3)] == [REVOKED] * 3


async def test_a_plain_dead_token_loses_its_place(
    monkeypatch, redis, door, lookups,  # noqa: F811
) -> None:
    _limits(monkeypatch, minute=0)
    door_count._note_live(agent_tokens.hash_token(BAD))
    assert [await _ask(), await _ask()] == [INVALID, LIMITED]


async def test_the_place_after_revoked_has_an_early_end(monkeypatch, redis, lookups) -> None:
    clock = SimpleNamespace(at=1_000.0)
    monkeypatch.setattr(door_count, "time", SimpleNamespace(monotonic=lambda: clock.at))
    _limits(monkeypatch, minute=0)
    door_count._note_live(agent_tokens.hash_token(DEAD))
    assert await _ask(DEAD) == REVOKED
    clock.at += door_count.REVOKED_FOR_S - 1
    assert await _ask(DEAD) == REVOKED, "this answer gives no later end"
    clock.at += 1
    assert await _ask(DEAD) == LIMITED


async def test_a_revoked_token_near_its_end_gets_no_later_end(
    monkeypatch, redis, lookups,
) -> None:
    clock = SimpleNamespace(at=1_000.0)
    monkeypatch.setattr(door_count, "time", SimpleNamespace(monotonic=lambda: clock.at))
    _limits(monkeypatch, minute=0)
    door_count._note_live(agent_tokens.hash_token(DEAD))
    clock.at += door_count.LIVE_FOR_S - 5
    assert await _ask(DEAD) == REVOKED
    clock.at += 5
    assert await _ask(DEAD) == LIMITED


async def test_a_revoked_token_with_no_entry_gets_none_and_takes_one_count(
    redis, door, lookups,  # noqa: F811
) -> None:
    assert await _ask(DEAD) == REVOKED
    await _settle()
    assert (lookups.calls, door.read_again) == (1, [DEAD]), "two lookups"
    assert _counts(redis) == (1, 1) and door_count._live == {}


# ── An outage and a fault of the counter ────────────────────────────────────


@pytest.mark.parametrize("which", ["fault", "again_fault"])
async def test_an_outage_of_a_lookup_gives_the_hour_back(
    redis, lookups, which,
) -> None:
    setattr(lookups, which, _Outage())
    assert await _ask(DEAD) == OUTAGE
    await _settle()
    assert _counts(redis) == (1, 0)
    door_count._note_live(agent_tokens.hash_token(DEAD))
    assert await _ask(DEAD) == OUTAGE
    assert len(door_count._live) == 1, "a 503 says nothing on the token"


@pytest.mark.parametrize("how", ["error", "hang", "slots"])
async def test_a_fault_of_the_counter_lets_each_request_pass(
    monkeypatch, redis, lookups, how,
) -> None:
    monkeypatch.setattr(door_count, "COUNT_TIMEOUT_S", 0.05)
    _limits(monkeypatch, minute=0)
    if how == "error":
        redis.fault = ConnectionError(f"{SOURCE} {BAD}")
    elif how == "hang":
        redis.hang_s = 30.0
    else:
        monkeypatch.setattr(door_count._machine, "slots", asyncio.Semaphore(0))
    with structlog.testing.capture_logs() as logs:
        assert (await _raw()).status_code == 200
        assert [await _ask(), await _ask(DEAD)] == [INVALID, REVOKED]
    assert [line["door"] for line in logs
            if line["event"] == "agent_edge.door_count_unavailable"] == ["machine"]
    assert door_count._give_backs == set(), "it is unknown if the count ran"


async def test_no_line_and_no_key_holds_a_token_a_hash_or_an_address(
    monkeypatch, redis, lookups,
) -> None:
    _limits(monkeypatch, minute=2)
    with structlog.testing.capture_logs() as logs:
        for token in (TOKEN, BAD, DEAD, BAD, BAD):
            await _ask(token)
        redis.fault = ConnectionError(f"{SOURCE} {BAD}")
        await _ask(BAD, address=OTHER)
    await _settle()
    assert redis.data
    text = json.dumps([logs, list(redis.data)], default=str)
    for value in (TOKEN, BAD, DEAD, SOURCE, OTHER,
                  *(agent_tokens.hash_token(t) for t in (TOKEN, BAD, DEAD))):
        assert value not in text
