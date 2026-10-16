"""WS-27aq-1 — notification preferences and the `status_changed` kind, on a
real database.

Spec: ``project-docs/specs/project_management_app.md``, the box "Audit
outcome 2026-10-16 — WS-27aq-1" (D-a to D-i, items 1 to 12).

**R8.** A hermetic fake agrees with any SQL it is handed, and three things
here are SQL that a fake cannot judge: the project-chain walk of a mute, the
``UNIQUE NULLS NOT DISTINCT`` key (Postgres 15 or later, and new to this
ladder), and the tenant policy. So every test runs through the real
``/projects`` router, as the NON-privileged role of the phase-4 rehearsal, on
a database with the whole ladder and two organizations.

The pure and structural halves (the word tables, the classified doors, the
fake-level D-b checks) are in ``test_projects_notifications.py``.

⚠️ The whole module carries ``_DB_GATE``. It SKIPS without
``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import contextlib
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "infra" / "postgres"


def _migration() -> Path:
    """The migration that creates ``pm_notification_prefs``, by content (R1)."""
    found = [
        p for p in sorted(_MIGRATIONS.glob("*.sql"))
        if "CREATE TABLE IF NOT EXISTS pm_notification_prefs"
        in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


# ── Helpers ─────────────────────────────────────────────────────────────────


def _principal(email: str, org: str, *, unrestricted: bool = False) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    perms = ["feature:projects", "data:org:read"] if unrestricted else ["feature:projects"]
    return UserContext(
        email=email, role=UserRole.EMPLOYEE, access=build_access(perms),
        organization_id=org,
    )


def _app(users: dict[str, Any]) -> Any:
    """The real ``/projects`` router. The tenant is bound from the principal,
    as ``_with_resolved_access`` binds it, never from the request."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from gateway.routes import projects as projects_package

    async def _caller(request: Request) -> Any:
        user = users[request.headers["x-test-as"]]
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(projects_package.router)
    app.dependency_overrides[get_current_user] = _caller
    return app


@contextlib.asynccontextmanager
async def _client(p: Any):
    from acb_common.db import clear_tenant, release_tenant

    users: dict[str, Any] = {}
    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(p.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=_app(users)),
                base_url="http://projects.test",
            ) as client,
        ):
            async def call(user: Any, method: str, path: str,
                           body: dict | None = None) -> httpx.Response:
                key = str(id(user))
                users[key] = user
                return await client.request(
                    method, path, json=body, headers={"x-test-as": key},
                )

            yield call
    finally:
        release_tenant(scope)


def _exec(p: Any, sql: str, /, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _rows(p: Any, sql: str, /, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params))


def _user(p: Any, org: str, email: str) -> None:
    _exec(p,
          "INSERT INTO app_user (email, display_name, role, status, organization_id) "
          "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) "
          "ON CONFLICT DO NOTHING", e=email, o=org)


def _task(p: Any, org: str, project: str, root: str, status: str, number: int,
          by: str, *, parent: str | None = None) -> str:
    tid = str(uuid.uuid4())
    _exec(p,
          "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
          "task_number, status_id, title, created_by, parent_task_id) "
          "VALUES (:id, :o, :p, :r, :n, :s, :t, :e, :parent)",
          id=tid, o=org, p=project, r=root, n=number, s=status,
          t=f"Task {number}", e=by, parent=parent)
    return tid


def _world(p: Any, org: str | None = None) -> SimpleNamespace:
    """A fresh world for ONE test, with its own addresses, so no test reads
    another's rows.

    * root project ``P`` (owns the lanes To do, Doing, Done) and its child
      ``C``;
    * ``a`` the actor (sees everything), ``w`` a task watcher and ``pw`` a
      watcher of ``P``, both granted on ``P``; ``s`` an assignee with no
      grant (the assignee path of visibility); ``o`` a task watcher with no
      grant and no assignment, who cannot open the task; ``agent:builder``
      an agent assignee;
    * tasks ``t1``, ``t2``, ``t3`` in ``P``, ``tc`` in ``C``, and ``sub`` a
      subtask of ``t1``.
    """
    org = org or p.org_a
    tag = uuid.uuid4().hex[:8]
    ns = SimpleNamespace(org=org, tag=tag)
    for role in ("a", "w", "pw", "s", "o"):
        email = f"{role}-{tag}@prefs-r8.test"
        setattr(ns, f"{role}_email", email)
        _user(p, org, email)
    ns.a = _principal(ns.a_email, org, unrestricted=True)
    ns.w = _principal(ns.w_email, org)
    ns.pw = _principal(ns.pw_email, org)
    ns.o = _principal(ns.o_email, org)

    ns.root, ns.child = str(uuid.uuid4()), str(uuid.uuid4())
    _exec(p, "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
             "VALUES (:id, :o, :n, :e, true)",
          id=ns.root, o=org, n=f"P-{tag}", e=ns.a_email)
    _exec(p, "INSERT INTO pm_projects (id, organization_id, name, created_by, "
             "owns_statuses, parent_project_id) VALUES (:id, :o, :n, :e, false, :parent)",
          id=ns.child, o=org, n=f"C-{tag}", e=ns.a_email, parent=ns.root)
    ns.lane = {}
    for name, category, pos in (("To do", "todo", 10), ("Doing", "in_progress", 20),
                                ("Done", "done", 30)):
        sid = str(uuid.uuid4())
        _exec(p, "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, "
                 "category, position) VALUES (:id, :o, :p, :n, :c, :pos)",
              id=sid, o=org, p=ns.root, n=name, c=category, pos=pos)
        ns.lane[name] = sid
    for who in (ns.w_email, ns.pw_email):
        _exec(p, "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
                 "created_by) VALUES (:o, :p, :s, :e)",
              o=org, p=ns.root, s=who, e=ns.a_email)
    _exec(p, "INSERT INTO pm_project_watchers (organization_id, project_id, watcher, "
             "created_by) VALUES (:o, :p, :w, :w)", o=org, p=ns.root, w=ns.pw_email)

    todo = ns.lane["To do"]
    ns.t1 = _task(p, org, ns.root, ns.root, todo, 1, ns.a_email)
    ns.t2 = _task(p, org, ns.root, ns.root, todo, 2, ns.a_email)
    ns.t3 = _task(p, org, ns.root, ns.root, todo, 3, ns.a_email)
    ns.tc = _task(p, org, ns.child, ns.root, todo, 4, ns.a_email)
    ns.sub = _task(p, org, ns.root, ns.root, todo, 5, ns.a_email, parent=ns.t1)
    for task in (ns.t1, ns.t2, ns.t3, ns.tc, ns.sub):
        _exec(p, "INSERT INTO pm_task_watchers (organization_id, task_id, watcher, "
                 "created_by) VALUES (:o, :t, :w, :w)", o=org, t=task, w=ns.w_email)
        _exec(p, "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, "
                 "assigned_by) VALUES (:o, :t, :s, :e)",
              o=org, t=task, s=ns.s_email, e=ns.a_email)
    _exec(p, "INSERT INTO pm_task_watchers (organization_id, task_id, watcher, created_by) "
             "VALUES (:o, :t, :w, :w)", o=org, t=ns.t1, w=ns.o_email)
    _exec(p, "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, "
             "assigned_by) VALUES (:o, :t, 'agent:builder', :e)", o=org, t=ns.t1, e=ns.a_email)
    return ns


def _notes(p: Any, w: SimpleNamespace, kind: str | None = None) -> list[Any]:
    """Every notification of this world, oldest first."""
    sql = ("SELECT n.recipient, n.kind, n.task_id::text AS task_id, n.excerpt "
           "FROM pm_notifications n JOIN pm_tasks t ON t.id = n.task_id "
           "WHERE t.root_project_id = CAST(:root AS uuid)")
    params: dict[str, Any] = {"root": w.root}
    if kind is not None:
        sql += " AND n.kind = :kind"
        params["kind"] = kind
    return _rows(p, sql + " ORDER BY n.created_at, n.recipient", **params)


@pytest.fixture
def flag_on(monkeypatch):
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "pm_status_notifications_enabled", True)


@pytest.fixture
def flag_off(monkeypatch):
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "pm_status_notifications_enabled", False)


async def _move(call: Any, w: SimpleNamespace, task: str, lane: str,
                query: str = "") -> None:
    got = await call(w.a, "PATCH", f"/projects/tasks/{task}{query}",
                     {"status_id": w.lane[lane]})
    assert got.status_code == 200, got.text


# ── The schema ──────────────────────────────────────────────────────────────


class TestTheSchema:
    def test_item_1_the_migration_is_found_by_content(self):
        sql = _migration().read_text(encoding="utf-8")
        assert "UNIQUE NULLS NOT DISTINCT (organization_id, member_email, project_id, kind)" in sql
        assert "REFERENCES pm_projects (id) ON DELETE CASCADE" in sql
        assert "'status_changed'" in sql and "pm_notifications_kind_check" in sql

    def test_item_1_the_suite_runs_as_a_role_that_cannot_bypass_rls(self, promoted, app_engine):  # noqa: F811
        with app_engine.connect() as c:
            role = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user",
            )).first()
            forced = c.execute(text(
                "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class "
                "WHERE relname = 'pm_notification_prefs'")).scalar()
        assert role is not None and not role[0] and not role[1]
        assert forced is True

    def test_item_1_the_member_is_lower_case_and_never_an_agent(self, promoted):  # noqa: F811
        for bad in ("Priya@X.test", "agent:builder", ""):
            with pytest.raises(IntegrityError):
                _exec(promoted,
                      "INSERT INTO pm_notification_prefs (organization_id, member_email, kind) "
                      "VALUES (:o, :m, 'comment')", o=promoted.org_a, m=bad)

    def test_item_1_a_deleted_project_takes_its_mutes(self, promoted):  # noqa: F811
        w = _world(promoted)
        lone = str(uuid.uuid4())
        _exec(promoted, "INSERT INTO pm_projects (id, organization_id, name, created_by, "
                        "owns_statuses) VALUES (:id, :o, :n, :e, true)",
              id=lone, o=w.org, n=f"L-{w.tag}", e=w.a_email)
        _exec(promoted,
              "INSERT INTO pm_notification_prefs (organization_id, member_email, project_id) "
              "VALUES (:o, :m, :p)", o=w.org, m=w.w_email, p=lone)
        _exec(promoted, "DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)", p=lone)
        left = _rows(promoted, "SELECT 1 FROM pm_notification_prefs WHERE member_email = :m",
                     m=w.w_email)
        assert left == []


# ── Items 5, 6 and 9: the status move ──────────────────────────────────────


class TestTheStatusMove:
    async def test_item_5_a_patch_rings_watchers_assignees_and_chain_watchers(
        self, promoted, flag_on,  # noqa: F811
    ):
        w = _world(promoted)
        async with _client(promoted) as call:
            await _move(call, w, w.t1, "Doing")
        rows = _notes(promoted, w, "status_changed")
        assert sorted(r.recipient for r in rows) == sorted(
            [w.w_email, w.s_email, w.pw_email],
        ), "not the actor, not the agent, not the watcher who cannot open it"
        assert {r.excerpt for r in rows} == {"To do → Doing"}
        assert {r.task_id for r in rows} == {w.t1}

    async def test_item_9_with_the_flag_off_a_move_writes_no_row(self, promoted, flag_off):  # noqa: F811
        w = _world(promoted)
        async with _client(promoted) as call:
            await _move(call, w, w.t1, "Doing")
            bulk = await call(w.a, "POST", "/projects/tasks/bulk",
                              {"task_ids": [w.t2, w.t3], "patch": {"status": "Done"}})
            assert bulk.status_code == 200, bulk.text
            done = await call(w.a, "POST", f"/projects/tasks/{w.tc}/complete")
            assert done.status_code == 200, done.text
        assert _notes(promoted, w) == []

    async def test_item_6_a_bulk_edit_rings_each_person_once_and_counts(
        self, promoted, flag_on,  # noqa: F811
    ):
        w = _world(promoted)
        async with _client(promoted) as call:
            got = await call(w.a, "POST", "/projects/tasks/bulk",
                             {"task_ids": [w.t1, w.t2, w.t3], "patch": {"status": "Done"}})
            assert got.status_code == 200, got.text
            assert got.json()["applied"] == 3
        rows = _notes(promoted, w, "status_changed")
        assert sorted(r.recipient for r in rows) == sorted(
            [w.w_email, w.s_email, w.pw_email],
        )
        assert {r.excerpt for r in rows} == {"To do → Done, and 2 other task(s)"}

    async def test_item_6_a_cascade_rings_for_the_parent_only(self, promoted, flag_on):  # noqa: F811
        w = _world(promoted)
        async with _client(promoted) as call:
            await _move(call, w, w.t1, "Done", "?include_subtasks=true")
        moved = _rows(promoted, "SELECT s.category FROM pm_tasks t JOIN pm_task_statuses s "
                                "ON s.id = t.status_id WHERE t.id = CAST(:t AS uuid)", t=w.sub)
        assert moved[0].category == "done", "the cascade did not close the subtask"
        rows = _notes(promoted, w, "status_changed")
        assert rows and {r.task_id for r in rows} == {w.t1}

    async def test_the_completion_door_rings_too(self, promoted, flag_on):  # noqa: F811
        w = _world(promoted)
        async with _client(promoted) as call:
            got = await call(w.a, "POST", f"/projects/tasks/{w.t2}/complete")
            assert got.status_code == 200, got.text
        rows = _notes(promoted, w, "status_changed")
        assert w.w_email in {r.recipient for r in rows}
        assert {r.excerpt for r in rows} == {"To do → Done"}

    async def test_completing_a_done_task_again_rings_nobody(self, promoted, flag_on):  # noqa: F811
        """Fix round 1, P1. The transition runs again, Done to Done, and the
        producer drops a move whose lane ids are equal."""
        w = _world(promoted)
        async with _client(promoted) as call:
            for _ in range(2):
                got = await call(w.a, "POST", f"/projects/tasks/{w.t2}/complete")
                assert got.status_code == 200, got.text
        rows = _notes(promoted, w, "status_changed")
        assert sorted(r.recipient for r in rows) == sorted(
            [w.w_email, w.s_email, w.pw_email],
        ), "one set of rows, not two"
        assert {r.excerpt for r in rows} == {"To do → Done"}

    async def test_an_upper_case_task_id_still_rings(self, promoted, flag_on):  # noqa: F811
        """Fix round 2. Postgres accepts an UPPER-CASE uuid in the path and
        answers with the lower-case text. The audience read must not miss it,
        or a comment and a move write no row and raise no error."""
        w = _world(promoted)
        loud = w.t1.upper()
        async with _client(promoted) as call:
            said = await call(w.a, "POST", f"/projects/tasks/{loud}/comments",
                              {"body": "no names here"})
            assert said.status_code == 201, said.text
            await _move(call, w, loud, "Doing")
        expected = sorted([w.w_email, w.s_email, w.pw_email])
        assert sorted(r.recipient for r in _notes(promoted, w, "comment")) == expected
        assert sorted(r.recipient for r in _notes(promoted, w, "status_changed")) == expected

    async def test_a_mute_covers_one_task_of_a_batch_and_not_the_other(
        self, promoted, flag_on,  # noqa: F811
    ):
        """Fix round 2, the reviewer's case. `pw` mutes the CHILD project. A
        bulk move of a task in the child and a task in the root rings `pw`
        once, about the root task, and counts no other task."""
        w = _world(promoted)
        async with _client(promoted) as call:
            mute = await call(w.pw, "PUT", f"/projects/notifications/prefs/projects/{w.child}",
                              {"muted": True})
            assert mute.status_code == 200, mute.text
            got = await call(w.a, "POST", "/projects/tasks/bulk",
                             {"task_ids": [w.tc.upper(), w.t2], "patch": {"status": "Done"}})
            assert got.status_code == 200, got.text
            assert got.json()["applied"] == 2
        rows = _notes(promoted, w, "status_changed")
        mine = [(r.task_id, r.excerpt) for r in rows if r.recipient == w.pw_email]
        assert mine == [(w.t2, "To do → Done")]
        theirs = {r.excerpt for r in rows if r.recipient == w.w_email}
        assert theirs == {"To do → Done, and 1 other task(s)"}

    async def test_the_batch_audience_equals_the_single_audience(self, promoted):  # noqa: F811
        """Fix round 1, perf. The bulk path reads the audience of every task
        at once. A batch must name, for each task, the same people that a
        read of that task alone names, or a bulk move and a single move ring
        different people. Proved on a real chain, a subtask and a child."""
        from acb_common.db import bind_tenant, clear_tenant, release_tenant
        from gateway.routes.projects.core import _tenant_session
        from gateway.routes.projects.notifications import task_audience, task_audiences

        w = _world(promoted)
        tasks = [w.t1, w.t2, w.tc, w.sub]
        scope = clear_tenant()
        try:
            bind_tenant(w.org)
            async with (
                tenant_engine_scope(promoted.app_url.render_as_string(hide_password=False)),
                _tenant_session() as db,
            ):
                batch = {t: set(who) for t, who in (await task_audiences(db, tasks)).items()}
                single = {t: set(await task_audience(db, t)) for t in tasks}
        finally:
            release_tenant(scope)
        assert batch == single
        assert w.pw_email in batch[w.tc], "the chain watcher of the child's parent"


# ── Items 7, 8 and 11: the preferences ─────────────────────────────────────


class TestThePreferences:
    async def test_item_7_a_global_opt_out_stops_status_rows_only(
        self, promoted, flag_on,  # noqa: F811
    ):
        w = _world(promoted)
        async with _client(promoted) as call:
            off = await call(w.w, "PUT", "/projects/notifications/prefs/kinds/status_changed",
                             {"enabled": False})
            assert off.status_code == 200, off.text
            prefs = await call(w.w, "GET", "/projects/notifications/prefs")
            assert prefs.json()["kinds"] == {"comment": True, "status_changed": False}
            await _move(call, w, w.t1, "Doing")
            said = await call(w.a, "POST", f"/projects/tasks/{w.t1}/comments",
                              {"body": "a note"})
            assert said.status_code == 201, said.text
        status = {r.recipient for r in _notes(promoted, w, "status_changed")}
        assert w.w_email not in status and {w.s_email, w.pw_email} <= status
        assert w.w_email in {r.recipient for r in _notes(promoted, w, "comment")}

    async def test_item_7_a_mute_on_an_ancestor_silences_both_kinds_but_never_more(
        self, promoted, flag_on,  # noqa: F811
    ):
        w = _world(promoted)
        async with _client(promoted) as call:
            mute = await call(w.pw, "PUT", f"/projects/notifications/prefs/projects/{w.root}",
                              {"muted": True})
            assert mute.status_code == 200, mute.text
            state = await call(w.pw, "GET", f"/projects/notifications/prefs/projects/{w.child}")
            assert state.json() == {"project_id": w.child, "muted": False, "inherited": True}
            # A task in the CHILD project: the mute on its parent covers it.
            await _move(call, w, w.tc, "Doing")
            said = await call(w.a, "POST", f"/projects/tasks/{w.tc}/comments",
                              {"body": "no names here"})
            assert said.status_code == 201, said.text
            # An assignment and a mention always arrive (D-c).
            assigned = await call(w.a, "PUT", f"/projects/tasks/{w.tc}/assignees",
                                  {"assignees": [w.s_email, w.pw_email]})
            assert assigned.status_code == 200, assigned.text
            named = await call(w.a, "POST", f"/projects/tasks/{w.tc}/comments",
                               {"body": f"see this @{w.pw_email}"})
            assert named.status_code == 201, named.text
        kinds = {r.kind for r in _notes(promoted, w) if r.recipient == w.pw_email}
        assert kinds == {"assigned", "mention"}
        # The mute is pw's alone. The task watcher still hears both kinds.
        heard = {r.kind for r in _notes(promoted, w) if r.recipient == w.w_email}
        assert {"status_changed", "comment"} <= heard

    async def test_item_7_an_unmute_lets_the_next_move_through(self, promoted, flag_on):  # noqa: F811
        w = _world(promoted)
        async with _client(promoted) as call:
            for muted in (True, False):
                got = await call(w.pw, "PUT",
                                 f"/projects/notifications/prefs/projects/{w.root}",
                                 {"muted": muted})
                assert got.status_code == 200, got.text
            await _move(call, w, w.t1, "Doing")
        assert w.pw_email in {r.recipient for r in _notes(promoted, w, "status_changed")}

    async def test_item_8_a_silenced_recipient_is_not_skipped(self, promoted, flag_on):  # noqa: F811
        """Through the real `notify()` on a bound session: the silenced member
        is in neither list, and the person who cannot open the task is the
        only one skipped."""
        from acb_common.db import bind_tenant, clear_tenant, release_tenant
        from gateway.routes.projects.core import _tenant_session
        from gateway.routes.projects.notifications import notify

        w = _world(promoted)
        _exec(promoted,
              "INSERT INTO pm_notification_prefs (organization_id, member_email, kind) "
              "VALUES (:o, :m, 'comment')", o=w.org, m=w.w_email)
        scope = clear_tenant()
        try:
            bind_tenant(w.org)
            async with (
                tenant_engine_scope(promoted.app_url.render_as_string(hide_password=False)),
                _tenant_session() as db,
            ):
                result = await notify(
                    db, recipients=[w.w_email, w.pw_email, w.o_email], kind="comment",
                    task_id=w.t1, actor_id=w.a_email,
                )
        finally:
            release_tenant(scope)
        assert result == {"notified": [w.pw_email], "skipped": [w.o_email]}

    async def test_item_11_two_upserts_leave_one_row(self, promoted):  # noqa: F811
        w = _world(promoted)
        async with _client(promoted) as call:
            for _ in range(2):
                assert (await call(w.w, "PUT", "/projects/notifications/prefs/kinds/comment",
                                   {"enabled": False})).status_code == 200
                assert (await call(w.w, "PUT",
                                   f"/projects/notifications/prefs/projects/{w.root}",
                                   {"muted": True})).status_code == 200
        rows = _rows(promoted,
                     "SELECT project_id::text AS project_id, kind FROM pm_notification_prefs "
                     "WHERE member_email = :m ORDER BY kind NULLS LAST", m=w.w_email)
        assert [(r.project_id, r.kind) for r in rows] == [(None, "comment"), (w.root, None)]

    def test_item_11_the_key_itself_treats_a_null_project_as_equal(self, promoted):  # noqa: F811
        """Without ON CONFLICT: the second global row of one kind is refused by
        the key. A plain UNIQUE would let it in, because NULL is distinct."""
        w = _world(promoted)
        insert = ("INSERT INTO pm_notification_prefs (organization_id, member_email, kind) "
                  "VALUES (:o, :m, 'status_changed')")
        _exec(promoted, insert, o=w.org, m=w.w_email)
        with pytest.raises(IntegrityError):
            _exec(promoted, insert, o=w.org, m=w.w_email)

    async def test_the_api_refuses_what_it_cannot_keep(self, promoted):  # noqa: F811
        w = _world(promoted)
        async with _client(promoted) as call:
            for kind in ("poked", "assigned", "mention"):
                got = await call(w.w, "PUT", f"/projects/notifications/prefs/kinds/{kind}",
                                 {"enabled": False})
                assert got.status_code == 422, (kind, got.text)
            assert (await call(w.w, "GET",
                               "/projects/notifications/prefs/projects/not-a-uuid")
                    ).status_code == 404
            # `o` holds no grant on P: the project is not theirs to mute (R5).
            hidden = await call(w.o, "PUT", f"/projects/notifications/prefs/projects/{w.root}",
                                {"muted": True})
            assert hidden.status_code == 404
        assert _rows(promoted, "SELECT 1 FROM pm_notification_prefs WHERE member_email IN "
                               "(:w, :o)", w=w.w_email, o=w.o_email) == []


# ── Item 10: the tenant ────────────────────────────────────────────────────


class TestTheTenant:
    async def test_item_10_org_b_cannot_read_or_write_org_a_prefs(
        self, promoted, app_engine,  # noqa: F811
    ):
        w = _world(promoted)
        async with _client(promoted) as call:
            got = await call(w.w, "PUT", "/projects/notifications/prefs/kinds/comment",
                             {"enabled": False})
            assert got.status_code == 200, got.text
            # Through the API: org B's member cannot mute org A's project.
            b = _principal(f"b-{w.tag}@prefs-r8.test", promoted.org_b, unrestricted=True)
            _user(promoted, promoted.org_b, b.email)
            refused = await call(b, "PUT", f"/projects/notifications/prefs/projects/{w.root}",
                                 {"muted": True})
            assert refused.status_code == 404
        # As the non-owner role, bound to org B.
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": promoted.org_b})
            seen = c.execute(text(
                "SELECT count(*) FROM pm_notification_prefs WHERE member_email = :m"),
                {"m": w.w_email}).scalar()
            assert seen == 0
            gone = c.execute(text(
                "DELETE FROM pm_notification_prefs WHERE member_email = :m"),
                {"m": w.w_email}).rowcount
            assert gone == 0
        with pytest.raises(DBAPIError), app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": promoted.org_b})
            c.execute(text(
                "INSERT INTO pm_notification_prefs (organization_id, member_email, kind) "
                "VALUES (CAST(:o AS uuid), :m, 'status_changed')"),
                {"o": promoted.org_a, "m": w.w_email})
        # Org A's row is still there, and still the only one.
        left = _rows(promoted, "SELECT kind FROM pm_notification_prefs WHERE member_email = :m",
                     m=w.w_email)
        assert [r.kind for r in left] == ["comment"]
