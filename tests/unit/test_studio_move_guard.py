"""STU-MCP S3b (``ai_studio.md`` §6.9, SHARE-2): the guard of a migration, with no database.

Code: ``objects_store.move_guard``. An agent writes the draft and the records, and
it reads each refusal. So a refusal that depends on a hidden value answers a
guess. The guard decides from the definitions only.
"""
from __future__ import annotations

from typing import Any

import pytest
from acb_common.studio_rules import parse_rules
from gateway.studio import objects_store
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
