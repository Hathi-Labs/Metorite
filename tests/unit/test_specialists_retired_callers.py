"""RSA-3 (task 4551): the callers of a specialist outside the chat path.

Spec: ``project-docs/specs/one_assistant_context.md`` §10.4 and §10.7. Each row of
§10.4 that a slice builds gets its cases here. Each case names, in its docstring, the
mutation that turns it red (R7). Hermetic: no gateway, no database, no model.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import tool_packs as tp
from fastapi import BackgroundTasks, HTTPException
from gateway.routes import agent as ga

ORG = "0a0a0a0a-0000-4000-8000-0000000000d4"
OTHER = "0b0b0b0b-0000-4000-8000-0000000000d5"


# ── Row H: /agent/run and /agent/run/async ──────────────────────────────────


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    """The runs that start, and the guards that write a row before a run."""
    from orchestrator import executor as ex

    seen: list[tuple[str, Any]] = []

    async def run(agent: str, payload: Any, **kw: Any) -> dict[str, Any]:
        seen.append(("run", agent))
        return {"result": "ok"}

    async def guard(user: Any, thread_id: Any, agent: str) -> None:
        seen.append(("guard", agent))

    async def allow(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(ex, "run_agent", run)
    monkeypatch.setattr(ga, "_guard_run_thread", guard)
    monkeypatch.setattr(ga, "assert_can_run_agent_in_session", allow)
    monkeypatch.setattr(ga, "_drop_identity_claims", lambda *_a, **_k: None)
    monkeypatch.setattr(ga, "_session_member", lambda user: user.email)
    return seen


async def _call(route: str, agent: str, org: str | None, **payload: Any) -> Any:
    user = SimpleNamespace(email="jane@acme.test", organization_id=org)
    req = ga.AgentRunRequest(agent=agent, payload=payload)
    if route == "run":
        return await ga.run_agent_sync(req, user=user)  # type: ignore[arg-type]
    tasks = BackgroundTasks()
    out = await ga.run_agent_async(req, tasks, user=user)  # type: ignore[arg-type]
    await tasks()
    return out


@pytest.mark.parametrize("route", ["run", "async"])
@pytest.mark.parametrize("owner", sorted(tp.RETIRED_OWNERS))
async def test_row_h_refuses_a_retired_name(route: str, owner: str, ran, monkeypatch) -> None:
    """With the flag on for the caller's org, no run starts and no row is written.
    Mutation: drop the call from one route, or move it after the guard -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    with pytest.raises(HTTPException) as err:
        await _call(route, owner, ORG)
    assert err.value.status_code == 410 and ran == []
    assert "orchestrator" in str(err.value.detail) and owner not in str(err.value.detail)


@pytest.mark.parametrize("route", ["run", "async"])
@pytest.mark.parametrize("flag", ["", OTHER])
async def test_row_h_runs_as_before_off_the_flag(route: str, flag: str, ran, monkeypatch) -> None:
    """Mutation: refuse with no flag -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", flag, raising=False)
    await _call(route, "email-assistant", ORG)
    assert ran == [("guard", "email-assistant"), ("run", "email-assistant")]


@pytest.mark.parametrize("route", ["run", "async"])
async def test_row_h_keeps_each_other_agent(route: str, ran, monkeypatch) -> None:
    """The one assistant still runs in a flagged org. Mutation: refuse each name -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", "*", raising=False)
    await _call(route, "orchestrator", ORG)
    assert ("run", "orchestrator") in ran


@pytest.mark.parametrize("route", ["run", "async"])
async def test_row_h_reads_the_tenant_of_the_caller(route: str, ran, monkeypatch) -> None:
    """R5. An org id in the payload changes nothing, and no org reads as off.
    Mutation: read the org from the payload -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    await _call(route, "email-assistant", OTHER, organization_id=ORG)
    await _call(route, "email-assistant", None, organization_id=ORG)
    assert ran.count(("run", "email-assistant")) == 2
