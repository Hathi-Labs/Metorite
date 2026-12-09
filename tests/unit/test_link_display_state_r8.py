"""R8 — the console list carries the first poll of a paired link row, with no
agent run (LCJ-1b, task 5826).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.6 (D9). The console
list (``integrations_connections._mcp_rows``) derives the state that the run
read would write (``mcp.link_display_state``). The row keeps its stored
status, and the derived fact rides in ``link_first_poll_at``. It writes nothing. The tests
run on a phase-4-promoted catalog with two orgs, as the NON-privileged app
role. A real pairing mints each credential, and the real edge door writes the
health key. The fixtures are the ones of ``test_connector_link_transport_r8``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest -p no:cacheprovider -q -rs tests/unit/test_link_display_state_r8.py
"""
from __future__ import annotations

import time
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common import get_settings

from tests.unit.test_connector_link_transport_r8 import (  # noqa: F401
    _age_health,
    _end_credential,
    _poll_once,
    _row,
    redis,
    run,
)
from tests.unit.test_connector_pairing_r8 import (  # noqa: F401
    ADMIN_A,
    ADMIN_B,
    _admin,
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
from tests.unit.test_mcp_registry_r8 import ns  # noqa: F401
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)

pytestmark = _DB_GATE


async def _console(org: str, admin: str = ADMIN_A) -> dict[str, Any]:
    """The MCP rows of the console list for *org*, by server name."""
    from gateway.routes import integrations_connections as console

    return {r.detail["name"]: r for r in await console._mcp_rows(org, _admin(admin, org))}


def _stamp(p: Any, org: str, name: str) -> tuple[Any, Any]:
    """``(updated_at, last_sync_at)`` of the stored row, from the database."""
    [row] = _q(p, "SELECT updated_at, last_sync_at FROM integration_connections "
                  "WHERE organization_id = CAST(:o AS uuid) AND provider = :prov",
               o=org, prov=f"mcp:{name}")
    return row["updated_at"], row["last_sync_at"]


async def test_a_paired_row_carries_its_first_fresh_poll(run) -> None:  # noqa: F811
    name = _name("a")
    credential, _, _ = await _pair(run, run.org_a, name)
    waiting = (await _console(run.org_a))[name]
    assert (waiting.status, waiting.last_sync_at, waiting.link_first_poll_at) == (
        "needs_reconnect", None, None)
    assert (await _poll_once(credential)).status_code == 200
    shown = (await _console(run.org_a))[name]
    # The status and the error stay as the Test and the run filters read them.
    assert (shown.status, shown.last_error, shown.last_sync_at) == (
        "needs_reconnect", None, None)
    assert shown.link_first_poll_at is not None
    assert "link_first_poll_at" not in shown.detail
    # The stored row still waits. Only a run read writes it.
    assert _row(run, run.org_a, name)["status"] == "needs_reconnect"


async def test_the_console_read_writes_nothing(run, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp, store

    name = _name("b")
    credential, _, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    before_row, before_stamp = _row(run, run.org_a, name), _stamp(run, run.org_a, name)

    def _boom(*_a: Any, **_k: Any) -> None:
        raise AssertionError("the console read must not write or lock a row")

    for fn in ("set_status", "mark_synced_at", "lock_by_id", "save_link"):
        if hasattr(store, fn):
            monkeypatch.setattr(store, fn, _boom)
    monkeypatch.setattr(mcp, "_write_link_state", _boom)
    for _ in range(2):
        assert (await _console(run.org_a))[name].link_first_poll_at is not None
    assert _row(run, run.org_a, name) == before_row
    assert _stamp(run, run.org_a, name) == before_stamp
    assert before_row["status"] == "needs_reconnect" and before_row["last_sync_at"] is None


async def test_a_stale_health_stays_not_connected(run) -> None:  # noqa: F811
    name = _name("c")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    await _age_health(run.org_a, connection_id)
    shown = (await _console(run.org_a))[name]
    assert (shown.status, shown.link_first_poll_at) == ("needs_reconnect", None)


@pytest.mark.parametrize("how", ["revoke", "idle"])
async def test_an_ended_credential_stays_needs_reconnect(run, how: str) -> None:  # noqa: F811
    name = _name(f"d{how[:2]}")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    assert (await _console(run.org_a))[name].link_first_poll_at is not None
    _end_credential(run, connection_id, how)
    shown = (await _console(run.org_a))[name]
    assert (shown.status, shown.link_first_poll_at) == ("needs_reconnect", None)


async def test_tally_down_at_the_first_poll_carries_no_first_poll(run) -> None:  # noqa: F811
    """The guide says "TallyPrime is open". A poll with the source down must
    not carry the field."""
    name = _name("t")
    credential, _, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential, tally="down")
    shown = (await _console(run.org_a))[name]
    assert (shown.status, shown.last_error, shown.link_first_poll_at) == (
        "needs_reconnect", None, None)


async def test_a_read_of_org_b_never_reads_or_shows_a_row_of_org_a(run) -> None:  # noqa: F811
    name_a, name_b = _name("ea"), _name("eb")
    cred_a, _, _ = await _pair(run, run.org_a, name_a)
    await _pair(run, run.org_b, name_b, admin=ADMIN_B)
    await _poll_once(cred_a)
    rows_b = await _console(run.org_b, ADMIN_B)
    assert name_a not in rows_b
    assert (rows_b[name_b].status, rows_b[name_b].link_first_poll_at) == ("needs_reconnect", None)
    assert (await _console(run.org_a))[name_a].link_first_poll_at is not None
    assert _row(run, run.org_b, name_b)["status"] == "needs_reconnect"


async def test_an_org_off_the_flag_makes_no_health_read(run, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    name = _name("f")
    credential, _, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    monkeypatch.setattr(get_settings(), "link_connector_orgs", run.org_b, raising=False)
    reads: list[str] = []
    real = mcp._read_link_health

    async def _count(org: str, connection_id: str, nm: str) -> Any:
        reads.append(org)
        return await real(org, connection_id, nm)

    monkeypatch.setattr(mcp, "_read_link_health", _count)
    shown = (await _console(run.org_a))[name]
    assert (shown.status, shown.link_first_poll_at) == ("needs_reconnect", None)
    assert reads == []


@pytest.mark.parametrize("case", ["fresh", "down", "stale", "revoked", "idle"])
async def test_the_display_and_the_run_read_write_decide_the_same(run, case: str) -> None:  # noqa: F811
    """One rule: the display state equals the state that ``_write_link_state``
    writes for the same row, health and credential."""
    from acb_auth import connector_link as link
    from gateway.connections import mcp, store
    from gateway.db import tenant_session

    name = _name(f"g{case[:3]}")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential, **({"tally": "down"} if case == "down" else {}))
    if case == "stale":
        await _age_health(run.org_a, connection_id)
    if case in ("revoked", "idle"):
        _end_credential(run, connection_id, "revoke" if case == "revoked" else "idle")
    [srv] = [s for s in await mcp.list_servers(run.org_a) if s.name == name]
    now = time.time()
    view = await mcp.link_display_state(run.org_a, srv, now)
    health = await link.read_health(run.org_a, connection_id)
    async with tenant_session(run.org_a) as db:
        [conn] = [c for c in await store.list_all(db, run.org_a) if c.id == connection_id]
    written = await mcp._write_link_state(run.org_a, conn, health, now)
    if written is None or written.status != store.STATUS_CONNECTED:
        assert view is None
    else:
        assert view is not None and view.code == written.last_error
        assert view.polled_at == written.last_sync_at
    assert (view is not None) == (case in ("fresh", "down"))


async def test_a_repair_after_the_last_poll_carries_no_first_poll(run) -> None:  # noqa: F811
    """A credential claimed AFTER the last poll: that poll came from the
    credential before it. The display shows nothing, and the run read writes
    nothing (``_link_target``)."""
    from acb_auth import connector_link as link
    from gateway.connections import mcp, store
    from gateway.db import tenant_session
    from sqlalchemy import text

    name = _name("rp")
    credential, connection_id, _ = await _pair(run, run.org_a, name)
    await _poll_once(credential)
    assert (await _console(run.org_a))[name].link_first_poll_at is not None
    with run.admin_engine.begin() as c:
        c.execute(text("UPDATE connector_link_credential SET created_at = now() + interval '1 hour' "
                       "WHERE connection_id = CAST(:id AS uuid)"), {"id": connection_id})
    shown = (await _console(run.org_a))[name]
    assert (shown.status, shown.link_first_poll_at) == ("needs_reconnect", None)
    before = _row(run, run.org_a, name)
    health = await link.read_health(run.org_a, connection_id)
    async with tenant_session(run.org_a) as db:
        [conn] = [c for c in await store.list_all(db, run.org_a) if c.id == connection_id]
    assert await mcp._write_link_state(run.org_a, conn, health, time.time()) is None
    assert _row(run, run.org_a, name) == before
