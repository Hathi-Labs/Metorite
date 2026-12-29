"""The core types and the one check of a company model body (WS-ONT ONT-1a).

Spec: ``project-docs/specs/company_model.md`` §3.2 and §3.3. Each refusal has
one case that asserts its path.
"""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
from typing import Any

import pytest
from acb_common import company_types as ct
from acb_common.studio_fields import MAX_FIELDS_PER_OBJECT
from gateway.crm_sync import catalogue as cat

_IDS = ("person", "company", "deal", "invoice", "thread", "task", "page", "project",
        "event", "document")


def _type(type_id: str, **more: Any) -> dict[str, Any]:
    return {"id": type_id, "name": type_id.title(), "meaning": "A thing.", "area": "sales", **more}


def _body(**parts: Any) -> dict[str, Any]:
    return {"areas": [{"id": "sales", "name": "Sales"}], **parts}


def _attr(**spec: Any) -> dict[str, Any]:
    return _body(types=[_type("item", attributes=[{"key": "a", "type": "text", **spec}])])


def _link(**more: Any) -> dict[str, Any]:
    return {"id": "l1", "name": "places", "from": "company", "to": "deal",
            "count": "one_many", **more}


def _rule(**more: Any) -> dict[str, Any]:
    return {"id": "r1", "text": "A rule.", "area": "sales", "types": ["deal"], **more}


def _measure(**more: Any) -> dict[str, Any]:
    return {"id": "m1", "name": "Value", "meaning": "A sum.", "area": "sales",
            "types": ["deal"], **more}


def _paths(body: Any, layer: str = "pack", **known: Any) -> list[str]:
    return [p.path for p in ct.validate_model(body, layer=layer, **known)]


def test_the_core_types_are_the_ten_of_the_spec_in_order() -> None:
    assert tuple(ct.CORE_TYPES) == _IDS
    for meaning in ct.CORE_TYPES.values():
        assert meaning.strip().endswith(".")
    with pytest.raises(TypeError):
        ct.CORE_TYPES["item"] = "x"  # type: ignore[index]


def test_the_type_id_rule_matches_the_source_map() -> None:
    assert cat._SLUG.pattern == ct.TYPE_ID_PATTERN
    assert cat.UNMAPPED in ct.RESERVED_TYPE_IDS


# --- the refusals, in the order of the contract ------------------------------

_P = "types[0].attributes[0]"

REFUSALS: list[tuple[str, dict[str, Any], str]] = [
    # 1. kind_of is a core id only.
    ("kind_of_pack_id", _body(types=[_type("item"), _type("part", kind_of="item")]),
     "types[1].kind_of"),
    ("kind_of_unknown", _body(types=[_type("item", kind_of="thing")]), "types[0].kind_of"),
    ("kind_of_list", _body(types=[_type("item", kind_of=["task"])]), "types[0].kind_of"),
    # 2. A field type outside the one list.
    ("field_type", _attr(type="colour"), f"{_P}.type"),
    # 3. A duplicate type name or id.
    ("type_id_twice", _body(types=[_type("item"), _type("item", name="Other")]), "types[1].id"),
    ("type_name_twice", _body(types=[_type("item", name="Part"), _type("part", name=" PART ")]),
     "types[1].name"),
    # 4. A core id, a reserved word, or a bad id.
    ("core_id", _body(types=[_type("deal")]), "types[0].id"),
    ("reserved_id", _body(types=[_type("unmapped")]), "types[0].id"),
    ("bad_id", _body(types=[_type("Item")]), "types[0].id"),
    ("long_id", _body(types=[_type("a" * 41)]), "types[0].id"),
    # 5. A missing or unknown area.
    ("no_area", _body(types=[{"id": "item", "name": "Item", "meaning": "A thing."}]),
     "types[0].area"),
    ("unknown_area", _body(rules=[_rule(area="ops")]), "rules[0].area"),
    ("unknown_question_area",
     _body(questions=[{"id": "q1", "text": "Why?", "area": "ops"}]), "questions[0].area"),
    # 6. An unknown key, or a wrong container.
    ("top_key", _body(extra=[]), "extra"),
    ("item_key", _body(types=[_type("item", color="red")]), "types[0].color"),
    ("attribute_key", _attr(color="red"), f"{_P}.color"),
    ("top_container", _body(types={}), "types"),
    ("item_container", _body(types=["item"]), "types[0]"),
    ("states_container", _body(types=[_type("item", states="open")]), "types[0].states"),
    # 7. Empty or unstorable text, and the caps.
    ("empty_name", _body(types=[_type("item", name="  ")]), "types[0].name"),
    ("nul_meaning", _body(types=[_type("item", meaning="a\x00b")]), "types[0].meaning"),
    ("surrogate_text", _body(rules=[_rule(text="\ud800")]), "rules[0].text"),
    ("long_name", _body(types=[_type("item", name="n" * 81)]), "types[0].name"),
    ("long_meaning", _body(measures=[_measure(meaning="m" * 501)]), "measures[0].meaning"),
    ("too_many_items", _body(questions=[{}] * 201), "questions"),
    ("too_many_states", _body(types=[_type("item", states=[f"s{i}" for i in range(41)])]),
     "types[0].states"),
    ("too_many_attributes",
     _body(types=[_type("item", attributes=[{}] * (MAX_FIELDS_PER_OBJECT + 1))]),
     "types[0].attributes"),
    # 8. A duplicate state, attribute key, part id or link.
    ("state_twice", _body(types=[_type("item", states=["Open", "open"])]), "types[0].states[1]"),
    ("attribute_twice",
     _body(types=[_type("item", attributes=[{"key": "a", "type": "text"}] * 2)]),
     "types[0].attributes[1].key"),
    ("part_id_twice", _body(rules=[_rule(), _rule()]), "rules[1].id"),
    ("link_twice", _body(links=[_link(), _link(id="l2", name="Places ")]), "links[1]"),
    # 9. An end or a type that is not known.
    ("link_from", _body(links=[_link(**{"from": "item"})]), "links[0].from"),
    ("link_to", _body(links=[_link(to="item")]), "links[0].to"),
    ("link_count", _body(links=[_link(count="many")]), "links[0].count"),
    ("rule_type", _body(rules=[_rule(types=["deal", "item"])]), "rules[0].types[1]"),
    ("measure_no_type", _body(measures=[_measure(types=[])]), "measures[0].types"),
    ("area_core_type",
     {"areas": [{"id": "sales", "name": "Sales", "core_types": ["item"]}]},
     "areas[0].core_types[0]"),
    # 10. A store concern on an attribute.
    ("hot", _attr(hot=True), f"{_P}.hot"),
    ("lines", _attr(lines="x"), f"{_P}.lines"),
    ("fill", _attr(fill="author"), f"{_P}.fill"),
    ("sensitivity", _attr(sensitivity="personal"), f"{_P}.sensitivity"),
    # 11. A relation to something that is not a known type id.
    ("relation_unknown", _attr(type="relation", to="item2"), f"{_P}.to"),
    ("relation_dotted", _attr(type="relation", to="crm.deal"), f"{_P}.to"),
    ("relation_no_target", _attr(type="relation"), f"{_P}.to"),
]


@pytest.mark.parametrize(("body", "path"), [r[1:] for r in REFUSALS],
                         ids=[r[0] for r in REFUSALS])
def test_each_refusal_gives_one_problem_at_its_path(body: dict[str, Any], path: str) -> None:
    assert _paths(body) == [path]


def test_an_unknown_layer_is_refused() -> None:
    assert _paths({}, layer="core") == ["layer"]


# --- what passes -------------------------------------------------------------

PACK: dict[str, Any] = {
    "areas": [
        {"id": "sales", "name": "Sales", "core_types": ["deal", "invoice"]},
        {"id": "procurement", "name": "Procurement"},
    ],
    "types": [
        _type("customer", kind_of="company", attributes=[
            {"key": "credit_days", "type": "number", "label": "Credit days"}]),
        _type("supplier", kind_of="company", area="procurement"),
        _type("item", area="procurement", kind_of=None),
        _type("purchase_order", name="Purchase order", area="procurement",
              states=["Draft", "Sent", "Received"], attributes=[
                  {"key": "promised_date", "type": "date"},
                  {"key": "supplier", "type": "relation", "to": "supplier"},
                  {"key": "buyer", "type": "relation", "to": "person"}]),
    ],
    "links": [
        _link(**{"from": "customer", "to": "deal"}),
        {"id": "supplied_by", "name": "is supplied by", "from": "item", "to": "supplier",
         "count": "many_many", "attributes": [{"key": "lead_days", "type": "number"}]},
    ],
    "rules": [_rule(area="procurement", types=["purchase_order"],
                    text="A large purchase order needs an approval.")],
    "measures": [_measure(area="procurement", types=["purchase_order"])],
    "questions": [{"id": "owner_risk", "text": "Which risks cost us the most this week?"},
                  {"id": "late", "text": "Which orders are late?", "area": "procurement"}],
}


def test_a_valid_pack_body_passes() -> None:
    assert ct.validate_model(PACK, layer="pack") == []


def test_a_company_type_overrides_a_pack_type() -> None:
    body = {"types": [_type("supplier", area="procurement")]}
    assert _paths(body, "company", known_types=("supplier",), known_areas=("procurement",)) == []


def test_known_types_and_areas_of_a_lower_layer_are_usable() -> None:
    body = {"rules": [_rule(area="procurement", types=["item", "task"])]}
    assert _paths(body, "company", known_types=("item",), known_areas=("procurement",)) == []
    assert _paths(body, "company") == ["rules[0].area", "rules[0].types[0]"]


def test_provenance_keys_pass_and_the_body_round_trips() -> None:
    body = copy.deepcopy(PACK)
    proof = {"basis": "pack", "confidence": 0.5, "version": 1}
    for items in body.values():
        for item in items:
            item.update(proof)
    body["types"][0]["attributes"][0].update(proof)
    before = copy.deepcopy(body)
    again = json.loads(json.dumps(body))
    assert ct.validate_model(again, layer="pack") == []
    assert ct.validate_model(body, layer="pack") == []
    assert body == before == again


# --- a name, a path and the length of the answer -------------------------------


def _no(part: dict[str, Any], key: str) -> dict[str, Any]:
    return {k: v for k, v in part.items() if k != key}


def _link_attr(**spec: Any) -> dict[str, Any]:
    return _body(links=[_link(attributes=[{"key": "a", "type": "text", **spec}])])


MISSING: list[tuple[str, dict[str, Any], str]] = [
    ("type_name", _body(types=[_no(_type("item"), "name")]), "types[0].name"),
    ("type_meaning", _body(types=[_no(_type("item"), "meaning")]), "types[0].meaning"),
    ("state_number", _body(types=[_type("item", states=[7])]), "types[0].states[0]"),
    ("state_long", _body(types=[_type("item", states=["s" * 81])]), "types[0].states[0]"),
    ("attribute_text", _body(types=[_type("item", attributes=["x"])]), "types[0].attributes[0]"),
    ("area_name", {"areas": [{"id": "sales"}]}, "areas[0].name"),
    ("link_name", _body(links=[_no(_link(), "name")]), "links[0].name"),
    ("link_attribute_hot", _link_attr(hot=True), "links[0].attributes[0].hot"),
    ("link_attribute_type", _link_attr(type="colour"), "links[0].attributes[0].type"),
    ("measure_name", _body(measures=[_no(_measure(), "name")]), "measures[0].name"),
    ("measure_area", _body(measures=[_measure(area="ops")]), "measures[0].area"),
    ("question_text", _body(questions=[{"id": "q1"}]), "questions[0].text"),
]


@pytest.mark.parametrize(("body", "path"), [r[1:] for r in MISSING],
                         ids=[r[0] for r in MISSING])
def test_each_part_needs_its_values(body: dict[str, Any], path: str) -> None:
    assert _paths(body) == [path]


def test_a_list_of_exactly_the_cap_passes() -> None:
    body = _body(
        types=[_type("item", states=[f"s{i}" for i in range(40)], attributes=[
            {"key": f"a{i}", "type": "text"} for i in range(MAX_FIELDS_PER_OBJECT)])],
        questions=[{"id": f"q{i}", "text": "Why?"} for i in range(200)])
    assert ct.validate_model(body, layer="pack") == []


def test_a_text_of_exactly_the_cap_passes() -> None:
    body = _body(types=[_type("item", name="n" * 80, meaning="m" * 500, states=["s" * 80])],
                 rules=[_rule(text="t" * 500)])
    assert ct.validate_model(body, layer="pack") == []


_FULL_WIDTH = "\uff30\uff41\uff52\uff54"  # "Part" in full-width letters

SAME_NAME: list[tuple[str, dict[str, Any], str]] = [
    ("full_width", _body(types=[_type("item", name="Part"), _type("part", name=_FULL_WIDTH)]),
     "types[1].name"),
    ("two_spaces", _body(types=[_type("item", name="Spare part"),
                                _type("part", name="Spare  part")]), "types[1].name"),
    ("no_break_space", _body(types=[_type("item", name="Spare part"),
                                    _type("part", name="Spare\u00a0part")]), "types[1].name"),
    ("state", _body(types=[_type("item", states=["Part received", "part   RECEIVED"])]),
     "types[0].states[1]"),
    ("link", _body(links=[_link(name="is in"), _link(id="l2", name="Is  in")]), "links[1]"),
]


@pytest.mark.parametrize(("body", "path"), [r[1:] for r in SAME_NAME],
                         ids=[r[0] for r in SAME_NAME])
def test_two_names_that_look_the_same_are_one_name(body: dict[str, Any], path: str) -> None:
    assert _paths(body) == [path]


@pytest.mark.parametrize("mark", ["\t", "\n", "\x07", "\u200b", "\u200d", "\u202e", "\ufeff"])
def test_a_name_holds_no_hidden_character(mark: str) -> None:
    name = f"Pa{mark}rt"
    assert _paths(_body(types=[_type("item", name=name)])) == ["types[0].name"]
    assert _paths(_body(types=[_type("item", states=[name])])) == ["types[0].states[0]"]
    assert _paths({"areas": [{"id": "sales", "name": name}]}) == ["areas[0].name"]
    assert _paths(_body(links=[_link(name=name)])) == ["links[0].name"]
    assert _paths(_body(measures=[_measure(name=name)])) == ["measures[0].name"]


#: "Kshatriya" with a ZWJ after the virama, and a Persian word with a ZWNJ.
JOINED = ["\u0915\u094d\u200d\u0937\u0924\u094d\u0930\u093f\u092f",
          "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",
          # Older Malayalam writes the last letter of a word as a virama and a ZWJ.
          "\u0d05\u0d35\u0d28\u0d4d\u200d",
          "\u0915\u094d\u200d \u0915", "(\u0915\u094d\u200d)",
          # Bengali and Kannada put the joiner before the virama: "RAB" and "rack".
          "\u09b0\u200d\u09cd\u09af\u09be\u09ac",
          "\u0cb0\u200d\u0ccd\u0caf\u0cbe\u0c95\u0ccd",
          "\u0995\u200c\u09cd\u09b7", "\u09b0\u200c\u09c3\u09b7"]


@pytest.mark.parametrize("name", JOINED, ids=["devanagari", "persian", "malayalam_word_end",
                                              "before_a_space", "before_a_bracket", "bengali",
                                              "kannada", "zwnj_virama", "zwnj_vowel_sign"])
def test_a_name_of_an_indic_or_persian_script_keeps_its_joiner(name: str) -> None:
    """Mutation: refuse each Cf character -> red. Mutation: compare with the joiner -> red."""
    assert _paths(_body(types=[_type("item", name=name)])) == []
    plain = name.replace("\u200c", "").replace("\u200d", "")
    assert _paths(_body(types=[_type("item", name=name), _type("part", name=plain)])) == [
        "types[1].name"]


@pytest.mark.parametrize("name", ["\u200d\u0915", "\u0915\u200d", "\u0915\u200d\u200d\u0937",
                                  "\u0915\u200d \u0937", "Caf\u00e9\u200ds", "\u0142\u200ca",
                                  "Cafe\u0301\u200ds", "\uff30\u200d\uff41", "\u0915\u200dA",
                                  "\u20b9\u200d\u0915", "\u0915\u200d\u20b9",
                                  "\u0915\u202e\u0937", "\u0915\u200b\u0937",
                                  "\u0915\u094d\u200dA", "\u0915\u20b9\u200d\u0915",
                                  "\u0915\u200d\u094d", "\u0915\u200d\u094dA"],
                         ids=["first", "last", "two", "before_a_space", "latin", "latin_zwnj",
                              "latin_with_a_mark", "full_width", "before_latin", "after_a_sign",
                              "before_a_sign", "bidi_override", "zero_width_space",
                              "virama_before_latin", "after_a_letter_and_a_sign",
                              "only_a_mark_after", "a_mark_then_latin"])
def test_a_joiner_that_joins_nothing_is_hidden(name: str) -> None:
    assert _paths(_body(types=[_type("item", name=name)])) == ["types[0].name"]


def test_a_very_long_attribute_key_is_never_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    """The normal form of 200,000 marks takes about a minute. Mutation: drop the
    length test before ``_once`` -> red."""
    seen: list[int] = []
    real = ct._same
    monkeypatch.setattr(ct, "_same", lambda text: seen.append(len(text)) or real(text[:100]))
    key = "a" + "\u0301" * 100_000 + "\u0316" * 100_000
    body = _body(types=[_type("item", attributes=[{"key": key, "label": "A", "type": "text"}])])
    assert _paths(body)
    assert max(seen) <= ct.MAX_NAME_CHARS


def test_two_area_names_and_two_measure_names_may_be_equal() -> None:
    body = {"areas": [{"id": "sales", "name": "Sales"}, {"id": "ops", "name": "Sales"}],
            "measures": [_measure(), _measure(id="m2")]}
    assert ct.validate_model(body, layer="pack") == []


@pytest.mark.parametrize(("body", "path"), [
    ({"a\ud800": []}, "a\\ud800"),
    (_body(types=[_type("item", **{"a\ud800": 1})]), "types[0].a\\ud800"),
    (_attr(**{"a\ud800": 1}), f"{_P}.a\\ud800"),
    ({"k" * 5000: []}, "k" * 40 + "..."),
    (_body(types=[_type("item", **{"k" * 5000: 1})]), "types[0]." + "k" * 40 + "..."),
    (_attr(**{"k" * 5000: 1}), f"{_P}." + "k" * 40 + "..."),
])
def test_a_path_holds_no_raw_key(body: dict[str, Any], path: str) -> None:
    assert _paths(body) == [path]
    path.encode("utf-8")


def test_the_problem_list_stops_at_its_cap() -> None:
    problems = ct.validate_model({f"k{i}": [] for i in range(500)}, layer="pack")
    assert len(problems) == ct.MAX_PROBLEMS + 1
    assert problems[-1] == ct.PartProblem("", ct.MORE_PROBLEMS)
    assert problems[-2].path == f"k{ct.MAX_PROBLEMS - 1}"
    full = ct.validate_model({f"k{i}": [] for i in range(ct.MAX_PROBLEMS)}, layer="pack")
    assert len(full) == ct.MAX_PROBLEMS
    assert full[-1].message != ct.MORE_PROBLEMS


# --- it never raises ---------------------------------------------------------


@pytest.mark.parametrize("junk", [None, [], 7, "x"])
def test_a_body_that_is_not_an_object_is_a_problem(junk: Any) -> None:
    assert _paths(junk) == [""]


@pytest.mark.parametrize("junk", [None, [[]], [{}], 7, [7], [None]])
@pytest.mark.parametrize("part", ["areas", "types", "links", "rules", "measures", "questions"])
def test_junk_in_a_list_is_a_problem(part: str, junk: Any) -> None:
    assert _paths({part: junk})


@pytest.mark.parametrize("junk", [[[]], [{}], {}, {"a": []}, 7])
def test_junk_in_each_item_value_is_a_problem_and_no_error(junk: Any) -> None:
    attribute = {"key": junk, "type": junk, "to": junk, "label": junk, "options": junk}
    item = {key: junk for keys in ct._PART_KEYS.values() for key in keys}
    for part, keys in ct._PART_KEYS.items():
        assert _paths({part: [{k: item[k] for k in keys}]})
    assert _paths(_body(types=[_type("item", attributes=[attribute])]))
    assert _paths(_attr(type="relation", to=junk))


def test_junk_in_the_known_ids_is_ignored() -> None:
    assert _paths({}, "company", known_types=([], 7), known_areas=({},)) == []


# --- the module is pure ------------------------------------------------------


def test_the_module_imports_no_gateway_sql_or_io_module() -> None:
    tree = ast.parse(Path(ct.__file__).read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
    assert names <= {"__future__", "re", "unicodedata", "collections.abc", "dataclasses",
                     "types", "typing", "acb_common.studio_fields"}, names
