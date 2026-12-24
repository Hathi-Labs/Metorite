"""R8 — the form store and the member routes of CRM-M10 (CRM-FORMS S2, task 4936).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", its "S2
build notes" and done-when 9 and 10, and the Forms UX rows FX-1, FX-2, FX-14,
FX-15, FX-42, FX-50, FX-51 and FX-56. Code: ``gateway/routes/crm/forms.py``,
``gateway/routes/crm/form_targets.py`` and ``gateway/public_door.py``.
Migration 612 (found by CONTENT, never by number, R1).

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real ``/crm``
router:

1. A member saves a draft, and reads it back. ``textarea`` is stored as
   ``longText``. Company B reads no form of company A, and its id is 404 on
   every route.
2. An admin publishes: the form goes live with a token, and the door row
   holds the hash of that token only. A rotate gives a new token, and the old
   token resolves to no door at once (FX-42).
3. The state machine of the S2 build notes, each answer from each state.
   Pause and close leave the door row live.
4. A member who is not an admin gets 403 ``not_crm_admin`` on publish,
   pause, close and rotate, and nothing changes (FX-51).
5. A Mirror org gets 409 ``mirror_mode_create`` on each write (FX-50).
6. With ``CRM_FORMS_ORGS`` off, every route is 404, also before the 403 and
   the 422. ``GET /crm/mode`` leaves out ``forms``.
7. A delete is soft: the form leaves each read, the submissions stay, and the
   door row closes. A live form gives 409 ``form_live``.
8. A stale ``version`` is 409 ``version_conflict``. A rep cannot move a draft
   that has an answer (409 ``form_live``), and a CRM admin can (WF-2a). The
   moves of a live form are in ``test_crm_form_routing_r8.py``.
9. The save codes: an owner who is no member, a pipeline of company B, a
   stage of another pipeline, a duplicate mapping, an unknown field key, a
   bad field spec, a bad origin, a bad redirect and an unknown target.
10. Publish: a deal form with no pipeline is 422 ``pipeline_not_found`` (S7,
    B2). A required CRM field with no required form field is 422
    ``required_unmapped`` (FX-1).
11. The ``source`` CHECK of the four record tables takes ``form``.
12. A change of origins on a live form writes the door row too.
13. A rep gets 403 ``not_crm_admin`` on a PATCH of a live, paused or closed
    form, and on a delete of a closed form, and nothing changes.
14. A PATCH of a live or paused form, and a resume from paused, run the
    checks of a publish: 422 ``required_unmapped``, and nothing changes.
15. A door row that is gone is 409 ``door_missing``, and the form row does
    not change.
16. The codes and the QR image (CRM-FORMS S6, task 4939): a live and a
    paused form answer with the stored token, a draft is 409
    ``form_not_live``, a closed form is 409 ``form_closed``, an unknown tag
    is 422, the flag off is 404, and an empty forms base is 503.
17. The picklist (FX-6, task 5559): a create or a PATCH with a choice that
    the CRM list has not is 422 ``choice_not_in_list``, and nothing changes.
    A text that names two options is 422 ``choice_ambiguous``. A list that
    changes after the save refuses the publish, the resume and the next
    PATCH, and pause and close still work. The list is the list of the
    caller's org only.
18. The look (WF-1a, task 5891, migration 679): a save, a PATCH and a clear of
    ``design``, the CHECK of the column, the preview of unsaved edits that
    stores nothing, and the logo of the caller's org only.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_FN = "public.public_door_for_token(text)"
TAG = uuid.uuid4().hex[:8]
ADMIN_PERMS = ("feature:crm", "admin:access:manage")


def _app_dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _principal(email: str, org: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, access=build_access(list(perms)),
                       organization_id=org)


def _admin_email(org: str) -> str:
    return f"admin.{org[:8]}.{TAG}@forms-r8.test"


def _rep_email(org: str) -> str:
    return f"rep.{org[:8]}.{TAG}@forms-r8.test"


def _admin(org: str) -> Any:
    return _principal(_admin_email(org), org, *ADMIN_PERMS)


def _rep(org: str) -> Any:
    return _principal(_rep_email(org), org, "feature:crm")


async def _call(p: Any, user: Any, method: str, path: str, body: Any = None) -> Any:
    """One request through the real router, as *user*. The override binds the
    tenant from the user, as ``_with_resolved_access`` does."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://crm.test") as client:
                return await client.request(method, f"/crm{path}", json=body)
    finally:
        release_tenant(scope)


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    """A read as the superuser, so RLS hides nothing."""
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).all())


def _exec(p: Any, sql: str, **params: Any) -> Any:
    with p.admin_engine.begin() as c:
        return c.execute(text(sql), params)


def _set_mode(p: Any, org: str, mode: str) -> None:
    _exec(p, "UPDATE crm_settings SET mode = :m WHERE organization_id = CAST(:o AS uuid)",
          m=mode, o=org)


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The promoted catalog with the CRM and the forms on. Each org is a
    Native CRM that lets every CRM member in, with an admin and a rep as
    active members. Cleaned after each test."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_forms_orgs", "*", raising=False)
    with promoted.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text(
                "INSERT INTO crm_settings (organization_id, mode, access) "
                "VALUES (CAST(:o AS uuid), 'native', 'everyone') "
                "ON CONFLICT (organization_id) DO UPDATE SET mode = 'native', "
                "access = 'everyone'"), {"o": org})
            for email in (_admin_email(org), _rep_email(org)):
                c.execute(text(
                    "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                    "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) "
                    "ON CONFLICT DO NOTHING"), {"e": email, "o": org})
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            o = {"o": org}
            c.execute(text("DELETE FROM crm_form_mails WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM crm_consents WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM crm_form_submissions WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM crm_forms WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM public_doors WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM crm_field_defs WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM crm_pipeline_stages WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM crm_pipelines WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM crm_deal_statuses WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM crm_companies WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM app_user WHERE organization_id = CAST(:o AS uuid) "
                           "AND email LIKE :t"), {**o, "t": f"%.{TAG}@forms-r8.test"})


def _body(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Contact us",
        "fields": [
            {"key": "first_name", "label": "First name", "type": "text", "required": True,
             "maps_to": {"target_id": "lead", "field_key": "first_name"}},
            {"key": "email", "label": "Email", "type": "email", "required": True,
             "placeholder": "you@example.com",
             "maps_to": {"target_id": "lead", "field_key": "email"}},
            {"key": "message", "label": "Message", "type": "textarea"},
        ],
        "allowed_origins": ["https://www.shop.example/"],
        "source_tags": ["website", "stall"],
        # CRM-FORMS S4 (B4): a publish needs the address for privacy requests.
        "privacy_contact": "privacy@shop.example",
    }
    body.update(over)
    return body


async def _draft(p: Any, org: str, **over: Any) -> dict[str, Any]:
    res = await _call(p, _rep(org), "POST", "/forms", _body(**over))
    assert res.status_code == 201, res.text
    return res.json()


async def _live(p: Any, org: str, **over: Any) -> dict[str, Any]:
    form = await _draft(p, org, **over)
    res = await _call(p, _admin(org), "POST", f"/forms/{form['id']}/publish")
    assert res.status_code == 200, res.text
    return res.json()


def _door(p: Any, form_id: str) -> Any:
    rows = _q(p, "SELECT d.id, d.token_hash, d.status, d.kind, d.ref_id, d.allowed_origins "
                 "FROM public_doors d JOIN crm_forms f ON f.door_id = d.id "
                 "WHERE f.id = CAST(:f AS uuid)", f=form_id)
    return rows[0] if rows else None


async def _resolve(p: Any, token: str) -> Any:
    from gateway import public_door

    async with tenant_engine_scope(_app_dsn(p)):
        return await public_door.resolve(token)


def _code(res: Any) -> str | None:
    detail = res.json().get("detail")
    return detail.get("code") if isinstance(detail, dict) else None


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_forms_r8.py" in r8_lists.must_run()


def test_the_migration_is_found_by_content() -> None:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "CREATE TABLE IF NOT EXISTS crm_forms (" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits


# ── 1. A draft, and company B ───────────────────────────────────────────────


@_DB_GATE
class TestTheDraft:

    async def test_a_member_saves_a_draft_and_reads_it_back(self, ns) -> None:
        form = await _draft(ns, ns.org_a)
        assert form["status"] == "draft" and form["version"] == 1
        assert form["token"] is None
        assert form["target"] == "lead"
        assert form["allowed_origins"] == ["https://www.shop.example"]
        assert form["owner_rule"] == {"kind": "member", "email": _rep_email(ns.org_a)}
        assert form["created_by"] == _rep_email(ns.org_a)
        assert form["thank_you"]["kind"] == "message"
        assert [f["type"] for f in form["fields"]] == ["text", "email", "textarea"]
        stored = _q(ns, "SELECT fields FROM crm_forms WHERE id = CAST(:f AS uuid)",
                    f=form["id"])[0].fields
        assert [f["type"] for f in stored] == ["text", "email", "longText"]
        assert stored[1]["placeholder"] == "you@example.com"
        res = await _call(ns, _rep(ns.org_a), "GET", f"/forms/{form['id']}")
        assert res.status_code == 200 and res.json() == form
        listed = await _call(ns, _rep(ns.org_a), "GET", "/forms")
        assert [i["id"] for i in listed.json()["items"]] == [form["id"]]
        assert listed.json()["items"][0]["submissions_7d"] == 0

    async def test_company_b_reads_no_form_of_company_a(self, ns) -> None:
        form = await _live(ns, ns.org_a)
        b, admin_b = _rep(ns.org_b), _admin(ns.org_b)
        listed = await _call(ns, b, "GET", "/forms")
        assert listed.status_code == 200 and listed.json()["items"] == []
        fid = form["id"]
        for user, method, path, body in (
            (b, "GET", f"/forms/{fid}", None),
            (b, "PATCH", f"/forms/{fid}", {"version": 2, "name": "Taken"}),
            (admin_b, "POST", f"/forms/{fid}/publish", None),
            (admin_b, "POST", f"/forms/{fid}/pause", None),
            (admin_b, "POST", f"/forms/{fid}/close", None),
            (admin_b, "POST", f"/forms/{fid}/rotate-token", None),
            (b, "DELETE", f"/forms/{fid}", None),
            (b, "GET", f"/forms/{fid}/submissions", None),
            # CRM-FORMS S6 (task 4939): the codes and the QR image.
            (b, "GET", f"/forms/{fid}/embed", None),
            (b, "GET", f"/forms/{fid}/qr.svg", None),
            (b, "GET", f"/forms/{fid}/qr.svg?tag=website", None),
        ):
            res = await _call(ns, user, method, path, body)
            assert res.status_code == 404, (method, path, res.text)
        row = _q(ns, "SELECT status, version, deleted_at FROM crm_forms "
                     "WHERE id = CAST(:f AS uuid)", f=fid)[0]
        assert (row.status, row.version, row.deleted_at) == ("live", 2, None)

    async def test_a_row_stamped_with_another_org_is_refused(self, ns, app_engine) -> None:  # noqa: F811
        with app_engine.connect() as c, c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.org_a})
            with pytest.raises(DBAPIError):
                c.execute(text(
                    "INSERT INTO crm_forms (organization_id, name, owner_rule, thank_you, "
                    "created_by) VALUES (CAST(:b AS uuid), 'x', "
                    "'{\"kind\":\"member\",\"email\":\"a@b.test\"}'::jsonb, "
                    "'{\"kind\":\"message\",\"text\":\"t\"}'::jsonb, 'a@b.test')"),
                    {"b": ns.org_b})


# ── 2 and 3. Publish, the token, the states ─────────────────────────────────


@_DB_GATE
class TestTheStates:

    async def test_publish_opens_a_door_that_holds_the_hash_only(self, ns) -> None:
        from gateway import public_door

        form = await _live(ns, ns.org_a)
        assert form["status"] == "live" and form["version"] == 2
        token = form["token"]
        assert public_door.TOKEN_RE.match(token)
        door = _door(ns, form["id"])
        assert door.token_hash == public_door.hash_token(token)
        assert (door.status, door.kind, str(door.ref_id)) == ("live", "crm_form", form["id"])
        assert list(door.allowed_origins) == ["https://www.shop.example"]
        assert not _q(ns, "SELECT 1 FROM public_doors WHERE token_hash = :t", t=token)
        found = await _resolve(ns, token)
        assert found is not None and found.organization_id == ns.org_a
        again = await _call(ns, _admin(ns.org_a), "GET", f"/forms/{form['id']}")
        assert again.json()["token"] == token

    async def test_a_rotate_gives_a_new_token_and_the_old_one_dies(self, ns) -> None:
        form = await _live(ns, ns.org_a)
        old = form["token"]
        res = await _call(ns, _admin(ns.org_a), "POST", f"/forms/{form['id']}/rotate-token")
        assert res.status_code == 200, res.text
        new = res.json()["token"]
        assert new != old
        assert await _resolve(ns, old) is None
        assert (await _resolve(ns, new)).ref_id == form["id"]
        got = (await _call(ns, _admin(ns.org_a), "GET", f"/forms/{form['id']}")).json()
        assert got["token"] == new and got["version"] == 3

    async def test_each_action_from_each_state(self, ns) -> None:
        admin = _admin(ns.org_a)
        draft = await _draft(ns, ns.org_a)
        did = draft["id"]
        for act in ("pause", "close", "rotate-token"):
            res = await _call(ns, admin, "POST", f"/forms/{did}/{act}")
            assert (res.status_code, _code(res)) == (409, "form_not_live"), act
        live = (await _call(ns, admin, "POST", f"/forms/{did}/publish")).json()
        same = await _call(ns, admin, "POST", f"/forms/{did}/publish")
        assert same.status_code == 200 and same.json()["version"] == live["version"]
        paused = (await _call(ns, admin, "POST", f"/forms/{did}/pause")).json()
        assert paused["status"] == "paused" and paused["token"] is None
        again = await _call(ns, admin, "POST", f"/forms/{did}/pause")
        assert again.status_code == 200 and again.json()["version"] == paused["version"]
        assert _door(ns, did).status == "live", "pause leaves the door live"
        rotated = await _call(ns, admin, "POST", f"/forms/{did}/rotate-token")
        assert rotated.status_code == 200
        resumed = (await _call(ns, admin, "POST", f"/forms/{did}/publish")).json()
        assert resumed["status"] == "live" and resumed["token"] == rotated.json()["token"]
        closed = (await _call(ns, admin, "POST", f"/forms/{did}/close")).json()
        assert closed["status"] == "closed"
        assert _door(ns, did).status == "live", "close leaves the door live"
        for act in ("publish", "pause", "close", "rotate-token"):
            res = await _call(ns, admin, "POST", f"/forms/{did}/{act}")
            assert (res.status_code, _code(res)) == (409, "form_closed"), act

    async def test_a_paused_form_closes(self, ns) -> None:
        admin = _admin(ns.org_a)
        form = await _live(ns, ns.org_a)
        await _call(ns, admin, "POST", f"/forms/{form['id']}/pause")
        res = await _call(ns, admin, "POST", f"/forms/{form['id']}/close")
        assert res.status_code == 200 and res.json()["status"] == "closed"


# ── 4. Not an admin ─────────────────────────────────────────────────────────


@_DB_GATE
async def test_a_member_who_is_not_admin_gets_403_and_nothing_changes(ns) -> None:
    form = await _live(ns, ns.org_a)
    draft = await _draft(ns, ns.org_a)
    rep = _rep(ns.org_a)
    for fid, act in ((draft["id"], "publish"), (form["id"], "pause"),
                     (form["id"], "close"), (form["id"], "rotate-token")):
        res = await _call(ns, rep, "POST", f"/forms/{fid}/{act}")
        assert res.status_code == 403, (act, res.text)
        assert res.json()["detail"] == {"code": "not_crm_admin", "message": "Ask a CRM admin."}
    rows = {str(r.id): (r.status, r.version, r.token) for r in _q(
        ns, "SELECT id, status, version, token FROM crm_forms WHERE organization_id = "
            "CAST(:o AS uuid)", o=ns.org_a)}
    assert rows[draft["id"]] == ("draft", 1, None)
    assert rows[form["id"]] == ("live", 2, form["token"])


# ── 5. Mirror mode ──────────────────────────────────────────────────────────


@_DB_GATE
async def test_a_mirror_org_gets_409_on_each_write(ns) -> None:
    live = await _live(ns, ns.org_a)
    draft = await _draft(ns, ns.org_a)
    _set_mode(ns, ns.org_a, "mirror")
    admin = _admin(ns.org_a)
    before = _q(ns, "SELECT count(*) AS n FROM crm_forms")[0].n
    for method, path, body in (
        ("POST", "/forms", _body()),
        ("PATCH", f"/forms/{draft['id']}", {"version": 1, "name": "New"}),
        ("POST", f"/forms/{draft['id']}/publish", None),
        ("POST", f"/forms/{live['id']}/pause", None),
        ("POST", f"/forms/{live['id']}/close", None),
        ("POST", f"/forms/{live['id']}/rotate-token", None),
        ("DELETE", f"/forms/{draft['id']}", None),
    ):
        res = await _call(ns, admin, method, path, body)
        assert (res.status_code, _code(res)) == (409, "mirror_mode_create"), (method, path)
    assert _q(ns, "SELECT count(*) AS n FROM crm_forms")[0].n == before
    row = _q(ns, "SELECT status, version FROM crm_forms WHERE id = CAST(:f AS uuid)",
             f=live["id"])[0]
    assert (row.status, row.version) == ("live", 2)
    mode = await _call(ns, admin, "GET", "/mode")
    assert "forms" not in mode.json()
    read = await _call(ns, admin, "GET", "/forms")
    assert read.status_code == 200


# ── 6. The flag off ─────────────────────────────────────────────────────────


@_DB_GATE
async def test_the_flag_off_is_404_on_every_route_before_403_and_422(ns, monkeypatch) -> None:
    form = await _live(ns, ns.org_a)
    on = await _call(ns, _rep(ns.org_a), "GET", "/mode")
    assert on.json()["forms"] is True
    monkeypatch.setattr(get_settings(), "crm_forms_orgs", ns.org_b, raising=False)
    rep = _rep(ns.org_a)
    fid = form["id"]
    for method, path, body in (
        ("GET", "/forms", None),
        ("GET", "/forms?status=nope", None),
        ("GET", "/forms/targets", None),
        ("POST", "/forms", {"bad": True}),
        ("POST", "/forms/preview", {"bad": True}),
        ("GET", f"/forms/{fid}", None),
        ("PATCH", f"/forms/{fid}", {"name": ""}),
        ("POST", f"/forms/{fid}/publish", None),
        ("POST", f"/forms/{fid}/pause", None),
        ("POST", f"/forms/{fid}/close", None),
        ("POST", f"/forms/{fid}/rotate-token", None),
        ("DELETE", f"/forms/{fid}", None),
        ("GET", f"/forms/{fid}/submissions", None),
    ):
        res = await _call(ns, rep, method, path, body)
        assert res.status_code == 404, (method, path, res.text)
    off = await _call(ns, rep, "GET", "/mode")
    assert "forms" not in off.json()
    assert _q(ns, "SELECT status FROM crm_forms WHERE id = CAST(:f AS uuid)", f=fid)[0].status == "live"


# ── 7. The soft delete ──────────────────────────────────────────────────────


@_DB_GATE
async def test_a_delete_is_soft_and_closes_the_door(ns) -> None:
    admin = _admin(ns.org_a)
    form = await _live(ns, ns.org_a)
    fid = form["id"]
    _exec(ns, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome, tag) "
              "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'created', 'stall')", o=ns.org_a, f=fid)
    live = await _call(ns, admin, "DELETE", f"/forms/{fid}")
    assert (live.status_code, _code(live)) == (409, "form_live")
    await _call(ns, admin, "POST", f"/forms/{fid}/close")
    gone = await _call(ns, admin, "DELETE", f"/forms/{fid}")
    assert gone.status_code == 204, gone.text
    for method, path in (("GET", f"/forms/{fid}"), ("GET", f"/forms/{fid}/submissions"),
                         ("DELETE", f"/forms/{fid}")):
        res = await _call(ns, admin, method, path)
        assert res.status_code == 404, (method, path)
    assert (await _call(ns, admin, "GET", "/forms")).json()["items"] == []
    row = _q(ns, "SELECT deleted_at, door_id FROM crm_forms WHERE id = CAST(:f AS uuid)", f=fid)[0]
    assert row.deleted_at is not None
    assert _q(ns, "SELECT status FROM public_doors WHERE id = :d", d=row.door_id)[0].status == "closed"
    assert await _resolve(ns, form["token"]) is None
    assert _q(ns, "SELECT count(*) AS n FROM crm_form_submissions WHERE form_id = "
                  "CAST(:f AS uuid)", f=fid)[0].n == 1


@_DB_GATE
async def test_a_draft_deletes_and_a_hard_delete_with_submissions_is_refused(ns, app_engine) -> None:  # noqa: F811
    draft = await _draft(ns, ns.org_a)
    res = await _call(ns, _rep(ns.org_a), "DELETE", f"/forms/{draft['id']}")
    assert res.status_code == 204
    form = await _draft(ns, ns.org_a)
    _exec(ns, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome) "
              "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'failed')", o=ns.org_a, f=form["id"])
    with app_engine.connect() as c, c.begin():
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.org_a})
        with pytest.raises(DBAPIError):
            c.execute(text("DELETE FROM crm_forms WHERE id = CAST(:f AS uuid)"), {"f": form["id"]})


# ── 8. The version and the target ───────────────────────────────────────────


@_DB_GATE
class TestThePatch:

    async def test_a_stale_version_is_409(self, ns) -> None:
        form = await _draft(ns, ns.org_a)
        rep = _rep(ns.org_a)
        ok = await _call(ns, rep, "PATCH", f"/forms/{form['id']}", {"version": 1, "name": "Demo"})
        assert ok.status_code == 200 and ok.json()["version"] == 2 and ok.json()["name"] == "Demo"
        stale = await _call(ns, rep, "PATCH", f"/forms/{form['id']}", {"version": 1, "name": "X"})
        assert (stale.status_code, _code(stale)) == (409, "version_conflict")
        assert stale.json()["detail"]["version"] == 2
        missing = await _call(ns, rep, "PATCH", f"/forms/{form['id']}", {"name": "X"})
        assert missing.status_code == 422

    async def test_a_rep_cannot_move_a_draft_that_has_an_answer_and_an_admin_can(self, ns) -> None:
        rep = _rep(ns.org_a)
        pipe = _exec(ns, "INSERT INTO crm_pipelines (organization_id, name, kind) VALUES "
                         "(CAST(:o AS uuid), 'Trade show', 'lead') RETURNING id",
                     o=ns.org_a).scalar()
        draft = await _draft(ns, ns.org_a)
        moved = await _call(ns, rep, "PATCH", f"/forms/{draft['id']}",
                            {"version": 1, "lead_pipeline_id": str(pipe)})
        assert moved.status_code == 200, moved.text
        _exec(ns, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome) "
                  "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'created')",
              o=ns.org_a, f=draft["id"])
        res = await _call(ns, rep, "PATCH", f"/forms/{draft['id']}",
                          {"version": 2, "lead_pipeline_id": None})
        assert (res.status_code, _code(res)) == (409, "form_live")
        named = await _call(ns, rep, "PATCH", f"/forms/{draft['id']}", {"version": 2, "name": "Ok"})
        assert named.status_code == 200
        res = await _call(ns, _admin(ns.org_a), "PATCH", f"/forms/{draft['id']}",
                          {"version": 3, "lead_pipeline_id": None})
        assert res.status_code == 200 and res.json()["lead_pipeline_id"] is None
        live = await _live(ns, ns.org_a)
        res = await _call(ns, _admin(ns.org_a), "PATCH", f"/forms/{live['id']}",
                          {"version": live["version"], "target": "deal"})
        assert (res.status_code, _code(res)) == (422, "unknown_field_key"), \
            "the questions still save to a lead, and the live form says so"

    async def test_new_origins_on_a_live_form_reach_the_door(self, ns) -> None:
        live = await _live(ns, ns.org_a)
        res = await _call(ns, _admin(ns.org_a), "PATCH", f"/forms/{live['id']}", {
            "version": live["version"],
            "allowed_origins": ["https://a.example", "https://b.example:8443"]})
        assert res.status_code == 200, res.text
        assert list(_door(ns, live["id"]).allowed_origins) == [
            "https://a.example", "https://b.example:8443"]

    async def test_a_removed_member_leaves_the_form_as_it_is(self, ns) -> None:
        """FX-56: ``created_by`` is text."""
        form = await _draft(ns, ns.org_a)
        _exec(ns, "DELETE FROM app_user WHERE email = :e", e=_rep_email(ns.org_a))
        res = await _call(ns, _admin(ns.org_a), "GET", f"/forms/{form['id']}")
        assert res.status_code == 200 and res.json()["created_by"] == _rep_email(ns.org_a)


# ── 9. The save codes ───────────────────────────────────────────────────────


@_DB_GATE
class TestTheSaveCodes:

    async def _code_of(self, ns: Any, **over: Any) -> tuple[int, str | None]:
        res = await _call(ns, _rep(ns.org_a), "POST", "/forms", _body(**over))
        return res.status_code, _code(res)

    async def test_an_owner_who_is_no_member_of_this_org(self, ns) -> None:
        assert await self._code_of(ns, owner_rule={"kind": "member", "email": "nobody@x.test"}) \
            == (422, "owner_not_member")
        other = {"kind": "round_robin",
                 "emails": [_admin_email(ns.org_a), _rep_email(ns.org_b)]}
        assert await self._code_of(ns, owner_rule=other) == (422, "owner_not_member")
        both = {"kind": "round_robin", "emails": [_admin_email(ns.org_a), _rep_email(ns.org_a)]}
        assert (await self._code_of(ns, owner_rule=both))[0] == 201

    async def test_a_pipeline_of_company_b_and_a_stage_of_another_pipeline(self, ns) -> None:
        def deal_pipe(org: str) -> tuple[str, str]:
            pipe = _exec(ns, "INSERT INTO crm_pipelines (organization_id, name) VALUES "
                             "(CAST(:o AS uuid), 'Sales') RETURNING id", o=org).scalar()
            stage = _exec(ns, "INSERT INTO crm_deal_statuses (organization_id, name, position, "
                              "type) VALUES (CAST(:o AS uuid), :n, 0, 'open') RETURNING id",
                          o=org, n=f"Qualify {uuid.uuid4().hex[:6]}").scalar()
            _exec(ns, "INSERT INTO crm_pipeline_stages (organization_id, pipeline_id, status_id) "
                      "VALUES (CAST(:o AS uuid), :pipe, :s)", o=org, pipe=pipe, s=stage)
            return str(pipe), str(stage)

        pipe_a, stage_a = deal_pipe(ns.org_a)
        pipe_a2, stage_a2 = deal_pipe(ns.org_a)
        pipe_b, _ = deal_pipe(ns.org_b)
        deal = {"target": "deal", "fields": []}
        assert await self._code_of(ns, **deal, deal_pipeline_id=pipe_b) \
            == (422, "pipeline_not_found")
        assert await self._code_of(ns, lead_pipeline_id=pipe_a) == (422, "pipeline_not_found")
        assert await self._code_of(ns, **deal, deal_pipeline_id=pipe_a, deal_stage_id=stage_a2) \
            == (422, "stage_not_in_pipeline")
        assert await self._code_of(ns, **deal, deal_stage_id=stage_a) \
            == (422, "stage_not_in_pipeline")
        ok = await _call(ns, _rep(ns.org_a), "POST", "/forms",
                         _body(**deal, deal_pipeline_id=pipe_a, deal_stage_id=stage_a))
        assert ok.status_code == 201, ok.text
        assert (ok.json()["deal_pipeline_id"], ok.json()["deal_stage_id"]) == (pipe_a, stage_a)
        assert pipe_a2

    async def test_the_field_codes(self, ns) -> None:
        email = {"key": "email", "label": "Email", "type": "email",
                 "maps_to": {"target_id": "lead", "field_key": "email"}}
        twice = {**email, "key": "email2"}
        assert await self._code_of(ns, fields=[email, twice]) == (422, "duplicate_mapping")
        nowhere = {**email, "maps_to": {"target_id": "lead", "field_key": "custom.nope"}}
        assert await self._code_of(ns, fields=[nowhere]) == (422, "unknown_field_key")
        wrong_target = {**email, "maps_to": {"target_id": "deal", "field_key": "contact.email"}}
        assert await self._code_of(ns, fields=[wrong_target]) == (422, "unknown_field_key")
        no_options = {"key": "plan", "label": "Plan", "type": "select"}
        res = await _call(ns, _rep(ns.org_a), "POST", "/forms", _body(fields=[no_options]))
        assert _code(res) == "invalid_field_spec"
        assert res.json()["detail"]["problems"][0]["field"] == 0
        wrong_type = {**email, "type": "number"}
        assert await self._code_of(ns, fields=[wrong_type]) == (422, "invalid_field_spec")
        same_key = {"key": "a", "label": "A", "type": "text"}
        assert await self._code_of(ns, fields=[same_key, same_key]) == (422, "invalid_field_spec")

    async def test_the_origin_redirect_and_target_codes(self, ns) -> None:
        for bad in ("http://shop.example", "https://*.shop.example", "https://shop.example/x",
                    "shop.example", "https://u@shop.example"):
            assert await self._code_of(ns, allowed_origins=[bad]) == (422, "bad_origin"), bad
        assert await self._code_of(ns, thank_you={"kind": "redirect", "url": "http://x.example"}) \
            == (422, "bad_redirect")
        assert await self._code_of(ns, target="ticket", fields=[]) == (422, "unknown_target")
        good = {"kind": "redirect", "url": "https://shop.example/thanks"}
        assert (await self._code_of(ns, thank_you=good))[0] == 201

    async def test_the_targets_name_a_custom_field_of_this_org_only(self, ns) -> None:
        _exec(ns, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source) "
                  "VALUES (CAST(:o AS uuid), 'lead', 'budget', 'Budget', 'number', 'metorite')",
              o=ns.org_a)
        a = (await _call(ns, _rep(ns.org_a), "GET", "/forms/targets")).json()["items"]
        b = (await _call(ns, _rep(ns.org_b), "GET", "/forms/targets")).json()["items"]
        lead_a = next(t for t in a if t["target_id"] == "lead")
        lead_b = next(t for t in b if t["target_id"] == "lead")
        assert {"field_key": "custom.budget", "label": "Budget", "types": ["number"],
                "required": False} in lead_a["fields"]
        assert not any(f["field_key"] == "custom.budget" for f in lead_b["fields"])
        assert [t["target_id"] for t in a] == ["lead", "deal"]


# ── 10. Publish checks ──────────────────────────────────────────────────────


@_DB_GATE
async def test_publish_refuses_a_deal_form_and_a_required_field_with_no_form_field(ns) -> None:
    admin = _admin(ns.org_a)
    deal = await _draft(ns, ns.org_a, target="deal", fields=[])
    res = await _call(ns, admin, "POST", f"/forms/{deal['id']}/publish")
    # S7 (task 4940, B2): a deal form needs its pipeline before it goes live.
    assert (res.status_code, _code(res)) == (422, "pipeline_not_found")
    _exec(ns, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source, "
              "required) VALUES (CAST(:o AS uuid), 'lead', 'city', 'City', 'text', 'metorite', "
              "true)", o=ns.org_a)
    form = await _draft(ns, ns.org_a)
    res = await _call(ns, admin, "POST", f"/forms/{form['id']}/publish")
    assert (res.status_code, _code(res)) == (422, "required_unmapped")
    assert res.json()["detail"]["fields"] == ["custom.city"]
    assert _door(ns, form["id"]) is None
    city = {"key": "city", "label": "City", "type": "text", "required": True,
            "maps_to": {"target_id": "lead", "field_key": "custom.city"}}
    fixed = await _call(ns, _rep(ns.org_a), "PATCH", f"/forms/{form['id']}",
                        {"version": 1, "fields": [*_body()["fields"], city]})
    assert fixed.status_code == 200, fixed.text
    res = await _call(ns, admin, "POST", f"/forms/{form['id']}/publish")
    assert res.status_code == 200 and res.json()["status"] == "live"


# ── 13. The admin rule of a form that is not a draft ────────────────────────


def _row(p: Any, form_id: str) -> tuple[Any, ...]:
    r = _q(p, "SELECT status, version, name, fields, allowed_origins, thank_you, owner_rule, "
              "daily_cap, closes_at, deleted_at FROM crm_forms WHERE id = CAST(:f AS uuid)",
           f=form_id)[0]
    return tuple(r)


@_DB_GATE
async def test_a_rep_cannot_change_or_delete_a_form_that_is_not_a_draft(ns) -> None:
    admin, rep = _admin(ns.org_a), _rep(ns.org_a)
    live = await _live(ns, ns.org_a)
    paused = await _live(ns, ns.org_a)
    await _call(ns, admin, "POST", f"/forms/{paused['id']}/pause")
    closed = await _live(ns, ns.org_a)
    await _call(ns, admin, "POST", f"/forms/{closed['id']}/close")
    forms = {f["id"]: (await _call(ns, admin, "GET", f"/forms/{f['id']}")).json()
             for f in (live, paused, closed)}
    before = {fid: _row(ns, fid) for fid in forms}
    door_before = {fid: tuple(_door(ns, fid)) for fid in forms}
    for fid, form in forms.items():
        for change in ({"allowed_origins": ["https://evil.example"]},
                       {"thank_you": {"kind": "redirect", "url": "https://evil.example/x"}},
                       {"fields": []}, {"daily_cap": 10000},
                       {"owner_rule": {"kind": "member", "email": _rep_email(ns.org_a)}},
                       {"closes_at": "2030-01-01T00:00:00Z"}):
            res = await _call(ns, rep, "PATCH", f"/forms/{fid}",
                              {"version": form["version"], **change})
            assert res.status_code == 403, (form["status"], change, res.text)
            assert res.json()["detail"] == {"code": "not_crm_admin", "message": "Ask a CRM admin."}
    res = await _call(ns, rep, "DELETE", f"/forms/{closed['id']}")
    assert (res.status_code, _code(res)) == (403, "not_crm_admin")
    for fid in forms:
        assert _row(ns, fid) == before[fid], forms[fid]["status"]
        assert tuple(_door(ns, fid)) == door_before[fid], forms[fid]["status"]
    draft = await _draft(ns, ns.org_a)
    ok = await _call(ns, rep, "PATCH", f"/forms/{draft['id']}", {"version": 1, "daily_cap": 20})
    assert ok.status_code == 200, ok.text
    gone = await _call(ns, rep, "DELETE", f"/forms/{draft['id']}")
    assert gone.status_code == 204
    named = await _call(ns, admin, "PATCH", f"/forms/{closed['id']}",
                        {"version": forms[closed["id"]]["version"], "name": "Old fair"})
    assert named.status_code == 200, named.text


# ── 14. The checks of a publish on an edit and a resume ────────────────────


_CITY = {"key": "city", "label": "City", "type": "text", "required": True,
         "maps_to": {"target_id": "lead", "field_key": "custom.city"}}


def _city_def(p: Any, org: str, *, required: bool = True) -> None:
    _exec(p, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source, "
             "required) VALUES (CAST(:o AS uuid), 'lead', 'city', 'City', 'text', 'metorite', "
             ":r)", o=org, r=required)


@_DB_GATE
async def test_an_admin_patch_that_drops_a_required_mapping_is_refused(ns) -> None:
    admin = _admin(ns.org_a)
    _city_def(ns, ns.org_a)
    live = await _live(ns, ns.org_a, fields=[*_body()["fields"], _CITY])
    paused = await _live(ns, ns.org_a, fields=[*_body()["fields"], _CITY])
    paused = (await _call(ns, admin, "POST", f"/forms/{paused['id']}/pause")).json()
    for form in (live, paused):
        before = _row(ns, form["id"])
        res = await _call(ns, admin, "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"], "fields": _body()["fields"]})
        assert (res.status_code, _code(res)) == (422, "required_unmapped"), form["status"]
        assert res.json()["detail"]["fields"] == ["custom.city"]
        not_required = {**_CITY, "required": False}
        res = await _call(ns, admin, "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"],
                           "fields": [*_body()["fields"], not_required]})
        assert (res.status_code, _code(res)) == (422, "required_unmapped"), form["status"]
        res = await _call(ns, admin, "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"], "allowed_origins": ["http://x.example"]})
        assert (res.status_code, _code(res)) == (422, "bad_origin"), form["status"]
        assert _row(ns, form["id"]) == before, form["status"]
        ok = await _call(ns, admin, "PATCH", f"/forms/{form['id']}",
                         {"version": form["version"], "name": "Still fine"})
        assert ok.status_code == 200, ok.text


@_DB_GATE
async def test_a_resume_after_a_new_required_custom_field_is_refused(ns) -> None:
    admin = _admin(ns.org_a)
    form = await _live(ns, ns.org_a)
    paused = (await _call(ns, admin, "POST", f"/forms/{form['id']}/pause")).json()
    _city_def(ns, ns.org_a)
    res = await _call(ns, admin, "POST", f"/forms/{form['id']}/publish")
    assert (res.status_code, _code(res)) == (422, "required_unmapped")
    assert res.json()["detail"]["fields"] == ["custom.city"]
    row = _q(ns, "SELECT status, version FROM crm_forms WHERE id = CAST(:f AS uuid)",
             f=form["id"])[0]
    assert (row.status, row.version) == ("paused", paused["version"])
    fixed = await _call(ns, admin, "PATCH", f"/forms/{form['id']}",
                        {"version": paused["version"], "fields": [*_body()["fields"], _CITY]})
    assert fixed.status_code == 200, fixed.text
    res = await _call(ns, admin, "POST", f"/forms/{form['id']}/publish")
    assert res.status_code == 200 and res.json()["status"] == "live"


# ── 15. A door row that is gone ─────────────────────────────────────────────


@_DB_GATE
async def test_a_door_row_that_is_gone_is_409_and_nothing_changes(ns) -> None:
    admin = _admin(ns.org_a)
    form = await _live(ns, ns.org_a)
    door = _door(ns, form["id"])
    _exec(ns, "UPDATE public_doors SET status = 'closed', closed_at = now() WHERE id = :d",
          d=door.id)
    res = await _call(ns, admin, "POST", f"/forms/{form['id']}/rotate-token")
    assert (res.status_code, _code(res)) == (409, "door_missing"), res.text
    other = await _live(ns, ns.org_b)
    _exec(ns, "UPDATE crm_forms SET door_id = :d WHERE id = CAST(:f AS uuid)",
          d=_door(ns, other["id"]).id, f=form["id"])
    before = _row(ns, form["id"])
    res = await _call(ns, admin, "PATCH", f"/forms/{form['id']}",
                      {"version": form["version"], "allowed_origins": ["https://a.example"]})
    assert (res.status_code, _code(res)) == (409, "door_missing"), res.text
    assert _row(ns, form["id"]) == before
    res = await _call(ns, admin, "POST", f"/forms/{form['id']}/rotate-token")
    assert (res.status_code, _code(res)) == (409, "door_missing"), res.text
    assert _row(ns, form["id"]) == before


# ── The submissions ─────────────────────────────────────────────────────────


@_DB_GATE
async def test_the_submissions_read_newest_first_in_this_org_only(ns) -> None:
    form = await _live(ns, ns.org_a)
    lead = str(uuid.uuid4())
    for i, outcome in enumerate(("created", "duplicate", "needs_fix")):
        _exec(ns, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome, tag, utm, "
                  "record_kind, record_id, created_at) VALUES (CAST(:o AS uuid), CAST(:f AS uuid), "
                  ":out, 'stall', CAST(:u AS jsonb), :k, CAST(:r AS uuid), now() - make_interval("
                  "mins => :m))",
              o=ns.org_a, f=form["id"], out=outcome, u=json.dumps({"utm_source": "fair"}),
              k="lead" if i == 0 else None, r=lead if i == 0 else None, m=10 - i)
    res = await _call(ns, _rep(ns.org_a), "GET", f"/forms/{form['id']}/submissions")
    assert res.status_code == 200, res.text
    items = res.json()["items"]
    assert [i["outcome"] for i in items] == ["needs_fix", "duplicate", "created"]
    assert items[2]["record"] == {"kind": "lead", "id": lead}
    assert items[0]["record"] is None and items[0]["utm"] == {"utm_source": "fair"}
    assert res.json()["next_cursor"] is None
    listed = (await _call(ns, _rep(ns.org_a), "GET", "/forms")).json()["items"]
    assert listed[0]["submissions_7d"] == 3


@_DB_GATE
async def test_the_detail_read_adds_answers_and_whole_form_counts_for_this_org_only(ns) -> None:
    form = await _live(ns, ns.org_a)
    other = await _live(ns, ns.org_b)
    for tag, org, fid in (("fair", ns.org_a, form["id"]), ("fair", ns.org_a, form["id"]),
                          (None, ns.org_a, form["id"]), ("fair", ns.org_b, other["id"])):
        _exec(ns, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome, tag, "
                  "page_url, answers) VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'created', :t, "
                  "'https://shop.example/a', CAST(:a AS jsonb))",
              o=org, f=fid, t=tag, a=json.dumps({"f1": "Rohan"}))
    plain = (await _call(ns, _rep(ns.org_a), "GET", f"/forms/{form['id']}/submissions")).json()
    assert "answers" not in plain["items"][0] and "counts" not in plain
    res = await _call(ns, _rep(ns.org_a), "GET", f"/forms/{form['id']}/submissions?detail=1")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["items"][0]["answers"] == {"f1": "Rohan"}
    assert body["items"][0]["page_url"] == "https://shop.example/a"
    assert body["counts"] == {"total": 3, "by_tag": [{"tag": "fair", "count": 2},
                                                      {"tag": None, "count": 1}]}


# ── WF-5a. The answers that became deals (task 6091, CRM_FORM_RESULTS_ORGS) ──


def _status(p: Any, table: str, org: str, kind: str) -> str:
    sid = str(uuid.uuid4())
    _exec(p, f"INSERT INTO {table} (id, organization_id, name, position, type) VALUES "
             "(CAST(:i AS uuid), CAST(:o AS uuid), :n, 1, :t)",
          i=sid, o=org, n=f"wf5a {kind} {sid[:8]}", t=kind)
    return sid


def _deal(p: Any, org: str, status: str) -> str:
    did = str(uuid.uuid4())
    _exec(p, "INSERT INTO crm_deals (id, organization_id, name, status_id) VALUES "
             "(CAST(:i AS uuid), CAST(:o AS uuid), :n, CAST(:s AS uuid))",
          i=did, o=org, n=f"wf5a deal {did[:8]}", s=status)
    return did


def _lead_to(p: Any, org: str, status: str, deal: str | None) -> str:
    lid = str(uuid.uuid4())
    _exec(p, "INSERT INTO crm_leads (id, organization_id, lead_name, status_id, "
             "converted_deal_id) VALUES (CAST(:i AS uuid), CAST(:o AS uuid), :n, "
             "CAST(:s AS uuid), CAST(:d AS uuid))",
          i=lid, o=org, n=f"wf5a lead {lid[:8]}", s=status, d=deal)
    return lid


def _answer(p: Any, org: str, form: str, tag: str | None, kind: str | None, rid: str | None,
            at: str | None = None) -> None:
    _exec(p, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome, tag, "
             "record_kind, record_id, answers, created_at) VALUES (CAST(:o AS uuid), "
             "CAST(:f AS uuid), 'created', :t, :k, CAST(:r AS uuid), CAST(:a AS jsonb), "
             "COALESCE(CAST(:at AS timestamptz), now()))",
          o=org, f=form, t=tag, k=kind, r=rid, at=at, a=json.dumps({"f1": "SECRET-ANSWER"}))


@_DB_GATE
async def test_the_results_count_distinct_live_deals_for_each_tag_in_this_org_only(ns, monkeypatch) -> None:
    """A deal counts once, however many answers made it. A deleted deal, a
    module record, a contact and a lead with no deal count for nothing. The
    total is the distinct count, so it is less than the sum of the tags when
    one deal has two tags. Org B reads none of org A, even with a record id of
    org A in its own answer."""
    monkeypatch.setattr(get_settings(), "crm_form_results_orgs", "*", raising=False)
    a, b = ns.org_a, ns.org_b
    form, other = await _live(ns, a), await _live(ns, b)
    open_a, won_a = _status(ns, "crm_deal_statuses", a, "open"), _status(ns, "crm_deal_statuses", a, "won")
    lead_status = _status(ns, "crm_lead_statuses", a, "open")
    x, w, gone = _deal(ns, a, open_a), _deal(ns, a, won_a), _deal(ns, a, open_a)
    try:
        _answer(ns, a, form["id"], "fair", "deal", x)
        _answer(ns, a, form["id"], "fair", "lead", _lead_to(ns, a, lead_status, x))
        _answer(ns, a, form["id"], "stall", "lead", _lead_to(ns, a, lead_status, w))
        _answer(ns, a, form["id"], "stall", "deal", gone)
        _answer(ns, a, form["id"], "stall", "contact", str(uuid.uuid4()))
        _answer(ns, a, form["id"], None, "lead", _lead_to(ns, a, lead_status, None))
        _answer(ns, a, form["id"], "fair", "quote", str(uuid.uuid4()))
        _answer(ns, a, form["id"], "stall", "deal", x)
        _answer(ns, b, other["id"], "fair", "deal", x)
        _exec(ns, "DELETE FROM crm_deals WHERE id = CAST(:i AS uuid)", i=gone)
        res = await _call(ns, _rep(a), "GET", f"/forms/{form['id']}/submissions?detail=1")
        assert res.status_code == 200, res.text
        assert res.json()["counts"] == {
            "total": 8, "deals": 2, "won": 1,
            "by_tag": [{"tag": "stall", "count": 4, "deals": 2, "won": 1},
                       {"tag": "fair", "count": 3, "deals": 1, "won": 0},
                       {"tag": None, "count": 1, "deals": 0, "won": 0}]}
        short = (await _call(ns, _rep(a), "GET", f"/forms/{form['id']}/submissions?counts=1")).json()
        assert short["counts"]["deals"] == 2 and "answers" not in short["items"][0]
        assert "SECRET-ANSWER" not in json.dumps(short)
        mine = (await _call(ns, _rep(b), "GET", f"/forms/{other['id']}/submissions?detail=1")).json()
        assert mine["counts"] == {"total": 1, "deals": 0, "won": 0,
                                  "by_tag": [{"tag": "fair", "count": 1, "deals": 0, "won": 0}]}
    finally:
        _exec(ns, "DELETE FROM crm_form_submissions WHERE form_id IN "
                  "(CAST(:f AS uuid), CAST(:g AS uuid))", f=form["id"], g=other["id"])
        for sql in ("DELETE FROM crm_leads WHERE lead_name LIKE 'wf5a %'",
                    "DELETE FROM crm_deals WHERE name LIKE 'wf5a %'",
                    "DELETE FROM crm_deal_statuses WHERE name LIKE 'wf5a %'",
                    "DELETE FROM crm_lead_statuses WHERE name LIKE 'wf5a %'"):
            _exec(ns, sql)


@_DB_GATE
async def test_a_range_counts_the_answers_from_its_first_utc_day_on(ns, monkeypatch) -> None:
    """Task 6103. The list, the total, each tag and the deals take one range. An
    answer at 00:00 UTC of the first day is in, and one second earlier is out. A
    deal counts by its answer: an old answer is out, also when its deal is won
    now. Mutation: take ``_SINCE_SQL`` out of one of the three statements."""
    monkeypatch.setattr(get_settings(), "crm_form_results_orgs", "*", raising=False)
    a = ns.org_a
    form, other = await _live(ns, a), await _live(ns, ns.org_b)
    won = _status(ns, "crm_deal_statuses", a, "won")
    old, new = _deal(ns, a, won), _deal(ns, a, won)
    try:
        _answer(ns, a, form["id"], "fair", "deal", old, "2026-12-04T23:59:59+00:00")
        _answer(ns, a, form["id"], "old", "deal", old, "2026-11-01T10:00:00+00:00")
        _answer(ns, a, form["id"], "fair", "deal", new, "2026-12-05T00:00:00+00:00")
        _answer(ns, a, form["id"], None, None, None, "2026-12-06T09:00:00+00:00")
        _answer(ns, ns.org_b, other["id"], "fair", None, None, "2026-12-06T09:00:00+00:00")
        path = f"/forms/{form['id']}/submissions"

        async def ask(query: str) -> dict[str, Any]:
            res = await _call(ns, _rep(a), "GET", f"{path}?{query}")
            assert res.status_code == 200, res.text
            return res.json()

        whole = await ask("detail=1")
        assert len(whole["items"]) == 4 and "since" not in whole["counts"]
        assert (whole["counts"]["total"], whole["counts"]["deals"]) == (4, 2)
        wanted = {"total": 2, "deals": 1, "won": 1, "since": "2026-12-05T00:00:00+00:00",
                  "by_tag": [{"tag": None, "count": 1, "deals": 0, "won": 0},
                             {"tag": "fair", "count": 1, "deals": 1, "won": 1}]}
        # A date, the same instant in another zone, and the chat with no answer text.
        for query in ("detail=1&since=2026-12-05", "counts=1&since=2026-12-05",
                      "detail=1&since=2026-12-05T05:30:00%2B05:30"):
            got = await ask(query)
            assert got["counts"] == wanted and len(got["items"]) == 2, query
        # 4 December, 23:59:59 UTC is 5 December in India. A date is a day in UTC.
        assert (await ask("detail=1&since=2026-12-05T00:00:00%2B05:30"))["counts"]["total"] == 3
        none = await ask("detail=1&since=2027-01-01")
        assert none["items"] == [] and none["counts"]["total"] == none["counts"]["deals"] == 0
        for bad in ("today", "2026-13-01", "0001-01-01T00:00%2B14:00", "a%00b"):
            res = await _call(ns, _rep(a), "GET", f"{path}?detail=1&since={bad}")
            assert res.status_code == 422, bad
        # The failed answers only (task 5568) and the range hold together, and the
        # counts stay of the whole range. Each needs its own flag.
        monkeypatch.setattr(get_settings(), "crm_form_retry_orgs", "*", raising=False)
        _exec(ns, "UPDATE crm_form_submissions SET outcome = 'failed' WHERE form_id = "
                  "CAST(:f AS uuid) AND (tag = 'old' OR tag IS NULL)", f=form["id"])
        assert len((await ask("detail=1&failed=1"))["items"]) == 2
        got = await ask("detail=1&failed=1&since=2026-12-05")
        assert [i["outcome"] for i in got["items"]] == ["failed"] and got["items"][0]["tag"] is None
        assert got["counts"] == wanted and got["can_retry"] is False
        # A page after the first keeps the range.
        from gateway.routes.crm import forms

        monkeypatch.setattr(forms, "PAGE_SIZE", 1)
        first = await ask("detail=1&since=2026-12-05")
        second = await ask(f"detail=1&since=2026-12-05&cursor={first['next_cursor']}")
        assert len(first["items"]) == len(second["items"]) == 1 and second["next_cursor"] is None
        # Off the flag, the range changes nothing, not even for a bad value.
        monkeypatch.setattr(forms, "PAGE_SIZE", 50)
        monkeypatch.setattr(get_settings(), "crm_form_results_orgs", "", raising=False)
        for value in ("2026-12-05", "today"):
            off = await ask(f"detail=1&since={value}")
            assert len(off["items"]) == off["counts"]["total"] == 4 and "since" not in off["counts"]
    finally:
        _exec(ns, "DELETE FROM crm_form_submissions WHERE form_id IN "
                  "(CAST(:f AS uuid), CAST(:g AS uuid))", f=form["id"], g=other["id"])
        _exec(ns, "DELETE FROM crm_deals WHERE name LIKE 'wf5a %'")
        _exec(ns, "DELETE FROM crm_deal_statuses WHERE name LIKE 'wf5a %'")


@_DB_GATE
async def test_with_the_flag_off_the_body_is_as_before_and_no_deal_query_runs(ns, monkeypatch) -> None:
    """Mutation: drop the flag test in ``list_submissions`` -> the sentinel SQL
    runs -> 500, and ``deals`` shows in the body."""
    from gateway.routes.crm import forms

    monkeypatch.setattr(get_settings(), "crm_form_results_orgs", "", raising=False)
    monkeypatch.setattr(forms, "_SUBMISSION_DEALS_SQL", "SELECT no_such_column FROM crm_deals")
    form = await _live(ns, ns.org_a)
    _answer(ns, ns.org_a, form["id"], "fair", None, None)
    res = await _call(ns, _rep(ns.org_a), "GET", f"/forms/{form['id']}/submissions?detail=1")
    assert res.status_code == 200, res.text
    assert res.json()["counts"] == {"total": 1, "by_tag": [{"tag": "fair", "count": 1}]}
    short = await _call(ns, _rep(ns.org_a), "GET", f"/forms/{form['id']}/submissions?counts=1")
    assert "counts" not in short.json()


# ── 11. The source CHECK ────────────────────────────────────────────────────


@_DB_GATE
def test_the_four_record_tables_take_the_source_form(ns) -> None:
    rows = _q(ns, "SELECT conrelid::regclass::text AS tbl, conname, convalidated "
                  "FROM pg_constraint WHERE contype = 'c' AND conrelid::regclass::text IN "
                  "('crm_companies', 'crm_contacts', 'crm_leads', 'crm_deals') "
                  # The whole word: the CHECK of `place_source` (CRX 11a) is no source.
                  "AND pg_get_constraintdef(oid) ~ '\\msource\\M'")
    assert {(r.tbl, r.conname, r.convalidated) for r in rows} == {
        (t, f"{t}_source_known", True)
        for t in ("crm_companies", "crm_contacts", "crm_leads", "crm_deals")}
    with ns.admin_engine.begin() as c:
        c.execute(text("INSERT INTO crm_companies (organization_id, name, source) VALUES "
                       "(CAST(:o AS uuid), 'From a form', 'form')"), {"o": ns.org_a})
    with pytest.raises(DBAPIError), ns.admin_engine.begin() as c:
        c.execute(text("INSERT INTO crm_companies (organization_id, name, source) VALUES "
                       "(CAST(:o AS uuid), 'Bad', 'bogus')"), {"o": ns.org_a})


# ── 16. The codes and the QR image (CRM-FORMS S6) ───────────────────────────

_BASE = "https://forms.shop.test"


@_DB_GATE
class TestTheEmbed:

    @pytest.fixture(autouse=True)
    def _base(self, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "forms_public_base_url", _BASE + "/", raising=False)

    async def test_a_live_form_gives_its_codes_links_and_qr(self, ns) -> None:
        form = await _live(ns, ns.org_a)
        token, fid = form["token"], form["id"]
        res = await _call(ns, _rep(ns.org_a), "GET", f"/forms/{fid}/embed")
        assert res.status_code == 200, res.text
        out = res.json()
        url = f"{_BASE}/f/{token}"
        assert out["hosted_url"] == url
        assert out["script_snippet"] == (
            f'<script src="{_BASE}/f/embed.js" data-form="{token}" async></script>')
        assert f'src="{url}?embed=1"' in out["iframe_snippet"] and 'height="' in out["iframe_snippet"]
        assert out["links"] == [{"tag": None, "url": url},
                                {"tag": "website", "url": f"{url}?tag=website"},
                                {"tag": "stall", "url": f"{url}?tag=stall"}]
        assert [q["svg_url"] for q in out["qr"]] == [
            f"/crm/forms/{fid}/qr.svg", f"/crm/forms/{fid}/qr.svg?tag=website",
            f"/crm/forms/{fid}/qr.svg?tag=stall"]
        for path in (f"/forms/{fid}/qr.svg", f"/forms/{fid}/qr.svg?tag=stall"):
            qr = await _call(ns, _rep(ns.org_a), "GET", path)
            assert qr.status_code == 200, qr.text
            assert qr.headers["content-type"] == "image/svg+xml"
            assert qr.headers["x-content-type-options"] == "nosniff"
            assert qr.headers["content-security-policy"] == "default-src 'none'"
            assert qr.content.startswith(b"<svg") and b"<script" not in qr.content
        bad = await _call(ns, _rep(ns.org_a), "GET", f"/forms/{fid}/qr.svg?tag=poster")
        assert (bad.status_code, _code(bad)) == (422, "unknown_tag")

    async def test_a_paused_form_keeps_its_code(self, ns) -> None:
        form = await _live(ns, ns.org_a)
        res = await _call(ns, _admin(ns.org_a), "POST", f"/forms/{form['id']}/pause")
        assert res.status_code == 200 and res.json()["token"] is None
        out = (await _call(ns, _rep(ns.org_a), "GET", f"/forms/{form['id']}/embed")).json()
        assert out["hosted_url"] == f"{_BASE}/f/{form['token']}"
        qr = await _call(ns, _rep(ns.org_a), "GET", f"/forms/{form['id']}/qr.svg")
        assert qr.status_code == 200

    async def test_a_draft_and_a_closed_form_have_no_code(self, ns) -> None:
        draft = await _draft(ns, ns.org_a)
        closed = await _live(ns, ns.org_a, name="Closed one")
        res = await _call(ns, _admin(ns.org_a), "POST", f"/forms/{closed['id']}/close")
        assert res.status_code == 200
        for fid, code in ((draft["id"], "form_not_live"), (closed["id"], "form_closed")):
            for path in (f"/forms/{fid}/embed", f"/forms/{fid}/qr.svg"):
                res = await _call(ns, _rep(ns.org_a), "GET", path)
                assert (res.status_code, _code(res)) == (409, code), (path, res.text)

    async def test_the_flag_off_is_404_and_an_empty_base_is_503(self, ns, monkeypatch) -> None:
        from acb_common import brand

        form = await _live(ns, ns.org_a)
        monkeypatch.setattr(brand, "forms_base_url", lambda b=None: "")
        for path in (f"/forms/{form['id']}/embed", f"/forms/{form['id']}/qr.svg"):
            res = await _call(ns, _rep(ns.org_a), "GET", path)
            assert (res.status_code, _code(res)) == (503, "forms_host_missing"), res.text
        monkeypatch.setattr(get_settings(), "crm_forms_orgs", "", raising=False)
        for path in (f"/forms/{form['id']}/embed", f"/forms/{form['id']}/qr.svg"):
            res = await _call(ns, _rep(ns.org_a), "GET", path)
            assert res.status_code == 404, res.text


# ── 17. The picklist (FX-6, CRM-M10-UX-1d, task 5559) ───────────────────────


def _picklist(p: Any, org: str, *options: tuple[str, str], entity: str = "lead") -> None:
    """The custom picklist ``tier`` of *org*, with these ``(label, value)``."""
    _exec(p, "DELETE FROM crm_field_defs WHERE organization_id = CAST(:o AS uuid) "
             "AND entity = :e AND key = 'tier'", o=org, e=entity)
    _exec(p, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source, "
             "options) VALUES (CAST(:o AS uuid), :e, 'tier', 'Tier', 'select', 'metorite', "
             "CAST(:opts AS jsonb))", o=org, e=entity,
          opts=json.dumps([{"label": label, "value": value} for label, value in options]))


def _tier(*options: str) -> list[dict[str, Any]]:
    return [*_body()["fields"],
            {"key": "tier", "label": "Tier", "type": "select", "options": list(options),
             "maps_to": {"target_id": "lead", "field_key": "custom.tier"}}]


def _assert_refused(res: Any, choice: str) -> None:
    assert (res.status_code, _code(res)) == (422, "choice_not_in_list"), res.text
    detail = res.json()["detail"]
    assert detail["message"] == f"Choice '{choice}' is not in the CRM list. Add it or remove it."
    assert detail["choices"] == [choice] and detail["field_key"] == "custom.tier"


@_DB_GATE
class TestThePicklist:

    async def test_a_create_and_a_patch_refuse_a_choice_the_list_has_not(self, ns) -> None:
        _picklist(ns, ns.org_a, ("Gold", "gold"), ("Silver", "silver"))
        rep = _rep(ns.org_a)
        _assert_refused(await _call(ns, rep, "POST", "/forms",
                                    _body(fields=_tier("Gold", "Platinum"))), "Platinum")
        assert _q(ns, "SELECT 1 FROM crm_forms WHERE organization_id = CAST(:o AS uuid)",
                  o=ns.org_a) == []
        form = await _draft(ns, ns.org_a, fields=_tier("Gold", "silver"))
        before = _row(ns, form["id"])
        _assert_refused(await _call(ns, rep, "PATCH", f"/forms/{form['id']}",
                                    {"version": 1, "fields": _tier("Platinum")}), "Platinum")
        assert _row(ns, form["id"]) == before

    async def test_a_list_that_changes_refuses_publish_resume_and_a_live_patch(self, ns) -> None:
        admin = _admin(ns.org_a)
        _picklist(ns, ns.org_a, ("Gold", "gold"), ("Silver", "silver"))
        draft = await _draft(ns, ns.org_a, fields=_tier("Gold", "Silver"))
        live = await _live(ns, ns.org_a, fields=_tier("Gold", "Silver"))
        paused = await _live(ns, ns.org_a, fields=_tier("Gold", "Silver"))
        res = await _call(ns, admin, "POST", f"/forms/{paused['id']}/pause")
        paused = res.json()
        _picklist(ns, ns.org_a, ("Gold", "gold"))
        for form in (draft, paused):
            before = _row(ns, form["id"])
            _assert_refused(await _call(ns, admin, "POST", f"/forms/{form['id']}/publish"),
                            "Silver")
            assert _row(ns, form["id"]) == before
        assert _door(ns, draft["id"]) is None
        before = _row(ns, live["id"])
        _assert_refused(await _call(ns, admin, "PATCH", f"/forms/{live['id']}",
                                    {"version": live["version"], "name": "Renamed"}), "Silver")
        assert _row(ns, live["id"]) == before
        # The fix goes through, and a live form can still stop.
        res = await _call(ns, admin, "PATCH", f"/forms/{live['id']}",
                          {"version": live["version"], "fields": _tier("Gold")})
        assert res.status_code == 200, res.text
        assert (await _call(ns, admin, "POST", f"/forms/{live['id']}/pause")).status_code == 200

    async def test_a_text_that_names_two_options_refuses_the_save(self, ns) -> None:
        _picklist(ns, ns.org_a, ("11-100", "11-50"), ("11-50", "11-50-2"),
                  ("Gold", "gold"), ("Gold", "gold-2"))
        for choice in ("11-50", "Gold"):
            res = await _call(ns, _rep(ns.org_a), "POST", "/forms", _body(fields=_tier(choice)))
            assert (res.status_code, _code(res)) == (422, "choice_ambiguous"), res.text
            assert res.json()["detail"]["choices"] == [choice]
        res = await _call(ns, _rep(ns.org_a), "POST", "/forms",
                          _body(fields=_tier("11-100", "gold-2")))
        assert res.status_code == 201, res.text

    async def test_pause_and_close_still_work_with_a_broken_choice(self, ns) -> None:
        """An admin must always be able to stop a form. Mutation: run
        ``check_mappings`` in ``pause_form`` or ``close_form`` -> red."""
        admin = _admin(ns.org_a)
        _picklist(ns, ns.org_a, ("Gold", "gold"), ("Silver", "silver"))
        gone = await _live(ns, ns.org_a, fields=_tier("Silver"))
        twice = await _live(ns, ns.org_a, fields=_tier("Gold"))
        _picklist(ns, ns.org_a, ("Gold", "gold"), ("Gold", "gold-2"))
        for form in (gone, twice):
            for act, status in (("pause", "paused"), ("close", "closed")):
                res = await _call(ns, admin, "POST", f"/forms/{form['id']}/{act}")
                assert (res.status_code, res.json().get("status")) == (200, status), res.text

    async def test_the_list_is_the_list_of_the_callers_org(self, ns) -> None:
        """R5, R8: one key in two orgs, with two lists."""
        _picklist(ns, ns.org_a, ("Gold", "gold"))
        _picklist(ns, ns.org_b, ("Platinum", "platinum"))
        for org, good, bad in ((ns.org_a, "Gold", "Platinum"), (ns.org_b, "Platinum", "Gold")):
            _assert_refused(await _call(ns, _rep(org), "POST", "/forms",
                                        _body(fields=_tier(bad))), bad)
            res = await _call(ns, _rep(org), "POST", "/forms", _body(fields=_tier(good)))
            assert res.status_code == 201, res.text

    async def test_a_deal_picklist_is_checked_and_a_text_field_is_not(self, ns) -> None:
        _picklist(ns, ns.org_a, ("Gold", "gold"), entity="deal")
        field = {"key": "tier", "label": "Tier", "type": "select", "options": ["Platinum"],
                 "maps_to": {"target_id": "deal", "field_key": "deal.custom.tier"}}
        res = await _call(ns, _rep(ns.org_a), "POST", "/forms",
                          _body(target="deal", fields=[field]))
        assert _code(res) == "choice_not_in_list", res.text
        free = {**field, "maps_to": {"target_id": "lead", "field_key": "industry"}}
        res = await _call(ns, _rep(ns.org_a), "POST", "/forms", _body(fields=[free]))
        assert res.status_code == 201, res.text


# ── 18. The look (WF-1a, task 5891) ─────────────────────────────────────────

#: The first bytes of a PNG of 64 by 32, which is all that the probe reads.
_PNG_URI = "data:image/png;base64," + base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x40\x00\x00\x00\x20\x08\x06" + b"\x00" * 64
).decode()


@_DB_GATE
class TestTheDesign:

    async def test_a_save_a_patch_and_a_clear(self, ns) -> None:
        rep = _rep(ns.org_a)
        look = {"headline": "Get a quote", "look": "bold", "color": "#1A7F5A", "columns": 2}
        form = await _draft(ns, ns.org_a, design=look)
        want = {**look, "color": "#1a7f5a"}
        assert form["design"] == want
        got = (await _call(ns, rep, "GET", f"/forms/{form['id']}")).json()
        assert got["design"] == want
        # A change of another key keeps the look.
        res = await _call(ns, rep, "PATCH", f"/forms/{form['id']}", {"version": 1, "name": "Two"})
        assert (res.status_code, res.json()["design"]) == (200, want), res.text
        res = await _call(ns, rep, "PATCH", f"/forms/{form['id']}",
                          {"version": 2, "design": {"color": "red"}})
        assert res.status_code == 422, res.text
        assert (await _call(ns, rep, "GET", f"/forms/{form['id']}")).json()["version"] == 2
        version = 2
        for clear in ({}, None):
            res = await _call(ns, rep, "PATCH", f"/forms/{form['id']}",
                              {"version": version, "design": clear})
            assert (res.status_code, res.json()["design"]) == (200, {}), res.text
            version = res.json()["version"]

    async def test_an_old_insert_gets_the_plain_page_and_the_check_holds(self, ns) -> None:
        form = await _draft(ns, ns.org_a)
        assert form["design"] == {}
        _exec(ns, "INSERT INTO crm_forms (organization_id, name, owner_rule, thank_you, "
                  "created_by) VALUES (CAST(:o AS uuid), 'Old', "
                  "CAST(:r AS jsonb), CAST(:t AS jsonb), 'a@b.test')", o=ns.org_a,
              r='{"kind":"member","email":"a@b.test"}', t='{"kind":"message","text":"T"}')
        [row] = _q(ns, "SELECT design FROM crm_forms WHERE name = 'Old' "
                       "AND organization_id = CAST(:o AS uuid)", o=ns.org_a)
        assert row.design == {}
        for bad in ("[]", '"x"', json.dumps({"headline": "x" * 5000})):
            with pytest.raises(DBAPIError):
                _exec(ns, "UPDATE crm_forms SET design = CAST(:d AS jsonb) "
                          "WHERE id = CAST(:f AS uuid)", d=bad, f=form["id"])

    async def test_the_preview_of_unsaved_edits_stores_nothing(self, ns) -> None:
        before = _q(ns, "SELECT count(*) AS n FROM crm_forms")[0].n
        res = await _call(ns, _rep(ns.org_a), "POST", "/forms/preview",
                          _body(name="Inside name", design={"headline": "Get a quote"}))
        assert res.status_code == 200, res.text
        assert ">Get a quote</h1>" in res.text and "Inside name" not in res.text
        assert "<script" not in res.text
        assert _q(ns, "SELECT count(*) AS n FROM crm_forms")[0].n == before
        # A Mirror org reads the preview too, as it reads the preview of a form.
        _set_mode(ns, ns.org_a, "mirror")
        res = await _call(ns, _rep(ns.org_a), "POST", "/forms/preview", _body())
        assert res.status_code == 200, res.text

    async def test_a_logo_is_the_logo_of_the_callers_org(self, ns) -> None:
        """R5: the branding row of company A is on a form of A, never of B."""
        _exec(ns, "INSERT INTO org_settings (organization_id, key, value) VALUES "
                  "(CAST(:o AS uuid), 'branding', CAST(:v AS jsonb)) "
                  "ON CONFLICT (organization_id, key) DO UPDATE SET value = EXCLUDED.value",
              o=ns.org_a, v=json.dumps({"logo": {"dataUri": _PNG_URI}}))
        try:
            for org, shows in ((ns.org_a, True), (ns.org_b, False)):
                form = await _draft(ns, org, design={"logo": True})
                for method, path, body in (("POST", "/forms/preview", _body(design={"logo": True})),
                                           ("GET", f"/forms/{form['id']}/preview", None)):
                    res = await _call(ns, _rep(org), method, path, body)
                    assert res.status_code == 200, res.text
                    assert ("<img" in res.text) is shows, (org, path)
                    csp = res.headers["content-security-policy"]
                    assert ("img-src data:" in csp) is shows
        finally:
            _exec(ns, "DELETE FROM org_settings WHERE organization_id = CAST(:o AS uuid) "
                      "AND key = 'branding'", o=ns.org_a)
