"""The checks of Metorite Forge that bind on the server (FORGE-3, task 5956).

Spec: ``project-docs/specs/metorite_forge.md`` §5 "The four checks", §5.1
"No third axis" and §14.2 FORGE-3.

FORGE-3 builds two of the four checks. FORGE-4 adds the account check and the
room check here, and FORGE-24 adds the machine mode of a project.

* **The project check** (:func:`check_project`). The member must be able to
  open the task. It is the visibility of the task only
  (``core.load_visible_task``), so a task that the caller cannot see answers
  404, and the answer never shows that the task exists.
* **The person check** (:func:`check_person`). The seat is one row of
  ``agent_box_health``, and its ``member_email`` is the caller. Any other
  seat answers 403 ``not_your_machine``: the seat of another member, a seat
  of another organization (FORCE RLS hides it), and a connection with no
  machine record.

The Forge adds no grant, no subject kind and no visibility rule (§5.1, D12).
The caller and the tenant come from the session, never from the request (R5).

:func:`forge_allowed` is the one reader of ``FORGE_ORGS``. Off, each route of
``agent_run_starts.py`` answers 404 before any read.
"""

from __future__ import annotations

from typing import Any

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.projects.core import load_visible_task
from sqlalchemy import text

#: The code of the 403 of the person check (§5, the table of codes).
NOT_YOUR_MACHINE = "not_your_machine"
NOT_YOUR_MACHINE_TEXT = "You have no login on this machine."

#: The person check: the seat is a machine record of the caller. The tenant
#: arm is FORCE RLS on ``agent_box_health``. The member arm is this query.
_SEAT_SQL = (
    "SELECT h.connection_id FROM agent_box_health h"
    " WHERE h.connection_id = CAST(:seat AS uuid)"
    "   AND lower(h.member_email) = :me"
)


def forge_allowed(organization_id: str | None) -> bool:
    """True when ``FORGE_ORGS`` holds the org, or holds ``*``. Default OFF.

    The one reader of the flag. The org comes from the session, never from
    request input (R5). It reads ``get_settings()`` on each call, so a flag
    reload applies a change with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "forge_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


async def check_project(db: Any, vis: Any, task_id: str) -> Any:
    """The project check: the task, or 404 when the caller cannot open it."""
    return await load_visible_task(db, vis, task_id)


async def check_person(db: Any, me: str, seat: str) -> None:
    """The person check: 403 ``not_your_machine`` unless *seat* is a machine
    record of the member *me*. *me* is the lower-case address of the session."""
    row = (await db.execute(text(_SEAT_SQL), {"seat": seat, "me": me})).fetchone()
    if row is None:
        raise HTTPException(
            status_code=403,
            detail={"error": NOT_YOUR_MACHINE, "message": NOT_YOUR_MACHINE_TEXT},
        )
