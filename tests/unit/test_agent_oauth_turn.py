"""WS-55 EA-7a (task 7198): one database call of the OAuth routes at a time.

Spec: ``project-docs/specs/external_agent_access.md`` §15, row EA-7a. The code
is ``agent_edge/oauth_turn.py``. It runs the real edge app. The store functions
are stubs, and the Redis client of the count has a fault in each test, so the
turn is the only thing that orders the requests.

What it pins:

* The whole database part of a handler holds the one turn.
* A full queue gives the next request 503 at once, and it spends nothing.
* One source and one IPv6 site hold a share of the places, and no more.
* A wait over the bound gets the same 503.
* A busy answer writes one log line with its reason, at most once a second.
* An exception, a cancel of the holder and a cancel of a waiter free the turn,
  the place and the share.
* A check that needs no database does not wait.
* The routes with the setting off.
"""
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
import structlog
from acb_auth import agent_tokens
from acb_auth.agent_tokens import IssuedTokens
from acb_common import get_settings, tenant_redis
from acb_common.settings import Settings
from agent_edge import app as edge_app
from agent_edge import oauth_limit, oauth_turn

TOKEN = "/oauth/token"
REVOKE = "/oauth/revoke"
CLIENT = "https://client.example/oauth/metadata.json"
BUSY = b'{"error":"temporarily_unavailable","error_description":"The server is busy. Try again."}'
#: The bounds of the module. The fixture gives each test a long wait, so a stall
#: of the machine changes no answer.
BOUNDS = (oauth_turn.WAITERS_MAX, oauth_turn.WAIT_S,
          oauth_turn.SOURCE_SHARE, oauth_turn.SITE_SHARE)


@pytest.fixture(autouse=True)
def _on(monkeypatch) -> None:
    def _fault(**_: Any) -> Any:
        raise ConnectionError("down")

    monkeypatch.setattr(tenant_redis, "get_tenant_redis", _fault)
    monkeypatch.setattr(get_settings(), "agent_access_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_oauth_limit_enabled", True)
    monkeypatch.setattr(oauth_limit, "_refused", {})
    monkeypatch.setattr(oauth_limit, "_last_line", {})
    monkeypatch.setattr(oauth_limit, "_slots", asyncio.Semaphore(oauth_limit.REDIS_AT_ONCE))
    monkeypatch.setattr(oauth_limit, "COUNT_TIMEOUT_S", 60.0)
    monkeypatch.setattr(oauth_turn, "_turn", asyncio.Semaphore(1))
    monkeypatch.setattr(oauth_turn, "_waiting", 0)
    monkeypatch.setattr(oauth_turn, "_places", {})
    monkeypatch.setattr(oauth_turn, "_lines", {})
    monkeypatch.setattr(oauth_turn, "WAIT_S", 60.0)


@pytest.fixture
def store(monkeypatch) -> SimpleNamespace:
    """A store that takes 10 ms for each call, so 20 ms for each refresh. It
    waits for ``gate`` first. A test with hundreds of requests sets ``pause`` to 0."""
    seen = SimpleNamespace(gate=asyncio.Event(), events=[], spent=[], inside=0, peak=0,
                           error=None, pause=0.01)
    seen.gate.set()

    async def _call(name: str) -> None:
        seen.inside += 1
        seen.peak = max(seen.peak, seen.inside)
        seen.events.append(name)
        try:
            await seen.gate.wait()
            await asyncio.sleep(seen.pause)
            if seen.error is not None:
                raise seen.error
        finally:
            seen.inside -= 1

    async def get_client(client_id: str) -> Any:
        await _call("client")
        return SimpleNamespace(client_id=client_id)

    async def rotate_refresh(raw: str, **_: Any) -> IssuedTokens:
        await _call("rotate")
        seen.spent.append(raw)
        return IssuedTokens(
            access_token="a" * 43, refresh_token="n" * 43, expires_in=3600,
            connection_id=str(uuid.uuid4()), organization_id=str(uuid.uuid4()),
            client_id=CLIENT, scope="projects:read")

    async def lookup_token(raw: str, *, kind: str) -> None:
        await _call("lookup")

    monkeypatch.setattr(agent_tokens, "get_client", get_client)
    monkeypatch.setattr(agent_tokens, "rotate_refresh", rotate_refresh)
    monkeypatch.setattr(agent_tokens, "lookup_token", lookup_token)
    return seen


async def _post(app: Any, path: str = TOKEN, n: int = 1, address: str = "",
                **form: str) -> httpx.Response:
    base = {"client_id": CLIENT, "token": f"{n:043d}"} if path == REVOKE else {
        "grant_type": "refresh_token", "client_id": CLIENT, "refresh_token": f"{n:043d}"}
    transport = httpx.ASGITransport(app=app, client=(address or f"192.0.2.{n % 250}", 0))
    async with asyncio.timeout(60), httpx.AsyncClient(
            transport=transport, base_url="https://mcp.metorite.com") as http:
        return await http.post(path, data={**base, **form})


async def _until(ready: Any) -> None:
    """Let the other tasks run until *ready* is true."""
    async with asyncio.timeout(30):
        while not ready():
            await asyncio.sleep(0.001)


def _is_busy(got: httpx.Response) -> bool:
    return (got.status_code, got.content, got.headers["retry-after"],
            got.headers["cache-control"]) == (503, BUSY, "1", "no-store")


def test_the_bounds() -> None:
    assert BOUNDS == (600, 8.0, 400, 500)


def test_the_wait_ends_before_the_time_of_the_database_pool() -> None:
    assert BOUNDS[1] < Settings.model_fields["db_pool_timeout"].default
    assert BOUNDS[1] < get_settings().db_pool_timeout


async def test_200_requests_at_once_run_one_after_another(monkeypatch, store) -> None:
    app = edge_app.create_app()
    monkeypatch.setattr(oauth_turn, "WAITERS_MAX", 50)
    store.gate.clear()  # the first request stays inside its database part
    tasks = [asyncio.create_task(_post(app, n=n)) for n in range(200)]
    await _until(lambda: sum(t.done() for t in tasks) == 149)
    # One request is inside and 50 wait. Each other one has its answer already.
    assert all(_is_busy(t.result()) for t in tasks if t.done())
    assert (oauth_turn._waiting, store.events, store.spent) == (50, ["client"], [])
    refused = {f"{n:043d}" for n, t in enumerate(tasks) if t.done()}
    store.gate.set()
    codes = [r.status_code for r in await asyncio.gather(*tasks)]
    assert (codes.count(200), codes.count(503)) == (51, 149)
    assert store.peak == 1
    # No other request runs between the two calls of one request.
    assert store.events == ["client", "rotate"] * 51
    assert len(store.spent) == 51 and not refused & set(store.spent)


async def test_the_share_of_one_source(store) -> None:
    app = edge_app.create_app()
    store.pause = 0
    store.gate.clear()
    tasks = [asyncio.create_task(_post(app, n=n, address="192.0.2.1")) for n in range(450)]
    await _until(lambda: sum(t.done() for t in tasks) == 50)
    assert all(_is_busy(t.result()) for t in tasks if t.done())
    assert oauth_turn._waiting == 399, "one runs and 399 wait"
    # A second source still gets a place, and the first one does not.
    other = asyncio.create_task(_post(app, n=900, address="198.51.100.7"))
    await _until(lambda: oauth_turn._waiting == 400)
    assert _is_busy(await _post(app, REVOKE, address="192.0.2.1"))
    store.gate.set()
    codes = [r.status_code for r in await asyncio.gather(*tasks)]
    assert (codes.count(200), codes.count(503)) == (400, 50)
    assert (await other).status_code == 200
    assert (oauth_turn._places, oauth_turn._waiting) == ({}, 0)


async def test_the_share_of_one_ipv6_site(store) -> None:
    app = edge_app.create_app()
    store.pause = 0
    store.gate.clear()
    # Two networks of one site, with 255 requests each.
    tasks = [asyncio.create_task(_post(app, n=n, address=f"2001:db8:1:{n % 2}::{n + 1}"))
             for n in range(510)]
    await _until(lambda: sum(t.done() for t in tasks) == 10)
    assert all(_is_busy(t.result()) for t in tasks if t.done())
    other = asyncio.create_task(_post(app, n=900, address="2001:db8:2:1::1"))
    await _until(lambda: oauth_turn._waiting == 500)
    store.gate.set()
    codes = [r.status_code for r in await asyncio.gather(*tasks)]
    assert (codes.count(200), codes.count(503)) == (500, 10)
    assert (await other).status_code == 200
    assert oauth_turn._places == {}


async def test_a_request_with_no_client_address_has_a_share(monkeypatch) -> None:
    monkeypatch.setattr(oauth_turn, "SOURCE_SHARE", 1)
    request: Any = SimpleNamespace(client=None)
    async with oauth_turn.turn(request):
        assert len(oauth_turn._places) == 1
        with pytest.raises(oauth_turn.Busy):
            async with oauth_turn.turn(request):
                pass
    assert oauth_turn._places == {}


async def test_the_two_routes_share_the_turn(monkeypatch, store) -> None:
    app = edge_app.create_app()
    monkeypatch.setattr(oauth_turn, "WAITERS_MAX", 0)
    store.gate.clear()
    first = asyncio.create_task(_post(app, REVOKE))
    await _until(lambda: store.events)
    assert _is_busy(await _post(app)) and _is_busy(await _post(app, REVOKE, 2))
    store.gate.set()
    assert (await first).status_code == 200
    assert store.events == ["lookup", "lookup"]
    assert (await _post(app)).status_code == 200


async def test_a_wait_over_the_bound(monkeypatch, store) -> None:
    app = edge_app.create_app()
    monkeypatch.setattr(oauth_turn, "WAIT_S", 0.05)
    await oauth_turn._turn.acquire()
    assert _is_busy(await _post(app))
    assert (store.events, oauth_turn._waiting, oauth_turn._places) == ([], 0, {})
    oauth_turn._turn.release()
    # The same token still works.
    assert (await _post(app)).status_code == 200


def _busy_lines(logs: Any) -> list[dict[str, Any]]:
    return [dict(e) for e in logs if e["event"] == "agent_edge.oauth_turn_busy"]


@pytest.mark.parametrize("path", [TOKEN, REVOKE])
@pytest.mark.parametrize(("name", "value", "reason"), [
    ("WAITERS_MAX", 0, "queue_full"),
    ("SOURCE_SHARE", 0, "source_share_full"),
    ("SITE_SHARE", 0, "site_share_full"),
    ("WAIT_S", 0.02, "wait_ended"),
])
async def test_the_log_line_of_a_busy_answer(
    monkeypatch, store, path, name, value, reason,
) -> None:
    address = "2001:db8:1:2::3"
    monkeypatch.setattr(oauth_turn, name, value)
    await oauth_turn._turn.acquire()
    with structlog.testing.capture_logs() as logs:
        assert _is_busy(await _post(edge_app.create_app(), path, n=7, address=address,
                                    client_secret="s" * 40))
    # The whole line: a reason and a count, and no field for the source.
    assert _busy_lines(logs) == [{
        "event": "agent_edge.oauth_turn_busy", "log_level": "warning",
        "reason": reason, "left_out": 0}]
    source, site = oauth_limit.source_of(cast(Any, SimpleNamespace(
        client=SimpleNamespace(host=address))))
    for hidden in ("2001:db8", f"{7:043d}", CLIENT, "s" * 40, source, site):
        assert hidden not in repr(logs)


async def test_the_log_line_comes_at_most_once_a_second(monkeypatch, store) -> None:
    app = edge_app.create_app()
    now = SimpleNamespace(at=100.0)
    monkeypatch.setattr(oauth_turn, "time", SimpleNamespace(monotonic=lambda: now.at))
    monkeypatch.setattr(oauth_turn, "SOURCE_SHARE", 0)
    with structlog.testing.capture_logs() as logs:
        for _ in range(5):
            assert _is_busy(await _post(app))
        now.at += oauth_turn.LOG_EVERY_S - 0.01
        assert _is_busy(await _post(app, n=2))
        assert len(_busy_lines(logs)) == 1
        # Another reason has its own line in the same second.
        monkeypatch.setattr(oauth_turn, "SOURCE_SHARE", 1)
        monkeypatch.setattr(oauth_turn, "WAITERS_MAX", 0)
        await oauth_turn._turn.acquire()
        assert _is_busy(await _post(app))
        monkeypatch.setattr(oauth_turn, "SOURCE_SHARE", 0)
        now.at += 0.01
        assert _is_busy(await _post(app))
        now.at += oauth_turn.LOG_EVERY_S
        assert _is_busy(await _post(app, n=2))
    assert [(e["reason"], e["left_out"]) for e in _busy_lines(logs)] == [
        ("source_share_full", 0), ("queue_full", 0),
        ("source_share_full", 5), ("source_share_full", 0)]


async def test_a_waiter_that_goes_away_frees_its_place(monkeypatch, store) -> None:
    app = edge_app.create_app()
    monkeypatch.setattr(oauth_turn, "WAITERS_MAX", 1)
    await oauth_turn._turn.acquire()
    gone = asyncio.create_task(_post(app))
    await _until(lambda: oauth_turn._waiting == 1)
    assert _is_busy(await _post(app, n=2))
    gone.cancel()
    with pytest.raises(asyncio.CancelledError):
        await gone
    assert (oauth_turn._waiting, oauth_turn._places) == (0, {})
    third = asyncio.create_task(_post(app, n=3))
    await _until(lambda: oauth_turn._waiting == 1)
    oauth_turn._turn.release()
    assert (await third).status_code == 200
    assert store.spent == [f"{3:043d}"]
    assert not oauth_turn._turn.locked()


async def test_an_exception_and_a_cancel_free_the_turn(store) -> None:
    app = edge_app.create_app()
    store.error = RuntimeError("boom")
    for path in (TOKEN, REVOKE):
        with pytest.raises(RuntimeError):
            await _post(app, path)
        assert not oauth_turn._turn.locked() and oauth_turn._places == {}
    store.error = None
    store.gate.clear()
    holder = asyncio.create_task(_post(app))
    await _until(lambda: store.inside == 1)
    assert oauth_turn._turn.locked()
    holder.cancel()
    with pytest.raises(asyncio.CancelledError):
        await holder
    assert not oauth_turn._turn.locked() and oauth_turn._places == {}
    store.gate.set()
    assert (await _post(app)).status_code == 200


async def test_a_check_with_no_database_does_not_wait(monkeypatch, store) -> None:
    app = edge_app.create_app()
    monkeypatch.setattr(oauth_turn, "WAITERS_MAX", 0)
    await oauth_turn._turn.acquire()
    assert (await _post(app, grant_type="password")).status_code == 400
    assert (await _post(app, client_id="")).status_code == 401
    assert (await _post(app, REVOKE, client_id="")).status_code == 401
    assert (await _post(app, REVOKE, token="t" * 600)).status_code == 200
    assert _is_busy(await _post(app))
    assert store.events == []


@pytest.mark.parametrize("path", [TOKEN, REVOKE])
async def test_the_count_comes_before_the_turn(monkeypatch, store, path) -> None:
    async def refusal(*_: Any) -> Any:
        return oauth_limit._too_many(7)

    monkeypatch.setattr(oauth_limit, "refusal", refusal)
    monkeypatch.setattr(oauth_turn, "WAITERS_MAX", 0)
    await oauth_turn._turn.acquire()
    assert (await _post(edge_app.create_app(), path)).status_code == 429


async def test_the_routes_with_the_setting_off(monkeypatch, store) -> None:
    app = edge_app.create_app()
    monkeypatch.setattr(get_settings(), "agent_oauth_limit_enabled", False)
    monkeypatch.setattr(oauth_turn, "WAITERS_MAX", 0)
    await oauth_turn._turn.acquire()
    for path in (TOKEN, REVOKE):
        assert (await _post(app, path)).status_code == 200
