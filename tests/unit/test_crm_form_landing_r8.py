"""R8 — the landing page of a web form (CRM-FORMS WF-4, slice LP-1, task 5900).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-4 build notes".
Code: ``gateway/routes/crm/form_landing.py``, ``forms.py``, ``public_form.py`` and
``form_preview.py``. Migration 690 (found by CONTENT in ``test_crm_form_landing.py``).

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real ``/crm`` router
and the real door routes, with two orgs:

1. A save keeps the page. A PATCH with no ``landing`` keeps it, and null removes it.
2. An INSERT and a save of old code, which never names the column, keep a plain
   form plain and keep a stored page.
3. The CHECK. The longest page that the model takes goes in, and a value of
   another shape or a longer one does not.
4. Tenancy: org B never reads, previews or changes the page of org A. The
   public page has the name of the org of the door row.
5. The flag, for one org: the other org sees the plain form, and a new page is
   409 ``landing_off``. With the flag off, a form reads as plain, and no save
   loses the stored page. With the flag back on, the page shows again.
6. The publish of a page that asks for a secret is 422, also by a PATCH of a
   live form.
7. A post from a landing page makes the lead that a post from a plain form makes.
8. The Change history holds the page.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _admin, _call, _code, _exec, _q, _rep
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _count,
    _door,
    _form,
    _submit,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

PAGE = {"parts": [
    {"kind": "points", "title": "Built for big work", "items": [
        {"title": "1,200 mm", "text": "Tall parts in one piece."}, {"title": "10 days"}]},
    {"kind": "text", "title": "Why we built it", "text": "One.\n\nTwo \u00fc."},
    {"kind": "quote", "text": "It works.", "name": "Meera Iyer"},
    {"kind": "form", "title": "Book a demo"},
    {"kind": "questions", "items": [{"question": "How long?", "answer": "Ten days."}]}]}
MARK = "Built for big work"


@pytest.fixture
def lp(ns, monkeypatch):  # noqa: F811 — a fixture
    """The form suite with landing pages on for each org."""
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "*", raising=False)
    return ns


async def _patch(p: Any, form: dict[str, Any], user: Any = None, **change: Any) -> Any:
    version = _q(p, "SELECT version FROM crm_forms WHERE id = CAST(:f AS uuid)", f=form["id"])[0].version
    return await _call(p, user or _admin(p.org_a), "PATCH", f"/forms/{form['id']}",
                       {"version": version, **change})


async def _draft(p: Any, org: str, **over: Any) -> Any:
    return await _call(p, _rep(org), "POST", "/forms", {
        "name": "Launch", "privacy_contact": "hello@shop.test", "fields": [
            {"key": "first_name", "label": "First name", "type": "text", "required": True,
             "maps_to": {"target_id": "lead", "field_key": "first_name"}}], **over})


def _stored(p: Any, form: dict[str, Any]) -> Any:
    return _q(p, "SELECT landing FROM crm_forms WHERE id = CAST(:f AS uuid)", f=form["id"])[0].landing


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_landing_r8.py" in r8_lists.must_run()


@_DB_GATE
class TestTheSave:

    async def test_a_patch_with_no_landing_keeps_it(self, lp) -> None:
        res = await _draft(lp, lp.org_a, landing=PAGE)
        assert res.status_code == 201, res.text
        form = res.json()
        assert form["landing"] == PAGE == _stored(lp, form)
        rep = _rep(lp.org_a)
        for change in ({"name": "Launch two"}, {"design": {"look": "bold"}}, {"fields": []},
                       {"landing": PAGE}):
            res = await _patch(lp, form, rep, **change)
            assert (res.status_code, res.json()["landing"]) == (200, PAGE), res.text
            assert _stored(lp, form) == PAGE, change
        got = (await _call(lp, rep, "GET", f"/forms/{form['id']}")).json()
        assert got["landing"] == PAGE
        one = {"parts": [{"kind": "form"}]}
        assert (await _patch(lp, form, rep, landing=one)).json()["landing"] == one
        res = await _patch(lp, form, rep, landing=None)
        assert (res.status_code, res.json()["landing"]) == (200, None) and _stored(lp, form) is None

    async def test_a_bad_page_is_422_and_changes_nothing(self, lp) -> None:
        form = (await _draft(lp, lp.org_a, landing=PAGE)).json()
        for bad in ({}, {"parts": []}, {"parts": [{"kind": "form"}] * 2}, "x", [],
                    {"parts": [{"kind": "form"}, {"kind": "picture", "id": "x", "alt": "y"}]},
                    {"parts": [{"kind": "form"}, {"kind": "text", "text": "a\x00b"}]}):
            res = await _patch(lp, form, _rep(lp.org_a), landing=bad)
            assert res.status_code == 422, (bad, res.text)
            assert (await _draft(lp, lp.org_a, landing=bad)).status_code == 422, bad
        assert _stored(lp, form) == PAGE

    async def test_a_change_of_an_old_page_is_409(self, lp) -> None:
        """Two people change one page. The second save names an old version, so
        it changes nothing: not the page, and not the version. Mutation: drop
        the version check of the PATCH -> 200 -> red."""
        rep = _rep(lp.org_a)
        form = (await _draft(lp, lp.org_a, landing=PAGE)).json()
        path, old = f"/forms/{form['id']}", form["version"]
        mine = {"parts": [{"kind": "text", "text": "Mine"}, {"kind": "form"}]}
        res = await _call(lp, rep, "PATCH", path, {"version": old, "landing": mine})
        assert (res.status_code, res.json()["version"]) == (200, old + 1), res.text
        for theirs in ({"parts": [{"kind": "form"}]}, PAGE, None):
            res = await _call(lp, rep, "PATCH", path, {"version": old, "landing": theirs})
            assert (res.status_code, _code(res)) == (409, "version_conflict"), res.text
            assert _stored(lp, form) == mine
        got = (await _call(lp, rep, "GET", path)).json()
        assert (got["version"], got["landing"]) == (old + 1, mine)
        # With no version at all, the change is refused too.
        assert (await _call(lp, rep, "PATCH", path, {"landing": PAGE})).status_code == 422
        assert _stored(lp, form) == mine

    async def test_old_code_keeps_a_plain_form_plain_and_keeps_a_page(self, lp) -> None:
        """R6: the gateway of the last release never names the column."""
        _exec(lp, "INSERT INTO crm_forms (organization_id, name, owner_rule, thank_you, "
                  "created_by) VALUES (CAST(:o AS uuid), 'Old', CAST(:r AS jsonb), "
                  "CAST(:t AS jsonb), 'a@b.test')", o=lp.org_a,
              r='{"kind":"member","email":"a@b.test"}', t='{"kind":"message","text":"T"}')
        [row] = _q(lp, "SELECT landing FROM crm_forms WHERE name = 'Old' "
                       "AND organization_id = CAST(:o AS uuid)", o=lp.org_a)
        assert row.landing is None
        form = (await _draft(lp, lp.org_a, landing=PAGE)).json()
        _exec(lp, "UPDATE crm_forms SET name = 'Again', design = '{}'::jsonb, version = version + 1 "
                  "WHERE id = CAST(:f AS uuid)", f=form["id"])
        assert _stored(lp, form) == PAGE

    async def test_the_check_holds_and_the_longest_page_fits(self, lp) -> None:
        from gateway.routes.crm import form_landing

        form = (await _draft(lp, lp.org_a)).json()
        for bad in ("[]", '"x"', "3", json.dumps({"parts": ["x" * 17000]})):
            with pytest.raises(DBAPIError):
                _exec(lp, "UPDATE crm_forms SET landing = CAST(:d AS jsonb) "
                          "WHERE id = CAST(:f AS uuid)", d=bad, f=form["id"])
        # The size of Python is the size of Postgres, with each letter that
        # JSON escapes. So a page that the model takes never meets the CHECK.
        texts = ['"\\' * 300, "\u00fc\u20ac\U0001f600" * 200, "a\nb\n\nc" * 100, "plain " * 100]
        page = {"parts": [{"kind": "form", "title": "\t tab"},
                          *({"kind": "text", "title": "T\"", "text": t[:1200]} for t in texts)]}
        landing = form_landing.Landing.model_validate(page)
        form = (await _draft(lp, lp.org_a, landing=page)).json()
        size = _q(lp, "SELECT char_length(landing::text) AS n FROM crm_forms "
                      "WHERE id = CAST(:f AS uuid)", f=form["id"])[0].n
        assert size == form_landing._size(form_landing.stored(landing))
        item = {"question": "q" * 100, "answer": "\"" * 500}
        fits, n = None, 0
        while n < 60:
            n += 1
            parts = [{"kind": "form"}, *({"kind": "questions", "items": [item] * k}
                                         for k in [8] * (n // 8) + ([n % 8] if n % 8 else []))]
            try:
                form_landing.Landing.model_validate({"parts": parts})
            except ValueError:
                break
            fits = parts
        assert n < 60, "non-vacuity: the limit stopped the loop"
        res = await _draft(lp, lp.org_a, landing={"parts": fits})
        assert res.status_code == 201, res.text

    async def test_the_history_holds_the_page(self, lp) -> None:
        form = (await _draft(lp, lp.org_a, landing=PAGE)).json()
        await _patch(lp, form, _rep(lp.org_a), landing={"parts": [{"kind": "form"}]})
        rows = _q(lp, "SELECT summary, before, after FROM crm_change_log WHERE entity_id = :f "
                      "ORDER BY at, id", f=form["id"])
        assert rows[0].after["landing"] == PAGE
        assert rows[-1].before["landing"] == PAGE
        assert rows[-1].after["landing"] == {"parts": [{"kind": "form"}]}
        assert rows[-1].summary.endswith(": landing")


@_DB_GATE
class TestTheOrgs:

    async def test_org_b_never_reads_or_changes_the_page_of_org_a(self, lp) -> None:
        form = await _form(lp, lp.org_a, landing=PAGE)
        for user in (_admin(lp.org_b), _rep(lp.org_b)):
            for method, path, body in (
                    ("GET", f"/forms/{form['id']}", None),
                    ("GET", f"/forms/{form['id']}/preview", None),
                    ("PATCH", f"/forms/{form['id']}", {"version": form["version"], "landing": None}),
                    ("POST", f"/forms/{form['id']}/publish", None)):
                res = await _call(lp, user, method, path, body)
                assert res.status_code in (403, 404) and MARK not in res.text, (method, path)
        assert MARK not in (await _call(lp, _admin(lp.org_b), "GET", "/forms")).text
        assert _stored(lp, form) == PAGE

    async def test_the_public_page_names_the_org_of_the_door(self, lp) -> None:
        names = {r.id: r.display_name for r in _q(
            lp, "SELECT CAST(id AS text) AS id, display_name FROM organization")}
        for org, other in ((lp.org_a, lp.org_b), (lp.org_b, lp.org_a)):
            form = await _form(lp, org, landing=PAGE, name="Inside")
            res = await _door(lp, "GET", f"/f/{form['token']}?org={other}&organization_id={other}")
            assert res.status_code == 200 and MARK in res.text
            assert f">{names[str(org)]}</p>" in res.text
            assert f">{names[str(other)]}</p>" not in res.text

    async def test_the_flag_is_for_one_org(self, lp, monkeypatch) -> None:
        a = await _form(lp, lp.org_a, landing=PAGE)
        b = await _form(lp, lp.org_b, landing=PAGE)
        plain = await _form(lp, lp.org_b)
        monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", str(lp.org_a), raising=False)
        assert MARK in (await _door(lp, "GET", f"/f/{a['token']}")).text
        assert MARK not in (await _door(lp, "GET", f"/f/{b['token']}")).text
        for method, path, body in (("GET", f"/forms/{b['id']}/preview", None),
                                   ("POST", "/forms/preview", {"name": "A", "landing": PAGE})):
            res = await _call(lp, _rep(lp.org_b), method, path, body)
            assert res.status_code == 200 and MARK not in res.text, path
            res = await _call(lp, _rep(lp.org_a), "POST", "/forms/preview", {"landing": PAGE})
            assert MARK in res.text
        modes = [(await _call(lp, _rep(o), "GET", "/mode")).json().get("form_landing")
                 for o in (lp.org_a, lp.org_b)]
        assert modes == [True, None]
        # A new page is refused.
        res = await _draft(lp, lp.org_b, landing=PAGE)
        assert (res.status_code, _code(res)) == (409, "landing_off")
        res = await _patch(lp, plain, _admin(lp.org_b), landing=PAGE)
        assert (res.status_code, _code(res)) == (409, "landing_off")

    async def test_a_flag_that_goes_off_and_comes_back(self, lp, monkeypatch) -> None:
        """Off, a form reads as a plain form everywhere, and no save loses the
        page that the member cannot see. Back on, the page shows again, with no
        new approval. Mutation: store the body of a save with the flag off -> the
        page is gone -> red."""
        admin = _admin(lp.org_a)
        form = await _form(lp, lp.org_a, landing=PAGE)
        path = f"/forms/{form['id']}"
        secret = [{"key": "first_name", "label": "First name", "type": "text", "required": True,
                   "maps_to": {"target_id": "lead", "field_key": "first_name"}},
                  {"key": "pw", "label": "Your OTP", "type": "text"}]
        monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", str(lp.org_b), raising=False)
        for res in (await _call(lp, admin, "GET", path),
                    await _patch(lp, form, name="Two"),
                    await _patch(lp, form, landing=PAGE),
                    # A question that a landing page may not ask, and a plain form may.
                    await _patch(lp, form, fields=secret)):
            assert res.status_code == 200 and "landing" not in res.json(), res.text
            assert _stored(lp, form) == PAGE
        for act in ("pause", "publish"):
            res = await _call(lp, admin, "POST", f"{path}/{act}")
            assert res.status_code == 200 and "landing" not in res.json(), res.text
        assert MARK not in (await _door(lp, "GET", f"/f/{form['token']}")).text
        monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "*", raising=False)
        assert (await _call(lp, admin, "GET", path)).json()["landing"] == PAGE
        assert MARK in (await _door(lp, "GET", f"/f/{form['token']}")).text
        # The check comes back with the page: the next save of it is refused.
        res = await _patch(lp, form, name="Three")
        assert (res.status_code, _code(res)) == (422, "asks_for_secret"), res.text
        # Off again, null takes the page away for good.
        monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "", raising=False)
        assert (await _patch(lp, form, landing=None)).status_code == 200
        assert _stored(lp, form) is None


@_DB_GATE
class TestThePage:

    async def test_a_page_goes_live_and_its_post_makes_a_lead(self, lp) -> None:
        form = await _form(lp, lp.org_a, landing=PAGE, design={"headline": "Print a metre tall"})
        res = await _door(lp, "GET", f"/f/{form['token']}")
        assert res.status_code == 200
        for words in (MARK, "Meera Iyer", "How long?", "Print a metre tall", "Never type a password"):
            assert words in res.text, words
        assert "img-src" not in res.headers["content-security-policy"]
        before = _count(lp, "crm_leads", lp.org_a)
        email = f"asha.{uuid.uuid4().hex[:6]}@shop.test"
        res = await _submit(lp, form, {"first_name": "Asha", "email": email})
        assert (res.status_code, res.json()) == (200, {"ok": True, "message": "Thanks. We will call."})
        assert _count(lp, "crm_leads", lp.org_a) == before + 1
        assert _count(lp, "crm_leads", lp.org_b) == 0
        # The frame of a website, and a paused form, are the plain form.
        for query in ("?embed=1", "?embed=1&origin=https://shop.test"):
            assert MARK not in (await _door(lp, "GET", f"/f/{form['token']}{query}")).text
        res = await _call(lp, _admin(lp.org_a), "POST", f"/forms/{form['id']}/pause")
        assert res.status_code == 200
        assert MARK not in (await _door(lp, "GET", f"/f/{form['token']}")).text

    async def test_a_page_that_asks_for_a_secret_never_goes_live(self, lp) -> None:
        field = {"key": "pw", "label": "Card number", "type": "text"}
        ok = [{"key": "first_name", "label": "First name", "type": "text", "required": True,
               "maps_to": {"target_id": "lead", "field_key": "first_name"}}]
        admin = _admin(lp.org_a)
        form = (await _draft(lp, lp.org_a, landing=PAGE, fields=[*ok, field])).json()
        res = await _call(lp, admin, "POST", f"/forms/{form['id']}/publish")
        assert (res.status_code, _code(res)) == (422, "asks_for_secret"), res.text
        assert _q(lp, "SELECT status FROM crm_forms WHERE id = CAST(:f AS uuid)",
                  f=form["id"])[0].status == "draft"
        # A PIN code is a postal code. The page of a live form stays checked.
        pin = [*ok, {**field, "label": "PIN code"}]
        assert (await _patch(lp, form, fields=pin)).status_code == 200
        assert (await _call(lp, admin, "POST", f"/forms/{form['id']}/publish")).status_code == 200
        res = await _patch(lp, form, fields=[*ok, {**field, "label": "Your OTP"}])
        assert (res.status_code, _code(res)) == (422, "asks_for_secret"), res.text
        # The words of a plain form are its own, as before.
        res = await _patch(lp, form, fields=[*ok, field], landing=None)
        assert res.status_code == 200, res.text
        res = await _patch(lp, form, landing=PAGE)
        assert (res.status_code, _code(res)) == (422, "asks_for_secret"), res.text
