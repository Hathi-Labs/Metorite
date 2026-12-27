"""RSA-3 rows C and D (task 4551): a run with no pack record starts no retired specialist.

Spec: ``project-docs/specs/one_assistant_context.md`` §10.4. With
``SPECIALISTS_RETIRED_ORGS`` on, a hand-off from a shared room, a delegated run or a batch
run reads the CRM or Projects through a consult, and each other hand-off gets a plain
sentence. The owner of the product chose this (answer 89093af6). Each case names the
mutation that turns it red (R7). Hermetic: no database, no model.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import bind_run_context, get_settings, run_context_scope
from acb_skills import agent_tools, egress
from acb_skills import memory_tools as mt
from acb_skills import tool_packs as tp
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
from orchestrator import _tool_injection as ti
from orchestrator import agents as orch_agents
from orchestrator import consult
from orchestrator import executor as ex

from tests.unit import test_chat_packs_batch as g2
from tests.unit import test_consult_run as cr

ORG, MEMBER = g2.ORG, g2.MEMBER
CRM, PA, EA = "crm-assistant", "projects-assistant", "email-assistant"
ROOM = "room:t-room"
store, wa_run, owners, run = g2.store, g2.wa_run, cr.owners, cr.run


@pytest.fixture
def room(monkeypatch: pytest.MonkeyPatch, store: Any) -> Iterator[SimpleNamespace]:
    """The frame of a shared room of two people, as the stream route binds it."""
    got = SimpleNamespace(asked=[], ran=[], folds=[], marks=[], features={"feature:crm",
                          "feature:projects"}, answer="Deal Acme is in Negotiation.", fail=None)

    async def ask(slugs: Any, question: str, *, member: str) -> str:
        got.asked.append((tuple(slugs), question, member, mt._get_memory_user_id()))
        if got.fail:
            raise got.fail
        return got.answer

    async def ran(name: str, _payload: dict, **_k: Any) -> dict:
        got.ran.append(name)
        return {"result": "ran"}

    async def fold(thread: Any, member: Any, *, strict: bool = False) -> Any:
        got.folds.append((thread, member, strict))
        if got.features is None:
            raise RuntimeError("no database")
        return SimpleNamespace(is_active=True, has=got.features.__contains__), [member, "b@x.io"]

    async def mark(name: str) -> bool:
        got.marks.append(name)
        return True

    monkeypatch.setattr(consult, "run_consult", ask)
    monkeypatch.setattr(ex, "run_agent", ran)
    monkeypatch.setattr("acb_auth.resolve_session_access", fold)
    monkeypatch.setattr(egress, "mark_untrusted_session", mark)
    monkeypatch.setattr(ti, "_run_covered", lambda *_a: False)
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    with g2._tenant(ORG), run_context_scope(), artifact_context_scope():
        bind_run_context(user=MEMBER, member_verified=True)
        bind_artifact_context(run_id="r-1", session_id="t-room", agent_name="orchestrator",
                              member=MEMBER, workspace_root="/tmp/x")
        bound = mt._bind_memory_user_id(ROOM)
        try:
            yield got
        finally:
            mt._unbind_memory_user_id(bound)


async def _call(seam: str, agent: str) -> str:
    if seam == "call_agent":
        return await agent_tools.call_agent(agent, "Where is Acme?")
    if seam == "fan_out":
        return await agent_tools.call_agents_parallel(
            json.dumps([{"agent": agent, "message": "Where is Acme?"}]))
    if seam == "delegate":
        return await orch_agents.delegate_to_agent(agent, "Where is Acme?")
    return await ex._run_sub_agent_streaming(agent, "Where is Acme?", "r-sub", asyncio.Queue())


SEAMS = ("call_agent", "fan_out", "delegate", "stream")


@pytest.mark.parametrize("seam", SEAMS)
@pytest.mark.parametrize(("agent", "pack"), [(CRM, "crm-records"), ("projects_assistant", "projects")])
async def test_a_room_reads_through_the_consult(room: Any, seam: str, agent: str, pack: str) -> None:
    """Mutation: drop the call at one seam -> the specialist runs -> red. Drop the bind of
    the member -> the read tools see ``room:<thread>`` and refuse -> red."""
    said = await _call(seam, agent)
    assert "Negotiation" in said and consult.HANDOFF_CHANGE in said
    [(slugs, question, member, memory)] = room.asked
    assert slugs == (pack,) and "Where is Acme?" in question
    assert member == MEMBER and memory == MEMBER
    assert mt._get_memory_user_id() == ROOM, "the room keeps its own memory after the read"
    assert room.ran == [] and room.folds == [("t-room", MEMBER, True)]


@pytest.mark.parametrize("seam", SEAMS)
@pytest.mark.parametrize("agent", sorted(tp.RETIRED_OWNERS - {CRM, PA}))
async def test_mail_and_each_other_owner_stay_out_of_a_room(room: Any, seam: str, agent: str) -> None:
    """The owner keeps mail out of a room. Mutation: add an owner to ``_HANDOFF_READS``, or
    ask after the mark of the chat -> red."""
    assert consult.HANDOFF_OWN_CHAT in await _call(seam, agent)
    assert room.asked == [] and room.ran == [] and room.marks == []


@pytest.mark.parametrize("features", [{"feature:projects"}, set(), None])
async def test_the_whole_room_must_hold_the_feature(room: Any, features: Any) -> None:
    """``None`` is a fault of the read. Mutation: ask the typer alone, or read a fault as
    open -> red."""
    room.features = features
    assert await _call("stream", CRM) == consult.HANDOFF_NOT_SHARED
    assert room.asked == []


async def test_a_run_with_no_verified_member_reads_nothing(room: Any) -> None:
    """Mutation: take the member of the artifact context, which a body can name -> red."""
    with run_context_scope():
        bind_run_context(user="other@x.io", member_verified=False)
        assert await _call("call_agent", CRM) == consult.HANDOFF_OWN_CHAT
    assert room.asked == []


@pytest.mark.parametrize("case", ["flag-off", "other-org", "covered", "other-agent"])
async def test_what_keeps_its_hand_off(room: Any, monkeypatch: Any, case: str) -> None:
    """Mutation: drop one gate of ``handoff_retired`` -> red."""
    agent = "notes-helper" if case == "other-agent" else PA
    if case == "flag-off":
        monkeypatch.setattr(get_settings(), "specialists_retired_orgs", "")
    if case == "other-org":
        monkeypatch.setattr(get_settings(), "specialists_retired_orgs", g2.ORG_B)
    if case == "covered":
        monkeypatch.setattr(ti, "_run_covered", lambda *_a: True)
    assert consult.handoff_retired(agent) is None
    assert await _call("call_agent", agent) == "ran"
    assert room.ran == [agent] and room.asked == []


@pytest.mark.parametrize(("fail", "said"), [
    (consult.ConsultUnavailable("off"), consult.HANDOFF_OWN_CHAT),
    (RuntimeError("model down"), consult.HANDOFF_FAILED)])
async def test_a_consult_with_no_answer_starts_no_specialist(room: Any, fail: Any, said: str) -> None:
    """Mutation: fall back to the specialist, or leave the member bound -> red."""
    room.fail = fail
    assert await _call("call_agent", CRM) == said
    assert room.ran == [] and mt._get_memory_user_id() == ROOM


async def test_no_finding_is_said(room: Any) -> None:
    room.answer = ""
    assert (await _call("call_agent", CRM)).startswith(consult.HANDOFF_NOTHING)


async def test_the_members_own_run_names_no_other_chat(room: Any, monkeypatch: Any) -> None:
    """Mutation: send a member who is in their own chat to their own chat -> red."""
    monkeypatch.setattr(ex, "run_is_solo", lambda: True)
    assert await _call("call_agent", EA) == tp.LOAD_RETIRED_PLAIN
    said = await _call("call_agent", CRM)
    assert "Negotiation" in said and "own chat" not in said


async def test_the_background_tool_starts_nothing(room: Any) -> None:
    """Row D. Mutation: drop the check of ``call_agent_background`` -> red."""
    for agent in sorted(tp.RETIRED_OWNERS):
        assert (await agent_tools.call_agent_background(agent, "x")).startswith("Not run.")
    await asyncio.sleep(0.02)
    assert room.ran == [] and room.asked == []


def test_the_consult_ignores_the_tools_of_its_parent(run: Any) -> None:
    """A room run holds some CRM reads itself. Mutation: keep ``run_tools`` of the parent in
    ``apply_consult_packs`` -> the pack loses those reads -> red."""
    run(("crm-records",))
    held = run.seen[0]["tools"]
    with artifact_context_scope():
        bind_artifact_context(run_id="r-1", session_id="t-room", agent_name="orchestrator",
                              member=MEMBER, workspace_root="/tmp/x", run_tools=frozenset(held[:3]))
        run(("crm-records",))
    assert run.seen[1]["tools"] == held
