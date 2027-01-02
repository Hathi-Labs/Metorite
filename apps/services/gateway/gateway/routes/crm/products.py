"""CRM · the catalog product (WS-OPS OPM-1b, task 4609).

Spec: ``project-docs/specs/operations_apps.md`` §5.1 and §17 (OPS-Q4), and
``building_blocks.md`` D205.5 and D205.7.

    GET  /crm/products    one page of the products of the org, by SKU
    POST /crm/products    one new product
    PATCH /crm/products/{id}    the GST rate and the HSN or SAC code of one product

``product_pictures.py`` holds the picture of a product. With the quotes on, each row of
the list has the key ``picture``: the id and the name of the file, or null.

**The product is a Studio object** of the system package ``crm``
(``acb_common.app_manifests.crm_objects``). Each handler calls
``packages_store.ensure_system_package`` first, then the object store
directly, with a ``Viewer`` of the session. So the Studio door, its
``feature:studio`` gate and its ``STUDIO_ORGS`` switch are not in the path. A
CRM member with no Studio feature reads and adds products.

**The gates.** The routes are on the CRM router, so its three dependencies
run first: the kill switch (404), ``feature:crm`` (403) and the access rule
of ``access.py`` (403). Then the route dependency ``flags.require_crm_products``
runs, and an org outside ``CRM_PRODUCTS_ORGS`` gets 404. It runs before
FastAPI checks a query value, and the POST reads its body only in the handler,
so a dark org gets 404 also for a bad request. The Products tab calls the GET and the PATCH.

**Mirror mode.** Zoho owns the products of a Mirror org: the sync mirrors its
``Products`` module. So the POST calls ``core.assert_writable`` with
``core.CATALOG_PRODUCT`` and ``creating=True``, and a Mirror org gets 409
``mirror_mode_create`` with no row. The GET works in each mode. No route deletes
a product.

**The tax fields (CRX 10f-3, task 7511).** The PATCH changes ``gst_rate`` and
``hsn_sac`` only, because a quote needs both. It is dark behind ``CRM_QUOTES_ORGS``
(``flags.require_crm_quotes``). A quote that exists keeps its own rate and code. The
body names the ``updated_at`` that the member read, so a change in between is 409
``product_changed``, and it holds the product of now. A Mirror org gets 409, as for the POST.

**Tenancy (R5).** The org is the bound session of the request, and the
member is ``user.email``. No body key and no query names either. Each
statement runs in the one ``tenant_session``, so RLS binds it.

**The checks.** The body takes the five keys of the object and no other.
An HSN or SAC code that is not 4, 6 or 8 digits is 422 before any session.
An org at a cap of the Studio store (the hot fields, the objects) gets 409
``catalog_no_room`` with the cap, because a retry cannot help.
The store checks each value (``studio_fields``) and the rule ``one_sku``: a
second product with the same SKU is 409 ``sku_taken``. The visibility is
the CRM rule: each member who passes the gates reads each product
(D-CRM-3). The object declares no row rule.

Fences: ``tests/unit/test_crm_product_owner.py`` and
``tests/unit/test_crm_product_r8.py`` (R8).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger, studio_query
from acb_common.app_manifests import crm_objects
from acb_common.studio_access import Viewer
from acb_common.studio_fields import FieldError, RecordError
from acb_common.studio_rules import ConstraintViolation, RuleViolation
from fastapi import Depends, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from gateway.routes.crm import flags
from gateway.routes.crm.core import (
    CATALOG_PRODUCT,
    _tenant_session,
    assert_writable,
    current_tenant,
    router,
)
from gateway.studio import files_store, objects_store, packages_store
from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic_core import to_jsonable_python

_log = get_logger("gateway.crm.products")

#: The keys of a product, in the order of the object.
PRODUCT_KEYS: tuple[str, ...] = ("sku", "name", "hsn_sac", "gst_rate", "unit")

#: The rule of the object that keeps a SKU unique in the org.
UNIQUE_SKU_RULE = "one_sku"

HSN_SAC_TEXT = crm_objects.HSN_SAC_TEXT
GST_RATE_TEXT = crm_objects.GST_RATE_TEXT
SKU_TAKEN_TEXT = "Another product of your organization has this SKU."
NO_PRODUCT_TEXT = "No product of your organization has this id."
CHANGED_TEXT = "Somebody changed this product a moment ago. Check its values, then save again."
NO_CHANGE_TEXT = "Send the GST rate, the HSN or SAC code, or both."
BUSY_TEXT = "The catalog is busy. Try again in a moment."
NOT_READY_TEXT = "The catalog is not ready. Try again in a moment."
NO_ROOM_TEXT = "The catalog has no room in your organization. {cap}"
#: OI-6b-5a. The field key of the picture of a product in ``studio_record_files``. It is no
#: field of the object, so no record write and no form of the object reaches it.
PICTURE_KEY = "picture"
#: The longest search text of the products list (CRX 10f-1).
MAX_SEARCH_CHARS = 64
#: The largest body of a new product, in bytes.
MAX_BODY_BYTES = 16 * 1024


class ProductIn(BaseModel):
    """The body of a new product. ``hsn_sac`` is the code only: the route
    adds the code system of the field."""

    model_config = ConfigDict(extra="forbid")

    sku: str
    name: str
    hsn_sac: str | None = None
    gst_rate: str | None = None
    unit: str | None = None


class ProductTaxIn(BaseModel):
    """The tax fields of a product that change. A null clears a field."""

    model_config = ConfigDict(extra="forbid")

    updated_at: datetime
    hsn_sac: str | None = None
    gst_rate: str | None = None


def _viewer(user: UserContext) -> Viewer:
    """The member of the session. A caller with no member address reads and
    writes no product."""
    try:
        return Viewer(str(user.email or ""))
    except ValueError:
        raise HTTPException(status_code=403, detail="Forbidden") from None


def _refused(status: int, code: str, message: str, field: str | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={
        "code": code, "message": message, "field": field})


def _store_error(exc: Exception) -> HTTPException:
    """The answer to a refusal of the store. A fault that it does not know
    stays a fault (500). ``StoreBusy`` comes before ``ObjectStoreError``,
    because it is a subclass of it."""
    if isinstance(exc, objects_store.StoreBusy):
        return HTTPException(status_code=503, detail={"code": "store_busy", "message": BUSY_TEXT},
                             headers={"Retry-After": "2"})
    if isinstance(exc, objects_store.ObjectsOutOfSync):
        full = next((p for p in exc.problems if p.budget), None)
        if full is not None:
            # A cap of the store. A retry cannot pass it, so the answer is 409.
            _log.warning("crm.products.no_room", problem=full.kind, object=full.object)
            return _refused(409, "catalog_no_room", NO_ROOM_TEXT.format(cap=full.message))
        _log.warning("crm.products.not_ready",
                     problems=[p.kind for p in exc.problems][:10])
        return HTTPException(status_code=503, detail={
            "code": "catalog_not_ready", "message": NOT_READY_TEXT})
    if isinstance(exc, packages_store.PackageStoreError):
        _log.warning("crm.products.not_ready", problems=["package_store"])
        return HTTPException(status_code=503, detail={
            "code": "catalog_not_ready", "message": NOT_READY_TEXT})
    if isinstance(exc, FieldError):
        return _refused(422, "field_invalid", exc.message, exc.field)
    if isinstance(exc, ConstraintViolation) and exc.rule == UNIQUE_SKU_RULE:
        return _refused(409, "sku_taken", SKU_TAKEN_TEXT, "sku")
    if isinstance(exc, RuleViolation):
        return _refused(422, "rule_refused", exc.message)
    if isinstance(exc, RecordError):
        return _refused(422, "record_invalid", str(exc))
    if isinstance(exc, studio_query.QueryError):
        status = 503 if exc.code == studio_query.TIMEOUT else 422
        return _refused(status, exc.code, exc.message, exc.field)
    if isinstance(exc, objects_store.OrgCapReached):
        return _refused(422, "org_cap_reached", str(exc))
    if isinstance(exc, objects_store.AccessDenied):
        return HTTPException(status_code=403, detail="Forbidden")
    if isinstance(exc, objects_store.ObjectStoreError):
        return _refused(422, "record_invalid", "The store refused this product.")
    raise exc


#: The refusals that :func:`_store_error` maps.
_REFUSALS = (objects_store.ObjectStoreError, packages_store.PackageStoreError, FieldError,
             RuleViolation, RecordError, studio_query.QueryError)


async def _product_object(db: Any) -> tuple[str, objects_store.StudioObject]:
    """The anchor row of the system package ``crm`` and its ``product``
    object, in the bound org. The first call of an org makes both."""
    package = await packages_store.ensure_system_package(db, crm_objects.PACKAGE)
    obj = await objects_store.get_object_by_name(db, crm_objects.PRODUCT, package_id=package.id)
    if obj is None:
        raise HTTPException(status_code=503, detail={
            "code": "catalog_not_ready", "message": NOT_READY_TEXT})
    return package.id, obj


def product_out(record: objects_store.Record) -> dict[str, Any]:
    """One product as the routes answer it. ``hsn_sac`` is the code only."""
    data = record.data
    coded = data.get("hsn_sac")
    return {
        "id": record.id,
        "sku": data.get("sku"),
        "name": data.get("name"),
        "hsn_sac": coded.get("code") if isinstance(coded, dict) else None,
        "gst_rate": data.get("gst_rate"),
        "unit": data.get("unit"),
        "created_by": record.created_by,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


def picture_out(file: files_store.ShownFile | None) -> dict[str, str] | None:
    """The picture of a product as the routes name it, or None. No bytes."""
    return None if file is None else {"id": file.id, "name": file.name}


def _coded(code: str) -> dict[str, str]:
    """The stored value of an HSN or SAC code, or 422."""
    if not crm_objects.hsn_sac_ok(code):
        raise _refused(422, "hsn_sac_invalid", HSN_SAC_TEXT, "hsn_sac")
    return {"system": crm_objects.HSN_SAC_SYSTEM, "code": code}


def product_data(body: ProductIn) -> dict[str, Any]:
    """The record data of *body*. The HSN or SAC code gets its code system.
    Raises 422 for a code that is not 4, 6 or 8 digits."""
    data: dict[str, Any] = {"sku": body.sku, "name": body.name}
    if body.hsn_sac is not None:
        data["hsn_sac"] = _coded(body.hsn_sac)
    for key in ("gst_rate", "unit"):
        value = getattr(body, key)
        if value is not None:
            data[key] = value
    return data


async def _read_body[Body: BaseModel](request: Request, model: type[Body]) -> Body:
    """The body, read after the gates. A body past :data:`MAX_BODY_BYTES` is 413. A
    body that is not UTF-8 JSON, or not the shape of *model*, is 422 in the shape of
    FastAPI, with no input."""
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="The body is too large.")
    try:
        return model.model_validate(json.loads(raw or b"null"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        # A body that is not UTF-8 is bad JSON too: the same 422, never a 500.
        raise RequestValidationError([{"type": "json_invalid", "loc": ("body",),
                                       "msg": "The body is not JSON."}]) from None
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_input=False, include_url=False)) from None


@router.get("/products", dependencies=[Depends(flags.require_crm_products)])
async def list_products(
    limit: int | None = Query(default=None, ge=1),
    offset: int | None = Query(default=None, ge=0),
    q: str | None = Query(default=None, max_length=MAX_SEARCH_CHARS),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One page of the products of the caller's org, by SKU.

    *q* (CRX 10f-1) keeps the products whose SKU holds that text, in any
    case. The SKU is the one hot field, so the search reads its index. An
    empty *q*, or none, gives each product, as before."""
    viewer = _viewer(user)
    wanted = (q or "").strip()
    found = [{"field": "sku", "op": "contains", "value": wanted}] if wanted else None
    try:
        async with _tenant_session() as db:
            pid, obj = await _product_object(db)
            page = await objects_store.query_records(
                db, package_id=pid, object_id=obj.id, viewer=viewer, filter=found,
                sort={"field": "sku", "dir": "asc"}, limit=limit, offset=offset)
            # OI-6b-5a: which products have a picture. Dark with the quotes, no bytes.
            pictures = None
            if page is not None and flags.quotes_allowed(user.organization_id):
                pictures = await files_store.field_files(
                    db, package_id=pid, object_id=obj.id, field_key=PICTURE_KEY,
                    record_ids=[r.id for r in page.records])
    except _REFUSALS as exc:
        raise _store_error(exc) from None
    if page is None:
        raise HTTPException(status_code=503, detail={
            "code": "catalog_not_ready", "message": NOT_READY_TEXT})
    rows = [product_out(r) for r in page.records]
    if pictures is not None:
        for row in rows:
            row["picture"] = picture_out(pictures.get(row["id"]))
    return {"products": rows, "total": page.total,
            "total_at_least": page.total_at_least, "offset": page.offset, "limit": page.limit}


@router.post("/products", status_code=201,
             dependencies=[Depends(flags.require_crm_products)])
async def create_product(
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Add one product to the catalog of the caller's org. A Mirror org gets
    409 ``mirror_mode_create``: Zoho owns its products."""
    viewer = _viewer(user)
    data = product_data(await _read_body(request, ProductIn))
    try:
        async with _tenant_session() as db:
            record = await add_product(db, viewer, data)
    except _REFUSALS as exc:
        raise _store_error(exc) from None
    return product_out(record)


@router.patch("/products/{product_id}", dependencies=[
    Depends(flags.require_crm_products), Depends(flags.require_crm_quotes)])
async def change_product_tax(
    product_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Set or clear the GST rate and the HSN or SAC code of one product. No quote
    changes: each line keeps the rate and the code of its day."""
    viewer = _viewer(user)
    body = await _read_body(request, ProductTaxIn)
    sent = body.model_fields_set - {"updated_at"}
    if not sent:
        raise _refused(422, "nothing_to_change", NO_CHANGE_TEXT)
    changes: dict[str, Any] = {}
    if "gst_rate" in sent:
        if body.gst_rate is not None and body.gst_rate not in crm_objects.GST_RATES:
            raise _refused(422, "gst_rate_invalid", GST_RATE_TEXT, "gst_rate")
        changes["gst_rate"] = body.gst_rate
    if "hsn_sac" in sent:
        changes["hsn_sac"] = None if body.hsn_sac is None else _coded(body.hsn_sac)
    missing = _refused(404, "product_not_found", NO_PRODUCT_TEXT)
    try:
        rid = str(uuid.UUID(product_id))
    except ValueError:
        raise missing from None
    try:
        async with _tenant_session() as db:
            # The mode first, FOR SHARE, so a switch to Native waits for this write.
            await assert_writable(db, current_tenant(), CATALOG_PRODUCT, changes, creating=True)
            pid, obj = await _product_object(db)
            try:
                found = await objects_store.lock_record(
                    db, obj.id, rid, package_id=pid, viewer=viewer, updated_at=body.updated_at)
            except objects_store.RecordChanged:
                # The values of now go along, so the form shows what it would replace.
                now = await objects_store.get_record(
                    db, obj.id, rid, package_id=pid, viewer=viewer)
                if now is None:
                    raise missing from None
                raise HTTPException(status_code=409, detail=to_jsonable_python({
                    "code": "product_changed", "message": CHANGED_TEXT,
                    "product": product_out(now)})) from None
            if found is None:
                raise missing
            done = await objects_store.update_record(
                db, viewer.email, obj.id, rid, changes, package_id=pid, viewer=viewer)
            if done is None:
                raise missing
    except _REFUSALS as exc:
        raise _store_error(exc) from None
    _log.info("crm.products.tax_changed", record_id=rid, keys=sorted(sent))
    return product_out(done)


async def add_product(db: Any, viewer: Viewer, data: dict[str, Any]) -> objects_store.Record:
    """Add one product, in the open session *db* (bound to the org). The one
    write path of a product: the route and the opening-stock loader (OPM-1d)
    both call it, so each check runs for both. *data* comes from
    :func:`product_data`. It raises the refusals that :func:`_store_error` maps."""
    # The mode first, FOR SHARE, so a switch to Native waits for this write.
    await assert_writable(db, current_tenant(), CATALOG_PRODUCT, data, creating=True)
    pid, obj = await _product_object(db)
    record = await objects_store.create_record(
        db, viewer.email, obj.id, data, package_id=pid, viewer=viewer)
    if record is None:
        raise HTTPException(status_code=503, detail={
            "code": "catalog_not_ready", "message": NOT_READY_TEXT})
    _log.info("crm.products.created", record_id=record.id)
    return record


async def read_products(db: Any, viewer: Viewer) -> list[objects_store.Record]:
    """Each product of the bound org, page by page, by SKU. The loader reads
    the catalog with it (OPM-1d)."""
    pid, obj = await _product_object(db)
    out: list[objects_store.Record] = []
    while True:
        page = await objects_store.query_records(
            db, package_id=pid, object_id=obj.id, viewer=viewer,
            sort={"field": "sku", "dir": "asc"}, limit=100, offset=len(out))
        if page is None:
            raise HTTPException(status_code=503, detail={
                "code": "catalog_not_ready", "message": NOT_READY_TEXT})
        out.extend(page.records)
        if len(page.records) < 100:
            return out
