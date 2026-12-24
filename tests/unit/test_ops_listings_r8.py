"""The ``operations`` listing installs on a real database (WS-OPS OPM-1, R8).

Spec: ``project-docs/specs/operations_apps.md`` §5 and the §13 row OPM-1 (task
2825). Code: ``acb_common/studio_templates/operations.json``, the routes
``GET /studio/templates`` and ``POST /studio/packages/from-template`` in
``gateway/routes/studio/packages.py``, the store refusals of OPM-1a
(``gateway/studio/objects_store.py``) and the door ``routes/studio/invoke.py``.
The hermetic half is ``test_ops_listings.py``.

The real handlers run on a phase-4 promoted scratch database, as the app role
with no BYPASSRLS, so FORCE RLS binds. Run it on a PRIVATE ladder database, one
R8 suite at a time, because the ``promoted`` fixture drops ``<db>_h3rls``::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_ops_listings_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.

**Acceptance (the §13 row).**

a. With a test module named ``ops_post_stock`` in ``MODULES``, one call of
   ``create_from_template`` publishes the listing and keeps the private install.
   ``stock_ledger`` is append-only, and the three objects of the module carry
   its name as their writer.
b. OPM-1c: with the real ``MODULES``, the listing publishes for an org on
   ``OPS_APPS_ORGS``. A copy of it under another id, in an org off the flag,
   does not publish: the catalog of that org leaves the module out.
c. A write that takes the stock of an item at a location below zero is refused.
d. A create of a ledger, balance or valuation row from a form or the chat (the
   store path of the door, with no module) is refused. A form create of a stock
   item passes.
e. The party claims of the install sit on ``crm.company``.
f. With ``OPS_APPS_ORGS`` off, the list leaves out ``operations``, and the
   install answers 422 and writes nothing. An org off the list gets the same.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common import studio_templates as reg
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway.routes.crm import products as crm_products
from gateway.routes.studio import invoke, packages
from gateway.studio import logic, objects_store
from gateway.studio.objects_store import Write
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_action_door_r8 import DIRECT_KEY, _headers, _run
from tests.unit.test_studio_action_door_r8 import _Request as _DoorRequest
from tests.unit.test_studio_action_door_r8 import _user as _door_user
from tests.unit.test_studio_package_delete_r8 import _call

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@opm1.test"
ZED = f"zed.{TAG}@opm1.test"
TID = "operations"
WRITER = "ops_post_stock"
WRITTEN = ("stock_ledger", "stock_balance", "item_valuation")
#: The real module of OPM-1c. The fixture takes it out, and a test puts it back.
REAL = logic.MODULES[WRITER]
OBJECTS = {"item_stock", "location", "stock_ledger", "stock_balance", "item_valuation",
           "unit_conversion", "batch", "serial"}


class PostInput(BaseModel):
    """The input of the test module: one ledger entry."""

    model_config = ConfigDict(extra="forbid")
    item_key: str
    location_key: str
    qty: int
    kind: str = "receipt"


async def _post(inp: PostInput, reader: Any) -> list[logic.ProposedWrite]:
    return [logic.ProposedWrite(object="stock_ledger", op="create", data={
        "item_key": inp.item_key, "location_key": inp.location_key, "qty": inp.qty,
        "kind": inp.kind})]


def _module() -> logic.LogicModule:
    """A stand-in for the OPM-1c module, under the same name. It writes one ledger
    entry and nothing else."""
    return logic.LogicModule(
        name=WRITER, input_model=PostInput, reads=frozenset(),
        writes=frozenset({("stock_ledger", "create")}), run=_post, title="Post stock")


class _Request:
    def __init__(self, payload: Any) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/packages/from-template")

    async def stream(self) -> Any:
        yield self._raw


async def _route(route: str, org: str, email: str, payload: Any = None) -> tuple[int, Any]:
    kwargs: dict[str, Any] = {"user": _door_user(org, email)}
    if route == "create_from_template":
        kwargs["request"] = _Request(payload)
    token = bind_tenant(org)
    try:
        return 200, await getattr(packages, route)(**kwargs)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _door(org: str, pid: str, action: str, payload: Any) -> tuple[int, Any]:
    """The real door, with a signed direct call of Ana: the path of a form and of
    the chat."""
    path = f"/studio/apps/{pid}/actions/{action}"
    request = _DoorRequest(payload, headers=_headers(pid, action, ANA), path=path)
    token = bind_tenant(org)
    try:
        return 200, await invoke.invoke_action(pid, action, request=request,
                                               user=_door_user(org, ANA))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A has Studio, the package host, the logic flag and the ops flag. Ana is
    a member of org A, and Zed a member of org B. The module is NOT registered
    here. A test that needs it registers it."""
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", "*")
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", p.org_a)
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.delitem(logic.MODULES, WRITER, raising=False)
    invoke._IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        for email, org in ((ANA, p.org_a), (ZED, p.org_b)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org)"), {"e": email, "org": org})
    yield SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    invoke._IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE owner_email = ANY(:o)"), {"o": [ANA, ZED]}).all()]
        for sql in ("DELETE FROM package_install WHERE app_id = ANY(CAST(:ids AS uuid[]))",
                    "DELETE FROM app_audit WHERE app_id = ANY(CAST(:ids AS uuid[]))",
                    "DELETE FROM studio_objects WHERE package_id = ANY(CAST(:ids AS uuid[]))",
                    "DELETE FROM app_versions WHERE app_id = ANY(CAST(:ids AS uuid[]))",
                    "DELETE FROM apps WHERE id = ANY(CAST(:ids AS uuid[]))"):
            c.execute(text(sql), {"ids": ids})
        c.execute(text("DELETE FROM app_user WHERE email = ANY(:o)"), {"o": [ANA, ZED]})
        # OPM-1f: the catalog anchor of each org, with its products (the cascade).
        c.execute(text("DELETE FROM apps WHERE owner_email = 'system:crm' "
                       "AND organization_id = ANY(CAST(:orgs AS uuid[]))"),
                  {"orgs": [p.org_a, p.org_b]})


async def _add_product(org: str, email: str) -> str:
    """One catalog product of *org*, through the one write path of a product."""
    token = bind_tenant(org)
    try:
        async with tenant_session(org) as db:
            record = await crm_products.add_product(db, Viewer(email), {
                "sku": f"SKU-{uuid.uuid4().hex[:12]}", "name": "Part"})
    finally:
        release_tenant(token)
    return record.id


def _product(w: Any, org: str | None = None, email: str = ANA) -> str:
    """OPM-1f. The id of a new real product of *org* (org A by default). The store
    refuses a stock item whose product id names no product of the catalog."""
    return str(_run(w, lambda: _add_product(org or w.a, email)))


def _apps(w: Any) -> list[tuple[Any, ...]]:
    with w.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT id::text, owner_email, live_version FROM apps "
            "WHERE owner_email = ANY(:o) ORDER BY created_at"), {"o": [ANA, ZED]}).all()]


def _installs(w: Any) -> int:
    with w.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM package_install i JOIN apps a ON a.id = i.app_id "
            "WHERE a.owner_email = ANY(:o)"), {"o": [ANA, ZED]}).scalar_one())


def _options(w: Any, pid: str) -> dict[str, tuple[bool, str | None]]:
    with w.p.admin_engine.connect() as c:
        return {str(r[0]): (bool(r[1]), r[2]) for r in c.execute(text(
            "SELECT name, append_only, writer FROM studio_objects "
            "WHERE package_id = CAST(:p AS uuid)"), {"p": pid}).all()}


def _count(w: Any, pid: str, name: str) -> int:
    with w.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid) AND o.name = :n"),
            {"p": pid, "n": name}).scalar_one())


def _install(w: Any, monkeypatch) -> str:
    monkeypatch.setitem(logic.MODULES, WRITER, _module())
    status, got = _run(w, lambda: _route("create_from_template", w.a, ANA, {"template": TID}))
    assert status == 200, got
    return str(got["package"]["id"])


# ── a. The install with a module of that name ─────────────────────────────


def test_r8_the_listing_installs_with_a_module_of_that_name(world, monkeypatch) -> None:
    w = world
    pid = _install(w, monkeypatch)
    (app,) = _apps(w)
    assert app == (pid, ANA, 1)
    assert _installs(w) == 1
    options = _options(w, pid)
    assert set(options) == OBJECTS
    assert options["stock_ledger"] == (True, WRITER)
    for name in WRITTEN:
        assert options[name][1] == WRITER, name
    for name in OBJECTS - set(WRITTEN):
        assert options[name] == (False, None), name


# ── b. With the real MODULES, the publish follows the flag ─────────────────


def test_r8_with_the_real_empty_modules_the_publish_refuses(world, monkeypatch) -> None:
    """OPM-1c changed this fence to the new truth, and kept its name. The real
    ``MODULES`` holds ``ops_post_stock``. Org A is on ``OPS_APPS_ORGS``, so the
    listing publishes and installs. Org B is off it. A copy of the listing under
    another id is a draft there, and its publish refuses with 422, because the
    catalog of org B leaves the module out."""
    w = world
    monkeypatch.setitem(logic.MODULES, WRITER, REAL)
    status, got = _run(w, lambda: _route("create_from_template", w.a, ANA, {"template": TID}))
    assert status == 200, got
    assert [a[2] for a in _apps(w)] == [1] and _installs(w) == 1
    copy = {**reg.get_template(TID), "id": f"opscopy{TAG}"}

    async def draft() -> str:
        status, got = await _call("create_package", w.b, ZED, payload=copy)
        assert status in (200, 201), got
        return str(got["package"]["id"])

    pid = _run(w, draft)
    status, got = _run(w, lambda: _call("publish", w.b, ZED, pid, payload={}))
    assert status == 422, got
    assert "logic:ops_post_stock" in json.dumps(got)
    # Org B has a draft only: no live version and no install.
    assert sorted(str(a[2]) for a in _apps(w)) == ["1", "None"]
    assert _installs(w) == 1


# ── c. No negative stock ──────────────────────────────────────────────────


def test_r8_a_write_that_takes_a_group_below_zero_is_refused(world, monkeypatch) -> None:
    w = world
    pid = _install(w, monkeypatch)
    entry = {"item_key": "i1", "location_key": "l1"}

    def post(qty: int, **kw: Any) -> tuple[int, Any]:
        return _run(w, lambda: _door(w.a, pid, "post_stock", {**entry, **kw, "qty": qty}))

    status, got = post(5)
    assert status == 200, got
    status, got = post(-6, kind="issue")
    assert status == 422 and got["rule"] == "no_negative_stock", got
    # Another location of the same item holds nothing, so an issue there is refused.
    status, got = post(-1, kind="issue", location_key="l2")
    assert status == 422 and got["rule"] == "no_negative_stock", got
    assert _count(w, pid, "stock_ledger") == 1
    # An issue down to exactly zero passes.
    status, got = post(-5, kind="issue")
    assert status == 200, got
    assert _count(w, pid, "stock_ledger") == 2


# ── d. A form create of a written object is refused ───────────────────────


@pytest.mark.parametrize("name", WRITTEN)
def test_r8_a_form_create_of_a_ledger_balance_or_valuation_row_is_refused(
        world, monkeypatch, name) -> None:
    """The door writes a form or a chat create through ``apply_writes`` with no
    module. The listing declares no create action for these objects, so this
    calls the store path of that write directly."""
    w = world
    pid = _install(w, monkeypatch)
    data = {"item_key": "i1", "location_key": "l1", "balance_key": "i1:l1", "qty": 1,
            "kind": "receipt"}

    async def go() -> None:
        async with tenant_session(w.a) as db:
            obj = next(o for o in await objects_store.list_objects(db, pid) if o.name == name)
            fields = {f.key for f in obj.fields}
            await objects_store.apply_writes(
                db, ANA, package_id=pid, viewer=Viewer(ANA),
                writes=[Write("create", obj.id, data={k: v for k, v in data.items()
                                                      if k in fields})])

    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, go)
    assert isinstance(caught.value.cause, objects_store.WriterOnly)
    assert f"`{WRITER}`" in str(caught.value.cause)
    assert _count(w, pid, name) == 0


def _new_item(w: Any, pid: str, name: str, product: str) -> tuple[int, Any]:
    return _run(w, lambda: _door(w.a, pid, "item_stock_create", {"data": {
        "name": name, "product": {"id": product}, "kind": "raw"}}))


def test_r8_one_product_has_one_stock_item(world, monkeypatch) -> None:
    """Repair round 1 (§5.1). `unique` keys on the hot relation `product`, so a
    second stock item of the same product is refused, also when its id is written
    in another case. Two products give two items."""
    w = world
    pid = _install(w, monkeypatch)
    prod_a, prod_b = _product(w), _product(w)
    status, got = _new_item(w, pid, "Bolt", prod_a)
    assert status == 200, got
    for again in (prod_a, prod_a.upper()):
        status, got = _new_item(w, pid, "Bolt again", again)
        assert status == 422 and got["rule"] == "one_item_per_product", got
    status, got = _new_item(w, pid, "Nut", prod_b)
    assert status == 200, got
    assert _count(w, pid, "item_stock") == 2


def test_r8_the_item_form_refuses_a_product_id_that_the_catalog_does_not_list(
        world, monkeypatch) -> None:
    """OPM-1f. The form create and the form update of a stock item refuse an id
    that names no product of the catalog of the org: 422 `field_invalid` on
    `product`. A product of another org gets the same answer."""
    w = world
    pid = _install(w, monkeypatch)
    ghost, theirs = str(uuid.uuid4()), _product(w, w.b, ZED)
    want = "Field `product` names no `crm.product` record that you can read."
    for bad in (ghost, theirs):
        status, got = _new_item(w, pid, "Bolt", bad)
        assert status == 422 and got["code"] == "field_invalid", got
        assert got["fieldErrors"] == [{"field": "product", "message": want}], got
        assert bad not in json.dumps(got)
    assert _count(w, pid, "item_stock") == 0
    mine = _product(w)
    status, got = _new_item(w, pid, "Bolt", mine)
    assert status == 200, got
    rid = str(got["record"]["id"])

    def update(product: str) -> tuple[int, Any]:
        return _run(w, lambda: _door(w.a, pid, "item_stock_update", {
            "id": rid, "data": {"product": {"id": product}}}))

    status, got = update(ghost)
    assert status == 422 and got["code"] == "field_invalid", got
    assert got["fieldErrors"] == [{"field": "product", "message": want}], got
    status, got = update(_product(w))
    assert status == 200, got


# ── e. The party claims ───────────────────────────────────────────────────


def test_r8_the_party_claims_show_on_the_crm_company(world, monkeypatch) -> None:
    w = world
    pid = _install(w, monkeypatch)
    with w.p.admin_engine.connect() as c:
        keys = [str(r[0]) for r in c.execute(text(
            "SELECT c.key FROM package_contribution c "
            "JOIN package_install i ON i.id = c.install_id "
            "WHERE i.app_id = CAST(:p AS uuid) AND c.point = 'fields' ORDER BY c.position"),
            {"p": pid}).all()]
    assert keys == ["crm.company:gstin", "crm.company:state_code", "crm.company:party_roles",
                    "crm.company:payment_terms_days"]


# ── f. The flag ───────────────────────────────────────────────────────────


def test_r8_the_flag_off_leaves_out_the_listing_and_the_install_is_422(
        world, monkeypatch) -> None:
    w = world
    monkeypatch.setitem(logic.MODULES, WRITER, _module())
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", "")
    status, got = _run(w, lambda: _route("list_app_templates", w.a, ANA))
    assert status == 200 and TID not in [t["id"] for t in got["templates"]], got
    status, got = _run(w, lambda: _route("create_from_template", w.a, ANA, {"template": TID}))
    assert status == 422 and got["message"] == packages.UNKNOWN_TEMPLATE, got
    assert _apps(w) == [] and _installs(w) == 0


def test_r8_an_org_off_the_list_gets_the_same_answer(world, monkeypatch) -> None:
    w = world
    monkeypatch.setitem(logic.MODULES, WRITER, _module())
    status, got = _run(w, lambda: _route("list_app_templates", w.b, ZED))
    assert status == 200 and TID not in [t["id"] for t in got["templates"]], got
    status, got = _run(w, lambda: _route("create_from_template", w.b, ZED, {"template": TID}))
    assert status == 422, got
    status, got = _run(w, lambda: _route("list_app_templates", w.a, ANA))
    assert TID in [t["id"] for t in got["templates"]], got
    assert _apps(w) == []


def test_r8_the_publish_route_refuses_the_listing_for_an_org_off_the_flag(
        world, monkeypatch) -> None:
    """Repair round 1. The publish route is the second door to the listing: a
    draft with the listing id publishes only for an org on `OPS_APPS_ORGS`. It is
    422 before any write, so no version and no install appear."""
    w = world
    monkeypatch.setitem(logic.MODULES, WRITER, _module())
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", "")

    async def draft() -> str:
        status, got = await _call("create_package", w.a, ANA, payload=reg.get_template(TID))
        assert status in (200, 201), got
        return str(got["package"]["id"])

    pid = _run(w, draft)
    status, got = _run(w, lambda: _call("publish", w.a, ANA, pid, payload={}))
    assert status == 422 and got["message"] == packages.TEMPLATE_OFF, got
    assert [a[2] for a in _apps(w)] == [None] and _installs(w) == 0
    # On the flag, the same draft publishes.
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", w.a)
    status, got = _run(w, lambda: _call("publish", w.a, ANA, pid, payload={}))
    assert status == 200, got
    assert [a[2] for a in _apps(w)] == [1] and _installs(w) == 1


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_ops_listings_r8.py" in r8_lists.must_run()
