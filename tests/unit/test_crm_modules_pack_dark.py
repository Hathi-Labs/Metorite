"""The pack ``crm-modules`` is dark (CRX-1b, task 2734).

With ``CRM_MODULES_ORGS`` off for the org, no tool, no pack and no word of the
module tools reaches a turn. So the tool lists of every turn of the split
matrix and of the specialists golden are the lists of main. The goldens
``studio_split_matrix.json`` and ``specialists_retired_off.json`` stay as main
wrote them, and their own tests (``test_studio_split_matrix.py``,
``test_specialists_retired.py``) hold the code to them.

Mutations this file catches (R7):

* ``packs_on`` that returns the pack for an org off the flag, also under
  ``TOOL_PACKS=*`` -> ``test_an_org_off_the_flag_never_gets_the_pack``;
* a golden row that names the pack or one of its tools ->
  ``test_no_golden_row_names_the_pack_or_its_tools``;
* the member's words that load it with the flag off ->
  ``test_the_words_load_nothing_with_the_flag_off``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from acb_common import get_settings
from acb_skills import tool_packs as tp

ORG = "0f0f0f0f-0000-4000-8000-0000000000a1"
GOLDEN = Path(__file__).parent / "golden"
TOOLS = ("crm_create_module", "crm_add_module_record", "crm_module_from_form")


@pytest.fixture
def box(monkeypatch: pytest.MonkeyPatch):
    s = get_settings()
    for name, value in (("tool_packs", "*"), ("tool_packs_orgs", "*"), ("crm_enabled", True),
                        ("crm_orgs", "*"), ("crm_modules_orgs", "")):
        monkeypatch.setattr(s, name, value, raising=False)
    return s


def test_an_org_off_the_flag_never_gets_the_pack(box, monkeypatch) -> None:
    assert tp.MODULES_PACK not in tp.packs_on(ORG)
    monkeypatch.setattr(box, "tool_packs", "crm-records,crm-forms,crm-modules")
    assert tp.MODULES_PACK not in tp.packs_on(ORG)
    monkeypatch.setattr(box, "crm_modules_orgs", "someone-else")
    assert tp.MODULES_PACK not in tp.packs_on(ORG)
    monkeypatch.setattr(box, "crm_enabled", False)
    monkeypatch.setattr(box, "crm_modules_orgs", "*")
    assert tp.MODULES_PACK not in tp.packs_on(ORG)


def test_the_flag_turns_it_on_beside_the_crm_records_pack(box, monkeypatch) -> None:
    monkeypatch.setattr(box, "crm_modules_orgs", ORG)
    assert tp.MODULES_PACK in tp.packs_on(ORG)
    assert tp.MODULES_PACK not in tp.packs_on("another-org")
    monkeypatch.setattr(box, "tool_packs", "projects")  # no CRM pack: no module pack
    assert tp.MODULES_PACK not in tp.packs_on(ORG)


def test_the_set_of_an_org_off_the_flag_is_the_set_of_before(box) -> None:
    assert tp.packs_on(ORG) == (
        frozenset(p for p in tp.PACKS if tp.is_pack(p))
        - {tp.MODULES_PACK, tp.FUNNEL_PACK, tp.FORM_DRAFTS_PACK, tp.PRICES_PACK, tp.QUOTES_PACK, tp.AGENTS_PACK, tp.TEAM_CHATS_PACK,
           *tp.CRM_SETUP_PACKS, tp.MAPS_PACK, tp.WA_GROUPS_PACK, tp.WA_ANSWERS_PACK})  # TC-3b, MAPS-1b-i and TC-WA-3b hide their own


def test_no_golden_row_names_the_pack_or_its_tools() -> None:
    for name in ("studio_split_matrix.json", "specialists_retired_off.json", "tool_search_off.json"):
        text = (GOLDEN / name).read_text(encoding="utf-8")
        assert "crm-modules" not in text and not any(t in text for t in TOOLS), name
    matrix = json.loads((GOLDEN / "studio_split_matrix.json").read_text(encoding="utf-8"))
    for column in ("main", "split"):
        for key, row in matrix[column].items():
            assert "crm-modules" not in row["offered"] + row["via_loader"], (column, key)


def test_the_words_load_nothing_with_the_flag_off(box, monkeypatch) -> None:
    member = tp._member_part("sales@fracktal.in")
    for words in ("make a module for event sign-ups", "add Asha to the Event sign-ups module"):
        turn = tp.PackTurn(ORG, "chat-1", member, 1, (), words, True)
        off = tp.choose(turn, allowed=tp.packs_on(ORG), base_tools=56)
        assert tp.MODULES_PACK not in off.slugs, words
    monkeypatch.setattr(box, "crm_modules_orgs", ORG)
    turn = tp.PackTurn(ORG, "chat-1", member, 1, (), "make a module for event sign-ups", True)
    on = tp.choose(turn, allowed=tp.packs_on(ORG), base_tools=56)
    assert tp.MODULES_PACK in on.slugs


async def test_a_run_of_an_org_off_the_flag_loses_both_tools(monkeypatch) -> None:
    from orchestrator import _tool_injection as ti

    assert ti.MODULE_WRITES == frozenset(TOOLS)

    def tool(name: str):
        def fn() -> None: ...
        fn.__name__ = name
        return fn

    pool = [tool("crm_list_records"), *(tool(n) for n in TOOLS)]
    monkeypatch.setattr(ti, "_crm_modules_open", lambda: False)
    kept, dropped = await ti._drop_pack_mirror_writes(list(pool), [], held=False)
    assert [t.__name__ for t in kept] == ["crm_list_records"]
    assert set(TOOLS) <= set(dropped)
    monkeypatch.setattr(ti, "_crm_modules_open", lambda: True)
    kept, dropped = await ti._drop_pack_mirror_writes(list(pool), [], held=False)
    assert {t.__name__ for t in kept} >= set(TOOLS) and not set(TOOLS) & set(dropped)


def test_a_run_that_holds_only_the_module_pack_closes_the_hand_off() -> None:
    assert tp._handoff_closed("crm-assistant", {tp.MODULES_PACK})
    assert not tp._handoff_closed("crm-assistant", set())


def test_the_dark_pack_stays_out_of_studio_and_of_the_studio_catalog() -> None:
    from acb_skills import skill_packs as skp

    assert tp.PACKS[tp.MODULES_PACK].quiet_on == ("studio",)
    assert tp.MODULES_PACK in skp.CHAT_TOOL_LEFT_OUT


# ── The pack is hidden from each list of families while the flag is off ─────


def _flags(monkeypatch, box, *, modules: bool, agents: bool) -> None:
    monkeypatch.setattr(box, "crm_modules_orgs", ORG if modules else "")
    monkeypatch.setattr(box, "agent_chat_start_orgs", ORG if agents else "", raising=False)


@pytest.mark.parametrize("modules", [False, True])
@pytest.mark.parametrize("agents", [False, True])
def test_hidden_packs_follows_each_flag_alone(box, monkeypatch, modules, agents) -> None:
    """The four mixes of the two flags. ``projects-agents`` is hidden exactly as on main."""
    _flags(monkeypatch, box, modules=modules, agents=agents)
    hidden = tp.hidden_packs(ORG)
    assert (tp.AGENTS_PACK in hidden) is (not agents)
    assert (tp.MODULES_PACK in hidden) is (not modules)
    on = tp.packs_on(ORG)
    assert (tp.AGENTS_PACK in on) is agents
    assert (tp.MODULES_PACK in on) is modules


def test_the_three_lists_do_not_name_the_pack_off_the_flag(box, monkeypatch) -> None:
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills.agent_registry_tools import switchable_families
    from orchestrator import tool_gap_path

    _flags(monkeypatch, box, modules=False, agents=False)
    token = bind_tenant(ORG)
    try:
        assert tp.MODULES_PACK not in switchable_families()
        assert tp.MODULES_PACK not in tool_gap_path.categories()
        monkeypatch.setattr(box, "crm_modules_orgs", ORG)
        assert tp.MODULES_PACK in switchable_families()
        assert tp.MODULES_PACK in tool_gap_path.categories()
    finally:
        release_tenant(token)


def test_the_skills_page_filters_with_hidden_packs() -> None:
    import inspect

    from gateway.routes import integrations_skills

    src = inspect.getsource(integrations_skills)
    assert "hidden_packs(user.organization_id)" in src and "not in hidden" in src


def test_an_admin_who_turns_crm_records_off_turns_this_pack_off() -> None:
    assert tp.FOLLOWS[tp.MODULES_PACK] == "crm-records"
    assert tp.MODULES_PACK in tp.with_followers({"crm-records"})


def test_the_cue_list_of_an_org_off_the_flag_has_no_line_of_the_pack(box, monkeypatch) -> None:
    """The prompt reads the catalog of ``packs_on``. Off the flag the line is not there, so the
    prompt is main's (the goldens hold the bytes). On the flag the line shows."""
    off = tp.catalog(sorted(tp.packs_on(ORG)))
    assert "crm-modules" not in off
    monkeypatch.setattr(box, "crm_modules_orgs", ORG)
    assert "- crm-modules: Load to make a module" in tp.catalog(sorted(tp.packs_on(ORG)))


def test_a_read_of_the_modules_does_not_happen_off_the_flag(box, monkeypatch) -> None:
    import asyncio

    import acb_skills.crm_tools as ct

    async def boom(*_a, **_k):
        raise AssertionError("an org off the flag must not read /crm/modules here")

    monkeypatch.setattr(ct, "_get", boom)
    assert asyncio.run(ct._own_module_rows()) == []
