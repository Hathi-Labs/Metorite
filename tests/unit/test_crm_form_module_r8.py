"""R8 — a web form that sends its answers to a module of the company (WF-2c, task 5896).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "Modules, the
build rows" and "WF-2c build notes". Code: ``routes/crm/form_module.py`` and
``gateway/form_targets.py``. The hermetic half is ``test_crm_form_module.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real door and the
real ``/crm`` router:

1. A post makes ONE record of the module, by ``system:form``, linked to ONE
   contact with a note and the owner's task. Company B gets no row.
2. The same post again is ``duplicate``. Other answers of the same person make
   a second record, ``linked``. A post that names no person makes a record and
   no contact, and it is never a duplicate.
3. A module id of company B resolves to nothing for company A: a save is 422,
   and a post through a form row that names it makes nothing in B.
4. With the module gone, or the flag off, the answer stays as ``needs_fix`` and
   the contact is made. A read that fails stores the answer, and the retry job
   makes the record later. A busy store does the same.
5. The resolver writes nothing.
6. With the flag off, ``GET /crm/forms/targets`` holds no module.
7. A move of a live form, the test of a member, and two posts at once.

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
from tests.unit.test_crm_forms_r8 import _admin, _app_dsn, _call, _exec, _q, _rep, _rep_email
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _app,
    _form,
    _post_body,
    _submit,
    events,
    ns,
)
from tests.unit.test_crm_public_form_retry_r8 import _pin_t0, _run, rq  # noqa: F401 — fixtures
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

THANKS = {"ok": True, "message": "Thanks. We will call."}
ASHA = {"first": "Asha", "last": "Rao", "email": "Asha@Shop.test", "phone": "+91 98450 12345",
        "size": 12, "site": "shop.test", "message": "Call me"}


@pytest.fixture
def mods(rq, monkeypatch):
    """The forms suite with the job queue and the modules on. Each org makes
    the module "Event sign-up". The modules go after each test."""
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "*", raising=False)
    yield rq
    for org in (rq.org_a, rq.org_b):
        _exec(rq, "DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
                  "AND owner_email = 'system:crm'", o=org)


async def _module(p: Any, org: str, name: str = "Event sign-up") -> str:
    res = await _call(p, _admin(org), "POST", "/modules", {
        "name": name, "stages": ["Asked", "Booked"],
        "fields": [{"label": "Company size", "type": "number"}, {"label": "Website", "type": "url"},
                   {"label": "Mobile", "type": "phone"}]})
    assert res.status_code == 201, res.text
    return res.json()["api_name"]


def _fields(module: str, *, person: bool = True) -> list[dict[str, Any]]:
    def m(key: str) -> dict[str, str]:
        return {"target_id": module, "field_key": key}

    return [
        {"key": "first", "label": "First name", "type": "text", "maps_to": m("contact.first_name")},
        {"key": "last", "label": "Last name", "type": "text", "maps_to": m("contact.last_name")},
        *([{"key": "email", "label": "Email", "type": "email", "maps_to": m("contact.email")},
           {"key": "phone", "label": "Phone", "type": "phone", "maps_to": m("contact.phone")}]
          if person else []),
        {"key": "size", "label": "Size", "type": "number", "maps_to": m("module.company_size")},
        {"key": "site", "label": "Site", "type": "text", "maps_to": m("module.website")},
        {"key": "mob", "label": "Mobile", "type": "phone", "maps_to": m("module.mobile")},
        {"key": "plan", "label": "Plan", "type": "select", "options": ["Asked", "Booked"],
         "maps_to": m("module.stage")},
        {"key": "message", "label": "Message", "type": "textarea"},
    ]


async def _live(p: Any, org: str, module: str, *, person: bool = True, **over: Any) -> dict[str, Any]:
    return await _form(p, org, target=module, fields=_fields(module, person=person), **over)


def _records(p: Any, org: str) -> list[Any]:
    """Each record of each module of *org*, oldest first. A superuser read."""
    return _q(p, "SELECT r.id, r.data, r.created_by, o.name AS module FROM studio_records r "
                 "JOIN studio_objects o ON o.id = r.object_id JOIN apps a ON a.id = o.package_id "
                 "WHERE a.organization_id = CAST(:o AS uuid) AND a.owner_email = 'system:crm' "
                 "AND o.name LIKE 'm\\_%' ORDER BY r.data->>'added_at', r.id", o=org)


def _subs(p: Any, form: dict[str, Any]) -> list[Any]:
    return _q(p, "SELECT id, outcome, record_kind, record_id FROM crm_form_submissions "
                 "WHERE form_id = CAST(:f AS uuid) ORDER BY created_at, id", f=form["id"])


def _contacts(p: Any, org: str) -> list[Any]:
    return _q(p, "SELECT * FROM crm_contacts WHERE organization_id = CAST(:o AS uuid) "
                 "ORDER BY created_at, id", o=org)


def _notes(p: Any, contact: Any) -> list[Any]:
    return _q(p, "SELECT type, subject, body, created_by FROM crm_activities "
                 "WHERE contact_id = CAST(:c AS uuid) ORDER BY type", c=str(contact.id))


def _rows(p: Any, org: str) -> tuple[int, ...]:
    """Each kind of row that a post can make in *org*."""
    return tuple(int(_q(p, f"SELECT count(*) AS n FROM {table} "
                           "WHERE organization_id = CAST(:o AS uuid)", o=org)[0].n)
                 for table in ("studio_records", "crm_contacts", "crm_leads", "crm_deals",
                               "crm_activities", "crm_form_submissions"))


def _drop_modules(p: Any, org: str) -> None:
    _exec(p, "DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
             "AND owner_email = 'system:crm'", o=org)


# ── 1. A post makes one record and one contact ──────────────────────────────


async def test_r8_a_post_makes_one_record_linked_to_one_contact(mods, events) -> None:
    a, b = mods.org_a, mods.org_b
    module = await _module(mods, a)
    await _module(mods, b)
    form = await _live(mods, a, module)
    before_b = _rows(mods, b)
    res = await _submit(mods, form, {**ASHA, "plan": "Booked"})
    assert (res.status_code, res.json()) == (200, THANKS)

    (record,) = _records(mods, a)
    (contact,) = _contacts(mods, a)
    assert record.module == module and record.created_by == "system:form", "no member made it"
    assert record.data["added_at"].endswith("Z")
    assert {k: v for k, v in record.data.items() if k not in ("added_at", "answers")} == {
        "name": "Asha Rao", "stage": "Booked", "owner": _rep_email(a),
        "contact": {"id": str(contact.id)}, "company_size": 12, "website": "https://shop.test"}
    assert "Message: Call me" in record.data["answers"]
    assert (contact.first_name, contact.last_name, contact.email, contact.source,
            contact.owner_email) == ("Asha", "Rao", "asha@shop.test", "form", _rep_email(a))
    note, task = _notes(mods, contact)
    assert (note.type, task.type) == ("note", "task")
    assert task.created_by == _rep_email(a) and "Message: Call me" in note.body
    assert 'a record of "Event sign-up"' in task.body

    (sub,) = _subs(mods, form)
    assert (sub.outcome, sub.record_kind, str(sub.record_id)) == ("created", module, str(record.id))
    consent = _q(mods, "SELECT record_kind, record_id FROM crm_consents "
                       "WHERE submission_id = CAST(:s AS uuid)", s=str(sub.id))
    assert [(r.record_kind, str(r.record_id)) for r in consent] == [(module, str(record.id))]
    ((_, event_type, payload, bound, _),) = events
    assert (event_type, bound) == ("crm.form.submitted", a)
    assert (payload["target"], payload["record_kind"], payload["outcome"]) == (
        module, module, "created")
    assert _rows(mods, a)[2:4] == (0, 0), "no lead and no deal"
    assert _rows(mods, b) == before_b, "company B gets no row"

    # The member reads it in the module, and the Results list links to it.
    shown = await _call(mods, _rep(a), "GET", f"/modules/{module}/records/{record.id}")
    assert shown.json()["links"]["contact"]["id"] == str(contact.id)
    listed = await _call(mods, _rep(a), "GET", f"/forms/{form['id']}/submissions")
    assert listed.json()["items"][0]["record"] == {"kind": module, "id": str(record.id)}


# ── 2. The same post, another post, and no person ───────────────────────────


async def test_r8_the_same_post_is_a_duplicate_and_another_is_linked(mods) -> None:
    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    first = await _submit(mods, form, ASHA)
    before = _rows(mods, a)
    again = await _submit(mods, form, ASHA)
    assert again.content == first.content, "the same bytes"
    assert _rows(mods, a)[:5] == before[:5], "a duplicate writes a submission and nothing else"
    other = await _submit(mods, form, {**ASHA, "first": "A.", "last": "", "message": "Second"})
    assert other.content == first.content
    records = _records(mods, a)
    assert [s.outcome for s in _subs(mods, form)] == ["created", "duplicate", "linked"]
    assert [s.record_id for s in _subs(mods, form)] == [
        records[0].id, records[0].id, records[1].id]
    (contact,) = _contacts(mods, a)
    assert (contact.first_name, contact.last_name) == ("Asha", "Rao"), "a match never changes"
    assert all(r.data["contact"] == {"id": str(contact.id)} for r in records)
    assert len(_notes(mods, contact)) == 4, "a note and a task for each record"


async def test_r8_a_deleted_record_is_no_twin(mods) -> None:
    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    await _submit(mods, form, ASHA)
    (record,) = _records(mods, a)
    gone = await _call(mods, _rep(a), "DELETE", f"/modules/{module}/records/{record.id}")
    assert gone.status_code == 204, gone.text
    await _submit(mods, form, ASHA)
    assert [s.outcome for s in _subs(mods, form)] == ["created", "linked"]
    assert len(_records(mods, a)) == 1


async def test_r8_a_post_that_names_no_person_makes_a_record_and_no_contact(mods) -> None:
    """Two visitors of a poll can send the same answers, so neither is lost."""
    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module, person=False)
    for _ in range(2):
        await _submit(mods, form, {"size": 3, "message": "Yes"})
    records = _records(mods, a)
    assert [s.outcome for s in _subs(mods, form)] == ["created", "created"]
    assert len(records) == 2 and all("contact" not in r.data for r in records)
    assert records[0].data["name"] == "Contact us", "the name of the form"
    assert _rows(mods, a)[1] == 0 and _rows(mods, a)[4] == 0, "no contact and no task"


async def test_r8_a_value_that_does_not_fit_stays_in_the_answers(mods) -> None:
    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    res = await _submit(mods, form, {**ASHA, "mob": "98450 12345", "site": "not a web page"})
    assert res.json() == THANKS
    (record,) = _records(mods, a)
    assert "mobile" not in record.data and "website" not in record.data
    assert "98450" in record.data["answers"] and "not a web page" in record.data["answers"]
    assert _subs(mods, form)[0].outcome == "created"


# ── 3. The module of another company ────────────────────────────────────────


async def test_r8_a_module_of_company_b_is_no_place_for_a_form_of_a(mods) -> None:
    a, b = mods.org_a, mods.org_b
    theirs = await _module(mods, b)
    mine = await _module(mods, a)
    body = {"name": "Steal", "target": theirs, "fields": _fields(theirs)}
    made = await _call(mods, _rep(a), "POST", "/forms", body)
    assert (made.status_code, made.json()["detail"]["code"]) == (422, "unknown_target")
    form = await _live(mods, a, mine)
    moved = await _call(mods, _admin(a), "PATCH", f"/forms/{form['id']}", {
        "version": form["version"], "target": theirs, "fields": _fields(theirs)})
    assert (moved.status_code, moved.json()["detail"]["code"]) == (422, "unknown_target")
    listed = await _call(mods, _rep(a), "GET", "/forms/targets")
    assert theirs not in listed.text

    # Even a form row that names it: the org of a post is the one of the token.
    _exec(mods, "UPDATE crm_forms SET target = :t, fields = CAST(:f AS jsonb) "
                "WHERE id = CAST(:i AS uuid)", t=theirs, i=form["id"], f=json.dumps(_fields(theirs)))
    before_b = _rows(mods, b)
    res = await _submit(mods, form, ASHA, target=theirs, organization_id=b, record_kind=theirs)
    assert (res.status_code, res.json()) == (200, THANKS)
    assert _rows(mods, b) == before_b, "company B gets no row"
    (sub,) = _subs(mods, form)
    (contact,) = _contacts(mods, a)
    assert (sub.outcome, sub.record_kind, sub.record_id) == ("needs_fix", "contact", contact.id)
    assert _records(mods, a) == []


async def test_r8_no_key_of_the_body_names_a_place(mods) -> None:
    a = mods.org_a
    module = await _module(mods, a)
    other = await _module(mods, a, "Secret list")
    form = await _live(mods, a, module)
    await _submit(mods, form, {**ASHA, "target": other, "stage": "Lost"}, target=other, module=other,
                  viewer="admin@x.test", record={"id": other})
    (record,) = _records(mods, a)
    assert record.module == module and record.data["stage"] == "Asked"


# ── 4. The module is gone, the read fails, the store is busy ────────────────


@pytest.mark.parametrize("how", ["gone", "flag off"])
async def test_r8_with_the_module_gone_the_answer_waits_and_the_contact_is_made(
        mods, monkeypatch, how: str) -> None:
    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    ok = await _submit(mods, await _form(mods, a), {"first_name": "Z", "email": "z@shop.test"})
    if how == "gone":
        _drop_modules(mods, a)
    else:
        monkeypatch.setattr(get_settings(), "crm_modules_orgs", "", raising=False)
    leads = _rows(mods, a)[2]
    res = await _submit(mods, form, ASHA)
    assert (res.status_code, res.content) == (200, ok.content), "the same thanks"
    (sub,) = _subs(mods, form)
    (contact,) = _contacts(mods, a)
    assert (sub.outcome, sub.record_kind, sub.record_id) == ("needs_fix", "contact", contact.id)
    assert contact.email == "asha@shop.test"
    note, task = _notes(mods, contact)
    for said in (note, task):
        assert "is gone" in said.body and "Message: Call me" in said.body
    assert _rows(mods, a)[2] == leads, "no lead takes its place"

    # The same answers again make no second contact, and no second note.
    await _submit(mods, form, ASHA)
    assert [s.outcome for s in _subs(mods, form)] == ["needs_fix", "duplicate"]
    assert len(_contacts(mods, a)) == 1 and len(_notes(mods, contact)) == 2
    # No email and no phone: the answer waits, and there is no contact.
    await _submit(mods, form, {"first": "Nobody", "message": "Hi"})
    last = _subs(mods, form)[-1]
    assert (last.outcome, last.record_kind, last.record_id) == ("needs_fix", None, None)
    assert len(_contacts(mods, a)) == 1


async def test_r8_a_read_that_fails_stores_the_answer_and_the_job_makes_the_record(
        mods, monkeypatch, events) -> None:
    """The read of the module breaks the SQL transaction on purpose. Without
    its own savepoint the answer of the visitor would be lost."""
    from gateway.routes.crm import own_modules

    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    real = own_modules.read_module

    async def broken(db: Any, name: str) -> Any:
        await db.execute(text("SELECT 1 FROM no_such_table"))

    monkeypatch.setattr(own_modules, "read_module", broken)
    res = await _submit(mods, form, ASHA)
    assert (res.status_code, res.json()) == (200, THANKS)
    (sub,) = _subs(mods, form)
    assert (sub.outcome, sub.record_id) == ("retrying", None)
    assert _contacts(mods, a) == [] and _records(mods, a) == []
    monkeypatch.setattr(own_modules, "read_module", real)
    await _run(mods, a, 1)
    (sub,) = _subs(mods, form)
    (record,) = _records(mods, a)
    assert (sub.outcome, sub.record_kind, sub.record_id) == ("created", module, record.id)
    assert record.created_by == "system:form" and len(_contacts(mods, a)) == 1


async def test_r8_a_busy_store_retries_and_leaves_no_half(mods, monkeypatch) -> None:
    """The lock of the org is the one of each Studio write. A wait past its
    bound makes no minimal record: the job makes the whole one. The lock is
    free right after the first wait, so a minimal record would go in.
    A post waits :data:`form_module.STUDIO_WAIT_MS` only, and not the long
    bound of the other writes. Mutations: let a busy store fall to the minimal
    record -> red. Drop the short wait -> this test does not end -> red."""
    from gateway.studio import objects_store

    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    monkeypatch.setattr(objects_store, "ORG_LOCK_WAIT_MS", 600_000)
    real, waits = objects_store.lock_org, []
    with mods.admin_engine.connect() as c:
        held = c.begin()
        c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended("
                       "'studio_objects:' || :o, 0))"), {"o": a})

        async def freed(*args: Any, **kwargs: Any) -> Any:
            try:
                return await real(*args, **kwargs)
            except objects_store.StoreBusy:
                waits.append(1)
                if held.is_active:
                    held.rollback()
                raise

        monkeypatch.setattr(objects_store, "lock_org", freed)
        res = await asyncio.wait_for(_submit(mods, form, ASHA), 30)
        assert waits == [1] and not held.is_active, "the post waited once"
    assert (res.status_code, res.json()) == (200, THANKS)
    assert _subs(mods, form)[0].outcome == "retrying"
    assert _contacts(mods, a) == [] and _records(mods, a) == []
    monkeypatch.setattr(objects_store, "ORG_LOCK_WAIT_MS", 5_000)
    await _run(mods, a, 1)
    assert _subs(mods, form)[0].outcome == "created"
    (record,) = _records(mods, a)
    assert record.data["company_size"] == 12, "the whole record"


async def test_r8_a_post_waits_a_short_time_for_its_form_row(mods) -> None:
    """Each post holds a connection of the gateway. So posts to one form never
    wait in line for long: past the bound the visitor gets 503 and may send
    again. Mutation: drop the bound -> the post waits for ever -> red."""
    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    with mods.admin_engine.connect() as c, c.begin() as held:
        c.execute(text("SELECT 1 FROM crm_forms WHERE id = CAST(:f AS uuid) FOR UPDATE"),
                  {"f": form["id"]})
        res = await asyncio.wait_for(_submit(mods, form, ASHA), 30)
        held.rollback()
    assert (res.status_code, res.json()["error"]) == (503, "unavailable")
    assert _subs(mods, form) == [] and _contacts(mods, a) == []
    assert (await _submit(mods, form, ASHA)).status_code == 200, "the same form takes the next one"
    assert [s.outcome for s in _subs(mods, form)] == ["created"]


@pytest.mark.parametrize("gone", [False, True])
async def test_r8_a_post_waits_a_short_time_for_its_person(mods, gone: bool) -> None:
    """The lock of one person has the same bound. The answer stays, and the
    retry job runs it again. Mutation: drop the bound -> red."""
    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    if gone:
        _drop_modules(mods, a)
    with mods.admin_engine.connect() as c, c.begin() as held:
        c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                  {"k": f"crm-form:{a}:email:asha@shop.test"})
        res = await asyncio.wait_for(_submit(mods, form, ASHA), 30)
        held.rollback()
    assert (res.status_code, res.json()) == (200, THANKS)
    assert [s.outcome for s in _subs(mods, form)] == ["retrying"] and _contacts(mods, a) == []
    await _run(mods, a, 1)
    assert [s.outcome for s in _subs(mods, form)] == ["needs_fix" if gone else "created"]


@pytest.mark.parametrize("cap", ["MAX_RECORDS_PER_ORG", "MAX_RECORD_BYTES_PER_ORG"])
@pytest.mark.parametrize("full_write", [True, False])
async def test_r8_with_no_room_for_a_record_the_visitor_is_kept(
        mods, monkeypatch, cap: str, full_write: bool) -> None:
    """P2-2 of the review. A cap of the Studio store drops the record, and the
    contact, the note and the owner's task still go in. Mutation: let the error
    of the cap go up -> the visitor is lost -> red."""
    from gateway.routes.crm import form_module
    from gateway.studio import objects_store

    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    monkeypatch.setattr(objects_store, cap, 0)
    if not full_write:  # the minimal write meets the cap too
        def broken(*_args: Any) -> Any:
            raise RuntimeError("no values")

        monkeypatch.setattr(form_module, "module_values", broken)
    res = await _submit(mods, form, ASHA)
    assert (res.status_code, res.json()) == (200, THANKS)
    (sub,) = _subs(mods, form)
    (contact,) = _contacts(mods, a)
    assert (sub.outcome, sub.record_kind, sub.record_id) == ("needs_fix", "contact", contact.id)
    note, task = _notes(mods, contact)
    for said in (note, task):
        assert "has no room for one more record" in said.body and "Message: Call me" in said.body
    assert _records(mods, a) == []
    await _submit(mods, form, ASHA)
    assert [s.outcome for s in _subs(mods, form)] == ["needs_fix", "duplicate"]


async def test_r8_a_failed_full_write_keeps_the_person_and_the_answers(mods, monkeypatch) -> None:
    from gateway.routes.crm import form_module

    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)

    def broken(*_args: Any) -> Any:
        raise RuntimeError("no values")

    monkeypatch.setattr(form_module, "module_values", broken)
    await _submit(mods, form, ASHA)
    (record,) = _records(mods, a)
    (contact,) = _contacts(mods, a)
    assert _subs(mods, form)[0].outcome == "needs_fix"
    assert record.data["name"] == "Asha Rao" and "company_size" not in record.data
    assert record.data["contact"] == {"id": str(contact.id)}
    assert "Message: Call me" in record.data["answers"]


async def test_r8_a_question_whose_field_is_gone_is_needs_fix(mods) -> None:
    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    broken = _fields(module)
    next(f for f in broken if f["key"] == "size")["maps_to"]["field_key"] = "module.no_more"
    _exec(mods, "UPDATE crm_forms SET fields = CAST(:f AS jsonb) WHERE id = CAST(:i AS uuid)",
          f=json.dumps(broken), i=form["id"])
    await _submit(mods, form, ASHA)
    (record,) = _records(mods, a)
    assert _subs(mods, form)[0].outcome == "needs_fix"
    assert "company_size" not in record.data and record.data["website"] == "https://shop.test"


# ── 5. The resolver writes nothing ──────────────────────────────────────────


async def test_r8_the_resolver_writes_nothing_and_makes_no_anchor_row(mods) -> None:
    from gateway import form_targets
    from gateway.routes.crm import form_module

    a, b = mods.org_a, mods.org_b
    module = await _module(mods, a)

    def anchors() -> list[tuple[str, str]]:
        return [(str(r.id), r.x) for r in _q(
            mods, "SELECT id, xmin::text AS x FROM apps WHERE owner_email = 'system:crm'")]

    before = anchors()
    from acb_common.db import bind_tenant, release_tenant, tenant_session

    async with tenant_engine_scope(_app_dsn(mods)):
        for org, want in ((a, True), (b, False)):
            token = bind_tenant(org)
            try:
                async with tenant_session() as db:
                    # A transaction that may not write: any write or lock raises.
                    await db.execute(text("SET TRANSACTION READ ONLY"))
                    found = await form_targets.resolve_target(db, module)
                    posted = await form_targets.post_target(db, module)
                    listed = [t.target_id for t in await form_targets.org_targets(db)]
            finally:
                release_tenant(token)
            assert (found is not None) is want
            assert (posted.create is form_module.keep_the_person) is not want
            assert (module in listed) is want
    assert anchors() == before, "company B has no anchor row, and A's row is as it was"


# ── 6. Dark ─────────────────────────────────────────────────────────────────


async def test_r8_with_the_flag_off_the_targets_are_the_ones_of_before(mods, monkeypatch) -> None:
    a = mods.org_a
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "", raising=False)
    plain = (await _call(mods, _rep(a), "GET", "/forms/targets")).content
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "*", raising=False)
    module = await _module(mods, a)
    lit = (await _call(mods, _rep(a), "GET", "/forms/targets")).json()["items"]
    assert [t["target_id"] for t in lit] == ["lead", "deal", module]
    assert lit[2]["label"] == "Event sign-up"
    assert [(f["field_key"], f["types"]) for f in lit[2]["fields"]][:5] == [
        ("module.name", ["text", "select"]), ("module.stage", ["select"]),
        ("module.company_size", ["number"]), ("module.website", ["text"]),
        ("module.mobile", ["phone"])]
    assert "contact.email" in [f["field_key"] for f in lit[2]["fields"]]
    assert not any(f["required"] for f in lit[2]["fields"])
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "", raising=False)
    assert (await _call(mods, _rep(a), "GET", "/forms/targets")).content == plain
    refused = await _call(mods, _rep(a), "POST", "/forms", {
        "name": "x", "target": module, "fields": _fields(module)})
    assert refused.json()["detail"]["code"] == "unknown_target"


# ── 7. The move, the test of a member, two posts at once ────────────────────


async def test_r8_a_live_form_moves_to_a_module(mods) -> None:
    a = mods.org_a
    module = await _module(mods, a)
    form = await _form(mods, a)  # a lead form
    old = {"first_name": "Old", "email": "old@shop.test"}
    await _submit(mods, form, old)
    half = await _call(mods, _admin(a), "PATCH", f"/forms/{form['id']}",
                       {"version": form["version"], "target": module})
    assert (half.status_code, half.json()["detail"]["code"]) == (422, "unknown_field_key")
    rules = {"field_key": "plan", "rules": [{"choice": "Asked",
                                             "pipeline_id": "00000000-0000-0000-0000-000000000001"}]}
    ruled = await _call(mods, _admin(a), "PATCH", f"/forms/{form['id']}", {
        "version": form["version"], "target": module, "fields": _fields(module), "routing": rules})
    assert (ruled.status_code, ruled.json()["detail"]["code"]) == (422, "unknown_target")
    moved = await _call(mods, _admin(a), "PATCH", f"/forms/{form['id']}", {
        "version": form["version"], "target": module, "fields": _fields(module)})
    assert moved.status_code == 200, moved.text
    assert (moved.json()["target"], moved.json()["token"]) == (module, form["token"])
    res = await _submit(mods, moved.json(), ASHA)
    assert res.json() == THANKS
    assert [s.record_kind for s in _subs(mods, form)] == ["lead", module]
    assert _rows(mods, a)[2] == 1, "the old lead stays"
    back = await _call(mods, _rep(a), "PATCH", f"/forms/{form['id']}",
                       {"version": moved.json()["version"], "target": "lead"})
    assert back.status_code == 403, "a member does not move a live form"


async def test_r8_a_choice_that_is_no_stage_is_refused_at_the_save(mods) -> None:
    a = mods.org_a
    module = await _module(mods, a)
    fields = _fields(module)
    next(f for f in fields if f["key"] == "plan")["options"] = ["Asked", "Never"]
    res = await _call(mods, _rep(a), "POST", "/forms",
                      {"name": "x", "target": module, "fields": fields})
    assert (res.status_code, res.json()["detail"]["code"]) == (422, "choice_not_in_list")


async def test_r8_the_test_of_a_member_says_what_it_would_make_and_keeps_nothing(mods) -> None:
    a = mods.org_a
    module = await _module(mods, a)
    form = await _live(mods, a, module)
    before = _rows(mods, a)
    res = await _call(mods, _admin(a), "POST", f"/forms/{form['id']}/test", {"fields": ASHA})
    assert res.status_code == 200, res.text
    out = res.json()
    assert (out["outcome"], out["record_kind"]) == ("created", module)
    assert out["record"]["values"] == {"name": "Asha Rao", "Company size": 12,
                                       "Website": "https://shop.test"}
    assert out["record"]["owner_email"] == _rep_email(a) == out["task_to"]
    assert out["place"] == {"pipeline": "Event sign-up", "stage": "Asked", "choice": None,
                            "other": False, "gone": False}
    assert _rows(mods, a) == before, "a test keeps nothing"
    _drop_modules(mods, a)
    out = (await _call(mods, _admin(a), "POST", f"/forms/{form['id']}/test",
                       {"fields": ASHA})).json()
    assert (out["outcome"], out["record_kind"], out["record"], out["place"]) == (
        "needs_fix", "contact", None, None)
    assert out["task_to"] == _rep_email(a)
    assert _rows(mods, a)[1:] == before[1:]


async def test_r8_two_posts_at_once_make_one_contact_and_two_records(mods) -> None:
    """Two forms of one module, one new person. The person locks hold."""
    import httpx

    a = mods.org_a
    module = await _module(mods, a)
    one, two = await _live(mods, a, module), await _live(mods, a, module, name="Second form")
    async with tenant_engine_scope(_app_dsn(mods)):
        transport = httpx.ASGITransport(app=_app())
        async with httpx.AsyncClient(transport=transport, base_url="https://forms.test",
                                     headers={"X-Real-IP": "198.51.100.20"}) as client:
            got = await asyncio.gather(*(
                client.post(f"/f/{form['token']}/submit", content=json.dumps(
                    _post_body(mods, form, ASHA)).encode()) for form in (one, two)))
    assert [r.status_code for r in got] == [200, 200]
    assert len(_contacts(mods, a)) == 1 and len(_records(mods, a)) == 2
    assert sorted([_subs(mods, one)[0].outcome, _subs(mods, two)[0].outcome]) == [
        "created", "linked"]
