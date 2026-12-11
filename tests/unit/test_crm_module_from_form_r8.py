"""R8 — a module that a web form makes (WF-2d, task 5897).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2d build
notes". Code: ``routes/crm/form_new_module.py``. The hermetic half is
``test_crm_module_from_form.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real door and the
real ``/crm`` router:

1. Five questions give a module with five mapped fields, and the form sends its
   answers there. An answer from the public door makes one record and one contact.
2. ONE transaction. A stale version, a name that exists, a full company, a busy
   store and a fault at the map step each leave no module and the old form.
3. Two calls at once make one module.
4. A form of company B is 404. A member who is no CRM admin is 403. Off either
   flag, the route is 404.
5. A live form moves: the link stays, the old lead stays, and the checks of a
   publish run. A closed form makes no module.
6. The edits that are not saved go in with the module, or not at all.
7. With the module gone, the answer still makes the contact.

Mutations (R7): drop the version check -> ``test_r8_a_stale_version...``. Catch
the fault inside the session -> ``test_r8_a_fault_at_the_map_step...``. Drop the
admin check -> ``test_r8_a_member_who_is_no_admin...``. Drop ``also`` at the
door -> ``test_r8_five_questions...``.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_form_module_r8 import (
    _contacts,
    _drop_modules,
    _notes,
    _records,
    _rows,
    _subs,
    mods,  # noqa: F401 — a fixture
)
from tests.unit.test_crm_form_routing_r8 import _lead_pipe, _routing, _rule
from tests.unit.test_crm_forms_r8 import (
    _admin,
    _app_dsn,
    _call,
    _code,
    _exec,
    _q,
    _rep,
    _rep_email,
    _set_mode,
)
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _form,
    _submit,
    events,
    ns,
)
from tests.unit.test_crm_public_form_retry_r8 import rq  # noqa: F401 — a fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

THANKS = {"ok": True, "message": "Thanks. We will call."}
NAME = "Event sign-up"
ASHA = {"name": "Asha Rao", "mail": "Asha@Shop.test", "tel": "+91 98450 12345",
        "firm": "Shop Ltd", "slot": "Morning"}

#: The five questions of the form. The first three save to the lead today.
QUESTIONS: list[dict[str, Any]] = [
    {"key": "name", "label": "Name", "type": "text", "required": True,
     "maps_to": {"target_id": "lead", "field_key": "last_name"}},
    {"key": "mail", "label": "Work email", "type": "email", "required": True,
     "maps_to": {"target_id": "lead", "field_key": "email"}},
    {"key": "tel", "label": "Phone", "type": "phone"},
    {"key": "firm", "label": "Company", "type": "text"},
    {"key": "slot", "label": "Session", "type": "select", "options": ["Morning", "Evening"]},
]
#: The fields that the dialog sends: each question but the one called "Name".
PICKS = [{"question": "mail", "label": "Work email"}, {"question": "tel", "label": "Phone"},
         {"question": "firm", "label": "Company"}, {"question": "slot", "label": "Session"}]


async def _draft(p: Any, org: str, **over: Any) -> dict[str, Any]:
    body = {"name": "Sign up for the event", "fields": QUESTIONS,
            "thank_you": {"kind": "message", "text": "Thanks. We will call."},
            "privacy_contact": "hello@shop.test", "source_tags": ["stall"], **over}
    res = await _call(p, _rep(org), "POST", "/forms", body)
    assert res.status_code == 201, res.text
    return res.json()


def _body(form: dict[str, Any], **over: Any) -> dict[str, Any]:
    return {"version": form["version"], "name": NAME, "fields": PICKS, **over}


async def _make(p: Any, org: str, form: dict[str, Any], *, user: Any = None, **over: Any) -> Any:
    return await _call(p, user or _admin(org), "POST", f"/forms/{form['id']}/module",
                       _body(form, **over))


def _world(p: Any, org: str) -> dict[str, Any]:
    """What a module leaves in *org*: each Studio object, the package row, the
    form and the history. A superuser read. Two equal worlds say that nothing
    stayed of a call."""
    return {
        "objects": [tuple(r) for r in _q(
            p, "SELECT o.name, o.label FROM studio_objects o JOIN apps a ON a.id = o.package_id "
               "WHERE a.organization_id = CAST(:o AS uuid) AND o.name LIKE 'm\\_%' "
               "ORDER BY o.name", o=org)],
        "package": [str(r.manifest) for r in _q(
            p, "SELECT manifest FROM apps WHERE organization_id = CAST(:o AS uuid) "
               "AND owner_email = 'system:crm'", o=org)],
        "forms": [tuple(str(v) for v in r) for r in _q(
            p, "SELECT id, target, version, status, fields, token, updated_at FROM crm_forms "
               "WHERE organization_id = CAST(:o AS uuid) ORDER BY id", o=org)],
        "history": _q(p, "SELECT count(*) AS n FROM crm_change_log "
                         "WHERE organization_id = CAST(:o AS uuid)", o=org)[0].n,
    }


def _objects(p: Any, org: str) -> list[tuple[str, str]]:
    return _world(p, org)["objects"]


# ── 1. Five questions, one module, one answer ───────────────────────────────


async def test_r8_five_questions_give_a_module_with_five_mapped_fields(mods, events) -> None:
    a, b = mods.org_a, mods.org_b
    form, before_b = await _draft(mods, a), _world(mods, b)
    res = await _make(mods, a, form)
    assert res.status_code == 201, res.text
    made, target = res.json()["form"], res.json()["target"]
    module = made["target"]
    assert target["target_id"] == module and target["label"] == NAME
    assert _objects(mods, a) == [(module, NAME)]
    assert (made["status"], made["version"], made["lead_pipeline_id"], made["routing"]) == (
        "draft", form["version"] + 1, None, None)

    # Each question fills a field of the module, and three of them the person too.
    def to(key: str, also: str | None = None) -> dict[str, str]:
        return {"target_id": module, "field_key": f"module.{key}", **({"also": also} if also else {})}

    assert {f["key"]: f["maps_to"] for f in made["fields"]} == {
        "name": to("name", "contact.last_name"), "mail": to("work_email", "contact.email"),
        "tel": to("phone", "contact.phone"), "firm": to("company"), "slot": to("session")}
    page = (await _call(mods, _rep(a), "GET", f"/modules/{module}/records")).json()
    own = [(d["label"], d["type"]) for d in page["field_defs"]]
    assert own == [("Stage", "select"), ("Contact", "lookup"), ("Answers", "textarea"),
                   ("Work email", "email"), ("Phone", "phone"), ("Company", "text"),
                   ("Session", "text")], "a dropdown is kept as text"
    assert page["field_defs"][0]["options"] == ["New", "In progress", "Done"]
    each = {f["field_key"] for f in target["fields"]}
    assert {f["maps_to"]["field_key"] for f in made["fields"]} <= each

    # The editor saves the form that it got. Nothing is lost.
    saved = await _call(mods, _rep(a), "PATCH", f"/forms/{form['id']}", {
        "version": made["version"], "fields": made["fields"], "target": module})
    assert saved.status_code == 200 and saved.json()["fields"] == made["fields"], saved.text

    live = await _call(mods, _admin(a), "POST", f"/forms/{form['id']}/publish")
    assert live.status_code == 200, live.text
    sent = await _submit(mods, live.json(), ASHA)
    assert (sent.status_code, sent.json()) == (200, THANKS)
    (record,), (contact,) = _records(mods, a), _contacts(mods, a)
    assert record.module == module and record.created_by == "system:form"
    assert {k: v for k, v in record.data.items() if k not in ("added_at", "answers")} == {
        "name": "Asha Rao", "stage": "New", "owner": _rep_email(a),
        "contact": {"id": str(contact.id)}, "work_email": "asha@shop.test",
        "phone": "+919845012345", "company": "Shop Ltd", "session": "Morning"}
    assert contact.email == "asha@shop.test"
    assert "Asha Rao" in f"{contact.first_name} {contact.last_name or ''}"
    (sub,) = _subs(mods, form)
    assert (sub.outcome, sub.record_kind, str(sub.record_id)) == ("created", module, str(record.id))
    assert _rows(mods, a)[2:4] == (0, 0), "no lead and no deal"
    assert _world(mods, b) == before_b, "company B gets nothing"

    # The same person again links to the same contact.
    await _submit(mods, live.json(), {**ASHA, "slot": "Evening"})
    assert [s.outcome for s in _subs(mods, form)] == ["created", "linked"]
    assert len(_contacts(mods, a)) == 1 and len(_records(mods, a)) == 2


async def test_r8_the_history_holds_the_module_and_the_form(mods) -> None:
    a = mods.org_a
    form = await _draft(mods, a)
    assert (await _make(mods, a, form)).status_code == 201
    rows = _q(mods, "SELECT area, action, summary, reversible FROM crm_change_log "
                    "WHERE organization_id = CAST(:o AS uuid) ORDER BY at DESC, id LIMIT 2", o=a)
    assert {(r.area, r.action, r.reversible) for r in rows} == {
        ("module", "create", False), ("form", "change", False)}
    assert any(r.summary == f'Made the module "{NAME}"' or NAME in r.summary for r in rows)


async def test_r8_a_question_that_is_taken_out_makes_no_field(mods) -> None:
    """The phone has no field now. It still finds the person, as WF-2c does. The
    company has no place, so its answer stays in "Answers"."""
    a = mods.org_a
    form = await _draft(mods, a)
    res = await _make(mods, a, form, stages=["Registered", "Came"], fields=[
        {"question": "mail", "label": "Email of the guest"}])
    assert res.status_code == 201, res.text
    made = res.json()["form"]
    places = {f["key"]: f["maps_to"] for f in made["fields"]}
    assert places["mail"]["field_key"] == "module.email_of_the_guest"
    assert places["tel"] == {"target_id": made["target"], "field_key": "contact.phone"}
    assert places["firm"] is None and places["slot"] is None
    live = (await _call(mods, _admin(a), "POST", f"/forms/{form['id']}/publish")).json()
    await _submit(mods, live, ASHA)
    (record,) = _records(mods, a)
    assert record.data["stage"] == "Registered" and "company" not in record.data
    assert "Company: Shop Ltd" in record.data["answers"]
    assert len(_contacts(mods, a)) == 1


# ── 2. One transaction ──────────────────────────────────────────────────────


async def test_r8_a_stale_version_is_409_and_makes_no_module(mods) -> None:
    a = mods.org_a
    form = await _draft(mods, a)
    newer = await _call(mods, _rep(a), "PATCH", f"/forms/{form['id']}", {
        "version": form["version"], "name": "Another name"})
    assert newer.status_code == 200
    before = _world(mods, a)
    res = await _make(mods, a, form)
    assert (res.status_code, _code(res)) == (409, "version_conflict")
    assert _world(mods, a) == before and _objects(mods, a) == []


async def test_r8_a_fault_at_the_map_step_leaves_no_module(mods, monkeypatch) -> None:
    """The module is made, and then the write of the form fails. The database
    still holds the old form and no module, no field and no history row."""
    from gateway.routes.crm import form_new_module

    a = mods.org_a
    form = await _draft(mods, a)
    before, seen = _world(mods, a), []

    async def broken(db: Any, *_args: Any) -> Any:
        seen.append((await db.execute(text(
            "SELECT count(*) FROM studio_objects WHERE name LIKE 'm\\_%'"))).scalar_one())
        raise RuntimeError("the form did not save")

    monkeypatch.setattr(form_new_module, "save_change", broken)
    with pytest.raises(RuntimeError, match="did not save"):
        await _make(mods, a, form)
    assert seen == [1], "non-vacuity: the module was there inside the transaction"
    assert _world(mods, a) == before and _objects(mods, a) == []


async def test_r8_a_refusal_at_the_map_step_leaves_no_module(mods) -> None:
    """A real refusal of the last step: a live form needs its privacy contact."""
    a = mods.org_a
    form = await _form(mods, a, fields=QUESTIONS)
    before = _world(mods, a)
    res = await _make(mods, a, form, changes={"privacy_contact": None})
    assert (res.status_code, _code(res)) == (422, "privacy_contact_required")
    assert _world(mods, a) == before


async def test_r8_a_name_that_exists_is_refused_and_the_form_stays(mods) -> None:
    a = mods.org_a
    first, second = await _draft(mods, a), await _draft(mods, a)
    assert (await _make(mods, a, first)).status_code == 201
    before = _world(mods, a)
    for name in (NAME, f"  {NAME.upper()} ", "Deals", "companies"):
        res = await _make(mods, a, second, name=name)
        assert (res.status_code, _code(res)) == (409, "module_name_taken"), name
        assert res.json()["detail"]["field"] == "name"
    assert _world(mods, a) == before
    ok = await _make(mods, a, second, name="Second list")
    assert ok.status_code == 201, "the same version still works after a refusal"


async def test_r8_a_full_company_is_refused_in_words(mods, monkeypatch) -> None:
    from gateway.studio import packages_store

    a = mods.org_a
    form = await _draft(mods, a)
    before = _world(mods, a)
    monkeypatch.setattr(packages_store, "MAX_ORG_OBJECTS", 0)
    res = await _make(mods, a, form)
    assert (res.status_code, _code(res)) == (409, "module_no_room")
    assert _world(mods, a)["forms"] == before["forms"] and _objects(mods, a) == []


async def test_r8_a_busy_store_is_503_and_frees_the_form_row(mods) -> None:
    """A publish of a Studio app holds the org lock for seconds. The call gives
    up, so the form row is free for the next visitor."""
    a = mods.org_a
    form = await _draft(mods, a)
    # The anchor row first, so the wait is the one for the org lock.
    other = await _draft(mods, a)
    assert (await _make(mods, a, other, name="First list")).status_code == 201
    before = _world(mods, a)
    with mods.admin_engine.connect() as c, c.begin() as held:
        c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended("
                       "'studio_objects:' || :o, 0))"), {"o": a})
        res = await asyncio.wait_for(_make(mods, a, form), 60)
        held.rollback()
    assert (res.status_code, _code(res)) == (503, "store_busy")
    assert _world(mods, a) == before
    assert (await _make(mods, a, form)).status_code == 201, "the next call goes through"


@pytest.mark.parametrize("over,status,code,field", [
    ({"name": "   "}, 422, "name_invalid", "name"),
    ({"name": "x" * 41}, 422, "name_invalid", "name"),
    ({"stages": []}, 422, "stage_invalid", "stages"),
    ({"fields": [{"question": "mail", "label": "Stage"}]}, 422, "field_invalid", "Stage"),
    ({"fields": [{"question": "mail", "label": "A"}, {"question": "tel", "label": "a"}]},
     422, "field_invalid", "a"),
    ({"fields": [{"question": "gone", "label": "Gone"}]}, 422, "question_unknown", "Gone"),
    ({"fields": [{"question": "mail", "label": "A"}, {"question": "mail", "label": "B"}]},
     422, "question_twice", "B"),
    ({"fields": [{"question": "mail", "label": "#ff0000"}]}, 422, "field_invalid", "#ff0000"),
    ({"changes": {"fields": []}}, 422, "form_no_questions", None),
])
async def test_r8_each_refusal_names_its_part_and_leaves_nothing(
        mods, over: dict[str, Any], status: int, code: str, field: str | None) -> None:
    a = mods.org_a
    form = await _draft(mods, a)
    before = _world(mods, a)
    res = await _make(mods, a, form, **over)
    assert (res.status_code, _code(res)) == (status, code), res.text
    assert res.json()["detail"].get("field") == field
    assert res.json()["detail"]["message"].strip()
    assert _world(mods, a) == before


async def test_r8_a_form_with_no_question_is_refused(mods) -> None:
    a = mods.org_a
    form = await _draft(mods, a, fields=[])
    res = await _make(mods, a, form, fields=[])
    assert (res.status_code, _code(res)) == (422, "form_no_questions")
    assert "Add one" in res.json()["detail"]["message"] and _objects(mods, a) == []


# ── 3. Two calls at once ────────────────────────────────────────────────────


async def test_r8_two_calls_at_once_make_one_module(mods) -> None:
    """A double click. The second call waits for the form row, and then its
    version is old."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    a = mods.org_a
    form = await _draft(mods, a)
    user = _admin(a)

    async def caller() -> Any:
        bind_tenant(a)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(mods)):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://crm.test") as client:
                got = await asyncio.gather(*(client.post(
                    f"/crm/forms/{form['id']}/module", json=_body(form, name=name))
                    for name in ("List one", "List two")))
    finally:
        release_tenant(scope)
    assert sorted(r.status_code for r in got) == [201, 409]
    assert len(_objects(mods, a)) == 1


@_DB_GATE
async def test_r8_a_form_with_changes_that_wait_makes_no_module(mods, monkeypatch) -> None:
    """WF-3c (task 6092): the new module would not know the changes of a draft.
    Mutation: drop ``refuse_pending`` from the route -> 201 -> red."""
    a = mods.org_a
    form = await _draft(mods, a)
    _exec(mods, "UPDATE crm_forms SET pending = '{\"name\": \"Later\"}' WHERE id = CAST(:f AS uuid)",
          f=form["id"])
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
    res = await _call(mods, _admin(a), "POST", f"/forms/{form['id']}/module", _body(form))
    assert (res.status_code, _code(res)) == (409, "draft_pending"), res.text
    assert _objects(mods, a) == []
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "", raising=False)
    res = await _call(mods, _admin(a), "POST", f"/forms/{form['id']}/module", _body(form))
    assert res.status_code == 201, res.text


# ── 4. Who may ──────────────────────────────────────────────────────────────


async def test_r8_a_form_of_company_b_is_404(mods) -> None:
    a, b = mods.org_a, mods.org_b
    theirs = await _draft(mods, b)
    before_a, before_b = _world(mods, a), _world(mods, b)
    res = await _make(mods, a, theirs)
    assert res.status_code == 404 and NAME not in res.text
    for wrong in ("not-an-id", "00000000-0000-4000-8000-000000000000"):
        assert (await _make(mods, a, {"id": wrong, "version": 1})).status_code == 404
    assert _world(mods, a) == before_a and _world(mods, b) == before_b


async def test_r8_a_member_who_is_no_admin_is_refused(mods) -> None:
    """The member may edit this draft, and may not make a module."""
    a = mods.org_a
    form = await _draft(mods, a)
    before = _world(mods, a)
    res = await _make(mods, a, form, user=_rep(a))
    assert (res.status_code, _code(res)) == (403, "not_crm_admin")
    assert "Only a CRM admin can make a module" in res.json()["detail"]["message"]
    assert _world(mods, a) == before


@pytest.mark.parametrize("flag", ["crm_modules_orgs", "crm_forms_orgs"])
async def test_r8_off_either_flag_the_route_is_404(mods, monkeypatch, flag: str) -> None:
    a = mods.org_a
    form = await _draft(mods, a)
    monkeypatch.setattr(get_settings(), flag, "", raising=False)
    for user in (_admin(a), _rep(a)):
        res = await _call(mods, user, "POST", f"/forms/{form['id']}/module", {"bad": "body"})
        assert res.status_code == 404, (flag, res.text)
    assert _objects(mods, a) == []


async def test_r8_a_mirror_org_is_409(mods) -> None:
    a = mods.org_a
    form = await _draft(mods, a)
    _set_mode(mods, a, "mirror")
    try:
        res = await _make(mods, a, form)
        assert (res.status_code, _code(res)) == (409, "mirror_mode_create")
    finally:
        _set_mode(mods, a, "native")
    assert _objects(mods, a) == []


# ── 5. A live form ──────────────────────────────────────────────────────────


async def test_r8_a_live_form_moves_and_keeps_its_link(mods) -> None:
    a = mods.org_a
    form = await _form(mods, a, fields=QUESTIONS)
    await _submit(mods, form, {**ASHA, "name": "Old Lead", "mail": "old@shop.test"})
    res = await _make(mods, a, form)
    assert res.status_code == 201, res.text
    made = res.json()["form"]
    assert (made["status"], made["token"]) == ("live", form["token"])
    sent = await _submit(mods, made, ASHA)
    assert sent.json() == THANKS
    assert [s.record_kind for s in _subs(mods, form)] == ["lead", made["target"]]
    assert _rows(mods, a)[2] == 1, "the old lead stays"
    (record,) = _records(mods, a)
    assert record.data["name"] == "Asha Rao"


async def test_r8_the_pipelines_and_the_rules_of_the_old_place_go(mods) -> None:
    """A module has no pipeline. Mutation: keep the rules of the form -> the check of
    the rules refuses the move -> red."""
    a = mods.org_a
    web, fair = _lead_pipe(mods, a, "Web"), _lead_pipe(mods, a, "Fair")
    form = await _form(mods, a, fields=QUESTIONS, lead_pipeline_id=web,
                       routing=_routing(_rule("Morning", fair), key="slot"))
    assert form["routing"] and form["lead_pipeline_id"] == web
    res = await _make(mods, a, form)
    assert res.status_code == 201, res.text
    made = res.json()["form"]
    assert (made["routing"], made["lead_pipeline_id"]) == (None, None)
    await _submit(mods, made, ASHA)
    assert [s.record_kind for s in _subs(mods, form)] == [made["target"]]


async def test_r8_a_closed_form_makes_no_module(mods) -> None:
    a = mods.org_a
    form = await _form(mods, a, fields=QUESTIONS)
    closed = (await _call(mods, _admin(a), "POST", f"/forms/{form['id']}/close")).json()
    before = _world(mods, a)
    res = await _make(mods, a, closed)
    assert (res.status_code, _code(res)) == (409, "form_closed")
    assert _world(mods, a) == before


# ── 6. The edits that are not saved ─────────────────────────────────────────


async def test_r8_the_edits_go_in_with_the_module(mods) -> None:
    a = mods.org_a
    form = await _draft(mods, a)
    more = [*QUESTIONS, {"key": "f6", "label": "Seats", "type": "number"}]
    picks = [*PICKS, {"question": "f6", "label": "Seats"}]
    res = await _make(mods, a, form, fields=picks, changes={
        "fields": more, "name": "Renamed", "target": "deal", "daily_cap": 7})
    assert res.status_code == 201, res.text
    made = res.json()["form"]
    assert (made["name"], made["daily_cap"], made["target"][:2]) == ("Renamed", 7, "m_")
    assert made["fields"][-1]["maps_to"]["field_key"] == "module.seats"
    assert made["version"] == form["version"] + 1, "one save"
    bad = await _make(mods, a, made, name="Another", changes={"status": "live"})
    assert bad.status_code == 422 and len(_objects(mods, a)) == 1


async def test_r8_an_edit_of_a_landing_page_keeps_a_part_of_a_later_release(
        mods, monkeypatch) -> None:
    """The edits of the editor hold the page (WF-4). A part that this release does not
    know goes back as it is, as a PATCH puts it back (LP-3). Mutation: read the page with
    the model before ``save_change`` -> 422 -> red."""
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "*", raising=False)
    a, odd = mods.org_a, {"kind": "hologram", "beam": "blue"}
    form = await _draft(mods, a, landing={"parts": [{"kind": "form"}]})
    _exec(mods, "UPDATE crm_forms SET landing = CAST(:l AS jsonb) WHERE id = CAST(:i AS uuid)",
          l=json.dumps({"parts": [odd, {"kind": "form"}]}), i=form["id"])
    page = (await _call(mods, _rep(a), "GET", f"/forms/{form['id']}")).json()["landing"]
    assert odd in page["parts"], "non-vacuity: the editor holds the part"
    res = await _make(mods, a, form, changes={"landing": {"parts": [
        *page["parts"], {"kind": "text", "title": "Where", "text": "Pune"}]}})
    assert res.status_code == 201, res.text
    kinds = [p["kind"] for p in res.json()["form"]["landing"]["parts"]]
    assert kinds == ["hologram", "form", "text"]
    # A part that nobody stored is refused, and no module is made.
    bad = await _make(mods, a, res.json()["form"], name="Another", changes={
        "landing": {"parts": [{"kind": "form"}, {"kind": "teleport"}]}})
    assert bad.status_code == 422 and len(_objects(mods, a)) == 1


# ── 7. The second place of an answer ────────────────────────────────────────


async def test_r8_with_the_module_gone_the_person_is_still_made(mods) -> None:
    a = mods.org_a
    form = await _form(mods, a, fields=QUESTIONS)
    made = (await _make(mods, a, form)).json()["form"]
    _drop_modules(mods, a)
    res = await _submit(mods, made, ASHA)
    assert (res.status_code, res.json()) == (200, THANKS)
    (contact,), (sub,) = _contacts(mods, a), _subs(mods, form)
    assert contact.email == "asha@shop.test"
    assert (sub.outcome, sub.record_kind, sub.record_id) == ("needs_fix", "contact", contact.id)
    assert "is gone" in _notes(mods, contact)[0].body


async def test_r8_only_a_module_form_gives_an_answer_two_places(mods) -> None:
    a = mods.org_a
    form = await _draft(mods, a)
    made = (await _make(mods, a, form)).json()["form"]

    async def save(fields: list[dict[str, Any]], **over: Any) -> Any:
        return await _call(mods, _rep(a), "PATCH", f"/forms/{form['id']}", {
            "version": made["version"], "fields": fields, **over})

    def other(key: str, maps: dict[str, Any] | None) -> list[dict[str, Any]]:
        return [{**f, "maps_to": maps} if f["key"] == key else f for f in made["fields"]]

    to = made["target"]
    # Two questions for one column of the person.
    twice = await save(other("firm", {"target_id": to, "field_key": "module.company",
                                      "also": "contact.last_name"}))
    assert (twice.status_code, _code(twice)) == (422, "duplicate_mapping")
    plain = await save([*made["fields"], {"key": "f9", "label": "Mail", "type": "email",
                                          "maps_to": {"target_id": to, "field_key": "contact.email"}}])
    assert (plain.status_code, _code(plain)) == (422, "duplicate_mapping")
    # A type that the column does not take, and a column that is not of the person.
    kind = await save(other("slot", {"target_id": to, "field_key": "module.session",
                                     "also": "contact.email"}))
    assert (kind.status_code, _code(kind)) == (422, "invalid_field_spec")
    for also in ("module.company", "contact.title", "email", "company.name"):
        bad = await save(other("firm", {"target_id": to, "field_key": "module.company", "also": also}))
        assert (bad.status_code, _code(bad)) == (422, "unknown_field_key"), also
    # A lead form gives an answer one place.
    lead = await save([{**QUESTIONS[1], "maps_to": {
        "target_id": "lead", "field_key": "email", "also": "phone"}}], target="lead")
    assert (lead.status_code, _code(lead)) == (422, "unknown_field_key")
    assert (await save(made["fields"])).status_code == 200
