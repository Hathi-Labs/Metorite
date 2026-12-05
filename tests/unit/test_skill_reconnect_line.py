"""WS-STU I10c-1 (task 3302): the line that names a skill that a broken
connection of the member kept out of the turn. Hermetic (R7).

Spec: ``project-docs/specs/ai_studio_rows/I10c.md``. Code:
``orchestrator/_tool_injection._connection_gated`` and
``_note_skill_reconnect``, ``skill_reconnect_line``, and
``orchestrator/executor._skill_reconnect_block``. The R8 case of the reader
is in ``tests/unit/test_skill_packs_r8.py``.

**The mutations (R7).**

* M1. ``_connection_gated``: append the pair for each refused need, not
  only a ``member`` need. ``test_an_org_need_gives_no_line`` goes red.
* M2. ``_note_skill_reconnect``: add an entry for each refused pair, with no
  read. ``test_a_need_with_no_row_gives_no_line`` goes red.
* M3. ``executor._skill_reconnect_block``: drop the agent test.
  ``test_the_block_reads_the_run_binding_only_for_the_orchestrator`` goes red.
* M4. ``_note_skill_reconnect``: move the label loop out of the ``try``.
  ``test_a_fault_of_the_label_drops_no_other_skill`` goes red.
* M5. ``executor.run_agent_stream``: drop the ``with skill_reconnect_scope()``
  wrapper, or drop the ``_derive_ctx(**skill_reconnect_binding(...))`` line.
  ``test_the_stream_path_binds_the_holder_and_derives_the_key`` goes red.
  Run on 2026-12-05: M4 and both cases of M5 red as expected.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from orchestrator import _tool_injection as ti

ORG = "11111111-1111-1111-1111-111111111111"
ANA = "ana@i10c.test"
CRM = "mcp:crm-i10c"


class _Db:
    """A session with a SAVEPOINT that does nothing."""

    def begin_nested(self) -> Any:
        return _Nested()


class _Nested:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *_a: Any) -> bool:
        return False


def _pair(name: str, whose: str) -> tuple[Any, Any]:
    skill = SimpleNamespace(id=f"id-{name}", name=name)
    version = SimpleNamespace(version=1, body={"connections": [{"name": CRM, "as": whose}]})
    return skill, version


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """The gate on for :data:`ORG`, no connected row, and a spy on the reader
    of the broken rows. ``world.rows`` is what the reader finds."""
    from acb_common import get_settings
    from gateway.connections import store as connections
    from gateway.package_host import resolve

    world = SimpleNamespace(rows=frozenset(), calls=[], met_calls=0)
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", ORG)

    async def met(_db: Any, *, viewer: str) -> Any:
        world.met_calls += 1
        return resolve.Met()

    async def own_broken(_db: Any, org: str, member: str, providers: Any) -> frozenset[str]:
        world.calls.append((org, member, sorted(providers)))
        return world.rows

    monkeypatch.setattr(resolve, "met_connections", met)
    monkeypatch.setattr(connections, "own_broken_providers", own_broken)
    return world


def _gated(pairs: list[tuple[Any, Any]], *, member: str = ANA) -> tuple[list[Any], list[Any]]:
    async def go() -> tuple[list[Any], list[Any]]:
        with ti.skill_reconnect_scope() as holder:
            kept = await ti._connection_gated(_Db(), ORG, member, pairs)
            return kept, list(holder)
    return asyncio.run(go())


def test_a_broken_own_row_gives_the_line_and_loads_no_skill(gate) -> None:
    """Acceptance 1 and 2: the member's own row of the provider is broken. The
    skill does not load, and the line names it and "Reconnect <label>"."""
    gate.rows = frozenset({CRM})
    kept, holder = _gated([_pair("Lead desk", "member")])
    assert kept == []
    assert holder == [("Lead desk", "crm-i10c")]
    assert gate.calls == [(ORG, ANA, [CRM])]
    line = ti.skill_reconnect_line(tuple(holder))
    assert '"Lead desk"' in line and "Reconnect crm-i10c" in line
    assert "\n" not in line


def test_an_org_need_gives_no_line(gate) -> None:
    """Acceptance 3: an ``org`` need gives no line, and no read of a row."""
    gate.rows = frozenset({CRM})
    kept, holder = _gated([_pair("Org ledger", "org")])
    assert kept == [] and holder == [] and gate.calls == []


def test_a_need_with_no_row_gives_no_line(gate) -> None:
    """Acceptance 3: the member holds no row of the provider."""
    kept, holder = _gated([_pair("Lead desk", "member")])
    assert kept == [] and holder == []
    assert gate.calls == [(ORG, ANA, [CRM])]


def test_a_row_of_another_member_gives_no_line(gate, monkeypatch) -> None:
    """Acceptance 3: the reader asks for the member of the turn only, so the
    broken row of another member gives no line. The R8 case proves the SQL."""
    async def own_broken(_db: Any, org: str, member: str, providers: Any) -> frozenset[str]:
        gate.calls.append((org, member, sorted(providers)))
        return frozenset({CRM}) if member == "ben@i10c.test" else frozenset()

    from gateway.connections import store as connections

    monkeypatch.setattr(connections, "own_broken_providers", own_broken)
    kept, holder = _gated([_pair("Lead desk", "member")])
    assert kept == [] and holder == []
    assert gate.calls == [(ORG, ANA, [CRM])]


def test_the_flag_off_sends_no_statement_and_adds_no_line(gate, monkeypatch) -> None:
    """Acceptance 4: with the flag off for the org, no read and no line."""
    from acb_common import get_settings

    gate.rows = frozenset({CRM})
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    pairs = [_pair("Lead desk", "member")]
    kept, holder = _gated(pairs)
    assert kept == pairs and holder == []
    assert gate.calls == [] and gate.met_calls == 0


def test_no_holder_sends_no_statement(gate) -> None:
    """Outside :func:`skill_reconnect_scope`, the gate sends no read for a line."""
    gate.rows = frozenset({CRM})
    kept = asyncio.run(ti._connection_gated(_Db(), ORG, ANA, [_pair("Lead desk", "member")]))
    assert kept == [] and gate.calls == []


def test_a_fault_of_the_read_gives_no_line(gate, monkeypatch) -> None:
    """A fault of the reader gives no entry, and the gate still drops the skill."""
    from gateway.connections import store as connections

    async def boom(*_a: Any, **_k: Any) -> frozenset[str]:
        raise RuntimeError("secret value")

    monkeypatch.setattr(connections, "own_broken_providers", boom)
    kept, holder = _gated([_pair("Lead desk", "member")])
    assert kept == [] and holder == []


def test_the_binding_is_empty_with_no_entry() -> None:
    """A turn with no broken connection keeps its binding."""
    assert ti.skill_reconnect_binding([]) == {}
    assert ti.skill_reconnect_binding([("A", "b")]) == {ti.SKILL_RECONNECT_KEY: (("A", "b"),)}
    assert ti.skill_reconnect_line(None) == ""
    assert ti.skill_reconnect_line(()) == ""


def test_the_line_cleans_the_skill_name() -> None:
    line = ti.skill_reconnect_line((('Bad "name"\nnext line', "CRM"),))
    assert "\n" not in line and '"Bad \'name\' next line"' in line


def test_the_block_reads_the_run_binding_only_for_the_orchestrator() -> None:
    """Acceptance 2: the line comes from the run binding, also when no pack
    loaded. Another agent gets no line, and a delegated run drops the key."""
    pytest.importorskip("agent_framework", reason="MAF not installed")
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from orchestrator import executor as ex

    with artifact_context_scope():
        bind_artifact_context(**ti.skill_reconnect_binding([("Lead desk", "crm-i10c")]))
        line = ex._skill_reconnect_block(ex._PACK_AGENT)
        assert "Reconnect crm-i10c" in line and '"Lead desk"' in line
        assert ex._skill_reconnect_block("someone-else") == ""
    with artifact_context_scope():
        bind_artifact_context()
        assert ex._skill_reconnect_block(ex._PACK_AGENT) == ""
    assert ex._without_pack_keys()[ti.SKILL_RECONNECT_KEY] is None


def test_a_fault_of_the_label_drops_no_other_skill(gate, monkeypatch) -> None:
    """Review P2-1: a fault of the label rule gives no line, and the gate
    keeps each skill whose connections are met. It never reaches the handler
    of the turn, which would drop every skill."""
    from gateway.connections import labels

    def boom(_name: str) -> str:
        raise RuntimeError("label")

    monkeypatch.setattr(labels, "provider_label", boom)
    gate.rows = frozenset({CRM})
    plain = (SimpleNamespace(id="id-plain", name="Quote desk"),
             SimpleNamespace(version=1, body={"rules": "x"}))
    kept, holder = _gated([_pair("Lead desk", "member"), plain])
    assert kept == [plain] and holder == []


@pytest.mark.parametrize("name", ["mcp:crm-i10c", "zoho", "github", "nope", "mcp:", ""])
def test_the_label_rule_lives_in_one_place(name: str) -> None:
    """Review P3: the two route helpers and the line read one rule
    (``connections/labels.provider_label``), with the same bytes as before."""
    from acb_common.connector_list import connector
    from gateway.connections.labels import provider_label
    from gateway.routes.studio import connections as connections_routes
    from gateway.routes.studio import invoke

    if name.startswith("mcp:"):
        before = name[len("mcp:"):]
    else:
        row = connector(name)
        before = str(row["label"]) if row else name
    assert provider_label(name) == before
    assert connections_routes._label(name) == before
    assert invoke._provider_label(name) == before


def test_the_preamble_holds_the_line_after_a_refused_member_need(gate) -> None:
    """Review P2-2, the call level: the holder of the stream path, the gate,
    the binding and ``_context_preamble_parts`` give one line in the context
    of the turn, with no pack apply."""
    pytest.importorskip("agent_framework", reason="MAF not installed")
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from orchestrator import executor as ex

    gate.rows = frozenset({CRM})
    _kept, holder = _gated([_pair("Lead desk", "member")])
    with artifact_context_scope():
        bind_artifact_context()
        from acb_skills.write_artifact import derive_artifact_context

        derive_artifact_context(**ti.skill_reconnect_binding(holder))
        parts = ex._context_preamble_parts({}, {}, ex._PACK_AGENT)
    lines = [p for p in parts if "Reconnect crm-i10c" in p]
    assert len(lines) == 1 and '"Lead desk"' in lines[0]


def test_the_stream_path_binds_the_holder_and_derives_the_key() -> None:
    """Review P2-2, the static fence: in ``run_agent_stream`` the pack apply
    runs inside ``with skill_reconnect_scope() as <holder>``, and later the
    stream derives ``skill_reconnect_binding(<holder>)`` into the run binding.
    Mutations: drop the wrapper, or drop the derive line. Each goes red."""
    import ast
    from pathlib import Path

    import orchestrator.executor as ex

    tree = ast.parse(Path(ex.__file__).read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "run_agent_stream")

    def _called(node: ast.AST, name: str) -> bool:
        return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == name)

    holders = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.With):
            continue
        for item in node.items:
            if _called(item.context_expr, "skill_reconnect_scope") and isinstance(
                    item.optional_vars, ast.Name):
                applies = [c for b in node.body for c in ast.walk(b)
                           if _called(c, "_apply_pack_turn")]
                if applies:
                    holders.append((item.optional_vars.id, node.lineno))
    assert len(holders) == 1, "the pack apply must run inside skill_reconnect_scope()"
    holder, at = holders[0]
    derives = [n for n in ast.walk(fn) if _called(n, "_derive_ctx") and any(
        kw.arg is None and _called(kw.value, "skill_reconnect_binding")
        and [getattr(a, "id", None) for a in kw.value.args] == [holder]
        for kw in n.keywords)]
    assert len(derives) == 1, "the stream must derive skill_reconnect_binding(holder)"
    assert derives[0].lineno > at
