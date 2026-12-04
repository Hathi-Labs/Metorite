"""R8 — the consent record of a web form (CRM-FORMS S4, task 1439).

Spec: ``project-docs/specs/crm_conversational.md`` "S4 build notes" (B1 to
B8) and CRM-M11 "Done when" items 1, 2 and 6. Code:
``gateway/routes/crm/public_form.py``, ``form_consent.py``, ``forms.py``
and migration 617.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal, through the real door routes and the real ``/crm`` router:

1. A post with the box ticked stores two consent rows: the notice and the
   marketing email, each with the server text, the version, the address in
   lower case, the phone key, the record and a NULL ``confirmed_at``. A post
   with the box unticked stores one row. The answer has the same bytes.
2. A ``"true"`` string, a form with the box off, and a tick with no email
   store the notice row only. A link and a duplicate get their rows too.
3. A missing or stale version is 422 ``reload`` and writes nothing. A
   honeypot hit and a fast fill write no consent row. A failed consent
   insert is 503, and the submission and the lead roll back with it.
4. Company B reads no consent row of company A, and cannot write a row that
   names a submission of company A. A submission with consent rows cannot
   be deleted (NO ACTION keeps them).
5. Publish, resume and a live edit with no ``privacy_contact`` are 422
   ``privacy_contact_required``. A value that is not an address is 422 on
   any save. A live form whose contact is gone shows the paused page, and
   its submit is the flat 404.
6. A ``Form`` answer carries ``consent_wording`` with the note "Not read by
   a lawyer". The page and the preview show the notice and never the note.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _admin, _call, _exec, _q, _rep
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — the fixture
    _door,
    _fields,
    _form,
    _notice_version,
    _submit,
    _writes,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

NOTE = "Not read by a lawyer"


def _consents(p: Any, org: str, form_id: str | None = None) -> list[Any]:
    sql = ("SELECT * FROM crm_consents WHERE organization_id = CAST(:o AS uuid)"
           + (" AND form_id = CAST(:f AS uuid)" if form_id else "")
           + " ORDER BY created_at, purpose")
    return _q(p, sql, o=org, **({"f": form_id} if form_id else {}))


def _org_name(p: Any, org: str) -> str:
    return _q(p, "SELECT display_name FROM organization WHERE id = CAST(:o AS uuid)", o=org)[0][0]


def _tick(p: Any, form: dict[str, Any], marketing: Any) -> dict[str, Any]:
    return {"marketing": marketing, "notice_version": _notice_version(p, form)}


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_consent_r8.py" in r8_lists.must_run()


# ── 1. The rows of a post ───────────────────────────────────────────────────


@_DB_GATE
class TestTheRows:

    async def test_a_ticked_post_stores_two_rows_and_an_unticked_post_one(self, ns) -> None:  # noqa: F811
        from gateway.routes.crm import form_consent

        a = ns.org_a
        form = await _form(ns, a)
        want = form_consent.render(_org_name(ns, a), "hello@shop.test")
        ticked = await _submit(ns, form, {"first_name": "Asha", "email": "Asha@Shop.test",
                                          "phone": "+91 98450 12345"},
                               consent=_tick(ns, form, True))
        plain = await _submit(ns, form, {"first_name": "Ravi", "email": "ravi@shop.test"},
                              consent=_tick(ns, form, False))
        assert ticked.status_code == 200, ticked.text
        assert (ticked.status_code, ticked.content) == (plain.status_code, plain.content)
        rows = _consents(ns, a, form["id"])
        assert len(rows) == 3
        subs = {str(r.id): r for r in _q(
            ns, "SELECT id, record_kind, record_id FROM crm_form_submissions "
                "WHERE form_id = CAST(:f AS uuid)", f=form["id"])}
        asha = [r for r in rows if r.email == "asha@shop.test"]
        assert sorted(r.purpose for r in asha) == ["enquiry_notice", "marketing_email"]
        for row in asha:
            sub = subs[str(row.submission_id)]
            assert (row.record_kind, row.record_id) == (sub.record_kind, sub.record_id)
            assert row.record_kind == "lead" and row.record_id is not None
            assert row.wording_version == "v1" and row.phone_key == "9845012345"
            assert row.confirmed_at is None, "a tick is a record, not a permission to send"
        by_purpose = {r.purpose: r for r in asha}
        assert by_purpose["enquiry_notice"].wording_text == want.notice
        assert by_purpose["marketing_email"].wording_text == want.box
        ravi = [r for r in rows if r.email == "ravi@shop.test"]
        assert [(r.purpose, r.phone_key) for r in ravi] == [("enquiry_notice", None)]
        assert all(NOTE not in r.wording_text for r in rows)

    @pytest.mark.parametrize("case", ["string", "box_off", "no_email", "absent"])
    async def test_no_marketing_row_unless_true_with_a_box_and_an_email(self, ns, case) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a, show_marketing_box=(case != "box_off"))
        answers = {"first_name": "Mo", "phone": "9845012399"}
        if case != "no_email":
            answers["email"] = "mo@shop.test"
        consent = _tick(ns, form, "true" if case == "string" else True)
        if case == "absent":
            consent.pop("marketing")
        res = await _submit(ns, form, answers, consent=consent)
        assert res.status_code == 200, res.text
        assert [r.purpose for r in _consents(ns, a, form["id"])] == ["enquiry_notice"]

    async def test_a_link_and_a_duplicate_get_their_rows(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        answers = {"first_name": "Asha", "email": "asha@shop.test"}
        for _ in range(2):
            res = await _submit(ns, form, answers, consent=_tick(ns, form, True))
            assert res.status_code == 200
        res = await _submit(ns, form, {**answers, "message": "again"}, consent=_tick(ns, form, False))
        assert res.status_code == 200
        outcomes = {str(r.id): r.outcome for r in _q(
            ns, "SELECT id, outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
            f=form["id"])}
        assert sorted(outcomes.values()) == ["created", "duplicate", "linked"]
        per = {}
        for row in _consents(ns, a, form["id"]):
            per.setdefault(outcomes[str(row.submission_id)], []).append(row.purpose)
        assert per == {"created": ["enquiry_notice", "marketing_email"],
                       "duplicate": ["enquiry_notice", "marketing_email"],
                       "linked": ["enquiry_notice"]}


# ── 3. What writes nothing ──────────────────────────────────────────────────


@_DB_GATE
class TestNothingWritten:

    @pytest.mark.parametrize("version", [None, "v1:0000000000000000", "stale"])
    async def test_a_missing_or_stale_version_is_422_and_writes_nothing(self, ns, version) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        before = _writes(ns, a)
        consent = {"marketing": True} if version is None else {"marketing": True,
                                                               "notice_version": version}
        if version == "stale":
            consent["notice_version"] = _notice_version(ns, form)
            _exec(ns, "UPDATE crm_forms SET privacy_contact = 'new@shop.test' "
                      "WHERE id = CAST(:f AS uuid)", f=form["id"])
        res = await _submit(ns, form, {"first_name": "Asha", "email": "asha@shop.test"},
                            consent=consent)
        assert (res.status_code, res.json()) == (422, {"error": "reload"})
        assert _writes(ns, a) == before
        assert _consents(ns, a) == []

    async def test_a_honeypot_hit_and_a_fast_fill_write_no_consent(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        hit = await _submit(ns, form, {"first_name": "Bot"}, hp="x", consent=_tick(ns, form, True))
        fast = await _submit(ns, form, {"first_name": "Bot"}, ft="", consent=_tick(ns, form, True))
        assert (hit.status_code, fast.status_code) == (200, 429)
        assert _consents(ns, a) == []

    async def test_a_failed_consent_insert_is_503_and_rolls_the_post_back(self, ns, monkeypatch) -> None:  # noqa: F811
        from gateway.routes.crm import public_form

        a = ns.org_a
        form = await _form(ns, a)
        before = _writes(ns, a)
        monkeypatch.setattr(public_form, "_CONSENT_SQL",
                            public_form._CONSENT_SQL.replace(":purpose", "'no_such_purpose'"))
        res = await _submit(ns, form, {"first_name": "Zed", "email": "zed@shop.test"},
                            consent=_tick(ns, form, True))
        assert (res.status_code, res.json()) == (503, {"error": "unavailable"})
        assert _writes(ns, a) == before, "the lead and the submission roll back with the row"
        assert _consents(ns, a) == []


# ── 4. Tenancy and keep ─────────────────────────────────────────────────────


@_DB_GATE
class TestTenancy:

    async def test_company_b_reads_and_writes_no_row_of_company_a(self, ns) -> None:  # noqa: F811
        a, b = ns.org_a, ns.org_b
        form = await _form(ns, a)
        res = await _submit(ns, form, {"first_name": "Asha", "email": "asha@shop.test"},
                            consent=_tick(ns, form, True))
        assert res.status_code == 200
        row = _consents(ns, a)[0]
        eng = create_engine(ns.app_url, future=True)
        try:
            with eng.connect() as c, c.begin():
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": b})
                assert c.execute(text("SELECT count(*) FROM crm_consents")).scalar_one() == 0
            with eng.connect() as c, c.begin():
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": b})
                with pytest.raises(DBAPIError):
                    c.execute(text(
                        "INSERT INTO crm_consents (form_id, submission_id, purpose, "
                        "wording_version, wording_text) VALUES (CAST(:f AS uuid), "
                        "CAST(:s AS uuid), 'enquiry_notice', 'v1', 'x')"),
                        {"f": str(row.form_id), "s": str(row.submission_id)})
            with eng.connect() as c, c.begin():
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": a})
                assert c.execute(text("SELECT count(*) FROM crm_consents")).scalar_one() == 2
        finally:
            eng.dispose()
        assert len(_consents(ns, b)) == 0

    async def test_a_submission_with_consent_rows_cannot_be_deleted(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        await _submit(ns, form, {"first_name": "Asha", "email": "asha@shop.test"},
                      consent=_tick(ns, form, False))
        sub = _consents(ns, a)[0].submission_id
        with pytest.raises(DBAPIError) as err:
            _exec(ns, "DELETE FROM crm_form_submissions WHERE id = CAST(:s AS uuid)", s=str(sub))
        assert "crm_consents_submission" in str(err.value)
        assert len(_consents(ns, a)) == 1


# ── 5. The privacy contact ──────────────────────────────────────────────────


def _code(res: Any) -> str | None:
    detail = res.json().get("detail")
    return detail.get("code") if isinstance(detail, dict) else None


@_DB_GATE
class TestThePrivacyContact:

    async def test_publish_needs_a_contact_and_a_bad_one_is_refused(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        body = {"name": "Contact us", "fields": _fields()}
        draft = await _call(ns, _rep(a), "POST", "/forms", body)
        assert draft.status_code == 201, draft.text
        res = await _call(ns, _admin(a), "POST", f"/forms/{draft.json()['id']}/publish")
        assert (res.status_code, _code(res)) == (422, "privacy_contact_required")
        bad = await _call(ns, _rep(a), "POST", "/forms", {**body, "privacy_contact": "not-an-email"})
        assert (bad.status_code, _code(bad)) == (422, "privacy_contact_required")
        assert _q(ns, "SELECT status FROM crm_forms WHERE id = CAST(:f AS uuid)",
                  f=draft.json()["id"])[0].status == "draft"

    async def test_a_live_edit_and_a_resume_need_a_contact(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        res = await _call(ns, _admin(a), "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"], "privacy_contact": None})
        assert (res.status_code, _code(res)) == (422, "privacy_contact_required")
        paused = await _call(ns, _admin(a), "POST", f"/forms/{form['id']}/pause")
        assert paused.status_code == 200
        _exec(ns, "UPDATE crm_forms SET privacy_contact = NULL WHERE id = CAST(:f AS uuid)",
              f=form["id"])
        res = await _call(ns, _admin(a), "POST", f"/forms/{form['id']}/publish")
        assert (res.status_code, _code(res)) == (422, "privacy_contact_required")

    async def test_a_live_form_whose_contact_is_gone_is_paused_and_takes_no_post(self, ns) -> None:  # noqa: F811
        from gateway.routes.crm import form_page

        a = ns.org_a
        form = await _form(ns, a)
        version = _notice_version(ns, form)
        _exec(ns, "UPDATE crm_forms SET privacy_contact = NULL WHERE id = CAST(:f AS uuid)",
              f=form["id"])
        page = await _door(ns, "GET", f"/f/{form['token']}")
        assert page.status_code == 200 and form_page.PAUSED_TEXT in page.text
        assert "<form" not in page.text
        before = _writes(ns, a)
        res = await _submit(ns, form, {"first_name": "Asha", "email": "asha@shop.test"},
                            consent={"marketing": True, "notice_version": version})
        assert (res.status_code, res.content) == (404, b'{"error":"not_found"}')
        assert _writes(ns, a) == before and _consents(ns, a) == []


# ── 6. What a member sees, and what a visitor sees ──────────────────────────


@_DB_GATE
class TestTheWording:

    async def test_the_form_carries_the_note_and_the_page_never_shows_it(self, ns) -> None:  # noqa: F811
        from gateway.routes.crm import form_consent, form_page

        a = ns.org_a
        form = await _form(ns, a)
        name = _org_name(ns, a)
        want = form_consent.render(name, "hello@shop.test")
        got = (await _call(ns, _rep(a), "GET", f"/forms/{form['id']}")).json()
        assert got["consent_wording"] == {"version": "v1", "note": NOTE,
                                          "notice": want.notice, "box": want.box}
        assert form["consent_wording"]["note"] == NOTE, "the publish answer carries it too"
        page = await _door(ns, "GET", f"/f/{form['token']}")
        assert form_page.esc(want.notice) in page.text and 'id="mk"' in page.text
        assert NOTE not in page.text
        preview = await _call(ns, _rep(a), "GET", f"/forms/{form['id']}/preview")
        assert form_page.esc(want.notice) in preview.text and NOTE not in preview.text
        assert "<script" not in preview.text

    async def test_a_draft_with_no_contact_has_no_notice_in_its_wording(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        draft = await _call(ns, _rep(a), "POST", "/forms",
                            {"name": "Draft " + uuid.uuid4().hex[:6], "fields": _fields()})
        wording = draft.json()["consent_wording"]
        assert wording["notice"] is None and wording["note"] == NOTE
