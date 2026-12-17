"""CRM-FORMS WF-2a and WF-2b (tasks 5894 and 5895): where the answers of a form
go, with no database.

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2a and WF-2b
build notes". Code: ``gateway/routes/crm/form_routing.py`` and ``forms.py``. The
real-database half is ``test_crm_form_routing_r8.py``.

* The pick reads the question as it is now, and only its own choices.
* A stored value that is not valid is one place, so no post fails on it.
* Only the switch question takes a choice that it does not offer.
* The checks of a save name the choice in plain words.
* A save of the same place is no move.
* Migration 685 (found by content) is expand only.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from fastapi import HTTPException
from gateway.routes.crm import form_routing, forms, public_form

_ROOT = Path(__file__).resolve().parents[2]
PIPE, STAGE = str(uuid.uuid4()), str(uuid.uuid4())

NEED = {"key": "need", "label": "Need", "type": "select", "options": ["Printer", "Parts"]}
SIZE = {"key": "size", "label": "Size", "type": "select", "options": ["S", "L"]}
RULE = {"choice": "Parts", "pipeline_id": PIPE, "stage_id": STAGE, "owner_rule": None}
ROUTING = {"field_key": "need", "rules": [RULE]}


def migration() -> Path:
    """The migration of ``crm_forms.routing``, found by content (R1)."""
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "ADD COLUMN IF NOT EXISTS routing JSONB" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0]


# ── The migration ───────────────────────────────────────────────────────────


def test_the_migration_is_expand_only() -> None:
    sql = migration().read_text(encoding="utf-8")
    code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "SET lock_timeout" in code and "crm_forms_routing" in code
    assert "routing JSONB;" in code, "nullable, with no default"
    for word in ("RENAME", "DROP ", "SET NOT NULL", "UPDATE ", "DELETE "):
        assert word not in code.upper(), word


def test_each_reader_and_the_writer_name_the_column() -> None:
    assert "routing" in forms._COLUMNS.split(", ")
    assert "routing" in public_form._FORM_COLUMNS.split(", ")
    assert "CAST(:routing AS jsonb)" in forms._INSERT_SQL
    assert "routing = CAST(:routing AS jsonb)" in forms._UPDATE_SQL


# ── The pick ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("fields", "answers", "want"), [
    ([NEED], {"need": "Parts"}, "Parts"),
    ([NEED], {"need": "Printer"}, "Printer"),
    ([NEED], {"need": "parts"}, None),
    ([NEED], {"need": ""}, None),
    ([NEED], {"need": None}, None),
    ([NEED], {"need": ["Parts"]}, None),
    ([NEED], {"need": True}, None),
    ([NEED], {}, None),
    ([NEED], {"size": "Parts"}, None),
    ([], {"need": "Parts"}, None),
    ([SIZE], {"need": "Parts"}, None),
    ([{**NEED, "type": "text"}], {"need": "Parts"}, None),
    ([{**NEED, "options": ["Printer"]}], {"need": "Parts"}, None),
    ([{**NEED, "options": None}], {"need": "Parts"}, None),
])
def test_the_choice_is_one_that_the_question_offers_now(fields: Any, answers: Any, want: Any) -> None:
    routing = form_routing.routing_of(ROUTING)
    assert form_routing.choice_of(routing, fields, answers) == want


@pytest.mark.parametrize("value", [
    None, "", "x", "[]", [], 7, {}, {"field_key": "need"}, {"field_key": "need", "rules": []},
    {**ROUTING, "extra": 1}, {"field_key": "need", "rules": [{**RULE, "pipeline_id": "x'; --"}]},
    {"field_key": "need", "rules": [RULE] * 21},
])
async def test_a_stored_value_that_is_not_valid_is_one_place(value: Any) -> None:
    """It runs no statement, so a bad row never fails a post."""
    form = SimpleNamespace(target="lead", lead_pipeline_id=PIPE, routing=value)
    assert form_routing.routing_of(value) is None and form_routing.out(value) is None
    assert form_routing.switch_key(form) is None
    place = await form_routing.place_for(None, form, [NEED], {"need": "Parts"})
    assert place == form_routing.Place(PIPE, None)


def test_a_stored_value_reads_as_text_and_as_an_object() -> None:
    for value in (ROUTING, json.dumps(ROUTING)):
        assert form_routing.out(value) == ROUTING


async def test_a_form_with_no_rules_runs_no_statement() -> None:
    deal = SimpleNamespace(target="deal", deal_pipeline_id=PIPE, deal_stage_id=STAGE)
    assert await form_routing.place_for(None, deal, [], {}) == form_routing.Place(PIPE, STAGE)
    lead = SimpleNamespace(target="lead", lead_pipeline_id=None, deal_pipeline_id=PIPE, routing=None)
    assert await form_routing.place_for(None, lead, [], {}) == form_routing.Place(None, None)


# ── The choice that the question does not offer ─────────────────────────────


def test_only_the_switch_question_takes_an_unknown_choice() -> None:
    given = {"need": " Gone ", "size": "XXL"}
    assert public_form.check_values([NEED], {"need": "Gone"}) == (
        {}, {"need": public_form.FIELD_TEXT["select"]}), "no switch, as before"
    answers, errors = public_form.check_values([NEED, SIZE], given, "need")
    assert answers == {"need": "Gone"} and list(errors) == ["size"]


@pytest.mark.parametrize("bad", [["Parts"], {"a": 1}, 7, True, "x" * 2001])
def test_the_switch_question_still_takes_text_only(bad: Any) -> None:
    _, errors = public_form.check_values([NEED], {"need": bad}, "need")
    assert list(errors) == ["need"]


def test_a_required_switch_still_needs_an_answer() -> None:
    _, errors = public_form.check_values([{**NEED, "required": True}], {"need": "  "}, "need")
    assert errors == {"need": public_form.FIELD_TEXT["required"]}


@pytest.mark.parametrize(("key", "field", "answer", "want"), [
    ("need", NEED, "Gone", True), ("need", NEED, "Parts", False), (None, NEED, "Gone", False),
    ("need", SIZE, "Gone", False), ("need", {**NEED, "type": "text"}, "Gone", False),
])
def test_unknown_choice(key: Any, field: Any, answer: Any, want: bool) -> None:
    assert form_routing.unknown_choice(key, field, answer) is want


# ── The checks of a save ────────────────────────────────────────────────────


def _refusal(fields: list[dict[str, Any]], *rules: dict[str, Any]) -> dict[str, Any]:
    routing = form_routing.Routing.model_validate({"field_key": "need", "rules": list(rules) or [RULE]})
    with pytest.raises(HTTPException) as exc:
        form_routing.check_question(routing, fields)
    assert exc.value.status_code == 422
    return exc.value.detail


def test_the_question_is_a_dropdown_of_the_form() -> None:
    for fields in ([], [SIZE], [{**NEED, "type": "text"}]):
        assert _refusal(fields)["code"] == "routing_question"


def test_a_rule_names_a_choice_of_the_question_once() -> None:
    gone = _refusal([{**NEED, "options": ["Printer"]}])
    assert gone["code"] == "routing_choice" and "'Parts'" in gone["message"]
    twice = _refusal([NEED], RULE, RULE)
    assert twice["code"] == "routing_choice" and "Two rules name 'Parts'" in twice["message"]
    form_routing.check_question(form_routing.routing_of(ROUTING), [NEED])


def test_a_save_of_the_same_place_is_no_move() -> None:
    """The stored rules and the body of a save compare as values. Mutation:
    compare the model with the dict -> red."""
    current = {"target": "deal", "lead_pipeline_id": None, "deal_pipeline_id": PIPE,
               "deal_stage_id": STAGE, "routing": form_routing.out(ROUTING)}
    body = forms.FormIn.model_validate({"name": "x", **current})
    assert forms.moved_keys(body, current) == []
    other = {**ROUTING, "rules": [{**RULE, "choice": "Printer"}]}
    body = forms.FormIn.model_validate({"name": "x", **current, "routing": other, "target": "lead"})
    assert forms.moved_keys(body, current) == ["target", "routing"]
    assert forms.TARGET_KEYS == ("target", "lead_pipeline_id", "deal_pipeline_id",
                                 "deal_stage_id", "routing")


def test_a_rule_for_a_choice_with_a_space_at_its_edge_is_refused() -> None:
    """The answer of a visitor is trimmed, so ``" A"`` would match no rule and
    each answer would go to "Anything else" in silence."""
    fields = [{"key": "q", "type": "select", "options": [" A", "B"]}]
    place = "11111111-1111-1111-1111-111111111111"
    with pytest.raises(HTTPException) as err:
        form_routing.check_question(form_routing.Routing(
            field_key="q", rules=[form_routing.Rule(choice=" A", pipeline_id=place)]), fields)
    assert err.value.detail["code"] == "routing_choice" and "space" in err.value.detail["message"]
    form_routing.check_question(form_routing.Routing(
        field_key="q", rules=[form_routing.Rule(choice="B", pipeline_id=place)]), fields)
