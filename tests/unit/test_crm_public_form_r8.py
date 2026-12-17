"""R8 — the hosted page, the submit route and the Lead target (CRM-FORMS S3).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", its
"S3 build notes", done-when 1, 3 to 6, 8 and 9, and the Forms UX rows
FX-7, FX-10 to FX-12, FX-17, FX-19, FX-20, FX-59, FX-61, FX-63 and FX-72.
Code: ``gateway/routes/crm/public_form.py``, ``form_lead.py``,
``form_page.py`` and ``gateway/public_door.py``. No migration.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real door routes
and the real ``/crm`` router:

1. A post makes one lead in the org of the token, in the form's pipeline at
   its first open status, with ``source='form'``, the owner of the rule, one
   task due today for that owner, and one submission row. Company B gets no
   row, and a form of company B is not reached.
2. A second post with the same email, or the same phone key, links to the
   same person: a note and a task, and no field of the match changes. The
   same answers again within 10 minutes are a duplicate. The three answers
   are the same bytes (FX-61).
3. Two posts at the same time with one new email make one lead, also from
   two forms (the advisory locks).
4. A honeypot hit and a fast fill write nothing. A forged token, a token of
   an org off ``PUBLIC_DOOR_ORGS``, an org off ``CRM_FORMS_ORGS`` and a
   Mirror org write nothing, and get the flat 404.
5. The daily cap gives 429 ``form_full``. A closed and a paused form show
   their text with 200, and the submit is the flat 404.
6. Round robin gives two posts two owners and skips a member who left
   (FX-11, FX-12). A member rule whose member left uses the maker of the
   form. With the maker gone too, the owner is the earliest active member
   with ``admin:access:manage`` (UX-1c, FX-10), and the cursor stays. With no
   active admin, the lead has no owner and no task.
7. A mapping to a custom field that was retired keeps the answer on the
   submission, and the lead is ``needs_fix`` (FX-7).
8. A failed full write makes a minimal lead, ``needs_fix``. A failed lead
   write of both kinds stores ``failed`` and still thanks. A failed
   submission insert answers 503 and writes nothing (FX-72).
9. The member preview of the real router: a sandbox page with no script for
   a member of the org, and 404 for company B.
10. The page escapes a stored script after a real round trip.
11. S3b (task 5009): a stored post that makes or links a record emits ONE
    ``crm.form.submitted`` after the commit. The record and the submission
    row are visible to a second connection when the event goes out, and the
    task binds the org of the door. A duplicate, a honeypot hit and a 503
    emit nothing. The real dispatcher starts the workflow of org A only.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import TAG as S2_TAG
from tests.unit.test_crm_forms_r8 import (
    _admin,
    _admin_email,
    _app_dsn,
    _call,
    _exec,
    _q,
    _rep,
    _rep_email,
    _set_mode,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_public_door_r8 import _NullRedis

_ROOT = Path(__file__).resolve().parents[2]
_FN = "public.public_door_for_token(text)"
SECRET = "a-real-secret-for-the-form-r8-suite-0123456789"
XSS = '</script><script>alert(1)</script>"><img src=x onerror=alert(2)>'


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    """Both orgs Native, with the CRM, the forms and the door on, two lead
    statuses each, and an admin and a rep. Cleaned after each test."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_forms_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "public_door_orgs",
                        f"{promoted.org_a},{promoted.org_b}", raising=False)
    monkeypatch.setattr(settings, "gateway_session_secret", SECRET, raising=False)
    raw = _NullRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(raw))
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
            for name, typ, pos, default in (("Lost", "lost", 0, False), ("New", "open", 1, True),
                                            ("Working", "ongoing", 2, False)):
                c.execute(text(
                    "INSERT INTO crm_lead_statuses (organization_id, name, type, position, "
                    "is_default) VALUES (CAST(:o AS uuid), :n, :t, :p, :d) "
                    "ON CONFLICT DO NOTHING"), {"o": org, "n": name, "t": typ, "p": pos, "d": default})
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            o = {"o": org}
            for table in ("crm_form_mails", "crm_consents", "crm_form_submissions", "crm_forms",
                          "public_doors",
                          "crm_activities",
                          "crm_leads", "crm_contacts", "crm_lead_pipeline_stages",
                          "crm_pipeline_stages", "crm_pipelines", "crm_lead_statuses",
                          "crm_field_defs", "crm_settings"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM app_user WHERE organization_id = CAST(:o AS uuid) "
                           "AND (email LIKE :t OR email LIKE :u)"),
                      {**o, "t": f"%.{S2_TAG}@forms-r8.test", "u": "%@s3-r8.test"})


def _fields(*extra: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"key": "first_name", "label": "First name", "type": "text", "required": True,
         "maps_to": {"target_id": "lead", "field_key": "first_name"}},
        {"key": "email", "label": "Email", "type": "email",
         "maps_to": {"target_id": "lead", "field_key": "email"}},
        {"key": "phone", "label": "Phone", "type": "phone",
         "maps_to": {"target_id": "lead", "field_key": "phone"}},
        {"key": "message", "label": "Message", "type": "textarea"},
        *extra,
    ]


async def _form(p: Any, org: str, **over: Any) -> dict[str, Any]:
    """A live lead form of *org*, made through the real routes."""
    body: dict[str, Any] = {"name": "Contact us", "fields": _fields(), "source_tags": ["stall"],
                            "thank_you": {"kind": "message", "text": "Thanks. We will call."},
                            "privacy_contact": "hello@shop.test"}
    body.update(over)
    res = await _call(p, _rep(org), "POST", "/forms", body)
    assert res.status_code == 201, res.text
    form = res.json()
    res = await _call(p, _admin(org), "POST", f"/forms/{form['id']}/publish")
    assert res.status_code == 200, res.text
    return res.json()


def _door_id(p: Any, form_id: str) -> str:
    return str(_q(p, "SELECT door_id FROM crm_forms WHERE id = CAST(:f AS uuid)", f=form_id)[0].door_id)


def _app() -> Any:
    from fastapi import FastAPI
    from gateway.routes import public_door as routes

    app = FastAPI()
    app.include_router(routes.router)
    return app


async def _door(p: Any, method: str, path: str, body: Any = None,
                address: str = "198.51.100.20") -> Any:
    import httpx

    async with tenant_engine_scope(_app_dsn(p)):
        transport = httpx.ASGITransport(app=_app())
        async with httpx.AsyncClient(transport=transport, base_url="https://forms.test",
                                     headers={"X-Real-IP": address}) as client:
            content = json.dumps(body).encode() if body is not None else None
            return await client.request(method, path, content=content)


def _ft(p: Any, form: dict[str, Any], age: float = 10.0) -> str:
    from gateway.routes.crm import public_form

    return public_form.issue_ft(_door_id(p, form["id"]), now=time.time() - age)


def _notice_version(p: Any, form: dict[str, Any]) -> str:
    """The consent version that the page of *form* shows now (S4, B3)."""
    from gateway.routes.crm import form_consent

    row = _q(p, "SELECT o.display_name, f.privacy_contact FROM crm_forms f "
                "JOIN organization o ON o.id = f.organization_id WHERE f.id = CAST(:f AS uuid)",
             f=form["id"])[0]
    return form_consent.render(row.display_name, row.privacy_contact or "").notice_version


def _post_body(p: Any, form: dict[str, Any], fields: dict[str, Any], **over: Any) -> dict[str, Any]:
    body = {"fields": fields, "tag": "stall", "hp": "", "ft": _ft(p, form),
            "consent": {"marketing": False, "notice_version": _notice_version(p, form)},
            "context": {"page_url": "https://shop.test/contact", "referrer": "https://ads.test/",
                        "utm": {"utm_source": "poster"}}}
    body.update(over)
    return body


async def _submit(p: Any, form: dict[str, Any], fields: dict[str, Any], **over: Any) -> Any:
    return await _door(p, "POST", f"/f/{form['token']}/submit", _post_body(p, form, fields, **over))


def _count(p: Any, table: str, org: str) -> int:
    return int(_q(p, f"SELECT count(*) AS n FROM {table} WHERE organization_id = CAST(:o AS uuid)",
                  o=org)[0].n)


def _writes(p: Any, org: str) -> tuple[int, ...]:
    return tuple(_count(p, t, org) for t in ("crm_leads", "crm_contacts", "crm_activities",
                                             "crm_form_submissions"))


def _member(p: Any, org: str, email: str, status: str = "active") -> None:
    _exec(p, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
             "VALUES (:e, :e, 'employee', :s, CAST(:o AS uuid)) ON CONFLICT DO NOTHING",
          e=email, s=status, o=org)


def _set_status(p: Any, org: str, email: str, status: str) -> None:
    _exec(p, "UPDATE app_user SET status = :s WHERE lower(email) = :e "
             "AND organization_id = CAST(:o AS uuid)", s=status, e=email, o=org)


def _grant(p: Any, org: str, email: str, permission: str = "admin:access:manage", *,
           effect: str = "allow", joined: str | None = None) -> None:
    """A grant override of a member of *org*, and the join date when given."""
    _exec(p, "INSERT INTO user_permission_override (user_id, permission, effect, organization_id) "
             "SELECT id, :perm, :f, organization_id FROM app_user WHERE lower(email) = :e "
             "AND organization_id = CAST(:o AS uuid)", perm=permission, f=effect, e=email, o=org)
    if joined:
        _exec(p, "UPDATE app_user SET joined_at = CAST(:j AS timestamptz) WHERE lower(email) = :e",
              j=joined, e=email)


def _owned(p: Any, org: str) -> list[tuple[str | None, list[str]]]:
    """Each lead of *org*, oldest first, with its owner and its task owners."""
    return [(r.owner_email, list(r.tasks)) for r in _q(
        p, "SELECT l.owner_email, ARRAY(SELECT t.created_by FROM crm_activities t "
           "WHERE t.lead_id = l.id AND t.type = 'task' ORDER BY t.created_at, t.id) AS tasks "
           "FROM crm_leads l WHERE l.organization_id = CAST(:o AS uuid) "
           "ORDER BY l.created_at, l.id", o=org)]


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_public_form_r8.py" in r8_lists.must_run()


# ── 1. A post makes one lead ────────────────────────────────────────────────


@_DB_GATE
class TestTheLead:

    async def test_a_post_makes_one_lead_with_its_owner_and_task(self, ns) -> None:
        a, b = ns.org_a, ns.org_b
        pipeline = str(uuid.uuid4())
        _exec(ns, "INSERT INTO crm_pipelines (id, organization_id, name, kind, position) "
                  "VALUES (CAST(:i AS uuid), CAST(:o AS uuid), 'Events', 'lead', 1)", i=pipeline, o=a)
        statuses = {r.name: str(r.id) for r in _q(
            ns, "SELECT id, name FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid)", o=a)}
        for status, pos in (("Lost", 0), ("Working", 1), ("New", 2)):
            _exec(ns, "INSERT INTO crm_lead_pipeline_stages (organization_id, pipeline_id, "
                      "status_id, position) VALUES (CAST(:o AS uuid), CAST(:pl AS uuid), "
                      "CAST(:s AS uuid), :n)", o=a, pl=pipeline, s=statuses[status], n=pos)
        form = await _form(ns, a, lead_pipeline_id=pipeline)
        before_b = _writes(ns, b)
        res = await _submit(ns, form, {"first_name": "Asha", "email": "Asha@Shop.test",
                                       "phone": "+91 98450 12345", "message": "Call me",
                                       "old_field": "kept"})
        assert res.status_code == 200, res.text
        assert res.json() == {"ok": True, "message": "Thanks. We will call."}
        assert "set-cookie" not in res.headers
        lead = _q(ns, "SELECT * FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=a)
        assert len(lead) == 1
        lead = lead[0]
        assert (lead.lead_name, lead.email, lead.phone, lead.source) == (
            "Asha", "asha@shop.test", "+919845012345", "form")
        assert str(lead.pipeline_id) == pipeline
        assert str(lead.status_id) == statuses["Working"], "the first open status by position"
        assert lead.owner_email == _rep_email(a)
        tasks = _q(ns, "SELECT * FROM crm_activities WHERE lead_id = CAST(:l AS uuid)", l=str(lead.id))
        assert len(tasks) == 1
        task = tasks[0]
        assert (task.type, task.created_by) == ("task", _rep_email(a))
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        assert task.due_at == today
        assert "Message: Call me" in task.body
        # FX-16: an unknown key stays on the submission only, never in the task.
        assert "old_field" not in task.body and "kept" not in task.body
        sub = _q(ns, "SELECT * FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
                 f=form["id"])
        assert len(sub) == 1
        sub = sub[0]
        assert (sub.outcome, sub.record_kind, str(sub.record_id)) == ("created", "lead", str(lead.id))
        assert sub.tag == "stall" and sub.utm == {"utm_source": "poster"}
        assert sub.page_url == "https://shop.test/contact"
        assert sub.answers["old_field"] == "kept" and sub.answers["message"] == "Call me"
        assert sub.address_hash and "198.51.100.20" not in sub.address_hash
        total = _q(ns, "SELECT submissions_total FROM crm_forms WHERE id = CAST(:f AS uuid)",
                   f=form["id"])[0].submissions_total
        assert total == 1
        assert _writes(ns, b) == before_b, "company B gets no row"

    async def test_a_deleted_pipeline_gives_no_pipeline_and_the_default_status(self, ns) -> None:
        form = await _form(ns, ns.org_a)
        res = await _submit(ns, form, {"first_name": "Ravi", "email": "ravi@shop.test"})
        assert res.status_code == 200
        lead = _q(ns, "SELECT l.pipeline_id, s.name FROM crm_leads l JOIN crm_lead_statuses s "
                      "ON s.id = l.status_id WHERE l.organization_id = CAST(:o AS uuid)", o=ns.org_a)[0]
        assert (lead.pipeline_id, lead.name) == (None, "New")

    async def test_a_token_of_company_b_writes_in_company_b_only(self, ns) -> None:
        form_b = await _form(ns, ns.org_b)
        before_a = _writes(ns, ns.org_a)
        res = await _submit(ns, form_b, {"first_name": "Bea", "email": "bea@b.test"})
        assert res.status_code == 200
        assert _count(ns, "crm_leads", ns.org_b) == 1
        assert _writes(ns, ns.org_a) == before_a


# ── 2. Dedupe ───────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheMatch:

    async def test_a_second_post_links_and_the_same_answers_are_a_duplicate(self, ns) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        first = await _submit(ns, form, {"first_name": "Asha", "email": "asha@shop.test"})
        lead = _q(ns, "SELECT id, first_name, updated_at FROM crm_leads "
                      "WHERE organization_id = CAST(:o AS uuid)", o=a)[0]
        second = await _submit(ns, form, {"first_name": "Someone Else", "email": "ASHA@shop.test",
                                          "message": "Again"})
        third = await _submit(ns, form, {"first_name": "Someone Else", "email": "ASHA@shop.test",
                                         "message": "Again"})
        assert first.content == second.content == third.content, "FX-61: the same bytes"
        assert _count(ns, "crm_leads", a) == 1
        again = _q(ns, "SELECT first_name, updated_at FROM crm_leads WHERE id = CAST(:l AS uuid)",
                   l=str(lead.id))[0]
        assert again.first_name == "Asha", "no field of the match changes"
        outcomes = [r.outcome for r in _q(
            ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
                "ORDER BY created_at, id", f=form["id"])]
        assert sorted(outcomes) == ["created", "duplicate", "linked"]
        kinds = sorted(r.type for r in _q(
            ns, "SELECT type FROM crm_activities WHERE lead_id = CAST(:l AS uuid)", l=str(lead.id)))
        assert kinds == ["note", "task", "task"], "one note and one task for the link only"
        note = _q(ns, "SELECT body, meta FROM crm_activities WHERE type = 'note' "
                      "AND lead_id = CAST(:l AS uuid)", l=str(lead.id))[0]
        assert "Message: Again" in note.body and note.meta["source"] == "form"

    async def test_the_phone_key_finds_a_contact(self, ns) -> None:
        a = ns.org_a
        contact = str(uuid.uuid4())
        _exec(ns, "INSERT INTO crm_contacts (id, organization_id, first_name, mobile, owner_email) "
                  "VALUES (CAST(:i AS uuid), CAST(:o AS uuid), 'Kiran', '098450 12345', :w)",
              i=contact, o=a, w=_admin_email(a))
        form = await _form(ns, a)
        res = await _submit(ns, form, {"first_name": "K", "phone": "+91-98450-12345"})
        assert res.status_code == 200
        assert _count(ns, "crm_leads", a) == 0
        sub = _q(ns, "SELECT outcome, record_kind, record_id FROM crm_form_submissions "
                     "WHERE form_id = CAST(:f AS uuid)", f=form["id"])[0]
        assert (sub.outcome, sub.record_kind, str(sub.record_id)) == ("linked", "contact", contact)
        task = _q(ns, "SELECT created_by FROM crm_activities WHERE type = 'task' "
                      "AND contact_id = CAST(:c AS uuid)", c=contact)[0]
        assert task.created_by == _admin_email(a), "the active owner of the match first"

    async def test_a_converted_lead_is_not_a_match(self, ns) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        await _submit(ns, form, {"first_name": "Old", "email": "old@shop.test"})
        _exec(ns, "UPDATE crm_leads SET converted_at = now() WHERE organization_id = CAST(:o AS uuid)",
              o=a)
        await _submit(ns, form, {"first_name": "Old", "email": "old@shop.test", "message": "x"})
        assert _count(ns, "crm_leads", a) == 2


# ── 3. Two posts at the same time ───────────────────────────────────────────


@_DB_GATE
class TestTheRace:

    async def test_two_posts_with_one_new_email_make_one_lead(self, ns) -> None:
        a = ns.org_a
        one = await _form(ns, a)
        two = await _form(ns, a, name="Event sign-up")
        bodies = [(one, _post_body(ns, one, {"first_name": "Mia", "email": "mia@shop.test"})),
                  (two, _post_body(ns, two, {"first_name": "Mia", "email": "mia@shop.test"})),
                  (one, _post_body(ns, one, {"first_name": "Mia", "email": "MIA@shop.test",
                                             "message": "hi"}))]
        import httpx

        async with tenant_engine_scope(_app_dsn(ns)):
            transport = httpx.ASGITransport(app=_app())
            async with httpx.AsyncClient(transport=transport, base_url="https://forms.test") as c:
                answers = await asyncio.gather(*(
                    c.post(f"/f/{f['token']}/submit", content=json.dumps(b).encode(),
                           headers={"X-Real-IP": f"198.51.100.{k + 30}"})
                    for k, (f, b) in enumerate(bodies)))
        assert [r.status_code for r in answers] == [200, 200, 200]
        assert _count(ns, "crm_leads", a) == 1
        outcomes = sorted(r.outcome for r in _q(
            ns, "SELECT outcome FROM crm_form_submissions WHERE organization_id = CAST(:o AS uuid)",
            o=a))
        assert outcomes == ["created", "linked", "linked"]


# ── 4. What writes nothing ──────────────────────────────────────────────────


@_DB_GATE
class TestNothingWritten:

    async def test_a_honeypot_hit_and_a_fast_fill_write_nothing(self, ns) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        before = _writes(ns, a)
        hit = await _submit(ns, form, {"first_name": "Bot"}, hp="http://spam.test")
        good = await _submit(ns, form, {"first_name": "Real", "email": "real@shop.test"})
        assert (hit.status_code, hit.content) == (good.status_code, good.content)
        after_good = _writes(ns, a)
        fast = await _submit(ns, form, {"first_name": "Bot"}, ft=_ft(ns, form, age=0.5))
        forged = await _submit(ns, form, {"first_name": "Bot"}, ft="1.deadbeef")
        for res in (fast, forged):
            assert res.status_code == 429 and res.json()["error"] == "too_fast"
            assert "write to hello@shop.test" in res.json()["message"]
        assert after_good[0] == before[0] + 1, "only the real post made a lead"
        assert _writes(ns, a) == after_good

    async def test_a_forged_token_and_an_org_off_the_door_write_nothing(self, ns, monkeypatch) -> None:
        a, b = ns.org_a, ns.org_b
        form_b = await _form(ns, b)
        before = (_writes(ns, a), _writes(ns, b))
        from gateway import public_door

        forged = await _door(ns, "POST", f"/f/{public_door.mint_token()}/submit",
                             _post_body(ns, form_b, {"first_name": "X"}))
        monkeypatch.setattr(get_settings(), "public_door_orgs", a)
        off = await _submit(ns, form_b, {"first_name": "X", "email": "x@b.test"})
        page = await _door(ns, "GET", f"/f/{form_b['token']}")
        for res in (forged, off):
            assert (res.status_code, res.content) == (404, b'{"error":"not_found"}')
        assert (page.status_code, page.content) == (404, public_door.NOT_FOUND_PAGE)
        assert (_writes(ns, a), _writes(ns, b)) == before

    async def test_flag_off_and_mirror_write_nothing(self, ns, monkeypatch) -> None:
        from gateway import public_door

        a = ns.org_a
        form = await _form(ns, a)
        before = _writes(ns, a)
        unknown = await _door(ns, "GET", f"/f/{public_door.mint_token()}")
        monkeypatch.setattr(get_settings(), "crm_forms_orgs", ns.org_b)
        for res in (await _door(ns, "GET", f"/f/{form['token']}"),):
            assert (res.status_code, res.content) == (404, unknown.content)
        res = await _submit(ns, form, {"first_name": "X", "email": "x@a.test"})
        assert (res.status_code, res.content) == (404, b'{"error":"not_found"}')
        monkeypatch.setattr(get_settings(), "crm_forms_orgs", "*")
        _set_mode(ns, a, "mirror")
        page = await _door(ns, "GET", f"/f/{form['token']}")
        post = await _submit(ns, form, {"first_name": "X", "email": "x@a.test"})
        assert (page.status_code, page.content) == (404, unknown.content)
        assert (post.status_code, post.content) == (404, b'{"error":"not_found"}')
        assert _writes(ns, a) == before


# ── 5. The cap and the states ───────────────────────────────────────────────


@_DB_GATE
class TestTheStates:

    async def test_the_daily_cap_is_429_form_full(self, ns) -> None:
        form = await _form(ns, ns.org_a, daily_cap=1)
        assert (await _submit(ns, form, {"first_name": "A", "email": "a1@shop.test"})).status_code == 200
        res = await _submit(ns, form, {"first_name": "B", "email": "b1@shop.test"})
        assert (res.status_code, res.json()) == (429, {"error": "form_full"})
        assert _count(ns, "crm_form_submissions", ns.org_a) == 1

    async def test_a_closed_and_a_paused_form(self, ns) -> None:
        from gateway.routes.crm import form_page

        a = ns.org_a
        for act, words in (("pause", form_page.PAUSED_TEXT), ("close", form_page.CLOSED_TEXT)):
            form = await _form(ns, a, name=f"Form {act}")
            res = await _call(ns, _admin(a), "POST", f"/forms/{form['id']}/{act}")
            assert res.status_code == 200, res.text
            page = await _door(ns, "GET", f"/f/{form['token']}")
            assert page.status_code == 200 and words in page.text
            post = await _submit(ns, form, {"first_name": "A", "email": "a@shop.test"})
            assert (post.status_code, post.content) == (404, b'{"error":"not_found"}')
        assert _count(ns, "crm_form_submissions", a) == 0

    async def test_the_page_escapes_a_stored_script(self, ns) -> None:
        form = await _form(ns, ns.org_a, name="Contact" + XSS[:60])
        page = await _door(ns, "GET", f"/f/{form['token']}")
        assert page.status_code == 200
        assert page.text.count("<script") == 1 and "<img" not in page.text
        assert "frame-ancestors *" in page.headers["content-security-policy"]


# ── 6. The owner ────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheOwner:

    async def test_round_robin_gives_two_posts_two_owners_and_skips_a_member_who_left(self, ns) -> None:
        a = ns.org_a
        one, two, three = (f"rr{k}.{a[:8]}@s3-r8.test" for k in range(3))
        for email in (one, two, three):
            _member(ns, a, email)
        form = await _form(ns, a, owner_rule={"kind": "round_robin", "emails": [one, two, three]})
        _set_status(ns, a, two, "removed")
        for k in range(3):
            res = await _submit(ns, form, {"first_name": f"P{k}", "email": f"p{k}@shop.test"})
            assert res.status_code == 200
        owners = [r.owner_email for r in _q(
            ns, "SELECT owner_email FROM crm_leads WHERE organization_id = CAST(:o AS uuid) "
                "ORDER BY created_at, id", o=a)]
        assert owners == [one, three, one]
        cursor = _q(ns, "SELECT rr_cursor FROM crm_forms WHERE id = CAST(:f AS uuid)",
                    f=form["id"])[0].rr_cursor
        assert cursor == 1
        await _submit(ns, form, {"first_name": "P0", "email": "p0@shop.test", "message": "x"})
        assert _q(ns, "SELECT rr_cursor FROM crm_forms WHERE id = CAST(:f AS uuid)",
                  f=form["id"])[0].rr_cursor == 1, "a link does not move the cursor"

    async def test_two_round_robin_posts_at_once_get_two_owners(self, ns) -> None:
        import httpx

        a = ns.org_a
        one, two = (f"rq{k}.{a[:8]}@s3-r8.test" for k in range(2))
        for email in (one, two):
            _member(ns, a, email)
        form = await _form(ns, a, owner_rule={"kind": "round_robin", "emails": [one, two]})
        bodies = [_post_body(ns, form, {"first_name": f"Q{k}", "email": f"q{k}@shop.test"})
                  for k in range(2)]
        async with tenant_engine_scope(_app_dsn(ns)):
            transport = httpx.ASGITransport(app=_app())
            async with httpx.AsyncClient(transport=transport, base_url="https://forms.test") as c:
                answers = await asyncio.gather(*(
                    c.post(f"/f/{form['token']}/submit", content=json.dumps(b).encode(),
                           headers={"X-Real-IP": f"198.51.100.{k + 60}"})
                    for k, b in enumerate(bodies)))
        assert [r.status_code for r in answers] == [200, 200]
        owners = sorted(r.owner_email for r in _q(
            ns, "SELECT owner_email FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=a))
        assert owners == sorted([one, two])

    async def test_the_maker_is_the_fallback_and_with_no_admin_no_owner(self, ns) -> None:
        a = ns.org_a
        owner = f"owner.{a[:8]}@s3-r8.test"
        _member(ns, a, owner)
        form = await _form(ns, a, owner_rule={"kind": "member", "email": owner})
        _set_status(ns, a, owner, "removed")
        await _submit(ns, form, {"first_name": "F1", "email": "f1@shop.test"})
        _set_status(ns, a, _rep_email(a), "suspended")
        await _submit(ns, form, {"first_name": "F2", "email": "f2@shop.test"})
        rows = _q(ns, "SELECT l.owner_email, (SELECT count(*) FROM crm_activities t "
                      "WHERE t.lead_id = l.id) AS tasks FROM crm_leads l "
                      "WHERE l.organization_id = CAST(:o AS uuid) ORDER BY l.created_at, l.id", o=a)
        assert [(r.owner_email, r.tasks) for r in rows] == [(_rep_email(a), 1), (None, 0)]


@_DB_GATE
class TestTheFallbackOwner:
    """UX-1c (task 5558, FX-10 and FX-11): the earliest active admin."""

    async def _left(self, ns, org: str, **over: Any) -> dict[str, Any]:
        """A live form whose rule member and whose maker left."""
        gone = f"gone.{org[:8]}@s3-r8.test"
        _member(ns, org, gone)
        form = await _form(ns, org, **{"owner_rule": {"kind": "member", "email": gone}, **over})
        _set_status(ns, org, gone, "removed")
        _set_status(ns, org, _rep_email(org), "removed")
        return form

    def _people(self, ns, org: str) -> dict[str, str]:
        names = ("reader", "denied", "away", "first", "second")
        out = {n: f"{n}.{org[:8]}@s3-r8.test" for n in names}
        for email in out.values():
            _member(ns, org, email, "suspended" if email.startswith("away.") else "active")
        # Each of these joined before `second`, and none but `first` may own.
        _grant(ns, org, out["reader"], "admin:members:read", joined="2020-01-01T00:00:00+00:00")
        _grant(ns, org, out["denied"], "admin:*", joined="2020-01-02T00:00:00+00:00")
        _grant(ns, org, out["denied"], effect="deny")
        _grant(ns, org, out["away"], joined="2020-01-03T00:00:00+00:00")
        _grant(ns, org, out["first"], joined="2021-01-01T00:00:00+00:00")
        _grant(ns, org, out["second"], joined="2022-01-01T00:00:00+00:00")
        return out

    async def test_the_earliest_active_admin_of_this_org_gets_the_lead_and_the_task(
        self, ns,
    ) -> None:
        a, b = ns.org_a, ns.org_b
        theirs = f"boss.{b[:8]}@s3-r8.test"
        _member(ns, b, theirs)
        _grant(ns, b, theirs, joined="2000-01-01T00:00:00+00:00")
        who = self._people(ns, a)
        form = await self._left(ns, a)
        res = await _submit(ns, form, {"first_name": "F1", "email": "f1@shop.test"})
        assert res.status_code == 200, res.text
        assert _owned(ns, a) == [(who["first"], [who["first"]])]
        assert _owned(ns, b) == []

    async def test_a_role_that_grants_everything_counts(self, ns) -> None:
        a = ns.org_a
        boss = f"boss.{a[:8]}@s3-r8.test"
        _member(ns, a, boss)
        slug = f"ux1c-{uuid.uuid4().hex[:8]}"
        role = _exec(ns, "INSERT INTO org_role (organization_id, slug, display_name) VALUES "
                         "(CAST(:o AS uuid), :s, :s) RETURNING id", o=a, s=slug).scalar()
        try:
            _exec(ns, "INSERT INTO org_role_permission (role_id, permission, organization_id) "
                      "VALUES (CAST(:r AS uuid), '*', CAST(:o AS uuid))", r=str(role), o=a)
            _exec(ns, "INSERT INTO user_role (user_id, role_id, organization_id) "
                      "SELECT id, CAST(:r AS uuid), organization_id FROM app_user WHERE lower(email) = :e", r=str(role), e=boss)
            form = await self._left(ns, a)
            await _submit(ns, form, {"first_name": "F1", "email": "f1@shop.test"})
            assert _owned(ns, a) == [(boss, [boss])]
        finally:
            _exec(ns, "DELETE FROM org_role WHERE id = CAST(:r AS uuid)", r=str(role))

    async def test_an_active_maker_still_comes_before_an_admin(self, ns) -> None:
        a = ns.org_a
        self._people(ns, a)
        gone = f"gone.{a[:8]}@s3-r8.test"
        _member(ns, a, gone)
        form = await _form(ns, a, owner_rule={"kind": "member", "email": gone})
        _set_status(ns, a, gone, "removed")
        await _submit(ns, form, {"first_name": "F1", "email": "f1@shop.test"})
        assert _owned(ns, a) == [(_rep_email(a), [_rep_email(a)])]

    async def test_a_fallback_never_moves_the_round_robin_cursor(self, ns) -> None:
        a = ns.org_a
        who = self._people(ns, a)
        one, two = f"one.{a[:8]}@s3-r8.test", f"two.{a[:8]}@s3-r8.test"
        for email in (one, two):
            _member(ns, a, email)
        form = await _form(ns, a, owner_rule={"kind": "round_robin", "emails": [one, two]})
        _exec(ns, "UPDATE crm_forms SET rr_cursor = 1 WHERE id = CAST(:f AS uuid)", f=form["id"])
        for email in (one, two, _rep_email(a)):
            _set_status(ns, a, email, "removed")
        for n in (1, 2):
            await _submit(ns, form, {"first_name": f"F{n}", "email": f"f{n}@shop.test"})
        assert _owned(ns, a) == [(who["first"], [who["first"]])] * 2
        cursor = _q(ns, "SELECT rr_cursor FROM crm_forms WHERE id = CAST(:f AS uuid)",
                    f=form["id"])[0].rr_cursor
        assert cursor == 1

    async def test_a_match_keeps_its_active_owner_and_else_takes_the_fallback(self, ns) -> None:
        a = ns.org_a
        who = self._people(ns, a)
        for name, owner in (("kept", who["second"]), ("orphan", who["away"])):
            _exec(ns, "INSERT INTO crm_contacts (organization_id, first_name, email, owner_email) "
                      "VALUES (CAST(:o AS uuid), :n, :e, :w)",
                  o=a, n=name, e=f"{name}@shop.test", w=owner)
        form = await self._left(ns, a)
        for name in ("kept", "orphan"):
            await _submit(ns, form, {"first_name": name, "email": f"{name}@shop.test"})
        tasks = [r.created_by for r in _q(
            ns, "SELECT created_by FROM crm_activities WHERE organization_id = CAST(:o AS uuid) "
                "AND type = 'task' ORDER BY created_at, id", o=a)]
        assert tasks == [who["second"], who["first"]]

    async def test_a_failed_fallback_read_stores_the_lead_with_no_owner(
        self, ns, monkeypatch,
    ) -> None:
        from gateway.routes.crm import public_form

        a = ns.org_a
        self._people(ns, a)
        form = await self._left(ns, a)
        monkeypatch.setattr(public_form, "_ADMIN_CANDIDATES_SQL",
                            "SELECT no_such_column FROM app_user WHERE organization_id = "
                            "CAST(:org AS uuid)")
        res = await _submit(ns, form, {"first_name": "F1", "email": "f1@shop.test"})
        assert res.status_code == 200, res.text
        assert _owned(ns, a) == [(None, [])]
        assert [r.outcome for r in _q(
            ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
            f=form["id"])] == ["created"]


# ── 7 and 8. A broken mapping and a failed write ────────────────────────────


@_DB_GATE
class TestTheFailures:

    async def test_a_retired_custom_field_keeps_the_answer_on_the_submission(self, ns) -> None:
        a = ns.org_a
        _exec(ns, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type) "
                  "VALUES (CAST(:o AS uuid), 'lead', 'budget', 'Budget', 'text')", o=a)
        form = await _form(ns, a, fields=_fields(
            {"key": "budget", "label": "Budget", "type": "text",
             "maps_to": {"target_id": "lead", "field_key": "custom.budget"}}))
        _exec(ns, "UPDATE crm_field_defs SET retired_at = now() WHERE organization_id = CAST(:o AS uuid) "
                  "AND key = 'budget'", o=a)
        res = await _submit(ns, form, {"first_name": "Bo", "email": "bo@shop.test", "budget": "5 lakh",
                                       "old_field": "not for the task"})
        assert res.status_code == 200
        sub = _q(ns, "SELECT outcome, answers FROM crm_form_submissions "
                     "WHERE form_id = CAST(:f AS uuid)", f=form["id"])[0]
        assert sub.outcome == "needs_fix" and sub.answers["budget"] == "5 lakh"
        assert sub.answers["old_field"] == "not for the task"
        lead = _q(ns, "SELECT id, custom FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=a)[0]
        assert "budget" not in (lead.custom or {})
        # The answer of a broken mapping is a form field, so the task shows it.
        # The unknown key is not.
        task = _q(ns, "SELECT body FROM crm_activities WHERE lead_id = CAST(:l AS uuid)",
                  l=str(lead.id))[0]
        assert "Budget: 5 lakh" in task.body and "not for the task" not in task.body

    async def test_a_choice_is_stored_as_the_option_value_and_a_gone_one_still_posts(self, ns) -> None:
        """FX-6 (task 5559). A choice names an option by its label, and the lead
        holds the value. When the option leaves the list, the live form still
        takes the post: the lead is ``needs_fix`` and holds no such value."""
        a = ns.org_a
        _exec(ns, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, options) "
                  "VALUES (CAST(:o AS uuid), 'lead', 'tier', 'Tier', 'select', CAST(:v AS jsonb))",
              o=a, v=json.dumps([{"label": "Gold plan", "value": "gold-plan"}]))
        form = await _form(ns, a, fields=_fields(
            {"key": "tier", "label": "Tier", "type": "select", "options": ["Gold plan"],
             "maps_to": {"target_id": "lead", "field_key": "custom.tier"}}))
        res = await _submit(ns, form, {"first_name": "Ana", "email": "ana@buyer.test",
                                       "tier": "Gold plan"})
        assert res.status_code == 200, res.text
        lead = _q(ns, "SELECT custom FROM crm_leads WHERE email = 'ana@buyer.test'")[0]
        assert lead.custom["tier"] == "gold-plan"
        _exec(ns, "UPDATE crm_field_defs SET options = CAST(:v AS jsonb) WHERE key = 'tier' "
                  "AND organization_id = CAST(:o AS uuid)", o=a,
              v=json.dumps([{"label": "Gold plan", "value": "gold-plan", "retired": True}]))
        res = await _submit(ns, form, {"first_name": "Bo", "email": "bo@buyer.test",
                                       "tier": "Gold plan"})
        assert res.status_code == 200, res.text
        lead = _q(ns, "SELECT custom FROM crm_leads WHERE email = 'bo@buyer.test'")[0]
        assert "tier" not in (lead.custom or {})
        row = _q(ns, "SELECT outcome FROM crm_form_submissions WHERE organization_id = "
                     "CAST(:o AS uuid) ORDER BY created_at DESC LIMIT 1", o=a)[0]
        assert row.outcome == "needs_fix"

    async def test_a_choice_that_now_names_two_options_is_not_written(self, ns) -> None:
        """FX-6. The option "11-50" is renamed and a new option takes its old
        label. The live form still takes the post, and the lead takes neither
        option. The other answers are written."""
        a = ns.org_a
        one = {"label": "11-50", "value": "11-50"}
        _exec(ns, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, options) "
                  "VALUES (CAST(:o AS uuid), 'lead', 'size', 'Size', 'select', CAST(:v AS jsonb))",
              o=a, v=json.dumps([one]))
        form = await _form(ns, a, fields=_fields(
            {"key": "size", "label": "Size", "type": "select", "options": ["11-50"],
             "maps_to": {"target_id": "lead", "field_key": "custom.size"}}))
        _exec(ns, "UPDATE crm_field_defs SET options = CAST(:v AS jsonb) WHERE key = 'size' "
                  "AND organization_id = CAST(:o AS uuid)", o=a,
              v=json.dumps([{**one, "label": "11-100"}, {"label": "11-50", "value": "11-50-2"}]))
        res = await _submit(ns, form, {"first_name": "Cy", "email": "cy@buyer.test",
                                       "size": "11-50"})
        assert res.status_code == 200, res.text
        lead = _q(ns, "SELECT first_name, custom FROM crm_leads WHERE email = 'cy@buyer.test'")[0]
        assert lead.first_name == "Cy" and "size" not in (lead.custom or {})
        row = _q(ns, "SELECT outcome, answers FROM crm_form_submissions "
                     "WHERE organization_id = CAST(:o AS uuid)", o=a)[0]
        assert row.outcome == "needs_fix" and row.answers["size"] == "11-50"

    async def test_a_failed_full_write_makes_a_minimal_lead(self, ns, monkeypatch) -> None:
        """A statement error inside the full write aborts only its savepoint."""
        from gateway.routes.crm import form_lead

        real = form_lead.custom_for_create
        calls: list[int] = []

        async def broken(db: Any, slug: str, given: Any, *, system: bool = False) -> Any:
            calls.append(1)
            if len(calls) == 1:
                await db.execute(text("SELECT 1 / 0"))
            return await real(db, slug, given, system=system)

        monkeypatch.setattr(form_lead, "custom_for_create", broken)
        form = await _form(ns, ns.org_a)
        res = await _submit(ns, form, {"first_name": "Mo", "email": "mo@shop.test",
                                       "message": "Answer kept", "old_field": "not in it"})
        assert res.status_code == 200 and res.json()["ok"] is True
        lead = _q(ns, "SELECT id, first_name, email, description FROM crm_leads "
                      "WHERE organization_id = CAST(:o AS uuid)", o=ns.org_a)
        assert len(lead) == 1
        assert (lead[0].first_name, lead[0].email) == ("Mo", "mo@shop.test")
        assert "Message: Answer kept" in lead[0].description
        assert "old_field" not in lead[0].description and "not in it" not in lead[0].description
        sub = _q(ns, "SELECT outcome, record_id FROM crm_form_submissions "
                     "WHERE form_id = CAST(:f AS uuid)", f=form["id"])[0]
        assert (sub.outcome, str(sub.record_id)) == ("needs_fix", str(lead[0].id))
        assert _count(ns, "crm_activities", ns.org_a) == 1

    async def test_a_test_key_at_the_door_is_a_normal_post(self, ns) -> None:
        """CRM-M10-UX-4 (task 5014), criterion 11. The key at the top level and
        as an answer: the normal lead, task and submission row."""
        a = ns.org_a
        form = await _form(ns, a)
        res = await _submit(ns, form, {"first_name": "Ty", "email": "ty@shop.test",
                                       "is_test": True}, is_test=True)
        assert res.status_code == 200, res.text
        sub = _q(ns, "SELECT outcome, record_kind, record_id, answers FROM crm_form_submissions "
                     "WHERE form_id = CAST(:f AS uuid)", f=form["id"])
        assert [(s.outcome, s.record_kind) for s in sub] == [("created", "lead")]
        assert sub[0].answers["is_test"] is True, "an unknown answer stays on the submission"
        lead = _q(ns, "SELECT email, source FROM crm_leads WHERE id = CAST(:l AS uuid)",
                  l=str(sub[0].record_id))
        assert [(r.email, r.source) for r in lead] == [("ty@shop.test", "form")]
        assert _count(ns, "crm_activities", a) == 1

    async def test_a_lone_surrogate_is_400_and_writes_nothing(self, ns) -> None:
        """No UTF-8 write takes a lone surrogate. Before the door refused it,
        the store answered 503 on every retry."""
        a = ns.org_a
        form = await _form(ns, a)
        before = _writes(ns, a)
        for fields in ({"first_name": "Al\ud800"}, {"first_name": "Al", "x\udfff": "y"},
                       {"first_name": "Al", "old_field": "\udc00"}):
            res = await _submit(ns, form, fields)
            assert (res.status_code, res.json()) == (400, {"error": "invalid", "fields": {}})
        assert _writes(ns, a) == before

    async def test_no_lead_status_stores_failed_and_still_thanks(self, ns) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        good = await _submit(ns, form, {"first_name": "Ok", "email": "ok@shop.test"})
        _exec(ns, "DELETE FROM crm_activities WHERE organization_id = CAST(:o AS uuid)", o=a)
        _exec(ns, "DELETE FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=a)
        _exec(ns, "DELETE FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid)", o=a)
        res = await _submit(ns, form, {"first_name": "Lu", "email": "lu@shop.test"})
        assert (res.status_code, res.content) == (good.status_code, good.content)
        outcomes = sorted(r.outcome for r in _q(
            ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
            f=form["id"]))
        assert outcomes == ["created", "failed"]
        assert _count(ns, "crm_leads", a) == 0

    async def test_a_failed_submission_insert_is_503_and_writes_nothing(self, ns, monkeypatch) -> None:
        from gateway.routes.crm import public_form

        a = ns.org_a
        form = await _form(ns, a)
        before = _writes(ns, a)
        monkeypatch.setattr(public_form, "_INSERT_SQL",
                            public_form._INSERT_SQL.replace("address_hash)", "no_such_column)"))
        res = await _submit(ns, form, {"first_name": "Zed", "email": "zed@shop.test"})
        assert (res.status_code, res.json()) == (503, {"error": "unavailable"})
        assert _writes(ns, a) == before, "the lead rolls back with the row"
        total = _q(ns, "SELECT submissions_total, rr_cursor FROM crm_forms WHERE id = CAST(:f AS uuid)",
                   f=form["id"])[0]
        assert total.submissions_total == 0


# ── 9. The member preview ───────────────────────────────────────────────────


@_DB_GATE
class TestThePreview:

    async def test_a_member_reads_the_preview_and_company_b_does_not(self, ns) -> None:
        a = ns.org_a
        res = await _call(ns, _rep(a), "POST", "/forms", {
            "name": "Draft" + XSS[:40], "fields": _fields()})
        form = res.json()
        page = await _call(ns, _rep(a), "GET", f"/forms/{form['id']}/preview")
        assert page.status_code == 200, page.text
        assert page.headers["content-type"].startswith("text/html")
        csp = page.headers["content-security-policy"]
        assert "sandbox" in csp and "script-src" not in csp
        assert "<script" not in page.text and "<img" not in page.text
        assert 'for="f_first_name"' in page.text
        other = await _call(ns, _rep(ns.org_b), "GET", f"/forms/{form['id']}/preview")
        assert other.status_code == 404


# ── 10. The look of the hosted page (WF-1a, task 5891) ──────────────────────


@_DB_GATE
class TestTheLook:

    async def test_the_page_shows_the_headline_and_the_logo_of_its_org_only(self, ns) -> None:
        """R5, R8: the door reads the branding row in the session of the org
        of the token. Company B has no logo, so its page shows none. Each form
        still takes a post."""
        import base64

        uri = "data:image/png;base64," + base64.b64encode(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x40\x00\x00\x00\x20\x08\x06"
            + b"\x00" * 64).decode()
        with ns.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO org_settings (organization_id, key, value) VALUES "
                "(CAST(:o AS uuid), 'branding', CAST(:v AS jsonb)) "
                "ON CONFLICT (organization_id, key) DO UPDATE SET value = EXCLUDED.value"),
                {"o": ns.org_a, "v": json.dumps({"logo": {"dataUri": uri}})})
        try:
            for org, shows in ((ns.org_a, True), (ns.org_b, False)):
                form = await _form(ns, org, name="Q4 internal test",
                                   design={"headline": "Get a quote", "logo": True})
                page = await _door(ns, "GET", f"/f/{form['token']}")
                assert page.status_code == 200, page.text
                assert "Q4 internal test" not in page.text
                assert "<title>Get a quote</title>" in page.text
                assert (f'src="{uri}"' in page.text) is shows, org
                csp = page.headers["content-security-policy"]
                assert ("img-src data:" in csp) is shows, csp
                done = await _submit(ns, form, {"first_name": "Asha", "email": "a@s3-r8.test"})
                assert (done.status_code, done.json()["ok"]) == (200, True), done.text
        finally:
            with ns.admin_engine.begin() as c:
                c.execute(text("DELETE FROM org_settings WHERE organization_id = "
                               "CAST(:o AS uuid) AND key = 'branding'"), {"o": ns.org_a})


# ── 11. S3b: the "form submitted" event ─────────────────────────────────────


@pytest.fixture
def events(ns, monkeypatch):
    """A sink on the real bus that reads, at emit time, the record and the
    submission row through the ADMIN engine: a second connection, which sees
    only committed rows. It also notes the bound tenant. The flag is on for
    each org."""
    from types import SimpleNamespace

    from acb_common.db import current_tenant
    from gateway import core_events
    from ingestion import event_hooks

    monkeypatch.setattr(core_events, "get_settings",
                        lambda: SimpleNamespace(core_events_orgs="*"))
    got: list[tuple[str, str, dict[str, Any], Any, Any]] = []

    async def _sink(source: str, event_type: str, payload: dict[str, Any]) -> None:
        rid = payload.get("record_id")
        lead = _q(ns, "SELECT id FROM crm_leads WHERE id = CAST(:r AS uuid)", r=rid) if rid else []
        sub = _q(ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
                     "AND record_id = CAST(:r AS uuid) ORDER BY created_at",
                 f=payload["form_id"], r=rid) if rid else []
        got.append((source, event_type, payload, current_tenant(),
                    (len(lead), [r.outcome for r in sub])))

    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(_sink)
    yield got
    event_hooks.clear_event_sinks()


@_DB_GATE
class TestTheEvent:

    async def test_a_new_lead_emits_once_after_the_commit(self, ns, events) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        res = await _submit(ns, form, {"first_name": "Asha", "email": "asha@event.test",
                                       "message": "visitor words"})
        assert res.status_code == 200, res.text
        lead_id = str(_q(ns, "SELECT id FROM crm_leads WHERE organization_id = CAST(:o AS uuid)",
                         o=a)[0].id)
        ((source, event_type, payload, bound, visible),) = events
        assert (source, event_type) == ("crm", "crm.form.submitted")
        assert payload == {"form_id": form["id"], "target": "lead", "record_kind": "lead",
                           "record_id": lead_id, "outcome": "created", "tag": "stall",
                           "organization_id": a}
        assert bound == a, "the task binds the org of the door row"
        assert visible == (1, ["created"]), "the record and the row are committed at emit time"
        assert "visitor words" not in repr(payload) and "asha" not in repr(payload)

    async def test_a_match_links_and_emits_and_a_duplicate_does_not(self, ns, events) -> None:
        form = await _form(ns, ns.org_a)
        fields = {"first_name": "Asha", "email": "asha@event.test"}
        await _submit(ns, form, fields)
        await _submit(ns, form, {**fields, "message": "second"})
        await _submit(ns, form, {**fields, "message": "second"})
        outcomes = [e[2]["outcome"] for e in events]
        assert outcomes == ["created", "linked"], outcomes
        assert events[1][4][0] == 1

    async def test_a_honeypot_hit_and_a_503_emit_nothing(self, ns, events, monkeypatch) -> None:
        from gateway.routes.crm import public_form

        form = await _form(ns, ns.org_a)
        hit = await _submit(ns, form, {"first_name": "Bot", "email": "bot@event.test"},
                            hp="http://spam.example")
        assert hit.status_code == 200
        monkeypatch.setattr(public_form, "_INSERT_SQL",
                            public_form._INSERT_SQL.replace("address_hash)", "no_such_column)"))
        res = await _submit(ns, form, {"first_name": "Zed", "email": "zed@event.test"})
        assert res.status_code == 503
        assert events == []

    async def test_the_flag_off_emits_nothing(self, ns, events, monkeypatch) -> None:
        from types import SimpleNamespace

        from gateway import core_events

        monkeypatch.setattr(core_events, "get_settings",
                            lambda: SimpleNamespace(core_events_orgs=""))
        form = await _form(ns, ns.org_a)
        res = await _submit(ns, form, {"first_name": "Off", "email": "off@event.test"})
        assert res.status_code == 200
        assert events == []

    async def test_the_real_dispatcher_starts_the_workflow_of_org_a_only(self, ns, monkeypatch) -> None:
        """The demo of S3b, on the app role: a published workflow of each org
        listens for the event. A post to a form of org A starts the run of
        org A, with the ids and the tag, and org B starts nothing."""
        from types import SimpleNamespace

        import httpx
        from gateway import core_events
        from gateway.routes.workflows import triggers, unattended
        from ingestion import event_hooks

        from tests.unit.test_workflows_triggers_r8 import _drain_runs, _trivial

        monkeypatch.setattr(core_events, "get_settings",
                            lambda: SimpleNamespace(core_events_orgs="*"))
        monkeypatch.setattr(unattended, "get_settings", lambda: SimpleNamespace(
            workflow_unattended_orgs=f"{ns.org_a},{ns.org_b}"))
        monkeypatch.delenv("WORKFLOW_SCHEDULER_ENABLED", raising=False)
        wf: dict[str, str] = {}
        graph = json.dumps(_trivial())
        for tag, org in (("A", ns.org_a), ("B", ns.org_b)):
            wid = str(uuid.uuid4())
            _exec(ns, "INSERT INTO workflows (id, name, description, owner_email, status, "
                      "latest_version, hook_token, organization_id) VALUES (CAST(:id AS uuid), :n, "
                      "'', :o, 'published', 1, :t, CAST(:org AS uuid))",
                  id=wid, n=f"Form in {tag}", o=_rep_email(org), t=f"s3b-{uuid.uuid4().hex}", org=org)
            _exec(ns, "INSERT INTO workflow_versions (workflow_id, version, serialized, "
                      "published_by, organization_id) VALUES (CAST(:w AS uuid), 1, "
                      "CAST(:s AS jsonb), 'seed', CAST(:org AS uuid))", w=wid, s=graph, org=org)
            _exec(ns, "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, "
                      "organization_id) VALUES (CAST(:w AS uuid), 'event', CAST(:c AS jsonb), "
                      "true, CAST(:org AS uuid))", w=wid, org=org,
                  c=json.dumps({"source": "crm", "event_type": "crm.form.submitted"}))
            wf[tag] = wid
        event_hooks.clear_event_sinks()
        event_hooks.register_event_sink(triggers.dispatch_event)
        try:
            form = await _form(ns, ns.org_a)
            body = _post_body(ns, form, {"first_name": "Run", "email": "run@event.test"})
            async with tenant_engine_scope(_app_dsn(ns)):
                transport = httpx.ASGITransport(app=_app())
                async with httpx.AsyncClient(transport=transport, base_url="https://forms.test",
                                             headers={"X-Real-IP": "198.51.100.30"}) as client:
                    res = await client.post(f"/f/{form['token']}/submit",
                                            content=json.dumps(body).encode())
                await _drain_runs()
            assert res.status_code == 200, res.text
            lead_id = str(_q(ns, "SELECT id FROM crm_leads WHERE organization_id = CAST(:o AS uuid)",
                             o=ns.org_a)[0].id)
            runs_a = _q(ns, "SELECT status, trigger_kind, started_by, trigger_payload, "
                            "CAST(organization_id AS text) AS org FROM workflow_runs "
                            "WHERE workflow_id = CAST(:w AS uuid)", w=wf["A"])
            assert len(runs_a) == 1
            run = runs_a[0]
            assert (run.status, run.trigger_kind, run.started_by, run.org) == (
                "succeeded", "event", "event:crm", ns.org_a)
            payload = run.trigger_payload
            assert (payload["form_id"], payload["record_id"], payload["tag"], payload["outcome"]) == (
                form["id"], lead_id, "stall", "created")
            assert _q(ns, "SELECT 1 FROM workflow_runs WHERE workflow_id = CAST(:w AS uuid)",
                      w=wf["B"]) == []
        finally:
            event_hooks.clear_event_sinks()
            ids = list(wf.values())
            for table, col in (("workflow_runs", "workflow_id"), ("workflow_triggers", "workflow_id"),
                               ("workflow_versions", "workflow_id"), ("workflows", "id")):
                _exec(ns, f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))", ids=ids)


# ── 12. A post waits a short time for a lock (task 6064) ────────────────────


def _waiting(p: Any) -> int:
    """The sessions of the database that wait for a lock now."""
    return int(_q(p, "SELECT count(*) AS n FROM pg_stat_activity WHERE datname = "
                     "current_database() AND wait_event_type = 'Lock'")[0].n)


def _lock_form_row(c: Any, form_id: str) -> None:
    c.execute(text("SELECT 1 FROM crm_forms WHERE id = CAST(:f AS uuid) FOR UPDATE"), {"f": form_id})


def _lock_person(c: Any, org: str, email: str) -> None:
    c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
              {"k": f"crm-form:{org}:email:{email}"})


@_DB_GATE
class TestTheLockBound:
    """The form row and the person of a lead post wait 1 s at most, as a post
    to a module does. Mutations: let ``form_wait`` return ``nullcontext()`` ->
    the first test never ends -> red. Drop the bound of ``form_lead.lock_key``
    -> the second test never ends -> red. Make ``form_wait`` a wait of 30 s
    -> the first test is red on its time."""

    async def test_a_busy_form_row_gives_503_and_no_session_waits(self, ns) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        began = time.monotonic()
        with ns.admin_engine.connect() as c, c.begin() as held:
            _lock_form_row(c, form["id"])
            res = await asyncio.wait_for(_submit(ns, form, {"first_name": "Mia",
                                                            "email": "mia@lock.test"}), 30)
            assert _waiting(ns) == 0, "the post gave its connection back"
            held.rollback()
        assert time.monotonic() - began < 15
        assert (res.status_code, res.json()) == (503, {"error": "unavailable"})
        assert _writes(ns, a) == (0, 0, 0, 0), "nothing is written"
        assert _count(ns, "crm_leads", a) == 0

    async def test_the_same_key_after_a_503_stores_once(self, ns) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        key = "k3y-Of_A-Page-Load-0603"
        mia = {"first_name": "Mia", "email": "mia@lock.test"}
        with ns.admin_engine.connect() as c, c.begin() as held:
            _lock_form_row(c, form["id"])
            busy = await asyncio.wait_for(_submit(ns, form, mia, idem=key), 30)
            held.rollback()
        assert busy.status_code == 503
        first = await _submit(ns, form, mia, idem=key)
        again = await _submit(ns, form, mia, idem=key)
        assert (first.status_code, again.status_code) == (200, 200)
        assert again.content == first.content, "the replay gets the same bytes"
        assert _count(ns, "crm_leads", a) == 1 and _count(ns, "crm_form_submissions", a) == 1
        keys = [r.idem_key for r in _q(ns, "SELECT idem_key FROM crm_form_submissions "
                                           "WHERE form_id = CAST(:f AS uuid)", f=form["id"])]
        assert keys == [key]

    async def test_a_busy_person_keeps_the_answers_and_no_session_waits(self, ns) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        with ns.admin_engine.connect() as c, c.begin() as held:
            _lock_person(c, a, "mia@lock.test")
            res = await asyncio.wait_for(_submit(ns, form, {"first_name": "Mia",
                                                            "email": "mia@lock.test",
                                                            "message": "Call me"}), 30)
            assert _waiting(ns) == 0, "the post gave its connection back"
            held.rollback()
        assert (res.status_code, res.json()) == (200, {"ok": True, "message": "Thanks. We will call."})
        (sub,) = _q(ns, "SELECT outcome, answers FROM crm_form_submissions "
                        "WHERE form_id = CAST(:f AS uuid)", f=form["id"])
        assert sub.outcome == "failed" and "Call me" in json.dumps(sub.answers)
        # With the queue off the row stays ``failed``. With it on, ``retrying``.
        assert _count(ns, "crm_leads", a) == 0, "no half lead"
        assert _waiting(ns) == 0

    async def test_a_free_lock_posts_as_before(self, ns) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        res = await _submit(ns, form, {"first_name": "Mia", "email": "mia@lock.test"})
        assert res.status_code == 200
        assert [r.outcome for r in _q(ns, "SELECT outcome FROM crm_form_submissions "
                                          "WHERE form_id = CAST(:f AS uuid)", f=form["id"])] == ["created"]
        assert _count(ns, "crm_leads", a) == 1
