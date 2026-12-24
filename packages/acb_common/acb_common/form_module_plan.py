"""The plan of a CRM module that a web form makes (CRM-FORMS WF-2d, task 5897).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2d build notes".

One question of the form gives one field of the module, and this module holds
the rules of that. It is pure: no I/O, no SQL and no flag. The route
(``gateway/routes/crm/form_new_module.py``) and the chat tool
(``crm_module_from_form``) read it. The dialog holds the same rules in
``src/app/crm/lib/forms/moduleFromForm.ts``, and ``form_module_plan.json`` of
``tests/fixtures`` holds the cases that both sides must answer alike.

A *question* is a field of ``FormIn``, as a mapping: ``key``, ``label``,
``type`` (the form word or the stored word) and ``maps_to``.

**The name question.** Each module has a field "Name" already, the name of a
record. So the first short text question called "Name" fills that field, and it
makes no field of its own (:func:`name_question`).

**The person.** An email, a phone and a name also name the person in the
contacts (D-WF rule 4). :func:`person_columns` says which question fills which
column of the contact.

Fence: ``tests/unit/test_form_module_plan.py``.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

#: The longest name of a module (``own_modules.NAME_MAX``).
NAME_MAX = 40
#: The longest name of a field that the plan gives. The module takes 120.
LABEL_MAX = 80
#: The names that each module uses already (``own_modules.base_fields``).
BASE_LABELS: tuple[str, ...] = ("Name", "Stage", "Added", "Owner", "Contact", "Answers")

#: The type of a question -> the type of its field in the module. A module
#: takes no dropdown, because its choices can never change. So the answer of one
#: is kept as text, and so is the answer of a type that is not here.
FIELD_TYPE: Mapping[str, str] = {
    "text": "text", "email": "email", "phone": "phone", "textarea": "longText",
    "longText": "longText", "select": "text", "checkbox": "checkbox", "number": "number",
    "date": "date", "multiselect": "longText", "multiSelect": "longText", "rating": "number",
}

#: The labels of a question that asks for the whole name of a person.
NAME_LABELS: frozenset[str] = frozenset({"name", "full name", "your name", "your full name"})
_FIRST_LABELS = frozenset({"first name", "given name", "your first name"})
_LAST_LABELS = frozenset({"last name", "family name", "surname", "your last name"})


def field_type(question_type: object) -> str:
    """The type of the module field of a question of *question_type*."""
    return FIELD_TYPE.get(str(question_type or ""), "text")


def is_dropdown(question: Mapping[str, Any]) -> bool:
    """True for a question whose choices the module does not keep."""
    return str(question.get("type") or "") in ("select", "multiselect")


def clean(value: object) -> str:
    """One line of text with no hidden character: no space at either end, and
    one space between words. The two joiners stay, as a module name keeps them."""
    plain = "".join(c for c in str(value or "")
                    if unicodedata.category(c) != "Cf" or c in "‌‍")
    return " ".join("".join(" " if unicodedata.category(c) == "Cc" else c for c in plain).split())


def _fold(value: object) -> str:
    return clean(value).casefold()


def _key(question: Mapping[str, Any]) -> str:
    return str(question.get("key") or "")


def _column_now(question: Mapping[str, Any]) -> str:
    """The column of a lead or a contact that a question fills now, such as ``last_name``."""
    maps = question.get("maps_to")
    return str(maps.get("field_key") or "").rsplit(".", 1)[-1] if isinstance(maps, Mapping) else ""


def name_question(questions: Sequence[Mapping[str, Any]]) -> str | None:
    """The key of the question that gives each record its name, or None."""
    return next((_key(q) for q in questions
                 if q.get("type") == "text" and _fold(q.get("label")) in NAME_LABELS), None)


def _contact_questions(questions: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """The email question and the phone question that give the contact. A
    question that fills that column of a lead or a contact now wins. With none,
    the first of the type by order wins."""
    out: dict[str, str] = {}
    for column in ("email", "phone"):
        of_type = [q for q in questions if q.get("type") == column]
        mapped = [q for q in of_type if _column_now(q) == column]
        for q in (mapped or of_type)[:1]:
            out[_key(q)] = column
    return out


def person_columns(questions: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """The column of the contact that a question fills, by the key of the question.

    The email question and the phone question (:func:`_contact_questions`), and
    the name questions. A text question is one of the name by its label, or
    because it fills a name of a lead or a contact now. Each column takes one
    question."""
    contact = _contact_questions(questions)
    out: dict[str, str] = {}
    for q in questions:
        kind, label = q.get("type"), _fold(q.get("label"))
        column = contact.get(_key(q), "")
        if kind == "text":
            now = _column_now(q)
            if label in _FIRST_LABELS or (now == "first_name" and label not in _LAST_LABELS):
                column = "first_name"
            elif label in NAME_LABELS or label in _LAST_LABELS or now == "last_name":
                column = "last_name"
        if column and column not in out.values():
            out[_key(q)] = column
    return out


def field_label(question: Mapping[str, Any], number: int, used: set[str]) -> str:
    """The name of the field of question *number*. It adds to *used*, so no two
    fields get one name. A label with no letter and no digit gives "Question 3"."""
    said = clean(question.get("label"))
    if not any(c.isalnum() for c in said):
        said = f"Question {number}"
    base = said[:LABEL_MAX].strip()
    label, n = base, 2
    while label.casefold() in used:
        end = f" {n}"
        label, n = f"{base[:LABEL_MAX - len(end)].strip()}{end}", n + 1
    used.add(label.casefold())
    return label


def proposed_fields(questions: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """One field for each question, in order, as ``{question, label, type}``.
    The name question is not in it (:func:`name_question`)."""
    skip, used = name_question(questions), {b.casefold() for b in BASE_LABELS}
    return [{"question": _key(q), "label": field_label(q, n, used), "type": field_type(q.get("type"))}
            for n, q in enumerate(questions, start=1) if skip is None or _key(q) != skip]


def proposed_name(form_name: object) -> str:
    """A name for the module, from the name of the form. It ends at a word."""
    name = clean(form_name)
    if len(name) <= NAME_MAX:
        return name
    cut = name[:NAME_MAX + 1].rsplit(" ", 1)[0] if " " in name[:NAME_MAX + 1] else name
    return cut[:NAME_MAX].strip()


__all__ = [
    "BASE_LABELS",
    "FIELD_TYPE",
    "LABEL_MAX",
    "NAME_LABELS",
    "NAME_MAX",
    "clean",
    "field_label",
    "field_type",
    "is_dropdown",
    "name_question",
    "person_columns",
    "proposed_fields",
    "proposed_name",
]
