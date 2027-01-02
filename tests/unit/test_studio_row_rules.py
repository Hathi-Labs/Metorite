"""WS-STU C8a: app roles and row rules, the pure half and the fences.

Spec: ``project-docs/specs/ai_studio.md`` §19.7 and the §14 C8a row. Code:
``acb_common/studio_access.py`` (the grammar and the scope of a viewer),
``studio_manifest.py`` (A2 calls it), ``studio_fields.py`` and
``studio_query.py`` (a hot ``person`` field and its ops), and
``gateway/studio/objects_store.py`` (the one reader and the one writer). The
R8 half is ``test_studio_row_rules_r8.py``.

**The fences (R7).**

* Each call of the six store functions in ``apps/`` and ``packages/`` passes
  ``viewer`` (``test_each_call_of_the_six_passes_a_viewer``), and the six take
  it as a required keyword. The test lists each reader path.
* ``aggregate_records`` takes a REQUIRED ``viewer`` since C2d-a, so it is one of the eight.
* ``read_tree`` takes a REQUIRED ``viewer`` since D18-2a, so it is one of the
  readers of the first fence, and a call with no viewer fails it.
* The door builds the viewer from the session's member only.
* The second copy of ``HOT_TYPES`` in ``draftEdit.ts`` equals the Python list.

**The mutations (R7).** Each was run on 2026-11-11.

* R1. ``studio_access.Scope.hidden_for``: take the UNION of the hides.
  ``test_a_key_is_hidden_only_where_each_grant_that_reads_it_hides_it`` goes red.
* R2. ``studio_access.Scope.maybe_hidden``: drop the read-all rule.
  ``test_a_grant_that_reads_all_and_shows_a_key_lifts_the_refusal`` goes red.
* R3. ``invoke._do_object_write``: drop ``viewer=viewer`` of ``apply_writes``.
  ``test_each_call_of_the_six_passes_a_viewer`` goes red.
* R4 (D18-2a, run on 2026-11-14). ``objects_store.read_tree``: remove the
  ``viewer`` parameter, or give it the default None.
  ``test_the_six_take_viewer_as_a_required_keyword`` goes red for each.
* R5 (D18-2a, run on 2026-11-14). ``invoke._run_object_tree``: drop
  ``viewer=viewer`` of ``read_tree``. ``test_each_call_of_the_six_passes_a_viewer``
  goes red.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import random
import re
from pathlib import Path
from typing import Any

import pytest
from acb_common import studio_access as sa
from acb_common import studio_fields as sf
from acb_common import studio_query as sq
from acb_common.studio_manifest import validate_manifest
from acb_common.studio_rules import parse_rules, stored_rules

from tests.unit import _r8_lists as r8_lists

pytest.importorskip("sqlalchemy")

from gateway.routes.studio import invoke
from gateway.studio import objects_store as store

_ROOT = Path(__file__).resolve().parents[2]
_STORE = _ROOT / "apps/services/gateway/gateway/studio/objects_store.py"
_DRAFT_EDIT = _ROOT / "workbench/control_plane/src/lib/studio/draftEdit.ts"
#: The store calls that take a REQUIRED ``viewer``: the six of C8a, ``read_tree`` since
#: its door (D18-2a), ``aggregate_records`` since C2d-a, ``list_record_changes``
#: since C4a-2, ``record_titles`` since REL-R1, and ``record_gate`` since D22c-1.
#: BRAIN-10c adds ``read_records_by_id`` and ``nearest_records``.
#: The name stays ``_SIX``.
_SIX = ("get_record", "query_records", "apply_writes", "create_record", "update_record",
        "delete_record", "read_tree", "aggregate_records", "list_record_changes",
        "record_titles", "record_gate", "read_records_by_id", "nearest_records")

ME = "ana@x.test"
SLIP_FIELDS = [
    sf.parse_field_spec({"key": "employee", "type": "person", "hot": True}),
    sf.parse_field_spec({"key": "manager", "type": "person", "hot": True}),
    sf.parse_field_spec({"key": "amount", "type": "number"}),
    sf.parse_field_spec({"key": "bank_account", "type": "text"}),
    sf.parse_field_spec({"key": "note", "type": "text"}),
]
HR = {"role": "hr", "read": "all", "write": "all"}
MANAGER = {"role": "manager", "read": {"where": "manager = $me"}}
EMPLOYEE = {"role": "employee", "read": {"where": "employee = $me"}, "hide": ["bank_account"]}
ROLES = ["hr", "manager", "employee"]


def _grants(*specs: dict[str, Any]) -> tuple[sa.Grant, ...]:
    out = sa.parse_access(list(specs), ROLES)
    assert out is not None
    return out


def _scope(*roles: str, specs: tuple[dict[str, Any], ...] = (HR, MANAGER, EMPLOYEE),
           owner: bool = False) -> sa.Scope:
    return sa.scope_for(_grants(*specs), sa.Viewer(ME, frozenset(roles)), owner=owner)


# ── The grammar ─────────────────────────────────────────────────────────────


def test_the_example_of_the_spec_parses_and_stores_the_same() -> None:
    grants = _grants(HR, MANAGER, EMPLOYEE)
    assert [g.stored() for g in grants] == [HR, MANAGER, EMPLOYEE]
    assert grants[1] == sa.Grant("manager", where="manager")
    assert grants[2].hide == ("bank_account",)
    sa.check_access_fit(grants, SLIP_FIELDS)


def test_a_where_takes_spaces_around_the_sign_and_is_stored_in_one_form() -> None:
    grant = _grants({"role": "employee", "read": {"where": "  employee=$me "}})[0]
    assert grant.stored()["read"] == {"where": "employee = $me"}


@pytest.mark.parametrize("read", [
    "some", {"where": "employee = $you"}, {"where": "employee = 'ana'"},
    {"where": "employee = $me", "and": 1}, {"where": "employee = $me OR 1 = 1"},
    {"where": "Employee = $me"}, None, 3,
])
def test_a_read_of_another_shape_is_refused(read: Any) -> None:
    with pytest.raises(sa.AccessError) as refused:
        sa.parse_access([{"role": "hr", "read": read}], ROLES)
    assert refused.value.path == "[0].read"


@pytest.mark.parametrize(("spec", "path"), [
    ({"role": "hr", "read": "all", "write": "some"}, "[0].write"),
    ({"role": "hr", "read": "all", "write": {"where": "employee = $me"}}, "[0].write"),
    ({"role": "boss", "read": "all"}, "[0].role"),
    ({"role": "hr"}, "[0].read"),
    ({"role": "hr", "read": "all", "grant": "x"}, "[0].grant"),
    ({"role": "hr", "read": "all", "hide": "bank_account"}, "[0].hide"),
    ({"role": "hr", "read": "all", "hide": ["note", "note"]}, "[0].hide"),
    ("hr", "[0]"),
])
def test_a_grant_of_another_shape_is_refused(spec: Any, path: str) -> None:
    with pytest.raises(sa.AccessError) as refused:
        sa.parse_access([spec], ROLES)
    assert refused.value.path == path


def test_an_empty_list_two_grants_of_one_role_and_too_many_grants_are_refused() -> None:
    for raw in ([], "all", [HR] * 17):
        with pytest.raises(sa.AccessError):
            sa.parse_access(raw, ROLES)
    with pytest.raises(sa.AccessError) as twice:
        sa.parse_access([HR, HR], ROLES)
    assert twice.value.path == "[1].role"
    assert sa.parse_access(None, ROLES) is None


def test_the_roles_of_a_manifest() -> None:
    assert sa.parse_roles(None) == () and sa.parse_roles(ROLES) == tuple(ROLES)
    for bad in (["hr", "hr"], ["HR"], "hr", ["x"] * 17, [3]):
        with pytest.raises(sa.AccessError):
            sa.parse_roles(bad)


@pytest.mark.parametrize(("where", "fields", "said"), [
    ("note", SLIP_FIELDS, "not one"),
    ("gone", SLIP_FIELDS, "not one"),
    ("employee", [sf.parse_field_spec({"key": "employee", "type": "person"})], "must be hot"),
    ("employee", [sf.parse_field_spec({"key": "employee", "type": "person", "many": True})],
     "not one"),
])
def test_a_where_on_a_cold_field_or_a_field_that_is_not_a_person_is_refused(
        where: str, fields: list[sf.FieldSpec], said: str) -> None:
    grants = sa.parse_access([{"role": "hr", "read": {"where": f"{where} = $me"}}], ROLES)
    with pytest.raises(sa.AccessError) as refused:
        sa.check_access_fit(grants, fields)
    assert said in refused.value.message and refused.value.path == "[0].read"


def test_a_hide_of_a_key_that_is_no_field_is_refused() -> None:
    grants = sa.parse_access([{"role": "hr", "read": "all", "hide": ["salary"]}], ROLES)
    with pytest.raises(sa.AccessError) as refused:
        sa.check_access_fit(grants, SLIP_FIELDS)
    assert refused.value.path == "[0].hide"


def test_a_stored_grant_that_the_code_cannot_read_grants_nothing() -> None:
    assert sa.stored_access(None) is None
    assert sa.stored_access("all") == ()
    kept = sa.stored_access([HR, {"role": "employee", "read": "some"}])
    assert kept == (sa.Grant("hr", write=True),)
    scope = sa.scope_for(kept, sa.Viewer(ME, frozenset({"employee"})), owner=False)
    assert not scope.reads and not scope.writes and not scope.open


def test_access_reads_names_the_person_fields() -> None:
    assert sa.access_reads(_grants(HR, MANAGER, EMPLOYEE)) == {"manager", "employee"}
    assert sa.access_reads(None) == frozenset()


# ── The viewer ──────────────────────────────────────────────────────────────


def test_a_viewer_is_a_lower_case_address_with_role_names() -> None:
    v = sa.Viewer("  Ana@X.Test ", frozenset({"hr"}))
    assert v.email == "ana@x.test" and v.roles == {"hr"}
    for bad in ("", "system:jobs", "no-at", 3):
        with pytest.raises(ValueError):
            sa.Viewer(bad)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        sa.Viewer(ME, frozenset({"HR"}))


# ── The scope of a viewer ───────────────────────────────────────────────────


def test_the_owner_and_an_object_with_no_access_are_open() -> None:
    assert _scope(owner=True).open
    assert sa.scope_for(None, sa.Viewer(ME), owner=False).open
    open_ = _scope(owner=True)
    assert open_.read_all and open_.writes and not open_.row_bound
    assert open_.hidden_for({"bank_account": "x"}) == frozenset()


def test_a_viewer_with_no_role_on_the_object_reads_and_writes_nothing() -> None:
    scope = _scope()
    assert not scope.reads and not scope.writes and scope.row_bound and scope.where_keys == ()


def test_a_viewer_with_many_roles_gets_the_union_of_the_reads() -> None:
    scope = _scope("manager", "employee")
    assert scope.where_keys == ("employee", "manager") and scope.row_bound
    assert scope.sees({"employee": ME}) and scope.sees({"manager": ME})
    assert not scope.sees({"employee": "ben@x.test", "manager": "ben@x.test"})
    assert _scope("hr", "employee").read_all


def test_a_key_is_hidden_only_where_each_grant_that_reads_it_hides_it() -> None:
    scope = _scope("manager", "employee")
    own = {"employee": ME, "manager": "ben@x.test", "bank_account": "1"}
    team = {"employee": "cy@x.test", "manager": ME, "bank_account": "2"}
    both = {"employee": ME, "manager": ME, "bank_account": "3"}
    assert scope.hidden_for(own) == {"bank_account"}
    assert scope.hidden_for(team) == frozenset()
    assert scope.hidden_for(both) == frozenset()
    # A record that no grant reads hides each key.
    assert scope.hidden_for({"note": "x"}) == {"note"}


def test_a_grant_that_reads_all_and_shows_a_key_lifts_the_refusal() -> None:
    assert _scope("employee").maybe_hidden() == {"bank_account"}
    assert _scope("employee", "manager").maybe_hidden() == {"bank_account"}
    assert _scope("employee", "hr").maybe_hidden() == frozenset()


def test_a_roll_up_shows_only_to_a_viewer_who_reads_its_whole_source() -> None:
    rules = parse_rules([{"name": "paid", "kind": "rollup", "target": "total", "source": "slip",
                          "via": "team", "agg": "sum", "field": "amount"}])
    sources = {"slip": _scope("hr")}
    assert sa.rollup_hidden(rules, sources) == frozenset()
    assert sa.rollup_hidden(rules, {"slip": _scope("employee")}) == {"total"}
    assert sa.rollup_hidden(rules, {}) == {"total"}
    hides_amount = ({"role": "hr", "read": "all", "hide": ["amount"]},)
    assert sa.rollup_hidden(rules, {"slip": _scope("hr", specs=hides_amount)}) == {"total"}


def test_a_formula_of_a_hidden_key_is_hidden_too() -> None:
    rules = parse_rules([
        {"name": "f1", "kind": "formula", "target": "net", "rounding": "half_up",
         "expr": {"fn": "add", "args": [{"ref": "amount"}, {"num": "1"}]}},
        {"name": "f2", "kind": "formula", "target": "twice", "rounding": "half_up",
         "expr": {"fn": "mul", "args": [{"ref": "net"}, {"num": "2"}]}},
        {"name": "f3", "kind": "formula", "target": "other", "rounding": "half_up",
         "expr": {"fn": "add", "args": [{"ref": "bonus"}, {"num": "2"}]}},
    ])
    assert sa.with_formulas(frozenset({"amount"}), rules) == {"amount", "net", "twice"}
    assert sa.with_formulas(frozenset(), rules) == frozenset()


# ── Fix round 1: the rules of a write ───────────────────────────────────────

AUDITOR = {"role": "auditor", "read": "all"}
WRITER = {"role": "employee", "read": {"where": "employee = $me"}, "write": "all",
          "hide": ["bank_account"]}
OWN = {"employee": ME, "manager": "ben@x.test"}
TEAM = {"employee": "cy@x.test", "manager": ME}
_ROLES_PLUS = [*ROLES, "auditor"]


def _scope_plus(*roles: str, specs: tuple[dict[str, Any], ...]) -> sa.Scope:
    grants = sa.parse_access(list(specs), _ROLES_PLUS)
    return sa.scope_for(grants, sa.Viewer(ME, frozenset(roles)), owner=False)


def test_the_write_right_is_decided_for_each_record() -> None:
    """P1-1. One grant must both read the record and write."""
    both = _scope_plus("manager", "employee", specs=(MANAGER, WRITER))
    assert both.writes and not both.write_all
    assert both.may_write(OWN) and not both.may_write(TEAM)
    assert both.write_problem(TEAM, None) == ("row", None)
    assert both.write_problem(TEAM, {**TEAM, "note": "x"}) == ("row", None)
    audit = _scope_plus("auditor", "employee", specs=(AUDITOR, WRITER))
    assert audit.read_all and not audit.row_bound and not audit.write_all
    assert not audit.may_write(TEAM) and audit.may_write(OWN)
    assert audit.write_problem(None, {"employee": "cy@x.test"}) == ("leaves", None)
    hr = _scope_plus("hr", specs=(HR,))
    assert hr.write_all and hr.write_problem(TEAM, {**TEAM, "manager": "cy@x.test"}) is None
    assert sa.scope_for(None, sa.Viewer(ME), owner=False).write_problem(TEAM, {}) is None


def test_a_write_cannot_set_a_person_field_that_another_grant_reads() -> None:
    """P1-2. Only a write grant that reads a person field lets a viewer set it."""
    both = _scope_plus("manager", "employee", specs=(MANAGER, WRITER))
    assert both.guarded == {"employee", "manager"}
    assert both.write_problem(OWN, {**OWN, "manager": ME}) == ("guarded", "manager")
    assert both.write_problem(None, {"employee": ME, "manager": ME}) == ("guarded", "manager")
    assert both.write_problem(None, {"employee": ME}) is None
    assert both.write_problem(OWN, {**OWN, "note": "x"}) is None


def test_an_update_cannot_make_more_grants_read_the_record() -> None:
    """P1-2. Two write grants on two person fields: a move into both widens."""
    lead = {"role": "manager", "read": {"where": "manager = $me"}, "write": "all"}
    two = _scope_plus("manager", "employee", specs=(lead, WRITER))
    assert two.write_problem(OWN, {**OWN, "manager": ME}) == ("widens", None)
    assert two.covering(OWN) == {"employee"}


def test_blocked_keys_follow_each_rule_that_reads_hidden_data() -> None:
    """P1-4. A key that a rule reads beside hidden data, or over rows that the
    viewer cannot read, cannot be written. Fix round 3: a `unique` over rows
    that the viewer cannot read blocks its keys too."""
    rules = parse_rules([
        {"name": "pay", "kind": "formula", "target": "total", "rounding": "half_up",
         "expr": {"fn": "add", "args": [{"ref": "amount"}, {"ref": "bonus"}]}},
        {"name": "cap", "kind": "range", "field": "total", "max": 10},
        {"name": "once", "kind": "unique", "fields": ["month"]},
        {"name": "stock", "kind": "group_sum_min", "field": "qty", "group_by": ["sku"], "min": 0},
    ])
    employee = _scope_plus("employee", specs=(WRITER,))
    hidden = frozenset({"bonus", "total"})
    blocked = sa.blocked_keys(employee, rules, hidden)
    assert {"amount", "qty", "sku", "month"} <= blocked
    hr = _scope_plus("hr", specs=(HR,))
    assert sa.blocked_keys(hr, rules, frozenset()) == frozenset()
    roll = parse_rules([{"name": "heads", "kind": "rollup", "target": "n", "source": "slip",
                         "via": "team", "agg": "count"}])
    assert sa.blocked_keys(employee, (), frozenset(), roll) == {"team"}
    assert sa.blocked_keys(hr, (), frozenset(), roll) == frozenset()
    machine = parse_rules([{"name": "flow", "kind": "state_machine", "field": "state",
                            "initial": "a", "moves": [{"from": "a", "to": "b", "guard": [
                                {"field": "bonus", "op": "gt", "value": 1}]}]}])
    assert sa.blocked_keys(employee, machine, frozenset({"bonus"})) == {"state"}
    tree = parse_rules([{"name": "tree", "kind": "hierarchy", "field": "parent"}])
    assert sa.blocked_keys(employee, tree, frozenset()) == {"parent"}
    assert sa.blocked_keys(hr, tree, frozenset()) == frozenset()


def test_parse_access_refuses_more_json_than_the_check_holds() -> None:
    """The CHECK `studio_objects_access_shape` holds 16 KiB. A list over it is an
    AccessError, so a publish gets a sync problem and never a database fault."""
    sql = next(p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
               if "studio_objects ADD COLUMN IF NOT EXISTS access" in p.read_text(encoding="utf-8"))
    assert f"octet_length(access::text) <= {sa.MAX_ACCESS_BYTES}" in sql.read_text(encoding="utf-8")
    keys = [f"k{i:02d}_" + "x" * 40 for i in range(60)]
    roles = [f"r{i}" for i in range(16)]
    big = [{"role": r, "read": "all", "hide": keys} for r in roles]
    with pytest.raises(sa.AccessError) as refused:
        sa.parse_access(big, roles)
    assert str(sa.MAX_ACCESS_BYTES) in refused.value.message
    assert sa.parse_access(big[:2], roles) is not None


@pytest.mark.parametrize(("filter_", "sort"), [
    ([{"field": ["bank_account"], "op": "eq", "value": "x"}], None),
    ([{"field": {"k": 1}, "op": "eq", "value": "x"}], None),
    (None, {"field": ["bank_account"]}),
])
def test_a_field_name_that_is_not_text_is_refused_by_the_shape(filter_: Any, sort: Any) -> None:
    """P2. The shape check refuses it with `query_field_unknown`, before a read."""
    with pytest.raises(sq.QueryError) as refused:
        sq.check_shape(filter_, sort)
    assert refused.value.code == sq.FIELD_UNKNOWN


def test_the_lines_of_a_table_with_access_need_their_own_access() -> None:
    doc = _manifest([HR])
    doc["objects"][0]["fields"].append({"key": "rows", "type": "relation", "to": "row",
                                        "lines": "payslip"})
    doc["objects"].append({"name": "row", "fields": [
        {"key": "payslip", "type": "relation", "to": "payslip"}]})
    assert [e.path for e in validate_manifest(doc)] == ["$.objects[1]"]
    doc["objects"][1]["access"] = [HR]
    assert validate_manifest(doc) == []



# ── Fix round 2 ─────────────────────────────────────────────────────────────

CLERK = {"role": "clerk", "read": "all", "write": "all", "hide": ["salary"]}
SELF = {"role": "self", "read": {"where": "employee = $me"}}


def _scope_roles(roles: set[str], specs: tuple[dict[str, Any], ...],
                 rules: Any = ()) -> sa.Scope:
    names = sorted({str(g["role"]) for g in specs})
    grants = sa.parse_access(list(specs), names)
    return sa.scope_for(grants, sa.Viewer(ME, frozenset(roles)), owner=False, rules=rules)


def test_a_grant_that_writes_all_cannot_move_a_record_into_a_grant_that_hides_less() -> None:
    """P1-A. The hide test binds every viewer that a rule binds, a write-all
    grant too, on a change and on a create."""
    both = _scope_roles({"clerk", "self"}, (CLERK, SELF))
    ceo = {"employee": "ceo@x.test", "salary": 9}
    assert both.write_all
    assert both.write_problem(ceo, {**ceo, "employee": ME}) == ("widens", None)
    assert both.write_problem(None, {"employee": ME}) == ("widens", None)
    assert both.write_problem(ceo, {**ceo, "note": "x"}) is None
    # Back from the own record to the CEO hides more, so it passes.
    assert both.write_problem({"employee": ME}, {"employee": "ceo@x.test"}) is None
    hr = _scope_roles({"hr"}, (HR,))
    assert hr.write_problem(ceo, {**ceo, "employee": ME}) is None


def test_a_source_view_hides_each_formula_of_a_hidden_key() -> None:
    """P1-B. `net = gross - tax`, and a clerk cannot see `gross`, so a roll-up of
    `net` is hidden from the clerk."""
    rules = parse_rules([{"name": "net_of", "kind": "formula", "target": "net",
                          "rounding": "half_up",
                          "expr": {"fn": "sub", "args": [{"ref": "gross"}, {"ref": "tax"}]}}])
    clerk = {"role": "clerk", "read": "all", "write": "all", "hide": ["gross"]}
    with_rules = _scope_roles({"clerk"}, (clerk,), rules)
    no_rules = _scope_roles({"clerk"}, (clerk,))
    assert not with_rules.shows_all(["crew", "net"]) and no_rules.shows_all(["crew", "net"])
    assert with_rules.shows_all(["crew", "tax"])
    roll = parse_rules([{"name": "net_sum", "kind": "rollup", "target": "net_total",
                         "source": "paycheck", "via": "crew", "agg": "sum", "field": "net"}])
    assert sa.rollup_hidden(roll, {"paycheck": with_rules}) == {"net_total"}
    assert sa.blocked_keys(with_rules, (), frozenset(), roll) == {"crew", "net"}


# ── Fix round 3: the invariant ───────────────────────────────────────────────


def test_the_closure_blocks_each_input_through_each_formula() -> None:
    """Rule 1. `y = a + a` and `z = cost * y`, and `cost` is hidden: `z_of` is
    tainted, `y` is blocked, so `a` is blocked too. `label` stays free."""
    rules = parse_rules([
        {"name": "y_of", "kind": "formula", "target": "y", "rounding": "half_up",
         "expr": {"fn": "add", "args": [{"ref": "a"}, {"ref": "a"}]}},
        {"name": "z_of", "kind": "formula", "target": "z", "rounding": "half_up",
         "expr": {"fn": "mul", "args": [{"ref": "cost"}, {"ref": "y"}]}},
    ])
    clerk = {"role": "clerk", "read": "all", "write": "all", "hide": ["cost"]}
    scope = _scope_roles({"clerk"}, (clerk,), rules)
    hidden = sa.with_formulas(scope.maybe_hidden(), rules)
    assert sa.tainted_rules(scope, rules, hidden) == {"z_of"}
    assert sa.blocked_keys(scope, rules, hidden) == {"a", "cost", "y"}
    assert sa.close_inputs({"z"}, rules) == {"z", "cost", "y", "a"}


def test_a_key_rule_over_rows_that_the_viewer_cannot_read_is_tainted() -> None:
    """Rule 1. A `unique`, a `group_sum_min` and a `hierarchy` read other rows.
    For a viewer that a row rule binds, each is tainted. A viewer that reads
    every row and sees each key gets none."""
    rules = parse_rules([
        {"name": "qty_of", "kind": "formula", "target": "qty", "rounding": "half_up",
         "expr": {"fn": "sub", "args": [{"ref": "qty_in"}, {"ref": "qty_out"}]}},
        {"name": "stock", "kind": "group_sum_min", "field": "qty", "group_by": ["sku"], "min": 0},
        {"name": "once", "kind": "unique", "fields": ["code"]},
    ])
    employee = _scope_plus("employee", specs=(WRITER,))
    assert sa.tainted_rules(employee, rules, frozenset()) == {"stock", "once"}
    assert sa.blocked_keys(employee, rules, frozenset()) == {
        "qty", "qty_in", "qty_out", "sku", "code"}
    hr = _scope_plus("hr", specs=(HR,))
    assert sa.tainted_rules(hr, rules, frozenset()) == frozenset()


def test_a_create_widens_only_into_a_grant_that_hides_less() -> None:
    """Rule 5. A create holds no data that the viewer cannot read. It widens
    when one grant that reads the new record hides a key that another grant
    that reads it shows."""
    both = _scope_roles({"clerk", "self"}, (CLERK, SELF))
    assert both.create_widens({"employee": ME})
    assert both.write_problem(None, {"employee": ME}) == ("widens", None)
    assert not both.create_widens({"employee": "ceo@x.test"})
    manager = {"role": "manager", "read": {"where": "manager = $me"}, "hide": ["notes"]}
    employee = {"role": "employee", "read": {"where": "employee = $me"}, "write": "all",
                "hide": ["bank"]}
    two = _scope_roles({"manager", "employee"}, (manager, employee))
    assert two.write_problem(None, {"employee": ME}) is None
    assert two.create_widens({"employee": ME, "manager": ME})
    # A grant that reads all and hides nothing shows each key on each record, so
    # the hide of the employee grant counts for nothing.
    seen_all = _scope_plus("employee", "auditor",
                           specs=(WRITER, {"role": "auditor", "read": "all"}))
    assert not seen_all.create_widens({"employee": ME})


# ── The field type and the query grammar ────────────────────────────────────


def test_a_person_field_may_be_hot_and_its_hot_row_holds_the_whole_address() -> None:
    assert "person" in sf.HOT_TYPES
    field = sf.parse_field_spec({"key": "employee", "type": "person", "hot": True})
    long = "a" * 240 + "@x.test"
    assert sf.hot_value(field, long) == {"k": "employee", "t": long, "n": None, "ts": None, "b": None}
    with pytest.raises(sf.FieldError):
        sf.parse_field_spec({"key": "employee", "type": "person", "hot": True, "many": True})


def test_a_person_takes_eq_ne_in_and_is_empty_and_no_sort_or_group() -> None:
    fields = [sf.parse_field_spec({"key": "employee", "type": "person", "hot": True})]
    for op, value in (("eq", ME), ("ne", ME), ("in", [ME]), ("is_empty", None)):
        item: dict[str, Any] = {"field": "employee", "op": op}
        if value is not None:
            item["value"] = value
        assert sq.parse_query(fields, [item]).conditions[0].op == op
    for op in ("lt", "contains"):
        with pytest.raises(sq.QueryError) as refused:
            sq.parse_query(fields, [{"field": "employee", "op": op, "value": ME}])
        assert refused.value.code == sq.OP_NOT_ALLOWED
    with pytest.raises(sq.QueryError):
        sq.parse_query(fields, [{"field": "employee", "op": "eq", "value": "Ana@X.test"}])
    with pytest.raises(sq.QueryError) as sorted_by:
        sq.parse_query(fields, None, {"field": "employee"})
    assert sorted_by.value.code == sq.OP_NOT_ALLOWED
    assert "person" not in sq.SORT_TYPES and "person" not in sq.GROUP_TYPES


# ── A2 ──────────────────────────────────────────────────────────────────────


def _manifest(access: Any, roles: Any = ROLES, fields: Any = None) -> dict[str, Any]:
    return {
        "studio": 1, "id": "hr", "name": "HR", "purpose": "Payslips.", "roles": roles,
        "objects": [{"name": "payslip", "fields": fields or [
            {"key": "employee", "type": "person", "hot": True},
            {"key": "manager", "type": "person", "hot": True},
            {"key": "bank_account", "type": "text"},
        ], "access": access}],
        "actions": [{"id": "list", "uses": "object:payslip.list"}],
    }


def test_the_validator_takes_the_example_of_the_spec() -> None:
    assert validate_manifest(_manifest([HR, MANAGER, EMPLOYEE])) == []
    assert validate_manifest(_manifest(None, roles=[])) == []


@pytest.mark.parametrize(("doc", "path"), [
    (_manifest([HR, MANAGER], roles=["hr"]), "$.objects[0].access[1].role"),
    (_manifest([{"role": "hr", "read": {"where": "bank_account = $me"}}]),
     "$.objects[0].access[0].read"),
    (_manifest([EMPLOYEE], fields=[{"key": "employee", "type": "person"},
                                   {"key": "bank_account", "type": "text"}]),
     "$.objects[0].access[0].read"),
    (_manifest([HR], roles=["hr", "hr"]), "$.roles[1]"),
    (_manifest([]), "$.objects[0].access"),
])
def test_the_validator_refuses_a_bad_grant_with_its_path(doc: dict[str, Any], path: str) -> None:
    errors = validate_manifest(doc)
    assert [e.path for e in errors] == [path], errors
    assert all(len(e.message.split()) <= 25 for e in errors)


# ── The fences (R7) ─────────────────────────────────────────────────────────


def _store_aliases(tree: ast.Module) -> tuple[set[str], set[str]]:
    """The names that a module binds to the store, and the six it imports bare."""
    mods: set[str] = set()
    bare: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "gateway.studio":
            mods.update(a.asname or a.name for a in node.names if a.name == "objects_store")
        if isinstance(node, ast.ImportFrom) and node.module == "gateway.studio.objects_store":
            bare.update(a.asname or a.name for a in node.names if a.name in _SIX)
        if isinstance(node, ast.Import):
            mods.update(a.asname or a.name for a in node.names
                        if a.name == "gateway.studio.objects_store")
    return mods, bare


def _calls_of_the_six(path: Path) -> list[tuple[str, int, bool]]:
    source = path.read_text(encoding="utf-8-sig")
    if "objects_store" not in source:
        return []  # a module that does not name the store cannot call it
    tree = ast.parse(source)
    mods, bare = _store_aliases(tree)
    if path == _STORE:
        bare = set(_SIX)
    out: list[tuple[str, int, bool]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = None
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in mods:
            name = f.attr if f.attr in _SIX else None
        elif isinstance(f, ast.Name) and f.id in bare:
            name = f.id
        if name is not None:
            out.append((name, node.lineno, any(k.arg == "viewer" for k in node.keywords)))
    return out


def _source_files() -> list[Path]:
    return [p for top in ("apps", "packages") for p in (_ROOT / top).rglob("*.py")
            if "node_modules" not in p.parts and ".venv" not in p.parts]


def test_each_call_of_the_six_passes_a_viewer() -> None:
    """The one-reader fence of C8a. A call with no ``viewer`` would read past
    the row rules. A new reader path fails here until its slice lists it, so a
    reviewer sees each path that reads a record."""
    missing: list[str] = []
    readers: set[str] = set()
    for path in _source_files():
        for name, line, has in _calls_of_the_six(path):
            rel = path.relative_to(_ROOT).as_posix()
            readers.add(rel)
            if not has:
                missing.append(f"{rel}:{line} {name}")
    assert missing == []
    # Each reader path of the records today. Chat tools and workflows (B6)
    # reach the records through the door only. The batch store
    # (E8a) is the second path: its caller passes the viewer to ``run_chunk``,
    # which passes it on to each ``apply_writes`` call. The loop above checks
    # that this call passes it too. C5a adds the search reader. D13b adds the file
    # serve route: it reads one record with the viewer, so a file never leaves for
    # a member who may not read its record. OPM-1b adds the catalog product of the
    # CRM: its list and its create pass a Viewer of the session member.
    # OPM-1d adds the opening-stock loader: each read and create passes the
    # Viewer of the member who runs the load. CRX-1a adds the modules that a
    # company makes: each read and write passes a Viewer of the session member.
    # WF-2c adds the post of a web form to such a module: no member makes that
    # record, so the Viewer is one fixed address that no member has.
    # CRX 10f-1 (task 6199) adds the prices of a catalog product: each read,
    # create, change and import passes a Viewer of the session member.
    # BRAIN-9a adds the read of an export of another app: each read passes the
    # Viewer of that other app.
    # BRAIN-5d (task 6689) adds the values of the record that started a run: each
    # read passes the viewer of the workflow owner (``row_viewer``). The condition of
    # BRAIN-5f reads through the same class, so it is no path of its own.
    # BRAIN-10c adds the two reads by id to the list, and so the graph (BRAIN-7), My Day
    # (BRAIN-11) and the search by meaning. Each passes the viewer of the session member.
    # OI-6b-5a (task 7496) adds the picture of a catalog product: each route reads
    # the product with the Viewer of the session member before it touches the file.
    # CRX 10k-1 (task 7581) adds the price lists of the CRM: each read, create, change,
    # delete and import passes a Viewer of the session member.
    assert readers == {"apps/services/gateway/gateway/routes/studio/invoke.py",
                       "apps/services/gateway/gateway/studio/app_exports.py",
                       "apps/services/gateway/gateway/routes/studio/files.py",
                       "apps/services/gateway/gateway/routes/crm/form_module.py",
                       "apps/services/gateway/gateway/routes/crm/own_modules.py",
                       "apps/services/gateway/gateway/routes/crm/price_lists.py",
                       "apps/services/gateway/gateway/routes/crm/prices.py",
                       "apps/services/gateway/gateway/routes/crm/product_pictures.py",
                       "apps/services/gateway/gateway/routes/crm/products.py",
                       "apps/services/gateway/gateway/routes/workflows/record_values.py",
                       "apps/services/gateway/gateway/studio/ops_opening_load.py",
                       "apps/services/gateway/gateway/studio/batch_store.py",
                       "apps/services/gateway/gateway/studio/graph_records.py",
                       "apps/services/gateway/gateway/studio/late_records.py",
                       "apps/services/gateway/gateway/studio/search_meaning.py",
                       "apps/services/gateway/gateway/studio/search.py"}


def test_the_six_take_viewer_as_a_required_keyword() -> None:
    for name in _SIX:
        param = inspect.signature(getattr(store, name)).parameters["viewer"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY, name
        assert param.default is inspect.Parameter.empty, name




def test_the_door_builds_the_viewer_from_the_session_member_only() -> None:
    tree = ast.parse(Path(inspect.getfile(invoke)).read_text(encoding="utf-8"))
    built = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id in ("Viewer", "_viewer")]
    assert built, "the door builds no viewer"
    for call in built:
        assert [ast.unparse(a) for a in call.args] == ["member"], ast.unparse(call)
        # SHARE-2c: the surface adds no right. `test_studio_sensitivity.py` pins it.
        assert {k.arg for k in call.keywords} <= {"surface"}, ast.unparse(call)
    source = inspect.getsource(invoke._run_executor)
    assert "member = str(user.email)" in source


def test_the_second_list_of_hot_types_in_draft_edit_equals_the_first() -> None:
    ts = _DRAFT_EDIT.read_text(encoding="utf-8")
    block = re.search(r"export const HOT_TYPES: readonly string\[\] = \[(.*?)\];", ts, re.S)
    assert block, "HOT_TYPES is missing from draftEdit.ts"
    assert re.findall(r'"(\w+)"', block.group(1)) == list(sf.HOT_TYPES)


@pytest.mark.parametrize("name", [
    "_GET_RECORD_SCOPED_SQL", "_LOCK_RECORD_SCOPED_SQL", "_LINE_PARENTS_SCOPED_SQL",
    "_SHARE_OBJECT_SQL", "_VIEW_SQL", "_SOURCE_ACCESS_SQL", "_OBJECT_ACCESS_SQL",
    "_SET_ACCESS_SQL", "_TREE_ALL_SCOPED_SQL", "_TREE_ROOT_SCOPED_SQL",
    "_GET_RECORDS_SQL", "_GET_RECORDS_SCOPED_SQL", "_CROSS_TARGETS_SQL",
])
def test_each_statement_of_the_row_rules_names_the_org_and_the_package(name: str) -> None:
    sql = getattr(store, name)
    assert f"organization_id = {store._BOUND_ORG}" in sql, name
    assert "package_id = CAST(:pid AS uuid)" in sql or "a.id = o.package_id" in sql, name
    for alias in re.findall(r"\b(?:FROM|JOIN)\s+(?:studio_\w+|apps)\s+(\w+)", sql):
        if alias.upper() in ("WHERE", "ON"):
            continue
        assert f"{alias}.organization_id = {store._BOUND_ORG}" in sql, (name, alias)


def test_a_page_with_a_row_rule_holds_it_in_each_part() -> None:
    """The count, the guard, the head and the tail of one page read the same
    records, so each part that names the package names the row rule too."""
    fields = [sf.parse_field_spec({"key": "employee", "type": "person", "hot": True}),
              sf.parse_field_spec({"key": "note", "type": "text"}),
              sf.parse_field_spec({"key": "day", "type": "date", "hot": True})]
    oid, pid = "00000000-0000-0000-0000-00000000000a", "00000000-0000-0000-0000-00000000000b"
    shapes = [
        sq.parse_query(fields, None),
        sq.parse_query(fields, None, {"field": "day"}),
        sq.parse_query(fields, [{"field": "note", "op": "contains", "value": "x"}]),
        sq.parse_query(fields, [{"field": "employee", "op": "eq", "value": ME}]),
    ]
    for query in shapes:
        sql, params = store.build_query(query, object_id=oid, package_id=pid, limit=10, offset=0,
                                        access=(("employee",), ME))
        assert params["akeys"] == ["employee"] and params["me"] == ME
        assert sql.count(store._IN_PACKAGE) == sql.count("ac.v_text = CAST(:me AS text)") > 0
        plain, plain_params = store.build_query(query, object_id=oid, package_id=pid, limit=10,
                                                offset=0)
        assert "ac.v_text" not in plain and "me" not in plain_params


def test_an_aggregate_with_a_row_rule_holds_it_in_each_part() -> None:
    """C2d-a. The guard ``g``, the candidates ``m`` and the ids of an aggregate
    read the same records, so each part that names the package names the row
    rule too. With no rule, the statement holds no trace of it."""
    fields = [sf.parse_field_spec({"key": "employee", "type": "person", "hot": True}),
              sf.parse_field_spec({"key": "note", "type": "text"}),
              sf.parse_field_spec({"key": "day", "type": "date", "hot": True}),
              sf.parse_field_spec({"key": "amount", "type": "number", "hot": True})]
    oid, pid = "00000000-0000-0000-0000-00000000000a", "00000000-0000-0000-0000-00000000000b"
    sums = [{"op": "sum", "field": "amount"}]
    shapes = [
        sq.parse_aggregate(fields, None, None, None),
        sq.parse_aggregate(fields, None, {"field": "day"}, sums),
        sq.parse_aggregate(fields, [{"field": "employee", "op": "eq", "value": ME}], None, sums),
        sq.parse_aggregate(fields, [{"field": "note", "op": "contains", "value": "x"}],
                           {"field": "day"}, sums),
    ]
    for agg in shapes:
        sql, params = store.build_aggregate(agg, object_id=oid, package_id=pid,
                                            access=(("employee",), ME))
        assert params["akeys"] == ["employee"] and params["me"] == ME
        assert sql.count(store._IN_PACKAGE) == sql.count("ac.v_text = CAST(:me AS text)") > 0
        plain, plain_params = store.build_aggregate(agg, object_id=oid, package_id=pid)
        assert "ac.v_text" not in plain and "me" not in plain_params and "akeys" not in plain_params
        same, _ = store.build_aggregate(agg, object_id=oid, package_id=pid, access=None)
        assert same == plain


def test_a_check_of_a_rule_reads_every_record() -> None:
    """A ``unique`` and a ``group_sum_min`` judge the whole object, so their
    statements hold no row rule."""
    fields = [sf.parse_field_spec({"key": "employee", "type": "person", "hot": True})]
    conditions = sq.parse_query(fields, [{"field": "employee", "op": "eq", "value": ME}]).conditions
    sql, _ = store.build_count(conditions, object_id="o", package_id="p", cap=2)
    assert "ac.v_text" not in sql


def test_the_migration_is_expand_only_and_adds_the_column_and_the_hot_type() -> None:
    files = [p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
             if "studio_objects ADD COLUMN IF NOT EXISTS access" in p.read_text(encoding="utf-8")]
    assert len(files) == 1, files
    sql = files[0].read_text(encoding="utf-8")
    assert "lock_timeout" in sql and "studio_objects_access_shape" in sql
    for word in ("CREATE TABLE", "DROP TABLE", "DROP COLUMN", "RENAME", "SET NOT NULL"):
        assert word not in sql, word
    check = sql.split("CONSTRAINT studio_object_fields_hot_type CHECK", 1)[1]
    assert re.findall(r"'(\w+)'", check.split("AND (spec", 1)[0]) == list(sf.HOT_TYPES)
    assert sa.MAX_ROLES == 16 and "BETWEEN 1 AND 16" in sql


def test_this_suite_and_the_r8_suite_are_on_the_must_run_lists() -> None:
    assert "tests/unit/test_studio_row_rules_r8.py" in r8_lists.must_run()


# ── Fix round 4 ─────────────────────────────────────────────────────────────


def test_a_grant_cannot_hide_the_field_that_links_a_line_to_its_record() -> None:
    """Rule 19. A save of the lines compares that field with the record."""
    doc = _manifest([HR])
    doc["objects"][0]["fields"].append({"key": "rows", "type": "relation", "to": "row",
                                        "lines": "payslip"})
    doc["objects"].append({"name": "row", "fields": [
        {"key": "payslip", "type": "relation", "to": "payslip"}, {"key": "what", "type": "text"}],
        "access": [{"role": "hr", "read": "all", "hide": ["payslip"]}]})
    errors = validate_manifest(doc)
    assert [e.path for e in errors] == ["$.objects[1].access[0].hide"]
    assert "links each line" in errors[0].message
    doc["objects"][1]["access"] = [{"role": "hr", "read": "all", "hide": ["what"]}]
    assert validate_manifest(doc) == []


#: SHARE-1h. One spec and its largest value for each name of ``FIELD_TYPES``. The spec is the
#: widest one of the type. A new type with no row here fails the test below.
_LARGEST: dict[str, tuple[dict[str, Any], Any]] = {
    "text": ({}, "\x01" * sf.MAX_TEXT_CHARS),
    "longText": ({}, "\x01" * sf.MAX_LONG_TEXT_CHARS),
    "number": ({}, -0.00012345678901234567),
    "money": ({}, {"minor": -(10**15 - 1), "currency": "INR"}),
    "date": ({}, "2026-12-31"),
    "datetime": ({}, "2026-12-31T23:59:59.999999Z"),
    "checkbox": ({}, False),
    "select": ({"options": ["a", "\u00fcn\u00ef"]}, "\u00fcn\u00ef"),
    "multiSelect": ({"options": ["a", "bb", "ccc"]}, ["a", "bb", "ccc"]),
    "person": ({}, "a" * 240 + "@example.test"),
    "relation": ({"to": "x"}, {"id": "a" * sf.MAX_ID_CHARS}),
    "file": ({}, {"id": "00000000-0000-0000-0000-000000000000"}),
    "url": ({}, "https://x.test/" + "\u00fc" * (sf.MAX_URL_CHARS - 15)),
    "email": ({}, "a" * 240 + "@example.test"),
    "phone": ({}, "+123456789012345"),
    "geo": ({}, {"lat": -89.12345678901234, "lng": -179.1234567890123}),
    "richText": ({}, "\x01" * sf.MAX_RICH_TEXT_CHARS),
    "rating": ({"min": 0, "max": sf.MAX_RATING_BOUND}, sf.MAX_RATING_BOUND),
    "duration": ({}, sf.MAX_DURATION_SECONDS - 1),
    "quantity": ({"units": ["\x01" * sf.MAX_UNIT_CHARS]},
                 {"value": "-999999999999999.999999", "unit": "\x01" * sf.MAX_UNIT_CHARS}),
    "percent": ({}, -(sf.MAX_PERCENT_BP - 1)),
    "barcode": ({"format": "qr"}, "\U0001f600" * sf.MAX_QR_CHARS),
    "autonumber": ({"prefix": "P" * sf.MAX_AUTONUMBER_PREFIX},
                   "P" * sf.MAX_AUTONUMBER_PREFIX + str(sf.MAX_AUTONUMBER)),
    "coded": ({"system": "S" * sf.MAX_CODE_SYSTEM_CHARS},
              {"system": "S" * sf.MAX_CODE_SYSTEM_CHARS, "code": "\U0001f600" * sf.MAX_CODED_CHARS}),
}


def _of(kind: str, **more: Any) -> sf.FieldSpec:
    return sf.parse_field_spec({"key": "secret", "type": kind, **more})


@pytest.mark.parametrize("many", [False, True])
@pytest.mark.parametrize("kind", sf.FIELD_TYPES)
def test_the_largest_value_of_a_field_fits_its_bound(kind: str, many: bool) -> None:
    """Rule 18. ``max_entry_bytes`` holds the largest value of each type. SHARE-1h: each type
    has a bound of its own, so none falls to the whole record.
    Mutation: drop one type from ``_max_value_bytes``."""
    assert set(_LARGEST) == set(sf.FIELD_TYPES), "a new type needs its largest value here"
    extra, worst = _LARGEST[kind]
    if many:
        if sf.validate_field_spec({"key": "secret", "type": kind, "many": True, **extra}):
            return  # the type takes no `many`
        extra, worst = {**extra, "many": True}, [worst] * sf.MAX_MANY_ITEMS
    field = _of(kind, **extra)
    sf.check_value(field, worst)
    assert sf.entry_bytes(field.key, worst) <= sf.max_entry_bytes(field)
    assert sf._max_value_bytes(field) != sf.MAX_RECORD_BYTES, f"{kind} has no bound of its own"


def test_a_type_that_the_bounds_do_not_know_gets_the_whole_record() -> None:
    """The bound fails closed."""
    assert sf._max_value_bytes(dataclasses.replace(_of("text"), type="hologram")) == sf.MAX_RECORD_BYTES


@pytest.mark.parametrize(("kind", "narrow"), [
    ("rating", {"min": 1, "max": 2}), ("quantity", {"units": ["g"]}),
    ("barcode", {"format": "ean13"}), ("barcode", {"format": "code128"})])
def test_the_bound_does_not_follow_the_spec_of_today(kind: str, narrow: dict[str, Any]) -> None:
    """SHARE-1h. A stored value can come from an older, wider version of the field."""
    extra, worst = _LARGEST[kind]
    assert sf.max_entry_bytes(_of(kind, **narrow)) == sf.max_entry_bytes(_of(kind, **extra))
    assert sf.entry_bytes("secret", worst) <= sf.max_entry_bytes(_of(kind, **narrow))


def test_the_bound_of_a_select_follows_the_options_of_today() -> None:
    """A KNOWN GAP of SHARE-1h, measured and not repaired. An option that a later version
    dropped can be longer than the bound. The gap is 238 bytes for a ``select`` with the
    longest option in Hindi, and 23,758 bytes for a full ``multiSelect``. Each value check
    refuses the old value before the record cap, so no save reaches the gap
    (``test_r8_a_value_of_an_older_spec_never_lets_the_real_cap_decide``)."""
    old = "\u0915" * 80
    was, now = _of("select", options=["aa", old]), _of("select", options=["aa"])
    assert sf.entry_bytes("secret", old) - sf.max_entry_bytes(now) == 238
    with pytest.raises(sf.FieldError):
        sf.check_value(now, sf.check_value(was, old))
    names = [f"{i:02d}" + "\u0915" * 78 for i in range(sf.MAX_OPTIONS)]
    many, few = _of("multiSelect", options=names), _of("multiSelect", options=names[:1])
    assert sf.entry_bytes("secret", names) - sf.max_entry_bytes(few) == 23_758
    with pytest.raises(sf.FieldError):
        sf.check_value(few, sf.check_value(many, names))


# ── SHARE-1h: the room of the hidden values ──


def _held_hiding(*keys: str, rules: list[dict[str, Any]] | None = None) -> Any:
    """An object with a visible `note`, a visible `n` and hidden *keys*, as a batch holds it
    for a clerk. A key `twice` is a number, and each other key is a long text."""
    fields = [_field("note", "longText"), _field("n", "number"),
              *(_field(k, "number" if k == "twice" else "longText") for k in keys)]
    grants = sa.parse_access([{"role": "clerk", "read": "all", "write": "all", "hide": list(keys)}])
    parsed = tuple(parse_rules(rules or []))
    scope = sa.scope_for(grants, sa.Viewer(ME, frozenset({"clerk"})), owner=False, rules=parsed)
    return store._Held(name="doc", fields=fields, rules=parsed, scope=scope)


def _field(key: str, kind: str) -> sf.FieldSpec:
    return sf.parse_field_spec({"key": key, "type": kind})


def _sized(key: str, size: int) -> dict[str, str]:
    """One entry whose part of the record takes *size* bytes."""
    n = size - sf.entry_bytes(key, "")
    return {key: "\x01" * (n // 6) + "a" * (n % 6)}


def _says(held: Any, before: dict[str, Any], after: dict[str, Any],
          fresh: tuple[str, ...] = ()) -> str:
    try:
        store._record_text(held, before, after, fresh)
    except sf.RecordError as exc:
        return str(exc)
    return "ok"


@pytest.fixture
def real_cap(monkeypatch) -> list[int]:
    """The sizes that the REAL cap refused. The bound must refuse each one first."""
    hits: list[int] = []
    real = store.record_json

    def spy(data: Any) -> str:
        try:
            return real(data)
        except sf.RecordError:
            hits.append(sum(sf.entry_bytes(k, v) for k, v in data.items()))
            raise
    monkeypatch.setattr(store, "record_json", spy)
    return hits


def test_the_real_cap_never_decides_on_hidden_data(real_cap) -> None:
    """The model of SHARE-1h over a grid of sizes. A text that does not grow always saves. The
    answer follows the hidden size in ONE way: the counted size is at most half of the cap, or
    more. `b` is short, so it counts one step of 1,024 bytes."""
    held, half, cap = _held_hiding("a", "b"), sf.MAX_RECORD_BYTES // 2, sf.MAX_RECORD_BYTES
    seen: dict[tuple[bool, int, int], set[str]] = {}
    edge = half - 1_024 + 12
    for hidden in (24, 100, 20_000, edge - 1, edge, edge + 1, half, 40_000, 60_000, cap - 20):
        # The hidden size is the SUM of the two values.
        parts = {**_sized("a", hidden - 12), **_sized("b", 12)}
        for before in (12, 20, 5_000, half - 1, half, half + 1, 45_000):
            if before + hidden > cap:
                continue
            for after in sorted({12, before - 1, before, before + 1, half - 1, half, half + 1,
                                 cap - hidden, cap - hidden + 1, cap - 24, cap}):
                if after < 12:
                    continue
                said = _says(held, {**_sized("note", before), **parts},
                             {**_sized("note", after), **parts})
                seen.setdefault((hidden > edge, before, after), set()).add(said)
                if after <= before:
                    assert said == "ok", (hidden, before, after)
                elif hidden <= edge:
                    assert (said == "ok") == (after <= half), (hidden, before, after)
                else:
                    assert said != "ok", (hidden, before, after)
    # The hidden size changes no answer inside one half.
    assert len(seen) > 100 and all(len(s) == 1 for s in seen.values())
    assert real_cap == []


def test_the_counted_size_is_never_less_than_the_real_one_and_moves_only_by_a_step() -> None:
    """SHARE-1h, each type and each `many`. A small field counts one number for each value and
    for none. A larger one counts a whole step, or its bound. A value over the bound counts as a
    whole record. Mutations: drop the ``max(1``, round down, or return *real*."""
    small = set()
    for kind, (extra, _worst) in _LARGEST.items():
        for many in ({}, {"many": True}):
            if sf.validate_field_spec({"key": "secret", "type": kind, **many, **extra}):
                continue
            field = _of(kind, **many, **extra)
            bound = sf.max_entry_bytes(field)
            top = min(bound, sf.MAX_RECORD_BYTES)
            counts = {n: store._kept_bytes(field, n) for n in (
                0, 1, 12, *(e + d for e in range(1_024, top, 1_024) for d in (-1, 0, 1)), top)
                if n <= top}
            assert all(most == bound >= size >= n for n, (size, most) in counts.items()), kind
            sizes = {size for size, _ in counts.values()}
            if bound <= 4_096:
                small.add((kind, bool(many)))
                assert sizes == {bound}, kind
            else:
                assert all(size == bound or size % 1_024 == 0 for size in sizes), kind
                assert counts[0] == counts[1] == counts[12], kind
            if bound < sf.MAX_RECORD_BYTES:
                assert store._kept_bytes(field, bound + 1) == (sf.MAX_RECORD_BYTES,) * 2, kind
    # A choice list of up to 4,096 bytes shows no size at all, and a wider one counts in steps.
    for options, whole in ((40, True), (60, False)):
        field = _of("multiSelect", options=[f"{i:02d}" + "o" * 78 for i in range(options)])
        bound = sf.max_entry_bytes(field)
        assert (bound <= 4_096) is whole and bound > 1_024
        assert store._kept_bytes(field, 0) == store._kept_bytes(field, 100) == (
            bound if whole else 1_024, bound)
    # A key with no field: the whole record is its bound.
    assert store._kept_bytes(None, 0) == store._kept_bytes(None, 99) == (1_024, sf.MAX_RECORD_BYTES)
    # Each of these types shows nothing of ONE value. A list of them counts in steps.
    one = {"number", "money", "date", "datetime", "checkbox", "select", "person", "relation", "file",
           "email", "phone", "geo", "rating", "duration", "quantity", "percent", "autonumber", "coded"}
    assert {kind for kind, many in small if not many} >= one
    assert not {kind for kind, _ in small} & {"text", "longText", "richText", "url", "barcode"}


def test_random_hidden_fields_never_let_the_real_cap_decide(real_cap) -> None:
    """A property over 3,000 random objects, with a value of an older spec over its bound, a
    missing value and a fresh target. The counted size never falls below the real one. Two
    records with one counted size get one answer. An equal text always saves."""
    rand, cap, half = random.Random(6780), sf.MAX_RECORD_BYTES, sf.MAX_RECORD_BYTES // 2
    kinds, room, over = list(_LARGEST), 0, 0
    for _ in range(3_000):
        fields = [dataclasses.replace(_of(k := rand.choice(kinds), **_LARGEST[k][0]), key=f"h{i}")
                  for i in range(rand.randint(1, 6))]
        held = _held_hiding()
        grants = sa.parse_access([{"role": "clerk", "read": "all", "write": "all",
                                   "hide": [f.key for f in fields]}])
        held = dataclasses.replace(held, fields=[*held.fields, *fields], scope=sa.scope_for(
            grants, sa.Viewer(ME, frozenset({"clerk"})), owner=False))
        fresh = tuple(f.key for f in fields if f.type == "number" and rand.random() < 0.5)
        hidden: dict[str, Any] = {}
        for f in fields:
            bound = sf.max_entry_bytes(f)
            size = rand.choice([0, 14, bound, bound + rand.randint(1, 900), rand.randint(14, 30_000)])
            if f.key in fresh:
                size = min(size, bound)
            if size:
                hidden.update(_sized(f.key, max(size, 14)))
        real = sum(sf.entry_bytes(k, v) for k, v in hidden.items())
        if real > cap - 20:
            continue
        start = rand.randint(12, cap - real)
        size = rand.choice([start, 12, start + 1, half, half + 1, cap - real, cap - real + 1])
        said = _says(held, {**_sized("note", start), **hidden},
                     {**_sized("note", max(12, size)), **hidden}, fresh)
        kept = sum(store._kept_bytes(f, sf.entry_bytes(f.key, hidden[f.key]) if f.key in hidden else 0)[0]
                   for f in fields if f.key not in fresh)
        assert kept >= sum(sf.entry_bytes(k, v) for k, v in hidden.items() if k not in fresh)
        if not fresh:
            assert said == "ok" or size > start
            if size > start and kept <= half and size <= half:
                assert said == "ok"
        room, over = room + (kept <= half), over + (kept > half)
    assert min(room, over) > 300 and real_cap == []


def test_a_hidden_formula_over_visible_data_does_not_stop_an_equal_text(real_cap) -> None:
    """`twice` is hidden, and it reads only `n`. So it counts as it is, before and after."""
    rules = [{"name": "dbl", "kind": "formula", "target": "twice", "rounding": "half_up",
              "expr": {"fn": "add", "args": [{"ref": "n"}, {"ref": "n"}]}}]
    held = _held_hiding("a", "twice", rules=rules)
    assert held.view().no_right_on({}) == {"a", "twice"} and not held.frozen
    before = {**_sized("note", 40_000), "n": 7, "twice": 14, **_sized("a", 20_000)}
    assert _says(held, before, dict(before)) == "ok"
    assert _says(held, before, {**before, **_sized("note", 40_001)}) != "ok"
    assert real_cap == []


def test_a_fresh_roll_up_counts_at_its_largest_outside_the_half(real_cap) -> None:
    """A derived write computes a hidden target again. Its size, before and after, changes
    no answer, and it comes on top of the half."""
    held, half = _held_hiding("a", "twice"), sf.MAX_RECORD_BYTES // 2
    most = sf.max_entry_bytes(_field("twice", "number"))
    for size, answer in ((half - most, "ok"), (half - most + 1, store._SIZE_TEXT)):
        said = {_says(held, {"note": "x", "twice": was, **_sized("a", 20_000)},
                      {**_sized("note", size), "twice": now, **_sized("a", 20_000)}, ("twice",))
                for was in (1, 10**14) for now in (2, 10**15 - 1)}
        assert said == {answer}, size
    # The STORED size of the target is hidden too. It never moves the edge of the half.
    for kept, answer in ((half, "ok"), (half + 1, store._SIZE_TEXT)):
        rest = _sized("a", kept)
        said = {_says(held, {"note": "x", "twice": was, **rest}, {"note": "x", "twice": 5, **rest},
                      ("twice",)) for was in (1, 10**14)}
        assert said == {answer}, kept
    assert real_cap == []


def test_the_owner_keeps_the_whole_cap_and_a_create_the_real_one() -> None:
    held, full = _held_hiding("a"), _sized("note", sf.MAX_RECORD_BYTES)
    owner = dataclasses.replace(held, scope=sa.scope_for(None, sa.Viewer(ME), owner=True))
    assert _says(owner, {"note": "x"}, full) == "ok" == _says(held, None, full)
    over = _says(owner, {"note": "x"}, _sized("note", sf.MAX_RECORD_BYTES + 1))
    assert over.endswith("Shorten a long value.")


def test_the_refusal_says_what_helps_and_names_no_size_of_a_hidden_value() -> None:
    assert "Keep the text that you can read shorter." in store._SIZE_TEXT
    assert re.findall(r"\d+", store._SIZE_TEXT) == [str(sf.MAX_RECORD_BYTES)]


def test_the_access_check_comes_before_the_formulas_on_each_write() -> None:
    """Rule 13, the order, as a source fence. On a create and on a change,
    `_check_write` runs before the formulas, so no formula error comes first.
    `test_r8_the_access_check_of_a_change_comes_before_each_formula` is the R8
    fence of the same rule."""
    source = (_ROOT / "apps" / "services" / "gateway" / "gateway" / "studio"
              / "objects_store.py").read_text(encoding="utf-8")
    body = source.split("async def _apply_write(", 1)[1].split("\ndef ", 1)[0]
    create, change = body.split("mark = _live_mark(batch, step)", 1)
    assert create.index("_check_write(held, None, checked") < create.index(
        "clean = run_formulas(held.plan, held.name, checked)")
    assert change.index("_check_write(held, mark.after, checked") < change.index(
        "clean = _formulas(held, checked, mark.after)")


# ── SHARE-1a: the roles of an install ──────────────────────────────────────


def _installed(access: Any, *roles: str, name: str = "slip") -> sa.Viewer:
    return sa.Viewer(ME, frozenset(roles), installed={name: access})


_CLERK = sa.Grant("clerk", write=True, hide=("amount",))
_READER = sa.Grant("reader")


def test_a_viewer_with_no_install_keeps_the_scope_of_before() -> None:
    """The owner path, a package of the product and each flag-off call."""
    grants = (_CLERK, _READER)
    for roles in ((), ("clerk",), ("reader", "clerk")):
        viewer = sa.Viewer(ME, frozenset(roles))
        assert viewer.installed is None
        assert sa.scope_for(None, viewer, owner=False) == sa.Scope(ME, True)
        assert sa.scope_for(grants, viewer, owner=False).grants == tuple(
            g for g in grants if g.role in roles)
    assert sa.scope_for(grants, _installed(None), owner=True, name="slip").open


def test_an_object_that_the_installed_version_does_not_hold_gives_no_access() -> None:
    viewer = _installed(None, sa.EDITOR)
    for name in ("other", None):
        scope = sa.scope_for(None, viewer, owner=False, name=name)
        assert not scope.open and not scope.reads and not scope.writes


@pytest.mark.parametrize(("installed", "stored"), [
    ((_CLERK,), None), (None, (_CLERK,)), ((_CLERK,), (_CLERK, _READER)),
    ((_CLERK,), (sa.Grant("clerk", write=True),)), ((_READER,), (sa.Grant("reader", write=True),)),
    ((_READER,), (sa.Grant("reader", where="employee"),)), ((), None),
])
def test_grants_that_differ_from_the_installed_ones_stop_the_call(installed: Any, stored: Any) -> None:
    viewer = _installed(installed, "clerk", "reader")
    with pytest.raises(sa.AccessChanged):
        sa.scope_for(stored, viewer, owner=False, name="slip")
    closed = sa.source_scope(stored, viewer, name="slip")
    assert not closed.open and not closed.reads and not closed.shows_all(())


def test_the_same_grants_in_another_order_are_the_same_access() -> None:
    a = (sa.Grant("clerk", write=True, hide=("amount", "note")), _READER)
    b = (_READER, sa.Grant("clerk", write=True, hide=("note", "amount")))
    assert sa.same_access(a, b) and sa.same_access(None, None)
    assert not sa.same_access((_READER, _READER), (_READER,))
    assert not sa.same_access((_READER, _READER), (_READER, _CLERK))


def test_only_the_editor_writes_an_open_object_of_an_install() -> None:
    read = sa.scope_for(None, _installed(None, "clerk"), owner=False, name="slip")
    assert not read.open and read.shows_all(("amount",)) and read.sees(TEAM) and not read.row_bound
    assert not read.writes and not read.may_write(TEAM)
    assert read.write_problem(None, TEAM) is not None
    assert read.write_problem(TEAM, None) == ("row", None)
    assert read.maybe_hidden() == frozenset()
    assert sa.scope_for(None, _installed(None, sa.EDITOR), owner=False, name="slip").open


def test_the_editor_adds_nothing_to_an_object_with_access() -> None:
    grants = (sa.Grant(sa.EDITOR, write=True), _READER)
    scope = sa.scope_for(grants, _installed(grants, sa.EDITOR, "reader"), owner=False, name="slip")
    assert scope.grants == (_READER,) and not scope.writes


def test_a_read_role_never_widens_a_write_role() -> None:
    """Finding 1. The reader shows `amount`, and the clerk grant hides it."""
    scope = sa.scope_for((_CLERK, _READER), sa.Viewer(ME, frozenset({"clerk", "reader"})),
                         owner=False)
    assert scope.hidden_for(TEAM) == frozenset()
    assert scope.unwritable(TEAM) == {"amount"}
    wide = sa.scope_for((_CLERK, sa.Grant("boss", write=True)),
                        sa.Viewer(ME, frozenset({"clerk", "boss"})), owner=False)
    assert wide.unwritable(TEAM) == frozenset()
    assert sa.Scope(ME, True).unwritable(TEAM) == frozenset()


def test_no_manifest_declares_the_reserved_role_and_editor_is_a_plain_one() -> None:
    """An app from before SHARE-1a may declare ``editor``. It still publishes,
    and the role writes no open object."""
    def errors(role: str) -> list[str]:
        return [e.path for e in validate_manifest({
            "studio": 1, "id": "x", "name": "X", "purpose": "p", "roles": [role],
            "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
            "actions": []})]

    assert "$.roles[0]" in errors(sa.EDITOR) and "$.roles[0]" not in errors("editor")
    assert sa.parse_roles(["clerk", "editor"]) == ("clerk", "editor")
    assert not sa.scope_for(None, _installed(None, "editor"), owner=False, name="slip").open


def _app(roles: set[str], **over: Any) -> Any:
    from gateway.package_host.viewer import InstalledApp

    manifest = {"roles": ["clerk", "reader"], "objects": [
        {"name": "slip", "fields": [], "access": [_CLERK.stored(), _READER.stored()]},
        {"name": "note", "fields": []}, {"name": "bad", "fields": [], "access": "all"}]}
    return InstalledApp(**{"id": "a", "version": 1, "manifest": manifest,
                           "roles": frozenset(roles), **over})


def test_the_one_helper_gives_roles_only_behind_the_flag(monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.package_host import viewer as host

    app = _app({"clerk", "+editor", "ghost"})
    for listed, org in (("", "o1"), ("o2", "o1"), ("*", None)):
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", listed)
        assert host.row_viewer(ME, app, org) == sa.Viewer(ME)
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "o1")
    assert host.row_viewer(ME, object(), "o1") == sa.Viewer(ME)
    got = host.row_viewer(ME, app, "O1")
    # `ghost` is in the map and not in the version, so it gives nothing.
    assert got.roles == {"clerk", "+editor"}
    assert got.installed == {"slip": (_CLERK, _READER), "note": None, "bad": ()}
    assert host.may_write(got, "slip") and host.may_write(got, "note")
    assert not host.may_write(got, "bad") and not host.may_write(got, "other")
    reader = host.row_viewer(ME, _app({"reader"}), "o1")
    assert not host.may_write(reader, "slip") and not host.may_write(reader, "note")
    editor = host.row_viewer(ME, _app({"+editor"}), "o1")
    assert not host.may_write(editor, "slip") and host.may_write(editor, "note")
    assert not host.may_write(sa.Viewer(ME, frozenset({"clerk"})), "slip")


@pytest.mark.parametrize("raw", [
    {"name": "floor", "kind": "group_sum_min", "group_by": ["state"], "field": "n", "min": 1},
    {"name": "rate", "kind": "lookup", "target": "n", "source": "card", "field": "n",
     "match": [{"field": "state", "ref": "state"}]}], ids=lambda r: r["kind"])
def test_a_create_stops_when_a_tainted_rule_reads_the_initial_state(raw: dict[str, Any]) -> None:
    """SHARE-1f. The store fills `state`, and it counts as set for a rule over data
    that the viewer cannot read. So no create of a worker saves. Mutations: drop
    ``_sent`` or ``_lookup_pins`` from ``create_never_saves``."""
    from datetime import UTC, datetime

    flow = {"name": "flow", "kind": "state_machine", "field": "state", "initial": "open",
            "moves": [{"from": "open", "to": "shut"}]}
    worker = sa.Grant("worker", where="who", write=True)

    def row(name: str, access: Any, rules: list[dict[str, Any]]) -> store.StudioObject:
        at = datetime.now(UTC)
        return store.StudioObject(
            name, "p", name, None, ME, at, at, access=access, constraints=stored_rules(rules),
            fields=tuple(sf.parse_field_spec(f) for f in (
                {"key": "who", "type": "person", "hot": True}, {"key": "n", "type": "number"},
                {"key": "state", "type": "select", "options": ["open", "shut"], "hot": True})))

    card = row("card", (sa.Grant("clerk"),), [])
    for rules, stops in (([flow, raw], True), ([flow], False)):
        obj = row("job", (worker,), rules)
        viewer = sa.Viewer(ME, frozenset({"worker"}), {"job": (worker,), "card": card.access})
        scope = store.object_scope(viewer, obj)
        found = store.source_scopes(viewer, [obj, card])
        known = frozenset(f.key for f in obj.fields)
        assert store.create_never_saves(obj, scope, [obj, card], found, known) is stops


@pytest.mark.parametrize(("hides", "stops"), [((True, True), True), ((True, False), False), ((False, False), False)])
def test_a_new_line_stops_when_each_write_grant_hides_its_link(hides: tuple[bool, bool], stops: bool) -> None:
    """SHARE-1f-2. The store fills the link of a new line after the check of a hidden
    key. So one write grant that shows the link lets the line save, and a create of the
    object with no parent write still stops. Mutation: drop
    ``f.key not in filled_link``."""
    from datetime import UTC, datetime

    grants = tuple(sa.Grant(role, where=key, write=True, hide=("job",) if hid else ())
                   for role, key, hid in zip(("a", "b"), ("who", "boss"), hides, strict=True))
    at = datetime.now(UTC)
    line = store.StudioObject(
        "line", "p", "line", None, ME, at, at, access=grants, constraints=stored_rules([]),
        fields=tuple(sf.parse_field_spec(f) for f in (
            {"key": "who", "type": "person", "hot": True}, {"key": "boss", "type": "person", "hot": True},
            {"key": "job", "type": "relation", "to": "job", "hot": True, "required": True})))
    viewer = sa.Viewer(ME, frozenset({"a", "b"}), {"line": grants})
    scope, known = store.object_scope(viewer, line), frozenset({"who", "boss", "job"})
    found = store.source_scopes(viewer, [line])
    assert store.create_never_saves(line, scope, [line], found, known, link="job") is stops
    assert store.create_never_saves(line, scope, [line], found, known) is any(hides)


@pytest.mark.parametrize(("raw", "want"), [
    ({"clerk": [ME]}, {"clerk"}), ({"clerk": ["group:ops"]}, {"clerk"}),
    ({"clerk": ["org"], "reader": ["group:eng"]}, {"clerk"}),
    ('{"clerk": ["group:ops"], "reader": ["ana@x.test"]}', {"clerk", "reader"}),
    (None, set()), ("{", set()), ([ME], set()), ({"clerk": ME}, set()), ({"clerk": [1, None]}, set()),
])
def test_a_role_map_gives_the_roles_of_the_member_and_the_groups(raw: Any, want: set[str]) -> None:
    from gateway.package_host.resolve import member_roles

    assert member_roles(raw, ME, ["group:ops"]) == want
    assert member_roles(raw, "", ["group:ops"]) == frozenset()


def test_a_role_map_is_stored_folded_and_capped() -> None:
    from gateway.package_host import store as host

    assert host.clean_role_map({"b": ["group:X", "Ana@X.test", "ana@x.test"], "a": []}) == {
        "b": ("ana@x.test", "group:x")}
    assert host.clean_role_map(None) == host.clean_role_map({}) == {}
    full = {"a": [f"m{i}@x.test" for i in range(host.MAX_MAP_SUBJECTS)]}
    assert len(host.clean_role_map(full)["a"]) == host.MAX_MAP_SUBJECTS
    for bad in ([], "x", {"a": "ana@x.test"}, {"a": ["nobody"]}, {"a": [None]}, {"a": ["a\x00@x.t"]},
                {**full, "b": [ME]}, {f"r{i}": [ME] for i in range(host.MAX_MAP_ROLES + 1)}):
        with pytest.raises(host.RoleMapRefused) as caught:
            host.clean_role_map(bad)
        assert caught.value.code == "bad_role_map" and "@" not in str(caught.value)


def test_the_scope_of_the_roles_route_takes_private_and_no_address() -> None:
    from gateway.package_host import store as host
    from gateway.package_host.studio_app import roles_scope

    assert roles_scope("private", "Ana@X.test") == ("private", ME)
    assert roles_scope("Org", ME) == ("org", "org")
    assert roles_scope("group:Ops", ME) == ("group", "group:ops")
    for bad in (None, "", "bob@x.test", 3, "team"):
        with pytest.raises(host.ScopeRefused):
            roles_scope(bad, ME)


#: The call sites that may give a ``Viewer`` roles or an installed access. The
#: helper of SHARE-1a is the one that answers a member. ``reader_hidden_keys``
#: asks what ANY reader could miss, and it answers no member.
_VIEWERS_WITH_ROLES = {
    ("apps/services/gateway/gateway/package_host/viewer.py", "row_viewer"),
    ("apps/services/gateway/gateway/studio/objects_store.py", "reader_hidden_keys"),
    # SHARE-2c-2. It asks who CAN read a field, for the card of a publish. It reads no record.
    ("packages/acb_common/acb_common/studio_sensitivity.py", "_needs"),
}


def test_only_the_one_helper_builds_a_viewer_with_roles() -> None:
    found: set[tuple[str, str]] = set()
    for root in ("apps", "packages"):
        for path in (_ROOT / root).rglob("*.py"):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            if "Viewer(" not in source:
                continue
            for fn in ast.walk(ast.parse(source)):
                if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                for call in ast.walk(fn):
                    name = getattr(getattr(call, "func", None), "id", None) or getattr(
                        getattr(call, "func", None), "attr", None)
                    if name == "Viewer" and (len(call.args) > 1 or any(
                            k.arg != "surface" for k in call.keywords)):
                        found.add((path.relative_to(_ROOT).as_posix(), fn.name))
    assert found == _VIEWERS_WITH_ROLES
    # `dataclasses.replace(viewer, roles=...)` is the other way to add a role, or a surface.
    for path in (_ROOT / "apps/services/gateway/gateway").rglob("*.py"):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(call, ast.Call) and getattr(call.func, "attr", getattr(
                    call.func, "id", "")) == "replace" and any(
                    k.arg in ("installed", "roles", "surface") for k in call.keywords):
                raise AssertionError(f"{path}: {ast.unparse(call)}")


def test_the_role_map_migration_is_expand_only() -> None:
    files = [p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
             if "package_install ADD COLUMN IF NOT EXISTS role_map" in p.read_text(encoding="utf-8")]
    assert len(files) == 1, files
    sql = "\n".join(line for line in files[0].read_text(encoding="utf-8").splitlines()
                    if not line.startswith("--"))
    assert sql.index("SET lock_timeout") < sql.index("ALTER TABLE")
    assert "role_map JSONB NULL;" in sql and "NOT VALID" in sql
    assert sql.index("NOT VALID") < sql.index("VALIDATE CONSTRAINT package_install_role_map")
    for word in ("DEFAULT", "DROP", "SET NOT NULL", "UPDATE ", "RENAME"):
        assert word not in sql, word
