"""What the owner reads beside the role map of an install (WS-STU SHARE-1g-1).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-1g-1.md`` (task 6601). The two
routes ``/studio/packages/{id}/install/roles`` answer :func:`facts` beside the
stored map. The dialog "Who can use this app" (SHARE-1g-2) draws them.

This module holds no rule of its own:

* ``viewer.can_do`` says what a role opens. :func:`role_rights` asks it for a
  viewer that holds only that role, on the version that the install runs.
* ``audience.role_reach`` says who gets the role, by the pick rule of the
  audience and so of the sidebar.
* ``members_with_feature`` says who has AI Studio, and ``org_with_feature`` says it
  for the count of a team.

**The privacy rules.** The answer holds the names of people, so only the owner
with ``studio:publish`` reads it. The route owns that check. This module writes no
log line and no audit row. ⚠️ A display name is text of another person, and the
answer does not take a hidden character out of it. A reader must show it as text.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session(org)``. The owner and the org come from the session, never from
request input. It is a plain read: no lock and no write. Several statements read,
so a fact can be newer than the map by some statements. Run it after the commit
of a save, never under the org lock.

Fence: ``tests/unit/test_studio_install_roles_r8.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Collection, Iterable, Sequence
from typing import Any

from acb_auth.access import MAX_MEMBERS_AT_ONCE, members_with_feature, org_with_feature
from acb_common.studio_access import same_access
from sqlalchemy import text

from gateway.package_host import audience, viewer
from gateway.package_host.store import (
    AUDIENCE_PLAN_END_SQL,
    RoleMap,
    group_names,
    read_audience,
    read_role_people,
)
from gateway.studio import packages_store
from gateway.studio.objects_store import StudioObject, list_objects

#: The keys of :func:`facts`. The PUT gives each one as null when the read fails.
KEYS = ("can", "core", "changed", "reach")


def role_rights(app: viewer.InstalledApp, roles: Iterable[str], rows: Sequence[StudioObject],
                core: bool, *, owner: str, org: str | None) -> dict[str, dict[str, Any]]:
    """What each of *roles* opens in *app*, by ``viewer.can_do``. Pure.

    ``{role: {object: {verbs, closed, unread, no_new, changed, where}}}``, and ``inside`` on
    a line object that the role writes with its parent. ``where`` is the
    person field of the row rule of the role, or None for a role with none. The
    answer of ``can_do`` does not depend on the address of the viewer."""
    grants = app.access_of()
    out: dict[str, dict[str, Any]] = {}
    for role in roles:
        only = viewer.InstalledApp(id=app.id, version=app.version, manifest=app.manifest,
                                   roles=frozenset({role}))
        can = viewer.can_do(only, viewer.row_viewer(owner, only, org), rows, core) or {}
        out[role] = {
            name: {**one, "where": next(
                (g.where for g in grants.get(name) or () if g.role == role), None)}
            for name, one in can.items()}
    return out


def changed_objects(app: viewer.InstalledApp, rows: Sequence[StudioObject]) -> list[str]:
    """The objects of *app* whose roles changed in a newer version. The door then
    answers ``app_changed`` for each member, until the install has the new version."""
    grants = app.access_of()
    return sorted(o.name for o in rows
                  if o.name in grants and not same_access(grants[o.name], o.access))


async def _rights(db: Any, *, app_id: str, owner: str, org: str | None,
                  found: RoleMap) -> dict[str, Any]:
    """``can``, ``core`` and ``changed`` of the version of *found*."""
    version = (None if found.version is None
               else await packages_store.get_version(db, owner, app_id, found.version))
    app = None if version is None else viewer.version_app(app_id, version.version, version.manifest)
    if app is None:
        return {"can": {}, "core": False, "changed": []}
    rows = await list_objects(db, app_id)
    # A role names no person. So this is the rule for a member who holds no version of the
    # other app (BRAIN-9c). A member with an older one can still be refused at the door.
    core = (await viewer.copy_rule(db, app)).closed
    # An app at the caps takes long, so it runs beside the event loop.
    can = await asyncio.to_thread(
        role_rights, app, found.roles, rows, core, owner=owner, org=org)
    return {"can": can, "core": core, "changed": changed_objects(app, rows)}


async def _reach(db: Any, *, app_id: str, owner: str, found: RoleMap) -> dict[str, Any]:
    """``audience.role_reach`` of each subject of the stored map.

    A team and ``org`` need a count over their people. So a map with one of them
    reads the right to AI Studio of the whole org, and no name of it."""
    subjects = {s for some in found.role_map.values() for s in some}
    if not subjects:
        return {}
    people = sorted(s for s in subjects if "@" in s)
    teams = sorted(s for s in subjects if s.startswith("group:"))
    names = await group_names(db) if teams else {}
    rows = await read_audience(db, app_id=app_id, owner=owner, only=people)
    crowd: dict[str, audience.Crowd] = {}
    studio: Collection[str] = frozenset()
    if teams or "org" in subjects:
        # Before the end of the plan: one pass over the memberships.
        install, front = audience.in_front(rows, owner, found.install_id)
        some = await read_role_people(db, install=install, front=front, teams=teams,
                                      everyone="org" in subjects, owner=owner)
        studio = await org_with_feature(db, "studio")
        crowd = audience.crowds(some, teams, studio)
    await db.execute(text(AUDIENCE_PLAN_END_SQL))
    if not crowd:
        for i in range(0, len(people), MAX_MEMBERS_AT_ONCE):
            studio = {*studio, *await members_with_feature(
                db, people[i:i + MAX_MEMBERS_AT_ONCE], "studio")}
    return audience.role_reach(rows, owner, found.install_id, subjects, names, studio, crowd)


async def facts(db: Any, *, app_id: str, owner: str, org: str | None,
                found: RoleMap) -> dict[str, Any]:
    """The keys that the answer of the two routes adds to the map *found*:
    ``can``, ``core``, ``changed`` and ``reach`` (:data:`KEYS`).

    *owner* is the session member, who owns *app_id*. *org* is the org of the
    session, and only the flag of the roles reads it."""
    me = owner.strip().lower()
    return {**await _rights(db, app_id=app_id, owner=me, org=org, found=found),
            "reach": await _reach(db, app_id=app_id, owner=me, found=found)}
