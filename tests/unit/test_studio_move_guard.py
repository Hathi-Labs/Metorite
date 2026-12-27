"""STU-MCP S3b (``ai_studio.md`` §6.9, SHARE-2): the guard of a migration, with no database.

Code: ``objects_store.move_guard``. An agent writes the draft and the records, and
it reads each refusal. So a refusal that depends on a hidden value answers a
guess. The guard decides from the definitions only.
"""
from __future__ import annotations

import dataclasses
from typing import Any

import pytest
from acb_common.studio_fields import FieldError
from acb_common.studio_rules import parse_rules
from gateway.studio import data_publish, objects_store
from gateway.studio.objects_store import move_guard


def _live(entry: dict[str, Any], oid: str) -> Any:
    fields, _ = objects_store.manifest_object(entry, None)
    return objects_store.StudioObject(**{
        **{f: None for f in objects_store.StudioObject.__dataclass_fields__},
        "id": oid, "name": entry["name"], "fields": tuple(fields), "append_only": False,
        "constraints": parse_rules(entry.get("rules") or [])})


def _pay(rules: list[Any], **more: Any) -> list[dict[str, Any]]:
    return [
        {"name": "pay", "fields": [
            {"key": "salary", "type": "number", "sensitivity": "personal"},
            {"key": "bonus", "type": "number"}, {"key": "hours", "type": "number"},
            {"key": "total", "type": "number"}, {"key": "note", "type": "text"}],
         "rules": rules, **more},
        {"name": "line", "fields": [
            {"key": "pay", "type": "relation", "to": "pay", "hot": True},
            {"key": "qty", "type": "number", "hot": True}, {"key": "memo", "type": "text"}]},
        {"name": "other", "fields": [{"key": "memo", "type": "text"}]}]


def _guard(old: list[Any], new: list[Any]) -> Any:
    return move_guard([_live(e, e["name"]) for e in old], new, {})


def _sum(target: str, *keys: str) -> dict[str, Any]:
    return {"name": f"f_{target}", "kind": "formula", "target": target, "rounding": "half_up",
            "expr": {"fn": "add", "args": [{"ref": k} for k in keys]}}


ROLL = {"name": "roll", "kind": "rollup", "target": "bonus", "source": "line", "via": "pay",
        "field": "qty", "agg": "sum"}


def test_a_key_that_a_rule_reads_beside_a_hidden_one_is_pinned() -> None:
    guard = _guard(_pay([_sum("total", "salary", "hours")]), _pay([_sum("total", "salary", "hours")]))
    assert guard.problems == ()
    assert guard.secret["pay"] == {"salary", "total"}
    assert guard.pinned == {"pay": {"hours"}}
    assert guard.stay == {"pay"}


def test_the_pin_follows_a_rollup_to_the_table_that_it_reads() -> None:
    """``bonus`` is a sum of the lines, and a rule reads it beside ``salary``. A new
    line changes the sum, so it could test the salary too."""
    rules = [_sum("total", "salary", "bonus"), ROLL]
    guard = _guard(_pay(rules), _pay(rules))
    assert guard.pinned == {"pay": {"bonus"}, "line": {"pay", "qty"}}
    assert guard.stay == {"pay", "line"}


@pytest.mark.parametrize("change", ["type", "required", "gone", "table", "rule"])
def test_a_draft_that_could_test_a_hidden_value_is_refused(change) -> None:
    new = _pay([])
    field = new[0]["fields"][0]
    if change == "type":
        field["type"] = "text"
    elif change == "required":
        field["required"] = True
    elif change == "gone":
        new[0]["fields"].pop(0)
    elif change == "table":
        new.pop(0)
        new[0]["fields"].pop(0)
    else:
        new = _pay([_sum("total", "salary", "hours")])
    [problem] = _guard(_pay([]), new).problems
    assert problem[0] == "pay"
    assert problem[1] == ("salary" if change in ("type", "required", "gone") else None)


def test_a_rule_with_no_hidden_key_pins_nothing() -> None:
    guard = _guard(_pay([]), _pay([_sum("total", "bonus", "hours")]))
    assert (guard.problems, guard.pinned, guard.stay) == ((), {}, {"pay"})


def test_a_table_that_a_hidden_relation_names_loses_no_record() -> None:
    old = _pay([])
    old[2]["fields"].append({"key": "of", "type": "relation", "to": "line",
                             "sensitivity": "personal"})
    guard = _guard(old, old)
    assert guard.stay == {"pay", "other", "line"}


@pytest.mark.parametrize("target", ["salary", "hours"])
def test_no_new_rule_fills_a_hidden_or_a_pinned_key(target) -> None:
    """A new formula over visible fields writes over each hidden value, or it sets the
    pinned key that an import may not set."""
    old = [_sum("total", "salary", "hours")]
    guard = _guard(_pay(old), _pay([*old, _sum(target, "bonus", "bonus")]))
    assert ("pay", target) in {p[:2] for p in guard.problems}


def test_no_new_rollup_fills_a_pinned_key() -> None:
    old = [_sum("total", "salary", "bonus")]
    assert [p[:2] for p in _guard(_pay(old), _pay([*old, ROLL])).problems] == [("pay", "bonus")]


def test_a_pinned_key_keeps_its_definition_and_may_go_with_its_rule() -> None:
    old = [_sum("total", "salary", "hours")]
    new = _pay(old)
    new[0]["fields"][2]["required"] = True
    assert [p[:2] for p in _guard(_pay(old), new).problems] == [("pay", "hours")]
    new = _pay([])
    new[0]["fields"].pop(2)
    assert _guard(_pay(old), new).problems == ()


def test_a_lookup_by_a_hidden_key_pins_what_it_reads() -> None:
    """A lookup that finds its row by a hidden key answers a guess: no row, or one."""
    old = _pay([])
    old[0]["fields"][0].update(type="text", hot=True)
    old[2]["fields"] += [{"key": "ref", "type": "text"}, {"key": "who", "type": "text"}]
    old[2]["rules"] = [{"name": "look", "kind": "lookup", "target": "who", "source": "pay",
                        "field": "note", "match": [{"field": "salary", "ref": "ref"}]}]
    assert _guard(old, old).pinned == {"other": {"ref"}, "pay": {"note"}}


def test_a_rollup_of_a_hidden_amount_pins_the_line() -> None:
    """The agent could pick the hidden amounts that one sum holds."""
    old = _pay([ROLL])
    old[1]["fields"][1]["sensitivity"] = "personal"
    assert _guard(old, old).pinned == {"line": {"pay"}}


def test_the_size_of_a_hidden_value_decides_no_answer() -> None:
    fields, _ = objects_store.manifest_object({"name": "note", "fields": [
        {"key": "pay", "type": "number", "sensitivity": "personal"},
        {"key": "body", "type": "longText"}, {"key": "more", "type": "longText"}]}, None)
    big = "x" * (objects_store.MAX_RECORD_BYTES - 30)
    for before in ({}, {"pay": 1}, {"pay": 10**14}):
        objects_store.check_move_size(fields, {"pay"}, {"body": "x"}, before)
        with pytest.raises(objects_store.RecordError):
            objects_store.check_move_size(fields, {"pay"}, {"body": big}, before)
        # A record that is this large already may stay as it is.
        objects_store.check_move_size(fields, {"pay"}, {"body": big}, {**before, "body": big})


@pytest.mark.parametrize("staged", [("other", {"memo": "x"}), ("other", None), ("line", {"memo": "x"})])
def test_no_staged_record_changes_a_table_of_one_logic_module(staged) -> None:
    """OPM-1a. Only the module writes the table: no change, no removal and no move out."""
    old = _pay([])
    old[2]["writer"] = "keeper"
    live = [dataclasses.replace(_live(e, e["name"]), writer=e.get("writer")) for e in old]
    work = data_publish._work(old, live, move_guard(live, old, {}))
    body = {"data": {"memo": "a"}, "created_by": "a@b.test", "updated_by": "a@b.test",
            "created_at": "2026-01-01", "updated_at": "2026-01-01"}
    data_publish._old_record(work, "other", "r1", body, staged)
    data_publish._new_record(work, "r2", "other", {"memo": "n"})
    assert ["Only a logic module" in p["message"] for p in work.problems] == [True, True]
    assert work.records == [] and work.removed == {}
    # A record that no import sent stays.
    data_publish._old_record(work, "other", "r3", body, None)
    assert [r.id for r in work.records] == ["r3"]


_FLOW = parse_rules([{"name": "flow", "kind": "state_machine", "field": "s", "initial": "open",
                      "moves": [{"from": "open", "to": "done"}]}])


@pytest.mark.parametrize("data, before, want", [
    ({}, None, "open"), ({"s": ""}, None, "open"), ({"s": "done"}, None, "done"),
    ({}, {"t": 1}, "open"), ({"s": "old"}, {"s": "old"}, "old"), ({"s": "done"}, {"s": "old"}, "done"),
])
def test_a_migration_gives_each_sent_record_a_state(data, before, want) -> None:
    """Without one, ``check_move`` refuses each later move of the record."""
    assert objects_store.start_states(_FLOW, data, before, ())["s"] == want


@pytest.mark.parametrize("data, before", [
    ({}, {"s": "open"}), ({"s": None}, {"s": "old"}), ({"s": "no"}, None), ({"s": ["open"]}, None),
    ({"s": "no"}, {"s": "open"}),
])
def test_a_migration_takes_no_state_away(data, before) -> None:
    with pytest.raises(FieldError) as caught:
        objects_store.start_states(_FLOW, data, before, ())
    assert caught.value.field == "s"


@pytest.mark.parametrize("before", [{}, {"s": "open"}, {"s": "SECRET"}])
def test_a_hidden_state_gives_one_answer(before) -> None:
    assert objects_store.start_states(_FLOW, {}, before, {"s"}) == {}


def test_a_migration_holds_the_limit_of_files() -> None:
    fields, _ = objects_store.manifest_object(
        {"name": "a", "fields": [{"key": "f", "type": "file", "many": True}]}, None)
    many = {"f": [{"id": str(i)} for i in range(objects_store.MAX_FILES_PER_FIELD + 1)]}
    objects_store.check_file_counts(fields, many, many)
    objects_store.check_file_counts(fields, {"f": many["f"][1:]}, None)
    with pytest.raises(FieldError):
        objects_store.check_file_counts(fields, many, {})
