"""WS-STU BRAIN-2: Mira counts and sums the records of an app, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-2.md``. The tool runs whole:
only its HTTP client is a stub, and that stub calls the real package route and
the real action door under FORCE RLS. The world is the one of
``test_studio_package_viewer_r8.py``: Owen owns, and Ana sees an org install.

Mutations that turn a case red:

* S1. ``invoke._run_object_aggregate``: read as the owner -> the row rule case.
* S2. ``studio_tools._total_values``: drop ``money_text`` -> the sum case.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from acb_skills import studio_tools as st
from fastapi.encoders import jsonable_encoder
from gateway.package_host import store as host_store
from gateway.routes.studio import invoke
from gateway.studio import objects_store, packages_store

from tests.unit import test_studio_package_viewer_r8 as vr
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_package_viewer_r8 import world  # noqa: F401

pytestmark = _DB_GATE

CLAIM = [
    {"key": "title", "type": "text"},
    {"key": "status", "type": "select", "options": ["open", "paid"], "hot": True},
    {"key": "amount", "type": "money", "hot": True},
    {"key": "customer", "type": "relation", "to": "customer", "hot": True},
    {"key": "employee", "type": "person", "hot": True},
    {"key": "margin", "type": "number", "hot": True},
]
ACCESS = [{"role": "employee", "read": {"where": "employee = $me"}, "hide": ["margin"]}]
OPEN_10K = json.dumps([{"field": "status", "op": "eq", "value": "open"},
                       {"field": "amount", "op": "gt", "value": 1000000}])
SUMS = json.dumps([{"op": "count"}, {"op": "sum", "field": "amount"}])
BY_CUSTOMER = '{"field": "customer"}'


def _manifest(*verbs: str) -> dict[str, Any]:
    return {
        "studio": 1, "id": vr._mid(), "name": "Expense claims", "purpose": "Track claims.",
        "objects": [{"name": "customer", "fields": [{"key": "name", "type": "text"}]},
                    {"name": "claim", "fields": CLAIM}],
        "actions": [{"id": "customers", "uses": "object:customer.list"},
                    *({"id": f"claim_{v}", "uses": f"object:claim.{v}"} for v in verbs)]}


async def _seed(w: Any, *verbs: str) -> SimpleNamespace:
    """An app of Owen with an approved org install, two customers and five claims."""
    owner = Viewer(vr.OWEN)
    async with tenant_session(w.a) as db:
        made = await packages_store.create_package(
            db, vr.OWEN, _manifest(*verbs), author=packages_store.NO_HISTORY)
        pid = made.id
        assert await packages_store.publish_version(db, vr.OWEN, pid, "v1", catalog={})
        who = await objects_store.define_object(
            db, vr.OWEN, package_id=pid, name="customer", fields=[{"key": "name", "type": "text"}])
        claim = await objects_store.define_object(
            db, vr.OWEN, package_id=pid, name="claim", fields=CLAIM)

        async def add(obj: Any, data: dict[str, Any]) -> str:
            rec = await objects_store.create_record(
                db, vr.OWEN, obj.id, data, package_id=pid, viewer=owner)
            return rec.id

        acme, bolt = await add(who, {"name": "Acme"}), await add(who, {"name": "Bolt"})
        ids = []
        for title, status, minor, customer, employee in (
                ("Big one", "open", 1250000, acme, vr.ANA_LOW),
                ("Bigger", "open", 2000050, acme, vr.OWEN),
                ("Third", "open", 1000001, bolt, vr.OWEN),
                ("Exact", "open", 1000000, bolt, vr.ANA_LOW),
                ("Paid", "paid", 9000000, bolt, vr.ANA_LOW)):
            ids.append(await add(claim, {
                "title": title, "status": status, "customer": {"id": customer}, "employee": employee,
                "amount": {"minor": minor, "currency": "INR"}, "margin": 1}))
        await host_store.install(
            db, app_id=pid, version=1, scope_subject="org", scope_kind="org",
            installed_by=vr.OWEN, ends_at=None, contributions=())
    return SimpleNamespace(pid=pid, acme=acme, bolt=bolt, claim=claim.id, ids=ids)


def _ask(w: Any, monkeypatch: Any, member: str, pid: str, **args: Any) -> dict[str, Any]:
    """One call of the real tool as *member*, over the real route and door."""

    async def send(method: str, path: str, body: Any, *_a: Any, **_k: Any) -> Any:
        parts = path.split("?")[0].strip("/").split("/")
        if method == "GET":
            token = vr.bind_tenant(w.a)
            try:
                got = await vr.packages.get_package(parts[2], user=vr._user(w.a, member), live="1")
                status = 200
            except vr.HTTPException as exc:
                status, got = exc.status_code, {"detail": exc.detail}
            finally:
                vr.release_tenant(token)
        else:
            status, got = await vr._door(w.a, member, parts[2], parts[4], body)
            got = got if status == 200 else {"detail": got}
        return st._Reply(status, jsonable_encoder(got))

    monkeypatch.setattr(st, "_send", send)
    monkeypatch.setattr(st, "_record_sums", lambda: True)
    return vr._run(w, lambda: st.studio_record_list(pid, "claim", **args))


def _framed(text: str) -> Any:
    return json.loads("\n".join(text.splitlines()[1:-1]))


def test_r8_the_owner_gets_the_open_claims_over_10000_by_customer(world, monkeypatch) -> None:  # noqa: F811
    """Mutation S2 -> red."""
    s = vr._run(world, lambda: _seed(world, "list", "get", "aggregate"))
    out = _ask(world, monkeypatch, vr.OWEN, s.pid, filter=OPEN_10K, measures=SUMS,
               group_by=BY_CUSTOMER)
    assert out["ok"], out
    assert out["total"] == {"count": 3, "sum_amount": "INR 42,500.51"}
    assert {r["key"]: (r["count"], r["sum_amount"]) for r in _framed(out["groups"])} == {
        s.acme: (2, "INR 32,500.50"), s.bolt: (1, "INR 10,000.01")}
    # The list with the same filter names the customers.
    out = _ask(world, monkeypatch, vr.OWEN, s.pid, filter=OPEN_10K)
    assert out["total"] == 3 and _framed(out["names"]) == {s.acme: "Acme", s.bolt: "Bolt"}


def test_r8_a_viewer_gets_the_same_totals_through_the_install(world, monkeypatch) -> None:  # noqa: F811
    s = vr._run(world, lambda: _seed(world, "list", "get", "aggregate"))
    out = _ask(world, monkeypatch, vr.ANA, s.pid, filter=OPEN_10K, measures=SUMS)
    assert out["total"] == {"count": 3, "sum_amount": "INR 42,500.51"}


def test_r8_a_row_rule_and_a_hidden_field_bind_a_total(world, monkeypatch) -> None:  # noqa: F811
    """Mutation S1 -> red. The door gives no role yet (C8b), so the test gives one."""
    s = vr._run(world, lambda: _seed(world, "list", "get", "aggregate"))

    async def bind() -> None:
        async with tenant_session(world.a) as db:
            assert await objects_store.set_access(db, s.claim, ACCESS, package_id=s.pid)

    vr._run(world, bind)
    monkeypatch.setattr(invoke, "_row_viewer", lambda m, *_a: Viewer(m, frozenset({"employee"})))
    out = _ask(world, monkeypatch, vr.ANA, s.pid, measures=SUMS)
    assert out["total"] == {"count": 3, "sum_amount": "INR 112,500.00"}
    out = _ask(world, monkeypatch, vr.ANA, s.pid, filter=OPEN_10K, measures=SUMS)
    assert out["total"] == {"count": 1, "sum_amount": "INR 12,500.00"}
    for args in ({"measures": '[{"op":"sum","field":"margin"}]'},
                 {"group_by": '{"field":"margin"}'},
                 {"filter": '[{"field":"margin","op":"gt","value":0}]', "measures": SUMS}):
        refused = _ask(world, monkeypatch, vr.ANA, s.pid, **args)
        assert refused["ok"] is False and "total" not in refused
    mine, theirs = s.ids[0], s.ids[1]
    assert _framed(_ask(world, monkeypatch, vr.ANA, s.pid, open_record=mine)["record"])["id"] == mine
    gone = _ask(world, monkeypatch, vr.ANA, s.pid, open_record=theirs)
    assert gone["ok"] is False and gone["errors"][0]["message"] == st._NO_SUCH_RECORD


def test_r8_an_app_with_only_a_list_sums_by_customer_with_the_names(world, monkeypatch) -> None:  # noqa: F811
    """BRAIN-2b: one call answers "how many open claims over 10,000, and for which customers"."""
    monkeypatch.setattr(get_settings(), "studio_record_sums_orgs", world.a, raising=False)
    s = vr._run(world, lambda: _seed(world, "list"))
    for member in (vr.OWEN, vr.ANA):
        out = _ask(world, monkeypatch, member, s.pid, filter=OPEN_10K, measures=SUMS,
                   group_by=BY_CUSTOMER)
        assert out["total"] == {"count": 3, "sum_amount": "INR 42,500.51"}
        assert _framed(out["names"]) == {s.acme: "Acme", s.bolt: "Bolt"}


def test_r8_one_record_opens_with_the_name_of_its_customer(world, monkeypatch) -> None:  # noqa: F811
    s = vr._run(world, lambda: _seed(world, "list", "get"))
    out = _ask(world, monkeypatch, vr.ANA, s.pid, open_record=s.ids[0])
    assert _framed(out["record"])["data"]["title"] == "Big one"
    assert _framed(out["names"]) == {s.acme: "Acme"}
