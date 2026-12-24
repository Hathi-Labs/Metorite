"""CRM-FORMS WF-3d (task 6093): choose many, a rating, and "show only if".

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-3d build notes".
Code: ``gateway/routes/crm/form_kit.py``, ``form_page.py``, ``public_form.py``
and ``forms.py``. Hermetic. The real rows are in ``test_crm_form_kit_r8.py``,
and a real browser runs the page in ``e2e/crm-form-kit.spec.ts``.

The page that the browser runs is ``tests/fixtures/crm_form_kit_page.html``.
Write it again with ``uv run python -m tests.unit.test_crm_form_kit --write``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from fastapi import HTTPException
from gateway import form_targets
from gateway.routes.crm import (
    flags,
    form_embed,
    form_kit,
    form_landing,
    form_page,
    form_preview,
    forms,
    public_form,
)
from gateway.routes.crm import form_targets as crm_form_targets

PAGE = Path(__file__).resolve().parents[1] / "fixtures" / "crm_form_kit_page.html"
ORG = "acme"


def _f(key: str, kind: str, label: str = "", **over: Any) -> dict[str, Any]:
    return {"key": key, "label": label or key, "type": kind, **over}


#: The form of most cases: what -> which -> why, and a rating.
QUESTIONS: list[dict[str, Any]] = [
    _f("email", "email", "Email", required=True),
    _f("need", "select", "What do you need?", options=["A demo", "Help"], required=True),
    _f("which", "multiselect", "Which parts?", options=["Sales, CRM", "Tasks", "Mail"], required=True,
       show_if={"key": "need", "is": "A demo"}),
    _f("size", "number", "How many people?", required=True, show_if={"key": "which", "is": "Tasks"}),
    _f("stars", "rating", "How do you like us?"),
]


def _stored(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [forms.stored_field(forms.FormFieldIn.model_validate(f)) for f in raw]


FIELDS = _stored(QUESTIONS)


def _check(given: dict[str, Any], fields: list[dict[str, Any]] | None = None):
    return public_form.check_values(fields or FIELDS, {"email": "a@b.test", **given})


# ── The server decides ──────────────────────────────────────────────────────


def test_a_hidden_required_question_blocks_nothing() -> None:
    answers, errors = _check({"need": "Help"})
    assert errors == {} and answers == {"email": "a@b.test", "need": "Help"}


def test_a_shown_required_question_is_needed() -> None:
    _, errors = _check({"need": "A demo"})
    assert errors == {"which": public_form.FIELD_TEXT["required"]}
    _, errors = _check({"need": "A demo", "which": ["Tasks"]})
    assert errors == {"size": public_form.FIELD_TEXT["required"]}


def test_the_answer_of_a_hidden_question_is_dropped() -> None:
    """Mutation: let a hidden key into the extra keys -> the forced value is stored."""
    answers, errors = _check({"need": "Help", "which": ["Tasks"], "size": "9", "extra": "x"})
    assert errors == {} and answers == {"email": "a@b.test", "need": "Help", "extra": "x"}


def test_a_hidden_source_hides_the_next_question_too() -> None:
    assert form_kit.hidden_keys(FIELDS, {"need": "Help", "which": ["Tasks"]}) == {"which", "size"}
    assert form_kit.hidden_keys(FIELDS, {"need": "A demo", "which": ["Tasks"]}) == set()
    assert form_kit.hidden_keys(FIELDS, {"need": "A demo", "which": ["Mail"]}) == {"size"}


def test_a_source_with_a_bad_answer_is_an_error_and_shows_nothing_else() -> None:
    _, errors = _check({"need": "No such"})
    assert errors == {"need": public_form.FIELD_TEXT["select"]}


@pytest.mark.parametrize("rule", [
    {"key": "gone", "is": "A demo"}, {"key": "stars", "is": "5"}, {"key": "email", "is": "a@b.test"},
    {"key": "need", "is": "No such choice"}, {"key": "which", "is": "Tasks"},
], ids=["gone", "later", "not a list", "no such choice", "itself"])
def test_a_rule_that_cannot_work_hides_nothing_and_is_refused(rule) -> None:
    raw = [dict(f) for f in QUESTIONS[:3]] + [dict(QUESTIONS[4])]
    raw[2]["show_if"] = rule
    fields = _stored(raw)
    assert form_kit.rules(fields) == []
    assert _check({"need": "Help"}, fields)[1] == {"which": public_form.FIELD_TEXT["required"]}
    with pytest.raises(HTTPException) as exc:
        forms.check_show_if(forms.FormIn(name="F", fields=raw))
    assert (exc.value.status_code, exc.value.detail["code"], exc.value.detail["field"]) == (
        422, "show_if_invalid", 2)


def test_the_question_that_picks_the_pipeline_always_shows() -> None:
    raw = [_f("a", "select", options=["x", "y"]),
           _f("b", "select", options=["p", "q"], show_if={"key": "a", "is": "x"})]
    rule = {"choice": "p", "pipeline_id": "11111111-1111-4111-8111-111111111111"}
    body = forms.FormIn(name="F", fields=raw, routing={"field_key": "b", "rules": [rule]})
    with pytest.raises(HTTPException) as exc:
        forms.check_show_if(body)
    assert exc.value.detail["code"] == "show_if_invalid"
    forms.check_show_if(forms.FormIn(name="F", fields=raw))


# ── The answers ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "kept"), [
    (["Mail", "Sales, CRM"], ["Sales, CRM", "Mail"]), ("Tasks", ["Tasks"]), (["Tasks", "Tasks"], ["Tasks"]),
])
def test_choose_many_keeps_its_choices_in_the_order_of_the_question(raw, kept) -> None:
    field = {**FIELDS[2], "show_if": None}
    assert public_form.check_value(field, raw) == (kept, None)


@pytest.mark.parametrize("raw", [["No such"], [1], {"a": 1}, 7, ["Tasks"] * 9, True, [["Tasks"]]])
def test_choose_many_refuses_any_other_answer(raw) -> None:
    assert public_form.check_value(FIELDS[2], raw) == (None, public_form.FIELD_TEXT["multiselect"])


@pytest.mark.parametrize("raw", [[], None, "", "  "])
def test_an_empty_choose_many_is_required_or_nothing(raw) -> None:
    assert public_form.check_value(FIELDS[2], raw) == (None, public_form.FIELD_TEXT["required"])
    assert public_form.check_value({**FIELDS[2], "required": False}, raw) == (None, None)


def test_choices_that_are_too_long_as_text_are_refused() -> None:
    options = [f"{n:02d} " + "x" * 70 for n in range(40)]
    field = {**FIELDS[2], "options": options}
    assert public_form.check_value(field, options)[1] == public_form.FIELD_TEXT["too_long"]


@pytest.mark.parametrize(("raw", "kept"), [("1", 1), (5, 5), (3.0, 3)])
def test_a_rating_is_a_whole_number_from_1_to_5(raw, kept) -> None:
    assert public_form.check_value(FIELDS[4], raw) == (kept, None)


@pytest.mark.parametrize("raw", [0, 6, "0", "6", 2.5, True, "five", "٣", [3], "33"])
def test_a_rating_refuses_any_other_answer(raw) -> None:
    assert public_form.check_value(FIELDS[4], raw) == (None, public_form.FIELD_TEXT["rating"])


def test_the_answer_of_a_choose_many_that_is_gone_stays_on_the_submission() -> None:
    """The page of the visitor is older than the form. A hidden question of the form stays out."""
    given = {"need": "Help", "gone": ["A, b", "C"], "long": ["x" * 3000], "bad": [1], "none": [],
             "blank": [" "], "which": ["Tasks"]}
    answers, errors = _check(given)
    assert errors == {}
    assert answers["gone"] == "A, b, C" and len(answers["long"]) == public_form.VALUE_MAX
    assert not {"bad", "none", "blank", "which"} & set(answers)


def test_the_summary_shows_the_choices_as_text() -> None:
    said = public_form.summary(FIELDS, {"which": ["Sales, CRM", "Mail"], "stars": 4})
    assert said == "Which parts?: Sales, CRM, Mail\nHow do you like us?: 4"


# ── The page ────────────────────────────────────────────────────────────────


def _config(fields: list[dict[str, Any]], **over: Any) -> dict[str, Any]:
    return {"fields": [{"key": f["key"], "type": form_kit.kind_of(f)} for f in fields],
            "ft": "1.x", "tag": None, "context": {}, "pm": None, "t": form_page.TEXTS, "nv": "v1:x",
            "codes": {}, "kit": True, "rules": form_kit.rules(fields), **over}


def _page(**over: Any) -> str:
    return form_page.render_form("Tell us", FIELDS, "n0nce", _config(FIELDS, **over),
                                 notice="Your privacy notice.").decode("utf-8")


def test_the_page_hides_no_question_in_its_html_and_draws_native_controls() -> None:
    """With no script, each question shows."""
    page = _page()
    body = page.split("<body", 1)[1].split("<script", 1)[0]
    assert body.count('class="f"') == 5 and 'class="f" hidden' not in body
    assert body.count('<input type="checkbox" name="f_which"') == 3
    assert [f'name="f_stars" value="{n}"' in body for n in range(1, 6)] == [True] * 5
    assert '<fieldset id="f_which" role="group" tabindex="-1" ' in body
    assert "<legend>Which parts? <span" in body
    assert form_page.RATING_HINT in body and "Shows only if" not in body


def test_the_page_gets_the_rules_and_the_script_of_the_kit() -> None:
    page = _page()
    assert '"rules":[["which","need","A demo"],["size","which","Tasks"]]' in page
    assert form_page._KIT_SCRIPT in page
    assert form_page._KIT_SCRIPT_AGAIN in _page(again=True)


def test_a_hidden_question_that_the_server_marks_loses_its_rule_on_the_page() -> None:
    """Mutation: keep the rule -> the next key press hides the question, and the visitor is stuck.
    The browser test answers it and sends."""
    for script in (form_page._KIT_SCRIPT, form_page._KIT_SCRIPT_AGAIN):
        assert "if(OFF[k])C.rules=C.rules.filter(function(r){return r[0]!==k;});" in script
        assert "OFF={}" not in script


def test_a_form_with_no_kit_question_gets_no_byte_of_it() -> None:
    plain = _stored(QUESTIONS[:2])
    assert not form_kit.uses_kit(plain) and "show_if" not in plain[1]
    config = {k: v for k, v in _config(plain).items() if k not in ("kit", "rules")}
    page = form_page.render_form("F", plain, "n", config).decode()
    assert form_page._KIT_STYLE not in page and form_page._SCRIPT in page
    assert "C.rules" not in page


def test_a_choice_with_markup_is_escaped() -> None:
    bad = '"><script>alert(1)</script>'
    fields = _stored([_f("a", "multiselect", options=[bad], show_if=None),
                      _f("b", "text", show_if={"key": "a", "is": bad})])
    for config in (_config(fields), None):
        page = form_page.render_form("F", fields, "n", config).decode()
        assert "<script>alert" not in page


def test_the_preview_says_when_a_question_shows() -> None:
    page = form_page.render_form("F", FIELDS, "n", None).decode()
    assert "Shows only if &quot;What do you need?&quot; is &quot;A demo&quot;." in page
    assert "<script" not in page


def test_a_landing_page_gets_the_kit_too() -> None:
    parts = {"parts": [{"kind": "form"}]}
    page = form_page.render_form("F", FIELDS, "n", _config(FIELDS),
                                 landing=form_landing.Page(parts, "Acme")).decode()
    assert form_page._KIT_STYLE in page and form_page._KIT_SCRIPT in page


def test_the_kit_takes_a_whole_row_of_two_columns() -> None:
    assert form_page._wide(FIELDS) == [False, False, True, True, True]


def test_the_kit_script_refuses_a_script_it_does_not_know() -> None:
    with pytest.raises(RuntimeError):
        form_page.kit_script("var f;")


def test_a_frame_leaves_room_for_each_choice() -> None:
    def height(fields):
        return form_embed.iframe_height(SimpleNamespace(fields=fields, show_marketing_box=False), {})

    many = FIELDS[2]
    more = {**many, "options": [*many["options"], "One more"]}
    assert height([more]) - height([many]) == form_embed._CHOICE_HEIGHT
    assert height([FIELDS[4]]) > form_embed.IFRAME_HEIGHT


def test_the_page_of_the_browser_test_is_the_page() -> None:
    assert PAGE.read_text(encoding="utf-8") == _page(), "run this file with --write"


# ── A save ──────────────────────────────────────────────────────────────────


@pytest.fixture
def org(monkeypatch):
    settings = get_settings()
    for name, value in (("crm_enabled", True), ("crm_orgs", f"{ORG},globex"),
                        ("crm_forms_orgs", ORG), ("crm_form_kit_orgs", "")):
        monkeypatch.setattr(settings, name, value, raising=False)
    monkeypatch.setattr(forms, "current_tenant", lambda: ORG)
    return settings


def test_the_flag_needs_the_forms_flag_and_the_mode_names_it(org, monkeypatch) -> None:
    from acb_common import flag_registry
    from gateway.routes.crm import settings as crm_settings

    assert not flags.form_kit_allowed(ORG), "empty lets no org in"
    monkeypatch.setattr(org, "crm_form_kit_orgs", "acme,globex", raising=False)
    assert flags.form_kit_allowed(ORG) and not flags.form_kit_allowed(None)
    assert not flags.form_kit_allowed("globex"), "globex has no forms"
    monkeypatch.setattr(org, "crm_enabled", False, raising=False)
    assert not flags.form_kit_allowed(ORG)
    assert "crm_form_kit_orgs" in flag_registry.OWNER_ONLY_FLAGS
    assert "form_kit" in crm_settings.CrmModeModel.model_fields


@pytest.mark.parametrize("extra", [
    _f("z", "multiselect", options=["a"]), _f("z", "rating"),
    _f("z", "text", show_if={"key": "need", "is": "Help"})], ids=["many", "rating", "rule"])
def test_off_the_flag_a_save_adds_nothing_of_the_kit(org, monkeypatch, extra) -> None:
    body = forms.FormIn(name="F", fields=[*QUESTIONS[:2], extra])
    with pytest.raises(HTTPException) as exc:
        forms.check_kit(body)
    assert (exc.value.status_code, exc.value.detail["code"]) == (409, "kit_off")
    # A form that holds it already can still be saved, also with other words.
    row = SimpleNamespace(fields=_stored([*QUESTIONS[:2], extra]))
    forms.check_kit(forms.FormIn(name="G", fields=[*QUESTIONS[:2], {**extra, "label": "New"}]), row)
    monkeypatch.setattr(org, "crm_form_kit_orgs", ORG, raising=False)
    forms.check_kit(body)


def test_off_the_flag_a_stored_rule_does_not_change(org) -> None:
    rule = {"key": "need", "is": "Help"}
    row = SimpleNamespace(fields=_stored([*QUESTIONS[:2], _f("z", "text", show_if=rule)]))
    new = forms.FormIn(name="F", fields=[*QUESTIONS[:2], _f("z", "text", show_if={**rule, "is": "A demo"})])
    with pytest.raises(HTTPException):
        forms.check_kit(new, row)
    forms.check_kit(forms.FormIn(name="F", fields=[*QUESTIONS[:2], _f("z", "text")]), row)


def test_the_targets_of_an_org_off_the_flag_name_no_kit_type() -> None:
    out = {"field_key": "a", "types": ["text", "multiselect", "rating", "number"]}
    assert forms._no_kit(out)["types"] == ["text", "number"]


def test_a_rule_survives_the_round_trip_of_a_form() -> None:
    """Mutation: drop ``show_if`` from ``_field_out`` -> the next PATCH loses the rule."""
    out = forms._field_out(FIELDS[2])
    assert out["show_if"] == {"key": "need", "is": "A demo"} and out["type"] == "multiselect"
    assert forms.stored_field(forms.FormFieldIn.model_validate(out)) == FIELDS[2]
    # The module of a form dumps each question again (WF-2d).
    again = forms.FormFieldIn.model_validate(forms.FormFieldIn.model_validate(out).model_dump())
    assert forms.stored_field(again) == FIELDS[2]
    assert "show_if" not in forms._field_out(FIELDS[0])


def test_a_question_with_a_rule_names_nobody_and_fills_no_required_field() -> None:
    to = {"maps_to": {"target_id": "lead", "field_key": "email"}}
    raw = _f("e", "email", required=True, **to)
    hidden = {**raw, "show_if": {"key": "need", "is": "Help"}}
    need = {"email": form_targets.TargetField("email", "Email", ("email",), required=True)}
    for field, missing in ((raw, 0), (hidden, 1)):
        fields = [forms.FormFieldIn.model_validate(field)]
        assert len(forms.required_unmapped(need, fields)) == missing
        assert forms.names_the_person(crm_form_targets.LEAD, fields) is (missing == 0)


def test_choose_many_saves_to_long_text_and_a_rating_to_a_number() -> None:
    lead = {key for key, _, types in crm_form_targets.LEAD_COLUMNS if "multiselect" in types}
    deal = {key for key, _, types, _ in crm_form_targets.DEAL_COLUMNS if "multiselect" in types}
    assert (lead, deal) == ({"description"}, {"deal.description"})
    custom = crm_form_targets.CUSTOM_TYPES
    assert [k for k, t in custom.items() if "multiselect" in t] == ["textarea"]
    assert [k for k, t in custom.items() if "rating" in t] == ["number", "decimal"]


def test_the_preview_of_a_draft_draws_the_kit() -> None:
    raw = {"name": "F", "fields": [*QUESTIONS, {"key": "x", "type": "rating", "label": "R", "show_if": 3}]}
    page = form_preview.draft_page(raw, "Acme", "n").decode()
    assert page.count('class="rate"') == 1 and page.count('class="many"') == 1


if __name__ == "__main__" and "--write" in sys.argv:
    PAGE.write_text(_page(), encoding="utf-8")
