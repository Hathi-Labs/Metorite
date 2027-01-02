"""LOG-4 (task 7216, WS-39): the permanent log of the tasks and their people.

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.5 to §3.8a.7 and
§3.8a.11. R8: a real Postgres, set with ``TENANT_LADDER_DATABASE_URL``. The
requests go through the real gateway app as a NON-privileged role, and FORCE row
security decides what that role reads.

**The criteria**, each with the change that turns it red (R7):

1. Each act of a member on a task writes its rows, with the member. A comment
   writes none. M1: remove ``updated_at`` from ``c_left``, or drop a trigger.
2. A project delete keeps each task with its text, its people, and the names of
   its project, status and type. M2: no ``statuses`` on the project row, or no
   fallback in ``pm_change_log_place``.
3. A task that one delete changes twice gets ONE row. M3: no ``v_twice``.
4. A private task is saved, and no app reader sees it, also after its project
   is gone. M4: read the privacy from the live project only.
5. A move out of private work gives a private row and a clean shared row. A move
   into it gives the opposite. M5: no ``became_shared``, or no ``assignees``.
6. A direct unassign writes a row, and a cascade writes none. M6: no parent test.
7. With no project to read, a row is private. M7: ``private := false``.
8. A large statement writes its rows at once. M8: a row trigger. An edit does not
   stamp its task a second time. M9: no ``IS DISTINCT FROM now()`` in ``touch_task``.
   A task of a project delete reads one row, not each task row before it. M10: no
   ``idx_pm_change_log_gone_projects``.
9. The script reads only, and it shows no private row without ``--private``.
"""
from __future__ import annotations

import importlib.util
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import test_pm_change_log_r8 as log3
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_mcp_edge_assignees import world  # noqa: F401  (a fixture)

pytestmark = log3.w._DB_GATE

live_app, live, redis_fake = log3.live_app, log3.live, log3.redis_fake
member_db = log3.member_db
_last, _request, _mine, _set, MEMBER = (
    log3._last, log3._request, log3._mine, log3._set, log3.MEMBER)

ANN = "log4-ann@mcpwrites.test"


def _rows(live, seq: int, *entities: str) -> list[Any]:
    """Each row after *seq*, oldest first. The owner of the table reads all."""
    with live.admin.begin() as c:
        return list(c.execute(text(
            "SELECT * FROM pm_change_log WHERE seq > :s"
            " AND (cardinality(CAST(:e AS text[])) = 0 OR entity = ANY(CAST(:e AS text[])))"
            " ORDER BY seq"), {"s": seq, "e": list(entities)}))


def _what(rows: list[Any]) -> list[tuple[str, str, bool]]:
    return [(r.entity, r.action, r.is_private) for r in rows]


def _assign(live, task: str, person: str = ANN) -> None:
    live.seeder.one(
        "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, organization_id)"
        " VALUES (CAST(:t AS uuid), :a, 'x', CAST(:o AS uuid)) RETURNING task_id",
        t=task, a=person, o=live.org)


def _type(live, project: str, name: str) -> str:
    return str(live.seeder.one(
        "INSERT INTO pm_task_types (project_id, name, organization_id)"
        " VALUES (CAST(:p AS uuid), :n, CAST(:o AS uuid)) RETURNING id",
        p=project, n=name, o=live.org))


def _task(live, project: str, root: str, status: str, title: str, **more: Any) -> str:
    """A task in any project of a tree. ``seeder.task`` knows two levels only."""
    live.seeder.number += 1
    names = "".join(f", {k}" for k in more)
    values = "".join(f", CAST(:{k} AS uuid)" for k in more)
    return str(live.seeder.one(
        "INSERT INTO pm_tasks (title, description, project_id, root_project_id, status_id,"
        f" created_by, organization_id, task_number{names}) VALUES (:t, :d, CAST(:p AS uuid),"
        f" CAST(:r AS uuid), CAST(:s AS uuid), 'x', CAST(:o AS uuid), :n{values}) RETURNING id",
        t=title, d=f"The text of {title}", p=project, r=root, s=status, o=live.org,
        n=live.seeder.number, **more))


def _sql(live, sql: str, **params: Any) -> None:
    with live.admin.begin() as c:
        c.execute(text(sql), params)


def _personal(live, name: str, owner: str) -> tuple[str, str]:
    """A personal project and its status."""
    pid = live.seeder.project(name)
    _set(live, pid, "personal_owner = :m", m=owner)
    return pid, live.seeder.status(pid, "Mine", "todo", 0)


# ── 1. The acts of a member ─────────────────────────────────────────────────


async def test_1_each_act_on_a_task_writes_its_rows(live) -> None:
    pid = _mine(live, "Log4 acts")
    todo = live.seeder.status(pid, "To do", "todo", 0)
    done = live.seeder.status(pid, "Done", "done", 1)
    live.seeder.member(ANN, ["feature:projects"])
    _sql(live, "INSERT INTO pm_project_grants (project_id, subject, created_by, organization_id)"
               " VALUES (CAST(:p AS uuid), :a, 'x', CAST(:o AS uuid))",
         p=pid, a=ANN, o=live.org)

    seq = _last(live)
    task = (await _request(live, "POST", "/projects/tasks",
                           {"title": "Buy steel", "project_id": pid, "status_id": todo})).json()
    tid = task.get("id") or task["task"]["id"]
    create = _rows(live, seq, "task")[0]
    assert (create.action, create.actor, create.channel, create.is_private) == (
        "create", MEMBER, "app", False)
    assert str(create.task_id) == str(create.entity_id) == tid
    assert create.after["title"] == "Buy steel" and create.before is None
    assert create.labels["project"] == "Log4 acts" and create.labels["status"] == "To do"
    assert create.labels["ref"].startswith("#")

    async def one(method: str, path: str, body: Any = None, **headers: str) -> Any:
        """The ONE row that this act writes."""
        before = _last(live)
        await _request(live, method, path, body, **headers)
        rows = _rows(live, before)
        assert len(rows) == 1, [(r.entity, r.action, r.before, r.after) for r in rows]
        return rows[0]

    node = f"/projects/tasks/{tid}"
    row = await one("PATCH", node, {"title": "Buy good steel"}, **{"X-Actor-Via": "chat:0f0f0f0f"})
    assert (row.before, row.after, row.channel) == (
        {"title": "Buy steel"}, {"title": "Buy good steel"}, "chat")
    row = await one("PUT", f"{node}/assignees", {"assignees": [ANN]})
    assert (row.entity, row.action, row.entity_key, row.entity_id) == (
        "assignee", "create", ANN, None)
    assert row.labels == {"title": "Buy good steel", "ref": create.labels["ref"],
                          "project": "Log4 acts"}
    assert str(row.task_id) == tid and str(row.project_id) == pid
    row = await one("PATCH", node, {"status_id": done})
    assert row.after["status_id"] == done and row.labels["status"] == "Done"
    # A comment moves `updated_at` only.
    seq = _last(live)
    await _request(live, "POST", f"{node}/comments", {"body": "Not in the log"})
    assert _rows(live, seq) == []
    row = await one("PUT", f"{node}/assignees", {"assignees": []})
    assert (row.entity, row.action, row.entity_key) == ("assignee", "delete", ANN)
    _assign(live, tid)
    row = await one("DELETE", node)
    assert (row.entity, row.action, row.actor, row.after) == ("task", "delete", MEMBER, None)
    assert row.before["title"] == "Buy good steel"
    assert [a["assignee"] for a in row.before["assignees"]] == [ANN]
    assert (row.labels["project"], row.labels["status"]) == ("Log4 acts", "Done")


async def test_1_a_direct_change_and_a_quiet_change(live) -> None:
    pid = live.seeder.project("Log4 quiet")
    tid = live.seeder.task(pid, live.seeder.status(pid, "To do", "todo", 0), "Quiet")
    seq = _last(live)
    _sql(live, "UPDATE pm_tasks SET updated_at = now(), fields_at = now(), clickup_id = :c,"
               " clickup_synced_at = now(), check_last_run_at = now(),"
               " check_last_result = 'open', check_last_evidence = 'x',"
               " recurrence_spawned_at = now() WHERE id = CAST(:t AS uuid)",
         t=tid, c=uuid.uuid4().hex)
    _sql(live, "UPDATE pm_tasks SET title = title WHERE id = CAST(:t AS uuid)", t=tid)
    _sql(live, "UPDATE pm_tasks SET title = 'x' WHERE false")
    assert _rows(live, seq) == []
    _sql(live, "UPDATE pm_tasks SET title = 'Fixed' WHERE id = CAST(:t AS uuid)", t=tid)
    row, = _rows(live, seq)
    assert (row.actor, row.channel, row.after) == (None, "direct", {"title": "Fixed"})


# ── 2. A delete keeps the tasks ─────────────────────────────────────────────


def _tree(live, name: str) -> SimpleNamespace:
    """Three levels. The lanes and the type belong to the ROOT."""
    child = _mine(live, name)
    root = live.seeder.root(child)
    leaf = str(live.seeder.one(
        "INSERT INTO pm_projects (name, created_by, parent_project_id, organization_id)"
        " VALUES (:n, :m, CAST(:p AS uuid), CAST(:o AS uuid)) RETURNING id",
        n=f"{name} leaf", m=MEMBER, p=child, o=live.org))
    lane, kind = live.seeder.status(root, "Waiting", "todo", 0), _type(live, root, "Bug")
    tasks = {}
    for where, pid in (("root", root), ("child", child), ("leaf", leaf)):
        tasks[where] = _task(live, pid, root, lane, f"{name} {where} task", type_id=kind)
        _assign(live, tasks[where])
    names = {"root": f"{name} space", "child": name, "leaf": f"{name} leaf"}
    return SimpleNamespace(root=root, child=child, leaf=leaf, tasks=tasks, names=names)


def _kept(live, rows: list[Any], tree: SimpleNamespace, *levels: str) -> None:
    deleted = {str(r.task_id): r for r in rows if (r.entity, r.action) == ("task", "delete")}
    assert set(deleted) == {tree.tasks[k] for k in levels}
    for level in levels:
        row = deleted[tree.tasks[level]]
        assert row.before["description"].startswith("The text of")
        assert [a["assignee"] for a in row.before["assignees"]] == [ANN]
        assert (row.labels["project"], row.labels["status"], row.labels["type"]) == (
            tree.names[level], "Waiting", "Bug"), level
        assert (row.actor, row.is_private) == (MEMBER, False)
    assert not [r for r in rows if r.entity == "assignee"], "the task row holds its people"
    assert len({r.tx_id for r in rows}) == 1


async def test_2_a_project_delete_keeps_each_task(live) -> None:
    tree = _tree(live, "Log4 tree")
    seq = _last(live)
    await _request(live, "DELETE", f"/projects/nodes/{tree.root}")
    rows = _rows(live, seq)
    _kept(live, rows, tree, "root", "child", "leaf")
    root = next(r for r in rows if r.entity == "project" and str(r.entity_id) == tree.root)
    assert [s["name"] for s in root.before["statuses"]] == ["Waiting"]
    assert [y["name"] for y in root.before["types"]] == ["Bug"]


async def test_2_a_subproject_delete_keeps_the_names_of_its_parent(live) -> None:
    tree = _tree(live, "Log4 part")
    seq = _last(live)
    await _request(live, "DELETE", f"/projects/nodes/{tree.child}")
    _kept(live, _rows(live, seq), tree, "child", "leaf")


async def test_2_the_order_of_an_import_discard_keeps_each_task(live, member_db) -> None:
    """``import_discard.py`` deletes the tasks first, and then the projects."""
    tree = _tree(live, "Log4 discard")
    seq = _last(live)
    member_db(
        "WITH who AS (SELECT set_config('app.actor', :m, true)) DELETE FROM pm_tasks"
        " WHERE root_project_id = CAST(:r AS uuid) AND (SELECT count(*) FROM who) = 1",
        r=tree.root, m=MEMBER)
    _kept(live, _rows(live, seq), tree, "root", "child", "leaf")


# ── 3. One delete that changes a task twice ─────────────────────────────────


async def test_3_a_task_that_one_delete_changes_twice_gets_one_row(live, member_db) -> None:
    gone, stays = live.seeder.project("Log4 gone"), live.seeder.project("Log4 stays")
    lane, other = (live.seeder.status(p, "To do", "todo", 0) for p in (gone, stays))
    x, y, z = (_task(live, gone, gone, lane, n) for n in ("Parent", "Goal", "Third"))
    task = _task(live, stays, stays, other, "Survivor", parent_task_id=x, goal_task_id=y)
    single = _task(live, stays, stays, other, "Single", parent_task_id=z)
    seq = _last(live)
    member_db("DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)", p=gone)
    changes = [r for r in _rows(live, seq, "task") if r.action == "change"]
    mine = {str(r.task_id): r for r in changes}
    assert len(changes) == 2 and set(mine) == {task, single}
    assert mine[task].before == {"parent_task_id": x, "goal_task_id": y}
    assert mine[task].after == {"parent_task_id": None, "goal_task_id": None}
    assert mine[single].before == {"parent_task_id": z}
    assert not any(r.is_private for r in changes)


# ── 4 to 7. Private work ────────────────────────────────────────────────────


@pytest.mark.parametrize("how", ["personal_owner", "sealed_at"])
async def test_4_a_private_task_is_saved_and_never_read(live, member_db, how) -> None:
    owner = f"Own-{uuid.uuid4().hex[:8]}@mcpwrites.test"
    pid, lane = _personal(live, "Secret garden", owner)
    if how == "sealed_at":
        _set(live, pid, "personal_owner = NULL, sealed_at = now()")
    tid, kept = str(uuid.uuid4()), _task(live, pid, pid, lane, "Secret second")
    seq = _last(live)
    # The role of the app writes private rows that it cannot read back.
    live.seeder.number += 1
    member_db("INSERT INTO pm_tasks (id, title, project_id, root_project_id, status_id,"
              " created_by, organization_id, task_number) VALUES (CAST(:t AS uuid),"
              " 'Secret first', CAST(:p AS uuid), CAST(:p AS uuid), CAST(:s AS uuid), 'x',"
              " CAST(:o AS uuid), :n)", t=tid, p=pid, s=lane, o=live.org, n=live.seeder.number)
    member_db("INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, organization_id)"
              " VALUES (CAST(:t AS uuid), :a, 'x', CAST(:o AS uuid))", t=tid, a=ANN, o=live.org)
    member_db("UPDATE pm_task_assignees SET assigned_by = 'y'"
              " WHERE task_id = CAST(:t AS uuid)", t=tid)
    member_db("UPDATE pm_tasks SET title = 'Secret new' WHERE id = CAST(:t AS uuid)", t=tid)
    member_db("DELETE FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid)", t=tid)
    member_db("DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=tid)
    # The cascade of the project: its `delete` row says private, and names the owner.
    member_db("DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)", p=pid)
    rows = _rows(live, seq, "task", "assignee")
    assert _what(rows) == [
        ("task", "create", True), ("assignee", "create", True), ("assignee", "change", True),
        ("task", "change", True), ("assignee", "delete", True), ("task", "delete", True),
        ("task", "delete", True)]
    assert {r.private_owner for r in rows} == {
        owner.lower() if how == "personal_owner" else None}
    assert str(rows[-1].task_id) == kept
    assert rows[-1].labels["project"] == "Secret garden" and rows[-1].labels["status"] == "Mine"
    read = "SELECT seq FROM pm_change_log WHERE task_id = ANY(CAST(:t AS uuid[]))"
    assert member_db(read, t=[tid, kept]) == []
    assert len(member_db(read, t=[tid, kept], all_rows="on")) == 8
    assert member_db(read, t=[tid, kept], all_rows="on", org=str(uuid.uuid4())) == []


async def test_5_a_move_out_of_private_work_and_back(live, member_db) -> None:
    owner = f"m-{uuid.uuid4().hex[:8]}@mcpwrites.test"
    mine, my_lane = _personal(live, "Hidden plans", owner)
    team = live.seeder.project("Log4 team")
    lane = live.seeder.status(team, "Open", "todo", 0)
    tid = _task(live, mine, mine, my_lane, "Hidden name")
    _assign(live, tid)
    move = ("UPDATE pm_tasks SET project_id = CAST(:p AS uuid), root_project_id ="
            " CAST(:p AS uuid), status_id = CAST(:s AS uuid), title = :n, description = NULL"
            " WHERE id = CAST(:t AS uuid)")
    seq = _last(live)
    member_db(move, p=team, s=lane, n="Open name", t=tid)
    private, shared = _rows(live, seq)
    assert (private.action, private.is_private, private.private_owner) == ("change", True, owner)
    assert private.before["title"] == "Hidden name" and private.after["title"] == "Open name"
    assert (shared.action, shared.is_private, shared.before) == ("became_shared", False, None)
    assert shared.after["title"] == shared.labels["title"] == "Open name"
    assert (shared.labels["project"], shared.labels["status"]) == ("Log4 team", "Open")
    assert [a["assignee"] for a in shared.after["assignees"]] == [ANN]
    assert "Hidden" not in str(shared) and mine not in str(shared) and my_lane not in str(shared)
    assert owner not in str(shared)

    # A direct fix can put a shared task into private work.
    seq = _last(live)
    member_db(move, p=mine, s=my_lane, n="Hidden again", t=tid)
    private, shared = _rows(live, seq)
    assert (private.action, private.is_private, str(private.project_id)) == ("change", True, mine)
    assert (shared.action, shared.is_private, shared.after) == ("became_private", False, None)
    assert (shared.labels["project"], shared.labels["status"], str(shared.project_id)) == (
        "Log4 team", "Open", team)
    assert "Hidden" not in str(shared) and mine not in str(shared)
    seen = member_db("SELECT action FROM pm_change_log WHERE task_id = CAST(:t AS uuid)"
                     " ORDER BY seq", t=tid)
    assert [r[0] for r in seen] == ["became_shared", "became_private"]


async def test_6_a_person_who_goes_to_another_task_changes_two_stories(live) -> None:
    """``merge.py`` moves an assignee row to the task that stays."""
    owner = f"w-{uuid.uuid4().hex[:8]}@mcpwrites.test"
    mine, my_lane = _personal(live, "Hidden merge", owner)
    team = live.seeder.project("Log4 merge")
    a = _task(live, mine, mine, my_lane, "Hidden task")
    b = _task(live, team, team, live.seeder.status(team, "Open", "todo", 0), "Seen task")
    _assign(live, a)
    seq = _last(live)
    _sql(live, "UPDATE pm_task_assignees SET task_id = CAST(:b AS uuid)"
               " WHERE task_id = CAST(:a AS uuid)", a=a, b=b)
    rows = {str(r.task_id): r for r in _rows(live, seq)}
    assert {k: (r.entity, r.action, r.is_private) for k, r in rows.items()} == {
        a: ("assignee", "delete", True), b: ("assignee", "create", False)}
    assert "Hidden" not in str(rows[b]) and a not in str(rows[b])


async def test_7_with_no_project_to_read_the_row_is_private(live) -> None:
    """The owner of a table can turn the keys off, and only then is this possible."""
    pid = live.seeder.project("Log4 lost")
    tid = live.seeder.task(pid, live.seeder.status(pid, "To do", "todo", 0), "Orphan")
    shared = live.seeder.project("Log4 lane keeper")
    lane = live.seeder.status(shared, "Kept", "todo", 0)
    with live.admin.connect() as c:
        # Each trigger that is not of a key stays on. The rollback puts all back.
        c.execute(text("ALTER TABLE pm_projects DISABLE TRIGGER trg_pm_projects_log_delete"))
        c.execute(text("UPDATE pm_tasks SET status_id = CAST(:s AS uuid)"
                       " WHERE id = CAST(:t AS uuid)"), {"s": lane, "t": tid})
        seq = c.execute(text("SELECT max(seq) FROM pm_change_log")).scalar_one()
        # The project goes with no `delete` row, so its task finds neither.
        c.execute(text("DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)"), {"p": pid})
        rows = list(c.execute(text("SELECT * FROM pm_change_log WHERE seq > :s ORDER BY seq"),
                              {"s": seq}))
        c.rollback()
    assert _what(rows) == [("task", "delete", True)]
    assert rows[0].private_owner is None and "project" not in rows[0].labels


async def test_7_a_shared_task_takes_no_status_name_from_private_work(live) -> None:
    owner = f"l-{uuid.uuid4().hex[:8]}@mcpwrites.test"
    mine, my_lane = _personal(live, "Hidden lanes", owner)
    team = live.seeder.project("Log4 borrower")
    with live.admin.connect() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": live.org})
        c.execute(text("DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)"), {"p": mine})
        names = c.execute(text(
            "SELECT pm_change_log_lane(CAST(:o AS uuid), 'statuses', CAST(:s AS uuid), true),"
            " pm_change_log_lane(CAST(:o AS uuid), 'statuses', CAST(:s AS uuid), false)"),
            {"o": live.org, "s": my_lane}).one()
        c.rollback()
    assert tuple(names) == ("Mine", None) and team


async def test_7_a_shared_task_takes_no_name_from_a_live_private_project(live) -> None:
    """A direct fix can move a task and leave its status and its type behind."""
    mine, lane = _personal(live, "Log4 own", "own@mcpwrites.test")
    team = live.seeder.project("Log4 team")
    kind = str(live.seeder.one(
        "INSERT INTO pm_task_types (project_id, name, organization_id)"
        " VALUES (CAST(:p AS uuid), 'My type', CAST(:o AS uuid)) RETURNING id",
        p=mine, o=live.org))
    task = _task(live, mine, mine, lane, "Moves", type_id=kind)
    seq = _last(live)
    _sql(live, "UPDATE pm_tasks SET project_id = CAST(:p AS uuid), root_project_id ="
               " CAST(:p AS uuid) WHERE id = CAST(:t AS uuid)", p=team, t=task)
    rows = {r.is_private: r for r in _rows(live, seq, "task")}
    assert rows[False].action == "became_shared"
    assert not {"status", "type"} & set(rows[False].labels)
    assert (rows[True].labels["status"], rows[True].labels["type"]) == ("Mine", "My type")



# ── 8. A large statement ────────────────────────────────────────────────────


async def test_8_a_tag_delete_over_500_tasks_is_one_act(live) -> None:
    pid = _mine(live, "Log4 many")
    lane = live.seeder.status(pid, "To do", "todo", 0)
    tag = live.seeder.one(
        "INSERT INTO pm_tags (project_id, name, created_by, organization_id)"
        " VALUES (CAST(:p AS uuid), 'old', 'x', CAST(:o AS uuid)) RETURNING id",
        p=live.seeder.root(pid), o=live.org)
    _sql(live, "INSERT INTO pm_tasks (title, project_id, root_project_id, status_id, created_by,"
               " organization_id, task_number, tags) SELECT 'Many ' || n, CAST(:p AS uuid),"
               " CAST(:r AS uuid), CAST(:s AS uuid), 'x', CAST(:o AS uuid), n, ARRAY['old', 'b']"
               " FROM generate_series(100001, 100500) n",
         p=pid, r=live.seeder.root(pid), s=lane, o=live.org)
    seq = _last(live)
    await _request(live, "DELETE", f"/projects/tags/{tag}")
    rows = _rows(live, seq, "task")
    assert len(rows) == len({r.task_id for r in rows}) == 500
    assert len({r.tx_id for r in rows}) == 1
    assert {(r.action, str(r.after), r.actor) for r in rows} == {
        ("change", "{'tags': ['b']}", MEMBER)}
    with live.admin.begin() as c:
        # Bit 1 of tgtype is a trigger for each row. A delete is one, on purpose.
        each = {r[0] for r in c.execute(text(
            "SELECT tgname FROM pg_trigger WHERE tgfoid = 'pm_change_log_write_task'::regproc"
            " AND tgtype & 1 = 1"))}
        config = c.execute(text("SELECT proconfig FROM pg_proc"
                                " WHERE oid = 'pm_change_log_write_task'::regproc")).scalar_one()
    assert each == {"trg_pm_tasks_log_delete", "trg_pm_task_assignees_log_delete"}
    assert "jit=off" in config


@pytest.mark.parametrize("role", ["app", "owner of the tables"])
async def test_6_an_organization_with_tasks_can_still_be_deleted(live, member_db, role) -> None:
    """The cascade deletes and empties tasks after the organization is gone. A log row
    then has no organization, so it would stop the delete (§3.8a.5 item 7)."""
    org = str(uuid.uuid4())
    _sql(live, "INSERT INTO organization (id, slug, display_name) VALUES (:i, :s, 'Log4')",
         i=org, s=f"log4-{org[:8]}")
    other = SimpleNamespace(seeder=log3.w._Seeder(live.admin, org), org=org)
    one, two = other.seeder.project("One"), other.seeder.project("Two")
    lane, away = (other.seeder.status(p, "To do", "todo", 0) for p in (one, two))
    parent, goal = (_task(other, one, one, lane, n) for n in ("Parent", "Goal"))
    task = _task(other, two, two, away, "T", parent_task_id=parent, goal_task_id=goal)
    _sql(live, "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, organization_id)"
               " VALUES (CAST(:t AS uuid), :a, 'x', CAST(:o AS uuid))", t=task, a=ANN, o=org)
    left = ("SELECT (SELECT count(*) FROM pm_change_log WHERE organization_id = CAST(:i AS uuid)"
            " AND entity IN ('task', 'assignee')),"
            " (SELECT count(*) FROM organization WHERE id = CAST(:i AS uuid))")

    def counts() -> tuple[int, int]:
        with live.admin.begin() as c:
            return tuple(c.execute(text(left), {"i": org}).one())

    assert counts() == (4, 1)
    sql = "DELETE FROM organization WHERE id = CAST(:i AS uuid)"
    if role == "app":
        member_db(sql, org=org, i=org)
    else:
        _sql(live, sql, i=org)
    assert counts() == (0, 0)


async def test_7_the_gone_projects_are_of_this_act_and_this_organization(live) -> None:
    """The rows of another organization, or of an earlier act, name nothing here."""
    org = str(uuid.uuid4())
    _sql(live, "INSERT INTO organization (id, slug, display_name) VALUES (:i, :s, 'Log4b')",
         i=org, s=f"log4b-{org[:8]}")
    theirs = log3.w._Seeder(live.admin, org).project("Theirs")
    early, mine = live.seeder.project("Early"), live.seeder.project("Now")
    _sql(live, "DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)", p=early)
    with live.admin.begin() as c:
        c.execute(text("DELETE FROM pm_projects WHERE id = ANY(CAST(:p AS uuid[]))"),
                  {"p": [mine, theirs]})
        for owner, project in ((live.org, mine), (org, theirs)):
            got = c.execute(text("SELECT project FROM pm_change_log_gone_projects("
                                 "CAST(:o AS uuid))"), {"o": owner}).all()
            assert [str(r[0]) for r in got] == [project]


async def test_8_a_project_delete_reads_no_task_row_for_each_task(live) -> None:
    """Each task asks for the `delete` row of its project. If that read passes the rows
    of the tasks that are gone already, 5,000 tasks took 9.5 s and not about 4 s."""
    pid = live.seeder.project("Log4 large")
    lane = live.seeder.status(pid, "To do", "todo", 0)
    _sql(live, "INSERT INTO pm_tasks (title, project_id, root_project_id, status_id, created_by,"
               " organization_id, task_number) SELECT 'Large ' || n, CAST(:p AS uuid),"
               " CAST(:p AS uuid), CAST(:s AS uuid), 'x', CAST(:o AS uuid), n"
               " FROM generate_series(200001, 200300) n", p=pid, s=lane, o=live.org)
    with live.admin.begin() as c:
        body = c.execute(text("SELECT prosrc FROM pg_proc"
                              " WHERE proname = 'pm_change_log_gone_projects'")).scalar_one()
        c.execute(text("DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)"), {"p": pid})
        gone = c.execute(text("SELECT count(*) FROM pm_change_log WHERE entity = 'task'"
                              " AND tx_id = (pg_current_xact_id()::text)::bigint")).scalar_one()
        # A small table can still get a sequential scan, which says nothing here.
        c.execute(text("SET LOCAL enable_seqscan = off"))
        plan = c.exec_driver_sql("EXPLAIN (ANALYZE, FORMAT JSON) "
                                 + body.replace("p_org", f"'{live.org}'::uuid")).scalar_one()
    assert gone == 300

    def nodes(node: dict[str, Any]) -> list[dict[str, Any]]:
        return [node, *(n for child in node.get("Plans", []) for n in nodes(child))]

    reads = nodes(plan[0]["Plan"])
    assert sum(n.get("Rows Removed by Filter", 0) for n in reads) == 0, plan
    assert max(n["Actual Rows"] for n in reads) == 1, plan


async def test_8_an_edit_does_not_stamp_its_task_a_second_time(live) -> None:
    """A bulk edit of 500 tasks sent 500 stamps that changed nothing, and each one
    started the trigger. A new row version has a new ``ctid``."""
    from acb_common.db import tenant_session
    from gateway.routes.projects.core import touch_task

    pid = _mine(live, "Log4 stamp")
    lane = live.seeder.status(pid, "To do", "todo", 0)
    edited, quiet = (_task(live, pid, live.seeder.root(pid), lane, n) for n in ("E", "Q"))
    _sql(live, "UPDATE pm_tasks SET updated_at = now() - interval '1 day'"
               " WHERE project_id = CAST(:p AS uuid)", p=pid)

    async def state(db) -> dict[str, tuple[str, bool]]:
        return {str(r.id): (r.v, r.fresh) for r in await db.execute(text(
            "SELECT id, ctid::text AS v, updated_at = now() AS fresh FROM pm_tasks"
            " WHERE project_id = CAST(:p AS uuid)"), {"p": pid})}

    async with tenant_engine_scope(live.app_dsn), tenant_session(live.org) as db:
        await db.execute(text("UPDATE pm_tasks SET estimate_mins = 5, updated_at = now()"
                              " WHERE id = CAST(:t AS uuid)"), {"t": edited})
        before = await state(db)
        await touch_task(db, edited, quiet)
        after = await state(db)
    assert before[edited][1] and not before[quiet][1]
    assert after[edited] == before[edited]
    assert after[quiet][1], "a task that nobody stamped must still get its stamp"


# ── 9. The script ───────────────────────────────────────────────────────────

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "pm_change_log.py"


@pytest.fixture
def script() -> Any:
    spec = importlib.util.spec_from_file_location("pm_change_log_script", _PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _read(live, script, org: str, choice: str, **kw: Any) -> list[Any]:
    async with tenant_engine_scope(live.app_dsn):
        return await script.read(org, choice, **kw)


async def test_9_the_script_tells_the_story_and_hides_private_work(live, script) -> None:
    tree = _tree(live, "Log4 story")
    owner = f"s-{uuid.uuid4().hex[:8]}@mcpwrites.test"
    mine, my_lane = _personal(live, "Hidden story", owner)
    secret = _task(live, mine, mine, my_lane, "Hidden task")
    await _request(live, "DELETE", f"/projects/nodes/{tree.root}")
    _sql(live, "DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)", p=mine)

    story = await _read(live, script, live.org, "project", target=tree.root, private=False)
    page = "\n".join(script.show(r) for r in story)
    for level in ("root", "child", "leaf"):
        assert f"The text of Log4 story {level} task" in page
    assert f"by {MEMBER}, through app" in page and "Hidden" not in page
    assert await _read(live, script, live.org, "task", target=secret, private=False) == []
    # The rows from the time before the project became private stay shared.
    early = await _read(live, script, live.org, "project", target=mine, private=False)
    assert [r.action for r in early if r.entity == "project"] == ["create", "became_private"]
    assert not any(r.is_private for r in early)
    got = await _read(live, script, live.org, "task", target=secret, private=True)
    assert [r.action for r in got] == ["create", "delete"]
    assert "[PRIVATE]" in script.show(got[0])
    newest = await _read(live, script, live.org, "deleted", target=None, private=False, most=4)
    assert len(newest) == 4 and not any(r.is_private for r in newest)
    assert await _read(live, script, str(uuid.uuid4()), "project", target=tree.root, private=True) == []


def test_9_the_script_refuses_a_run_with_no_reason_or_no_journal(
        script, monkeypatch, capsys) -> None:
    org, task = str(uuid.uuid4()), str(uuid.uuid4())
    reads, lines = [], []

    async def fake(*a: Any, **kw: Any) -> list[Any]:
        reads.append((a, kw))
        return []

    monkeypatch.setattr(script, "read", fake)
    monkeypatch.setattr(script, "journal", lines.append)
    for argv in (["--task", task, "--reason", "r"], ["--org", org, "--task", task],
                 ["--org", org, "--task", task, "--reason", "  "], ["--org", org, "--reason", "r"],
                 ["--org", org, "--reason", "r", "--deleted", "0"]):
        with pytest.raises(SystemExit):
            script.main(argv)
    assert not reads and not lines

    assert script.main(["--org", org, "--task", task, "--reason", "a\nfix", "--private"]) == 0
    said = json.loads(lines[0])
    assert (said["org"], said["read"], said["reason"], said["private"]) == (
        org, f"task={task}", "a fix", True)
    assert said["login"] and len(reads) == 1

    def broken(line: str) -> None:
        raise OSError("no journal")

    monkeypatch.setattr(script, "journal", broken)
    assert script.main(["--org", org, "--task", task, "--reason", "r"]) == 3
    assert len(reads) == 1 and "REFUSED" in capsys.readouterr().out


def test_9_a_text_of_a_member_cannot_change_the_terminal(script) -> None:
    evil = "a\x1b[2J\n2026-01-01 delete task: B\r\u202ec\x9b1m"
    row = SimpleNamespace(
        at=datetime(2026, 12, 31, tzinfo=UTC), action="change", entity="assignee",
        entity_key=evil, entity_id=None, labels={"title": evil, "project": evil}, actor=evil,
        on_behalf_of=evil, db_role="x", channel="app", is_private=False,
        before={"title": evil, "tags": [evil]}, after={"title": None}, cut=None)
    out = script.show(row)
    assert out.count("\n") == 3
    assert all(c.isprintable() or c == "\n" for c in out)
    assert "\\x1b[2J\\n2026" in out


def test_9_a_row_reads_as_plain_text(script) -> None:
    row = SimpleNamespace(
        at=datetime(2026, 12, 31, tzinfo=UTC), action="change", entity="task", entity_key=None,
        entity_id="1", labels={"title": "Buy", "ref": "#7", "project": "Launch"}, actor=None,
        db_role="fixer", on_behalf_of=None, channel="direct", is_private=False,
        before={"title": "Bye"}, after={"title": "Buy"}, cut=None)
    said = script.show(row)
    assert "change task: #7 Buy in Launch" in said and "title: Bye -> Buy" in said
    assert "nobody known (database login fixer), through direct" in said
