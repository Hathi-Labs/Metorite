"""R8 — the test submit of a web form keeps nothing (CRM-M10-UX-4, task 5014).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
"UX-4 build notes". Code: ``gateway/routes/crm/form_test.py`` and
``public_form.write_post``. No migration.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real ``/crm``
router and the real door:

1. A test of a new person, a matched lead, a matched contact on a deal form,
   an existing company, a broken mapping, a failed create and a queued mail
   answers what a real post does. After it, the row count of EVERY table of
   the database is the same, each sequence is the same, and ``rr_cursor``,
   ``submissions_total``, ``version`` and ``updated_at`` of the form are the
   same (criteria 6 and 10).
2. A test, then a real post with the same answers, gives the real post
   ``created``. A test with the address of a real lead adds no note and no
   task to it (criterion 7).
   A mapping that broke after the save gets the 422 of publish, before the
   run.
3. A raise after the write, in the write, and a refusal in the run, keep
   nothing either. The session commits nothing.
4. The gates: the flag, the admin, Mirror mode, a deleted, unknown and closed
   form, a draft (it runs), a refused publish check, bad answers, a form of
   company B (criteria 1 to 5 and 12), and a second test at once (429).
5. A test and a real post of one email on one form at the same time both end
   (criterion 13). The side that locks the form first sets the answer of the
   test: ``created``, or ``duplicate`` after the real post (task 5819).
6. No job, no event and no Redis call, and the log lines hold no answer
   (criteria 10 and 14). The door and the test run the ONE write helper
   (criterion 8).
7. A door post with a test key is a normal post, with its record, its
   submission row and its mail row (criterion 11).

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings, tenant_redis
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import (
    _admin,
    _admin_email,
    _call,
    _exec,
    _q,
    _rep,
    _rep_email,
    _set_mode,
)
from tests.unit.test_crm_public_form_deal import ASHA, deal_ns  # noqa: F401 — the fixture
from tests.unit.test_crm_public_form_deal import _form as _deal_form
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — the fixture
    _fields,
    _form,
    _submit,
    ns,
)
from tests.unit.test_crm_thank_you_queue import _mail_form, mail  # noqa: F401 — the fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ASHA_LEAD = {"first_name": "Asha", "email": "asha@shop.test", "phone": "+91 98450 12345",
             "message": "Call me"}


# ── The proof: every table, every sequence, the form row ────────────────────


def _every_count(p: Any) -> dict[str, int]:
    """The row count of each table of the database, as the superuser, so RLS
    hides nothing."""
    with p.admin_engine.connect() as c:
        tables = c.execute(text(
            "SELECT quote_ident(schemaname) || '.' || quote_ident(tablename) FROM pg_tables "
            "WHERE schemaname NOT IN ('pg_catalog', 'information_schema') ORDER BY 1")).scalars().all()
        assert len(tables) > 200, "non-vacuity: the schema is loaded"
        return {t: int(c.execute(text(f"SELECT count(*) FROM {t}")).scalar()) for t in tables}


def _sequences(p: Any) -> dict[str, Any]:
    with p.admin_engine.connect() as c:
        return {f"{r.schemaname}.{r.sequencename}": r.last_value for r in c.execute(text(
            "SELECT schemaname, sequencename, last_value FROM pg_sequences"))}


def _form_state(p: Any, form_id: str) -> tuple[Any, ...]:
    row = _q(p, "SELECT rr_cursor, submissions_total, version, updated_at, status FROM crm_forms "
                "WHERE id = CAST(:f AS uuid)", f=form_id)[0]
    return tuple(row)


class _Snapshot:
    """What the database holds now. :meth:`same` fails with each change."""

    def __init__(self, p: Any, form_id: str) -> None:
        self.p, self.form_id = p, form_id
        self.counts, self.seqs = _every_count(p), _sequences(p)
        self.form = _form_state(p, form_id)

    def same(self) -> None:
        counts = _every_count(self.p)
        moved = {t: (self.counts.get(t), n) for t, n in counts.items() if self.counts.get(t) != n}
        assert not moved, f"the test kept rows: {moved}"
        seqs = _sequences(self.p)
        bumped = {s: (self.seqs.get(s), v) for s, v in seqs.items() if self.seqs.get(s) != v}
        assert not bumped, f"the test moved a sequence: {bumped}"
        assert _form_state(self.p, self.form_id) == self.form, "the form row changed"


@pytest.fixture
def spies(monkeypatch) -> dict[str, list[Any]]:
    """Record each job, event, Redis call, write helper call and log line."""
    from gateway import core_events
    from gateway.jobs import queue
    from gateway.routes.crm import form_test, public_form

    seen: dict[str, list[Any]] = {"jobs": [], "events": [], "redis": [], "writes": [], "logs": []}

    async def enqueue(*args: Any, **kw: Any) -> Any:
        seen["jobs"].append(args)
        raise AssertionError("a test queues no job")

    async def emit(*args: Any, **kw: Any) -> None:
        seen["events"].append(args)

    real_redis = tenant_redis.get_tenant_redis

    def redis(**kw: Any) -> Any:
        seen["redis"].append(kw)
        return real_redis(**kw)

    real_write = public_form.write_post

    async def write(*args: Any, **kw: Any) -> Any:
        seen["writes"].append(kw.get("idem"))
        return await real_write(*args, **kw)

    class _Log:
        def __getattr__(self, level: str) -> Any:
            return lambda event, **kw: seen["logs"].append((level, event, kw))

    monkeypatch.setattr(queue, "enqueue", enqueue)
    monkeypatch.setattr(core_events, "emit_form_submitted", emit)
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", redis)
    monkeypatch.setattr(public_form, "write_post", write)
    monkeypatch.setattr(form_test, "_log", _Log())
    monkeypatch.setattr(public_form, "_log", _Log())
    return seen


async def _test(p: Any, form: dict[str, Any], fields: dict[str, Any], *, user: Any = None,
                **over: Any) -> Any:
    org = form.get("_org") or _org_of(p, form["id"])
    return await _call(p, user or _admin(org), "POST", f"/forms/{form['id']}/test",
                       {"fields": fields, **over})


def _org_of(p: Any, form_id: str) -> str:
    return str(_q(p, "SELECT organization_id FROM crm_forms WHERE id = CAST(:f AS uuid)",
                  f=form_id)[0].organization_id)


def _code(res: Any) -> tuple[int, Any]:
    detail = res.json().get("detail")
    return res.status_code, detail.get("code") if isinstance(detail, dict) else detail


def _no_answer_in_logs(seen: dict[str, list[Any]], *values: str) -> None:
    blob = repr(seen["logs"])
    for value in values:
        assert value.lower() not in blob.lower(), value


async def _draft(p: Any, org: str, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"name": "Contact us", "fields": _fields(), "source_tags": ["stall"],
                            "privacy_contact": "hello@shop.test"}
    body.update(over)
    res = await _call(p, _rep(org), "POST", "/forms", body)
    assert res.status_code == 201, res.text
    return res.json()


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_test_r8.py" in r8_lists.must_run()


# ── 1 and 2. Nothing stays ──────────────────────────────────────────────────


@_DB_GATE
class TestNothingStays:

    async def test_a_new_person_on_a_draft_with_round_robin(self, ns, spies) -> None:  # noqa: F811
        a = ns.org_a
        rule = {"kind": "round_robin", "emails": [_rep_email(a), _admin_email(a)]}
        form = await _draft(ns, a, owner_rule=rule)
        snap = _Snapshot(ns, form["id"])
        res = await _test(ns, form, ASHA_LEAD, tag="stall", marketing=True)
        assert res.status_code == 200, res.text
        out = res.json()
        assert out["outcome"] == "created" and out["record_kind"] == "lead"
        assert out["record"]["owner_email"] == _rep_email(a)
        values = out["record"]["values"]
        assert (values["first_name"], values["email"], values["lead_name"]) == (
            "Asha", "asha@shop.test", "Asha")
        assert out["task_to"] == _rep_email(a)
        assert out["consent"] == ["enquiry_notice", "marketing_email"]
        assert out["mail"] is None
        snap.same()
        # The cursor did not move, so a second test picks the same member.
        again = (await _test(ns, form, ASHA_LEAD)).json()
        assert again["record"]["owner_email"] == _rep_email(a)
        snap.same()
        assert spies["jobs"] == [] and spies["events"] == [] and spies["redis"] == []
        assert spies["writes"] == [None, None]
        assert ("info", "crm.forms.tested",
                {"form_id": form["id"], "outcome": "created", "door": "draft"}) in spies["logs"]
        _no_answer_in_logs(spies, "asha", "98450", "Call me")

    async def test_a_matched_lead_gets_no_note_and_the_answer_names_no_one(self, ns, spies) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        res = await _submit(ns, form, ASHA_LEAD)
        assert res.status_code == 200, res.text
        lead = _q(ns, "SELECT id, owner_email FROM crm_leads WHERE organization_id = CAST(:o AS uuid)",
                  o=a)[0]
        snap = _Snapshot(ns, form["id"])
        res = await _test(ns, form, {"first_name": "Other", "email": "ASHA@shop.test"})
        assert res.status_code == 200, res.text
        out = res.json()
        assert {k: out[k] for k in ("outcome", "record_kind", "record", "task_to", "consent",
                                    "mail")} == {
            "outcome": "linked", "record_kind": "lead", "record": None,
            "task_to": "match_owner", "consent": ["enquiry_notice"], "mail": None}
        assert str(lead.id) not in res.text and str(lead.owner_email) not in res.text
        snap.same()
        assert len(_q(ns, "SELECT 1 FROM crm_activities WHERE lead_id = CAST(:l AS uuid)",
                      l=str(lead.id))) == 1, "only the task of the real post"
        # The same answers again within 10 minutes are a duplicate, and say so.
        res = await _test(ns, form, ASHA_LEAD)
        assert res.json()["outcome"] == "duplicate" and res.json()["record"] is None
        snap.same()
        assert spies["writes"] == [None, None, None], "the door and the test run one helper"

    async def test_a_test_then_a_real_post_with_the_same_answers_is_created(self, ns, spies) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        snap = _Snapshot(ns, form["id"])
        assert (await _test(ns, form, ASHA_LEAD, tag="stall")).json()["outcome"] == "created"
        snap.same()
        res = await _submit(ns, form, ASHA_LEAD)
        assert res.status_code == 200, res.text
        subs = _q(ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
                  f=form["id"])
        assert [s.outcome for s in subs] == ["created"]
        assert len(_q(ns, "SELECT 1 FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=a)) == 1
        total = _q(ns, "SELECT submissions_total FROM crm_forms WHERE id = CAST(:f AS uuid)",
                   f=form["id"])[0].submissions_total
        assert total == 1, "the test counted no post"

    async def test_a_broken_mapping_on_a_live_form_is_needs_fix_as_at_the_door(
            self, ns, spies) -> None:  # noqa: F811
        """Fix round D. A live form gets no checks of a publish, so a mapping
        that broke after the publish gives ``needs_fix``, as a real post does.
        Mutation: run ``check_publish`` for a live form -> 422, red."""
        a = ns.org_a
        _exec(ns, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type) "
                  "VALUES (CAST(:o AS uuid), 'lead', 'budget', 'Budget', 'text')", o=a)
        form = await _form(ns, a, fields=_fields(
            {"key": "budget", "label": "Budget", "type": "text",
             "maps_to": {"target_id": "lead", "field_key": "custom.budget"}}))
        _exec(ns, "UPDATE crm_field_defs SET retired_at = now() WHERE organization_id = "
                  "CAST(:o AS uuid) AND key = 'budget'", o=a)
        snap = _Snapshot(ns, form["id"])
        res = await _test(ns, form, {"first_name": "Bo", "email": "bo@shop.test", "budget": "5 lakh"})
        assert res.status_code == 200, res.text
        assert (res.json()["outcome"], res.json()["record_kind"]) == ("needs_fix", "lead")
        snap.same()
        # The real post agrees.
        assert (await _submit(ns, form, {"first_name": "Bo", "email": "bo@shop.test",
                                         "budget": "5 lakh"})).status_code == 200
        subs = _q(ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
                  f=form["id"])
        assert [x.outcome for x in subs] == ["needs_fix"]

    async def test_a_broken_mapping_on_a_draft_gets_the_code_of_publish(self, ns, spies) -> None:  # noqa: F811
        """A draft has never passed a publish, so it gets the checks of one."""
        a = ns.org_a
        _exec(ns, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type) "
                  "VALUES (CAST(:o AS uuid), 'lead', 'budget', 'Budget', 'text')", o=a)
        form = await _draft(ns, a, fields=_fields(
            {"key": "budget", "label": "Budget", "type": "text",
             "maps_to": {"target_id": "lead", "field_key": "custom.budget"}}))
        _exec(ns, "UPDATE crm_field_defs SET retired_at = now() WHERE organization_id = "
                  "CAST(:o AS uuid) AND key = 'budget'", o=a)
        snap = _Snapshot(ns, form["id"])
        res = await _test(ns, form, {"first_name": "Bo", "email": "bo@shop.test", "budget": "5 lakh"})
        assert _code(res) == (422, "unknown_field_key")
        snap.same()
        assert spies["writes"] == []

    async def test_an_owner_who_left_gives_the_fallback_owner_on_a_live_form(
            self, ns, spies) -> None:  # noqa: F811
        """Fix round D. The owner of the rule is no member now. The door gives the
        record to the maker of the form, and so does the test."""
        a = ns.org_a
        form = await _form(ns, a)
        _exec(ns, "UPDATE crm_forms SET owner_rule = CAST(:r AS jsonb) WHERE id = CAST(:f AS uuid)",
              r='{"kind": "member", "email": "gone@shop.test"}', f=form["id"])
        maker = _q(ns, "SELECT created_by FROM crm_forms WHERE id = CAST(:f AS uuid)",
                   f=form["id"])[0].created_by
        snap = _Snapshot(ns, form["id"])
        res = await _test(ns, form, ASHA_LEAD)
        assert res.status_code == 200, res.text
        out = res.json()
        assert out["outcome"] == "created"
        assert out["record"]["owner_email"] == maker and out["task_to"] == maker
        snap.same()

    async def test_a_linked_lead_whose_owner_left_names_the_task_owner(self, ns, spies) -> None:  # noqa: F811
        """Fix round C. ``form_lead`` gives the task to the form owner when the
        owner of the match is not active, so ``task_to`` is not ``match_owner``."""
        a = ns.org_a
        form = await _form(ns, a)
        assert (await _submit(ns, form, ASHA_LEAD)).status_code == 200
        _exec(ns, "UPDATE crm_leads SET owner_email = 'gone@shop.test' "
                  "WHERE organization_id = CAST(:o AS uuid)", o=a)
        snap = _Snapshot(ns, form["id"])
        res = await _test(ns, form, {"first_name": "Other", "email": "asha@shop.test"})
        out = res.json()
        assert out["outcome"] == "linked" and out["record"] is None
        assert out["task_to"] not in (None, "match_owner")
        assert "gone@shop.test" not in res.text
        snap.same()

    async def test_a_failed_full_write_is_needs_fix_with_the_minimal_lead(
            self, ns, spies, monkeypatch) -> None:  # noqa: F811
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
        snap = _Snapshot(ns, form["id"])
        out = (await _test(ns, form, {"first_name": "Bo", "email": "bo@shop.test",
                                      "message": "Kept"})).json()
        assert out["outcome"] == "needs_fix" and out["record_kind"] == "lead"
        values = out["record"]["values"]
        assert (values["first_name"], values["email"]) == ("Bo", "bo@shop.test")
        assert "Message: Kept" in values["description"]
        assert out["task_to"] == out["record"]["owner_email"]
        snap.same()

    async def test_a_failed_create_is_failed_and_queues_no_retry(self, ns, spies, monkeypatch) -> None:  # noqa: F811
        from gateway.jobs import worker

        monkeypatch.setattr(worker, "worker_enabled", lambda: True)
        a = ns.org_a
        form = await _form(ns, a)
        _exec(ns, "DELETE FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid)", o=a)
        snap = _Snapshot(ns, form["id"])
        out = (await _test(ns, form, ASHA_LEAD)).json()
        assert {k: out[k] for k in ("outcome", "record_kind", "record", "task_to", "consent",
                                    "mail")} == {
            "outcome": "failed", "record_kind": None, "record": None, "task_to": None,
            "consent": ["enquiry_notice"], "mail": None}
        snap.same()
        assert spies["jobs"] == []

    async def test_a_queued_mail_is_answered_and_no_mail_row_stays(self, mail, spies) -> None:  # noqa: F811
        a = mail.org_a
        form = await _mail_form(mail, a)
        snap = _Snapshot(mail, form["id"])
        out = (await _test(mail, form, ASHA_LEAD)).json()
        assert (out["outcome"], out["mail"], out["mail_on"]) == ("created", "queued", True)
        snap.same()
        assert _q(mail, "SELECT count(*) AS n FROM crm_form_mails WHERE organization_id = "
                        "CAST(:o AS uuid)", o=a)[0].n == 0

    async def test_a_door_post_with_a_test_key_is_a_normal_post(self, mail, spies) -> None:  # noqa: F811
        """Criterion 11: the key at the top level and as an answer."""
        a = mail.org_a
        form = await _mail_form(mail, a)
        res = await _submit(mail, form, {**ASHA_LEAD, "is_test": True}, is_test=True)
        assert res.status_code == 200, res.text
        sub = _q(mail, "SELECT outcome, record_id FROM crm_form_submissions "
                       "WHERE form_id = CAST(:f AS uuid)", f=form["id"])
        assert [s.outcome for s in sub] == ["created"] and sub[0].record_id is not None
        assert len(_q(mail, "SELECT 1 FROM crm_leads WHERE id = CAST(:l AS uuid)",
                      l=str(sub[0].record_id))) == 1
        rows = _q(mail, "SELECT status FROM crm_form_mails WHERE form_id = CAST(:f AS uuid)",
                  f=form["id"])
        assert [r.status for r in rows] == ["queued"]
        assert spies["writes"] == [None]


@_DB_GATE
class TestTheDealForm:

    async def test_a_new_deal_and_an_existing_company(self, deal_ns, spies) -> None:  # noqa: F811
        a = deal_ns.org_a
        _exec(deal_ns, "INSERT INTO crm_companies (organization_id, name, source) "
                       "VALUES (CAST(:o AS uuid), 'Acme Tools', 'manual')", o=a)
        form = await _deal_form(deal_ns, a)
        snap = _Snapshot(deal_ns, form["id"])
        out = (await _test(deal_ns, form, ASHA)).json()
        assert out["outcome"] == "created" and out["record_kind"] == "deal"
        assert out["record"]["values"]["amount"] == 50000
        assert out["task_to"] == out["record"]["owner_email"]
        snap.same()

    async def test_a_matched_contact_shows_the_new_deal_and_names_no_one(self, deal_ns, spies) -> None:  # noqa: F811
        """Fix round C. The contact has ANOTHER owner. A real post makes a new
        deal for it, owned by the owner of the form. The answer shows that deal
        and its owner, the task follows the deal owner, and no value of the
        contact shows. Mutation: ``record`` None or ``task_to`` ``match_owner``
        for a linked deal -> red."""
        a = deal_ns.org_a
        form = await _deal_form(deal_ns, a)
        res = await _submit(deal_ns, form, ASHA)
        assert res.status_code == 200, res.text
        deal_owner = _q(deal_ns, "SELECT owner_email FROM crm_deals "
                                 "WHERE organization_id = CAST(:o AS uuid)", o=a)[0].owner_email
        _exec(deal_ns, "UPDATE crm_contacts SET owner_email = 'contact-owner@shop.test' "
                       "WHERE organization_id = CAST(:o AS uuid)", o=a)
        contact = _q(deal_ns, "SELECT id, owner_email FROM crm_contacts "
                              "WHERE organization_id = CAST(:o AS uuid)", o=a)[0]
        assert contact.owner_email != deal_owner, "non-vacuity: two owners"
        snap = _Snapshot(deal_ns, form["id"])
        res = await _test(deal_ns, form, {**ASHA, "amount": 7})
        out = res.json()
        assert (out["outcome"], out["record_kind"]) == ("linked", "deal")
        assert out["record"]["values"]["amount"] == 7
        assert out["record"]["owner_email"] == deal_owner
        assert out["task_to"] == deal_owner
        assert str(contact.id) not in res.text and "contact-owner@shop.test" not in res.text
        snap.same()


# ── 3. A raise keeps nothing ────────────────────────────────────────────────


@_DB_GATE
class TestARaiseKeepsNothing:

    @pytest.mark.parametrize("where", ["answer", "consent"])
    async def test_a_raise_is_503_and_keeps_nothing(self, ns, spies, monkeypatch, where: str) -> None:  # noqa: F811
        from gateway.routes.crm import form_test, public_form

        async def boom(*args: Any, **kw: Any) -> Any:
            raise RuntimeError("boom")

        if where == "answer":
            monkeypatch.setattr(form_test, "answer_of", boom)
        else:
            monkeypatch.setattr(public_form, "_consent_rows", boom)
        form = await _form(ns, ns.org_a)
        snap = _Snapshot(ns, form["id"])
        res = await _test(ns, form, ASHA_LEAD)
        assert _code(res) == (503, "unavailable")
        snap.same()
        assert ("warning", "crm.forms.test_failed",
                {"form_id": form["id"], "error_class": "RuntimeError"}) in spies["logs"]

    async def test_a_refusal_after_the_write_keeps_nothing(self, ns, spies, monkeypatch) -> None:  # noqa: F811
        from fastapi import HTTPException
        from gateway.routes.crm import form_test

        async def refuse(*args: Any, **kw: Any) -> Any:
            raise HTTPException(status_code=418, detail="teapot")

        monkeypatch.setattr(form_test, "answer_of", refuse)
        form = await _form(ns, ns.org_a)
        snap = _Snapshot(ns, form["id"])
        res = await _test(ns, form, ASHA_LEAD)
        assert res.status_code == 418
        snap.same()


# ── 4. The gates ────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheGates:

    async def test_off_the_flag_is_404_before_the_body(self, ns, monkeypatch) -> None:  # noqa: F811
        form = await _draft(ns, ns.org_a)
        monkeypatch.setattr(get_settings(), "crm_forms_orgs", ns.org_b)
        res = await _call(ns, _admin(ns.org_a), "POST", f"/forms/{form['id']}/test", ["not", "a", "body"])
        assert res.status_code == 404

    async def test_a_member_who_is_no_admin_is_403(self, ns) -> None:  # noqa: F811
        form = await _draft(ns, ns.org_a)
        res = await _test(ns, form, ASHA_LEAD, user=_rep(ns.org_a))
        assert _code(res) == (403, "not_crm_admin")

    async def test_mirror_mode_is_409(self, ns) -> None:  # noqa: F811
        form = await _draft(ns, ns.org_a)
        _set_mode(ns, ns.org_a, "mirror")
        try:
            snap = _Snapshot(ns, form["id"])
            res = await _test(ns, form, ASHA_LEAD)
            assert _code(res) == (409, "mirror_mode_create")
            snap.same()
        finally:
            _set_mode(ns, ns.org_a, "native")

    async def test_a_deleted_an_unknown_and_a_closed_form(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        draft = await _draft(ns, a)
        assert (await _call(ns, _rep(a), "DELETE", f"/forms/{draft['id']}")).status_code == 204
        assert (await _test(ns, draft, ASHA_LEAD)).status_code == 404
        unknown = {"id": str(uuid.uuid4()), "_org": a}
        assert (await _test(ns, unknown, ASHA_LEAD)).status_code == 404
        live = await _form(ns, a)
        assert (await _call(ns, _admin(a), "POST", f"/forms/{live['id']}/close")).status_code == 200
        assert _code(await _test(ns, live, ASHA_LEAD)) == (409, "form_closed")

    async def test_a_paused_form_runs_and_says_its_door_is_shut(self, ns, spies) -> None:  # noqa: F811
        """Fix round B. A paused form takes no real post, so ``door`` says
        ``paused``. Mutation: ``door`` ``open`` for a paused form -> red."""
        live = await _form(ns, ns.org_a)
        snap = _Snapshot(ns, live["id"])
        assert (await _test(ns, live, ASHA_LEAD)).json()["door"] == "open"
        assert (await _call(ns, _admin(ns.org_a), "POST", f"/forms/{live['id']}/pause")).status_code == 200
        snap = _Snapshot(ns, live["id"])
        out = (await _test(ns, live, ASHA_LEAD)).json()
        assert (out["outcome"], out["door"]) == ("created", "paused")
        snap.same()

    async def test_a_form_past_closes_at_is_closed_as_at_the_door(self, ns, spies) -> None:  # noqa: F811
        """Fix round B. The door refuses a form past ``closes_at``, so the test
        answers 409 ``form_closed`` and runs no write."""
        live = await _form(ns, ns.org_a)
        _exec(ns, "UPDATE crm_forms SET closes_at = now() - interval '1 minute' "
                  "WHERE id = CAST(:f AS uuid)", f=live["id"])
        snap = _Snapshot(ns, live["id"])
        assert _code(await _test(ns, live, ASHA_LEAD)) == (409, "form_closed")
        assert spies["writes"] == []
        snap.same()
        door = await _submit(ns, live, ASHA_LEAD)
        assert door.status_code == 404, "non-vacuity: the door refuses it too"

    async def test_a_full_day_and_a_door_off_say_so(self, ns, spies, monkeypatch) -> None:  # noqa: F811
        """Fix round B. ``full_today`` when the posts of today reach the cap, and
        ``door_off`` when ``PUBLIC_DOOR_ORGS`` does not hold the org."""
        live = await _form(ns, ns.org_a)
        assert (await _submit(ns, live, ASHA_LEAD)).status_code == 200
        _exec(ns, "UPDATE crm_forms SET daily_cap = 1 WHERE id = CAST(:f AS uuid)", f=live["id"])
        assert (await _test(ns, live, ASHA_LEAD)).json()["door"] == "full_today"
        monkeypatch.setattr(get_settings(), "public_door_orgs", "", raising=False)
        assert (await _test(ns, live, ASHA_LEAD)).json()["door"] == "door_off"

    async def test_a_draft_that_publish_refuses_gets_the_code_of_publish(self, ns) -> None:  # noqa: F811
        form = await _draft(ns, ns.org_a, privacy_contact=None)
        assert _code(await _test(ns, form, ASHA_LEAD)) == (422, "privacy_contact_required")
        refused = await _call(ns, _admin(ns.org_a), "POST", f"/forms/{form['id']}/publish")
        assert _code(refused) == (422, "privacy_contact_required")

    async def test_bad_answers_get_the_texts_of_the_door(self, ns) -> None:  # noqa: F811
        from gateway.routes.crm.public_form import FIELD_TEXT

        form = await _draft(ns, ns.org_a)
        res = await _test(ns, form, {"first_name": "", "email": "nope"})
        assert res.status_code == 400
        assert res.json()["detail"]["fields"] == {"first_name": FIELD_TEXT["required"],
                                                  "email": FIELD_TEXT["email"]}

    async def test_a_form_of_company_b_is_404_and_b_keeps_its_rows(self, ns) -> None:  # noqa: F811
        form_b = await _draft(ns, ns.org_b)
        snap = _Snapshot(ns, form_b["id"])
        res = await _call(ns, _admin(ns.org_a), "POST", f"/forms/{form_b['id']}/test",
                          {"fields": ASHA_LEAD})
        assert res.status_code == 404
        snap.same()

    async def test_a_second_test_of_the_org_at_once_is_429(self, ns) -> None:  # noqa: F811
        from gateway.routes.crm import form_test

        form = await _draft(ns, ns.org_a)
        with ns.admin_engine.connect() as c:
            c.execute(text("SELECT pg_advisory_lock(hashtextextended(:k, 0))"),
                      {"k": form_test.lock_key(ns.org_a)})
            try:
                res = await _test(ns, form, ASHA_LEAD)
                assert _code(res) == (429, "test_busy")
                # Another org is not held.
                form_b = await _draft(ns, ns.org_b)
                assert (await _test(ns, form_b, ASHA_LEAD)).status_code == 200
            finally:
                c.execute(text("SELECT pg_advisory_unlock_all()"))
        assert (await _test(ns, form, ASHA_LEAD)).status_code == 200


# ── 5. A test and a real post at once ───────────────────────────────────────


@_DB_GATE
class TestAtOnce:

    async def test_a_test_and_a_real_post_of_one_email_both_end(self, ns, spies) -> None:  # noqa: F811
        """Criterion 13. Both calls end with 200 inside 30 seconds.

        The two calls lock the form row in an order that nobody sets. So the
        test has two legal answers (task 5819). It answers ``created`` when it
        locks first. It answers ``duplicate`` when the real post commits first,
        because then the same answers reach the new lead within 10 minutes. A
        ``linked`` answer means the twin check missed the real post, so it
        fails. :meth:`test_the_side_that_locks_the_form_first_sets_the_answer`
        forces each order. In every order the test keeps nothing: one lead, one
        ``created`` row, one consent row and one task for each email."""
        from tests.unit.test_crm_public_form_r8 import _door, _post_body

        a = ns.org_a
        form = await _form(ns, a)
        for n in range(3):
            who = {**ASHA_LEAD, "email": f"asha{n}@shop.test", "phone": f"+91 98450 2000{n}"}
            body = _post_body(ns, form, who)
            start = time.monotonic()
            test_res, door_res = await asyncio.wait_for(asyncio.gather(
                _test(ns, form, who), _door(ns, "POST", f"/f/{form['token']}/submit", body)),
                timeout=30)
            assert time.monotonic() - start < 30
            assert test_res.status_code == 200, test_res.text
            assert door_res.status_code == 200, door_res.text
            out = test_res.json()
            if out["outcome"] == "created":
                assert out["record"]["values"]["email"] == who["email"]
            else:
                assert (out["outcome"], out["record"], out["task_to"]) == ("duplicate", None, None)
        leads = _q(ns, "SELECT id, email FROM crm_leads WHERE organization_id = CAST(:o AS uuid)",
                   o=a)
        assert sorted(r.email for r in leads) == [f"asha{n}@shop.test" for n in range(3)]
        subs = _q(ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
                  f=form["id"])
        assert sorted(s.outcome for s in subs) == ["created"] * 3
        consents = _q(ns, "SELECT 1 FROM crm_consents WHERE form_id = CAST(:f AS uuid)",
                      f=form["id"])
        assert len(consents) == 3, "only the consent rows of the real posts"
        for lead in leads:
            assert len(_q(ns, "SELECT 1 FROM crm_activities WHERE lead_id = CAST(:l AS uuid)",
                          l=str(lead.id))) == 1, "only the task of the real post"
        total = _q(ns, "SELECT submissions_total FROM crm_forms WHERE id = CAST(:f AS uuid)",
                   f=form["id"])[0].submissions_total
        assert total == 3, "the test counted no post"

    @pytest.mark.parametrize("first", ["test", "door"])
    async def test_the_side_that_locks_the_form_first_sets_the_answer(
            self, ns, spies, monkeypatch, first: str) -> None:  # noqa: F811
        """Task 5819. A gate sets which side takes the form row ``FOR UPDATE``
        first. The other side then waits for that lock in Postgres.

        The test locks first: it answers ``created``, rolls back, and frees the
        lock. The real post then finds no lead, and makes one.
        The real post locks first: it commits its lead and its submission.
        The test then runs the write of a real post NOW, so it answers
        ``duplicate`` with no record, as a second real post would.
        In both orders the database holds one lead, one ``created`` row, one
        consent row and one task, and ``submissions_total`` is 1. So the test
        kept nothing. Mutation: let the test path keep its write -> red."""
        from gateway.routes.crm import public_form

        from tests.unit.test_crm_public_form_r8 import _door, _post_body

        a = ns.org_a
        form = await _form(ns, a)
        body = _post_body(ns, form, ASHA_LEAD)
        holds = asyncio.Event()
        real_lock, real_load = public_form.lock_form_by_id, public_form.load_form

        async def test_lock(db: Any, fid: str) -> Any:
            if first == "door":
                await asyncio.wait_for(holds.wait(), timeout=20)
            row = await real_lock(db, fid)
            if first == "test":
                holds.set()
            return row

        async def door_load(db: Any, door: Any, *, lock: bool = False) -> Any:
            if lock and first == "test":
                await asyncio.wait_for(holds.wait(), timeout=20)
            row = await real_load(db, door, lock=lock)
            if lock and first == "door":
                holds.set()
            return row

        monkeypatch.setattr(public_form, "lock_form_by_id", test_lock)
        monkeypatch.setattr(public_form, "load_form", door_load)
        test_res, door_res = await asyncio.wait_for(asyncio.gather(
            _test(ns, form, ASHA_LEAD), _door(ns, "POST", f"/f/{form['token']}/submit", body)),
            timeout=30)
        assert test_res.status_code == 200, test_res.text
        assert door_res.status_code == 200, door_res.text
        out = test_res.json()
        if first == "test":
            assert out["outcome"] == "created" and out["record"]["values"]["email"] == (
                "asha@shop.test")
        else:
            assert (out["outcome"], out["record"], out["task_to"]) == ("duplicate", None, None)
        leads = _q(ns, "SELECT id FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=a)
        assert len(leads) == 1
        subs = _q(ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
                  f=form["id"])
        assert [s.outcome for s in subs] == ["created"]
        consents = _q(ns, "SELECT 1 FROM crm_consents WHERE form_id = CAST(:f AS uuid)",
                      f=form["id"])
        assert len(consents) == 1, "only the consent row of the real post"
        assert len(_q(ns, "SELECT 1 FROM crm_activities WHERE lead_id = CAST(:l AS uuid)",
                      l=str(leads[0].id))) == 1, "only the task of the real post"
        total = _q(ns, "SELECT submissions_total FROM crm_forms WHERE id = CAST(:f AS uuid)",
                   f=form["id"])[0].submissions_total
        assert total == 1, "the test counted no post"


# ── 6. The chat tool against the real route (fix round G) ───────────────────


_TOOL_TOKEN = "t5014-test-internal-token-0123456789abcdef"


async def _as_tool(p: Any, user: Any, monkeypatch: Any, fn: Any) -> Any:
    from tests.unit._crm_agent_fakes import load_agent_module
    from tests.unit.test_crm_answer_first_r8 import _through_the_crm

    agent = load_agent_module("crm_assistant_form_test_r8")

    async def run() -> Any:
        monkeypatch.setattr(agent, "_current_user_email", lambda: user.email)
        monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", _TOOL_TOKEN)
        return await fn(agent)

    return await _through_the_crm(p, user, monkeypatch, run)


@_DB_GATE
class TestTheTool:

    async def test_the_tool_reads_a_real_answer_and_keeps_nothing(self, ns, spies, monkeypatch) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        _exec(ns, "UPDATE crm_forms SET status = 'paused' WHERE id = CAST(:f AS uuid)", f=form["id"])
        snap = _Snapshot(ns, form["id"])
        out = await _as_tool(ns, _admin(a), monkeypatch,
                             lambda m: m.crm_test_form(form["id"], ASHA_LEAD, marketing=True))
        lines = out.splitlines()
        assert "NOW gets no record" in lines[0] and "paused" in lines[0], out
        assert "makes a new lead" in out and "The CRM kept nothing" in out
        assert "Consent rows: enquiry notice, marketing email." in out
        assert "Thank-you mail: off for this form." in out
        snap.same()

    async def test_the_tool_words_a_refusal(self, ns, spies, monkeypatch) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        snap = _Snapshot(ns, form["id"])
        bad = await _as_tool(ns, _admin(a), monkeypatch,
                             lambda m: m.crm_test_form(form["id"], {"first_name": "", "email": "nope"}))
        assert bad.startswith("Nothing was tested.") and "(code invalid)" in bad, bad
        assert "first_name" in bad and "email" in bad
        rep = await _as_tool(ns, _rep(a), monkeypatch,
                             lambda m: m.crm_test_form(form["id"], ASHA_LEAD))
        assert "Only a CRM admin can test a form." in rep and "(code not_crm_admin)" in rep, rep
        snap.same()
