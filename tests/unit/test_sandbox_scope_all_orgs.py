"""SBX-F24 — the ``tools`` target in the scope parser (``agent_sandbox.md`` §0c, D227).

What breaks this fence:

- ``tools`` is absent from ``MAF_CODING_TARGETS``, so ``tools:*`` or
  ``tools:<org>`` parses to an error. The parser then fails closed and turns
  OFF every target of the box: ``code_task``, ``app_builder``, ``projects``
  and ``compute`` (§0c item 4). SBX-4a adds the target first, so that an
  early ``tools:`` entry costs nothing.
- An unknown target stops failing closed.

SBX-6a (§12.7 decisions 1 to 3) adds the one gate ``tools_enabled``:

- An org in ``user_tool_disabled_orgs`` runs. Or a ``*`` in that list stops
  disabling each org. Fence: :func:`test_a_disabled_org_is_off`.
- ``tools:*`` reads as on while self-serve signup is on, so a stranger who
  signs up gets the tools target. Fence:
  :func:`test_a_wildcard_is_off_while_signup_is_on`.
- A module puts ``TOOLS_TARGET`` in a scope call of its own, and so skips the
  deny list. This is the caller half of SBX-F24. Fence:
  :func:`test_every_tools_caller_uses_the_one_gate`.
"""
from __future__ import annotations

from typing import Any

import pytest
from orchestrator import sandbox_broker as sb

ORG = "aaaaaaaa-0000-0000-0000-00000000004a"
OTHER = "bbbbbbbb-0000-0000-0000-00000000004a"
TARGETS = ("code_task", "app_builder", "projects", "compute", "tools")


@pytest.fixture
def scope(monkeypatch: pytest.MonkeyPatch) -> Any:
    from acb_common import get_settings

    settings = get_settings()

    def set_scope(raw: str) -> None:
        monkeypatch.setattr(settings, "maf_coding_scope", raw)

    return set_scope


def test_tools_is_a_scope_target() -> None:
    assert sb.TOOLS_TARGET == "tools"
    assert sb.TOOLS_TARGET in sb.MAF_CODING_TARGETS
    assert sb.parse_maf_coding_scope("tools:*") == frozenset({("tools", "*")})
    assert sb.parse_maf_coding_scope(f"tools:{ORG}") == frozenset({("tools", ORG)})


def test_a_tools_entry_keeps_every_other_target_on(scope: Any) -> None:
    scope(f"code_task:{ORG},app_builder:{ORG},projects:{ORG},compute:{ORG},tools:{ORG}")
    for target in TARGETS:
        assert sb.maf_coding_scope_allows(target, ORG), target
        assert not sb.maf_coding_scope_allows(target, OTHER), target
    scope("code_task:*,tools:*")
    assert sb.maf_coding_scope_allows("code_task", ORG)
    assert sb.maf_coding_scope_allows("tools", ORG)
    assert not sb.maf_coding_scope_allows("projects", ORG)


def test_an_unknown_target_still_fails_closed(scope: Any) -> None:
    with pytest.raises(ValueError, match="unknown target"):
        sb.parse_maf_coding_scope("toolz:*")
    scope(f"code_task:{ORG},toolz:{ORG}")
    for target in TARGETS:
        assert not sb.maf_coding_scope_allows(target, ORG), target


# ── SBX-6a: the one gate tools_enabled (§12.7 decisions 1 to 3) ────────────


@pytest.fixture
def tools_settings(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Set the scope, the deny list and the signup switch together."""
    from acb_common import get_settings

    settings = get_settings()

    def apply(scope: str, disabled: str = "", signup: str = "") -> None:
        monkeypatch.setattr(settings, "maf_coding_scope", scope)
        monkeypatch.setattr(settings, "user_tool_disabled_orgs", disabled)
        monkeypatch.setattr(settings, "self_serve_signup_enabled", signup)

    return apply


def test_a_disabled_org_is_off(tools_settings: Any) -> None:
    """Done-when 1. Mutation: drop the deny list from ``tools_enabled`` ->
    red. Mutation: drop the ``*`` rule -> red."""
    from acb_common.settings import Settings

    assert Settings.model_fields["user_tool_disabled_orgs"].default == ""
    tools_settings("tools:*")
    assert sb.tools_enabled(ORG) and sb.tools_enabled(OTHER)
    tools_settings("tools:*", disabled=ORG)
    assert not sb.tools_enabled(ORG)
    assert sb.tools_enabled(OTHER)
    tools_settings("tools:*", disabled=f" {OTHER.upper()} , x")
    assert not sb.tools_enabled(OTHER), "the deny list compares in lower case"
    assert not sb.tools_enabled(OTHER.upper())
    tools_settings(f"tools:{ORG}", disabled="*")
    assert not sb.tools_enabled(ORG), "a * in the deny list disables a listed org"
    # The deny list opens nothing, and a fault reads as off.
    tools_settings(f"code_task:{ORG}")
    assert not sb.tools_enabled(ORG)
    tools_settings(f"tools:{ORG},toolz:{ORG}")
    assert not sb.tools_enabled(ORG)
    tools_settings("tools:*")
    assert not sb.tools_enabled(None) and not sb.tools_enabled("") and not sb.tools_enabled("*")


def test_a_wildcard_is_off_while_signup_is_on(tools_settings: Any) -> None:
    """Done-when 2. Mutation: drop the signup clause -> red."""
    tools_settings("tools:*", signup="true")
    assert not sb.tools_enabled(ORG)
    tools_settings(f"tools:*,tools:{ORG}", signup="True")
    assert sb.tools_enabled(ORG), "an explicit tools:<org> stays on"
    assert not sb.tools_enabled(OTHER)
    tools_settings(f"tools:{ORG.upper()}", signup="true")
    assert sb.tools_enabled(ORG), "the scope side compares in lower case too"
    tools_settings(f"tools:{ORG}", disabled=ORG, signup="true")
    assert not sb.tools_enabled(ORG), "the deny list wins over an explicit entry"
    tools_settings("tools:*", signup="false")
    assert sb.tools_enabled(ORG)


_SCOPE_CALLS = frozenset({"maf_coding_scope_allows", "parse_maf_coding_scope"})


def _names_tools(node: Any) -> bool:
    import ast

    return any(
        (isinstance(n, ast.Name) and n.id == "TOOLS_TARGET")
        or (isinstance(n, ast.Attribute) and n.attr == "TOOLS_TARGET")
        or (isinstance(n, ast.Constant) and n.value == "tools")
        for n in ast.walk(node)
    )


def _call_name(call: Any) -> str:
    import ast

    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def test_every_tools_caller_uses_the_one_gate() -> None:
    """Done-when 5, the caller half of SBX-F24. No scope call names the
    ``tools`` target outside ``sandbox_broker.tools_enabled``. A function
    that parses the scope and names ``TOOLS_TARGET`` counts as one too. The
    three sites call ``tools_enabled``. Mutation: put
    ``maf_coding_scope_allows(sb.TOOLS_TARGET, org)`` back in any site -> red."""
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    found: list[str] = []
    for base in ("apps", "packages", "scripts"):
        for path in sorted((root / base).rglob("*.py")):
            if "node_modules" in path.parts or "tests" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            if not any(name in text for name in _SCOPE_CALLS):
                continue
            tree = ast.parse(text, filename=str(path))
            for fn in ast.walk(tree):
                if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                for call in ast.walk(fn):
                    if not isinstance(call, ast.Call) or _call_name(call) not in _SCOPE_CALLS:
                        continue
                    hit = (
                        _names_tools(fn) if _call_name(call) == "parse_maf_coding_scope"
                        else any(_names_tools(arg) for arg in call.args[:1])
                    )
                    if hit and not (path.name == "sandbox_broker.py" and fn.name == "tools_enabled"):
                        found.append(f"{path.relative_to(root)}:{call.lineno} {fn.name}")
    assert not found, f"a scope call of the tools target outside tools_enabled: {found}"

    # BH-3b split ``acquire_tool``: the gate now lives in
    # ``acquire_tool_bound``, which the in-process path and the broker unit
    # both run. The broker unit checks again on each exec and grant
    # (``sandbox_broker_server._check_tools_org``).
    sites = [
        ("apps/services/orchestrator/orchestrator/sandbox_broker.py", "acquire_tool_bound"),
        ("apps/services/orchestrator/orchestrator/sandbox_broker_server.py", "_check_tools_org"),
        ("packages/acb_skills/acb_skills/user_tool_build.py", "build_tool_open"),
        ("apps/services/orchestrator/orchestrator/_tool_injection.py", "_build_gate_open"),
    ]
    broker = ast.parse(
        (root / "apps/services/orchestrator/orchestrator/sandbox_broker.py").read_text(encoding="utf-8")
    )
    entry = [n for n in ast.walk(broker)
             if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == "acquire_tool"]
    assert len(entry) == 1
    entry_calls = {_call_name(c) for c in ast.walk(entry[0]) if isinstance(c, ast.Call)}
    assert "acquire_tool_bound" in entry_calls, "acquire_tool must reach the gate through acquire_tool_bound"
    for rel, name in sites:
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        fns = [n for n in ast.walk(tree)
               if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == name]
        assert len(fns) == 1, (rel, name)
        calls = {_call_name(c) for c in ast.walk(fns[0]) if isinstance(c, ast.Call)}
        assert "tools_enabled" in calls, f"{rel}::{name} does not call tools_enabled"


def test_a_fault_in_the_gate_reads_as_off(tools_settings: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 1, the fault half. A settings read that raises must close the
    gate. Mutation: turn the final ``except`` of ``tools_enabled`` into
    ``return True`` -> red."""
    tools_settings("tools:*")
    assert sb.tools_enabled(ORG)

    def boom() -> Any:
        raise RuntimeError("settings read failed")

    monkeypatch.setattr(sb, "get_settings", boom)
    assert sb.tools_enabled(ORG) is False
