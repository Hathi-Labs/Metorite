"""The checks of Metorite Forge that bind on the server (FORGE-3, task 5956).

Spec: ``project-docs/specs/metorite_forge.md`` §5 "The four checks", §5.1
"No third axis" and §14.2 FORGE-3.

FORGE-3 builds two of the four checks. The account check and the room check
are advisory on the server, and FORGE-24 adds the machine mode of a project.

* **The project check** (:func:`check_project`). The member must be able to
  open the task. It is the visibility of the task only
  (``core.load_visible_task``), so a task that the caller cannot see answers
  404, and the answer never shows that the task exists.
* **The person check** (:func:`check_person`). The seat is one machine
  record (``box_health.member_has_seat``), and its member is the caller. Any other
  seat answers 403 ``not_your_machine``: the seat of another member, a seat
  of another organization (FORCE RLS hides it), and a connection with no
  machine record.

The Forge adds no grant, no subject kind and no visibility rule (§5.1, D12).
The caller and the tenant come from the session, never from the request (R5).

:func:`forge_allowed` is the one reader of ``FORGE_ORGS``. Off, each route of
``agent_run_starts.py`` answers 404 before any read, and the member start of
``agent_runs.py`` writes no order (FORGE-3b).

:func:`forge_fix_allowed` is the one reader of ``FORGE_FIX_ORGS`` (FORGE-12).
On, :func:`fix_connection_ok` is rule B4 of §9: the claim of a fix needs a
box connection that reaches the one project of the task only.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from acb_auth import agent_oauth
from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.projects.core import assert_task_project_open, load_visible_task

#: The key of a CLI: ``claude``, ``codex``, ``custom:<name>``. The same shape
#: as the CHECK of migration 705. ``agent_runs.StartIn.agent`` reads it here,
#: because ``agent_run_starts`` imports ``agent_runs`` (FORGE-3b).
CLI_KEY_PATTERN = r"^[a-z0-9][a-z0-9:_.-]{0,63}$"

#: CLI-4a (``metorite_forge.md`` §20.8). The version that a coding CLI needs
#: after it refused to start: ``N.N.N``, or ``unknown`` when it named none. At
#: most 20 characters. In Python, use ``fullmatch``: ``$`` lets one newline by.
CLI_NEEDS_UPDATE_PATTERN = r"^(?:unknown|[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})$"

#: The code of the 403 of the person check (§5, the table of codes).
#: ``agent_place_ready`` holds the same word and the same text.
NOT_YOUR_MACHINE = "not_your_machine"
NOT_YOUR_MACHINE_TEXT = "You have no login on this machine."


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


def places_allowed(organization_id: str | None) -> bool:
    """True when ``FORGE_PLACES_ORGS`` holds the org, or holds ``*``. Default OFF.

    CLD-1 (``metorite_forge.md`` §19). The one reader of the flag. The org
    comes from the session, never from request input (R5). It reads
    ``get_settings()`` on each call, so a flag reload applies a change.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "forge_places_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def forge_ready_allowed(organization_id: str | None) -> bool:
    """True when ``FORGE_READY_ORGS`` holds the org, or holds ``*``, and
    :func:`forge_allowed` is true too. Default OFF.

    FORGE-READY (``metorite_forge.md`` §21.9). The one reader of the flag. The
    org comes from the session, never from request input (R5). It reads
    ``get_settings()`` on each call, so a flag reload applies a change.
    """
    org = str(organization_id or "").strip().lower()
    if not org or not forge_allowed(org):
        return False
    raw = str(getattr(get_settings(), "forge_ready_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def forge_cli_allowed(organization_id: str | None) -> bool:
    """True when ``FORGE_CLI_ORGS`` holds the org, or holds ``*``. Default OFF.

    CLI-3a (``metorite_forge.md`` §20.5). The one reader of the flag, in the
    shape of :func:`forge_allowed`. The org comes from the session, never from
    request input (R5). It reads ``get_settings()`` on each call, so a flag
    reload applies a change.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "forge_cli_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def forge_cli_update_allowed(organization_id: str | None) -> bool:
    """True when ``FORGE_CLI_UPDATE_ORGS`` holds the org, or holds ``*``.
    Default OFF.

    CLI-3b (``metorite_forge.md`` §20.6). The one reader of the flag, in the
    shape of :func:`forge_allowed`. The org comes from the session, never from
    request input (R5). It reads ``get_settings()`` on each call, so a flag
    reload applies a change. The act needs more than this flag: ask
    :func:`cli_updates_open`.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "forge_cli_update_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def cli_updates_open(organization_id: str | None) -> bool:
    """CLI-3b. True when "Update now" is open for the org. It needs
    ``FORGE_CLI_UPDATE_ORGS`` and also ``FORGE_CLI_ORGS``, which shows the
    versions. ``AGENT_BOX_HEALTH_ORGS`` gates the routes themselves."""
    return forge_cli_allowed(organization_id) and forge_cli_update_allowed(organization_id)


def forge_fix_allowed(organization_id: str | None) -> bool:
    """True when ``FORGE_FIX_ORGS`` holds the org, or holds ``*``. Default OFF.

    FORGE-12 (§9 rule B4, §14.3). The one reader of the flag, in the shape of
    :func:`forge_allowed`. The org comes from the session, never from request
    input (R5). It reads ``get_settings()`` on each call, so a flag reload
    applies a change with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "forge_fix_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


#: FORGE-12 (§9 rule B4). The code of the 403 of a fix claim from a
#: connection that can reach more than the one project of the task.
FIX_NEEDS_PINNED_CONNECTION = "fix_needs_pinned_connection"
FIX_NEEDS_PINNED_CONNECTION_TEXT = (
    "A fix needs a machine connection that reaches only the project of this task."
)

#: FORGE-12 (§9 rule B4). The scopes that a fix connection holds, and no other.
FIX_SCOPES: frozenset[str] = frozenset({agent_oauth.PROJECTS_READ, agent_oauth.PROJECTS_WRITE})


def fix_connection_ok(connection: Any, project_id: str, children: Sequence[str] = ()) -> bool:
    """FORGE-12 (§9 rule B4). True when *connection*, a row of
    ``agent_connection``, may claim a fix in the project *project_id*.
    *children* are the ids of the child projects of *project_id*.

    * Its credential is ``box`` (``agent_oauth.BOX_CREDENTIAL``).
    * Its scopes are :data:`FIX_SCOPES` exactly. A mail, a CRM or a box
      scope beside them refuses, and so does one scope alone.
    * Its pins are the one project *project_id*. A pin of a parent project
      refuses, because the pin must equal the project of the task.
    * A pin reaches each child project too (``core._AGENT_REACH_SQL``). So
      each child must be in ``left_out_projects``, else the rule refuses.
      This fails closed. The owner may relax it later.
    * ``include_personal`` is false.

    The values come from the connection row, never from the request (R5).
    """
    if connection is None:
        return False
    if connection.credential != agent_oauth.BOX_CREDENTIAL:
        return False
    if frozenset(connection.scopes or ()) != FIX_SCOPES:
        return False
    pins = [str(p) for p in (connection.pinned_projects or ())]
    if pins != [str(project_id)] or connection.include_personal is not False:
        return False
    left_out = {str(p) for p in (getattr(connection, "left_out_projects", None) or ())}
    return {str(c) for c in children} <= left_out


async def check_project(db: Any, vis: Any, task_id: str) -> Any:
    """The project check: the task, or 404 when the caller cannot open it."""
    return await load_visible_task(db, vis, task_id)


async def member_sees_project(db: Any, vis: Any, task_id: str) -> str | None:
    """FORGE-4a. The project id of the task when the take of an order may
    start there: :func:`check_project` passes, and the project is not
    archived. ``None`` otherwise, so one order never stops a sync."""
    try:
        task = await check_project(db, vis, task_id)
        await assert_task_project_open(db, task)
    except HTTPException:
        return None
    return str(task.project_id)


async def check_person(db: Any, me: str, seat: str) -> None:
    """The person check: 403 ``not_your_machine`` unless *seat* is a machine
    record of the member *me*. *me* is the lower-case address of the session."""
    # The one channel of the machine record (SW-77a) holds the read. Imported
    # here, because box_health imports this package.
    from gateway.routes.box_health import member_has_seat

    if not await member_has_seat(db, me, seat):
        raise HTTPException(
            status_code=403,
            detail={"error": NOT_YOUR_MACHINE, "message": NOT_YOUR_MACHINE_TEXT},
        )


async def is_seat(db: Any, seat: str) -> bool:
    """True when the machine of *seat* reported a Foreman, in the org of the
    session, of any member (FORGE-3b, FORGE-4a). Any other connection is an
    editor sign-in or a machine that only reports its health. The member
    start keeps the path of before for it (§11.4 ``when_open``)."""
    from gateway.routes.box_health import is_seat as has_record

    return await has_record(db, seat)
