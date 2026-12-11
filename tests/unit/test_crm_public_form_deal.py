"""R8 — the Deal target of a public form (CRM-FORMS S7, task 4940).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", its
"S7 build notes" (B1 to B10) and done-when 12. Code:
``gateway/routes/crm/form_deal.py``, ``form_targets.py``, ``forms.py`` and
``public_form.py``. No migration.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real door routes
and the real ``/crm`` router:

1. A post makes one contact, one company and one deal in the chosen stage,
   with ``source='form'``, the owner of the rule, the win chance of the stage,
   the primary link, and one task on the deal due today. The submission, the
   consent row and the event carry ``record_kind`` ``deal``. Company B gets no
   row.
2. A second post of the same person reuses the contact and the company (the
   same name in another case) and makes a second deal, ``linked``. The same
   answers again are a duplicate and write nothing. The three answers are the
   same bytes. The matched contact does not change.
3. B2 and B3: publish of a deal form with no stage, with a won stage, or with
   no required email or phone field is 422. A resume after the stage closed
   is 422 ``stage_closed``. A stage of another pipeline is 422 at save time.
4. B4: a stage that left the pipeline, a stage that closed, and a pipeline
   that is gone each keep the post, as ``needs_fix``, and the task says why.
5. B10: a failed full write makes a minimal deal with the answers in its
   description and no company. A failed minimal write stores ``failed`` and
   still thanks with the same bytes.
6. Posts at the same time make one contact and one company.
7. A contact and a company of company B match nothing in company A under the
   app role. A Mirror org gets the flat 404 and writes nothing.
8. B6: an open lead of the same person does not change, the deal names no
   lead, and the task names the lead.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import (
    _admin,
    _app_dsn,
    _call,
    _exec,
    _q,
    _rep,
    _rep_email,
    _set_mode,
)
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _app,
    _door,
    _grant,
    _member,
    _post_body,
    _set_status,
    _submit,
    events,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

_DEAL_TABLES = ("crm_contacts", "crm_companies", "crm_deals", "crm_deal_contacts",
                "crm_activities", "crm_form_submissions")


@pytest.fixture
def deal_ns(ns):  # noqa: F811 — a fixture
    """``ns`` of the lead suite, plus two deal pipelines in each org. Sales is
    the default, with New (open), Qualified (ongoing) and Won (won). Events
    has Intro (open). The deal rows go before ``ns`` cleans the rest."""
    ids: dict[str, dict[str, str]] = {}
    for org in (ns.org_a, ns.org_b):
        tag = uuid.uuid4().hex[:6]
        out: dict[str, str] = {}
        for key, name, default, pos in (("sales", "Sales", True, 0), ("events", "Events", False, 1)):
            out[key] = str(_exec(ns, "INSERT INTO crm_pipelines (organization_id, name, kind, "
                                     "is_default, position) VALUES (CAST(:o AS uuid), :n, 'deal', "
                                     ":d, :pos) RETURNING id", o=org, n=name, d=default, pos=pos).scalar())
        for key, name, typ, pos, prob, pipe in (
                ("new", "New", "open", 0, 10, "sales"), ("qual", "Qualified", "ongoing", 1, 30, "sales"),
                ("won", "Won", "won", 2, 100, "sales"), ("intro", "Intro", "open", 0, 5, "events")):
            out[key] = str(_exec(ns, "INSERT INTO crm_deal_statuses (organization_id, name, "
                                     "position, type, probability) VALUES (CAST(:o AS uuid), :n, "
                                     ":pos, :t, :b) RETURNING id",
                                 o=org, n=f"{name} {tag}", pos=pos, t=typ, b=prob).scalar())
            _exec(ns, "INSERT INTO crm_pipeline_stages (organization_id, pipeline_id, status_id, "
                      "position) VALUES (CAST(:o AS uuid), CAST(:pl AS uuid), CAST(:s AS uuid), :pos)",
                  o=org, pl=out[pipe], s=out[key], pos=pos)
        ids[org] = out
    ns.deal = ids
    yield ns
    for org in (ns.org_a, ns.org_b):
        for table in ("crm_activities", "crm_deal_contacts", "crm_deals", "crm_contacts",
                      "crm_companies", "crm_leads", "crm_pipeline_stages", "crm_pipelines",
                      "crm_deal_statuses"):
            _exec(ns, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=org)


def _fields(*extra: dict[str, Any], email_required: bool = True) -> list[dict[str, Any]]:
    def m(key: str) -> dict[str, str]:
        return {"target_id": "deal", "field_key": key}

    return [
        {"key": "first_name", "label": "First name", "type": "text", "required": True,
         "maps_to": m("contact.first_name")},
        {"key": "last_name", "label": "Last name", "type": "text", "maps_to": m("contact.last_name")},
        {"key": "email", "label": "Email", "type": "email", "required": email_required,
         "maps_to": m("contact.email")},
        {"key": "phone", "label": "Phone", "type": "phone", "maps_to": m("contact.phone")},
        {"key": "title", "label": "Job title", "type": "text", "maps_to": m("contact.title")},
        {"key": "company", "label": "Company", "type": "text", "maps_to": m("company.name")},
        {"key": "amount", "label": "Budget", "type": "number", "maps_to": m("deal.amount")},
        {"key": "message", "label": "Message", "type": "textarea"},
        *extra,
    ]


def _body(p: Any, org: str, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Request a demo", "target": "deal", "fields": _fields(), "source_tags": ["stall"],
        "deal_pipeline_id": p.deal[org]["sales"], "deal_stage_id": p.deal[org]["qual"],
        "thank_you": {"kind": "message", "text": "Thanks. We will call."},
        "privacy_contact": "hello@shop.test",
    }
    body.update(over)
    return body


async def _draft(p: Any, org: str, **over: Any) -> dict[str, Any]:
    res = await _call(p, _rep(org), "POST", "/forms", _body(p, org, **over))
    assert res.status_code == 201, res.text
    return res.json()


async def _form(p: Any, org: str, **over: Any) -> dict[str, Any]:
    """A live deal form of *org*, made through the real routes."""
    form = await _draft(p, org, **over)
    res = await _call(p, _admin(org), "POST", f"/forms/{form['id']}/publish")
    assert res.status_code == 200, res.text
    return res.json()


def _code(res: Any) -> tuple[int, str | None]:
    detail = res.json().get("detail")
    return res.status_code, detail.get("code") if isinstance(detail, dict) else None


def _count(p: Any, table: str, org: str) -> int:
    return int(_q(p, f"SELECT count(*) AS n FROM {table} WHERE organization_id = CAST(:o AS uuid)",
                  o=org)[0].n)


def _writes(p: Any, org: str) -> tuple[int, ...]:
    return tuple(_count(p, t, org) for t in _DEAL_TABLES)


def _subs(p: Any, form: dict[str, Any]) -> list[Any]:
    return _q(p, "SELECT * FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
                 "ORDER BY created_at, id", f=form["id"])


def _deals(p: Any, org: str) -> list[Any]:
    return _q(p, "SELECT * FROM crm_deals WHERE organization_id = CAST(:o AS uuid) "
                 "ORDER BY created_at, id", o=org)


def _task(p: Any, deal_id: Any) -> Any:
    rows = _q(p, "SELECT * FROM crm_activities WHERE deal_id = CAST(:d AS uuid)", d=str(deal_id))
    assert len(rows) == 1, rows
    return rows[0]


ASHA = {"first_name": "Asha", "last_name": "Rao", "email": "Asha@Shop.test",
        "phone": "+91 98450 12345", "title": "CTO", "company": "Acme Tools", "amount": 50000,
        "message": "Call me"}


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_public_form_deal.py" in r8_lists.must_run()


def test_the_duplicate_window_equals_the_window_of_the_pipeline() -> None:
    from gateway.routes.crm import form_deal, public_form

    assert form_deal.DUPLICATE_MINUTES == public_form.DUPLICATE_MINUTES


def test_the_deal_name_and_the_contact_fall_back_in_order() -> None:
    from gateway.routes.crm.form_deal import contact_row, deal_name

    assert deal_name({"name": " Big deal "}, "Acme", {"first_name": "A"}) == "Big deal"
    assert deal_name({}, "Acme", {"first_name": "A"}) == "Acme"
    assert deal_name({}, None, {"first_name": "A", "last_name": "B"}) == "A B"
    assert deal_name({}, None, {"phone": "+911234567", "email": "a@b.test"}) == "+911234567"
    assert deal_name({}, None, {"email": "a@b.test"}) == "a@b.test"
    assert contact_row({"last_name": "Rao"}) == {"first_name": "Rao"}
    assert contact_row({"email": "a@b.test"})["first_name"] == "a@b.test"


def test_the_deal_target_is_ready_with_its_name_keys() -> None:
    from gateway import form_targets
    from gateway.routes.crm import form_deal

    deal = form_targets.target_for("deal")
    assert deal.publish_ready and deal.create is form_deal.create_deal_from_form
    assert deal.name_keys == ("contact.email", "contact.phone", "contact.mobile")


# ── 1. A post makes a contact, a company and a deal ─────────────────────────


@_DB_GATE
class TestTheDeal:

    async def test_a_post_makes_one_contact_company_and_deal_in_the_stage(self, deal_ns, events) -> None:  # noqa: F811
        p, a, b = deal_ns, deal_ns.org_a, deal_ns.org_b
        form = await _form(p, a)
        before_b = _writes(p, b)
        res = await _submit(p, form, dict(ASHA), consent={
            "marketing": True, "notice_version": _post_body(p, form, {})["consent"]["notice_version"]})
        assert res.status_code == 200, res.text
        assert res.json() == {"ok": True, "message": "Thanks. We will call."}
        (contact,) = _q(p, "SELECT * FROM crm_contacts WHERE organization_id = CAST(:o AS uuid)", o=a)
        (company,) = _q(p, "SELECT * FROM crm_companies WHERE organization_id = CAST(:o AS uuid)", o=a)
        (deal,) = _deals(p, a)
        assert (contact.first_name, contact.last_name, contact.email, contact.phone, contact.title) == (
            "Asha", "Rao", "asha@shop.test", "+919845012345", "CTO")
        assert (contact.source, contact.owner_email, str(contact.company_id)) == (
            "form", _rep_email(a), str(company.id))
        assert (company.name, company.source, company.owner_email) == ("Acme Tools", "form", _rep_email(a))
        assert deal.name == "Acme Tools", "no deal name: the company name"
        assert str(deal.pipeline_id) == p.deal[a]["sales"]
        assert str(deal.status_id) == p.deal[a]["qual"], "the chosen stage"
        assert (deal.probability, deal.currency, deal.source) == (30, "INR", "form")
        assert (float(deal.amount), deal.owner_email, deal.lead_id) == (50000.0, _rep_email(a), None)
        assert str(deal.company_id) == str(company.id) and deal.closed_at is None
        link = _q(p, "SELECT * FROM crm_deal_contacts WHERE deal_id = CAST(:d AS uuid)", d=str(deal.id))
        assert [(str(r.contact_id), r.is_primary) for r in link] == [(str(contact.id), True)]
        task = _task(p, deal.id)
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        assert (task.type, task.created_by, task.due_at) == ("task", _rep_email(a), today)
        assert "Message: Call me" in task.body and task.meta["source"] == "form"
        (sub,) = _subs(p, form)
        assert (sub.outcome, sub.record_kind, str(sub.record_id)) == ("created", "deal", str(deal.id))
        consents = _q(p, "SELECT purpose, record_kind, record_id FROM crm_consents "
                         "WHERE form_id = CAST(:f AS uuid) ORDER BY purpose", f=form["id"])
        assert [(r.purpose, r.record_kind, str(r.record_id)) for r in consents] == [
            ("enquiry_notice", "deal", str(deal.id)), ("marketing_email", "deal", str(deal.id))]
        ((source, event_type, payload, bound, _),) = events
        assert (source, event_type, bound) == ("crm", "crm.form.submitted", a)
        assert payload == {"form_id": form["id"], "target": "deal", "record_kind": "deal",
                           "record_id": str(deal.id), "outcome": "created", "tag": "stall",
                           "organization_id": a}
        assert _writes(p, b) == before_b, "company B gets no row"

    async def test_a_second_post_reuses_the_contact_and_a_duplicate_writes_nothing(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        first = await _submit(p, form, dict(ASHA))
        again = {**ASHA, "email": "asha@shop.test", "title": "CEO", "company": "  acme TOOLS ",
                 "message": "Second"}
        second = await _submit(p, form, again)
        third = await _submit(p, form, again)
        assert first.content == second.content == third.content, "the same bytes"
        assert _count(p, "crm_contacts", a) == 1
        assert _count(p, "crm_companies", a) == 1, "the same name in another case"
        deals = _deals(p, a)
        assert len(deals) == 2, "one deal for each post that is not a duplicate"
        contact = _q(p, "SELECT title, owner_email FROM crm_contacts "
                        "WHERE organization_id = CAST(:o AS uuid)", o=a)[0]
        assert contact.title == "CTO", "a matched contact never changes"
        subs = _subs(p, form)
        assert [s.outcome for s in subs] == ["created", "linked", "duplicate"]
        assert str(subs[2].record_id) == str(deals[1].id) and subs[2].record_kind == "deal"
        assert all(d.company_id == deals[0].company_id for d in deals)
        links = _q(p, "SELECT count(DISTINCT contact_id) AS n FROM crm_deal_contacts "
                      "WHERE organization_id = CAST(:o AS uuid)", o=a)[0].n
        assert links == 1
        assert _count(p, "crm_activities", a) == 2, "one task for each new deal"

    async def test_a_replay_of_one_key_makes_no_second_deal(self, deal_ns, events) -> None:  # noqa: F811
        """UX-1a (task 5011): a retry sends the key of its page load again.
        The replay gets the same bytes and writes nothing, also with other
        answers."""
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        key = "deal-Page-Load-Key_0001"
        first = await _submit(p, form, dict(ASHA), idem=key)
        assert first.status_code == 200, first.text
        before = (*_writes(p, a), _count(p, "crm_consents", a))
        again = await _submit(p, form, dict(ASHA), idem=key)
        other = await _submit(p, form, {**ASHA, "company": "Other Co", "amount": 9}, idem=key)
        for res in (again, other):
            assert (res.status_code, res.content) == (first.status_code, first.content)
        assert (*_writes(p, a), _count(p, "crm_consents", a)) == before
        (deal,) = _deals(p, a)
        assert float(deal.amount) == 50000.0
        assert [(s.outcome, s.idem_key) for s in _subs(p, form)] == [("created", key)]
        assert [e[2]["outcome"] for e in events] == ["created"]
        fresh = await _submit(p, form, {**ASHA, "message": "A new page"}, idem="deal-Page-Load-Key_0002")
        assert fresh.status_code == 200 and len(_deals(p, a)) == 2, "a new key is a new post"

    async def test_no_company_text_takes_the_company_of_the_matched_contact(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        await _submit(p, form, dict(ASHA))
        await _submit(p, form, {"first_name": "Asha", "email": "asha@shop.test", "message": "No co"})
        deals = _deals(p, a)
        assert len(deals) == 2 and deals[1].company_id == deals[0].company_id
        assert deals[1].name == "Asha", "no deal name and no company: the contact name"

    async def test_a_company_name_over_200_letters_matches_its_own_row(self, deal_ns) -> None:
        """Mutation: match on the full text again and the second post adds a company."""
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        long = {**ASHA, "company": "Acme " * 60}
        await _submit(p, form, long)
        await _submit(p, form, {**long, "message": "Second"})
        assert len(_deals(p, a)) == 2
        assert _count(p, "crm_companies", a) == 1


# ── 3. The publish checks ───────────────────────────────────────────────────


@_DB_GATE
class TestThePublishChecks:

    async def test_publish_needs_a_stage_an_open_stage_and_a_name_field(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        admin = _admin(a)
        for over, code in (
                ({"deal_stage_id": None}, "stage_not_in_pipeline"),
                ({"deal_stage_id": p.deal[a]["won"]}, "stage_closed"),
                ({"deal_pipeline_id": None, "deal_stage_id": None}, "pipeline_not_found"),
                ({"fields": _fields(email_required=False)}, "required_unmapped")):
            form = await _draft(p, a, **over)
            res = await _call(p, admin, "POST", f"/forms/{form['id']}/publish")
            assert _code(res) == (422, code), (over, res.text)
            assert res.json()["detail"]["message"]
        form = await _draft(p, a, fields=_fields(email_required=False))
        res = await _call(p, admin, "POST", f"/forms/{form['id']}/publish")
        assert res.json()["detail"]["fields"] == ["contact.email", "contact.phone", "contact.mobile"]
        assert "Email, Phone, Mobile" in res.json()["detail"]["message"]

    async def test_a_stage_of_another_pipeline_is_422_at_save_time(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        res = await _call(p, _rep(a), "POST", "/forms", _body(p, a, deal_stage_id=p.deal[a]["intro"]))
        assert _code(res) == (422, "stage_not_in_pipeline")
        res = await _call(p, _rep(a), "POST", "/forms",
                          _body(p, a, deal_pipeline_id=p.deal[deal_ns.org_b]["sales"]))
        assert _code(res) == (422, "pipeline_not_found"), "a pipeline of company B"

    async def test_a_resume_after_the_stage_closed_is_stage_closed(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        admin = _admin(a)
        form = await _form(p, a)
        assert (await _call(p, admin, "POST", f"/forms/{form['id']}/pause")).status_code == 200
        _exec(p, "UPDATE crm_deal_statuses SET type = 'lost', probability = 0 "
                 "WHERE id = CAST(:s AS uuid)", s=p.deal[a]["qual"])
        res = await _call(p, admin, "POST", f"/forms/{form['id']}/publish")
        assert _code(res) == (422, "stage_closed")
        live = _q(p, "SELECT status, version FROM crm_forms WHERE id = CAST(:f AS uuid)", f=form["id"])[0]
        assert live.status == "paused"
        res = await _call(p, admin, "PATCH", f"/forms/{form['id']}",
                          {"version": live.version, "name": "Renamed"})
        assert _code(res) == (422, "stage_closed"), "a PATCH of a paused form runs the publish checks"
        res = await _call(p, admin, "PATCH", f"/forms/{form['id']}",
                          {"version": live.version, "deal_stage_id": p.deal[a]["new"]})
        assert res.status_code == 200, "WF-2a: a CRM admin moves a form that is in use"
        assert res.json()["deal_stage_id"] == p.deal[a]["new"]
        res = await _call(p, admin, "POST", f"/forms/{form['id']}/publish")
        assert res.status_code == 200 and res.json()["status"] == "live"


# ── 4. A stage or a pipeline that is gone at post time ──────────────────────


@_DB_GATE
class TestTheGoneStage:

    async def test_a_stage_that_left_the_pipeline_keeps_the_post(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        _exec(p, "DELETE FROM crm_pipeline_stages WHERE status_id = CAST(:s AS uuid)", s=p.deal[a]["qual"])
        res = await _submit(p, form, dict(ASHA))
        assert res.status_code == 200 and res.json()["ok"] is True
        (deal,) = _deals(p, a)
        assert (str(deal.pipeline_id), str(deal.status_id)) == (p.deal[a]["sales"], p.deal[a]["new"])
        assert deal.probability == 10
        assert _subs(p, form)[0].outcome == "needs_fix"
        body = _task(p, deal.id).body
        assert "Qualified" in body and "Change the form to pick an open stage" in body

    async def test_a_stage_that_closed_keeps_the_post(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        _exec(p, "UPDATE crm_deal_statuses SET type = 'won', probability = 100 "
                 "WHERE id = CAST(:s AS uuid)", s=p.deal[a]["qual"])
        await _submit(p, form, dict(ASHA))
        (deal,) = _deals(p, a)
        assert str(deal.status_id) == p.deal[a]["new"] and deal.closed_at is None
        assert _subs(p, form)[0].outcome == "needs_fix"

    async def test_a_pipeline_that_is_gone_takes_the_default_pipeline(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a, deal_pipeline_id=p.deal[a]["events"], deal_stage_id=p.deal[a]["intro"])
        _exec(p, "DELETE FROM crm_pipelines WHERE id = CAST(:pl AS uuid)", pl=p.deal[a]["events"])
        await _submit(p, form, dict(ASHA))
        (deal,) = _deals(p, a)
        assert (str(deal.pipeline_id), str(deal.status_id)) == (p.deal[a]["sales"], p.deal[a]["new"])
        assert _subs(p, form)[0].outcome == "needs_fix"
        assert "pipeline of this form is gone" in _task(p, deal.id).body


# ── 5. A failed write ───────────────────────────────────────────────────────


@_DB_GATE
class TestTheFailedWrite:

    async def test_a_failed_full_write_makes_a_minimal_deal(self, deal_ns, monkeypatch) -> None:
        from gateway.routes.crm import form_deal
        from sqlalchemy import text

        real = form_deal.custom_for_create
        calls: list[int] = []

        async def broken(db: Any, slug: str, given: Any, *, system: bool = False) -> Any:
            calls.append(1)
            if len(calls) == 1:
                await db.execute(text("SELECT 1 / 0"))
            return await real(db, slug, given, system=system)

        monkeypatch.setattr(form_deal, "custom_for_create", broken)
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        res = await _submit(p, form, {**ASHA, "old_field": "not in it"})
        assert res.status_code == 200 and res.json()["ok"] is True
        assert _count(p, "crm_companies", a) == 0, "the minimal write makes no company"
        (contact,) = _q(p, "SELECT first_name, email, company_id FROM crm_contacts "
                           "WHERE organization_id = CAST(:o AS uuid)", o=a)
        assert (contact.first_name, contact.email, contact.company_id) == ("Asha", "asha@shop.test", None)
        (deal,) = _deals(p, a)
        assert "Message: Call me" in deal.description and "Company: Acme Tools" in deal.description
        assert "not in it" not in deal.description
        assert deal.name == "Asha Rao" and str(deal.status_id) == p.deal[a]["qual"]
        (sub,) = _subs(p, form)
        assert (sub.outcome, str(sub.record_id)) == ("needs_fix", str(deal.id))
        assert _task(p, deal.id).type == "task"

    async def test_a_failed_minimal_write_stores_failed_and_still_thanks(self, deal_ns, monkeypatch) -> None:
        from gateway.routes.crm import form_deal

        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        good = await _submit(p, form, dict(ASHA))

        async def broken(*_: Any, **__: Any) -> Any:
            raise RuntimeError("no link")

        monkeypatch.setattr(form_deal, "link_deal_contact", broken)
        res = await _submit(p, form, {**ASHA, "email": "lu@shop.test", "phone": "+91 90000 00001"})
        assert (res.status_code, res.content) == (good.status_code, good.content)
        assert [s.outcome for s in _subs(p, form)] == ["created", "failed"]
        assert len(_deals(p, a)) == 1 and _count(p, "crm_contacts", a) == 1, "the writes roll back"


# ── 6. Posts at the same time ───────────────────────────────────────────────


@_DB_GATE
class TestTheRace:

    async def test_posts_at_once_make_one_contact_and_one_company(self, deal_ns) -> None:
        import httpx

        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        answers = [{**ASHA, "message": "one"}, {**ASHA, "email": "ASHA@shop.test", "message": "two"},
                   {**ASHA, "company": "acme tools ", "message": "three"},
                   {"first_name": "Ravi", "email": "ravi@shop.test", "company": "ACME TOOLS"}]
        bodies = [_post_body(p, form, f) for f in answers]
        async with tenant_engine_scope(_app_dsn(p)):
            transport = httpx.ASGITransport(app=_app())
            async with httpx.AsyncClient(transport=transport, base_url="https://forms.test") as c:
                got = await asyncio.gather(*(
                    c.post(f"/f/{form['token']}/submit", content=json.dumps(b).encode(),
                           headers={"X-Real-IP": f"198.51.100.{k + 60}"})
                    for k, b in enumerate(bodies)))
        assert [r.status_code for r in got] == [200, 200, 200, 200]
        assert _count(p, "crm_contacts", a) == 2, "Asha once, Ravi once"
        assert _count(p, "crm_companies", a) == 1, "one company of one name"
        assert len(_deals(p, a)) == 4
        outcomes = sorted(s.outcome for s in _subs(p, form))
        assert outcomes == ["created", "created", "linked", "linked"]


# ── 7. Company B and Mirror ─────────────────────────────────────────────────


@_DB_GATE
class TestTheTenant:

    async def test_a_contact_and_a_company_of_company_b_match_nothing(self, deal_ns) -> None:
        p, a, b = deal_ns, deal_ns.org_a, deal_ns.org_b
        _exec(p, "INSERT INTO crm_contacts (organization_id, first_name, email) "
                 "VALUES (CAST(:o AS uuid), 'Bea', 'asha@shop.test')", o=b)
        _exec(p, "INSERT INTO crm_companies (organization_id, name) "
                 "VALUES (CAST(:o AS uuid), 'Acme Tools')", o=b)
        before_b = _writes(p, b)
        form = await _form(p, a)
        await _submit(p, form, dict(ASHA))
        assert _subs(p, form)[0].outcome == "created", "the contact of company B is no match"
        assert _count(p, "crm_contacts", a) == 1 and _count(p, "crm_companies", a) == 1
        assert _writes(p, b) == before_b

    async def test_a_mirror_org_gets_the_flat_404_and_writes_nothing(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        forged = await _door(p, "POST", "/f/forged-token-0000000000000000/submit",
                             _post_body(p, form, dict(ASHA)))
        _set_mode(p, a, "mirror")
        before = _writes(p, a)
        res = await _submit(p, form, dict(ASHA))
        assert (res.status_code, res.content) == (forged.status_code, forged.content) == (
            404, forged.content)
        assert _writes(p, a) == before


# ── 8. An open lead of the same person ──────────────────────────────────────


@_DB_GATE
class TestTheLead:

    async def test_an_open_lead_does_not_change_and_the_task_names_it(self, deal_ns) -> None:
        p, a = deal_ns, deal_ns.org_a
        status = _exec(p, "INSERT INTO crm_lead_statuses (organization_id, name, type, position) "
                          "VALUES (CAST(:o AS uuid), :n, 'open', 9) RETURNING id",
                       o=a, n=f"Open {uuid.uuid4().hex[:6]}").scalar()
        lead = _exec(p, "INSERT INTO crm_leads (organization_id, lead_name, email, status_id) "
                        "VALUES (CAST(:o AS uuid), 'Asha lead', 'asha@shop.test', :s) RETURNING id",
                     o=a, s=status).scalar()
        before = _q(p, "SELECT * FROM crm_leads WHERE id = CAST(:l AS uuid)", l=str(lead))[0]
        form = await _form(p, a)
        await _submit(p, form, dict(ASHA))
        after = _q(p, "SELECT * FROM crm_leads WHERE id = CAST(:l AS uuid)", l=str(lead))[0]
        assert tuple(after) == tuple(before), "the lead does not change"
        (deal,) = _deals(p, a)
        assert deal.lead_id is None and _subs(p, form)[0].outcome == "created"
        body = _task(p, deal.id).body
        assert "Asha lead" in body and str(lead) in body


# ── The fallback owner (UX-1c, task 5558) ───────────────────────────────────


@_DB_GATE
class TestTheDealFallbackOwner:

    async def test_the_admin_gets_the_deal_the_contact_the_company_and_the_task(
        self, deal_ns,
    ) -> None:
        a = deal_ns.org_a
        gone, boss = f"gone.{a[:8]}@s3-r8.test", f"boss.{a[:8]}@s3-r8.test"
        _member(deal_ns, a, gone)
        _member(deal_ns, a, boss)
        _grant(deal_ns, a, boss)
        form = await _form(deal_ns, a, owner_rule={"kind": "member", "email": gone})
        _set_status(deal_ns, a, gone, "removed")
        _set_status(deal_ns, a, _rep_email(a), "removed")
        res = await _submit(deal_ns, form, {"first_name": "Dee", "email": "dee@shop.test",
                                            "company": "Dee Works"})
        assert res.status_code == 200, res.text
        for table in ("crm_deals", "crm_contacts", "crm_companies"):
            owners = [r.owner_email for r in _q(
                deal_ns, f"SELECT owner_email FROM {table} "
                         "WHERE organization_id = CAST(:o AS uuid)", o=a)]
            assert owners == [boss], table
        assert [r.created_by for r in _q(
            deal_ns, "SELECT created_by FROM crm_activities "
                     "WHERE organization_id = CAST(:o AS uuid) AND type = 'task'", o=a)] == [boss]


# ── A post waits a short time for a lock (task 6064) ────────────────────────


@_DB_GATE
class TestTheDealLockBound:
    """The same bound as a lead post. Mutations: let ``form_wait`` return
    ``nullcontext()`` -> the first test never ends -> red. Drop the bound of
    ``form_lead.lock_key`` -> the second test never ends -> red."""

    async def test_a_busy_form_row_gives_503_and_no_session_waits(self, deal_ns) -> None:
        from tests.unit.test_crm_public_form_r8 import _lock_form_row, _waiting

        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        with p.admin_engine.connect() as c, c.begin() as held:
            _lock_form_row(c, form["id"])
            res = await asyncio.wait_for(_submit(p, form, dict(ASHA)), 30)
            assert _waiting(p) == 0, "the post gave its connection back"
            held.rollback()
        assert (res.status_code, res.json()) == (503, {"error": "unavailable"})
        assert _deals(p, a) == [] and not any(_writes(p, a))

    async def test_a_busy_person_keeps_the_answers_and_no_session_waits(self, deal_ns,
                                                                        monkeypatch) -> None:
        """A busy lock is waited for ONCE: no second wait for a minimal deal.
        Mutation: drop the ``StoreBusy`` raise of ``create_deal_from_form`` ->
        the lock is asked twice -> red."""
        from gateway.routes.crm import form_deal

        from tests.unit.test_crm_public_form_r8 import _lock_person, _waiting

        asked: list[str] = []
        real = form_deal.lock_key

        async def counted(db: Any, org: str, kind: str, key: str) -> None:
            asked.append(kind)
            await real(db, org, kind, key)

        monkeypatch.setattr(form_deal, "lock_key", counted)
        p, a = deal_ns, deal_ns.org_a
        form = await _form(p, a)
        with p.admin_engine.connect() as c, c.begin() as held:
            _lock_person(c, a, "asha@shop.test")
            res = await asyncio.wait_for(_submit(p, form, dict(ASHA)), 30)
            assert _waiting(p) == 0, "the post gave its connection back"
            held.rollback()
        assert res.status_code == 200
        (sub,) = _q(p, "SELECT outcome, answers FROM crm_form_submissions "
                       "WHERE form_id = CAST(:f AS uuid)", f=form["id"])
        assert sub.outcome == "failed" and "Call me" in json.dumps(sub.answers)
        assert _deals(p, a) == [], "no half deal"
        assert asked == ["email"], "one wait"
        # With the queue off the row stays ``failed``. With it on, ``retrying``.
