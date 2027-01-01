"""Task 7122 — a finished project takes its open tasks off each list (R8).

Spec: ``project-docs/specs/project_management_app.md`` §9.8.5 (owner ruling,
2026-12-29). The one clause is ``core.on_lists_clause``.

Each test runs the REAL routes as a NON-privileged role on a promoted catalog
of its own, so FORCE RLS binds every read. A change of the run state goes
through ``PATCH /projects/nodes/{id}``, the write the app makes.

The world. One organization holds A and B. A second one holds C, who types
A's address onto a task of a finished project of their own.

* ``space`` > ``web`` > ``sub``: ``web`` holds an open, overdue task of A with
  a block today, a subtask of A, a task of B, a task of B that A waits on, a
  finished task of A, a task with no assignee, and a filed task. ``sub`` holds
  one task of A.
* ``space`` > ``paused`` (on hold) and ``queued``: one task of A each.
* ``space`` > ``hush`` (B only) > ``open_child`` (all) > ``vault``. A cannot see
  ``hush``. ``vault`` is sealed, so A cannot see its open task of B.

**The mutations (R7).** Commit before each.

* M1. ``core.on_lists_clause`` returns ``TRUE``. The tests of the lists go red.
* M2. ``_FINISHED_SQL`` drops its recursive arm. ``test_a_parent_*`` goes red.
* M3. ``item_lens.fetch_item`` drops ``finished=True``. ``test_one_task_*``.
* M4. ``open_tasks_leaving`` drops ``task_visibility_clause``. ``test_the_count_says_*``.
* M5. ``compute_load`` drops the clause. ``test_the_load_of_a_person_*``.
* M6. ``item_lens._ASSIGNEE_LOAD_SQL`` drops the clause. The same test.
* M7. ``personal.member_contexts`` drops the clause. ``test_the_contexts_*``.
* M8. ``finished_home`` gives a hidden parent's state. ``test_a_hidden_parent_*``.
* M9. ``personal.list_my_areas`` drops the clause. ``test_the_count_of_an_area_*``.

* M10. ``personal.led_projects_for`` drops ``closed``. ``test_a_project_i_lead_*``.
* M11. ``tree.portfolio_counts_sql`` drops the clause. ``test_the_home_*``.

* M12. ``tasks._task_scope`` drops the ``on_lists`` arm.
  ``test_the_task_read_takes_the_rule_only_on_request``.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import functools
import re
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, get_current_user, require_authenticated
from acb_auth import access as access_module
from acb_auth.access import invalidate as invalidate_access
from fastapi import Depends, FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._projects_clone import clone_name
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import alter_role
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_projects_mine_r8 import _DB_GATE, _URL, _board, _drop_database, _Seeder

pytestmark = _DB_GATE

_APP_ROLE = "acb_app_finproj"
_APP_PW = "finproj_scratch_pw"
INTERNAL = "finished-project-internal-token"
DOMAIN = "finproj.test"
A, B, C = (f"{n}@{DOMAIN}" for n in ("alice", "bob", "carol"))

#: The open tasks of A below ``web``, by key.
WEB_A = {"copy", "quotes", "checklist"}
#: What stays on A's lists whatever the state of ``web`` is.
REST_A = {"paused", "queued", "own", "child"}


def _seed_nodes(s: _Seeder) -> SimpleNamespace:
    def below(name: str, parent: str, **kw: Any) -> SimpleNamespace:
        node = _board(s, name, by=B, **kw)
        s.one("UPDATE pm_projects SET parent_project_id = CAST(:p AS uuid)"
              " WHERE id = CAST(:i AS uuid) RETURNING id", p=parent, i=node.id)
        return node

    space = _board(s, "Space", by=B, grant_to="org")
    private = _board(s, "Private space", by=B, grant_to=B)
    web = below("Website redesign", space.id)
    hush = below("Hush", private.id)
    open_child = below("Open child", hush.id, grant_to="org")
    vault = below("Vault", open_child.id)
    s.one("UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:i AS uuid)"
          " RETURNING id", i=vault.id)
    return SimpleNamespace(
        space=space, web=web, sub=below("Launch checklist", web.id),
        paused=below("Paused work", space.id), queued=below("Queued work", space.id),
        empty=below("Old brochure", space.id), hush=hush,
        open_child=open_child, vault=vault,
        own=_board(s, "Alice root", by=A, personal_owner=A, grant_to=A),
    )


@pytest.fixture(scope="module")
def world():
    admin_url = make_url(_URL)
    dedicated = clone_name(admin_url.database or "", "finproj")
    _clone_promoted_database(admin_url, dedicated)
    ded = admin_url.set(database=dedicated)
    with create_engine(ded, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                      "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        for grant in (f'CONNECT ON DATABASE "{dedicated}"', "USAGE ON SCHEMA public",
                      "SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public",
                      "USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public"):
            c.execute(text(f"GRANT {grant} TO {_APP_ROLE}"))
    eng = create_engine(ded, future=True)
    org, org_c = (str(uuid.uuid4()) for _ in range(2))
    with eng.begin() as c:
        for oid, slug in ((org, "fin-one"), (org_c, "fin-two")):
            c.execute(text("INSERT INTO organization (id, slug, display_name)"
                           " VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
    s = _Seeder(eng, org, "fin")
    perms = ["feature:projects", "feature:tasks", "feature:people"]
    # The routes count from 1, so the seeds take the high numbers.
    s.number = 9000
    s.member(A, perms)
    s.member(B, [*perms, "admin:members:read"])
    n = _seed_nodes(s)
    now = datetime.now(UTC)
    t: dict[str, str] = {}

    def add(key: str, node: SimpleNamespace, who: str | None, *, lane: str = "todo",
            root: str | None = None, **kw: Any) -> None:
        t[key] = s.task(key, node.id, getattr(node, lane), by=B, assignee=who, **kw)
        s.one("UPDATE pm_tasks SET root_project_id = CAST(:r AS uuid)"
              " WHERE id = CAST(:i AS uuid) RETURNING id", r=root or n.space.id, i=t[key])

    late = now - timedelta(days=2)
    add("copy", n.web, A, due=late)
    add("quotes", n.web, A)
    s.one("UPDATE pm_tasks SET parent_task_id = CAST(:p AS uuid),"
          " origin = '{\"kind\": \"email\", \"email_id\": \"m1\", \"thread_id\": \"th1\"}'"
          " WHERE id = CAST(:i AS uuid) RETURNING id", p=t["copy"], i=t["quotes"])
    add("photos", n.web, B, due=late)
    add("chased", n.web, B)
    s.waiting(t["chased"], A)
    add("finished", n.web, A, lane="done")
    s.one("UPDATE pm_tasks SET completed_at = now() WHERE id = CAST(:i AS uuid)"
          " RETURNING id", i=t["finished"])
    add("nobody", n.web, None)
    add("filed", n.web, A, archived=True)
    add("checklist", n.sub, A)
    add("paused", n.paused, A)
    add("queued", n.queued, A)
    add("child", n.open_child, A, root=n.hush.id)
    add("sealed", n.vault, B, root=n.hush.id)
    add("own", n.own, None, root=n.own.id)
    # A's block on `copy`. It ended an hour ago, so the planner calls it late.
    s.one("INSERT INTO pm_task_personal (task_id, member_email, disposition, context,"
          " scheduled_start, scheduled_end, organization_id) VALUES (CAST(:t AS uuid), :m,"
          " 'NEXT', '@desk', :a, :b, CAST(:o AS uuid)) RETURNING task_id",
          t=t["copy"], m=A, a=now - timedelta(hours=2), b=now - timedelta(hours=1), o=org)

    sc = _Seeder(eng, org_c, "finc")
    sc.member(C, perms)
    other = _board(sc, "Other org", by=C, grant_to="org")
    t["c_own"] = sc.task("c_own", other.id, other.todo, by=C, assignee=C)
    t["c_for_a"] = sc.task("c_for_a", other.id, other.todo, by=C, assignee=A)

    yield SimpleNamespace(
        admin=eng, org=org, org_c=org_c, t=t, n=n, other=other,
        names={v: k for k, v in t.items()},
        app_dsn=admin_url.set(database=dedicated, username=_APP_ROLE, password=_APP_PW)
        .render_as_string(hide_password=False),
    )
    eng.dispose()
    _drop_database(admin_url, dedicated)


def _set_all(world) -> None:
    """Each node back to its first state, past the routes."""
    first = {world.n.paused.id: "on_hold", world.n.queued.id: "queued"}
    for org in (world.org, world.org_c):
        with world.admin.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
            for (pid,) in c.execute(text(
                "SELECT id::text FROM pm_projects WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": org}).fetchall():
                c.execute(text("UPDATE pm_projects SET status = :s WHERE id = CAST(:i AS uuid)"),
                          {"s": first.get(pid, "active"), "i": pid})


@pytest.fixture
def armed(monkeypatch, world):
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    _set_all(world)
    try:
        yield world
    finally:
        _set_all(world)
        invalidate_access()


@functools.cache
def _gateway() -> FastAPI:
    from gateway.calendar_sync import task_out
    from gateway.routes.people import router as people_router
    from gateway.routes.projects import personal
    from gateway.routes.projects import router as projects_router
    from gateway.routes.projects.planning import LENS_SOURCE
    from gateway.routes.tasks.item_source import item_source

    app = FastAPI(dependencies=[require_authenticated(public=frozenset())])
    app.include_router(projects_router)
    app.include_router(people_router)

    @app.get("/probe/{what}")
    async def probe(what: str, tid: str = "", user: UserContext = Depends(get_current_user)):
        """The readers that have no route of their own, each as its caller runs it."""
        now, who = datetime.now(UTC), str(user.email).lower()
        if what == "due":
            return [r["id"] for r in (await personal.my_due_tasks(user, limit=50))["rows"]]
        if what == "handled":
            since = now - timedelta(days=1)
            return [r["id"] for r in
                    (await personal.my_completed_since(user, since, limit=50))["rows"]]
        if what == "ahead":
            days = [(now + timedelta(days=d)).date() for d in range(-3, 3)]
            got = await personal.my_due_ahead(
                user, now - timedelta(days=3), now + timedelta(days=3), limit=50,
                days=days, zone="UTC")
            return [r["id"] for r in got["rows"]]
        async with personal._tenant_session() as db:
            src = item_source()
            if what == "load":
                from gateway.routes.people.core import compute_load
                roster = {r.em: r.n for r in await src.assignee_load(db, who)}
                return {"person": (await compute_load(db, A))["open_tasks"],
                        "roster": roster.get(A, 0)}
            if what == "contexts":
                return {r.context: int(r.total) for r in await personal.member_contexts(db, who)}
            if what == "day":
                rows = await LENS_SOURCE.scheduled_today(
                    db, who, now - timedelta(days=1), now + timedelta(days=1))
            elif what == "overdue":
                rows = await LENS_SOURCE.overdue(db, who, now)
            elif what == "open":
                rows = await src.open_items(db, who, 50)
            elif what == "thread":
                rows = await src.items_by_origin(db, who, "thread_id", "th1")
            elif what == "captured":
                row = await src.find_by_origin(db, who, "email_id", "m1")
                rows = [row] if row else []
            elif what == "item":
                rows = [await src.fetch_item(db, who, tid)]
            elif what == "calendar_out":
                plan = await task_out.plan(
                    db, str(user.organization_id), "00000000-0000-0000-0000-000000000000",
                    who, now)
                return [d.task_id for d, _link in plan["push"]]
            else:
                raise AssertionError(what)
            return [str(r.id) for r in rows]

    return app


async def _call(world, email: str, method: str, path: str, *, want: int = 200,
                json: Any = None, **params: Any) -> Any:
    headers = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": email}

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_gateway()), base_url="http://gw",
        ) as client:
            return await client.request(method, path, headers=headers, params=params, json=json)

    async with tenant_engine_scope(world.app_dsn):
        r = await asyncio.create_task(go())
    assert r.status_code == want, (email, path, params, r.status_code, r.text)
    return r.json()


async def _state(world, node: SimpleNamespace, state: str, who: str = B) -> Any:
    return await _call(world, who, "PATCH", f"/projects/nodes/{node.id}", json={"status": state})


def _keys(world, rows: Any) -> set[str]:
    ids = {r if isinstance(r, str) else (r.get("task") or r)["id"] for r in rows}
    return {world.names.get(i, i) for i in ids}


def _window() -> dict[str, str]:
    today = datetime.now(UTC).date()
    return {"from": (today - timedelta(days=5)).isoformat(),
            "to": (today + timedelta(days=5)).isoformat()}


async def _lists(world, who: str) -> dict[str, set[str]]:
    """Each list of a member's open work, by name."""
    async def rows(path: str, **params: Any) -> set[str]:
        return _keys(world, (await _call(world, who, "GET", path, **params))["rows"])

    out = {
        "my tasks": await rows("/projects/tasks", scope="mine", page_size=100),
        "assigned": await rows("/projects/assigned-to-me", page_size=100),
        "inbox": await rows("/projects/my/inbox", page_size=100),
        "waiting": await rows("/projects/my/inbox", page_size=100, disposition="WAITING"),
        "month": await rows("/projects/calendar", scope="mine", **_window()),
        "blocks": await rows("/projects/my/calendar", start=_window()["from"],
                             end=_window()["to"]),
        "today": _keys(world, (await _call(
            world, who, "GET", "/projects/my/today", with_tasks="true")).get("rows") or []),
    }
    for what in ("due", "ahead", "day", "overdue", "open", "thread", "calendar_out"):
        out[what] = _keys(world, await _call(world, who, "GET", f"/probe/{what}"))
    return out


WEB_KEYS = WEB_A | {"photos", "chased", "nobody"}


async def test_the_lists_hold_the_open_work_of_an_active_project(armed):
    """The control. With no finished project each list shows its row, so the
    tests below prove that the clause takes it away."""
    got = await _lists(armed, A)
    assert got["my tasks"] == WEB_A | REST_A | {"chased", "finished"}
    assert got["assigned"] == WEB_A | (REST_A - {"own"})
    assert got["inbox"] >= WEB_A and got["waiting"] == {"chased"}
    for name in ("month", "blocks", "today", "due", "ahead", "day", "overdue", "calendar_out"):
        assert "copy" in got[name], name
    assert got["thread"] == {"quotes"} and got["open"] >= WEB_A
    assert "photos" in (await _lists(armed, B))["my tasks"]


@pytest.mark.parametrize("state", ["done", "stopped"])
async def test_a_finished_project_takes_its_open_work_off_each_list(armed, state):
    await _state(armed, armed.n.web, state)
    for who in (A, B):
        for name, keys in (await _lists(armed, who)).items():
            assert not keys & WEB_KEYS, (who, name)
    mine = (await _lists(armed, A))["my tasks"]
    assert mine == REST_A | {"finished"}, "finished, paused and queued work stays"
    done = await _call(armed, A, "GET", "/projects/my/inbox", include_done="true", page_size=100)
    assert "finished" in _keys(armed, done["rows"])
    handled = await _call(armed, A, "GET", "/probe/handled")
    assert _keys(armed, handled) == {"finished"}


async def test_a_parent_that_is_finished_takes_the_work_of_an_active_child(armed):
    await _state(armed, armed.n.web, "done")
    assert "checklist" not in (await _lists(armed, A))["my tasks"]
    row = await _call(armed, A, "GET", f"/projects/nodes/{armed.n.sub.id}")
    assert row["status"] == "active", "the child keeps its own state"


async def test_the_counts_of_the_overview_and_of_people_follow(armed):
    async def counts() -> tuple[int, int, int]:
        body = await _call(armed, A, "GET", "/projects/my/summary")
        people = await _call(armed, B, "GET", "/people/dashboard")
        mine = [r for r in people["rows"] if (r["email"] or "").lower() == A]
        total = body.get("totals", body)
        return total["overdue"], total["tasks"], mine[0]["open_tasks"] if mine else 0

    late, tasks, _load = await counts()
    await _state(armed, armed.n.web, "done")
    late2, tasks2, _load2 = await counts()
    assert late - late2 == 1
    assert tasks - tasks2 == len(WEB_A | {"chased"})


@pytest.mark.parametrize("state", ["done", "stopped"])
async def test_the_load_of_a_person_is_the_open_work_on_the_lists(armed, state):
    """The person panel, People search and the assignee picker read
    ``compute_load``. The clarify roster reads ``assignee_load``. Both follow
    the work list of the person."""
    mine = WEB_A | (REST_A - {"own"})  # `own` has no assignee
    async def load() -> dict:
        return await _call(armed, B, "GET", "/probe/load")

    assert await load() == {"person": len(mine), "roster": len(mine)}
    await _state(armed, armed.n.web, state)
    left = len(mine - WEB_A)
    assert await load() == {"person": left, "roster": left}
    await _state(armed, armed.n.web, "active")
    assert await load() == {"person": len(mine), "roster": len(mine)}


async def test_the_contexts_of_a_member_follow_the_lists(armed):
    assert await _call(armed, A, "GET", "/probe/contexts") == {"@desk": 1}
    await _state(armed, armed.n.web, "done")
    assert await _call(armed, A, "GET", "/probe/contexts") == {}


@pytest.mark.parametrize("state", ["done", "stopped"])
async def test_the_count_of_an_area_follows_the_lists(armed, state):
    """The sidebar of My tasks shows this count beside the list of the Area."""
    area = await _call(armed, A, "POST", "/projects/my/areas", want=201,
                       json={"name": f"Garden {state}"})

    async def count() -> int:
        rows = (await _call(armed, A, "GET", "/projects/my/areas"))["rows"]
        return next(r["open_tasks"] for r in rows if r["id"] == area["id"])

    node = SimpleNamespace(id=area["id"])
    try:
        await _call(armed, A, "POST", "/projects/tasks", want=201,
                    json={"project_id": area["id"], "title": "Weed the beds"})
        assert await count() == 1
        await _state(armed, node, state, who=A)
        assert await count() == 0
        await _state(armed, node, "active", who=A)
        assert await count() == 1
    finally:
        with armed.admin.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": armed.org})
            c.execute(text("DELETE FROM pm_projects WHERE id = CAST(:i AS uuid)"),
                      {"i": area["id"]})


@pytest.mark.parametrize("state", ["done", "stopped"])
async def test_a_project_i_lead_counts_no_work_when_it_is_finished(armed, state):
    n = armed.n

    async def led() -> dict[str, tuple[int, bool, int]]:
        rows = (await _call(armed, A, "GET", "/projects/my/led"))["rows"]
        return {r["id"]: (r["open_tasks"], r["off_lists"], len(r["my_tasks"])) for r in rows}

    def lead(who: str | None) -> None:
        with armed.admin.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": armed.org})
            c.execute(text("UPDATE pm_projects SET lead = :w WHERE id = ANY(CAST(:i AS uuid[]))"),
                      {"w": who, "i": [n.web.id, n.sub.id, n.paused.id]})

    lead(A)
    try:
        before = await led()
        assert before[n.web.id][0] > 0 and before[n.web.id][1] is False
        assert before[n.sub.id][0] == 1 and before[n.paused.id] == (1, False, 1)
        await _state(armed, n.web, state)
        # ``sub`` is active, and its parent is finished.
        assert await led() == {n.web.id: (0, True, 0), n.sub.id: (0, True, 0),
                               n.paused.id: (1, False, 1)}
    finally:
        lead(None)


async def test_the_home_counts_no_late_work_of_a_finished_project(armed):
    async def late() -> tuple[tuple[int, ...], tuple[int, ...], int]:
        body = await _call(armed, B, "GET", "/projects/summary")
        row = next(r for r in body["project_rows"] if r["id"] == armed.n.web.id)
        tile = next(c for c in body["children"] if c["id"] == armed.n.space.id)
        totals = body["home_totals"]
        return ((totals["overdue"], tile["overdue_live"], totals["due_next_7d"]),
                (row["overdue"], row["overdue"], row["due_next_7d"]), tile["overdue"])

    def due_soon(when: datetime | None) -> None:
        with armed.admin.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": armed.org})
            c.execute(text("UPDATE pm_tasks SET due_at = :d WHERE id = CAST(:i AS uuid)"),
                      {"d": when, "i": armed.t["quotes"]})

    due_soon(datetime.now(UTC) + timedelta(days=3))
    try:
        total, row, report = await late()
        assert min(row) >= 1
        await _state(armed, armed.n.web, "done")
        # The report of the space keeps the work, as the summary of the node does.
        assert await late() == (
            tuple(a - b for a, b in zip(total, row, strict=True)), (0, 0, 0), report)
    finally:
        due_soon(None)


async def test_a_reopen_brings_each_task_back_with_its_overlay(armed):
    before = await _lists(armed, A)
    one = await _call(armed, A, "GET", f"/projects/my/tasks/{armed.t['copy']}")
    for state in ("active", "queued", "on_hold"):
        await _state(armed, armed.n.web, "stopped")
        assert "copy" not in (await _lists(armed, A))["my tasks"]
        await _state(armed, armed.n.web, state)
        assert await _lists(armed, A) == before, state
    again = await _call(armed, A, "GET", f"/projects/my/tasks/{armed.t['copy']}")
    keep = ("disposition", "context", "scheduled_start", "scheduled_end", "updated_at")
    assert {k: one[k] for k in keep} == {k: again[k] for k in keep}


async def test_no_task_row_is_written(armed):
    def stamps() -> list[Any]:
        with armed.admin.connect() as c:
            return c.execute(text(
                "SELECT id, updated_at, fields_at, status_id, xmin::text FROM pm_tasks"
                " ORDER BY id")).fetchall()

    before = stamps()
    for state in ("done", "stopped", "active"):
        await _state(armed, armed.n.web, state)
    assert stamps() == before


async def test_one_task_of_a_finished_project_still_opens(armed):
    await _state(armed, armed.n.web, "done")
    tid = armed.t["copy"]
    assert (await _call(armed, A, "GET", f"/projects/tasks/{tid}"))["id"] == tid
    assert (await _call(armed, A, "GET", f"/projects/my/tasks/{tid}"))["id"] == tid
    assert _keys(armed, await _call(armed, A, "GET", "/probe/item", tid=tid)) == {"copy"}
    # The capture finds the task of the email, and makes no second copy.
    assert _keys(armed, await _call(armed, A, "GET", "/probe/captured")) == {"quotes"}
    back = await _call(armed, A, "POST", f"/projects/my/tasks/{tid}/organize",
                       json={"kind": "next", "disposition": "NEXT", "context": "@desk",
                             "next_action": "Open the file"})
    assert back["id"] == tid and "finished_project" not in back


async def test_the_project_and_the_archive_still_show_the_work(armed):
    await _state(armed, armed.n.web, "done")
    board = await _call(armed, A, "GET", "/projects/tasks", project_id=armed.n.web.id,
                        page_size=100)
    # Every open task and the finished one. The filed one stays out, as before.
    assert _keys(armed, board["rows"]) == (WEB_KEYS - {"checklist"}) | {"finished"}
    mine = await _call(armed, A, "GET", "/projects/tasks", project_id=armed.n.web.id,
                       scope="mine", page_size=100)
    assert {"copy", "quotes"} <= _keys(armed, mine["rows"])
    filed = await _call(armed, A, "GET", "/projects/tasks", scope="mine",
                        archived_only="true", page_size=100)
    assert _keys(armed, filed["rows"]) == {"filed"}


@pytest.mark.parametrize("state", ["done", "stopped"])
async def test_the_task_read_takes_the_rule_only_on_request(armed, state):
    """Task 7243. ``on_lists`` is the word of the MCP ``my_work``. Without it
    the read by assignee keeps its answer, because a board sends that too."""
    async def read(**more: Any) -> tuple[set[str], int]:
        body = await _call(armed, A, "GET", "/projects/tasks", assignee=A,
                           page_size=100, **more)
        return _keys(armed, body["rows"]), body["total"]

    every = WEB_A | (REST_A - {"own"}) | {"finished"}
    assert await read(on_lists="true") == (every, len(every))
    await _state(armed, armed.n.web, state)
    # `web` and its child `sub` are off the lists. The finished task stays.
    left = (REST_A - {"own"}) | {"finished"}
    assert await read(on_lists="true") == (left, len(left))
    assert await read() == (every, len(every))


async def test_the_answer_of_the_act_holds_the_count_and_the_state_before(armed):
    n = armed.n
    # copy, quotes, photos, chased, nobody and checklist. Not the finished one
    # and not the filed one.
    assert (await _state(armed, n.web, "done"))["finished"] == {
        "open_tasks": 6, "previous_status": "active"}
    # They are off the lists already, so a second act counts none of them.
    assert (await _state(armed, n.web, "stopped"))["finished"] == {
        "open_tasks": 0, "previous_status": "done"}
    assert "finished" not in await _state(armed, n.web, "stopped"), "the state did not move"
    assert "finished" not in await _state(armed, n.web, "active")
    # A sub-project that was done before is not counted again.
    assert (await _state(armed, n.sub, "done"))["finished"]["open_tasks"] == 1
    assert (await _state(armed, n.web, "done"))["finished"]["open_tasks"] == 5
    assert (await _state(armed, n.empty, "done"))["finished"]["open_tasks"] == 0
    assert (await _state(armed, n.paused, "stopped"))["finished"] == {
        "open_tasks": 1, "previous_status": "on_hold"}


async def test_the_count_says_nothing_of_a_task_the_member_cannot_see(armed):
    """``open_child`` holds a task of A, and the sealed ``vault`` below it holds
    an open task of B. A finishes ``open_child`` and sees a count of 1."""
    tid = armed.t["sealed"]
    await _call(armed, A, "GET", f"/projects/tasks/{tid}", want=404)
    body = await _state(armed, armed.n.open_child, "done", who=A)
    assert body["finished"]["open_tasks"] == 1


async def test_an_add_names_the_finished_project_and_the_ones_to_reopen(armed):
    n = armed.n

    async def add(node: SimpleNamespace, who: str = A, **extra: Any) -> dict:
        body = await _call(armed, who, "POST", "/projects/tasks", want=201,
                           json={"project_id": node.id, "title": "New one", **extra})
        await _call(armed, who, "DELETE", f"/projects/tasks/{body['id']}")
        return body

    assert "finished_project" not in await add(n.sub)
    await _state(armed, n.web, "done")
    want = {"name": "Website redesign", "state": "done", "reopen": [n.web.id]}
    assert (await add(n.web))["finished_project"] == want
    assert (await add(n.sub))["finished_project"] == want, "a parent counts too"
    # A task that is added as done shows in the Done view, so nothing is said.
    assert "finished_project" not in await add(n.web, status_id=n.web.done)
    await _state(armed, n.sub, "stopped")
    both = (await add(n.sub))["finished_project"]
    assert both == {"name": "Launch checklist", "state": "stopped",
                    "reopen": [n.sub.id, n.web.id]}
    steps = await _call(armed, A, "POST", f"/projects/my/tasks/{armed.t['copy']}/subtasks",
                        want=201, json={"titles": ["A step"]})
    assert steps["finished_project"] == want
    await _call(armed, A, "DELETE", f"/projects/tasks/{steps['created'][0]}")


async def test_a_hidden_parent_is_never_named(armed):
    await _state(armed, armed.n.hush, "done")
    assert "child" not in (await _lists(armed, A))["my tasks"]
    body = await _call(armed, A, "POST", "/projects/tasks", want=201,
                       json={"project_id": armed.n.open_child.id, "title": "New one"})
    # "Open child" is active, so no state is given with its name.
    assert body["finished_project"] == {"name": "Open child", "state": None, "reopen": []}
    assert "Hush" not in str(body)
    await _call(armed, A, "DELETE", f"/projects/tasks/{body['id']}")


async def test_a_visible_finished_project_below_a_hidden_one_keeps_its_state(armed):
    """The nearest finished project is visible, so the words are true of it. A
    reopen of it alone brings nothing back, so none is offered."""
    await _state(armed, armed.n.hush, "done")
    await _state(armed, armed.n.open_child, "stopped", who=A)
    body = await _call(armed, A, "POST", "/projects/tasks", want=201,
                       json={"project_id": armed.n.open_child.id, "title": "New one"})
    await _call(armed, A, "DELETE", f"/projects/tasks/{body['id']}")
    assert body["finished_project"] == {"name": "Open child", "state": "stopped", "reopen": []}


async def test_a_move_into_a_finished_project_says_so(armed):
    n, tid = armed.n, armed.t["queued"]
    await _state(armed, n.web, "done")
    try:
        body = await _call(armed, B, "POST", f"/projects/tasks/{tid}/move",
                           json={"project_id": n.web.id})
        assert body["finished_project"]["reopen"] == [n.web.id]
        back = await _call(armed, B, "POST", f"/projects/tasks/{tid}/move",
                           json={"project_id": n.queued.id})
        assert "finished_project" not in back
        many = await _call(armed, B, "POST", "/projects/tasks/move", json={
            "task_ids": [tid], "destination_project_id": n.web.id, "accept_drops": True})
        assert many["finished_project"]["name"] == "Website redesign"
    finally:
        await _call(armed, B, "POST", f"/projects/tasks/{tid}/move",
                    json={"project_id": n.queued.id})


async def test_a_second_organization_is_not_touched(armed):
    await _state(armed, armed.n.web, "done")
    assert (await _lists(armed, C))["my tasks"] == {"c_own"}
    assert "c_for_a" not in (await _lists(armed, A))["my tasks"]


def test_the_clause_is_one_and_binds_the_tenant():
    from gateway.routes.projects import core

    clause = core.on_lists_clause("t")
    assert core._FINISHED_SQL in clause
    assert set(re.findall(r"(?<!:):(\w+)", clause)) == {"vis_org"}
    assert core.FINISHED_STATES == ("done", "stopped")
