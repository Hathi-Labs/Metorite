"""The Studio manifest validator refuses what ai_studio.md section 3.7 lists (STU-A2).

Each refusal has one test. It asserts a JSON path and one sentence of at most
25 words. ``studio_manifest.py`` is the fence's owner (R7).
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import time
import uuid
from pathlib import Path

import pytest
from acb_common.app_manifests import STUDIO_LIST_COLUMNS
from acb_common.studio_manifest import (
    BLOCKS,
    FIELD_TYPES,
    LAYOUTS,
    MAX_FORM_STEPS,
    MAX_STEP_TITLE,
    NAV_ICONS,
    PRESET_REGIONS,
    REGION_NAMES,
    RESERVED_BLOCKS,
    SOURCE_NOT_A_READ,
    Manifest,
    ManifestError,
    outside_reads,
    parse_uses,
    validate_manifest,
)

SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "packages/acb_common/acb_common/studio_manifest.schema.json"
)

EXAMPLE: dict = {
    "studio": 1,
    "id": "field-visits",
    "name": "Field visits",
    "purpose": "Plan, run and close customer site visits.",
    "team": "service",
    "connections": ["mcp:tally"],
    "objects": [
        {
            "name": "visit",
            "fields": [
                {"key": "customer", "type": "relation", "to": "crm.account", "required": True},
                {"key": "engineer", "type": "person"},
                {"key": "when", "type": "datetime"},
                {"key": "status", "type": "select", "options": ["planned", "on site", "done"]},
                {"key": "site", "type": "geo"},
                {"key": "photos", "type": "file", "many": True},
            ],
        }
    ],
    "actions": [
        {"id": "close_visit", "uses": "object:visit.update", "set": {"status": "done"}},
        {"id": "log_visit", "uses": "crm.log_activity"},
    ],
    "views": [
        {
            "id": "board",
            "block": "board",
            "source": {"object": "visit"},
            "group_by": "status",
            "card": {"title": "customer", "meta": ["engineer", "when"]},
        },
        {"id": "week", "block": "calendar", "source": {"object": "visit"}, "start": "when"},
        {
            "id": "check_in",
            "block": "form",
            "object": "visit",
            "fields": ["status", "photos"],
            "submit": "close_visit",
        },
    ],
    "workflows": [
        {
            "id": "after_visit",
            "trigger": {"record": "visit", "when": {"status": "done"}},
            "graph": "workflows/after_visit.json",
        }
    ],
    "skill": {
        "description": "Use for site visits: plan one, find one, check in, close one.",
        "instructions": "Ask which customer first. Show the board card. Close a visit only on the member's card.",
        "actions": ["object:visit.create", "close_visit"],
        "cards": ["board", "check_in"],
    },
    "shell": {
        "jobs": [{"verb": "Check in to a visit", "view": "check_in"}],
        "needs": [{"object": "visit", "where": {"engineer": "$me", "status": "planned"}}],
        "search": ["visit"],
    },
}

CATALOG = {"crm.log_activity": "B"}


def doc(**patch) -> dict:
    d = copy.deepcopy(EXAMPLE)
    d.update(patch)
    return d


_TOKENS = set(FIELD_TYPES) | set(BLOCKS)


def words(msg: str) -> int:
    """Count the words of a message. The echo tail and the allowed-token list do not count."""
    head = msg.partition(" Got `")[0]
    return len([w for w in head.split() if w.strip(",.") not in _TOKENS])


def one(d: dict, path: str, *, catalog=None, contains: str = "") -> ManifestError:
    """Assert exactly one error at ``path``, a sentence of at most 25 words."""
    errs = [e for e in validate_manifest(d, catalog=catalog) if e.path == path]
    assert len(errs) == 1, validate_manifest(d, catalog=catalog)
    msg = errs[0].message
    assert words(msg) <= 25, msg
    assert contains in msg, msg
    return errs[0]


def test_example_is_valid_without_a_catalog():
    assert validate_manifest(EXAMPLE) == []


def test_example_is_valid_with_a_catalog():
    assert validate_manifest(EXAMPLE, catalog=CATALOG) == []


def test_not_an_object():
    one_err = validate_manifest([])
    assert [e.path for e in one_err] == ["$"]


def test_unknown_block():
    d = copy.deepcopy(EXAMPLE)
    d["views"][0]["block"] = "carousel"
    one(d, "$.views[0].block", contains="carousel")


@pytest.mark.parametrize("block", ["custom", "customUi"])
def test_custom_blocks_stay_reserved_for_l1(block):
    """L1b D1 lifts only `code`. `custom` and `customUi` stay refused."""
    d = copy.deepcopy(EXAMPLE)
    d["views"][0]["block"] = block
    e = one(d, "$.views[0].block", contains="L1")
    assert "v1 does not accept it" in e.message


def _code_view(**extra) -> dict:
    d = copy.deepcopy(EXAMPLE)
    d["views"].append({"id": "kiosk", "block": "code", "screen": "kiosk-1", **extra})
    return d


def test_a_code_view_with_a_screen_passes():
    """L1b D1: `code` is a block, and its `screen` names the folder of the files."""
    assert "code" in BLOCKS and "code" not in RESERVED_BLOCKS
    assert validate_manifest(_code_view(), catalog=CATALOG) == []


def test_a_code_view_with_no_screen_is_refused():
    d = _code_view()
    del d["views"][-1]["screen"]
    one(d, "$.views[3].screen", catalog=CATALOG, contains="screen")


@pytest.mark.parametrize("bad", ["Kiosk", "1kiosk", "a/b", "k" * 49, ""])
def test_a_screen_name_outside_the_grammar_is_refused(bad):
    errs = validate_manifest(_code_view(screen=bad), catalog=CATALOG)
    assert [e.path for e in errs] == ["$.views[3].screen"], errs


def test_a_screen_on_a_table_view_is_refused():
    """L1b D1: `_check_view` refuses `screen` on each other block."""
    d = copy.deepcopy(EXAMPLE)
    d["views"][0]["screen"] = "kiosk"
    one(d, "$.views[0].screen", catalog=CATALOG, contains="code view")


@pytest.mark.parametrize("key,value", [
    ("source", {"object": "visit"}), ("object", "visit"), ("fields", ["status"]),
])
def test_a_code_view_takes_no_source_object_or_fields(key, value):
    one(_code_view(**{key: value}), f"$.views[3].{key}", catalog=CATALOG, contains="code view")


@pytest.mark.parametrize(
    "key,slice_id",
    [("rules", "C6"), ("state_machine", "C6"), ("states", "C6"), ("code", "L1")],
)
def test_reserved_key(key, slice_id):
    d = doc()
    d[key] = []
    e = one(d, f"$.{key}", contains=slice_id)
    assert f"`{key}` is reserved for slice {slice_id} and v1 does not accept it" in e.message


def test_rules_is_lifted_in_an_object_only() -> None:
    """C6 lifted `rules` at `objects[*].rules`. Elsewhere it stays reserved."""
    d = doc()
    d["contributes"] = {"rules": []}
    one(d, "$.contributes.rules", contains="C6")
    d = copy.deepcopy(EXAMPLE)
    d["shell"]["rules"] = []
    one(d, "$.shell.rules", contains="C6")
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"][0]["rules"] = []
    one(d, "$.objects[0].fields[0].rules", contains="C6")


_VISIT_MACHINE = {
    "name": "visit_flow", "kind": "state_machine", "field": "status", "initial": "planned",
    "moves": [{"from": "planned", "to": "on site"}, {"from": "on site", "to": "done"}],
}


def test_a_state_machine_validates_in_an_object() -> None:
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["rules"] = [_VISIT_MACHINE]
    assert validate_manifest(d) == []


def test_a_rule_that_does_not_fit_gets_a_path() -> None:
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["rules"] = [{**_VISIT_MACHINE, "initial": "nope"}]
    one(d, "$.objects[0].rules", contains="initial")


def test_a_role_guard_in_a_manifest_waits_for_c8() -> None:
    d = copy.deepcopy(EXAMPLE)
    moves = [{"from": "planned", "to": "done", "role": "director"}]
    d["objects"][0]["rules"] = [{**_VISIT_MACHINE, "moves": moves}]
    one(d, "$.objects[0].rules", contains="C8")


def test_the_manifest_rules_equal_the_store_rules() -> None:
    """A5 passes the manifest list unchanged to `set_constraints`: the one parser."""
    from acb_common.studio_rules import parse_rules

    (rule,) = parse_rules([_VISIT_MACHINE])
    assert rule.stored() == _VISIT_MACHINE


def test_formula_field_type_names_the_rules_list():
    """A formula has one spelling: a rule of kind `formula` (C7a)."""
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"][2]["type"] = "formula"
    e = one(d, "$.objects[0].fields[2].type", contains="`rules`")
    assert "kind `formula`" in e.message


def test_the_formula_key_is_no_longer_reserved():
    """`RESERVED_KEYS` dropped `formula` (C7a): a rule uses `expr`, so the key is dead."""
    from acb_common.studio_manifest import RESERVED_KEYS

    assert "formula" not in RESERVED_KEYS


_TOTAL_FORMULA = {
    "name": "visit_cost", "kind": "formula", "target": "cost", "rounding": "half_up",
    "expr": {"fn": "mul", "args": [{"ref": "hours"}, {"num": "1.5"}]},
}


def test_a_formula_validates_in_an_object() -> None:
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"] += [{"key": "hours", "type": "number"},
                                  {"key": "cost", "type": "number"}]
    d["objects"][0]["rules"] = [_TOTAL_FORMULA]
    assert validate_manifest(d) == []


def test_a_formula_that_does_not_fit_gets_a_path() -> None:
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"] += [{"key": "cost", "type": "number"}]
    d["objects"][0]["rules"] = [_TOTAL_FORMULA]
    one(d, "$.objects[0].rules", contains="expr")


def test_the_manifest_formula_equals_the_store_formula() -> None:
    from acb_common.studio_rules import parse_rules

    (rule,) = parse_rules([_TOTAL_FORMULA])
    assert rule.stored() == _TOTAL_FORMULA


def test_unknown_top_level_key():
    d = doc(color_scheme="x")
    one(d, "$.color_scheme", contains="not a v1 manifest key")


def test_wrong_studio_version():
    errs = validate_manifest(doc(studio=2))
    assert [e.path for e in errs] == ["$.studio"]


def test_action_not_in_catalog():
    one(EXAMPLE, "$.actions[1].uses", catalog={"other.read": "A"}, contains="not in the catalog")


def test_unknown_action_not_checked_without_catalog():
    assert validate_manifest(EXAMPLE, catalog=None) == []


def test_class_x_action():
    e = one(
        EXAMPLE,
        "$.actions[1].uses",
        catalog={"crm.log_activity": "X"},
        contains="class X",
    )
    assert "crm.log_activity" in e.message


def test_object_action_is_never_looked_up():
    assert validate_manifest(EXAMPLE, catalog=CATALOG) == []


def test_object_action_names_an_undeclared_object():
    d = copy.deepcopy(EXAMPLE)
    d["actions"][0]["uses"] = "object:ghost.update"
    one(d, "$.actions[0].uses", contains="ghost")


def test_bad_uses_grammar():
    d = copy.deepcopy(EXAMPLE)
    d["actions"][1]["uses"] = "Send Mail"
    one(d, "$.actions[1].uses", contains="Not an action id")


@pytest.mark.parametrize(
    "uses", ["crm.create_account", "workflow:123e4567-e89b-12d3-a456-426614174000",
             "mcp:github.get_issue"]
)
def test_other_uses_forms_are_valid(uses):
    d = copy.deepcopy(EXAMPLE)
    d["actions"][1]["uses"] = uses
    assert validate_manifest(d) == []
    assert [e.path for e in validate_manifest(d, catalog={})] == ["$.actions[1].uses"]


@pytest.mark.parametrize("value", ["#ff0000", "#fff", "rgb(1, 2, 3)", "hsl(10 20% 30%)"])
def test_colour_literal(value):
    d = copy.deepcopy(EXAMPLE)
    d["views"][0]["title"] = value
    one(d, "$.views[0].title", contains="colour")


def test_named_colour_in_a_style_key():
    d = copy.deepcopy(EXAMPLE)
    d["views"][0]["card"]["style"] = "red"
    one(d, "$.views[0].card.style", contains="colour")


@pytest.mark.parametrize("key", ["color", "font", "fontSize"])
def test_colour_font_keys(key):
    d = copy.deepcopy(EXAMPLE)
    d["views"][0][key] = "x"
    one(d, f"$.views[0].{key}", contains="style")


def test_pixel_size():
    d = copy.deepcopy(EXAMPLE)
    d["views"][0]["title"] = "Board 320px wide"
    one(d, "$.views[0].title", contains="pixel")


@pytest.mark.parametrize(
    "value",
    [
        "sk-abcdefghijklmnopqrstuvwx",
        "AKIAABCDEFGHIJKLMNOP",
        "ghp_abcdefghijklmnopqrstuvwxyz",
        "xoxb-1234567890-abcdef",
        "eyJhbGciOiJI.eyJzdWIiOiIx.abcdefghij",
        "-----BEGIN RSA PRIVATE KEY-----",
        "Bearer abcdefghijklmnopqrstuv",
        "password: hunter22",
        "api_key=abcdef123",
    ],
)
def test_credential_shaped_string(value):
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["instructions"] = value
    one(d, "$.skill.instructions", contains="credential")


def test_view_names_a_field_the_object_lacks():
    d = copy.deepcopy(EXAMPLE)
    d["views"][0]["group_by"] = "stage"
    one(d, "$.views[0].group_by", contains="stage")


def test_view_names_an_undeclared_object():
    d = copy.deepcopy(EXAMPLE)
    d["views"][1]["source"] = {"object": "ghost"}
    one(d, "$.views[1].source.object", contains="ghost")


def test_form_submit_names_an_undeclared_action():
    d = copy.deepcopy(EXAMPLE)
    d["views"][2]["submit"] = "nope"
    one(d, "$.views[2].submit", contains="nope")


def test_skill_action_undeclared():
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["actions"].append("nope")
    one(d, "$.skill.actions[2]", contains="nope")


def test_skill_card_undeclared():
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["cards"].append("nope")
    one(d, "$.skill.cards[2]", contains="nope")


def test_relation_to_is_bad():
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"][0]["to"] = "Account"
    one(d, "$.objects[0].fields[0].to", contains="Account")


def test_relation_to_a_declared_object_is_valid():
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"][0]["to"] = "visit"
    assert validate_manifest(d) == []


def test_relation_without_to():
    d = copy.deepcopy(EXAMPLE)
    del d["objects"][0]["fields"][0]["to"]
    one(d, "$.objects[0].fields[0].to", contains="needs")


def test_duplicate_action_id():
    d = copy.deepcopy(EXAMPLE)
    d["actions"][1]["id"] = "close_visit"
    one(d, "$.actions[1]", contains="used twice")


def test_duplicate_view_id():
    d = copy.deepcopy(EXAMPLE)
    d["views"][1]["id"] = "board"
    one(d, "$.views[1]", contains="used twice")


def test_duplicate_object_and_field_key():
    d = copy.deepcopy(EXAMPLE)
    d["objects"].append(copy.deepcopy(d["objects"][0]))
    d["objects"][0]["fields"].append({"key": "when", "type": "date"})
    paths = {e.path for e in validate_manifest(d)}
    assert {"$.objects[1]", "$.objects[0].fields[6]"} <= paths


def test_select_with_no_options():
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"][3]["options"] = []
    one(d, "$.objects[0].fields[3].options", contains="at least one option")


def test_missing_required_key():
    d = copy.deepcopy(EXAMPLE)
    del d["purpose"]
    one(d, "$.purpose", contains="required")


def test_data_subtree_may_hold_a_reserved_word():
    d = copy.deepcopy(EXAMPLE)
    d["actions"][1]["set"] = {"code": "A1"}
    assert validate_manifest(d) == []


# --- STU-F10b-2a: a set binds a create or an update only (decision 4) ---------


@pytest.mark.parametrize("verb", ["delete", "get", "list", "aggregate"])
def test_a_set_on_a_verb_that_is_no_create_or_update_is_an_error(verb):
    d = copy.deepcopy(EXAMPLE)
    d["actions"][0]["uses"] = f"object:visit.{verb}"
    err = one(d, "$.actions[0].set", contains=f"`{verb}`")
    assert "create or an update" in err.message
    # The error adds no field, so the TypeScript twin stays equal.
    assert set(ManifestError.model_fields) == {"path", "message"}


def test_an_empty_set_on_a_delete_sets_nothing_and_passes():
    d = copy.deepcopy(EXAMPLE)
    d["actions"].append({"id": "remove", "uses": "object:visit.delete", "set": {}})
    assert validate_manifest(d) == []


def test_a_set_on_an_update_still_passes():
    assert EXAMPLE["actions"][0]["uses"] == "object:visit.update"
    assert validate_manifest(EXAMPLE) == []


def test_each_shipped_set_action_is_a_create_or_an_update():
    root = Path(__file__).resolve().parents[2] / "packages/acb_common/acb_common/studio_templates"
    found = {}
    for f in sorted(root.glob("*.json")):
        for a in json.loads(f.read_text(encoding="utf-8")).get("actions", []):
            if a.get("set"):
                found[a["id"]] = a["uses"].rsplit(".", 1)[-1]
    assert {"close_visit", "mark_delivered", "finish_survey"} <= set(found)
    assert set(found.values()) <= {"create", "update"}, found


def test_every_error_is_short():
    d = copy.deepcopy(EXAMPLE)
    d["views"][0]["block"] = "carousel"
    d["objects"][0]["fields"][2]["type"] = "user"
    errs = validate_manifest(d)
    assert len(errs) >= 2
    d = copy.deepcopy(EXAMPLE)
    d["actions"][1]["uses"] = "Send the customer a WhatsApp message with the visit summary " * 3
    d["actions"][0]["set"] = {"stage": "x" * 90}
    errs += validate_manifest(d)
    assert len(errs) >= 4
    for e in errs:
        assert words(e.message) <= 25, e.message


def test_committed_schema_equals_the_live_export():
    committed = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps(Manifest.model_json_schema())), (
        "studio_manifest.schema.json is stale. Regenerate it from Manifest.model_json_schema()."
    )


# --- BRAIN-9a: exports, and a read of an export of another app ----------------

_OTHER = "11111111-2222-4333-8444-555555555555"


def _exporting(*entries: object) -> dict:
    return {"studio": 1, "id": "stock", "name": "Stock", "purpose": "Count the items.",
            "objects": [
                {"name": "item", "fields": [
                    {"key": "title", "type": "text"}, {"key": "qty", "type": "number"},
                    {"key": "bin", "type": "relation", "to": "bin"},
                    {"key": "moves", "type": "relation", "to": "move", "lines": "item"},
                    {"key": "photo", "type": "file"}]},
                {"name": "bin", "fields": [{"key": "code", "type": "text"}]},
                {"name": "move", "fields": [{"key": "item", "type": "relation", "to": "item"}]}],
            "exports": list(entries)}


def test_an_export_of_declared_fields_passes():
    doc = _exporting({"object": "item", "fields": ["title", "qty"]},
                     {"object": "bin", "fields": ["code"]})
    assert validate_manifest(doc) == []


@pytest.mark.parametrize(("entries", "path", "words_"), [
    ([{"object": "ghost", "fields": ["title"]}], "$.exports[0].object", "ghost"),
    ([{"object": "item", "fields": ["nope"]}], "$.exports[0].fields[0]", "not a field"),
    ([{"object": "item", "fields": ["title", "title"]}], "$.exports[0].fields[1]", "used twice"),
    ([{"object": "bin", "fields": ["code"]}] * 2, "$.exports[1]", "used twice"),
    ([{"object": "item", "fields": []}], "$.exports[0].fields", ""),
    ([{"object": "item", "fields": ["bin"]}], "$.exports[0].fields[0]", "a relation, lines or a file"),
    ([{"object": "item", "fields": ["moves"]}], "$.exports[0].fields[0]", "a relation, lines or a file"),
    ([{"object": "item", "fields": ["photo"]}], "$.exports[0].fields[0]", "a relation, lines or a file"),
    ([{"object": "item", "fields": ["title"], "where": "x"}], "$.exports[0].where", ""),
])
def test_a_bad_export_is_refused_with_one_sentence(entries, path, words_):
    errs = validate_manifest(_exporting(*entries))
    assert [e.path for e in errs] == [path], errs
    assert words_ in errs[0].message and words(errs[0].message) <= 25


def test_a_copy_mark_is_the_value_true_or_no_key():
    """BRAIN-9c, point 15. Mutation: drop the validator of ``ExportDef``, and 1 and 1.0 pass."""
    entry = {"object": "item", "fields": ["title"]}
    assert validate_manifest(_exporting({**entry, "copy": True})) == []
    for bad in (False, 1, 1.0, "true", None, 0, [], {}):
        (err,) = validate_manifest(_exporting({**entry, "copy": bad}))
        assert err.path == "$.exports[0].copy" and "true only" in err.message, bad
        assert words(err.message) <= 25
    (alias,) = validate_manifest(_exporting({**entry, "copy_": True}))
    assert alias.path == "$.exports[0].copy_"


def test_a_read_of_another_app_parses_and_an_app_never_names_itself():
    ref = parse_uses(f"app:{_OTHER}.item.list")
    assert (ref.source, ref.package, ref.object, ref.op) == ("app_export", _OTHER, "item", "list")
    for bad in (f"app:{_OTHER}.item.create", f"app:{_OTHER}.item", "app:stock.item.list",
                f"app:{_OTHER}.Item.list", f"app:{_OTHER}.item.list\n"):
        assert parse_uses(bad) is None, bad
    doc = {**_exporting(), "actions": [{"id": "other", "uses": f"app:{_OTHER.upper()}.item.get"}]}
    # A draft may name it. A publish needs the row of the catalog.
    assert validate_manifest(doc) == validate_manifest(doc, package_id=str(uuid.uuid4())) == []
    (own,) = validate_manifest(doc, package_id=_OTHER)
    assert own.path == "$.actions[0].uses" and "object:<name>.<op>" in own.message
    assert [e.path for e in validate_manifest(doc, catalog={})] == ["$.actions[0].uses"]


# --- fix round 1: hostile input, credentials, caps, strictness -----------------


def _set(d: dict, path: list, value) -> dict:
    node = d
    for p in path[:-1]:
        node = node[p]
    node[path[-1]] = value
    return d


def _jpath(where: list, key: str = "") -> str:
    out = "$"
    for p in where:
        out += f"[{p}]" if isinstance(p, int) else f".{p}"
    return out + (f".{key}" if key else "")


MALFORMED = [
    ["table", "chart"], ["person"], {"a": 1}, {}, [], 7, 1.5, True, False, None, "", "x" * 50,
    [[["deep"]]], {"a": {"b": [1, {"c": None}]}},
]  # fmt: skip

SLOTS = [
    ["studio"], ["id"], ["name"], ["team"], ["connections"], ["objects"], ["actions"], ["views"],
    ["workflows"], ["skill"], ["shell"], ["objects", 0, "name"], ["objects", 0, "fields"],
    ["objects", 0, "fields", 0, "type"], ["objects", 0, "fields", 0, "to"],
    ["objects", 0, "fields", 3, "options"], ["objects", 0, "fields", 0, "required"],
    ["objects", 0, "fields", 5, "many"], ["actions", 0, "uses"], ["actions", 0, "set"],
    ["actions", 0, "id"], ["views", 0, "block"], ["views", 0, "source"], ["views", 0, "card"],
    ["views", 0, "group_by"], ["views", 2, "fields"], ["views", 2, "submit"],
    ["workflows", 0, "trigger"], ["workflows", 0, "graph"], ["skill", "actions"],
    ["skill", "cards"], ["skill", "examples"], ["skill", "description"], ["shell", "jobs"],
    ["shell", "needs"], ["shell", "search"],
]  # fmt: skip


@pytest.mark.parametrize("slot", SLOTS, ids=lambda s: ".".join(map(str, s)))
def test_validate_never_raises_on_a_malformed_slot(slot):
    for bad in MALFORMED:
        d = _set(copy.deepcopy(EXAMPLE), slot, copy.deepcopy(bad))
        errs = validate_manifest(d, catalog=CATALOG)
        assert isinstance(errs, list)
        for e in errs:
            assert isinstance(e, ManifestError) and e.message


def test_a_list_for_block_and_type_is_an_error_at_that_path():
    d = _set(copy.deepcopy(EXAMPLE), ["views", 0, "block"], ["table", "chart"])
    one(d, "$.views[0].block", contains="Block is unknown")
    d = _set(copy.deepcopy(EXAMPLE), ["objects", 0, "fields", 1, "type"], ["person"])
    one(d, "$.objects[0].fields[1].type", contains="Field type is unknown")


def test_non_json_values_do_not_raise():
    d = _set(copy.deepcopy(EXAMPLE), ["actions", 0, "set"], {"a": {1, 2}})
    assert validate_manifest(d)
    d = _set(copy.deepcopy(EXAMPLE), ["actions", 0, "set"], {"a": b"x"})
    assert validate_manifest(d)


@pytest.mark.parametrize("depth", [25, 2000, 5000])
def test_deep_nesting_is_refused_not_raised(depth):
    inner: object = "x"
    for _ in range(depth):
        inner = {"a": inner}
    d = _set(copy.deepcopy(EXAMPLE), ["actions", 0, "set"], inner)
    errs = validate_manifest(d)
    assert errs and "deeper than 20" in errs[0].message
    assert errs[0].path.startswith("$.actions[0].set")


def test_deep_nesting_in_a_list_is_refused():
    inner: object = "x"
    for _ in range(3000):
        inner = [inner]
    d = _set(copy.deepcopy(EXAMPLE), ["actions", 0, "set"], {"a": inner})
    assert "deeper than 20" in validate_manifest(d)[0].message


def test_string_list_and_document_caps():
    d = _set(copy.deepcopy(EXAMPLE), ["skill", "instructions"], "a " * 10_001)
    e = validate_manifest(d)
    assert [x.path for x in e] == ["$.skill.instructions"] and "20000" in e[0].message
    d = _set(copy.deepcopy(EXAMPLE), ["shell", "search"], ["visit"] * 501)
    e = validate_manifest(d)
    assert [x.path for x in e] == ["$.shell.search"] and "500" in e[0].message
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["knowledge"] = ["k" * 19_000] * 60
    e = validate_manifest(d)
    assert [x.path for x in e] == ["$"] and "1 MiB" in e[0].message


#: A catastrophic regex runs for minutes, so only a hang fails this. A tight
#: bound measured the runner (CIV-8l).
_HANG_GUARD_S = 30.0


@pytest.mark.parametrize(
    "text",
    ["eyJ-" * 5_000, "eyJ" + "a" * 250 + "." + "eyJ" * 6_000, ("eyJabcdefgh." * 1500)[:19_000]],
)
def test_adversarial_documents_validate_fast(text):
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["knowledge"] = [text] * 52  # about 1 MiB in all
    start = time.perf_counter()
    errs = validate_manifest(d)
    elapsed = time.perf_counter() - start
    assert isinstance(errs, list)
    assert elapsed < _HANG_GUARD_S, elapsed


def test_the_rules_of_an_object_parse_a_fixed_number_of_times(monkeypatch):
    """STU-CAP-1. The parse of the rules is linear in the object count. It was one parse for each
    PAIR of objects, so a manifest of 1 MB held the gateway for 13 to 32 s. The count is the proof,
    because a time limit moves with the load of the machine."""
    import acb_common.studio_manifest as sm

    calls = 0
    real = sm.parse_rules

    def counted(rules):
        nonlocal calls
        calls += 1
        return real(rules)

    monkeypatch.setattr(sm, "parse_rules", counted)
    d = copy.deepcopy(EXAMPLE)
    d["objects"] = [
        {"name": f"thing_{i}", "label": f"Thing {i}",
         "fields": [{"key": "code", "label": "Code", "type": "text"}],
         "rules": [{"kind": "unique", "fields": ["code"]}]}
        for i in range(120)
    ]
    assert any(e.path == "$.objects" for e in validate_manifest(d))
    assert 120 <= calls <= 120 * 4, calls


def test_one_adversarial_string_just_under_the_cap_is_fast():
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["instructions"] = "eyJ-" * 4_999
    start = time.perf_counter()
    validate_manifest(d)
    assert time.perf_counter() - start < _HANG_GUARD_S


@pytest.mark.parametrize(
    "where,key",
    [
        (["actions", 1, "set"], "api_key"),
        (["actions", 1, "set"], "apiKey"),
        (["actions", 1, "set"], "api-key"),
        (["views", 0, "source", "args"], "password"),
        (["views", 0, "source", "args"], "Client_Secret"),
        (["workflows", 0, "trigger", "when"], "accessToken"),
        (["actions", 1, "set"], "passwd"),
        (["actions", 1, "set"], "my_credentials"),
        (["actions", 1, "set"], "private_key"),
    ],
)
def test_credential_in_a_secret_named_key(where, key):
    d = _set(copy.deepcopy(EXAMPLE), where, {key: "9f8e7d6c5b4a3210"})
    errs = validate_manifest(d)
    assert [e.path for e in errs] == [_jpath(where, key)]
    assert "credential" in errs[0].message


def test_secret_named_key_with_an_empty_value_is_allowed():
    d = _set(copy.deepcopy(EXAMPLE), ["actions", 1, "set"], {"token": ""})
    assert validate_manifest(d) == []


def test_secret_named_key_covers_a_nested_value():
    d = _set(copy.deepcopy(EXAMPLE), ["actions", 1, "set"], {"secrets": {"a": ["v"]}})
    assert [e.path for e in validate_manifest(d)] == ["$.actions[1].set.secrets.a[0]"]


@pytest.mark.parametrize(
    "value",
    [
        "cc_live_ab12cd_9f8e7d6c5b4a32109f8e",
        "cc_depl_ab12cd_9f8e7d6c5b4a32109f8e",
        "AIzaSyA1234567890abcdefghijklmnopqrstuv",
        "sk_live_51H8abcdefghijklmnop",
        "rk_test_51H8abcdefghijklmnop",
    ],
)
def test_more_credential_shapes(value):
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["instructions"] = "Key " + value
    one(d, "$.skill.instructions", contains="credential")


def test_a_password_in_prose_is_not_a_credential():
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["instructions"] = "If they ask for a password, point them to Settings."
    assert validate_manifest(d) == []


def test_secret_shapes_are_bounded():
    from acb_common.secret_shapes import SECRET_SHAPES

    assert SECRET_SHAPES
    text = "eyJ-" * 5_000
    for _, rx in SECRET_SHAPES:
        start = time.perf_counter()
        rx.search(text)
        assert time.perf_counter() - start < 0.2, rx.pattern


def test_view_object_and_source_object_must_agree():
    d = copy.deepcopy(EXAMPLE)
    d["views"][2]["source"] = {"object": "other"}
    errs = validate_manifest(d)
    assert "$.views[2].source.object" in {e.path for e in errs}
    assert any("differ" in e.message for e in errs)


def test_source_object_is_checked_when_object_is_set():
    d = copy.deepcopy(EXAMPLE)
    d["views"][2]["source"] = {"object": "ghost"}
    paths = {e.path for e in validate_manifest(d)}
    assert "$.views[2].source.object" in paths


# The recordPdf block (STU-D13d). A view names its object, one file field with
# no `many`, and the object has a declared render action. `viewBlocks.mapView`
# and `draftProblems.ts` give the same problems in the browser.


def _pdf_doc(**view) -> dict:
    """The example with a `report` file field, a render action and a recordPdf view as view 3."""
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"].append({"key": "report", "type": "file"})
    d["actions"].append({"id": "make_pdf", "uses": "object:visit.render"})
    d["views"].append({"id": "pdf", "block": "recordPdf", "object": "visit", "fields": ["report"], **view})
    return d


def test_a_valid_record_pdf_view_passes():
    assert validate_manifest(_pdf_doc()) == []
    assert validate_manifest(_pdf_doc(title="The visit report")) == []


def test_a_record_pdf_view_with_no_object_is_refused():
    d = _pdf_doc()
    del d["views"][3]["object"]
    one(d, "$.views[3].object", contains="Add `object`")


def test_a_record_pdf_view_with_no_file_field_is_refused():
    one(_pdf_doc(fields=[]), "$.views[3].fields", contains="one file field")
    one(_pdf_doc(fields=["status"]), "$.views[3].fields[0]", contains="is not a file field")


def test_a_record_pdf_view_with_two_fields_is_refused():
    one(_pdf_doc(fields=["report", "photos"]), "$.views[3].fields", contains="exactly one field")


def test_a_record_pdf_view_with_a_many_file_field_is_refused():
    one(_pdf_doc(fields=["photos"]), "$.views[3].fields[0]", contains="holds many files")


def test_a_record_pdf_view_with_no_declared_render_action_is_refused():
    d = _pdf_doc()
    d["actions"] = [a for a in d["actions"] if a["id"] != "make_pdf"]
    one(d, "$.views[3]", contains="object:visit.render")


def test_a_record_pdf_view_of_an_undeclared_object_gets_one_refusal_only():
    errs = validate_manifest(_pdf_doc(object="ghost"))
    assert [e.path for e in errs] == ["$.views[3].object"]


# A view source is a READ (STU-B2c-1, fix round 1). A page reads its sources
# when it opens, on window focus and on refresh, with no click. A source that
# writes would write a record each time, with no card and no click.


def _sourced(uses: str) -> dict:
    """The example, with view 0 reading through a declared action of *uses*."""
    d = copy.deepcopy(EXAMPLE)
    d["actions"].append({"id": "feed", "uses": uses})
    d["views"][0]["source"] = {"object": "visit", "action": "feed"}
    return d


@pytest.mark.parametrize("op", ["create", "update", "delete"])
def test_a_view_source_that_writes_an_object_is_refused(op):
    e = one(_sourced(f"object:visit.{op}"), "$.views[0].source.action", contains="read")
    assert f"object:visit.{op}" in e.message
    assert e.message.startswith(SOURCE_NOT_A_READ)


@pytest.mark.parametrize("cls", ["B", "C"])
def test_a_view_source_that_writes_through_the_catalog_is_refused(cls):
    uses = "integration:whatsapp.send_template"
    one(_sourced(uses), "$.views[0].source.action", catalog={uses: cls}, contains="read")


@pytest.mark.parametrize("op", ["list", "get"])
def test_a_view_source_that_reads_an_object_passes(op):
    assert validate_manifest(_sourced(f"object:visit.{op}")) == []
    assert validate_manifest(_sourced(f"object:visit.{op}"), catalog=CATALOG) == []


def test_a_view_source_of_class_a_in_the_catalog_passes():
    uses = "crm.list_accounts"
    assert validate_manifest(_sourced(uses), catalog={**CATALOG, uses: "A"}) == []


def test_with_no_catalog_a_source_of_another_kind_is_checked_at_publish():
    """With no catalog the class of a door op is unknown, so only structure is
    checked, as for each other catalog rule. Publish passes the catalog."""
    assert validate_manifest(_sourced("integration:whatsapp.send_template")) == []


# STU-J2b-3c: `action_class` is the one rule of the class of a `uses`.
_CLASS_CASES = [
    ("object:visit.list", {}, "A"),
    ("object:visit.create", {}, "B"),
    ("object:visit.delete", {"object:visit.delete": "A"}, "C"),  # the catalog never wins
    ("integration:whatsapp.send_template", {"integration:whatsapp.send_template": "B"}, "B"),
    ("crm.list_accounts", {"crm.list_accounts": "A"}, "A"),
    ("mcp:tally.post_voucher", {"mcp:tally.post_voucher": "C"}, "C"),
    ("mcp:tally.post_voucher", {"mcp:tally.post_voucher": "X"}, "X"),
    ("mcp:tally.post_voucher", {}, None),  # the catalog does not hold it
    ("logic:post_stock", {"logic:post_stock": ""}, None),  # an empty class is no class
    ("logic:post_stock", {"logic:post_stock": "Z"}, None),  # not a class letter
    ("not a uses", {"not a uses": "A"}, None),  # outside the A2 grammar
    (None, {}, None),
]


@pytest.mark.parametrize("uses,catalog,want", _CLASS_CASES)
def test_action_class_reads_the_object_op_and_else_the_catalog(uses, catalog, want):
    """Mutation: read the catalog first for an object op, or keep a class
    that is not a letter of CLASSES -> red."""
    from acb_common.studio_manifest import action_class

    assert action_class(uses, catalog) == want


@pytest.mark.parametrize("uses,catalog,want", [c for c in _CLASS_CASES
                                               if isinstance(c[0], str) and c[0] != "not a uses"
                                               and not c[0].startswith("logic:")])
def test_action_class_agrees_with_the_view_source_check(uses, catalog, want):
    """`_check_view_source` keeps its own shape of the rule. With a catalog, a
    view source is refused exactly when `action_class` gives B or C.
    A logic action is out of this rule: STU task 4848 refuses it as a view
    source with or without a catalog, and
    `test_a_logic_action_is_refused_as_a_view_source_for_each_catalog_class` holds it."""
    refused = any(e.message.startswith(SOURCE_NOT_A_READ)
                  for e in validate_manifest(_sourced(uses), catalog={**CATALOG, **catalog}))
    assert refused == (want in ("B", "C")), (uses, catalog, want)


@pytest.mark.parametrize(
    "path,value",
    [
        (["actions", 0, "uses"], "object:visit.update\n"),
        (["actions", 1, "uses"], "crm.create_account\n"),
        (["objects", 0, "fields", 0, "to"], "crm.account\n"),
        (["objects", 0, "name"], "visit\n"),
        (["id"], "field-visits\n"),
    ],
)
def test_a_trailing_newline_is_refused(path, value):
    d = _set(copy.deepcopy(EXAMPLE), path, value)
    assert validate_manifest(d)


def test_a_newline_in_a_skill_action_is_refused():
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["actions"].append("object:visit.delete\n")
    assert [e.path for e in validate_manifest(d)] == ["$.skill.actions[2]"]


@pytest.mark.parametrize(
    "path,value",
    [
        (["objects", 0, "fields", 0, "required"], "yes"),
        (["objects", 0, "fields", 5, "many"], "false"),
        (["studio"], True),
        (["studio"], 1.0),
        (["studio"], "1"),
        (["objects", 0, "fields", 0, "required"], 1),
    ],
)
def test_strict_types_do_not_coerce(path, value):
    d = _set(copy.deepcopy(EXAMPLE), path, value)
    assert validate_manifest(d)


def test_bad_type_message_lists_the_allowed_values():
    d = _set(copy.deepcopy(EXAMPLE), ["objects", 0, "fields", 1, "type"], "user")
    msg = one(d, "$.objects[0].fields[1].type", contains="Got `user`").message
    assert all(t in msg for t in FIELD_TYPES)
    assert msg.endswith("Got `user`.")


def test_long_uses_keeps_the_grammar_hint_and_a_short_echo():
    d = copy.deepcopy(EXAMPLE)
    d["actions"][1]["uses"] = (
        "Send the customer a WhatsApp message with the visit summary and photos"
    )
    msg = one(d, "$.actions[1].uses", contains="integration:<action>").message
    m = re.search(r"Got `(.*)`\.$", msg)
    assert m and len(m.group(1)) <= 40


def test_block_message_lists_the_blocks():
    d = _set(copy.deepcopy(EXAMPLE), ["views", 0, "block"], "carousel")
    msg = one(d, "$.views[0].block", contains="Got `carousel`").message
    assert all(b in msg for b in BLOCKS)


def test_camel_case_tokens_are_the_spelling():
    assert "longText" in FIELD_TYPES and "multiSelect" in FIELD_TYPES
    assert "mindMap" in BLOCKS and "processFlow" in BLOCKS
    assert not [t for t in (*FIELD_TYPES, *BLOCKS) if "-" in t]
    d = _set(copy.deepcopy(EXAMPLE), ["objects", 0, "fields", 1, "type"], "long-text")
    assert validate_manifest(d)


def test_skill_example_action_is_checked():
    d = copy.deepcopy(EXAMPLE)
    d["skill"]["examples"] = [{"prompt": "x", "action": "nope"}]
    one(d, "$.skill.examples[0].action", contains="nope")
    d["skill"]["examples"] = [{"prompt": "x", "action": "close_visit"}]
    assert validate_manifest(d) == []
    d["skill"]["examples"] = [{"prompt": "x", "action": "object:visit.create"}]
    assert validate_manifest(d) == []


def test_skill_example_action_of_class_x_is_refused_with_a_catalog():
    d = copy.deepcopy(EXAMPLE)
    d["actions"].append({"id": "purge", "uses": "crm.purge_all"})
    d["skill"]["examples"] = [{"prompt": "x", "action": "purge"}]
    cat = {**CATALOG, "crm.purge_all": "B", "purge": "X"}
    errs = [e for e in validate_manifest(d, catalog=cat) if e.path.startswith("$.skill")]
    assert [e.path for e in errs] == ["$.skill.examples[0].action"]


def test_set_key_must_be_a_field_of_the_object():
    d = copy.deepcopy(EXAMPLE)
    d["actions"][0]["set"] = {"stage": "done"}
    one(d, "$.actions[0].set.stage", contains="stage")
    d["actions"][0]["set"] = {"status": "done", "engineer": "$me"}
    assert validate_manifest(d) == []


def test_set_key_is_not_checked_on_a_non_object_action():
    d = copy.deepcopy(EXAMPLE)
    d["actions"][1]["set"] = {"anything": "x"}
    assert validate_manifest(d) == []


# --- PKG-5a: the fields of package_host.md section 3.1 ------------------------------

SHELL_DIR = (
    Path(__file__).resolve().parents[2] / "packages/acb_common/acb_common/app_manifests/shell"
)


def test_every_shell_manifest_passes_the_model():
    from acb_common.studio_manifest import validate_shell_manifests

    assert list(SHELL_DIR.glob("*.json")), "the P0 folder is empty"
    assert validate_shell_manifests() == []


def test_a_shell_file_with_an_unknown_point_is_refused():
    doc = json.loads((SHELL_DIR / "crm.json").read_text(encoding="utf-8"))
    doc["contributes"]["wallpaper"] = [{"id": "x"}]
    errs = validate_manifest(doc)
    assert [e.path for e in errs] == ["$.contributes"]
    assert "wallpaper" in errs[0].message
    assert len(errs[0].message.split()) <= 25


def test_a_package_cannot_declare_a_guide_anchor():
    # assistant_guide.md section 5.7: the guide rings only anchors of the shipped shell files.
    d = copy.deepcopy(EXAMPLE)
    d.setdefault("contributes", {})["anchors"] = [{"id": "x"}]
    errs = validate_manifest(d)
    assert [e.path for e in errs] == ["$.contributes"]
    assert "anchors" in errs[0].message
    home = json.loads((SHELL_DIR / "home.json").read_text(encoding="utf-8"))
    assert home["contributes"]["anchors"], "the shell file lost its anchors"
    assert validate_manifest(home) == []


def test_a_system_file_with_an_unknown_top_level_key_is_refused():
    doc = json.loads((SHELL_DIR / "crm.json").read_text(encoding="utf-8"))
    doc["colour"] = "red"
    errs = validate_manifest(doc)
    assert errs
    assert any(e.path == "$.colour" for e in errs)


def test_a_studio_manifest_without_a_name_still_fails():
    doc = copy.deepcopy(EXAMPLE)
    del doc["name"]
    errs = validate_manifest(doc)
    assert [(e.path, e.message) for e in errs] == [("$.name", "`name` is required here.")]
    doc2 = json.loads((SHELL_DIR / "crm.json").read_text(encoding="utf-8"))
    doc2["kind"] = "studio"
    # Only a shipped system file may hold anchors, so this probe drops them.
    doc2["contributes"].pop("anchors", None)
    assert {e.path for e in validate_manifest(doc2)} == {"$.name", "$.purpose"}


def test_the_new_fields_default_and_the_kind_is_closed():
    m = Manifest.model_validate(EXAMPLE)
    assert m.kind == "studio"
    assert m.contributes == {} and m.slots == [] and m.needs == [] and m.overrides == []
    assert m.extends is None
    bad = copy.deepcopy(EXAMPLE)
    bad["kind"] = "plugin"
    assert validate_manifest(bad)


# --- C1: the field rules come from the one field-type module ------------------


def test_the_field_types_are_the_one_list_of_studio_fields():
    """C1: `studio_fields.FIELD_TYPES` is the one list. A2 imports it, and the
    schema enum and the `Literal` of `FieldDef` are that list."""
    from acb_common import studio_fields

    assert FIELD_TYPES is studio_fields.FIELD_TYPES
    schema = Manifest.model_json_schema()
    assert schema["$defs"]["FieldDef"]["properties"]["type"]["enum"] == list(FIELD_TYPES)
    assert schema["$defs"]["FieldDef"]["properties"]["hot"] == {
        "default": False, "title": "Hot", "type": "boolean"}


def test_a_hot_field_of_a_hot_type_validates():
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"][3]["hot"] = True  # status, a select
    d["objects"][0]["fields"][2]["hot"] = True  # when, a datetime
    assert validate_manifest(d) == []


@pytest.mark.parametrize(
    ("field", "patch", "path", "contains"),
    [
        (1, {"type": "text", "many": True, "hot": True}, ".hot", "`many` cannot be hot"),
        (5, {"hot": True}, ".hot", "cannot be hot"),  # photos: a file
        (4, {"hot": True}, ".hot", "cannot be hot"),  # site: a geo
        (3, {"options": [f"o{i}" for i in range(101)]}, ".options", "at most 100"),
        (3, {"options": ["planned", "planned"]}, ".options[1]", "twice"),
        (1, {"options": ["a"]}, ".options", "Only a select"),
        (1, {"to": "crm.account"}, ".to", "Only a relation"),
        (3, {"type": "multiSelect", "many": True}, ".many", "no `many`"),
    ],
)
def test_the_shared_spec_rules_refuse_with_a_path(field, patch, path, contains):
    """C1: `_check_objects` calls `studio_fields.validate_field_spec`, the check
    that the object store runs too, so a manifest that cannot install fails here."""
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"][field].update(patch)
    one(d, f"$.objects[0].fields[{field}]{path}", contains=contains)


def test_the_object_caps_of_c1_hold():
    from acb_common import studio_fields

    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"] = [
        {"key": f"n{i}", "type": "number", "hot": i < studio_fields.MAX_HOT_PER_OBJECT + 1}
        for i in range(studio_fields.MAX_FIELDS_PER_OBJECT + 1)
    ]
    for view in d["views"]:
        view.update({"group_by": None, "card": None, "start": None, "fields": []})
    d["actions"][0]["set"] = {}
    paths = [e.path for e in validate_manifest(d)]
    assert paths.count("$.objects[0].fields") == 2, paths
    d = copy.deepcopy(EXAMPLE)
    d["objects"] = [{"name": f"o{i}"} for i in range(studio_fields.MAX_OBJECTS_PER_PACKAGE + 1)]
    d.update(actions=[], views=[], workflows=[], skill=None, shell=None)
    one(d, "$.objects", contains=f"at most {studio_fields.MAX_OBJECTS_PER_PACKAGE} objects")


def test_a_package_with_more_hot_fields_than_an_org_holds_is_refused():
    """C1 fix round 1: a package with more hot fields than the budget of an
    org installs on no org. Each object holds one below the cap of an object.
    C10c raised the caps to 16 and 96, so 7 objects of 15 make 105 hot fields."""
    from acb_common import studio_fields

    each = studio_fields.MAX_HOT_PER_OBJECT - 1
    count = studio_fields.MAX_HOT_PER_ORG // each + 1
    d = copy.deepcopy(EXAMPLE)
    d.update(actions=[], views=[], workflows=[], skill=None, shell=None)
    d["objects"] = [
        {"name": f"o{i}", "fields": [{"key": f"n{j}", "type": "number", "hot": True}
                                     for j in range(each)]}
        for i in range(count)
    ]
    one(d, "$.objects", contains=f"at most {studio_fields.MAX_HOT_PER_ORG} hot fields")
    d["objects"] = d["objects"][:-1]  # 90 hot fields, inside the budget
    assert validate_manifest(d) == []


def test_an_object_label_holds_at_most_the_store_cap():
    from acb_common import studio_fields

    cap = studio_fields.MAX_LABEL_CHARS
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["label"] = "v" * cap
    assert validate_manifest(d) == []
    d["objects"][0]["label"] = "v" * (cap + 1)
    one(d, "$.objects[0].label", contains=str(cap))
    schema = Manifest.model_json_schema()
    label = schema["$defs"]["ObjectDef"]["properties"]["label"]
    assert {"maxLength": cap, "type": "string"} in label["anyOf"]


# -- roll-ups (C7b) ------------------------------------------------------------------


def test_rollup_field_type_names_the_rules_list() -> None:
    """A roll-up has one spelling: a rule of kind `rollup` (C7b)."""
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"][2]["type"] = "rollup"
    e = one(d, "$.objects[0].fields[2].type", contains="`rules`")
    assert "kind `rollup`" in e.message


def _rollup_doc() -> dict:
    return {
        "studio": 1, "id": "demo", "name": "Demo", "purpose": "Test.", "connections": [],
        "actions": [], "workflows": [], "views": [],
        "objects": [
            {"name": "account", "fields": [{"key": "balance", "type": "number"}],
             "rules": [{"name": "bal", "kind": "rollup", "target": "balance", "source": "entry",
                        "via": "account", "agg": "sum", "field": "days"}]},
            {"name": "entry", "fields": [
                {"key": "account", "type": "relation", "to": "account", "hot": True},
                {"key": "days", "type": "number", "hot": True}]},
        ],
    }


def test_a_rollup_validates_against_the_other_objects_of_the_package() -> None:
    assert validate_manifest(_rollup_doc()) == []


def test_a_rollup_that_does_not_fit_its_source_gets_a_path() -> None:
    d = _rollup_doc()
    d["objects"][1]["fields"][1]["hot"] = False
    e = one(d, "$.objects[0].rules", contains="hot")
    assert "`days`" in e.message


def test_a_rollup_of_a_source_that_the_package_lacks_is_refused() -> None:
    d = _rollup_doc()
    d["objects"].pop(1)
    one(d, "$.objects[0].rules", contains="another object of this package")


# --- STU-D11a: pages (how views sit on a page) ---------------------------------


def _page(**patch) -> dict:
    p = {"id": "main", "cells": [{"view": "board"}, {"view": "week", "span": 2}]}
    p.update(patch)
    return p


def _with_pages(*pages: dict) -> dict:
    return doc(pages=list(pages))


def _at(d: dict, path: str) -> list[ManifestError]:
    return [e for e in validate_manifest(d) if e.path == path]


def test_pages_are_optional_and_the_example_stays_valid():
    assert "pages" not in EXAMPLE
    assert validate_manifest(EXAMPLE) == []
    assert Manifest.model_validate(EXAMPLE).pages == []


def test_valid_page_with_cells_and_a_side_view():
    d = _with_pages(_page(title="Visits", cols=3, side={"view": "check_in"}))
    assert validate_manifest(d) == []


def test_valid_page_with_tabs():
    tabs = [
        {"id": "plan", "title": "Plan", "cells": [{"view": "board", "span": 2}]},
        {"id": "week", "title": "Week", "cells": [{"view": "week"}]},
    ]
    assert validate_manifest(_with_pages({"id": "main", "tabs": tabs})) == []


def test_page_cols_default_to_two():
    page = Manifest.model_validate(_with_pages(_page())).pages[0]
    assert page.cols == 2
    assert page.cells[0].span is None


def test_page_with_tabs_and_cells_is_refused():
    tabs = [{"id": "plan", "title": "Plan", "cells": [{"view": "board"}]}]
    one(_with_pages(_page(tabs=tabs)), "$.pages[0]", contains="only one")


def test_page_with_neither_tabs_nor_cells_is_refused():
    one(_with_pages({"id": "main"}), "$.pages[0]", contains="needs tabs, cells or sections")
    one(_with_pages({"id": "main", "cells": [], "tabs": []}), "$.pages[0]", contains="needs")


def test_cell_with_an_unknown_view_is_refused():
    d = _with_pages(_page(cells=[{"view": "board"}, {"view": "ghost"}]))
    one(d, "$.pages[0].cells[1].view", contains="ghost")


def test_tab_cell_with_an_unknown_view_is_refused():
    tabs = [{"id": "plan", "title": "Plan", "cells": [{"view": "ghost"}]}]
    d = _with_pages({"id": "main", "tabs": tabs})
    one(d, "$.pages[0].tabs[0].cells[0].view", contains="ghost")


def test_side_view_must_be_declared():
    one(_with_pages(_page(side={"view": "ghost"})), "$.pages[0].side.view", contains="ghost")


def test_span_over_cols_is_refused():
    d = _with_pages(_page(cols=2, cells=[{"view": "board", "span": 3}]))
    one(d, "$.pages[0].cells[0].span", contains="at most 2")


def test_span_equal_to_cols_is_valid():
    assert validate_manifest(_with_pages(_page(cols=2, cells=[{"view": "board", "span": 2}]))) == []


@pytest.mark.parametrize("span", [0, 5, -1, "2", 1.5, True])
def test_span_outside_one_to_four_or_not_a_whole_number_is_refused(span):
    d = _with_pages(_page(cols=4, cells=[{"view": "board", "span": span}]))
    assert _at(d, "$.pages[0].cells[0].span"), validate_manifest(d)


@pytest.mark.parametrize("cols", [0, 5, "2", 2.5])
def test_cols_outside_one_to_four_is_refused(cols):
    assert _at(_with_pages(_page(cols=cols)), "$.pages[0].cols")


def test_duplicate_page_ids_are_refused():
    one(_with_pages(_page(), _page()), "$.pages[1]", contains="used twice")


def test_duplicate_tab_ids_are_refused():
    tab = {"id": "plan", "title": "Plan", "cells": [{"view": "board"}]}
    d = _with_pages({"id": "main", "tabs": [tab, dict(tab)]})
    one(d, "$.pages[0].tabs[1]", contains="used twice")


def test_the_same_tab_id_on_two_pages_is_valid():
    tab = {"id": "plan", "title": "Plan", "cells": [{"view": "board"}]}
    d = _with_pages({"id": "one", "tabs": [tab]}, {"id": "two", "tabs": [tab]})
    assert validate_manifest(d) == []


def test_page_cap_is_eight():
    ok = [_page(id=f"p{i}") for i in range(8)]
    assert validate_manifest(doc(pages=ok)) == []
    one(doc(pages=[*ok, _page(id="p8")]), "$.pages", contains="at most 8")


def test_tab_cap_is_eight_for_each_page():
    tabs = [{"id": f"t{i}", "title": "T", "cells": [{"view": "board"}]} for i in range(9)]
    assert validate_manifest(_with_pages({"id": "main", "tabs": tabs[:8]})) == []
    one(_with_pages({"id": "main", "tabs": tabs}), "$.pages[0].tabs", contains="at most 8")


def test_cell_cap_is_twelve_for_a_page():
    cells = [{"view": "board"}] * 13
    assert validate_manifest(_with_pages(_page(cells=cells[:12]))) == []
    one(_with_pages(_page(cells=cells)), "$.pages[0].cells", contains="at most 12")


def test_cell_cap_is_twelve_for_a_tab():
    cells = [{"view": "board"}] * 13
    ok = {"id": "main", "tabs": [{"id": "t", "title": "T", "cells": cells[:12]}]}
    assert validate_manifest(_with_pages(ok)) == []
    bad = {"id": "main", "tabs": [{"id": "t", "title": "T", "cells": cells}]}
    one(_with_pages(bad), "$.pages[0].tabs[0].cells", contains="at most 12")


def test_only_one_side_view_is_allowed():
    d = _with_pages(_page(side=[{"view": "check_in"}, {"view": "board"}]))
    assert _at(d, "$.pages[0].side")


def test_page_id_must_be_a_dashed_id():
    for bad in ("Main", "1x", "a b", "", "x" * 49):
        assert _at(_with_pages(_page(id=bad)), "$.pages[0].id"), bad


def test_page_refuses_a_colour_key():
    one(_with_pages(_page(color="red")), "$.pages[0].color", contains="style")
    cell = {"view": "board", "colour": "blue"}
    one(_with_pages(_page(cells=[cell])), "$.pages[0].cells[0].colour", contains="style")


def test_page_refuses_a_colour_literal():
    one(_with_pages(_page(title="#ff0000")), "$.pages[0].title", contains="colour")


def test_page_refuses_a_pixel_size():
    one(_with_pages(_page(title="Visits 320px")), "$.pages[0].title", contains="pixel")
    tabs = [{"id": "t", "title": "Wide 400px", "cells": [{"view": "board"}]}]
    one(_with_pages({"id": "main", "tabs": tabs}), "$.pages[0].tabs[0].title", contains="pixel")


@pytest.mark.parametrize("key", ["class", "className", "style", "width", "layout"])
def test_page_refuses_a_class_name_style_or_an_unknown_key(key):
    errs = [e for e in validate_manifest(_with_pages(_page(**{key: "x"}))) if e.path.endswith(key)]
    assert errs, key


def test_cell_and_tab_and_side_refuse_an_unknown_key():
    d = _with_pages(_page(cells=[{"view": "board", "className": "w-1"}]))
    one(d, "$.pages[0].cells[0].className", contains="not a v1 manifest key")
    tabs = [{"id": "t", "title": "T", "cells": [{"view": "board"}], "icon": "x"}]
    one(_with_pages({"id": "main", "tabs": tabs}), "$.pages[0].tabs[0].icon", contains="not a v1")
    d = _with_pages(_page(side={"view": "check_in", "width": 380}))
    one(d, "$.pages[0].side.width", contains="not a v1")


def test_page_needs_its_id_and_a_tab_needs_id_title_and_cells():
    one(_with_pages({"cells": [{"view": "board"}]}), "$.pages[0].id", contains="required")
    d = _with_pages({"id": "main", "tabs": [{"id": "t"}]})
    one(d, "$.pages[0].tabs[0].title", contains="required")
    d = _with_pages({"id": "main", "tabs": [{"id": "t", "title": "T"}]})
    one(d, "$.pages[0].tabs[0].cells", contains="required")


def test_every_page_error_is_one_short_sentence():
    tabs = [{"id": "t", "title": "T", "cells": [{"view": "board"}]}]
    bad = _page(tabs=tabs, side={"view": "ghost"}, cols=1)
    bad["cells"] = [{"view": "ghost", "span": 3}] * 12
    errs = validate_manifest(_with_pages(bad, _page(id="main"), _page(id="main")))
    assert len(errs) >= 4
    for e in errs:
        assert e.path.startswith("$.pages"), e
        assert words(e.message) <= 25, e.message


def test_schema_carries_the_page_caps():
    schema = Manifest.model_json_schema()
    assert schema["properties"]["pages"]["maxItems"] == 8
    assert schema["$defs"]["PageDef"]["properties"]["tabs"]["maxItems"] == 8
    assert schema["$defs"]["PageDef"]["properties"]["cells"]["maxItems"] == 12
    assert schema["$defs"]["TabDef"]["properties"]["cells"]["maxItems"] == 12


@pytest.mark.parametrize("title", ["", "   "])
def test_a_tab_title_is_not_empty_or_blank(title):
    tab = {"id": "plan", "title": title, "cells": [{"view": "board"}]}
    d = _with_pages({"id": "main", "tabs": [tab]})
    assert _at(d, "$.pages[0].tabs[0].title"), validate_manifest(d)


# --- the extension fields of `contributes.fields` (PKG-14a-2) ----------------

from acb_common.studio_manifest import HOST_RECORD_KINDS, MAX_HOST_FIELDS  # noqa: E402

_WARRANTY = {"record": "task", "key": "warranty_end", "type": "date", "label": "Warranty end"}


def _fields(*entries: dict) -> dict:
    return doc(contributes={"fields": [copy.deepcopy(e) for e in entries]})


def test_an_extension_field_on_each_host_record_kind_is_valid() -> None:
    entries = [{**_WARRANTY, "record": kind} for kind in HOST_RECORD_KINDS]
    entries.append({"record": "crm.deal", "key": "tier", "type": "select",
                    "options": ["Gold", "Silver"], "many": False})
    assert validate_manifest(_fields(*entries)) == []


@pytest.mark.parametrize("record", ["crm.leads", "Task", "project", "", None, 3, ["task"]])
def test_an_unknown_record_kind_is_refused(record) -> None:
    one(_fields({**_WARRANTY, "record": record}), "$.contributes.fields[0].record",
        contains="record kind")


def test_an_entry_with_no_record_kind_is_refused() -> None:
    entry = {k: v for k, v in _WARRANTY.items() if k != "record"}
    one(_fields(entry), "$.contributes.fields[0].record", contains="record kind")


@pytest.mark.parametrize("key", ["Warranty", "1st", "a-b", "x" * 49, "", None])
def test_a_bad_field_key_is_refused(key) -> None:
    one(_fields({**_WARRANTY, "key": key}), "$.contributes.fields[0].key", contains="field key")


@pytest.mark.parametrize("kind", ["relation", "file", "autonumber"])
def test_a_refused_type_is_refused(kind) -> None:
    errs = validate_manifest(_fields({**_WARRANTY, "type": kind}))
    assert any(e.path == "$.contributes.fields[0].type" and "cannot have the type" in e.message
               for e in errs), errs


def test_an_unknown_type_is_refused() -> None:
    one(_fields({**_WARRANTY, "type": "warranty"}), "$.contributes.fields[0].type",
        contains="unknown")


@pytest.mark.parametrize("part", ["required", "hot", "to"])
def test_a_refused_part_is_refused_also_when_false(part) -> None:
    value = "visit" if part == "to" else False
    errs = validate_manifest(_fields({**_WARRANTY, part: value}))
    assert any(e.path == f"$.contributes.fields[0].{part}" and "cannot set" in e.message
               for e in errs), errs


def test_an_unknown_key_of_an_entry_is_refused() -> None:
    one(_fields({**_WARRANTY, "feature": "studio"}), "$.contributes.fields[0].feature",
        contains="not a key")


def test_a_duplicate_in_one_manifest_is_refused_and_two_kinds_may_share_a_key() -> None:
    one(_fields(_WARRANTY, _WARRANTY), "$.contributes.fields[1].key", contains="twice")
    assert validate_manifest(_fields(_WARRANTY, {**_WARRANTY, "record": "crm.deal"})) == []


def test_more_than_the_cap_is_refused() -> None:
    entries = [{**_WARRANTY, "key": f"f{i}"} for i in range(MAX_HOST_FIELDS + 1)]
    one(_fields(*entries), "$.contributes.fields", contains=str(MAX_HOST_FIELDS))
    assert validate_manifest(_fields(*entries[:MAX_HOST_FIELDS])) == []


def test_a_long_label_and_bad_options_are_refused() -> None:
    one(_fields({**_WARRANTY, "label": "x" * 121}), "$.contributes.fields[0].label",
        contains="label")
    one(_fields({**_WARRANTY, "type": "select"}), "$.contributes.fields[0].options",
        contains="option")


def test_every_extension_field_error_is_one_short_sentence() -> None:
    bad = {"record": "crm.x", "key": "Bad", "type": "relation", "hot": True, "x": 1}
    errs = validate_manifest(_fields(bad, bad))
    assert errs
    for e in errs:
        assert e.path.startswith("$.contributes.fields"), e
        assert words(e.message) <= 25, e.message


def test_a_package_cannot_extend_itself():
    """PKG-15a. The host of a sub-app is another package (package_host.md §8.2)."""
    ok = copy.deepcopy(EXAMPLE)
    ok["extends"] = "crm"
    assert validate_manifest(ok) == []
    bad = copy.deepcopy(EXAMPLE)
    bad["extends"] = bad["id"]
    errors = validate_manifest(bad)
    assert [e.path for e in errors] == ["$.extends"]
    assert "cannot extend itself" in errors[0].message


# -- STU-B7a: the runtime key ------------------------------------------------


def _with_runtime(rt: object) -> dict:
    return {**EXAMPLE, "runtime": rt}


def test_no_runtime_key_means_kind_none_and_validates() -> None:
    from acb_common.studio_manifest import runtime_kind

    assert "runtime" not in EXAMPLE
    assert validate_manifest(EXAMPLE) == []
    assert runtime_kind(EXAMPLE) == "none"
    assert runtime_kind(Manifest.model_validate(EXAMPLE)) == "none"
    assert runtime_kind({**EXAMPLE, "runtime": {}}) == "none"


@pytest.mark.parametrize("kind", ["none", "browser", "sandbox", "packages"])
def test_each_runtime_kind_is_accepted(kind: str) -> None:
    from acb_common.studio_manifest import runtime_kind

    doc = _with_runtime({"kind": kind})
    assert validate_manifest(doc) == []
    assert runtime_kind(doc) == kind


def test_a_bad_runtime_kind_is_refused_with_a_path() -> None:
    errs = validate_manifest(_with_runtime({"kind": "gpu"}))
    assert [e.path for e in errs] == ["$.runtime.kind"]


def test_runtime_has_no_hosts_key() -> None:
    errs = validate_manifest(_with_runtime({"kind": "sandbox", "hosts": ["a.example"]}))
    assert [e.path for e in errs] == ["$.runtime.hosts"]


def test_runtime_packages_are_pinned_and_bounded() -> None:
    assert validate_manifest(_with_runtime({"kind": "packages", "packages": {"rich": "13.7.1"}})) == []
    bad = validate_manifest(_with_runtime({"kind": "packages", "packages": {"rich": ">=13"}}))
    assert [e.path for e in bad] == ["$.runtime.packages"]
    many = {f"p{i}": "1.0" for i in range(21)}
    assert validate_manifest(_with_runtime({"kind": "packages", "packages": many}))


def test_a_manifest_without_runtime_hashes_as_before() -> None:
    """Pin: the hash of a stored manifest without the key. A new optional key must not move it."""
    from acb_common.studio_manifest import manifest_hash

    doc = {"studio": 1, "id": "pin", "name": "Pin", "purpose": "Hold the hash."}
    assert manifest_hash(doc) == hashlib.sha256(
        b'{"id":"pin","name":"Pin","purpose":"Hold the hash.","studio":1}'
    ).hexdigest()
    assert validate_manifest(doc) == []


# -- STU-I1a: the connections of a package, and no key in a form --------------
#
# R7. Mutations, run on 2026-11-14 on this file:
# * N1. `_semantic_errors`: drop the call of `_check_connections`. The bad
#   name, the duplicate and the cap tests go red.
# * N2. `CONNECTION_NAME_RE`: accept any text after `mcp:`. The `mcp:x`,
#   `mcp:` and `mcp:Tally` cases go red.
# * N3. `_check_objects`: drop the `is_secret_field_key` check. The secret
#   field key tests go red.
# * N4. `_check_objects`: call the wide `is_secret_key` in its place (the rule
#   before the review). `token_number`, `secretary`, `credential_expiry`,
#   `token` and `tokens_used` go red.


def _with_connections(names: object) -> dict:
    return {**EXAMPLE, "connections": names}


def test_the_example_names_a_registry_connection():
    """§8.1 rule 10: until IN-3, a package names only registry connections."""
    assert EXAMPLE["connections"] == ["mcp:tally"]
    assert not any(a["uses"].startswith("integration:") for a in EXAMPLE["actions"])


@pytest.mark.parametrize("names", [
    [], ["mcp:tally"], ["zoho"], ["google_drive", "outlook_calendar"], ["mcp:my-erp-2", "github"],
    ["mcp:" + "a" * 50], ["a" * 48], ["api:zoho_books"],
])
def test_a_connection_of_the_grammar_passes(names):
    assert validate_manifest(_with_connections(names)) == []


@pytest.mark.parametrize("name", [
    "Zoho", "zoho crm", "", "1zoho", "a" * 49, "whats-app", "mcp:x", "mcp:", "mcp:Tally",
    "mcp:-tally", "mcp:tally-", "mcp:" + "a" * 51, "mcp:tally:x", "MCP:tally", " zoho",
    # API-5: an API connection is api:<template id>, one name only.
    "api:", "api:Zoho", "api:zoho-books", "api:zoho:books", "API:zoho_books",
])
def test_a_bad_connection_name_is_refused_with_its_path(name):
    e = one(_with_connections(["zoho", name]), "$.connections[1]", contains="mcp:<server>")
    assert "provider id" in e.message


def test_a_duplicate_connection_is_refused_with_its_path():
    e = one(_with_connections(["zoho", "mcp:tally", "zoho"]), "$.connections[2]",
            contains="twice")
    assert "zoho" in e.message
    assert [x.path for x in validate_manifest(_with_connections(["zoho", "mcp:tally", "zoho"]))
            ] == ["$.connections[2]"]


def test_a_package_names_at_most_32_connections():
    from acb_common.studio_manifest import MAX_CONNECTIONS

    assert MAX_CONNECTIONS == 32
    assert validate_manifest(_with_connections([f"p{i}" for i in range(32)])) == []
    errs = validate_manifest(_with_connections([f"p{i}" for i in range(33)]))
    assert [e.path for e in errs] == ["$.connections"]
    assert "at most 32" in errs[0].message and words(errs[0].message) <= 25


@pytest.mark.parametrize("names", ["zoho", [3], [None], {"zoho": True}])
def test_a_connections_value_that_is_not_a_list_of_text_is_refused(names):
    errs = validate_manifest(_with_connections(names))
    assert errs and all(e.path.startswith("$.connections") for e in errs), errs


# -- STU-I9a: whose account a connection uses, and its scopes ----------------
#
# R7 mutations, run on 2026-11-14:
# * A1. `connection_as`: ignore the connector list. The default cases go red.
# * A2. `_check_connection_scopes`: drop the duplicate check. The duplicate
#   case goes red.
# * A3. `ConnectionNeed.as_`: widen the Literal to `str`. The unknown `as`
#   case goes red.

#: The hash of a manifest with plain connection names, computed on the code of
#: origin/main before I9a (`manifest_hash` of `EXAMPLE` with these names).
_PLAIN_HASH = "9487d0d12b2b48d94f620335c4641358fabfa100b00b39f831cdce3be6d4a004"


def test_a_stored_manifest_with_plain_names_validates_and_hashes_as_before():
    from acb_common.studio_manifest import manifest_hash

    stored = _with_connections(["mcp:tally", "zoho", "google_drive"])
    assert validate_manifest(stored) == []
    assert manifest_hash(stored) == _PLAIN_HASH


def test_an_object_connection_passes_with_as_and_scopes():
    names = ["zoho", {"name": "github"}, {"name": "google_drive", "as": "org",
                                            "scopes": ["drive.file", "drive.readonly"]},
             {"name": "mcp:tally", "as": "member", "scopes": []}]
    assert validate_manifest(_with_connections(names)) == []


@pytest.mark.parametrize(("name", "whose"), [
    ("mailbox", "member"), ("whatsapp", "member"), ("google_calendar", "member"),
    ("outlook_calendar", "member"), ("google_drive", "member"),
    ("zoho", "org"), ("github", "org"), ("mcp:tally", "org"), ("not-a-connector", "org"),
])
def test_the_default_account_comes_from_the_connector_list(name, whose):
    from acb_common.connector_list import connector
    from acb_common.studio_manifest import connection_as, connection_item

    row = connector(name)
    assert row is None or row["scope"] == whose
    assert connection_as(name) == whose
    assert connection_item(name) == (name, whose)
    assert connection_item({"name": name}) == (name, whose)


def test_a_declared_account_wins_over_the_default():
    from acb_common.studio_manifest import connection_item

    assert connection_item({"name": "google_drive", "as": "org"}) == ("google_drive", "org")
    assert connection_item({"name": "zoho", "as": "member"}) == ("zoho", "member")
    assert connection_item({"name": "zoho", "as": None}) == ("zoho", "org")
    assert connection_item({"as": "org"}) is None and connection_item(3) is None


@pytest.mark.parametrize(("item", "path"), [
    ({"name": "zoho", "as": "all"}, "$.connections[1].as"),
    ({"name": "zoho", "as": "Org"}, "$.connections[1].as"),
    ({"name": "zoho", "as": 1}, "$.connections[1].as"),
    ({"name": "zoho", "scopes": "read"}, "$.connections[1].scopes"),
    ({"name": "zoho", "scopes": {"read": True}}, "$.connections[1].scopes"),
    ({"name": "zoho", "scopes": [1]}, "$.connections[1].scopes[0]"),
    ({"name": "zoho", "scopes": ["read", "read"]}, "$.connections[1].scopes[1]"),
    ({"name": "zoho", "scopes": [""]}, "$.connections[1].scopes[0]"),
    ({"name": "zoho", "scopes": ["two words"]}, "$.connections[1].scopes[0]"),
    ({"name": "zoho", "scopes": ["x" * 201]}, "$.connections[1].scopes[0]"),
    ({"name": "zoho", "token": "x"}, "$.connections[1].token"),
    ({"as": "org"}, "$.connections[1].name"),
    ({"name": "Zoho CRM"}, "$.connections[1]"),
    (5, "$.connections[1]"),
])
def test_a_hostile_connection_item_is_refused_with_a_path_and_one_sentence(item, path):
    errs = validate_manifest(_with_connections(["github", item]))
    assert [e.path for e in errs] == [path], errs
    assert words(errs[0].message) <= 25, errs[0].message


def test_too_many_scopes_are_refused_once():
    from acb_common.studio_manifest import MAX_CONNECTION_SCOPES

    ok = [f"s{i}" for i in range(MAX_CONNECTION_SCOPES)]
    assert validate_manifest(_with_connections([{"name": "zoho", "scopes": ok}])) == []
    errs = validate_manifest(_with_connections([{"name": "zoho", "scopes": [*ok, "more"]}]))
    assert [e.path for e in errs] == ["$.connections[0].scopes"]
    huge = validate_manifest(_with_connections([{"name": "zoho", "scopes": ["a"] * 5000}]))
    assert [e.path for e in huge] == ["$.connections[0].scopes"]


def test_a_name_in_two_forms_is_a_duplicate():
    errs = validate_manifest(_with_connections(["zoho", {"name": "zoho", "as": "member"}]))
    assert [e.path for e in errs] == ["$.connections[1]"]


def test_the_old_pure_reader_still_returns_the_names():
    from gateway.package_host import resolve

    names = ["zoho", {"name": "google_drive", "as": "org", "scopes": ["a"]}]
    assert resolve.connection_names({"connections": names}) == ("zoho", "google_drive")
    assert resolve.connection_names({"connections": [{"as": "org"}]}) is None


def _with_field(key: str) -> dict:
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["fields"].append({"key": key, "type": "text"})
    return d


@pytest.mark.parametrize("key", [
    "api_key", "apikey", "client_secret", "access_token", "refresh_token", "private_key",
    "password", "db_passwd", "zoho_api_key", "secret_key", "auth_token", "bearer_token",
    "api_secret", "app_secret", "webhook_secret", "signing_secret", "consumer_secret",
    "access_key", "api_token", "aws_secret_access_key",
])
def test_a_field_key_that_names_a_secret_is_refused_with_its_path(key):
    from acb_common.studio_manifest import SECRET_FIELD

    d = _with_field(key)
    e = one(d, "$.objects[0].fields[6].key", contains="connections")
    assert e.message.startswith(SECRET_FIELD)
    assert [x.path for x in validate_manifest(d)] == ["$.objects[0].fields[6].key"]


@pytest.mark.parametrize("key", ["apiKey", "x-api-key"])
def test_a_secret_key_that_breaks_the_field_grammar_is_refused_with_its_path(key):
    """A field key is snake case, so the grammar refuses these at the same path."""
    assert [x.path for x in validate_manifest(_with_field(key))] == [
        "$.objects[0].fields[6].key"]


@pytest.mark.parametrize("key", [
    "site_code", "notes", "visit_count", "key_account", "token_number", "secretary",
    "credential_expiry", "token", "tokens_used",
])
def test_a_field_key_that_names_no_secret_passes(key):
    """P2-1 of the I1a review: a clinic queue token, a housing society secretary
    and the expiry of a credential are member data. Only a whole secret name
    counts (``secret_shapes.is_secret_field_key``)."""
    assert validate_manifest(_with_field(key)) == []


def test_the_field_rule_is_narrower_than_the_key_rule_of_the_scan():
    """``is_secret_key`` keeps its wide rule for its other callers (the scan of
    a value under a secret-named key)."""
    from acb_common.secret_shapes import is_secret_field_key, is_secret_key

    for key in ("token_number", "secretary", "credential_expiry"):
        assert is_secret_key(key) and not is_secret_field_key(key), key
    for key in ("api_key", "apiKey", "x-api-key", "X-Api-Key", "client_secret", "APIKey",
                "old_password_hint"):
        assert is_secret_field_key(key), key

# --- nav, the rail of the app (STU-AF2a) ---


def _nav_doc(*sections: dict, pages: int = 1) -> dict:
    ps = [_page(id=f"p{i}") for i in range(pages)]
    return doc(pages=ps, nav=list(sections))


def _sec(title: str = "Work", *rows: dict) -> dict:
    return {"title": title, "rows": list(rows) or [{"page": "p0"}]}


def test_nav_is_optional_and_defaults_to_empty():
    assert "nav" not in EXAMPLE
    assert validate_manifest(EXAMPLE) == []
    assert Manifest.model_validate(EXAMPLE).nav == []
    again = Manifest.model_validate(Manifest.model_validate(EXAMPLE).model_dump(mode="json"))
    assert again.nav == []


def test_valid_nav_with_an_icon_and_a_label():
    d = _nav_doc(_sec("Work", {"page": "p0", "icon": "Home", "label": "Start"}, {"page": "p1"}), pages=2)
    assert validate_manifest(d) == []
    assert Manifest.model_validate(d).nav[0].rows[0].icon == "Home"


def test_nav_section_cap_is_four():
    ok = [_sec(f"S{i}") for i in range(4)]
    assert validate_manifest(_nav_doc(*ok)) == []
    one(_nav_doc(*ok, _sec("S4")), "$.nav", contains="at most 4")


def test_nav_row_cap_is_twelve():
    rows = [{"page": "p0"}] * 13
    assert validate_manifest(_nav_doc(_sec("S", *rows[:12]))) == []
    one(_nav_doc(_sec("S", *rows)), "$.nav[0].rows", contains="at most 12")


def test_nav_row_names_a_declared_page():
    one(_nav_doc(_sec("S", {"page": "nope"})), "$.nav[0].rows[0].page", contains="not declared")


def test_nav_without_pages_is_refused():
    d = doc(nav=[_sec("S")])
    one(d, "$.nav[0].rows[0].page", contains="`pages`")


def test_duplicate_section_titles_are_refused():
    one(_nav_doc(_sec("Same"), _sec("Same")), "$.nav[1]", contains="used twice")


def test_nav_icon_outside_the_list_is_refused():
    d = _nav_doc(_sec("S", {"page": "p0", "icon": "Skull"}))
    one(d, "$.nav[0].rows[0].icon", contains="icon list")


def test_nav_icons_equal_the_literal_of_a_row():
    from typing import get_args

    from acb_common.studio_manifest import NAV_ICONS, NavRow

    literal = [a for a in get_args(NavRow.model_fields["icon"].annotation) if a is not type(None)]
    assert tuple(get_args(literal[0])) == NAV_ICONS
    assert len(set(NAV_ICONS)) == len(NAV_ICONS)


def test_nav_row_refuses_a_colour_key():
    d = _nav_doc(_sec("S", {"page": "p0", "color": "red"}))
    one(d, "$.nav[0].rows[0].color", contains="style")
    d = _nav_doc(_sec("S", {"page": "p0", "label": "#ff0000"}))
    one(d, "$.nav[0].rows[0].label", contains="colour")


def test_nav_row_refuses_an_unknown_key_and_a_blank_title():
    assert _at(_nav_doc(_sec("S", {"page": "p0", "badge": 3})), "$.nav[0].rows[0].badge")
    assert _at(_nav_doc(_sec(" ")), "$.nav[0].title")


# --- nav counts (STU-AF3a) ---


def _count_doc(rows_by_section: list[list[dict]], pages: list[dict]) -> dict:
    return doc(pages=pages, nav=[_sec(f"S{i}", *rows) for i, rows in enumerate(rows_by_section)])


def test_count_on_a_page_with_a_board_or_table_view_is_ok():
    d = _count_doc([[{"page": "main", "count": True}]], [_page()])
    assert validate_manifest(d) == []
    assert Manifest.model_validate(d).nav[0].rows[0].count is True
    # A view in a tab or in the side cell counts too.
    tabbed = {"id": "t", "tabs": [{"id": "a", "title": "A", "cells": [{"view": "board"}]}]}
    side = {"id": "s", "cells": [{"view": "week"}], "side": {"view": "board"}}
    d = _count_doc([[{"page": "t", "count": True}, {"page": "s", "count": True}]], [tabbed, side])
    assert validate_manifest(d) == []


def test_count_on_a_page_without_a_table_or_board_view_is_refused():
    only_week = {"id": "w", "cells": [{"view": "week"}, {"view": "check_in"}]}
    d = _count_doc([[{"page": "w", "count": True}]], [only_week])
    one(d, "$.nav[0].rows[0].count", contains="Page `w` has no table or board view")


def test_count_false_or_missing_is_never_checked():
    only_week = {"id": "w", "cells": [{"view": "week"}]}
    d = _count_doc([[{"page": "w", "count": False}, {"page": "w"}, {"page": "w", "count": None}]], [only_week])
    assert validate_manifest(d) == []


def test_eight_counts_are_ok_and_nine_are_refused():
    from acb_common.studio_manifest import MAX_NAV_COUNTS

    assert MAX_NAV_COUNTS == 8
    c = {"page": "main", "count": True}
    assert validate_manifest(_count_doc([[c] * 4, [c] * 4], [_page()])) == []
    one(_count_doc([[c] * 5, [c] * 4], [_page()]), "$.nav", contains="at most 8 counts")


def test_a_count_cap_error_does_not_hide_other_nav_errors():
    c = {"page": "main", "count": True}
    d = _count_doc([[c] * 5, [c] * 3, [{"page": "nope"}]], [_page()])
    assert _at(d, "$.nav[2].rows[0].page")
    assert not _at(d, "$.nav")


def test_a_manifest_with_no_count_still_validates():
    assert validate_manifest(_nav_doc(_sec("S", {"page": "p0", "icon": "Home"}))) == []


def test_a_row_still_refuses_a_view_filter_or_sort_key():
    for key in ("view", "filter", "sort"):
        assert _at(_nav_doc(_sec("S", {"page": "p0", key: "x"})), f"$.nav[0].rows[0].{key}")


def test_every_first_party_template_still_validates():
    root = Path(__file__).resolve().parents[2] / "packages/acb_common/acb_common/studio_templates"
    files = sorted(root.glob("*.json"))
    assert files
    for f in files:
        assert validate_manifest(json.loads(f.read_text(encoding="utf-8"))) == [], f.name


def test_a_null_scopes_saves_but_reads_as_a_wrong_shape():
    """I9b-1 review. The draft save accepts ``scopes: null`` (an optional field), so
    the reader of a stored manifest must not read it as "no scope asked" (met by any
    row): it reads None, the wrong shape, which is never met. An absent key is ``()``."""
    from acb_common.studio_manifest import connection_scopes

    item = {"name": "zoho", "as": "org", "scopes": None}
    assert validate_manifest(_with_connections([item])) == []
    assert connection_scopes(item) is None
    assert connection_scopes({"name": "zoho", "as": "org"}) == ()
    assert connection_scopes("zoho") == ()
    assert connection_scopes({"name": "zoho", "scopes": []}) == ()


# --- record, the tabs of the record page (STU-AF5b) ---


def _rec_doc(rec) -> dict:
    d = copy.deepcopy(EXAMPLE)
    d["objects"][0]["record"] = rec
    return d


def test_record_is_optional_and_the_example_stays_valid():
    assert all("record" not in o for o in EXAMPLE["objects"])
    assert validate_manifest(EXAMPLE) == []
    assert Manifest.model_validate(EXAMPLE).objects[0].record is None


def test_valid_record_tabs_keep_their_order():
    d = _rec_doc({"tabs": ["files", "details"]})
    assert validate_manifest(d) == []
    assert Manifest.model_validate(d).objects[0].record.tabs == ["files", "details"]


def test_record_tabs_cap_is_six():
    from acb_common.studio_manifest import MAX_RECORD_TABS

    assert MAX_RECORD_TABS == 6
    assert _at(_rec_doc({"tabs": ["details", "related", "files"]}), "$.objects[0].record.tabs") == []
    assert _at(_rec_doc({"tabs": ["details"] * 6}), "$.objects[0].record.tabs[1]")  # duplicates only
    seven = _at(_rec_doc({"tabs": ["details"] * 7}), "$.objects[0].record.tabs")
    assert len(seven) == 1 and "at most 6" in seven[0].message


def test_empty_record_tabs_are_refused():
    assert _at(_rec_doc({"tabs": []}), "$.objects[0].record.tabs")


def test_duplicate_record_tab_is_refused():
    one(_rec_doc({"tabs": ["details", "files", "details"]}), "$.objects[0].record.tabs[2]",
        contains="used twice")


def test_unknown_record_tab_is_refused():
    assert _at(_rec_doc({"tabs": ["activity"]}), "$.objects[0].record.tabs[0]")


def test_record_refuses_a_colour_key_and_an_unknown_key():
    one(_rec_doc({"tabs": ["details"], "color": "red"}), "$.objects[0].record.color", contains="style")
    assert _at(_rec_doc({"tabs": ["details"], "lists": 4}), "$.objects[0].record.lists")


# ── Page presets (STU-LY-0, specs/studio_layouts.md section 6) ──────────────────────────────

_LY_VIEWS = [
    {"id": "all_visits", "block": "table", "source": {"object": "visit"}, "columns": ["status"]},
    {"id": "one_visit", "block": "detail", "object": "visit"},
    {"id": "n_open", "block": "stat", "source": {"object": "visit"}},
    {"id": "by_status", "block": "chart", "source": {"object": "visit"}},
]


def _ly(*pages: dict, extra_views=True) -> dict:
    d = doc(pages=list(pages))
    if extra_views:
        d["views"] = [*d["views"], *_LY_VIEWS]
    return d


def _lp(layout: str, **regions) -> dict:
    return {"id": "main", "layout": layout, "regions": regions}


def test_a_page_with_no_layout_is_unchanged():
    d = _with_pages(_page())
    assert validate_manifest(d) == []
    pg = Manifest.model_validate(d).pages[0]
    assert pg.layout is None and pg.regions == {}


def test_each_first_preset_validates_with_its_regions():
    assert validate_manifest(_ly(_lp("table_workspace", main=["all_visits"]))) == []
    assert validate_manifest(_ly(_lp("board", main=["board"]))) == []
    for name in ("list_detail", "work_queue", "approval_queue"):
        assert validate_manifest(_ly(_lp(name, list=["all_visits"], detail=["one_visit"]))) == []
    full = _lp("dashboard", kpis=["n_open"], charts=["by_status"], worklist=["all_visits"])
    assert validate_manifest(_ly(full)) == []


def test_app_home_needs_no_region_and_takes_its_three():
    assert validate_manifest(_ly(_lp("app_home"))) == []
    full = _lp("app_home", kpis=["n_open"], worklist=["all_visits"], recent=["all_visits"])
    assert validate_manifest(_ly(full)) == []
    one(_ly(_lp("app_home", kpis=["all_visits"])), "$.pages[0].regions.kpis[0]", contains="stat")
    one(_ly(_lp("app_home", main=["all_visits"])), "$.pages[0].regions.main", contains="no region")
    five = _lp("app_home", kpis=["n_open"] * 5)
    one(_ly(five), "$.pages[0].regions.kpis", contains="at most 4")


def test_the_enum_is_closed_to_a_preset_whose_block_is_not_built():
    errs = validate_manifest(_ly(_lp("calendar", main=["week"])))
    assert errs and errs[0].path.startswith("$.pages[0]")


def test_a_region_outside_the_preset_is_refused():
    d = _ly(_lp("board", main=["board"], kpis=["n_open"]))
    one(d, "$.pages[0].regions.kpis", contains="no region")


def test_a_missing_required_region_is_refused():
    one(_ly(_lp("list_detail", list=["all_visits"])), "$.pages[0].regions.detail", contains="needs region")
    one(_ly(_lp("board")), "$.pages[0].regions.main", contains="needs region")


def test_a_view_of_the_wrong_block_is_refused():
    one(_ly(_lp("table_workspace", main=["board"])), "$.pages[0].regions.main[0]", contains="table view")


def test_an_undeclared_view_in_a_region_is_refused():
    one(_ly(_lp("table_workspace", main=["ghost"])), "$.pages[0].regions.main[0]", contains="ghost")


def test_a_region_cap_is_refused():
    d = _ly(_lp("table_workspace", main=["all_visits", "all_visits"]))
    one(d, "$.pages[0].regions.main", contains="at most 1 view")
    seven = _lp("dashboard", kpis=["n_open"] * 7)
    one(_ly(seven), "$.pages[0].regions.kpis", contains="at most 6")


def test_a_layout_page_has_no_grid():
    d = _ly({**_lp("board", main=["board"]), "cells": [{"view": "board"}]})
    one(d, "$.pages[0]", contains="no tabs, cells or side")
    d = _ly({**_lp("board", main=["board"]), "side": {"view": "board"}})
    one(d, "$.pages[0]", contains="no tabs, cells or side")


def test_regions_need_a_layout():
    d = _with_pages({"id": "main", "cells": [{"view": "board"}], "regions": {"main": ["board"]}})
    one(d, "$.pages[0].regions", contains="needs a `layout`")


def test_a_colour_or_size_key_in_a_region_is_refused():
    d = _ly(_lp("board", main=["board"]))
    d["pages"][0]["regions"]["color"] = ["board"]
    assert validate_manifest(d)
    d = _ly(_lp("board", main=["board"]))
    d["pages"][0]["width"] = 300
    assert validate_manifest(d)


def test_a_rail_count_reads_the_views_of_a_layout_page():
    d = _ly(_lp("table_workspace", main=["all_visits"]))
    d["nav"] = [{"title": "Work", "rows": [{"page": "main", "count": True}]}]
    assert validate_manifest(d) == []


def test_the_region_table_matches_the_validator_and_the_names():
    assert set(PRESET_REGIONS) == set(LAYOUTS)
    assert {r for t in PRESET_REGIONS.values() for r in t} <= set(REGION_NAMES)
    schema = Manifest.model_json_schema()
    assert schema["$defs"]["PageDef"]["properties"]["layout"]["anyOf"][0]["enum"] == list(LAYOUTS)


# ── The bulk bar of a table workspace (STU-LY-2b, studio_layouts.md section 4 L2, task 3356) ──

_BULK_ACTIONS = [
    {"id": "list_all", "uses": "object:visit.list"},
    {"id": "get_one", "uses": "object:visit.get"},
    {"id": "mark_done", "uses": "object:visit.update", "set": {"status": "closed"}},
    {"id": "reopen", "uses": "object:visit.update", "set": {"status": "planned"}},
    {"id": "park", "uses": "object:visit.update", "set": {"status": "done"}},
    {"id": "remove_one", "uses": "object:visit.delete"},
    {"id": "remove_empty", "uses": "object:visit.delete", "set": {}},
    {"id": "edit_any", "uses": "object:visit.update"},
    {"id": "edit_empty", "uses": "object:visit.update", "set": {}},
    {"id": "add_one", "uses": "object:visit.create", "set": {"status": "planned"}},
    {"id": "render_one", "uses": "object:visit.render"},
    {"id": "other_object", "uses": "object:note.delete"},
    {"id": "run_logic", "uses": "logic:stock_check"},
    {"id": "run_flow", "uses": "workflow:11111111-1111-1111-1111-111111111111"},
    {"id": "mail", "uses": "integration:zoho"},
    {"id": "tool", "uses": "mcp:tally.post"},
    {"id": "door", "uses": "crm.create_deal"},
]
_BULK_PATH = "$.pages[0].bulk"


def _bulk_doc(*bulk: str, page: dict | None = None) -> dict:
    d = _ly({**(page or _lp("table_workspace", main=["all_visits"])), "bulk": list(bulk)})
    d["objects"] = [*d["objects"], {"name": "note", "fields": [{"key": "t", "type": "text"}]}]
    d["actions"] = [*d["actions"], *_BULK_ACTIONS]
    return d


def test_a_page_with_no_bulk_is_unchanged() -> None:
    d = _ly(_lp("table_workspace", main=["all_visits"]))
    assert validate_manifest(d) == []
    assert Manifest.model_validate(d).pages[0].bulk == []


@pytest.mark.parametrize(
    "bulk",
    [("mark_done",), ("remove_one",), ("remove_empty",), ("mark_done", "reopen", "remove_one")],
)
def test_an_update_with_a_set_and_the_delete_are_bulk_actions(bulk) -> None:
    assert validate_manifest(_bulk_doc(*bulk)) == []


def test_the_main_object_may_come_from_the_source_action() -> None:
    d = _bulk_doc("remove_one")
    d["views"] = [{**v, "source": {"action": "list_all"}} if v["id"] == "all_visits" else v
                  for v in d["views"]]
    assert validate_manifest(d) == []


@pytest.mark.parametrize(
    "ident",
    ["list_all", "get_one", "edit_any", "edit_empty", "add_one", "render_one", "other_object",
     "run_logic", "run_flow", "mail", "tool", "door"],
)
def test_an_action_that_one_record_id_cannot_run_is_refused(ident) -> None:
    """Mutation: accept an update with no `set` in `_runs_in_bulk`, and `edit_any` turns red."""
    one(_bulk_doc(ident), f"{_BULK_PATH}[0]", contains="updates the `main` object")


def test_an_undeclared_and_a_repeated_bulk_action_are_refused() -> None:
    one(_bulk_doc("ghost"), f"{_BULK_PATH}[0]", contains="ghost")
    one(_bulk_doc("mark_done", "mark_done"), f"{_BULK_PATH}[1]", contains="used twice")


def test_a_fourth_bulk_action_is_refused() -> None:
    from acb_common.studio_manifest import MAX_BULK_ACTIONS

    assert MAX_BULK_ACTIONS == 3
    one(_bulk_doc("mark_done", "reopen", "park", "remove_one"), _BULK_PATH, contains="at most 3")


@pytest.mark.parametrize(
    "page",
    [
        _lp("board", main=["board"]),
        _lp("work_queue", list=["all_visits"], detail=["one_visit"]),
        {"id": "main", "cells": [{"view": "all_visits"}]},
        {"id": "main", "cells": [{"view": "board"}], "regions": {"main": ["all_visits"]}},
    ],
)
def test_bulk_needs_a_table_workspace(page) -> None:
    one(_bulk_doc("remove_one", page=page), _BULK_PATH, contains="`table_workspace`")


def test_a_main_table_with_no_object_takes_no_bulk_action() -> None:
    d = _bulk_doc("remove_one")
    d["views"] = [{"id": v["id"], "block": "table"} if v["id"] == "all_visits" else v
                  for v in d["views"]]
    one(d, _BULK_PATH, contains="names an object")


# ── The icon of a stat view (STU-LOOK-2, studio_layouts.md section 11.4) ──────────────────────


def _stat_doc(**patch) -> dict:
    d = doc()
    d["views"] = [*d["views"], {"id": "n_open", "block": "stat", "source": {"object": "visit"}, **patch}]
    return d


def test_a_stat_view_may_carry_an_icon_of_the_list():
    assert validate_manifest(_stat_doc(icon="Truck")) == []
    assert validate_manifest(_stat_doc()) == []


def test_an_icon_on_another_block_is_refused_in_one_sentence():
    d = doc()
    d["views"] = [*d["views"], {"id": "all_v", "block": "table", "source": {"object": "visit"}, "icon": "Truck"}]
    one(d, f"$.views[{len(d['views']) - 1}].icon", contains="stat view")


def test_a_target_sits_on_a_stat_view_and_is_a_positive_number():
    assert validate_manifest(_stat_doc(target=40)) == []
    assert validate_manifest(_stat_doc(target=12.5)) == []
    assert validate_manifest(_stat_doc(target=None)) == []
    for bad in (0, -3, "40", True, 1e15):
        errs = validate_manifest(_stat_doc(target=bad))
        assert errs and errs[0].path.endswith(".target"), (bad, errs)


def test_a_target_on_another_block_is_refused_in_one_sentence():
    d = doc()
    d["views"] = [*d["views"], {"id": "all_v", "block": "table", "source": {"object": "visit"}, "target": 10}]
    one(d, f"$.views[{len(d['views']) - 1}].target", contains="stat view")


def _card_doc(**patch) -> dict:
    d = doc()
    d["views"] = [*d["views"], {"id": "cards", "block": "table", "source": {"object": "visit"}, **patch}]
    return d


def test_a_table_view_may_draw_as_cards_with_a_file_cover():
    assert validate_manifest(_card_doc(emphasis="card")) == []
    assert validate_manifest(_card_doc(emphasis="card", cover="photos")) == []
    assert validate_manifest(_card_doc(emphasis=None, cover=None)) == []
    # Both keys are optional, so a stored table view with neither stays valid (R6).
    assert validate_manifest(_card_doc()) == []


def test_emphasis_is_card_only():
    for bad in ("hero", "", 1, True):
        errs = validate_manifest(_card_doc(emphasis=bad))
        assert errs and errs[0].path.endswith(".emphasis"), (bad, errs)


def test_emphasis_on_another_block_is_refused_in_one_sentence():
    d = doc()
    d["views"] = [*d["views"], {"id": "n_open", "block": "stat", "source": {"object": "visit"}, "emphasis": "card"}]
    one(d, f"$.views[{len(d['views']) - 1}].emphasis", contains="table view")


def test_a_cover_without_a_card_list_is_refused():
    d = _card_doc(cover="photos")
    one(d, f"$.views[{len(d['views']) - 1}].cover", contains="card list")


def test_a_cover_names_a_file_field_of_the_view_object():
    d = _card_doc(emphasis="card", cover="status")
    one(d, f"$.views[{len(d['views']) - 1}].cover", contains="not a file field")
    d = _card_doc(emphasis="card", cover="nope")
    one(d, f"$.views[{len(d['views']) - 1}].cover", contains="not a field of object")


def test_a_cover_needs_the_object_of_its_view():
    d = doc()
    d["views"] = [*d["views"], {"id": "cards", "block": "table", "emphasis": "card", "cover": "photos"}]
    one(d, f"$.views[{len(d['views']) - 1}].object", contains="object")


def test_card_keys_carry_no_colour_or_size():
    schema = Manifest.model_json_schema()["$defs"]["ViewDef"]["properties"]
    assert schema["emphasis"]["anyOf"][0] == {"const": "card", "type": "string"}
    assert schema["cover"]["anyOf"][0] == {"type": "string"}


def test_an_icon_outside_the_list_is_refused():
    errs = validate_manifest(_stat_doc(icon="NotAnIcon"))
    assert errs and errs[0].path.endswith(".icon") and "icon list" in errs[0].message


def test_the_icon_of_a_view_and_of_a_rail_row_share_one_list():
    schema = Manifest.model_json_schema()
    view = schema["$defs"]["ViewDef"]["properties"]["icon"]["anyOf"][0]["enum"]
    row = schema["$defs"]["NavRow"]["properties"]["icon"]["anyOf"][0]["enum"]
    assert view == row and view == list(NAV_ICONS)


# -- STU-AF7: the header and the sections of a page ---------------------------------------


def _psec(sid: str = "open", title: str = "Open", n: int = 1, view: str = "board") -> dict:
    return {"id": sid, "title": title, "cells": [{"view": view}] * n}


def _sections_page(*secs: dict, **patch) -> dict:
    return {"id": "main", "sections": list(secs), **patch}


def test_a_page_with_sections_and_a_header_is_valid():
    head = {"text": "The visits of this week.", "count": {"object": "visit", "label": "visits"}}
    d = _with_pages(_sections_page(_psec(), _psec("done", "Done"), header=head, cols=3))
    assert validate_manifest(d) == []
    page = Manifest.model_validate(d).pages[0]
    assert page.header.count.object == "visit"
    assert [s.id for s in page.sections] == ["open", "done"]


def test_header_and_sections_are_optional_and_old_pages_are_unchanged():
    page = Manifest.model_validate(_with_pages(_page())).pages[0]
    assert page.header is None
    assert page.sections == []
    assert validate_manifest(_with_pages(_page())) == []
    # A header alone is valid on a page that has cells.
    assert validate_manifest(_with_pages(_page(header={"text": "Hello."}))) == []


#: A manifest with one page, and no `header` or `sections`. A literal, so no shared fixture moves a pin.
_NO_HEADER: dict = {
    "studio": 1,
    "id": "plain",
    "name": "Plain",
    "purpose": "Show one note.",
    "views": [{"id": "note", "block": "markdown"}],
    "pages": [{"id": "main", "cells": [{"view": "note"}]}],
}
#: The hash of `_NO_HEADER` as the store keeps it.
_NO_HEADER_HASH = "606e95e7f90fb60b8182e4cb147c0e7c5e790e1b554627e67bc4ac193be6ee39"
#: The hash of the parsed page of `_NO_HEADER`, with each default of `PageDef` and `CellDef` filled in.
#: STU-LY-2b moved it: a page has the new key `bulk`. The stored hash above did not move.
_NO_HEADER_PAGE_HASH = "705c99cc05f1660b9ca0c905b4496ce2c1d22a645deea890254d7155862dd50e"


def test_the_manifest_hash_does_not_change_without_the_new_keys():
    """STU-AF7b. Both values are pinned. The first fails when the hash adds a key or changes its
    text form. The second fails when a default of a page or a cell changes, and when a page gets a
    new key. Change a pin only for a change that you want."""
    from acb_common.studio_manifest import manifest_hash

    assert validate_manifest(_NO_HEADER) == []
    assert manifest_hash(_NO_HEADER) == _NO_HEADER_HASH
    page = Manifest.model_validate(_NO_HEADER).pages[0]
    assert manifest_hash(page.model_dump(mode="json")) == _NO_HEADER_PAGE_HASH


def test_a_page_holds_one_of_tabs_cells_or_sections():
    one(_with_pages(_sections_page(_psec(), cells=[{"view": "board"}])), "$.pages[0]", contains="only one")
    tabs = [{"id": "plan", "title": "Plan", "cells": [{"view": "board"}]}]
    one(_with_pages(_sections_page(_psec(), tabs=tabs)), "$.pages[0]", contains="only one")
    one(_with_pages({"id": "main", "sections": []}), "$.pages[0]", contains="needs tabs, cells or sections")


def test_a_page_with_a_layout_has_no_sections_but_may_have_a_header():
    d = _ly({**_lp("board", main=["board"]), "sections": [_psec()]})
    one(d, "$.pages[0].sections", contains="no sections")
    assert validate_manifest(_ly({**_lp("board", main=["board"]), "header": {"text": "Hi."}})) == []


def test_section_cap_is_six():
    secs = [_psec(f"s{i}", "S") for i in range(7)]
    assert validate_manifest(_with_pages(_sections_page(*secs[:6]))) == []
    one(_with_pages(_sections_page(*secs)), "$.pages[0].sections", contains="at most 6")


def test_cell_cap_is_six_for_a_section_and_twelve_for_all_sections():
    assert validate_manifest(_with_pages(_sections_page(_psec(n=6)))) == []
    one(_with_pages(_sections_page(_psec(n=7))), "$.pages[0].sections[0].cells", contains="at most 6")
    two = _sections_page(_psec("a", "A", 6), _psec("b", "B", 6))
    assert validate_manifest(_with_pages(two)) == []
    three = _sections_page(_psec("a", "A", 6), _psec("b", "B", 6), _psec("c", "C", 1))
    one(_with_pages(three), "$.pages[0].sections", contains="at most 12 cells")


def test_a_section_needs_a_cell_and_a_known_view_and_a_fitting_span():
    assert _at(_with_pages(_sections_page(_psec(n=0))), "$.pages[0].sections[0].cells")
    one(_with_pages(_sections_page(_psec(view="ghost"))), "$.pages[0].sections[0].cells[0].view", contains="ghost")
    wide = {"id": "a", "title": "A", "cells": [{"view": "board", "span": 3}]}
    one(_with_pages(_sections_page(wide, cols=2)), "$.pages[0].sections[0].cells[0].span", contains="at most 2")


def test_section_ids_are_dashed_and_unique():
    one(_with_pages(_sections_page(_psec("a"), _psec("a", "B"))), "$.pages[0].sections[1]", contains="used twice")
    assert _at(_with_pages(_sections_page(_psec("Bad Id"))), "$.pages[0].sections[0].id")


@pytest.mark.parametrize("n,ok", [(60, True), (61, False)])
def test_section_title_cap_is_sixty(n, ok):
    d = _with_pages(_sections_page(_psec(title="x" * n)))
    assert (validate_manifest(d) == []) is ok
    if not ok:
        assert _at(d, "$.pages[0].sections[0].title")


@pytest.mark.parametrize("n,ok", [(160, True), (161, False)])
def test_header_text_cap_is_one_hundred_sixty(n, ok):
    d = _with_pages(_page(header={"text": "x" * n}))
    assert (validate_manifest(d) == []) is ok
    if not ok:
        assert _at(d, "$.pages[0].header.text")


@pytest.mark.parametrize("n,ok", [(40, True), (41, False)])
def test_count_label_cap_is_forty(n, ok):
    d = _with_pages(_page(header={"text": "Hi.", "count": {"object": "visit", "label": "x" * n}}))
    assert (validate_manifest(d) == []) is ok


@pytest.mark.parametrize("bad", ["", "   ", "a\x00b", "a\nb", "a\tb", "a\x1bb", "a\x85b"])
def test_header_text_and_titles_refuse_blank_and_control_characters(bad):
    assert _at(_with_pages(_page(header={"text": bad})), "$.pages[0].header.text")
    assert _at(_with_pages(_sections_page(_psec(title=bad))), "$.pages[0].sections[0].title")


@pytest.mark.parametrize("bad", ["", "   ", "a\x00b", "a\nb", "a\tb", "a\x1bb", "a\x7fb", "a\x85b"])
def test_a_count_label_refuses_blank_and_control_characters(bad):
    count = {"object": "visit", "label": bad}
    d = _with_pages(_page(header={"text": "Hi.", "count": count}))
    one(d, "$.pages[0].header.count.label", contains="blank" if not bad.strip() else "control character")


@pytest.mark.parametrize("good", ["visits", "open visits", "visites r\u00e9gl\u00e9es", None])
def test_a_count_label_takes_plain_text_or_nothing(good):
    count = {"object": "visit", "label": good}
    assert validate_manifest(_with_pages(_page(header={"text": "Hi.", "count": count}))) == []


def test_a_header_count_with_no_list_action_stays_valid():
    """STU-AF7b. A2 gives no refusal here: publish and rollback run A2 on stored manifests.
    The browser warns the author (`draftProblems.test.ts`)."""
    d = _with_pages(_page(header={"text": "Hi.", "count": {"object": "visit"}}))
    assert not [a for a in d["actions"] if a["uses"] == "object:visit.list"]
    assert validate_manifest(d) == []


def test_a_header_count_names_a_declared_object():
    d = _with_pages(_page(header={"text": "Hi.", "count": {"object": "ghost"}}))
    one(d, "$.pages[0].header.count.object", contains="ghost")


def test_header_sections_and_count_refuse_an_unknown_key():
    assert _at(_with_pages(_page(header={"text": "Hi.", "color": "x"})), "$.pages[0].header.color")
    assert _at(
        _with_pages(_page(header={"text": "Hi.", "count": {"object": "visit", "x": 1}})),
        "$.pages[0].header.count.x",
    )
    assert _at(_with_pages(_sections_page({**_psec(), "open": False})), "$.pages[0].sections[0].open")
    assert _at(_with_pages(_page(header={"text": "Hi.", "style": "big"})), "$.pages[0].header.style")


def test_every_af7_error_is_one_short_sentence():
    structure = _sections_page(_psec("a", "x" * 70, 7), header={"text": "x" * 170})
    meaning = _sections_page(
        _psec("a", "A", 6), _psec("a", "B", 6, view="ghost"),
        header={"text": "Hi.", "count": {"object": "ghost"}}, cells=[{"view": "board"}],
    )
    errs = validate_manifest(_with_pages(structure)) + validate_manifest(_with_pages(meaning))
    assert len(errs) >= 6
    for e in errs:
        assert words(e.message) <= 25, e.message


def test_schema_carries_the_af7_caps():
    defs = Manifest.model_json_schema()["$defs"]
    assert defs["PageDef"]["properties"]["sections"]["maxItems"] == 6
    assert defs["SectionDef"]["properties"]["cells"]["maxItems"] == 6
    assert defs["SectionDef"]["properties"]["title"]["maxLength"] == 60
    assert defs["HeaderDef"]["properties"]["text"]["maxLength"] == 160
    assert defs["HeaderCount"]["properties"]["label"]["anyOf"][0]["maxLength"] == 40


def test_caps_count_code_points_not_utf16_units():
    emoji = "\U0001F600"
    ok = _with_pages(_sections_page(_psec(title="x" * 59 + emoji)))
    assert validate_manifest(ok) == []
    assert _at(_with_pages(_sections_page(_psec(title="x" * 60 + emoji))), "$.pages[0].sections[0].title")
    assert validate_manifest(_with_pages(_page(header={"text": "x" * 159 + emoji}))) == []
    assert _at(_with_pages(_page(header={"text": "x" * 160 + emoji})), "$.pages[0].header.text")
    label = {"object": "visit", "label": "x" * 39 + emoji}
    assert validate_manifest(_with_pages(_page(header={"text": "Hi.", "count": label}))) == []


def test_a_rail_count_reads_the_cells_of_the_sections():
    d = _with_pages(_sections_page(_psec()))
    d["nav"] = [{"title": "Main", "rows": [{"page": "main", "count": True}]}]
    assert validate_manifest(d) == []


# --- OPM-1c repair round 1: no row rule on an object with a writer ----------------


def _written(**options: object) -> dict:
    return {"studio": 1, "id": "stock", "name": "Stock", "purpose": "Track stock.",
            "roles": ["clerk"],
            "objects": [{"name": "ledger", "fields": [{"key": "item", "type": "text"}],
                         **options}],
            "actions": [{"id": "find", "uses": "object:ledger.list"},
                        {"id": "post", "uses": "logic:ops_post_stock"}]}


def test_an_object_with_a_writer_takes_no_row_or_field_filter() -> None:
    """A row filter (``where``) or a field filter (``hide``) on an object with a
    writer could hide data from the module, which reads as the caller. So
    ``validate_manifest`` refuses it. A grant that reads all rows stays allowed
    (repair round 2: the OPM-1a fixture ``slip`` holds one)."""
    fields = [{"key": "item", "type": "text"}, {"key": "owner", "type": "person", "hot": True}]
    read_all = [{"role": "clerk", "read": "all"}]
    assert validate_manifest(_written(writer="ops_post_stock")) == []
    assert validate_manifest(_written(writer="ops_post_stock", access=read_all)) == []
    for access in ([{"role": "clerk", "read": {"where": "owner = $me"}}],
                   [{"role": "clerk", "read": "all", "hide": ["item"]}]):
        assert validate_manifest(_written(fields=fields, access=access)) == [], access
        errs = validate_manifest(_written(fields=fields, writer="ops_post_stock",
                                          access=access))
        assert [e.path for e in errs] == ["$.objects[0].access[0]"], errs
        assert "ops_post_stock" in errs[0].message and "slip" not in errs[0].message


# --- STU task 4848: a form that submits to a logic action ---------------------


def _logic_form(**view: object) -> dict:
    """A stock app with one form that submits to the logic module."""
    form = {
        "id": "move", "block": "form", "submit": "post",
        "inputs": [
            {"key": "kind", "type": "select", "required": True,
             "options": ["receipt", "issue", "transfer"]},
            {"key": "source", "type": "text"},
        ],
        "lines": {
            "label": "Lines", "max": 20,
            "fields": [
                {"key": "item", "type": "relation", "to": "item", "required": True},
                {"key": "qty", "type": "number", "required": True},
                {"key": "rate", "type": "money", "when": {"field": "kind", "values": ["receipt"]}},
                {"key": "to_location", "type": "relation", "to": "item",
                 "when": {"field": "kind", "values": ["transfer"]}},
            ],
        },
    }
    form.update(view)
    return {"studio": 1, "id": "stock", "name": "Stock", "purpose": "Track stock.",
            "objects": [{"name": "item", "fields": [{"key": "name", "type": "text"}]}],
            "actions": [{"id": "items", "uses": "object:item.list"},
                        {"id": "post", "uses": "logic:ops_post_stock"}],
            "views": [form]}


def _paths(d: dict, catalog=None) -> list[str]:
    return [e.path for e in validate_manifest(d, catalog=catalog)]


def test_a_form_that_submits_to_a_logic_action_takes_its_own_inputs_and_lines() -> None:
    assert validate_manifest(_logic_form()) == []
    assert validate_manifest(_logic_form(lines=None)) == []
    no_when = _logic_form(inputs=[])
    for f in no_when["views"][0]["lines"]["fields"]:
        f.pop("when", None)
    assert validate_manifest(no_when) == []
    # The catalog check of the action still binds: a module the catalog does not
    # serve is refused at the action, as before.
    assert _paths(_logic_form(), catalog={}) == ["$.actions[1].uses"]
    assert validate_manifest(_logic_form(), catalog={"logic:ops_post_stock": "B"}) == []


def test_own_inputs_and_lines_sit_on_a_logic_form_only() -> None:
    d = copy.deepcopy(EXAMPLE)
    d["views"][2]["inputs"] = [{"key": "note", "type": "text"}]
    d["views"][2]["lines"] = {"max": 2, "fields": [{"key": "x", "type": "text"}]}
    one(d, "$.views[2].inputs", contains="logic action")
    one(d, "$.views[2].lines", contains="logic action")
    d = _logic_form()
    d["views"][0]["block"] = "table"
    assert sorted(_paths(d)) == ["$.views[0].inputs", "$.views[0].lines"]


def test_a_logic_form_reads_no_object_and_needs_inputs() -> None:
    one(_logic_form(object="item"), "$.views[0].object", contains="reads no object")
    one(_logic_form(fields=["name"]), "$.views[0].fields", contains="reads no object")
    one(_logic_form(inputs=[], lines=None), "$.views[0]", contains="needs its own")


def test_an_input_is_checked_as_a_field() -> None:
    bad = _logic_form(inputs=[{"key": "kind", "type": "select"}])
    assert _paths(bad)[0].startswith("$.views[0].inputs[0].options")
    bad = _logic_form()
    bad["views"][0]["lines"]["fields"][0]["to"] = "nothing_here"
    assert _paths(bad) == ["$.views[0].lines.fields[0].to"]
    bad = _logic_form(inputs=[{"key": "kind", "type": "autonumber"}])
    err = one(bad, "$.views[0].inputs[0].type", contains="A form input takes")
    assert "autonumber" not in err.message.partition(" Got `")[0]
    bad = _logic_form()
    bad["views"][0]["lines"]["fields"][0]["type"] = "file"
    one(bad, "$.views[0].lines.fields[0].type", contains="A form input takes")
    dupe = _logic_form(inputs=[{"key": "a", "type": "text"}, {"key": "a", "type": "text"}])
    one(dupe, "$.views[0].inputs[1]", contains="used twice")
    one(_logic_form(inputs=[{"key": "api_key", "type": "text"}]), "$.views[0].inputs[0].key")


def test_the_client_key_name_is_reserved() -> None:
    one(_logic_form(inputs=[{"key": "key", "type": "text"}]), "$.views[0].inputs[0].key",
        contains="client key")
    d = _logic_form()
    d["views"][0]["lines"]["key"] = "source"
    one(d, "$.views[0].lines.key", contains="must differ")
    d["views"][0]["lines"]["key"] = "key"
    one(d, "$.views[0].lines.key", contains="must differ")


def test_a_when_names_a_select_input_and_its_options() -> None:
    d = _logic_form()
    d["views"][0]["lines"]["fields"][2]["when"] = {"field": "source", "values": ["x"]}
    one(d, "$.views[0].lines.fields[2].when.field", contains="select input")
    d["views"][0]["lines"]["fields"][2]["when"] = {"field": "nope", "values": ["x"]}
    one(d, "$.views[0].lines.fields[2].when.field", contains="select input")
    d["views"][0]["lines"]["fields"][2]["when"] = {"field": "kind", "values": ["sale"]}
    one(d, "$.views[0].lines.fields[2].when.values[0]", contains="not an option")
    d = _logic_form()
    d["views"][0]["inputs"][0]["when"] = {"field": "kind", "values": ["receipt"]}
    one(d, "$.views[0].inputs[0].when.field", contains="another select")
    d = _logic_form()
    d["views"][0]["lines"]["fields"][2]["when"] = {"field": "kind", "values": []}
    assert _paths(d), "an empty `values` list is refused"


def test_a_when_never_names_a_select_that_has_a_when() -> None:
    """Verifier finding P3. A chain would show an input whose select is hidden."""
    d = _logic_form()
    d["views"][0]["inputs"].append({"key": "mode", "type": "select", "options": ["a", "b"],
                                    "when": {"field": "kind", "values": ["transfer"]}})
    assert validate_manifest(d) == []
    d["views"][0]["lines"]["fields"][2]["when"] = {"field": "mode", "values": ["a"]}
    one(d, "$.views[0].lines.fields[2].when.field", contains="no `when` of its own")


def test_a_form_input_links_to_an_object_of_this_app_only() -> None:
    """Review should-fix. Consent reads `links` from the objects only, so a form input
    with a core or system target would link outside the app with no consent."""
    # `people` is no target at all, and the field parser refuses it at the same path.
    assert "$.views[0].inputs[0].to" in _paths(
        _logic_form(inputs=[{"key": "who", "type": "relation", "to": "people"}]))
    for to in ("crm.contact", "person", "crm.product"):
        d = _logic_form()
        d["views"][0]["lines"]["fields"][0]["to"] = to
        one(d, "$.views[0].lines.fields[0].to", contains="object of this app only")
        d = _logic_form(inputs=[{"key": "who", "type": "relation", "to": to}])
        one(d, "$.views[0].inputs[0].to", contains="object of this app only")
    assert validate_manifest(_logic_form()) == []  # `item` is an object of the app


def test_the_lines_cap_is_required_and_bounded() -> None:
    for cap in (0, 51):
        d = _logic_form()
        d["views"][0]["lines"]["max"] = cap
        assert any(p.startswith("$.views[0].lines.max") for p in _paths(d)), cap
    d = _logic_form()
    del d["views"][0]["lines"]["max"]
    assert any(p.startswith("$.views[0].lines") for p in _paths(d))


def test_a_logic_action_is_never_a_view_source_even_with_no_catalog() -> None:
    d = _logic_form()
    d["views"].append({"id": "list", "block": "table", "source": {"action": "post"}})
    one(d, "$.views[1].source.action", contains=SOURCE_NOT_A_READ)


@pytest.mark.parametrize(
    "catalog",
    [None, {"logic:post_stock": ""}, {"logic:post_stock": "Z"},
     {"logic:post_stock": "A"}, {"logic:post_stock": "B"}],
)
def test_a_logic_action_is_refused_as_a_view_source_for_each_catalog_class(catalog) -> None:
    """STU task 4848. Main's agreement test leaves `logic:` cases out, so this
    test holds them: no catalog, an empty class, a bad letter, A and B all refuse.
    Mutation: let class A pass for a logic action -> red."""
    errors = validate_manifest(_sourced("logic:post_stock"),
                               catalog=None if catalog is None else {**CATALOG, **catalog})
    assert any(e.message.startswith(SOURCE_NOT_A_READ) for e in errors), catalog


# --- STU task 4849: a row action on a table view ------------------------------


def _ledger(*row_actions: dict, **view: object) -> dict:
    """A ledger app with one table view and the given row actions."""
    table = {"id": "entries", "block": "table", "object": "entry",
             "row_actions": list(row_actions)}
    table.update(view)
    return {"studio": 1, "id": "ledger", "name": "Ledger", "purpose": "Keep a ledger.",
            "objects": [{"name": "entry", "fields": [{"key": "posting_id", "type": "text"},
                                                     {"key": "qty", "type": "number"}]}],
            "actions": [{"id": "entries", "uses": "object:entry.list"},
                        {"id": "reverse", "uses": "logic:ops_post_stock"},
                        {"id": "fetch", "uses": "integration:zoho.deal"}],
            "views": [table]}


_REVERSE = {"action": "reverse", "label": "Reverse", "args": {"reverses": "row.posting_id"},
            "confirm": True}


def test_a_table_takes_a_row_action_with_an_arg_bound_to_a_row_field() -> None:
    assert validate_manifest(_ledger(_REVERSE)) == []
    assert validate_manifest(_ledger({**_REVERSE, "args": {"id": "row.id"}})) == []
    assert validate_manifest(_ledger(_REVERSE), catalog={"logic:ops_post_stock": "B",
                                                         "integration:zoho.deal": "A"}) == []
    # The old string form of `actions` still holds.
    assert validate_manifest(_ledger(_REVERSE, actions=["reverse"])) == []


def test_a_row_action_names_a_declared_action() -> None:
    one(_ledger({**_REVERSE, "action": "undo"}), "$.views[0].row_actions[0].action",
        contains="not declared")


def test_a_row_action_that_can_write_asks_first() -> None:
    """Mutation: let a logic action pass with no `confirm` -> red."""
    one(_ledger({**_REVERSE, "confirm": False}), "$.views[0].row_actions[0].confirm",
        contains="asks first")
    # With no catalog, the class of a door op is unknown, so it counts as a write.
    fetch = {"action": "fetch", "label": "Fetch", "args": {"id": "row.id"}}
    one(_ledger(fetch), "$.views[0].row_actions[0].confirm", contains="asks first")
    # A known read may run with no question.
    assert validate_manifest(_ledger(fetch), catalog={"logic:ops_post_stock": "B",
                                                      "integration:zoho.deal": "A"}) == []


def test_a_row_action_arg_is_row_dot_a_field_of_the_object() -> None:
    """Mutation: drop the field check of the binding -> the unknown field passes, red."""
    one(_ledger({**_REVERSE, "args": {"reverses": "row.nope"}}),
        "$.views[0].row_actions[0].args.reverses", contains="not a field of object `entry`")
    for bad in ("posting_id", "row.", "row.Posting", "record.posting_id", "row.a.b"):
        one(_ledger({**_REVERSE, "args": {"reverses": bad}}),
            "$.views[0].row_actions[0].args.reverses", contains="row.<field>")
    one(_ledger({**_REVERSE, "args": {"Bad-Name": "row.id"}}), "$.views[0].row_actions[0].args",
        contains="lower case")
    one(_ledger({**_REVERSE, "args": {}}), "$.views[0].row_actions[0].args",
        contains="at least one arg")


def test_row_actions_sit_on_a_table_of_an_object_only() -> None:
    d = _ledger(_REVERSE, block="board")
    one(d, "$.views[0].row_actions", contains="table view")
    d = _ledger(_REVERSE)
    del d["views"][0]["object"]
    d["views"][0]["source"] = {"action": "entries"}
    one(d, "$.views[0].row_actions", contains="names an object")


def test_row_actions_are_capped_and_strict() -> None:
    four = _ledger(*[{**_REVERSE, "label": f"R{i}"} for i in range(4)])
    one(four, "$.views[0].row_actions", contains="at most 3")
    many = _ledger({**_REVERSE, "args": {f"a{i}": "row.id" for i in range(9)}})
    one(many, "$.views[0].row_actions[0].args")
    one(_ledger({**_REVERSE, "url": "x"}), "$.views[0].row_actions[0].url", contains="not a v1")
    one(_ledger({**_REVERSE, "label": " "}), "$.views[0].row_actions[0].label")
    for e in validate_manifest(_ledger({**_REVERSE, "args": {"reverses": "row.nope"},
                                        "confirm": False})):
        assert words(e.message) <= 25, e.message


# --- STU task 4849, round 2: constant body values of a row action -------------

_REVERSAL = {"action": "reverse", "label": "Reverse", "args": {"reverses": "row.posting_id"},
             "fixed": {"kind": "reversal"}, "confirm": True}


def test_a_row_action_sends_constants_with_its_bound_args() -> None:
    """The ledger shape: `kind: "reversal"` is a constant, `reverses` comes from the row."""
    assert validate_manifest(_ledger(_REVERSAL)) == []
    mixed = {**_REVERSAL, "fixed": {"kind": "reversal", "n": 2, "dry": False, "rate": 1.5}}
    assert validate_manifest(_ledger(mixed)) == []


def test_a_name_in_args_and_in_fixed_is_refused() -> None:
    """Mutation: drop the `name in ra.args` check -> red."""
    d = _ledger({**_REVERSAL, "fixed": {"reverses": "x"}})
    one(d, "$.views[0].row_actions[0].fixed.reverses", contains="in `args` and in `fixed`")


def test_fixed_is_capped_typed_and_named() -> None:
    five = _ledger({**_REVERSAL, "fixed": {f"c{i}": "x" for i in range(5)}})
    one(five, "$.views[0].row_actions[0].fixed", contains="at most 4")
    for bad in ("x" * 81, [1], {"a": 1}, None):
        one(_ledger({**_REVERSAL, "fixed": {"kind": bad}}),
            "$.views[0].row_actions[0].fixed.kind", contains="A constant is text")
    one(_ledger({**_REVERSAL, "fixed": {"Kind": "x"}}), "$.views[0].row_actions[0].fixed",
        contains="lower case")


def test_a_row_action_never_sends_a_tenant_a_member_or_the_form_key() -> None:
    for name in ("key", "org_id", "organization_id", "tenant_id", "member_email", "user_id"):
        one(_ledger({**_REVERSAL, "fixed": {name: "x"}}), "$.views[0].row_actions[0].fixed",
            contains="from the session")
        one(_ledger({**_REVERSAL, "args": {**_REVERSAL["args"], name: "row.id"}}),
            "$.views[0].row_actions[0].args", contains="from the session")



# --- OPM-1e-4: the words of the question of a row action ----------------------

_WORDED = {**_REVERSAL, "subject": "row.posting_id",
           "confirm_text": "This reverses the whole posting, each of its lines, not only this row."}


def test_a_row_action_takes_a_subject_field_and_a_question_text() -> None:
    assert validate_manifest(_ledger(_WORDED)) == []
    assert validate_manifest(_ledger({**_WORDED, "subject": "row.id"})) == []
    # A known read that asks may carry a text too.
    fetch = {"action": "fetch", "label": "Fetch", "args": {"id": "row.id"}, "confirm": True,
             "confirm_text": "This fetches the deal again."}
    assert validate_manifest(_ledger(fetch), catalog={"logic:ops_post_stock": "B",
                                                      "integration:zoho.deal": "A"}) == []


def test_the_subject_is_row_dot_a_field_of_the_object() -> None:
    """Mutation M8: drop the field check of ``subject`` -> the unknown field passes, red."""
    one(_ledger({**_WORDED, "subject": "row.nope"}), "$.views[0].row_actions[0].subject",
        contains="not a field of object `entry`")
    for bad in ("posting_id", "row.", "row.Posting", "row.a.b"):
        one(_ledger({**_WORDED, "subject": bad}), "$.views[0].row_actions[0].subject",
            contains="row.<field>")


def test_the_question_text_is_one_short_line_on_a_button_that_asks() -> None:
    """Mutation M9: drop the ``isprintable`` check -> the line break passes, red."""
    one(_ledger({**_WORDED, "confirm_text": "x" * 161}), "$.views[0].row_actions[0].confirm_text")
    one(_ledger({**_WORDED, "confirm_text": " "}), "$.views[0].row_actions[0].confirm_text")
    one(_ledger({**_WORDED, "confirm_text": "Two\nlines."}),
        "$.views[0].row_actions[0].confirm_text", contains="one line of plain text")
    read = {"action": "fetch", "label": "Fetch", "args": {"id": "row.id"},
            "confirm_text": "This fetches the deal again."}
    one(_ledger(read), "$.views[0].row_actions[0].confirm_text", contains="asks first",
        catalog={"logic:ops_post_stock": "B", "integration:zoho.deal": "A"})
    for e in validate_manifest(_ledger({**_WORDED, "subject": "row.nope",
                                        "confirm_text": "a\tb"})):
        assert words(e.message) <= 25, e.message


# --- STU-LY-5a: the steps of a form view -------------------------------------


def _stepped(steps: object = None, **view) -> dict:
    """An object with an autonumber, a lines relation and a computed field, and one form."""
    fields = [
        {"key": "name", "type": "text"}, {"key": "qty", "type": "number"},
        {"key": "note", "type": "text"}, {"key": "total", "type": "number"},
        {"key": "no", "type": "autonumber"},
        {"key": "rows", "type": "relation", "to": "row", "lines": "parent"},
    ]
    form = {"id": "new", "block": "form", "object": "order", **view}
    if steps is not None:
        form["steps"] = steps
    return {
        "studio": 1, "id": "orders", "name": "Orders", "purpose": "Orders.",
        "objects": [
            {"name": "order", "fields": fields, "rules": [
                {"name": "t", "kind": "formula", "target": "total",
                 "expr": {"fn": "mul", "args": [{"ref": "qty"}, {"num": "2"}]},
                 "rounding": "half_up"}]},
            {"name": "row", "fields": [{"key": "parent", "type": "relation", "to": "order"}]},
        ],
        "actions": [{"id": "add_order", "uses": "object:order.create"},
                    {"id": "run", "uses": "logic:run"}],
        "views": [form],
    }


def _step(*fields: str, title: str = "Step") -> dict:
    return {"title": title, "fields": list(fields)}


ALL_STEPS = [_step("name", "qty"), _step("note")]


def test_a_form_without_steps_is_valid_as_before() -> None:
    assert validate_manifest(_stepped()) == []
    assert Manifest.model_validate(_stepped()).views[0].steps is None


def test_steps_over_each_writable_field_are_valid() -> None:
    assert validate_manifest(_stepped(ALL_STEPS)) == []


@pytest.mark.parametrize("view", [
    {"source": {"object": "order"}, "object": None},
    {"object": None, "submit": "add_order"},
])
def test_steps_find_the_object_as_the_renderer_does(view) -> None:
    assert validate_manifest(_stepped(ALL_STEPS, **view)) == []
    one(_stepped([_step("name", "qty")], **view), "$.views[0].steps", contains="`note`")


def test_steps_cover_the_view_fields_when_it_names_them() -> None:
    assert validate_manifest(_stepped([_step("note")], fields=["note", "total", "no"])) == []
    one(_stepped([_step("note", "qty")], fields=["note"]), "$.views[0].steps[0].fields[1]")


def test_a_field_in_two_steps_is_refused() -> None:
    d = _stepped([_step("name", "qty"), _step("note", "name")])
    one(d, "$.views[0].steps[1].fields[1]", contains="one step only")
    d = _stepped([_step("name", "name", "qty", "note")])
    one(d, "$.views[0].steps[0].fields[1]", contains="one step only")


def test_a_field_in_no_step_is_refused() -> None:
    one(_stepped([_step("name", "qty")]), "$.views[0].steps", contains="`note`")


@pytest.mark.parametrize("key", ["ghost", "no", "rows", "total"])
def test_a_step_names_only_a_field_that_the_form_asks_for(key) -> None:
    d = _stepped([_step("name", "qty"), _step("note", key)])
    one(d, "$.views[0].steps[1].fields[1]", contains="not a field")


def test_a_rollup_target_is_left_out_too() -> None:
    d = _stepped(ALL_STEPS)
    d["objects"][1]["fields"][0]["hot"] = True
    d["objects"][0]["rules"] = [{"name": "t", "kind": "rollup", "target": "total",
                                 "source": "row", "via": "parent", "agg": "count"}]
    assert validate_manifest(d) == [], validate_manifest(d)


@pytest.mark.parametrize("block", ["table", "detail"])
def test_steps_on_another_block_are_refused(block) -> None:
    one(_stepped(ALL_STEPS, block=block), "$.views[0].steps", contains="form view")


_INPUT = [{"key": "a", "type": "text"}]


@pytest.mark.parametrize("view", [
    {"object": None, "submit": "run", "inputs": _INPUT},
    {"object": None, "submit": "run", "lines": {"fields": _INPUT, "max": 3}},
    {"object": None, "submit": "run"},
    {"inputs": _INPUT},
    {"lines": {"fields": _INPUT, "max": 3}},
])
def test_steps_on_a_logic_form_are_refused(view) -> None:
    one(_stepped(ALL_STEPS, **view), "$.views[0].steps", contains="takes no steps")


def test_steps_need_an_object() -> None:
    one(_stepped(ALL_STEPS, object=None), "$.views[0].steps", contains="names its object")


@pytest.mark.parametrize("title", ["", "   ", "a\tb", "a\x00", "a\x9f", "x" * (MAX_STEP_TITLE + 1)])
def test_a_step_title_is_plain_and_short(title) -> None:
    d = _stepped([_step("name", "qty", "note", title=title)])
    one(d, "$.views[0].steps[0].title")


def test_a_step_title_at_the_cap_is_valid() -> None:
    d = _stepped([_step("name", "qty", "note", title="x" * MAX_STEP_TITLE)])
    assert validate_manifest(d) == []


def test_a_step_needs_a_title_and_a_field() -> None:
    one(_stepped([{"fields": ["name", "qty", "note"]}]), "$.views[0].steps[0].title")
    d = _stepped([_step("name", "qty", "note"), _step()])
    one(d, "$.views[0].steps[1].fields")


def test_an_empty_step_list_is_refused() -> None:
    one(_stepped([]), "$.views[0].steps")


@pytest.mark.parametrize("count", range(1, MAX_FORM_STEPS + 1))
def test_each_step_count_up_to_the_cap_is_valid(count) -> None:
    keys = [f"f{i}" for i in range(count)]
    d = _stepped([_step(k) for k in keys])
    d["objects"] = [{"name": "order", "fields": [{"key": k, "type": "text"} for k in keys]}]
    assert validate_manifest(d) == [], validate_manifest(d)


def test_one_step_over_the_cap_is_refused() -> None:
    keys = [f"f{i}" for i in range(MAX_FORM_STEPS + 1)]
    d = _stepped([_step(k) for k in keys])
    d["objects"] = [{"name": "order", "fields": [{"key": k, "type": "text"} for k in keys]}]
    one(d, "$.views[0].steps")


# --- SHARE-2a: the level check never raises, and hides no refusal of before ---


def _pay_object(level=None, **patch) -> dict:
    number = {"type": "number"}
    level = {} if level is None else {"sensitivity": level}
    ref = {"fn": "add", "args": [{"ref": "a"}, {"ref": "a"}]}
    return {"name": "pay", "fields": [{"key": "a", **number, **level}, {"key": "total", **number}],
            "rules": [{"name": "sum", "kind": "formula", "target": "total", "expr": ref,
                       "rounding": "half_up"}], **patch}


def _broken_objects(level) -> dict[str, list]:
    pay = _pay_object(level)
    a, total = pay["fields"]
    rule = pay["rules"][0]
    gone = {"fn": "add", "args": [{"ref": "gone"}, {"ref": "a"}]}
    roll = {"name": "all", "kind": "rollup", "target": "total", "source": "gone", "via": "pay",
            "agg": "sum", "field": "a"}
    link = {"key": "run", "type": "relation", "to": "nope"}

    def fields(*more) -> list:
        return [_pay_object(level, fields=list(more))]

    def rules(*more) -> list:
        return [_pay_object(level, rules=list(more))]

    return {
        "a name used twice": [pay, pay],
        "a name used twice, other fields": [pay, {"name": "pay", "fields": [link]}],
        "a key used twice": fields(a, a, total),
        "a key used twice, other type": fields(a, {**a, "type": "text"}, total),
        "a rule reads no field": rules({**rule, "expr": gone}),
        "a rule fills no field": rules({**rule, "target": "gone"}),
        "a rule used twice": rules(rule, rule),
        "a roll-up of no object": rules(roll),
        "a rule that is no dict": rules(3, None),
        "rules that are no list": [_pay_object(level, rules={"a": 1})],
        "an object that is no dict": [pay, 3, None],
        "a field that is no dict": fields(a, 3, total),
        "a relation to no object": fields(a, total, link),
        "a lines relation to no object": fields(a, total, {**link, "many": True, "lines": "pay"}),
        "a relation with no target": fields(a, total, {"key": "run", "type": "relation"}),
        "an access that does not parse": [_pay_object(level, access=[{"role": 3}])],
        "a name that is no text": [_pay_object(level, name=[])],
    }


@pytest.mark.parametrize("name", list(_broken_objects(None)))
@pytest.mark.parametrize("level", [None, "personal"])
def test_a_broken_manifest_gives_the_same_problems_with_the_level_check(name, level, monkeypatch):
    from acb_common import studio_manifest

    d = doc(objects=[*EXAMPLE["objects"], *_broken_objects(level)[name]])
    found = [(e.path, e.message) for e in validate_manifest(d, catalog=CATALOG)]
    monkeypatch.setattr(studio_manifest, "_check_levels", lambda *_: None)
    assert found == [(e.path, e.message) for e in validate_manifest(d, catalog=CATALOG)] != []


def test_two_objects_with_one_name_say_used_twice():
    d = doc(objects=[*EXAMPLE["objects"], _pay_object(), _pay_object()])
    one(d, "$.objects[2]", contains="`pay` is used twice")


def test_the_hash_walks_only_a_document_with_a_signed_zero():
    """STU-ISO-1. The fast path gives the hash of the full walk, for each shape."""
    from acb_common import studio_manifest as sm

    for doc in ({"a": -0.0}, {"a": [0.0, (-0.0, 1)], "b": {"c": -0.05}}, {"a": "-0.0", "b": 0},
                {"a": (1, 2.5, None, True)}, {"é": "\ud800", "z": -0.0}, [], None, {"n": -0.01}):
        whole = sm._sorted_json(sm._canonical(doc))
        assert sm.manifest_hash(doc) == hashlib.sha256(
            whole.encode("utf-8", "surrogatepass")).hexdigest(), doc


# ── BRAIN-8b-2: a table view of CRM records or project tasks ──


def _core_doc(view: dict | None = None, *, uses: str = "crm.list_deals", **patch) -> dict:
    return {
        "studio": 1, "id": "claims", "name": "Claims", "purpose": "See the deals.",
        "objects": [{"name": "visit", "fields": [{"key": "title", "type": "text"}, {"key": "photo", "type": "file"}]}],
        "actions": [{"id": "deals", "uses": uses}, {"id": "visits", "uses": "object:visit.list"},
                    {"id": "visit_drop", "uses": "object:visit.delete"}],
        "views": [{"id": "deals", "block": "table", "source": {"action": "deals"}, "columns": ["name", "amount"],
                   **(view or {})}],
        **patch}


@pytest.mark.parametrize("uses", sorted(STUDIO_LIST_COLUMNS))
def test_a_table_shows_each_core_list_with_known_columns(uses):
    every = [key for key, _, _ in STUDIO_LIST_COLUMNS[uses]]
    catalog = {uses: "A"}
    assert validate_manifest(_core_doc({"columns": every}, uses=uses), catalog=catalog) == []
    assert validate_manifest(_core_doc({"columns": every[:1]}, uses=uses), catalog=catalog) == []
    one(_core_doc({"columns": []}, uses=uses), "$.views[0].columns", contains=every[0])
    one(_core_doc({"columns": [every[0], "custom"]}, uses=uses), "$.views[0].columns[1]", contains=every[-1])
    one(_core_doc({"columns": [every[0], every[0]]}, uses=uses), "$.views[0].columns[1]", contains="twice")


@pytest.mark.parametrize(("key", "value"), [
    ("object", "visit"), ("fields", ["title"]), ("actions", ["visits"]), ("submit", "visit_drop"),
    ("emphasis", "card"), ("cover", "photo"), ("card", {"title": "name"}), ("sort", "amount"),
    ("group_by", "status_name"), ("start", "created_at"), ("end", "created_at"),
    ("row_actions", [{"label": "Drop", "action": "visit_drop", "confirm": True, "args": {"id": "row.id"}}]),
])
def test_a_core_table_takes_no_key_of_an_object_view(key, value):
    """Mutation: drop the key from ``_NO_CORE_KEYS``."""
    found = [e for e in validate_manifest(_core_doc({key: value}))
             if e.path == f"$.views[0].{key}" and "crm.list_deals" in e.message]
    assert len(found) == 1, validate_manifest(_core_doc({key: value}))


@pytest.mark.parametrize("extra", [{"object": "visit"}, {"args": {"include_archived": True}}])
def test_the_source_of_a_core_table_holds_the_action_only(extra):
    (key,) = extra
    one(_core_doc({"source": {"action": "deals", **extra}}), f"$.views[0].source.{key}", contains="takes no")


@pytest.mark.parametrize("block", ["board", "chart", "stat", "detail", "calendar", "form"])
def test_no_other_block_shows_a_core_list(block):
    one(_core_doc({"block": block}), "$.views[0].source.action", contains="Only a table view")


def test_a_table_of_a_core_get_is_refused():
    one(_core_doc(uses="crm.get_deal"), "$.views[0].source.action", contains="list read")


def test_a_core_table_has_no_bulk_action_and_no_rail_count():
    """Mutation: count the core table in ``_check_nav``."""
    page = {"id": "p", "title": "Deals", "layout": "table_workspace", "regions": {"main": ["deals"]}}
    assert validate_manifest(_core_doc(pages=[page])) == []
    one(_core_doc(pages=[{**page, "bulk": ["visit_drop"]}]), "$.pages[0].bulk", contains="object of this app")
    nav = [{"title": "Main", "rows": [{"page": "p", "label": "Deals", "count": True}]}]
    one(_core_doc(pages=[page], nav=nav), "$.nav[0].rows[0].count", contains="to count")


@pytest.mark.parametrize("layout", ["list_detail", "work_queue", "approval_queue"])
def test_a_core_table_is_never_the_list_of_a_queue(layout):
    """No row of it opens a record, so the `detail` region would stay empty."""
    d = _core_doc()
    d["views"].append({"id": "one", "block": "detail", "object": "visit"})
    d["pages"] = [{"id": "q", "title": "Q", "layout": layout, "regions": {"list": ["deals"], "detail": ["one"]}}]
    one(d, "$.pages[0].regions.list[0]", contains="table_workspace")


def test_a_core_table_counts_as_an_outside_read():
    """The no-save rule reads the declared actions, so a view names an action and never a list."""
    assert outside_reads(_core_doc()).core is True
    bare = _core_doc({"source": {"action": "crm.list_deals"}}, actions=[])
    assert [e.path for e in validate_manifest(bare)] == ["$.views[0].source.action"]


def test_a_view_of_an_object_keeps_its_answers():
    """The check of BRAIN-8b-2 reads a core source only."""
    view = {"source": {"action": "visits"}, "object": "visit", "columns": ["title"], "sort": "title"}
    assert validate_manifest(_core_doc(view)) == []


def test_the_shape_errors_of_one_check_have_a_cap(monkeypatch):
    """STU-ISO-1. A small manifest can hold 32,000 empty fields. Mutation: drop the cut in
    ``_structure_errors``."""
    from acb_common import studio_manifest

    monkeypatch.setattr(studio_manifest, "MAX_SHAPE_ERRORS", 10)
    doc = {"studio": 1, "id": "v", "name": "V", "purpose": "P.",
           "objects": [{"name": "visit", "fields": [{}] * 100}]}
    assert 0 < len(validate_manifest(doc)) <= 20
    # The first error of this item is dropped as noise. A cut before the filter said "valid".
    monkeypatch.setattr(studio_manifest, "MAX_SHAPE_ERRORS", 1)
    assert validate_manifest({"studio": 1, "id": "v", "name": "V", "purpose": "P.",
                              "connections": [{"a": 1}]})
