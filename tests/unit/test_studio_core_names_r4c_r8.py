"""WS-STU REL-R4c-1: the names of a task and a person, through the real door, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/REL-R4c.md`` (row R4c-1). Code:
``invoke._relation_names`` collects the ids of a relation to a bare ``task``
or ``person`` that is no declared object, and ``invoke._core_names`` reads
their titles through ``retrieval.sources.REGISTRY["tasks"].open_refs`` and
``REGISTRY["people"].open_refs`` after the door session closes. The hermetic
half is ``test_studio_core_names.py``. The CRM half is
``test_studio_core_names_r8.py``.

The real handler and the real open readers of Projects and People run on a
phase-4 promoted scratch database, as the non-privileged app role, so FORCE
RLS binds each statement. Two organizations.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_core_names_r4c_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.

**The world.** Org A holds these tasks:

* ``team``: in a team project with an ``org`` grant.
* ``group``: in a project with a ``group:`` grant. Gia is in the group, and
  Ned is not.
* ``personal``: in the personal project of Xavi. Yul and the admin Ada
  (``data:org:read``) may not read it.
* ``sealed``: in a sealed tree (D63), with an ``org`` grant.
* ``archived`` and ``triage``: in the team project.

Org A also holds an active person (with a preferred name) and an alumni
person. Org B holds a task and an active person. Owen owns a Studio app in
org A. Its object ``visit`` has a ``many`` relation to ``task`` and one to
``person``, and declares no object ``task`` or ``person``. Record ``all``
names each task and person above, a missing id of each kind and an id that is
no UUID. Each member except Owen reads the app through an install, so each
reads by the rights of the viewer, never of the author.

**The mutations (R7).** Each was run on 2026-12-02. Each but M6 turned a
test here red.

* M1. ``_core_by_source``: send a task ref to the CRM source. 11 tests go red.
* M2. ``_core_names``: ask the sources with ``asyncio.gather``.
  ``test_r8_the_door_holds_no_pool_connection_during_the_reads`` goes red.
* M3. ``_run_executor``: call ``_core_names`` inside the session block. The
  same test goes red.
* M4. ``_core_read``: catch only ``TimeoutError``, or stop at the first
  failure. ``test_r8_a_task_read_error_keeps_the_person_names_and_the_page_answers_200``
  goes red.
* M5. ``_core_names``: read with every right and no agent scope, in place of
  the caller. Seven tests go red: three viewers, the member with no feature,
  and the three agents.
* M6. ``directory.OPEN_PEOPLE_SQL``: drop the bound tenant. The suite stays
  green, because FORCE RLS still binds the read. The two layers each hold the
  org, so one alone turns no test red.
* M7. ``directory.OPEN_PEOPLE_SQL``: drop ``status = 'active'``. Nine tests go
  red, because the alumni person gets a name.
* M8. ``Source.reaches`` and the two open readers: drop the feature gate.
  ``test_r8_a_member_without_the_features_gets_the_same_null_and_reads_no_record``
  goes red.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_auth.roles import AgentScope
from acb_common import get_settings
from acb_common.db import bind_tenant, get_engine, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway.package_host import viewer as host_viewer
from gateway.retrieval import sources
from gateway.routes.studio import invoke
from gateway.studio import objects_store, packages_store
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
DOMAIN = f"r4c-{TAG}.test"
OWEN = f"owen@{DOMAIN}"
ADA = f"ada@{DOMAIN}"
GIA = f"gia@{DOMAIN}"
NED = f"ned@{DOMAIN}"
XAVI = f"xavi@{DOMAIN}"
YUL = f"yul@{DOMAIN}"
NOFE = f"nofe@{DOMAIN}"
BEA = f"bea@{DOMAIN}"
GROUP = f"r4c-{TAG}"
TASKS = ("team", "group", "personal", "sealed", "archived", "triage")
#: The rights of a member who may read Projects and People.
BOTH = ("feature:projects", "feature:people")

FIELDS: list[dict[str, Any]] = [
    {"key": "title", "type": "text"},
    {"key": "jobs", "type": "relation", "to": "task", "many": True},
    {"key": "folks", "type": "relation", "to": "person", "many": True},
]


def _manifest(mid: str) -> dict[str, Any]:
    return {"studio": 1, "id": mid, "name": "Visits", "purpose": "Visits with the team.",
            "objects": [{"name": "visit", "fields": FIELDS}],
            "actions": [{"id": "peek", "uses": "object:visit.get"},
                        {"id": "find", "uses": "object:visit.list"}]}


class _Seeder:
    """Admin writes, each with the tenant GUC set."""

    def __init__(self, engine: Any, org: str) -> None:
        self.engine, self.org, self.number = engine, org, 0

    def one(self, sql: str, **params: Any) -> Any:
        with self.engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": self.org})
            row = c.execute(text(sql), params).first()
        return row[0] if row is not None else None

    def user(self, email: str) -> str:
        return str(self.one(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id",
            e=email, o=self.org))

    def project(self, name: str, *, grant: str | None = None, personal: str | None = None,
                sealed: bool = False) -> str:
        pid = str(self.one(
            "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
            " timezone, owns_statuses, personal_owner, sealed_at) VALUES (:n, 'active',"
            " 'manual', :a, CAST(:o AS uuid), 'Asia/Kolkata', true, :po,"
            " CASE WHEN :sealed THEN now() END) RETURNING id",
            n=f"{name} {TAG}", a=personal or OWEN, o=self.org, po=personal, sealed=sealed))
        if grant:
            self.one(
                "INSERT INTO pm_project_grants (project_id, subject, created_by,"
                " organization_id) VALUES (CAST(:p AS uuid), :s, 'seed', CAST(:o AS uuid))"
                " RETURNING project_id", p=pid, s=grant, o=self.org)
        return pid

    def status(self, project: str, category: str) -> str:
        return str(self.one(
            "INSERT INTO pm_task_statuses (project_id, name, color, position, category,"
            " organization_id) VALUES (CAST(:p AS uuid), :n, 'gray', :pos, :c,"
            " CAST(:o AS uuid)) RETURNING id",
            p=project, n=category.title(), pos=0 if category == "todo" else 1, c=category,
            o=self.org))

    def task(self, project: str, status: str, title: str, *, archived: bool = False) -> str:
        self.number += 1
        return str(self.one(
            "INSERT INTO pm_tasks (title, project_id, root_project_id, status_id, created_by,"
            " organization_id, task_number, archived_at) VALUES (:t, CAST(:p AS uuid),"
            " CAST(:p AS uuid), CAST(:s AS uuid), :a, CAST(:o AS uuid), :n,"
            " CASE WHEN :arch THEN now() END) RETURNING id",
            t=title, p=project, s=status, a=OWEN, o=self.org, n=self.number, arch=archived))

    def person(self, name: str, status: str, preferred: str | None = None) -> str:
        return str(self.one(
            "INSERT INTO people (name, preferred_name, email, status, source, organization_id)"
            " VALUES (:n, :pn, :e, :st, :s, CAST(:o AS uuid)) RETURNING id",
            n=name, pn=preferred, e=f"{name.split()[0].lower()}.{TAG}@people.test", st=status,
            s=f"r4c-{TAG}", o=self.org))


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811
    """The tasks, the people and the members of org A and org B."""
    p = promoted
    a, b = _Seeder(p.admin_engine, p.org_a), _Seeder(p.admin_engine, p.org_b)
    for email in (OWEN, ADA, GIA, NED, XAVI, YUL, NOFE):
        a.user(email)
    b.user(BEA)
    group = a.one("INSERT INTO org_group (organization_id, slug, display_name)"
                  " VALUES (CAST(:o AS uuid), :s, :s) RETURNING id", o=p.org_a, s=GROUP)
    a.one("INSERT INTO org_group_member (group_id, user_id) SELECT CAST(:g AS uuid), id"
          " FROM app_user WHERE email = :e RETURNING user_id", g=str(group), e=GIA)
    team = a.project("Team", grant="org")
    todo = a.status(team, "todo")
    parked = a.status(team, "triage")
    proj = {"group": a.project("Group", grant=f"group:{GROUP}"),
            "personal": a.project("Xavi personal", grant=XAVI, personal=XAVI),
            "sealed": a.project("Sealed", grant="org", sealed=True)}
    t: dict[str, str] = {
        "team": a.task(team, todo, f"Team task {TAG}"),
        "archived": a.task(team, todo, f"Archived task {TAG}", archived=True),
        "triage": a.task(team, parked, f"Triage task {TAG}"),
    }
    for key, pid in proj.items():
        t[key] = a.task(pid, a.status(pid, "todo"), f"{key.title()} task {TAG}")
    team_b = b.project("Team B", grant="org")
    t["org_b"] = b.task(team_b, b.status(team_b, "todo"), f"Org B task {TAG}")
    people = {"active": a.person(f"Meera Iyer {TAG}", "active", preferred=f"Meera {TAG}"),
              "alumni": a.person(f"Ravi Old {TAG}", "alumni"),
              "org_b": b.person(f"Bea Other {TAG}", "active")}
    return SimpleNamespace(p=p, a=p.org_a, b=p.org_b, t=t, people=people,
                           missing_task=str(uuid.uuid4()), missing_person=str(uuid.uuid4()))


@pytest.fixture
async def world(seeded, monkeypatch):
    """The app of Owen, with one record, and the install that every other
    member reads it through."""
    w = seeded
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "studio_core_names_orgs", "*", raising=False)
    w.mid = f"r4c-{TAG}-{uuid.uuid4().hex[:6]}"
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        async with tenant_session(w.a) as db:
            w.pkg = (await packages_store.create_package(db, OWEN, _manifest(w.mid))).id
            obj = await objects_store.define_object(db, OWEN, package_id=w.pkg, name="visit",
                                                    fields=FIELDS)
            assert obj is not None
            rec = await objects_store.create_record(db, OWEN, obj.id, {
                "title": "All",
                "jobs": [{"id": i} for i in (*[w.t[k] for k in TASKS], w.t["org_b"],
                                             w.missing_task, "not-a-uuid")],
                "folks": [{"id": i} for i in (*w.people.values(), w.missing_person, "nobody")],
            }, package_id=w.pkg, viewer=Viewer(OWEN))
            assert rec is not None
            w.rec = rec.id
        async with tenant_session(w.a) as db:
            assert await packages_store.publish_version(db, OWEN, w.pkg, "v1", catalog={})

    async def installed(db: Any, *, viewer: str, app_id: str) -> Any:
        if app_id != w.pkg:
            return None
        return host_viewer.InstalledApp(id=app_id, version=1, manifest=_manifest(w.mid))

    monkeypatch.setattr(invoke, "package_host_allowed", lambda org: True)
    monkeypatch.setattr(invoke._viewer, "installed_app", installed)
    yield w
    with w.p.admin_engine.begin() as c:
        for sql in ("DELETE FROM app_audit WHERE app_id = CAST(:i AS uuid)",
                    "DELETE FROM studio_objects WHERE package_id = CAST(:i AS uuid)",
                    "DELETE FROM app_versions WHERE app_id = CAST(:i AS uuid)",
                    "DELETE FROM apps WHERE id = CAST(:i AS uuid)"):
            c.execute(text(sql), {"i": w.pkg})


def _member(email: str, org: str, *perms: str, **kw: Any) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:studio", *perms]), **kw)


class _Request:
    """The one part of a request that the door reads: the body stream."""

    def __init__(self, payload: Any) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/apps/x/actions/y")
        self.query_params: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


async def _door(w: Any, user: UserContext, action: str = "peek") -> tuple[int, Any]:
    payload = {"id": w.rec} if action == "peek" else {}

    async def go() -> tuple[int, Any]:
        token = bind_tenant(user.organization_id)
        try:
            return 200, await invoke.invoke_action(w.pkg, action, request=_Request(payload),
                                                   user=user)
        except HTTPException as exc:
            return exc.status_code, exc.detail
        finally:
            release_tenant(token)

    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        return await go()


def _ids(w: Any) -> list[str]:
    return [*[w.t[k] for k in TASKS], w.t["org_b"], w.missing_task, "not-a-uuid",
            *w.people.values(), w.missing_person, "nobody"]


def _want(w: Any, tasks: tuple[str, ...] = (), person: bool = False) -> dict[str, str | None]:
    """The names that a reader gets: the title of each task of *tasks*, the
    preferred name of the active person when *person*, and the same null for
    every other id."""
    want: dict[str, str | None] = dict.fromkeys(_ids(w))
    for key in tasks:
        want[w.t[key]] = f"{key.title()} task {TAG}"
    if person:
        want[w.people["active"]] = f"Meera {TAG}"
    return want


async def _names(w: Any, user: UserContext) -> dict[str, Any]:
    status, body = await _door(w, user)
    assert status == 200, body
    return body["names"]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_studio_core_names_r4c_r8.py" in r8_lists.must_run()


async def test_r8_the_owner_reads_by_the_owner_rights_in_a_get_and_a_list(world) -> None:
    """Owen holds ``data:org:read``: the team and the group task, never the
    personal task of Xavi, the sealed tree, an archived or a triage task."""
    owner = _member(OWEN, world.a, *BOTH, "data:org:read")
    got = await _names(world, owner)
    assert got == _want(world, ("team", "group"), person=True)
    status, listed = await _door(world, owner, "find")
    assert status == 200 and listed["names"] == got
    # No email, and nothing of org B, reaches the answer.
    blob = json.dumps(listed, default=str)
    assert "@people.test" not in blob and "Org B" not in blob and "Bea Other" not in blob
    assert f"Ravi Old {TAG}" not in blob


@pytest.mark.parametrize(("email", "perms", "tasks"), [
    (ADA, ("data:org:read",), ("team", "group")),
    (GIA, (), ("team", "group")),
    (NED, (), ("team",)),
    (XAVI, (), ("team", "personal")),
    (YUL, (), ("team",)),
], ids=["admin", "in_group", "outside_group", "personal_owner", "other_member"])
async def test_r8_each_viewer_reads_by_the_viewer_rights(world, email, perms, tasks) -> None:
    """Each member reads the app of Owen through the install. The answer
    follows the visibility of Projects for that member: the group grant, the
    personal space (also for ``data:org:read``) and the seal."""
    got = await _names(world, _member(email, world.a, *BOTH, *perms))
    assert got == _want(world, tasks, person=True)


async def test_r8_a_member_without_the_features_gets_the_same_null_and_reads_no_record(
        world, monkeypatch) -> None:
    from gateway.routes.people import directory
    from gateway.routes.projects import search

    ran: list[str] = []
    real_tasks, real_people = search.open_tasks, directory.open_people

    async def tasks_spy(user: Any, ids: Any) -> Any:
        ran.append("tasks")
        return await real_tasks(user, ids)

    async def people_spy(user: Any, ids: Any) -> Any:
        ran.append("people")
        return await real_people(user, ids)

    monkeypatch.setattr(search, "open_tasks", tasks_spy)
    monkeypatch.setattr(directory, "open_people", people_spy)
    assert await _names(world, _member(NOFE, world.a)) == _want(world)
    assert ran == []
    # Each feature opens its own reader only.
    assert await _names(world, _member(NOFE, world.a, "feature:people")) == \
        _want(world, person=True)
    assert await _names(world, _member(NOFE, world.a, "feature:projects")) == \
        _want(world, ("team",))
    assert ran == ["people", "tasks"]


@pytest.mark.parametrize(("scopes", "personal", "tasks"), [
    (("projects:read",), False, ("team",)),
    (("projects:read",), True, ("team", "personal")),
    (("crm:read", "knowledge:read"), True, ()),
], ids=["projects_read", "projects_read_personal", "no_projects_read"])
async def test_r8_an_outside_agent_gets_no_person_name_and_tasks_by_its_scope(
        world, scopes, personal, tasks) -> None:
    """No agent scope opens People, so no outside agent gets a person name.
    Without ``projects:read`` it gets no task name. With
    ``include_personal`` off it gets no personal task of its member."""
    agent = AgentScope(connection_id="c1", scopes=scopes, include_personal=personal)
    user = _member(XAVI, world.a, *BOTH, agent=agent)
    assert await _names(world, user) == _want(world, tasks)


async def test_r8_a_member_of_org_b_never_reads_the_app_or_a_name(world, monkeypatch) -> None:
    monkeypatch.setattr(invoke, "package_host_allowed", lambda org: False)
    status, _ = await _door(world, _member(BEA, world.b, *BOTH, "data:org:read"))
    assert status == 404


async def test_r8_flag_off_the_answer_equals_main(world, monkeypatch) -> None:
    """With the flag off, no core reader runs. A bare ``task`` or ``person``
    that is no declared object answers null, as main does."""
    monkeypatch.setattr(get_settings(), "studio_core_names_orgs", "", raising=False)
    calls: list[Any] = []

    async def spy(self: Any, user: Any, refs: list[str]) -> Any:
        calls.append(refs)
        return []

    monkeypatch.setattr(sources.Source, "open_refs", spy)
    got = await _names(world, _member(OWEN, world.a, *BOTH, "data:org:read"))
    assert got == _want(world) and calls == []


async def test_r8_the_door_holds_no_pool_connection_during_the_reads(world, monkeypatch) -> None:
    """Each source runs after the door session closes, one after the other."""
    held: list[tuple[str, int]] = []
    real = sources.Source.open_refs

    async def spy(self: Any, user: Any, refs: list[str]) -> Any:
        held.append((self.key, get_engine().pool.checkedout()))
        return await real(self, user, refs)

    monkeypatch.setattr(sources.Source, "open_refs", spy)
    got = await _names(world, _member(GIA, world.a, *BOTH))
    assert got == _want(world, ("team", "group"), person=True)
    assert held == [("tasks", 0), ("people", 0)]


async def test_r8_a_task_read_error_keeps_the_person_names_and_the_page_answers_200(
        world, monkeypatch) -> None:
    from gateway.routes.projects import search

    async def broken(user: Any, ids: Any) -> Any:
        async with tenant_session() as db:
            await db.execute(text("SELECT 1 / 0"))  # SQLSTATE 22012, a DataError

    monkeypatch.setattr(search, "open_tasks", broken)
    status, body = await _door(world, _member(GIA, world.a, *BOTH))
    assert status == 200 and body["record"]["id"] == world.rec
    assert body["names"] == _want(world, person=True)


async def test_r8_a_read_past_the_budget_gives_null_and_the_page_answers_200(
        world, monkeypatch) -> None:
    from gateway.routes.projects import search

    monkeypatch.setattr(invoke, "RELATION_NAMES_BUDGET_S", 0.2)

    async def slow(user: Any, ids: Any) -> Any:
        async with tenant_session() as db:
            await db.execute(text("SELECT pg_sleep(3)"))
        return []

    monkeypatch.setattr(search, "open_tasks", slow)
    status, body = await _door(world, _member(GIA, world.a, *BOTH))
    assert status == 200 and body["names"] == _want(world)


def test_r8_suite_is_async_safe() -> None:
    """The suite uses pytest-asyncio auto mode, as ``test_find_related_r8.py`` does."""
    assert asyncio.iscoroutinefunction(test_r8_flag_off_the_answer_equals_main)
    assert dataclasses.is_dataclass(AgentScope)
