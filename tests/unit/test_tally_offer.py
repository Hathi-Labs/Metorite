"""LCJ-1f (task 5998) — the offer of Connect Tally in the chat block.

Spec: ``project-docs/specs/integrations_console.md`` §7.4 (LCJ-1f).

What this file pins, with the exact words:

- the one offer line (``server_brief.TALLY_OFFER_LINE``). It says "connect"
  and "computer", and never "pair", "link", "MCP", "local connector" or "port";
- the gates of ``_tool_injection._tally_offer``: the four flags
  (``CONNECTED_SYSTEMS_ORGS``, ``GUIDE_ORGS``, ``CONNECT_GUIDE_ORGS`` and
  ``LINK_CONNECTOR_ORGS``), the two rights of the Add menu
  (``feature:integrations`` and ``integrations:manage``) and no Tally row;
- the reader ``mcp.tally_link_present``: a live, a stale and a waiting Tally
  row count, a ``disconnected`` row and a Business Central row do not;
- the wire through ``_inject_mcp_servers``: the line is the last line of the
  block, and with a flag off the block keeps its bytes;
- a fault gives no line and never blocks the run.

The R8 twin is ``test_tally_offer_r8.py``.

Run::

    uv run pytest tests/unit/test_tally_offer.py -v
"""
from __future__ import annotations

import contextlib
import re
from collections.abc import AsyncIterator
from types import SimpleNamespace as S
from typing import Any

import pytest
from acb_common import get_settings
from acb_skills import server_brief as sb

pytest.importorskip("agent_framework", reason="agent_framework not installed")

from gateway.connections import mcp as registry
from gateway.connections import store as conn_store
from orchestrator import _maf_mcp, executor, guide_tools
from orchestrator import _tool_injection as ti

ORG = "8a6f0c3e-1b2d-4c5e-9f70-0123456789ab"
FLAGS = ("connected_systems_orgs", "guide_orgs", "connect_guide_orgs", "link_connector_orgs")
EXPECTED = (
    "- TallyPrime: No computer with TallyPrime is connected to this organization. "
    "When the member asks about Tally books, tell the member this. "
    "Then offer to start the guide integrations.connect-tally. "
    "It opens Connect Tally, where the member can connect a computer."
)


def _flags(monkeypatch: Any, *, off: str = "") -> None:
    """Each flag holds the org, except the flag named *off*. The run's org is
    ORG, as ``guide_tools.may_run`` reads the guide flag for the run's org."""
    for name in FLAGS:
        monkeypatch.setattr(get_settings(), name, "" if name == off else ORG, raising=False)
    monkeypatch.setattr(executor, "_current_run_org", lambda: ORG)


def _authz(*rights: str) -> Any:
    """A grant check of a run with a member who holds *rights*."""
    def _authorized(_svc: str) -> bool:
        return True

    _authorized.has_permission = lambda p: p in rights  # type: ignore[attr-defined]
    return _authorized


ADMIN = _authz("feature:integrations", "integrations:manage", guide_tools.ADMIN_PAGE_PERMISSION)
#: The two rights of the Add menu, with no admin right: a custom role.
MANAGER = _authz("feature:integrations", "integrations:manage")
ORCH = ti._BUILD_AGENT


def _present(monkeypatch: Any, value: bool | None) -> list[str]:
    """Fake the reader. The list records each org it read."""
    reads: list[str] = []

    async def _read(org: str) -> bool | None:
        reads.append(org)
        return value

    monkeypatch.setattr(registry, "tally_link_present", _read)
    return reads


@pytest.fixture(autouse=True)
def _clean() -> Any:
    sb.set_attached(())
    ti._TALLY_OFFER.set("")
    yield
    sb.set_attached(())
    ti._TALLY_OFFER.set("")


# ── The words (pure) ────────────────────────────────────────────────────────

def test_the_offer_line_words() -> None:
    assert sb.TALLY_OFFER_LINE == EXPECTED


def test_the_offer_line_says_connect_and_computer_and_no_banned_word() -> None:
    line = sb.TALLY_OFFER_LINE.lower()
    assert "connect" in line and "computer" in line
    for banned in ("pair", "link", "mcp", "local connector", "registry", "port"):
        assert re.search(rf"\b{banned}", line) is None, banned
    assert ";" not in line
    for sentence in re.split(r"(?<=\.) ", sb.TALLY_OFFER_LINE.removeprefix("- TallyPrime: ")):
        assert len(sentence.split()) <= 20, sentence


def test_no_server_name_can_take_the_offer_key() -> None:
    assert registry.NAME_RE.match(sb.TALLY_OFFER_KEY) is None


# ── The gates of _tally_offer ───────────────────────────────────────────────

async def test_a_manager_of_an_org_with_no_tally_row_gets_the_line(monkeypatch) -> None:
    _flags(monkeypatch)
    reads = _present(monkeypatch, False)
    assert await ti._tally_offer(ORG, ADMIN, ORCH) == EXPECTED
    assert reads == [ORG]


async def test_a_member_without_integrations_manage_gets_no_line(monkeypatch) -> None:
    _flags(monkeypatch)
    reads = _present(monkeypatch, False)
    assert await ti._tally_offer(ORG, _authz("feature:integrations"), ORCH) == ""
    assert reads == []  # no right, no read


async def test_a_member_without_the_feature_gets_no_line(monkeypatch) -> None:
    _flags(monkeypatch)
    _present(monkeypatch, False)
    assert await ti._tally_offer(ORG, _authz("integrations:manage"), ORCH) == ""


@pytest.mark.parametrize("authz", [None, lambda _svc: True, lambda _svc: False])
async def test_a_run_with_no_folded_check_gets_no_line(monkeypatch, authz: Any) -> None:
    _flags(monkeypatch)
    _present(monkeypatch, False)
    assert await ti._tally_offer(ORG, authz, ORCH) == ""


async def test_a_manager_with_no_admin_right_gets_no_line_and_no_read(monkeypatch) -> None:
    """The guide is admin_only, so show_guide refuses this member (review P2)."""
    _flags(monkeypatch)
    reads = _present(monkeypatch, False)
    assert await ti._tally_offer(ORG, MANAGER, ORCH) == ""
    assert reads == []


@pytest.mark.parametrize("agent_name", ["mira", "crm_agent", "", None])
async def test_an_agent_with_no_guide_tool_gets_no_line_and_no_read(monkeypatch, agent_name: Any) -> None:
    """Only build_orchestrator_agent holds find_guide and show_guide (review P2)."""
    _flags(monkeypatch)
    reads = _present(monkeypatch, False)
    assert await ti._tally_offer(ORG, ADMIN, agent_name) == ""
    assert reads == []


async def test_a_live_tally_row_gives_no_line(monkeypatch) -> None:
    _flags(monkeypatch)
    _present(monkeypatch, True)
    assert await ti._tally_offer(ORG, ADMIN, ORCH) == ""


@pytest.mark.parametrize("flag", FLAGS)
async def test_each_flag_off_gives_no_line_and_no_read(monkeypatch, flag: str) -> None:
    _flags(monkeypatch, off=flag)
    reads = _present(monkeypatch, False)
    assert await ti._tally_offer(ORG, ADMIN, ORCH) == ""
    assert reads == []


async def test_a_read_fault_gives_no_line(monkeypatch) -> None:
    _flags(monkeypatch)

    async def _boom(org: str) -> bool:
        raise RuntimeError("db down")

    monkeypatch.setattr(registry, "tally_link_present", _boom)
    assert await ti._tally_offer(ORG, ADMIN, ORCH) == ""


async def test_a_check_fault_gives_no_line(monkeypatch) -> None:
    _flags(monkeypatch)
    _present(monkeypatch, False)

    def _authorized(_svc: str) -> bool:
        return True

    def _raise(_p: str) -> bool:
        raise RuntimeError("identity down")

    _authorized.has_permission = _raise  # type: ignore[attr-defined]
    assert await ti._tally_offer(ORG, _authorized, ORCH) == ""


# ── The reader: tally_link_present ──────────────────────────────────────────

def _row(name: str, *, status: str = "connected", kind: str | None = "tally",
         transport: str = "link") -> Any:
    connector = {"machine": "Office-PC"} if kind is None else {"machine": "Office-PC", "kind": kind}
    return conn_store.Connection(
        id=name, organization_id=ORG, provider=f"mcp:{name}", owning_app="integrations",
        scope_kind="org", member_email=None, status=status,
        provider_meta={"agent_scope": ["*"], "transport": transport, "connector": connector},
        scopes=(), connected_by=None, last_sync_at=None, last_error=None,
        created_at=None, updated_at=None)


class _Rows(list):
    """The rows that the fake store lists, and the orgs of each session."""

    def __init__(self, listed: list[Any], opened: list[str]) -> None:
        super().__init__()
        self.listed = listed
        self.opened = opened

    def append(self, row: Any) -> None:
        self.listed.append(row)

    def extend(self, more: Any) -> None:
        self.listed.extend(more)


@pytest.fixture
def rows(monkeypatch) -> Any:
    listed: list[Any] = []
    opened: list[str] = []

    @contextlib.asynccontextmanager
    async def _session(org: str) -> AsyncIterator[object]:
        opened.append(org)
        yield object()

    async def _list(_db: Any, _org: str, *_a: Any) -> list[Any]:
        return list(listed)

    monkeypatch.setattr(registry, "tenant_session", _session)
    monkeypatch.setattr(conn_store, "list_by_prefix", _list)
    monkeypatch.setattr(get_settings(), "link_connector_orgs", ORG, raising=False)
    return _Rows(listed, opened)


async def test_no_row_reads_false(rows) -> None:
    assert await registry.tally_link_present(ORG) is False


@pytest.mark.parametrize("status", ["connected", "needs_reconnect", "needs_reset"])
async def test_a_tally_row_in_any_state_but_disconnected_reads_true(rows, status: str) -> None:
    rows.append(_row("tally", status=status))
    assert await registry.tally_link_present(ORG) is True


async def test_a_row_with_no_kind_is_a_tally_row(rows) -> None:
    rows.append(_row("tally", kind=None))
    assert await registry.tally_link_present(ORG) is True


async def test_a_disconnected_row_reads_false(rows) -> None:
    rows.append(_row("tally", status="disconnected"))
    assert await registry.tally_link_present(ORG) is False


async def test_a_business_central_row_or_a_url_row_reads_false(rows) -> None:
    rows.extend([_row("bc", kind="business-central"), _row("web", transport="http-sse")])
    assert await registry.tally_link_present(ORG) is False


async def test_an_org_off_the_link_flag_reads_none_and_opens_no_session(rows, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "link_connector_orgs", "", raising=False)
    rows.append(_row("tally"))
    assert await registry.tally_link_present(ORG) is None
    assert rows.opened == []


async def test_a_stale_row_gives_no_offer_and_its_own_line_stands_alone(rows, monkeypatch) -> None:
    """A ``connected`` row with no poll is in ``link_stale_meta``. The reader
    counts it, so the run gives the computer line and no offer."""
    _flags(monkeypatch)
    rows.append(_row("tally"))
    assert await ti._tally_offer(ORG, ADMIN, ORCH) == ""


# ── The wire: _inject_mcp_servers ───────────────────────────────────────────

def _world(monkeypatch: Any, servers: list[Any], attached: list[str]) -> None:
    async def stored(org: str, **kw: Any) -> list[Any]:
        return servers

    async def attach(agent: Any, maf: Any, opened: Any, **kw: Any) -> list[str]:
        return attached

    async def nothing(*a: Any, **kw: Any) -> dict[str, Any]:
        return {}

    async def none(*a: Any, **kw: Any) -> list[Any]:
        return []

    async def no_source(*a: Any, **kw: Any) -> None:
        return None

    monkeypatch.setattr(registry, "servers_for_org", stored)
    monkeypatch.setattr(_maf_mcp, "attach_mcp_tools", attach)
    monkeypatch.setattr(_maf_mcp, "is_native_maf_agent", lambda a: True)
    monkeypatch.setattr(_maf_mcp, "maf_mcp_org_allowed", lambda org: True)
    monkeypatch.setattr(ti, "_keep_mcp_server", lambda s, a: True)
    monkeypatch.setattr(ti, "_maf_servers", lambda s, a: list(s))
    monkeypatch.setattr(ti, "_mcp_reasons", nothing)
    monkeypatch.setattr(ti, "_mcp_models", nothing)
    monkeypatch.setattr(ti, "_reconnect_rows", none)
    monkeypatch.setattr(ti, "_stale_link_rows", none)
    monkeypatch.setattr(ti, "_link_source_lines", no_source)
    monkeypatch.setattr(ti, "_count_left_out", nothing)
    monkeypatch.setattr(executor, "_current_run_org", lambda: ORG)


def _server(name: str) -> Any:
    return S(name=name, label=name.title(), description=f"{name} data", agent_scope=("*",),
             transport="http-sse", url="https://x.test")


async def _inject(authz: Any = ADMIN, agent_name: str = ORCH) -> str:
    await ti._inject_mcp_servers(S(mcp_tools=[], tools=[]), agent_name, organization_id=ORG,
                                 is_authorized=authz)
    return sb.attached_block()


async def test_an_org_with_no_server_gets_the_block_with_the_offer_only(monkeypatch) -> None:
    _flags(monkeypatch)
    _present(monkeypatch, False)
    _world(monkeypatch, [], [])
    assert await _inject() == f"{sb.BLOCK_HEADER}\n{EXPECTED}"


async def test_the_offer_is_the_last_line_after_a_server(monkeypatch) -> None:
    _flags(monkeypatch)
    _present(monkeypatch, False)
    _world(monkeypatch, [_server("crm")], ["crm"])
    text = await _inject()
    assert text.splitlines()[-2] == EXPECTED  # then the standing rule
    assert text.splitlines()[-1] == sb.STANDING_RULE


@pytest.mark.parametrize("flag", FLAGS)
async def test_a_flag_off_keeps_the_block_byte_for_byte(monkeypatch, flag: str) -> None:
    """The block of the run is the block before LCJ-1f: the brief of the
    server and the standing rule, and no other byte."""
    _flags(monkeypatch, off=flag)
    reads = _present(monkeypatch, False)
    _world(monkeypatch, [_server("crm")], ["crm"])
    before = sb.block([("crm", sb.server_brief("Crm", "crm", "crm data", [], None, None))])
    assert await _inject() == before
    assert reads == []


async def test_a_specialist_run_keeps_the_block_byte_for_byte(monkeypatch) -> None:
    _flags(monkeypatch)
    reads = _present(monkeypatch, False)
    _world(monkeypatch, [_server("crm")], ["crm"])
    before = sb.block([("crm", sb.server_brief("Crm", "crm", "crm data", [], None, None))])
    assert await _inject(agent_name="crm_agent") == before
    assert reads == []


async def test_a_manager_with_no_admin_right_gets_no_block(monkeypatch) -> None:
    _flags(monkeypatch)
    _present(monkeypatch, False)
    _world(monkeypatch, [], [])
    assert await _inject(MANAGER) == ""


async def test_an_admin_orchestrator_run_gets_the_line(monkeypatch) -> None:
    _flags(monkeypatch)
    _present(monkeypatch, False)
    _world(monkeypatch, [], [])
    assert await _inject(ADMIN, ORCH) == f"{sb.BLOCK_HEADER}\n{EXPECTED}"


async def test_a_member_without_the_right_keeps_the_block_byte_for_byte(monkeypatch) -> None:
    _flags(monkeypatch)
    _present(monkeypatch, False)
    _world(monkeypatch, [], [])
    assert await _inject(_authz("feature:integrations")) == ""


async def test_a_reader_fault_never_blocks_the_run(monkeypatch) -> None:
    _flags(monkeypatch)
    _world(monkeypatch, [_server("crm")], ["crm"])

    async def _boom(org: str) -> bool:
        raise RuntimeError("db down")

    monkeypatch.setattr(registry, "tally_link_present", _boom)
    text = await _inject()
    assert "- Crm (crm)" in text and EXPECTED not in text
