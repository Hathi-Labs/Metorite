"""The stand-in record: an admin whom a member lets answer for them (SW-121a).

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.8, "The stand-in
record" and the routes of "The two surfaces". Owner answers Q24a to Q24h
(answer ``8e5baab5``). D249 of ``work_plan.md`` §3.

    GET    /projects/answer-stand-ins             mine and for_others
    GET    /projects/answer-stand-ins/candidates  the members who may stand in
    POST   /projects/answer-stand-ins             give one record, for self
    DELETE /projects/answer-stand-ins/{id}        the giver or the stand-in ends it

This module is the ONE writer of ``pm_answer_stand_ins`` (migration
``645_answer_stand_ins.sql``, FORCE RLS). ``agent_runs.answer_right`` is the
one reader that grants a right from a row.

The rules:

* Each route takes its session from ``_tenant_session()``, so the tenant is
  the one of the session, never of the request (R5).
* With :func:`filters.answer_stand_ins_on` false for the org of the session,
  each route answers 404.
* A signed agent connection gets 403 on each route. A person decides who may
  answer for them (Q24f).
* ``giver`` comes from the session. The body never names it, and a body key
  of that name changes nothing (building_blocks §6.4).
* A stand-in is an active member of the bound org with a role of
  ``agent_runs.STAND_IN_ROLES`` (Q24a), read by ``agent_runs.RANKED_SQL``.
  One 422 text covers self, no role and a person outside the org, so the
  text cannot show the roles of a person.
* A giver holds at most :data:`STAND_IN_CAP` active records (Q24c), under a
  lock of the giver, so two creates cannot both pass the cap.

Not built here: the in-app notification of a create and of a revoke. The bell
store (``pm_notifications``) needs a task, and a record has none. The spec
notes of SW-121a hold the open decision.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Response
from gateway.routes.projects.agent_runs import (
    RANKED_SQL,
    STAND_IN_ROLES,
    _agent_via,
    _member,
    _refusal,
)
from gateway.routes.projects.core import _tenant_session, router
from gateway.routes.projects.filters import BOUND_ORG_SQL, answer_stand_ins_on
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

#: Q24c. The most active records of one giver.
STAND_IN_CAP = 5

#: The 422 of a stand-in that a test refuses, and its one text.
STAND_IN_REFUSED = "stand_in_refused"
STAND_IN_REFUSAL = (
    "A stand-in must be another active member of your organization who holds"
    " the role owner or admin."
)
#: The 409 of a sixth active record.
STAND_IN_CAP_CODE = "stand_in_cap"
STAND_IN_CAP_TEXT = f"You can have at most {STAND_IN_CAP}. Remove one first."

_ACTIVE = "s.revoked_at IS NULL AND (s.expires_at IS NULL OR s.expires_at > now())"

#: One record with the display name of the other person of the pair.
_ROW_COLS = (
    "s.id, s.giver, s.stand_in, s.created_at, s.created_via, s.expires_at,"
    " s.revoked_at, s.revoked_by"
)

_MINE_SQL = (
    f"SELECT {_ROW_COLS}, u.display_name FROM pm_answer_stand_ins s"
    " LEFT JOIN app_user u ON lower(u.email) = s.stand_in"
    "  AND u.organization_id = s.organization_id"
    f" WHERE s.giver = :me AND {_ACTIVE} ORDER BY s.created_at"
)
_FOR_OTHERS_SQL = (
    f"SELECT {_ROW_COLS}, u.display_name FROM pm_answer_stand_ins s"
    " LEFT JOIN app_user u ON lower(u.email) = s.giver"
    "  AND u.organization_id = s.organization_id"
    f" WHERE s.stand_in = :me AND {_ACTIVE} ORDER BY s.created_at"
)

_CANDIDATES_SQL = (
    "SELECT DISTINCT lower(u.email) AS email, u.display_name"
    " FROM app_user u"
    " JOIN user_role ur ON ur.user_id = u.id"
    " JOIN org_role r ON r.id = ur.role_id"
    f" WHERE u.status = 'active' AND u.organization_id = {BOUND_ORG_SQL}"
    "   AND r.organization_id = u.organization_id AND r.slug = ANY(:ranks)"
    "   AND lower(u.email) <> :me"
    " ORDER BY u.display_name, email"
)

#: The lock of one giver in the bound org, so two creates cannot both pass
#: the cap. The key names the org, so two orgs never wait on each other.
_GIVER_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended('pm_answer_stand_ins:'"
    " || coalesce(current_setting('app.tenant_id', true), '') || ':' || :me, 0))"
)
_PAIR_SQL = (
    f"SELECT {_ROW_COLS},"
    f" ({_ACTIVE}) AS active FROM pm_answer_stand_ins s"
    " WHERE s.giver = :me AND s.stand_in = :who AND s.revoked_at IS NULL"
)
_COUNT_SQL = f"SELECT count(*) FROM pm_answer_stand_ins s WHERE s.giver = :me AND {_ACTIVE}"
_INSERT_SQL = (
    "INSERT INTO pm_answer_stand_ins (giver, stand_in, created_via, expires_at)"
    " VALUES (:me, :who, :via, :until)"
    " RETURNING id, giver, stand_in, created_at, created_via, expires_at,"
    " revoked_at, revoked_by"
)
_REVOKE_SQL = (
    "UPDATE pm_answer_stand_ins SET revoked_at = now(), revoked_by = :me"
    " WHERE id = CAST(:id AS uuid) AND revoked_at IS NULL"
)
_ONE_SQL = (
    f"SELECT {_ROW_COLS} FROM pm_answer_stand_ins s"
    " WHERE s.id = CAST(:id AS uuid) AND (s.giver = :me OR s.stand_in = :me)"
)


class StandInIn(BaseModel):
    """``POST /projects/answer-stand-ins``. ``extra="ignore"``: a body key
    such as ``giver`` changes nothing, because the session names the giver."""

    model_config = ConfigDict(extra="ignore")

    stand_in: str = Field(min_length=3, max_length=320)
    expires_at: datetime | None = None
    via: Literal["settings", "card", "chat"] = "settings"


def _enabled(user: UserContext) -> None:
    """404 while the flag does not hold the org of the session, then 403
    for a signed agent connection."""
    if not answer_stand_ins_on(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    if _agent_via(user) is not None:
        raise HTTPException(status_code=403, detail="Only a person names who answers for them.")


async def require_stand_ins(user: UserContext = Depends(get_current_user)) -> None:
    _enabled(user)


_ENABLED = [Depends(require_stand_ins)]


def _iso(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def _row_out(row: Any, *, other: str | None = None,
             holds_role: bool | None = None) -> dict[str, Any]:
    """One record. *other* is the address of the other person of the pair,
    whose display name the list shows."""
    out: dict[str, Any] = {
        "id": str(row.id),
        "giver": row.giver,
        "stand_in": row.stand_in,
        "created_at": _iso(row.created_at),
        "created_via": row.created_via,
        "expires_at": _iso(row.expires_at),
        "revoked_at": _iso(row.revoked_at),
    }
    if other is not None:
        out["display_name"] = getattr(row, "display_name", None) or other
    if holds_role is not None:
        out["holds_role"] = holds_role
    return out


async def _ranked(db: Any, who: str) -> bool:
    """The first half of the role test: *who* is an active member of the
    bound org with a role of ``STAND_IN_ROLES``."""
    return bool((await db.execute(text(f"SELECT {RANKED_SQL}"), {
        "me": who, "ranks": sorted(STAND_IN_ROLES)})).scalar())


@router.get("/answer-stand-ins", dependencies=_ENABLED)
async def list_answer_stand_ins(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """``mine``: the active records that the caller gave, each with
    ``holds_role`` of the stand-in today. ``for_others``: the active records
    that name the caller."""
    me = _member(user)
    async with _tenant_session() as db:
        mine = (await db.execute(text(_MINE_SQL), {"me": me})).fetchall()
        theirs = (await db.execute(text(_FOR_OTHERS_SQL), {"me": me})).fetchall()
        rows = [_row_out(r, other=r.stand_in, holds_role=await _ranked(db, r.stand_in))
                for r in mine]
        others = [_row_out(r, other=r.giver) for r in theirs]
    return {"mine": rows, "for_others": others}


@router.get("/answer-stand-ins/candidates", dependencies=_ENABLED)
async def answer_stand_in_candidates(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The active members of the org with a stand-in role, without the
    caller. The picker of SW-121b reads it."""
    async with _tenant_session() as db:
        rows = (await db.execute(text(_CANDIDATES_SQL), {
            "me": _member(user), "ranks": sorted(STAND_IN_ROLES)})).fetchall()
    return {"rows": [{"email": r.email, "display_name": r.display_name or r.email}
                     for r in rows]}


@router.post("/answer-stand-ins", status_code=201, dependencies=_ENABLED)
async def create_answer_stand_in(
    payload: StandInIn, response: Response, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Give one record, for self. 201 with the row. An active row for the
    pair gives 200 and writes nothing. 422 ``stand_in_refused`` for self, a
    person with no stand-in role or a person outside the org. 409
    ``stand_in_cap`` for a sixth active record."""
    me = _member(user)
    who = payload.stand_in.strip().lower()
    async with _tenant_session() as db:
        if who == me or not await _ranked(db, who):
            raise _refusal(422, STAND_IN_REFUSED, STAND_IN_REFUSAL)
        await db.execute(text(_GIVER_LOCK_SQL), {"me": me})
        now = (await db.execute(text("SELECT now()"))).scalar()
        if payload.expires_at is not None and (
                payload.expires_at.tzinfo is None or payload.expires_at <= now):
            raise HTTPException(status_code=422,
                                detail="expires_at must be a future time with a zone.")
        found = (await db.execute(text(_PAIR_SQL), {"me": me, "who": who})).fetchone()
        if found is not None and found.active:
            response.status_code = 200
            return _row_out(found)
        if found is not None:
            # The end date passed, and the row still holds the unique place of
            # the pair. The new create ends it, with the giver as the actor.
            await db.execute(text(_REVOKE_SQL), {"id": str(found.id), "me": me})
        if int((await db.execute(text(_COUNT_SQL), {"me": me})).scalar() or 0) >= STAND_IN_CAP:
            raise _refusal(409, STAND_IN_CAP_CODE, STAND_IN_CAP_TEXT)
        made = (await db.execute(text(_INSERT_SQL), {
            "me": me, "who": who, "via": payload.via, "until": payload.expires_at,
        })).fetchone()
    return _row_out(made)


@router.delete("/answer-stand-ins/{record_id}", dependencies=_ENABLED)
async def end_answer_stand_in(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The giver or the stand-in ends one record: ``revoked_at`` and
    ``revoked_by``, once. A second call gives 200 and writes nothing. Each
    other caller, and an id of another org, gets 404."""
    try:
        rid = str(uuid.UUID(record_id))
    except ValueError:
        raise HTTPException(status_code=404, detail="Not Found") from None
    me = _member(user)
    async with _tenant_session() as db:
        row = (await db.execute(text(_ONE_SQL), {"id": rid, "me": me})).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Not Found")
        if row.revoked_at is None:
            await db.execute(text(_REVOKE_SQL), {"id": rid, "me": me})
            row = (await db.execute(text(_ONE_SQL), {"id": rid, "me": me})).fetchone()
    return _row_out(row)
