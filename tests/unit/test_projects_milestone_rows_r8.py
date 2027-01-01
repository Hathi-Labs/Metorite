"""WS-39 EM-7: the milestone of each task row, and Hidden subtasks (R8).

Spec: ``project-docs/specs/project_management_app.md`` §13.10.6. The code is
``gateway/routes/projects/milestone_rows.py``. The fixtures are the ones of the
plan door (``test_projects_plan_apply_r8.py``): real Postgres, the RLS
promotion, a NON-privileged role and two organizations.

Run::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<db>
    uv run pytest tests/unit/test_projects_milestone_rows_r8.py -v -rs
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import delta
from sqlalchemy import text

from tests.unit.test_projects_plan_apply_r8 import (
    _DB_GATE,
    _add,
    _exec,
    _ok,
    _place,
    _session,
    _t,
    _undo,
    w,
    world,
)

__all__ = ["w", "world"]


async def _rows(call: Any, user: Any, project: str, **params: str) -> dict[str, dict]:
    query = "&".join(f"{k}={v}" for k, v in {
        "project_id": project, "include_subtree": "true", **params}.items())
    got = await call(user, "GET", f"/tasks?{query}")
    assert got.status_code == 200, got.text
    return {r["title"]: r for r in got.json()["rows"]}


async def _seed(call: Any, w: Any, at: Any) -> str:
    """One milestone with two tasks, a subtask below one, and loose work."""
    got = await _ok(call, w.alice, at.id, milestones=[{
        "name": "Opening day", "date": "2027-03-01",
        "tasks": [_t("a", due="2027-02-10"), _t("b")],
    }])
    milestone = got["milestones"][0]["id"]
    ids = {t["key"]: t["id"] for t in got["tasks"]}
    sub = await _add(call, w.alice, at.id, "Deep", parent_task_id=ids["a"])
    await _add(call, w.alice, at.id, "Deeper", parent_task_id=sub)
    loose = await _add(call, w.alice, at.id, "Loose")
    await _add(call, w.alice, at.id, "Under loose", parent_task_id=loose)
    return milestone


@_DB_GATE
class TestTheRows:
    async def test_each_row_names_its_nearest_milestone(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            milestone = await _seed(call, w, at)
            rows = await _rows(call, w.alice, at.id)
            direct = {"id": milestone, "title": "Opening day", "direct": True}
            below = {**direct, "direct": False}
            assert rows["Task a"]["milestone"] == direct
            assert rows["Task b"]["milestone"] == direct
            assert rows["Deep"]["milestone"] == below
            assert rows["Deeper"]["milestone"] == below
            assert rows["Opening day"]["milestone"] is None
            assert rows["Loose"]["milestone"] is None
            assert rows["Under loose"]["milestone"] is None
            # The grandchild resolves with no other row of the answer.
            [only] = (await _rows(call, w.alice, at.id, q="Deeper")).values()
            assert only["milestone"] == below

    async def test_hidden_subtasks_keep_the_tasks_of_a_milestone(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            await _seed(call, w, at)
            plain = await _rows(call, w.alice, at.id, top_level="true")
            assert set(plain) == {"Opening day", "Loose"}
            kept = await _rows(
                call, w.alice, at.id, top_level="true", milestone_children="true")
            assert set(kept) == {"Opening day", "Loose", "Task a", "Task b"}

    async def test_the_backlog_read_keeps_them_once(self, w, monkeypatch):
        # Task 7373: the query of `backlogCanvas.backlogQuery`, as it is.
        monkeypatch.setattr(get_settings(), "projects_sprints_orgs", "*")
        async with _session(w) as call:
            at = await _place(call, w)
            await _seed(call, w, at)
            planned = await _add(call, w.alice, at.id, "Task in a sprint")
            _exec(w, "UPDATE pm_tasks SET parent_task_id = (SELECT parent_task_id"
                     " FROM pm_tasks WHERE title = 'Task a' AND project_id ="
                     " CAST(:p AS uuid)) WHERE id = CAST(:t AS uuid)",
                  p=at.id, t=planned)
            cycle = await call(w.alice, "POST", f"/nodes/{at.id}/cycles",
                               {"name": "Sprint 1", "starts_on": "2027-02-01",
                                     "ends_on": "2027-02-07"})
            assert cycle.status_code == 201, cycle.text
            put = await call(w.alice, "POST", f"/cycles/{cycle.json()['cycle']['id']}/tasks",
                             {"task_id": planned})
            assert put.status_code == 200, put.text
            got = await call(
                w.alice, "GET",
                f"/tasks?project_id={at.id}&include_subtree=true&cycle=none"
                "&status_category=triage,backlog,todo,in_progress&top_level=true"
                "&milestone_children=true&sort=importance&direction=desc"
                "&page=1&page_size=100")
            assert got.status_code == 200, got.text
            titles = sorted(row["title"] for row in got.json()["rows"])
            assert titles == ["Loose", "Opening day", "Task a", "Task b"]
            assert got.json()["total"] == 4

    async def test_the_calendar_reads_it_too(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            milestone = await _seed(call, w, at)
            got = await call(w.alice, "GET",
                             f"/calendar?project_id={at.id}&include_subtree=true"
                             "&from=2027-02-01&to=2027-03-31&include_undated=true")
            assert got.status_code == 200, got.text
            rows = {r["title"]: r for r in got.json()["rows"] + got.json()["unscheduled"]}
            assert rows["Task a"]["milestone"]["id"] == milestone
            assert rows["Task b"]["milestone"]["id"] == milestone

    async def test_a_milestone_the_reader_cannot_see_gives_no_name(self, w):
        async with _session(w) as call:
            closed = await _place(call, w, closed=True)
            got = await _ok(call, w.alice, closed.id, milestones=[{"name": "Secret plan"}])
            secret = got["milestones"][0]["id"]
            open_ = await _place(call, w)
            child = await _add(call, w.alice, open_.id, "Seen work")
            _exec(w, "UPDATE pm_tasks SET parent_task_id = CAST(:p AS uuid)"
                     " WHERE id = CAST(:t AS uuid)", p=secret, t=child)
            rows = await _rows(call, w.bob, open_.id)
            assert rows["Seen work"]["milestone"] == {"hidden": True, "direct": True}
            assert "Secret plan" not in str(rows)
            # It still shows with Hidden: its parent is a milestone.
            kept = await _rows(
                call, w.bob, open_.id, top_level="true", milestone_children="true")
            assert "Seen work" in kept

    async def test_with_the_flag_off_nothing_changes(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            await _seed(call, w, at)
            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
            rows = await _rows(call, w.alice, at.id)
            assert all("milestone" not in row for row in rows.values())
            kept = await _rows(
                call, w.alice, at.id, top_level="true", milestone_children="true")
            assert set(kept) == {"Opening day", "Loose"}


def test_a_saved_view_keeps_the_milestone_axis() -> None:
    """``milestone`` is a legal value for the columns and for the lanes."""
    from gateway.routes.projects.filters import normalise_view_config

    cols = normalise_view_config({"group_by": "milestone", "sub_group_by": "assignee"})
    lanes = normalise_view_config({"group_by": "status", "sub_group_by": "milestone"})

    assert (cols["group_by"], cols["sub_group_by"]) == ("milestone", "assignee")
    assert lanes["sub_group_by"] == "milestone"


@_DB_GATE
class TestTheRepairs:
    async def test_an_archived_milestone_keeps_its_open_work_on_screen(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            old = await _seed(call, w, at)
            live = (await _ok(call, w.alice, at.id, milestones=[{"name": "Next"}]))
            live_id = live["milestones"][0]["id"]
            _exec(w, "UPDATE pm_tasks SET archived_at = now()"
                     " WHERE id = CAST(:t AS uuid)", t=old)
            rows = await _rows(call, w.alice, at.id)
            assert rows["Task a"]["milestone"] == {"archived": True, "direct": True}
            assert rows["Deep"]["milestone"] == {"archived": True, "direct": False}
            kept = await _rows(
                call, w.alice, at.id, top_level="true", milestone_children="true")
            assert {"Task a", "Task b"} <= set(kept)

            # Into a live milestone, through the plan door.
            await _ok(call, w.alice, at.id, milestones=[{
                "milestone_id": live_id,
                "tasks": [{"task_id": rows["Task a"]["id"]}]}])
            # Out to the top level, through the move door.
            moved = await call(w.alice, "POST", f"/tasks/{rows['Task b']['id']}/move",
                               {"parent_task_id": None})
            assert moved.status_code == 200, moved.text
            after = await _rows(call, w.alice, at.id)
            assert after["Task a"]["milestone"]["id"] == live_id
            assert after["Task b"]["milestone"] is None

    async def test_the_lane_counts_name_their_milestones(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            await _seed(call, w, at)

            async def counts() -> dict:
                got = await call(
                    w.alice, "GET",
                    f"/tasks?project_id={at.id}&include_subtree=true"
                    "&with_status_counts=true&page_size=1")
                assert got.status_code == 200, got.text
                return got.json()

            body = await counts()
            # One milestone, on a page that does not hold it.
            assert sum(body["milestone_status_counts"].values()) == 1
            assert sum(body["status_counts"].values()) > 1
            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
            off = await counts()
            # Off, the key is not on the wire. No other key goes with it.
            assert set(body) - set(off) == {"milestone_status_counts"}


def test_the_sql_reads_no_name_that_the_reader_cannot_see() -> None:
    """The database gives the id and the title only behind the visibility test."""
    from gateway.routes.projects import milestone_rows

    assert "CASE WHEN ({visible}) AND t.archived_at IS NULL THEN t.title END" \
        in milestone_rows._SQL
    assert "t.id, t.title" not in milestone_rows._SQL


async def _send(
    call: Any, user: Any, method: str, path: str, body: Any, match: str | None = None,
) -> Any:
    """One request with the ``If-Match`` that the Undo of the web sends."""
    call.users[str(id(user))] = user
    headers = {"x-test-as": str(id(user))} | ({"If-Match": match} if match else {})
    return await call.client.request(method, f"/projects{path}", json=body, headers=headers)


def _held(w: Any, task: str) -> tuple[str, str | None]:
    """The status and the parent of *task*, read in SQL."""
    with w.eng.connect() as c:
        row = c.execute(text(
            "SELECT status_id, parent_task_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"
        ), {"t": task}).one()
    return str(row.status_id), str(row.parent_task_id) if row.parent_task_id else None


@_DB_GATE
class TestOneDragOneUndo:
    """The writes of ``lib/milestoneDrop.ts``, in its order, on a real database."""

    async def _ready(self, call: Any, w: Any) -> tuple[Any, ...]:
        at = await _place(call, w)
        milestone = await _seed(call, w, at)
        rows = await _rows(call, w.alice, at.id)
        lanes = (await call(w.alice, "GET", f"/nodes/{at.id}/statuses")).json()["rows"]
        task = rows["Loose"]["id"]
        other = next(s["id"] for s in lanes
                     if s["id"] != rows["Loose"]["status_id"] and s["category"] != "done")
        return at, milestone, task, rows["Loose"]["status_id"], other

    async def test_into_a_milestone_and_back(self, w):
        async with _session(w) as call:
            at, milestone, task, first, second = await self._ready(call, w)
            plan = await _ok(call, w.alice, at.id, milestones=[
                {"milestone_id": milestone, "tasks": [{"task_id": task}]}])
            set_ = await _send(call, w.alice, "PATCH", f"/tasks/{task}", {"status_id": second})
            assert set_.status_code == 200, set_.text
            assert _held(w, task) == (second, milestone)

            back = await _send(call, w.alice, "PATCH", f"/tasks/{task}", {"status_id": first},
                               set_.json()["updated_at"])
            assert back.status_code == 200, back.text
            out = await _send(call, w.alice, "POST", f"/tasks/{task}/move",
                              {"parent_task_id": None}, back.json()["updated_at"])
            assert out.status_code == 200, out.text
            assert _held(w, task) == (first, None)
            # Why the web does not call the plan door here: its rule leaves a
            # task whose fields changed after the plan, ours included.
            left = (await _undo(call, w.alice, plan["plan_id"])).json()["left"]
            assert [row["reason"] for row in left] == ["changed"]

    async def test_out_of_a_milestone_and_back(self, w):
        async with _session(w) as call:
            _at, milestone, _task, _first, second = await self._ready(call, w)
            rows = await _rows(call, w.alice, _at.id)
            task, first = rows["Task b"]["id"], rows["Task b"]["status_id"]
            out = await _send(call, w.alice, "POST", f"/tasks/{task}/move",
                              {"parent_task_id": None})
            assert out.status_code == 200, out.text
            set_ = await _send(call, w.alice, "PATCH", f"/tasks/{task}", {"status_id": second})
            assert _held(w, task) == (second, None)

            back = await _send(call, w.alice, "PATCH", f"/tasks/{task}", {"status_id": first},
                               set_.json()["updated_at"])
            assert back.status_code == 200, back.text
            put = await _send(call, w.alice, "POST", f"/tasks/{task}/move",
                              {"parent_task_id": milestone}, back.json()["updated_at"])
            assert put.status_code == 200, put.text
            assert _held(w, task) == (first, milestone)

    async def test_two_drags_undo_on_the_versions_of_their_own_writes(self, w):
        async with _session(w) as call:
            at, milestone, task, _first, _second = await self._ready(call, w)
            next_ = (await _ok(call, w.alice, at.id, milestones=[{"name": "Next"}]))
            next_ = next_["milestones"][0]["id"]

            async def drop(home: str) -> str:
                got = await _ok(call, w.alice, at.id, milestones=[
                    {"milestone_id": home, "tasks": [{"task_id": task}]}])
                return got["moved"][0]["version"]

            await drop(milestone)
            second = await drop(next_)
            back = await _send(call, w.alice, "POST", f"/tasks/{task}/move",
                               {"parent_task_id": milestone}, second)
            assert back.status_code == 200, back.text
            out = await _send(call, w.alice, "POST", f"/tasks/{task}/move",
                              {"parent_task_id": None}, back.json()["updated_at"])
            assert out.status_code == 200, out.text
            assert _held(w, task)[1] is None

    async def test_the_undo_of_a_drag_never_reaches_a_hidden_parent(self, w):
        async with _session(w) as call:
            closed = await _place(call, w, closed=True)
            parent = await _add(call, w.alice, closed.id, "Secret plan")
            child = await _add(call, w.alice, closed.id, "Shown", parent_task_id=parent,
                               assignees=[w.bob.email])
            _exec(w, "INSERT INTO pm_project_grants (organization_id, project_id, subject,"
                     " created_by) VALUES (:o, :p, :e, :e)",
                  o=w.org_a, p=closed.id, e=w.bob.email)
            other = await _place(call, w, closed=True)
            _exec(w, "UPDATE pm_tasks SET project_id = CAST(:p AS uuid), root_project_id ="
                     " CAST(:r AS uuid), task_number = 9002 WHERE id = CAST(:t AS uuid)",
                  p=other.id, r=other.space, t=parent)
            # Bob takes the task out. The server lets him, as before EM-7.
            out = await _send(call, w.bob, "POST", f"/tasks/{child}/move",
                              {"parent_task_id": None})
            assert out.status_code == 200, out.text
            # His Undo asks for the hidden parent: 404, and nothing is written.
            back = await _send(call, w.bob, "POST", f"/tasks/{child}/move",
                               {"parent_task_id": parent}, out.json()["updated_at"])
            assert back.status_code == 404, back.text
            assert "Secret" not in back.text
            assert _held(w, child)[1] is None

    async def test_the_write_of_another_person_stops_the_undo(self, w):
        async with _session(w) as call:
            _at, milestone, task, first, second = await self._ready(call, w)
            set_ = await _send(call, w.alice, "PATCH", f"/tasks/{task}", {"status_id": second})
            version = set_.json()["updated_at"]
            renamed = await _send(call, w.alice, "PATCH", f"/tasks/{task}", {"title": "Theirs"})
            assert renamed.status_code == 200, renamed.text
            for method, path, body in (
                ("PATCH", f"/tasks/{task}", {"status_id": first}),
                ("POST", f"/tasks/{task}/move", {"parent_task_id": milestone}),
            ):
                got = await _send(call, w.alice, method, path, body, version)
                assert got.status_code == 412, got.text
            assert _held(w, task) == (second, None)

    async def test_the_move_door_gives_back_a_milestone_of_another_project(self, w):
        async with _session(w) as call:
            at, _milestone, task, _first, _second = await self._ready(call, w)
            sub = await call(w.alice, "POST", "/nodes",
                             {"name": "Sub", "parent_project_id": at.id})
            assert sub.status_code == 201, sub.text
            far = (await _ok(call, w.alice, sub.json()["id"],
                             milestones=[{"name": "Far"}]))["milestones"][0]["id"]
            for parent in (far, None, far):
                got = await _send(call, w.alice, "POST", f"/tasks/{task}/move",
                                  {"parent_task_id": parent})
                assert got.status_code == 200, got.text
                assert _held(w, task)[1] == parent


@_DB_GATE
class TestTheOtherReads:
    """The delta and the export take the same clause and the same flag."""

    async def test_the_delta_keeps_the_tasks_of_a_milestone(self, w, monkeypatch):
        # The delta reads rows older than its lag. A seeded row is new.
        monkeypatch.setattr(delta, "HORIZON_LAG_SECONDS", 0)
        async with _session(w) as call:
            at = await _place(call, w)
            milestone = await _seed(call, w, at)

            async def changed(extra: str) -> dict[str, dict]:
                got = await call(
                    w.alice, "GET",
                    f"/delta/tasks?project_id={at.id}&include_subtree=true&top_level=true{extra}")
                assert got.status_code == 200, got.text
                return {r["title"]: r for r in got.json()["rows"]}

            kept = await changed("&milestone_children=true")
            assert "Deep" not in kept
            assert kept["Task a"]["milestone"]["id"] == milestone
            assert "Task a" not in await changed("")
            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
            off = await changed("&milestone_children=true")
            assert "Loose" in off and "Task a" not in off
            assert all(r.get("milestone") is None for r in off.values())

    async def test_the_export_keeps_them_only_with_the_flag(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            await _seed(call, w, at)

            async def file() -> str:
                got = await call(
                    w.alice, "GET",
                    f"/export/tasks.csv?project_id={at.id}&include_subtree=true"
                    "&top_level=true&milestone_children=true")
                assert got.status_code == 200, got.text
                return got.text

            assert "Task a" in await file()
            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
            off = await file()
            assert "Loose" in off and "Task a" not in off
