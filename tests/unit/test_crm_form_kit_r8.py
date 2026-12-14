"""R8 — choose many, a rating, and "show only if" of a web form (CRM-FORMS WF-3d, task 6093).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-3d build notes".

What this proves against a REAL Postgres, as the role with no BYPASSRLS, through
the real routes and the real public door:

1. A post of a form with the kit makes one lead, with the choices as text and the
   rating as a number, in the org of the token only. The submission keeps the
   choices as a list.
2. A hidden required question does not block a post, and a post that forces a
   value for a hidden question stores no letter of it, in any table.
3. A PATCH that does not name the fields keeps each rule. The draft and the
   versions of a live form (WF-3c) carry the rules, and an Update brings them in.
4. Off the flag: 409 ``kit_off`` on a save, no kit type in the targets, and a
   form that has the kit keeps its page, its posts and its saves. The flag of
   one org opens nothing for another.
5. The public page of a form with no kit question is the same with the flag on
   and off.
6. "Send a test" follows the rules, and a module from the form keeps them.
7. A retry of a failed answer does not ask for a hidden question.
8. The layouts and the look of a picture (WF-3e): the picture of one org draws in
   no page of another, the sweep keeps it, Update alone makes it live, and the flag
   holds each save back.

Without the database every test here SKIPS. A skip is not a pass.
"""
# ruff: noqa: F811 - the fixtures come in by import and are used as arguments

from __future__ import annotations

import base64
import json
import re
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_form_versions_r8 import _do, _get, _public, _save, _update
from tests.unit.test_crm_forms_r8 import _admin, _call, _code, _exec, _q, _rep
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — a fixture
    _count,
    _door,
    _fields,
    _form,
    _submit,
    ns,
)
from tests.unit.test_crm_public_form_retry_r8 import _break, _mend
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

NEED = {"key": "need", "label": "What do you need?", "type": "select", "required": True,
        "options": ["A demo", "Help"]}
WHICH = {"key": "which", "label": "Which parts?", "type": "multiselect", "required": True,
         "options": ["Sales, CRM", "Tasks", "Mail"], "show_if": {"key": "need", "is": "A demo"},
         "maps_to": {"target_id": "lead", "field_key": "description"}}
SIZE = {"key": "size", "label": "How many people?", "type": "number", "required": True,
        "show_if": {"key": "which", "is": "Tasks"}}
STARS = {"key": "stars", "label": "How do you like us?", "type": "rating",
         "maps_to": {"target_id": "lead", "field_key": "custom.stars"}}
ASK = {"first_name": "Ana", "email": "ana@shop.test"}


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_kit_r8.py" in r8_lists.must_run()


@pytest.fixture
def kit(ns, monkeypatch):
    """The public form suite with the kit on, and a custom number field on each CRM."""
    monkeypatch.setattr(get_settings(), "crm_form_kit_orgs", "*", raising=False)
    for org in (ns.org_a, ns.org_b):
        _exec(ns, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type) "
                  "VALUES (CAST(:o AS uuid), 'lead', 'stars', 'Stars', 'number')", o=org)
    return ns


async def _kit_form(p: Any, org: str, **over: Any) -> dict[str, Any]:
    return await _form(p, org, fields=_fields(NEED, WHICH, SIZE, STARS), **over)


def _subs(p: Any, form: dict[str, Any]) -> list[Any]:
    return _q(p, "SELECT * FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
                 "ORDER BY created_at", f=form["id"])


def _leads(p: Any, org: str) -> list[Any]:
    return _q(p, "SELECT * FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=org)


def _everything(p: Any, org: str) -> str:
    """Each row that a post can write, as text."""
    out = []
    for table in ("crm_form_submissions", "crm_leads", "crm_activities", "crm_consents",
                  "crm_form_mails"):
        out += [str(dict(r._mapping)) for r in _q(
            p, f"SELECT * FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=org)]
    return "\n".join(out)


@_DB_GATE
class TestTheAnswers:

    async def test_the_answers_reach_the_lead_of_the_org_of_the_token(self, kit) -> None:
        form = await _kit_form(kit, kit.org_a)
        res = await _submit(kit, form, {**ASK, "need": "A demo", "which": ["Tasks", "Sales, CRM"],
                                        "size": "12", "stars": "4"})
        assert res.status_code == 200, res.text
        (sub,) = _subs(kit, form)
        assert sub.outcome == "created"
        assert sub.answers["which"] == ["Sales, CRM", "Tasks"], "a list, in the order of the form"
        assert (sub.answers["stars"], sub.answers["size"]) == (4, 12)
        (lead,) = _leads(kit, kit.org_a)
        assert lead.description == "Sales, CRM, Tasks"
        assert lead.custom["stars"] == 4
        assert _count(kit, "crm_leads", kit.org_b) == 0
        # The Results tab reads the same list.
        res = await _call(kit, _rep(kit.org_a), "GET", f"/forms/{form['id']}/submissions?detail=1")
        assert res.json()["items"][0]["answers"]["which"] == ["Sales, CRM", "Tasks"]

    async def test_a_hidden_required_question_blocks_nothing(self, kit) -> None:
        form = await _kit_form(kit, kit.org_a)
        res = await _submit(kit, form, {**ASK, "need": "Help"})
        assert res.status_code == 200, res.text
        assert [s.outcome for s in _subs(kit, form)] == ["created"]
        # And one that shows is needed.
        res = await _submit(kit, form, {**ASK, "need": "A demo", "which": ["Tasks"]})
        assert (res.status_code, list(res.json()["fields"])) == (400, ["size"])
        assert len(_subs(kit, form)) == 1

    async def test_a_forced_value_of_a_hidden_question_is_stored_nowhere(self, kit) -> None:
        """Mutation: keep the answer of a hidden question -> its words are in a row."""
        form = await _kit_form(kit, kit.org_a)
        res = await _submit(kit, form, {**ASK, "need": "Help", "which": ["Mail"], "size": "7654321"})
        assert res.status_code == 200, res.text
        (sub,) = _subs(kit, form)
        assert set(sub.answers) == {"first_name", "email", "need"}
        said = _everything(kit, kit.org_a)
        assert "7654321" not in said and "Mail'" not in said
        assert _leads(kit, kit.org_a)[0].description is None

    async def test_a_retry_does_not_ask_for_a_hidden_question(self, kit, monkeypatch) -> None:
        """Mutation: a retry that forgets the rules -> the lead is ``needs_fix``."""
        monkeypatch.setattr(get_settings(), "job_queue", False, raising=False)
        monkeypatch.setattr(get_settings(), "crm_form_retry_orgs", "*", raising=False)
        form = await _kit_form(kit, kit.org_a)
        _break(kit, kit.org_a)
        assert (await _submit(kit, form, {**ASK, "need": "Help"})).status_code == 200
        _mend(kit, kit.org_a)
        (sub,) = _subs(kit, form)
        assert sub.outcome == "failed"
        res = await _call(kit, _admin(kit.org_a), "POST",
                          f"/forms/{form['id']}/submissions/{sub.id}/retry")
        assert (res.status_code, res.json()["outcome"]) == (200, "created"), res.text


@_DB_GATE
class TestTheForm:

    async def test_a_save_of_another_key_keeps_each_rule(self, kit) -> None:
        form = await _kit_form(kit, kit.org_a)
        assert [f.get("show_if") for f in form["fields"]][5:7] == [WHICH["show_if"], SIZE["show_if"]]
        res = await _call(kit, _admin(kit.org_a), "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"], "name": "New"})
        assert res.status_code == 200, res.text
        assert res.json()["fields"] == form["fields"]

    async def test_a_rule_that_cannot_work_is_refused(self, kit) -> None:
        form = await _kit_form(kit, kit.org_a)
        res = await _call(kit, _admin(kit.org_a), "PATCH", f"/forms/{form['id']}", {
            "version": form["version"], "fields": _fields(WHICH, NEED)})
        assert (res.status_code, _code(res)) == (422, "show_if_invalid")
        assert "must come before" in res.json()["detail"]["message"]

    async def test_choose_many_saves_to_no_short_field(self, kit) -> None:
        bad = {**WHICH, "maps_to": {"target_id": "lead", "field_key": "industry"}}
        res = await _call(kit, _rep(kit.org_a), "POST", "/forms", {
            "name": "X", "fields": _fields(NEED, bad)})
        assert (res.status_code, _code(res)) == (422, "invalid_field_spec")

    async def test_the_draft_and_the_versions_carry_the_rules(self, kit, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
        form = await _form(kit, kit.org_a)
        before = await _public(kit, form)
        saved = await _save(kit, form, fields=_fields(NEED, WHICH, SIZE, STARS))
        assert saved["pending"]["fields"][5]["show_if"] == WHICH["show_if"]
        assert await _public(kit, form) == before, "no visitor sees it yet"
        # The test of the waiting changes follows their rules.
        res = await _do(kit, form, "POST", "/test", {"fields": {**ASK, "need": "Help"}, "draft": True})
        assert res.status_code == 200, res.text
        live = await _update(kit, saved)
        assert live["fields"][6]["show_if"] == SIZE["show_if"]
        page = (await _public(kit, live))[1]
        assert '"rules":[["which","need","A demo"],["size","which","Tasks"]]' in page
        # Back to the version of before, and forward again.
        res = await _do(kit, live, "POST", "/versions/1/restore", {"version": live["version"]})
        assert res.status_code == 200, res.text
        assert all("show_if" not in f for f in res.json()["pending"]["fields"])
        (one,) = [v for v in (await _do(kit, live, "GET", "/versions")).json()["items"] if v["live"]]
        res = await _do(kit, live, "GET", f"/versions/{one['number']}")
        assert res.json()["content"]["fields"][5]["show_if"] == WHICH["show_if"]

    async def test_a_test_of_a_form_follows_its_rules(self, kit) -> None:
        form = await _kit_form(kit, kit.org_a)
        path = f"/forms/{form['id']}/test"
        ok = await _call(kit, _admin(kit.org_a), "POST", path, {"fields": {**ASK, "need": "Help"}})
        assert ok.status_code == 200 and ok.json()["outcome"] == "created", ok.text
        bad = await _call(kit, _admin(kit.org_a), "POST", path, {"fields": {**ASK, "need": "A demo"}})
        assert (bad.status_code, list(bad.json()["detail"]["fields"])) == (400, ["which"])
        assert _subs(kit, form) == [] and _leads(kit, kit.org_a) == []


@_DB_GATE
class TestTheFlag:

    async def test_off_it_a_save_is_409_and_the_targets_name_no_kit_type(self, kit, monkeypatch) -> None:
        form = await _form(kit, kit.org_a)
        monkeypatch.setattr(get_settings(), "crm_form_kit_orgs", kit.org_b, raising=False)
        for field in (NEED | {"key": "m", "type": "multiselect"}, STARS,
                      {**SIZE, "show_if": {"key": "need", "is": "Help"}}):
            new = _fields(NEED, field)
            res = await _call(kit, _rep(kit.org_a), "POST", "/forms", {"name": "X", "fields": new})
            assert (res.status_code, _code(res)) == (409, "kit_off")
            res = await _call(kit, _admin(kit.org_a), "PATCH", f"/forms/{form['id']}",
                              {"version": form["version"], "fields": new})
            assert (res.status_code, _code(res)) == (409, "kit_off")
        res = await _call(kit, _rep(kit.org_a), "GET", "/forms/targets")
        assert not re.search(r"multiselect|rating", res.text)
        # The other org is on.
        res = await _call(kit, _rep(kit.org_b), "POST", "/forms", {"name": "X", "fields": _fields(NEED, WHICH)})
        assert res.status_code == 201, res.text
        assert "multiselect" in (await _call(kit, _rep(kit.org_b), "GET", "/forms/targets")).text

    async def test_off_it_the_draft_of_a_live_form_adds_nothing(self, kit, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
        form = await _form(kit, kit.org_a)
        monkeypatch.setattr(get_settings(), "crm_form_kit_orgs", "", raising=False)
        res = await _do(kit, form, "PUT", "/pending",
                        {"version": form["version"], "fields": _fields(NEED, WHICH)})
        assert (res.status_code, _code(res)) == (409, "kit_off")

    async def test_off_it_a_form_that_has_the_kit_goes_on(self, kit, monkeypatch) -> None:
        form = await _kit_form(kit, kit.org_a)
        page = await _public(kit, form)
        monkeypatch.setattr(get_settings(), "crm_form_kit_orgs", "", raising=False)
        assert await _public(kit, form) == page
        res = await _submit(kit, form, {**ASK, "need": "Help", "size": "7654321"})
        assert res.status_code == 200
        assert "7654321" not in json.dumps(_subs(kit, form)[0].answers)
        res = await _call(kit, _admin(kit.org_a), "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"], "fields": (await _get(kit, form))["fields"],
                           "name": "Still here"})
        assert res.status_code == 200, res.text

    async def test_the_page_of_a_plain_form_is_the_same_on_and_off(self, kit, monkeypatch) -> None:
        form = await _form(kit, kit.org_a, fields=_fields(NEED))
        on = await _public(kit, form)
        monkeypatch.setattr(get_settings(), "crm_form_kit_orgs", "", raising=False)
        assert await _public(kit, form) == on
        assert "C.rules" not in on[1]


# ── The layouts and the look of a picture (WF-3e, task 6094) ────────────────

PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 60


@pytest.fixture
def shelf(kit, monkeypatch):
    """The kit suite with an empty shelf, landing pages off, and a child that gives
    the bytes back."""
    from gateway.routes.crm import form_pictures

    async def make(data: bytes, _org: str) -> Any:
        return form_pictures.Made(data, 64, 48)

    def empty() -> None:
        _exec(kit, "DELETE FROM crm_form_pictures WHERE organization_id IN "
                   "(CAST(:a AS uuid), CAST(:b AS uuid))", a=kit.org_a, b=kit.org_b)

    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "", raising=False)
    monkeypatch.setattr(form_pictures, "make", make)
    monkeypatch.setattr(form_pictures, "CACHE", form_pictures._Cache())
    empty()
    yield kit
    empty()


async def _photo(p: Any, org: str, data: bytes = PNG) -> str:
    res = await _call(p, _rep(org), "POST", "/forms/pictures",
                      {"data": base64.b64encode(data).decode()})
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def _look(picture: str, **over: Any) -> dict[str, Any]:
    return {"look": "picture", "picture": picture, "picture_alt": "Our printer", **over}


@_DB_GATE
class TestTheLayouts:

    async def test_a_picture_reaches_the_page_of_its_own_org_only(self, shelf, monkeypatch) -> None:
        photo = await _photo(shelf, shelf.org_a)
        form = await _form(shelf, shelf.org_a, design=_look(photo))
        page = (await _public(shelf, form))[1]
        src = f"data:image/png;base64,{base64.b64encode(PNG).decode()}"
        assert f'<img src="{src}" alt="Our printer">' in page
        # Another org cannot name it, in a new form and in a save.
        new = {"name": "X", "fields": _fields(), "design": _look(photo)}
        res = await _call(shelf, _rep(shelf.org_b), "POST", "/forms", new)
        assert (res.status_code, _code(res)) == (422, "unknown_picture")
        other = await _form(shelf, shelf.org_b)
        res = await _call(shelf, _admin(shelf.org_b), "PATCH", f"/forms/{other['id']}",
                          {"version": other["version"], "design": _look(photo)})
        assert (res.status_code, _code(res)) == (422, "unknown_picture")
        # A row that holds it all the same, by hand, draws nothing, and its preview too.
        _exec(shelf, "UPDATE crm_forms SET design = CAST(:d AS jsonb) WHERE id = CAST(:f AS uuid)",
              d=json.dumps(_look(photo)), f=other["id"])
        assert 'class="shot"' not in (await _public(shelf, other))[1]
        for path, method, body in ((f"/forms/{other['id']}/preview", "GET", None),
                                   ("/forms/preview", "POST", new)):
            res = await _call(shelf, _admin(shelf.org_b), method, path, body)
            assert res.status_code == 200 and "<img" not in res.text
            assert "img-src" not in res.headers["content-security-policy"]
        res = await _call(shelf, _admin(shelf.org_a), "POST", "/forms/preview", new)
        assert src in res.text and "img-src data:" in res.headers["content-security-policy"]

    async def test_a_picture_that_is_gone_stops_no_page_and_no_other_save(self, shelf) -> None:
        photo = await _photo(shelf, shelf.org_a)
        form = await _form(shelf, shelf.org_a, design=_look(photo))
        _exec(shelf, "DELETE FROM crm_form_pictures WHERE id = CAST(:i AS uuid)", i=photo)
        assert 'class="shot"' not in (await _public(shelf, form))[1]
        res = await _call(shelf, _admin(shelf.org_a), "PATCH", f"/forms/{form['id']}",
                          {"version": form["version"], "name": "New name"})
        assert res.status_code == 200, res.text

    async def test_the_sweep_keeps_the_picture_of_a_look(self, shelf, monkeypatch) -> None:
        """Mutation: a sweep that reads the landing pages alone -> the photo is gone."""
        monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
        from gateway.routes.crm import form_pictures

        monkeypatch.setattr(form_pictures, "SHELF_MAX", 3)
        live, waits, idle = [await _photo(shelf, shelf.org_a, PNG + n) for n in (b"1", b"2", b"3")]
        await _form(shelf, shelf.org_a, design=_look(live))
        form = await _form(shelf, shelf.org_a)
        await _save(shelf, form, design=_look(waits))
        _exec(shelf, "UPDATE crm_form_pictures SET uploaded_at = now() - interval '13 hours'")
        new = await _photo(shelf, shelf.org_a, PNG + b"4")
        left = _q(shelf, "SELECT CAST(id AS text) AS id FROM crm_form_pictures")
        assert {r.id for r in left} == {live, waits, new} and idle not in {r.id for r in left}

    async def test_the_look_of_a_live_form_changes_with_update_only(self, shelf, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
        photo = await _photo(shelf, shelf.org_a)
        form = await _form(shelf, shelf.org_a)
        before = await _public(shelf, form)
        saved = await _save(shelf, form, design=_look(photo, layout="steps"))
        assert await _public(shelf, form) == before, "no visitor sees it yet"
        live = await _update(shelf, saved)
        page = (await _public(shelf, live))[1]
        assert 'class="shot"' in page and '"s":{"next":"Next"' in page
        # A version whose picture is gone says so, and a restore of it says so too.
        plain = await _update(shelf, await _save(shelf, live, design={}))
        assert 'class="shot"' not in (await _public(shelf, plain))[1]
        _exec(shelf, "DELETE FROM crm_form_pictures WHERE id = CAST(:i AS uuid)", i=photo)
        found = []
        for row in (await _do(shelf, plain, "GET", "/versions")).json()["items"]:
            one = (await _do(shelf, plain, "GET", f"/versions/{row['number']}")).json()
            if one["content"]["design"].get("picture") == photo:
                found.append((row["number"], one["missing_pictures"]))
        assert [gone for _, gone in found] == [[photo]]
        res = await _do(shelf, plain, "POST", f"/versions/{found[0][0]}/restore",
                        {"version": plain["version"]})
        assert res.status_code == 200 and res.json()["missing_pictures"] == [photo], res.text

    async def test_one_question_at_a_time_sends_what_the_whole_form_sends(self, shelf) -> None:
        form = await _kit_form(shelf, shelf.org_a, design={"layout": "steps"})
        res = await _submit(shelf, form, {**ASK, "need": "Help", "size": "7654321"})
        assert res.status_code == 200
        assert len(_leads(shelf, shelf.org_a)) == 1
        assert "7654321" not in _everything(shelf, shelf.org_a), "a hidden answer is stored nowhere"
        res = await _submit(shelf, form, {**ASK, "need": "A demo"})
        assert res.status_code == 400 and list(res.json()["fields"]) == ["which"]

    async def test_off_the_flag_no_layout_comes_in_and_a_stored_one_stays(self, shelf, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
        photo = await _photo(shelf, shelf.org_a)
        held = await _form(shelf, shelf.org_a, design=_look(photo, layout="line"))
        plain = await _form(shelf, shelf.org_a)
        page = await _public(shelf, held)
        monkeypatch.setattr(get_settings(), "crm_form_kit_orgs", shelf.org_b, raising=False)
        for design in ({"layout": "steps"}, {"look": "picture"}, _look(photo)):
            for res in (await _call(shelf, _rep(shelf.org_a), "POST", "/forms",
                                    {"name": "X", "fields": _fields(), "design": design}),
                        await _call(shelf, _admin(shelf.org_a), "PATCH", f"/forms/{plain['id']}",
                                    {"version": plain["version"], "design": design}),
                        await _do(shelf, plain, "PUT", "/pending",
                                  {"version": plain["version"], "design": design})):
                assert (res.status_code, _code(res)) == (409, "kit_off"), design
        # No upload either: this org has no landing page and no kit.
        res = await _call(shelf, _rep(shelf.org_a), "POST", "/forms/pictures",
                          {"data": base64.b64encode(PNG).decode()})
        assert res.status_code == 404
        assert await _public(shelf, held) == page
        res = await _call(shelf, _admin(shelf.org_a), "PATCH", f"/forms/{held['id']}",
                          {"version": held["version"], "name": "Still here"})
        assert res.status_code == 200, res.text
