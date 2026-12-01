"""The flag of the new integrations catalog (WS-54, task 4701).

``INTEGRATIONS_CATALOG_ORGS`` lists the organization ids whose console draws
the new integrations catalog. ``*`` opens every org. Empty opens none, and
that is the default. It opens no data and no route: each integrations route
keeps its own gate. ``GET /auth/me/shell`` serves the answer as
``integrations_catalog``.

A value other than empty on a box is an ``enforcement-flip``.
"""

from __future__ import annotations

from acb_common import get_settings


def integrations_catalog_allowed(organization_id: str | None) -> bool:
    """True when ``INTEGRATIONS_CATALOG_ORGS`` holds the org, or holds ``*``.
    Default OFF.

    The one reader of the setting. It reads the settings on each call, so a
    reload (SIGHUP) applies a change with no restart. A fault reads as off.
    The org comes from the session, never from request input (R5).
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        raw = str(getattr(get_settings(), "integrations_catalog_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed
