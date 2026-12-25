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
    monkeypatch.setattr(ga, "_load_dynamic_agents", lambda: [])
    monkeypatch.setattr(ga, "_drop_identity_claims", lambda *_a, **_k: None)
    monkeypatch.setattr(ga, "_session_member", lambda user: user.email)
    return seen


async def _call(route: str, agent: str, org: str | None, thread_id: str | None = None,
                **payload: Any) -> Any:
    user = SimpleNamespace(email="jane@acme.test", organization_id=org)
    req = ga.AgentRunRequest(agent=agent, payload=payload, thread_id=thread_id)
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


@pytest.mark.parametrize("route", ["run", "async"])
async def test_row_h_refuses_another_spelling_of_the_name(route: str, ran, monkeypatch) -> None:
    """The resolver gives the canonical name first. Mutation: compare the text of the
    request -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    with pytest.raises(HTTPException) as err:
        await _call(route, " agent-Email-Assistant ", ORG)
    assert err.value.status_code == 410 and ran == []


@pytest.mark.parametrize("route", ["run", "async"])
async def test_row_h_refuses_a_name_that_the_trace_gives(route: str, ran, monkeypatch) -> None:
    """A chat with no agent name takes the name from its last run. Mutation: refuse before
    the resolver -> red."""
    from contextlib import nullcontext

    import acb_graph

    rows = SimpleNamespace(fetchall=lambda: [SimpleNamespace(agent_name="email-assistant")])
    session = SimpleNamespace(execute=lambda *_a, **_k: rows)
    monkeypatch.setattr(acb_graph, "tenant_session", lambda _org: nullcontext(session))
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    with pytest.raises(HTTPException) as err:
        await _call(route, "unknown", ORG, thread_id="t-1")
    assert err.value.status_code == 410 and ran == []


@pytest.mark.parametrize("route", ["run", "async"])
async def test_row_h_answers_before_the_access_check(route: str, ran, monkeypatch) -> None:
    """Mutation: move the refusal after the access check -> 403 -> red."""
    async def deny(*_a: Any, **_k: Any) -> None:
        raise HTTPException(status_code=403)

    monkeypatch.setattr(ga, "assert_can_run_agent_in_session", deny)
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    with pytest.raises(HTTPException) as err:
        await _call(route, "email-assistant", ORG)
    assert err.value.status_code == 410


@pytest.mark.parametrize("route", ["run", "async"])
async def test_row_h_refuses_in_a_covered_org_too(route: str, ran, monkeypatch) -> None:
    """§10.4 row H. The chat of a covered org keeps its specialists (B2a), and these two
    routes do not. Mutation: ask the covered check here -> red."""
    from orchestrator import _tool_injection as ti

    monkeypatch.setattr(ti, "_run_covered", lambda *_a, **_k: True)
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", "*", raising=False)
    with pytest.raises(HTTPException) as err:
        await _call(route, "projects-assistant", ORG)
    assert err.value.status_code == 410 and ran == []


# ── Row M: the list that the chat pickers read ──────────────────────────────


async def _listed(monkeypatch: pytest.MonkeyPatch, org: str | None, *, manager: bool = False
                  ) -> dict[str, dict[str, Any]]:
    monkeypatch.setattr(ga, "_load_dynamic_agents", lambda: [])
    monkeypatch.setattr(ga, "_load_agent_aliases", lambda: {})
    user = SimpleNamespace(
        email="jane@acme.test", organization_id=org,
        has_permission=lambda _p: manager, can_run_agent=lambda _n: True)
    return {a["name"]: a for a in await ga.list_agents(user=user)}  # type: ignore[arg-type]


@pytest.mark.parametrize("manager", [True, False])
async def test_row_m_marks_each_retired_agent(manager: bool, monkeypatch) -> None:
    """The entry stays with a mark, because an open chat reads its name from the list.
    Mutation: drop the stamp, or stamp before a trim that loses the key -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    listed = await _listed(monkeypatch, ORG, manager=manager)
    marked = {n for n, a in listed.items() if a.get("retired")}
    assert marked == set(tp.RETIRED_OWNERS) & {a["name"] for a in ga._AGENT_REGISTRY}
    assert "task-manager" in marked and "orchestrator" in listed
    assert "retired" not in listed["orchestrator"]


@pytest.mark.parametrize(("flag", "org"), [("", ORG), (OTHER, ORG), (ORG, None)])
async def test_row_m_marks_nothing_off_the_flag(flag: str, org: str | None, monkeypatch) -> None:
    """The caller's own org decides, and no org reads as off (R5). Mutation: stamp
    without the flag -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", flag, raising=False)
    listed = await _listed(monkeypatch, org)
    assert "task-manager" in listed and not any("retired" in a for a in listed.values())


async def test_row_m_never_writes_the_shared_registry(monkeypatch) -> None:
    """A mark in the shared dict would reach each other organization. Mutation: list the
    registry entries without a copy -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    await _listed(monkeypatch, ORG)
    assert not any("retired" in a for a in ga._AGENT_REGISTRY)
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    assert not any("retired" in a for a in (await _listed(monkeypatch, OTHER)).values())
