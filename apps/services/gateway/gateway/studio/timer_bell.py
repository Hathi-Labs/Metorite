"""The bell of a Studio timer near its end (STU-E9c-1, ``ai_studio_rows/E9c.md``).

The needs source ``studio_timers`` of ``routes/shell/needs.py`` calls
:func:`bell_rows`. The shell bell then names each record whose timer ends
soon to the member in the person field of the timer (D89, R9: the app builds
no bell of its own).

* **One session, from the seam.** :func:`bell_rows` opens ONE
  ``tenant_session`` for the org of the session (R5). The org and the member
  come from :class:`~acb_auth.UserContext`, never from request input.
  ``needs.py`` writes no SQL.
* **The viewer is the member.** ``package_host.viewer.row_viewer`` builds it
  for each package, as the door does (SHARE-1a: with the roles of the
  install). So the row rules and the ``hide`` of C8a bind the read as they
  bind that member.
* **The package check.** ``access.member_package`` resolves each package, in
  the same session. It answers the owner's draft, the installed version of an
  install (J2a), or None. An install viewer reads only the objects and the
  fields of the installed version (``objects_store.InstalledView``). The
  provider runs only for a member who holds ``feature:studio`` (the
  ``features`` of its registry entry), so the call passes
  ``studio_held=True``, as the HTTP door does.
* **The read.** ``objects_store.timers_soon`` holds the SQL and each
  visibility check, and it fails closed.

Fences: ``tests/unit/test_shell_needs.py`` and ``tests/unit/test_shell_needs_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any

from acb_common.studio_access import Viewer

from gateway.db import tenant_session
from gateway.package_host.viewer import InstalledApp, row_viewer
from gateway.studio import access, objects_store, packages_store


def reach(app: Any) -> Any:
    """The answer of a package check, in the form of ``timers_soon``: the
    owner's draft is :data:`~objects_store.OWNER_READ`, an install is its
    ``InstalledApp``, and any other answer is None (fail closed).

    A paused and an archived package give None to their owner too (task 6798).
    The action door refuses a paused package, so the row would lead to an app
    that does not run. The owner put an archived package away. The door itself
    does not read ``status``, so it still runs one for its owner. ``access.member_package`` still answers the package,
    because the page that ends a pause needs it. An install of a paused or an
    archived package is None already, in ``viewer.installed_app``."""
    if isinstance(app, packages_store.Package):
        if app.paused_at is not None or app.status == "archived":
            return None
        return objects_store.OWNER_READ
    if isinstance(app, InstalledApp):
        return app
    return None


async def bell_rows(user: Any, *, limit: int) -> objects_store.TimersSoon:
    """The records whose timer ends soon for *user*, at most *limit*.

    A session with no org or no member address reads nothing and sends no
    statement."""
    org = str(getattr(user, "organization_id", None) or "")
    member = str(getattr(user, "email", "") or "").strip().lower()
    if not org or "@" not in member:
        return objects_store.TimersSoon((), False, None)
    viewer = Viewer(member)
    async with tenant_session(org) as db:

        async def package_of(package_id: str) -> Any:
            return reach(await access.member_package(
                db, member=viewer.email, package_id=package_id, organization_id=org,
                studio_held=True))

        return await objects_store.timers_soon(
            db, viewer, limit=limit, package_of=package_of,
            viewer_of=lambda app: row_viewer(member, app, org))
