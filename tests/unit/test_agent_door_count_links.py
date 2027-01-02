"""WS-MCP EA-7d (task 7572): the request count on the connector routes.

Spec: ``project-docs/specs/external_agent_access.md`` §15, row EA-7d. The count
is ``agent_edge/door_count.py``. ``connector_link`` uses it for the poll, the
reply and the revoke, and ``connector_pairing.start`` for the pairing start.

It runs the real edge app over the fakes of ``test_connector_link_door.py`` (the
store and the queue) and of ``test_agent_oauth_limit.py`` (the counter, under
the real ``TenantRedis``). The real ``LinkApi`` of the program reads the answers.

What it pins:

* With the setting off, each answer is the one of before, and nothing counts.
* Past the limit a poll and a reply answer 429, and never the 401 that deletes a
  credential. A revoke answers 403. None of them makes a lookup.
* A live credential leaves the count, and a full address does not stop it.
* A held poll takes one count, and it holds no slot while it waits.
* A revoke, and a lookup that finds none, take a credential out of the memo.
* The start counts right before the database, after the checks of the body.
* No log line and no key holds a credential or an address.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
import structlog
from acb_auth import agent_tokens
from acb_auth import connector_link as link
from acb_auth import connector_pairing as pairing
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from agent_edge import app as edge_app
from agent_edge import connector_link, door_count, oauth_limit

from tests.unit._door_clock import hold_door_clock
from tests.unit.test_agent_oauth_limit import _FakeRedis
from tests.unit.test_connector_link_door import (  # noqa: F401
    CRED,
    ORG,
    OTHER_CRED,
    POLL,
    FakeRedis,
    Store,
    _enqueue,
    _reply,
    door,
    store,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/connectors/tally_bridge"))

from tally_bridge.transport.link import protocol as p
from tally_bridge.transport.link.api import LinkApi

POLL_AT, REPLY_AT, REVOKE_AT = (
    "/connectors/link/poll", "/connectors/link/reply", "/connectors/link/revoke")
START_AT, PAIR_POLL_AT = "/connectors/pair/start", "/connectors/pair/poll"
SOURCE, OTHER = "203.0.113.9", "198.51.100.7"
BAD = "mlc_" + "Z" * 43
START = {"kind": "tally", "machine": "ACCOUNTS-PC", "version": "0.1.0",
         "domain": "acme.example"}
REVOKED, LIMITED = (401, "revoked"), (429, "rate_limited")
NOT_NOW = (403, "too_many_requests")
OUTAGE = (503, "temporarily_unavailable")


class _Redis(FakeRedis):
    """The queue of the link, and the counter of the limits."""

    def __init__(self) -> None:
        super().__init__()
        self.counter = _FakeRedis()

    def pipeline(self, transaction: bool = False) -> Any:
        return self.counter.pipeline(transaction=transaction)


@pytest.fixture
def redis(monkeypatch) -> _Redis:
    fake = _Redis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    return fake


@pytest.fixture(autouse=True)
def _on(monkeypatch, door) -> None:  # noqa: F811
    """The setting is on, and the process is fresh."""
    monkeypatch.setattr(get_settings(), "agent_door_limit_enabled", True)
    monkeypatch.setattr(link, "HOLD_S", 0.1)
    monkeypatch.setattr(oauth_limit, "_last_line", {})
    monkeypatch.setattr(door_count, "_live", {})
    monkeypatch.setattr(door_count, "_give_backs", set())
    slots = asyncio.Semaphore(door_count.POLL_AT_ONCE)
    monkeypatch.setattr(door_count, "_poll", door_count._Door("pair-poll", slots))
    monkeypatch.setattr(door_count, "_link", door_count._Door("link", slots, live={}))
    monkeypatch.setattr(door_count, "_start", door_count._Door("pair-start", slots))
    _limits(monkeypatch)
    monkeypatch.setattr(door_count, "COUNT_TIMEOUT_S", 60.0)
    monkeypatch.setattr(door_count, "GIVE_BACK_TIMEOUT_S", 60.0)
    hold_door_clock(monkeypatch)


def _limits(monkeypatch, *, links: int = 1_000, start: int = 1_000) -> None:
    window = door_limiter.Window
    monkeypatch.setattr(door_count._link, "source", (window("minute", 60, links),))
    monkeypatch.setattr(door_count._start, "source",
                        (window("minute", 60, start), window("hour", 3_600, 1_000)))


async def _settle() -> None:
    while door_count._give_backs:
        await asyncio.gather(*door_count._give_backs)
        await asyncio.sleep(0)


def _count(redis: _Redis, action: str = "link") -> int:
    return sum(v for k, v in redis.counter.data.items()
               if f":{door_count.DOOR_ID}:{action}:" in k and ":minute:" in k)


def _hash(cred: str) -> str:
    return agent_tokens.hash_token(cred)


def _transport(address: str = SOURCE) -> httpx.ASGITransport:
    return httpx.ASGITransport(app=edge_app.create_app(), client=(address, 0))


async def _raw(path: str, body: Any = None, cred: str | None = BAD, *,
               address: str = SOURCE) -> httpx.Response:
    headers = {} if cred is None else {"authorization": f"Bearer {cred}"}
    async with httpx.AsyncClient(transport=_transport(address),
                                 base_url="http://edge.test") as http:
        return await http.post(path, json=body if body is not None else {}, headers=headers)


def _body(path: str) -> Any:
    return {POLL_AT: POLL, REPLY_AT: _reply(str(uuid.uuid4())), REVOKE_AT: {}}[path]


async def _ask(path: str = POLL_AT, cred: str | None = BAD, **kw: Any) -> tuple[int, str | None]:
    got = await _raw(path, _body(path), cred, **kw)
    return got.status_code, got.json().get("error")


async def _fill(monkeypatch) -> None:
    """Leave no room for SOURCE in the count of the link routes."""
    _limits(monkeypatch, links=1)
    assert await _ask() == REVOKED
    assert await _ask() == LIMITED


@pytest.fixture
def starts(monkeypatch) -> list[Any]:
    """The pairing starts that reached the store."""
    seen: list[Any] = []

    async def start(fields: Any, client_addr: str | None) -> pairing.Started:
        seen.append(client_addr)
        return pairing.Started(device_code="d" * 43, user_code="ABCD-EFGH", expires_in=600,
                               interval=5, pairing_id="p-1")

    monkeypatch.setattr(pairing, "start", start)
    return seen


# ── The setting and the numbers ─────────────────────────────────────────────


def test_the_numbers_and_the_slots(monkeypatch) -> None:
    spec = importlib.util.find_spec("agent_edge.door_count")
    assert spec is not None and spec.loader is not None
    fresh = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, fresh)  # the dataclasses need it
    spec.loader.exec_module(fresh)
    assert fresh._link.slots is fresh._poll.slots and fresh._start.slots is fresh._poll.slots
    assert fresh._memo(fresh._link) is not fresh._live
    assert fresh._memo(fresh._mcp) is fresh._memo(fresh._machine) is fresh._live
    doors = (fresh._mcp, fresh._poll, fresh._machine, fresh._link, fresh._start)
    assert len({d.action for d in doors}) == 5, "each door has a count of its own"
    window = door_limiter.Window
    assert fresh._link.source == (window("minute", 60, 600),)
    assert fresh._link.site == (window("minute", 60, 2_400),)
    assert fresh._start.source == (window("minute", 60, 30), window("hour", 3_600, 300))
    assert fresh._start.site == (window("minute", 60, 120),)
    # The count of the database stays the narrow one.
    assert fresh._start.source[1].limit > pairing.START_LIMIT


async def test_with_the_setting_off_nothing_counts_and_no_answer_changes(
    monkeypatch, redis, store, starts,  # noqa: F811
) -> None:
    monkeypatch.setattr(get_settings(), "agent_door_limit_enabled", False)
    _limits(monkeypatch, links=0, start=0)
    assert [await _ask(path) for path in (POLL_AT, REPLY_AT)] == [REVOKED] * 2
    assert await _ask(REVOKE_AT) == (200, None)
    assert await _ask(cred=CRED) == (200, None)
    assert (await _raw(START_AT, START, None)).status_code == 200 and len(starts) == 1
    door_count.remember_link(CRED)
    assert redis.counter.calls == 0
    assert (door_count._link.live, door_count._link.refused, door_count._give_backs) == (
        {}, {}, set())


# ── Past the limit ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(("path", "answer"), [
    (POLL_AT, LIMITED), (REPLY_AT, LIMITED), (REVOKE_AT, NOT_NOW)])
async def test_past_the_limit_a_route_makes_no_lookup(
    monkeypatch, redis, store, path, answer,  # noqa: F811
) -> None:
    await _fill(monkeypatch)
    store.lookups, store.revoked[:] = 0, []
    got = await _raw(path, _body(path), OTHER_CRED)
    assert (got.status_code, got.json()) == (answer[0], {"error": answer[1]})
    assert got.headers["retry-after"] == "60" and got.headers["cache-control"] == "no-store"
    assert (store.lookups, store.revoked) == (0, [])
    assert OTHER_CRED in store.creds, "the credential still lives"
    assert (await _ask(path, address=OTHER))[0] in (200, 401), "another source has its own"


async def test_the_program_keeps_its_credential_at_each_refusal(
    monkeypatch, redis, starts,
) -> None:
    """The real client: a 429 is an error that it tries again, a revoke says that
    it did not happen, and no refusal reads as ``Revoked``."""
    await _fill(monkeypatch)
    api = LinkApi("http://edge.test", transport=_transport())
    answer = p.LinkReply(id="r-1", status=200, headers={}, body="{}")
    for call in (lambda: api.poll(CRED, True, "0.1.0"), lambda: api.reply(CRED, answer)):
        with pytest.raises(p.LinkError, match="429") as failed:
            await call()
        assert not isinstance(failed.value, p.Revoked)
    with pytest.raises(p.Refused, match="403"):
        await api.revoke(CRED)
    _limits(monkeypatch, start=0)
    with pytest.raises(p.LinkError, match="429"):
        await api.pair_start("acme.example", "ACCOUNTS-PC", "0.1.0")


async def test_a_request_with_no_lookup_takes_no_count(redis, store) -> None:  # noqa: F811
    for path in (POLL_AT, REPLY_AT, REVOKE_AT):
        assert await _ask(path, None) == (401, "invalid_token")
        assert await _ask(path, "not-a-link-credential") == (401, "invalid_token")
    assert (await _raw(POLL_AT, [], BAD)).status_code == 400
    assert redis.counter.calls == 0


# ── A live credential ───────────────────────────────────────────────────────


@pytest.mark.parametrize("path", [POLL_AT, REPLY_AT, REVOKE_AT])
async def test_a_live_credential_leaves_the_count(redis, path) -> None:
    assert (await _ask(path, CRED))[0] in (200, 404)
    await _settle()
    assert redis.counter.calls > 0 and _count(redis) == 0


async def test_a_reply_of_a_live_credential_arrives_at_a_full_address(
    monkeypatch, redis, store,  # noqa: F811
) -> None:
    assert await _ask(cred=CRED) == (200, None)
    await _settle()
    await _fill(monkeypatch)
    rid = await _enqueue()
    api = LinkApi("http://edge.test", transport=_transport())
    [request] = await api.poll(CRED, True, "0.1.0")
    assert request.id == rid
    got = await _raw(REPLY_AT, _reply(rid), CRED)
    assert got.status_code == 200
    await api.revoke(CRED)
    assert CRED not in store.creds


async def test_a_held_poll_takes_one_count_and_holds_no_slot(
    monkeypatch, redis, store,  # noqa: F811
) -> None:
    monkeypatch.setattr(link, "HOLD_S", 1.0)
    took: list[int] = []
    take = door_limiter.take_public

    async def counted(*args: Any, **kw: Any) -> Any:
        took.append(1)
        return await take(*args, **kw)

    monkeypatch.setattr(door_limiter, "take_public", counted)
    held = asyncio.create_task(_ask(cred=CRED))
    while not redis.calls.get("xrange"):
        await asyncio.sleep(0.01)
    await _settle()
    assert not held.done()
    assert door_count._poll.slots._value == door_count.POLL_AT_ONCE
    assert _count(redis) == 0, "the room is free while the poll waits"
    assert await held == (200, None)
    assert store.lookups > 1 and len(took) == 1


async def test_a_credential_from_the_pairing_poll_skips_the_count(monkeypatch, redis) -> None:
    async def paired(_code: object) -> pairing.Paired:
        return pairing.Paired(credential=CRED, connector_id="c-1", company_name="Acme")

    monkeypatch.setattr(pairing, "poll", paired)
    got = await _raw(PAIR_POLL_AT, {"device_code": "d" * 43}, None)
    assert got.status_code == 200 and got.json()["credential"] == CRED
    assert list(door_count._link.live) == [_hash(CRED)] and door_count._live == {}
    await _fill(monkeypatch)
    assert await _ask(cred=CRED) == (200, None)


@pytest.mark.parametrize("how", ["program", "admin", "held"])
async def test_an_ended_credential_leaves_the_memo(
    monkeypatch, redis, store, how,  # noqa: F811
) -> None:
    assert await _ask(cred=CRED) == (200, None)
    assert _hash(CRED) in door_count._link.live
    if how == "program":
        assert await _ask(REVOKE_AT, CRED) == (200, None)
    elif how == "admin":
        del store.creds[CRED]
        assert await _ask(cred=CRED) == REVOKED
    else:
        monkeypatch.setattr(link, "HOLD_S", 0.5)
        redis.calls.clear()
        held = asyncio.create_task(_ask(cred=CRED))
        while not redis.calls.get("xrange"):
            await asyncio.sleep(0.01)
        del store.creds[CRED]
        assert await held == REVOKED
    assert _hash(CRED) not in door_count._link.live


async def test_an_outage_keeps_the_memo(monkeypatch, redis, store) -> None:  # noqa: F811
    assert await _ask(cred=CRED) == (200, None)
    store.fail = True
    assert await _ask(cred=CRED) == OUTAGE

    async def down(*_a: Any, **_k: Any) -> Any:
        raise ConnectionRefusedError("database down")

    monkeypatch.setattr(pairing, "revoke_link", down)
    assert await _ask(REVOKE_AT, CRED) == OUTAGE
    assert _hash(CRED) in door_count._link.live


async def test_a_credential_that_is_not_live_stays_in_the_count(
    monkeypatch, redis, store,  # noqa: F811
) -> None:
    """Also at a revoke, which answers 200, and at an outage, which knows nothing."""
    assert await _ask(REVOKE_AT) == (200, None)
    await _settle()
    assert _count(redis) == 1
    store.fail = True
    assert [await _ask(path) for path in (POLL_AT, REPLY_AT)] == [OUTAGE] * 2
    await _settle()
    assert _count(redis) == 3 and door_count._link.live == {}


async def test_an_organization_off_the_flag_keeps_its_place(monkeypatch, redis) -> None:
    monkeypatch.setattr(get_settings(), "link_connector_orgs", "another")
    assert await _ask(cred=CRED) == (403, "not_allowed")
    await _settle()
    assert _count(redis) == 0 and _hash(CRED) in door_count._link.live


async def test_a_dead_counter_refuses_nobody(redis) -> None:
    redis.counter.fault = ConnectionError("down")
    assert await _ask(cred=CRED) == (200, None)
    assert await _ask() == REVOKED


# ── The pairing start ───────────────────────────────────────────────────────


async def test_the_start_counts_after_the_body_and_before_the_store(
    monkeypatch, redis, starts,
) -> None:
    _limits(monkeypatch, start=2)
    for bad in ({}, {**START, "kind": "?"}):
        assert (await _raw(START_AT, bad, None)).status_code == 400
    assert redis.counter.calls == 0
    for _ in range(2):
        assert (await _raw(START_AT, START, None)).status_code == 200
    got = await _raw(START_AT, START, None)
    assert (got.status_code, got.json()) == (429, {"error": "rate_limited"})
    assert got.headers["retry-after"] == "60" and len(starts) == 2
    await _settle()
    assert _count(redis, "pair-start") == 2, "a refused start leaves the count"
    assert await _ask() == REVOKED, "the link routes have a count of their own"
    assert (await _raw(START_AT, START, None, address=OTHER)).status_code == 200


# ── What the edge keeps ─────────────────────────────────────────────────────


async def test_no_log_line_and_no_key_names_the_caller(monkeypatch, redis) -> None:
    with structlog.testing.capture_logs() as lines:
        await _ask(cred=CRED)
        await _fill(monkeypatch)
        await _ask(REVOKE_AT)
        redis.counter.fault = ConnectionError("down")
        await _ask(cred=OTHER_CRED, address=OTHER)
    assert any(x["event"] == "agent_edge.door_count_unavailable" for x in lines)
    text = json.dumps([lines, list(redis.counter.data)], default=str)
    for secret in (CRED, OTHER_CRED, BAD, _hash(CRED), _hash(BAD), SOURCE, OTHER, ORG):
        assert secret not in text


def test_each_route_counts_before_its_first_lookup() -> None:
    """The three handlers use the one door. A new route must use it too."""
    import inspect

    for handler in (connector_link.poll, connector_link.reply):
        text = inspect.getsource(handler)
        assert "_first(request, raw)" in text
        assert text.index("_first(") < (text + "_credential(").index("_credential(")
    text = inspect.getsource(connector_link.revoke)
    assert text.index("enter_link(") < text.index("revoke_link(")
