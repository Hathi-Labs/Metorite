"""R8 — the pictures of a landing page (CRM-FORMS WF-4, slice LP-3, task 5900).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-4 build notes".
Code: ``gateway/routes/crm/form_pictures.py``, ``form_landing.py`` and ``forms.py``.
Migration 702 (found by CONTENT in ``test_crm_form_pictures.py``).

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real ``/crm`` router
and the real door routes, with two orgs:

1. An upload makes one row of the org of the session. The same bytes make no
   second row, and the same bytes in another org make a row of that org.
2. Tenancy: the id of a picture of org A is 422 for org B, and a page of org B
   that holds it all the same, by hand, draws nothing.
3. A picture that is gone never breaks a page, and never stops another save.
4. The shelf: 100 pictures, the sweep, and 409 ``pictures_full``.
5. A save keeps a part that this release does not know, and adds none.
6. A dark org is 404, a mirror org is 409, and a website frame has no picture.
7. The CHECKs of the table.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_form_landing_r8 import (  # noqa: F401 — a fixture
    _draft,
    _patch,
    _stored,
    lp,
)
from tests.unit.test_crm_forms_r8 import _admin, _call, _code, _exec, _q, _rep, _set_mode
from tests.unit.test_crm_public_form_r8 import _door, _form, ns  # noqa: F401 — a fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_capture_image import _jpeg, needs_child

FORM = {"kind": "form"}
JPEG = b"\xff\xd8\xff\xe0" + b"j" * 60


def _part(picture: str, **over: Any) -> dict[str, Any]:
    return {"kind": "picture", "id": picture, "alt": "The printer", **over}


def _page(*ids: str) -> dict[str, Any]:
    return {"parts": [*(_part(i) for i in ids), FORM]}


def _src(data: bytes = JPEG) -> str:
    return f"data:image/jpeg;base64,{base64.b64encode(data).decode()}"


@pytest.fixture
def pics(lp, monkeypatch):  # noqa: F811 — a fixture
    """The landing suite with an empty shelf and a child that gives the bytes
    back. One test below runs the real child."""
    from gateway.routes.crm import form_pictures

    async def make(data: bytes, _org: str) -> Any:
        return form_pictures.Made(data, 64, 48)

    def empty() -> None:
        _exec(lp, "DELETE FROM crm_form_pictures WHERE organization_id IN "
                  "(CAST(:a AS uuid), CAST(:b AS uuid))", a=lp.org_a, b=lp.org_b)

    monkeypatch.setattr(form_pictures, "make", make)
    monkeypatch.setattr(form_pictures, "CACHE", form_pictures._Cache())
    empty()
    yield lp
    empty()


async def _add(p: Any, org: str, data: bytes = JPEG, name: str | None = None) -> Any:
    return await _call(p, _rep(org), "POST", "/forms/pictures", {
        "data": base64.b64encode(data).decode(), **({"name": name} if name else {})})


async def _added(p: Any, org: str, data: bytes = JPEG) -> str:
    res = await _add(p, org, data)
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def _rows(p: Any, org: str | None = None) -> list[Any]:
    return _q(p, "SELECT CAST(id AS text) AS id, CAST(organization_id AS text) AS org, sha256, data, "
                 "width, height, name, uploaded_at FROM crm_form_pictures "
                 "WHERE CAST(:o AS uuid) IS NULL OR organization_id = CAST(:o AS uuid) "
                 "ORDER BY uploaded_at, id", o=org)


def _fill(p: Any, org: str, n: int, *, hours: int = 0) -> list[str]:
    """*n* rows of *org* that are *hours* old."""
    rows = _q_exec(p, "INSERT INTO crm_form_pictures (organization_id, sha256, data, width, height, "
                      "uploaded_at) SELECT CAST(:o AS uuid), "
                      "encode(sha256(convert_to(CAST(:k AS text) || g, 'UTF8')), 'hex'), :d, 1, 1, "
                      "now() - make_interval(hours => :h) FROM generate_series(1, :n) g "
                      "RETURNING CAST(id AS text) AS id",
                   o=org, k=uuid.uuid4().hex, d=JPEG, h=hours, n=n)
    return [r.id for r in rows]


def _q_exec(p: Any, sql: str, **params: Any) -> list[Any]:
    from sqlalchemy import text

    with p.admin_engine.begin() as c:
        return list(c.execute(text(sql), params).all())


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_pictures_r8.py" in r8_lists.must_run()


@_DB_GATE
class TestTheUpload:

    async def test_one_row_for_the_same_bytes(self, pics) -> None:
        first = await _added(pics, pics.org_a)
        _exec(pics, "UPDATE crm_form_pictures SET uploaded_at = now() - interval '3 days'")
        assert await _added(pics, pics.org_a) == first
        [row] = _rows(pics)
        assert (row.id, row.org, bytes(row.data)) == (first, str(pics.org_a), JPEG)
        assert row.sha256 == hashlib.sha256(JPEG).hexdigest()
        young = "SELECT id FROM crm_form_pictures WHERE uploaded_at > now() - interval '1 hour'"
        assert len(_q(pics, young)) == 1, "an upload makes the row young again"
        # The same bytes in another org are another picture.
        theirs = await _added(pics, pics.org_b)
        assert theirs != first
        assert {(r.id, r.org) for r in _rows(pics)} == {(first, str(pics.org_a)),
                                                        (theirs, str(pics.org_b))}

    async def test_the_name_of_the_file_stays_with_the_picture(self, pics) -> None:
        """A member of the org reads it, and nobody else. The newest name of the
        same bytes holds, and an upload with no name keeps the one that is there."""
        res = await _add(pics, pics.org_a, name="../x/\u202ephoto\n1.jpg")
        assert (res.status_code, res.json()["name"]) == (201, "photo 1.jpg")
        one = res.json()["id"]
        assert (await _add(pics, pics.org_a)).json()["name"] == "photo 1.jpg"
        assert (await _add(pics, pics.org_a, name="new.jpg")).json() == {**res.json(), "name": "new.jpg"}
        two = await _added(pics, pics.org_a, JPEG + b"2")
        path = f"/forms/pictures?ids={one},{two},{uuid.uuid4()}"
        got = (await _call(pics, _rep(pics.org_a), "GET", path)).json()
        assert sorted(got["items"], key=lambda i: i["id"] == two) == [
            {"id": one, "name": "new.jpg"}, {"id": two, "name": None}]
        assert (await _call(pics, _rep(pics.org_b), "GET", path)).json() == {"items": []}
        form = await _form(pics, pics.org_a, landing=_page(one))
        page = (await _door(pics, "GET", f"/f/{form['token']}")).text
        assert _src() in page and "new.jpg" not in page

    async def test_the_org_comes_from_the_session(self, pics) -> None:
        body = {"data": base64.b64encode(JPEG).decode()}
        for extra in ({"organization_id": str(pics.org_b)}, {"org": str(pics.org_b)}):
            res = await _call(pics, _rep(pics.org_a), "POST", "/forms/pictures", {**body, **extra})
            assert (res.status_code, _code(res)) == (422, "picture_invalid")
        res = await _call(pics, _rep(pics.org_a), "POST",
                          f"/forms/pictures?organization_id={pics.org_b}", body)
        assert res.status_code == 201
        assert [r.org for r in _rows(pics)] == [str(pics.org_a)]

    async def test_a_dark_org_is_404_and_a_mirror_org_is_409(self, pics, monkeypatch) -> None:
        _set_mode(pics, pics.org_a, "mirror")
        assert (await _add(pics, pics.org_a)).status_code == 409
        _set_mode(pics, pics.org_a, "native")
        monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", str(pics.org_b), raising=False)
        assert (await _add(pics, pics.org_a)).status_code == 404
        assert _rows(pics) == []
        assert (await _add(pics, pics.org_b)).status_code == 201

    async def test_the_checks_of_the_table(self, pics) -> None:
        good = {"o": pics.org_a, "s": "a" * 64, "d": JPEG, "w": 10, "h": 10, "n": None}
        sql = ("INSERT INTO crm_form_pictures (organization_id, sha256, data, width, height, name) "
               "VALUES (CAST(:o AS uuid), :s, :d, :w, :h, :n)")
        for bad in ({"s": "A" * 64}, {"s": "a" * 63}, {"d": b""}, {"d": b"x" * (180 * 1024 + 1)},
                    {"w": 0}, {"h": 1281}, {"n": ""}, {"n": "x" * 121}):
            with pytest.raises(DBAPIError):
                _exec(pics, sql, **{**good, **bad})
        _exec(pics, sql, **{**good, "d": b"x" * (180 * 1024), "w": 1280, "h": 1280, "n": "\U0001f600" * 120})
        with pytest.raises(DBAPIError):
            _exec(pics, sql, **good)  # the same hash twice


@_DB_GATE
class TestThePage:

    async def test_a_picture_goes_live(self, pics) -> None:
        one = await _added(pics, pics.org_a)
        page = {"parts": [_part(one, caption="The NL-1200"), {"kind": "text", "text": "Words."}, FORM]}
        form = await _form(pics, pics.org_a, landing=page)
        assert form["landing"] == page
        res = await _door(pics, "GET", f"/f/{form['token']}")
        assert res.status_code == 200 and f'src="{_src()}" alt="The printer"' in res.text
        assert "The NL-1200" in res.text
        assert "img-src data:" in res.headers["content-security-policy"]
        frame = await _door(pics, "GET", f"/f/{form['token']}?embed=1")
        assert "<img" not in frame.text
        assert "img-src" not in frame.headers["content-security-policy"]
        # The preview of the stored form, and of a draft, show it too.
        for method, path, body in (("GET", f"/forms/{form['id']}/preview", None),
                                   ("POST", "/forms/preview", {"name": "A", "landing": page})):
            res = await _call(pics, _rep(pics.org_a), method, path, body)
            assert res.status_code == 200 and _src() in res.text, path
            assert "img-src data:" in res.headers["content-security-policy"]

    async def test_a_picture_of_org_a_is_nothing_in_org_b(self, pics) -> None:
        """Mutation: no RLS on the table and no org in a statement -> red."""
        mine = await _added(pics, pics.org_a)
        other = await _form(pics, pics.org_b)
        for res in (await _draft(pics, pics.org_b, landing=_page(mine)),
                    await _patch(pics, other, _admin(pics.org_b), landing=_page(mine)),
                    await _draft(pics, pics.org_b, landing=_page(str(uuid.uuid4())))):
            assert (res.status_code, _code(res)) == (422, "unknown_picture"), res.text
        # A draft preview draws nothing of it.
        res = await _call(pics, _rep(pics.org_b), "POST", "/forms/preview", {"landing": _page(mine)})
        assert res.status_code == 200 and "<img" not in res.text
        # A hand that writes the id into the page of org B gets nothing either,
        # also when this process holds the bytes of org A.
        own = await _form(pics, pics.org_a, landing=_page(mine))
        assert _src() in (await _door(pics, "GET", f"/f/{own['token']}")).text
        _exec(pics, "UPDATE crm_forms SET landing = CAST(:d AS jsonb) WHERE id = CAST(:f AS uuid)",
              d=json.dumps(_page(mine)), f=other["id"])
        res = await _door(pics, "GET", f"/f/{other['token']}")
        assert res.status_code == 200 and "<img" not in res.text and '<form id="form"' in res.text
        assert "img-src" not in res.headers["content-security-policy"]

    async def test_the_table_alone_keeps_the_orgs_apart(self, pics) -> None:
        """Each statement of the module names the org, so a test of a route
        cannot see the policy. This one reads the table as the app role, with
        no org in the statement. Mutation: no RLS on the table -> red."""
        from sqlalchemy import create_engine, text

        mine, theirs = await _added(pics, pics.org_a), await _added(pics, pics.org_b)
        eng = create_engine(pics.app_url, future=True)
        rows = "SELECT CAST(id AS text) FROM crm_form_pictures"
        try:
            for org, want in ((pics.org_b, [theirs]), (pics.org_a, [mine]), (uuid.uuid4(), [])):
                with eng.connect() as c, c.begin():
                    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": str(org)})
                    assert list(c.execute(text(rows)).scalars()) == want
                    gone = c.execute(text("DELETE FROM crm_form_pictures WHERE id = CAST(:i AS uuid)"),
                                     {"i": mine if want != [mine] else theirs})
                    changed = c.execute(text("UPDATE crm_form_pictures SET name = 'x' "
                                             "WHERE id = CAST(:i AS uuid)"),
                                        {"i": mine if want != [mine] else theirs})
                    assert (gone.rowcount, changed.rowcount) == (0, 0)
            with eng.connect() as c, c.begin():
                assert list(c.execute(text(rows)).scalars()) == [], "no bound company"
            # A row of org A is refused under org B.
            with eng.connect() as c, c.begin():
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": str(pics.org_b)})
                with pytest.raises(DBAPIError, match="row-level security"):
                    c.execute(text("INSERT INTO crm_form_pictures (organization_id, sha256, data, "
                                   "width, height) VALUES (CAST(:o AS uuid), repeat('b', 64), "
                                   "decode('ffd8ff', 'hex'), 1, 1)"), {"o": str(pics.org_a)})
        finally:
            eng.dispose()
        assert {r.id for r in _rows(pics)} == {mine, theirs}

    async def test_a_picture_that_is_gone_breaks_nothing(self, pics) -> None:
        """The page shows without it, at the next view. A save of another key
        passes, and a save of the page as it is passes too."""
        one, two = await _added(pics, pics.org_a), await _added(pics, pics.org_a, JPEG + b"2")
        form = await _form(pics, pics.org_a, landing=_page(one, two))
        assert (await _door(pics, "GET", f"/f/{form['token']}")).text.count("<img") == 2
        _exec(pics, "DELETE FROM crm_form_pictures WHERE id = CAST(:i AS uuid)", i=one)
        assert (await _door(pics, "GET", f"/f/{form['token']}")).text.count("<img") == 1
        _exec(pics, "DELETE FROM crm_form_pictures")
        res = await _door(pics, "GET", f"/f/{form['token']}")
        assert res.status_code == 200 and "<img" not in res.text and '<form id="form"' in res.text
        assert "img-src" not in res.headers["content-security-policy"]
        for change in ({"name": "Two"}, {"landing": _page(two, one)}):
            res = await _patch(pics, form, **change)
            assert res.status_code == 200, res.text
        assert _stored(pics, form) == _page(two, one)
        # A picture that comes back as new is checked as new.
        assert (await _patch(pics, form, landing=_page(one))).status_code == 200
        res = await _patch(pics, form, landing=_page(two))
        assert (res.status_code, _code(res)) == (422, "unknown_picture"), res.text

    @needs_child
    async def test_the_real_child_the_row_and_the_page(self, lp, monkeypatch) -> None:  # noqa: F811
        photo = _jpeg(900, 600, orientation=6, gps=True)
        assert b"PhoneMaker" in photo
        res = await _add(lp, lp.org_a, photo)
        assert res.status_code == 201, res.text
        made = res.json()
        assert (made["width"], made["height"]) == (600, 900)
        [row] = [r for r in _rows(lp, lp.org_a) if r.id == made["id"]]
        data = bytes(row.data)
        assert len(data) == made["bytes"] and data.startswith(b"\xff\xd8\xff")
        assert b"PhoneMaker" not in data and b"Exif" not in data
        form = await _form(lp, lp.org_a, landing=_page(made["id"]))
        assert _src(data) in (await _door(lp, "GET", f"/f/{form['token']}")).text
        _exec(lp, "DELETE FROM crm_form_pictures WHERE organization_id = CAST(:o AS uuid)", o=lp.org_a)


@_DB_GATE
class TestTheShelf:

    async def test_a_full_shelf_drops_what_no_form_uses(self, pics) -> None:
        """Mutations: no cap -> 101 rows -> red. A sweep with no look at the
        forms, or with no age -> a row that is in use, or young, is gone -> red."""
        org = pics.org_a
        old = _fill(pics, org, 98, hours=13)
        young = _fill(pics, org, 1)
        theirs = _fill(pics, pics.org_b, 3, hours=99)
        draft, live, gone = old[0], old[1], old[2]
        await _draft(pics, org, landing=_page(draft))
        await _form(pics, org, landing=_page(live))
        deleted = (await _draft(pics, org, landing=_page(gone))).json()
        _exec(pics, "UPDATE crm_forms SET deleted_at = now() WHERE id = CAST(:f AS uuid)",
              f=deleted["id"])
        hundredth = await _added(pics, org, JPEG + b"100")
        assert len(_rows(pics, org)) == 100, "a shelf with room sweeps nothing"
        last = await _added(pics, org, JPEG + b"101")
        assert {r.id for r in _rows(pics, org)} == {draft, live, *young, hundredth, last}
        assert {r.id for r in _rows(pics, pics.org_b)} == set(theirs), "only its own shelf"

    async def test_a_shelf_with_no_room_says_so(self, pics) -> None:
        first = await _added(pics, pics.org_a)
        _fill(pics, pics.org_a, 99)
        res = await _add(pics, pics.org_a, JPEG + b"new")
        assert (res.status_code, _code(res)) == (409, "pictures_full")
        assert "100 pictures" in res.json()["detail"]["message"]
        assert len(_rows(pics, pics.org_a)) == 100
        # A picture can be on the screen of a member, unsaved, for a day of work.
        _exec(pics, "UPDATE crm_form_pictures SET uploaded_at = now() - interval '719 minutes' "
                    "WHERE id <> CAST(:i AS uuid)", i=first)
        assert (await _add(pics, pics.org_a, JPEG + b"new")).status_code == 409
        # A picture that the org holds is still there to use, and another org has room.
        assert await _added(pics, pics.org_a) == first
        assert (await _add(pics, pics.org_b)).status_code == 201
        _exec(pics, "UPDATE crm_form_pictures SET uploaded_at = now() - interval '721 minutes' "
                    "WHERE id <> CAST(:i AS uuid)", i=first)
        new = await _added(pics, pics.org_a, JPEG + b"new")
        assert {r.id for r in _rows(pics, pics.org_a)} == {first, new}


LATER = {"kind": "video", "id": "x", "nested": {"a": [1]}}


@_DB_GATE
class TestAPartOfALaterRelease:
    """An old editor and an old chat never delete what they do not know."""

    async def test_a_save_keeps_it_and_adds_none(self, pics) -> None:
        form = (await _draft(pics, pics.org_a, landing=_page())).json()
        page = {"parts": [{"kind": "text", "text": "One"}, LATER, FORM]}
        _exec(pics, "UPDATE crm_forms SET landing = CAST(:d AS jsonb) WHERE id = CAST(:f AS uuid)",
              d=json.dumps(page), f=form["id"])
        rep, path = _rep(pics.org_a), f"/forms/{form['id']}"
        assert (await _call(pics, rep, "GET", path)).json()["landing"] == page
        res = await _patch(pics, form, rep, name="Two")
        assert (res.status_code, res.json()["landing"]) == (200, page) and _stored(pics, form) == page
        # The client gives the parts back in another order, with a new word.
        moved = {"parts": [FORM, LATER, {"kind": "text", "text": "Two"}]}
        res = await _patch(pics, form, rep, landing=moved)
        assert (res.status_code, _stored(pics, form)) == (200, moved), res.text
        # A part that the row does not hold is refused, on a save and on a create.
        for bad in ({**LATER, "id": "y"}, {"kind": "map"}):
            res = await _patch(pics, form, rep, landing={"parts": [FORM, bad]})
            assert res.status_code == 422 and _stored(pics, form) == moved, res.text
            assert (await _draft(pics, pics.org_a, landing={"parts": [FORM, bad]})).status_code == 422
        # A member who takes it out, takes it out.
        assert (await _patch(pics, form, rep, landing=_page())).status_code == 200
        assert _stored(pics, form) == _page()
