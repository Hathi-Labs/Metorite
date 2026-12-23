"""CSY-1 (task 3400): the per-turn "Connected systems" block.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.2. Acceptance:

1. With a server attached and the flag on, the per-turn context ends with the block.
2. With no server, or the flag off, the context is byte-identical to today.
3. A server that ``is_authorized`` refuses never shows.
4. The same attached set gives the same bytes.
5. The stable persona and the pack catalog do not change (no edit to them).
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
import structlog
from acb_skills import server_brief as sb

pytest.importorskip("agent_framework", reason="agent_framework not installed")

import acb_auth.access  # noqa: F401 (before any patch, tests/_kept_fakes.py)
from orchestrator import _maf_mcp, _tool_injection, executor


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    sb.set_attached(())
    monkeypatch.setattr(executor, "_current_run_org", lambda: "org-a")
    yield
    sb.set_attached(())


def _flag(monkeypatch, on: bool) -> None:
    monkeypatch.setattr(_maf_mcp, "connected_systems_org_allowed", lambda org: on and org == "org-a")


def _parts() -> list[str]:
    return executor._context_preamble_parts({}, {}, "")


def _attach(*names: str) -> None:
    sb.set_attached((n, sb.server_brief(n.title(), n, f"{n} data", ["search"])) for n in names)


def test_with_a_server_and_the_flag_on_the_context_ends_with_the_block(monkeypatch) -> None:
    _flag(monkeypatch, True)
    _attach("shaurrya-app")
    parts = _parts()
    assert parts[-1].startswith(sb.BLOCK_HEADER) and parts[-1].endswith(sb.STANDING_RULE)
    assert "Shaurrya-App (shaurrya-app)" in parts[-1]


def test_with_the_flag_off_the_context_is_byte_identical(monkeypatch) -> None:
    _flag(monkeypatch, False)
    before = _parts()
    _attach("shaurrya-app")
    assert _parts() == before


def test_with_no_server_the_context_is_byte_identical(monkeypatch) -> None:
    _flag(monkeypatch, True)
    none_attached = _parts()
    _flag(monkeypatch, False)
    assert _parts() == none_attached
    assert not any(p.startswith(sb.BLOCK_HEADER) for p in none_attached)


def test_the_same_set_gives_the_same_bytes_in_any_attach_order(monkeypatch) -> None:
    _flag(monkeypatch, True)
    _attach("beta", "alpha")
    first = _parts()
    _attach("alpha", "beta")
    assert _parts() == first
    assert first[-1].index("alpha") < first[-1].index("beta")


def test_the_rule_says_connected_system_and_keys_on_the_data_source() -> None:
    assert "Use the Metorite tools that you hold first for Metorite's own records" in sb.STANDING_RULE
    assert "server" not in sb.STANDING_RULE.lower()


def test_the_real_flag_reader_reads_the_run_org_and_star(monkeypatch) -> None:
    def settings(v: str) -> Any:
        return SimpleNamespace(connected_systems_orgs=v)

    monkeypatch.setattr(_maf_mcp, "get_settings", lambda: settings("org-a, ORG-B"))
    assert _maf_mcp.connected_systems_org_allowed("org-b") and not _maf_mcp.connected_systems_org_allowed("org-c")
    monkeypatch.setattr(_maf_mcp, "get_settings", lambda: settings("*"))
    assert _maf_mcp.connected_systems_org_allowed("org-c") and not _maf_mcp.connected_systems_org_allowed("")
    monkeypatch.setattr(_maf_mcp, "get_settings", lambda: settings(""))
    assert not _maf_mcp.connected_systems_org_allowed("org-a")


def test_only_a_server_that_attached_gets_a_brief() -> None:
    """A server that ``is_authorized`` refuses never reaches ``attach_mcp_tools``, and one that
    fails to connect is not in its answer, so neither shows."""
    rows = [SimpleNamespace(name="ok", label="Ok", description="fine"),
            SimpleNamespace(name="refused", label="No", description="hidden")]
    tool = type("T", (), {})()
    tool.name = "ok"
    tool.__dict__["_ws8c_tool_meta"] = {"search": object()}
    _tool_injection._note_mcp_briefs(rows, ["ok"], [tool])
    text = sb.attached_block()
    assert "Ok (ok)" in text and "_<tool>): search" in text
    assert "refused" not in text and "hidden" not in text


def test_the_next_run_does_not_keep_an_old_brief() -> None:
    _attach("old")
    _tool_injection._note_mcp_briefs([], [], None)
    assert sb.attached_block() == ""


def test_maf_servers_carry_the_label_and_the_description() -> None:
    srv = SimpleNamespace(name="s", transport="http-sse", url="https://x.example/mcp", headers={},
                          label="S App", description="Holds S data")
    (out,) = _tool_injection._maf_servers([srv], None)
    assert out.label == "S App" and out.description == "Holds S data"


# ── CSY-5: a turn that cannot reach a server says why ───────────────────────


def _rows() -> list[Any]:
    return [SimpleNamespace(name="ok", label="Ok App", description="d", transport="http-sse",
                            url="https://ok.example/mcp", agent_scope="all", headers={}),
            SimpleNamespace(name="refused", label="Secret App", description="d", transport="http-sse",
                            url="https://r.example/mcp", agent_scope="all", headers={})]


async def test_a_mail_run_names_the_servers_it_could_use_and_never_a_refused_one(monkeypatch) -> None:
    import gateway.connections.mcp as registry

    calls: list[str] = []

    async def enabled_meta(org: str, **_k: Any) -> list[Any]:
        calls.append(org)
        return _rows()

    monkeypatch.setattr(registry, "enabled_meta", enabled_meta)
    monkeypatch.setattr(_maf_mcp, "is_native_maf_agent", lambda a: True)
    monkeypatch.setattr(_maf_mcp, "maf_mcp_org_allowed", lambda o: True)
    monkeypatch.setattr(_maf_mcp, "connected_systems_org_allowed", lambda o: True)
    monkeypatch.setattr(_tool_injection, "_keep_mcp_server", lambda s, a: True)
    await _tool_injection._note_mail_skipped(
        object(), "orchestrator", "org-a", lambda svc: svc != "mcp-refused")
    text = sb.attached_block()
    assert calls == ["org-a"]
    assert "Ok App (ok): " + sb.REASON_TEXT["mail"] in text
    assert "refused" not in text and "Secret App" not in text
    assert sb.STANDING_RULE not in text


async def test_a_mail_run_reads_nothing_with_the_flag_off(monkeypatch) -> None:
    import gateway.connections.mcp as registry

    async def boom(org: str, **_k: Any) -> list[Any]:
        raise AssertionError("the registry was read with the flag off")

    monkeypatch.setattr(registry, "enabled_meta", boom)
    monkeypatch.setattr(_maf_mcp, "is_native_maf_agent", lambda a: True)
    monkeypatch.setattr(_maf_mcp, "maf_mcp_org_allowed", lambda o: True)
    monkeypatch.setattr(_maf_mcp, "connected_systems_org_allowed", lambda o: False)
    await _tool_injection._note_mail_skipped(object(), "orchestrator", "org-a", None)
    assert sb.attached_block() == ""


def _server(name: str, **kw: Any) -> Any:
    return _maf_mcp.McpServer(name=name, url="https://x.example/mcp", label=name.title(), **kw)


def _tool(name: str, hints: dict | None) -> Any:
    t = type("T", (), {})()
    t.name = name
    t.__dict__["_ws8c_tool_meta"] = {"op": _maf_mcp.ToolMeta(hints=hints, description="")}
    return t


async def test_the_reasons_cover_unreachable_reconnect_no_card_and_asks_each_call(monkeypatch) -> None:
    import acb_skills.egress as egress

    monkeypatch.setattr(_maf_mcp, "connected_systems_org_allowed", lambda o: True)

    async def marked() -> bool:
        return True

    monkeypatch.setattr(egress, "session_is_marked", marked)
    servers = [_server("reads"), _server("writes")]
    tools = [_tool("reads", {"readOnlyHint": True}), _tool("writes", {"destructiveHint": True})]
    out = await _tool_injection._mcp_reasons(
        "org-a", servers, ["reads", "writes"], {"dead": "unreachable", "oauth": "reconnect", "x": "weird"},
        tools, member_present=True)
    # The chat read mail. Since MCP-NC1 a member's run needs no card for a tool that does not
    # change data, so the mark is what makes the read-only tool ask one. A destructive tool asks a
    # card anyway, so the mark adds nothing there.
    assert out == {"dead": "unreachable", "oauth": "reconnect", "reads": "asks_each_call"}
    assert set(out.values()) <= set(sb.REASONS)

    async def clean() -> bool:
        return False

    monkeypatch.setattr(egress, "session_is_marked", clean)
    out = await _tool_injection._mcp_reasons("org-a", servers, ["reads", "writes"], {}, tools, member_present=False)
    assert out == {"writes": "no_card"}  # the read-only tool still runs with no member


async def test_the_reasons_read_nothing_with_the_flag_off(monkeypatch) -> None:
    monkeypatch.setattr(_maf_mcp, "connected_systems_org_allowed", lambda o: False)
    assert await _tool_injection._mcp_reasons("o", [], [], {"a": "unreachable"}, None, True) == {}


def test_a_note_line_follows_the_briefs_and_a_refused_server_is_not_in_the_rows() -> None:
    rows = [SimpleNamespace(name="ok", label="Ok", description="d"),
            SimpleNamespace(name="down", label="Down", description="d")]
    tool = _tool("ok", {"readOnlyHint": True})
    _tool_injection._note_mcp_briefs(rows, ["ok"], [tool], {"down": "unreachable"})
    text = sb.attached_block()
    assert text.index("- Ok (ok)") < text.index("- Down (down): ") < text.index(sb.STANDING_RULE[:20])


async def test_attach_reports_a_refused_server_as_unreachable(monkeypatch) -> None:
    from gateway import outbound_guard

    async def refuse(url: str) -> Any:
        raise outbound_guard.OutboundRefused("x.example", "blocked")

    monkeypatch.setattr(outbound_guard, "mcp_client", refuse)
    failures: dict[str, str] = {}
    agent = SimpleNamespace(mcp_tools=[], middleware=[])
    got = await _maf_mcp.attach_mcp_tools(agent, [_server("down")], [], failures=failures)
    assert got == [] and failures == {"down": "unreachable"}


def test_a_delegated_run_does_not_read_the_parents_briefs(monkeypatch) -> None:
    """A delegated run copies its parent's context and holds no MCP tool (review of PR 2497)."""
    _flag(monkeypatch, True)
    structlog.contextvars.clear_contextvars()
    try:
        structlog.contextvars.bind_contextvars(run_id="parent")
        _attach("shaurrya-app")
        assert sb.attached_block() != ""
        structlog.contextvars.bind_contextvars(run_id="child")
        assert sb.attached_block() == ""
        assert not any(p.startswith(sb.BLOCK_HEADER) for p in _parts())
        structlog.contextvars.bind_contextvars(run_id="parent")
        assert sb.attached_block() != ""
    finally:
        structlog.contextvars.clear_contextvars()


def test_a_run_with_no_bound_id_still_reads_its_briefs() -> None:
    structlog.contextvars.clear_contextvars()
    _attach("s")
    assert sb.attached_block() != ""


# ── SEM-14b (task 4983): the approved model of each attached server ─────────

_BODY = {"v": 1, "code": {"entities": [{"key": "invoices", "label": "Invoices"}]},
         "ai": {}, "admin": {}}


def _models_world(monkeypatch, *, models: dict, flag: bool = True, model_flag: bool = True):
    """The two flags, a fake tenant session and a fake ``read_approved``. Each
    value of *models* is ``untrusted_origin``, or an exception to raise."""
    import contextlib

    import acb_common.db as db_mod
    from gateway.connections import semantic_model

    seen: dict[str, list] = {"orgs": [], "reads": []}

    class _Db:
        @contextlib.asynccontextmanager
        async def begin_nested(self):
            yield

    @contextlib.asynccontextmanager
    async def session(org=None):
        seen["orgs"].append(org)
        yield _Db()

    async def read(db, connection_id):
        seen["reads"].append(connection_id)
        value = models.get(connection_id)
        if isinstance(value, Exception):
            raise value
        if value is None:
            return None
        return SimpleNamespace(body=_BODY, untrusted_origin=value)

    _flag(monkeypatch, flag)
    monkeypatch.setattr(semantic_model, "connection_model_allowed", lambda org: model_flag)
    monkeypatch.setattr(semantic_model, "read_approved", read)
    monkeypatch.setattr(db_mod, "tenant_session", session)
    return seen


def _stored(name: str) -> Any:
    return SimpleNamespace(name=name, label=name.title(), description="d", connection_id=f"id-{name}")


async def test_only_an_attached_server_is_read_and_in_the_session_of_the_run_org(monkeypatch) -> None:
    seen = _models_world(monkeypatch, models={"id-ok": False, "id-refused": False})
    out = await _tool_injection._mcp_models("org-a", [_stored("ok"), _stored("refused")], ["ok"])
    assert out == {"ok": _BODY}
    assert seen == {"orgs": ["org-a"], "reads": ["id-ok"]}


async def test_an_untrusted_origin_or_no_approved_version_gives_no_model(monkeypatch) -> None:
    _models_world(monkeypatch, models={"id-link": True, "id-odd": None, "id-none": None})
    rows = [_stored("link"), _stored("odd"), _stored("none")]
    assert await _tool_injection._mcp_models("org-a", rows, ["link", "odd", "none"]) == {}


@pytest.mark.parametrize("flags", [(False, True), (True, False)])
async def test_with_either_flag_off_nothing_is_read(monkeypatch, flags) -> None:
    seen = _models_world(monkeypatch, models={"id-ok": False}, flag=flags[0], model_flag=flags[1])
    assert await _tool_injection._mcp_models("org-a", [_stored("ok")], ["ok"]) == {}
    assert seen == {"orgs": [], "reads": []}


async def test_a_failed_read_gives_no_model_and_does_not_raise(monkeypatch) -> None:
    _models_world(monkeypatch, models={"id-ok": RuntimeError("secret words")})
    assert await _tool_injection._mcp_models("org-a", [_stored("ok")], ["ok"]) == {}


async def test_a_failed_read_does_not_end_the_reads_after_it(monkeypatch) -> None:
    seen = _models_world(
        monkeypatch, models={"id-one": False, "id-bad": RuntimeError("x"), "id-two": False}
    )
    rows = [_stored("one"), _stored("bad"), _stored("two")]
    out = await _tool_injection._mcp_models("org-a", rows, ["one", "bad", "two"])
    assert out == {"one": _BODY, "two": _BODY}
    assert seen["reads"] == ["id-one", "id-bad", "id-two"]


async def test_a_slow_read_gives_no_model(monkeypatch) -> None:
    import asyncio

    from gateway.connections import semantic_model

    _models_world(monkeypatch, models={})

    async def slow(db, connection_id):
        await asyncio.sleep(5)

    monkeypatch.setattr(semantic_model, "read_approved", slow)
    monkeypatch.setattr(_tool_injection, "_MCP_MODELS_S", 0.05)
    assert await _tool_injection._mcp_models("org-a", [_stored("ok")], ["ok"]) == {}


async def test_the_attach_step_puts_the_model_into_the_brief_of_its_server(monkeypatch) -> None:
    """The wire: ``_inject_mcp_servers`` reads the model of what attached and
    gives it to the brief."""
    import gateway.connections.mcp as registry

    _models_world(monkeypatch, models={"id-ok": False})
    rows = [_stored("ok"), _stored("down")]

    async def stored(org, **kw):
        return rows

    async def attach(agent, servers, opened, **kw):
        return ["ok"]

    async def nothing(*a, **kw):
        return {}

    async def none_parked(*a, **kw):
        return []

    monkeypatch.setattr(registry, "servers_for_org", stored)
    monkeypatch.setattr(_maf_mcp, "attach_mcp_tools", attach)
    monkeypatch.setattr(_maf_mcp, "is_native_maf_agent", lambda a: True)
    monkeypatch.setattr(_maf_mcp, "maf_mcp_org_allowed", lambda org: True)
    monkeypatch.setattr(_tool_injection, "_keep_mcp_server", lambda s, a: True)
    monkeypatch.setattr(_tool_injection, "_maf_servers", lambda s, a: list(s))
    monkeypatch.setattr(_tool_injection, "_mcp_reasons", nothing)
    monkeypatch.setattr(_tool_injection, "_reconnect_rows", none_parked)
    monkeypatch.setattr(_tool_injection, "_count_left_out", nothing)

    await _tool_injection._inject_mcp_servers(
        SimpleNamespace(mcp_tools=[], tools=[]), "apis-config", organization_id="org-a")
    text = sb.attached_block()
    assert f"{sb.NOTES_HEADER} Records: Invoices." in text
    assert "down" not in text
