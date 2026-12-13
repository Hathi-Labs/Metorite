"""CRM · setup — apply a whole CRM setup as one change set (CRM-SET SET-1a).

Spec: ``project-docs/specs/crm_conversational.md`` §15.4, task 6263.

    GET  /crm/setup/preview  the plan as Apply makes it, and writes nothing
    POST /crm/setup/apply    make the pipelines and the stages of one plan

**What it does.** The chat tool ``crm_apply_setup`` (``apps/agents/agent-crm``)
shows the member ONE card with each pipeline and stage of a plan. After
Approve, it sends the plan here. The route checks the whole plan first, and
reads only while it checks. Then it makes each pipeline through
``pipelines.create_pipeline_in`` (which makes each new stage through
``admin.create_status_in``), and sets each win chance through
``pipelines.set_stage_values_in``. All of it runs on ONE session, so a failure
writes nothing: no pipeline, no stage and no Change history row.

**The preview** (review round 1). ``GET /crm/setup/preview?plan=<json>``
runs the whole apply in one transaction and then rolls it back. So it sees
each stage that the apply adds (the won and lost stages of the org) or reuses
(a stage that the CRM holds, or one that an earlier pipeline of the same plan
makes), and each refusal of the apply, before the card. It answers each
stage with its source, and one ``planned`` pin for each pipeline. The card
sends the pins back, and the apply refuses with 409 ``plan_changed`` when its
plan differs from the card. Nothing that the preview did stays.

**The change set.** The writes run inside ``change_log.change_set()``, so each
row that they log holds the same ``change_set_id`` (migration 783). The answer
holds the id, the counts and the end of the Undo.
``POST /crm/change-history/sets/{id}/undo`` (``change_log.py``) reverses the
whole set for :data:`change_log.SET_UNDO_DAYS` days. This module adds no write
of its own and no second Undo: each row is the row of the helper that made it.

**Who may.** ``CRM_SETUP_CHAT_ORGS`` (404 first, so a dark org never sees a
403), and an admin (``admin:access:manage``). ``CRM_SETUP_CHAT_ORGS`` acts only
where ``CRM_PIPELINES_ORGS`` and ``CRM_STAGE_EDIT_ORGS`` name the org too
(``flags.setup_chat_allowed``). Mirror mode answers 409
``mirror_mode_settings``, because Zoho owns the pipelines.

**Fields** (SET-1c, task 6267). A plan may also name custom fields. Each one
goes through ``field_studio.create_field_in``, the one create path of a field,
after the pipelines and inside the same change set. So each field has its own
``field`` row in the set, and the set Undo deletes it while no record holds a
value in it (``field_studio._undo_field``), else 409 ``in_use`` and nothing
changes. A plan with fields needs ``CRM_FIELD_STUDIO_ORGS`` too, because only
the studio edits a field after the setup. A field whose label a field of the
same record type has already is a 422, so a setup never makes a second
"Industry".

**v1 scope.** A lead status has no win chance in a pipeline, so a plan that
gives one is a 422.

The organization comes from the bound tenant (R5), never from the request,
and so do the actor and ``via`` (R11, ``change_log.via_of``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query, Request
from gateway.routes.crm import change_log
from gateway.routes.crm.core import (
    CLAMPED_PROBABILITY,
    STATUS_TYPES,
    SYSTEM_FIELDS,
    _tenant_session,
    assert_writable,
    current_tenant,
    lock_pipeline_creates,
    router,
)
from gateway.routes.crm.field_studio import (
    FieldIn,
    FieldType,
    OptionIn,
    create_field_in,
    key_taken,
)
from gateway.routes.crm.fields import ENTITY_BY_SLUG
from gateway.routes.crm.flags import field_studio_allowed, require_crm_setup_chat
from gateway.routes.crm.pipelines import (
    ADMIN_ONLY,
    MAX_NAME,
    MAX_STAGES,
    NewStageIn,
    PipelineCreateIn,
    _fold,
    _kind_of,
    _pipeline_stages_sql,
    create_pipeline_in,
    plan_pipeline,
    set_stage_values_in,
)
from gateway.routes.projects.core import is_transient
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

#: The most pipelines that one plan may make.
MAX_PIPELINES = 10

#: The most custom fields that one plan may make (SET-1c).
MAX_FIELDS = 30

#: The most options of one picklist field of a plan.
MAX_FIELD_OPTIONS = 50


class SetupStageIn(BaseModel):
    """One stage of a planned pipeline, in order."""

    model_config = ConfigDict(extra="forbid")

    name: str = ""
    #: The type of a NEW stage, as ``POST /crm/pipelines`` takes it. With none,
    #: a new stage is ``open``, or ``won``/``lost`` for a closing name.
    type: str | None = None
    #: The win chance of the stage in this pipeline, 0 to 100. A deal stage only.
    probability: StrictInt | None = None


class SetupPipelineIn(BaseModel):
    """One planned pipeline: a name, a kind and its stages in order."""

    model_config = ConfigDict(extra="forbid")

    name: str = ""
    #: ``deal`` (the default) or ``lead``.
    kind: str = "deal"
    stages: list[SetupStageIn] = Field(default_factory=list, max_length=MAX_STAGES)
    #: The pins of the card, as ``GET /crm/setup/preview`` gave them: one for
    #: each stage of the pipeline as Apply makes it. With them, a plan that
    #: differs from the card refuses with 409 ``plan_changed``.
    planned: list[str] | None = Field(default=None, max_length=MAX_STAGES + 2)


class SetupFieldIn(BaseModel):
    """One planned custom field (SET-1c): the record type, a label, a type,
    and the options of a picklist. The studio checks the rest at the apply."""

    model_config = ConfigDict(extra="forbid")

    #: ``leads``, ``contacts``, ``organizations`` or ``deals``.
    entity: str
    label: str = Field(min_length=1, max_length=80)
    type: FieldType
    #: The option labels of a ``select`` or a ``multiselect``, in order.
    options: list[str] | None = Field(default=None, max_length=MAX_FIELD_OPTIONS)
    required: bool = False
    help_text: str | None = Field(default=None, max_length=500)
    #: The record type that a ``lookup`` points at.
    lookup_target: str | None = None


class SetupPlanIn(BaseModel):
    """``POST /crm/setup/apply``. No other key: the actor, the tenant and
    ``via`` never come from the body (R11)."""

    model_config = ConfigDict(extra="forbid")

    pipelines: list[SetupPipelineIn] = Field(default_factory=list, max_length=MAX_PIPELINES)
    #: SET-1c: the custom fields, made after the pipelines in the same set.
    fields: list[SetupFieldIn] = Field(default_factory=list, max_length=MAX_FIELDS)


class SetupPipelineOut(BaseModel):
    id: str
    name: str
    kind: str
    #: The stages that the pipeline holds now, the won and lost stages that the
    #: create added too.
    stages: int


class SetupStageOut(BaseModel):
    name: str
    type: str
    #: ``new``: this setup makes it. ``existing``: a stage that the CRM holds,
    #: which the pipeline shares and which stays after the Undo. ``added``: the
    #: won or lost stage of the org, which the CRM adds so that a deal closes.
    source: str
    #: The win chance that the setup sets, or None.
    probability: int | None = None


class SetupPipelinePlanOut(BaseModel):
    name: str
    kind: str
    stages: list[SetupStageOut]
    #: The pins of this pipeline. The card sends them back with the apply.
    planned: list[str]


class SetupFieldOut(BaseModel):
    """One field as the apply makes it (SET-1c)."""

    entity: str
    #: The key that the CRM made from the label. It never changes.
    key: str
    label: str
    type: str


class SetupPreviewOut(BaseModel):
    pipelines: list[SetupPipelinePlanOut]
    #: SET-1c: each field of the plan, as Apply makes it.
    fields: list[SetupFieldOut] = Field(default_factory=list)


class SetupAppliedOut(BaseModel):
    #: The change set. ``POST /crm/change-history/sets/{id}/undo`` reverses it.
    change_set_id: str
    pipelines: list[SetupPipelineOut]
    #: SET-1c: the custom fields that this apply made.
    fields: list[SetupFieldOut] = Field(default_factory=list)
    #: The stages in all the new pipelines.
    stages: int
    #: The stages that this apply made. A stage that the CRM held is reused.
    new_stages: int
    #: The Change history rows of the set.
    changes: int
    #: The end of the Undo of the set, in UTC.
    undo_until: str


def _refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _create_body(pipeline: SetupPipelineIn) -> PipelineCreateIn:
    return PipelineCreateIn(
        name=pipeline.name, kind=pipeline.kind,
        stages=[NewStageIn(name=s.name, type=s.type) for s in pipeline.stages],
    )


def _fold_label(value: str) -> str:
    return " ".join((value or "").split()).casefold()


def _field_body(field: SetupFieldIn) -> FieldIn:
    """The body of ``POST /crm/fields/{entity}`` for one planned field."""
    return FieldIn(
        label=field.label, type=field.type, required=field.required,
        help_text=field.help_text, lookup_target=field.lookup_target,
        options=(
            [OptionIn(label=o) for o in field.options] if field.options is not None
            else None
        ),
    )


def _check_fields_shape(plan: SetupPlanIn) -> None:
    """The checks of the fields that need no read (SET-1c)."""
    seen: set[tuple[str, str]] = set()
    for field in plan.fields:
        if field.entity not in ENTITY_BY_SLUG:
            raise HTTPException(status_code=422, detail=(
                f"The record type of the field {change_log.quoted(field.label)} is one "
                f"of: {', '.join(ENTITY_BY_SLUG)}."
            ))
        key = (field.entity, _fold_label(field.label))
        if not key[1]:
            raise HTTPException(status_code=422, detail="Each field needs a label.")
        if key in seen:
            raise HTTPException(status_code=422, detail=(
                f"The plan names the field {change_log.quoted(field.label)} on "
                f"{field.entity} twice. Keep it once."
            ))
        seen.add(key)
        try:
            _field_body(field)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=(
                f"Each option of the field {change_log.quoted(field.label)} needs a "
                "label of 1 to 120 characters."
            )) from exc


def _check_shape(plan: SetupPlanIn) -> None:
    """The checks that need no read. Each refusal names what to change."""
    if not plan.pipelines and not plan.fields:
        raise HTTPException(status_code=422, detail=(
            "A setup needs at least one pipeline or one field. Add a pipeline with "
            "its stages, or a field."
        ))
    _check_fields_shape(plan)
    seen: set[tuple[str, str]] = set()
    for pipeline in plan.pipelines:
        kind = _kind_of(pipeline.kind)
        name = " ".join((pipeline.name or "").split())
        if not name or len(name) > MAX_NAME:
            raise HTTPException(status_code=422, detail=(
                f"Each pipeline needs a name of 1 to {MAX_NAME} characters."
            ))
        key = (kind.status_kind, _fold(name))
        if key in seen:
            raise HTTPException(status_code=422, detail=(
                f"The plan names the {kind.pipeline_noun} {change_log.quoted(name)} "
                "twice. Keep it once."
            ))
        seen.add(key)
        if not pipeline.stages:
            raise HTTPException(status_code=422, detail=(
                f"The {kind.pipeline_noun} {change_log.quoted(name)} needs its "
                f"{kind.stage_nouns}, in order."
            ))
        for stage in pipeline.stages:
            wanted = (stage.type or "").strip().lower()
            if wanted and wanted not in STATUS_TYPES:
                raise HTTPException(status_code=422, detail=(
                    f"The type of {change_log.quoted(stage.name)} is one of: "
                    f"{', '.join(STATUS_TYPES)}."
                ))
            if stage.probability is None:
                continue
            if kind.status_kind != "deal":
                raise HTTPException(status_code=422, detail=(
                    f"A lead status has no win chance in a pipeline. Leave out the "
                    f"win chance of {change_log.quoted(stage.name)}."
                ))
            if not 0 <= stage.probability <= 100:
                raise HTTPException(status_code=422, detail=(
                    f"The win chance of {change_log.quoted(stage.name)} is a whole "
                    "number from 0 to 100."
                ))


async def _check_plans(db: Any, plan: SetupPlanIn) -> None:
    """Every refusal of each create, before any write. It reads only.

    Each pipeline goes through ``plan_pipeline``, the checks of
    ``POST /crm/pipelines``: Mirror mode, a name that a pipeline holds, a stage
    that is hidden or gone, no open stage, and the rest. Then each win chance
    must fit the type of its stage (D-CRM-10): a won stage is 100 and a lost
    stage is 0, in each pipeline."""
    for pipeline in plan.pipelines:
        planned = await plan_pipeline(db, _create_body(pipeline))
        types = {_fold(p.name): p.type for p in planned.stages}
        for stage in pipeline.stages:
            if stage.probability is None:
                continue
            pinned = CLAMPED_PROBABILITY.get(types.get(_fold(stage.name), ""))
            if pinned is not None and stage.probability != pinned:
                raise HTTPException(status_code=422, detail=(
                    f"{change_log.quoted(stage.name)} is a "
                    f"'{types.get(_fold(stage.name))}' stage, so its win chance is "
                    f"{pinned}. Set {pinned}, or leave it out (D-CRM-10)."
                ))
    await _check_fields(db, plan)


#: The labels of the fields of one record type, retired ones too.
#: A field of the Salesforce mirror is not a field of the CRM (crm_connectors.md §4.7).
_FIELD_LABELS_SQL = (
    "SELECT label FROM crm_field_defs WHERE entity = :entity "
    "AND source IS DISTINCT FROM 'salesforce'"
)


async def _check_fields(db: Any, plan: SetupPlanIn) -> None:
    """The checks of the fields that read (SET-1c). A plan with fields needs
    the field studio, and a label that a field of the same record type has
    already is a 422: the setup never makes a second field of that name. The
    studio checks the rest (type, options, lookup) at the apply."""
    if not plan.fields:
        return
    if not field_studio_allowed(current_tenant()):
        raise HTTPException(status_code=422, detail=(
            "Custom fields are not on for this organization. Leave the fields out "
            "of the setup."
        ))
    held: dict[str, set[str]] = {}
    for field in plan.fields:
        if field.entity not in held:
            rows = (await db.execute(
                text(_FIELD_LABELS_SQL), {"entity": ENTITY_BY_SLUG[field.entity]},
            )).fetchall()
            held[field.entity] = (
                {_fold_label(str(r.label)) for r in rows}
                | {_fold_label(f.label) for f in SYSTEM_FIELDS.get(field.entity, ())}
            )
        if _fold_label(field.label) in held[field.entity]:
            raise HTTPException(status_code=422, detail=(
                f"{field.entity.capitalize()} have a field named "
                f"{change_log.quoted(field.label)} already. Use that field (restore it "
                "in CRM settings when it is retired), or give the new field another name."
            ))


def _pin(stage: Any, made_here: set[str]) -> str:
    """The pin of one planned stage. A stage that this setup makes has no id
    that lasts (the preview rolls back), so its pin is its name and type. A
    stage that the CRM held before the setup is pinned by its id."""
    if stage.source == "new" or (stage.id and str(stage.id) in made_here):
        return f"new:{stage.type}:{_fold(str(stage.name))}"
    return f"{stage.source}:{stage.id}"


def _plan_changed() -> HTTPException:
    return _refuse(409, "plan_changed", (
        "The CRM setup changed after the card was shown, so nothing was made. "
        "Ask for the setup again to see the new plan."
    ))


async def _apply_fields(
    db: Any, user: Any, plan: SetupPlanIn, *, via: str,
) -> list[SetupFieldOut]:
    """Make each field of the plan through the one create path of a field,
    in the caller's transaction (SET-1c). Each logs its own ``field`` row."""
    made: list[SetupFieldOut] = []
    for field in plan.fields:
        row = await create_field_in(db, user, field.entity, _field_body(field), via=via)
        made.append(SetupFieldOut(
            entity=field.entity, key=str(row.key), label=str(row.label),
            type=str(row.type),
        ))
    return made


async def _apply(
    db: Any, user: Any, plan: SetupPlanIn, *, via: str,
) -> tuple[list[SetupPipelineOut], int, list[SetupPipelinePlanOut]]:
    """Make each pipeline and set each win chance, in the caller's transaction.
    Returns the pipelines, the count of the stages that it made, and the plan
    of each pipeline as it was made. A pin that differs is 409 ``plan_changed``.
    The fields of the plan are :func:`_apply_fields`, after this."""
    made: list[SetupPipelineOut] = []
    plans: list[SetupPipelinePlanOut] = []
    new_stages = 0
    #: The ids of the stages that this setup made, so a later pipeline of the
    #: plan that reuses one shows it as new, and the Undo removes it.
    made_here: set[str] = set()
    for pipeline in plan.pipelines:
        kind = _kind_of(pipeline.kind)
        body = _create_body(pipeline)
        planned = await plan_pipeline(db, body, lock=True)
        pins = [_pin(p, made_here) for p in planned.stages]
        if pipeline.planned is not None and pins != list(pipeline.planned):
            raise _plan_changed()
        before = set(made_here)
        new_stages += sum(1 for p in planned.stages if p.source == "new")
        pipeline_id = await create_pipeline_in(db, user, body, via=via)
        rows = (await db.execute(
            text(_pipeline_stages_sql(kind)), {"p": pipeline_id},
        )).fetchall()
        ids = {_fold(str(r.name)): str(r.id) for r in rows}
        for p in planned.stages:
            if p.source == "new" and _fold(str(p.name)) in ids:
                made_here.add(ids[_fold(str(p.name))])
        chances: dict[str, int] = {}
        for stage in pipeline.stages:
            if stage.probability is None:
                continue
            chances[_fold(stage.name)] = stage.probability
            await set_stage_values_in(
                db, user, pipeline_id, ids[_fold(stage.name)],
                {"probability": stage.probability}, via=via,
            )
        made.append(SetupPipelineOut(
            id=pipeline_id, name=str(planned.name), kind=kind.status_kind,
            stages=len(rows),
        ))
        plans.append(SetupPipelinePlanOut(
            name=str(planned.name), kind=kind.status_kind, planned=pins,
            stages=[SetupStageOut(
                name=str(p.name), type=str(p.type),
                source="new" if (p.source == "new" or (p.id and str(p.id) in before))
                else str(p.source),
                probability=chances.get(_fold(str(p.name))),
            ) for p in planned.stages],
        ))
    return made, new_stages, plans


#: The count and the first time of the rows of one set.
_SET_COUNT_SQL = (
    "SELECT count(*) AS n, min(at) AS first FROM crm_change_log "
    "WHERE change_set_id = CAST(:s AS uuid)"
)


class _DryRun(Exception):
    """Ends the transaction of the preview, so that it rolls back."""

    def __init__(self, out: SetupPreviewOut) -> None:
        super().__init__("preview")
        self.out = out


def _busy(exc: DBAPIError) -> HTTPException:
    taken = key_taken(exc, strict=True)
    if taken is not None:
        return taken
    if not is_transient(exc):
        raise exc
    return _refuse(409, "try_again", (
        "Someone changed the CRM setup at the same moment, so nothing was made. "
        "Try again."
    ))


#: The longest plan, as JSON, that the preview takes.
MAX_PLAN_JSON = 64 * 1024


@router.get(
    "/setup/preview", response_model=SetupPreviewOut,
    dependencies=[Depends(require_crm_setup_chat), *ADMIN_ONLY],
)
async def preview_setup(
    request: Request,
    plan: str = Query(..., max_length=MAX_PLAN_JSON, description="The plan, as JSON."),
    user: UserContext = Depends(get_current_user),
) -> SetupPreviewOut:
    """The plan as Apply makes it. It runs the apply and rolls it back, so it
    writes nothing. Each refusal of the apply is its refusal too."""
    try:
        payload = SetupPlanIn.model_validate_json(plan)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=(
            "The plan is a list of pipelines, each with a name, a kind and its stages, "
            f"and a list of at most {MAX_FIELDS} fields. A field has a record type, a "
            "label of 1 to 80 characters, a type, and at most "
            f"{MAX_FIELD_OPTIONS} options."
        )) from exc
    _check_shape(payload)
    via = await change_log.via_of(request)
    try:
        async with _tenant_session() as db:
            await lock_pipeline_creates(db)
            await _check_plans(db, payload)
            with change_log.change_set():
                _made, _new, plans = await _apply(db, user, payload, via=via)
                fields = await _apply_fields(db, user, payload, via=via)
            raise _DryRun(SetupPreviewOut(pipelines=plans, fields=fields))
    except _DryRun as dry:
        return dry.out
    except DBAPIError as exc:
        raise _busy(exc) from exc


@router.post(
    "/setup/apply", response_model=SetupAppliedOut, status_code=201,
    dependencies=[Depends(require_crm_setup_chat), *ADMIN_ONLY],
)
async def apply_setup(
    payload: SetupPlanIn, request: Request,
    user: UserContext = Depends(get_current_user),
) -> SetupAppliedOut:
    """Make the pipelines and the stages of one plan as one change set. See the
    module doc. A failure writes nothing."""
    _check_shape(payload)
    via = await change_log.via_of(request)
    try:
        async with _tenant_session() as db:
            # The create lock of the org first, as each create takes it. The
            # checks and the writes then read one state.
            await lock_pipeline_creates(db)
            # The one write guard: Mirror mode answers 409 before any write.
            await assert_writable(db, current_tenant(), "crm_pipelines", creating=True)
            await _check_plans(db, payload)
            with change_log.change_set() as set_id:
                made, new_stages, _plans = await _apply(db, user, payload, via=via)
                fields = await _apply_fields(db, user, payload, via=via)
            counted = (await db.execute(text(_SET_COUNT_SQL), {"s": set_id})).first()
    except DBAPIError as exc:
        raise _busy(exc) from exc
    first = counted.first if counted is not None and counted.first else datetime.now(UTC)
    if first.tzinfo is None:
        first = first.replace(tzinfo=UTC)
    until = first + timedelta(days=change_log.SET_UNDO_DAYS)
    return SetupAppliedOut(
        change_set_id=set_id,
        pipelines=made,
        fields=fields,
        stages=sum(p.stages for p in made),
        new_stages=new_stages,
        changes=int(counted.n) if counted is not None else 0,
        undo_until=until.astimezone(UTC).isoformat(),
    )


__all__ = [
    "MAX_FIELDS",
    "MAX_PIPELINES",
    "SetupAppliedOut",
    "SetupFieldIn",
    "SetupFieldOut",
    "SetupPipelineIn",
    "SetupPipelineOut",
    "SetupPipelinePlanOut",
    "SetupPlanIn",
    "SetupPreviewOut",
    "SetupStageIn",
    "SetupStageOut",
    "apply_setup",
    "preview_setup",
]
