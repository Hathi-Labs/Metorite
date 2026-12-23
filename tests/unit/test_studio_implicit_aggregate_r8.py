"""WS-STU BRAIN-2b: a declared list answers an aggregate, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-2b.md``. The real action door
runs under FORCE RLS with two organizations. The CRM case makes its customers
through the real CRM routes.

Mutations that turn a case red:

* D1. ``invoke._run_read``: sum a list with the flag off.
* D2. ``invoke._run_object_aggregate``: read the names as the owner.
* D3. ``invoke._group_records``: give no cell -> no name of a CRM customer.
* D4. ``invoke._run_read``: sum with ``_row_viewer(member)``, so the roles of
  the install (SHARE-1a) do not bind the sum.
* D5. ``invoke._run_read``: sum outside the ``try`` -> no ``app_changed``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from gateway.routes.studio import invoke
from gateway.studio import objects_store, packages_store
from sqlalchemy import text

from tests.unit import test_studio_core_names_r8 as cn
from tests.unit import test_studio_package_viewer_r8 as vr
from tests.unit import test_studio_record_aggregate_tool_r8 as rt
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_core_names_r8 import ns  # noqa: F401
from tests.unit.test_studio_core_names_r8 import world as crm_world  # noqa: F401
from tests.unit.test_studio_package_viewer_r8 import rworld, world  # noqa: F401

pytestmark = _DB_GATE

BODY = {"filter": json.loads(rt.OPEN_10K), "measures": json.loads(rt.SUMS),
        "group_by": {"field": "customer"}}


def _call(w: Any, member: str, pid: str, body: Any, action: str = "claim_list",
          org: str = "") -> tuple[int, Any]:
    return vr._run(w, lambda: vr._door(org or w.a, member, pid, action, body))


@pytest.fixture
def sums(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_record_sums_orgs", "*", raising=False)
    return world


def test_r8_a_list_sums_for_the_owner_and_a_viewer_with_the_names(sums) -> None:
    s = vr._run(sums, lambda: rt._seed(sums, "list"))
    for member in (vr.OWEN, vr.ANA):
        status, got = _call(sums, member, s.pid, BODY)
        assert status == 200, got
        assert got["total"]["values"] == [3, 4250051] and got["currencies"] == [None, "INR"]
        assert {g["key"]: g["count"] for g in got["groups"]} == {s.acme: 2, s.bolt: 1}
        assert got["names"] == {s.acme: "Acme", s.bolt: "Bolt"}
    with sums.p.admin_engine.begin() as c:
        rows = c.execute(text("SELECT detail FROM app_audit WHERE app_id = CAST(:i AS uuid) "
                              "AND kind = 'action'"), {"i": s.pid}).scalars().all()
    details = [json.loads(r) if isinstance(r, str) else r for r in rows]
    assert [(d["uses"], d["mode"]) for d in details] == [("object:claim.list", "aggregate")] * 2


def test_r8_with_the_flag_off_nothing_changes(sums, monkeypatch) -> None:
    """Mutation D1 -> red."""
    monkeypatch.setattr(get_settings(), "studio_record_sums_orgs", sums.b, raising=False)
    s = vr._run(sums, lambda: rt._seed(sums, "list", "aggregate"))
    status, got = _call(sums, vr.OWEN, s.pid, BODY)
    assert (status, got["message"]) == (422, invoke.BAD_LIST_INPUT)
    status, got = _call(sums, vr.OWEN, s.pid, BODY, "claim_aggregate")
    assert status == 200 and "names" not in got


def test_r8_the_rules_of_the_list_bind_the_sum(sums, monkeypatch) -> None:
    """Mutation D2 -> red."""
    s = vr._run(sums, lambda: rt._seed(sums, "list", "get"))

    async def bind() -> None:
        async with tenant_session(sums.a) as db:
            assert await objects_store.set_access(db, s.claim, rt.ACCESS, package_id=s.pid)
            who = await objects_store.get_object_by_name(db, "customer", package_id=s.pid)
            assert who is not None
            # No role reads a customer, so a bound viewer reads none.
            assert await objects_store.set_access(
                db, who.id, [{"role": "manager", "read": "all"}], package_id=s.pid)

    vr._run(sums, bind)
    monkeypatch.setattr(invoke, "_row_viewer", lambda m, *_a: Viewer(m, frozenset({"employee"})))
    status, got = _call(sums, vr.ANA, s.pid, BODY)
    assert status == 200 and got["total"]["values"] == [1, 1250000]
    assert got["names"] == {s.acme: None}
    for bad in ({"group_by": {"field": "margin"}},
                {"measures": [{"op": "sum", "field": "margin"}]},
                {"measures": [{"op": "count"}], "filter": [
                    {"field": "margin", "op": "gt", "value": 0}]},
                {**BODY, "limit": 5}, {**BODY, "sort": {"field": "amount", "dir": "asc"}}):
        status, got = _call(sums, vr.ANA, s.pid, bad)
        assert status == 422, bad


@pytest.fixture
def hot_salary(monkeypatch) -> None:
    """The slips of ``rworld`` with a `salary` that a query can sum. Name it before ``rworld``."""
    plain = vr._roles_manifest

    def hot(mid: str) -> dict[str, Any]:
        doc = plain(mid)
        slip = next(o for o in doc["objects"] if o["name"] == "slip")
        next(f for f in slip["fields"] if f["key"] == "salary")["hot"] = True
        return doc

    monkeypatch.setattr(vr, "_roles_manifest", hot)


def test_r8_the_roles_of_the_install_bind_the_sum(hot_salary, rworld, monkeypatch) -> None:  # noqa: F811
    """SHARE-1a and BRAIN-2b: a viewer sums what the list gives the viewer. The
    slips hold 10 of Ana and 20 of Ben. Mutations D4 and D5 -> red."""
    w = rworld
    monkeypatch.setattr(get_settings(), "studio_record_sums_orgs", w.a, raising=False)
    both = {"measures": [{"op": "count"}, {"op": "sum", "field": "salary"}]}

    def ask(role_map: Any, body: Any) -> tuple[int, Any]:
        vr._run(w, lambda: vr._map(w, w.app, role_map))
        return _call(w, vr.ANA, w.app, body, "slip_list")

    status, got = ask({"reader": [vr.OPS]}, both)
    assert status == 200 and got["total"]["values"] == [2, "30"], got
    # A worker reads the rows of the worker only, and another member's role gives none.
    status, got = ask({"worker": [vr.OPS]}, both)
    assert status == 200 and got["total"]["values"] == [1, "10"], got
    status, got = ask({"reader": [vr.BEN]}, {"measures": [{"op": "count"}]})
    assert status == 200 and got["total"]["values"] == [0], got
    # A clerk may not read `salary`: no sum of it, and the count stays.
    assert ask({"clerk": [vr.OPS]}, both)[0] == 422
    status, got = ask({"clerk": [vr.OPS]}, {"measures": [{"op": "count"}]})
    assert status == 200 and got["total"]["values"] == [2], got

    # A newer publish with other grants: the list and the sum both say so.
    def change(doc: dict[str, Any]) -> None:
        slip = next(o for o in doc["objects"] if o["name"] == "slip")
        slip["access"] = [{"role": "reader", "read": {"where": "who = $me"}}]

    vr._run(w, lambda: vr._map(w, w.app, {"reader": [vr.OPS]}))
    vr._run(w, lambda: vr._publish_v2(w, change))
    page = _call(w, vr.ANA, w.app, {}, "slip_list")
    status, got = _call(w, vr.ANA, w.app, both, "slip_list")
    assert (status, got["code"]) == (page[0], page[1]["code"]) == (409, "app_changed")


def test_r8_a_newer_field_a_second_org_a_pause_and_a_get_give_no_sum(sums) -> None:
    s = vr._run(sums, lambda: rt._seed(sums, "list", "get"))

    async def newer() -> None:
        async with tenant_session(sums.a) as db:
            assert await objects_store.add_field(
                db, s.claim, {"key": "later", "type": "number", "hot": True})

    vr._run(sums, newer)
    status, _ = _call(sums, vr.ANA, s.pid, {"measures": [{"op": "sum", "field": "later"}]})
    assert status == 422
    assert _call(sums, vr.OWEN, s.pid, BODY, "claim_get")[0] == 422
    assert _call(sums, vr.ZED, s.pid, BODY, org=sums.b)[0] == 404
    with sums.p.admin_engine.begin() as c:
        c.execute(text("UPDATE apps SET paused_at = now() WHERE id = CAST(:i AS uuid)"),
                  {"i": s.pid})
    assert _call(sums, vr.OWEN, s.pid, BODY)[0] == 423


async def test_r8_a_sum_by_crm_customer_names_the_customers(crm_world, monkeypatch) -> None:  # noqa: F811
    """Mutation D3 -> red. The names need the CRM right of the member."""
    w = crm_world
    monkeypatch.setattr(get_settings(), "studio_record_sums_orgs", w.a, raising=False)
    fields = [{"key": "amount", "type": "money", "hot": True},
              {"key": "customer", "type": "relation", "to": "crm.company", "hot": True}]
    doc = {"studio": 1, "id": f"{w.mid}-sum", "name": "CRM claims", "purpose": "Track claims.",
           "objects": [{"name": "claim", "fields": fields}],
           "actions": [{"id": "find", "uses": "object:claim.list"}]}

    async def seed() -> str:
        async with tenant_session(w.a) as db:
            made = await packages_store.create_package(
                db, cn.OWEN, doc, author=packages_store.NO_HISTORY)
            obj = await objects_store.define_object(
                db, cn.OWEN, package_id=made.id, name="claim", fields=fields)
            for minor, firm in ((1250000, w.company), (5000000, w.company), (100, w.buyer)):
                assert await objects_store.create_record(
                    db, cn.OWEN, obj.id, {"amount": {"minor": minor, "currency": "INR"},
                                          "customer": {"id": firm}},
                    package_id=made.id, viewer=Viewer(cn.OWEN))
            assert await packages_store.publish_version(db, cn.OWEN, made.id, "v1", catalog={})
        return made.id

    pid = await cn._scoped(w, seed)
    body = {"measures": json.loads(rt.SUMS), "group_by": {"field": "customer"}}
    try:
        status, got = await cn._scoped(
            w, lambda: cn._door(cn._owner(w, *cn.CRM), pid, "find", body))
        assert status == 200, got
        assert {got["names"][g["key"]]: g["values"] for g in got["groups"]} == {
            f"Bitnib {cn.TAG}": [2, 6250000], f"Ardent {cn.TAG}": [1, 100]}
        status, got = await cn._scoped(w, lambda: cn._door(cn._owner(w), pid, "find", body))
        assert status == 200 and set(got["names"].values()) == {None}
    finally:
        with w.p.admin_engine.begin() as c:
            for sql in ("DELETE FROM app_audit WHERE app_id = CAST(:i AS uuid)",
                        "DELETE FROM studio_objects WHERE package_id = CAST(:i AS uuid)",
                        "DELETE FROM app_versions WHERE app_id = CAST(:i AS uuid)",
                        "DELETE FROM apps WHERE id = CAST(:i AS uuid)"):
                c.execute(text(sql), {"i": pid})
