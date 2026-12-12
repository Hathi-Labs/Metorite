"""CRM-FORMS WF-4, slice LP-3 (task 5900): the pictures of a landing page, hermetic.

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-4 build notes".
Code: ``gateway/routes/crm/form_pictures.py`` and the kind ``picture`` of
``form_landing.py``. The R8 half is ``test_crm_form_pictures_r8.py``. The chat is
in ``test_crm_form_write_tools.py`` (section 16).

Mutations this file catches (R7):

* bytes that did not go through the confined child -> sections 2 and 3;
* a body or a picture past its cap -> ``test_a_large_body_stops_early`` and
  ``test_the_answer_of_the_child_is_not_trusted``;
* a company that waits for the uploads of the next one
  -> ``test_each_org_has_its_turn``;
* a session that is open while the child runs
  -> ``test_no_session_is_open_while_the_child_runs``;
* a picture as an address, or words that reach the page as HTML -> section 4;
* ``img-src`` on a page with no picture
  -> ``test_the_csp_lets_an_image_in_only_for_a_picture``;
* a page over its size -> ``test_the_longest_page_stays_under_its_size``;
* a save that drops a part of a later release -> section 6.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import struct
import uuid
import zlib
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from acb_common import get_settings
from fastapi import HTTPException
from gateway import signature_image
from gateway.routes.crm import (
    form_design,
    form_landing,
    form_page,
    form_pictures,
    form_preview,
    forms,
)
from pydantic import ValidationError

from tests.unit.test_crm_form_landing import (  # noqa: F401 — the fixtures `on` and `world`
    FORM,
    POINTS,
    TEXT,
    _Tags,
    on,
    world,
)
from tests.unit.test_crm_public_form import ORG, ORG_NAME, XSS, _form
from tests.unit.test_studio_capture_image import _jpeg, _png, needs_child

_ROOT = Path(__file__).resolve().parents[2]
ID = "3f2b8c1e-5d4a-4b7e-9c11-0a1b2c3d4e5f"
ID2, ID3 = ID[:-1] + "0", ID[:-1] + "1"
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"j" * 40
PART = {"kind": "picture", "id": ID, "alt": "The printer in a workshop", "caption": "The NL-1200"}


def _pic(data: bytes = JPEG, width: int = 1280, height: int = 853) -> form_pictures.Picture:
    return form_pictures.Picture(form_pictures._src(data) or "", width, height)


def _draw(*parts: Any, pictures: Any = None, config: Any = None, design: Any = None,
          logo: Any = None, fields: Any = (), **over: Any) -> str:
    page = form_landing.Page(form_landing.landing_of({"parts": list(parts)}), ORG_NAME,
                             {ID: _pic()} if pictures is None else pictures)
    return form_page.render_form("Contact us", list(fields), "n0nce", config, landing=page,
                                 logo=logo, design=form_design.design_of(design), **over).decode()


@pytest.fixture(autouse=True)
def _fresh_cache(monkeypatch) -> None:
    monkeypatch.setattr(form_pictures, "CACHE", form_pictures._Cache())


# ── 1. The table and the value ──────────────────────────────────────────────


def test_the_migration_expands_only_and_holds_the_caps_of_the_code() -> None:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "CREATE TABLE IF NOT EXISTS crm_form_pictures" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    sql = hits[0].read_text(encoding="utf-8")
    code = "\n".join(line.split("--")[0] for line in sql.splitlines())
    assert "FORCE  ROW LEVEL SECURITY" in code and "WITH CHECK" in code and "SET lock_timeout" in code
    assert not re.search(r"\b(DROP TABLE|RENAME|DELETE FROM|UPDATE|ALTER COLUMN)\b", code)
    assert f"octet_length(data) BETWEEN 1 AND {form_pictures.PICTURE_MAX}" in code
    assert f"width BETWEEN 1 AND {form_pictures.SIDE_MAX}" in code
    assert f"char_length(name) BETWEEN 1 AND {form_pictures.NAME_MAX}" in code
    assert (form_pictures.UPLOAD_MAX, form_pictures.SHELF_MAX) == (5 * 1024 * 1024, 100)


@pytest.mark.parametrize("bad", [
    {"id": ""}, {"id": "x"}, {"id": "https://evil.test/a.png"}, {"id": None}, {"id": f"{ID}\n"},
    {"id": ID.replace("-", "")}, {"id": f"{ID}' OR 1=1"}, {"alt": ""}, {"alt": " \n"}, {"alt": None},
    {"alt": "x" * 161}, {"caption": "x" * 161}, {"alt": "a\x00b"},
    {"src": "https://evil.test/a.png"}, {"url": "x"}, {"href": "x"}, {"style": "x"}, {"width": 3},
    {"file": "photo.jpg"},
])
def test_the_model_refuses(bad: dict[str, Any]) -> None:
    part = {**PART, **bad}
    with pytest.raises(ValidationError):
        form_landing.Landing.model_validate({"parts": [FORM, part]})
    got = form_landing.landing_of({"parts": [part]})
    assert got == {"parts": [FORM]}, "a stored part is checked again"


def test_a_page_holds_three_pictures() -> None:
    three = [{**PART, "id": i} for i in (ID, ID2, ID3)]
    page = {"parts": [FORM, *three]}
    assert form_landing.stored(form_landing.Landing.model_validate(page)) == page
    with pytest.raises(ValidationError, match="3 pictures"):
        form_landing.Landing.model_validate({"parts": [FORM, *three, PART]})
    assert form_landing.landing_of({"parts": [FORM, *three, PART]}) == page
    assert form_landing.picture_ids(page) == form_landing.picture_ids(json.dumps(page)) == [ID, ID2, ID3]
    upper = form_landing.Landing.model_validate({"parts": [FORM, {**PART, "id": ID.upper()}]})
    assert form_landing.picture_ids(form_landing.stored(upper)) == [ID]
    for none in (None, "", "x", [], {}, {"parts": [3, None, FORM, {"kind": "picture", "id": 3}]}):
        assert form_landing.picture_ids(none) == []


# ── 2. The upload ───────────────────────────────────────────────────────────


@pytest.fixture
def desk(monkeypatch, on):  # noqa: F811
    """A client of the real CRM router as a member, with a fake child, a fake
    shelf and sessions that count."""
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import crm as crm_package

    state = SimpleNamespace(open=0, kept=[], sent=[], timed_out=False, open_in_child=None, fault=None)

    @asynccontextmanager
    async def session():
        state.open += 1
        try:
            yield SimpleNamespace()
        finally:
            state.open -= 1

    async def keep(_db: Any, org: str, made: Any, name: Any) -> Any:
        state.kept.append((org, made, name))
        return SimpleNamespace(id=uuid.UUID(ID), width=made.width, height=made.height, name=name)

    async def run_worker(kind: str, data: bytes, **extra: Any) -> Any:
        state.sent.append((kind, data, extra))
        state.open_in_child = state.open
        if state.fault:
            raise state.fault
        return state.answer, state.timed_out

    async def native(_db: Any) -> None:
        return None

    monkeypatch.setattr(form_pictures, "_tenant_session", session)
    monkeypatch.setattr(form_pictures, "keep", keep)
    monkeypatch.setattr(forms, "_refuse_mirror", native)
    monkeypatch.setattr(signature_image, "run_worker", run_worker)
    user = UserContext(email="rep@shop.test", role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:crm", "admin:access:manage"]))

    async def caller() -> Any:
        bind_tenant(ORG)
        return user

    app = FastAPI()
    app.include_router(crm_package.router)
    app.dependency_overrides[get_current_user] = caller
    client = TestClient(app, raise_server_exceptions=False)

    def post(body: Any) -> Any:
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        return client.post("/crm/forms/pictures", content=raw)

    def ok(**over: Any) -> bytes:
        return json.dumps({"ok": {
            "content_type": "image/jpeg", "width": 640, "height": 480, "dark_share": 0,
            "clear_share": 0, "data": base64.b64encode(JPEG).decode(), "confined": True,
            **over}}).encode()

    state.get = lambda query: client.get(f"/crm/forms/pictures{query}")
    state.post, state.ok, state.answer = post, ok, ok()
    return state


def _b64(data: bytes) -> dict[str, str]:
    return {"data": base64.b64encode(data).decode()}


def _code(res: Any) -> tuple[int, str]:
    return res.status_code, res.json()["detail"]["code"]


def test_a_picture_is_what_the_child_wrote(desk) -> None:
    """Mutation: keep the bytes that came in -> red."""
    res = desk.post({**_b64(PNG), "name": "C:\\photos\\printer.png"})
    assert (res.status_code, res.json()) == (201, {"id": ID, "width": 640, "height": 480,
                                                   "bytes": len(JPEG), "name": "printer.png"})
    ((kind, sent, extra),) = desk.sent
    assert (kind, sent) == ("capture", PNG)
    assert extra == {"max_bytes": 5 * 1024 * 1024, "capture_side": 1280, "max_output_bytes": 180 * 1024}
    ((org, made, name),) = desk.kept
    assert (org, made, name) == (ORG, form_pictures.Made(JPEG, 640, 480), "printer.png")
    assert desk.post(_b64(PNG)).json()["name"] is None


@pytest.mark.parametrize(("given", "name"), [
    ("photo.jpg", "photo.jpg"), ("  my   photo.jpg ", "my photo.jpg"), ("../../etc/photo.jpg", "photo.jpg"),
    ("C:\\a\\b.png", "b.png"), ("a/b\\c.png", "c.png"), ("x\x00\x1b[31m.jpg", "x[31m.jpg"),
    ("two\nlines\u2028here.jpg", "two lines here.jpg"), ("gpj.\u202eevil.jpg", "gpj.evil.jpg"),
    ("a\u200bb\ufeff.jpg", "ab.jpg"), ("\ud800.jpg", ".jpg"), ("", None), ("  ", None), ("a/", None),
    (None, None), (3, None), (["x"], None), ({}, None), ("<b>x</b>.jpg", "b>.jpg"),
    ("na\u0308me.jpg", "n\u00e4me.jpg"),
])
def test_the_name_of_a_file_is_one_short_line(given: Any, name: Any) -> None:
    """It is outside data: a sender can name a file as they like."""
    assert form_pictures.clean_name(given) == name


def test_a_long_name_keeps_its_ending() -> None:
    long = form_pictures.clean_name("x" * 5000 + ".jpeg")
    assert len(form_pictures.clean_name("x" * 500 + ".jpeg")) == form_pictures.NAME_MAX
    assert form_pictures.clean_name("x" * 500 + ".jpeg").endswith("x\u2026.jpeg")
    assert len(long) == form_pictures.NAME_MAX, "a very long one is cut first"
    assert len(form_pictures.clean_name("\U0001f600" * 500)) == form_pictures.NAME_MAX


def test_the_names_of_a_page(desk, monkeypatch) -> None:
    """The org of the session, and only ids. Mutation: a raw id in the query
    -> a 500 -> red."""
    seen: list[Any] = []

    class Db:
        async def execute(self, _sql: Any, params: Any) -> Any:
            seen.append(params)
            return SimpleNamespace(fetchall=lambda: [SimpleNamespace(id=uuid.UUID(ID), name="a.jpg")])

    @asynccontextmanager
    async def session():
        yield Db()

    monkeypatch.setattr(form_pictures, "_tenant_session", session)
    res = desk.get(f"?ids={ID.upper()},x,,{ID2},' OR 1=1&organization_id={uuid.uuid4()}")
    assert (res.status_code, res.json()) == (200, {"items": [{"id": ID, "name": "a.jpg"}]})
    assert seen == [{"org": ORG, "ids": [ID, ID2]}]
    for none in ("", "?ids=", "?ids=x,y"):
        assert desk.get(none).json() == {"items": []}
    assert len(seen) == 1, "with no id there is no read"
    many = ",".join(f"{n:08x}{ID[8:]}" for n in range(20))
    desk.get(f"?ids={many}")
    assert len(seen[-1]["ids"]) == form_pictures.READ_MAX
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "", raising=False)
    assert desk.get(f"?ids={ID}").status_code == 404


def test_no_session_is_open_while_the_child_runs(desk) -> None:
    desk.post(_b64(PNG))
    assert desk.open_in_child == 0 and desk.open == 0


GIF, WEBP = b"GIF89a" + b"g" * 40, b"RIFF\x00\x00\x00\x00WEBP" + b"w" * 40
SVG = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
HEIC, PDF = b"\x00\x00\x00\x18ftypheic" + b"h" * 40, b"%PDF-1.7" + b"p" * 40


@pytest.mark.parametrize("data", [b"", GIF, WEBP, SVG, HEIC, PDF, b"MZ" + b"x" * 40, b"\xff\xd8",
                                  b"hello"])
def test_a_file_that_is_no_png_and_no_jpeg_never_reaches_the_child(desk, data: bytes) -> None:
    assert _code(desk.post(_b64(data))) == (422, "picture_invalid")
    assert desk.sent == [] and desk.kept == []


@pytest.mark.parametrize("body", [
    b"", b"nope", b"[]", b"null", b"3", b"[" * 60000, {}, {"data": 3}, {"data": None},
    {"data": "!!!"}, {"data": "abc"}, {"other": "x"},
    {**_b64(PNG), "url": "https://evil.test/a.png"},
    {"data": "data:image/png;base64," + _b64(PNG)["data"]},
])
def test_a_body_that_is_no_picture_is_refused_and_never_500(desk, body: Any) -> None:
    assert _code(desk.post(body)) == (422, "picture_invalid"), body
    assert desk.sent == []


def test_a_large_body_stops_early(desk) -> None:
    big = b"\xff\xd8\xff" + b"\0" * form_pictures.UPLOAD_MAX
    assert _code(desk.post(_b64(big))) == (413, "picture_too_large")
    assert _code(desk.post(b" " * (form_pictures.BODY_MAX + 1))) == (413, "picture_too_large")
    assert desk.sent == []
    fits = b"\xff\xd8\xff" + b"\0" * (form_pictures.UPLOAD_MAX - 3)
    assert desk.post(_b64(fits)).status_code == 201, "5 MiB goes in"


@pytest.mark.parametrize(("answer", "status", "code"), [
    ({"refused": "pixels"}, 422, "picture_invalid"), ({"refused": "broken"}, 422, "picture_invalid"),
    ({"refused": "too_big"}, 422, "picture_invalid"), ({"refused": "size"}, 413, "picture_too_large"),
    ({"refused": "failed"}, 422, "picture_invalid"), ({"refused": "new"}, 422, "picture_invalid"),
    ({"refused": "unavailable"}, 503, "picture_busy"), (None, 422, "picture_invalid"),
    ("garbage", 422, "picture_invalid"),
])
def test_each_refusal_of_the_child_has_words(desk, answer: Any, status: int, code: str) -> None:
    desk.answer = None if answer is None else json.dumps(answer).encode()
    res = desk.post(_b64(PNG))
    assert _code(res) == (status, code) and desk.kept == []
    words = res.json()["detail"]["message"]
    assert "{" not in words and words.endswith(".")


@pytest.mark.parametrize("over", [
    {"data": base64.b64encode(b"<svg>").decode()}, {"data": "!!"}, {"data": None}, {"data": ""},
    {"data": base64.b64encode(JPEG + b"x" * form_pictures.PICTURE_MAX).decode()},
    {"width": 1281}, {"height": 0}, {"width": True}, {"width": 3.0}, {"height": None},
    {"confined": False}, {"confined": None},
])
def test_the_answer_of_the_child_is_not_trusted(desk, over: dict[str, Any], monkeypatch) -> None:
    """The type comes from the bytes. The word of the child says nothing."""
    monkeypatch.setattr(signature_image.sys, "platform", "linux")
    desk.answer = desk.ok(**over)
    assert desk.post(_b64(PNG)).status_code in (422, 503)
    assert desk.kept == []


def test_a_slow_child_and_a_busy_one(desk) -> None:
    desk.answer, desk.timed_out = None, True
    assert _code(desk.post(_b64(PNG))) == (422, "picture_invalid")
    desk.fault = signature_image.SignatureImageError("x", 503, code="busy")
    assert _code(desk.post(_b64(PNG))) == (503, "picture_busy")


async def test_each_org_has_its_turn(monkeypatch) -> None:
    """One child of the gateway stays free for the other images, and the orgs
    take turns at the rest. So five uploads of one org never hold up the one of
    the next org for longer than one picture. Mutations: all children for
    pictures -> red. First come, first served -> red. An org goes to the end of
    the line when its turn STARTS -> "aabcaba" -> red."""
    assert 1 <= form_pictures.AT_ONCE < signature_image.MAX_CHILDREN
    assert form_pictures.WAIT_S > signature_image.TIMEOUT_S, "one slow picture never costs a turn"
    ran: list[str] = []
    now: list[str] = []
    most = 0

    async def run_worker(_kind: str, data: bytes, **_k: Any) -> Any:
        nonlocal most
        org = data[-1:].decode()
        ran.append(org)
        now.append(org)
        most = max(most, len(now))
        assert now.count(org) == 1
        await asyncio.sleep(0.06)
        now.remove(org)
        return json.dumps({"ok": {
            "content_type": "image/jpeg", "width": 1, "height": 1, "confined": True,
            "data": base64.b64encode(JPEG).decode()}}).encode(), False

    monkeypatch.setattr(signature_image, "run_worker", run_worker)
    await asyncio.gather(*(form_pictures.make(PNG + org.encode(), f"org-{org}") for org in "aaaabbc"))
    # The first runs at once. Each org that came while it ran goes before it.
    assert "".join(ran) == "abcabaa", "in turn, and not in the order of arrival"
    assert most == form_pictures.AT_ONCE
    assert (form_pictures._TURNS.running, dict(form_pictures._TURNS.line)) == (set(), {})
    # Two at a time, in a gateway with more children: an org still has one.
    monkeypatch.setattr(form_pictures, "AT_ONCE", 2)
    most = 0
    await asyncio.gather(*(form_pictures.make(PNG + org.encode(), f"org-{org}") for org in "aaab"))
    assert most == 2
    # An org that waits too long gets words, and it leaves the line.
    monkeypatch.setattr(form_pictures, "AT_ONCE", 1)
    monkeypatch.setattr(form_pictures, "WAIT_S", 0)
    form_pictures._TURNS.running.add("org-x")
    with pytest.raises(HTTPException) as exc:
        await form_pictures.make(PNG + b"a", "org-a")
    assert (exc.value.status_code, exc.value.detail["code"]) == (503, "picture_busy")
    form_pictures._TURNS.give("org-x")
    assert dict(form_pictures._TURNS.line) == {}


@pytest.mark.parametrize("fault", [
    signature_image.SignatureImageError("x", 503, code="busy"), RuntimeError("x"), asyncio.CancelledError()])
async def test_a_turn_always_comes_back(monkeypatch, fault: BaseException) -> None:
    async def run_worker(*_a: Any, **_k: Any) -> Any:
        raise fault

    monkeypatch.setattr(signature_image, "run_worker", run_worker)
    with pytest.raises((HTTPException, RuntimeError, asyncio.CancelledError)):
        await form_pictures.make(PNG, ORG)
    assert (form_pictures._TURNS.running, dict(form_pictures._TURNS.line)) == (set(), {})


def test_a_dark_org_gets_404(desk, monkeypatch) -> None:
    for flag in ("crm_form_landing_orgs", "crm_forms_orgs"):
        with monkeypatch.context() as m:
            m.setattr(get_settings(), flag, "", raising=False)
            assert desk.post(b"nope").status_code == 404, flag
    assert desk.sent == []


def test_the_kit_alone_opens_the_upload(desk, monkeypatch) -> None:
    """WF-3e: the look of a picture needs no landing page."""
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "crm_form_kit_orgs", "*", raising=False)
    assert desk.post(b"nope").status_code == 422


# ── 3. The real child ───────────────────────────────────────────────────────


@needs_child
async def test_the_real_child_takes_the_place_and_the_maker_out() -> None:
    """A phone writes the place and its name into a photo. The page is public."""
    from PIL import Image

    photo = _jpeg(1600, 1200, orientation=6, gps=True)
    assert b"PhoneMaker" in photo
    made = await form_pictures.make(photo, ORG)
    assert (made.width, made.height) == (960, 1280), "upright, and at most 1280"
    assert b"PhoneMaker" not in made.data and b"Exif" not in made.data
    assert len(Image.open(io.BytesIO(made.data)).getexif()) == 0
    # Bytes after the end of the image, such as a script, do not survive.
    tail = await form_pictures.make(_png(40, 30) + b"<script>alert(1)</script>", ORG)
    assert b"script" not in tail.data


@needs_child
async def test_the_real_child_keeps_the_cap() -> None:
    import os

    import pymupdf

    noise = pymupdf.Pixmap(pymupdf.csRGB, 1100, 900, os.urandom(1100 * 900 * 3), 0).tobytes(
        "jpg", jpg_quality=95)
    assert len(noise) > 2 * form_pictures.PICTURE_MAX, "non-vacuity"
    try:
        made = await form_pictures.make(noise, ORG)
    except HTTPException as exc:  # pure noise can be too much at 640 px too
        assert exc.detail["code"] == "picture_invalid"
    else:
        assert len(made.data) <= form_pictures.PICTURE_MAX and max(made.width, made.height) <= 1280


def _bomb(width: int, height: int) -> bytes:
    """A PNG of a few kilobytes that says it is *width* by *height*."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = zlib.compress(b"\x00" * 1_000_000, 9)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", rows) + chunk(b"IEND", b""))


@needs_child
@pytest.mark.parametrize(("width", "height"), [(30000, 30000), (12001, 10), (10000, 4100),
                                               (2**31 - 1, 2**31 - 1)])
async def test_the_real_child_decodes_no_bomb(width: int, height: int) -> None:
    """The size comes from the header, before one pixel is decoded."""
    data = _bomb(width, height)
    assert len(data) < 5000
    with pytest.raises(HTTPException) as exc:
        await form_pictures.make(data, ORG)
    assert (exc.value.status_code, exc.value.detail["code"]) == (422, "picture_invalid")


@needs_child
@pytest.mark.parametrize("cut", [4, 30, 200])
async def test_the_real_child_refuses_a_damaged_picture(cut: int) -> None:
    with pytest.raises(HTTPException) as exc:
        await form_pictures.make(_jpeg(300, 200)[:cut], ORG)
    assert exc.value.detail["code"] == "picture_invalid"


# ── 4. The page ─────────────────────────────────────────────────────────────


def test_a_picture_on_the_page() -> None:
    page = _draw(POINTS, PART, FORM)
    src = form_pictures._src(JPEG)
    assert (f'<figure><img class="l-img" src="{src}" alt="The printer in a workshop" width="1280" '
            'height="853"><figcaption dir="auto">The NL-1200</figcaption></figure>') in page
    assert page.count("<img") == 1 and 'class="l-p l-pic"' in page
    assert re.findall(r'src="([^"]*)"', page) == [src], "no address, and no other source"


def test_a_picture_first_is_beside_the_headline() -> None:
    page = _draw(PART, TEXT, FORM, config={"t": {}})
    hero = page.split('<section class="l-hero', 1)[1].split("</section>", 1)[0]
    assert hero.startswith(" l-with l-show") and '<figure class="l-shot"><img' in hero
    assert 'class="l-cta" href="#form"' in hero, "the button stays, because the form is below"
    assert page.count("<img") == 1
    # A picture that is gone leaves the plain top, and no empty frame.
    gone = _draw(PART, TEXT, FORM, pictures={})
    assert 'class="l-hero"' in gone and "<figure" not in gone and "<img" not in gone


def test_a_picture_that_is_gone_never_breaks_the_page() -> None:
    page = _draw(POINTS, PART, {**PART, "id": ID2}, FORM, pictures={ID2: _pic(PNG, 10, 20)})
    assert page.count("<img") == 1 and 'width="10" height="20"' in page
    none = _draw(POINTS, PART, FORM, pictures={})
    assert "<img" not in none and 'l-pic"' not in none and '<form id="form"' in none


def test_hostile_words_of_a_picture_are_words() -> None:
    bad = {**PART, "alt": XSS[:160], "caption": '"><script>x</script>'}
    seen = _Tags(_draw(bad, {**bad, "id": ID2}, FORM, pictures={ID: _pic(), ID2: _pic(PNG)}))
    calm = _Tags(_draw(PART, {**PART, "id": ID2}, FORM, pictures={ID: _pic(), ID2: _pic(PNG)}))
    assert seen.tags == calm.tags and len(seen.attrs) == len(calm.attrs)
    assert not [n for _t, n, _v in seen.attrs if n.startswith("on")]
    for _tag, name, value in seen.attrs:
        assert name != "src" or value.startswith(("data:image/jpeg;base64,", "data:image/png;base64,"))


def test_the_source_of_a_picture_comes_from_its_bytes() -> None:
    assert form_pictures._src(PNG).startswith("data:image/png;base64,")
    assert form_pictures._src(JPEG).startswith("data:image/jpeg;base64,")
    for bad in (b"", GIF, SVG, b"<html>", WEBP):
        assert form_pictures._src(bad) is None


@pytest.fixture
def shelf(monkeypatch) -> dict[str, Any]:
    """The pictures that a page finds."""
    held: dict[str, Any] = {ID: _pic()}

    async def read(_db: Any, org: Any, landing: Any) -> dict[str, Any]:
        return {i: held[i] for i in form_landing.picture_ids(landing) if i in held} if org == ORG else {}

    monkeypatch.setattr(form_pictures, "read", read)
    return held


def test_the_csp_lets_an_image_in_only_for_a_picture(world, on, shelf) -> None:  # noqa: F811
    def get(landing: Any, query: str = "", **keys: Any) -> Any:
        return world.client.get(f"/f/{world.add(_form(landing=landing, **keys))}{query}")

    page = {"parts": [PART, FORM]}
    res = get(page)
    assert "<img" in res.text and "img-src data:" in res.headers["content-security-policy"]
    plain = get({"parts": [TEXT, FORM]}).headers["content-security-policy"]
    assert "img-src" not in plain
    nonce = re.compile(r"nonce-[^']+")
    assert nonce.sub("N", res.headers["content-security-policy"]).replace("; img-src data:", "") == (
        nonce.sub("N", plain))
    for none in (get(page, "?embed=1"), get(page, status="closed"), get(page, status="paused")):
        assert "<img" not in none.text and "img-src" not in none.headers["content-security-policy"]
    shelf.clear()
    res = get(page)
    assert res.status_code == 200 and "<img" not in res.text
    assert "img-src" not in res.headers["content-security-policy"]


async def test_the_preview_shows_a_picture(on) -> None:  # noqa: F811
    raw = {"name": "A", "landing": {"parts": [PART, FORM]}}
    page = form_preview.draft_page(raw, ORG_NAME, "n", None, ORG, {ID: _pic()}).decode()
    assert "<img" in page and "<script" not in page
    meta = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page).group(1)
    assert "img-src data:" in meta
    for image in (True, False):
        res = form_preview._preview_answer(b"x", "n", image=image)
        assert ("img-src data:" in res.headers["content-security-policy"]) is image
    bare = form_preview.draft_page(raw, ORG_NAME, "n", None, ORG).decode()
    assert "<img" not in bare and "img-src" not in bare


def test_the_longest_page_stays_under_its_size() -> None:
    """Three full pictures, the largest logo, the longest words and many
    questions. The logo leaves first, and then the last picture. Mutation: drop
    the loop -> red."""
    full = JPEG[:3] + b"\0" * (form_pictures.PICTURE_MAX - 3)
    pictures = {i: _pic(full) for i in (ID, ID2, ID3)}
    parts = [{**PART, "id": i} for i in (ID, ID2, ID3)]
    logo = form_design.Logo("data:image/png;base64," + "A" * (form_design.LOGO_MAX_BYTES * 4 // 3), ORG_NAME)
    few = [{"key": "a", "label": "Email", "type": "email"}]
    page = _draw(*parts, FORM, pictures=pictures, logo=logo, fields=few, config={"t": {}})
    assert len(page) <= form_landing.PAGE_MAX == 750 * 1024
    assert page.count("<img") == 3 and 'class="l-org"' in page, "the name stands for the logo"
    small = _draw(*parts[:1], FORM, pictures=pictures, logo=logo, fields=few)
    assert small.count("<img") == 2, "a page with room keeps its logo"
    many = [{"key": f"f{n}", "label": "Q" * 120, "type": "select", "options": ["Country " * 8] * 60}
            for n in range(60)]
    long = {"kind": "questions", "items": [{"question": "q" * 120, "answer": "&" * 600}] * 4}
    page = _draw(*parts, long, long, FORM, pictures=pictures, logo=logo, fields=many, config={"t": {}})
    assert page.count("<img") < 3 and '<form id="form"' in page
    assert len(page) <= form_landing.PAGE_MAX or page.count("<img") == 0


def test_the_last_picture_leaves_first() -> None:
    """Over the size, the logo leaves, and then the last picture of the page,
    one at a time. The order is the one of the page, and not of the rows that
    the read gives. Mutation: drop the first picture -> red. Keep the logo and
    drop a picture -> red."""
    pictures = {i: _pic(JPEG + bytes([n]) + b"\0" * (form_pictures.PICTURE_MAX - 64))
                for n, i in enumerate((ID3, ID, ID2))}
    parts = [{**PART, "id": i, "alt": f"Picture {n}"} for n, i in enumerate((ID, ID2, ID3), start=1)]
    logo = form_design.Logo("data:image/png;base64," + "A" * 4000, ORG_NAME)
    kept = []
    for letters in (0, 60_000, 150_000, 300_000):  # the rest of the page grows
        fields = [{"key": "a", "label": "Q", "type": "select", "options": ["x" * letters]}]
        page = _draw(*parts, FORM, pictures=pictures, logo=logo, fields=fields, config={"t": {}})
        kept.append((bool(re.search(r'class="logo', page)), re.findall(r'alt="(Picture [0-9])"', page)))
    assert kept == [
        (True, ["Picture 1", "Picture 2", "Picture 3"]),
        (False, ["Picture 1", "Picture 2"]),
        (False, ["Picture 1"]),
        (False, []),
    ]


# ── 5. The read of a view ───────────────────────────────────────────────────


class _Db:
    """A database that holds *rows*, and the statements that it got."""

    def __init__(self, rows: list[Any], fail: bool = False) -> None:
        self.rows, self.fail, self.ran = rows, fail, []

    @asynccontextmanager
    async def begin_nested(self):
        yield None

    async def execute(self, sql: Any, params: dict[str, Any]) -> Any:
        if self.fail:
            raise RuntimeError("no database")
        self.ran.append((str(sql), params))
        want = params.get("ids") or params.get("hashes")
        key = "id" if "ids" in params else "sha256"
        found = [r for r in self.rows if str(getattr(r, key)) in want]
        return SimpleNamespace(fetchall=lambda: found)


def _row(i: str = ID, data: bytes = JPEG, sha: str | None = None) -> Any:
    return SimpleNamespace(id=uuid.UUID(i), sha256=sha or f"{i}-sha", data=data, width=64, height=48)


async def test_a_view_reads_the_bytes_once() -> None:
    """Each view reads the hash under RLS, so a deleted row draws nothing. The
    bytes come from the cache. Mutation: no cache -> two reads -> red."""
    db = _Db([_row()])
    page = {"parts": [PART, FORM]}
    for _ in range(3):
        got = await form_pictures.read(db, ORG, page)
        assert got == {ID: form_pictures.Picture(form_pictures._src(JPEG), 64, 48)}
    assert [("data" in sql.split("FROM")[0]) for sql, _p in db.ran] == [False, True, False, False]
    assert all(p["org"] == ORG for _s, p in db.ran)
    db.rows.clear()
    assert await form_pictures.read(db, ORG, page) == {}, "a deleted row"


async def test_the_cache_never_crosses_an_org() -> None:
    """The same hash in another org is read again. Mutation: a key with no org
    -> red."""
    page = {"parts": [PART, FORM]}
    await form_pictures.read(_Db([_row()]), ORG, page)
    other = _Db([_row()])
    await form_pictures.read(other, str(uuid.uuid4()), page)
    assert len(other.ran) == 2


async def test_a_read_never_raises() -> None:
    page = {"parts": [PART, FORM]}
    assert await form_pictures.read(_Db([], fail=True), ORG, page) == {}
    assert await form_pictures.read(SimpleNamespace(), ORG, page) == {}
    assert await form_pictures.read(_Db([_row(data=SVG)]), ORG, page) == {}, "bytes that are no picture"
    for db, org, landing in ((None, None, page), (None, ORG, None), (None, ORG, {"parts": [FORM]})):
        assert await form_pictures.read(db, org, landing) == {}


def test_the_cache_has_a_bound(monkeypatch) -> None:
    monkeypatch.setattr(form_pictures, "CACHE_MAX", 100)
    cache = form_pictures._Cache()
    for n in range(50):
        cache.put(("org", str(n)), "x" * 30)
    assert cache.size == sum(map(len, cache.held.values())) <= 100
    assert list(cache.held) == [("org", "47"), ("org", "48"), ("org", "49")]
    cache.get(("org", "47"))
    cache.put(("org", "new"), "x" * 30)
    assert ("org", "47") in cache.held and ("org", "48") not in cache.held
    cache.put(("org", "new"), "x" * 30)
    assert cache.size == 90, "the same picture counts once"
    cache.put(("org", "huge"), "x" * 500)
    assert cache.size == 0 and not cache.held


# ── 6. A part of a later release ────────────────────────────────────────────

LATER = {"kind": "video", "id": "x", "nested": {"a": [1]}}


def test_a_read_gives_a_part_that_this_release_does_not_know() -> None:
    stored = {"parts": [POINTS, LATER, FORM, {"kind": "map", "at": "y"}]}
    assert form_landing.landing_out(stored) == stored
    assert form_landing.landing_of(stored) == {"parts": [POINTS, FORM]}, "and the page draws none"
    assert form_landing.landing_out(None) is None and form_landing.landing_out({"parts": []}) is None


def test_a_save_carries_only_a_part_that_the_row_holds() -> None:
    stored = {"parts": [POINTS, LATER, FORM]}
    moved = {"parts": [FORM, LATER, POINTS]}
    rest, later = form_landing.set_aside(moved, stored)
    assert rest == {"parts": [FORM, POINTS]} and later == [(1, LATER)]
    page = form_landing.stored(form_landing.Landing.model_validate(rest))
    assert form_landing.put_back(page, later) == moved
    # A member who takes it out, takes it out.
    assert form_landing.set_aside({"parts": [FORM]}, stored) == ({"parts": [FORM]}, [])
    # A new one, or a changed one, meets the model, and the model refuses it.
    for new in ({**LATER, "id": "y"}, {"kind": "map"}):
        rest, later = form_landing.set_aside({"parts": [FORM, new]}, stored)
        assert later == [] and new in rest["parts"]
        with pytest.raises(ValidationError):
            form_landing.Landing.model_validate(rest)
    for odd in (None, 3, "x", [], {"parts": 3}, {"parts": None}):
        assert form_landing.set_aside(odd, stored) == (odd, [])
        assert form_landing.set_aside({"parts": [FORM]}, odd) == ({"parts": [FORM]}, [])


# ── 7. The words ────────────────────────────────────────────────────────────


def test_each_code_of_a_picture_has_words_everywhere() -> None:
    """A code of ``form_pictures.py`` has words in the chat and in the editor."""
    from tests.unit.test_crm_form_write_tools import _M

    source = (_ROOT / "apps/services/gateway/gateway/routes/crm/form_pictures.py").read_text(
        encoding="utf-8")
    codes = set(re.findall(r'"(pictures?_[a-z_]+|unknown_picture)"', source))
    assert codes == {"picture_too_large", "picture_invalid", "picture_busy", "pictures_full",
                     "unknown_picture"}
    editor = (_ROOT / "workbench/control_plane/src/app/crm/lib/forms/formsErrors.ts").read_text(
        encoding="utf-8")
    for code in codes:
        assert code in _M._FORM_CODE_WORDS, code
        assert re.search(rf"^  {code}: ", editor, re.M), code


def test_each_statement_names_the_org() -> None:
    """RLS holds the org, and each statement names it too. A new row takes it
    from the DEFAULT of the table, the bound tenant. Mutation: drop the org of
    one statement -> red, which the R8 tests cannot see behind RLS."""
    statements = {name: sql for name, sql in vars(form_pictures).items()
                  if isinstance(sql, str) and "crm_form_pictures " in sql and name.endswith("_SQL")}
    assert set(statements) == {"_AGAIN_SQL", "_COUNT_SQL", "_SWEEP_SQL", "_KEEP_SQL", "_HELD_SQL",
                               "_HASH_SQL", "_DATA_SQL"}
    for name, sql in statements.items():
        named = "organization_id = CAST(:org AS uuid)" in sql
        assert named is (name != "_KEEP_SQL"), name
    assert "organization_id" not in statements["_KEEP_SQL"]


def test_the_module_of_the_table_is_the_one_that_names_it() -> None:
    """One reader and one writer of ``crm_form_pictures``."""
    gateway = _ROOT / "apps/services/gateway/gateway"
    hits = {p.relative_to(gateway).as_posix() for p in gateway.rglob("*.py")
            if re.search(r"(FROM|INTO|UPDATE) crm_form_pictures", p.read_text(encoding="utf-8"))}
    assert hits == {"routes/crm/form_pictures.py"}
