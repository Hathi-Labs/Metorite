"""SHARE-2a (task 6585): the level of a field and the ``reveal`` of a grant, with no database.

Spec: ``project-docs/specs/ai_studio_rows/SHARE-2.md``. Code: ``studio_fields.py``,
``studio_access.py`` and ``studio_sensitivity.py``. The store is ``test_studio_sensitivity_r8.py``.

The table ``tests/fixtures/studio_sensitivity_cases.json`` holds one case for each refusal
that a manifest alone can show. ``draftProblems.test.ts`` reads the same table.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest
from acb_common import studio_access as sa
from acb_common.studio_consent import consent
from acb_common.studio_fields import (
    FieldError,
    check_can_be_hot,
    parse_field_spec,
    stored_field,
)
from acb_common.studio_manifest import validate_manifest
from acb_common.studio_rules import parse_rules
from acb_common.studio_sensitivity import LevelObject, level_problems, package_levels
from gateway.studio import objects_store as store

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "tests/fixtures/studio_sensitivity_cases.json").read_text(encoding="utf-8"))["cases"]
HEAD = {"studio": 1, "id": "pay_app", "name": "Pay", "purpose": "Pay runs.", "roles": ["hr"]}
ADD = {"fn": "add", "args": [{"ref": "a"}, {"ref": "b"}]}


def _field(key: str, level: str | None = None, kind: str = "number", **more: Any) -> Any:
    return parse_field_spec({"key": key, "type": kind, "sensitivity": level, **more})


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_a2_refuses_each_case_of_the_shared_table(case: dict[str, Any]) -> None:
    found = validate_manifest({**HEAD, "objects": case["objects"],
                               "exports": case.get("exports", [])})
    assert sorted({e.path for e in found}) == case["at"], [e.message for e in found]
    assert all(len(e.message.split()) <= 25 and not e.message.endswith("...") for e in found)


def test_a_normal_field_keeps_the_stored_spec_of_before() -> None:
    for level in (None, "normal"):
        assert "sensitivity" not in _field("a", level).stored_spec()
    spec = _field("a", "personal").stored_spec()
    assert spec["sensitivity"] == "personal"
    assert stored_field("a", "number", spec, False).level == "personal"


@pytest.mark.parametrize("raw", ["secret", 3, True, ["personal"], {}])
def test_a_stored_level_that_the_code_does_not_know_is_restricted(raw: Any) -> None:
    assert stored_field("a", "text", {"sensitivity": raw}, False).level == "restricted"


def test_a_restricted_field_cannot_turn_hot() -> None:
    check_can_be_hot(_field("a", "personal"))
    with pytest.raises(FieldError, match="restricted field cannot be hot"):
        check_can_be_hot(_field("a", "restricted"))


def _of(reveal: Any, hide: Any = None) -> dict[str, Any]:
    return {"role": "hr", "read": "all", "hide": hide, "reveal": reveal}


def test_reveal_round_trips_and_an_unreadable_one_drops_the_grant() -> None:
    grants = sa.parse_access([_of(["b", "a"])])
    assert grants is not None and grants[0].stored()["reveal"] == ["b", "a"]
    assert sa.stored_access([g.stored() for g in grants]) == grants
    assert sa.stored_access([_of("a")]) == ()
    assert "reveal" not in sa.Grant("hr").stored()
    for bad in ("a", [1], ["A"], ["a", "a"]):
        with pytest.raises(sa.AccessError) as refused:
            sa.parse_access([_of(bad)])
        assert refused.value.path.startswith("[0].reveal")


def test_two_accesses_that_differ_in_reveal_are_not_the_same() -> None:
    def parse(reveal: Any) -> Any:
        return sa.parse_access([_of(reveal)])

    assert sa.same_access(parse(["a", "b"]), parse(["b", "a"]))
    assert not sa.same_access(parse(["a"]), parse(["a", "b"]))
    assert not sa.same_access(parse(["a"]), parse(None))


def test_a_grant_hides_each_sensitive_key_that_it_does_not_reveal() -> None:
    """SHARE-2b. The right is a part of the ``hide`` keys, so each method of a scope follows it."""
    viewer = sa.Viewer("m@pay.test", frozenset({"hr"}))
    data, keys = {"iban": "x", "note": "y"}, ("iban",)

    def scope(reveal: Any, hide: Any = None, *, sensitive: Any = keys, write: Any = "all") -> sa.Scope:
        grant = {**_of(reveal, hide), "write": write}
        return sa.scope_for(sa.parse_access([grant]), viewer, owner=False, sensitive=sensitive)

    for no_right in (scope(None), scope(["note"]), scope(["iban"], ["iban"])):
        assert no_right.hidden_for(data) == no_right.maybe_hidden() == no_right.unwritable(data) == {"iban"}
        assert not no_right.shows_all(["iban"]) and no_right.shows_all(["note"])
    # A reveal never lifts a `hide`, also beside another sensitive key.
    assert scope(["iban"], ["iban"], sensitive=("iban", "note")).maybe_hidden() == {"iban", "note"}
    for with_right in (scope(["iban"]), scope(None, sensitive=())):
        assert not with_right.hidden_for(data) | with_right.maybe_hidden() | with_right.unwritable(data)
        assert with_right.shows_all(["iban"])
    # With no sensitive key, the grants are the parsed ones, unchanged.
    grants = sa.parse_access([_of(["iban"], ["note"])])
    assert grants is not None
    assert sa.scope_for(grants, viewer, owner=False).grants[0] is grants[0]
    assert sa.scope_for(grants, viewer, owner=True, sensitive=keys).open


def test_only_an_open_object_withholds_a_value_and_never_from_its_owner() -> None:
    """The one seam of SHARE-2c."""
    levels = {"iban": "restricted", "mail": "personal"}
    assert sa.withheld_keys(levels, owner=False, is_open=True) == set(levels)
    assert not sa.withheld_keys(levels, owner=True, is_open=True)
    assert not sa.withheld_keys(levels, owner=False, is_open=False)


@pytest.mark.parametrize("call", ["scope_for", "source_scope", "_View", "withheld_keys", "stored_level"])
def test_one_place_of_the_store_decides_the_right(call: str) -> None:
    """R7. Each scope that reads or writes a value takes the stored levels. The two calls with none
    ask for the row rule only. No other gateway file builds a scope or a view, or reads a level."""
    home = Path(store.__file__)
    # `mcp_actions.py` has a class `_View` of its own.
    found = [(path, n) for path in ([home] if call == "_View" else home.parents[1].rglob("*.py"))
             if call in (words := path.read_text(encoding="utf-8")) for n in ast.walk(ast.parse(words))
             if isinstance(n, ast.Call) and ast.unparse(n.func).rpartition(".")[2] == call]
    assert found and {path for path, _ in found} == {home}
    if call in ("scope_for", "source_scope"):
        bare = [ast.unparse(n) for _, n in found if "sensitive" not in {k.arg for k in n.keywords}]
        assert len(bare) == (2 if call == "scope_for" else 0), bare
    if call == "_View":
        assert len(found) == 2, "`_build_view` and `_Held.view` build a view"


def _pay(a: str | None, total: str | None = None, **more: Any) -> LevelObject:
    rules = parse_rules([
        {"name": "sum", "kind": "formula", "target": "total", "expr": ADD, "rounding": "half_up"},
        {"name": "twice", "kind": "formula", "target": "more", "rounding": "half_up",
         "expr": {"fn": "add", "args": [{"ref": "total"}, {"ref": "total"}]}}])
    return LevelObject("pay", [_field("a", a), _field("b"), _field("total", total),
                               _field("more"), _field("run", kind="relation", to="run")],
                       rules, more.pop("access", ()), **more)


RUN = LevelObject("run", [_field("sum"), _field("half")], parse_rules([
    {"name": "all", "kind": "rollup", "target": "sum", "source": "pay", "via": "run",
     "agg": "sum", "field": "more"},
    {"name": "h", "kind": "formula", "target": "half", "rounding": "half_up",
     "expr": {"fn": "add", "args": [{"ref": "sum"}, {"ref": "sum"}]}}]), ())


def test_a_dropped_rule_still_raises_its_target_and_the_refusal_names_both_fields() -> None:
    old = parse_rules([{"name": "sum", "kind": "formula", "target": "total", "expr": ADD,
                        "rounding": "half_up"}])

    def pay(rules: Any = (), **total: Any) -> LevelObject:
        return LevelObject("pay", [_field("a", "restricted"), _field("b"), _field("total", **total)],
                           rules, (), was=old)

    assert package_levels([pay()])["pay"]["total"] == "restricted" and level_problems([pay()]) == []
    for total in ({"hot": True}, {"level": "normal"}):
        [found] = level_problems([pay(**total)])
        assert found.field == "total" and found.message.endswith("still holds values of `pay.a`.")
        assert len(found.message.split()) <= 25
    # A rule that stays is no dropped rule.
    assert "still holds" not in level_problems([pay(old, hot=True)])[0].message


def test_a_chain_of_formulas_and_a_roll_up_keep_the_highest_level() -> None:
    for order in ([RUN, _pay("personal")], [_pay("personal"), RUN]):
        levels = package_levels(order)
        assert levels["pay"] == {"a": "personal", "b": "normal", "total": "personal",
                                 "more": "personal", "run": "normal"}
        assert levels["run"] == {"sum": "personal", "half": "personal"}
    assert package_levels([_pay(None), RUN])["run"] == {"sum": "normal", "half": "normal"}


def test_a_lookup_takes_the_level_of_its_table_and_of_its_own_keys() -> None:
    def levels(price: str | None, sku: str | None) -> str:
        table = LevelObject("price", [_field("sku", kind="text", hot=True), _field("amount", price)])
        line = LevelObject("line", [_field("sku", sku, "text"), _field("cost")], parse_rules([
            {"name": "find", "kind": "lookup", "target": "cost", "source": "price", "field": "amount",
             "match": [{"field": "sku", "ref": "sku"}]}]))
        return package_levels([line, table])["line"]["cost"]

    assert levels(None, None) == "normal"
    assert levels("restricted", None) == "restricted" and levels(None, "personal") == "personal"


def test_a_target_cannot_declare_a_level_below_its_inputs() -> None:
    for source, target in (("restricted", "normal"), ("restricted", "personal"), ("personal", "normal")):
        [problem] = [p for p in level_problems([_pay(source, target)]) if p.field == "total"]
        assert f"it reads a {source} field" in problem.message
    assert level_problems([_pay("restricted")]) == level_problems([_pay("personal", "restricted")]) == []


def test_a_key_rule_names_its_restricted_field_beside_the_hot_refusal() -> None:
    fields = [_field("qty", "restricted", hot=True), _field("sku", "restricted", "text", hot=True)]
    rules = parse_rules([{"name": "one", "kind": "unique", "fields": ["sku"]},
                         {"name": "stock", "kind": "group_sum_min", "field": "qty",
                          "group_by": ["sku"], "min": 0}])
    found = level_problems([LevelObject("pay", fields, rules, ())])
    assert {(p.field, p.rule) for p in found if p.rule} == {
        ("sku", "one"), ("sku", "stock"), ("qty", "stock")}


def test_a_computed_restricted_field_needs_access_too() -> None:
    assert {p.field for p in level_problems([_pay("restricted", access=None)])} == {"a", "total", "more"}


def test_a_level_that_the_manifest_leaves_out_is_the_stored_one() -> None:
    kept = LevelObject("pay", [_field("a")], stored={"a": "restricted"}, access=())
    assert package_levels([kept]) == {"pay": {"a": "restricted"}} and level_problems([kept]) == []
    hot = LevelObject("pay", [_field("a", hot=True)], stored={"a": "restricted"}, access=())
    assert [p.field for p in level_problems([hot])] == ["a"]


def test_the_publish_answer_and_its_audit_name_a_level_only_when_one_changed() -> None:
    from gateway.routes.studio import packages
    from gateway.studio.objects_store import SyncResult

    none, one = SyncResult(), SyncResult(levels_set=(("pay", "iban", "personal"),))
    assert "levels_set" not in packages._sync_out(none) and "levels" not in packages._sync_audit(1, none)
    assert one.changed and packages._sync_out(one)["levels_set"] == [["pay", "iban", "personal"]]
    assert packages._sync_audit(1, one)["levels"] == ["pay.iban.personal"]


def test_the_consent_lists_a_sensitive_field() -> None:
    fields = [{"key": k, "type": "text", "sensitivity": level}
              for k, level in (("iban", "personal"), ("note", "normal"), ("free", None))]
    found = consent({**HEAD, "objects": [{"name": "pay", "fields": fields}]})
    assert found["sensitive_fields"] == [{"object": "pay", "field": "iban"}]


def test_the_consent_lists_a_computed_field_and_never_raises() -> None:
    rule = {"name": "sum", "kind": "formula", "target": "total", "expr": ADD, "rounding": "half_up"}
    fields = [{"key": "a", "type": "number", "sensitivity": "restricted"},
              {"key": "b", "type": "number"}, {"key": "total", "type": "number"}]
    cost = {"name": "cost", "kind": "rollup", "target": "cost", "source": "pay", "via": "team",
            "agg": "sum", "field": "total"}
    team = {"name": "team", "fields": [{"key": "cost", "type": "number"}], "rules": [cost]}
    pay = {"name": "pay", "fields": fields, "rules": [rule]}
    found = consent({**HEAD, "objects": [team, pay]})
    assert found["sensitive_fields"] == [
        {"object": o, "field": f} for o, f in (("pay", "a"), ("pay", "total"), ("team", "cost"))]
    for level in (3, [], {}, "secret"):
        for rules in (None, 3, [None], [{}], [{"name": "x", "kind": []}], [{**rule, "expr": 3}],
                      [{**cost, "source": [], "field": {}}]):
            odd = {"name": "pay", "rules": rules, "fields": [
                None, {}, {"key": []}, {"key": "a", "sensitivity": level}, {"key": "a"}]}
            got = consent({**HEAD, "objects": [odd, odd, 3]})["sensitive_fields"]
            assert {"object": "pay", "field": "a"} in got


def test_the_package_read_gives_the_level_of_a_sensitive_field_only() -> None:
    """The title rule of the client reads it (``packagePreview.ts::isSensitive``). A normal
    field keeps the answer of before. The app of a viewer (``viewer.project``) gets it too."""
    from datetime import UTC, datetime

    from gateway.routes.studio.packages import _object_out

    now = datetime(2026, 1, 1, tzinfo=UTC)
    obj = store.StudioObject("o", "p", "pay", None, "a@b.test", now, now,
                             (_field("a", "personal"), _field("b"), _field("c", "restricted")))
    a, b, c = _object_out(obj)["fields"]
    assert (a["sensitivity"], c["sensitivity"]) == ("personal", "restricted")
    assert list(a) == [*b, "sensitivity"]
