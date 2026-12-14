"""Task 6337: a ``link`` server gets a longer connect budget in the chat.

Production, 14 Dec 2026: Shaurrya's ``jp-tally-rakhi`` connector (a program on
a customer's PC, ``integrations_console.md`` §3.8.3) read "unreachable" on
nearly every chat turn. Each MCP message of the connect goes down the link and
back, the connect sends about four in a row, and one round trip took 2 to 3 s.
So the connect took 9 to 12 s against ``CONNECT_BUDGET_S`` (10 s), and the
CSY-11 retry had only the 5 s left of the 15 s step.

| Row | Acceptance | Fence |
|---|---|---|
| L1 | A link row gets ``LINK_CONNECT_BUDGET_S``, a URL row keeps ``CONNECT_BUDGET_S`` | ``test_a_link_row_gets_the_link_budget`` |
| L2 | The step wall grows only for a turn with a link row | ``test_the_step_wall_grows_only_for_a_link_turn`` |
| L3 | The connect with retry hands each server its own budget | ``test_the_retry_path_hands_each_server_its_budget`` |
| L4 | The connect window sets its deadline from the step budget of its servers | ``test_the_window_deadline_follows_the_servers`` |
| L5 | The flag-off path (one after another) hands each server its own budget | ``test_the_flag_off_path_hands_each_server_its_budget`` |

No fence reads a wall clock: the budgets are recorded, and ``_now`` is scripted.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from orchestrator import _maf_mcp


def _server(name: str, transport: str) -> Any:
    return SimpleNamespace(name=name, transport=transport)


def test_a_link_row_gets_the_link_budget(monkeypatch):
    assert _maf_mcp.LINK_CONNECT_BUDGET_S > _maf_mcp.CONNECT_BUDGET_S
    assert _maf_mcp.connect_budget(_server("jp", "link")) == _maf_mcp.LINK_CONNECT_BUDGET_S
    # The case and the spaces of the stored value do not matter.
    assert _maf_mcp.connect_budget(_server("jp", " Link ")) == _maf_mcp.LINK_CONNECT_BUDGET_S
    assert _maf_mcp.connect_budget(_server("books", "http-sse")) == _maf_mcp.CONNECT_BUDGET_S
    # A run tool carries the flag of the attach, not the transport.
    tool = SimpleNamespace(name="jp")
    tool.__dict__[_maf_mcp._LINK_KEY] = True
    assert _maf_mcp.connect_budget(tool) == _maf_mcp.LINK_CONNECT_BUDGET_S
    # The value is read at each call, so a patch of the module is seen.
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", 1.5)
    monkeypatch.setattr(_maf_mcp, "LINK_CONNECT_BUDGET_S", 4.5)
    assert _maf_mcp.connect_budget(_server("books", "http-sse")) == 1.5
    assert _maf_mcp.connect_budget(_server("jp", "link")) == 4.5


def test_the_step_wall_grows_only_for_a_link_turn():
    url_only = [_server("a", "http-sse"), _server("b", "streamable-http")]
    with_link = [*url_only, _server("jp", "link")]
    assert _maf_mcp.step_budget(url_only) == _maf_mcp.MCP_STEP_BUDGET_S
    assert _maf_mcp.step_budget(with_link) == _maf_mcp.LINK_STEP_BUDGET_S
    # The wall leaves the link try its whole budget, and the retry some time.
    assert _maf_mcp.LINK_STEP_BUDGET_S > _maf_mcp.LINK_CONNECT_BUDGET_S


async def test_the_retry_path_hands_each_server_its_budget(monkeypatch):
    monkeypatch.setattr(_maf_mcp, "_now", lambda: 0.0)
    seen: dict[str, float] = {}

    async def connect(server: Any, budget: float) -> Any:
        seen[server.name] = budget
        return _maf_mcp._Connect(server=server, host="h")

    deadline = _maf_mcp.LINK_STEP_BUDGET_S
    for s in (_server("jp", "link"), _server("books", "http-sse")):
        out = await _maf_mcp._connect_with_retry(s, deadline, connect)
        assert out.error is None
    assert seen == {"jp": _maf_mcp.LINK_CONNECT_BUDGET_S, "books": _maf_mcp.CONNECT_BUDGET_S}


@pytest.mark.parametrize(("transports", "wall"), [
    (("http-sse",), "MCP_STEP_BUDGET_S"),
    (("http-sse", "link"), "LINK_STEP_BUDGET_S"),
])
async def test_the_window_deadline_follows_the_servers(monkeypatch, transports, wall):
    monkeypatch.setattr(_maf_mcp, "_now", lambda: 100.0)
    deadlines: list[float] = []

    async def fake_retry(server: Any, deadline: float, _connect: Any) -> Any:
        deadlines.append(deadline)
        return _maf_mcp._Connect(server=server, host="h")

    async def settle(_server: Any, _c: Any) -> bool:
        return True

    monkeypatch.setattr(_maf_mcp, "_connect_with_retry", fake_retry)
    servers = [_server(f"s{i}", t) for i, t in enumerate(transports)]
    await _maf_mcp._connect_window(servers, None, settle)  # type: ignore[arg-type]
    assert deadlines and set(deadlines) == {100.0 + getattr(_maf_mcp, wall)}


def test_the_flag_off_path_hands_each_server_its_budget():
    # The flag-off loop of ``attach_mcp_tools`` connects in turn. Its call
    # must use the per-server budget, not the URL constant.
    import inspect

    source = inspect.getsource(_maf_mcp.attach_mcp_tools)
    assert "await connect(server, connect_budget(server))" in source
    assert "connect(server, CONNECT_BUDGET_S)" not in source
