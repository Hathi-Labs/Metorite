"""The flag of App Home (navigation_shell.md §4.6, D253, AH-1 task 5128).

``APP_HOME_ORGS`` lists the organization ids whose sidebar opens an app with
a Home on that Home. ``*`` opens every org. Empty opens none, and that is the
default. It opens no data and no route: each read of a Home keeps its own
gate. ``GET /auth/me/shell`` serves the answer as ``app_home``.

A value other than empty on a box is an ``enforcement-flip``, and the owner
makes it.
"""

from __future__ import annotations

from acb_common import get_settings


def app_home_allowed(organization_id: str | None) -> bool:
    """True when ``APP_HOME_ORGS`` holds the org, or holds ``*``. Default OFF.

    The one reader of the setting. It reads the settings on each call, so a
    reload (SIGHUP) applies a change with no restart. A fault reads as off.
    The org comes from the session, never from request input (R5).
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        raw = str(getattr(get_settings(), "app_home_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed
