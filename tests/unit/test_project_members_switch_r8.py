"""WS-64 PJM-5: the switch-over to project members, and new projects (R8).

Spec: ``project-docs/specs/one_projects_app.md`` §9g.4, rule 11 and Q-PJM-1
(D-OP-18). The world is the one of ``test_project_members_r8.py``. A switch
works on the whole organization, so ``clean`` drops each grant and run first.

**The mutations (R7).** ``S`` is ``member_switch.py``, ``A`` is ``authority.py``,
``T`` is ``tree.py``, ``W`` is ``import_writer.py`` and ``C`` is ``core.py``.

* W1. ``S`` ``switch_org``: no rollback of a dry run. ``test_a_dry_run_writes_nothing``.
* W2. ``A`` ``SWITCH_PEOPLE_SQL``: one arm less, or no window.
  ``test_the_apply_adds_each_class_of_person``.
* W3. ``A`` ``SWITCH_PEOPLE_SQL``: no ``status = 'active'``. The same test.
* W4. ``S`` ``switch_org``: the skip of a row that is an admin goes. The same test.
* W5. ``S`` ``_OPEN_NODES_SQL``: no personal, or no sealed line.
  ``test_a_personal_and_a_sealed_tree_are_untouched``.
* W6. ``S`` ``switch_org``: no flag test, or no live run test. ``test_what_refuses``.
* W7. ``S`` ``undo_switch``: no ``role = :after``. ``test_an_undo_keeps_a_later_change``.
* W8. ``S`` ``_STALE_GRANTS_SQL``: ``unknown`` counts as ``gone``.
  ``test_old_roles_go_and_an_unknown_address_stays``.
* W9. ``T`` ``create_node_in``: the ``org`` grant stays, or no ``grant_creator``.
  ``test_a_new_space_starts_members_only``.
* W10. ``C`` ``run_scope``: no flag arm.
  ``test_with_members_on_a_grant_to_the_assigner_counts`` of the reach file.
* W11. The table: no FORCE RLS in the file. ``test_the_migration_is_tenant_scoped``.
* W12. ``A`` ``end_stale_role``: no project in the DELETE, or ``CLOSED_TREES_SQL``
  with no walk. ``test_old_roles_go_and_an_unknown_address_stays``.
* W13. ``S``: no list of the closed trees, the channels or the waiting people, or
  no filter of a bad id. ``test_the_list_names_what_the_run_cannot_repair``.
* W14. ``S`` ``switch_org``: no lock of the people. ``test_the_run_waits_for_a_removal``.
* W15. ``S`` ``undo_switch``: no check of the way in, or it opens a sealed project.
  ``test_an_undo_keeps_the_only_way_in``, ``test_an_undo_opens_no_sealed_project``.
* W16. ``S`` ``_CHANGED_SQL``: no window. ``test_the_apply_adds_each_class_of_person``.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import test_project_members_r8 as m

world = m.world
redis_fake = m.redis_fake
live_app = m.live_app
on = m.on
off = m.off

BY = "ops@pjm5.test"


def _run(world, sql: str, **p) -> list:
    with world.admin.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(world.org)})
        r = c.execute(text(sql), p)
        return list(r) if r.returns_rows else []


@pytest.fixture
def clean(world):
    def wipe() -> None:
        _run(world, "DELETE FROM pm_member_switch_runs")
        _run(world, "DELETE FROM pm_project_grants WHERE organization_id = CAST(:o AS uuid)",
             o=world.org)
        _run(world, "UPDATE pm_projects SET lead = NULL WHERE organization_id = CAST(:o AS uuid)",
             o=world.org)
    wipe()
    yield world
    wipe()


def _state(world) -> list[tuple]:
    return sorted((str(r.project_id), r.subject, r.role or "") for r in _run(
        world, "SELECT project_id, subject, role FROM pm_project_grants"))


async def _switch(world, *, apply: bool = False) -> dict:
    from gateway.routes.projects import member_switch

    return await m.tw._in_scope(
        world, lambda: member_switch.switch_org(str(world.org), ran_by=BY, apply=apply))


async def _undo(world, run: str) -> dict:
    from gateway.routes.projects import member_switch

    return await m.tw._in_scope(
        world, lambda: member_switch.undo_switch(str(world.org), run, ran_by=BY))


def _org_reader(world, who: str) -> None:
    """Give *who* the real right to see each project. The switch reads the roles."""
    [role] = _run(world, "INSERT INTO org_role (organization_id, slug, display_name) VALUES"
                         " (CAST(:o AS uuid), :s, :s) RETURNING id",
                  o=world.org, s=f"reader-{uuid.uuid4().hex[:6]}")
    _run(world, "INSERT INTO org_role_permission (role_id, permission)"
                " VALUES (CAST(:r AS uuid), 'data:org:read')", r=role.id)
    _run(world, "INSERT INTO user_role (user_id, role_id) SELECT id, CAST(:r AS uuid)"
                " FROM app_user WHERE email = :e", r=role.id, e=who)


def _open(world, *, maker: str = m.w.OWNER) -> SimpleNamespace:
    """A space open to everyone, with a project below it, and no other grant."""
    top = world.seeder.project(f"Open {uuid.uuid4().hex[:6]}")
    _run(world, "UPDATE pm_projects SET created_by = :m WHERE id = CAST(:p AS uuid)",
         m=maker, p=top)
    todo = world.seeder.status(top, "To do", "todo", 0)
    done = world.seeder.status(top, "Done", "done", 1)
    sub = m._sub(world, "Below", top)
    _run(world, "DELETE FROM pm_project_grants WHERE project_id IN (CAST(:p AS uuid), CAST(:s AS uuid))",
         p=top, s=sub)
    m._grant(world, top, "org")
    return SimpleNamespace(top=str(top), sub=str(sub), todo=str(todo), done=str(done))


def _aged(world, t, project: str, *, maker: str = "nobody@pjm5.test", days: int = 200,
          status: str | None = None) -> str:
    task = m._task(world, t, project, maker)
    _run(world, "UPDATE pm_tasks SET created_at = now() - make_interval(days => :d),"
                " status_id = CAST(:s AS uuid) WHERE id = CAST(:t AS uuid)",
         d=days, s=status or t.done, t=task)
    return task


def _assign(world, task: str, who: str, days: int) -> None:
    _run(world, "INSERT INTO pm_task_assignees (task_id, assignee, assigned_at, assigned_by)"
                " VALUES (CAST(:t AS uuid), :w, now() - make_interval(days => :d), 'x@pjm5.test')",
         t=task, w=who, d=days)


def _acts(world, task: str, who: str, kind: str, days: int) -> None:
    _run(world, "INSERT INTO pm_activities (task_id, type, created_by, created_at, organization_id)"
                " VALUES (CAST(:t AS uuid), :k, :w, now() - make_interval(days => :d), CAST(:o AS uuid))",
         t=task, k=kind, w=who, d=days, o=world.org)


def test_the_migration_is_tenant_scoped() -> None:
    files = [f for f in (m._ROOT / "infra/postgres").glob("*.sql")
             if "CREATE TABLE IF NOT EXISTS pm_member_switch_runs" in f.read_text(encoding="utf-8")]
    assert len(files) == 1
    sql = files[0].read_text(encoding="utf-8")
    assert "FORCE ROW LEVEL SECURITY" in sql and "WITH CHECK (organization_id" in sql


def test_the_script_needs_a_name_for_a_write(capsys) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "pjm5_switch", m._ROOT / "scripts/project_members_switch.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    org = str(uuid.uuid4())
    assert mod.main(["--org", org, "--apply"]) == 2
    assert mod.main(["--org", org, "--undo", org]) == 2
    assert "--by" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        mod.main(["--org", org, "--undo", "not-a-run"])


@m._DB_GATE
class TestTheSwitch:
    async def test_a_dry_run_writes_nothing(self, off, clean):
        t = _open(clean, maker=m.PADMIN)
        m._task(clean, t, t.sub, m.MEMBER)
        before = _state(clean)
        acts = _run(clean, "SELECT count(*) AS n FROM pm_activities")[0].n
        got = await _switch(clean)
        assert got["run_id"] is None
        [p] = got["projects"]
        assert {(a["who"], a["role"]) for a in p["adds"]} == {
            (m.PADMIN, "admin"), (m.MEMBER, "member")}
        assert _state(clean) == before
        assert _run(clean, "SELECT count(*) AS n FROM pm_activities")[0].n == acts
        assert _run(clean, "SELECT 1 FROM pm_member_switch_runs") == []

    async def test_the_apply_adds_each_class_of_person(self, on, clean):
        _org_reader(clean, m.ORGADMIN)
        t = _open(clean, maker=m.PADMIN)
        # A lead of the project below runs that project, and not the space.
        _run(clean, "UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)",
             l=m.LEAD.title(), p=t.sub)
        # Made a task in the window, in the project below.
        _aged(clean, t, t.sub, maker=m.MEMBER, days=80)
        # Holds an open task from long ago.
        _assign(clean, _aged(clean, t, t.top, status=t.todo), m.GROUPIE, 300)
        # Got a task in the window, and it is done.
        _assign(clean, _aged(clean, t, t.top), m.SUBBER, 10)
        # Commented in the window.
        _acts(clean, _aged(clean, t, t.sub), m.OWNER_P, "comment", 10)
        # None of these is enough: all of it is old, or it is a field change.
        old = _aged(clean, t, t.top, maker=m.VIEWER, days=100)
        _assign(clean, old, m.VIEWER, 100)
        _acts(clean, old, m.VIEWER, "comment", 100)
        _acts(clean, old, m.VIEWER, "field_change", 5)
        # A deleted comment is no work, and an old change gets no mark.
        _acts(clean, old, m.VIEWER, "comment", 5)
        _run(clean, "UPDATE pm_activities SET deleted_at = now() WHERE type = 'comment'"
                    " AND created_by = :w AND task_id = CAST(:t AS uuid)", w=m.VIEWER, t=old)
        _acts(clean, old, m.LEAD, "field_change", 100)
        # A person who left, and a stranger, get nothing.
        _aged(clean, t, t.top, maker="stranger@pjm5.test", days=1)

        got = await _switch(clean, apply=True)
        assert m._rows(clean, t.top) == {
            m.PADMIN: "admin", m.MEMBER: "member", m.GROUPIE: "member",
            m.SUBBER: "member", m.OWNER_P: "member"}
        assert m._rows(clean, t.sub) == {m.LEAD: "admin"}
        [p] = got["projects"]
        lost = {x["who"]: x["changed_a_task"] for x in p["loses"]}
        assert lost[m.VIEWER] is True and lost[m.LEAD] is False
        assert m.ORGADMIN not in lost and m.MEMBER not in lost
        assert p["no_admin"] is False
        # And the doors agree.
        assert (await m._as(on, m.VIEWER, "GET", f"/nodes/{t.top}")).status_code == 404
        assert (await m._as(on, m.MEMBER, "GET", f"/nodes/{t.sub}")).status_code == 200
        assert (await m._as(on, m.LEAD, "GET", f"/nodes/{t.sub}")).status_code == 200

    async def test_a_role_never_goes_down_and_a_member_goes_up(self, on, clean):
        t = _open(clean, maker=m.PADMIN)
        m._grant(clean, t.top, m.PADMIN)
        m._grant(clean, t.top, m.MEMBER, "admin")
        _aged(clean, t, t.top, maker=m.MEMBER, days=1)
        got = await _switch(clean, apply=True)
        assert m._rows(clean, t.top) == {m.PADMIN: "admin", m.MEMBER: "admin"}
        assert [(a["who"], a["was_member"]) for a in got["projects"][0]["adds"]] == [
            (m.PADMIN, True)]
        await _undo(clean, got["run_id"])
        assert m._rows(clean, t.top) == {"org": None, m.PADMIN: None, m.MEMBER: "admin"}

    async def test_a_project_with_no_admin_is_a_warning(self, on, clean):
        t = _open(clean, maker="gone@pjm5.test")
        got = await _switch(clean, apply=True)
        assert got["projects"][0]["no_admin"] is True and m._rows(clean, t.top) == {}

    async def test_an_admin_of_the_space_above_counts(self, on, clean):
        """``Below`` comes first by name, before the space gets its admin."""
        t = _open(clean, maker=m.PADMIN)
        _run(clean, "UPDATE pm_projects SET created_by = 'gone@pjm5.test', lead = NULL"
                    " WHERE id = CAST(:p AS uuid)", p=t.sub)
        m._grant(clean, t.sub, "org")
        got = await _switch(clean)
        assert [(p["project_id"], p["no_admin"]) for p in got["projects"]] == [
            (t.sub, False), (t.top, False)]

    async def test_what_refuses(self, on, clean, monkeypatch):
        from gateway.routes.projects.member_switch import SwitchRefused

        t = _open(clean)
        m._flag(monkeypatch, "")
        with pytest.raises(SwitchRefused, match="flag"):
            await _switch(clean, apply=True)
        m._flag(monkeypatch, str(clean.org))
        run = (await _switch(clean, apply=True))["run_id"]
        # An admin opens the project again. A second run leaves it open.
        m._grant(clean, t.top, "org")
        with pytest.raises(SwitchRefused, match=run):
            await _switch(clean, apply=True)
        assert "org" in m._rows(clean, t.top)
        # After an undo, the company can switch again. An undo runs once.
        await _undo(clean, run)
        with pytest.raises(SwitchRefused, match="undone"):
            await _undo(clean, run)
        assert (await _switch(clean, apply=True))["run_id"] != run

    async def test_an_undo_keeps_a_later_change(self, on, clean):
        t = _open(clean, maker=m.PADMIN)
        for who in (m.MEMBER, m.SUBBER, m.GROUPIE):
            _aged(clean, t, t.top, maker=who, days=1)
        run = (await _switch(clean, apply=True))["run_id"]
        _run(clean, "UPDATE pm_project_grants SET role = 'admin' WHERE subject = :s", s=m.MEMBER)
        _run(clean, "DELETE FROM pm_project_grants WHERE subject = :s", s=m.SUBBER)
        m._grant(clean, t.top, m.VIEWER, "member")
        got = await _undo(clean, run)
        assert m._rows(clean, t.top) == {"org": None, m.MEMBER: "admin", m.VIEWER: "member"}
        assert got["opened"] == [t.top]
        assert {k["subject"] for k in got["kept"]} == {m.MEMBER, m.SUBBER}

    async def test_a_personal_and_a_sealed_tree_are_untouched(self, on, clean):
        t, shut = _open(clean), _open(clean)
        mine = _open(clean)
        for p in (mine.top, mine.sub):
            _run(clean, "UPDATE pm_projects SET personal_owner = :w WHERE id = CAST(:p AS uuid)",
                 w=m.OWNER_P if p == mine.top else None, p=p)
        _run(clean, "UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:p AS uuid)",
             p=shut.top)
        # Work in a sealed project below an open space is no way into the space.
        inner = m._sub(clean, "Shut below", t.top)
        _run(clean, "UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:p AS uuid)", p=inner)
        _aged(clean, t, str(inner), maker=m.MEMBER, days=1)
        got = await _switch(clean, apply=True)
        assert [p["project_id"] for p in got["projects"]] == [t.top] and got["left_open"] == []
        assert m.MEMBER not in m._rows(clean, t.top)
        assert m._rows(clean, shut.top) == {"org": None} == m._rows(clean, mine.top)

    async def test_old_roles_go_and_an_unknown_address_stays(self, on, clean):
        t = _open(clean, maker=m.PADMIN)
        gone, later = "left@pjm5.test", "later@pjm5.test"
        _run(clean, "INSERT INTO app_user (email, organization_id, status)"
                    " VALUES (:e, CAST(:o AS uuid), 'removed')", e=gone, o=clean.org)
        try:
            for who in (gone, later, "group:no-such-team"):
                m._grant(clean, t.sub, who, "admin")
            _run(clean, "UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)",
                 l=gone, p=t.sub)
            # A sealed and a personal tree keep their roles, and the list does
            # not name them.
            mine = _open(clean)
            _run(clean, "UPDATE pm_projects SET personal_owner = :w WHERE id = CAST(:p AS uuid)",
                 w=f"solo-{uuid.uuid4().hex[:6]}@pjm5.test", p=mine.top)
            m._grant(clean, mine.sub, gone, "admin")
            m._grant(clean, mine.sub, "group:no-such-team", "admin")
            shut = _open(clean)
            m._grant(clean, shut.sub, gone, "admin")
            _run(clean, "UPDATE pm_projects SET lead = :l, sealed_at = now()"
                        " WHERE id = CAST(:p AS uuid)", l=gone, p=shut.sub)
            got = await _switch(clean)
            assert {(r["subject"], r["role"]) for r in got["stale"]} == {
                (gone, "admin"), (gone, "lead"), ("group:no-such-team", "admin")}
            assert {r["project_id"] for r in got["stale"]} == {t.sub}
            assert [r["subject"] for r in got["unknown"]] == [later]
            run = (await _switch(clean, apply=True))["run_id"]
            assert m._rows(clean, t.sub) == {later: "admin"}
            [p] = _run(clean, "SELECT lead FROM pm_projects WHERE id = CAST(:p AS uuid)", p=t.sub)
            assert p.lead is None
            assert m._rows(clean, shut.sub) == {gone: "admin"}
            assert m._rows(clean, mine.sub) == {gone: "admin", "group:no-such-team": "admin"}
            [p] = _run(clean, "SELECT lead FROM pm_projects WHERE id = CAST(:p AS uuid)", p=shut.sub)
            assert p.lead == gone
            # An undo opens the project. It gives nobody an old role back.
            await _undo(clean, run)
            assert m._rows(clean, t.sub) == {later: "admin"}
        finally:
            _run(clean, "DELETE FROM app_user WHERE email = :e", e=gone)

    async def test_the_list_names_what_the_run_cannot_repair(self, on, clean):
        """An invited person with open work, a channel whose group loses the
        project, and an open project under a personal one."""
        t, mine = _open(clean, maker=m.PADMIN), _open(clean)
        _run(clean, "UPDATE pm_projects SET personal_owner = :w WHERE id = CAST(:p AS uuid)",
             w=f"solo-{uuid.uuid4().hex[:6]}@pjm5.test", p=mine.top)
        _run(clean, "DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)", p=mine.top)
        m._grant(clean, mine.sub, "org")
        invited, slug = "invited@pjm5.test", f"g{uuid.uuid4().hex[:6]}"
        _run(clean, "INSERT INTO app_user (email, organization_id, status)"
                    " VALUES (:e, CAST(:o AS uuid), 'invited')", e=invited, o=clean.org)
        _assign(clean, _aged(clean, t, t.sub, status=t.todo), invited, 1)
        _run(clean, "INSERT INTO org_group (organization_id, slug, display_name)"
                    " VALUES (CAST(:o AS uuid), :s, :s)", o=clean.org, s=slug)
        [ch] = _run(clean, "INSERT INTO team_channels (organization_id, kind, title, created_by)"
                           " VALUES (CAST(:o AS uuid), 'email', 'Design room', 'x@pjm5.test')"
                           " RETURNING id", o=clean.org)
        _run(clean, "INSERT INTO team_channel_policies"
                    " (organization_id, channel_id, group_subject, scope, updated_by) VALUES"
                    " (CAST(:o AS uuid), CAST(:c AS uuid), :g, jsonb_build_object('projects',"
                    "  jsonb_build_array(CAST(:p AS text), CAST(:q AS text), 'bad-id')), 'x@pjm5.test')",
             o=clean.org, c=ch.id, g=f"group:{slug}", p=t.sub, q=mine.sub)
        try:
            got = await _switch(clean, apply=True)
            [p] = got["projects"]
            assert p["waiting"] == [{"who": invited, "status": "invited"}]
            assert invited not in m._rows(clean, t.top)
            assert got["left_open"][0]["project_id"] == mine.sub
            assert m._rows(clean, mine.sub) == {"org": None}
            assert got["channels"] == [
                {"channel": "Design room", "group": f"group:{slug}", "project_id": t.sub}]
        finally:
            _run(clean, "DELETE FROM team_channels WHERE id = CAST(:c AS uuid)", c=ch.id)
            _run(clean, "DELETE FROM org_group WHERE slug = :s", s=slug)
            _run(clean, "DELETE FROM app_user WHERE email = :e", e=invited)

    async def test_an_undo_opens_no_sealed_project(self, on, clean):
        t = _open(clean, maker=m.PADMIN)
        run = (await _switch(clean, apply=True))["run_id"]
        _run(clean, "UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:p AS uuid)", p=t.top)
        got = await _undo(clean, run)
        assert got["opened"] == [] and "org" not in m._rows(clean, t.top)

    async def test_an_undo_keeps_the_only_way_in(self, on, clean):
        """The project of a lead moved into a members-only space after the run."""
        t, shut = _open(clean, maker=m.PADMIN), _open(clean)
        _run(clean, "DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)", p=shut.top)
        _run(clean, "UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)", l=m.LEAD, p=t.sub)
        run = (await _switch(clean, apply=True))["run_id"]
        _run(clean, "UPDATE pm_projects SET parent_project_id = CAST(:n AS uuid)"
                    " WHERE id = CAST(:p AS uuid)", n=shut.top, p=t.sub)
        got = await _undo(clean, run)
        assert m._rows(clean, t.sub) == {m.LEAD: "admin"}
        assert got["kept"] == [{"project_id": t.sub, "subject": m.LEAD}]

    async def test_the_run_waits_for_a_removal(self, on, clean, monkeypatch):
        """Else a person who goes during the run keeps a new grant (rule 13)."""
        from gateway.routes.projects import member_switch
        from sqlalchemy.exc import DBAPIError

        t = _open(clean, maker=m.PADMIN)
        monkeypatch.setattr(member_switch, "_LOCK_PEOPLE_SQL", text(
            str(member_switch._LOCK_PEOPLE_SQL).replace("FOR SHARE", "FOR SHARE NOWAIT")))
        with clean.admin.begin() as held:
            held.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(clean.org)})
            held.execute(text("UPDATE app_user SET status = status WHERE email = :e"), {"e": m.MEMBER})
            with pytest.raises(DBAPIError, match="could not obtain lock"):
                await _switch(clean, apply=True)
        assert m._rows(clean, t.top) == {"org": None}

    async def test_another_company_sees_no_run(self, on, clean):
        from gateway.db import tenant_session

        _open(clean)
        [other] = _run(clean, "INSERT INTO organization (slug, display_name) VALUES (:s, 'pjm5')"
                              " RETURNING id", s=f"pjm5-{uuid.uuid4().hex[:8]}")
        far = clean.seeder.project(f"Far {uuid.uuid4().hex[:6]}")
        _run(clean, "DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)", p=far)
        run = (await _switch(clean, apply=True))["run_id"]

        async def look(org: str) -> int:
            async with tenant_session(org) as db:
                return (await db.execute(text("SELECT count(*) FROM pm_member_switch_runs"))).scalar()

        assert await m.tw._in_scope(clean, lambda: look(str(other.id))) == 0
        assert await m.tw._in_scope(clean, lambda: look(str(clean.org))) == 1
        from gateway.routes.projects import member_switch

        with pytest.raises(member_switch.SwitchRefused, match="no such run"):
            await m.tw._in_scope(clean, lambda: member_switch.undo_switch(
                str(other.id), run, ran_by=BY))


@m._DB_GATE
class TestNewProjects:
    async def test_a_new_space_starts_members_only(self, on, clean):
        r = await m._as(on, m.ORGADMIN, "POST", "/nodes", {"name": "New space"})
        assert r.status_code == 201, r.text
        top = r.json()["id"]
        assert m._rows(on, top) == {m.ORGADMIN: "admin"}
        r = await m._as(on, m.ORGADMIN, "POST", "/nodes",
                        {"name": "New project", "parent_project_id": top})
        assert r.status_code == 201, r.text
        assert m._rows(on, r.json()["id"]) == {m.ORGADMIN: "admin"}
        assert (await m._as(on, m.VIEWER, "GET", f"/nodes/{top}")).status_code == 404

    async def test_flag_off_a_new_space_is_open(self, off, clean):
        r = await m._as(off, m.ORGADMIN, "POST", "/nodes", {"name": "Old way"})
        assert r.status_code == 201, r.text
        assert m._rows(off, r.json()["id"]) == {"org": None}

    async def test_a_folder_gets_no_row(self, on, clean):
        t = _open(clean)
        m._grant(clean, t.top, m.MEMBER)
        r = await m._as(on, m.MEMBER, "POST", "/nodes",
                        {"name": "Shelf", "kind": "folder", "parent_project_id": t.top})
        assert r.status_code == 201, r.text
        assert m._rows(on, r.json()["id"]) == {}
        # A member who makes a project runs it, and no other one.
        r = await m._as(on, m.MEMBER, "POST", "/nodes",
                        {"name": "Mine", "parent_project_id": t.top})
        assert r.status_code == 201, r.text
        assert m._rows(on, r.json()["id"]) == {m.MEMBER: "admin"}
        assert m._rows(on, t.top)[m.MEMBER] is None

    async def test_the_importer_runs_the_new_space(self, clean, on, monkeypatch):
        """The writer calls this beside the grant of the form. The form may name
        the importer too, and then the one row holds the role."""
        t = _open(clean)

        async def go(db) -> None:
            await m._a().grant_creator(db, clean.org, t.top, m.VIEWER.title())

        m._flag(monkeypatch, "")
        await m._bound(clean, go)
        assert m.VIEWER not in m._rows(clean, t.top)
        m._flag(monkeypatch, str(clean.org))
        m._grant(clean, t.top, m.VIEWER)
        await m._bound(clean, go)
        assert m._rows(clean, t.top) == {"org": None, m.VIEWER: "admin"}
        writer = (m._ROOT / "apps/services/gateway/gateway/routes/projects/import_writer.py"
                  ).read_text(encoding="utf-8")
        after = writer.split('"subject": mapping.grant,', 1)[1]
        before, call, _ = after[:1200].partition(
            "await grant_creator(db, organization_id, node_id, admin)")
        assert call
        # PJM-7: a person whom an admin removed since the start gets no role.
        assert "await removed_among(db, organization_id, [admin])" in before
        assert "raise ImportRefused(REMOVED_REFUSED" in before
