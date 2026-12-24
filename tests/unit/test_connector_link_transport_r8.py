"""R8 — the client branch of a local connector on a real database (WS-LNK LNK-3b).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.3, §3.8.5 (D6, D8,
D9 and D12 of the LNK-3 audit, and the decision of the orchestrator on the
row write, 2026-12-02), §3.8.6, §3.8.7 rules b and c, and §7.4 (LNK-3). The
hermetic half is ``test_connector_link_transport.py``.

Every test runs on a phase-4-promoted catalog with two orgs, as the
NON-privileged app role (NOBYPASSRLS). A real pairing mints each credential
through the edge and the console routes of LNK-2. The door is the real edge
app, in process. A fake program polls it with the real credential. The run
read is the real ``mcp.servers_for_org``, and the client is the real
``outbound_guard.client_for`` over the real ``LinkTransport``.

Redis: ``LINK_R8_REDIS_URL`` names a real Redis 7, and then every test runs
on it. Without the variable, the fake of the hermetic half sits under the
REAL tenant wrapper. No test here skips for Redis. The suite deletes only the
``lnk`` keys of its two orgs, never the whole database.

What this proves:

- the row write of D9 through ``connections/store.py``: the first poll moves
  the row from ``needs_reconnect`` to ``connected`` with ``last_sync_at``;
  Tally down writes ``link_source_down``; no poll for 60 s writes
  ``link_no_poll`` and leaves the row out of the run; a program revoke moves
  the row back to ``needs_reconnect`` with ``link_revoked``. A read of org A
  changes no row of org B;
- a member's tool call goes to the program through the real door and back
  inside 30 seconds, with the ids of the registry row;
- rule b on the gateway side: a program of org B, or of a second connection
  of org A, never takes or answers a request of org A;
- D12: ``mcp.remove`` of a ``link`` row deletes its queue, its health and
  its pending markers, and no key of another connection;
- an org off ``LINK_CONNECTOR_ORGS`` gets no ``link`` row in a run;
- LNK-4b part a: a program revoke deletes the health key of its connection,
  so the next run read leaves the row out at once;
- LNK-4b part b: ``enabled_meta`` drops a stale ``link`` row in full mode,
  keeps it in flag mode, and writes no row.

Run::

    export METORITE_SCRATCH_SLOT=<a free slot>
    eval "$(bash scripts/dev_db.sh --export)"
    docker run -d --rm --name lnk3-r8-redis -p 127.0.0.1:16407:6379 redis:7-alpine
    LINK_R8_REDIS_URL=redis://127.0.0.1:16407/0 \\
        uv run pytest tests/unit/test_connector_link_transport_r8.py -v -rs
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

from tests.unit.test_connector_link_transport import (
    ANSWER_TEXT,
    POLL,
    TOOL,
    LinkRedis,
    Program,
)

# The fixtures below are used by name. The imports are load-bearing.
from tests.unit.test_connector_pairing_r8 import (  # noqa: F401
    ADMIN_B,
    REAL_CLIENT,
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

REDIS_URL = os.environ.get("LINK_R8_REDIS_URL", "").strip()


@pytest.fixture
async def redis(lnk, monkeypatch) -> Any:  # noqa: F811 - a fixture
    """A real Redis when ``LINK_R8_REDIS_URL`` is set, else the fake. After the
    test, each ``lnk`` key of the two orgs goes."""
    if REDIS_URL:
        import redis.asyncio as aioredis

        client: Any = aioredis.from_url(REDIS_URL, decode_responses=True)
    else:
        client = LinkRedis()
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
async def run(lnk, redis, monkeypatch) -> Any:  # noqa: F811 - a fixture
    """The two orgs on both flags, a short hold, and a quick reply read."""
    from acb_auth import connector_link as link
    from gateway.connections import link_transport

    monkeypatch.setattr(link, "HOLD_S", 0.4)
    monkeypatch.setattr(link, "READ_STEP_S", 0.05)
    monkeypatch.setattr(link_transport, "REPLY_STEP_S", 0.05)
    monkeypatch.setattr(get_settings(), "maf_mcp_orgs", "*", raising=False)
    lnk.redis = redis
    return lnk


def _row(p: Any, org: str, name: str) -> dict[str, Any]:
    [row] = _q(p, "SELECT id, status, last_error, last_sync_at FROM integration_connections "
                  "WHERE organization_id = CAST(:o AS uuid) AND provider = :prov",
               o=org, prov=f"mcp:{name}")
    return dict(row)


async def _poll_once(credential: str, **over: Any) -> httpx.Response:
    from agent_edge.app import create_app

    transport = httpx.ASGITransport(app=create_app(), client=("198.51.100.9", 40000))
    async with REAL_CLIENT(transport=transport, base_url="http://edge.test") as client:
        return await client.post("/connectors/link/poll", json={**POLL, **over},
                                 headers={"authorization": f"Bearer {credential}"})


async def _revoke(credential: str) -> httpx.Response:
    from agent_edge.app import create_app

    transport = httpx.ASGITransport(app=create_app(), client=("198.51.100.9", 40000))
    async with REAL_CLIENT(transport=transport, base_url="http://edge.test") as client:
        return await client.post("/connectors/link/revoke",
                                 headers={"authorization": f"Bearer {credential}"})


async def _age_health(org: str, connection_id: str, secs: float = 120) -> None:
    from acb_auth import connector_link as link

    fields = link.PollFields(tally="up", version="0.1.0", copy_at=None)
    await link.note_health(org, connection_id, fields, now=time.time() - secs)


async def _names(org: str) -> list[str]:
    from gateway.connections import mcp

    return [s.name for s in await mcp.servers_for_org(org)]


# ── The role ────────────────────────────────────────────────────────────────


async def test_the_suite_runs_as_the_app_role_with_no_bypass(run, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)


# ── D9: the row write and the 60 s filter ───────────────────────────────────


async def test_the_first_poll_moves_the_row_to_connected_through_the_store(run) -> None:
    name = _name("first")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    assert _row(run, run.org_a, name)["status"] == "needs_reconnect"
    # Before any poll, a run read leaves the row out and writes nothing.
    assert name not in await _names(run.org_a)
    assert _row(run, run.org_a, name)["status"] == "needs_reconnect"
    res = await _poll_once(credential)
    assert res.status_code == 200, res.text
    from gateway.connections import mcp

    [server] = [s for s in await mcp.servers_for_org(run.org_a) if s.name == name]
    assert (server.transport, server.connection_id, server.organization_id) == (
        "link", connection_id, run.org_a)
    row = _row(run, run.org_a, name)
    assert (row["status"], row["last_error"]) == ("connected", None)
    assert row["last_sync_at"] is not None
    assert abs(row["last_sync_at"].timestamp() - time.time()) < 30


async def test_the_console_test_of_a_waiting_row_moves_it_to_connected(run) -> None:
    """Task 5860: the Test of a waiting row applies the row write of the run
    read to that one row. No run read happens here. A row with no poll says
    ``link_no_poll`` and stays in ``needs_reconnect``."""
    from gateway.connections import mcp
    from gateway.routes import integrations_connections as routes

    name = _name("consoletest")
    credential, _, _ = await _pair(run, run.org_a, name)

    async def _test() -> Any:
        [srv] = [s for s in await mcp.list_servers(run.org_a) if s.name == name]
        return await routes._link_test(run.org_a, srv)

    out = await _test()
    assert (out.ok, out.error) == (False, "link_no_poll")
    assert _row(run, run.org_a, name)["status"] == "needs_reconnect"
    assert (await _poll_once(credential)).status_code == 200
    out = await _test()
    assert (out.ok, out.error) == (True, None)
    row = _row(run, run.org_a, name)
    assert (row["status"], row["last_error"]) == ("connected", None)
    assert row["last_sync_at"] is not None


async def test_the_console_test_of_a_waiting_row_with_no_live_credential_waits(run) -> None:
    """Task 5860: a fresh poll with the credential revoked leaves the row in
    ``needs_reconnect``. The Test answers ``link_no_poll`` and writes nothing."""
    from gateway.connections import mcp
    from gateway.routes import integrations_connections as routes

    name = _name("consolenocred")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    assert (await _poll_once(credential)).status_code == 200
    _end_credential(run, connection_id, "revoke")
    before = _row(run, run.org_a, name)
    [srv] = [s for s in await mcp.list_servers(run.org_a) if s.name == name]
    out = await routes._link_test(run.org_a, srv)
    assert (out.ok, out.error) == (False, "link_no_poll")
    assert _row(run, run.org_a, name) == before
    assert before["status"] == "needs_reconnect"


async def test_tally_down_and_no_poll_write_their_codes(run) -> None:
    name = _name("codes")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    assert name in await _names(run.org_a)
    # Tally closed: the row stays connected and in the run, with the code.
    await _poll_once(credential, tally="down")
    assert name in await _names(run.org_a)
    row = _row(run, run.org_a, name)
    assert (row["status"], row["last_error"]) == ("connected", "link_source_down")
    # No poll for 60 s: the run leaves the row out, and the row says why.
    await _age_health(run.org_a, connection_id)
    assert name not in await _names(run.org_a)
    row = _row(run, run.org_a, name)
    assert (row["status"], row["last_error"]) == ("connected", "link_no_poll")
    # A second read writes nothing more.
    before = _row(run, run.org_a, name)
    assert name not in await _names(run.org_a)
    assert _row(run, run.org_a, name) == before
    # The program polls again: back in the run, and the code clears.
    await _poll_once(credential)
    assert name in await _names(run.org_a)
    assert _row(run, run.org_a, name)["last_error"] is None


async def test_a_program_revoke_moves_the_row_back_to_needs_reconnect(run) -> None:
    name = _name("revoke")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    assert name in await _names(run.org_a)
    assert (await _revoke(credential)).status_code == 200
    # The door refuses the next poll, so the health ages. The read then finds
    # no live credential.
    assert (await _poll_once(credential)).status_code == 401
    await _age_health(run.org_a, connection_id)
    assert name not in await _names(run.org_a)
    row = _row(run, run.org_a, name)
    assert (row["status"], row["last_error"]) == ("needs_reconnect", "link_revoked")


async def test_a_program_revoke_leaves_the_row_out_of_the_next_read_at_once(run) -> None:
    """LNK-4b part a (§3.8.12 row (j)): the door deletes the health key of
    the revoked connection, so the next run read leaves the row out with no
    wait of 60 s. Another connection of org A stays in the run, and its key
    stays."""
    from acb_auth import connector_link as link

    name, other = _name("revnow"), _name("revkeep")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    other_cred, other_id, _ = await _pair(run, run.org_a, other)
    await _poll_once(credential)
    await _poll_once(other_cred)
    assert {name, other} <= set(await _names(run.org_a))
    assert (await _revoke(credential)).status_code == 200
    assert await link.read_health(run.org_a, connection_id) is None
    assert await link.read_health(run.org_a, other_id) is not None
    names = await _names(run.org_a)
    assert name not in names and other in names
    row = _row(run, run.org_a, name)
    assert (row["status"], row["last_error"]) == ("needs_reconnect", "link_revoked")


def _end_credential(p: Any, connection_id: str, how: str) -> None:
    """End the credential of one connection in the database: a revoke, or
    91 idle days (``live_credential_at``)."""
    from sqlalchemy import text

    sql = {
        "revoke": "UPDATE connector_link_credential SET revoked_at = now() "
                  "WHERE connection_id = CAST(:id AS uuid)",
        "idle": "UPDATE connector_link_credential SET created_at = now() - interval '91 days', "
                "last_used_at = now() - interval '91 days' "
                "WHERE connection_id = CAST(:id AS uuid)",
    }[how]
    with p.admin_engine.begin() as c:
        c.execute(text(sql), {"id": connection_id})


async def _no_poll_row(p: Any, name: str) -> tuple[str, str]:
    """Pair, poll, age the health, and read, so the row holds ``link_no_poll``."""
    credential, connection_id, _ = await _pair(p, p.org_a, name)
    await _poll_once(credential)
    assert name in await _names(p.org_a)
    await _age_health(p.org_a, connection_id)
    assert name not in await _names(p.org_a)
    row = _row(p, p.org_a, name)
    assert (row["status"], row["last_error"]) == ("connected", "link_no_poll")
    return credential, connection_id


@pytest.mark.parametrize("how", ["revoke", "idle"])
async def test_an_ended_credential_moves_a_no_poll_row_to_link_revoked(run, how: str) -> None:
    """LNK-4b part c (§3.8.12 row (j)): a ``connected`` row that holds
    ``link_no_poll`` already reads its credential. An ended one moves it to
    ``needs_reconnect`` with ``link_revoked``."""
    name = _name(f"end{how[:2]}")
    _, connection_id = await _no_poll_row(run, name)
    _end_credential(run, connection_id, how)
    assert name not in await _names(run.org_a)
    row = _row(run, run.org_a, name)
    assert (row["status"], row["last_error"]) == ("needs_reconnect", "link_revoked")
    assert _row(run, run.org_a, name) == row


async def test_a_live_credential_keeps_the_no_poll_row_and_reads_once_in_60_s(run) -> None:
    """A live credential writes nothing. The marker holds the read to once
    in 60 s for each connection, so a credential that ends within the 60 s
    shows at the first read after the marker ends."""
    name = _name("live")
    _, connection_id = await _no_poll_row(run, name)
    before = _row(run, run.org_a, name)
    assert name not in await _names(run.org_a)
    assert _row(run, run.org_a, name) == before
    with tenant_redis.organization_scope(run.org_a):
        marker = tenant_redis.key("lnk", "c", connection_id)
    wrapper = tenant_redis.get_tenant_redis()
    with tenant_redis.organization_scope(run.org_a):
        assert await wrapper.exists(marker) == 1
        assert 0 < await wrapper.ttl(marker) <= 60
    _end_credential(run, connection_id, "revoke")
    # The marker holds: no read, and the row stays as it is.
    assert name not in await _names(run.org_a)
    assert _row(run, run.org_a, name) == before
    with tenant_redis.organization_scope(run.org_a):
        await wrapper.delete(marker)
    assert name not in await _names(run.org_a)
    row = _row(run, run.org_a, name)
    assert (row["status"], row["last_error"]) == ("needs_reconnect", "link_revoked")


async def test_a_read_of_org_a_changes_no_row_of_org_b(run) -> None:
    name_a, name_b = _name("ra"), _name("rb")
    cred_a, _, _ = await _pair(run, run.org_a, name_a)
    cred_b, _, _ = await _pair(run, run.org_b, name_b, admin=ADMIN_B)
    await _poll_once(cred_a)
    await _poll_once(cred_b)
    assert name_a in await _names(run.org_a)
    assert _row(run, run.org_b, name_b)["status"] == "needs_reconnect"
    assert name_b not in await _names(run.org_a)
    assert name_b in await _names(run.org_b)
    assert _row(run, run.org_b, name_b)["status"] == "connected"


async def test_an_org_off_the_flag_gets_no_link_row(run, monkeypatch) -> None:
    name = _name("flag")
    credential, _, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    monkeypatch.setattr(get_settings(), "link_connector_orgs", run.org_b, raising=False)
    assert name not in await _names(run.org_a)
    # The read wrote nothing either: the row still waits.
    assert _row(run, run.org_a, name)["status"] == "needs_reconnect"


async def test_the_metadata_read_drops_a_stale_link_row_in_full_mode_only(
        run, monkeypatch) -> None:
    """LNK-4b part b (§3.8.12 row (j)): ``enabled_meta`` in full mode keeps a
    ``link`` row only with a fresh health. In flag mode it keeps the row of an
    org on the flag. Neither mode writes the row."""
    from gateway.connections import mcp

    async def _meta(link_filter: str) -> list[str]:
        return [s.name for s in await mcp.enabled_meta(run.org_a, link_filter=link_filter)]

    name = _name("meta")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    assert name in await _names(run.org_a)
    assert name in await _meta("fresh") and name in await _meta("flag")
    before = _row(run, run.org_a, name)
    assert (before["status"], before["last_error"]) == ("connected", None)
    await _age_health(run.org_a, connection_id)
    assert name not in await _meta("fresh")
    assert name in await _meta("flag")
    # The metadata read writes no row: the code stays clear.
    assert _row(run, run.org_a, name) == before
    monkeypatch.setattr(get_settings(), "link_connector_orgs", run.org_b, raising=False)
    assert name not in await _meta("flag")


# ── The round trip ──────────────────────────────────────────────────────────


async def test_a_member_call_goes_through_the_link_and_back_inside_30_seconds(run) -> None:
    from gateway import outbound_guard
    from gateway.connections import link_transport, mcp
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    name = _name("trip")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    [server] = [s for s in await mcp.servers_for_org(run.org_a) if s.name == name]
    client = await outbound_guard.client_for(server)
    assert link_transport.describe(client) == (run.org_a, connection_id)
    try:
        async with Program(cred=credential).running() as program, asyncio.timeout(30), \
                    streamable_http_client(link_transport.LINK_URL, http_client=client) as s, \
                    ClientSession(s[0], s[1]) as session:
            await session.initialize()
            listed = await session.list_tools()
            called = await session.call_tool(TOOL, {"ledger": "Cash"})
    finally:
        await client.aclose()
    assert [t.name for t in listed.tools] == [TOOL]
    assert called.content[0].text == ANSWER_TEXT
    assert program.replies and set(program.replies) == {200}


@pytest.mark.parametrize("other", ["org-b", "second-connection"])
async def test_another_program_never_answers_a_request_of_org_a(run, monkeypatch, other) -> None:
    from acb_auth import connector_link as link
    from gateway import outbound_guard
    from gateway.connections import link_transport, mcp

    monkeypatch.setattr(link, "DEADLINE_S", 2)
    name = _name("own")
    credential, _, _ = await _pair(run, run.org_a, name)
    if other == "org-b":
        thief, _, _ = await _pair(run, run.org_b, _name("thief"), admin=ADMIN_B)
    else:
        thief, _, _ = await _pair(run, run.org_a, _name("thief"), addr="198.51.100.10")
    await _poll_once(credential)
    [server] = [s for s in await mcp.servers_for_org(run.org_a) if s.name == name]
    client = await outbound_guard.client_for(server)
    try:
        async with Program(cred=thief).running() as program:
            with pytest.raises(httpx.ReadTimeout):
                await client.post(link_transport.LINK_URL,
                                  json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    finally:
        await client.aclose()
    assert program.seen == []


# ── D12: Disconnect deletes the link keys ───────────────────────────────────


async def test_remove_of_a_link_row_deletes_its_keys_and_no_other(run) -> None:
    from acb_auth import connector_link as link
    from gateway.connections import mcp

    name, keep = _name("gone"), _name("stay")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    other_cred, other_id, _ = await _pair(run, run.org_a, keep, addr="198.51.100.10")
    await _poll_once(credential)
    await _poll_once(other_cred)
    rid = await link.enqueue(run.org_a, connection_id, method="POST", headers={}, body="{}")
    other_rid = await link.enqueue(run.org_a, other_id, method="POST", headers={}, body="{}")
    client = tenant_redis.get_tenant_redis()
    with tenant_redis.organization_scope(run.org_a):
        mine = [link.queue_key(connection_id), link.health_key(connection_id),
                link.pending_key(connection_id, rid)]
        theirs = [link.queue_key(other_id), link.health_key(other_id),
                  link.pending_key(other_id, other_rid)]
        assert await client.exists(*mine) == 3
    assert await mcp.remove(run.org_a, name) is True
    with tenant_redis.organization_scope(run.org_a):
        assert await client.exists(*mine) == 0
        assert await client.exists(*theirs) == 3
    assert _q(run, "SELECT 1 FROM connector_link_credential WHERE connection_id = "
                   "CAST(:c AS uuid)", c=connection_id) == []
    await asyncio.sleep(0)
