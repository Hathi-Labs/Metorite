"""CRM · choose many, a rating, and "show only if" of a web form (CRM-FORMS WF-3d, task 6093).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-3d build notes".

**The two question types.** ``multiselect`` is a list of tick boxes, and its
answer is a list of its choices. A CRM field, a note and a mail read it as text,
by :func:`text_of`. ``rating`` is a whole number from 1 to 5.

**The rule.** ``show_if`` of a question is ``{"key", "is"}``: the question shows
only when the EARLIER question ``key``, a dropdown list or a choose-many, holds
the choice ``is``. :func:`rules` gives each rule that works, in the order of the
form. A rule that does not work hides nothing, so no question can be lost.

**The server decides.** :func:`hidden_keys` is the one rule of the server
(``public_form.check_values``). A hidden question is never required, and its
answer is not stored. A question whose own source is hidden is hidden too. The
page reads the same list of rules (``C.rules``), and it hides by the same rule.
The page is a help only: with no script, each question shows.

**The flag.** ``CRM_FORM_KIT_ORGS`` lets a member save one of these
(``forms.check_kit``). The page of a form that has one reads no flag, so a form
that is live stays as it is.

This module is pure: no SQL and no flag. Fences:
``tests/unit/test_crm_form_kit.py`` and ``tests/unit/test_crm_form_kit_r8.py``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from gateway import form_targets

CHOOSE_MANY = "multiselect"
RATING = "rating"
#: The types that the flag holds back.
TYPES: tuple[str, ...] = (CHOOSE_MANY, RATING)
#: The types of a question that a rule can read.
SOURCES: tuple[str, ...] = ("select", CHOOSE_MANY)
#: The numbers of a rating.
SCALE: tuple[int, ...] = (1, 2, 3, 4, 5)
#: Between two choices of one answer, where the answer is text.
JOIN = ", "


def kind_of(field: Mapping[str, Any]) -> str:
    """The form type of a stored question."""
    return form_targets.form_type(str(field.get("type") or "text"))


def _key(field: Mapping[str, Any]) -> str:
    return str(field.get("key") or "")


def _choices(field: Mapping[str, Any]) -> list[str]:
    return [str(o) for o in field.get("options") or []]


def uses_kit(fields: Sequence[Mapping[str, Any]]) -> bool:
    """True when the form has a question of the kit, or a rule."""
    return any(kind_of(f) in TYPES or f.get("show_if") for f in fields)


def problem(fields: Sequence[Mapping[str, Any]], index: int) -> str | None:
    """What is wrong with the rule of question *index*, as one sentence, or None."""
    rule = fields[index].get("show_if")
    if not rule:
        return None
    at = next((n for n, f in enumerate(fields) if _key(f) == rule.get("key")), None)
    if at is None:
        return "the question that it waits for is gone."
    source = fields[at]
    said = f"'{source.get('label') or _key(source)}'"
    if at >= index:
        return f"{said} must come before it."
    if kind_of(source) not in SOURCES:
        return f"{said} must be a dropdown list or a choose-many question."
    if rule.get("is") not in _choices(source):
        return f"{said} does not offer '{rule.get('is')}'."
    return None


def rules(fields: Sequence[Mapping[str, Any]]) -> list[tuple[str, str, str]]:
    """Each rule that works, as ``(question, source, choice)``, in the order of the form."""
    return [(_key(f), str(f["show_if"]["key"]), str(f["show_if"]["is"]))
            for n, f in enumerate(fields)
            if isinstance(f.get("show_if"), Mapping) and problem(fields, n) is None]


def hidden_by(rule_list: Sequence[tuple[str, str, str]], answers: Mapping[str, Any]) -> set[str]:
    """The keys that *rule_list* hides for *answers*."""
    out: set[str] = set()
    for key, source, choice in rule_list:
        answer = answers.get(source)
        shows = choice in answer if isinstance(answer, list) else answer == choice
        if source in out or not shows:
            out.add(key)
    return out


def hidden_keys(fields: Sequence[Mapping[str, Any]], answers: Mapping[str, Any]) -> set[str]:
    """The keys of the questions that do not show for *answers*, the checked
    answers of one post."""
    return hidden_by(rules(fields), answers)


def many(field: Mapping[str, Any], raw: Any) -> list[str] | None:
    """The choices of a choose-many answer in the order of the question, each
    once. None for an answer that the question does not offer."""
    options = _choices(field)
    given = [raw] if isinstance(raw, str) else raw
    if not isinstance(given, list) or len(given) > max(len(options), 1):
        return None
    if any(not isinstance(o, str) or o not in options for o in given):
        return None
    return [o for o in dict.fromkeys(options) if o in given]


def rating(raw: Any) -> int | None:
    """The number of a rating, or None for any other value."""
    if isinstance(raw, str) and len(raw) == 1 and raw in "12345":
        return int(raw)
    if isinstance(raw, int | float) and not isinstance(raw, bool) and raw in SCALE:
        return int(raw)
    return None


def text_of(answer: Any) -> Any:
    """A choose-many answer as text. Any other answer stays as it is."""
    return JOIN.join(str(a) for a in answer) if isinstance(answer, list) else answer


__all__ = ["CHOOSE_MANY", "JOIN", "RATING", "SCALE", "SOURCES", "TYPES", "hidden_by",
           "hidden_keys", "kind_of", "many", "problem", "rating", "rules", "text_of", "uses_kit"]
