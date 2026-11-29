"""Task 3952 (CRM-M2f, CRM-M2i): the chat edits the forms of a Native CRM and
the lead conversion map, each write on one card.

The tools are ``crm_field_layout``, ``crm_edit_field``, ``crm_retire_field``,
``crm_edit_field_section``, ``crm_delete_field_section``, ``crm_order_fields``,
``crm_conversion_mapping`` and ``crm_map_conversion_field`` of
``apps/agents/agent-crm/agents.py``. The transport guard of the list is held
by ``test_crm_agent.py``, and the card properties of each write by
``test_crm_agent_write.py``. This file holds what each tool does: the route,
the body, the words on the card, and each refusal that comes before the card.
``test_crm_studio_tools_r8.py`` holds the card row against the written row.

Mutations this file catches (R7):

* a key or an id from the model in a path -> ``test_a_change_patches_the_key_of_the_read``;
* a studio state that the route refuses reaches the card ->
  ``test_a_state_that_the_route_refuses_is_refused_before_the_card``;
* a required field that no member can fill reaches the card ->
  ``test_a_required_field_that_no_member_can_fill_is_refused``;
* an option that the PATCH leaves out -> ``test_new_options_keep_every_old_option``;
* an order that leaves out a field or a section ->
  ``test_an_order_that_is_not_the_whole_form_is_refused``;
* a form or a map that changed after the card ->
  ``test_a_form_that_changed_after_the_card_is_not_written`` and
  ``test_a_map_that_changed_after_the_card_is_not_written``;
* a PUT of the map that drops another cell -> ``test_a_map_change_keeps_every_other_cell``.

Hermetic: no gateway, no database, no network.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.unit import _crm_studio_fakes as sf
from tests.unit._crm_agent_fakes import approve, deny, fake_gateway, load_agent_module, writes

_M = load_agent_module("crm_assistant_studio_tools")

_USER = "admin@fracktal.in"


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")
    sf.reset()


def _responder(call: dict) -> Any:
    if call["method"] == "GET" and call["path"] == "/crm/mode":
        return {"mode": sf.STATE["mode"]}
    found = sf.studio_answer(call)
    if found is sf.NOT_STUDIO:
        raise AssertionError(f"a tool reached an unexpected route: {call['method']} {call['path']}")
    return found


def _gateway(monkeypatch: pytest.MonkeyPatch, responder: Any = _responder) -> list[dict]:
    return fake_gateway(_M, monkeypatch, responder, user=_USER)


def _text(card: dict) -> str:
    return " · ".join(str(card.get(k) or "") for k in ("title", "detail", "context"))


def _sent(calls: list[dict]) -> list[tuple[str, str, Any]]:
    return [(c["method"], c["path"], c["json"]) for c in writes(calls)]


def test_the_type_words_are_the_types_of_the_route() -> None:
    """The chat refuses a type before the card, so its list must be the
    route's. Mutation: drop a type from one side -> red."""
    field_studio = pytest.importorskip("gateway.routes.crm.field_studio")
    assert field_studio.FIELD_TYPES == _M._STUDIO_TYPES
    assert (field_studio.LABEL_MAX, field_studio.OPTION_LABEL_MAX, field_studio.HELP_MAX) == (
        _M._STUDIO_LABEL_MAX, _M._STUDIO_OPTION_MAX, _M._STUDIO_HELP_MAX)
    assert frozenset({"order", "layout", "restore"}) == field_studio.ROUTE_WORDS


# ── crm_field_layout ────────────────────────────────────────────────────────


async def test_the_layout_read_lists_each_section_and_field_in_order(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    out = await _M.crm_field_layout("deal")
    assert [(c["method"], c["path"], c["params"]) for c in calls] == [
        ("GET", "/crm/fields/deals", {"layout": 1})]
    lines = out.splitlines()
    assert lines[1:] == [
        "section «Main»:",
        "  • «Deal name» (text, required, standard)",
        "  • «Amount» (currency, standard)",
        "section «More»:",
        "  • «Region» (select)",
        "  • «Old code» (text, retired)",
        "no section:",
        "  • «Next note» (text)",
    ]


async def test_the_layout_read_says_when_the_member_cannot_change_it(monkeypatch) -> None:
    sf.STATE["admin"] = False
    _gateway(monkeypatch)
    assert "You cannot change this form here" in await _M.crm_field_layout("deals")


# ── crm_edit_field ──────────────────────────────────────────────────────────


async def test_an_add_posts_the_body_that_its_card_shows(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field(
        "deals", "add", "Tier", field_type="select", options=["Gold", "Silver"],
        required=True, section="main", help_text="The  service tier")
    assert _sent(calls) == [("POST", "/crm/fields/deals", {
        "label": "Tier", "type": "select", "required": True, "visible": True,
        "options": [{"label": "Gold"}, {"label": "Silver"}],
        "help_text": "The service tier", "section_id": sf.SEC_MAIN})]
    text = _text(cards[0])
    assert cards[0]["title"] == "Add the deal field «Tier»?"
    for line in ("options: «Gold», «Silver»", "Section: «Main»", "Required: yes",
                 "Shown: yes", "Help text: «The service tier»", "no row of a field change"):
        assert line in text, line
    assert cards[0]["close_on_steer"] is True and "non_interactive_default" not in cards[0]
    assert out.startswith("Added the deal field «Tier».")


async def test_a_lookup_names_its_record_type(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_edit_field("deals", "add", "Partner", field_type="lookup",
                            lookup_target="company")
    assert _sent(calls)[0][2]["lookup_target"] == "organizations"
    assert "Links to: Organization" in cards[0]["context"]


@pytest.mark.parametrize(("kwargs", "words"), [
    ({"label": "region"}, "has a field called «region» already"),
    ({"label": "Tier", "field_type": "colour"}, "is not a type of a field"),
    ({"label": "Tier", "options": ["Gold"]}, "Only a picklist or a multi-select has options"),
    ({"label": "Tier", "field_type": "lookup"}, "needs the record type"),
    ({"label": "Tier", "lookup_target": "deals"}, "Only a lookup field links"),
    ({"label": "Tier", "section": "Billing"}, "no section called «Billing»"),
    ({"label": "x" * 81}, "at most 80 characters"),
    ({"label": "Tier", "help_text": "h" * 501}, "at most 500 characters"),
    ({"label": "Tier", "field_type": "select", "options": ["Gold", "gold"]},
     "has the option «gold» already"),
])
async def test_an_add_that_the_route_refuses_is_refused_before_the_card(
    kwargs: dict, words: str, monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field("deals", "add", **kwargs)
    assert words in out and "nothing was" in out.lower(), out
    assert cards == [] and writes(calls) == []


@pytest.mark.parametrize(("act", "kwargs"), [
    ("add", {"label": "Tier", "required": True, "hidden": True}),
    ("add", {"label": "Tier", "field_type": "select", "required": True}),
    ("change", {"label": "Next note", "required": True, "hidden": True}),
])
async def test_a_required_field_that_no_member_can_fill_is_refused(
    act: str, kwargs: dict, monkeypatch,
) -> None:
    """``field_studio.check_fillable`` gives 422 for both shapes."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field("deals", act, **kwargs)
    assert "no member could fill it" in out, out
    assert cards == [] and writes(calls) == []


async def test_a_change_patches_the_key_of_the_read(monkeypatch) -> None:
    """The model names the field. The key in the path comes from the read."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field("deals", "change", "next  NOTE", new_label="Next step",
                                  hidden=True, section="More")
    assert _sent(calls) == [("PATCH", "/crm/fields/deals/next_note", {
        "label": "Next step", "visible": False, "section_id": sf.SEC_MORE})]
    text = _text(cards[0])
    assert cards[0]["title"] == "Change the deal field «Next note»?"
    for line in ("Name: «Next note» → «Next step»", "Shown: yes → no",
                 "Section: no section → «More»"):
        assert line in text, line
    assert out.startswith("Changed the deal field «Next note»:")


async def test_new_options_keep_every_old_option(monkeypatch) -> None:
    """The route refuses a list that leaves out an option, a retired one too."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_edit_field("deals", "change", "Region", options=["East"])
    assert _sent(calls)[0][2] == {"options": [
        {"label": "North", "value": "north"},
        {"label": "South", "value": "south", "retired": True},
        {"label": "East"}]}
    assert "New options: «East»" in cards[0]["context"]


async def test_a_standard_field_takes_a_name_a_section_and_shown_only(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field("deals", "change", "Amount", required=True)
    assert "is a standard field" in out and cards == [] and writes(calls) == []
    out = await _M.crm_edit_field("deals", "change", "Deal name", hidden=True)
    assert "is required, so it stays shown" in out and cards == []
    await _M.crm_edit_field("deals", "change", "Amount", new_label="Value")
    assert _sent(calls) == [("PATCH", "/crm/fields/deals/amount", {"label": "Value"})]


@pytest.mark.parametrize(("args", "kwargs", "words"), [
    (("Old code",), {"required": True}, "is retired"),
    (("Region",), {"field_type": "multiselect"}, "does not change the type"),
    (("Ghost",), {"required": True}, "no field called «Ghost»"),
    (("Region",), {"new_label": "Amount"}, "Another deal field is called «Amount»"),
    (("Region",), {"required": False}, "has those values already"),
    (("Next note",), {"options": ["A"]}, "is no picklist"),
])
async def test_a_change_that_cannot_be_written_is_refused_before_the_card(
    args: tuple, kwargs: dict, words: str, monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field("deals", "change", *args, **kwargs)
    assert words in out, out
    assert cards == [] and writes(calls) == []


async def test_two_fields_of_one_name_are_a_question(monkeypatch) -> None:
    def twice(call: dict) -> Any:
        found = _responder(call)
        if isinstance(found, dict) and "fields" in found and "sections" in found:
            found["fields"].append({**found["fields"][2], "key": "region_2"})
        return found

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, twice)
    out = await _M.crm_edit_field("deals", "change", "Region", required=True)
    assert "matches more than one deal field" in out
    assert cards == [] and writes(calls) == []


@pytest.mark.parametrize(("state", "words"), [
    ({"studio": False}, "The Field studio is off"),
    ({"admin": False}, "Only a CRM admin"),
    ({"mode": "mirror"}, "In Mirror mode Zoho owns the fields"),
])
@pytest.mark.parametrize("call", [
    lambda: _M.crm_edit_field("deals", "change", "Region", required=True),
    lambda: _M.crm_retire_field("deals", "Region"),
    lambda: _M.crm_edit_field_section("deals", "add", "Billing"),
    lambda: _M.crm_delete_field_section("deals", "More"),
    lambda: _M.crm_order_fields("deals", []),
])
async def test_a_state_that_the_route_refuses_is_refused_before_the_card(
    state: dict, words: str, call: Any, monkeypatch,
) -> None:
    """The route gives 404, 403 or 409. The read of the layout says which."""
    sf.STATE.update(state)
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await call()
    assert out.startswith(words) and "Nothing was changed" in out, out
    assert cards == [] and writes(calls) == []


async def test_a_declined_change_writes_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field("deals", "change", "Region", required=True)
    assert writes(calls) == [] and "did not change" in out


async def test_an_edit_tool_names_the_retire_tool(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field("deals", "retire", "Region")
    assert "crm_retire_field" in out and calls == []


# ── crm_retire_field ────────────────────────────────────────────────────────


async def test_a_retire_says_what_records_keep_and_sends_one_delete(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_retire_field("deals", "region")
    assert _sent(calls) == [("DELETE", "/crm/fields/deals/region", None)]
    text = _text(cards[0])
    assert cards[0]["title"] == "Retire the deal field «Region»?"
    for line in ("Values: each record keeps its value of it",
                 "A saved view that filters on it skips that filter",
                 "Conversion: a lead conversion copies no value to it or from it",
                 "Restore: CRM settings can restore it, with its values",
                 "Change history keeps no row of a retire"):
        assert line in text, line
    assert out.startswith("Retired the deal field «Region».")


@pytest.mark.parametrize(("name", "words"), [
    ("Amount", "is a standard field, so it cannot be retired"),
    ("Old code", "is retired already"),
    ("Ghost", "no field called «Ghost»"),
])
async def test_a_retire_that_cannot_be_written_is_refused(name: str, words: str, monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_retire_field("deals", name)
    assert words in out and cards == [] and writes(calls) == []


# ── crm_edit_field_section and crm_delete_field_section ─────────────────────


async def test_a_section_add_and_a_rename(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_edit_field_section("contacts", "add", "Billing")
    await _M.crm_edit_field_section("contacts", "rename", "more", new_label="Extra")
    assert _sent(calls) == [
        ("POST", "/crm/field-sections/contacts", {"label": "Billing"}),
        ("PATCH", f"/crm/field-sections/contacts/{sf.SEC_MORE}", {"label": "Extra"}),
    ]
    assert cards[0]["title"] == "Add the section «Billing» to the contact form?"
    assert "Name: «More» → «Extra»" in cards[1]["context"]


@pytest.mark.parametrize(("act", "name", "new", "words"), [
    ("add", "main", None, "has a section called «main» already"),
    ("rename", "More", "Main", "is called «Main» already"),
    ("rename", "Ghost", "X", "no section called «Ghost»"),
    ("rename", "More", "More", "has that name already"),
    ("delete", "More", None, "crm_delete_field_section"),
])
async def test_a_section_edit_that_cannot_be_written_is_refused(
    act: str, name: str, new: Any, words: str, monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field_section("deals", act, name, new_label=new)
    assert words in out and cards == [] and writes(calls) == []


async def test_a_section_delete_names_each_field_that_moves(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_delete_field_section("deals", "More")
    assert _sent(calls) == [("DELETE", f"/crm/field-sections/deals/{sf.SEC_MORE}", None)]
    assert ("Fields: 2 move to no section, and keep their values: «Region», "
            "«Old code» (retired)") in cards[0]["context"]
    assert "no Undo" in cards[0]["context"]
    assert out.startswith("Deleted the section «More» of the deal form. 2 fields")


# ── crm_order_fields ────────────────────────────────────────────────────────

_ORDER = [
    {"section": "More", "fields": ["Region"]},
    {"section": "Main", "fields": ["Amount", "Deal name"]},
    {"section": "none", "fields": ["Next note"]},
]


async def test_an_order_puts_each_section_and_field_in_the_new_order(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_order_fields("deals", _ORDER)
    assert _sent(calls) == [("PUT", "/crm/field-layout/deals", {
        "sections": [sf.SEC_MORE, sf.SEC_MAIN],
        "fields": [
            {"key": "region", "section_id": sf.SEC_MORE},
            {"key": "amount", "section_id": sf.SEC_MAIN},
            {"key": "name", "section_id": sf.SEC_MAIN},
            {"key": "next_note", "section_id": None},
        ]})]
    text = cards[0]["context"]
    for line in ("Section 1: «More»: «Region»", "Section 2: «Main»: «Amount» → «Deal name»",
                 "Section 3: no section: «Next note»", "no Undo"):
        assert line in text, line
    assert out.startswith("The deal form is in the new order.")
    # The read before the card and the read after the click.
    assert [c["method"] for c in calls] == ["GET", "GET", "PUT"]


async def test_a_field_can_move_to_another_section(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_order_fields("deals", [
        {"section": "Main", "fields": ["Deal name", "Amount", "Next note"]},
        {"section": "More", "fields": ["Region"]}])
    assert _sent(calls)[0][2]["fields"][2] == {"key": "next_note", "section_id": sf.SEC_MAIN}


@pytest.mark.parametrize(("groups", "words"), [
    ([{"section": "Main", "fields": ["Deal name", "Amount"]},
      {"section": "More", "fields": ["Region"]}], "leaves out «Next note»"),
    ([{"section": "Main", "fields": ["Deal name", "Amount", "Region", "Next note"]}],
     "leaves out the section «More»"),
    ([{"section": "Main", "fields": ["Deal name", "Amount", "Old code"]}], "is retired"),
    ([{"section": "Main", "fields": ["Deal name", "Deal name"]}], "two times"),
    ([{"section": "Main", "fields": []}, {"section": "main", "fields": []}], "two times"),
    ([{"section": "Billing", "fields": []}], "no section called «Billing»"),
    ("Main, More", "Give groups as a list"),
    ([{"section": "Main", "fields": ["Deal name", "Amount"]},
      {"section": "More", "fields": ["Region"]},
      {"section": "none", "fields": ["Next note"]}], "in that order already"),
])
async def test_an_order_that_is_not_the_whole_form_is_refused(
    groups: Any, words: str, monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_order_fields("deals", groups)
    assert words in out and "nothing was changed" in out.lower(), out
    assert cards == [] and writes(calls) == []


async def test_a_form_that_changed_after_the_card_is_not_written(monkeypatch) -> None:
    """Another admin adds a field between the card and the click."""
    reads = {"n": 0}

    def moving(call: dict) -> Any:
        found = _responder(call)
        if call["method"] == "GET" and isinstance(found, dict) and "sections" in found:
            reads["n"] += 1
            if reads["n"] > 1:
                found["fields"].append({**found["fields"][3], "key": "new_one", "label": "New"})
        return found

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, moving)
    out = await _M.crm_order_fields("deals", _ORDER)
    assert len(cards) == 1 and writes(calls) == []
    assert "changed after the card was shown, so nothing was written" in out


# ── crm_conversion_mapping and crm_map_conversion_field ─────────────────────


async def test_the_map_read_names_each_cell(monkeypatch) -> None:
    _gateway(monkeypatch)
    out = await _M.crm_conversion_mapping()
    nothing = "auto, nothing (no free field with the same key and a type that fits)"
    assert (f"• «Region» («select»): Contact → auto, «Region»; Organization → {nothing}; "
            "Deal → «Deal region»") in out
    assert f"• «Score» («number»): Contact → {nothing}" in out
    # A same-key field that auto skips is no "field with the same key" claim.
    assert "no field with the same key" not in out
    assert "Deal → nothing (skipped)" in out


async def test_a_map_change_keeps_every_other_cell(monkeypatch) -> None:
    """The route writes the whole map. Each other cell goes back as it is,
    and an auto cell sends no row."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_map_conversion_field("region", "deals", "zone")
    assert _sent(calls) == [("PUT", "/crm/conversion-mapping", {"rows": [
        {"source_key": "region", "target_entity": "deal", "target_key": "zone"},
        {"source_key": "score", "target_entity": "deal", "skip": True},
    ]})]
    text = cards[0]["context"]
    for line in ("Now: «Deal region»", "New: «Zone»", "Records: no record changes now",
                 "Retired fields: the write forgets what each retired lead field fills",
                 "The next lead conversion follows the new map"):
        assert line in text, line
    assert cards[0]["title"] == "Change what «Region» fills in a Deal?"
    assert out.startswith("«Region» now fills, in a Deal:")
    assert [c["method"] for c in calls] == ["GET", "GET", "PUT"]


async def test_a_map_change_to_auto_and_to_skip(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_map_conversion_field("Region", "deal", "auto")
    await _M.crm_map_conversion_field("Score", "contact", "skip")
    first, second = (c[2]["rows"] for c in _sent(calls))
    assert first == [{"source_key": "score", "target_entity": "deal", "skip": True}]
    assert {"source_key": "score", "target_entity": "contact", "skip": True} in second


async def test_a_new_explicit_target_names_the_auto_cell_that_it_stops(monkeypatch) -> None:
    """Auto never takes a field that an explicit row names, so the card says
    what the other cell loses."""
    def fits(call: dict) -> Any:
        found = _responder(call)
        if call["path"] == "/crm/conversion-mapping":
            found["fields"][1]["mapping"]["contact"]["choices"] = ["c_score", "region"]
        return found

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, fits)
    await _M.crm_map_conversion_field("Score", "contact", "Region")
    assert "Other cells: «Region» stops filling «Region» by auto" in cards[0]["context"]
    assert {"source_key": "score", "target_entity": "contact",
            "target_key": "region"} in _sent(calls)[0][2]["rows"]


@pytest.mark.parametrize(("args", "words"), [
    (("Ghost", "deal", "Zone"), "No custom lead field is called «Ghost»"),
    (("Region", "deal", "Deal score"), "cannot take a value of «Region»"),
    (("Region", "deal", "Old zone"), "is retired of the Deal"),
    (("Region", "deal", "Nope"), "is no field of the Deal"),
    (("Score", "deal", "Deal region"), "cannot take a value"),
    (("Region", "deal", "Deal region"), "that way already"),
    (("Region", "contact", "auto"), "that way already"),
])
async def test_a_map_change_that_the_route_refuses_is_refused_before_the_card(
    args: tuple, words: str, monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_map_conversion_field(*args)
    assert words in out, out
    assert cards == [] and writes(calls) == []


async def test_a_target_that_another_lead_field_names_is_refused(monkeypatch) -> None:
    """A target takes one explicit row (422 ``mapping_target_twice``)."""
    def taken(call: dict) -> Any:
        found = _responder(call)
        if call["path"] == "/crm/conversion-mapping":
            found["fields"][1]["mapping"]["deal"] = {
                "target_key": None, "reason": "auto", "problem": None,
                "choices": ["deal_score", "deal_region"]}
        return found

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, taken)
    out = await _M.crm_map_conversion_field("Score", "deal", "Deal region")
    assert "takes one lead field only, and «Region» fills it already" in out
    assert cards == [] and writes(calls) == []


async def test_an_unknown_target_entity_sends_no_request(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    with pytest.raises(RuntimeError, match="Unknown target"):
        await _M.crm_map_conversion_field("Region", "invoice", "Zone")
    assert calls == []


async def test_a_map_that_changed_after_the_card_is_not_written(monkeypatch) -> None:
    reads = {"n": 0}

    def moving(call: dict) -> Any:
        found = _responder(call)
        if call["path"] == "/crm/conversion-mapping" and call["method"] == "GET":
            reads["n"] += 1
            if reads["n"] > 1:
                found["fields"][1]["mapping"]["contact"] = {
                    "target_key": "c_score", "reason": "explicit", "problem": None,
                    "choices": ["c_score"]}
        return found

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, moving)
    out = await _M.crm_map_conversion_field("Region", "deal", "Zone")
    assert len(cards) == 1 and writes(calls) == []
    assert "lead conversion map changed after the card" in out


async def test_a_declined_map_change_writes_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_map_conversion_field("Region", "deal", "Zone")
    assert writes(calls) == [] and "did not change" in out


# ── Fix round (task 3952 review) ────────────────────────────────────────────


async def test_a_field_that_changed_after_the_card_is_not_patched(monkeypatch) -> None:
    """The PATCH of a new option sends the option list of the first read. An
    option that another admin retires while the card is open would come
    back. Mutation: drop the second read -> a PATCH -> red."""
    reads = {"n": 0}

    def moving(call: dict) -> Any:
        found = _responder(call)
        if call["method"] == "GET" and isinstance(found, dict) and "sections" in found:
            reads["n"] += 1
            if reads["n"] > 1:
                found["fields"][2]["options"][0]["retired"] = True
        return found

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, moving)
    out = await _M.crm_edit_field("deals", "change", "Region", options=["East"])
    assert len(cards) == 1 and writes(calls) == []
    assert "changed after the card was shown, so nothing was written" in out
    assert reads["n"] == 2


async def test_an_unchanged_field_is_patched_after_the_second_read(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_edit_field("deals", "change", "Region", required=True)
    assert [c["method"] for c in calls] == ["GET", "GET", "PATCH"]


async def test_two_retired_fields_of_one_name_say_they_are_retired(monkeypatch) -> None:
    def twice(call: dict) -> Any:
        found = _responder(call)
        if isinstance(found, dict) and "sections" in found:
            found["fields"].append({**found["fields"][4], "key": "old_code_2"})
        return found

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, twice)
    for call in (lambda: _M.crm_edit_field("deals", "change", "Old code", required=True),
                 lambda: _M.crm_retire_field("deals", "Old code")):
        out = await call()
        assert "Each deal field called «Old code» is retired" in out, out
        assert "has no field called" not in out
    assert cards == [] and writes(calls) == []


@pytest.mark.parametrize("call", [
    lambda: _M.crm_edit_field("deals", "change", "Region", required=True),
    lambda: _M.crm_retire_field("deals", "Region"),
])
async def test_a_server_key_that_no_path_takes_is_refused_before_the_card(
    call: Any, monkeypatch,
) -> None:
    def odd(c: dict) -> Any:
        found = _responder(c)
        if isinstance(found, dict) and "sections" in found:
            found["fields"][2]["key"] = "re/../gion"
        return found

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, odd)
    # A GatewayRefusal: the registered tool answers it as text.
    with pytest.raises(RuntimeError, match="field key that the chat cannot use"):
        await call()
    assert cards == [] and writes(calls) == []


async def test_a_lead_retire_says_that_a_later_map_change_forgets_it(monkeypatch) -> None:
    cards = approve(monkeypatch)
    _gateway(monkeypatch)
    await _M.crm_retire_field("leads", "Region")
    await _M.crm_retire_field("deals", "Region")
    assert "Map: a later change of the lead conversion map forgets what it fills" in (
        cards[0]["context"])
    assert "Map:" not in cards[1]["context"]


@pytest.mark.parametrize(("act", "name", "new"), [
    ("add", "None", None), ("add", "no  section", None), ("add", "-", None),
    ("rename", "More", "none"),
])
async def test_a_section_never_takes_the_word_for_no_section(
    act: str, name: str, new: Any, monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_edit_field_section("deals", act, name, new_label=new)
    assert "is the word for no section" in out
    assert cards == [] and calls == []


def _with_none_section(call: dict) -> Any:
    """The deal form, with its section More called None."""
    found = _responder(call)
    if isinstance(found, dict) and "sections" in found:
        found["sections"][1]["label"] = "None"
    return found


async def test_a_real_section_called_none_wins_over_the_word(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_none_section)
    await _M.crm_edit_field("deals", "change", "Next note", section="none")
    await _M.crm_edit_field("deals", "change", "Region", section="")
    assert [c[2] for c in _sent(calls)] == [
        {"section_id": sf.SEC_MORE}, {"section_id": None}]


async def test_an_order_names_a_real_section_called_none(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_none_section)
    await _M.crm_order_fields("deals", [
        {"section": "None", "fields": ["Region"]},
        {"section": "Main", "fields": ["Deal name", "Amount"]},
        {"section": "", "fields": ["Next note"]}])
    body = _sent(calls)[0][2]
    assert body["sections"] == [sf.SEC_MORE, sf.SEC_MAIN]
    assert body["fields"][-1] == {"key": "next_note", "section_id": None}
