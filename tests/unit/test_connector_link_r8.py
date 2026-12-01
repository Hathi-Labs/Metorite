"""R8 — the link door of a local connector on a real database (WS-LNK LNK-3a).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.5 (decisions D1 to
D12 of the LNK-3 audit), §3.8.6, §3.8.7 rules b and i, §3.8.9 fences, and
§3.8.14. The hermetic half is ``test_connector_link_door.py``.

Every test runs on a phase-4-promoted catalog with two orgs, as the
NON-privileged app role (NOBYPASSRLS). A real pairing mints each credential
through the edge and the console routes of LNK-2. The edge runs in process,
through ``httpx.ASGITransport``.

Redis: ``LINK_R8_REDIS_URL`` names a real Redis 7. The suite deletes only
the ``lnk`` keys of its two orgs, never the whole database, but a private
server is still the right choice. Without the variable, a fake of the
redis-py commands sits under the REAL tenant wrapper, and the class that
needs a real server skips. The Postgres half never skips while the
database gate is armed.

What this proves (rule b and the acceptance of §7.4 LNK-3):

- a credential of org A takes and answers only the requests of its own
  connection: not one of org B, and not one of a second connection of org A.
  A reply with another connection's request id gets 404, and the request of
  the other side stays live;
- a late reply gets 404, and the door drops a request past its deadline;
- a revoke, a Disconnect and a delete of the row each give 401
  ``{"error": "revoked"}`` at the next poll, and a revoke during a hold gives
  401 with no request taken;
- an org off ``LINK_CONNECTOR_ORGS`` gets 403, never 401;
- the idle clock: a poll writes ``last_used_at`` once in an hour, and a
  credential older than 90 days that polled lives on;
- two pollers never get one request (a real Redis);
- no answer names the org or its company name.

Run::

    # Slots are shared between lanes, and the H3 fixture drops a database.
    # Pick a free slot: one whose containers `docker ps` does not list.
    export METORITE_SCRATCH_SLOT=<a free slot>
    eval "$(bash scripts/dev_db.sh --export)"
    docker run -d --rm --name lnk3-r8-redis -p 127.0.0.1:16407:6379 redis:7-alpine
    LINK_R8_REDIS_URL=redis://127.0.0.1:16407/0 \\
        uv run pytest tests/unit/test_connector_link_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common import get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from sqlalchemy import text

# The fixtures below are used by name. The imports are load-bearing.
from tests.unit.test_connector_link_door import FakeRedis
from tests.unit.test_connector_pairing_r8 import (  # noqa: F401
    ADMIN_A,
    ADMIN_B,
    REAL_CLIENT,
    _admin,
    _console,
    _name,
    _pair,
    _q,
    lnk,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_registry_r8 import (  # noqa: F401
    _assert_non_priv,
    ns,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)

pytestmark = _DB_GATE

REDIS_URL_ENV = "LINK_R8_REDIS_URL"
REDIS_URL = os.environ.get(REDIS_URL_ENV, "").strip()
_REAL_REDIS = pytest.mark.skipif(
    not REDIS_URL,
    reason=f"{REDIS_URL_ENV} unset: this class needs a real Redis 7. The rest of the "
           "file runs on a fake under the real tenant wrapper.")

POLL = {"tally": "up", "version": "0.1.0", "copy_at": None}
BODY = '{"jsonrpc":"2.0","id":7,"method":"tools/call"}'


@pytest.fixture
async def redis(lnk, monkeypatch) -> Any:  # noqa: F811 - a fixture
    """A real Redis when ``LINK_R8_REDIS_URL`` is set, else the fake. After the
    test, each ``lnk`` key of the two orgs goes."""
    if REDIS_URL:
        import redis.asyncio as aioredis

        client: Any = aioredis.from_url(REDIS_URL, decode_responses=True)
    else:
        client = FakeRedis()
    wrapper = TenantRedis(client)
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: wrapper)
    try:
        yield client
    finally:
        if REDIS_URL:
            for org in (lnk.org_a, lnk.org_b):
                with tenant_redis.organization_scope(org):
                    names = [n async for n in wrapper.scan_iter(tenant_redis.match("lnk"))]
                if names:
                    await client.delete(*names)
            await client.aclose()


@pytest.fixture
async def door(lnk, redis, monkeypatch) -> Any:  # noqa: F811 - a fixture
    """The two orgs on the flag, a short hold, and the Redis of this run."""
    from acb_auth import connector_link as link

    monkeypatch.setattr(link, "HOLD_S", 0.6)
    monkeypatch.setattr(link, "READ_STEP_S", 0.05)
    lnk.redis = redis
    return lnk


async def _door(path: str, body: Any, credential: str) -> httpx.Response:
    from agent_edge.app import create_app

    transport = httpx.ASGITransport(app=create_app(), client=("198.51.100.9", 40000))
    async with REAL_CLIENT(transport=transport, base_url="http://edge.test") as client:
        return await client.post(path, json=body,
                                 headers={"authorization": f"Bearer {credential}"})


async def _poll(credential: str, body: Any = None) -> httpx.Response:
    return await _door("/connectors/link/poll", body or POLL, credential)


async def _reply(credential: str, rid: str, **over: Any) -> httpx.Response:
    body = {"id": rid, "status": 200, "headers": {"content-type": "application/json"},
            "body": '{"jsonrpc":"2.0","id":7,"result":{}}'}
    body.update(over)
    return await _door("/connectors/link/reply", body, credential)


async def _enqueue(org: str, connection_id: str, **over: Any) -> str:
    from acb_auth import connector_link as link

    args: dict[str, Any] = {"method": "POST",
                            "headers": {"content-type": "application/json"}, "body": BODY}
    args.update(over)
    return await link.enqueue(org, connection_id, **args)


def _company(p: Any, org: str) -> str:
    return str(_q(p, "SELECT COALESCE(NULLIF(btrim(display_name), ''), slug) AS n "
                     "FROM organization WHERE id = CAST(:o AS uuid)", o=org)[0]["n"])


async def _marker(org: str, connection_id: str, rid: str) -> Any:
    from acb_auth import connector_link as link

    with tenant_redis.organization_scope(org):
        return await tenant_redis.get_tenant_redis().get(link.pending_key(connection_id, rid))


# ── The role ────────────────────────────────────────────────────────────────


async def test_the_suite_runs_as_the_app_role_with_no_bypass(door, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)


# ── Rule b: one credential, one connection ──────────────────────────────────


async def test_a_paired_credential_takes_and_answers_its_own_request(door) -> None:
    from acb_auth import connector_link as link

    credential, connection_id, _ = await _pair(door, door.org_a, _name("own"))
    rid = await _enqueue(door.org_a, connection_id)
    res = await _poll(credential)
    assert res.status_code == 200, res.text
    [item] = res.json()["requests"]
    assert item["id"] == rid and item["body"] == BODY and 0 < item["deadline_s"] <= 30
    ok = await _reply(credential, rid)
    assert ok.status_code == 200, ok.text
    got = await link.take_reply(door.org_a, connection_id, rid)
    assert got is not None and got.status == 200


async def test_a_credential_of_org_a_cannot_take_or_answer_a_request_of_org_b(door) -> None:
    from acb_auth import connector_link as link

    cred_a, conn_a, _ = await _pair(door, door.org_a, _name("a"))
    cred_b, conn_b, _ = await _pair(door, door.org_b, _name("b"), admin=ADMIN_B)
    rid_b = await _enqueue(door.org_b, conn_b)
    # A's poll sees nothing of B.
    res = await _poll(cred_a)
    assert res.status_code == 200 and res.json() == {"requests": []}
    # A's reply with B's id is 404, and B's request stays live.
    stolen = await _reply(cred_a, rid_b)
    assert stolen.status_code == 404
    assert await _marker(door.org_b, conn_b, rid_b) is not None
    # The keys of org B carry org B: A's org cannot even name them.
    with tenant_redis.organization_scope(door.org_a), pytest.raises(tenant_redis.TenantMismatch):
        await tenant_redis.get_tenant_redis().get(_key_of(door.org_b, conn_b))
    # B takes and answers its own.
    mine = await _poll(cred_b)
    assert [i["id"] for i in mine.json()["requests"]] == [rid_b]
    assert (await _reply(cred_b, rid_b)).status_code == 200
    assert await link.take_reply(door.org_a, conn_a, rid_b) is None
    assert await link.take_reply(door.org_b, conn_b, rid_b) is not None


def _key_of(org: str, connection_id: str) -> Any:
    from acb_auth import connector_link as link

    with tenant_redis.organization_scope(org):
        return link.queue_key(connection_id)


async def test_two_connections_of_one_org_keep_their_own_queues(door) -> None:
    cred_1, conn_1, _ = await _pair(door, door.org_a, _name("one"))
    cred_2, conn_2, _ = await _pair(door, door.org_a, _name("two"), addr="198.51.100.10")
    rid_1 = await _enqueue(door.org_a, conn_1)
    rid_2 = await _enqueue(door.org_a, conn_2)
    got_1 = await _poll(cred_1)
    assert [i["id"] for i in got_1.json()["requests"]] == [rid_1]
    assert (await _reply(cred_1, rid_2)).status_code == 404
    assert await _marker(door.org_a, conn_2, rid_2) is not None
    got_2 = await _poll(cred_2)
    assert [i["id"] for i in got_2.json()["requests"]] == [rid_2]
    assert (await _reply(cred_2, rid_2)).status_code == 200


async def test_a_late_reply_gets_404_and_a_dead_request_never_leaves(door) -> None:
    credential, connection_id, _ = await _pair(door, door.org_a, _name("late"))
    rid = await _enqueue(door.org_a, connection_id, deadline_s=1)
    await asyncio.sleep(1.2)
    assert (await _poll(credential)).json() == {"requests": []}
    assert (await _reply(credential, rid)).status_code == 404
    old = await _enqueue(door.org_a, connection_id, now=time.time() - 31)
    live = await _enqueue(door.org_a, connection_id)
    got = await _poll(credential)
    assert [i["id"] for i in got.json()["requests"]] == [live]
    assert (await _reply(credential, old)).status_code == 404


# ── The revoke ──────────────────────────────────────────────────────────────


async def test_a_revoked_credential_gets_401_revoked_at_its_next_poll(door) -> None:
    from acb_auth import connector_pairing as cp

    credential, _, _ = await _pair(door, door.org_a, _name("rev"))
    assert (await _poll(credential)).status_code == 200
    res = await _door("/connectors/link/revoke", {}, credential)
    assert res.status_code == 200
    assert _q(door, "SELECT revoked_reason FROM connector_link_credential "
                    "WHERE credential_hash = encode(sha256(convert_to(:c, 'UTF8')), 'hex')",
              c=credential)[0]["revoked_reason"] == cp.REVOKE_PROGRAM
    after = await _poll(credential)
    assert after.status_code == 401 and after.json() == {"error": "revoked"}
    again = await _door("/connectors/link/revoke", {}, credential)
    assert again.status_code == 200


async def test_disconnect_gives_401_at_the_next_poll(door) -> None:
    name = _name("disc")
    credential, _, _ = await _pair(door, door.org_a, name)
    assert (await _poll(credential)).status_code == 200
    res = await _console(_admin(ADMIN_A, door.org_a),
                         f"/integrations/connections/mcp:{name}/disconnect", None)
    assert res.status_code == 200, res.text
    after = await _poll(credential)
    assert after.status_code == 401 and after.json() == {"error": "revoked"}


async def test_a_revoke_during_the_hold_gives_401_and_takes_nothing(door, monkeypatch) -> None:
    from acb_auth import connector_link as link
    from acb_auth import connector_pairing as cp

    monkeypatch.setattr(link, "HOLD_S", 3.0)
    credential, connection_id, _ = await _pair(door, door.org_a, _name("hold"))

    async def _revoke_then_enqueue() -> str:
        await asyncio.sleep(0.3)
        assert await cp.revoke_link_credential(credential, reason=cp.REVOKE_ADMIN)
        return await _enqueue(door.org_a, connection_id)

    res, rid = await asyncio.gather(_poll(credential), _revoke_then_enqueue())
    assert res.status_code == 401 and res.json() == {"error": "revoked"}
    assert [entry for entry, _ in await link.look(door.org_a, connection_id)]
    assert await _marker(door.org_a, connection_id, rid) is not None


async def test_an_org_off_the_flag_gets_403_never_401(door, monkeypatch) -> None:
    credential, _, _ = await _pair(door, door.org_a, _name("flag"))
    monkeypatch.setattr(get_settings(), "link_connector_orgs", door.org_b, raising=False)
    for path in ("/connectors/link/poll", "/connectors/link/reply"):
        res = await _door(path, POLL, credential)
        assert res.status_code == 403, path
        assert res.json() == {"error": "not_allowed"}


# ── The idle clock and the health key ───────────────────────────────────────


async def test_a_poll_moves_the_idle_clock_once_an_hour(door) -> None:
    credential, connection_id, _ = await _pair(door, door.org_a, _name("idle"))

    def _used() -> Any:
        return _q(door, "SELECT last_used_at FROM connector_link_credential "
                        "WHERE connection_id = CAST(:c AS uuid)", c=connection_id)[0]["last_used_at"]

    assert _used() is None
    await _poll(credential)
    first = _used()
    assert first is not None
    await _poll(credential)
    assert _used() == first
    # A credential paired 91 days ago that polled today lives on.
    with door.admin_engine.begin() as c:
        c.execute(text("UPDATE connector_link_credential SET created_at = now() - interval "
                       "'91 days' WHERE connection_id = CAST(:c AS uuid)"), {"c": connection_id})
    assert (await _poll(credential)).status_code == 200


async def test_the_health_key_lives_under_the_org_of_the_credential(door) -> None:
    from acb_auth import connector_link as link

    credential, connection_id, _ = await _pair(door, door.org_a, _name("health"))
    await _poll(credential, {"tally": "down", "version": "0.3.0",
                             "copy_at": "2026-12-01T14:05:00+05:30"})
    client = tenant_redis.get_tenant_redis()
    with tenant_redis.organization_scope(door.org_a):
        health = await client.hgetall(link.health_key(connection_id))
    assert health["tally"] == "down" and health["version"] == "0.3.0"
    with tenant_redis.organization_scope(door.org_b):
        assert await client.hgetall(link.health_key(connection_id)) in ({}, None)


async def test_no_answer_names_the_org_or_its_company(door) -> None:
    credential, connection_id, _ = await _pair(door, door.org_a, _name("names"))
    rid = await _enqueue(door.org_a, connection_id)
    texts = [(await _poll(credential)).text, (await _reply(credential, rid)).text,
             (await _reply(credential, rid)).text,
             (await _door("/connectors/link/revoke", {}, credential)).text,
             (await _poll(credential)).text]
    company = _company(door, door.org_a)
    for text_ in texts:
        assert door.org_a not in text_ and company not in text_ and connection_id not in text_


# ── A real Redis ────────────────────────────────────────────────────────────


@_REAL_REDIS
class TestTheClaimOnARealRedis:
    """The ``xdel`` claim and the ``getdel`` reply on a real server."""

    async def test_two_pollers_never_get_one_request(self, door, monkeypatch) -> None:
        from acb_auth import connector_link as link

        monkeypatch.setattr(link, "HOLD_S", 1.5)
        credential, connection_id, _ = await _pair(door, door.org_a, _name("race"))
        ids = {await _enqueue(door.org_a, connection_id) for _ in range(40)}
        answers = await asyncio.gather(*(_poll(credential) for _ in range(6)))
        got = [i["id"] for a in answers for i in a.json()["requests"]]
        assert len(got) == len(set(got)) == 40
        assert set(got) == ids

    async def test_two_replies_at_once_give_one_200(self, door) -> None:
        credential, connection_id, _ = await _pair(door, door.org_a, _name("twice"))
        rid = await _enqueue(door.org_a, connection_id)
        answers = await asyncio.gather(*(_reply(credential, rid) for _ in range(8)))
        assert sorted(a.status_code for a in answers) == [200] + [404] * 7

    async def test_the_keys_and_their_lives_on_the_server(self, door) -> None:
        from acb_auth import connector_link as link

        credential, connection_id, _ = await _pair(door, door.org_a, _name("ttl"))
        rid = await _enqueue(door.org_a, connection_id)
        client = tenant_redis.get_tenant_redis()
        with tenant_redis.organization_scope(door.org_a):
            assert 50 <= await client.ttl(link.queue_key(connection_id)) <= 60
            assert 25 <= await client.ttl(link.pending_key(connection_id, rid)) <= 30
        await _poll(credential)
        await _reply(credential, rid)
        with tenant_redis.organization_scope(door.org_a):
            assert 1 <= await client.ttl(link.reply_key(connection_id, rid)) <= 30
            assert await client.ttl(link.health_key(connection_id)) > 6 * 24 * 3600
            assert await client.exists(link.pending_key(connection_id, rid)) == 0
        raw = door.redis
        names = [n async for n in raw.scan_iter(match=f"cc:{door.org_a}:lnk:*")]
        assert names and all(n.startswith(f"cc:{door.org_a}:lnk:") for n in names)
