"""CRM · the picture of a catalog product (OI-6b-5a, task 7496).

Spec: ``project-docs/specs/organization_identity.md`` §4a, OI-6b.

    PUT    /crm/products/{id}/picture    add or replace the picture: {picture: {id, name}}
    GET    /crm/products/{id}/picture    its bytes, a PNG or a JPEG
    DELETE /crm/products/{id}/picture    take it out: {picture: null}

**The gates** are those of the GST fields of a product (``products.py``): the products and
the quotes of the org (404), then a member of the CRM. A Mirror org gets 409 on a write,
because Zoho owns its products. A dark org gets 404 before the body is read.

**What is stored is what the confined child wrote, never what came in.** The body and the
child are those of ``form_pictures.py``: at most 5 MB, a PNG or a JPEG by its bytes, and no
EXIF or GPS block. The result is at most :data:`SIDE` pixels long and :data:`MOST` bytes.
No database session is open while the child runs.

**One product has one picture, and the last write wins.** The row is in
``studio_record_files``, with the field key :data:`products.PICTURE_KEY`. The write holds
the record lock, puts the new row and deletes the old one in one transaction. The bytes
count against the storage of the org, and the delete of the product takes the row.

**Tenancy (R5).** The org is the bound session of the request. No body key names it.

Fences: ``tests/unit/test_crm_product_pictures.py`` and
``tests/unit/test_crm_product_r8.py`` (R8).
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.app_manifests import crm_objects
from acb_common.studio_access import Viewer
from fastapi import Depends, HTTPException, Request, Response
from gateway.file_headers import type_guard
from gateway.routes.crm import flags, form_pictures, products
from gateway.routes.crm.core import (
    CATALOG_PRODUCT,
    _tenant_session,
    assert_writable,
    current_tenant,
    router,
)
from gateway.studio import files_store, objects_store, packages_store

_log = get_logger("gateway.crm.product_pictures")

#: The longest side of a stored picture in pixels, and its most bytes. A quote of 100
#: products prints 100 of them, so they are small.
SIDE = 256
MOST = 32 * 1024

NO_PICTURE_TEXT = "This product has no picture."

_GATE = [Depends(flags.require_crm_products), Depends(flags.require_crm_quotes)]


def _missing() -> HTTPException:
    return products._refused(404, "product_not_found", products.NO_PRODUCT_TEXT)


def _record_id(raw: str) -> str:
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        raise _missing() from None


async def _held(db: Any, viewer: Viewer, rid: str) -> tuple[dict[str, str], objects_store.Record]:
    """The place of the files of the product *rid*, and its record, or 404."""
    pid, obj = await products._product_object(db)
    found = await objects_store.get_record(db, obj.id, rid, package_id=pid, viewer=viewer)
    if found is None:
        raise _missing()
    return {"package_id": pid, "object_id": obj.id}, found


async def pictures_of(db: Any, ids: Collection[str]) -> dict[str, bytes]:
    """The picture of each product of *ids* that has one, by the id of the product, in the
    bound org (OI-6b-5b). The PDF of a quote calls it. It takes no lock and writes
    nothing, so it never holds a turn of the renderer."""
    package = await packages_store.read_system_package(db, crm_objects.PACKAGE)
    if package is None or not ids:
        return {}
    obj = await objects_store.get_object_by_name(db, crm_objects.PRODUCT, package_id=package.id)
    if obj is None:
        return {}
    found = await files_store.field_bytes(
        db, package_id=package.id, object_id=obj.id, field_key=products.PICTURE_KEY,
        record_ids=sorted(ids))
    return {key: data for key, (_mime, data) in found.items()}


async def _lock(db: Any, viewer: Viewer, rid: str) -> dict[str, str]:
    """:func:`_held`, with the record locked for a write. The last write wins, so a change
    between the read and the lock is no refusal. The first try holds the org lock to the
    end of the transaction, so the second one always reads the row of now."""
    for last in (False, True):
        place, found = await _held(db, viewer, rid)
        try:
            locked = await objects_store.lock_record(
                db, place["object_id"], rid, package_id=place["package_id"], viewer=viewer,
                updated_at=found.updated_at)
        except objects_store.RecordChanged:
            if last:
                raise
            continue
        if locked is None:
            raise _missing()
        return place
    raise _missing()


async def _writable(db: Any) -> None:
    """409 for a Mirror org. The mode first, FOR SHARE, as each write of a product."""
    await assert_writable(db, current_tenant(), CATALOG_PRODUCT, None, creating=True)


@router.put("/products/{product_id}/picture", dependencies=_GATE)
async def set_product_picture(product_id: str, request: Request,
                              user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Add the picture of one product, or replace it."""
    from gateway.routes.studio.files import ORG_FILE_BYTES, QUOTA_TEXT, STORAGE_QUOTA

    viewer, rid = products._viewer(user), _record_id(product_id)
    try:
        async with _tenant_session() as db:
            await _writable(db)
            await _held(db, viewer, rid)
        # No session is open while the child runs.
        data, name = await form_pictures.read_upload(request)
        made = await form_pictures.make(data, str(current_tenant()), side=SIDE, most=MOST)
        mime = form_pictures.mime_of(made.data) or ""
        name = name or ("picture.png" if mime == "image/png" else "picture.jpg")
        async with _tenant_session() as db:
            await _writable(db)
            place = await _lock(db, viewer, rid)
            before, _mine = await files_store.used_bytes(db, viewer.email)
            fid = await files_store.put_file(
                db, viewer.email, **place, record_id=rid, field_key=products.PICTURE_KEY,
                name=name, mime=mime, content=made.data, app_version=None)
            await files_store.drop_replaced(
                db, **place, record_id=rid, field_key=products.PICTURE_KEY, keep_id=fid)
            # After the swap, so the old picture does not count. A refusal rolls both back.
            # An org past its limit can still take a smaller picture.
            used, _mine = await files_store.used_bytes(db, viewer.email)
            if used > max(ORG_FILE_BYTES, before):
                raise products._refused(429, STORAGE_QUOTA, QUOTA_TEXT)
    except products._REFUSALS as exc:
        raise products._store_error(exc) from None
    _log.info("crm.products.picture_set", record_id=rid, bytes=len(made.data))
    return {"picture": {"id": fid, "name": name}}


@router.get("/products/{product_id}/picture", dependencies=_GATE)
async def read_product_picture(product_id: str,
                               user: UserContext = Depends(get_current_user)) -> Response:
    """The bytes of the picture of one product."""
    viewer, rid = products._viewer(user), _record_id(product_id)
    try:
        async with _tenant_session() as db:
            place, _found = await _held(db, viewer, rid)
            file = (await files_store.field_bytes(
                db, **place, field_key=products.PICTURE_KEY, record_ids=[rid])).get(rid)
    except products._REFUSALS as exc:
        raise products._store_error(exc) from None
    if file is None:
        raise products._refused(404, "picture_not_found", NO_PICTURE_TEXT)
    mime, content = file
    return Response(content=content, media_type=mime, headers={
        "Cache-Control": "private, no-store", **type_guard(mime)})


@router.delete("/products/{product_id}/picture", dependencies=_GATE)
async def remove_product_picture(product_id: str,
                                 user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Take the picture of one product out. With no picture, nothing changes."""
    viewer, rid = products._viewer(user), _record_id(product_id)
    try:
        async with _tenant_session() as db:
            await _writable(db)
            place = await _lock(db, viewer, rid)
            gone = await files_store.drop_field_files(
                db, **place, record_id=rid, field_key=products.PICTURE_KEY)
    except products._REFUSALS as exc:
        raise products._store_error(exc) from None
    if gone:
        _log.info("crm.products.picture_removed", record_id=rid)
    return {"picture": None}
