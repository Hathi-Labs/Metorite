"""R8 — the catalog product of the CRM (WS-OPS OPM-1b, task 4609).

Spec: ``project-docs/specs/operations_apps.md`` §5.1 and the OPM-1b row of
§13. Code: ``gateway/studio/packages_store.ensure_system_package``, the
guards of ``packages_store._ADMIN_GET_SQL`` and
``packages_admin_list._SQL``, and ``gateway/routes/crm/products.py``. The
hermetic half is ``test_crm_product_owner.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real ``/crm`` and
``/studio`` routers:

1. A product with SKU, name, HSN or SAC code, GST rate and unit saves, and
   a CRM member with no ``feature:studio`` lists it.
2. A second product with the same SKU is refused (409), and the catalog
   still holds one.
3. Two ensure calls, in a row and at the same time, give one ``apps`` row
   and one ``product`` object.
4. An admin cannot list or delete the crm package, through the store and
   through the Studio routes. A member route of the Studio does not reach it.
5. Company B reads no product of company A.
6. With ``CRM_PRODUCTS_ORGS`` off, both routes answer 404 and make no row.
7. An HSN or SAC code that is not 4, 6 or 8 digits is 422, and writes nothing.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

OWNER = "system:crm"
TAG = uuid.uuid4().hex[:8]
ADMIN_PERMS = ("feature:crm", "feature:studio", "admin:access:manage", "admin:members:manage")


def _app_dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _principal(email: str, org: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, access=build_access(list(perms)),
                       organization_id=org)


def _admin(org: str) -> Any:
    return _principal(f"admin.{TAG}@opm1b-r8.test", org, *ADMIN_PERMS)


def _member(org: str) -> Any:
    """A CRM member with no Studio feature."""
    return _principal(f"rep.{TAG}@opm1b-r8.test", org, "feature:crm")


_STUDIO_APP: Any = None


def _studio_app() -> Any:
    global _STUDIO_APP
    if _STUDIO_APP is None:
        from fastapi import FastAPI
        from gateway.routes.studio import router as studio_router

        _STUDIO_APP = FastAPI()
        _STUDIO_APP.include_router(studio_router)
    return _STUDIO_APP


async def _call(p: Any, user: Any, method: str, path: str, body: Any = None, *,
                studio: bool = False) -> Any:
    """One request through the real router, as *user*. The override binds the
    tenant from the user, as ``_with_resolved_access`` does."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = _studio_app() if studio else crm_app()
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://crm.test") as client:
                return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


async def _bound(org: str, fn: Callable[[Any], Awaitable[Any]]) -> Any:
    """Run ``fn(db)`` in one ``tenant_session`` of *org*. The caller holds
    the engine scope."""
    from acb_common.db import bind_tenant, release_tenant, tenant_session

    token = bind_tenant(org)
    try:
        async with tenant_session() as db:
            return await fn(db)
    finally:
        release_tenant(token)


async def _in_org(p: Any, org: str, fn: Callable[[Any], Awaitable[Any]]) -> Any:
    """Run ``fn(db)`` in one ``tenant_session`` of *org*, as the app role."""
    async with tenant_engine_scope(_app_dsn(p)):
        return await _bound(org, fn)


def _scalar(p: Any, sql: str, **params: Any) -> Any:
    """A read as the superuser, so RLS hides nothing."""
    with p.admin_engine.connect() as c:
        return c.execute(text(sql), params).scalar()


def _anchor_rows(p: Any, org: str) -> int:
    return int(_scalar(p, "SELECT count(*) FROM apps WHERE organization_id = CAST(:o AS uuid) "
                          "AND owner_email = :w", o=org, w=OWNER))


def _anchor_id(p: Any, org: str) -> str | None:
    found = _scalar(p, "SELECT id::text FROM apps WHERE organization_id = CAST(:o AS uuid) "
                       "AND owner_email = :w", o=org, w=OWNER)
    return None if found is None else str(found)


def _products_with_sku(p: Any, org: str, sku: str) -> int:
    return int(_scalar(
        p, "SELECT count(*) FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
           "JOIN apps a ON a.id = o.package_id WHERE a.organization_id = CAST(:o AS uuid) "
           "AND a.owner_email = :w AND o.name = 'product' AND r.data->>'sku' = :s",
        o=org, w=OWNER, s=sku))


def _drop_anchor(p: Any, org: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
                       "AND owner_email = :w"), {"o": org, "w": OWNER})


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The promoted catalog with the CRM and the products on, cleaned after
    each test. Each org lets every CRM member in."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_products_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "studio_orgs", "*", raising=False)
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text(
                "INSERT INTO crm_settings (organization_id, access) "
                "VALUES (CAST(:o AS uuid), 'everyone') "
                "ON CONFLICT (organization_id) DO UPDATE SET access = 'everyone'"), {"o": org})
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text("DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
                           "AND owner_email = :w"), {"o": org, "w": OWNER})
            c.execute(text("DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})


PRINTER = {"sku": f"PRN-{TAG}", "name": "3D printer", "hsn_sac": "84778010",
           "gst_rate": "18", "unit": "NOS"}


# ── 1. A product saves, and a member with no Studio feature lists it ────────


async def test_r8_a_full_product_saves_and_a_crm_member_lists_it(ns, app_engine) -> None:  # noqa: F811
    member = _member(ns.org_a)
    assert not member.has_permission("feature:studio")
    made = await _call(ns, member, "POST", "/crm/products", PRINTER)
    assert made.status_code == 201, made.text
    body = made.json()
    assert {k: body[k] for k in PRINTER} == PRINTER
    assert body["created_by"] == member.email
    listed = await _call(ns, member, "GET", "/crm/products")
    assert listed.status_code == 200, listed.text
    rows = [r for r in listed.json()["products"] if r["sku"] == PRINTER["sku"]]
    assert len(rows) == 1 and {k: rows[0][k] for k in PRINTER} == PRINTER
    # The stored value carries the code system of the field.
    stored = _scalar(ns, "SELECT r.data->'hsn_sac'->>'system' FROM studio_records r "
                         "WHERE r.id = CAST(:i AS uuid)", i=body["id"])
    assert stored == "in-gst-hsn-sac"


# ── 2. A second product with the same SKU is refused ────────────────────────


async def test_r8_a_second_product_with_the_same_sku_is_refused(ns, app_engine) -> None:  # noqa: F811
    admin = _admin(ns.org_a)
    first = await _call(ns, admin, "POST", "/crm/products", PRINTER)
    assert first.status_code == 201, first.text
    again = await _call(ns, admin, "POST", "/crm/products", {**PRINTER, "name": "Another"})
    assert again.status_code == 409, again.text
    assert again.json()["detail"]["code"] == "sku_taken"
    assert _products_with_sku(ns, ns.org_a, PRINTER["sku"]) == 1


# ── 3. Two ensure calls give one row and one object ─────────────────────────


def _objects_of(p: Any, pid: str) -> list[tuple[str, int]]:
    with p.admin_engine.connect() as c:
        return [(str(n), int(k)) for n, k in c.execute(text(
            "SELECT o.name, (SELECT count(*) FROM studio_object_fields f WHERE f.object_id = o.id) "
            "FROM studio_objects o WHERE o.package_id = CAST(:p AS uuid)"), {"p": pid}).all()]


async def test_r8_two_ensure_calls_give_one_row_and_one_object(ns, app_engine) -> None:  # noqa: F811
    from gateway.studio import packages_store as store

    first = await _in_org(ns, ns.org_a, lambda db: store.ensure_system_package(db, "crm"))
    second = await _in_org(ns, ns.org_a, lambda db: store.ensure_system_package(db, "crm"))
    assert first == second
    assert _anchor_rows(ns, ns.org_a) == 1
    assert _objects_of(ns, first.id) == [("product", 5)]
    row = _scalar(ns, "SELECT slug || '|' || format || '|' || status FROM apps "
                      "WHERE id = CAST(:i AS uuid)", i=first.id)
    assert row == "system:crm|manifest|draft"


async def test_r8_two_ensure_calls_at_once_give_one_row(ns, app_engine) -> None:  # noqa: F811
    from gateway.studio import packages_store as store

    _drop_anchor(ns, ns.org_b)

    async def one() -> Any:
        return await _bound(ns.org_b, lambda db: store.ensure_system_package(db, "crm"))

    async with tenant_engine_scope(_app_dsn(ns)):
        got = await asyncio.gather(one(), one(), return_exceptions=True)
    ok = [g for g in got if isinstance(g, store.SystemPackage)]
    assert ok, got
    # A call that lost the row wait may answer busy. It never makes a second row.
    for g in got:
        assert isinstance(g, store.SystemPackage) or type(g).__name__ == "StoreBusy", g
    assert _anchor_rows(ns, ns.org_b) == 1
    assert _objects_of(ns, ok[0].id) == [("product", 5)]


async def test_r8_an_unknown_system_package_is_refused(ns, app_engine) -> None:  # noqa: F811
    from gateway.studio import packages_store as store

    with pytest.raises(store.PackageStoreError):
        await _in_org(ns, ns.org_a, lambda db: store.ensure_system_package(db, "tasks"))


# ── 4. No admin lists or deletes the crm package ────────────────────────────


async def test_r8_the_store_gives_no_admin_the_crm_package(ns, app_engine) -> None:  # noqa: F811
    from gateway.studio import packages_admin_list as admin_list
    from gateway.studio import packages_store as store

    pkg = await _in_org(ns, ns.org_a, lambda db: store.ensure_system_package(db, "crm"))
    admin = _admin(ns.org_a)

    async def reads(db: Any) -> tuple[Any, Any, list[str]]:
        may = await store.admin_may_delete(db, pkg.id)
        preview = await store.delete_preview(db, admin.email, pkg.id, as_admin=True)
        rows, _more = await admin_list.list_org_packages(db)
        return may, preview, [r.id for r in rows]

    may, preview, ids = await _in_org(ns, ns.org_a, reads)
    assert may is False and preview is None
    assert pkg.id not in ids
    assert _anchor_rows(ns, ns.org_a) == 1


async def test_r8_the_studio_routes_give_no_admin_the_crm_package(ns, app_engine) -> None:  # noqa: F811
    from gateway.studio import packages_store as store

    pkg = await _in_org(ns, ns.org_a, lambda db: store.ensure_system_package(db, "crm"))
    admin = _admin(ns.org_a)
    listed = await _call(ns, admin, "GET", "/studio/packages?scope=org", studio=True)
    assert listed.status_code == 200, listed.text
    assert listed.json()["admin"] is True
    assert pkg.id not in {str(r["id"]) for r in listed.json()["packages"]}
    preview = await _call(ns, admin, "GET", f"/studio/packages/{pkg.id}/delete-preview",
                          studio=True)
    assert preview.status_code == 404, preview.text
    gone = await _call(ns, admin, "DELETE", f"/studio/packages/{pkg.id}",
                       {"confirm": "0" * 64}, studio=True)
    assert gone.status_code == 404, gone.text
    got = await _call(ns, admin, "GET", f"/studio/packages/{pkg.id}", studio=True)
    assert got.status_code == 404, got.text
    assert _anchor_rows(ns, ns.org_a) == 1
    assert _objects_of(ns, pkg.id) == [("product", 5)]


# ── 5. Company B reads no product of company A ──────────────────────────────


async def test_r8_company_b_reads_no_product_of_company_a(ns, app_engine) -> None:  # noqa: F811
    from gateway.studio import objects_store

    made = await _call(ns, _admin(ns.org_a), "POST", "/crm/products", PRINTER)
    assert made.status_code == 201, made.text
    b_list = await _call(ns, _member(ns.org_b), "GET", "/crm/products")
    assert b_list.status_code == 200, b_list.text
    assert all(r["sku"] != PRINTER["sku"] for r in b_list.json()["products"])
    a_pid, b_pid = _anchor_id(ns, ns.org_a), _anchor_id(ns, ns.org_b)
    assert a_pid and b_pid and a_pid != b_pid
    # A read of A's record and A's object, bound to B, finds nothing (RLS).
    async def count_a_record(db: Any) -> int:
        return int((await db.execute(text(
            "SELECT count(*) FROM studio_records WHERE id = CAST(:i AS uuid)"),
            {"i": made.json()["id"]})).scalar_one())

    assert await _in_org(ns, ns.org_b, count_a_record) == 0
    obj = await _in_org(ns, ns.org_b, lambda db: objects_store.get_object_by_name(
        db, "product", package_id=a_pid))
    assert obj is None
    # The SKU is unique in one org only: B adds the same SKU.
    same = await _call(ns, _admin(ns.org_b), "POST", "/crm/products", PRINTER)
    assert same.status_code == 201, same.text
    assert _products_with_sku(ns, ns.org_a, PRINTER["sku"]) == 1
    assert _products_with_sku(ns, ns.org_b, PRINTER["sku"]) == 1


# ── 6. Dark ─────────────────────────────────────────────────────────────────


async def test_r8_with_the_flag_off_both_routes_answer_404_and_make_no_row(
        ns, app_engine, monkeypatch) -> None:  # noqa: F811
    _drop_anchor(ns, ns.org_b)
    monkeypatch.setattr(get_settings(), "crm_products_orgs", str(ns.org_a), raising=False)
    member = _member(ns.org_b)
    assert (await _call(ns, member, "GET", "/crm/products")).status_code == 404
    assert (await _call(ns, member, "POST", "/crm/products", PRINTER)).status_code == 404
    assert _anchor_rows(ns, ns.org_b) == 0
    # The listed org still reads.
    assert (await _call(ns, _member(ns.org_a), "GET", "/crm/products")).status_code == 200


# ── 7. A bad HSN or SAC code ────────────────────────────────────────────────


@pytest.mark.parametrize("code", ["847", "84778", "847780101", "84a7"])
async def test_r8_a_bad_hsn_code_is_422_and_writes_nothing(ns, app_engine, code: str) -> None:  # noqa: F811
    r = await _call(ns, _admin(ns.org_a), "POST", "/crm/products", {**PRINTER, "hsn_sac": code})
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "hsn_sac_invalid"
    assert _products_with_sku(ns, ns.org_a, PRINTER["sku"]) == 0


async def test_r8_a_rate_or_unit_off_the_list_is_422(ns, app_engine) -> None:  # noqa: F811
    for bad in ({"gst_rate": "17"}, {"unit": "BOXES"}):
        r = await _call(ns, _admin(ns.org_a), "POST", "/crm/products", {**PRINTER, **bad})
        assert r.status_code == 422, (bad, r.text)
        assert r.json()["detail"]["code"] == "field_invalid"
    assert _products_with_sku(ns, ns.org_a, PRINTER["sku"]) == 0


# ── 8. Fix round: Mirror mode and a full budget ─────────────────────────────


def _set_mode(p: Any, org: str, mode: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = :m WHERE organization_id = CAST(:o AS uuid)"),
                  {"m": mode, "o": org})


async def test_r8_a_mirror_org_gets_409_and_no_row_and_a_native_org_saves(
        ns, app_engine) -> None:  # noqa: F811
    _drop_anchor(ns, ns.org_a)
    _set_mode(ns, ns.org_a, "mirror")
    admin = _admin(ns.org_a)
    r = await _call(ns, admin, "POST", "/crm/products", PRINTER)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "mirror_mode_create"
    assert _anchor_rows(ns, ns.org_a) == 0
    # The read still works in Mirror mode.
    assert (await _call(ns, admin, "GET", "/crm/products")).status_code == 200
    assert _products_with_sku(ns, ns.org_a, PRINTER["sku"]) == 0
    _set_mode(ns, ns.org_a, "native")
    saved = await _call(ns, admin, "POST", "/crm/products", PRINTER)
    assert saved.status_code == 201, saved.text
    assert _products_with_sku(ns, ns.org_a, PRINTER["sku"]) == 1


async def test_r8_a_full_hot_budget_is_409_with_the_cap_and_no_row(
        ns, app_engine, monkeypatch) -> None:  # noqa: F811
    from gateway.studio import objects_store

    _drop_anchor(ns, ns.org_b)
    monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", 0)
    r = await _call(ns, _admin(ns.org_b), "POST", "/crm/products", PRINTER)
    assert r.status_code == 409, r.text
    body = r.json()["detail"]
    assert body["code"] == "catalog_no_room"
    assert "at most 0 hot fields" in body["message"]
    assert _anchor_rows(ns, ns.org_b) == 0, "the refused sync rolls the anchor row back"


# ── 9. The picture of a product (OI-6b-5a, task 7496) ───────────────────────


@pytest.fixture
def pictured(ns, monkeypatch):
    """The quotes on for both orgs, and the two members."""
    for name in ("crm_prices_orgs", "crm_quotes_orgs"):
        monkeypatch.setattr(get_settings(), name, "*", raising=False)
    return ns


def _photo(width: int = 600, height: int = 300, shade: int = 90) -> dict[str, str]:
    import base64

    import pymupdf

    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pix.clear_with(shade)
    return {"data": base64.b64encode(pix.tobytes("png")).decode(), "name": "kite.png"}


def _picture_rows(p: Any, org: str) -> list[tuple[str, int]]:
    with p.admin_engine.connect() as c:
        return [(str(r[0]), int(r[1])) for r in c.execute(text(
            "SELECT id, size_bytes FROM studio_record_files WHERE organization_id = "
            "CAST(:o AS uuid) AND field_key = 'picture'"), {"o": org})]


async def _a_product(p: Any, org: str) -> str:
    made = await _call(p, _admin(org), "POST", "/crm/products", PRINTER)
    assert made.status_code == 201, made.text
    return f"/crm/products/{made.json()['id']}"


async def _listed(p: Any, org: str) -> dict[str, Any]:
    got = await _call(p, _member(org), "GET", "/crm/products")
    assert got.status_code == 200, got.text
    return got.json()["products"][0]


async def test_r8_a_member_adds_replaces_and_removes_the_one_picture(pictured, app_engine) -> None:  # noqa: F811
    """Mutation: leave out ``drop_replaced`` -> two rows."""
    import pymupdf

    member = _member(pictured.org_a)
    path = await _a_product(pictured, pictured.org_a)
    assert (await _listed(pictured, pictured.org_a))["picture"] is None
    none = await _call(pictured, member, "GET", f"{path}/picture")
    assert (none.status_code, none.json()["detail"]["code"]) == (404, "picture_not_found")
    first = await _call(pictured, member, "PUT", f"{path}/picture", _photo())
    assert first.status_code == 200, first.text
    second = await _call(pictured, member, "PUT", f"{path}/picture", _photo(300, 600, 10))
    now = second.json()["picture"]
    assert now["id"] != first.json()["picture"]["id"] and now["name"] == "kite.png"
    rows = _picture_rows(pictured, pictured.org_a)
    assert [r[0] for r in rows] == [now["id"]]
    assert (await _listed(pictured, pictured.org_a))["picture"] == now
    shown = await _call(pictured, member, "GET", f"{path}/picture")
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/jpeg"
    assert shown.headers["x-content-type-options"] == "nosniff"
    assert shown.headers["cache-control"] == "private, no-store"
    drawn = pymupdf.Pixmap(shown.content)
    assert (drawn.width, drawn.height) == (128, 256) and len(shown.content) == rows[0][1]
    for _ in range(2):  # the second one finds nothing, and it is no fault
        gone = await _call(pictured, member, "DELETE", f"{path}/picture")
        assert (gone.status_code, gone.json()) == (200, {"picture": None})
    assert _picture_rows(pictured, pictured.org_a) == []


async def test_r8_two_uploads_at_once_leave_one_picture(pictured, app_engine, monkeypatch) -> None:  # noqa: F811
    """Each write stays open for a moment after it drops the old row. Mutation: put the row
    with no lock of the record -> two rows."""
    from gateway.studio import files_store

    drop = files_store.drop_replaced

    async def slow(*args: Any, **kw: Any) -> Any:
        out = await drop(*args, **kw)
        await asyncio.sleep(0.5)
        return out

    monkeypatch.setattr(files_store, "drop_replaced", slow)
    member = _member(pictured.org_a)
    path = await _a_product(pictured, pictured.org_a)
    got = [await c for c in asyncio.as_completed([
        _call(pictured, member, "PUT", f"{path}/picture", _photo(shade=s)) for s in (10, 200)])]
    assert [r.status_code for r in got] == [200, 200], [r.text for r in got]
    assert len(_picture_rows(pictured, pictured.org_a)) == 1


async def test_r8_company_b_reaches_no_picture_of_company_a(pictured, app_engine) -> None:  # noqa: F811
    path = await _a_product(pictured, pictured.org_a)
    assert (await _call(pictured, _member(pictured.org_a), "PUT", f"{path}/picture",
                        _photo())).status_code == 200
    held = _picture_rows(pictured, pictured.org_a)
    for method, body in (("GET", None), ("PUT", _photo()), ("DELETE", None)):
        got = await _call(pictured, _member(pictured.org_b), method, f"{path}/picture", body)
        assert (got.status_code, got.json()["detail"]["code"]) == (404, "product_not_found"), method
    assert _picture_rows(pictured, pictured.org_a) == held
    assert _picture_rows(pictured, pictured.org_b) == []


async def test_r8_a_refused_picture_keeps_the_old_one(pictured, app_engine, monkeypatch) -> None:  # noqa: F811
    """A bad file, a full organization and Mirror mode write no row. Mutation: check the
    storage after the commit -> red."""
    from gateway.routes.studio import files

    member = _member(pictured.org_a)
    path = await _a_product(pictured, pictured.org_a)
    assert (await _call(pictured, member, "PUT", f"{path}/picture", _photo())).status_code == 200
    held = _picture_rows(pictured, pictured.org_a)
    bad = await _call(pictured, member, "PUT", f"{path}/picture", {"data": "PHN2Zy8+", "name": "a.svg"})
    assert (bad.status_code, bad.json()["detail"]["code"]) == (422, "picture_invalid")
    with monkeypatch.context() as m:
        m.setattr(files, "ORG_FILE_BYTES", 10)
        full = await _call(pictured, member, "PUT", f"{path}/picture", _photo(600, 600))
        assert _picture_rows(pictured, pictured.org_a) == held
        small = await _call(pictured, member, "PUT", f"{path}/picture", _photo(8, 8))
    assert (full.status_code, full.json()["detail"]["code"]) == (429, "storage_quota_exhausted")
    # An organization past its limit still takes a picture that is smaller than the old one.
    assert small.status_code == 200, small.text
    small_rows = _picture_rows(pictured, pictured.org_a)
    assert small_rows != held and small_rows[0][1] < held[0][1]
    held = small_rows
    _set_mode(pictured, pictured.org_a, "mirror")
    for method, body in (("PUT", _photo()), ("DELETE", None)):
        mirror = await _call(pictured, member, method, f"{path}/picture", body)
        assert (mirror.status_code, mirror.json()["detail"]["code"]) == (409, "mirror_mode_create")
    assert _picture_rows(pictured, pictured.org_a) == held
    # A read works in each mode.
    assert (await _call(pictured, member, "GET", f"{path}/picture")).status_code == 200


async def test_r8_a_picture_counts_in_the_storage_and_goes_with_its_product(
        pictured, app_engine) -> None:  # noqa: F811
    from gateway.studio import files_store

    member = _member(pictured.org_a)
    path = await _a_product(pictured, pictured.org_a)

    async def used(db: Any) -> tuple[int, int]:
        return await files_store.used_bytes(db, member.email)

    before = await _in_org(pictured, pictured.org_a, used)
    assert (await _call(pictured, member, "PUT", f"{path}/picture", _photo())).status_code == 200
    size = _picture_rows(pictured, pictured.org_a)[0][1]
    after = await _in_org(pictured, pictured.org_a, used)
    assert after == (before[0] + size, before[1]), "it is no upload of the member"
    with pictured.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_records WHERE id = CAST(:i AS uuid)"),
                  {"i": path.rsplit("/", 1)[1]})
    assert _picture_rows(pictured, pictured.org_a) == []


async def test_r8_with_the_quotes_off_the_list_names_no_picture(pictured, app_engine, monkeypatch) -> None:  # noqa: F811
    await _a_product(pictured, pictured.org_a)
    monkeypatch.setattr(get_settings(), "crm_quotes_orgs", "", raising=False)
    assert "picture" not in await _listed(pictured, pictured.org_a)
