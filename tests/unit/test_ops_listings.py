"""The ``operations`` listing of the template registry, Foundation part (WS-OPS OPM-1).

Spec: ``project-docs/specs/operations_apps.md`` §5.1 to §5.5, §5.9, §11 and the
§13 row OPM-1 (task 2825). Code: ``acb_common/studio_templates/operations.json``,
``studio_templates.OPS_TEMPLATE_IDS``, the reader
``gateway.routes.studio.flags.ops_apps_allowed`` and the two template routes of
``gateway/routes/studio/packages.py``. The R8 half is ``test_ops_listings_r8.py``.

What this suite holds (R7):

a. ``validate_manifest`` passes with a catalog that holds ``logic:ops_post_stock``,
   and refuses the listing with a catalog that does not.
b. :func:`listing_problems` is the listing test of §5.6 rule 7. The three objects
   that the posting module writes have the writer ``ops_post_stock`` and no
   ``access``. ``stock_ledger`` is append-only. No action creates, changes or
   deletes a record of them. A copy with ``access`` on one of them fails here.
c. The hot fields equal §5.9: 11 in the package, at most 8 for one object.
d. The rules: ``group_sum_min`` on the ledger, ``unique`` on each key, and the
   hierarchy on ``location``.
e. The party fields of §5.2 sit on ``crm.company``.
f. The views: the stock table, the detail of a stock item with its ledger in the
   Related tab, and a form for each object that a person edits. OPM-1e-2 (task
   4729) adds the movement form, which submits to ``post_stock`` with the
   inputs of ``PostInput``, and the ledger table with the Reverse row action.
   The §11 job ``receive-goods`` opens the movement form.
g. With ``OPS_APPS_ORGS`` off, the list leaves out ``operations``, and the install
   answers 422 before any read of the database.

The mutations, each run alone on 2026-12-01. M1: in ``list_app_templates`` drop
the flag filter. ``test_the_flag_off_list_leaves_out_operations`` goes red. M2:
in ``create_from_template`` drop the flag check. The 422 test goes red (the route
reads the catalog). M3: drop the ``access`` line of :func:`listing_problems`.
``test_a_copy_with_access_fails_the_listing_test`` goes red.
"""

from __future__ import annotations

import asyncio
import copy
import json
from types import SimpleNamespace
from typing import Any, get_args

import pytest
from acb_common import get_settings
from acb_common import studio_templates as reg
from acb_common.app_manifests.crm_objects import UQC_CODES
from acb_common.studio_fields import MAX_HOT_PER_OBJECT, MAX_HOT_PER_ORG
from acb_common.studio_manifest import parse_uses, validate_manifest

TID = "operations"
WRITER = "ops_post_stock"
LOGIC = f"logic:{WRITER}"
#: The catalog of an org on ``STUDIO_LOGIC_ORGS`` and ``OPS_APPS_ORGS`` (OPM-1c).
CATALOG = {LOGIC: "B"}
#: The objects that only the posting module writes (§5.4, §5.6 rule 7).
WRITTEN = ("stock_ledger", "stock_balance", "item_valuation")
#: The objects that a person edits, each with its form.
EDITED = ("item_stock", "location", "unit_conversion", "batch")
#: The hot fields of the package, from the table of §5.9.
HOT = {
    "stock_ledger": {"item_key", "location_key", "qty", "posting_id"},
    "stock_balance": {"balance_key", "item_key", "location_key"},
    "item_stock": {"product"},
    "item_valuation": {"item_key"},
    "location": {"parent"},
    "serial": {"item_serial"},
}
_READ_OPS = frozenset({"list", "get", "aggregate", "tree", "history"})


def _doc() -> dict[str, Any]:
    doc = reg.get_template(TID)
    assert doc is not None
    return doc


def _objects(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {o["name"]: o for o in doc["objects"]}


def _fields(doc: dict[str, Any], name: str) -> dict[str, dict[str, Any]]:
    return {f["key"]: f for f in _objects(doc)[name]["fields"]}


def listing_problems(doc: dict[str, Any]) -> list[str]:
    """The listing test of §5.6 rule 7 and §3.3 rule 3. An empty list passes.

    ``validate_manifest`` lets an object with a ``writer`` hold ``access``, so a
    row rule could hide a ledger row from the module that reads through the
    caller's view. This test refuses it for the three objects of the module."""
    out: list[str] = []
    objects = _objects(doc)
    for name in WRITTEN:
        o = objects.get(name)
        if o is None:
            out.append(f"{name}: missing")
            continue
        if o.get("writer") != WRITER:
            out.append(f"{name}: the writer is not {WRITER}")
        if o.get("access") is not None:
            out.append(f"{name}: holds access")
    if not objects.get("stock_ledger", {}).get("append_only"):
        out.append("stock_ledger: not append_only")
    for a in doc["actions"]:
        ref = parse_uses(a["uses"])
        if ref is not None and ref.source == "object" and ref.object in WRITTEN \
                and ref.op not in _READ_OPS:
            out.append(f"{a['id']}: writes {ref.object}")
    if [a["uses"] for a in doc["actions"] if a["id"] == "post_stock"] != [LOGIC]:
        out.append(f"post_stock: is not {LOGIC}")
    return out


# --- a. The manifest check ----------------------------------------------------


def test_validate_manifest_passes_with_the_logic_catalog() -> None:
    assert validate_manifest(_doc(), catalog=CATALOG) == []


def test_a_catalog_with_no_logic_row_refuses_the_listing() -> None:
    """The publish checks WITH the catalog. OPM-1c: the catalog has the logic row
    only for an org on ``STUDIO_LOGIC_ORGS`` and ``OPS_APPS_ORGS``. So a copy of
    the listing under another id does not publish for an org off the flag."""
    errors = validate_manifest(_doc(), catalog={})
    assert [(e.path, LOGIC in e.message) for e in errors] == [("$.actions[0].uses", True)]


def test_the_listing_is_registered_and_gated() -> None:
    assert TID in reg.TEMPLATE_IDS
    assert frozenset({TID}) == reg.OPS_TEMPLATE_IDS
    assert set(reg.TEMPLATE_IDS) >= reg.OPS_TEMPLATE_IDS


# --- b. The listing test --------------------------------------------------------


def test_the_listing_passes_the_listing_test() -> None:
    assert listing_problems(_doc()) == []


@pytest.mark.parametrize("name", WRITTEN)
def test_a_copy_with_access_fails_the_listing_test(name: str) -> None:
    doc = copy.deepcopy(_doc())
    doc["roles"] = ["clerk"]
    _objects(doc)[name]["access"] = [{"role": "clerk", "read": "all"}]
    assert listing_problems(doc) == [f"{name}: holds access"]


@pytest.mark.parametrize("name", WRITTEN)
def test_a_copy_with_no_writer_or_a_create_action_fails(name: str) -> None:
    doc = copy.deepcopy(_doc())
    del _objects(doc)[name]["writer"]
    assert listing_problems(doc) == [f"{name}: the writer is not {WRITER}"]
    doc = copy.deepcopy(_doc())
    doc["actions"].append({"id": f"{name}_create", "uses": f"object:{name}.create"})
    assert listing_problems(doc) == [f"{name}_create: writes {name}"]


def test_the_eight_objects_of_the_foundation() -> None:
    assert set(_objects(_doc())) == {
        "item_stock", "location", "stock_ledger", "stock_balance", "item_valuation",
        "unit_conversion", "batch", "serial"}


# --- c. The hot budget of §5.9 --------------------------------------------------


def test_the_hot_fields_equal_the_budget_of_section_5_9() -> None:
    doc = _doc()
    hot = {o["name"]: {f["key"] for f in o["fields"] if f.get("hot")} for o in doc["objects"]}
    assert {k: v for k, v in hot.items() if v} == HOT
    assert sum(len(v) for v in hot.values()) == 11
    assert all(len(v) <= MAX_HOT_PER_OBJECT for v in hot.values())
    assert sum(len(v) for v in hot.values()) <= MAX_HOT_PER_ORG


# --- d. The rules -----------------------------------------------------------------


def _rules(doc: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return _objects(doc)[name].get("rules", [])


def test_the_ledger_refuses_negative_stock_by_item_and_location() -> None:
    [rule] = _rules(_doc(), "stock_ledger")
    assert (rule["kind"], rule["field"], rule["group_by"], rule["min"]) == (
        "group_sum_min", "qty", ["item_key", "location_key"], 0)
    fields = _fields(_doc(), "stock_ledger")
    # group_sum_min sums a number, not money, and groups by hot text keys.
    assert fields["qty"]["type"] == "number"
    assert {fields[k]["type"] for k in rule["group_by"]} == {"text"}


@pytest.mark.parametrize(("name", "key", "kind"), [
    ("item_stock", "product", "relation"), ("stock_balance", "balance_key", "text"),
    ("item_valuation", "item_key", "text"), ("serial", "item_serial", "text")])
def test_each_key_is_unique_and_hot(name: str, key: str, kind: str) -> None:
    assert {"kind": "unique", "fields": [key]}.items() <= next(
        r for r in _rules(_doc(), name) if r["kind"] == "unique").items()
    field = _fields(_doc(), name)[key]
    assert field["type"] == kind and field["hot"] is True


def test_the_location_is_a_tree_over_a_hot_parent() -> None:
    [rule] = _rules(_doc(), "location")
    assert (rule["kind"], rule["field"]) == ("hierarchy", "parent")
    parent = _fields(_doc(), "location")["parent"]
    assert (parent["type"], parent["to"], parent["hot"]) == ("relation", "location", True)


def test_the_item_reads_the_crm_product_through_one_hot_unique_relation() -> None:
    """Repair round 1: the store keys `unique` on a hot relation (KEY_TYPES), so one
    product has one stock item. No typed `product_key` can drift from the pick, and
    the location has no typed key either. `name` is the title (the first text field)."""
    fields = _fields(_doc(), "item_stock")
    product = fields["product"]
    assert (product["type"], product["to"], product["hot"], product["required"]) == (
        "relation", "crm.product", True, True)
    assert "product_key" not in fields and "location_key" not in _fields(_doc(), "location")
    assert next(iter(fields)) == "name" and fields["name"]["type"] == "text"
    assert not any(k in json.dumps(v) for v in _doc()["views"] if v["block"] == "form"
                   for k in ("product_key", "location_key"))
    # The listing declares no product object of its own (one owner: the crm package).
    assert "product" not in _objects(_doc())


def test_each_unit_list_is_the_one_uqc_list_of_the_crm() -> None:
    doc = _doc()
    units = [(o["name"], f["key"]) for o in doc["objects"] for f in o["fields"]
             if f["key"] in {"base_unit", "uqc", "unit"}]
    assert units == [("item_stock", "base_unit"), ("item_stock", "uqc"),
                     ("unit_conversion", "unit")]
    for name, key in units:
        assert _fields(doc, name)[key]["options"] == list(UQC_CODES)


def test_money_fields_are_money_and_quantities_are_numbers() -> None:
    ledger = _fields(_doc(), "stock_ledger")
    assert {ledger[k]["type"] for k in ("value", "rate")} == {"money"}
    assert _fields(_doc(), "stock_balance")["qty"]["type"] == "number"


# --- e. The party fields of §5.2 ------------------------------------------------


def test_the_party_fields_sit_on_the_crm_company() -> None:
    entries = _doc()["contributes"]["fields"]
    assert [(e["record"], e["key"], e["type"]) for e in entries] == [
        ("crm.company", "gstin", "text"),
        ("crm.company", "state_code", "text"),
        ("crm.company", "party_roles", "multiSelect"),
        ("crm.company", "payment_terms_days", "number")]
    roles = next(e for e in entries if e["key"] == "party_roles")
    assert roles["options"] == ["customer", "vendor", "job_worker"]


# --- f. The views ---------------------------------------------------------------


def _views(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {v["id"]: v for v in doc["views"]}


def test_the_stock_table_reads_the_balance_with_a_location_chip() -> None:
    """The list bar of a page gives a chip for each hot key field
    (``filterBarModel.ts``), so the hot ``location_key`` is the location filter."""
    stock = _views(_doc())["stock"]
    assert (stock["block"], stock["source"]["object"]) == ("table", "stock_balance")
    assert "location_key" in stock["columns"]
    assert _fields(_doc(), "stock_balance")["location_key"]["hot"] is True


def test_the_item_detail_shows_its_ledger_in_the_related_tab() -> None:
    doc = _doc()
    page = _views(doc)["item_page"]
    assert (page["block"], page["object"]) == ("detail", "item_stock")
    assert "related" in _objects(doc)["item_stock"]["record"]["tabs"]
    ledger = _fields(doc, "stock_ledger")["item"]
    assert (ledger["type"], ledger["to"]) == ("relation", "item_stock")
    assert "stock_ledger_list" in {a["id"] for a in doc["actions"]}


def test_a_form_for_each_object_that_a_person_edits_and_no_other() -> None:
    doc = _doc()
    uses = {a["id"]: a["uses"] for a in doc["actions"]}
    forms = {v["object"]: uses[v["submit"]] for v in doc["views"]
             if v["block"] == "form" and "object" in v}
    assert forms == {o: f"object:{o}.create" for o in EDITED}
    # OPM-1e-2: only the movement form and the ledger table name post_stock.
    assert {v["id"] for v in doc["views"] if "post_stock" in json.dumps(v)} == {
        "movement", "ledger"}


# --- OPM-1e-2 (task 4729): the movement form, the Reverse button and the job ----


def _post_input() -> Any:
    pytest.importorskip("pydantic")
    from gateway.studio.logic import ops_post_stock

    return ops_post_stock


def _inputs(group: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {f["key"]: f for f in group}


def test_the_movement_form_submits_to_the_posting_module() -> None:
    """§5.7: one form for the four kinds, submitted to ``post_stock``. It reads no
    object, so the client sends its own body with the client key."""
    doc = _doc()
    form = _views(doc)["movement"]
    uses = {a["id"]: a["uses"] for a in doc["actions"]}
    assert (form["block"], uses[form["submit"]]) == ("form", LOGIC)
    assert not {"object", "source", "fields"} & set(form)
    kind = _inputs(form["inputs"])["kind"]
    assert (kind["type"], kind["required"]) == ("select", True)
    assert kind["options"] == ["receipt", "issue", "transfer", "adjustment"]
    assert form["lines"].get("key", "lines") == "lines"
    assert 1 <= form["lines"]["max"] <= 50


def test_the_form_keys_are_the_keys_of_post_input() -> None:
    """Each input names a key of ``PostInput`` and each line input a key of
    ``PostLine``, so the module never refuses a key that the form sends. Each
    kind of the select is a kind that the module takes. No input takes ``key``:
    the client sends it (§5.6 item 9)."""
    mod = _post_input()
    form = _views(_doc())["movement"]
    top, line = _inputs(form["inputs"]), _inputs(form["lines"]["fields"])
    assert set(top) <= set(mod.PostInput.model_fields) - {"key", "lines", "reverses"}
    assert set(line) == set(mod.PostLine.model_fields) - {"serial"}
    kinds = get_args(mod.PostInput.model_fields["kind"].annotation)
    assert set(top["kind"]["options"]) <= set(kinds)
    assert "key" not in top and "key" not in line


def test_each_line_input_shows_for_the_kinds_that_the_module_takes() -> None:
    """``to_location`` shows for a transfer only and ``direction`` for an
    adjustment only. ``rate`` shows for an inward kind and for an adjustment.
    A `when` names one select, so an adjustment out shows the rate too. The
    door refuses a rate on it with the one `bad_input` sentence."""
    line = _inputs(_views(_doc())["movement"]["lines"]["fields"])
    assert line["to_location"]["when"] == {"field": "kind", "values": ["transfer"]}
    assert line["direction"]["when"] == {"field": "kind", "values": ["adjustment"]}
    assert line["direction"]["options"] == ["in", "out"]
    assert line["rate"]["when"] == {"field": "kind", "values": ["receipt", "adjustment"]}
    assert (line["rate"]["type"], line.get("required", False)) == ("money", False)
    for key in ("item", "location", "to_location", "batch"):
        assert line[key]["type"] == "relation"
    assert {line[k]["to"] for k in ("item", "location", "to_location", "batch")} == {
        "item_stock", "location", "batch"}
    assert all(line[k].get("required") for k in ("item", "location", "qty"))


def test_the_ledger_table_has_the_reverse_row_action() -> None:
    """§5.7: the Reverse button sends ``reverses`` from the row and the constant
    kind ``reversal``, and it asks first, because the posting module writes."""
    view = _views(_doc())["ledger"]
    assert (view["block"], view["source"]["object"]) == ("table", "stock_ledger")
    assert view["row_actions"] == [{
        "action": "post_stock", "label": "Reverse", "args": {"reverses": "row.posting_id"},
        "fixed": {"kind": "reversal"}, "confirm": True}]
    assert _fields(_doc(), "stock_ledger")["posting_id"]["hot"] is True


def test_the_reverse_body_is_a_reversal_that_post_input_takes() -> None:
    mod = _post_input()
    view = _views(_doc())["ledger"]
    ra = view["row_actions"][0]
    pid = "3f1c2b8e-0d6a-4a8e-9b0c-1f2e3d4c5b6a"
    body = {**ra["fixed"], **{a: pid for a in ra["args"]}}
    got = mod.PostInput.model_validate(body)
    assert (got.kind, str(got.reverses)) == ("reversal", pid)


def test_the_receive_goods_job_opens_the_movement_form() -> None:
    """§11: the job ``receive-goods`` ("Receive goods")."""
    jobs = _doc()["shell"]["jobs"]
    assert {"verb": "Receive goods", "view": "movement"} in jobs


# --- g. The flag ----------------------------------------------------------------


class _Request:
    def __init__(self, payload: Any) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/packages/from-template")

    async def stream(self) -> Any:
        yield self._raw


def _user(org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email="ana@opm1.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id=org)


@pytest.fixture
def routes(monkeypatch):
    pytest.importorskip("sqlalchemy")
    from gateway.routes.studio import packages

    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", "*")
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", "")
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
    return packages


def _listed(packages: Any, org: str) -> list[str]:
    got = asyncio.run(packages.list_app_templates(user=_user(org)))
    return [t["id"] for t in got["templates"]]


#: The reference apps of task 5554 need ``STUDIO_CODE_FIRST_ORGS``, which this fixture leaves off.
_NOT_CODE = [t for t in reg.TEMPLATE_IDS if t not in reg.CODE_TEMPLATE_IDS]


def test_the_flag_off_list_leaves_out_operations(routes) -> None:
    assert _listed(routes, "acme") == [t for t in _NOT_CODE if t != TID]


def test_the_flag_on_list_holds_operations_for_that_org_only(routes, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", "acme")
    assert _listed(routes, "acme") == _NOT_CODE
    assert TID not in _listed(routes, "globex")


def test_the_listing_needs_the_logic_flag_too(routes, monkeypatch) -> None:
    """OPM-1c repair round 1: the listing posts through a logic module, so the
    list, the install and the publish serve it only to an org on both flags."""
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", "acme")
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", "globex")
    assert TID not in _listed(routes, "acme")
    assert not routes._template_served(TID, "acme")
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", "acme")
    assert TID in _listed(routes, "acme") and routes._template_served(TID, "acme")
    assert routes._template_served("spares", "globex")


def test_the_flag_off_install_is_422_before_the_database(routes, monkeypatch) -> None:
    from fastapi import HTTPException

    async def no_catalog() -> dict[str, str]:
        raise AssertionError("the route read the catalog")

    monkeypatch.setattr(routes, "_catalog", no_catalog)
    with pytest.raises(HTTPException) as caught:
        asyncio.run(routes.create_from_template(request=_Request({"template": TID}),
                                                user=_user("acme")))
    assert caught.value.status_code == 422
    assert caught.value.detail["message"] == routes.UNKNOWN_TEMPLATE


@pytest.mark.parametrize("raw", [["operations"], {"id": "operations"}, None, 7])
def test_a_template_value_that_is_not_text_is_still_422(routes, raw) -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as caught:
        asyncio.run(routes.create_from_template(request=_Request({"template": raw}),
                                                user=_user("acme")))
    assert caught.value.status_code == 422


def test_the_reader_fails_closed() -> None:
    pytest.importorskip("sqlalchemy")
    from acb_common.settings import Settings
    from gateway.routes.studio.flags import ops_apps_allowed

    assert Settings.model_fields["ops_apps_orgs"].default == ""
    assert not ops_apps_allowed(None) and not ops_apps_allowed("")
