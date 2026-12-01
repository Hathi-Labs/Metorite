"""STL-3 (task 4683): the index of ``load_skill_tools``. ``one_assistant_context.md`` §11.6.

With ``SEAMLESS_TOOLS_ORGS`` naming the org, the description of
``load_skill_tools`` lists ``LoaderPlan.index``: each allowed pack that the
owner test lets through, held or not. So the description does not change
with the held set, and the prompt cache keeps the tool list. ``offered``
still gates each load. With the flag off, the index is ``offered``, and the
description is the one of STL-1. Each case names, in its docstring, the
mutation that turns it red (R7).

Run: ``uv run pytest tests/unit/test_seamless_index.py -q``.
"""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp
from agent_framework import Agent
from orchestrator import _tool_injection as ti
from orchestrator import executor as ex

from tests.unit.test_find_tools_maf_loop import _own_tools, _Recorder

ORG = "0a0a0a0a-0000-4000-8000-0000000000c3"
SESSION = "chat-stl3"
MEMBER = "jane@acme.test"
EVERY = frozenset(sf.pack_slugs())
#: Two held sets of one org: a turn of mail, and a turn of tasks and CRM.
HELD_A = ("email",)
HELD_B = ("projects", "crm-records")
#: The phrases that send the member to a sign-in, or to a later message.
#: The index is model-only text, so it may name a pack, never an account step.
SIGN_IN = (
    "sign in", "sign-in", "signin", "log in", "log-in", "login", "connect your",
    "reconnect", "next message", "new message", "ask again", "send it again",
)
#: Domain nouns that hold a phrase of :data:`SIGN_IN` and ask the member for no
#: step: the ``org-admin`` line names the queue of sign-in requests of an org.
DOMAIN_NOUNS = ("sign-in requests",)


@pytest.fixture
def seamless(monkeypatch):
    """Set ``SEAMLESS_TOOLS_ORGS`` for :data:`ORG`. The real reader reads
    the settings, so the test sets the field."""
    settings = get_settings()

    def _set(on: bool) -> None:
        monkeypatch.setattr(settings, "seamless_tools_orgs", ORG if on else "", raising=False)

    _set(False)
    return _set


def _plan(held: tuple[str, ...], **over: Any) -> tp.LoaderPlan:
    args: dict[str, Any] = {"current": 60, "seamless": tp.seamless_on(ORG)}
    args.update(over)
    return tp.plan_loader(EVERY, held, **args)


def _description(plan: tp.LoaderPlan) -> str:
    """The description that the run sends: the one ``LoadSkillTools`` builds
    from the plan, as ``_offer_pack_loader`` builds it."""
    loader = tp.LoadSkillTools(offered=plan.offered, index=plan.index, run_key="k",
                               record=_record(), build=_never)
    return str(loader.tool.description)


async def _never(slug: str, ctx: Any, holds: frozenset[str]) -> Any:
    raise AssertionError("the index test builds no pack")


def _record(held: tuple[str, ...] = (), offered: tuple[str, ...] = ()) -> tp.PackRun:
    turn = tp.PackTurn(ORG, SESSION, tp._member_part(MEMBER), 1, (), "", True)
    choice = tp.choose(turn, allowed=frozenset(), base_tools=0)
    return tp.PackRun.of(turn, choice, [], offered=offered)


def _line(slug: str) -> str:
    return f"- {slug}: "


def test_index_is_stable(seamless) -> None:
    """One org, one allowed set and two held sets give one description. A held
    pack, an allowed pack and an offered pack each show in it, and ``offered``
    still differs, because it gates each load. Mutation: build ``index`` from
    ``offered`` in ``plan_loader`` (or from ``loadable(allow, held_set)``) ->
    the two strings differ and the held pack is missing -> red. Mutation:
    pass the held owner test (``holds_owner``) into the index -> red."""
    seamless(True)
    one, two = _plan(HELD_A), _plan(HELD_B)
    assert one.offered != two.offered, "the held set must change the offer"
    assert one.index == two.index
    text = _description(one)
    assert text == _description(two)
    assert _line("email") in text, "a held pack shows"
    assert _line("projects") in text and _line("crm-records") in text
    assert "email" not in one.offered and "email" in two.offered, "an offered pack shows"
    allowed_only = [s for s in tp.loadable(EVERY) if s not in (*HELD_A, *HELD_B)]
    assert allowed_only and all(_line(s) in text for s in allowed_only)
    assert set(one.offered) <= set(one.index) and set(two.offered) <= set(two.index)
    # An owner that cannot load stays out of both, also when the run holds it.
    covered = [_plan(held, available=lambda owner: owner != "projects-assistant")
               for held in (HELD_A, HELD_B)]
    assert covered[0].index == covered[1].index
    assert "projects" not in covered[0].index


def test_index_under_2000_tokens(seamless) -> None:
    """The whole schema of ``load_skill_tools`` with every allowed pack in its
    index stays under 2,000 tokens, measured as ``_maf_mcp.schema_tokens``
    measures a schema (``count_message_tokens``). A pack line that grows the
    index past the bound fails here."""
    from orchestrator._maf_mcp import schema_tokens

    seamless(True)
    plan = _plan(())
    assert set(plan.index) == set(tp.loadable(EVERY))
    tool = tp.load_tool(plan.offered, plan.index)
    tokens = schema_tokens([tool])
    assert 0 < tokens < 2000, tokens


def test_index_holds_pack_without_account(seamless) -> None:
    """A pack whose owner has no account, and that a connected MCP server
    keeps from a load now, still shows in the index (L3: no integration
    check). The owner test gates only the owners that it gated before.
    Mutation: apply ``available`` to each owner in the index -> ``email`` and
    ``crm-records`` leave -> red."""
    seamless(True)

    def no_account(owner: str) -> bool:
        return owner not in {"email-assistant", "crm-assistant", "projects-assistant"}

    plan = _plan(HELD_A, available=no_account, mcp=True)
    text = _description(plan)
    for slug in ("email", "email-setup", "crm-records"):
        if slug in EVERY:
            assert slug in plan.index and _line(slug) in text, slug
    # The owner test still holds for the owners that it gated before STL-3.
    assert not {s for s in plan.index if tp.pack(s).owner == "projects-assistant"}


def test_flag_off_description_unchanged(seamless) -> None:
    """With the flag off, the index is ``offered``, and the description is
    the STL-1 string: ``_LOAD_DESCRIPTION`` over ``catalog(offered)``. The
    held pack does not show. ``load_tool`` with no index gives the same
    string. Mutation: build the index of every plan from ``allow`` (drop
    the ``if seamless`` test) -> the held pack shows -> red."""
    seamless(False)
    for held in ((), HELD_A, HELD_B):
        plan = _plan(held)
        assert plan.index == plan.offered, held
        base = tp._LOAD_DESCRIPTION.format(catalog=tp.catalog(plan.offered))
        assert _description(plan) == base, held
        assert str(tp.load_tool(plan.offered).description) == base
        for slug in held:
            assert _line(slug) not in base
    assert tp.LoaderPlan(offered=("email",)).index == ("email",), "an old plan lists offered"
    assert tp.LoaderPlan().index == ()


def test_no_sign_in_text_in_index(seamless) -> None:
    """The description with every allowed pack names no sign-in step and no
    later message (§11.5.5). Mutation: add "Sign in to connect your
    account first." to a catalog line (``LOAD_MCP_NOTE``) -> red."""
    seamless(True)
    text = _description(_plan(())).lower()
    for noun in DOMAIN_NOUNS:
        text = text.replace(noun, "")
    found = [phrase for phrase in SIGN_IN if phrase in text]
    assert not found, found


def test_loader_stays_with_every_pack_held(seamless) -> None:
    """With the flag on and each allowed pack held, the offer is empty and
    the index is not. The run still holds the loader, with the same
    description, so the tool list does not change. A load still answers
    from ``offered`` (empty). Mutation: test ``plan.offered`` in
    ``_offer_pack_loader`` again -> no loader -> red."""
    seamless(True)
    held = tp.loadable(EVERY)
    plan = _plan(held)
    assert plan.offered == () and plan.index == held
    agents = [Agent(client=_Recorder(), name="orchestrator", tools=_own_tools(2))]
    applied = ti.PackApply(builds=(), record=_record(), run_key="key-stl3")
    assert ti._offer_pack_loader(agents, applied, plan, None) is True
    loader = ex._pack_loader(agents[0])
    assert loader is not None and loader.offered == ()
    assert str(loader.tool.description) == _description(_plan(HELD_A))
    assert ex._pack_loader_offer(agents[0]) == ()
