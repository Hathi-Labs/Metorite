"""The picture of a catalog product (OI-6b-5a, task 7496), with no database.

Spec: ``project-docs/specs/organization_identity.md`` §4a. Code:
``gateway/routes/crm/product_pictures.py`` and ``form_pictures.make``. The database half
is ``test_crm_product_r8.py``. All the names here are invented.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from fastapi import HTTPException
from gateway import signature_image
from gateway.routes.crm import flags, form_pictures, product_pictures
from gateway.studio import files_store

from tests.unit.test_crm_form_pictures import _bomb, _jpeg, _png, needs_child

ORG = str(uuid.uuid4())
PID = str(uuid.uuid4())
PATH = f"/crm/products/{PID}/picture"


def _make(data: bytes) -> Any:
    return form_pictures.make(data, ORG, side=product_pictures.SIDE, most=product_pictures.MOST)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Any:
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from acb_common.db import bind_tenant
    from fastapi.testclient import TestClient

    from tests.unit._crm_app import crm_app
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    for name in ("crm_products_orgs", "crm_prices_orgs", "crm_quotes_orgs"):
        monkeypatch.setattr(get_settings(), name, "*", raising=False)
    user = UserContext(email="rep@shop.test", role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:crm", "admin:access:manage"]))

    async def caller() -> Any:
        bind_tenant(ORG)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = caller
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("flag", ["crm_products_orgs", "crm_prices_orgs", "crm_quotes_orgs"])
@pytest.mark.parametrize("method", ["PUT", "GET", "DELETE"])
def test_a_dark_org_gets_404_before_the_body(client, monkeypatch, flag: str, method: str) -> None:
    """Mutation: take ``require_crm_quotes`` off one route -> red."""
    async def read(_request: Any) -> Any:
        raise AssertionError("a dark org had its body read")

    monkeypatch.setattr(form_pictures, "read_upload", read)
    monkeypatch.setattr(get_settings(), flag, "", raising=False)
    assert client.request(method, PATH, content=b"nope").status_code == 404


@pytest.mark.parametrize("method", ["PUT", "GET", "DELETE"])
def test_a_bad_id_is_404(client, method: str) -> None:
    got = client.request(method, "/crm/products/nope/picture")
    assert (got.status_code, got.json()["detail"]["code"]) == (404, "product_not_found")


def test_the_gates_are_those_of_the_gst_fields() -> None:
    from gateway.routes.crm.core import router

    def gates(path: str, method: str) -> list[Any]:
        found = [r for r in router.routes if r.path == path and method in r.methods]
        assert len(found) == 1
        return [d.dependency for d in found[0].dependencies]

    want = gates("/crm/products/{product_id}", "PATCH")
    assert flags.require_crm_products in want and flags.require_crm_quotes in want
    for method in ("PUT", "GET", "DELETE"):
        assert gates("/crm/products/{product_id}/picture", method) == want, method


async def test_the_child_gets_the_small_size_and_a_page_keeps_its_own(monkeypatch) -> None:
    """Mutation: leave *side* or *most* out of the call of the child -> red."""
    sent: list[dict[str, Any]] = []

    async def run_worker(_kind: str, _data: bytes, **extra: Any) -> Any:
        sent.append(extra)
        return None, True

    monkeypatch.setattr(signature_image, "run_worker", run_worker)
    for work in (_make(_png(9, 9)), form_pictures.make(_png(9, 9), ORG)):
        with pytest.raises(HTTPException):
            await work
    assert [(s["capture_side"], s["max_output_bytes"], s["max_bytes"]) for s in sent] == [
        (256, 32 * 1024, 5 * 1024 * 1024), (1280, 180 * 1024, 5 * 1024 * 1024)]


@pytest.mark.parametrize("over", [{"width": 257}, {"height": 257}, {
    "data": base64.b64encode(b"\xff\xd8\xff" + b"x" * 32 * 1024).decode()}])
async def test_an_answer_past_the_small_size_is_refused(monkeypatch, over: dict[str, Any]) -> None:
    """The parent trusts no field of the child. Mutation: check against the page size -> red."""
    async def run_worker(_kind: str, _data: bytes, **_extra: Any) -> Any:
        return b"", False

    answer = {"width": 200, "height": 100, "data": base64.b64encode(_jpeg(20, 10)).decode()}
    monkeypatch.setattr(signature_image, "run_worker", run_worker)
    monkeypatch.setattr(signature_image, "read_answer", lambda *_a, **_k: ("ok", {**answer, **over}))
    with pytest.raises(HTTPException) as exc:
        await _make(_png(9, 9))
    assert exc.value.detail["code"] == "picture_invalid"
    monkeypatch.setattr(signature_image, "read_answer", lambda *_a, **_k: ("ok", answer))
    assert (await _make(_png(9, 9))).width == 200, "non-vacuity"


@needs_child
async def test_the_real_child_makes_a_small_upright_picture_with_no_place() -> None:
    from PIL import Image

    photo = _jpeg(1600, 1200, orientation=6, gps=True)
    assert b"PhoneMaker" in photo
    made = await _make(photo)
    assert (made.width, made.height) == (192, 256)
    assert len(made.data) <= product_pictures.MOST
    assert b"PhoneMaker" not in made.data and b"Exif" not in made.data
    assert len(Image.open(io.BytesIO(made.data)).getexif()) == 0


@needs_child
async def test_a_photo_of_noise_still_gets_under_the_cap() -> None:
    """An opaque picture becomes a JPEG, so a photo with much detail is no refusal."""
    import pymupdf

    noise = pymupdf.Pixmap(pymupdf.csRGB, 900, 900, os.urandom(900 * 900 * 3), 0).tobytes("png")
    assert len((await _make(noise)).data) <= product_pictures.MOST


@needs_child
@pytest.mark.parametrize("data", [
    b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"GIF89a" + b"\0" * 64,
    b"RIFF\x24\0\0\0WEBPVP8 " + b"\0" * 64, b"%PDF-1.7\n", _jpeg(300, 200)[:30],
    b"\x89PNG\r\n\x1a\n<svg/>", _bomb(30000, 30000)],
    ids=["svg", "gif", "webp", "pdf", "cut", "lying", "bomb"])
async def test_each_other_file_is_refused(data: bytes) -> None:
    with pytest.raises(HTTPException) as exc:
        await _make(data)
    assert (exc.value.status_code, exc.value.detail["code"]) == (422, "picture_invalid")


async def test_a_file_past_5_mb_is_413() -> None:
    with pytest.raises(HTTPException) as exc:
        await _make(b"\xff\xd8\xff" + b"\0" * form_pictures.UPLOAD_MAX)
    assert exc.value.status_code == 413


def test_the_bulk_read_takes_no_bytes_and_no_record_runs_no_statement() -> None:
    """The list of products reads it, so it must stay light."""
    sql = files_store._FIELD_FILES_SQL
    assert "content" not in sql and "released_at IS NULL" in sql
    assert "source = 'render'" in files_store._FIELD_BYTES_SQL, "an upload holds no bytes here"
    place = {"package_id": PID, "object_id": PID, "field_key": "picture"}
    no_db = SimpleNamespace()
    assert asyncio.run(files_store.field_files(no_db, **place, record_ids=[])) == {}
    for bad in (["nope"], [PID] * 1001):
        with pytest.raises(files_store.FileStoreError):
            asyncio.run(files_store.field_files(no_db, **place, record_ids=bad))


def test_the_picture_is_no_field_of_the_product() -> None:
    """A field would let a form and a plain record write reach the file."""
    from acb_common.app_manifests import crm_objects
    from gateway.routes.crm import products

    assert products.PICTURE_KEY not in json.dumps(crm_objects.PRODUCT_OBJECT, default=str)
