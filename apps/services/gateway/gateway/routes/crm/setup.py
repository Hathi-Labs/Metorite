"""CRM · setup — apply a whole CRM setup as one change set (CRM-SET SET-1a).

Spec: ``project-docs/specs/crm_conversational.md`` §15.4, task 6263.

    POST /crm/setup/apply    make the pipelines and the stages of one plan

**What it does.** The chat tool ``crm_apply_setup`` (``apps/agents/agent-crm``)
shows the member ONE card with each pipeline and stage of a plan. After
Approve, it sends the plan here. The route checks the whole plan first, and
reads only while it checks. Then it makes each pipeline through
``pipelines.create_pipeline_in`` (which makes each new stage through
``admin.create_status_in``), and sets each win chance through
``pipelines.set_stage_values_in``. All of it runs on ONE session, so a failure
writes nothing: no pipeline, no stage and no Change history row.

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

**v1 scope.** Pipelines and stages only. Fields are slice SET-1c. A lead
status has no win chance in a pipeline, so a plan that gives one is a 422.

The organization comes from the bound tenant (R5), never from the request,
and so do the actor and ``via`` (R11, ``change_log.via_of``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Request
from gateway.routes.crm import change_log
from gateway.routes.crm.core import (
    CLAMPED_PROBABILITY,
    STATUS_TYPES,
    _tenant_session,
    lock_pipeline_creates,
    router,
)
from gateway.routes.crm.flags import require_crm_setup_chat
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
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

#: The most pipelines that one plan may make.
MAX_PIPELINES = 10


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


class SetupPlanIn(BaseModel):
    """``POST /crm/setup/apply``. No other key: the actor, the tenant and
    ``via`` never come from the body (R11)."""

    model_config = ConfigDict(extra="forbid")

    pipelines: list[SetupPipelineIn] = Field(default_factory=list, max_length=MAX_PIPELINES)


class SetupPipelineOut(BaseModel):
    id: str
    name: str
    kind: str
    #: The stages that the pipeline holds now, the won and lost stages that the
    #: create added too.
    stages: int


class SetupAppliedOut(BaseModel):
    #: The change set. ``POST /crm/change-history/sets/{id}/undo`` reverses it.
    change_set_id: str
    pipelines: list[SetupPipelineOut]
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


def _check_shape(plan: SetupPlanIn) -> None:
    """The checks that need no read. Each refusal names what to change."""
    if not plan.pipelines:
        raise HTTPException(status_code=422, detail=(
            "A setup needs at least one pipeline. Add a pipeline with its stages."
        ))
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


async def _apply(
    db: Any, user: Any, plan: SetupPlanIn, *, via: str,
) -> tuple[list[SetupPipelineOut], int]:
    """Make each pipeline and set each win chance, in the caller's transaction.
    Returns the pipelines and the count of the stages that it made."""
    made: list[SetupPipelineOut] = []
    new_stages = 0
    for pipeline in plan.pipelines:
        kind = _kind_of(pipeline.kind)
        body = _create_body(pipeline)
        planned = await plan_pipeline(db, body, lock=True)
        new_stages += sum(1 for p in planned.stages if p.source == "new")
        pipeline_id = await create_pipeline_in(db, user, body, via=via)
        rows = (await db.execute(
            text(_pipeline_stages_sql(kind)), {"p": pipeline_id},
        )).fetchall()
        ids = {_fold(str(r.name)): str(r.id) for r in rows}
        for stage in pipeline.stages:
            if stage.probability is None:
                continue
            await set_stage_values_in(
                db, user, pipeline_id, ids[_fold(stage.name)],
                {"probability": stage.probability}, via=via,
            )
        made.append(SetupPipelineOut(
            id=pipeline_id, name=str(planned.name), kind=kind.status_kind,
            stages=len(rows),
        ))
    return made, new_stages


#: The count and the first time of the rows of one set.
_SET_COUNT_SQL = (
    "SELECT count(*) AS n, min(at) AS first FROM crm_change_log "
    "WHERE change_set_id = CAST(:s AS uuid)"
)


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
            await _check_plans(db, payload)
            with change_log.change_set() as set_id:
                made, new_stages = await _apply(db, user, payload, via=via)
            counted = (await db.execute(text(_SET_COUNT_SQL), {"s": set_id})).first()
    except DBAPIError as exc:
        if not is_transient(exc):
            raise
        raise _refuse(409, "try_again", (
            "Someone changed the CRM setup at the same moment, so nothing was made. "
            "Try again."
        )) from exc
    first = counted.first if counted is not None and counted.first else datetime.now(UTC)
    if first.tzinfo is None:
        first = first.replace(tzinfo=UTC)
    until = first + timedelta(days=change_log.SET_UNDO_DAYS)
    return SetupAppliedOut(
        change_set_id=set_id,
        pipelines=made,
        stages=sum(p.stages for p in made),
        new_stages=new_stages,
        changes=int(counted.n) if counted is not None else 0,
        undo_until=until.astimezone(UTC).isoformat(),
    )


__all__ = [
    "MAX_PIPELINES",
    "SetupAppliedOut",
    "SetupPipelineIn",
    "SetupPipelineOut",
    "SetupPlanIn",
    "SetupStageIn",
    "apply_setup",
]
