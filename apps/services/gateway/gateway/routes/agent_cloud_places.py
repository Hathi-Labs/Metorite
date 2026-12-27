"""``/agent-access/cloud-places`` — the cloud places of a member (CLD-3a, task 6562).

Spec: ``project-docs/specs/metorite_forge.md`` §19.1, §19.4 and §19.5.

A Claude cloud place is a hand-off to claude.ai. It has no connection and no
token, so this record is the only thing that Metorite stores about it. This
module is the ONE writer of ``agent_cloud_places``.

* ``POST /agent-access/cloud-places`` with ``{"kind": "claude_cloud"}`` adds
  the place. 201 for a new row, and 200 with the same row on a repeat.
* ``DELETE /agent-access/cloud-places/{place_id}`` removes it. 204. No run
  changes.
* :func:`list_cloud_places` gives the rows to ``GET /agent-access/connections``
  (``routes/agent_access.py``). There is no other read.

## The rules that are easy to get wrong

1. ⚠️ **RLS binds the tenant and not the member.** So each statement names
   ``member_email = lower(:me)`` too. Without it, a colleague reads or deletes
   the row. The member is the one of the session, and the organization is the
   bound tenant, never input (R5). A body that names one is a 422.
2. **The owner of the record only.** An admin gets no read. An id of a
   colleague, of another organization, or an unknown one is 404, and nothing
   changes.
3. **A person only.** A signed agent gets 403. Both pairs stay OFF
   ``agent_oauth.MCP_ROUTES``, so branch 0 refuses it before this module does.
4. **The flag.** ``FORGE_PLACES_ORGS``, through its one reader
   ``forge_checks.places_allowed``. Off, both routes answer 404 before any
   read. It is a dependency, and the handler reads the body itself, so a
   malformed id or body gets the 404 too.
5. **The record starts nothing.** It opens no run and no order. The session on
   claude.ai claims its task by itself (§19.1).

Fence: ``tests/unit/test_cloud_places_r8.py`` (R8).
"""
from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from acb_auth import UserContext, get_current_user
from acb_common.db import tenant_session
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from gateway import agent_places
from gateway.db import current_tenant
from gateway.routes.agent_access import (
    _NO_STORE,
    _capped_body,
    _member,
    _require_enabled,
    _validated,
)
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

#: The longest body of an add. It holds one short key.
_MAX_BODY = 1024

#: One statement, so two adds at once give one row, and each gets an answer.
#: The update changes nothing. It is there so that a repeat returns the row.
#: ``xmax = 0`` is true only for a row that this statement inserted.
_ADD_SQL = """
INSERT INTO agent_cloud_places (member_email, kind)
VALUES (lower(:me), :kind)
ON CONFLICT (organization_id, member_email) WHERE kind = 'claude_cloud'
DO UPDATE SET kind = EXCLUDED.kind
        WHERE agent_cloud_places.member_email = lower(:me)
RETURNING id, kind, (xmax = 0) AS inserted
"""

_LIST_SQL = """
SELECT id, kind FROM agent_cloud_places
 WHERE member_email = lower(:me)
 ORDER BY created_at, id
"""

_DELETE_SQL = """
DELETE FROM agent_cloud_places
 WHERE id = CAST(:id AS uuid) AND member_email = lower(:me)
RETURNING id
"""


async def _require_places(user: UserContext = Depends(get_current_user)) -> None:
    """404 while ``FORGE_PLACES_ORGS`` does not hold the organization of the
    session (rule 4). A dependency, so it runs before the id and the body."""
    # Not at the top: the projects package is heavy, as in `agent_access`.
    from gateway.routes.projects import forge_checks

    del user  # only so that the tenant is bound first
    if not forge_checks.places_allowed(current_tenant()):
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(
    prefix="/agent-access/cloud-places",
    tags=["agent-access"],
    dependencies=[Depends(_require_enabled), Depends(_require_places)],
)


class CloudPlaceIn(BaseModel):
    """What an add accepts. ⚠️ ``extra="forbid"`` refuses a member or an
    organization in the body (rule 1)."""

    model_config = ConfigDict(extra="forbid")

    #: ``codespace`` is a kind of the table, and no route takes it yet (CLD-6).
    kind: Literal["claude_cloud"]


def _owner(user: UserContext) -> str:
    """The member of the session, for a person only (rule 3)."""
    email = _member(user)
    if user.agent is not None:
        raise HTTPException(status_code=403, detail="Only the member changes their cloud places.")
    return email


async def list_cloud_places(member: str) -> list[dict[str, Any]]:
    """The cloud places of *member*, the member of the session, as rows of the
    "Where to run" list. The caller asks the flag first."""
    async with tenant_session() as db:
        rows = (await db.execute(text(_LIST_SQL), {"me": member})).fetchall()
    places = (agent_places.make_cloud_place(str(r.id), r.kind) for r in rows)
    return [place for place in places if place is not None]


@router.post("", status_code=201)
async def add_cloud_place(
    request: Request, user: UserContext = Depends(get_current_user),
) -> JSONResponse:
    """Add the Claude cloud place of the member. 201, or 200 with the same row."""
    me = _owner(user)
    payload: CloudPlaceIn = _validated(CloudPlaceIn, await _capped_body(request, _MAX_BODY))
    async with tenant_session() as db:
        row = (await db.execute(text(_ADD_SQL), {"me": me, "kind": payload.kind})).one()
    return JSONResponse(
        agent_places.make_cloud_place(str(row.id), row.kind),
        status_code=201 if row.inserted else 200, headers=_NO_STORE,
    )


@router.delete("/{place_id}", status_code=204)
async def remove_cloud_place(
    place_id: UUID, user: UserContext = Depends(get_current_user),
) -> None:
    """Remove one cloud place of the member. It changes no run."""
    me = _owner(user)
    async with tenant_session() as db:
        gone = (await db.execute(
            text(_DELETE_SQL), {"id": str(place_id), "me": me})).fetchone()
    if gone is None:
        raise HTTPException(status_code=404, detail="No such cloud place.")
