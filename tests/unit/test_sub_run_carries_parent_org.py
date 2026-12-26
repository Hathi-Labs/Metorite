"""A delegated sub-run acts in its parent's organization (task 4542).

The batch path of a delegation called ``run_agent`` with no organization, so
the specialist run had no tenant of its own (``executor.run_missing_org``).
The fence reads each call in the delegation modules.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

DELEGATORS = (
    "packages/acb_skills/acb_skills/agent_tools.py",
    "apps/services/orchestrator/orchestrator/agents.py",
)


def _calls(path: str) -> list[ast.Call]:
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8-sig"))
    return [n for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            and n.func.id == "run_agent"]


@pytest.mark.parametrize("path", DELEGATORS)
def test_every_delegation_passes_the_parent_org(path: str) -> None:
    calls = _calls(path)
    assert calls, "non-vacuity: the module delegates through run_agent"
    for call in calls:
        passed = {k.arg: ast.unparse(k.value) for k in call.keywords}
        assert passed.get("organization_id") == "_resolve_sub_agent_org()", (
            f"{path}:{call.lineno}: run_agent with no organization of the parent")


def test_the_parent_org_is_the_org_of_the_running_run(monkeypatch) -> None:
    from orchestrator import executor

    monkeypatch.setitem(executor._RUN_ORG, "parent-thread", "org-of-parent")
    token = executor._stream_relay_thread_id.set("parent-thread")
    try:
        assert executor._resolve_sub_agent_org() == "org-of-parent"
    finally:
        executor._stream_relay_thread_id.reset(token)
