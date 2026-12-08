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
   (criterion 13).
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
        assert ("info", "crm.forms.tested", {"form_id": form["id"], "outcome": "created"}) in spies["logs"]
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
        assert out == {"outcome": "linked", "record_kind": "lead", "record": None,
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

    async def test_a_broken_mapping_gets_the_code_of_publish(self, ns, spies) -> None:  # noqa: F811
        """A test runs the checks of a publish, so a mapping that broke after
        the save is refused before the run, as a PATCH of a live form is."""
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
        assert _code(res) == (422, "unknown_field_key")
        snap.same()
        assert spies["writes"] == []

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
        assert out == {"outcome": "failed", "record_kind": None, "record": None, "task_to": None,
                       "consent": ["enquiry_notice"], "mail": None}
        snap.same()
        assert spies["jobs"] == []

    async def test_a_queued_mail_is_answered_and_no_mail_row_stays(self, mail, spies) -> None:  # noqa: F811
        a = mail.org_a
        form = await _mail_form(mail, a)
        snap = _Snapshot(mail, form["id"])
        out = (await _test(mail, form, ASHA_LEAD)).json()
        assert (out["outcome"], out["mail"]) == ("created", "queued")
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

    async def test_a_matched_contact_makes_a_linked_deal_and_names_no_one(self, deal_ns, spies) -> None:  # noqa: F811
        a = deal_ns.org_a
        form = await _deal_form(deal_ns, a)
        res = await _submit(deal_ns, form, ASHA)
        assert res.status_code == 200, res.text
        contact = _q(deal_ns, "SELECT id, owner_email FROM crm_contacts "
                              "WHERE organization_id = CAST(:o AS uuid)", o=a)[0]
        snap = _Snapshot(deal_ns, form["id"])
        res = await _test(deal_ns, form, {**ASHA, "amount": 7})
        out = res.json()
        assert (out["outcome"], out["record_kind"], out["record"]) == ("linked", "deal", None)
        assert out["task_to"] == "match_owner"
        assert str(contact.id) not in res.text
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

    async def test_a_paused_form_runs(self, ns, spies) -> None:  # noqa: F811
        live = await _form(ns, ns.org_a)
        assert (await _call(ns, _admin(ns.org_a), "POST", f"/forms/{live['id']}/pause")).status_code == 200
        snap = _Snapshot(ns, live["id"])
        assert (await _test(ns, live, ASHA_LEAD)).json()["outcome"] == "created"
        snap.same()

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
            assert test_res.json()["outcome"] in ("created", "linked")
        leads = _q(ns, "SELECT email FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=a)
        assert sorted(r.email for r in leads) == [f"asha{n}@shop.test" for n in range(3)]
        subs = _q(ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
                  f=form["id"])
        assert sorted(s.outcome for s in subs) == ["created"] * 3
