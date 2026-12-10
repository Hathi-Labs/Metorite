"""CRM · "Depends on an answer": one form, many pipelines (CRM-FORMS WF-2b, task 5895).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2a and WF-2b
build notes". Column: ``crm_forms.routing`` (migration 682). Epic 4933.

``forms.py`` saves with this module. ``public_form._create`` is the one place
that picks, so the door, the test of a member and the retry pick the same way.

**The shape.** ``{"field_key", "rules": [{"choice", "pipeline_id", "stage_id",
"owner_rule"}]}``, or NULL for one place. ``field_key`` names the switch: one
dropdown question of the form. Each rule names one choice of it.

**"Anything else" is the form's own place**: its pipeline, its stage and its
owner rule. The column holds no second copy of it. So an old gateway that does
not read ``routing`` sends each answer there, and a form that goes back to one
place loses nothing.

**The owner of a rule** is one member, or none. With none, the owner rule of
the form decides. A rule has no round robin, so a form has one cursor
(``rr_cursor``), and it moves under the form lock as before.

**The pick** (:func:`place_for`). The server reads the stored rules and the
checked answer only. No other key of the body and no query names a place. An
empty answer, a choice that the question does not offer, a choice with no
rule, and a question that is gone or is no dropdown each go to "Anything else".

**A place that is gone.** A rule whose pipeline or stage is gone or closed goes
to "Anything else" too, as ``needs_fix``, and the first task says why. When that
place is gone as well, the target does what it did before: the default pipeline.

**The choice that the question does not offer** (:func:`unknown_choice`). The
door takes it for the switch question only, because a page can be 24 hours old
and a member can change the choices in that time. It stays on the submission and in
the task. No CRM field takes it.

**Tenancy (R5).** Each statement runs in the session of the caller, so RLS
binds it. A pipeline of another org reads as gone.

Fences: ``tests/unit/test_crm_form_routing.py`` and
``tests/unit/test_crm_form_routing_r8.py`` (R8).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from acb_common.studio_fields import MAX_OPTION_CHARS
from fastapi import HTTPException
from gateway import form_targets
from gateway.routes.crm.core import CLOSING_TYPES
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import text

#: The most rules of one form.
RULES_MAX = 20

#: The targets that a rule can send an answer to.
TARGETS: tuple[str, ...] = ("lead", "deal")


class RuleOwner(BaseModel):
    """The owner of one rule: a member. A round robin is the form's only."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["member"]
    email: str = Field(max_length=254)


class Rule(BaseModel):
    """One choice of the switch question, and where its answers go."""

    model_config = ConfigDict(extra="forbid")

    choice: str = Field(min_length=1, max_length=MAX_OPTION_CHARS)
    pipeline_id: str
    #: The stage of a new deal. A lead has none.
    stage_id: str | None = None
    owner_rule: RuleOwner | None = None

    @field_validator("pipeline_id", "stage_id")
    @classmethod
    def _uuid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return str(uuid.UUID(value))
        except ValueError:
            raise ValueError("This is not an id.") from None


class Routing(BaseModel):
    """The rules of a form. "Anything else" is the form's own place."""

    model_config = ConfigDict(extra="forbid")

    field_key: str = Field(min_length=1, max_length=64)
    rules: list[Rule] = Field(min_length=1, max_length=RULES_MAX)


@dataclass(frozen=True, slots=True)
class Place:
    """Where the record of one answer goes. ``choice`` is the rule that
    matched. ``note`` is the line for the first task when the place that the
    form names is gone, so the answer went to a fallback."""

    pipeline_id: str | None
    stage_id: str | None
    owner: str | None = None
    choice: str | None = None
    note: str | None = None


# ── The stored value ────────────────────────────────────────────────────────


def routing_of(value: Any) -> Routing | None:
    """The rules of a stored value, or None for one place. A value that some
    other code wrote badly is None, so no post fails on it."""
    if isinstance(value, str | bytes):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if not isinstance(value, dict):
        return None
    try:
        return Routing.model_validate(value)
    except ValidationError:
        return None


def out(value: Any) -> dict[str, Any] | None:
    """A stored value as the routes answer it."""
    routing = routing_of(value)
    return routing.model_dump() if routing is not None else None


def switch_key(form: Any) -> str | None:
    """The key of the question that picks the place, or None for one place."""
    routing = routing_of(getattr(form, "routing", None))
    return routing.field_key if routing is not None else None


# ── The pick ────────────────────────────────────────────────────────────────


def _options(fields: Sequence[Mapping[str, Any]], key: str) -> list[str] | None:
    """The choices of the dropdown question *key*, or None when the form has no
    such question or it is no dropdown."""
    for field in fields:
        if str(field.get("key") or "") == key:
            if form_targets.form_type(str(field.get("type") or "")) != "select":
                return None
            return [str(o) for o in field.get("options") or []]
    return None


def choice_of(routing: Routing, fields: Sequence[Mapping[str, Any]],
              answers: Mapping[str, Any]) -> str | None:
    """The answer to the switch question when the form offers it, else None.
    It reads the question as it is now, because a retry does not check its
    stored answers again."""
    options = _options(fields, routing.field_key)
    answer = answers.get(routing.field_key)
    if not options or not isinstance(answer, str) or answer not in options:
        return None
    return answer


def unknown_choice(key: str | None, field: Mapping[str, Any], answer: Any) -> bool:
    """True for a text answer to the switch question *key* that the question
    does not offer."""
    return (key is not None and str(field.get("key") or "") == key
            and isinstance(answer, str) and answer not in (_options([field], key) or [answer]))


_LEAD_PLACE_SQL = (
    "SELECT 1 FROM crm_pipelines p JOIN crm_lead_pipeline_stages ps ON ps.pipeline_id = p.id "
    "JOIN crm_lead_statuses s ON s.id = ps.status_id "
    "WHERE p.id = CAST(:p AS uuid) AND p.kind = 'lead' AND s.type IN ('open', 'ongoing') LIMIT 1"
)
_DEAL_PLACE_SQL = (
    "SELECT s.type FROM crm_pipelines p JOIN crm_pipeline_stages ps ON ps.pipeline_id = p.id "
    "JOIN crm_deal_statuses s ON s.id = ps.status_id "
    "WHERE p.id = CAST(:p AS uuid) AND p.kind = 'deal' AND s.id = CAST(:s AS uuid)"
)


async def _usable(db: Any, target: str, pipeline_id: str, stage_id: str | None) -> bool:
    """True when a new record can start in this place now."""
    if target == "lead":
        return (await db.execute(text(_LEAD_PLACE_SQL), {"p": pipeline_id})).first() is not None
    if stage_id is None:
        return False
    row = (await db.execute(text(_DEAL_PLACE_SQL), {"p": pipeline_id, "s": stage_id})).first()
    return row is not None and row.type not in CLOSING_TYPES


def _own_place(form: Any) -> Place:
    """The form's own place: the place of a form with no rules, and
    "Anything else" of a form with rules."""
    if str(form.target) == "deal":
        pipeline = getattr(form, "deal_pipeline_id", None)
        stage = getattr(form, "deal_stage_id", None)
        return Place(str(pipeline) if pipeline else None, str(stage) if stage else None)
    pipeline = getattr(form, "lead_pipeline_id", None)
    return Place(str(pipeline) if pipeline else None, None)


async def place_for(db: Any, form: Any, fields: Sequence[Mapping[str, Any]],
                    answers: Mapping[str, Any]) -> Place:
    """Where the record of one post goes. See "The pick" in the module
    docstring. A form with no rules runs no statement."""
    own = _own_place(form)
    target = str(form.target)
    routing = routing_of(getattr(form, "routing", None))
    if routing is None or target not in TARGETS:
        return own
    choice = choice_of(routing, fields, answers)
    rule = next((r for r in routing.rules if r.choice == choice), None)
    if rule is not None:
        if await _usable(db, target, rule.pipeline_id, rule.stage_id):
            return Place(rule.pipeline_id, rule.stage_id, choice=rule.choice,
                         owner=rule.owner_rule.email if rule.owner_rule else None)
        return Place(own.pipeline_id, own.stage_id, note=(
            f'This form sends "{rule.choice}" to a pipeline or a stage that is gone, closed or empty. '
            'So this answer went to "Anything else". Open the form and pick another place.'))
    # The deal target says the same of its own place (``form_deal.deal_place``).
    if target == "lead" and own.pipeline_id and not await _usable(db, target, own.pipeline_id, None):
        return Place(own.pipeline_id, None, note=(
            'The pipeline of "Anything else" of this form is gone or empty. So this lead is in no '
            "pipeline. Open the form and pick another place."))
    return own


# ── The checks of a save ────────────────────────────────────────────────────


def _refused(code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": code, "message": message, **extra})


_LEAD_IDS_SQL = (
    "SELECT id FROM crm_pipelines WHERE kind = 'lead' AND id = ANY(CAST(:ids AS uuid[]))"
)
_DEAL_IDS_SQL = (
    "SELECT id FROM crm_pipelines WHERE kind = 'deal' AND id = ANY(CAST(:ids AS uuid[]))"
)
_STAGES_SQL = (
    "SELECT ps.pipeline_id, ps.status_id, s.type FROM crm_pipeline_stages ps "
    "JOIN crm_deal_statuses s ON s.id = ps.status_id "
    "WHERE ps.pipeline_id = ANY(CAST(:ids AS uuid[]))"
)


def check_question(routing: Routing, fields: Sequence[Mapping[str, Any]]) -> None:
    """The switch is a dropdown question of the form, and each rule names one
    of its choices, once."""
    options = _options(fields, routing.field_key)
    if options is None:
        raise _refused(
            "routing_question",
            "The question that picks the pipeline is gone, or it is not a dropdown list. "
            "Pick another question.", field_key=routing.field_key)
    seen: set[str] = set()
    for rule in routing.rules:
        # The answer of a visitor is trimmed, so such a choice matches no answer.
        if rule.choice != rule.choice.strip():
            raise _refused("routing_choice", f"The choice '{rule.choice}' starts or ends with a "
                           "space. Remove the space.", choices=[rule.choice])
        if rule.choice not in options:
            raise _refused(
                "routing_choice",
                f"The question does not offer '{rule.choice}' any more. Change that rule or "
                "remove it.", choices=[rule.choice])
        if rule.choice in seen:
            raise _refused("routing_choice", f"Two rules name '{rule.choice}'. Remove one.",
                           choices=[rule.choice])
        seen.add(rule.choice)


async def check_places(db: Any, target: str, routing: Routing, *, publish: bool) -> None:
    """Each rule names a pipeline of the target's kind in the bound org, and a
    stage of it. With *publish*, each deal rule names an open stage, and the
    pipeline of each lead rule has one."""
    if target not in TARGETS:
        raise _refused("unknown_target", "This form target takes no rules.", target=target)
    ids = sorted({r.pipeline_id for r in routing.rules})
    sql = _LEAD_IDS_SQL if target == "lead" else _DEAL_IDS_SQL
    found = {str(r.id) for r in (await db.execute(text(sql), {"ids": ids})).fetchall()}
    stages: dict[tuple[str, str], str] = {}
    if target == "deal":
        stages = {(str(r.pipeline_id), str(r.status_id)): r.type for r in (
            await db.execute(text(_STAGES_SQL), {"ids": ids})).fetchall()}
    for rule in routing.rules:
        if rule.pipeline_id not in found:
            raise _refused("pipeline_not_found",
                           f"The rule for '{rule.choice}' needs a {target} pipeline of your CRM.")
        if target == "lead":
            if rule.stage_id is not None:
                raise _refused("stage_not_in_pipeline",
                               f"The rule for '{rule.choice}' makes a lead, so it takes no stage.")
            if publish and not await _usable(db, target, rule.pipeline_id, None):
                raise _refused("routing_choice", f"The pipeline for '{rule.choice}' has no open "
                               "status. Add one to it, or pick another pipeline.")
            continue
        if rule.stage_id is None:
            if publish:
                raise _refused("stage_not_in_pipeline", f"Pick the stage for '{rule.choice}'.")
            continue
        kind = stages.get((rule.pipeline_id, rule.stage_id))
        if kind is None:
            raise _refused("stage_not_in_pipeline",
                           f"The stage for '{rule.choice}' is not in its pipeline.")
        if publish and kind in CLOSING_TYPES:
            raise _refused("stage_closed",
                           f"The stage for '{rule.choice}' is won or lost. Pick an open stage.")


__all__ = [
    "RULES_MAX",
    "TARGETS",
    "Place",
    "Routing",
    "Rule",
    "RuleOwner",
    "check_places",
    "check_question",
    "choice_of",
    "out",
    "place_for",
    "routing_of",
    "switch_key",
    "unknown_choice",
]
