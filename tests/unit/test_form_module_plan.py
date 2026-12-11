"""The plan of a CRM module that a web form makes (WF-2d, task 5897).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2d build notes".
Code: ``acb_common/form_module_plan.py``. The dialog answers the same cases:
``src/app/crm/lib/forms/moduleFromForm.test.ts`` reads the same file.

Hermetic: the module is pure.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from acb_common import form_module_plan as plan
from acb_common.studio_fields import MAX_LABEL_CHARS
from gateway import form_targets
from gateway.routes.crm import form_module, forms, own_modules

_CASES = json.loads((Path(__file__).parents[1] / "fixtures" / "form_module_plan.json").read_text(
    encoding="utf-8"))


@pytest.mark.parametrize("case", _CASES["plans"], ids=lambda c: c["case"])
def test_each_case_of_the_shared_file(case: dict[str, Any]) -> None:
    questions = case["questions"]
    assert plan.name_question(questions) == case["name"]
    assert plan.person_columns(questions) == case["person"]
    assert plan.proposed_fields(questions) == case["fields"]


@pytest.mark.parametrize("given,name", _CASES["names"])
def test_the_name_of_the_module_comes_from_the_name_of_the_form(given: str, name: str) -> None:
    assert plan.proposed_name(given) == name


def test_the_plan_gives_only_what_a_module_takes() -> None:
    """Mutation: a type or a base name that the module store changed -> red."""
    assert set(plan.FIELD_TYPE.values()) <= set(own_modules.FIELD_TYPES)
    # Each type of a form has a type of a module, and a question of it can fill that field.
    for kind in form_targets.FORM_TYPES:
        assert kind in plan.FIELD_TYPE, kind
        assert kind in form_module.FORM_TYPES[plan.field_type(kind)], kind
    assert own_modules._BASE_LABELS == plan.BASE_LABELS
    assert own_modules.NAME_MAX == plan.NAME_MAX and plan.LABEL_MAX < MAX_LABEL_CHARS
    assert {f"contact.{c}" for c in ("first_name", "last_name", "email", "phone")} == (
        form_module.PERSON_KEYS)


@pytest.mark.parametrize("case", _CASES["plans"], ids=lambda c: c["case"])
def test_the_module_store_takes_each_proposal(case: dict[str, Any]) -> None:
    """Mutation: give two fields one name, or the name of a base field -> red."""
    entry = own_modules.module_entry(own_modules.ModuleIn(name="Event sign-up", fields=[
        own_modules.ModuleFieldIn(label=f["label"], type=f["type"]) for f in case["fields"]]))
    base = len(own_modules._BASE_LABELS)
    assert [f["label"] for f in entry["fields"]][base:] == [f["label"] for f in case["fields"]]


def test_a_long_label_is_cut_and_two_of_them_stay_apart() -> None:
    questions = [{"key": f"f{n}", "label": "x" * 200, "type": "text"} for n in range(3)]
    labels = [f["label"] for f in plan.proposed_fields(questions)]
    assert len(set(labels)) == 3 and all(len(x) <= plan.LABEL_MAX for x in labels)
    assert labels[1].endswith(" 2") and labels[2].endswith(" 3")


def test_a_form_of_the_most_questions_still_gives_a_plan() -> None:
    questions = [{"key": f"f{n}", "label": f"Question {n}", "type": "text"}
                 for n in range(forms.FIELDS_MAX)]
    assert len(plan.proposed_fields(questions)) == forms.FIELDS_MAX > own_modules.FIELDS_MAX
