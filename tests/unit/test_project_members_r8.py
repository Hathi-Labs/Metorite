"""WS-64 PJM-1: the members and the project admins of a project (D-OP-18).

Spec: ``project-docs/specs/one_projects_app.md`` §9g.3 rules 1 to 6 and 8, and
the PJM-1 row of §9g.5.

The real gateway app on a promoted catalog of its own, as a NON-privileged
role. The people: ORGADMIN holds ``projects:settings:write``. PADMIN has a
grant of the role ``admin``. MEMBER has a grant with no role. VIEWER sees the
project through the ``org`` grant only. LEAD leads it. GROUPIE is in the group
``crew``. SUBBER is a member of the sub-project only. OWNER_P owns a personal
tree. The flag ``PROJECT_MEMBERS_ORGS`` is on in each test that does not say
"flag off".

Run::

    export METORITE_SCRATCH_SLOT=<slot>
    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_project_members_r8.py -v -rs

**The mutations (R7).** ``A`` is ``routes/projects/authority.py``.

* M1. ``A`` ``MEMBER_PROJECTS_SQL``: no ``g.subject <> 'org'`` and an ``org``
  arm. ``test_a_viewer_keeps_the_rights_of_before``.
* M2. ``A`` ``MEMBER_PROJECTS_SQL``: no ``personal_owner`` line.
  ``test_a_stray_grant_on_a_personal_tree_gives_no_right``.
* M3. ``A`` ``MEMBER_PROJECTS_SQL``: no ``sealed_at`` line.
  ``test_the_member_read_drops_a_sealed_tree_and_another_org``.
* M4. ``A`` ``MEMBER_PROJECTS_SQL``: no ``g.organization_id`` line, read as a
  role that bypasses RLS. The same test.
* M5. ``A`` ``project_reach``: no flag test. ``test_flag_off_a_role_changes_nothing``.
* M6. ``A`` ``assert_admin_remains``: returns at once.
  ``test_the_last_project_admin_stays``.
* M7. ``A`` ``may_edit_statuses``: the admin set in place of the member set.
  ``test_a_member_changes_the_status_columns``.
* M8. ``A`` ``assert_may_archive_project``: returns at once.
  ``test_the_archive_is_for_a_project_admin``.
* M9. ``admin.py`` ``_resolve_set_choice``: no ``load_visible_project`` on
  ``copy_from`` (task 6484 wrote it). ``test_a_copy_of_a_hidden_set_is_a_404``.
* M10. ``A`` ``grant_lead``: returns at once. ``test_a_new_lead_can_open_the_project``.
* M11. ``A`` ``lock_grants``: returns at once.
  ``test_two_admins_who_leave_together_keep_one``.
* M12. ``A`` ``PROJECT_ADMINS_SQL``: no ``au.status = 'active'``.
  ``test_who_counts_as_a_project_admin``.
* M13. ``A`` ``MEMBER_PROJECTS_SQL``: no ``au.status = 'active'``.
  ``test_the_walk_down_stops_and_an_inactive_person_has_no_group``.
* M14 and M15. ``A`` ``MEMBER_PROJECTS_SQL``, the arm that walks DOWN only: no
  ``p.personal_owner`` line, then no ``p.sealed_at`` line. The same test. M2
  and M3 drop the line from both arms.
* M16. ``tree.py`` ``create_grant``: the lock after the right.
  ``test_each_grant_write_locks_before_it_reads_the_right``.
"""

from __future__ import annotations

import asyncio
import inspect
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_common import get_settings
from agent_edge import tools
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from tests.unit import test_mcp_edge_delete as d
from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w

_DB_GATE = w._DB_GATE
_ROOT = Path(__file__).resolve().parents[2]

ORGADMIN = "orgadmin@mcpwrites.test"
PADMIN = "padmin@mcpwrites.test"
MEMBER = "mem@mcpwrites.test"
VIEWER = "viewer@mcpwrites.test"
LEAD = "lead@mcpwrites.test"
GROUPIE = "groupie@mcpwrites.test"
SUBBER = "subber@mcpwrites.test"
OWNER_P = "ownerp@mcpwrites.test"
PLAIN = (PADMIN, MEMBER, VIEWER, LEAD, GROUPIE, SUBBER, OWNER_P)

_APP_ROLE = "acb_app_pjm1"
_APP_PW = "pjm1_scratch_pw"


def _a():
    from gateway.routes.projects import authority

    return authority


# ── Database-free ───────────────────────────────────────────────────────────


def test_the_edge_holds_the_sentences_of_the_members() -> None:
    assert tools.TEXT_DELETE_NOT_MEMBER == _a().TASK_DELETE_REFUSED_MEMBERS
    assert tools.TEXT_MOVE_NOT_MEMBER == _a().TASK_MOVE_REFUSED_MEMBERS


def test_no_new_sentence_names_a_permission() -> None:
    a = _a()
    words = [v for k, v in vars(a).items()
             if isinstance(v, str) and (k.endswith("_MEMBERS") or k in (
                 "STATUS_EDIT_REFUSED", "PROJECT_ARCHIVE_REFUSED",
                 "LAST_ADMIN_REFUSED", "ORG_ROLE_REFUSED"))]
    assert len(words) == 13
    assert not [v for v in words if ":" in v or "permission" in v]


def test_every_status_door_asks_the_one_rule() -> None:
    from gateway.routes.projects import admin, templates

    for fn in (admin.create_status, admin.patch_status, admin.delete_status,
               admin.set_status_set):
        src = inspect.getsource(fn)
        assert "_assert_settings_first(user)" in src, fn.__name__
        assert "assert_may_edit_statuses(db, user, " in src, fn.__name__
    assert "may_edit_statuses(db, user, " in inspect.getsource(admin.describe_status_set)
    assert "may_edit_statuses(db, user, project_id)" in inspect.getsource(
        templates._apply_statuses)


def test_each_grant_write_locks_before_it_reads_the_right() -> None:
    from gateway.routes.projects import tree

    for fn, right in ((tree.create_grant, "assert_may_add_grant("),
                      (tree.revoke_grant_in, "assert_may_revoke_grant(")):
        src = inspect.getsource(fn)
        assert 0 < src.index("await lock_grants(") < src.index("await " + right), fn.__name__


def test_the_flip_is_the_owners() -> None:
    """§9g.5: the flip is OWNER-GATE, so ``scripts/flag_flip.sh`` asks for the
    owner's answer. Mutation: leave the flag out of ``OWNER_ONLY_FLAGS`` -> red."""
    from acb_common.flag_registry import OWNER_ONLY_FLAGS

    assert "project_members_orgs" in OWNER_ONLY_FLAGS


def test_the_migration_is_an_expand() -> None:
    found = [p for p in (_ROOT / "infra/postgres").glob("*.sql")
             if "pm_project_grants_role_check" in p.read_text(encoding="utf-8")
             and p.name != "schema.generated.sql"]
    assert len(found) == 1, found
    sql = "\n".join(line for line in found[0].read_text(encoding="utf-8").splitlines()
                    if not line.startswith("--"))
    assert "ADD COLUMN IF NOT EXISTS role TEXT;" in sql
    assert "NOT NULL" not in sql and "DEFAULT" not in sql and "UPDATE " not in sql


# ── R8 ──────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def world():
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_pjm1"
    w._clone_promoted_database(admin_url, dedicated)
    ded = admin_url.set(database=dedicated)
    eng = create_engine(ded, future=True)
    with create_engine(ded, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                       "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))
    org = str(uuid.uuid4())
    with eng.begin() as c:
        c.execute(text("INSERT INTO organization (id, slug, display_name) "
                       "VALUES (:id, 'pjm1', 'pjm1')"), {"id": org})
    a = w._Seeder(eng, org)
    a.number = 910_000
    a.member(w.MEMBER, ["feature:projects"])
    for who in PLAIN:
        a.member(who, ["feature:projects"])
    a.member(ORGADMIN, ["feature:projects", "projects:settings:write"])
    group = a.one("INSERT INTO org_group (organization_id, slug, display_name) VALUES"
                  " (CAST(:o AS uuid), 'crew', 'Crew') RETURNING id", o=org)
    a.one("INSERT INTO org_group_member (group_id, user_id) SELECT CAST(:g AS uuid), id"
          " FROM app_user WHERE email = :e RETURNING group_id", g=str(group), e=GROUPIE)
    world_ = SimpleNamespace(admin=eng, org=org, seeder=a, c={}, tok={}, todo={})
    world_.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield world_
    eng.dispose()
    w._drop_database(admin_url, dedicated)


redis_fake = tw.redis_fake
live_app = tw.live_app


def _flag(monkeypatch, on: str) -> None:
    monkeypatch.setattr(get_settings(), "project_members_orgs", on)


@pytest.fixture
def on(live_app, monkeypatch):
    """The flag names THIS organization only."""
    _flag(monkeypatch, live_app.org)
    return live_app


@pytest.fixture
def off(live_app, monkeypatch):
    _flag(monkeypatch, "")
    return live_app


def _grant(world, project: str, who: str, role: str | None = None) -> str:
    return str(world.seeder.one(
        "INSERT INTO pm_project_grants (project_id, subject, created_by,"
        " organization_id, role) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid), :r)"
        " RETURNING id", p=project, s=who, a=w.OWNER, o=world.org, r=role))


def _sub(world, name: str, parent: str, maker: str = w.OWNER, **cols: Any) -> str:
    names = "".join(f", {k}" for k in cols)
    binds = "".join(f", :{k}" for k in cols)
    return str(world.seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        f" timezone, parent_project_id{names}) VALUES (:n, 'active', 'manual', :m,"
        f" CAST(:o AS uuid), 'Asia/Kolkata', CAST(:p AS uuid){binds}) RETURNING id",
        n=name, m=maker, o=world.org, p=parent, **cols))


def _tree(world) -> SimpleNamespace:
    """A new space ``top`` with each person's way in, and a project below it."""
    top = world.seeder.project(f"Top {uuid.uuid4().hex[:6]}")
    todo = world.seeder.status(top, "To do", "todo", 0)
    done = world.seeder.status(top, "Done", "done", 1)
    sub = _sub(world, "Sub", top)
    world.seeder.one("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)"
                     " RETURNING id", l=LEAD, p=top)
    ids = {"org": _grant(world, top, "org"),
           PADMIN: _grant(world, top, PADMIN, "admin"),
           MEMBER: _grant(world, top, MEMBER),
           "crew": _grant(world, top, "group:crew", "member"),
           SUBBER: _grant(world, sub, SUBBER)}
    return SimpleNamespace(top=top, sub=sub, todo=str(todo), done=str(done), grants=ids)


def _task(world, t: SimpleNamespace, project: str, maker: str = w.OWNER) -> str:
    world.seeder.number += 1
    return str(world.seeder.one(
        "INSERT INTO pm_tasks (title, project_id, root_project_id, status_id,"
        " created_by, organization_id, task_number) VALUES ('pjm1', CAST(:p AS uuid),"
        " CAST(:r AS uuid), CAST(:s AS uuid), :m, CAST(:o AS uuid), :n) RETURNING id",
        p=project, r=t.top, s=t.todo, m=maker, o=world.org, n=world.seeder.number))


def _rows(world, project: str) -> dict[str, str | None]:
    with world.admin.begin() as c:
        return {r.subject: r.role for r in c.execute(text(
            "SELECT subject, role FROM pm_project_grants WHERE project_id ="
            " CAST(:p AS uuid)"), {"p": project})}


async def _bound(world, work) -> Any:
    """*work* with a session of the app role, bound to the organization."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.projects.core import _tenant_session

    async def go() -> Any:
        token = bind_tenant(world.org)
        try:
            async with _tenant_session() as db:
                return await work(db)
        finally:
            release_tenant(token)
    return await tw._in_scope(world, go)


async def _as(world, who: str, method: str, path: str,
              body: dict[str, Any] | None = None) -> httpx.Response:
    return await d._person(world, who, method, f"/projects{path}", body)


@_DB_GATE
class TestTheRights:
    async def test_a_member_deletes_any_task(self, on):
        t = _tree(on)
        for who in (MEMBER, GROUPIE, PADMIN, LEAD, ORGADMIN):
            for project in (t.top, t.sub):
                task = _task(on, t, project)
                got = (await _as(on, who, "GET", f"/tasks/{task}")).json()
                assert got["can_delete"] is True, (who, got)
                r = await _as(on, who, "DELETE", f"/tasks/{task}")
                assert r.status_code == 200, (who, r.text)
        task = _task(on, t, t.sub)
        r = await _as(on, SUBBER, "DELETE", f"/tasks/{task}")
        assert r.status_code == 200, r.text

    async def test_a_member_moves_any_task(self, on):
        t, other = _tree(on), _tree(on)
        task = _task(on, t, t.sub)
        r = await _as(on, VIEWER, "POST", f"/tasks/{task}/move", {"project_id": other.sub})
        assert r.status_code == 403, r.text
        assert r.json()["detail"] == _a().TASK_MOVE_REFUSED_MEMBERS
        r = await _as(on, MEMBER, "POST", f"/tasks/{task}/move", {"project_id": other.sub})
        assert r.status_code == 200, r.text

    async def test_a_viewer_keeps_the_rights_of_before(self, on):
        t = _tree(on)
        theirs, mine = _task(on, t, t.sub), _task(on, t, t.sub, VIEWER)
        r = await _as(on, VIEWER, "PATCH", f"/tasks/{theirs}", {"status_id": t.done})
        assert r.status_code == 200, r.text
        r = await _as(on, VIEWER, "DELETE", f"/tasks/{theirs}")
        assert r.status_code == 403, r.text
        assert r.json()["detail"] == _a().TASK_DELETE_REFUSED_MEMBERS
        r = await _as(on, VIEWER, "POST", "/tasks/bulk",
                      {"task_ids": [theirs, mine], "action": "delete"})
        out = r.json()
        assert [x["task_id"] for x in out["results"]] == [mine], out
        assert out["failed"][0]["reason"] == _a().TASK_DELETE_REFUSED_MEMBERS
        r = await _as(on, VIEWER, "POST", f"/nodes/{t.top}/statuses", {"name": "No"})
        assert r.status_code == 403 and r.json()["detail"] == _a().STATUS_EDIT_REFUSED

    async def test_a_member_changes_the_status_columns(self, on):
        t = _tree(on)
        for n, who in enumerate((MEMBER, GROUPIE, PADMIN, LEAD, ORGADMIN)):
            r = await _as(on, who, "POST", f"/nodes/{t.sub}/statuses",
                          {"name": f"Lane {n}", "category": "todo"})
            assert r.status_code == 201, (who, r.text)
            lane = r.json()["id"]
            r = await _as(on, who, "PATCH", f"/statuses/{lane}", {"name": f"L {n}"})
            assert r.status_code == 200, (who, r.text)
            r = await _as(on, who, "DELETE", f"/statuses/{lane}")
            assert r.status_code == 200, (who, r.text)
            read = (await _as(on, who, "GET", f"/nodes/{t.sub}/status-set")).json()
            assert read["may_edit"] and read["may_switch"] and not read["edit_refusal"]

    async def test_the_owner_of_the_set_decides(self, on):
        """SUBBER is a member of the sub-project. The space owns the lanes."""
        t = _tree(on)
        r = await _as(on, SUBBER, "POST", f"/nodes/{t.sub}/statuses", {"name": "No"})
        assert r.status_code == 403 and r.json()["detail"] == _a().STATUS_EDIT_REFUSED
        read = (await _as(on, SUBBER, "GET", f"/nodes/{t.sub}/status-set")).json()
        assert (read["may_edit"], read["may_switch"]) == (False, True)
        # An id in capitals names the same project, so the answer is the same.
        read = (await _as(on, SUBBER, "GET", f"/nodes/{t.sub.upper()}/status-set")).json()
        assert (read["may_edit"], read["may_switch"]) == (False, True)
        assert read["edit_refusal"] == _a().STATUS_EDIT_REFUSED
        r = await _as(on, SUBBER, "POST", f"/nodes/{t.sub.upper()}/status-set", {"mode": "own"})
        assert r.status_code == 200, r.text
        r = await _as(on, SUBBER, "POST", f"/nodes/{t.sub}/statuses", {"name": "Mine"})
        assert r.status_code == 201, r.text
        r = await _as(on, SUBBER, "POST", f"/nodes/{t.sub}/status-set", {"mode": "inherit"})
        assert r.status_code == 200, r.text
        r = await _as(on, SUBBER, "POST", f"/nodes/{t.top}/status-set", {"mode": "own"})
        assert r.status_code == 403, r.text

    async def test_a_copy_of_a_hidden_set_is_a_404(self, on):
        t = _tree(on)
        hidden = on.seeder.project("Hidden")
        on.seeder.status(hidden, "Secret lane", "todo", 0)
        for path in ("status-set", "status-set/preview"):
            r = await _as(on, MEMBER, "POST", f"/nodes/{t.sub}/{path}",
                          {"mode": "own", "copy_from": hidden})
            assert r.status_code == 404 and "Secret" not in r.text, r.text

    async def test_the_archive_is_for_a_project_admin(self, on):
        t = _tree(on)
        for who in (VIEWER, MEMBER, SUBBER):
            r = await _as(on, who, "POST", f"/nodes/{t.sub}/archive")
            assert r.status_code == 403, (who, r.text)
            assert r.json()["detail"] == _a().PROJECT_ARCHIVE_REFUSED
        for who in (PADMIN, LEAD, ORGADMIN):
            r = await _as(on, who, "POST", f"/nodes/{t.sub}/archive")
            assert r.status_code == 200, (who, r.text)
            r = await _as(on, MEMBER, "POST", f"/nodes/{t.sub}/unarchive")
            assert r.status_code == 403, r.text
            r = await _as(on, who, "POST", f"/nodes/{t.sub}/unarchive")
            assert r.status_code == 200, (who, r.text)
        mine = _sub(on, "Mine", t.top, MEMBER)
        r = await _as(on, MEMBER, "POST", f"/nodes/{mine}/archive")
        assert r.status_code == 200, "the creator files their own sub-project: " + r.text

    async def test_a_template_brings_its_statuses_for_a_member_only(self, on):
        from gateway.routes.projects import templates

        t = _tree(on)
        plan = SimpleNamespace(statuses=[
            SimpleNamespace(name="Draft", category="todo", color=None, position=0),
            SimpleNamespace(name="Shipped", category="done", color=None, position=1)])
        for who, owns in ((VIEWER, False), (MEMBER, True), (GROUPIE, True), (PADMIN, True)):
            new = _sub(on, f"From {who}", t.top)

            user = SimpleNamespace(email=who, organization_id=on.org,
                                   has_permission=lambda _p: False)

            async def fill(db, user=user, new=new):
                return await templates._apply_statuses(db, user, new, plan)

            assert (await _bound(on, fill))[1] is owns, who

    async def test_a_project_admin_turns_a_folder_into_a_project(self, on):
        t = _tree(on)
        folder = _sub(on, "Folder", t.top)
        on.seeder.one("UPDATE pm_projects SET kind = 'folder' WHERE id = CAST(:p AS uuid)"
                      " RETURNING id", p=folder)
        for who, code in ((VIEWER, 403), (MEMBER, 403), (PADMIN, 200)):
            r = await _as(on, who, "POST", f"/nodes/{folder}/convert", {"to": "project"})
            assert r.status_code == code, (who, r.text)

    async def test_a_project_admin_moves_leads_and_deletes_the_project(self, on):
        t = _tree(on)
        r = await _as(on, MEMBER, "DELETE", f"/nodes/{t.sub}")
        assert r.status_code == 403
        assert r.json()["detail"] == _a().PROJECT_DELETE_REFUSED_MEMBERS
        r = await _as(on, MEMBER, "PATCH", f"/nodes/{t.sub}", {"lead": MEMBER})
        assert r.status_code == 403
        assert r.json()["detail"] == _a().LEAD_WRITE_REFUSED_MEMBERS
        r = await _as(on, MEMBER, "POST", f"/nodes/{t.sub}/move", {"parent_project_id": None})
        assert r.status_code == 403, r.text
        assert r.json()["detail"] == _a().PROJECT_MOVE_REFUSED_MEMBERS
        r = await _as(on, PADMIN, "DELETE", f"/nodes/{t.sub}")
        assert r.status_code == 200, r.text


@_DB_GATE
class TestTheGrants:
    async def test_a_project_admin_adds_a_person_and_sets_the_role(self, on):
        t = _tree(on)
        path = f"/nodes/{t.top}/grants"
        for who in (VIEWER, MEMBER):
            r = await _as(on, who, "POST", path, {"subject": VIEWER, "role": "admin"})
            assert r.status_code == 403, r.text
            assert r.json()["detail"] == _a().GRANT_WRITE_REFUSED_MEMBERS
        r = await _as(on, PADMIN, "POST", path, {"subject": VIEWER, "role": "admin"})
        assert r.status_code == 201 and r.json()["role"] == "admin", r.text
        # No role keeps the stored one.
        r = await _as(on, PADMIN, "POST", path, {"subject": VIEWER})
        assert r.json()["role"] == "admin", r.text
        r = await _as(on, VIEWER, "POST", path, {"subject": VIEWER, "role": "member"})
        assert r.status_code == 201 and _rows(on, t.top)[VIEWER] == "member", r.text
        read = (await _as(on, MEMBER, "GET", path)).json()
        assert [x["address"] for x in read["admins"]] == sorted([LEAD, PADMIN])
        assert {x["subject"]: x["role"] for x in read["rows"]}[PADMIN] == "admin"

    async def test_a_bad_role_is_a_422(self, on):
        t = _tree(on)
        path = f"/nodes/{t.top}/grants"
        for body in ({"subject": "org", "role": "admin"}, {"subject": VIEWER, "role": "boss"}):
            r = await _as(on, PADMIN, "POST", path, body)
            assert r.status_code == 422, r.text
        assert _rows(on, t.top)["org"] is None

    async def test_a_group_with_the_role_is_a_project_admin(self, on):
        t = _tree(on)
        path = f"/nodes/{t.top}/grants"
        r = await _as(on, GROUPIE, "POST", path, {"subject": VIEWER})
        assert r.status_code == 403, r.text
        r = await _as(on, PADMIN, "POST", path, {"subject": "group:crew", "role": "admin"})
        assert r.status_code == 201, r.text
        r = await _as(on, GROUPIE, "POST", f"/nodes/{t.sub}/grants", {"subject": VIEWER})
        assert r.status_code == 201, r.text

    async def test_the_last_project_admin_stays(self, on):
        """The lead has no grant here, so the lead does not count (rule 8)."""
        t = _tree(on)
        path = f"/nodes/{t.top}/grants"
        r = await _as(on, PADMIN, "DELETE", f"{path}/{t.grants[PADMIN]}")
        assert r.status_code == 409 and r.json()["detail"] == _a().LAST_ADMIN_REFUSED, r.text
        r = await _as(on, PADMIN, "POST", path, {"subject": PADMIN, "role": "member"})
        assert r.status_code == 409, r.text
        assert _rows(on, t.top)[PADMIN] == "admin", "the refusal rolled the write back"
        r = await _as(on, PADMIN, "POST", path, {"subject": MEMBER, "role": "admin"})
        assert r.status_code == 201, r.text
        r = await _as(on, PADMIN, "DELETE", f"{path}/{t.grants[PADMIN]}")
        assert r.status_code == 200, r.text
        r = await _as(on, ORGADMIN, "DELETE", f"{path}/{t.grants[MEMBER]}")
        assert r.status_code == 200, "an org admin may: " + r.text

    async def test_two_admins_who_leave_together_keep_one(self, on):
        """Each one reads the other as still there, unless a lock orders them."""
        for _ in range(4):
            t = _tree(on)
            second = _grant(on, t.top, VIEWER, "admin")
            path = f"/nodes/{t.top}/grants"
            got = await asyncio.gather(
                _as(on, PADMIN, "DELETE", f"{path}/{t.grants[PADMIN]}"),
                _as(on, VIEWER, "DELETE", f"{path}/{second}"))
            codes = sorted(r.status_code for r in got)
            assert codes == [200, 409], [r.text for r in got]
            assert list(_rows(on, t.top).values()).count("admin") == 1

    async def test_who_counts_as_a_project_admin(self, on):
        """An admin above counts, a group admin counts, an inactive one does not."""
        t = _tree(on)
        assert await self._admins(on, t.sub) == [PADMIN]
        assert await self._admins(on, t.sub, granted_only=False) == sorted([LEAD, PADMIN])
        on.seeder.one("UPDATE pm_project_grants SET role = 'admin' WHERE id ="
                      " CAST(:g AS uuid) RETURNING id", g=t.grants["crew"])
        assert await self._admins(on, t.sub) == sorted([GROUPIE, PADMIN])
        self._status(on, "suspended", PADMIN, GROUPIE)
        try:
            assert await self._admins(on, t.sub) == []
        finally:
            self._status(on, "active", PADMIN, GROUPIE)

    @staticmethod
    def _status(world, status: str, *people: str) -> None:
        with world.admin.begin() as c:
            c.execute(text("UPDATE app_user SET status = :s WHERE email = ANY(:e)"),
                      {"s": status, "e": list(people)})

    @staticmethod
    async def _admins(world, project: str, granted_only: bool = True) -> list[str]:
        return await _bound(world, lambda db: _a().project_admins(
            db, world.org, project, granted_only=granted_only))

    async def test_a_new_lead_can_open_the_project(self, on):
        t = _tree(on)
        on.seeder.one("DELETE FROM pm_project_grants WHERE id = CAST(:g AS uuid)"
                      " RETURNING id", g=t.grants["org"])
        r = await _as(on, VIEWER, "GET", f"/nodes/{t.sub}")
        assert r.status_code == 404, r.text
        r = await _as(on, PADMIN, "PATCH", f"/nodes/{t.sub}", {"lead": VIEWER})
        assert r.status_code == 200, r.text
        assert _rows(on, t.sub)[VIEWER] == "admin"
        r = await _as(on, VIEWER, "GET", f"/nodes/{t.sub}")
        assert r.status_code == 200 and r.json()["can_write_grants"] is True, r.text
        # A name that is no active member of the organization gets no grant.
        r = await _as(on, PADMIN, "PATCH", f"/nodes/{t.sub}", {"lead": "gone@mcpwrites.test"})
        assert r.status_code == 200 and "gone@mcpwrites.test" not in _rows(on, t.sub), r.text

    def test_the_checks_of_the_table(self, world):
        t = _tree(world)
        for subject, role in ((VIEWER, "boss"), ("org2", "Admin")):
            with pytest.raises(IntegrityError):
                _grant(world, t.top, subject, role)
        with pytest.raises(IntegrityError):
            _grant(world, t.sub, "org", "admin")


@_DB_GATE
class TestTheEdges:
    async def test_a_stray_grant_on_a_personal_tree_gives_no_right(self, on):
        root = on.seeder.project("Personal")
        on.seeder.status(root, "To do", "todo", 0)
        on.seeder.one("UPDATE pm_projects SET personal_owner = :o, created_by = :o"
                      " WHERE id = CAST(:p AS uuid) RETURNING id", o=OWNER_P, p=root)
        area = _sub(on, "Area", root, OWNER_P, personal_owner=OWNER_P)
        for node in (root, area):
            _grant(on, node, OWNER_P)
            _grant(on, node, PADMIN, "admin")
            _grant(on, node, "group:crew", "admin")
        for who in (PADMIN, GROUPIE):
            reach = await self._reach(on, who)
            assert not {root, area} & (reach.member | reach.admin), who
        reach = await self._reach(on, OWNER_P)
        assert {root, area} <= reach.member and not {root, area} & reach.admin
        r = await _as(on, OWNER_P, "POST", f"/nodes/{area}/archive")
        assert r.status_code == 200, r.text

    async def test_the_walk_down_stops_and_an_inactive_person_has_no_group(self, on):
        """The top is open. A personal node and a sealed node below it are not."""
        t = _tree(on)
        private = _sub(on, "Private", t.top, OWNER_P, personal_owner=OWNER_P)
        sealed = _sub(on, "Sealed", t.top)
        on.seeder.one("UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:p AS uuid)"
                      " RETURNING id", p=sealed)
        for who in (PADMIN, GROUPIE):
            reach = await self._reach(on, who)
            assert {t.top, t.sub} <= reach.member, who
            assert not {private, sealed} & (reach.member | reach.admin), who
        TestTheGrants._status(on, "suspended", GROUPIE)
        try:
            assert not {t.top, t.sub} & (await self._reach(on, GROUPIE)).member
        finally:
            TestTheGrants._status(on, "active", GROUPIE)

    async def test_the_member_read_drops_a_sealed_tree_and_another_org(self, on):
        """Read as the owner role too, which bypasses RLS: the SQL's own tenant
        line must hold with no help."""
        sealed = _tree(on)
        on.seeder.one("UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:p AS uuid)"
                      " RETURNING id", p=sealed.top)
        with on.admin.begin() as c:
            other = str(uuid.uuid4())
            c.execute(text("INSERT INTO organization (id, slug, display_name) VALUES"
                           " (:i, :s, 'other')"), {"i": other, "s": f"o{other[:8]}"})
        b = w._Seeder(on.admin, other)
        theirs = b.project("Theirs")
        b.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
              " organization_id, role) VALUES (CAST(:p AS uuid), :s, :s, CAST(:o AS uuid),"
              " 'admin') RETURNING id", p=theirs, s=PADMIN, o=other)
        reach = await self._reach(on, PADMIN)
        assert not {sealed.top, sealed.sub, theirs} & (reach.member | reach.admin)
        with on.admin.begin() as c:
            rows = {str(r.id) for r in c.execute(
                text(_a().MEMBER_PROJECTS_SQL), {"me": PADMIN, "org": on.org})}
        assert not {sealed.top, sealed.sub, theirs} & rows

    @staticmethod
    async def _reach(world, who: str) -> Any:
        user = SimpleNamespace(email=who, organization_id=world.org,
                               has_permission=lambda _p: False)
        return await _bound(world, lambda db: _a().project_reach(db, user))


@_DB_GATE
class TestFlagOff:
    async def test_flag_off_a_role_changes_nothing(self, off):
        t = _tree(off)
        a = _a()
        task = _task(off, t, t.sub)
        for who in (MEMBER, PADMIN, GROUPIE):
            r = await _as(off, who, "DELETE", f"/tasks/{task}")
            assert r.status_code == 403 and r.json()["detail"] == a.TASK_DELETE_REFUSED
            r = await _as(off, who, "POST", f"/nodes/{t.top}/statuses", {"name": "No"})
            assert r.status_code == 403 and r.json()["detail"] == a.SETTINGS_REFUSAL
            r = await _as(off, who, "POST", f"/nodes/{t.top}/grants", {"subject": VIEWER})
            assert r.status_code == 403 and r.json()["detail"] == a.GRANT_WRITE_REFUSED
            r = await _as(off, who, "DELETE", f"/nodes/{t.sub}")
            assert r.status_code == 403 and r.json()["detail"] == a.PROJECT_DELETE_REFUSED
        # A lead does not change a status set, and a hidden project says 403.
        r = await _as(off, LEAD, "POST", f"/nodes/{t.top}/statuses", {"name": "No"})
        assert r.status_code == 403, r.text
        r = await _as(off, VIEWER, "POST", f"/nodes/{uuid.uuid4()}/statuses", {"name": "No"})
        assert r.status_code == 403, r.text
        # A view archives and restores, as before.
        for act in ("archive", "unarchive"):
            r = await _as(off, VIEWER, "POST", f"/nodes/{t.sub}/{act}")
            assert r.status_code == 200, r.text
        # The body's role is not read, and the answers have the keys of before.
        r = await _as(off, LEAD, "POST", f"/nodes/{t.top}/grants",
                      {"subject": VIEWER, "role": "admin"})
        assert r.status_code == 201 and _rows(off, t.top)[VIEWER] is None, r.text
        assert "role" not in r.json()
        read = (await _as(off, LEAD, "GET", f"/nodes/{t.top}/grants")).json()
        assert "admins" not in read and not [x for x in read["rows"] if "role" in x]
        assert "may_switch" not in (
            await _as(off, LEAD, "GET", f"/nodes/{t.top}/status-set")).json()
        r = await _as(off, LEAD, "PATCH", f"/nodes/{t.sub}", {"lead": VIEWER})
        assert r.status_code == 200 and VIEWER not in _rows(off, t.sub), r.text

    async def test_the_flag_names_one_organization(self, live_app, monkeypatch):
        _flag(monkeypatch, str(uuid.uuid4()))
        t = _tree(live_app)
        r = await _as(live_app, MEMBER, "DELETE", f"/tasks/{_task(live_app, t, t.sub)}")
        assert r.status_code == 403 and r.json()["detail"] == _a().TASK_DELETE_REFUSED, r.text
