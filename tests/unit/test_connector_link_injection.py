"""LNK-3b — rule c: a run with no member gets no ``link`` tool (§3.8.7).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.7 rule c, §3.8.8,
§7.4 (LNK-3) and §9, with LNK-Q7 (§10): the owner has not answered, so the
safe default is built, the refusal. LNK-3c adds rule d to this file.

What this file pins:

- a run with no verified member gets no ``link`` row, in the injection
  (``_maf_servers``) and in each lookahead (``_row_may_attach``). A URL row
  of the same run still attaches;
- a run with no grant check (``_integration_authorizer`` gave ``None``, such
  as a ``system:`` principal on the stream path) gets no ``link`` row, even
  with a member bound;
- a verified member with the grant gets the row, with its transport, its
  connection and its org, and no URL;
- a ``link`` row goes through the same grant check as a URL row. So a member
  that the check refuses, such as a later joiner of "Only these people"
  (§3.9 ``chosen``), gets no tool. The R8 of rule g on the real resolver is
  LNK-3c (``test_connector_link_access_r8.py``);
- a fault of the member read refuses, and OAuth never refreshes a link row;
- end to end, a run with no member attaches no link tool and sends nothing
  down the link.

Run::

    uv run pytest tests/unit/test_connector_link_injection.py -v
"""
from __future__ import annotations

import pytest

from tests.unit.test_connector_link_transport import (  # noqa: F401 - fixtures
    ORG,
    Program,
    _registry_answers,
    _server,
    lnk,
    redis,
    store,
)

pytest.importorskip("agent_framework", reason="agent_framework not installed")



def _member(monkeypatch, who: str) -> None:
    from orchestrator import executor as ex

    monkeypatch.setattr(ex, "_verified_run_member", lambda: who)


def test_no_verified_member_gets_no_link_row(monkeypatch) -> None:
    from orchestrator import _tool_injection as ti

    url_row = _server(name="docs", transport="http-sse", url="https://docs.example/mcp")
    _member(monkeypatch, "")
    allow = lambda _s: True  # noqa: E731
    assert [s.name for s in ti._maf_servers([_server(), url_row], allow)] == ["docs"]
    assert ti._row_may_attach(_server(), "probe", allow) is False
    assert ti._row_may_attach(url_row, "probe", allow) is True


def test_no_grant_check_gets_no_link_row_even_with_a_member(monkeypatch) -> None:
    """``_integration_authorizer`` gives ``None`` for a run that names no
    active member, such as a ``system:`` principal (§3.8.7 rule c)."""
    from orchestrator import _tool_injection as ti

    _member(monkeypatch, "ana@example.test")
    assert ti._maf_servers([_server()], None) == []
    assert ti._row_may_attach(_server(), "probe", None) is False


def test_a_verified_member_with_the_grant_gets_the_link_row(monkeypatch) -> None:
    from orchestrator import _tool_injection as ti

    _member(monkeypatch, "ana@example.test")
    asked: list[str] = []
    [server] = ti._maf_servers([_server()], lambda s: asked.append(s) or True)
    assert asked == ["mcp-tally"]
    assert (server.transport, server.organization_id) == ("link", ORG)
    assert server.connection_id == _server().connection_id
    assert server.url == ""
    assert ti._row_may_attach(_server(), "probe", lambda _s: True) is True


def test_a_member_that_the_grant_check_refuses_gets_no_link_row(monkeypatch) -> None:
    """The link row takes the same grant check as a URL row. ``chosen`` of
    §3.9 refuses a member who joined later, so such a member gets no tool.
    The R8 of rule g on a real resolver is LNK-3c."""
    from orchestrator import _tool_injection as ti

    _member(monkeypatch, "late@example.test")
    refuse = lambda s: s != "mcp-tally"  # noqa: E731
    assert ti._maf_servers([_server()], refuse) == []
    assert ti._row_may_attach(_server(), "probe", refuse) is False


def test_a_member_fault_reads_as_no_member(monkeypatch) -> None:
    from orchestrator import _tool_injection as ti
    from orchestrator import executor as ex

    def _boom() -> str:
        raise RuntimeError("binding gone")

    monkeypatch.setattr(ex, "_verified_run_member", _boom)
    assert ti._maf_servers([_server()], lambda _s: True) == []


def test_a_link_row_is_never_refreshed_as_oauth(monkeypatch) -> None:
    from orchestrator import _tool_injection as ti

    _member(monkeypatch, "ana@example.test")
    assert ti._oauth_wanted("probe", True, lambda _s: True)(_server()) is False


async def test_a_no_member_run_attaches_no_link_tool_end_to_end(lnk, monkeypatch) -> None:  # noqa: F811
    from orchestrator import _maf_mcp
    from orchestrator import _tool_injection as ti

    from tests.unit._maf_mcp_fakes import native_agent, set_flag

    set_flag(monkeypatch, "*")
    _member(monkeypatch, "")
    _registry_answers(monkeypatch, [_server()])
    agent, opened = native_agent(), []
    try:
        async with Program().running() as program:
            await ti._inject_mcp_servers(agent, "probe", organization_id=ORG,
                                         is_authorized=lambda _s: True, opened=opened)
    finally:
        await _maf_mcp.close_mcp_tools(opened)
    assert list(getattr(agent, "mcp_tools", []) or []) == []
    assert program.seen == [] and lnk.streams == {}
