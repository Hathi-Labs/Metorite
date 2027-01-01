"""SHARE-2a (task 6585): the level of a field and the ``reveal`` of a grant, with no database.

Spec: ``project-docs/specs/ai_studio_rows/SHARE-2.md``. Code: ``studio_fields.py``,
``studio_access.py`` and ``studio_sensitivity.py``. The store is ``test_studio_sensitivity_r8.py``.

The table ``tests/fixtures/studio_sensitivity_cases.json`` holds one case for each refusal
that a manifest alone can show. ``draftProblems.test.ts`` reads the same table.
"""

from __future__ import annotations

import ast
import copy
import json
import random
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import studio_access as sa
from acb_common import studio_sensitivity as ss
from acb_common.studio_consent import consent, widens
from acb_common.studio_fields import (
    FieldError,
    check_can_be_hot,
    parse_field_spec,
    stored_field,
)
from acb_common.studio_manifest import validate_manifest
from acb_common.studio_rules import parse_rules
from acb_common.studio_sensitivity import (
    MORE_ROLES,
    NO_ROLE_LOSES,
    LevelObject,
    closed_objects,
    field_reads,
    level_problems,
    levels_over,
    package_levels,
    raw_chat_opened,
    raw_levels,
    raw_more_roles,
    raw_readers,
    with_levels,
)
from gateway.studio import objects_store as store

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "tests/fixtures/studio_sensitivity_cases.json").read_text(encoding="utf-8"))["cases"]
READERS = json.loads((ROOT / "tests/fixtures/studio_readers_cases.json").read_text(encoding="utf-8"))["cases"]
HEAD = {"studio": 1, "id": "pay_app", "name": "Pay", "purpose": "Pay runs.", "roles": ["hr"]}
ADD = {"fn": "add", "args": [{"ref": "a"}, {"ref": "b"}]}


def _field(key: str, level: str | None = None, kind: str = "number", **more: Any) -> Any:
    return parse_field_spec({"key": key, "type": kind, "sensitivity": level, **more})


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_a2_refuses_each_case_of_the_shared_table(case: dict[str, Any]) -> None:
    keys = ("objects", "actions", "views", "exports")
    found = validate_manifest({**HEAD, **{k: case[k] for k in keys if k in case}})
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


OPEN_LEVELS = {"iban": "restricted", "mail": "personal"}


@pytest.mark.parametrize(("surface", "is_open", "absent", "marked"), [
    ("app", False, set(), set()), ("app", True, set(), set()),
    ("chat", False, set(), {"iban"}), ("chat", True, {"iban", "mail"}, set()),
    *((s, o, {"iban", "mail"}, set()) for s in ("search", "export", "logic", None) for o in (True, False))])
def test_the_surface_table(surface: Any, is_open: bool, absent: set[str], marked: set[str]) -> None:
    """SHARE-2c. The table of the spec, for a viewer who has the right, the owner too."""
    for owner in (True, False):
        left = sa.withheld_keys(OPEN_LEVELS, surface, owner=owner, is_open=is_open)
        marks = sa.marked_keys(OPEN_LEVELS, surface, is_open=is_open)
        assert marks == marked and marks <= left
        # An open object holds no restricted field. A level that this code does not know fails closed.
        assert left - marks == ({"iban"} if surface == "app" and is_open and not owner else absent)
        assert not sa.withheld_keys({}, surface, owner=owner, is_open=is_open)
    assert sa.quiet_keys(OPEN_LEVELS, surface) == (set() if surface == "app" else set(OPEN_LEVELS))


def test_a_viewer_has_no_surface_until_a_caller_names_one() -> None:
    assert sa.Viewer("m@pay.test").surface is None
    for bad in ("App", "", "web"):
        with pytest.raises(ValueError, match="surface"):
            sa.Viewer("m@pay.test", surface=bad)


def test_the_mark_is_found_at_each_depth_and_no_other_text_is_one() -> None:
    for sent in (sa.MARK, f" {sa.MARK} ", ["a", sa.MARK], {"id": sa.MARK}, [{"minor": 1, "x": [sa.MARK]}]):
        assert sa.holds_mark(sent), sent
    for sent in (None, 1, "", "restricted", f"see {sa.MARK}", [], {sa.MARK: 1}):
        assert not sa.holds_mark(sent), sent
    # Task 6776. A loop, so a very deep value gives an answer and no error.
    for leaf, found in ((sa.MARK, True), ("x", False)):
        deep: object = leaf
        for n in range(20_000):
            deep = [deep] if n % 2 else {"k": deep}
        assert sa.holds_mark(deep) is found


#: SHARE-2c. Each call that builds a viewer, by file and function, with the surface that it names.
#: ⚠️ A new row is a new reader of values. Name its surface, or `none` for no sensitive value.
GATEWAY = "apps/services/gateway/gateway"
VIEWERS: dict[tuple[str, str], list[str]] = {
    ("package_host/role_facts.py", "role_rights"): ["none"],
    ("package_host/share_check.py", "_roles"): ["none"],
    # SHARE-1c-2b: it gives the rights of the member and no value, for the package route and the chat.
    ("package_host/viewer.py", "rights_of"): ["none"],
    ("package_host/viewer.py", "row_viewer"): ["surface", "surface"],
    ("routes/crm/form_module.py", ""): ["none"],
    ("routes/crm/own_modules.py", "_viewer"): ["none"],
    ("routes/crm/products.py", "_viewer"): ["none"],
    ("routes/studio/csv_import.py", "_run_chunk"): ["SURFACE_APP"],
    ("studio/data_publish.py", "finish"): ["none"],
    ("studio/data_restore.py", "follow_ledgers"): ["none"],
    ("routes/studio/files.py", "_may_upload"): ["none"],
    ("routes/studio/files.py", "_read"): ["none"],
    # SHARE-1c-1: it asks for the right only, and no value of it leaves the store.
    ("routes/studio/invoke.py", "_ask_access"): ["none"],
    ("routes/studio/invoke.py", "_ask_fields"): ["SURFACE_CHAT"],
    ("routes/studio/invoke.py", "_check"): ["none"],
    ("routes/studio/invoke.py", "_do_object_write"): ["out.surface"],
    ("routes/studio/invoke.py", "_plan_title"): ["none"],
    ("routes/studio/invoke.py", "_record_before"): ["SURFACE_CHAT"],
    ("routes/studio/invoke.py", "_record_unmoved"): ["none", "none"],
    ("routes/studio/invoke.py", "_render_read"): ["SURFACE_EXPORT"],
    ("routes/studio/invoke.py", "_render_store"): ["SURFACE_EXPORT"],
    ("routes/studio/invoke.py", "_row_viewer"): ["surface", "surface"],
    ("routes/studio/invoke.py", "_run_as_session"): ["none"],
    ("routes/studio/invoke.py", "_run_logic"): ["SURFACE_LOGIC"],
    ("routes/studio/invoke.py", "_run_read"): ["out.surface"],
    ("routes/studio/invoke.py", "workflow_titles"): ["none"],
    ("routes/studio/views.py", "_readable"): ["none"],
    ("studio/app_exports.py", "reach"): ["SURFACE_EXPORT", "SURFACE_EXPORT"],
    ("routes/workflows/record_values.py", "RecordValues"): ["none"],
    ("routes/workflows/record_values.py", "open_source"): ["none"],
    ("studio/graph_records.py", "open_records"): ["none"],
    ("studio/late_records.py", "_read_store"): ["none"],
    ("studio/late_records.py", "_running_apps"): ["none"],
    ("studio/objects_store.py", ""): ["SURFACE_EXPORT"],
    ("studio/objects_store.py", "_check_cross_relations"): ["none"],
    ("studio/objects_store.py", "reader_hidden_keys"): ["SURFACE_EXPORT"],
    **{("studio/ops_opening_load.py", f): ["none"] for f in ("_create", "_load", "_opened", "_read", "check_listed")},
    ("packages/acb_common/acb_common/studio_sensitivity.py", "_needs"): ["surface"],
    ("studio/search.py", "search_records"): ["SURFACE_SEARCH"],
    ("studio/search_meaning.py", "_spots"): ["SURFACE_SEARCH"],
    ("studio/timer_bell.py", "bell_rows"): ["none", "none"],
}
#: The places that may name the surface `app`.
APP_PLACES = {*(("packages/acb_common/acb_common/studio_sensitivity.py", f)  # they read no record
                for f in ("readers", "reach", "more_roles", "raw_readers")),
              ("routes/studio/invoke.py", "invoke_action"), ("routes/studio/csv_import.py", "_run_chunk"),
              # SHARE-1f-2: it answers NAMES of keys for the screens of the app. It reads no record.
              ("studio/objects_store.py", "unread_keys")}
#: A call that builds a viewer, and the place of its positional surface.
_BUILDERS = {"Viewer": 3, "_row_viewer": 3, "row_viewer": None}


def _surface_sites(words: str) -> tuple[dict[str, list[str]], set[str]]:
    """The surfaces that each top-level function of *words* names, and the functions that name `app`."""
    tree, sites, app = ast.parse(words), {}, set()
    for top in tree.body:
        name = getattr(top, "name", "")
        for n in ast.walk(top):
            if isinstance(n, ast.ImportFrom) and any(a.name in _BUILDERS and a.asname for a in n.names):
                sites.setdefault(name, []).append("an alias of a builder")
            if isinstance(n, (ast.Name, ast.Attribute)) and ast.unparse(n).endswith("SURFACE_APP"):
                app.add(name)
            if isinstance(n, ast.Attribute) and n.attr == "surface" and isinstance(n.ctx, ast.Store):
                sites.setdefault(f"{name} sets", []).append(ast.unparse(n))
            if isinstance(n, ast.Dict):
                # SHARE-2c-2: `replace(v, **{"surface": ...})` carries the surface as a key of a dict.
                for value in (ast.unparse(v) for k, v in zip(n.keys, n.values, strict=True)
                              if isinstance(k, ast.Constant) and k.value == "surface"):
                    sites.setdefault(name, []).append(f"a dict {value}")
                    if value == "'app'":
                        app.add(name)
            if not isinstance(n, ast.Call):
                continue
            call = ast.unparse(n.func).rpartition(".")[2]
            named = [ast.unparse(k.value) for k in n.keywords if k.arg in ("surface", None)]
            if call in _BUILDERS:
                at = _BUILDERS[call]
                place = [ast.unparse(n.args[at])] if at is not None and len(n.args) > at else []
                sites.setdefault(name, []).append((named or place or ["none"])[0])
                if "'app'" in (named or place):
                    app.add(name)
            elif any(k.arg == "surface" for k in n.keywords) or (
                    call == "setattr" and len(n.args) > 1 and ast.unparse(n.args[1]) == "'surface'"):
                # Any callee can carry the surface to a viewer, as `_Outcome` does.
                value = named or [ast.unparse(n.args[2])]
                sites.setdefault(name, []).append(f"{call} {value[0]}")
                if "'app'" in value:
                    app.add(name)
    return sites, app


def _all_sites() -> tuple[dict[tuple[str, str], list[str]], set[tuple[str, str]]]:
    root, sites, app = Path(__file__).resolve().parents[2], {}, set()
    for part in ("apps", "packages", "scripts"):
        for path in (root / part).rglob("*.py"):
            if "node_modules" in path.parts or path.name == "studio_access.py" or ".venv" in path.parts:
                continue
            words = path.read_text(encoding="utf-8")
            if not any(b in words for b in ("Viewer(", "row_viewer", "SURFACE_APP", "surface=", '"surface"', "'surface'")):
                continue
            rel = path.relative_to(root).as_posix().removeprefix(f"{GATEWAY}/")
            found, places = _surface_sites(words)
            if "studio" not in rel and "studio_access" not in words:
                # The keyword `surface` of another domain. The literal `app` still counts there.
                found = {k: kept for k, v in found.items() if (kept := [s for s in v if " " not in s])}
            sites.update({(rel, k): sorted(v) for k, v in found.items()})
            app |= {(rel, k) for k in places}
    return sites, app


def test_each_place_that_builds_a_viewer_names_its_surface_here() -> None:
    """R7. A new reader of values fails here until this table names its surface."""
    sites, _ = _all_sites()
    assert sites.pop(("routes/studio/invoke.py", "invoke_action sets")) == ["out.surface"]
    assert sites == {k: sorted(v) for k, v in VIEWERS.items()}


def test_only_the_door_and_the_csv_import_give_the_surface_app_after_the_proof() -> None:
    """R7. `app` shows each sensitive value, so the direct proof of the BFF decides it."""
    assert _all_sites()[1] == APP_PLACES
    routes = Path(store.__file__).parents[1] / "routes/studio"
    door = next(n for n in ast.parse((routes / "invoke.py").read_text(encoding="utf-8")).body
                if getattr(n, "name", "") == "invoke_action")
    said = {ast.unparse(t): ast.unparse(n.value) for n in ast.walk(door) if isinstance(n, ast.Assign)
            for t in n.targets}
    assert said["direct"] == "_is_direct(request, user)"
    assert said["out.surface"] == "SURFACE_APP if direct else SURFACE_CHAT"
    csv = ast.parse((routes / "csv_import.py").read_text(encoding="utf-8"))
    callers = {n.name: ast.unparse(n) for n in csv.body if isinstance(n, ast.AsyncFunctionDef)
               and "_run_chunk(" in ast.unparse(n) and n.name != "_run_chunk"}
    assert set(callers) == {"run_import"}
    proof = callers["run_import"].index("if not _is_direct(request, user):\n        raise HTTPException(")
    assert proof < callers["run_import"].index("_run_chunk(")


@pytest.mark.parametrize("bad", [
    "async def peek(db): return Viewer('a@b.c')", "x = _viewer.row_viewer(m, p, o, surface='app')",
    "def f(m): return Viewer(m, frozenset(), None, 'app')", "def f(v): return replace(v, surface='app')",
    "def f(out): out.surface = SURFACE_APP", "def f(): from s import Viewer as V",
    "def f(v): return replace(v, **{'surface': 'app'})", "def f(v): return replace(v, **{'surface': where})",
    "def f(): return _Outcome(action='x', surface='app')", "def f(out): setattr(out, 'surface', 'app')",
    "async def f(db): await _run_read(db, m, p, r, b'', _Outcome(action='x', surface='app'))"])
def test_the_scan_sees_a_new_place(bad: str) -> None:
    sites, app = _surface_sites(bad)
    assert sites and ("app" not in bad.lower() or app)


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
        assert len(found) == 3, "`_build_view`, `_Held.view` and `unread_keys` build a view"


def test_the_unread_keys_read_no_value() -> None:
    """R7. SHARE-1f-2. `unread_keys` names the surface `app` with no proof of the BFF. So it takes no
    session, and its answer is the set of names. Only the package read of a viewer calls it."""
    fn = next(n for n in ast.parse(Path(store.__file__).read_text(encoding="utf-8")).body
              if getattr(n, "name", "") == "unread_keys")
    assert isinstance(fn, ast.FunctionDef) and ast.unparse(fn.returns) == "frozenset[str]"
    assert [a.arg for a in fn.args.args] == ["obj", "scope", "rows", "sources"]
    root = Path(store.__file__).parents[1]
    assert {p.relative_to(root).as_posix() for p in root.rglob("*.py")
            if "unread_keys(" in p.read_text(encoding="utf-8")} == {
        "studio/objects_store.py", "package_host/viewer.py"}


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


def test_a_view_reads_the_object_of_its_action_and_an_odd_view_never_raises() -> None:
    def reads(view: Any, actions: Any = ()) -> list[tuple[str, str]]:
        return [(r.object, r.field) for r in field_reads([view], actions)]
    args = {"filter": [{"field": "iban"}]}
    act = [{"id": "x", "uses": "object:pay.list"}, {"id": "x", "uses": "object:other.list"}]
    # The door runs the action, so its object wins over `object`. The first action of an id wins.
    assert reads({"id": "v", "object": "team", "source": {"action": "x", "args": args}}, act) == [("pay", "iban")]
    assert reads({"id": "v", "source": {"object": "pay", "args": args}}) == [("pay", "iban")]
    for odd in (None, 3, {}, {"source": 3}, {"object": "pay", "source": {"args": 3}},
                {"object": "pay", "source": {"args": {"filter": 3, "sort": [3], "group_by": {}, "measures": [{"field": []}]}}}):
        assert reads(odd) == [] and field_reads(odd, odd) == []


def _opens(level: str, *reveal: str, role: str = "hr") -> dict[str, Any]:
    return {**HEAD, "roles": ["hr"], "objects": [{
        "name": "pay", "label": "Pay slip", "access": [{"role": role, "read": "all", "reveal": list(reveal)}],
        "fields": [{"key": "iban", "label": "Bank account", "type": "text", "sensitivity": level},
                   {"key": "note", "type": "text"}]}]}


def test_each_card_names_a_new_reveal_and_a_lower_level() -> None:
    """The consent of an install, the publish card of the chat and the plan card. Mutations: drop
    the rights or the levels of ``raw_opened`` from ``widens`` -> red."""
    from acb_skills import studio_publish_card as card
    from acb_skills.studio_tools import outline_text

    old, new = _opens("restricted"), _opens("personal", "iban")
    shows, lowers = "Shows the field `pay.iban` to the role `hr`.", "Lowers the level of the field `pay.iban` from restricted to personal."
    assert {shows, lowers} <= set(widens(old, new))
    assert shows in widens(None, new) and lowers not in widens(None, new)
    for same in ((new, new), (old, old), (_opens("personal"), _opens("restricted")), (new, _opens("personal"))):
        assert not {shows, lowers} & set(widens(*same))
        assert not any(line.startswith("Lowers") for line in widens(*same))
    # A level that the new manifest leaves out stays, so nothing opens.
    kept = _opens("restricted")
    del kept["objects"][0]["fields"][0]["sensitivity"]
    assert not any(line.startswith("Lowers") for line in widens(old, kept))
    groups = card.groups_of(old, new, {}, {}, first=False)
    [access] = [g for g in groups if g["id"] == "access"]
    said = {r["text"]: r["reach"] for r in access["rows"]}
    assert said["The role hr can now read the sensitive field Bank account of Pay slip"] is True
    assert said["The field Bank account of Pay slip is less protected: it goes from restricted to personal"] is True
    assert "Who reads a sensitive field (1): «hr» reads «pay.iban»" in outline_text(new, fence=True)
    assert "sensitive field" not in outline_text(old)


def _doc(access: Any, level: str | None = "personal", rules: Any = ()) -> dict[str, Any]:
    fields = [{"key": "iban", "label": "Bank account", "type": "text", **({"sensitivity": level} if level else {})},
              {"key": "a", "type": "number"}, {"key": "total", "type": "number"}, {"key": "note", "type": "text"}]
    return {**HEAD, "roles": ["hr", "boss"], "objects": [{"name": "pay", "label": "Pay slip", "fields": fields,
            "rules": list(rules), **({} if access is None else {"access": access})}]}


def _hr(*reveal: str, hide: tuple[str, ...] = (), role: str = "hr") -> dict[str, Any]:
    return {"role": role, "read": "all", "reveal": list(reveal), "hide": list(hide)}


def test_a_field_opens_with_no_new_reveal_too() -> None:
    """Fix round, P1. The rights before and after, and not the pairs in the text. Mutations: leave ``EVERY``
    out of ``readers``, or read no ``hide`` -> red."""
    def shows(old: Any, new: Any, levels: Any = None) -> list[str]:
        return [x for x in widens(old, new, levels) if x.startswith("Shows")]
    every = "Shows the field `pay.iban` to every member who reaches the app."
    role = "Shows the field `pay.iban` to the role `hr`."
    closed, opens = _doc([_hr()]), _doc(None)
    assert shows(closed, opens) == [every] and shows(None, opens) == [every]  # (a), and a first publish
    assert shows(_doc([_hr("iban")]), opens) == [every]
    assert shows(_doc([_hr("iban", hide=("iban",))]), _doc([_hr("iban")])) == [role]  # (b)
    assert shows(closed, _doc([_hr("iban", hide=("iban",))])) == []
    # Who had the right as a member of an open app gets nothing new in the app. The AI chat of an open object
    # gives no sensitive value, so there it is new (task 6886). A right that is new in both gets one line.
    chat = "Shows the field `pay.iban` in the AI chat of the role `hr`."
    assert shows(opens, _doc([_hr("iban")])) == [chat] and shows(opens, opens) == []
    assert shows(closed, _doc([_hr("iban")])) == [role]
    # A restricted value goes to no chat, so a lower level opens it there. An open object holds no restricted one.
    top = _doc([_hr("iban")], "restricted")
    assert shows(opens, top) == [] and shows(top, _doc([_hr("iban")])) == [chat]
    # The consent that the member agreed to does not change, so no install asks again by itself.
    assert "AI chat" not in str(consent(_doc([_hr("iban")])))
    # A `reveal` of a normal field is no right to a sensitive one.
    assert shows(closed, _doc([_hr("note")])) == [] and raw_readers(_doc([_hr("note")])) == []
    # The manifest leaves the level out, and the stored one says it.
    stored = {"pay": {"iban": "personal"}}
    assert shows(_doc([_hr()], None), _doc(None, None)) == []
    assert shows(_doc([_hr()], None), _doc(None, None), stored) == [every]
    # A field that a formula fills takes the level of its inputs.
    add = [{"name": "t", "kind": "formula", "target": "total", "rounding": "half_up", "scale": 0,
            "expr": {"fn": "add", "args": [{"ref": "a"}, {"ref": "a"}]}}]
    a_level = {"pay": {"a": "personal"}}
    assert shows(_doc([_hr()], None, add), _doc([_hr("total", "a")], None, add), a_level) == [
        "Shows the field `pay.a` to the role `hr`.", "Shows the field `pay.total` to the role `hr`."]
    # The door hides it until each input shows too.
    assert shows(_doc([_hr()], None, add), _doc([_hr("total")], None, add), a_level) == []
    for odd in (None, 3, {"objects": 3}, {"objects": [3, {"name": "pay", "fields": 3, "access": 3, "rules": 3}]},
                {"objects": [{"name": "pay", "access": [3, {"role": "hr"}], "fields": [{"key": 3}]}]}):
        assert raw_readers(odd) == [] and type(with_levels(odd, stored)) is type(odd)


@pytest.mark.parametrize("case", READERS, ids=[str(i) for i in range(len(READERS))])
def test_the_readers_of_the_shared_table(case: dict[str, Any]) -> None:
    """The twin of ``readersOf``. ``test_studio_readers_r8.py`` proves that ``readers`` equals the door."""
    assert [list(x) for x in raw_readers(case)] == case["readers"]
    old = {"objects": case["before"]} if "before" in case else None
    assert sorted(list(x) for x in raw_more_roles(old, case)) == case["more"]
    assert raw_more_roles(case, case) == set()
    # Mutations: ``SURFACE_APP`` in ``chat_opened``, or no ``both`` -> red.
    assert [list(x) for x in raw_chat_opened(old, case)] == case["chat"]
    assert raw_chat_opened(case, case) == [] and raw_chat_opened(None, case) == []


def test_the_shared_table_holds_a_right_of_the_chat_alone() -> None:
    found = [row for case in READERS for row in case["chat"]]
    assert sum(r[1] == "+" for r in found) >= 2 and sum(r[1] != "+" for r in found) >= 4


def _pair(*extra: Any, a: str = "hr", b: str = "boss", total_to: str = "hr") -> dict[str, Any]:
    """``total`` adds ``a`` and ``b``. One role reads each input, and only two roles together read ``total``."""
    rule = {"name": "t", "kind": "formula", "target": "total", "rounding": "half_up",
            "expr": {"fn": "add", "args": [{"ref": "a"}, {"ref": "b"}]}}
    shown = {r: [k for k, to in (("a", a), ("b", b), ("total", total_to)) if to == r] for r in ("hr", "boss")}
    fields = [{"key": k, "label": k.title(), "type": "number", **({} if k == "total" else {"sensitivity": "personal"})}
              for k in ("a", "b", "total")]
    return {**HEAD, "roles": ["hr", "boss", "lead"], "objects": [{
        "name": "pay", "label": "Pay slip", "fields": fields, "rules": [rule],
        "access": [_hr(*keys, role=r) for r, keys in shown.items()] + list(extra)}]}


def test_a_card_says_that_two_roles_together_read_more() -> None:
    """SHARE-2c-2c. Mutations: drop the line from ``widens`` or from the outline, count one role, or show it
    for an equal app -> red."""
    from acb_skills import studio_publish_card as card
    from acb_skills.studio_tools import outline_text

    assert validate_manifest(_pair()) == []
    none, both = _pair(total_to="nobody"), _pair()
    assert MORE_ROLES == "A member with more than one role can read more."
    for old, new, says in ((None, both, True), (none, both, True), (both, both, False), (both, none, False),
                           (None, none, False), (None, _pair(b="hr"), False),  # hr alone reads it
                           # Another role gets the second input, so another pair of roles reads the field.
                           (both, _pair(_hr("b", role="lead")), True)):
        assert (MORE_ROLES in widens(old, new)) is says, (old, new)
        assert not any("pay.total" in x for x in widens(old, new) if x.startswith("Shows")) or not says
    one = _pair()
    del one["objects"][0]["access"][1]
    assert raw_more_roles(None, one) == set()  # one role
    data = card.publish_card_data(none, both, {}, {}, version=2, replaces=1)
    [access] = [g for g in data["groups"] if g["id"] == "access"]
    assert "A member with more than one role can read more" in [r["text"] for r in access["rows"]]
    assert MORE_ROLES in outline_text(both).splitlines() and MORE_ROLES not in outline_text(none)


def _opened_then_closed() -> tuple[dict[str, Any], dict[str, Any]]:
    """An open list with a private number, and the same list with an ``access``."""
    return _doc(None), _doc([_hr("iban")])


def test_a_card_says_who_loses_the_records_when_an_open_object_closes() -> None:
    """SHARE-2c-2c. Mutations: drop the rows from ``groups_of``, say it for an app with no level, or for an
    object that was closed before -> red."""
    from acb_skills import studio_publish_card as card
    from acb_skills.studio_tools import plan_card_text

    opened, closed = _opened_then_closed()
    assert NO_ROLE_LOSES == "a person with no role for it no longer sees its records"
    assert closed_objects(opened, closed) == ["pay"]
    plain = (_doc(None, None), _doc([_hr()], None))
    for old, new in ((closed, opened), (closed, closed), (opened, opened), (None, closed), plain):
        assert closed_objects(old, new) == []
        assert NO_ROLE_LOSES not in json.dumps(card.groups_of(old, new, {}, {}, first=old is None))
    # The level comes from the store too.
    assert closed_objects(with_levels(plain[0], {"pay": {"iban": "personal"}}), plain[1]) == ["pay"]
    data = card.publish_card_data(plain[0], plain[1], {}, {}, version=2, replaces=1,
                                  levels={"pay": {"iban": "personal"}})
    [rows] = [g["rows"] for g in data["groups"] if g["id"] == "data"]
    assert rows[0]["text"] == f"Pay slip: {NO_ROLE_LOSES}" and rows[0]["reach"] is True
    assert f"«pay»: {NO_ROLE_LOSES}." in plan_card_text(closed, closes=["pay"]).splitlines()
    assert NO_ROLE_LOSES not in plan_card_text(closed)
    # A loss asks for no new consent.
    assert not any("no longer" in x for x in widens(opened, closed))


def _valid_manifests() -> list[dict[str, Any]]:
    """The apps of the gallery, the shared tables, and the apps of this file."""
    found = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(
        (ROOT / "packages/acb_common/acb_common/studio_templates").rglob("*.json"))]
    found = [m for m in found if isinstance(m, dict) and "objects" in m]
    found += [{**HEAD, "roles": ["hr", "boss"], "objects": c["objects"]} for c in READERS]
    found += [_pair(), _doc(None), _doc([_hr("iban")]), _opens("restricted", "iban"), _opens("personal")]
    return [m for m in found if validate_manifest(m) == []]


def test_an_equal_version_asks_for_nothing_whatever_level_is_stored() -> None:
    """SHARE-2c-2c (a). The stored levels, and the levels of the versions, on both sides. Mutations: give
    ``levels_over`` no levels of the version before, or no rules of it -> red."""
    found = _valid_manifests()
    assert len(found) > 25 and sum(bool(raw_more_roles(None, m)) for m in found) > 2
    for m in found:
        with_rules = copy.deepcopy(m)
        for o in m["objects"]:
            o["rules"] = [r for r in o.get("rules", []) if r["kind"] not in ("formula", "rollup", "lookup")]
        for version in (with_rules, m):
            stored = levels_over([with_rules, version])
            assert stored == raw_levels(with_rules)  # the level of a dropped rule stays
            assert widens(version, version, stored, stored) == []
            assert widens(version, version, levels_over([with_rules, version, version]), stored) == []


def test_the_levels_of_the_versions_go_one_on_top_of_the_other() -> None:
    def one(level: str | None, *keys: str) -> dict[str, Any]:
        return {"objects": [{"name": "pay", "fields": [
            {"key": k, "type": "text", **({"sensitivity": level} if level else {})} for k in keys]}]}
    assert levels_over([]) == {}
    assert levels_over([one("restricted", "iban"), one(None, "iban")]) == {"pay": {"iban": "restricted"}}
    assert levels_over([one("restricted", "iban"), one("personal", "iban")]) == {"pay": {"iban": "personal"}}
    # A version that drops a rule and raises an input: the target still holds the values of the rule.
    rule = {"name": "t", "kind": "formula", "target": "total", "expr": ADD, "rounding": "half_up"}
    raised, before = one("personal", "a"), one(None, "a", "b", "total")
    raised["objects"][0]["fields"] += one(None, "b", "total")["objects"][0]["fields"]
    before["objects"][0]["rules"] = [rule]
    assert levels_over([before, raised]) == {"pay": {"a": "personal", "b": "normal", "total": "personal"}}
    assert levels_over([raised]) == {"pay": {"a": "personal", "b": "normal", "total": "normal"}}
    # A field that leaves keeps its level, and a version of another shape changes nothing.
    assert levels_over([one("personal", "iban"), one(None, "note"), 3, None, one(None, "iban")]) == {
        "pay": {"iban": "personal", "note": "normal"}}


def test_a_computed_field_opens_when_the_hide_of_its_input_goes() -> None:
    """The door hides ``total`` until each input shows. Mutation: no ``with_formulas`` in ``readers`` -> red."""
    rule = [{"name": "t", "kind": "formula", "target": "total", "rounding": "half_up", "scale": 0,
             "expr": {"fn": "add", "args": [{"ref": "a"}, {"ref": "a"}]}}]
    level = {"pay": {"a": "personal"}}
    line = "Shows the field `pay.{}` to the role `hr`."
    both = [line.format("a"), line.format("total")]
    all_, no_a = _doc([_hr("a", "total")], None, rule), _doc([_hr("a", "total", hide=("a",))], None, rule)
    assert [x for x in widens(no_a, all_, level) if x.startswith("Shows")] == both
    assert [x for x in widens(_doc([_hr()], None, rule), no_a, level) if x.startswith("Shows")] == []


def test_the_consent_of_an_install_takes_the_stored_levels_of_now() -> None:
    """F2. The installed version has no level, and a later one declared it. The live manifest leaves it out.
    Mutation: read no ``now`` in ``widens`` -> red."""
    now = {"pay": {"iban": "personal"}}
    old, live = _doc([_hr()], None), _doc(None, None)
    assert widens(old, live, {}, now)[1:] == [
        "Adds the sensitive field `pay.iban`.", "Shows the field `pay.iban` to every member who reaches the app."]
    assert not any("iban" in x for x in widens(old, live, {}, {}))


def test_a_level_that_a_version_left_out_goes_down_on_the_card() -> None:
    """v1 ``restricted``, v2 nothing, v3 ``personal``. Mutation: give ``widens`` no levels -> red."""
    from acb_skills import studio_publish_card as card
    old, new = _doc([_hr()], None), _doc([_hr()])
    adds = "Adds the sensitive field `pay.iban`."
    assert adds in widens(old, new)
    lines = widens(old, new, {"pay": {"iban": "restricted"}})
    assert "Lowers the level of the field `pay.iban` from restricted to personal." in lines and adds not in lines
    data = card.publish_card_data(old, new, {}, {}, version=3, replaces=2, levels={"pay": {"iban": "restricted"}})
    rows = [r["text"] for g in data["groups"] for r in g["rows"]]
    assert "The field Bank account of Pay slip is less protected: it goes from restricted to personal" in rows
    every = card.publish_card_data(None, _doc(None), {}, {}, version=1, replaces=None)
    assert "Every member who reaches the app can read the sensitive field Bank account of Pay slip" in [
        r["text"] for g in every["groups"] for r in g["rows"]]


def test_the_plan_names_every_member_and_a_stored_level() -> None:
    from acb_skills.studio_tools import outline_text
    assert "Who reads a sensitive field (1): every member reads pay.iban" in outline_text(_doc(None))
    left_out = _doc([_hr("iban", "note")], None)
    assert "sensitive field" not in outline_text(left_out)
    assert "(1): hr reads pay.iban" in outline_text(left_out, levels={"pay": {"iban": "restricted"}})
    # Task 6886. The AI chat reads no restricted value, and no sensitive value of an open object.
    chat = "Whose AI chat reads it too"
    assert chat not in outline_text(left_out, levels={"pay": {"iban": "restricted"}}) + outline_text(_doc(None))
    assert f"{chat} (1): hr reads pay.iban" in outline_text(_doc([_hr("iban")]))


async def test_the_chat_cards_take_the_stored_levels_of_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutations: read no ``levels`` in ``_live_app``, or send none from ``_publish_card`` -> red."""
    from acb_skills import studio_tools as st
    asked: list[str] = []
    levels = {"pay": {"iban": "restricted"}}

    async def read(path: str) -> Any:
        asked.append(path)
        return st._Reply(200, {"version": {"manifest": _doc([_hr()], None)}, "files": {}, "levels": levels,
                               "objects": [{"name": "pay", "fields": [{"key": "iban", "sensitivity": "restricted"},
                                                                      {"key": "note"}]}]})

    class Seen(Exception):
        pass

    def card(*_a: Any, **kw: Any) -> Any:
        raise Seen(kw["levels"])
    monkeypatch.setattr(st, "_pkg_get", read)
    monkeypatch.setattr(st.studio_publish_card, "publish_card_data", card)
    live = await st._live_app("p", 2)
    now = SimpleNamespace(manifest=_doc([_hr()]), files={}, live=2, hash="h", files_hash=None)
    with pytest.raises(Seen) as seen:
        await st._publish_card("p", now, live, None, "")
    assert seen.value.args == (levels,)


async def test_the_plan_reads_the_levels_of_the_app_each_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """F1. The plan leaves the level out and drops the ``access``, so it names neither. Mutations: ask only for
    a plan that names a level, look for no app by its manifest id, or take no levels after a fault -> red."""
    from acb_skills import studio_tools as st
    pid, rows, fault = "00000000-0000-4000-8000-000000000001", [], 0
    asked: list[str] = []

    async def read(path: str) -> Any:
        asked.append(path)
        if fault:
            return st._Reply(fault, {})
        return st._Reply(200, {"packages": rows} if path == st.PACKAGES_PATH else {
            "objects": [{"name": "pay", "fields": [{"key": "iban", "sensitivity": "personal"}]}]})
    monkeypatch.setattr(st, "_pkg_get", read)
    doc = _doc(None, None)
    levels, closes = await st._plan_app(pid, doc)
    assert closes == []
    assert "(1): every member reads pay.iban" in st.outline_text(doc, levels=levels)
    assert asked == [f"{st.PACKAGES_PATH}/{pid}"]
    monkeypatch.setattr(st, "_bound_package", lambda: ("", "", None))
    assert await st._plan_app(None, doc) == ({}, [])  # a new app
    rows += [3, {"id": "x", "manifest_id": "other"}, {"id": pid, "manifest_id": doc["id"]}]
    assert (await st._plan_app(None, doc))[0] == levels == {"pay": {"iban": "personal"}}
    for fault in (404, 503):
        for at in (pid, None):
            if fault == 404:
                assert await st._plan_app(at, doc) == ({}, [])
                continue
            with pytest.raises(st._Refused):
                await st._plan_app(at, doc)


async def test_the_plan_card_reads_the_app_of_the_chat_and_never_guesses(monkeypatch: pytest.MonkeyPatch) -> None:
    """SHARE-2c-2c (d). A manifest id is not unique. Mutations: read the first app of the list, or ask the list
    before the app of the chat -> red."""
    from acb_skills import studio_tools as st
    doc = _doc(None, None)
    first, mine, other = (f"00000000-0000-4000-8000-00000000000{n}" for n in (1, 2, 3))
    apps = {first: (doc["id"], "note"), mine: (doc["id"], "iban"), other: ("other", "a")}
    bound, fault = mine, 200

    async def read(path: str) -> Any:
        if path == st.PACKAGES_PATH:
            return st._Reply(200, {"packages": [{"id": p, "manifest_id": m} for p, (m, _k) in apps.items()]})
        mid, key = apps[path.rpartition("/")[2]]
        return st._Reply(fault, {"package": {"manifest": {"id": mid}}, "objects": [
            {"name": "pay", "fields": [{"key": key, "sensitivity": "personal"}]}]})
    monkeypatch.setattr(st, "_pkg_get", read)
    monkeypatch.setattr(st, "_bound_package", lambda: (bound, "", None))
    assert (await st._plan_app(None, doc))[0] == {"pay": {"iban": "personal"}}
    assert (await st._plan_app(first, doc))[0] == {"pay": {"note": "personal"}}  # the caller names the app
    for at in ("", other):  # no app of the chat, or the chat of another app
        bound = at
        with pytest.raises(st._Refused, match="more than one app"):
            await st._plan_app(None, doc)
        assert await st._app_of_plan(None, doc) == (None, False, None)
    del apps[first]
    assert (await st._plan_app(None, doc))[0] == {"pay": {"iban": "personal"}}
    bound, fault = mine, 503
    with pytest.raises(st._Refused, match="could not read"):
        await st._plan_app(None, doc)
    assert "ask the member" in st._PLAN_TWO_APPS.lower() and "package_id" in st._PLAN_TWO_APPS


async def test_the_plan_card_names_the_live_object_that_it_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The DRAFT can be closed already, so the plan reads the live version. Mutations: compare with the draft,
    read no live version, or go on after a failed read -> red."""
    from acb_skills import studio_tools as st
    opened, closed = _opened_then_closed()
    live, answer, asked = 3, 200, []

    async def read(path: str) -> Any:
        asked.append(path)
        if "/versions/" in path:
            return st._Reply(answer, {"version": {"manifest": opened}})
        return st._Reply(200, {"package": {"manifest": closed, "live_version": live}, "objects": [
            {"name": "pay", "fields": [{"key": "iban", "sensitivity": "personal"}]}]})
    monkeypatch.setattr(st, "_pkg_get", read)
    assert (await st._plan_app("p", closed))[1] == ["pay"]
    assert asked[-1].endswith("/p/versions/3")
    asked.clear()
    assert (await st._plan_app("p", opened))[1] == [] and len(asked) == 1  # the plan closes nothing
    answer = 503
    with pytest.raises(st._Refused):
        await st._plan_app("p", closed)
    live = None  # no version is live, so nobody loses a record
    assert (await st._plan_app("p", closed))[1] == []


def test_the_publish_answer_names_what_it_opened_only_when_it_did() -> None:
    from acb_skills.studio_tools import _opened
    from gateway.routes.studio import packages
    from gateway.studio.objects_store import SyncResult

    one = SyncResult(revealed=(("pay", "hr", "iban"),), lowered=(("pay", "iban", "restricted", "personal"),))
    none = packages._sync_out(SyncResult())
    assert not {"revealed", "lowered"} & none.keys() and _opened(none) == _opened(None) == {}
    assert "revealed" not in packages._sync_audit(1, SyncResult())
    out = packages._sync_out(one)
    assert out["revealed"] == [["pay", "hr", "iban"]] and out["lowered"] == [["pay", "iban", "restricted", "personal"]]
    assert packages._sync_audit(1, one)["revealed"] == ["pay.hr.iban"]
    said = " ".join(_opened(out)["opened"])
    every = _opened({"revealed": [["pay", "*", "iban"]]})["opened"]
    assert every[0].startswith("Every member who reaches the app reads")
    assert "hr" in said and "went from" in said and _opened({"revealed": [3, ["a"]], "lowered": 3}) == {}
    # Task 6886. The AI chat too.
    assert "chat_readers" not in none and "chat_readers" not in packages._sync_audit(1, one)
    chat = SyncResult(chat_readers=(("pay", "hr", "iban"), ("pay", "+", "total")))
    out = packages._sync_out(chat)
    assert out["chat_readers"] == [["pay", "hr", "iban"], ["pay", "+", "total"]] and "revealed" not in out
    assert packages._sync_audit(1, chat)["chat_readers"] == ["pay.hr.iban", "pay.+.total"]
    # Task 6900. What other apps can read and copy now is in the row too.
    row = packages._sync_audit(1, one, {"exported": [["pay", "name"]], "copied": [["pay", "name"]]})
    assert row["exported"] == row["copied"] == ["pay.name"] and "exported" not in packages._sync_audit(1, one, {})
    assert _opened(out)["opened"] == [
        "Role «hr» reads «pay».«iban» in the AI chat now.",
        "A member with more than one role reads «pay».«total» in the AI chat now."]
    # Task 6907. Mira's answer says it as the page does. Mutation: ``_opened`` reads no ``exported`` -> red.
    gives = {"exported": [["pay", "name"], ["pay", "site"], ["odd"]], "copied": [["pay", "name"]]}
    assert _opened(gives)["opened"] == [
        "Other apps can read «name», «site» in «pay», with the access of the person who uses them.",
        "Other apps can keep a copy of «name» in «pay». The owner of such an app can read the copy, and that app can "
        "give it to other apps."]
    # BRAIN-10g. Mutation: ``_opened`` reads no ``sent``, or ``GIVEN_KEYS`` leaves it out -> red.
    assert _opened({"sent": [["pay", "name"], ["pay", "site"], ["odd"]]})["opened"] == [
        "The text of «name», «site» in each record of «pay» goes to an outside AI service, so that search finds "
        "it by meaning."]
    assert packages._sync_audit(1, one, {"sent": [["pay", "name"]]})["sent"] == ["pay.name"]


def _case_of(*grants: dict[str, Any]) -> dict[str, Any]:
    """One table with `pay`, `iban` and their `sum`. No grant: an open table."""
    return {"objects": [{"name": "case", "fields": [
        {"key": "name", "type": "text"}, *({"key": k, "type": "number", "sensitivity": "personal"}
                                           for k in ("pay", "iban", "sum"))],
        "rules": [{"name": "sum", "kind": "formula", "target": "sum", "rounding": "half_up",
                   "expr": {"fn": "add", "args": [{"ref": "pay"}, {"ref": "iban"}]}}],
        **({"access": [{"read": "all", **g} for g in grants]} if grants else {})}]}


HR, SALES = {"role": "hr", "reveal": ["pay"]}, {"role": "sales"}
PAY, IBAN = {"role": "a", "reveal": ["pay", "sum"]}, {"role": "b", "reveal": ["iban", "sum"]}


@pytest.mark.parametrize(("live", "installed", "back", "key", "rows"), [
    # The live version and the installed one both let `hr` read `pay`. The door still gives the older
    # install nothing, because its grants are not the live ones.
    ((HR, SALES), (HR,), (HR,), "revealed", [["case", "hr", "pay"]]),
    ((HR,), (HR,), (HR,), "revealed", []),
    # Only a member with both roles reads `sum`, of `pay` and `iban`.
    ((PAY, IBAN, SALES), (PAY, IBAN), (PAY, IBAN), "more_roles", [["case", "sum"]]),
    ((PAY, IBAN), (PAY, IBAN), (PAY, IBAN), "more_roles", []),
    # The older install reads no record of its open table when the live one takes roles, so nothing closes.
    ((HR,), (), (HR,), "closed_objects", []),
    ((), (), (HR,), "closed_objects", ["case"]),
])
def test_a_restore_compares_with_what_an_older_install_reads(live, installed, back, key, rows) -> None:
    """Task 6901. The install reads by the rule of the door (``scope_for``), and not by its own manifest.
    Mutation: ``_opens`` takes the installed manifest itself -> red."""
    from gateway.routes.studio.backups import _opens
    from gateway.studio.packages_store import CopyTerms

    out = _opens(_case_of(*live), [], _case_of(*back), [], [_case_of(*installed)], CopyTerms(None, (), frozenset()))
    assert ({**out["sync"], **out})[key] == rows


def test_a_restore_reads_the_fields_and_the_exports_of_an_older_install() -> None:
    """Tasks 6901 and 6927. An install that does not declare `pay` shows it to nobody. An export of a table that
    the door refuses to the install gives other apps nothing. Mutations: ``as_installed`` keeps each field, or
    ``newly_open`` reads the installed manifest itself, or the exports of the live version -> red."""
    from gateway.routes.studio.backups import _opens
    from gateway.studio.packages_store import CopyTerms

    def opens(live: Any, installed: Any) -> Any:
        back = {**_case_of(HR), "exports": gives}
        return _opens(live, [], back, [], [installed], CopyTerms(None, (gives,), frozenset()))["sync"]

    gives = [{"object": "case", "fields": ["name"], "copy": True}]
    live, wide = ({**_case_of(*g), "exports": gives} for g in ((HR,), (HR, SALES)))
    short = {**live, "objects": [{**live["objects"][0], "rules": [], "fields": live["objects"][0]["fields"][:1]}]}
    assert opens(live, short)["revealed"] == [["case", "hr", "pay"]]
    assert not {"exported", "copied"} & opens(live, live).keys()
    for held in (wide, {**live, "exports": []}):
        found = opens(live, held)
        assert found["exported"] == found["copied"] == [["case", "name"]]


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


def test_the_package_read_says_which_field_the_store_fills() -> None:
    """BRAIN-5d-2: the editor of a workflow offers no value for such a field. Each other
    field keeps the answer of before.

    Mutation: drop ``fill`` from ``_object_out``."""
    from datetime import UTC, datetime

    from acb_common.studio_fields import FieldSpec
    from gateway.routes.studio.packages import _object_out

    now = datetime(2026, 1, 1, tzinfo=UTC)
    obj = store.StudioObject("o", "p", "note", None, "a@b.test", now, now,
                             (FieldSpec(key="at", type="datetime", fill="created"),
                              FieldSpec(key="due", type="datetime")))
    at, due = _object_out(obj)["fields"]
    assert at["fill"] == "created"
    assert list(at) == [*due, "fill"]


def _full_rounds(objects: Any) -> Any:
    """The levels by full rounds: each rule runs again until a round changes nothing. The slow
    form of ``_taint``, and the oracle of the test below."""
    levels: dict[str, dict[str, str]] = {}
    for o in objects:
        own = levels.setdefault(o.name, {})
        for f in o.fields:
            own[f.key] = max(own.get(f.key, "normal"),
                             f.sensitivity or o.stored.get(f.key, "normal"), key=ss.rank)
    filled = [(o.name, r, False) for o in objects for r in o.rules]
    filled += [(o.name, r, True) for o in objects for r in o.was if r not in o.rules]
    filled = [x for x in filled if x[1].kind in (ss.FORMULA, ss.ROLLUP, ss.LOOKUP)]
    dropped: dict[tuple[str, str], str] = {}
    grown = True
    while grown:
        grown = False
        for name, rule, gone in filled:
            own, source = levels[name], levels.get(str(rule.source), {})
            target = str(rule.target)
            if target not in own:
                continue
            reads = [(own.get(k, "normal"), f"{name}.{k}") for k in sorted(ss.rule_reads(rule))]
            reads += [(source.get(k, "normal"), f"{rule.source}.{k}") for k in ss.source_reads(rule)]
            most, where = max(reads, key=lambda r: ss.rank(r[0]), default=("normal", ""))
            if ss.rank(most) > ss.rank(own[target]):
                own[target], grown = most, True
                dropped.pop((name, target), None)
                if gone:
                    dropped[name, target] = where
    return levels, dropped


def _random_package(rnd: random.Random) -> list[LevelObject]:
    names = [f"o{i}" for i in range(rnd.randint(1, 5))]
    keys = [f"f{i}" for i in range(6)]
    levels = [None, None, None, "personal", "restricted"]

    def rules() -> Any:
        out: list[dict[str, Any]] = []
        for n in range(rnd.randint(0, 6)):
            a, b, target = rnd.sample(keys, k=3)
            if rnd.random() < 0.6:
                out.append({"name": f"r{n}", "kind": "formula", "target": target, "rounding": "half_up",
                            "expr": {"fn": "add", "args": [{"ref": a}, {"ref": b}]}})
            else:
                out.append({"name": f"r{n}", "kind": "rollup", "target": target, "via": "up",
                            "source": rnd.choice([*names, "gone"]), "agg": "sum", "field": a})
        return parse_rules(out)

    return [LevelObject(o, [_field(k, rnd.choice(levels)) for k in keys],
                        rules(), stored={rnd.choice(keys): rnd.choice(ss.SENSITIVITIES)}, was=rules())
            for o in names]


def test_the_levels_equal_the_ones_of_full_rounds() -> None:
    """Task 7349. ``_taint`` visits only the rules that a change reaches. Its answer, with the name of a
    dropped source, is the one of full rounds. Mutation: queue only ``j > i`` -> red."""
    rnd, raised = random.Random(7349), 0
    for _ in range(400):
        objects = _random_package(rnd)
        assert ss._taint(objects) == _full_rounds(objects)
        raised += len(ss._taint(objects)[1])
    assert raised > 50  # the cases reach a dropped rule


def test_a_long_chain_of_rules_costs_a_visit_for_each_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 7349. A chain in the worst order took a full round for each step: 143 s at 480 KB. The count
    is of the comparisons, so a slow machine does not change it. Mutation: full rounds -> red."""
    n = 400
    last = f"f{n}"
    fields = [_field(f"f{i}") for i in range(n)] + [_field(last, "restricted")]
    chain = [parse_rules([{"name": f"r{i}", "kind": "formula", "target": f"f{i}", "rounding": "half_up",
                           "expr": {"fn": "add", "args": [{"ref": f"f{i + 1}"}] * 2}}])[0] for i in range(n)]
    calls, real = [0], ss.rank

    def counted(level: str) -> int:
        calls[0] += 1
        return real(level)

    monkeypatch.setattr(ss, "rank", counted)
    levels, _ = ss._taint([LevelObject("o", fields, chain)])
    assert set(levels["o"].values()) == {"restricted"}
    assert calls[0] < 40 * n
