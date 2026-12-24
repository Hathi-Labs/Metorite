"""Task 2956: the orchestrator's registry caches are keyed by the bound tenant.

``_load_dynamic_agents`` lists the ``dynamic_agents`` rows of the bound tenant.
``_build_registry_block`` and ``_build_injected_tools_addendum`` cache text
that holds those names. A cache with no tenant in its key would put the
agents of org A into the prompt of org B, and hide them from org A.
"""
from __future__ import annotations

import pytest

ti = pytest.importorskip("orchestrator._tool_injection")
agent_routes = pytest.importorskip("gateway.routes.agent")

from acb_common.db import bind_tenant, current_tenant, release_tenant  # noqa: E402

_ROWS = {
    "org-a": [{"name": "alpha-secret-agent", "description": "Only org A has it."}],
    "org-b": [{"name": "bravo-own-agent", "description": "Only org B has it."}],
}


@pytest.fixture
def per_org_registry(monkeypatch):
    rows = {k: list(v) for k, v in _ROWS.items()}
    monkeypatch.setattr(
        agent_routes, "_load_dynamic_agents",
        lambda: list(rows.get(current_tenant() or "", [])))
    ti._build_registry_block.cache_clear()
    ti._build_injected_tools_addendum.cache_clear()
    yield rows
    ti._build_registry_block.cache_clear()
    ti._build_injected_tools_addendum.cache_clear()


def _as(org: str | None, fn):
    token = bind_tenant(org) if org else None
    try:
        return fn()
    finally:
        release_tenant(token)


def test_org_b_never_reads_the_block_that_org_a_warmed(per_org_registry) -> None:
    block_a = _as("org-a", ti._build_registry_block)
    block_b = _as("org-b", ti._build_registry_block)
    assert "alpha-secret-agent" in block_a and "bravo-own-agent" not in block_a
    assert "bravo-own-agent" in block_b and "alpha-secret-agent" not in block_b
    # The cache of org A still answers org A.
    assert _as("org-a", ti._build_registry_block) == block_a


def test_org_b_never_reads_the_addendum_that_org_a_warmed(per_org_registry) -> None:
    scope = frozenset({"call_agent"})
    text_a = _as("org-a", lambda: ti._build_injected_tools_addendum(effective_scope=scope))
    text_b = _as("org-b", lambda: ti._build_injected_tools_addendum(effective_scope=scope))
    assert "alpha-secret-agent" in text_a
    assert "alpha-secret-agent" not in text_b
    assert "bravo-own-agent" in text_b


def test_a_registry_write_reaches_the_next_block_of_that_org(per_org_registry) -> None:
    rows = per_org_registry
    assert "gamma-new-agent" not in _as("org-a", ti._build_registry_block)
    rows["org-a"].append({"name": "gamma-new-agent", "description": "New."})
    agent_routes._bump_registry_generation()
    assert "gamma-new-agent" in _as("org-a", ti._build_registry_block)
