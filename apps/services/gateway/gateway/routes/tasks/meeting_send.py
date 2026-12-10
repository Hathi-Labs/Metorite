"""Calendar · what an account can send (MEET-1, task 5915).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.5 rule 11.

    GET /tasks/calendar/connections/{id}/send-options

The New event window (MEET-2) asks it before it offers a call. The answer:

* ``calls``: ``["meet"]`` for a Google account, ``["teams"]`` for an Outlook
  account that may make a Teams call, else ``[]``.
* ``needs_permission``: a Google grant without ``calendar.events.owned``. The
  window offers one press to connect again. No request goes for it.
* ``no_teams``: an Outlook account whose default calendar allows no Teams
  call. This is the one provider read of the route, made with no session open.

⚠️ **Dark.** 404 unless ``CALENDAR_SEND_INVITES_ORGS`` names the org (and the
read sync runs for the member). An account of another member, or of another
org, is the same 404.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.calendar_sync import connections, flags
from gateway.calendar_sync import google as google_provider
from gateway.calendar_sync import meetings
from gateway.calendar_sync.outlook import TEAMS
from gateway.routes.tasks.core import _tenant_session, router


def _scope(user: UserContext) -> tuple[str, str]:
    org = str(user.organization_id or "")
    me = (user.email or "").strip().lower()
    if not org or "@" not in me or not flags.send_invites_allowed(org, me):
        raise HTTPException(status_code=404, detail="Not Found")
    return org, me


@router.get("/calendar/connections/{connection_id}/send-options")
async def send_options(
    connection_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    org, me = _scope(user)
    try:
        import uuid

        cid = str(uuid.UUID(connection_id))
    except ValueError:
        raise HTTPException(status_code=404, detail="Connection not found.") from None
    async with _tenant_session() as db:
        conn = await connections.get_connection(db, org, cid)
    if conn is None or (conn.member_email or "").strip().lower() != me:
        raise HTTPException(status_code=404, detail="Connection not found.")
    word = meetings.PUSH_WORD.get(conn.provider)
    out: dict[str, Any] = {"provider": word, "status": conn.status, "calls": [],
                           "needs_permission": False, "no_teams": False}
    if conn.status != "connected":
        return out
    if word == "google":
        if google_provider.can_send(conn.scopes):
            out["calls"] = ["meet"]
        else:
            out["needs_permission"] = True
        return out
    # Outlook: read what the default calendar allows. No session is open.
    provider = meetings._default_provider(conn.provider)
    if provider is None:
        return out
    try:
        cred = await meetings._credential_of(org, conn, provider)
        allowed = await provider.online_meeting_providers(cred) if cred is not None else ()
    except Exception:  # noqa: BLE001 - an unknown answer offers no Teams
        allowed = ()
    if TEAMS in allowed:
        out["calls"] = ["teams"]
    else:
        out["no_teams"] = True
    return out
