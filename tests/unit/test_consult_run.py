"""RSA-3 row A (task 4551): a consult of the one assistant, with read tools only.

Spec: ``project-docs/specs/one_assistant_context.md`` §10.4 row A. The email drafter
asks for one fact. For an organization on ``SPECIALISTS_RETIRED_ORGS`` the
orchestrator answers with the read tools of one pack and nothing else. Each case
names the mutation that turns it red (R7). Hermetic: no database, no model.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import tool_packs as tp
from acb_skills.egress import NO_EGRESS_KEY
from acb_skills.subagent_contract import annotated_read_only
from acb_skills.write_artifact import artifact_context
from gateway.routes.email.automation import drafting
from orchestrator import _tool_injection as ti
from orchestrator import consult
from orchestrator import executor as ex

from tests.unit import test_chat_packs_batch as g2

ORG, MEMBER, OTHER = g2.ORG, g2.MEMBER, g2.ORG_B
store = g2.store
wa_run = g2.wa_run


@pytest.fixture
def owners() -> dict[str, Any]:
    """The real owner modules, read before ``wa_run`` empties the agent registry."""
    ti._PACK_OWNER_FAILED.clear()
    return {owner: ti._pack_owner_module(owner) for owner in (g2.CRM, g2.PA)}


@pytest.fixture
def run(owners: dict[str, Any], wa_run: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The real batch run of the G2 suite. The WhatsApp flag is off, so only the
    consult can give a pack. It records what the model would hold."""
    monkeypatch.setattr(get_settings(), "chat_packs_batch_orgs", "")
    for owner, module in owners.items():  # the real tools, with their real marks
        monkeypatch.setitem(ti._PACK_OWNER_MODULES, owner, module)
    seen: list[dict[str, Any]] = []
    fail: list[Exception] = []

    async def model(agents: list[Any], **kw: Any) -> dict[str, Any]:
        ctx = artifact_context()
        opts = getattr(agents[0], "default_options", {})
        seen.append({"tools": [ti._tool_name(t) for t in opts["tools"]],
                     "raw": list(opts["tools"]), "persona": opts["instructions"],
                     "record": ctx.get(tp.PACKS_KEY), "member": ctx.get("member"),
                     "no_egress": ctx.get(NO_EGRESS_KEY), "agent": kw.get("agent_name")})
        if fail:
            raise fail[0]
        return {"answer": go.answer}  # type: ignore[attr-defined]

    monkeypatch.setattr(ex, "_run_with_maf_agent", model)

    def go(slugs: tuple[str, ...], *, org: str | None = ORG, member: str = MEMBER) -> str:
        async def _ask() -> str:
            return await consult.run_consult(slugs, "Where is the Acme deal?", member=member)

        if org is None:
            return asyncio.run(_ask())
        with g2._tenant(org):
            return asyncio.run(_ask())

    go.seen, go.fail = seen, fail  # type: ignore[attr-defined]
    go.answer = "Deal Acme is in Negotiation."  # type: ignore[attr-defined]
    return go


@pytest.mark.parametrize("slug", sorted(consult.CONSULT_PACKS))
def test_the_run_holds_the_read_tools_of_the_pack_and_nothing_else(run: Any, slug: str) -> None:
    """Mutation: go on to the injection, or keep the specialist tools -> red."""
    assert run((slug,)) == "Deal Acme is in Negotiation."
    [got] = run.seen
    family = set(g2.sf.SKILL_FAMILIES[slug]["tools"])
    assert len(got["tools"]) > 4 and set(got["tools"]) <= family
    assert all(annotated_read_only(name) for name in got["tools"])
    assert not set(got["tools"]) & g2._writes()
    assert "web_search" not in got["tools"] and "crm_assistant" not in got["tools"]
    assert got["persona"] == consult.CONSULT_PERSONA
    assert got["agent"] == "orchestrator"


def test_the_run_acts_as_the_member_with_no_egress(run: Any) -> None:
    """Mutation: drop the member or ``no_egress`` of ``run_consult`` -> red."""
    run(("projects",))
    [got] = run.seen
    assert got["member"] == MEMBER and got["no_egress"] is True
    assert got["record"].read_only and got["record"].org == ORG
    assert got["record"].slugs == ("projects",)


def test_a_read_tool_of_the_run_answers(wa_run: Any, run: Any, monkeypatch: Any) -> None:
    """The run key and the record are bound, so the guard of a pack call lets the
    read through. Mutation: bind no applied pack -> the guard refuses -> red."""
    out: list[Any] = []

    async def model(agents: list[Any], **_kw: Any) -> dict[str, Any]:
        tool = agents[0].default_options["tools"][0]
        out.append((ti._tool_name(tool), await ti._pack_func(tool)()))
        return {"answer": "ok"}

    monkeypatch.setattr(ex, "_run_with_maf_agent", model)
    g2._stub_owners(monkeypatch)
    monkeypatch.setattr(ti, "_is_egress", lambda _fn: False)
    run(("crm-records",))
    [(name, said)] = out
    assert said == f"{name} done"


@pytest.mark.parametrize("case", ["no-org", "no-member", "email-pack", "pack-off", "admin-off", "covered"])
def test_a_consult_that_cannot_start_calls_no_model(run: Any, monkeypatch: Any, case: str) -> None:
    """Mutation: drop one gate -> the model answers from nothing -> red."""
    kw: dict[str, Any] = {}
    slugs = ("projects",)
    if case == "no-org":
        kw["org"] = None
    if case == "no-member":
        kw["member"] = " "
    if case == "email-pack":
        slugs = ("email",)
    if case == "pack-off":
        monkeypatch.setattr(get_settings(), "tool_packs", "")
    if case == "admin-off":
        monkeypatch.setattr(ti, "_load_disabled_skill_families",
                            lambda _n: frozenset({"projects"}))
    if case == "covered":
        monkeypatch.setattr(ti, "_run_covered", lambda name, _org=None: name == g2.PA)
    rows: list[Any] = []
    monkeypatch.setattr(ex, "record", rows.append)
    with pytest.raises(consult.ConsultUnavailable):
        run(slugs, **kw)
    assert run.seen == []
    assert rows == [], "a refusal starts no run, so it leaves no open start row"


def test_an_empty_finding_is_no_answer(run: Any) -> None:
    """The persona asks for the word NONE. Mutation: hand it on as a fact -> red."""
    run.answer = "NONE."
    assert run(("projects",)) == ""


def test_a_failed_consult_never_retries(run: Any, monkeypatch: Any) -> None:
    """A retry holds no pack tool, so it would answer from nothing. Mutation: let
    the self-anneal run for a consult -> red."""
    tried: list[str] = []

    async def anneal(**_kw: Any) -> dict[str, Any]:
        tried.append("retry")
        return {"answer": "from nothing"}

    monkeypatch.setattr(ex, "_self_anneal", anneal)
    rows: list[Any] = []
    monkeypatch.setattr(ex, "record", rows.append)
    run.fail.append(ValueError("boom"))
    with pytest.raises(ex.AgentRunError):
        run(("projects",))
    assert tried == [] and len(run.seen) == 1
    assert [r.action for r in rows] == ["agent_run_start", "agent_run_error"], "the run ends"


def test_a_refusal_inside_the_run_ends_its_row(run: Any, monkeypatch: Any) -> None:
    """The pack is on, but its owner does not load. The run started by then.
    Mutation: write no end row for a refusal -> red."""
    async def no_build(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(ti, "_pack_tools", no_build)
    rows: list[Any] = []
    monkeypatch.setattr(ex, "record", rows.append)
    with pytest.raises(consult.ConsultUnavailable):
        run(("projects",))
    assert run.seen == []
    assert [r.action for r in rows] == ["agent_run_start", "agent_run_error"]
    assert rows[1].payload["error_class"] == "consult_refused"
    assert rows[1].organization_id == ORG, "the end row carries the tenant"
    assert rows[1].payload["run_id"] == rows[0].payload["run_id"]


def test_a_consult_that_runs_out_of_time_ends_its_row(run: Any, monkeypatch: Any) -> None:
    """The drafter bounds a consult with ``asyncio.timeout``. Mutation: write no end
    row for a cancel, or hide the cancel -> red."""
    async def slow(*_a: Any, **_k: Any) -> dict[str, Any]:
        await asyncio.sleep(30)
        return {"answer": "too late"}

    monkeypatch.setattr(ex, "_run_with_maf_agent", slow)
    rows: list[Any] = []
    monkeypatch.setattr(ex, "record", rows.append)

    async def ask() -> str:
        async with asyncio.timeout(1):
            return await consult.run_consult(("projects",), "Which stage?", member=MEMBER)

    with g2._tenant(ORG), pytest.raises(TimeoutError):
        asyncio.run(ask())
    assert [r.action for r in rows] == ["agent_run_start", "agent_run_error"]
    assert rows[1].payload["error_class"] == "consult_cancelled"
    assert rows[1].organization_id == ORG, "the end row carries the tenant"


# ── The email drafter ───────────────────────────────────────────────────────


@pytest.fixture
def paths(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    seen: list[tuple[Any, ...]] = []

    async def specialist(agent: str, payload: dict[str, Any], **_kw: Any) -> dict[str, Any]:
        seen.append(("specialist", agent, artifact_context().get(NO_EGRESS_KEY)))
        return {"answer": "old"}

    async def ask(slugs: Any, question: str, *, member: str) -> str:
        seen.append(("consult", tuple(slugs), question, member))
        return "new"

    monkeypatch.setattr(ex, "run_agent", specialist)
    monkeypatch.setattr(consult, "run_consult", ask)
    return seen


async def _draft_consult(agent: str) -> str:
    with g2._tenant(ORG):
        return await drafting._run_consult(agent, "Which stage?", MEMBER)


@pytest.mark.parametrize("agent", drafting._CONSULT_AGENTS)
async def test_the_drafter_asks_the_assistant_with_the_flag_on(
    paths: Any, monkeypatch: Any, agent: str,
) -> None:
    """Mutation: keep the specialist with the flag on, or name no pack for an agent
    of the plan -> red."""
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG)
    assert await _draft_consult(agent) == "new"
    assert paths == [("consult", (drafting._CONSULT_PACK_OF[agent],), "Which stage?", MEMBER)]
    assert drafting._CONSULT_PACK_OF[agent] in consult.CONSULT_PACKS


@pytest.mark.parametrize("orgs", ["", OTHER])
async def test_the_drafter_keeps_the_specialist_with_the_flag_off(
    paths: Any, monkeypatch: Any, orgs: str,
) -> None:
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", orgs)
    assert await _draft_consult("crm-assistant") == "old"
    assert paths == [("specialist", "crm-assistant", True)]


async def test_a_consult_that_cannot_start_keeps_the_specialist(
    paths: Any, monkeypatch: Any,
) -> None:
    """A covered organization holds no Projects pack. Mutation: drop the fallback -> red."""
    async def refuse(*_a: Any, **_k: Any) -> str:
        raise consult.ConsultUnavailable("covered")

    monkeypatch.setattr(consult, "run_consult", refuse)
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG)
    assert await _draft_consult("projects-assistant") == "old"
    assert paths == [("specialist", "projects-assistant", True)]
