"""``save_memory`` tells the truth when Mem0 is off (WS-63 PZ-1).

Spec: ``project-docs/specs/personalization.md`` §2.1. ``MemoryClient.add``
returns in silence when Mem0 is off, so the tool used to answer "Memory
saved." and keep nothing. This file is the fence of the honest answer:

- when the settings switch is False, the tool never says "Memory saved.",
  and it calls nothing in ``acb_memory``;
- when the switch is True and the writer is a stub, it saves and says so.

The switch is a stub in this process only. No test here sets an env var.
"""
from __future__ import annotations

import asyncio
import types
from typing import Any

import acb_memory
import pytest
from acb_skills import memory_tools


class _Settings:
    def __init__(self, enabled: bool) -> None:
        self.mem0_enabled = enabled


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    seen: list[tuple[str, Any]] = []

    async def _add(user_id: str, messages: Any, agent_id: str = "") -> None:
        seen.append((user_id, agent_id))

    monkeypatch.setattr(acb_memory, "add_memories_background", _add)
    return seen


def _mem0(monkeypatch: pytest.MonkeyPatch, enabled: bool) -> None:
    import acb_common

    monkeypatch.setattr(acb_common, "get_settings", lambda: _Settings(enabled))


def _save(fact: str, user: str = "ana@alpha.example") -> str:
    async def _run() -> str:
        token = memory_tools._memory_user_id.set(user)
        try:
            return await memory_tools.save_memory(fact)
        finally:
            memory_tools._memory_user_id.reset(token)

    return asyncio.run(_run())


def test_mem0_off_never_says_saved_and_calls_nothing(
    monkeypatch: pytest.MonkeyPatch, calls: list[tuple[str, Any]],
) -> None:
    _mem0(monkeypatch, False)
    answer = _save("I travel every Friday")
    assert answer == memory_tools.MEMORY_OFF
    assert "saved." not in answer.lower()
    assert "memory is off" in answer
    assert calls == []


def test_mem0_off_answers_off_even_with_no_user(
    monkeypatch: pytest.MonkeyPatch, calls: list[tuple[str, Any]],
) -> None:
    _mem0(monkeypatch, False)
    assert _save("x", user="") == memory_tools.MEMORY_OFF
    assert calls == []


def test_settings_without_the_switch_count_as_off(
    monkeypatch: pytest.MonkeyPatch, calls: list[tuple[str, Any]],
) -> None:
    import acb_common

    monkeypatch.setattr(acb_common, "get_settings", lambda: types.SimpleNamespace())
    assert _save("I travel every Friday") == memory_tools.MEMORY_OFF
    assert calls == []


def test_mem0_on_saves_through_the_writer(
    monkeypatch: pytest.MonkeyPatch, calls: list[tuple[str, Any]],
) -> None:
    _mem0(monkeypatch, True)
    assert _save("I travel every Friday") == "Memory saved."
    assert calls == [("ana@alpha.example", "memory_tool")]


def test_the_tool_reads_the_same_switch_as_the_client() -> None:
    """``MemoryClient._get_client`` returns None when the switch is False.
    The tool must read that same switch, or the two can disagree again."""
    import inspect

    from acb_memory.mem0_client import MemoryClient

    assert '"mem0_enabled"' in inspect.getsource(MemoryClient._get_client)
    assert '"mem0_enabled"' in inspect.getsource(memory_tools._mem0_on)


# ── The scoped writers (PZ-1 review, P2) ────────────────────────────────────


@pytest.fixture
def scoped(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    async def _add(scope: str, messages: Any, agent_id: str = "") -> None:
        seen.append(scope)

    monkeypatch.setattr(acb_memory, "add_scoped_memories", _add)
    monkeypatch.setattr(memory_tools, "_get_memory_agent_name", lambda: "orchestrator")
    monkeypatch.setattr(memory_tools, "_may", lambda _cap: True)
    return seen


@pytest.mark.parametrize("tool", ["save_agent_memory", "save_org_memory"])
def test_a_scoped_writer_with_mem0_off_never_says_saved(
    monkeypatch: pytest.MonkeyPatch, scoped: list[str], tool: str,
) -> None:
    _mem0(monkeypatch, False)
    answer = asyncio.run(getattr(memory_tools, tool)("Our fiscal year runs April-March"))
    assert answer == memory_tools.MEMORY_OFF
    assert scoped == []


@pytest.mark.parametrize("tool, said", [
    ("save_agent_memory", "Agent memory saved."),
    ("save_org_memory", "Organisation memory saved."),
])
def test_a_scoped_writer_with_mem0_on_saves(
    monkeypatch: pytest.MonkeyPatch, scoped: list[str], tool: str, said: str,
) -> None:
    _mem0(monkeypatch, True)
    # Task 6172: the whole organization may read the chat of this run.
    monkeypatch.setattr(memory_tools, "_open_chat", lambda: True)
    from acb_common.db import bind_tenant, release_tenant

    async def _run() -> str:
        # KG-9: the org key holds the bound tenant, so the run binds one.
        token = bind_tenant("org-dark-1")
        try:
            return await getattr(memory_tools, tool)("x")
        finally:
            release_tenant(token)

    assert asyncio.run(_run()) == said
    assert len(scoped) == 1
    if tool == "save_org_memory":
        assert scoped == ["org:org-dark-1"]


def test_save_org_memory_with_no_tenant_saves_nothing(
    monkeypatch: pytest.MonkeyPatch, scoped: list[str],
) -> None:
    """KG-9: no bound tenant, no org key, and the tool does not say saved."""
    _mem0(monkeypatch, True)
    # Task 6172: the whole organization may read the chat of this run.
    monkeypatch.setattr(memory_tools, "_open_chat", lambda: True)
    from acb_common.db import clear_tenant, release_tenant

    async def _run() -> str:
        token = clear_tenant()
        try:
            return await memory_tools.save_org_memory("x")
        finally:
            release_tenant(token)

    answer = asyncio.run(_run())
    assert "needs a bound organization" in answer
    assert scoped == []
