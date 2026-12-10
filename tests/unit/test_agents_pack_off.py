"""FORGE-W4 (task 5993): while ``AGENT_CHAT_START_ORGS`` is off, the chat is main's.

Spec: ``project-docs/specs/metorite_forge.md`` §11.5. The four tools of the
member's coding agents are in a pack of their own, ``projects-agents``
(``tool_packs.AGENTS_PACK``). An organization off the flag has no such pack.
So its tool list, its pack rules, its cue words and the lines of its pack list
are the bytes of main. With the flag on, each other pack keeps each offer.

The two golden files (``golden/specialists_retired_off.json`` and
``golden/studio_split_matrix.json``) hold main's bytes, and this branch does not
change them. This file holds the rest.

**Mutations (R7).**

* N1. ``tool_packs.packs_on``: drop ``- hidden_packs(org_id)``.
  ``test_an_organization_off_the_flag_has_no_such_pack``.
* N2. ``tool_packs.owner_packs``: keep ``AGENTS_PACK``.
  ``test_the_pack_changes_no_turn_while_the_flag_is_off``.
* N3. ``skill_families``: put ``start_agent`` in ``projects-waiting``.
  ``test_no_other_pack_speaks_of_a_coding_agent``.
* N4. ``_tool_injection``: drop ``_member_chat_tools_open()`` from the gate.
  ``test_the_projects_agent_holds_none_of_the_tools_while_the_flag_is_off``.
* N5. ``hidden_packs``: a fault reads as on.
  ``test_a_fault_in_the_flag_hides_the_pack``.
* N1 also turns ``test_the_request_of_a_turn_is_mains_while_the_flag_is_off`` red.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")
pytest.importorskip("agent_framework", reason="MAF not installed")

import skill_projects
from acb_common import agent_chat_start_flag as flag
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp

from tests.unit import test_specialists_retired as rsa
from tests.unit import test_studio_split_matrix as matrix
from tests.unit._egress_mark_store import install_memory_mark_store
from tests.unit._projects_agent_fakes import AGENT_DIR
from tests.unit.test_pack_requests import REQUESTS

ORG = "0a0a0a0a-0000-4000-8000-00000000f4a1"
OTHER = "0a0a0a0a-0000-4000-8000-00000000f4b1"
PA = "projects-assistant"
TOOLS = ("agent_places", "agent_sessions", "start_agent", "stop_agent")
#: The ``TOOL_PACKS`` lines of a box: each one, the parent, the pack by name.
LISTS = ("*", "projects", "projects,projects-agents", "projects-agents")
#: Each turn that a member may write: the cues of the new pack, and a request for
#: each tool of the Projects packs.
TURNS = sorted({
    *tp.PACKS[tp.AGENTS_PACK].words, "show my tasks",
    *(words for slug in sf.pack_slugs() if sf.SKILL_FAMILIES[slug]["owner"] == PA
      for name in sf.SKILL_FAMILIES[slug]["tools"] for words in REQUESTS.get(name, ())),
})


@pytest.fixture(autouse=True)
def _packs(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {"tool_packs": "*", "tool_packs_orgs": "*", "agent_chat_start_orgs": ""}.items():
        monkeypatch.setattr(get_settings(), key, value)


def _on(monkeypatch: pytest.MonkeyPatch, value: str = ORG) -> None:
    monkeypatch.setattr(get_settings(), "agent_chat_start_orgs", value)


def _drop_the_pack(monkeypatch: pytest.MonkeyPatch) -> None:
    """The code of main: no such pack and no such family. Each register is a copy,
    because an entry that comes back into a dict goes to its end, and the order of
    the packs is the order of the cap."""
    families = {s: f for s, f in sf.SKILL_FAMILIES.items() if s != tp.AGENTS_PACK}
    monkeypatch.setattr(tp, "PACKS", {s: p for s, p in tp.PACKS.items() if s != tp.AGENTS_PACK})
    monkeypatch.setattr(sf, "SKILL_FAMILIES", families)
    monkeypatch.setattr(tp, "SKILL_FAMILIES", families)


def _turn(words: str) -> tp.PackTurn:
    return tp.PackTurn(ORG, "s-1", tp._member_part("m@acme.test"), 3, (), words, True)


def _what_the_model_gets(words: str) -> dict[str, Any]:
    """What one turn of :data:`ORG` gives the model: the packs, their tools, the
    rules, the offers, and the text of the load tool."""
    allow = tp.packs_on(ORG)
    choice = tp.choose(_turn(words), allowed=allow, base_tools=40, specialists={PA: 1})
    tools = sum(len(sf.SKILL_FAMILIES[s]["tools"]) for s in choice.slugs)
    plan = tp.plan_loader(allow, choice.slugs, current=40 + tools, removable={PA: 1})
    load = tp.load_tool(plan.offered, plan.index)
    return {
        "allow": allow, "packs": choice.slugs, "layers": dict(choice.layers),
        "left": choice.skipped, "offered": plan.offered, "via": plan.via_loader,
        "index": plan.index, "catalog": tp.catalog(plan.offered),
        "load_tool": (load.name, load.description),
        "rules": [tp.rules_for(s) for s in choice.slugs],
        "owner_packs": tp.owner_packs(PA), "refusals": tp._refusals_for(choice.slugs),
    }


# ── The flag off: main's bytes ──────────────────────────────────────────────


@pytest.mark.parametrize("listed", LISTS)
@pytest.mark.parametrize("orgs", ["", OTHER, "   "])
def test_an_organization_off_the_flag_has_no_such_pack(monkeypatch, listed, orgs) -> None:
    """N1. Also where the owner's line names each pack, or this one."""
    monkeypatch.setattr(get_settings(), "tool_packs", listed)
    _on(monkeypatch, orgs)
    assert tp.AGENTS_PACK not in tp.packs_on(ORG)
    assert tp.AGENTS_PACK not in tp.with_followers({"projects"}, ORG)


@pytest.mark.parametrize("words", TURNS)
@pytest.mark.parametrize("listed", ["*", "projects,projects-plan,email"])
def test_the_pack_changes_no_turn_while_the_flag_is_off(monkeypatch, words, listed) -> None:
    """N2. The turn gives the model the same with the pack, and with no such
    pack in the code."""
    monkeypatch.setattr(get_settings(), "tool_packs", listed)
    mine = _what_the_model_gets(words)
    _drop_the_pack(monkeypatch)
    assert mine == _what_the_model_gets(words)


def test_no_other_pack_speaks_of_a_coding_agent() -> None:
    """N3. A tool, a rule, a cue or a line of the agents in another pack would
    reach an organization that is off the flag."""
    for slug in sf.pack_slugs():
        if slug == tp.AGENTS_PACK:
            continue
        found, family = tp.PACKS[slug], sf.SKILL_FAMILIES[slug]
        assert not set(TOOLS) & set(family["tools"]), slug
        text = " ".join([found.rules, found.when, *found.words, family["summary"],
                         family["description"]])
        for name in (*TOOLS, "coding agent"):
            assert name not in text, (slug, name)


def test_the_projects_agent_reads_nothing_of_the_tools() -> None:
    """The persona of the specialist is one text for each organization."""
    text = (AGENT_DIR / "instructions.md").read_text(encoding="utf-8")
    assert not [name for name in TOOLS if name in text]


@pytest.mark.parametrize(("orgs", "held"), [("", False), (OTHER, False), (ORG, True), ("*", True)])
def test_the_projects_agent_holds_none_of_the_tools_while_the_flag_is_off(
        monkeypatch, orgs, held) -> None:
    """N4. The member's own chat with the specialist, the one run that may hold
    them."""
    from orchestrator import _tool_injection as ti

    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda *_a, **_k: frozenset())
    _on(monkeypatch, orgs)
    agent = SimpleNamespace(tools=[getattr(skill_projects, n) for n in (*TOOLS, "task_detail")])
    token = bind_tenant(ORG)
    try:
        ti._inject_agent_tools([agent], agent_name=PA, agent_config={}, no_egress=False,
                               member_chat=True)
    finally:
        release_tenant(token)
    names = {ti._tool_name(t) for t in agent.tools}
    assert "task_detail" in names
    assert names & set(TOOLS) == (set(TOOLS) if held else set())


def test_the_lists_of_the_families_leave_the_pack_out(monkeypatch) -> None:
    """The refusal of the Agent Registry tool lists the families."""
    from acb_skills import agent_registry_tools as ar

    token = bind_tenant(ORG)
    try:
        assert tp.AGENTS_PACK not in ar.switchable_families()
        _on(monkeypatch)
        assert tp.AGENTS_PACK in ar.switchable_families()
    finally:
        release_tenant(token)


@pytest.mark.parametrize("org", [ORG, "", None])
def test_a_fault_in_the_flag_hides_the_pack(monkeypatch, org) -> None:
    """N5."""
    def broken(*_a: Any) -> bool:
        raise RuntimeError("no")

    _on(monkeypatch, "*")
    monkeypatch.setattr(flag, "agent_chat_start_on", broken)
    assert tp.hidden_packs(org) == {tp.AGENTS_PACK}


# ── The request of a real apply ─────────────────────────────────────────────


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Any:
    return install_memory_mark_store(monkeypatch)


async def _request(monkeypatch: pytest.MonkeyPatch, words: str) -> dict[str, Any]:
    """What one turn of the main assistant holds after the real apply of its packs:
    each tool with its description, the system text, and the record of the run."""
    from orchestrator import _tool_injection as ti

    for owner in ("email-assistant", PA):
        names = [n for slug in sf.pack_slugs() if sf.SKILL_FAMILIES[slug]["owner"] == owner
                 for n in sf.SKILL_FAMILIES[slug]["tools"]]
        monkeypatch.setitem(
            ti._PACK_OWNER_MODULES, owner,
            SimpleNamespace(_agent_tools=lambda n=tuple(names): [rsa._probe(x) for x in n]))
    agents = rsa._agents()
    applied = await rsa._apply(agents, words, allowed=tp.packs_on(rsa.ORG))
    assert applied is not None
    record = applied.record
    held = [getattr(p, "loader", None) or getattr(p, "finder", None)
            for p in getattr(agents[0], "context_providers", None) or []]
    extra = [(h.tool.name, h.tool.description) for h in held if h is not None]
    return {
        "tools": [(ti._tool_name(t), getattr(t, "description", "") or t.__doc__)
                  for t in agents[0].default_options["tools"]],
        "system": agents[0].default_options["instructions"],
        "offers": extra,
        "packs": record.slugs, "refusals": dict(record.refusals),
        "replaced": record.replaced, "via": record.via_loader,
        "named": set(record.named) - {tp.AGENTS_PACK},
    }


@pytest.mark.parametrize("search", ["", "*"])
@pytest.mark.parametrize("words", [
    "start a coding agent on the extruder task", "stop the agent and wait for his reply",
    "show my tasks"])
async def test_the_request_of_a_turn_is_mains_while_the_flag_is_off(
        store, monkeypatch, words, search) -> None:
    """The whole seam: ``_apply_tool_packs`` with the real main assistant, with the
    tool search off and on. The words name a coding agent, and the request is the
    one of the code with no such pack. With the flag on, it is another one."""
    monkeypatch.setattr(get_settings(), "tool_search_orgs", search)
    mine = await _request(monkeypatch, words)
    assert tp.LOAD_TOOL in dict(mine["offers"]), "non-vacuity: the text that lists the packs"
    with monkeypatch.context() as mp:
        _drop_the_pack(mp)
        assert mine == await _request(mp, words)
    if "coding agent" in words:
        _on(monkeypatch, "*")
        on = await _request(monkeypatch, words)
        assert tp.AGENTS_PACK in on["packs"] and "start_agent" in dict(on["tools"])


# ── The flag on ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("listed", "there"), [
    ("*", True), ("projects", True), ("projects-agents", True), ("email", False)])
def test_the_pack_follows_the_projects_pack_on_the_flag(monkeypatch, listed, there) -> None:
    _on(monkeypatch)
    monkeypatch.setattr(get_settings(), "tool_packs", listed)
    assert (tp.AGENTS_PACK in tp.packs_on(ORG)) is there
    assert tp.AGENTS_PACK not in tp.packs_on(OTHER)


def test_an_admin_who_turns_the_projects_pack_off_turns_this_one_off(monkeypatch) -> None:
    _on(monkeypatch)
    assert tp.AGENTS_PACK in tp.with_followers({"projects"}, ORG)
    assert tp.AGENTS_PACK not in tp.with_followers({"projects-plan"}, ORG)


@pytest.mark.parametrize("held", ["", "*"])
@pytest.mark.parametrize("case", sorted(matrix.CASES))
def test_on_the_flag_each_other_pack_keeps_each_offer(monkeypatch, case, held) -> None:
    """The matrix of the golden file, with the pack in the allow list. Each row
    is the row of main, and the loader offers one more pack or none."""
    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", held)
    main = matrix._row(matrix.CASES[case])
    allowed = matrix._allowed
    monkeypatch.setattr(matrix, "_allowed", lambda w: allowed(w) | {tp.AGENTS_PACK})
    mine = matrix._row(matrix.CASES[case])
    mine["offered"] = [s for s in mine["offered"] if s != tp.AGENTS_PACK]
    assert mine == main


@pytest.mark.parametrize("words", sorted(
    words for name in sf.SKILL_FAMILIES["projects-waiting"]["tools"] for words in REQUESTS[name]))
def test_on_the_flag_the_waiting_pack_still_loads(monkeypatch, words) -> None:
    before = _what_the_model_gets(words)
    _on(monkeypatch)
    after = _what_the_model_gets(words)
    assert "projects-waiting" in after["packs"] and after["packs"] == before["packs"]
    assert [s for s in after["offered"] if s != tp.AGENTS_PACK] == list(before["offered"])
