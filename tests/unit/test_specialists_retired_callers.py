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


# ── Row I: an assignment to a retired agent ─────────────────────────────────


@pytest.fixture
def dispatch(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """The Projects sink with an access read that lets each member run each agent."""
    from acb_auth import access
    from gateway.routes.projects import agent_dispatch as ad

    seen = SimpleNamespace(ad=ad, rows=[], asked=[], outcomes=[])

    async def resolve(member: str, org: str, **_k: Any) -> Any:
        seen.asked.append((member, org))
        return SimpleNamespace(can=lambda *_a, **_k: True)

    async def record(_db: Any, **kw: Any) -> None:
        seen.rows.append(kw)

    async def outcome(*a: Any, **kw: Any) -> None:
        seen.outcomes.append((a, kw))

    monkeypatch.setattr(access, "resolve_access_in_org", resolve)
    monkeypatch.setattr("acb_auth.assert_can_run_agent", lambda *_a, **_k: None)
    monkeypatch.setattr(ad, "record_activity", record)
    monkeypatch.setattr(ad, "_record_outcome", outcome)
    return seen


@pytest.mark.parametrize("agent", sorted(tp.RETIRED_OWNERS))
async def test_an_assignment_to_a_retired_agent_starts_no_run(
    dispatch, monkeypatch, agent: str,
) -> None:
    """The retired agent leaves the list, writes one row and frees its pair. The
    other agent goes on. Mutation: drop the check in ``run_check`` -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG)
    ad = dispatch.ad
    ad._LIVE.update({("t1", agent), ("t1", "app-builder")})
    try:
        left = await ad._run_checked(None, ORG, "t1", [agent, "app-builder"], "jane@acme.test")
        assert left == ["app-builder"]
        assert ("t1", agent) not in ad._LIVE and ("t1", "app-builder") in ad._LIVE
    finally:
        ad._LIVE.difference_update({("t1", agent), ("t1", "app-builder")})
    assert dispatch.asked == [("jane@acme.test", ORG)], "the check comes before the access read"
    [row] = dispatch.rows
    assert row["meta"] == {"agent": agent, "state": "refused", "reason": "agent_retired",
                           ad.MEMBER_KEY: "jane@acme.test"}
    assert row["body"] == ad.RETIRED_BODY.format(agent=agent)


@pytest.mark.parametrize("orgs", ["", OTHER])
async def test_an_assignment_runs_as_before_with_the_flag_off(
    dispatch, monkeypatch, orgs: str,
) -> None:
    """Mutation: read no org, or refuse without the flag -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", orgs)
    agents = sorted(tp.RETIRED_OWNERS)
    assert await dispatch.ad._run_checked(None, ORG, "t1", agents, "jane@acme.test") == agents
    assert dispatch.rows == []


async def test_a_flip_between_the_event_and_the_run_starts_no_run(
    dispatch, monkeypatch, ran,
) -> None:
    """The second check, at the start of the run, closes the run with the same row.
    Mutation: check the event only -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG)
    ad = dispatch.ad
    await ad._run_and_record(
        "projects-assistant", "do it", "t1", ORG, member="jane@acme.test", run_id="r1")
    assert [name for kind, name in ran if kind == "run"] == []
    [(_a, kw)] = dispatch.outcomes
    assert (kw["ok"], kw["timeline_state"], kw["reason"]) == (False, "refused", "agent_retired")
    assert kw["run_id"] == "r1", "the slot of the cap goes back"


@pytest.mark.parametrize(("orgs", "hidden"), [("", False), (OTHER, False), (ORG, True)])
async def test_the_assignee_picker_offers_no_retired_agent(
    monkeypatch, orgs: str, hidden: bool,
) -> None:
    """Mutation: offer each row of the registry, or hide with the flag off -> red."""
    from gateway.routes.projects import assignees

    names = ["app-builder", *sorted(tp.RETIRED_OWNERS)][:assignees.MAX_AGENTS]

    class _Db:
        async def execute(self, *_a: Any) -> Any:
            rows = [SimpleNamespace(name=n, description="") for n in names]
            return SimpleNamespace(fetchall=lambda: rows)

    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", orgs)
    got = [r.name for r in await assignees._agent_rows(_Db(), "", ORG)]
    assert got == (["app-builder"] if hidden else names)


async def test_the_picker_hides_a_retired_agent_in_any_case(monkeypatch) -> None:
    """Mutation: compare the stored name with no ``lower()`` -> red."""
    from gateway.routes.projects import assignees

    class _Db:
        async def execute(self, *_a: Any) -> Any:
            row = SimpleNamespace(name="Task-Manager", description="")
            return SimpleNamespace(fetchall=lambda: [row])

    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG)
    assert await assignees._agent_rows(_Db(), "", ORG) == []


def test_the_picker_reads_the_tenant_of_the_session() -> None:
    """Mutation: pass no org, or one of the request -> red."""
    import inspect

    from gateway.routes.projects import assignees

    source = inspect.getsource(assignees.suggest_assignees)
    assert "_agent_rows(db, needle, user.organization_id)" in source
