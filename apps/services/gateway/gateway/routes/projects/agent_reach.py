"""How to reach the live session of a run (FORGE-STEER, task 6526).

    POST /projects/agent-runs/{run_id}/reach   an agent connection reports it

and :func:`decorate`, which adds two keys to the run reads of the run's own
member. Spec: ``project-docs/specs/metorite_forge.md`` §11.9.

This module is the ONE writer of a value into ``pm_agent_runs.reach`` (migration
``805_agent_run_reach.sql``).

The rules:

* :func:`acb_auth.agent_oauth.forge_steer_allowed` is the one reader of
  ``FORGE_STEER_ORGS``. Off, the route answers 404 before any read, and no run
  read carries ``reach`` or ``steers``.
* Only a signed agent connection writes. A person gets 403. The run must be of
  the caller's own member, it must be open, and it must hold no connection or
  the caller's connection. The member, the connection and the organization
  come from the signed context, never from the body (R5).
* The machine name is the server's own record of a box connection, or the host
  that the run already holds. The body never names it.
* The values are display data. No authorization check, claim or merge gate
  reads them. Only the run's own member reads them, because the command names
  a machine.
"""

from __future__ import annotations

import json
from typing import Any

from acb_auth import UserContext, agent_oauth, get_current_user
from acb_auth.agent_oauth import forge_steer_allowed
from fastapi import Depends, HTTPException
from gateway.routes.projects import agent_notices
from gateway.routes.projects.agent_runs import (
    _ENABLED,
    OPEN_STATUSES,
    AgentPlace,
    _agent_connection,
    _box_place,
    _clock,
    _load_visible_run,
    _lock_run,
    _member,
    _parse_uuid,
    _require_write_scope,
    check_fix_run,
    clean_agent_label,
)
from gateway.routes.projects.core import _tenant_session, from_jsonb, router
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

#: The most characters of the session name.
NAME_MAX = 80
#: The id of a background session of Claude Code, as `claude attach` takes it.
SESSION_PATTERN = r"^[0-9a-f]{8}$"
#: A Remote Control link, or the session list of claude.ai. Nothing else: the
#: card offers it as "Open in Claude".
URL_PATTERN = r"^https://claude\.ai/code(/session_[A-Za-z0-9]{8,64})?$"

NOT_AN_AGENT = "Only an agent connection reports how to reach a session."
NOT_YOUR_RUN = "That run is not a run of this connection."
RUN_ENDED = "This run has ended, so it holds no live session."
NOTHING_SENT = "Send at least one of session, url, account and name."


class ReachIn(BaseModel):
    """What a program knows about the session of a run. Each key is optional,
    and a body names no member, connection, machine or organization."""

    model_config = ConfigDict(extra="forbid")

    session: str | None = Field(None, pattern=SESSION_PATTERN)
    url: str | None = Field(None, max_length=200, pattern=URL_PATTERN)
    account: str | None = Field(
        None, max_length=258, pattern=f"^{agent_oauth.BOX_ACCOUNT_MASKED_PATTERN}$")
    name: str | None = Field(None, max_length=NAME_MAX)


_SET_REACH_SQL = (
    "UPDATE pm_agent_runs SET reach = CAST(:reach AS jsonb)"
    " WHERE id = CAST(:rid AS uuid) AND task_id IS NOT NULL"
)


@router.post("/agent-runs/{run_id}/reach", dependencies=_ENABLED)
async def report_session_reach(
    run_id: str, payload: ReachIn,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Set how to reach the live session of one open run.

    200 with ``{"saved": true}``. The newest report of a key wins, and a key
    that the body leaves out keeps its value while the session and the link
    stay the same. Another one replaces the whole value. 404 with the flag off, for a run
    that the caller cannot see and for no such run. 403 for a person, and for
    a run of another member or another connection. 409 for an ended run.
    """
    if not forge_steer_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    if getattr(user, "agent", None) is None:
        raise HTTPException(status_code=403, detail=NOT_AN_AGENT)
    _require_write_scope(user)
    run_id = _parse_uuid(run_id, "Agent run")
    given = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "name" in given:
        given["name"] = clean_agent_label(given["name"])
        if not given["name"]:
            del given["name"]
    if not given:
        raise HTTPException(status_code=422, detail=NOTHING_SENT)
    me = _member(user)
    connection = _agent_connection(user)
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        if str(run.member_email) != me or (
                run.connection_id is not None and str(run.connection_id) != connection):
            raise HTTPException(status_code=403, detail=NOT_YOUR_RUN)
        # FORGE-12 rule B4: a run with an open fix order takes a write from
        # the pinned connection only. No agent write route skips it.
        await check_fix_run(db, run, user)
        if run.status not in OPEN_STATUSES:
            raise HTTPException(status_code=409, detail=RUN_ENDED)
        place = await _box_place(db, user, AgentPlace())
        # `host_shown`: a claim can put a box token in `agent_host`, and no
        # read may show it. The other reads of the column pass it too.
        machine = place.host or agent_oauth.host_shown(run.agent_host)
        stored = from_jsonb(run.reach) or {}
        if any(k in given and stored.get(k) not in (None, given[k]) for k in ("session", "url")):
            # Another session. Its link, account and machine are not this one's.
            stored = {}
        reach = {**stored, **given,
                 "reported_at": (await _clock(db)).isoformat()}
        if machine:
            reach["machine"] = machine
        await db.execute(text(_SET_REACH_SQL), {"rid": run_id, "reach": json.dumps(reach)})
    return {"saved": True}


async def decorate(db: Any, user: UserContext, rows: list[Any],
                   runs: list[dict[str, Any]]) -> None:
    """Add ``reach`` and ``steers`` to the runs of the caller's own member.

    *rows* and *runs* are the rows of ``_RUN_SELECT`` and the wire shape of
    ``_runs_out``, in the same order. A person only: an agent read carries
    neither key. ``reach`` is null when no program reported it, so the key says
    that the feature is on. ``steers`` is the newest steer of the caller on the
    run, with its state, only while ``AGENT_NOTICES_ORGS`` holds the org."""
    org = getattr(user, "organization_id", None)
    if getattr(user, "agent", None) is not None or not forge_steer_allowed(org):
        return
    me = _member(user)
    mine = [(row, out) for row, out in zip(rows, runs, strict=True)
            if str(row.member_email) == me]
    if not mine:
        return
    steers = None
    if agent_notices.agent_notices_allowed(org):
        steers = await agent_notices.newest_steers_of(db, [str(r.id) for r, _ in mine], me)
    for row, out in mine:
        out["reach"] = from_jsonb(row.reach)
        if steers is not None:
            out["steers"] = steers.get(str(row.id), [])
