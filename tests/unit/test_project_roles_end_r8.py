"""WS-64 PJM-6: a deleted group or a removed person leaves no project role (R8).

Spec: ``project-docs/specs/one_projects_app.md`` §9g.3 rule 13 (D-OP-18). The
two organizations are the ones of the H3 rehearsal. Each test drives the real
door: the group route, the removal body, the lifecycle PATCH and the purge body.
Only the hops that leave Postgres are stubbed.

**The mutations (R7).** ``A`` is ``routes/projects/authority.py``.

* E1. ``groups.py`` ``delete_group``: no ``drop_group_grants``.
  ``test_a_deleted_group_leaves_no_grant``.
* E2. ``A`` ``drop_group_grants``: no organization line. The same test, as the
  superuser, because RLS hides the fault from the app role.
* E3. ``members.py``: no ``end_person_roles`` in the removal, in the PATCH, or in
  the purge. ``test_each_door_ends_the_roles_of_a_person``, one row each.
* E4. ``A`` ``end_person_roles``: no ``PERSONAL_TREE_SQL`` line. The same test.
* E5. ``A`` ``end_person_roles``: no organization line. The same test.
* E6. ``A`` ``end_person_roles``: no flag test. ``test_flag_off_the_lead_stays``.
* E7. ``members.py``: the PATCH ends the roles for a suspension too.
  ``test_a_suspension_keeps_the_roles``.
* E8. ``A`` ``_record_revokes``: no activity. ``test_each_door_...``.
* E9. ``A`` ``end_person_roles`` or ``drop_group_grants``: no lock of the projects, or a
  stronger one than KEY SHARE in the second.
  ``test_a_removal_locks_the_project_before_the_grant``.
* E10. ``core.assert_grant_group_exists``, or ``import_writer.GROUP_EXISTS_SQL``:
  no ``FOR KEY SHARE``.
  ``test_a_grant_waits_for_the_delete_of_its_group``.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import replace
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import test_assistant_profile_offboarding_r8 as o
from tests.unit._tenant_ladder import tenant_engine_scope

pytestmark = o._DB_GATE

promoted = o.promoted
db = o.db
quiet_patch = o.quiet_patch

KEEP = "stays@pjm6.test"


def _project(ns, org: str, *, owner: str | None = None, lead: str | None = None,
             parent: str | None = None) -> str:
    with ns.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
            " timezone, personal_owner, lead, parent_project_id, owns_statuses)"
            " VALUES ('pjm6', 'active', 'manual', 'x@pjm6.test', CAST(:o AS uuid), 'Asia/Kolkata', :w, :l,"
            " CAST(:p AS uuid), :root) RETURNING id"),
            {"o": org, "w": owner, "l": lead, "p": parent, "root": parent is None}).scalar_one())


def _grant(ns, org: str, project: str, who: str, role: str | None = "admin") -> None:
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_project_grants (project_id, subject, created_by,"
            " organization_id, role) VALUES (CAST(:p AS uuid), :s, 'x@pjm6.test',"
            " CAST(:o AS uuid), :r)"), {"p": project, "s": who, "o": org, "r": role})


def _subjects(ns, project: str) -> set[str]:
    with ns.admin_engine.connect() as c:
        return {r.subject for r in c.execute(text(
            "SELECT subject FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)"),
            {"p": project})}


def _lead(ns, project: str) -> str | None:
    with ns.admin_engine.connect() as c:
        return c.execute(text("SELECT lead FROM pm_projects WHERE id = CAST(:p AS uuid)"),
                         {"p": project}).scalar_one()


def _lead_changes(ns, project: str) -> list[dict]:
    with ns.admin_engine.connect() as c:
        return [r.meta["changes"][0] for r in c.execute(text(
            "SELECT meta FROM pm_activities WHERE project_id = CAST(:p AS uuid)"
            " AND type = 'field_change'"), {"p": project})]


def _revoked(ns, project: str) -> list[str]:
    with ns.admin_engine.connect() as c:
        return [r.body for r in c.execute(text(
            "SELECT body FROM pm_activities WHERE project_id = CAST(:p AS uuid)"
            " AND type = 'system'"), {"p": project})]


def _world(ns, who: str) -> SimpleNamespace:
    """A company project with *who* as admin and lead, their private tree, and
    a project of the other organization that names the same address."""
    top = _project(ns, ns.org_a, lead=who.title())
    sub = _project(ns, ns.org_a, parent=top)
    root = _project(ns, ns.org_a, owner=who, lead=who)
    area = _project(ns, ns.org_a, parent=root)
    far = _project(ns, ns.org_b, lead=who)
    for org, project in ((ns.org_a, top), (ns.org_a, sub), (ns.org_a, root),
                         (ns.org_a, area), (ns.org_b, far)):
        _grant(ns, org, project, who)
    _grant(ns, ns.org_a, top, KEEP)
    return SimpleNamespace(top=top, sub=sub, root=root, area=area, far=far)


@pytest.fixture
def members_on(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "project_members_orgs", str(db.org_a))
    return db


async def _door(ns, door: str, who: str) -> None:
    if door == "remove":
        await o._remove(ns.org_a, who)
    elif door == "purge":
        await o._purge(ns.org_a, who)
    else:
        await o._patch(ns, who, "removed")


@pytest.mark.parametrize("door", ["remove", "patch", "purge"])
@pytest.mark.parametrize("dsn", [o._app_dsn, o._owner_dsn], ids=["app", "superuser"])
async def test_each_door_ends_the_roles_of_a_person(
    members_on, quiet_patch, door, dsn) -> None:
    ns, who = members_on, o._address("gone")
    o._seed_member(ns, who, ns.org_a)
    t = _world(ns, who)
    async with tenant_engine_scope(dsn(ns)):
        await _door(ns, door, who)
    assert _subjects(ns, t.top) == {KEEP}
    assert _subjects(ns, t.sub) == set()
    assert _lead(ns, t.top) is None
    [change] = _lead_changes(ns, t.top)
    assert (change["field"], change["old"], change["new"]) == ("lead", who, None)
    # The timeline says what went, on the projects that lost a grant only.
    assert _revoked(ns, t.top) == [f"Revoked {who}"] == _revoked(ns, t.sub)
    assert _revoked(ns, t.root) == [] == _revoked(ns, t.far)
    # Their private tree keeps its grants, so an unseal gives it back whole.
    assert _subjects(ns, t.root) == {who} == _subjects(ns, t.area)
    assert _lead(ns, t.root) == who
    # The other organization is not touched.
    assert _subjects(ns, t.far) == {who}
    assert _lead(ns, t.far) == who


async def test_flag_off_the_lead_stays(db) -> None:
    """The stale grant goes in each organization. The lead is as before."""
    who = o._address("off")
    o._seed_member(db, who, db.org_a)
    t = _world(db, who)
    async with tenant_engine_scope(o._app_dsn(db)):
        await o._remove(db.org_a, who)
    assert _subjects(db, t.top) == {KEEP}
    assert _lead(db, t.top) == who.title()
    assert _lead_changes(db, t.top) == []


async def test_a_suspension_keeps_the_roles(members_on, quiet_patch) -> None:
    ns, who = members_on, o._address("rest")
    o._seed_member(ns, who, ns.org_a)
    t = _world(ns, who)
    async with tenant_engine_scope(o._app_dsn(ns)):
        await o._patch(ns, who, "suspended")
    assert _subjects(ns, t.top) == {KEEP, who}
    assert _lead(ns, t.top) == who.title()


@pytest.mark.parametrize("dsn", [o._app_dsn, o._owner_dsn], ids=["app", "superuser"])
async def test_a_deleted_group_leaves_no_grant(db, monkeypatch, dsn) -> None:
    from gateway.routes.admin import groups

    monkeypatch.setattr(groups, "record_admin_change", lambda *a, **k: None)
    slug = f"crew-{uuid.uuid4().hex[:8]}"
    subject, other = f"group:{slug}", f"group:{slug}-two"
    here, far = _project(db, db.org_a), _project(db, db.org_b)
    for org, project in ((db.org_a, here), (db.org_b, far)):
        _grant(db, org, project, subject)
    _grant(db, db.org_a, here, other)
    with db.admin_engine.begin() as c:
        for org in (db.org_a, db.org_b):
            c.execute(text("INSERT INTO org_group (organization_id, slug, display_name)"
                           " VALUES (CAST(:o AS uuid), :s, :s)"), {"o": org, "s": slug})
    admin = replace(o._user(db.owner_email), organization_id=str(db.org_a))
    async with tenant_engine_scope(dsn(db)):
        with o._tenant(db.org_a):
            out = await groups.delete_group(slug, admin=admin)
    assert out["status"] == "deleted"
    assert _subjects(db, here) == {other}
    assert _revoked(db, here) == [f"Revoked {subject}"]
    assert _subjects(db, far) == {subject}


@pytest.mark.parametrize("act", ["person", "group"])
async def test_a_removal_locks_the_project_before_the_grant(db, act) -> None:
    """A revoke and a project delete hold the project and then the grant. The
    other order in a removal is a deadlock, with the flag on or off. So while
    the removal waits for the project, the grant is still free."""
    from gateway.db import tenant_session
    from gateway.routes.projects import authority

    who = o._address("order") if act == "person" else f"group:{uuid.uuid4().hex[:8]}"
    # A project delete takes the row whole. A Share or a revoke takes less, and a
    # group delete must not wait for it: Share waits for the group in turn.
    lock = " FOR NO KEY UPDATE" if act == "person" else " FOR UPDATE"
    project = _project(db, db.org_a)
    _grant(db, db.org_a, project, who)

    async def remove() -> None:
        async with tenant_session(str(db.org_a)) as s:
            await s.execute(text("SET LOCAL lock_timeout = '1500ms'"))
            if act == "person":
                await authority.end_person_roles(s, db.org_a, who, actor_email=KEEP)
            else:
                await authority.drop_group_grants(
                    s, db.org_a, who.split(":")[1], actor_email=KEEP)

    async with tenant_engine_scope(o._app_dsn(db)):
        with db.admin_engine.begin() as held:
            held.execute(text("SELECT id FROM pm_projects WHERE id = CAST(:p AS uuid)" + lock),
                         {"p": project})
            removal = asyncio.create_task(remove())
            await asyncio.sleep(0.7)
            assert not removal.done(), "the removal did not wait for the project"
            held.execute(text("SELECT id FROM pm_project_grants WHERE project_id ="
                              " CAST(:p AS uuid) FOR UPDATE NOWAIT"), {"p": project})
            with pytest.raises(DBAPIError, match="lock timeout"):
                await removal
    assert _subjects(db, project) == {who}


async def test_a_group_delete_does_not_wait_for_a_share(db) -> None:
    """Share holds the project and then asks for the group row. A group delete
    holds the group row, so it must pass the project lock of a Share."""
    from gateway.db import tenant_session
    from gateway.routes.projects import authority

    slug = uuid.uuid4().hex[:8]
    project = _project(db, db.org_a)
    other = _project(db, db.org_a)
    _grant(db, db.org_a, project, f"group:{slug}")
    async with tenant_engine_scope(o._app_dsn(db)):
        with db.admin_engine.begin() as held:
            held.execute(text("SELECT id FROM pm_projects WHERE id = CAST(:p AS uuid)"
                              " FOR NO KEY UPDATE"), {"p": project})
            async with tenant_session(str(db.org_a)) as s:
                await s.execute(text("SET LOCAL lock_timeout = '700ms'"))
                await authority.drop_group_grants(s, db.org_a, slug, actor_email=KEEP)
    assert _subjects(db, project) == set() == _subjects(db, other)


@pytest.mark.parametrize("door", ["share", "import"])
async def test_a_grant_waits_for_the_delete_of_its_group(db, door) -> None:
    from gateway.db import tenant_session
    from gateway.routes.projects import core, import_writer

    check = core.assert_grant_group_exists if door == "share" else import_writer._check_grant

    slug = f"crew-{uuid.uuid4().hex[:8]}"
    with db.admin_engine.begin() as c:
        c.execute(text("INSERT INTO org_group (organization_id, slug, display_name)"
                       " VALUES (CAST(:o AS uuid), :s, :s)"), {"o": db.org_a, "s": slug})
    async with tenant_engine_scope(o._app_dsn(db)):
        async with tenant_session(str(db.org_a)) as free:
            await check(free, db.org_a, f"group:{slug}")
        with db.admin_engine.begin() as held:
            held.execute(text("SELECT id FROM org_group WHERE slug = :s FOR UPDATE"), {"s": slug})
            with pytest.raises(DBAPIError, match="lock timeout"):
                async with tenant_session(str(db.org_a)) as s:
                    await s.execute(text("SET LOCAL lock_timeout = '700ms'"))
                    await check(s, db.org_a, f"group:{slug}")
