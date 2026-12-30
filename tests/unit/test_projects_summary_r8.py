"""AH-2 (task 5129) — the project rows of ``GET /projects/summary`` (R8).

Spec: ``navigation_shell.md`` §4.6.7 (the Projects Home). The route keeps
every key and value it had, and adds ``project_rows``: one row for each
project of the visible forest, rolled up over its subtree.

**R8.** Each test runs the REAL route as a NON-privileged role on a
phase-4-promoted catalog of its own, so FORCE RLS binds every read. The
statements are the route's own: the grouped count read and the one
``DISTINCT ON`` read of ``rollup.latest_update_heads``.

Org A holds a space SPACE (an ``org`` grant) with:

* ALPHA, a project, with a subproject SUB and an ARCHIVED subproject;
* a folder FOLDER, with the project BETA in it (generation 2 through it);
* an ARCHIVED project GONE.

OWNER_B has a personal tree. A LEAVER has a SEALED personal tree. Each task
there is assigned to MEMBER and to READER (``data:org:read``). Org B holds
one project with an overdue task and an update.

Org C (review of PR 3668) holds a space that GRANTEE cannot see. GRANTEE
sees one project in it through a grant on that project alone, one
subproject under a hidden project, and one project under an archived space.
Only the first gets a row. C_READER (``data:org:read``) sees the space.

Mutations, one per rule. Each one fails a test here:

* M1 (the forest). Key the rows on the count rows, not on
  ``portfolio_projects``: the personal and sealed tasks then count.
  ``test_no_personal_or_sealed_task_counts``.
* M2 (archived). Drop the ``archived_at`` filter of the route's rows: GONE
  and the archived subproject then count. ``test_the_rows_and_their_counts``.
* M3 (soft delete). Drop ``deleted_at IS NULL`` from ``rollup._HEALTH_SQL``:
  ALPHA reads ``on_track``. ``test_the_latest_update_is_the_newest_live_one``.
* M4 (order). Write ``posted_at ASC``: BETA reads ``on_track``. Same test.
* M5 (the flag). Drop the ``updates_allowed`` test of
  ``portfolio_project_rows`` AND of ``rollup.latest_update_heads``: a row
  carries ``latest_update`` with the flag off. Each test alone holds the
  rule, so one mutation alone passes on purpose.
  ``test_no_latest_update_while_updates_are_off``.
* M6 (closed work). Drop the closed filter of ``due_next_7d``: ALPHA reads 3.
  ``test_the_rows_and_their_counts``.
* M7 (the tenant). Bind no ``vis_org`` in the health read, or read another
  tenant: org B's row shows for org A. ``test_another_tenant_never_counts``.
* M8 (existing keys). Change any old key or value: ``test_every_old_key``.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_summary_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import functools
import os
import uuid
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import access as access_module
from acb_auth import require_authenticated
from acb_auth.access import invalidate as invalidate_access
from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import alter_role
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (
    _SNAPSHOT
    if _SNAPSHOT is not None
    else os.environ.get("TENANT_LADDER_DATABASE_URL", "")
).strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

_APP_ROLE = "acb_app_ah2sum"
_APP_PW = "ah2sum_scratch_pw"

INTERNAL = "ah2-summary-internal-token"
DOMAIN = "ah2summary.test"
MEMBER = f"member@{DOMAIN}"
READER = f"reader@{DOMAIN}"
OWNER_B = f"ownerb@{DOMAIN}"
LEAVER = f"leaver@{DOMAIN}"
OUTSIDER = f"outsider@{DOMAIN}"
#: Org C: a plain member who sees one project through a grant on it alone,
#: and a member there with ``data:org:read``.
GRANTEE = f"grantee@{DOMAIN}"
C_READER = f"creader@{DOMAIN}"
#: The text of every update. No answer may carry it.
SECRET = "The vendor quietly dropped the order"

#: The keys of the response before AH-2. Each one stays, with its value.
OLD_KEYS = {"id", "name", "level", "tasks", "overdue", "by_category",
            "projects", "children"}


def _drop_database(admin_url, name: str) -> None:
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
    maint.dispose()


class _Seeder:
    """Admin writes, each with the tenant GUC set."""

    def __init__(self, engine, org: str) -> None:
        self.engine = engine
        self.org = org
        self.number = 0
        self.statuses: dict[tuple[str, str], str] = {}

    def one(self, sql: str, **params) -> Any:
        with self.engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                      {"t": self.org})
            row = c.execute(text(sql), params).first()
        return row[0] if row is not None else None

    def project(self, name: str, *, parent: str | None = None,
                kind: str = "project", personal_owner: str | None = None,
                grant_org: bool = False, archived: bool = False,
                grant_to: str | None = None,
                lead: str | None = None) -> str:
        pid = str(self.one(
            "INSERT INTO pm_projects (name, status, source, created_by,"
            " organization_id, timezone, parent_project_id, owns_statuses,"
            " personal_owner, kind, archived_at, lead) VALUES (:n, 'active',"
            " 'manual', :a, CAST(:o AS uuid), 'UTC', CAST(:parent AS uuid),"
            " true, :po, :k, CASE WHEN :arch THEN now() END, :lead)"
            " RETURNING id",
            n=name, a=personal_owner or MEMBER, o=self.org, parent=parent,
            po=personal_owner, k=kind, arch=archived, lead=lead))
        for subject in (["org"] if grant_org else []) + ([grant_to] if grant_to else []):
            self.one(
                "INSERT INTO pm_project_grants (project_id, subject, created_by,"
                " organization_id) VALUES (CAST(:p AS uuid), :s, :a,"
                " CAST(:o AS uuid)) RETURNING project_id",
                p=pid, s=subject, a=MEMBER, o=self.org)
        return pid

    def status(self, root: str, category: str) -> str:
        key = (root, category)
        if key not in self.statuses:
            self.statuses[key] = str(self.one(
                "INSERT INTO pm_task_statuses (project_id, name, color, position,"
                " category, organization_id) VALUES (CAST(:p AS uuid), :c,"
                " 'gray', :pos, :c, CAST(:o AS uuid)) RETURNING id",
                p=root, c=category, pos=len(self.statuses), o=self.org))
        return self.statuses[key]

    def task(self, project: str, root: str, *, due: str | None = None,
             category: str = "todo", assignees: tuple[str, ...] = ()) -> str:
        self.number += 1
        tid = str(self.one(
            "INSERT INTO pm_tasks (title, project_id, root_project_id, status_id,"
            " created_by, organization_id, task_number, due_at) VALUES ('t',"
            " CAST(:p AS uuid), CAST(:r AS uuid), CAST(:s AS uuid), :a,"
            " CAST(:o AS uuid), :n,"
            " CASE WHEN CAST(:due AS text) IS NULL THEN NULL"
            "      ELSE now() + CAST(:due AS interval) END) RETURNING id",
            p=project, r=root, s=self.status(root, category), a=MEMBER,
            o=self.org, n=self.number, due=due))
        for who in assignees:
            self.one(
                "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by,"
                " organization_id) VALUES (CAST(:t AS uuid), :e, :a,"
                " CAST(:o AS uuid)) RETURNING task_id",
                t=tid, e=who, a=MEMBER, o=self.org)
        return tid

    def update(self, project: str, health: str, *, ago: str,
               deleted: bool = False) -> None:
        self.one(
            "INSERT INTO pm_project_updates (organization_id, project_id, author,"
            " health, body, posted_at, deleted_at, deleted_by) VALUES"
            " (CAST(:o AS uuid), CAST(:p AS uuid), :a, :h, :b,"
            " now() - CAST(:ago AS interval),"
            " CASE WHEN :d THEN now() END, CASE WHEN :d THEN :a END)"
            " RETURNING id",
            o=self.org, p=project, a=MEMBER, h=health, b=SECRET, ago=ago,
            d=deleted)

    def member(self, email: str, permissions: list[str]) -> None:
        identity = self.one(
            "INSERT INTO user_identity (email, display_name) VALUES (:e, :e)"
            " ON CONFLICT DO NOTHING RETURNING id", e=email)
        if identity is None:
            identity = self.one("SELECT id FROM user_identity WHERE email = :e",
                                e=email)
        self.one(
            "INSERT INTO org_membership (organization_id, user_id, status)"
            " VALUES (CAST(:o AS uuid), CAST(:u AS uuid), 'active')"
            " RETURNING user_id", o=self.org, u=str(identity))
        app_user = self.one(
            "INSERT INTO app_user (email, display_name, organization_id, status)"
            " VALUES (:e, :e, CAST(:o AS uuid), 'active') RETURNING id",
            e=email, o=self.org)
        role = self.one(
            "INSERT INTO org_role (organization_id, slug, display_name)"
            " VALUES (CAST(:o AS uuid), :s, :s) RETURNING id",
            o=self.org, s="ah2-" + email.split("@")[0])
        for permission in permissions:
            self.one(
                "INSERT INTO org_role_permission (role_id, permission)"
                " VALUES (CAST(:r AS uuid), :p) RETURNING role_id",
                r=str(role), p=permission)
        self.one(
            "INSERT INTO user_role (user_id, role_id) VALUES (CAST(:u AS uuid),"
            " CAST(:r AS uuid)) RETURNING user_id", u=str(app_user), r=str(role))


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog with two tenants."""
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_ah2sum"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; "
            f"END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
            f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                       f"TO {_APP_ROLE}"))

    org, org2 = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org, "ah2-a"), (org2, "ah2-b")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})

    a = _Seeder(eng, org)
    a.member(MEMBER, ["feature:projects"])
    a.member(READER, ["feature:projects", "data:org:read"])
    a.member(OWNER_B, ["feature:projects"])
    b = _Seeder(eng, org2)
    b.member(OUTSIDER, ["feature:projects", "data:org:read"])

    p: dict[str, str] = {}
    p["space"] = a.project("Space", grant_org=True)
    s = p["space"]
    p["alpha"] = a.project("Alpha", parent=s, lead=MEMBER)
    p["sub"] = a.project("Alpha sub", parent=p["alpha"])
    p["sub_gone"] = a.project("Alpha gone", parent=p["alpha"], archived=True)
    p["folder"] = a.project("Folder", parent=s, kind="folder")
    p["beta"] = a.project("Beta", parent=p["folder"])
    p["gone"] = a.project("Gone", parent=s, archived=True)

    # ALPHA: 4 todo and 2 done over its subtree, 1 overdue, 2 due in 7 days.
    a.task(p["alpha"], s, due="-2 days")
    a.task(p["alpha"], s, due="3 days")
    a.task(p["alpha"], s, due="-2 days", category="done")
    a.task(p["alpha"], s, due="3 days", category="done")
    a.task(p["sub"], s, due="3 days")
    a.task(p["sub"], s, due="10 days")
    # Archived: in no count.
    a.task(p["sub_gone"], s, due="-2 days")
    a.task(p["gone"], s, due="-2 days")
    # BETA: one undated task.
    a.task(p["beta"], s)

    # OWNER_B's personal tree, and a SEALED tree. Each task is assigned to
    # MEMBER and READER, so the task clause admits it. Only the forest keeps
    # it out.
    both = (MEMBER, READER)
    p["b_root"] = a.project("B root", personal_owner=OWNER_B)
    p["b_child"] = a.project("B child", parent=p["b_root"],
                             personal_owner=OWNER_B)
    a.task(p["b_root"], p["b_root"], due="-2 days", assignees=both)
    a.task(p["b_child"], p["b_root"], due="3 days", assignees=both)
    p["sealed"] = a.project("Leaver root", personal_owner=LEAVER)
    p["sealed_child"] = a.project("Leaver child", parent=p["sealed"],
                                  personal_owner=LEAVER)
    a.task(p["sealed"], p["sealed"], due="-2 days", assignees=both)
    a.task(p["sealed_child"], p["sealed"], due="3 days", assignees=both)
    a.one("UPDATE pm_projects SET sealed_at = now()"
          " WHERE personal_owner = :l RETURNING id", l=LEAVER)

    # The updates. ALPHA: an older live at_risk, a newer DELETED on_track.
    # BETA: an older on_track, a newer off_track. GONE: off_track.
    a.update(p["alpha"], "at_risk", ago="2 days")
    a.update(p["alpha"], "on_track", ago="1 day", deleted=True)
    a.update(p["beta"], "on_track", ago="3 days")
    a.update(p["beta"], "off_track", ago="1 day")
    a.update(p["gone"], "off_track", ago="1 day")
    a.update(p["sub"], "off_track", ago="1 day")

    # Org B: one space, one project, an overdue task and an update.
    p["b_space"] = b.project("Other space", grant_org=True)
    p["other"] = b.project("Other", parent=p["b_space"], lead=OUTSIDER)
    b.task(p["other"], p["b_space"], due="-2 days")
    b.update(p["other"], "off_track", ago="1 day")

    # Org C (review of PR 3668): GRANTEE sees HIDDEN_P through a grant on it
    # alone. Its space is hidden from GRANTEE.
    org3 = str(uuid.uuid4())
    with eng.begin() as c:
        c.execute(text("INSERT INTO organization (id, slug, display_name) "
                       "VALUES (:id, 'ah2-c', 'ah2-c')"), {"id": org3})
    cc = _Seeder(eng, org3)
    cc.member(GRANTEE, ["feature:projects"])
    cc.member(C_READER, ["feature:projects", "data:org:read"])
    p["c_space"] = cc.project("Hidden space")
    cs = p["c_space"]
    p["hidden_p"] = cc.project("Granted", parent=cs, grant_to=GRANTEE,
                               lead=GRANTEE)
    p["hidden_sub"] = cc.project("Granted sub", parent=p["hidden_p"])
    cc.task(p["hidden_p"], cs, due="-2 days")
    cc.task(p["hidden_p"], cs, due="3 days")
    cc.task(p["hidden_sub"], cs, due="10 days")
    cc.update(p["hidden_p"], "at_risk", ago="1 day")
    # A subproject that GRANTEE sees under a hidden project: no row.
    p["c_other"] = cc.project("Not granted", parent=cs)
    p["c_subonly"] = cc.project("Sub only", parent=p["c_other"],
                                grant_to=GRANTEE)
    cc.task(p["c_subonly"], cs, due="-2 days")
    # A project under an ARCHIVED space, with a live grant: no row.
    p["c_arch_space"] = cc.project("Archived space", archived=True)
    p["c_under_arch"] = cc.project("Under archived", parent=p["c_arch_space"],
                                   grant_to=GRANTEE)
    cc.task(p["c_under_arch"], p["c_arch_space"], due="-2 days")

    w = SimpleNamespace(admin=eng, org=org, org2=org2, org3=org3, p=p, a=a)
    w.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield w

    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture
def armed(monkeypatch, world):
    from acb_common import get_settings

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "projects_updates_orgs", "*", raising=False)
    invalidate_access()
    try:
        yield world
    finally:
        invalidate_access()


@functools.cache
def _gateway() -> FastAPI:
    """One app for the file. It holds no state, and to build its routes takes seconds."""
    from gateway.routes.projects import router as projects_router

    app = FastAPI(dependencies=[require_authenticated(public=frozenset())])
    app.include_router(projects_router)
    return app


async def _get(world, email: str, path: str) -> httpx.Response:
    headers = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": email}

    async def _go() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_gateway()), base_url="http://gw",
        ) as client:
            return await client.get(path, headers=headers)

    async with tenant_engine_scope(world.app_dsn):
        r = await asyncio.create_task(_go())
    assert r.status_code == 200, (email, path, r.status_code, r.text)
    return r


async def _summary(world, email: str) -> dict:
    return (await _get(world, email, "/projects/summary")).json()


def _rows(body: dict) -> dict[str, dict]:
    return {r["id"]: r for r in body["project_rows"]}


class TestTheRows:
    async def test_every_old_key(self, armed):
        """M8. The values that the route gave before AH-2, on this fixture.
        The same test passes on the code of ``main`` with the last assert
        removed (built note of the AH-2 commit)."""
        w = armed
        for who in (MEMBER, READER, OWNER_B):
            body = await _summary(w, who)
            old = {k: v for k, v in body.items() if k in OLD_KEYS}
            assert old == {
                "id": "portfolio",
                "name": "All spaces",
                "level": "portfolio",
                "tasks": 7,
                "overdue": 1,
                "by_category": {"todo": 5, "done": 2},
                # ALPHA, its live subproject and BETA. The folder is no project.
                "projects": 3,
                "children": [{
                    "id": w.p["space"], "name": "Space", "kind": "project",
                    "status": "active", "archived": False, "icon": None,
                    "icon_slot": None, "tasks": 7, "overdue": 1,
                    # Task 7122: additive. No project of this fixture is finished.
                    "overdue_live": 1,
                    "by_category": {"todo": 5, "done": 2},
                }],
            }, (who, body)
            assert set(body) == OLD_KEYS | {"project_rows", "home_totals"}

    async def test_the_rows_and_their_counts(self, armed):
        """M2 and M6. One row for each generation-2 project, in tree order."""
        w = armed
        body = await _summary(w, READER)
        assert [r["id"] for r in body["project_rows"]] == [
            w.p["alpha"], w.p["beta"]]
        rows = _rows(body)
        alpha = {k: v for k, v in rows[w.p["alpha"]].items() if k != "latest_update"}
        assert alpha == {
            "id": w.p["alpha"], "name": "Alpha", "space_id": w.p["space"],
            "parent_id": w.p["space"], "status": "active", "lead": MEMBER,
            "tasks": 6, "overdue": 1, "due_next_7d": 2,
            "by_category": {"todo": 4, "done": 2},
        }
        beta = {k: v for k, v in rows[w.p["beta"]].items() if k != "latest_update"}
        assert beta == {
            "id": w.p["beta"], "name": "Beta", "space_id": w.p["space"],
            "parent_id": w.p["folder"], "status": "active", "lead": None,
            "tasks": 1, "overdue": 0, "due_next_7d": 0,
            "by_category": {"todo": 1},
        }

    async def test_a_row_equals_the_node_summary(self, armed):
        """A project row is the roll-up of ``/nodes/{id}/summary``."""
        w = armed
        rows = _rows(await _summary(w, MEMBER))
        for key in ("alpha", "beta"):
            node = (await _get(w, MEMBER,
                               f"/projects/nodes/{w.p[key]}/summary")).json()
            row = rows[w.p[key]]
            for field in ("tasks", "overdue", "by_category"):
                assert row[field] == node[field], (key, field, row, node)

    async def test_no_personal_or_sealed_task_counts(self, armed):
        """M1, acceptance (a). Each personal and sealed task is assigned to
        MEMBER and to READER. READER holds ``data:org:read``. None counts."""
        w = armed
        hidden = {w.p[k] for k in ("b_root", "b_child", "sealed",
                                   "sealed_child", "gone", "sub_gone", "sub")}
        for who in (MEMBER, READER, OWNER_B):
            body = await _summary(w, who)
            assert set(_rows(body)) == {w.p["alpha"], w.p["beta"]}, who
            assert sum(r["tasks"] for r in body["project_rows"]) == 7, who
            assert sum(r["overdue"] for r in body["project_rows"]) == 1, who
            assert sum(r["due_next_7d"] for r in body["project_rows"]) == 2, who
            assert not hidden & set(_rows(body)), who

    async def test_another_tenant_never_counts(self, armed):
        """M7, acceptance (d)."""
        w = armed
        body = await _summary(w, READER)
        assert w.p["other"] not in _rows(body)
        assert w.p["other"] not in str(body)
        theirs = await _summary(w, OUTSIDER)
        assert list(_rows(theirs)) == [w.p["other"]]
        other = _rows(theirs)[w.p["other"]]
        assert (other["tasks"], other["overdue"]) == (1, 1)
        assert other["latest_update"]["health"] == "off_track"
        assert theirs["tasks"] == 1


class TestTheHomeTotals:
    """AH-3 (task 5130). ``home_totals`` counts one set: the old totals plus
    the rows under a hidden parent. Mutation T1: count only ``space_of``
    (the old ``overdue``), and GRANTEE reads 0 overdue beside a row with 1.
    T2: drop the closed filter of ``due_next_7d``, and READER reads 3. T3:
    count every row as active, and ``test_projects_active`` fails."""

    async def test_the_space_member_totals(self, armed):
        body = await _summary(armed, READER)
        assert body["home_totals"] == {
            "projects_active": 2, "overdue": 1, "due_next_7d": 2}
        # The same set as the old key, for a member who sees the space.
        assert body["home_totals"]["overdue"] == body["overdue"]

    async def test_a_row_under_a_hidden_parent_counts(self, armed):
        body = await _summary(armed, GRANTEE)
        # The old key leaves the granted project out. The Home does not.
        assert body["overdue"] == 0
        assert body["home_totals"] == {
            "projects_active": 1, "overdue": 1, "due_next_7d": 1}
        rows = body["project_rows"]
        assert sum(r["overdue"] for r in rows) <= body["home_totals"]["overdue"]

    async def test_projects_active(self, armed):
        w = armed
        w.a.one("UPDATE pm_projects SET status = 'on_hold' WHERE id = :id"
                " RETURNING id", id=w.p["beta"])
        try:
            body = await _summary(w, READER)
            assert body["home_totals"]["projects_active"] == 1
        finally:
            w.a.one("UPDATE pm_projects SET status = 'active' WHERE id = :id"
                    " RETURNING id", id=w.p["beta"])

    async def test_another_tenant_never_counts(self, armed):
        body = await _summary(armed, OUTSIDER)
        assert body["home_totals"] == {
            "projects_active": 1, "overdue": 1, "due_next_7d": 0}


class TestTheLatestUpdate:
    async def test_the_latest_update_is_the_newest_live_one(self, armed):
        """M3 and M4. ALPHA's newer update is deleted, so the older at_risk
        wins. BETA's newer off_track wins over the older on_track."""
        w = armed
        rows = _rows(await _summary(w, MEMBER))
        assert rows[w.p["alpha"]]["latest_update"]["health"] == "at_risk"
        assert rows[w.p["beta"]]["latest_update"]["health"] == "off_track"
        for row in rows.values():
            head = row["latest_update"]
            assert set(head) == {"health", "posted_at"}
            datetime.fromisoformat(head["posted_at"])

    async def test_no_body_and_no_author_leave(self, armed):
        w = armed
        raw = (await _get(w, MEMBER, "/projects/summary")).text
        assert SECRET not in raw
        assert '"author"' not in raw and '"body"' not in raw

    async def test_a_project_with_no_update_has_no_key(self, armed):
        w = armed
        w.a.one("UPDATE pm_project_updates SET deleted_at = now(),"
                " deleted_by = 'x' WHERE project_id = CAST(:p AS uuid)"
                " AND deleted_at IS NULL RETURNING id", p=w.p["beta"])
        try:
            rows = _rows(await _summary(w, MEMBER))
            assert "latest_update" not in rows[w.p["beta"]]
            assert rows[w.p["alpha"]]["latest_update"]["health"] == "at_risk"
        finally:
            w.a.one("UPDATE pm_project_updates SET deleted_at = NULL,"
                    " deleted_by = NULL WHERE project_id = CAST(:p AS uuid)"
                    " AND deleted_by = 'x' RETURNING id", p=w.p["beta"])

    async def test_no_latest_update_while_updates_are_off(self, armed, monkeypatch):
        """M5. The flag is off: no row carries the key, and the counts stay."""
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "projects_updates_orgs", "", raising=False)
        w = armed
        body = await _summary(w, MEMBER)
        assert all("latest_update" not in r for r in body["project_rows"])
        assert _rows(body)[w.p["alpha"]]["tasks"] == 6


class TestTheStatements:
    """The source shape that the review asks for. No query runs for each
    project: the route calls the count read once and the health read once."""

    def test_the_health_read_is_one_distinct_on(self):
        from gateway.routes.projects import rollup

        sql = rollup._HEALTH_SQL
        assert "DISTINCT ON (u.project_id)" in sql
        assert "u.deleted_at IS NULL" in sql
        assert "ORDER BY u.project_id, u.posted_at DESC, u.id DESC" in sql
        assert "body" not in sql and "author" not in sql

    def test_the_count_read_reads_the_reader_day(self):
        from gateway.routes.projects.tree import portfolio_counts_sql

        sql = portfolio_counts_sql("TRUE")
        assert "now()" not in sql
        assert ":day_start" in sql and "due_next_7d" in sql


class TestTheChat:
    async def test_the_chat_names_what_needs_attention(self, armed):
        """Chat parity (§4.6.3 rule 10). The tool reads the real answer of
        the route. ALPHA has an overdue task and an at-risk update. BETA has
        an off-track update. Mutation C1: drop the health arm, and BETA
        leaves the list."""
        from skill_projects.reads import _needs_attention

        w = armed
        lines = _needs_attention(await _summary(w, MEMBER))
        text_ = "\n".join(lines)
        assert lines[0] == (
            "Projects that need attention (2 of the 2 projects listed):"), text_
        assert "1 overdue tasks" in text_ and "latest update At risk" in text_
        assert "latest update Off track" in text_
        assert f"full_id: {w.p['alpha']}" in text_
        assert f"full_id: {w.p['beta']}" in text_
        assert SECRET not in text_

    def test_an_old_gateway_gets_no_line(self):
        from skill_projects.reads import _needs_attention

        assert _needs_attention({"tasks": 1, "children": []}) == []


class TestAProjectUnderAHiddenParent:
    """Review of PR 3668 (P1). A project that the member sees through a grant
    on it alone gets a row, with ``space_id`` null. Mutations: H1, drop the
    orphan walk, and GRANTEE gets no row. H2, drop ``archived_line``, and
    ``Under archived`` gets a row. H3, walk an orphan at generation 0, and
    ``Sub only`` gets a row."""

    async def test_the_granted_project_has_a_row(self, armed):
        w = armed
        body = await _summary(w, GRANTEE)
        assert [r["id"] for r in body["project_rows"]] == [w.p["hidden_p"]], body
        row = _rows(body)[w.p["hidden_p"]]
        assert row == {
            "id": w.p["hidden_p"], "name": "Granted", "space_id": None,
            # Task 3885: the space above is hidden from GRANTEE, so its id
            # is not sent either (§14.9 rule 4).
            "parent_id": None, "status": "active", "lead": GRANTEE,
            "tasks": 3, "overdue": 1, "due_next_7d": 1,
            "by_category": {"todo": 3},
            "latest_update": row["latest_update"],
        }
        assert row["latest_update"]["health"] == "at_risk"
        import json

        assert w.p["c_space"] not in json.dumps(body), "the summary names the hidden space"
        node = (await _get(w, GRANTEE,
                           f"/projects/nodes/{w.p['hidden_p']}/summary")).json()
        for field in ("tasks", "overdue", "by_category"):
            assert row[field] == node[field], (field, row, node)

    async def test_the_old_keys_do_not_move(self, armed):
        """No space is visible, so the old totals stay at zero."""
        body = await _summary(armed, GRANTEE)
        assert body["children"] == []
        assert (body["tasks"], body["overdue"], body["by_category"]) == (0, 0, {})

    async def test_a_reader_of_the_org_sees_both_projects(self, armed):
        """C_READER sees the space, so both projects are rows of it. The
        project under the archived space has no row for anybody."""
        w = armed
        body = await _summary(w, C_READER)
        assert [r["id"] for r in body["project_rows"]] == [
            w.p["hidden_p"], w.p["c_other"]], body
        assert {r["space_id"] for r in body["project_rows"]} == {w.p["c_space"]}
        assert w.p["c_under_arch"] not in str(body)

    async def test_no_org_sees_the_rows_of_another(self, armed):
        w = armed
        mine = {w.p[k] for k in ("hidden_p", "c_other", "c_subonly",
                                 "c_under_arch")}
        for who in (MEMBER, READER, OUTSIDER):
            assert not mine & set(_rows(await _summary(w, who))), who
        theirs = set(_rows(await _summary(w, GRANTEE)))
        assert not theirs & {w.p["alpha"], w.p["beta"], w.p["other"]}

    async def test_the_chat_names_the_granted_project(self, armed):
        from skill_projects.reads import _needs_attention

        lines = _needs_attention(await _summary(armed, GRANTEE))
        assert lines[0] == (
            "Projects that need attention (1 of the 1 projects listed):"), lines
        assert "space" not in lines[1], lines
