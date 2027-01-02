"""WS-39 EM-2: the plan door of Projects, its undo and its read (R8).

Spec: ``project-docs/specs/project_management_app.md`` §13.10.5. Migration: the
file that creates ``pm_plan_applies``, found by CONTENT (R1). Routes:
``gateway/routes/projects/plan_apply.py``.

**Hermetic.** The migration text, the flag, the mounted routes, and each
refusal of the body: an id with a new value, a loop in ``after``, the caps.

**R8** (the class carries ``_DB_GATE``). The real ``/projects`` router runs on
a promoted catalog of its own, as a NON-privileged role, with two
organizations. ALICE makes each space, so she is its project admin. BOB is a
plain member. CAROL and DAN are in the organization and have no way in to a
closed space. EVE is in the other organization.

Run::

    export METORITE_SCRATCH_SLOT=<slot>
    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_plan_apply_r8.py -v -rs

**The mutations (R7).** Commit first, and restore from HEAD. ``A`` is
``plan_apply.py``.

* M1. ``A`` ``_write``: before ``writer.moves``, ``await db.commit()`` and a new
  bind of the tenant -> ``test_one_failure_leaves_no_row``. The commit alone
  drops the bind, and then most of the suite is red for that reason.
* M2. The policy of ``pm_plan_applies`` with ``USING (true)``, in the migration
  AND in ``generated/04_policies.sql`` -> ``test_the_table_is_closed_to_another_org``.
* M3. ``A`` ``_visible``: no ``task_visibility_clause`` ->
  ``test_a_hidden_task_is_a_404_and_writes_nothing``.
* M4. ``A`` ``_check_old_task``: return before the parent rule ->
  ``test_a_subtask_of_a_normal_task_is_refused_in_words``.
* M5. ``A`` ``_left_reason``: no ``_changed`` test ->
  ``test_the_undo_leaves_what_somebody_changed``.
* M6. ``A`` ``_undo_in``: no test of ``holds`` ->
  ``test_the_undo_never_hides_the_work_of_another_member``.
* M7. ``A`` ``_check_people``: no ``_need_access`` ->
  ``test_a_new_person_needs_a_confirm_and_the_undo_takes_the_access_back``.
* M8. ``A`` ``TOUCH_REASONS`` without one type -> the case of that type in
  ``test_the_undo_leaves_what_somebody_wrote_on``.
* M9. ``A`` ``_TOUCHED_SQL`` without the arm of ``pm_task_links`` -> its case
  ``linked_in``. A link of the member that counts too ->
  ``test_the_undo_takes_all_of_it_back_once``.
* M10. ``A`` ``_undo_in``: no ``delete_task_link`` ->
  ``test_a_task_that_stays_waits_for_no_archived_task``. The link asked for by
  ``link["to"]`` -> ``test_a_merge_does_not_hide_a_link_of_the_plan``.
* M11. ``A`` ``_undo_members``: no ``if again`` ->
  ``test_the_undo_keeps_an_access_that_somebody_gave_again``.
* M12. ``A`` ``_undo_members``: a person with no grant goes in ``members_kept``
  -> ``test_the_undo_does_not_name_a_person_whose_access_is_gone``.
* M13. ``A`` ``_undo_in``: ``_touched`` before ``_lock_tasks`` ->
  ``test_the_undo_sees_a_write_that_was_still_open_when_it_began``.
* M14. ``A`` ``_TOUCHED_SQL``: no ``l.created_at > :since``, or no
  ``a.deleted_at IS NULL`` -> ``test_an_old_link_and_a_deleted_comment_keep_no_task``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.projects import plan_apply, write_fence
from gateway.routes.projects.flags import plan_view_allowed
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from tests.unit import test_h3_rls_promotion_rehearsal as h3
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import alter_role
from tests.unit.test_decisions import _app, _principal

_DB_GATE = h3._DB_GATE
_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "infra" / "postgres"
_APP_ROLE = "acb_app_em2plan"
_APP_PW = "em2plan_scratch_pw"
#: Every bound on a wait. Broken code goes red and never hangs.
_WAIT = 180

ROUTES = {
    ("POST", "/projects/plan/apply"),
    ("POST", "/projects/plan/undo"),
    ("GET", "/projects/nodes/{project_id}/plan"),
}


def _key() -> str:
    return f"k-{uuid.uuid4().hex}"


def _body(**parts: Any) -> plan_apply.PlanApplyIn:
    return plan_apply.PlanApplyIn.model_validate(
        {"project_id": str(uuid.uuid4()), "idempotency_key": _key(), **parts})


def _refused(**parts: Any) -> dict[str, Any]:
    with pytest.raises(HTTPException) as caught:
        plan_apply.read_plan(_body(**parts))
    assert caught.value.status_code == 422, caught.value.detail
    return caught.value.detail


def _t(key: str, *after: str, **more: Any) -> dict[str, Any]:
    return {"key": key, "title": f"Task {key}", **({"after": list(after)} if after else {}), **more}


# ── Hermetic ────────────────────────────────────────────────────────────────


def test_the_migration_is_an_expand_with_forced_rls_and_the_same_org_guard() -> None:
    found = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
             if "CREATE TABLE IF NOT EXISTS pm_plan_applies (" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, [p.name for p in found]
    sql = re.sub(r"--.*", "", found[0].read_text(encoding="utf-8"))
    assert "SET LOCAL lock_timeout" in sql
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN)\b|\bRENAME\b|\bGRANT\b", sql, re.IGNORECASE)
    assert "ALTER TABLE pm_plan_applies FORCE  ROW LEVEL SECURITY;" in sql
    assert sql.count("NULLIF(current_setting('app.tenant_id', true), '')::uuid") == 2
    assert "pm_same_org_ref('pm_projects', 'project_id')" in sql
    assert re.search(r"undone_at\s+TIMESTAMPTZ NULL", sql)
    assert re.search(r"CREATE UNIQUE INDEX IF NOT EXISTS uq_pm_plan_applies_key\s+"
                     r"ON pm_plan_applies \(organization_id, applied_by, idempotency_key\);", sql)


def test_the_flag_is_off_by_default_and_reads_a_list_or_a_star(monkeypatch) -> None:
    org, other = str(uuid.uuid4()), str(uuid.uuid4())
    settings = get_settings()
    assert type(settings).model_fields["projects_plan_view_orgs"].default == ""
    for raw, on, other_on in (
        ("", False, False), (f" {org.upper()} , x", True, False), ("*", True, True),
    ):
        monkeypatch.setattr(settings, "projects_plan_view_orgs", raw)
        assert (plan_view_allowed(org), plan_view_allowed(other)) == (on, other_on), raw
        assert not plan_view_allowed(None) and not plan_view_allowed("")


def test_each_route_is_mounted_and_reads_the_flag() -> None:
    from gateway.routes.projects import router

    mounted = {(m, r.path): r for r in router.routes for m in getattr(r, "methods", set())}
    for key in ROUTES:
        calls = {d.call for d in mounted[key].dependant.dependencies}
        assert plan_apply.require_plan_view in calls, key


def test_a_loop_in_after_is_refused_and_a_chain_comes_in_order() -> None:
    loop = _refused(tasks=[_t("a", "c"), _t("b", "a"), _t("c", "b"), _t("d")])
    assert loop["error"] == plan_apply.INVALID and "loop" in loop["message"]
    assert "loop" in _refused(tasks=[_t("a", "a")])["message"]
    plan = plan_apply.read_plan(_body(tasks=[_t("a", "b"), _t("b", "c"), _t("c")]))
    assert [t.key for t in plan.tasks] == ["c", "b", "a"]
    assert "not in the plan" in _refused(tasks=[_t("a", "nobody")])["message"]
    # The loop check of a later link walks MAX_DEPTH steps at most.
    chain = [_t("k0")] + [_t(f"k{i}", f"k{i - 1}") for i in range(1, plan_apply.MAX_DEPTH)]
    assert _refused(tasks=chain)["error"] == plan_apply.TOO_LARGE
    assert len(plan_apply.read_plan(_body(tasks=chain[:-1])).tasks) == plan_apply.MAX_DEPTH - 1


def test_each_cap_refuses_one_past_it() -> None:
    ms = [{"name": f"M{i}"} for i in range(11)]
    assert _refused(milestones=ms)["error"] == plan_apply.TOO_LARGE
    assert len(plan_apply.read_plan(_body(milestones=ms[:10])).milestones) == 10
    many = [_t(f"k{i}") for i in range(101)]
    # The cap counts the tasks of the whole call.
    split = {"milestones": [{"name": "M", "tasks": many[:60]}], "tasks": many[60:]}
    assert _refused(**split)["error"] == plan_apply.TOO_LARGE
    checks = [f"check {i}" for i in range(8)]
    assert _refused(milestones=[{"name": "M", "checks": checks}])["error"] == plan_apply.TOO_LARGE
    ok = plan_apply.read_plan(_body(milestones=[{"name": "M", "checks": checks[:7]}]))
    assert len(ok.milestones[0].contract["acceptance"]) == 7
    wide = [_t(f"k{i}") for i in range(21)] + [_t("z", *(f"k{i}" for i in range(21)))]
    assert _refused(tasks=wide)["error"] == plan_apply.TOO_LARGE


def test_a_row_of_old_work_takes_no_new_value() -> None:
    one, two = str(uuid.uuid4()), str(uuid.uuid4())
    for row in ({"task_id": one, "title": "New name"}, {"task_id": one, "due": "2027-01-01"}):
        assert "does not edit" in _refused(
            milestones=[{"milestone_id": two, "tasks": [row]}])["message"]
    assert "does not edit" in _refused(
        milestones=[{"milestone_id": two, "name": "X", "tasks": [_t("a")]}])["message"]
    assert "under a milestone" in _refused(tasks=[{"task_id": one}])["message"]
    twice = [{"name": "A", "tasks": [{"task_id": one}]}, {"name": "B", "tasks": [{"task_id": one}]}]
    assert "twice" in _refused(milestones=twice)["message"]
    assert "same key" in _refused(tasks=[_t("a"), _t("a")])["message"]
    assert "no work" in _refused(milestones=[{"milestone_id": two}])["message"]
    assert "no work" in _refused()["message"]
    assert "own milestone" in _refused(
        milestones=[{"milestone_id": two, "tasks": [_t("a", two)]}])["message"]
    for bad in ("2027-02-30", "tomorrow", "1700-01-01", "2027-01-01T10:00:00Z"):
        assert "calendar date" in _refused(tasks=[_t("a", due=bad)])["message"], bad
    assert _refused(tasks=[{"key": "a", "title": "x\x00y"}])["error"] == plan_apply.INVALID
    assert _refused(tasks=[_t(one)])["error"] == plan_apply.INVALID
    assert _refused(tasks=[{"key": "a", "title": "  "}])["error"] == plan_apply.INVALID


# ── R8 ──────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def world():
    if not h3._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(h3._URL)
    dedicated = f"{admin_url.database}_em2plan"
    h3._clone_promoted_database(admin_url, dedicated)
    mine = admin_url.set(database=dedicated)
    with create_engine(mine, isolation_level="AUTOCOMMIT", poolclass=NullPool).connect() as c:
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
    eng = create_engine(mine, future=True, poolclass=NullPool)
    ns = SimpleNamespace(
        eng=eng, org_a=str(uuid.uuid4()), org_b=str(uuid.uuid4()),
        app_url=admin_url.set(database=dedicated, username=_APP_ROLE, password=_APP_PW))
    for org, slug, people in (
        (ns.org_a, "em2-a", ("alice", "bob", "carol", "dan")), (ns.org_b, "em2-b", ("eve",)),
    ):
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("INSERT INTO organization (id, slug, display_name)"
                           " VALUES (:o, :s, :s)"), {"o": org, "s": slug})
            for name in people:
                email = f"{name}@em2.test"
                c.execute(text(
                    "INSERT INTO app_user (email, display_name, role, status, organization_id)"
                    " VALUES (:e, :n, 'employee', 'active', CAST(:o AS uuid))"),
                    {"e": email, "n": name.title(), "o": org})
                setattr(ns, name, _principal(email, org))
    yield ns
    eng.dispose()
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with maint.connect() as c:
        c.execute(text(h3._TERMINATE_SQL), {"d": dedicated})
        c.execute(text(f'DROP DATABASE IF EXISTS "{dedicated}"'))
    maint.dispose()


@pytest.fixture
def w(world, monkeypatch):
    """The world with the flag on, the member rule off, and the events kept."""
    settings = get_settings()
    monkeypatch.setattr(settings, "projects_plan_view_orgs", "*")
    monkeypatch.setattr(settings, "epic_contract_orgs", "*")
    monkeypatch.setattr(settings, "project_members_orgs", "")
    world.events = []

    async def keep(kind: str, payload: dict[str, Any]) -> None:
        world.events.append((kind, payload))

    monkeypatch.setattr(plan_apply, "emit", keep)
    return world


class _Client:
    def __init__(self, client: httpx.AsyncClient, users: dict[str, Any]) -> None:
        self.client, self.users = client, users

    async def __call__(self, user: Any, method: str, path: str, body: Any = None) -> httpx.Response:
        self.users[str(id(user))] = user
        return await asyncio.wait_for(self.client.request(
            method, f"/projects{path}", json=body, headers={"x-test-as": str(id(user))}), _WAIT)


@contextlib.asynccontextmanager
async def _session(w: Any):
    from acb_common.db import clear_tenant, release_tenant

    users: dict[str, Any] = {}
    scope = clear_tenant()
    try:
        async with (
            # asyncpg, the driver of the gateway: it types each bind.
            tenant_engine_scope(w.app_url.set(
                drivername="postgresql+asyncpg").render_as_string(hide_password=False)),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=_app(users)),
                              base_url="http://plan.test") as client,
        ):
            yield _Client(client, users)
    finally:
        release_tenant(scope)


def _all(w: Any, sql: str, **params: Any) -> list[Any]:
    with w.eng.connect() as c:
        return list(c.execute(text(sql), params))


def _exec(w: Any, sql: str, **params: Any) -> None:
    with w.eng.begin() as c:
        c.execute(text(sql), params)


def _state(w: Any) -> dict[str, Any]:
    """Every table that the door writes, and the task numbers."""
    tables = ("pm_plan_applies", "pm_tasks", "pm_epic_contracts", "pm_task_links",
              "pm_activities", "pm_project_grants", "pm_task_assignees", "pm_notifications",
              "pm_task_watchers")
    out = {t: _all(w, f"SELECT count(*) AS n FROM {t}")[0].n for t in tables}
    out["versions"] = _all(w, "SELECT id, updated_at, parent_task_id FROM pm_tasks ORDER BY id")
    return out


def _counter(w: Any, project: str) -> int:
    rows = _all(w, "WITH RECURSIVE up AS (SELECT id, parent_project_id FROM pm_projects"
                   " WHERE id = CAST(:p AS uuid) UNION ALL SELECT p.id, p.parent_project_id"
                   " FROM pm_projects p JOIN up ON p.id = up.parent_project_id)"
                   " SELECT last_value FROM pm_task_counters WHERE project_id IN"
                   " (SELECT id FROM up)", p=project)
    return rows[0].last_value if rows else 0


def _task(w: Any, tid: str) -> Any:
    return _all(w, "SELECT * FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=tid)[0]


async def _node(call: Any, user: Any, name: str, parent: str | None = None) -> str:
    body = {"name": name, **({"parent_project_id": parent} if parent else {})}
    made = await call(user, "POST", "/nodes", body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _place(call: Any, w: Any, *, closed: bool = False, who: Any = None,
                 members: tuple[Any, ...] = ()) -> SimpleNamespace:
    """A space of ALICE and a project in it. *closed* leaves only her in, and
    *members* get a plain grant."""
    who = who or w.alice
    tag = uuid.uuid4().hex[:8]
    space = await _node(call, who, f"Space {tag}")
    if closed:
        _exec(w, "DELETE FROM pm_project_grants WHERE project_id = CAST(:s AS uuid)", s=space)
        for person, role in ((who, "admin"), *((m, None) for m in members)):
            _exec(w, "INSERT INTO pm_project_grants (organization_id, project_id, subject,"
                     " created_by, role) VALUES (:o, :s, :e, :e, :r)",
                  o=who.organization_id, s=space, e=person.email, r=role)
    return SimpleNamespace(space=space, id=await _node(call, who, f"Project {tag}", space))


async def _add(call: Any, user: Any, project: str, title: str, **more: Any) -> str:
    made = await call(user, "POST", "/tasks", {"project_id": project, "title": title, **more})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _apply(call: Any, user: Any, project: str, key: str | None = None,
                 **parts: Any) -> httpx.Response:
    return await call(user, "POST", "/plan/apply",
                      {"project_id": project, "idempotency_key": key or _key(), **parts})


async def _ok(call: Any, user: Any, project: str, **parts: Any) -> dict[str, Any]:
    made = await _apply(call, user, project, **parts)
    assert made.status_code == 201, made.text
    return made.json()


async def _undo(call: Any, user: Any, plan: str) -> httpx.Response:
    return await call(user, "POST", "/plan/undo", {"plan_id": plan})


def _why(response: httpx.Response) -> dict[str, Any]:
    detail = response.json()["detail"]
    return detail if isinstance(detail, dict) else {"error": "", "message": str(detail)}


@_DB_GATE
class TestTheApply:
    async def test_one_press_makes_the_whole_plan(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            old = await _add(call, w.alice, at.id, "Old work")
            before = _counter(w, at.id)
            got = await _ok(call, w.alice, at.id, milestones=[{
                "name": "Online booking works", "date": "2027-02-20", "outcome": "People book.",
                "checks": ["A test booking works", "The mail arrives"], "out_of_scope": "Refunds",
                "tasks": [_t("b", "a", old), _t(
                    "a", description="Say **what**", assignee=" BOB@em2.test ",
                    start="2027-02-01", due="2027-02-10", estimate_mins=90,
                    important=True, leveraged=True), {"task_id": old}],
            }], tasks=[_t("loose", important=False)])
            assert got["replayed"] is False and got["undone_at"] is None and got["hidden"] == 0
            [milestone] = got["milestones"]
            assert (milestone["title"], milestone["made"]) == ("Online booking works", True)
            ids = {t["key"]: t["id"] for t in got["tasks"]}
            a, b, loose = (_task(w, ids[k]) for k in ("a", "b", "loose"))
            top = _task(w, milestone["id"])
            assert {str(a.parent_task_id), str(b.parent_task_id)} == {milestone["id"]}
            assert loose.parent_task_id is None and top.parent_task_id is None
            assert str(top.due_at.date()) == "2027-02-20" and str(a.due_at.date()) == "2027-02-10"
            assert (a.description, str(a.start_date)[:10], a.estimate_mins, a.importance,
                    a.leveraged) == ("Say **what**", "2027-02-01", 90, 2, True)
            assert loose.importance == 0 and b.importance is None
            assert got["moved"] == [{
                "id": old, "task_number": _task(w, old).task_number, "title": "Old work",
                "milestone_id": milestone["id"], "moved_from": None,
                "version": _task(w, old).updated_at.isoformat()}]
            assert str(_task(w, old).parent_task_id) == milestone["id"]
            # The numbers are one block of the space.
            assert sorted(t.task_number for t in (top, a, b, loose)) == list(
                range(before + 1, before + 5))
            links = {(str(r.source_task_id), str(r.target_task_id)) for r in _all(
                w, "SELECT * FROM pm_task_links WHERE link_type = 'blocks'"
                   " AND target_task_id = CAST(:b AS uuid)", b=ids["b"])}
            assert links == {(ids["a"], ids["b"]), (old, ids["b"])}
            [contract] = _all(w, "SELECT * FROM pm_epic_contracts WHERE task_id ="
                                 " CAST(:m AS uuid)", m=milestone["id"])
            assert contract.outcome == "People book." and len(contract.acceptance) == 2
            # §13.10.4 rule 7: the milestone has no assignee by itself.
            people = _all(w, "SELECT task_id, assignee FROM pm_task_assignees WHERE task_id ="
                             " ANY(CAST(:t AS uuid[]))", t=[milestone["id"], *ids.values()])
            assert [(str(r.task_id), r.assignee) for r in people] == [(ids["a"], "bob@em2.test")]
            # Rule 9: one plan id in the row of each task.
            marks = _all(w, "SELECT task_id, body FROM pm_activities"
                            " WHERE meta->>'plan_id' = :p", p=got["plan_id"])
            assert {(str(r.task_id), r.body) for r in marks} == {
                (milestone["id"], "Task created"), *((i, "Task created") for i in ids.values()),
                (old, "Task moved")}
            kinds = [k for k, _ in w.events]
            assert (kinds.count("pm.task.created"), kinds.count("pm.task.assigned"),
                    kinds.count("pm.task.moved")) == (4, 1, 1)

    async def test_a_name_is_enough_and_a_milestone_that_exists_takes_more(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            first = await _ok(call, w.alice, at.id, milestones=[{"name": "Launch"}])
            mid = first["milestones"][0]["id"]
            assert _all(w, "SELECT 1 FROM pm_epic_contracts WHERE task_id = CAST(:m AS uuid)",
                        m=mid) == []
            more = await _ok(call, w.alice, at.id,
                             milestones=[{"milestone_id": mid.upper(), "tasks": [_t("a")]}])
            assert more["milestones"][0] | {"title": "Launch", "made": False} == more[
                "milestones"][0]
            assert str(_task(w, more["tasks"][0]["id"]).parent_task_id) == mid

    async def test_one_failure_leaves_no_row(self, w, monkeypatch):
        """The last write fails, after the milestone, the tasks, a link, a new
        member and the claim. Nothing stays, and the same key works again."""
        async with _session(w) as call:
            monkeypatch.setattr(get_settings(), "project_members_orgs", "*")
            at = await _place(call, w, closed=True)
            old = await _add(call, w.alice, at.id, "Old work")
            parts = {"confirm_access": [w.carol.email], "milestones": [{
                "name": "Launch", "checks": ["It works"],
                "tasks": [_t("a", assignee=w.carol.email), _t("b", "a"), {"task_id": old}]}]}
            before, key = _state(w), _key()
            real, reached = plan_apply.move_task_in, []

            async def broken(*args: Any, **kwargs: Any) -> Any:
                await real(*args, **kwargs)
                reached.append(True)
                raise HTTPException(status_code=503, detail="stop")

            with monkeypatch.context() as m:
                m.setattr(plan_apply, "move_task_in", broken)
                failed = await _apply(call, w.alice, at.id, key, **parts)
            assert (failed.status_code, reached) == (503, [True]), failed.text
            assert _state(w) == before
            assert w.events == []
            again = await _apply(call, w.alice, at.id, key, **parts)
            assert again.status_code == 201, again.text
            after = _state(w)
            assert after["pm_tasks"] == before["pm_tasks"] + 3
            assert after["pm_plan_applies"] == before["pm_plan_applies"] + 1
            assert after["pm_project_grants"] == before["pm_project_grants"] + 1

    async def test_the_same_key_twice_makes_one_plan(self, w):
        async with _session(w) as call:
            at, key = await _place(call, w), _key()
            parts = {"milestones": [{"name": "Launch", "tasks": [_t("a")]}]}
            first = await _apply(call, w.alice, at.id, key, **parts)
            assert first.status_code == 201, first.text
            before, number = _state(w), _counter(w, at.id)
            second = await _apply(call, w.alice, at.id, key, **parts)
            assert second.status_code == 200, second.text
            assert second.json() == {**first.json(), "replayed": True}
            other = await _apply(call, w.alice, at.id, key, milestones=[{"name": "Another"}])
            assert (other.status_code, _why(other)["error"]) == (409, "key_used")
            assert (_state(w), _counter(w, at.id)) == (before, number)
            # The key belongs to the member.
            bob = await _apply(call, w.bob, at.id, key, **parts)
            assert bob.status_code == 201, bob.text

    async def test_two_calls_of_one_moment_make_one_plan(self, w):
        async with _session(w) as call:
            at, key = await _place(call, w), _key()
            parts = {"milestones": [{"name": "Launch", "tasks": [_t("a"), _t("b", "a")]}]}
            before = _state(w)["pm_tasks"]
            both = await asyncio.gather(*(
                _apply(call, w.alice, at.id, key, **parts) for _ in range(2)))
            assert sorted(r.status_code for r in both) == [200, 201], [r.text for r in both]
            assert both[0].json()["plan_id"] == both[1].json()["plan_id"]
            assert _state(w)["pm_tasks"] == before + 3

    async def test_a_replay_never_names_a_task_that_the_member_lost(self, w):
        async with _session(w) as call:
            at, key = await _place(call, w, closed=True, members=(w.bob,)), _key()
            other = await _place(call, w, closed=True)
            parts = {"tasks": [_t("a"), _t("b")]}
            made = (await _apply(call, w.bob, at.id, key, **parts)).json()
            gone = made["tasks"][0]["id"]
            _exec(w, "UPDATE pm_tasks SET project_id = CAST(:p AS uuid), root_project_id ="
                     " CAST(:r AS uuid), task_number = 9002 WHERE id = CAST(:t AS uuid)",
                  p=other.id, r=other.space, t=gone)
            seen = (await _apply(call, w.bob, at.id, key, **parts)).json()
            assert [t["key"] for t in seen["tasks"]] == ["b"] and seen["hidden"] == 1
            _exec(w, "DELETE FROM pm_project_grants WHERE project_id = CAST(:s AS uuid)"
                     " AND subject = :e", s=at.space, e=w.bob.email)
            assert (await _apply(call, w.bob, at.id, key, **parts)).status_code == 404

    async def test_a_subtask_of_a_normal_task_is_refused_in_words(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            parent = await _add(call, w.alice, at.id, "Launch plan")
            child = await _add(call, w.alice, at.id, "Write it", parent_task_id=parent)
            before, number = _state(w), _counter(w, at.id)
            no = await _apply(call, w.alice, at.id, milestones=[
                {"name": "Launch", "tasks": [_t("a"), {"task_id": child}]}])
            assert no.status_code == 422, no.text
            assert _why(no)["message"] == (
                "This is a subtask of Launch plan. Move it out first.")
            assert (_state(w), _counter(w, at.id)) == (before, number)

    async def test_a_hidden_parent_is_never_named(self, w):
        async with _session(w) as call:
            closed = await _place(call, w, closed=True)
            parent = await _add(call, w.alice, closed.id, "Secret plan")
            child = await _add(call, w.alice, closed.id, "Shown", parent_task_id=parent,
                               assignees=[w.bob.email])
            _exec(w, "INSERT INTO pm_project_grants (organization_id, project_id, subject,"
                     " created_by) VALUES (:o, :p, :e, :e)",
                  o=w.org_a, p=closed.id, e=w.bob.email)
            # The parent sits in a project that BOB cannot open.
            other = await _place(call, w, closed=True)
            _exec(w, "UPDATE pm_tasks SET project_id = CAST(:p AS uuid), root_project_id ="
                     " CAST(:r AS uuid), task_number = 9001 WHERE id = CAST(:t AS uuid)",
                  p=other.id, r=other.space, t=parent)
            no = await _apply(call, w.bob, closed.id,
                              milestones=[{"name": "M", "tasks": [{"task_id": child}]}])
            assert no.status_code == 422 and "cannot see" in _why(no)["message"], no.text
            assert "Secret" not in no.text

    async def test_a_task_moves_between_two_milestones(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            made = await _ok(call, w.alice, at.id, milestones=[
                {"name": "Launch", "tasks": [_t("a"), _t("b")]}, {"name": "Booking"}])
            launch, booking = (m["id"] for m in made["milestones"])
            a, b = (t["id"] for t in made["tasks"])
            got = await _ok(call, w.alice, at.id, milestones=[
                {"milestone_id": booking, "tasks": [{"task_id": a}]},
                {"milestone_id": launch, "tasks": [{"task_id": b}]}])
            assert [(t["id"], t["moved_from"]) for t in got["moved"]] == [
                (a, {"id": launch, "title": "Launch"})]
            # A task that sits there already is not written.
            assert [t["id"] for t in got["unchanged"]] == [b]
            assert str(_task(w, a).parent_task_id) == booking
            back = await _undo(call, w.alice, got["plan_id"])
            assert back.status_code == 200, back.text
            assert [t["id"] for t in back.json()["restored"]] == [a]
            assert str(_task(w, a).parent_task_id) == launch
            assert _task(w, booking).archived_at is None

    async def test_the_shape_rules_of_old_work(self, w):
        async with _session(w) as call:
            at, other = await _place(call, w), await _place(call, w)
            sub = await _node(call, w.alice, "Below", at.id)
            mid = (await _ok(call, w.alice, at.id, milestones=[{"name": "M"}]))[
                "milestones"][0]["id"]
            plain = await _add(call, w.alice, at.id, "Plain")
            away = await _add(call, w.alice, other.id, "Away")
            below = await _add(call, w.alice, sub, "Below")
            shelf = await _add(call, w.alice, at.id, "Shelf")
            await call(w.alice, "POST", f"/tasks/{shelf}/archive", {})
            before = _state(w)
            for milestone, words in (
                ({"milestone_id": plain, "tasks": [_t("a")]}, "not a milestone"),
                ({"milestone_id": mid, "tasks": [{"task_id": away}]}, "another project"),
                ({"milestone_id": mid, "tasks": [{"task_id": below}]}, "another project"),
                ({"milestone_id": mid, "tasks": [{"task_id": shelf}]}, "archived"),
                # Task 7325: nor does a new task wait on an archived one.
                ({"name": "N", "tasks": [_t("a", shelf)]}, "Shelf is archived"),
                ({"name": "N", "tasks": [{"task_id": mid}]}, "never sits in a milestone"),
            ):
                no = await _apply(call, w.alice, at.id, milestones=[milestone])
                assert no.status_code == 422 and words in _why(no)["message"], no.text
            in_other = await _apply(call, w.alice, other.id,
                                    milestones=[{"milestone_id": mid, "tasks": [_t("a")]}])
            assert in_other.status_code == 422 and "another project" in in_other.text
            on_space = await _apply(call, w.alice, at.space, tasks=[_t("a")])
            assert on_space.status_code == 422, on_space.text
            assert _state(w) == before

    async def test_a_hidden_task_is_a_404_and_writes_nothing(self, w):
        async with _session(w) as call:
            at, closed = await _place(call, w), await _place(call, w, closed=True)
            secret = await _add(call, w.alice, closed.id, "Secret work")
            hidden = (await _ok(call, w.alice, closed.id, milestones=[{"name": "Secret"}]))[
                "milestones"][0]["id"]
            before, number = _state(w), _counter(w, at.id)
            for parts in (
                {"milestones": [{"name": "M", "tasks": [{"task_id": secret}]}]},
                {"milestones": [{"milestone_id": hidden, "tasks": [_t("a")]}]},
                {"tasks": [_t("a", secret)]},
                {"milestones": [{"name": "M", "tasks": [{"task_id": str(uuid.uuid4())}]}]},
                {"milestones": [{"name": "M", "tasks": [{"task_id": "nothing"}]}]},
            ):
                no = await _apply(call, w.bob, at.id, **parts)
                assert no.status_code == 404, (parts, no.text)
                assert no.json()["detail"] == "Task not found"
            no = await _apply(call, w.bob, closed.id, tasks=[_t("a")])
            assert no.status_code == 404
            assert (_state(w), _counter(w, at.id)) == (before, number)

    async def test_an_archived_project_refuses_the_write(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            made = await _ok(call, w.alice, at.id, tasks=[_t("a")])
            assert (await call(w.alice, "POST", f"/nodes/{at.id}/archive", {})).status_code == 200
            before = _state(w)
            no = await _apply(call, w.alice, at.id, tasks=[_t("b")])
            assert no.status_code == 409, no.text
            back = await _undo(call, w.alice, made["plan_id"])
            assert back.status_code == 409, back.text
            assert _state(w) == before

    async def test_an_archive_between_the_check_and_the_write_is_seen(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            real = plan_apply._prepare

            async def then_archive(user: Any, plan: Any) -> Any:
                ready = await real(user, plan)
                _exec(w, "UPDATE pm_projects SET archived_at = now() WHERE id = CAST(:p AS uuid)",
                      p=at.id)
                return ready

            monkeypatch.setattr(plan_apply, "_prepare", then_archive)
            before = _state(w)
            no = await _apply(call, w.alice, at.id, tasks=[_t("a")])
            assert no.status_code == 409, no.text
            assert _state(w) == before

    async def test_a_plan_at_the_caps_is_saved(self, w):
        async with _session(w) as call:
            at = await _place(call, w)

            def full(*more: str) -> list[dict[str, Any]]:
                rows = [_t(f"k{i}", *(f"k{i - back}" for back, first in ((20, 20), (40, 80))
                                      if i >= first), assignee=w.bob.email) for i in range(100)]
                rows[19]["after"] = list(more)
                return [{"name": f"M{m}", "outcome": "It works.", "checks": ["Yes"],
                         "tasks": rows[m * 10:m * 10 + 10]} for m in range(10)]

            before = _state(w)
            over = await _apply(call, w.alice, at.id, milestones=full("k0"))
            assert (over.status_code, _why(over)["error"]) == (422, "plan_too_large"), over.text
            assert "100 links" in _why(over)["message"] and _state(w) == before
            got = await _ok(call, w.alice, at.id, milestones=full())
            assert (len(got["milestones"]), len(got["tasks"])) == (10, 100)
            now = _state(w)
            assert now["pm_task_links"] - before["pm_task_links"] == 100
            assert now["pm_task_assignees"] - before["pm_task_assignees"] == 100
            no = await _apply(call, w.alice, at.id, tasks=[_t(f"k{i}") for i in range(101)])
            assert (no.status_code, _why(no)["error"]) == (422, "plan_too_large")
            loop = await _apply(call, w.alice, at.id, tasks=[_t("a", "b"), _t("b", "a")])
            assert loop.status_code == 422 and "loop" in _why(loop)["message"]

    async def test_a_space_with_no_milestone_type_answers_in_words(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            _exec(w, "UPDATE pm_task_types SET is_epic = false, is_system = false"
                     " WHERE project_id = CAST(:s AS uuid) OR (project_id IS NULL"
                     " AND organization_id = CAST(:o AS uuid))", s=at.space, o=w.org_a)
            try:
                number = _counter(w, at.id)
                no = await _apply(call, w.alice, at.id, milestones=[{"name": "M"}])
                assert no.status_code == 422, no.text
                assert _why(no)["message"] == plan_apply.NO_TYPE_TEXT
                assert _counter(w, at.id) == number
                # A personal tree has no such type by design, so the words do
                # not send the member to support. The owner of the ROOT counts:
                # an old project in the tree can have no owner of its own.
                own = "UPDATE pm_projects SET personal_owner = :p WHERE id = CAST(:i AS uuid)"
                _exec(w, own, p=w.alice.email, i=at.space)
                mine = await _apply(call, w.alice, at.id, milestones=[{"name": "M"}])
                assert (mine.status_code, _why(mine)["message"]) == (422, plan_apply.PERSONAL_TEXT)
                _exec(w, own, p=None, i=at.space)
                # The oldest type of the team takes the place.
                _exec(w, "INSERT INTO pm_task_types (organization_id, project_id, name, icon,"
                         " is_default, is_system, is_epic)"
                         " VALUES (:o, :s, 'Initiative', 'star', false, false, true)",
                      o=w.org_a, s=at.space)
                assert (await _apply(call, w.alice, at.id,
                                     milestones=[{"name": "M"}])).status_code == 201
            finally:
                _exec(w, "UPDATE pm_task_types SET is_epic = true, is_system = true"
                         " WHERE name = 'Epic' AND organization_id = CAST(:o AS uuid)", o=w.org_a)

    async def test_an_agent_session_stays_in_its_write_fence(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            old = await _add(call, w.alice, at.id, "Old work")

            async def outside(_db: Any, _binds: Any, ids: list[str], **_kw: Any) -> Any:
                return True, ids

            monkeypatch.setattr(write_fence, "_binds", lambda _user: {})
            monkeypatch.setattr(write_fence, "_outside", outside)
            before, number = _state(w), _counter(w, at.id)
            for parts in (
                {"milestones": [{"name": "M", "tasks": [{"task_id": old}]}]},
                {"milestones": [{"name": "M", "tasks": [_t("a")]}]},
                {"tasks": [_t("a", old)]},
            ):
                no = await _apply(call, w.alice, at.id, **parts)
                assert no.status_code == 403, (parts, no.text)
            assert (_state(w), _counter(w, at.id)) == (before, number)


@_DB_GATE
class TestTheAccess:
    async def test_a_new_person_needs_a_confirm_and_the_undo_takes_the_access_back(
        self, w, monkeypatch,
    ):
        monkeypatch.setattr(get_settings(), "project_members_orgs", "*")
        async with _session(w) as call:
            at, key = await _place(call, w, closed=True), _key()
            parts = {"milestones": [{"name": "Launch", "tasks": [
                _t("a", assignee=w.carol.email), _t("b", assignee=w.dan.email),
                _t("c", assignee=w.alice.email)]}]}
            before, number = _state(w), _counter(w, at.id)
            asks = await _apply(call, w.alice, at.id, key, **parts)
            assert (asks.status_code, _why(asks)["error"]) == (409, "needs_access"), asks.text
            people = [p["email"] for p in _why(asks)["people"]]
            assert people == [w.carol.email, w.dan.email]
            half = await _apply(call, w.alice, at.id, key,
                                confirm_access=[w.carol.email], **parts)
            assert [p["email"] for p in _why(half)["people"]] == [w.dan.email]
            assert (_state(w), _counter(w, at.id)) == (before, number)
            # The same key: a refused call claimed nothing.
            made = await _apply(call, w.alice, at.id, key, confirm_access=people, **parts)
            assert made.status_code == 201, made.text
            assert [m["subject"] for m in made.json()["members_added"]] == people
            assert (await call(w.carol, "GET", f"/nodes/{at.id}")).status_code == 200
            # DAN gets other work, so his access stays.
            await _add(call, w.alice, at.id, "More for Dan", assignees=[w.dan.email])
            back = (await _undo(call, w.alice, made.json()["plan_id"])).json()
            assert (back["members_removed"], back["members_kept"]) == (
                [w.carol.email], [w.dan.email]), back
            assert (await call(w.carol, "GET", f"/nodes/{at.id}")).status_code == 404
            assert (await call(w.dan, "GET", f"/nodes/{at.id}")).status_code == 200

    async def test_a_person_on_a_task_that_stays_keeps_the_access(self, w, monkeypatch):
        """CAROL came with ``a``. Her one other task is ``b`` of the same plan."""
        monkeypatch.setattr(get_settings(), "project_members_orgs", "*")
        async with _session(w) as call:
            at = await _place(call, w, closed=True)
            made = await _ok(call, w.alice, at.id, confirm_access=[w.carol.email], tasks=[
                _t("a", assignee=w.carol.email), _t("b")])
            a, b = (t["id"] for t in made["tasks"])
            r = await call(w.alice, "PUT", f"/tasks/{b}/assignees", {"assignees": [w.carol.email]})
            assert r.status_code == 200, r.text
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            assert [x["id"] for x in got["left"]] == [b], got
            assert [x["id"] for x in got["archived"]] == [a]
            assert (got["members_removed"], got["members_kept"]) == ([], [w.carol.email])
            assert (await call(w.carol, "GET", f"/tasks/{b}")).status_code == 200

    async def test_the_undo_keeps_an_access_that_somebody_gave_again(self, w, monkeypatch):
        monkeypatch.setattr(get_settings(), "project_members_orgs", "*")
        async with _session(w) as call:
            at = await _place(call, w, closed=True)
            made = await _ok(call, w.alice, at.id, confirm_access=[w.carol.email, w.dan.email],
                             tasks=[_t("a", assignee=w.carol.email), _t("b", assignee=w.dan.email)])
            grants = {r.subject: str(r.id) for r in _all(
                w, "SELECT * FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)", p=at.id)}
            # DAN loses his access first, so his new grant is a new row.
            gone = await call(w.alice, "DELETE", f"/nodes/{at.id}/grants/{grants[w.dan.email]}")
            assert gone.status_code == 200, gone.text
            for who in (w.carol, w.dan):
                r = await call(w.alice, "POST", f"/nodes/{at.id}/grants", {"subject": who.email})
                assert r.status_code == 201, r.text
            now = {r.subject: str(r.id) for r in _all(
                w, "SELECT * FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)", p=at.id)}
            assert now[w.carol.email] == grants[w.carol.email]
            assert now[w.dan.email] != grants[w.dan.email]
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            assert (got["members_removed"], sorted(got["members_kept"])) == (
                [], [w.carol.email, w.dan.email]), got
            for who in (w.carol, w.dan):
                assert (await call(who, "GET", f"/nodes/{at.id}")).status_code == 200

    async def test_the_undo_does_not_name_a_person_whose_access_is_gone(self, w, monkeypatch):
        monkeypatch.setattr(get_settings(), "project_members_orgs", "*")
        async with _session(w) as call:
            at = await _place(call, w, closed=True)
            made = await _ok(call, w.alice, at.id, confirm_access=[w.carol.email],
                             tasks=[_t("a", assignee=w.carol.email)])
            [grant] = _all(w, "SELECT id FROM pm_project_grants WHERE project_id ="
                              " CAST(:p AS uuid) AND subject = :s", p=at.id, s=w.carol.email)
            gone = await call(w.alice, "DELETE", f"/nodes/{at.id}/grants/{grant.id}")
            assert gone.status_code == 200, gone.text
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            assert (got["members_removed"], got["members_kept"]) == ([], []), got

    async def test_a_plain_member_adds_nobody(self, w, monkeypatch):
        monkeypatch.setattr(get_settings(), "project_members_orgs", "*")
        async with _session(w) as call:
            at = await _place(call, w, closed=True, members=(w.bob,))
            before, number = _state(w), _counter(w, at.id)
            for confirm in ([], [w.carol.email]):
                no = await _apply(call, w.bob, at.id, confirm_access=confirm,
                                  tasks=[_t("a", assignee=w.carol.email)])
                assert no.status_code == 403, no.text
            assert (_state(w), _counter(w, at.id)) == (before, number)
            assert (await _apply(call, w.bob, at.id,
                                 tasks=[_t("a", assignee=w.bob.email)])).status_code == 201

    async def test_an_access_that_changed_after_the_check_is_not_given(self, w, monkeypatch):
        """CAROL had access at both checks and lost it before the write."""
        monkeypatch.setattr(get_settings(), "project_members_orgs", "*")
        async with _session(w) as call:
            at = await _place(call, w, closed=True)

            async def nothing(*_args: Any) -> None:
                return None

            monkeypatch.setattr(plan_apply, "_check_people", nothing)
            before = _state(w)
            no = await _apply(call, w.alice, at.id, tasks=[_t("a", assignee=w.carol.email)])
            assert (no.status_code, _why(no)["error"]) == (409, "needs_access"), no.text
            assert _state(w) == before

    async def test_with_the_member_rule_off_the_door_does_what_a_create_does(self, w):
        async with _session(w) as call:
            at = await _place(call, w, closed=True)
            grants = _state(w)["pm_project_grants"]
            made = await _ok(call, w.alice, at.id, tasks=[_t("a", assignee=w.carol.email)])
            assert made["members_added"] == [] and _state(w)["pm_project_grants"] == grants

    async def test_an_agent_adds_nobody_and_undoes_nothing(self, w, monkeypatch):
        from acb_auth import AgentScope

        monkeypatch.setattr(get_settings(), "project_members_orgs", "*")
        async with _session(w) as call:
            at = await _place(call, w, closed=True)
            agent = _principal(w.alice.email, w.org_a, agent=AgentScope(
                connection_id=str(uuid.uuid4()), pinned_projects=(at.space,),
                actor_via="mcp:test"))
            before = _state(w)
            no = await _apply(call, agent, at.id, confirm_access=[w.carol.email],
                              tasks=[_t("a", assignee=w.carol.email)])
            assert no.status_code == 422 and w.carol.email in no.text, no.text
            assert _state(w) == before
            made = await _ok(call, agent, at.id, milestones=[{"name": "M", "tasks": [_t("a")]}])
            assert _task(w, made["tasks"][0]["id"]).source == "mcp"
            before = _state(w)
            back = await _undo(call, agent, made["plan_id"])
            assert back.status_code == 403 and _state(w) == before


@_DB_GATE
class TestTheUndo:
    async def test_the_undo_takes_all_of_it_back_once(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            top = await _add(call, w.alice, at.id, "Was at the top")
            key, parts = _key(), {"milestones": [{"name": "Launch", "tasks": [
                _t("a", assignee=w.bob.email, description=f"See #{_task(w, top).task_number}"),
                _t("b", "a"), {"task_id": top}],
                "outcome": "People book.", "checks": ["It works"]}],
                "tasks": [_t("loose", top)]}
            made = (await _apply(call, w.alice, at.id, key, **parts)).json()
            # The link that the text of the plan names comes after the commit.
            # It is the work of the plan, so the undo still takes the task.
            assert _all(w, "SELECT 1 FROM pm_task_links WHERE link_type = 'relates_to'"
                           " AND source_task_id = CAST(:t AS uuid)", t=next(
                               t["id"] for t in made["tasks"] if t["key"] == "a"))
            # Only the member who made the plan.
            assert (await _undo(call, w.bob, made["plan_id"])).status_code == 404
            w.events.clear()
            back = await _undo(call, w.alice, made["plan_id"])
            assert back.status_code == 200, back.text
            got = back.json()
            assert got["left"] == [] and got["hidden"] == 0 and got["replayed"] is False
            assert [t["id"] for t in got["restored"]] == [top]
            assert {t["id"] for t in got["archived"]} == {
                made["milestones"][0]["id"], *(t["id"] for t in made["tasks"])}
            assert _task(w, top).parent_task_id is None and _task(w, top).archived_at is None
            assert all(_task(w, t["id"]).archived_at for t in got["archived"])
            assert sorted({k for k, _ in w.events}) == ["pm.task.archived", "pm.task.moved"]
            # A second undo answers the first one and writes nothing.
            before = _state(w)
            twice = await _undo(call, w.alice, made["plan_id"])
            assert twice.status_code == 200 and twice.json() == {**got, "replayed": True}
            # A replay after the undo makes nothing and says that it is undone.
            replay = await _apply(call, w.alice, at.id, key, **parts)
            assert replay.status_code == 200 and replay.json()["undone_at"], replay.text
            assert replay.json()["plan_id"] == made["plan_id"]
            assert _state(w) == before

    async def test_the_undo_leaves_what_somebody_changed(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            one, two = [await _add(call, w.alice, at.id, n) for n in ("One", "Two")]
            made = await _ok(call, w.alice, at.id, milestones=[{"name": "Launch", "tasks": [
                _t("a"), _t("b"), {"task_id": one}, {"task_id": two}]}])
            a, b = (t["id"] for t in made["tasks"])
            for tid in (a, one):
                r = await call(w.bob, "PATCH", f"/tasks/{tid}", {"title": "Better name"})
                assert r.status_code == 200, r.text
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            mid = made["milestones"][0]["id"]
            assert {(x["id"], x["reason"]) for x in got["left"]} == {
                (a, "changed"), (one, "changed"), (mid, "has_other_work")}
            assert all(x["title"] and x["message"] for x in got["left"])
            assert [t["id"] for t in got["restored"]] == [two]
            assert [t["id"] for t in got["archived"]] == [b]
            assert str(_task(w, a).parent_task_id) == mid
            assert _task(w, a).archived_at is None and _task(w, mid).archived_at is None

    @pytest.mark.parametrize("what, reason", [
        ("assigned", "changed"), ("unassigned", "changed"), ("commented", "commented"),
        ("linked", "linked"), ("linked_in", "linked"), ("file", "file_added"),
        ("merged", "changed"),
    ])
    async def test_the_undo_leaves_what_somebody_wrote_on(self, w, what, reason):
        """Each write moves ``updated_at`` and not ``fields_at``."""
        async with _session(w) as call:
            at = await _place(call, w)
            old, other = [await _add(call, w.alice, at.id, n) for n in ("Old", "Other")]
            made = await _ok(call, w.alice, at.id, milestones=[{"name": "Launch", "tasks": [
                _t("a", assignee=w.dan.email), _t("b"), {"task_id": old}]}])
            mid, (a, b) = made["milestones"][0]["id"], (t["id"] for t in made["tasks"])
            for tid in (a, old):
                was = _task(w, tid)
                if what == "assigned":
                    r = await call(w.alice, "PUT", f"/tasks/{tid}/assignees",
                                   {"assignees": [w.dan.email, w.carol.email]})
                elif what == "unassigned":
                    if tid == old:
                        continue
                    r = await call(w.alice, "PUT", f"/tasks/{tid}/assignees", {"assignees": []})
                elif what == "commented":
                    r = await call(w.bob, "POST", f"/tasks/{tid}/comments", {"body": "Nice."})
                elif what in ("linked", "linked_in"):
                    source, target = (tid, other) if what == "linked" else (other, tid)
                    r = await call(w.bob, "POST", f"/tasks/{source}/links",
                                   {"target_task_id": target, "link_type": "relates_to"})
                elif what == "merged":
                    more = await _add(call, w.bob, at.id, "The same work")
                    r = await call(w.bob, "POST", f"/tasks/{tid}/merge", {"sources": [more]})
                else:
                    # The upload needs a file store. This is the row that it writes.
                    _exec(w, "INSERT INTO pm_activities (organization_id, type, task_id,"
                             " created_by) VALUES (:o, 'attachment', CAST(:t AS uuid), :by)",
                          o=w.org_a, t=tid, by=w.bob.email)
                    r = None
                assert r is None or r.status_code in (200, 201), r.text
                if what != "merged":
                    assert _task(w, tid).fields_at == was.fields_at
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            kept = {a} if what == "unassigned" else {a, old}
            assert {(x["id"], x["reason"]) for x in got["left"]} == {
                *((tid, reason) for tid in kept), (mid, "has_other_work")}, got
            assert all(x["title"] and x["message"] for x in got["left"])
            assert [t["id"] for t in got["archived"]] == [b]
            assert [t["id"] for t in got["restored"]] == ([] if old in kept else [old])
            assert {str(_task(w, tid).parent_task_id) for tid in kept} == {mid}
            assert _task(w, a).archived_at is None and _task(w, mid).archived_at is None

    async def test_the_undo_sees_a_write_that_was_still_open_when_it_began(self, w):
        """An assign holds the row of the task and is not committed. The undo
        waits for the row, and only then reads who wrote on the task."""
        async with _session(w) as call:
            at = await _place(call, w)
            made = await _ok(call, w.alice, at.id, tasks=[_t("a"), _t("b")])
            a, b = (t["id"] for t in made["tasks"])
            with w.eng.connect() as held:
                held.execute(text("UPDATE pm_tasks SET updated_at = clock_timestamp()"
                                  " WHERE id = CAST(:t AS uuid)"), {"t": a})
                held.execute(text(
                    "INSERT INTO pm_activities (organization_id, type, task_id, created_by)"
                    " VALUES (:o, 'assignment', CAST(:t AS uuid), :by)"),
                    {"o": w.org_a, "t": a, "by": w.bob.email})
                pid = held.execute(text("SELECT pg_backend_pid()")).scalar_one()
                undo = asyncio.create_task(_undo(call, w.alice, made["plan_id"]))
                waits: list[Any] = []
                try:
                    for _ in range(600):
                        await asyncio.sleep(0.05)
                        waits = _all(w, "SELECT query FROM pg_stat_activity"
                                        " WHERE :p = ANY(pg_blocking_pids(pid))", p=pid)
                        if waits or undo.done():
                            break
                    assert [("FROM pm_tasks" in r.query, "FOR UPDATE" in r.query)
                            for r in waits] == [(True, True)], "the undo waits for the row"
                    held.commit()
                finally:
                    held.rollback()
                    got = (await undo).json()
            assert [(x["id"], x["reason"]) for x in got["left"]] == [(a, "changed")], got
            assert [t["id"] for t in got["archived"]] == [b]
            assert _task(w, a).archived_at is None

    async def test_an_old_link_and_a_deleted_comment_keep_no_task(self, w):
        """Only what stands now and came after the plan keeps a task."""
        async with _session(w) as call:
            at = await _place(call, w)
            old, other = [await _add(call, w.alice, at.id, n) for n in ("Old", "Other")]
            linked = await call(w.bob, "POST", f"/tasks/{other}/links",
                                {"target_task_id": old, "link_type": "relates_to"})
            assert linked.status_code == 201, linked.text
            made = await _ok(call, w.alice, at.id, milestones=[{"name": "Launch", "tasks": [
                _t("a"), {"task_id": old}]}])
            a = made["tasks"][0]["id"]
            said = await call(w.bob, "POST", f"/tasks/{a}/comments", {"body": "Oops."})
            assert said.status_code == 201, said.text
            gone = await call(w.bob, "DELETE", f"/comments/{said.json()['id']}")
            assert gone.status_code in (200, 204), gone.text
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            assert got["left"] == [], got
            assert [t["id"] for t in got["restored"]] == [old]
            assert a in {t["id"] for t in got["archived"]}
            assert _task(w, old).parent_task_id is None

    async def test_the_undo_leaves_a_milestone_whose_contract_somebody_edited(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            made = await _ok(call, w.alice, at.id, milestones=[
                {"name": "Launch", "outcome": "People book.", "tasks": [_t("a")]}, {"name": "Two"}])
            one, two = (m["id"] for m in made["milestones"])
            was = _task(w, one)
            r = await call(w.bob, "PUT", f"/tasks/{one}/epic-contract", {"epic_contract": {
                "outcome": "People book and pay.", "acceptance": [{"text": "It takes a card"}]}})
            assert r.status_code == 200, r.text
            assert _task(w, one).fields_at == was.fields_at
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            assert [(x["id"], x["reason"]) for x in got["left"]] == [(one, "changed")], got
            assert {t["id"] for t in got["archived"]} == {two, made["tasks"][0]["id"]}
            assert _task(w, one).archived_at is None

    async def test_a_task_that_stays_waits_for_no_archived_task(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            old, other = [await _add(call, w.alice, at.id, n) for n in ("Old", "Other")]
            made = await _ok(call, w.alice, at.id, tasks=[
                _t("a"), _t("b"), _t("c", "a", "b", old), _t("d", "c")])
            ids = {t["key"]: t["id"] for t in made["tasks"]}
            for key in ("b", "c"):
                r = await call(w.bob, "POST", f"/tasks/{ids[key]}/comments", {"body": "Keep it."})
                assert r.status_code == 201, r.text
            # A link by hand from an archived task is not a link of the plan.
            r = await call(w.alice, "POST", f"/tasks/{ids['d']}/links",
                           {"target_task_id": other, "link_type": "blocks"})
            assert r.status_code in (200, 201), r.text
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            assert {t["id"] for t in got["archived"]} == {ids["a"], ids["d"]}, got
            left = {(str(r.source_task_id), str(r.target_task_id)) for r in _all(
                w, "SELECT * FROM pm_task_links WHERE link_type = 'blocks' AND"
                   " (source_task_id = ANY(CAST(:t AS uuid[]))"
                   " OR target_task_id = ANY(CAST(:t AS uuid[])))", t=list(ids.values()))}
            assert left == {(ids["b"], ids["c"]), (old, ids["c"]), (ids["c"], ids["d"]),
                            (ids["d"], other)}

    async def test_a_merge_does_not_hide_a_link_of_the_plan(self, w):
        """A merge moves the link of ``b`` to the task that ``b`` went into. A
        merged source is no archived work of the undo, so its link stays."""
        async with _session(w) as call:
            at = await _place(call, w)
            into_b, into_c = [await _add(call, w.alice, at.id, n) for n in ("For b", "For c")]
            made = await _ok(call, w.alice, at.id, tasks=[
                _t("a"), _t("b", "a"), _t("c"), _t("d", "c")])
            ids = {t["key"]: t["id"] for t in made["tasks"]}
            for source, target in ((ids["b"], into_b), (ids["c"], into_c)):
                r = await call(w.bob, "POST", f"/tasks/{target}/merge", {"sources": [source]})
                assert r.status_code == 200, r.text
            r = await call(w.bob, "POST", f"/tasks/{ids['d']}/comments", {"body": "Keep it."})
            assert r.status_code == 201, r.text
            links = ("SELECT source_task_id AS src, target_task_id AS dst FROM pm_task_links"
                     " WHERE link_type = 'blocks' AND target_task_id = ANY(CAST(:t AS uuid[]))")
            ends = [into_b, ids["d"]]
            assert {(str(r.src), str(r.dst)) for r in _all(w, links, t=ends)} == {
                (ids["a"], into_b), (into_c, ids["d"])}
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            assert [t["id"] for t in got["archived"]] == [ids["a"]], got
            assert {(x["id"], x["reason"]) for x in got["left"]} == {
                (ids["b"], "changed"), (ids["c"], "changed"), (ids["d"], "commented")}, got
            assert {(str(r.src), str(r.dst)) for r in _all(w, links, t=ends)} == {(into_c, ids["d"])}

    async def test_the_undo_never_hides_the_work_of_another_member(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            made = await _ok(call, w.alice, at.id, milestones=[
                {"name": "Launch", "tasks": [_t("a"), _t("b")]}])
            mid, (a, b) = made["milestones"][0]["id"], (t["id"] for t in made["tasks"])
            theirs = await _add(call, w.bob, at.id, "Of Bob", parent_task_id=mid)
            under = await _add(call, w.bob, at.id, "Under a", parent_task_id=a)
            got = (await _undo(call, w.alice, made["plan_id"])).json()
            assert {(x["id"], x["reason"]) for x in got["left"]} == {
                (a, "has_other_work"), (mid, "has_other_work")}, got
            assert [t["id"] for t in got["archived"]] == [b]
            for tid in (mid, a, theirs, under):
                assert _task(w, tid).archived_at is None
            assert str(_task(w, theirs).parent_task_id) == mid

    async def test_the_undo_leaves_a_task_whose_old_milestone_is_gone(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            made = await _ok(call, w.alice, at.id, milestones=[
                {"name": "Old", "tasks": [_t("a"), _t("b")]}, {"name": "New"}])
            old, new = (m["id"] for m in made["milestones"])
            a, b = (t["id"] for t in made["tasks"])
            moved = await _ok(call, w.alice, at.id, milestones=[
                {"milestone_id": new, "tasks": [{"task_id": a}, {"task_id": b}]}])
            assert (await call(w.alice, "POST", f"/tasks/{old}/archive", {})).status_code == 200
            assert (await call(w.alice, "DELETE", f"/tasks/{b}")).status_code == 200
            got = (await _undo(call, w.alice, moved["plan_id"])).json()
            assert {(x["id"], x["reason"]) for x in got["left"]} == {
                (a, "old_milestone_gone"), (b, "deleted")}
            assert str(_task(w, a).parent_task_id) == new

    async def test_the_undo_ends_after_a_day(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            made = await _ok(call, w.alice, at.id, tasks=[_t("a")])
            _exec(w, "UPDATE pm_plan_applies SET created_at = now() - interval '24 hours 1 minute'"
                     " WHERE id = CAST(:p AS uuid)", p=made["plan_id"])
            before = _state(w)
            no = await _undo(call, w.alice, made["plan_id"])
            assert (no.status_code, _why(no)["error"]) == (409, "undo_expired")
            assert _state(w) == before
            for bad in ("nothing", str(uuid.uuid4())):
                assert (await _undo(call, w.alice, bad)).status_code == 404

    async def test_an_undo_that_fails_changes_nothing(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            old = await _add(call, w.alice, at.id, "Old work")
            made = await _ok(call, w.alice, at.id, milestones=[
                {"name": "M", "tasks": [_t("a"), {"task_id": old}]}])

            async def broken(*_args: Any, **_kwargs: Any) -> Any:
                raise HTTPException(status_code=503, detail="stop")

            before = _state(w)
            with monkeypatch.context() as m:
                m.setattr(plan_apply, "archive_task_in", broken)
                assert (await _undo(call, w.alice, made["plan_id"])).status_code == 503
            assert _state(w) == before
            assert (await _undo(call, w.alice, made["plan_id"])).status_code == 200


@_DB_GATE
class TestTheTenantAndTheFlag:
    async def test_two_organizations_never_meet(self, w):
        async with _session(w) as call:
            ours, theirs = await _place(call, w), await _place(call, w, who=w.eve)
            task = await _add(call, w.alice, ours.id, "Ours")
            key = _key()
            made = (await _apply(call, w.alice, ours.id, key, tasks=[_t("a")])).json()
            before = _state(w)
            for project, parts in (
                (ours.id, {"tasks": [_t("a")]}),
                (theirs.id, {"milestones": [{"name": "M", "tasks": [{"task_id": task}]}]}),
                (theirs.id, {"tasks": [_t("a", task)]}),
            ):
                no = await _apply(call, w.eve, project, **parts)
                assert no.status_code == 404, no.text
            assert (await _undo(call, w.eve, made["plan_id"])).status_code == 404
            assert (await call(w.eve, "GET", f"/nodes/{ours.id}/plan")).status_code == 404
            assert _state(w) == before
            # The same key in the other organization is a new key.
            assert (await _apply(call, w.eve, theirs.id, key, tasks=[_t("a")])).status_code == 201

    async def test_the_table_is_closed_to_another_org(self, w):
        """SQL as the app role: the policy alone, with no clause of the code."""
        async with _session(w) as call:
            at = await _place(call, w)
            made = await _ok(call, w.alice, at.id, tasks=[_t("a")])
        eng = create_engine(w.app_url, future=True, poolclass=NullPool)
        read = text("SELECT count(*) FROM pm_plan_applies WHERE id = CAST(:p AS uuid)")
        for org, seen in ((w.org_a, 1), (w.org_b, 0), ("", 0)):
            with eng.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
                assert c.execute(read, {"p": made["plan_id"]}).scalar() == seen, org
        with pytest.raises(DBAPIError), eng.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_b})
            c.execute(text(
                "INSERT INTO pm_plan_applies (organization_id, project_id, applied_by,"
                " idempotency_key, request_hash) VALUES (:o, :p, 'eve@em2.test', 'x', :h)"),
                {"o": w.org_a, "p": at.id, "h": "0" * 64})
        eng.dispose()

    async def test_with_the_flag_off_the_three_routes_answer_404(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            made = await _ok(call, w.alice, at.id, tasks=[_t("a")])
            before, number = _state(w), _counter(w, at.id)
            for value in ("", w.org_b):
                monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", value)
                for r in (
                    await _apply(call, w.alice, at.id, tasks=[_t("b")]),
                    await _undo(call, w.alice, made["plan_id"]),
                    await call(w.alice, "GET", f"/nodes/{at.id}/plan"),
                    # Before the body is read, so a bad body says nothing.
                    await call(w.alice, "POST", "/plan/apply", {"what": 1}),
                ):
                    assert (r.status_code, r.json()["detail"]) == (404, "Not Found"), r.text
            assert (_state(w), _counter(w, at.id)) == (before, number)

    async def test_a_contract_needs_the_contract_flag(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            monkeypatch.setattr(get_settings(), "epic_contract_orgs", "")
            no = await _apply(call, w.alice, at.id, milestones=[{"name": "M", "outcome": "X"}])
            assert no.status_code == 404
            assert (await _apply(call, w.alice, at.id,
                                 milestones=[{"name": "M"}])).status_code == 201


@_DB_GATE
class TestTheRead:
    async def _plan(self, call: Any, user: Any, project: str, query: str = "") -> dict[str, Any]:
        got = await call(user, "GET", f"/nodes/{project}/plan{query}")
        assert got.status_code == 200, got.text
        return got.json()

    async def test_the_milestones_come_by_date_with_their_counts(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            sub = await _node(call, w.alice, "Website content", at.id)
            made = await _ok(call, w.alice, at.id, milestones=[
                {"name": "No date"},
                {"name": "Late", "date": "2027-03-01", "outcome": "It is late.",
                 "tasks": [_t("a", estimate_mins=30), _t("b", estimate_mins=60)]},
                {"name": "Early", "date": "2027-01-10"},
            ], tasks=[_t("z"), _t("y", due="2027-01-05")])
            await _ok(call, w.alice, sub, milestones=[{"name": "In the sub", "date": "2027-02-01"}],
                      tasks=[_t("s", due="2027-01-06")])
            done = _all(w, "SELECT id FROM pm_task_statuses WHERE project_id = CAST(:s AS uuid)"
                           " AND category = 'done'", s=at.space)[0].id
            moved = await call(w.alice, "PATCH", f"/tasks/{made['tasks'][0]['id']}",
                               {"status_id": str(done)})
            assert moved.status_code == 200, moved.text
            got = await self._plan(call, w.alice, at.id)
            assert [m["title"] for m in got["milestones"]] == [
                "Early", "In the sub", "Late", "No date"]
            late = got["milestones"][2]
            by_key = {t["key"]: t["id"] for t in made["tasks"]}
            is_done = made["tasks"][0]["id"]
            assert late["slices"] == {"done": 1, "total": 2} and late["hidden"] == 0
            assert late["estimate_mins"] == {
                "done": 30 if is_done == by_key["a"] else 60, "total": 90}
            assert late["outcome"] == "It is late." and got["milestones"][0]["outcome"] is None
            assert got["milestones"][1]["project_name"] == "Website content"
            assert [t["title"] for t in got["tasks"]] == ["Task y", "Task s", "Task z"]
            assert (got["tasks_total"], got["milestones_total"], got["next_cursor"]) == (3, 4, None)
            # EM-6. `test_milestone_state_r8.py` holds each state and each line.
            assert set(late["state"]) == {"code", "word", "line"}
            alone = await self._plan(call, w.alice, sub)
            assert [m["title"] for m in alone["milestones"]] == ["In the sub"]

    async def test_the_other_tasks_come_fifty_at_a_time(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            await _ok(call, w.alice, at.id, tasks=[
                _t(f"k{i}", **({"due": f"2027-01-{i % 9 + 1:02d}"} if i % 2 else {}))
                for i in range(100)])
            await _ok(call, w.alice, at.id, tasks=[_t("last")])
            titles: list[str] = []
            sizes, query = [], ""
            while True:
                page = await self._plan(call, w.alice, at.id, query)
                assert page["tasks_total"] == 101
                titles += [t["title"] for t in page["tasks"]]
                sizes.append(len(page["tasks"]))
                if page["next_cursor"] is None:
                    break
                query = f"?cursor={page['next_cursor']}"
                assert len(sizes) < 5
            assert sizes == [50, 50, 1] and len(set(titles)) == 101
            assert titles[-1] == "Task last"
            for bad in ("x", "bm90LWpzb24", "W251bGwsIDEsIDJd"):
                r = await call(w.alice, "GET", f"/nodes/{at.id}/plan?cursor={bad}")
                assert r.status_code == 422, r.text

    async def test_a_hidden_task_is_counted_and_never_named(self, w):
        async with _session(w) as call:
            at = await _place(call, w, closed=True)
            sub = await _node(call, w.alice, "Shown part", at.id)
            made = await _ok(call, w.alice, at.id, milestones=[
                {"name": "Secret milestone", "tasks": [_t("a")]}], tasks=[_t("secret")])
            assert made
            await _ok(call, w.alice, sub, milestones=[{"name": "Open one"}], tasks=[_t("open")])
            # BOB opens the project. A sub-project below it is sealed off for him.
            _exec(w, "INSERT INTO pm_project_grants (organization_id, project_id, subject,"
                     " created_by) VALUES (:o, :p, :e, :e)", o=w.org_a, p=at.id, e=w.bob.email)
            _exec(w, "UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:p AS uuid)", p=sub)
            got = await self._plan(call, w.bob, at.id)
            assert [m["title"] for m in got["milestones"]] == ["Secret milestone"]
            assert (got["milestones_hidden"], got["tasks_hidden"], got["tasks_total"]) == (1, 1, 1)
            assert "Open one" not in json.dumps(got) and "Shown part" not in json.dumps(got)

    async def test_an_archived_project_still_answers(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            sub = await _node(call, w.alice, "Sub", at.id)
            await _ok(call, w.alice, at.id, milestones=[{"name": "M"}], tasks=[_t("a")])
            await _ok(call, w.alice, sub, milestones=[{"name": "S"}])
            assert (await call(w.alice, "POST", f"/nodes/{sub}/archive", {})).status_code == 200
            open_ = await self._plan(call, w.alice, at.id)
            assert [m["title"] for m in open_["milestones"]] == ["M"] and not open_["archived"]
            assert (await call(w.alice, "POST", f"/nodes/{at.id}/archive", {})).status_code == 200
            got = await self._plan(call, w.alice, at.id)
            assert got["archived"] is True and len(got["tasks"]) == 1
            assert [m["title"] for m in got["milestones"]] == ["M", "S"]
