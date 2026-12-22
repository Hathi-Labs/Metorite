"""The pack ``maps`` is dark (STU-MAPS MAPS-1b-i, task 6256, done-when 1).

With ``MAPS_ORGS`` off for the org, no tool, no pack and no word of the map card
reaches a turn. So the goldens of the split matrix, of the specialists and of the
tool search stay as main wrote them.

Mutations this file catches (R7):

* ``hidden_packs`` that drops the ``maps`` check ->
  ``test_an_org_off_the_flag_never_gets_the_pack``;
* a fault of the flag read that shows the pack ->
  ``test_a_fault_of_the_flag_hides_the_pack``;
* a golden row that names the pack or its tool ->
  ``test_no_golden_row_names_the_pack_or_its_tool``;
* the member's words that load it with the flag off ->
  ``test_the_words_load_nothing_with_the_flag_off``;
* a pack that a WhatsApp turn or a batch run holds ->
  ``test_a_read_only_turn_holds_no_map``;
* a ``TOOL_PACKS`` list that does not name ``maps`` keeps the map off after the flip
  of ``MAPS_ORGS``. A ``TOOL_PACKS`` line is OWNER-ONLY (``work_plan.md`` §6 D4), so
  the rule is pinned here: ``test_the_pack_list_must_name_the_pack``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from acb_common import get_settings
from acb_skills import tool_packs as tp

ORG = "0f0f0f0f-0000-4000-8000-0000000000b2"
GOLDEN = Path(__file__).parent / "golden"


@pytest.fixture
def box(monkeypatch: pytest.MonkeyPatch):
    s = get_settings()
    for name, value in (("tool_packs", "*"), ("tool_packs_orgs", "*"), ("maps_orgs", "")):
        monkeypatch.setattr(s, name, value, raising=False)
    return s


def test_an_org_off_the_flag_never_gets_the_pack(box, monkeypatch) -> None:
    assert tp.MAPS_PACK in tp.hidden_packs(ORG)
    assert tp.MAPS_PACK not in tp.packs_on(ORG)
    monkeypatch.setattr(box, "tool_packs", "projects,maps")
    assert tp.MAPS_PACK not in tp.packs_on(ORG)
    monkeypatch.setattr(box, "maps_orgs", "someone-else")
    assert tp.MAPS_PACK not in tp.packs_on(ORG)


def test_the_flag_turns_it_on(box, monkeypatch) -> None:
    monkeypatch.setattr(box, "maps_orgs", ORG)
    assert tp.MAPS_PACK not in tp.hidden_packs(ORG)
    assert tp.MAPS_PACK in tp.packs_on(ORG)
    assert tp.MAPS_PACK not in tp.packs_on("another-org")
    monkeypatch.setattr(box, "maps_orgs", "*")
    assert tp.MAPS_PACK in tp.packs_on(ORG)


def test_the_pack_list_must_name_the_pack(box, monkeypatch) -> None:
    monkeypatch.setattr(box, "maps_orgs", "*")
    monkeypatch.setattr(box, "tool_packs", "projects,crm-records")
    assert tp.MAPS_PACK not in tp.packs_on(ORG), "the pack follows no parent"
    monkeypatch.setattr(box, "tool_packs", "projects,crm-records,maps")
    assert tp.MAPS_PACK in tp.packs_on(ORG)


def test_a_fault_of_the_flag_hides_the_pack(box, monkeypatch) -> None:
    from acb_common import maps_flag

    def broken(org: object) -> bool:
        raise RuntimeError("settings")

    monkeypatch.setattr(maps_flag, "maps_on", broken)
    assert tp.MAPS_PACK in tp.hidden_packs(ORG)


def test_the_pack_changes_no_hand_off() -> None:
    assert tp.MAPS_PACK not in tp.owner_packs("org-admin")
    assert tp.PACKS[tp.MAPS_PACK].owner == "org-admin"
    assert tp.MAPS_PACK not in tp.FOLLOWS
    assert tp.PACKS[tp.MAPS_PACK].surface_slugs == ()


def test_a_read_only_turn_holds_no_map() -> None:
    assert tp.MAPS_PACK in tp.WEB_CHAT_PACKS


def test_no_golden_row_names_the_pack_or_its_tool() -> None:
    for name in ("studio_split_matrix.json", "specialists_retired_off.json", "tool_search_off.json"):
        text = (GOLDEN / name).read_text(encoding="utf-8")
        assert '"maps"' not in text and "show_map" not in text, name
    matrix = json.loads((GOLDEN / "studio_split_matrix.json").read_text(encoding="utf-8"))
    for column in ("main", "split"):
        for key, row in matrix[column].items():
            assert "maps" not in row["offered"] + row["via_loader"], (column, key)


def test_the_words_load_nothing_with_the_flag_off(box, monkeypatch) -> None:
    member = tp._member_part("sales@fracktal.in")
    words = "show our customers on a map"
    turn = tp.PackTurn(ORG, "chat-1", member, 1, (), words, True)
    assert tp.MAPS_PACK not in tp.choose(turn, allowed=tp.packs_on(ORG), base_tools=56).slugs
    monkeypatch.setattr(box, "maps_orgs", ORG)
    assert tp.MAPS_PACK in tp.choose(turn, allowed=tp.packs_on(ORG), base_tools=56).slugs


@pytest.mark.parametrize("words", (
    "today's field staff by circle on an India map",
    "map of India with our circles",
    "draw india map",
))
def test_the_india_words_follow_the_flag(box, monkeypatch, words: str) -> None:
    """Task 6440: a map of India loads the pack only for an org on MAPS_ORGS."""
    member = tp._member_part("sales@fracktal.in")
    turn = tp.PackTurn(ORG, "chat-1", member, 1, (), words, True)
    assert tp.MAPS_PACK not in tp.choose(turn, allowed=tp.packs_on(ORG), base_tools=56).slugs
    monkeypatch.setattr(box, "maps_orgs", ORG)
    assert tp.MAPS_PACK in tp.choose(turn, allowed=tp.packs_on(ORG), base_tools=56).slugs


def test_the_pack_stays_out_of_studio_and_of_the_studio_catalog() -> None:
    from acb_skills import skill_packs as skp

    assert tp.PACKS[tp.MAPS_PACK].quiet_on == ("studio",)
    assert "org-admin" not in skp.CHAT_TOOL_OWNERS


# ── map_route is dark behind MAPS_ROUTE_ORGS (STU-MAPS MAPS-2 slice B, task 6297, done-when 1) ──────


def _tools() -> list:
    from acb_skills.map_tools import MAP_TOOLS

    # ``map_place`` has its own cases at the end of this file.
    return [t for t in MAP_TOOLS if t.__name__ != "map_place"]


async def _filtered(monkeypatch, *, maps: str, route: str, org: str | None = ORG):
    from orchestrator import _tool_injection as ti

    s = get_settings()
    monkeypatch.setattr(s, "maps_orgs", maps, raising=False)
    monkeypatch.setattr(s, "maps_route_orgs", route, raising=False)
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: org)
    tools = _tools()
    kept, dropped = await ti._drop_pack_route_unless_on(tools, [])
    return [ti._tool_name(t) for t in kept], dropped


async def test_the_route_tool_is_dropped_off_the_route_flag(monkeypatch) -> None:
    kept, dropped = await _filtered(monkeypatch, maps=ORG, route="")
    assert kept == ["show_map"] and dropped == ["map_route"]
    kept, dropped = await _filtered(monkeypatch, maps=ORG, route="someone-else")
    assert "map_route" not in kept and dropped == ["map_route"]


async def test_the_route_tool_needs_the_tiles_too(monkeypatch) -> None:
    kept, dropped = await _filtered(monkeypatch, maps="", route=ORG)
    assert "map_route" not in kept and dropped == ["map_route"]


async def test_the_flag_turns_the_route_tool_on(monkeypatch) -> None:
    kept, dropped = await _filtered(monkeypatch, maps=ORG, route=ORG)
    assert kept == ["show_map", "map_route"] and dropped == []
    kept, _ = await _filtered(monkeypatch, maps="*", route="*")
    assert "map_route" in kept


async def test_a_run_with_no_org_or_a_fault_drops_the_route_tool(monkeypatch) -> None:
    from acb_common import maps_flag

    kept, _ = await _filtered(monkeypatch, maps="*", route="*", org=None)
    assert "map_route" not in kept

    def broken(org: object) -> bool:
        raise RuntimeError("settings")

    monkeypatch.setattr(maps_flag, "route_on", broken)
    kept, _ = await _filtered(monkeypatch, maps="*", route="*")
    assert "map_route" not in kept


def test_the_org_admin_owner_runs_the_filter() -> None:
    from orchestrator import _tool_injection as ti

    assert ti._PACK_OWNER_FILTERS["org-admin"] is ti._drop_pack_route_unless_on


# ── map_place is dark behind MAPS_PLACE_ORGS (STU-MAPS MAPS-3a, task 6251, done-when 1) ─────────────


async def _names(monkeypatch, *, maps: str, route: str, place: str, org: str | None = ORG):
    from acb_skills.map_tools import MAP_TOOLS
    from orchestrator import _tool_injection as ti

    for name, value in (("maps_orgs", maps), ("maps_route_orgs", route), ("maps_place_orgs", place), ("crm_map_orgs", "")):
        monkeypatch.setattr(get_settings(), name, value, raising=False)
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: org)
    kept, dropped = await ti._PACK_OWNER_FILTERS["org-admin"](list(MAP_TOOLS), ["before"])
    return [ti._tool_name(t) for t in kept], dropped


@pytest.mark.parametrize(("flags", "kept"), [
    ({"maps": ORG, "route": "", "place": ""}, ["show_map"]),
    ({"maps": ORG, "route": ORG, "place": ""}, ["show_map", "map_route"]),
    ({"maps": ORG, "route": "", "place": ORG}, ["show_map", "map_place"]),
    ({"maps": ORG, "route": "*", "place": "*"}, ["show_map", "map_route", "map_place"]),
    ({"maps": "", "route": ORG, "place": ORG}, ["show_map"]),
    ({"maps": ORG, "route": "", "place": "someone-else"}, ["show_map"]),
    ({"maps": "*", "route": "*", "place": "*", "org": None}, ["show_map"]),
])
async def test_each_map_tool_follows_its_own_flag(monkeypatch, flags, kept) -> None:
    """The one filter of the owner holds both tools. Mutation: keep ``map_place`` off its flag,
    or let one flag drop both tools -> red."""
    got, dropped = await _names(monkeypatch, **flags)
    assert got == kept
    assert dropped == ["before", *(n for n in ("map_route", "map_place") if n not in kept)]


async def test_a_fault_of_the_place_flag_drops_the_place_tool(monkeypatch) -> None:
    from acb_common import maps_flag

    def broken(org: object) -> bool:
        raise RuntimeError("settings")

    monkeypatch.setattr(maps_flag, "place_on", broken)
    got, _ = await _names(monkeypatch, maps="*", route="*", place="*")
    assert got == ["show_map", "map_route"]


def test_the_other_map_tools_say_no_word_of_the_place_form() -> None:
    """An org off the flag reads the schema of main: the signature and the docstring of ``show_map`` and
    ``map_route`` teach no place name. Only ``map_place`` teaches it. Mutation: teach it there -> red."""
    import inspect

    from acb_skills import map_tools as mt

    assert list(inspect.signature(mt.show_map).parameters) == ["markers", "title", "basemap", "regions", "source"]
    assert list(inspect.signature(mt.map_route).parameters) == ["from_point", "to_point", "stops", "mode"]
    for tool in (mt.show_map, mt.map_route):
        assert '"place"' not in (tool.__doc__ or "") and "map_place" not in (tool.__doc__ or "")
    assert '{"place": "Pune"}' in (mt.map_place.__doc__ or "")
    assert "map_place" not in tp.PACKS[tp.MAPS_PACK].when + tp.PACKS[tp.MAPS_PACK].rules
