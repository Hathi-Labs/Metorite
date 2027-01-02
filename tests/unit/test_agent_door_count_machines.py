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
  with no lookup and no read of the body. Each minute has room again.
* The three routes share one count, and ``/mcp`` has another.
* A live token leaves the count, and a full address does not stop it.
* ``revoked`` gives its token a place for some requests, and no endless one.
* One request takes one count, also with a second lookup.
* A lookup with no answer keeps the place of a live token.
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
    _limits(monkeypatch)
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


def _limits(monkeypatch, *, minute: int = 1_000, mcp: int = 1_000) -> None:
    window = door_limiter.Window
    monkeypatch.setattr(door_count._machine, "source", (window("minute", 60, minute),))
    monkeypatch.setattr(door_count, "SOURCE_WINDOWS", (window("minute", 60, mcp),))


async def _settle() -> None:
    while door_count._give_backs:
        await asyncio.gather(*door_count._give_backs)
        await asyncio.sleep(0)


def _count(redis: _FakeRedis, action: str = "machine") -> int:
    return sum(v for k, v in redis.data.items() if f":{door_count.DOOR_ID}:{action}:" in k)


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


def test_the_numbers_and_the_slots(monkeypatch) -> None:
    """The shared pool has 16 connections, so the routes use the slots of /mcp."""
    spec = importlib.util.find_spec("agent_edge.door_count")
    assert spec is not None and spec.loader is not None
    fresh = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, fresh)  # the dataclasses need it
    spec.loader.exec_module(fresh)
    assert fresh._machine.slots is fresh._mcp.slots
    assert fresh._machine.slots is not fresh._poll.slots
    assert fresh._machine.refused is not fresh._mcp.refused
    window = door_limiter.Window
    # ⚠️ No hour: an order to stop must not wait for the end of one.
    assert fresh._machine.source == (window("minute", 60, 600),)
    assert fresh._machine.site == (window("minute", 60, 2_400),)
    assert (fresh._mcp.source, fresh._poll.source) == (None, None)
    assert (fresh.PLACE_FOR_S, fresh.PLACE_USES) == (600.0, 5)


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


async def test_the_next_minute_has_room_again(monkeypatch, redis, lookups) -> None:
    clock = SimpleNamespace(at=1_800_000_000.0)
    monkeypatch.setattr(door_limiter, "time", SimpleNamespace(time=lambda: clock.at))
    mono = SimpleNamespace(monotonic=lambda: clock.at)
    monkeypatch.setattr(door_count, "time", mono)
    monkeypatch.setattr(oauth_limit, "time", mono)
    _limits(monkeypatch, minute=1)
    for _ in range(50):
        assert await _ask() == INVALID
        got = await _raw(SYNC, BAD)
        assert (got.status_code, got.headers["retry-after"]) == (429, "60")
        clock.at += int(got.headers["retry-after"])


async def test_an_ipv6_site_has_a_count_too(monkeypatch, redis, lookups) -> None:
    monkeypatch.setattr(door_count._machine, "site", (door_limiter.Window("minute", 60, 2),))
    got = [await _ask(address=f"2001:db8:1:{n}::1") for n in range(3)]
    assert got == [INVALID, INVALID, LIMITED]


async def test_the_three_routes_share_one_count_apart_from_mcp(
    monkeypatch, redis, lookups,
) -> None:
    _limits(monkeypatch, minute=3, mcp=3)
    assert [await _ask(path=p) for p in ROUTES] == [INVALID] * 3
    assert [await _ask(path=p) for p in ROUTES] == [LIMITED] * 3
    assert await _mcp(BAD) == 401, "/mcp has room"
    assert [await _mcp(BAD) for _ in range(3)] == [401, 401, 429]
    assert await _ask(address=OTHER) == INVALID
    await _settle()
    assert (_count(redis), _count(redis, "mcp")) == (4, 3)


async def test_a_full_mcp_does_not_stop_a_machine(monkeypatch, redis, lookups) -> None:
    _limits(monkeypatch, mcp=1)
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
    assert _count(redis) == 0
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
    assert _count(redis) == 0 and len(door_count._live) == 1


async def test_mcp_and_the_machine_routes_share_the_memo_of_live_tokens(
    monkeypatch, redis, lookups,
) -> None:
    assert await _mcp(TOKEN) == 200
    _limits(monkeypatch, minute=0)
    assert (await _raw()).status_code == 200
    door_count._live.clear()
    assert await _ask(TOKEN) == LIMITED


# ── `revoked` ───────────────────────────────────────────────────────────────


async def test_a_second_revoked_arrives_at_a_full_address(
    monkeypatch, redis, lookups,
) -> None:
    """A Foreman stops its jobs after two such answers in a row (C3). Here the
    edge did not know the token before."""
    _limits(monkeypatch, minute=2)
    assert await _ask(DEAD) == REVOKED
    assert [await _ask() for _ in range(2)] == [INVALID, LIMITED]
    assert await _ask(DEAD) == REVOKED


async def test_a_live_token_that_a_person_revokes_hears_it_two_times(
    monkeypatch, redis, door, lookups,  # noqa: F811
) -> None:
    door.live[DEAD] = door.live[TOKEN]
    assert (await _raw(SYNC, DEAD)).status_code == 200
    _limits(monkeypatch, minute=0)
    del door.live[DEAD]
    assert [await _ask(DEAD) for _ in range(2)] == [REVOKED] * 2
    assert door_count._live == {}


async def test_mcp_does_not_end_the_place_of_a_machine(monkeypatch, redis, lookups) -> None:
    _limits(monkeypatch, minute=1)
    assert await _ask(DEAD) == REVOKED
    assert await _mcp(DEAD, OTHER) == 401
    assert await _ask(DEAD) == REVOKED


async def test_the_places_after_revoked_have_an_end(monkeypatch, redis, lookups) -> None:
    """A dead token meets the count again after some requests."""
    _limits(monkeypatch, minute=1)
    got = [await _ask(DEAD) for _ in range(door_count.PLACE_USES + 2)]
    assert got == [*[REVOKED] * (door_count.PLACE_USES + 1), LIMITED]
    assert lookups.calls == door_count.PLACE_USES + 1


async def test_a_place_ends_by_time_too(monkeypatch, redis, lookups) -> None:
    clock = SimpleNamespace(at=1_000.0)
    monkeypatch.setattr(door_count, "time", SimpleNamespace(monotonic=lambda: clock.at))
    _limits(monkeypatch, minute=1)
    assert await _ask(DEAD) == REVOKED
    clock.at += door_count.PLACE_FOR_S - 1
    assert await _ask(DEAD) == REVOKED, "this answer gives no later end"
    clock.at += 1
    assert await _ask(DEAD) == LIMITED


async def test_the_places_have_a_size(monkeypatch) -> None:
    monkeypatch.setattr(door_count, "LIVE_MAX", 2)
    door_ = door_count._machine
    for name in ("a", "b", "c"):
        door_count.Entry(token_hash=name, door=door_).revoked()
    assert list(door_.places) == ["b", "c"]


async def test_a_plain_dead_token_loses_its_place(monkeypatch, redis, lookups) -> None:
    _limits(monkeypatch, minute=0)
    door_count._note_live(agent_tokens.hash_token(BAD))
    assert [await _ask(), await _ask()] == [INVALID, LIMITED]


async def test_two_lookups_take_one_count(redis, door, lookups) -> None:  # noqa: F811
    assert await _ask(DEAD) == REVOKED
    await _settle()
    assert (lookups.calls, door.read_again) == (1, [DEAD])
    assert _count(redis) == 1


# ── An outage and a fault of the counter ────────────────────────────────────


@pytest.mark.parametrize(("error", "answer"), [(_Outage(), OUTAGE), (RuntimeError("x"), INVALID)],
                         ids=["outage", "another error"])
@pytest.mark.parametrize("which", ["fault", "again_fault"])
async def test_a_lookup_with_no_answer_keeps_the_place_of_a_live_token(
    monkeypatch, redis, lookups, which, error, answer,
) -> None:
    setattr(lookups, which, error)
    assert await _ask(DEAD) == answer
    await _settle()
    assert _count(redis) == 1
    door_count._note_live(agent_tokens.hash_token(DEAD))
    _limits(monkeypatch, minute=0)
    assert [await _ask(DEAD) for _ in range(2)] == [answer] * 2
    setattr(lookups, which, None)
    assert await _ask(DEAD) == REVOKED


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
