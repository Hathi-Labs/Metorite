"""LNK-4b part b — the ``link`` filter of ``mcp.enabled_meta``, with no database.

Spec: ``project-docs/specs/integrations_console.md`` §7.4 (LNK-4b part b)
and §3.8.12 row (j). The R8 half is in
``test_connector_link_transport_r8.py``.

The DB read of ``enabled_meta`` is a fake. Redis is the fake of
``test_connector_link_transport.py`` under the REAL tenant wrapper. What this
file pins:

- ``"fresh"`` (the default) keeps a ``link`` row only for an org on
  ``LINK_CONNECTOR_ORGS`` with a health that is 60 s old or less;
- a Redis fault drops each ``link`` row and keeps every other row;
- an org with no ``link`` row reads no Redis;
- ``"flag"`` keeps a stale ``link`` row of an org on the flag, drops it for
  an org off the flag, and reads no health;
- the read writes no row and sets no recheck marker;
- the health reads come after the tenant session closes;
- an unknown filter raises ``ValueError`` before any read;
- the callers: ``catalog_tools`` and ``call_read_tool`` take ``"fresh"``,
  and ``approve_tool`` takes ``"flag"``. ``refresh``, ``org_read_run`` and
  ``_attachable_rows`` send ``"fresh"``. The catalog check of a skill
  (``skills._catalog_ids``) sends ``"flag"``, the owner's choice (task 5190).

Run::

    uv run pytest tests/unit/test_enabled_meta_link_filter.py -v
"""
from __future__ import annotations

import contextlib
import time
import uuid
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings

from tests.unit.test_connector_link_door import CONN, ORG, OTHER_CONN, OTHER_ORG
from tests.unit.test_connector_link_transport import (  # noqa: F401  (fixtures)
    _health,
    lnk,
    redis,
    store,
)

pytest.importorskip("agent_framework", reason="agent_framework not installed")


def _row(name: str, conn: str, *, link: bool = True, status: str = "connected",
         last_error: str | None = None) -> Any:
    from gateway.connections import store as conn_store

    meta: dict[str, Any] = {"agent_scope": ["*"]}
    meta.update({"transport": "link"} if link else {
        "transport": "http-sse", "url": f"https://{name}.example/mcp"})
    return conn_store.Connection(
        id=conn, organization_id=ORG, provider=f"mcp:{name}", owning_app="integrations",
        scope_kind="org", member_email=None, status=status, provider_meta=meta, scopes=(),
        connected_by=None, last_sync_at=None, last_error=last_error, created_at=None,
        updated_at=None)


@pytest.fixture
def rows(monkeypatch) -> list[Any]:
    """The DB read of ``enabled_meta`` as a fake: the list is the rows of the
    org. A row write or a recheck marker fails the test."""
    from gateway.connections import mcp
    from gateway.connections import store as conn_store

    listed: list[Any] = []

    @contextlib.asynccontextmanager
    async def _session(_org: str) -> AsyncIterator[object]:
        yield object()

    async def _migrate(_db: Any, _org: str) -> int:
        return 0

    async def _list(_db: Any, _org: str, *_a: Any) -> list[Any]:
        return list(listed)

    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the metadata read writes no row and sets no marker")

    monkeypatch.setattr(mcp, "tenant_session", _session)
    monkeypatch.setattr(mcp, "migrate_legacy", _migrate)
    monkeypatch.setattr(conn_store, "list_by_prefix", _list)
    monkeypatch.setattr(mcp, "_write_link_state", _never)
    monkeypatch.setattr(mcp, "_link_recheck_due", _never)
    return listed


def _names(servers: list[Any]) -> list[str]:
    return sorted(s.name for s in servers)


async def test_the_full_filter_keeps_a_fresh_link_row_and_drops_a_stale_one(
        lnk, rows) -> None:  # noqa: F811 - a fixture
    from gateway.connections import mcp

    missing = str(uuid.uuid4())
    rows.extend([_row("docs", str(uuid.uuid4()), link=False), _row("tally", CONN),
                 _row("tally2", OTHER_CONN), _row("tally3", missing,
                                                  last_error="link_no_poll")])
    await _health(ORG, CONN)
    await _health(ORG, OTHER_CONN, at=time.time() - 120)
    assert _names(await mcp.enabled_meta(ORG)) == ["docs", "tally"]
    assert _names(await mcp.enabled_meta(ORG, link_filter="fresh")) == ["docs", "tally"]
    assert lnk.calls.get("set", 0) == 0


async def test_the_full_filter_drops_a_link_row_of_an_org_off_the_flag(
        lnk, rows, monkeypatch) -> None:  # noqa: F811 - a fixture
    from gateway.connections import mcp

    monkeypatch.setattr(get_settings(), "link_connector_orgs", OTHER_ORG, raising=False)
    rows.extend([_row("docs", str(uuid.uuid4()), link=False), _row("tally", CONN)])
    await _health(ORG, CONN)
    lnk.calls.clear()
    assert _names(await mcp.enabled_meta(ORG)) == ["docs"]
    assert lnk.calls.get("hgetall", 0) == 0


async def test_a_redis_fault_drops_each_link_row_and_keeps_the_http_rows(
        lnk, rows) -> None:  # noqa: F811 - a fixture
    from gateway.connections import mcp

    rows.extend([_row("docs", str(uuid.uuid4()), link=False), _row("tally", CONN),
                 _row("wiki", str(uuid.uuid4()), link=False), _row("tally2", OTHER_CONN)])
    await _health(ORG, CONN)
    await _health(ORG, OTHER_CONN)
    lnk.fail_cmds.add("hgetall")
    assert _names(await mcp.enabled_meta(ORG)) == ["docs", "wiki"]
    assert lnk.calls.get("hgetall", 0) == 2


async def test_an_org_with_no_link_row_reads_no_redis(
        lnk, rows) -> None:  # noqa: F811 - a fixture
    from gateway.connections import mcp

    rows.extend([_row("docs", str(uuid.uuid4()), link=False),
                 _row("wiki", str(uuid.uuid4()), link=False)])
    for link_filter in ("fresh", "flag"):
        assert _names(await mcp.enabled_meta(ORG, link_filter=link_filter)) == ["docs", "wiki"]
    assert lnk.calls == {}


async def test_the_flag_filter_keeps_a_stale_row_on_the_flag_and_reads_no_health(
        lnk, rows, monkeypatch) -> None:  # noqa: F811 - a fixture
    from gateway.connections import mcp

    rows.extend([_row("docs", str(uuid.uuid4()), link=False), _row("tally", CONN)])
    await _health(ORG, CONN, at=time.time() - 120)
    lnk.calls.clear()
    assert _names(await mcp.enabled_meta(ORG, link_filter="flag")) == ["docs", "tally"]
    assert lnk.calls == {}
    monkeypatch.setattr(get_settings(), "link_connector_orgs", OTHER_ORG, raising=False)
    assert _names(await mcp.enabled_meta(ORG, link_filter="flag")) == ["docs"]
    assert lnk.calls == {}


async def test_a_row_that_is_not_connected_stays_out_in_each_mode(
        lnk, rows) -> None:  # noqa: F811 - a fixture
    from gateway.connections import mcp

    rows.extend([_row("docs", str(uuid.uuid4()), link=False, status="needs_reconnect"),
                 _row("tally", CONN, status="needs_reconnect")])
    await _health(ORG, CONN)
    for link_filter in ("fresh", "flag"):
        assert await mcp.enabled_meta(ORG, link_filter=link_filter) == []


async def test_the_health_read_of_the_metadata_read_waits_for_a_link_slot(
        lnk, rows, monkeypatch) -> None:  # noqa: F811 - a fixture
    """R7: ``enabled_meta`` reads the health under ``redis_slots``."""
    from gateway.connections import mcp

    from tests.unit.test_connector_link_transport import _waits_for_a_slot

    rows.append(_row("tally", CONN))
    await _health(ORG, CONN)
    await _waits_for_a_slot(monkeypatch, "read_health", lambda: mcp.enabled_meta(ORG))


# ── The callers ─────────────────────────────────────────────────────────────


async def test_the_catalog_and_the_live_read_skip_a_stale_link_server_and_approve_finds_it(
        lnk, rows) -> None:  # noqa: F811 - a fixture
    """``catalog_tools`` and ``call_read_tool`` take the full filter, so a
    stale link server is not in the catalog, and the live read refuses it as
    no server. ``approve_tool`` takes the flag only: it finds the server, and
    it stops at the next check (no fresh list), not at ``ServerNotFound``."""
    from gateway.connections import mcp_tools

    rows.extend([_row("docs", str(uuid.uuid4()), link=False), _row("tally", CONN)])
    await _health(ORG, CONN, at=time.time() - 120)

    states: list[dict[str, Any]] = []
    await mcp_tools.catalog_tools(ORG, may_use=lambda _p: True, states=states)
    assert [s["server"] for s in states] == ["docs"]

    with pytest.raises(mcp_tools.LiveRefused) as refused:
        await mcp_tools.call_read_tool(ORG, "a@example.com", "tally", "ledger_balance", {},
                                       may_use=lambda _p: True)
    assert refused.value.reason == mcp_tools.LIVE_NO_SERVER

    with pytest.raises(mcp_tools.ListNotFresh):
        await mcp_tools.approve_tool(ORG, "tally", "ledger_balance", member="a@example.com",
                                     expected_hash="x")


@pytest.mark.parametrize("fault", ["the PC is off", "Redis fails"])
async def test_an_app_that_reads_an_absent_link_server_says_try_again_later(
        lnk, rows, fault) -> None:  # noqa: F811 - a fixture
    """CONN-1 (task 7421). The PC of the connector is off, or its health cannot
    be read. The approval still holds, so the answer of the door never says
    that an admin must approve."""
    from acb_common.studio_manifest import parse_uses
    from gateway.connections import mcp_tools
    from gateway.routes.studio import invoke

    rows.append(_row("tally", CONN))
    await _health(ORG, CONN, at=time.time() - (120 if fault == "the PC is off" else 0))
    if fault == "Redis fails":
        lnk.fail_cmds.add("hgetall")
    out = invoke._Outcome(action="peek", uses="mcp:tally.ledger_balance")
    await invoke._run_live_read(ORG, "a@example.com", parse_uses("mcp:tally.ledger_balance"), b"",
                                out, lambda _p: True, mcp_tools.ReadPin(CONN, str(uuid.uuid4())))
    assert out.refusal is None and out.unmet is None
    with pytest.raises(invoke.HTTPException) as answer:
        invoke._answer(out)
    assert answer.value.status_code == 503
    assert answer.value.detail["code"] == "mcp_server_not_found"
    assert answer.value.detail["message"].endswith("does not answer now, so try again later.")


async def test_approve_finds_no_link_server_of_an_org_off_the_flag(
        lnk, rows, monkeypatch) -> None:  # noqa: F811 - a fixture
    from gateway.connections import mcp_tools

    monkeypatch.setattr(get_settings(), "link_connector_orgs", OTHER_ORG, raising=False)
    rows.append(_row("tally", CONN))
    await _health(ORG, CONN)
    with pytest.raises(mcp_tools.ServerNotFound):
        await mcp_tools.approve_tool(ORG, "tally", "ledger_balance", member="a@example.com",
                                     expected_hash="x")


# ── The order of the reads, and a bad filter ────────────────────────────────


async def test_the_health_read_comes_after_the_session_closes(
        lnk, rows, monkeypatch) -> None:  # noqa: F811 - a fixture
    """The PR relies on this order: ``enabled_meta`` holds no DB session
    while it waits for a link slot or reads the health."""
    from acb_auth import connector_link
    from gateway.connections import mcp

    state = SimpleNamespace(open=False, sessions=0, reads=[])

    @contextlib.asynccontextmanager
    async def _session(_org: str) -> AsyncIterator[object]:
        state.open = True
        state.sessions += 1
        try:
            yield object()
        finally:
            state.open = False

    real = connector_link.read_health

    async def _read(*a: Any, **k: Any) -> Any:
        state.reads.append(state.open)
        return await real(*a, **k)

    monkeypatch.setattr(mcp, "tenant_session", _session)
    monkeypatch.setattr(connector_link, "read_health", _read)
    rows.extend([_row("tally", CONN), _row("tally2", OTHER_CONN)])
    await _health(ORG, CONN)
    await _health(ORG, OTHER_CONN)
    assert _names(await mcp.enabled_meta(ORG, link_filter="fresh")) == ["tally", "tally2"]
    assert state.sessions == 1
    assert state.reads == [False, False]


@pytest.mark.parametrize("bad", ["", "FRESH", "full", "flag ", None, 1])
async def test_an_unknown_filter_raises_before_any_read(
        lnk, rows, monkeypatch, bad) -> None:  # noqa: F811 - a fixture
    from gateway.connections import mcp

    @contextlib.asynccontextmanager
    async def _no_session(_org: str) -> AsyncIterator[object]:
        raise AssertionError("a bad filter opens no session")
        yield object()  # pragma: no cover

    monkeypatch.setattr(mcp, "tenant_session", _no_session)
    rows.append(_row("tally", CONN))
    with pytest.raises(ValueError, match="link_filter"):
        await mcp.enabled_meta(ORG, link_filter=bad)
    assert lnk.calls == {}


# ── The filter that each caller sends ───────────────────────────────────────


@pytest.fixture
def sent(monkeypatch) -> list[str]:
    """A spy on ``enabled_meta``: it records the filter of each call, and it
    gives no server."""
    from gateway.connections import mcp

    seen: list[str] = []

    async def _spy(org: str, *, link_filter: str) -> list[Any]:
        assert org == ORG
        seen.append(link_filter)
        return []

    monkeypatch.setattr(mcp, "enabled_meta", _spy)
    return seen


async def test_the_refresh_and_the_no_member_run_send_fresh(sent) -> None:
    from gateway.connections import mcp_tools

    with pytest.raises(mcp_tools.RefreshRefused):
        await mcp_tools.refresh(ORG, "tally", may_use=lambda _p: True)
    with pytest.raises(mcp_tools.LiveRefused) as refused:
        async with mcp_tools.org_read_run(ORG, "tally"):
            pass  # pragma: no cover
    assert refused.value.reason == mcp_tools.LIVE_NO_SERVER
    assert sent == ["fresh", "fresh"]


async def test_the_run_lookahead_sends_fresh(sent, monkeypatch) -> None:
    from orchestrator import _maf_mcp, _tool_injection

    monkeypatch.setattr(_maf_mcp, "maf_mcp_org_allowed", lambda org: bool(org))
    monkeypatch.setattr(_maf_mcp, "is_native_maf_agent", lambda _agent: True)
    assert await _tool_injection._attachable_rows(object(), "a", ORG, lambda *_a: True) == []
    assert sent == ["fresh"]


async def test_the_catalog_sends_its_filter_and_fresh_by_default(sent, monkeypatch) -> None:
    from gateway.connections import mcp_tools
    from gateway.routes.studio import actions

    for link_filter in ("fresh", "flag"):
        await mcp_tools.catalog_tools(ORG, may_use=lambda _p: True, link_filter=link_filter)
    await mcp_tools.catalog_tools(ORG, may_use=lambda _p: True)
    monkeypatch.setattr(actions, "current_tenant", lambda: ORG)
    await actions._mcp_rows(lambda _p: True, link_filter="flag")
    await actions._mcp_rows(lambda _p: True)
    assert sent == ["fresh", "flag", "fresh", "flag", "fresh"]


async def test_the_catalog_check_of_a_skill_sends_flag(monkeypatch) -> None:
    """The owner chose "flag" for the catalog check of a skill (task 5190,
    5 Dec 2026). The check makes no call through the link."""
    from gateway.routes.studio import actions, skills

    seen: list[dict[str, Any]] = []

    async def _catalog(**k: Any) -> list[dict[str, Any]]:
        seen.append(k)
        return []

    monkeypatch.setattr(actions, "catalog_rows", _catalog)
    user = SimpleNamespace(email="a@example.com", has_permission=lambda _p: True)
    await skills._catalog_ids(user)  # type: ignore[arg-type]
    assert [k.get("link_filter") for k in seen] == ["flag"]
