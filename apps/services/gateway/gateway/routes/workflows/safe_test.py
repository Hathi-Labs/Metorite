"""The safe test and "Run again" (FO-61a, ``workflows_app.md`` §16.5).

``POST /workflows/{id}/safe-test`` runs the stored draft with
``run_mode = 'safe'``: only the data steps run, and nothing goes out. It is a
route of its own. An older gateway ignores an unknown field of ``/run``, and it
would then run each step for real.

"Run again" names a past run in ``from_run_id``. The server reads the stored
input of that run in the member's tenant, and only for this workflow. A request
never sends the input of another run itself.

Task 7410: the answer says ``other_member`` for the new run. An input of a run of another
member keeps that fact on the new run (``core.OTHER_INPUT``), so each later read says it too.

Fence: ``tests/unit/test_workflows_safe_test_r8.py``.
"""

from __future__ import annotations

import uuid
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.routes.workflows.core import (
    AUTHOR_GATE,
    OTHER_INPUT_SQL,
    _tenant_session,
    _uid,
    load_workflow_or_404,
    of_other_member,
    parse_jsonb,
    router,
    run_of_other_member,
)
from gateway.routes.workflows.engine.graph import add_pins
from gateway.routes.workflows.engine.safe import RUN_MODE_SAFE
from gateway.routes.workflows.runs import _reader, compile_draft, input_for
from gateway.routes.workflows.service import RunRejected, start_run
from pydantic import BaseModel, Field
from sqlalchemy import text

_NO_RUN = "Run not found"

#: The run must be a run of THIS workflow. RLS keeps it in the member's org.
_INPUT_SQL = (
    "SELECT id, workflow_id, version, started_by, trigger_kind, run_mode, trigger_payload, "
    f"organization_id, package_id, {OTHER_INPUT_SQL}, (SELECT w.owner_email FROM workflows w "
    "WHERE w.id = workflow_runs.workflow_id) AS workflow_owner FROM workflow_runs "
    "WHERE id = CAST(:run AS uuid) AND workflow_id = CAST(:wid AS uuid)"
)


class SafeTestRequest(BaseModel):
    """Sample input, or the past run whose stored input runs again."""

    payload: dict[str, Any] = Field(default_factory=dict)
    from_run_id: str | None = None


async def _past_run(db: Any, workflow_id: str, run_id: str) -> Any:
    """The past run of this workflow, with its stored input, else 404."""
    try:
        rid = str(uuid.UUID(run_id.strip()))
    except ValueError:
        raise HTTPException(status_code=404, detail=_NO_RUN) from None
    row = (await db.execute(text(_INPUT_SQL), {"run": rid, "wid": workflow_id})).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=_NO_RUN)
    return row


@router.post("/{workflow_id}/safe-test", status_code=202, dependencies=[AUTHOR_GATE])
async def safe_test_workflow(
    workflow_id: str,
    body: SafeTestRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    if body.from_run_id is not None and body.payload:
        raise HTTPException(
            status_code=422, detail="Send sample input or a past run, not both."
        )
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        # FO-61b: only a safe run gets the sample data of the draft.
        serialized = add_pins(
            await compile_draft(db, row, _reader(user)), parse_jsonb(row.graph, {"nodes": [], "edges": []}))
        past = (None if body.from_run_id is None
                else await _past_run(db, str(row.id), body.from_run_id))
        version = int(row.latest_version or 0)
        variables = parse_jsonb(row.variables, {})
        name = row.name
        owner = getattr(row, "owner_email", None)
        # The org of the ROW that the member read, as in `runs.run_workflow`.
        org = str(row.organization_id)
    # SHARE-1e: the member gets the input that the read of the past run shows.
    # Outside the session, because the owner question opens its own.
    payload = body.payload if past is None else await input_for(past, user)
    other_input = past is not None and run_of_other_member(past, _reader(user))
    # None of the refusals of `run_workflow` for a task step, a human step or a
    # long wait applies: a safe test runs none of these steps and never pauses.
    try:
        run_id = await start_run(
            workflow_id=workflow_id,
            workflow_name=name,
            version=version,
            serialized=serialized,
            trigger_kind="manual",
            trigger_payload=payload,
            variables=variables,
            started_by=_uid(user),
            organization_id=org,
            test_run=True,
            run_mode=RUN_MODE_SAFE,
            other_input=other_input,
        )
    except RunRejected as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return {"run_id": run_id, "status": "running", "version": version,
            "run_mode": RUN_MODE_SAFE,
            "other_member": other_input or of_other_member(owner, _reader(user))}
