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


def test_the_pack_stays_out_of_studio_and_of_the_studio_catalog() -> None:
    from acb_skills import skill_packs as skp

    assert tp.PACKS[tp.MAPS_PACK].quiet_on == ("studio",)
    assert "org-admin" not in skp.CHAT_TOOL_OWNERS
