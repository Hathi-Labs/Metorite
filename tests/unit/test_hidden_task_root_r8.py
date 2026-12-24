"""Task 6656 (row HP-3b): no task gives the id of a hidden space, on a real database (R8).

``project_management_app.md`` §14.9 rule 4: a hidden space is never named. A
member with a grant on a child project sees its tasks. Each task row held
``root_project_id``, the id of the space above, which that member cannot see.
Now that id is ``null`` and ``root_hidden`` is true.

Access is HIGH, so this file runs the real routes on a promoted catalog, as a
NON-privileged role that FORCE ROW LEVEL SECURITY binds. The world and its
people are those of ``test_hidden_parent_flag_r8.py``: LEAD sees each space,
and OUTSIDER sees the child. ``test_task_root_mask_coverage.py`` is the source fence that holds a
new route to the mask.

Run (one private ladder database)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://...
    uv run pytest tests/unit/test_hidden_task_root_r8.py -v -rs

**The mutations (R7).** Each one turned the named test red.

* M1. ``core.mask_task_roots``: drop the null of the id.
  ``test_r8_no_read_of_a_task_names_the_hidden_root``.
* M2. ``core.mask_task_roots``: hide each root.
  ``test_r8_a_member_who_sees_the_root_keeps_the_id`` and
  ``test_r8_the_owner_of_a_personal_root_keeps_the_id``.
* M3. ``core.require_task_precondition``: send the plain row.
  ``test_r8_no_write_of_a_task_names_the_hidden_root`` (the 412).
* M4. ``core.mask_task_roots``: treat a visible parent as a visible root (use
  the project of the task). ``test_r8_a_hidden_space_above_a_visible_parent``.
* M5. ``personal.my_inbox``: drop the mask.
  ``test_r8_no_read_of_a_task_names_the_hidden_root``.
* M6. ``personal._read_my_task``: ignore the reader. The same test.
* M7. ``move._public``: send the plan as it is.
  ``test_r8_the_move_preview_masks_both_roots``.
* M8. ``move._public``: copy one flag into the other. The same test.
* M9. ``tasks.move_task_in``: ``crosses_root`` is always false.
  ``test_r8_the_move_answer_says_that_the_space_changed``.
* M10. ``move.move_tasks``: ``crosses_root`` is always true. The same test.
* M11. ``search.task_refs``: read *task* by a plain SELECT with no visibility.
  ``test_r8_the_refs_of_a_task_read_its_hidden_root``.
* M12. ``search.task_refs``: drop the root filter of *task*. The same test.
* M13. ``custom_fields.assert_required_fields_present``: drop the mask.
  ``test_r8_the_required_field_of_a_hidden_root_gives_no_id``.
* M14. ``tags._where_tag_lives``: read the name with no visibility.
  ``test_r8_the_rename_of_an_org_tag_names_no_hidden_space``.
* M15. ``tree.patch_node``: answer the unchanged row with no mask.
  ``test_r8_a_project_patch_with_no_values_names_no_hidden_parent``.
* M16. ``skill_projects.reads.lane_nodes``: the root only.
  ``test_r8_the_chat_shows_the_status_names``.
* M17. ``skill_projects.writes.create_field``: drop the refusal.
  ``test_r8_the_chat_refuses_a_required_field_before_its_card``.
* M18. ``core.visible_parent_ids``: drop the agent from the visibility.
  ``test_r8_a_pin_that_leaves_out_the_root_masks_it``.
* M23. ``activities.get_timeline``: drop ``drop_unseen_sources``.
  ``test_r8_the_timeline_names_no_hidden_source``.
* M24. ``activities.drop_unseen_sources``: drop each id. The same test.
* M25. ``move.move_tasks``: do not read ``crosses_root`` of a carried subtask.
  ``test_r8_a_carried_subtask_can_change_the_space_alone``.
* M26. ``search.task_refs``: no check that *root* and *task* agree.
  ``test_r8_the_refs_of_a_task_read_its_hidden_root``.
* M27. ``personal.my_led_projects``: do not pass the reader.
  ``test_r8_the_led_tasks_pass_the_mask``.
* M28. ``skill_projects.writes._space_of``: ``hidden=False`` when the walk ends
  at a hidden parent. ``test_the_walk_to_the_space_names_no_space`` in
  ``test_hidden_parent_flag.py``.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from sqlalchemy import text

from tests.unit import test_mcp_edge_delete as d
from tests.unit import test_mcp_edge_writes as w
from tests.unit._projects_agent_fakes import approve
from tests.unit.test_hidden_parent_flag_r8 import (
    _inheriting,
    _lane,
    _name,
    _vocab_row,
    _with_if_match,
)
from tests.unit.test_projects_grant_tools_r8 import OUTSIDER, _private
from tests.unit.test_projects_write_authority import (  # noqa: F401 — the fixtures
    LEAD,
    _as,
    _chat,
    live,
    live_app,
    redis_fake,
    world,
)

pytestmark = w._DB_GATE

OLD = '"2001-01-01T00:00:00+00:00"'
DAY = "2026-12-15T09:00:00+00:00"
WINDOW = "from=2026-12-01&to=2026-12-31"


@pytest.fixture(params=["members flag off", "members flag on"])
def members_flag(request, live, monkeypatch) -> str:  # noqa: F811
    """Item 6: the main cases run with ``PROJECT_MEMBERS_ORGS`` off and on."""
    from acb_common import get_settings

    on = live.org if request.param.endswith("on") else ""
    monkeypatch.setattr(get_settings(), "project_members_orgs", on)
    return request.param


def _space(wld: Any) -> tuple[str, str]:
    """A space that OUTSIDER cannot see, with three lanes, and a
    child project with a grant for OUTSIDER: ``(space, child)``."""
    space = _private(wld, _name())
    _lane(wld, space)
    wld.seeder.one(
        "INSERT INTO pm_task_statuses (project_id, name, color, position, category,"
        " organization_id) VALUES (CAST(:p AS uuid), 'Finished', 'green', 1, 'done',"
        " CAST(:o AS uuid)), (CAST(:p AS uuid), 'Doing', 'blue', 2, 'in_progress',"
        " CAST(:o AS uuid)) RETURNING id", p=space, o=wld.org)
    child = _inheriting(wld, space)
    d._grant(wld.seeder, child, LEAD)
    return space, child


async def _make(wld: Any, who: str, project: str, **more: Any) -> dict[str, Any]:
    r = await _as(wld, who, "POST", "/projects/tasks",
                  {"title": _name(), "project_id": project, **more})
    assert r.status_code == 201, r.text
    return r.json()


def _root(wld: Any, task: str) -> str:
    """The stored root. The mask changes no row."""
    with wld.admin.begin() as c:
        return str(c.execute(text(
            "SELECT root_project_id FROM pm_tasks WHERE id = CAST(:i AS uuid)"),
            {"i": task}).scalar_one())


def _rows(body: Any, task: str) -> list[dict[str, Any]]:
    """Each task row of *task* in a body, at any depth."""
    if isinstance(body, list):
        return [r for item in body for r in _rows(item, task)]
    if not isinstance(body, dict):
        return []
    here = [body] if body.get("id") == task and "root_project_id" in body else []
    return here + [r for v in body.values() for r in _rows(v, task)]


async def _reads(wld: Any, who: str, child: str, task: str) -> dict[str, Any]:
    """Each read that returns the task as a row: ``{route: the answer}``."""
    paths = (
        f"/projects/tasks?project_id={child}",
        f"/projects/tasks/{task}",
        f"/projects/delta/tasks?project_id={child}",
        f"/projects/calendar?project_id={child}&{WINDOW}",
        "/projects/my/inbox",
        f"/projects/my/tasks/{task}",
        "/projects/my/calendar?start=2026-12-01T00:00:00Z&end=2026-12-31T00:00:00Z",
        "/projects/assigned-to-me",
    )
    out = {}
    for path in paths:
        out[path] = await _as(wld, who, "GET", path)
        assert out[path].status_code == 200, (path, out[path].text)
    return out


async def _plan(wld: Any, who: str, child: str) -> str:
    """A task of *who*, assigned and in the calendar of both apps."""
    tid = (await _make(wld, who, child, assignees=[who], due_at=DAY))["id"]
    r = await _as(wld, who, "PATCH", f"/projects/tasks/{tid}/personal",
                  {"scheduled_start": DAY, "scheduled_end": "2026-12-15T10:00:00+00:00"})
    assert r.status_code == 200, r.text
    # The delta feed holds a row back until it is settled (``delta.py``).
    with wld.admin.begin() as c:
        c.execute(text("UPDATE pm_tasks SET updated_at = now() - interval '1 hour'"
                       " WHERE id = CAST(:i AS uuid)"), {"i": tid})
    return tid


async def test_r8_no_read_of_a_task_names_the_hidden_root(live, members_flag) -> None:  # noqa: F811
    """B1, the reads."""
    space, child = _space(live)
    tid = await _plan(live, OUTSIDER, child)
    assert _root(live, tid) == space, "the world: the hidden space is the root"
    for path, r in (await _reads(live, OUTSIDER, child, tid)).items():
        rows = _rows(r.json(), tid)
        assert rows, f"{path} does not hold the task"
        for row in rows:
            assert (row["root_project_id"], row["root_hidden"]) == (None, True), path
        assert space not in r.text, f"{path} names the hidden space"
    # The feeds and the files carry no root at all.
    for path in ("/projects/my/today", "/projects/my/today?with_tasks=true",
                 "/projects/my/led", f"/projects/my/tasks/{tid}/lanes",
                 f"/projects/tasks/{tid}/subtree", f"/projects/tasks/{tid}/timeline",
                 f"/projects/export/tasks.csv?project_id={child}",
                 f"/projects/tasks/stats?project_id={child}"):
        r = await _as(live, OUTSIDER, "GET", path)
        assert r.status_code == 200, (path, r.text)
        assert space not in r.text, f"{path} names the hidden space"


async def test_r8_a_member_who_sees_the_root_keeps_the_id(live, members_flag) -> None:  # noqa: F811
    """B2. The control of each read above."""
    space, child = _space(live)
    tid = await _plan(live, LEAD, child)
    for path, r in (await _reads(live, LEAD, child, tid)).items():
        rows = _rows(r.json(), tid)
        assert rows, f"{path} does not hold the task"
        for row in rows:
            assert (row["root_project_id"], row["root_hidden"]) == (space, False), path


async def _writes(wld: Any, who: str, child: str, status: str) -> dict[str, tuple[Any, str]]:
    """Each write that answers with a task row: ``{what: (answer, task id)}``."""
    out: dict[str, tuple[Any, str]] = {}

    async def call(what: str, tid: str, method: str, path: str,
                   body: dict[str, Any] | None = None, *, code: int = 200) -> Any:
        r = await _as(wld, who, method, path, body)
        assert r.status_code == code, (what, r.text)
        out[what] = (r, tid)
        return r

    r = await _as(wld, who, "POST", "/projects/tasks",
                  {"title": _name(), "project_id": child, "assignees": [who]})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    out["create"] = (r, tid)
    one = f"/projects/tasks/{tid}"
    await call("patch", tid, "PATCH", one, {"title": _name()})
    await call("assignees", tid, "PUT", f"{one}/assignees", {"assignees": [who]})
    await call("claim", tid, "POST", f"{one}/claim", {})
    await call("batch", tid, "POST", "/projects/tasks/batch",
               {"items": [{"task_id": tid, "fields": {"title": _name()}}]})
    stale = await _with_if_match(wld, who, "PATCH", one, {"title": _name()}, OLD)
    assert stale.status_code == 412, stale.text
    out["412"] = (stale, tid)
    await call("subtask", "", "POST", f"/projects/my/tasks/{tid}/subtasks",
               {"titles": [_name()]}, code=201)
    await call("archive", tid, "POST", f"{one}/archive")
    await call("unarchive", tid, "POST", f"{one}/unarchive")
    await call("complete", tid, "POST", f"{one}/complete", {})
    other = (await _make(wld, who, child))["id"]
    await call("merge", tid, "POST", f"{one}/merge", {"sources": [other]})
    # The Triage door.
    r = await _as(wld, who, "POST", "/projects/intake", {"title": _name(), "project_id": child})
    assert r.status_code == 201, r.text
    asked = r.json()["task"]["id"]
    out["intake"] = (r, asked)
    await call("intake list", asked, "GET", f"/projects/intake?project_id={child}")
    await call("intake accept", asked, "POST", f"/projects/intake/{asked}/accept",
               {"status_id": status})
    late = (await call("snoozed intake", "", "POST", "/projects/intake",
                       {"title": _name(), "project_id": child}, code=201)).json()["task"]["id"]
    await call("intake snooze", late, "POST", f"/projects/intake/{late}/snooze",
               {"until": "2027-06-01T00:00:00+00:00"})
    await call("intake duplicate", late, "POST", f"/projects/intake/{late}/duplicate",
               {"duplicate_of_task_id": tid})
    mine = (await _make(wld, who, child, assignees=[who]))["id"]
    await call("organize", mine, "POST", f"/projects/my/tasks/{mine}/organize",
               {"kind": "someday"})
    return out


async def test_r8_no_write_of_a_task_names_the_hidden_root(live, members_flag) -> None:  # noqa: F811
    """B1, the write echoes and the 412 body."""
    space, child = _space(live)
    lane = (await _as(live, OUTSIDER, "GET", f"/projects/nodes/{child}/statuses")).json()
    for what, (r, tid) in (await _writes(live, OUTSIDER, child, lane["rows"][0]["id"])).items():
        assert space not in r.text, f"the {what} answer names the hidden space"
        rows = _rows(r.json(), tid)
        if what not in {"assignees", "subtask", "snoozed intake"}:
            assert rows, f"the {what} answer holds no task row: {r.text[:400]}"
        for row in rows:
            assert (row["root_project_id"], row["root_hidden"]) == (None, True), what


async def test_r8_a_hidden_space_above_a_visible_parent(live) -> None:  # noqa: F811
    """The parent is visible, and the space above it is not."""
    space, mid = _space(live)
    leaf = _inheriting(live, mid)
    made = await _make(live, OUTSIDER, leaf)
    node = (await _as(live, OUTSIDER, "GET", f"/projects/nodes/{leaf}")).json()
    assert (node["parent_project_id"], node["parent_hidden"]) == (mid, False)
    got = await _as(live, OUTSIDER, "GET", f"/projects/tasks/{made['id']}")
    assert (got.json()["root_project_id"], got.json()["root_hidden"]) == (None, True)
    assert space not in got.text


async def test_r8_the_owner_of_a_personal_root_keeps_the_id(live) -> None:  # noqa: F811
    """B2. The member's own task, and a team node under that personal root
    (migration 297), which the lead of the team node sees with no root."""
    mine = await _as(live, OUTSIDER, "POST", "/projects/my/project")
    assert mine.status_code == 201, mine.text
    root = mine.json()["id"]
    own = await _as(live, OUTSIDER, "POST", "/projects/my/tasks", {"title": _name()})
    assert own.status_code == 201, own.text
    assert (own.json()["root_project_id"], own.json()["root_hidden"]) == (root, False)
    team = _inheriting(live, root)
    d._grant(live.seeder, team, LEAD)
    tid = (await _make(live, OUTSIDER, team))["id"]
    owner = (await _as(live, OUTSIDER, "GET", f"/projects/tasks/{tid}")).json()
    assert (owner["root_project_id"], owner["root_hidden"]) == (root, False)
    lead = await _as(live, LEAD, "GET", f"/projects/tasks/{tid}")
    assert (lead.json()["root_project_id"], lead.json()["root_hidden"]) == (None, True)
    assert root not in lead.text


# --- B4 and B7: a move -----------------------------------------------------


async def _preview(wld: Any, who: str, task: str, to: str) -> Any:
    r = await _as(wld, who, "POST", "/projects/tasks/move/preview",
                  {"task_ids": [task], "destination_project_id": to})
    assert r.status_code == 200, r.text
    return r


async def test_r8_the_move_preview_masks_both_roots(live, members_flag) -> None:  # noqa: F811
    """B4. Hidden to hidden, then hidden to visible, so the two flags differ."""
    space, child = _space(live)
    far, there = _space(live)
    tid = (await _make(live, OUTSIDER, child))["id"]
    r = await _preview(live, OUTSIDER, tid, there)
    plan = r.json()
    assert (plan["source_root_id"], plan["source_root_hidden"]) == (None, True)
    assert (plan["destination_root_id"], plan["destination_root_hidden"]) == (None, True)
    assert plan["crosses_root"] is True
    assert space not in r.text and far not in r.text
    d._grant(live.seeder, far, OUTSIDER)
    plan = (await _preview(live, OUTSIDER, tid, there)).json()
    assert (plan["source_root_id"], plan["source_root_hidden"]) == (None, True)
    assert (plan["destination_root_id"], plan["destination_root_hidden"]) == (far, False)
    lead = (await _preview(live, LEAD, tid, there)).json()
    assert (lead["source_root_id"], lead["destination_root_id"]) == (space, far)
    assert not lead["source_root_hidden"] and not lead["destination_root_hidden"]


async def test_r8_the_move_answer_says_that_the_space_changed(live, members_flag) -> None:  # noqa: F811
    """B7. Both doors. The row holds a null root before and after, so only
    ``crosses_root`` can tell. The stored root is the real one."""
    space, child = _space(live)
    beside = _inheriting(live, space)
    far, there = _space(live)
    for door in ("one", "bulk"):
        tid = (await _make(live, OUTSIDER, child))["id"]
        for to, root, crosses in ((beside, space, False), (there, far, True)):
            r = await (
                _as(live, OUTSIDER, "POST", f"/projects/tasks/{tid}/move", {"project_id": to})
                if door == "one" else
                _as(live, OUTSIDER, "POST", "/projects/tasks/move",
                    {"task_ids": [tid], "destination_project_id": to, "accept_drops": True}))
            assert r.status_code == 200, r.text
            assert r.json()["crosses_root"] is crosses, (door, to)
            assert _root(live, tid) == root, "the apply uses the real root"
            assert space not in r.text and far not in r.text, door


def _under(wld: Any, parent: str, child: str) -> None:
    """Make *child* a subtask of *parent*, each in its own project."""
    with wld.admin.begin() as c:
        c.execute(text("UPDATE pm_tasks SET parent_task_id = CAST(:p AS uuid)"
                       " WHERE id = CAST(:c AS uuid)"), {"p": parent, "c": child})


async def test_r8_a_carried_subtask_can_change_the_space_alone(live) -> None:  # noqa: F811
    """B7. The selection stays in its space, and its subtask comes from another."""
    space, child = _space(live)
    beside = _inheriting(live, space)
    _far, there = _space(live)
    parent, sub = await _make(live, OUTSIDER, child), await _make(live, OUTSIDER, there)
    _under(live, parent["id"], sub["id"])
    r = await _as(live, OUTSIDER, "POST", "/projects/tasks/move", {
        "task_ids": [parent["id"]], "destination_project_id": beside,
        "accept_drops": True, "include_subtasks": True})
    assert r.status_code == 200, r.text
    assert r.json()["subtask_ids"] == [sub["id"]]
    assert r.json()["crosses_root"] is True


async def test_r8_the_timeline_names_no_hidden_source(live, members_flag) -> None:  # noqa: F811
    """Rule 4 on the move row of a timeline. OUTSIDER moves a task out of the
    personal root, and out of a project that LEAD cannot see, by each door that
    moves. LEAD reads the new project and not the old one."""
    r = await _as(live, OUTSIDER, "POST", "/projects/my/project")
    assert r.status_code == 201, r.text
    own = r.json()["id"]
    space, _child = _space(live)
    closed = _inheriting(live, space)  # with a grant for OUTSIDER
    with live.admin.begin() as c:
        for project in (space, closed):
            c.execute(text("DELETE FROM pm_project_grants WHERE subject = :s AND"
                           " project_id = CAST(:p AS uuid)"), {"s": LEAD, "p": project})
    _team_space, team = _space(live)

    async def one(tid: str, _sub: str) -> Any:
        return await _as(live, OUTSIDER, "POST", f"/projects/tasks/{tid}/move",
                         {"project_id": team})

    async def organize(tid: str, _sub: str) -> Any:
        return await _as(live, OUTSIDER, "POST", f"/projects/my/tasks/{tid}/organize",
                         {"kind": "next", "next_action": "Do it", "project_id": team})

    async def bulk(tid: str, _sub: str) -> Any:
        return await _as(live, OUTSIDER, "POST", "/projects/tasks/move", {
            "task_ids": [tid], "destination_project_id": team,
            "accept_drops": True, "include_subtasks": True})

    for source in (own, closed):
        assert (await _as(live, LEAD, "GET", f"/projects/nodes/{source}")).status_code == 404
        for door in (one, organize, bulk):
            tid, sub = [(await _make(live, OUTSIDER, source, assignees=[OUTSIDER]))["id"]
                        for _ in range(2)]
            _under(live, tid, sub)
            r = await door(tid, sub)
            assert r.status_code == 200, (door.__name__, r.text)
            # The bulk door writes the id on the row of a carried subtask only.
            read = sub if door is bulk else tid
            path = f"/projects/tasks/{read}/timeline"
            theirs, mine = await _as(live, LEAD, "GET", path), await _as(live, OUTSIDER, "GET", path)
            assert theirs.status_code == mine.status_code == 200, (door.__name__, theirs.text)
            moved = [a for a in theirs.json()["rows"] if a["body"] == "Task moved"]
            assert moved and moved[0]["meta"]["from_number"], "the rest of the row stays"
            assert source not in theirs.text, door.__name__
            assert source in [(a["meta"] or {}).get("from_project")
                              for a in mine.json()["rows"]], door.__name__


async def test_r8_the_led_tasks_pass_the_mask(live) -> None:  # noqa: F811
    """``/projects/my/led`` for a lead who sees the root, and for one who does not."""
    space, child = _space(live)
    for who, seen in ((OUTSIDER, (None, True)), (LEAD, (space, False))):
        with live.admin.begin() as c:
            c.execute(text("UPDATE pm_projects SET lead = :w WHERE id = CAST(:p AS uuid)"),
                      {"w": who, "p": child})
        tid = (await _make(live, who, child, assignees=[who]))["id"]
        r = await _as(live, who, "GET", "/projects/my/led")
        rows = _rows(r.json(), tid)
        assert rows, r.text
        assert [(t["root_project_id"], t["root_hidden"]) for t in rows] == [seen]


# --- B5: the references of a task ------------------------------------------


async def test_r8_the_refs_of_a_task_read_its_hidden_root(live) -> None:  # noqa: F811
    space, child = _space(live)
    far, there = _space(live)
    near, other = await _make(live, OUTSIDER, child), await _make(live, OUTSIDER, child)
    # The same number in another space, which the org-wide read would add.
    away = await _make(live, OUTSIDER, there)
    n = other["task_number"]
    with live.admin.begin() as c:
        c.execute(text("UPDATE pm_tasks SET task_number = :n WHERE id = CAST(:i AS uuid)"),
                  {"n": n, "i": away["id"]})

    async def refs(who: str, query: str) -> Any:
        r = await _as(live, who, "GET", f"/projects/search/refs?numbers={n}{query}")
        assert r.status_code == 200, r.text
        assert space not in r.text
        return sorted(row["id"] for row in r.json()["rows"])

    assert {other["id"], away["id"]} <= set(await refs(OUTSIDER, "")), "the world"
    assert await refs(OUTSIDER, f"&task={near['id']}") == [other["id"]]
    # With both, both must hold. A root that disagrees gives no row.
    assert await refs(OUTSIDER, f"&task={near['id']}&root={far}") == []
    assert await refs(OUTSIDER, f"&task={away['id']}&root={far}") == [away["id"]]
    # No answer for a task that the member cannot see, or for no id at all.
    closed = _inheriting(live, space)
    d._grant(live.seeder, closed, LEAD)
    with live.admin.begin() as c:
        c.execute(text("DELETE FROM pm_project_grants WHERE subject = :s AND"
                       " project_id = CAST(:p AS uuid)"), {"s": OUTSIDER, "p": closed})
    secret = (await _make(live, LEAD, closed))["id"]
    for task in (secret, str(uuid.uuid4()), "null"):
        assert await refs(OUTSIDER, f"&task={task}") == [], task


# --- Items 1, 2 and 4 of the review of HP-3a -------------------------------


async def test_r8_the_required_field_of_a_hidden_root_gives_no_id(live) -> None:  # noqa: F811
    """Item 1. The 422 of a move lists the empty required fields."""
    space, child = _space(live)
    _src_space, start = _space(live)
    fid = _vocab_row(live, "fields", _name(), space)
    with live.admin.begin() as c:
        c.execute(text("UPDATE pm_custom_fields SET required = true"
                       " WHERE id = CAST(:i AS uuid)"), {"i": fid})
    tid = (await _make(live, OUTSIDER, start))["id"]
    for who, project, hidden in ((OUTSIDER, None, True), (LEAD, space, False)):
        r = await _as(live, who, "POST", f"/projects/tasks/{tid}/move", {"project_id": child})
        assert r.status_code == 422, r.text
        field = next(f for f in r.json()["detail"]["fields"] if f["id"] == fid)
        assert (field["project_id"], field["owner_hidden"]) == (project, hidden)
        assert (space in r.text) is not hidden


async def test_r8_the_rename_of_an_org_tag_names_no_hidden_space(live) -> None:  # noqa: F811
    """Item 2. EDITOR holds a custom role that may edit the tags of the
    organization, and no ``data:org:read``. The other tag of that name is in a
    space with no grant for that member."""
    from gateway.routes.projects.core import ORG_VOCABULARY_WRITE

    editor = f"h6656-{uuid.uuid4().hex[:6]}@fracktal.in"
    live.seeder.member(editor, ["feature:projects", ORG_VOCABULARY_WRITE])
    taken, name = _name(), _name()
    hidden = str(live.seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses) VALUES (:n, 'active', 'manual', :c, CAST(:o AS uuid),"
        " 'Asia/Kolkata', true) RETURNING id", n=name, c=OUTSIDER, o=live.org))
    _vocab_row(live, "tags", taken, hidden)
    shared = _vocab_row(live, "tags", _name(), None)
    r = await _as(live, editor, "PATCH", f"/projects/tags/{shared}", {"name": taken})
    assert r.status_code == 409, r.text
    assert f"'{taken}' already exists in a space that is not visible to you." in r.json()["detail"]
    assert name not in r.text and hidden not in r.text
    # The control: with a grant, the name shows.
    d._grant(live.seeder, hidden, editor)
    r = await _as(live, editor, "PATCH", f"/projects/tags/{shared}", {"name": taken})
    assert r.status_code == 409 and f"already exists in '{name}'" in r.json()["detail"], r.text


async def test_r8_a_project_patch_with_no_values_names_no_hidden_parent(live) -> None:  # noqa: F811
    """Item 4. That answer is a branch of its own in the route."""
    space, child = _space(live)
    r = await _as(live, OUTSIDER, "PATCH", f"/projects/nodes/{child}", {})
    assert r.status_code == 200, r.text
    assert (r.json()["parent_project_id"], r.json()["parent_hidden"]) == (None, True)
    assert space not in r.text


# --- B8 and item 5: the chat, the edge and a pinned agent ------------------


async def test_r8_the_chat_shows_the_status_names(live, monkeypatch) -> None:  # noqa: F811
    from skill_projects import reads as R
    from skill_projects import views as V

    space, child = _space(live)
    lane = f"Lane {uuid.uuid4().hex[:6]}"
    with live.admin.begin() as c:
        c.execute(text("UPDATE pm_task_statuses SET name = :n WHERE project_id ="
                       " CAST(:p AS uuid) AND category = 'todo'"), {"n": lane, "p": space})
    tid = (await _make(live, OUTSIDER, child, assignees=[OUTSIDER]))["id"]
    for what, act in {
        "list_tasks": lambda: R.list_tasks(project_id=child),
        "task_detail": lambda: R.task_detail(tid),
        "my_work": lambda: R.my_work(),
        "render_tasks": lambda: V.render_tasks(project_id=child),
    }.items():
        out = await _chat(live, monkeypatch, OUTSIDER, act)
        said = out if isinstance(out, str) else json.dumps(out, default=str)
        assert lane in said, f"{what} shows no status name: {said[:600]}"
        assert space not in said, f"{what} names the hidden space"


async def test_r8_the_chat_refuses_a_required_field_before_its_card(live, monkeypatch) -> None:  # noqa: F811
    """Item 5. Before, the card made the field, and its second call was 404."""
    from skill_projects import writes as W

    space, child = _space(live)
    asked = approve(monkeypatch)
    name = _name()
    out = await _chat(live, monkeypatch, OUTSIDER,
                      lambda: W.create_field(child, name, required=True))
    assert "not visible to you" in out and "Nothing was done" in out, out
    assert "you cannot" not in out.lower() and space not in out
    assert asked == []

    def stored() -> Any:
        with live.admin.begin() as c:
            return c.execute(text("SELECT project_id, required FROM pm_custom_fields"
                                  " WHERE name = :n"), {"n": name}).fetchall()
    assert stored() == []
    # The controls: with no `required`, and for a member who sees the space.
    await _chat(live, monkeypatch, OUTSIDER, lambda: W.create_field(child, name))
    assert [(str(r.project_id), r.required) for r in stored()] == [(space, False)]
    name = _name()
    await _chat(live, monkeypatch, LEAD, lambda: W.create_field(child, name, required=True))
    assert [(str(r.project_id), r.required) for r in stored()] == [(space, True)]


async def _pinned_client(wld: Any, pinned: tuple[str, ...]) -> Any:
    """Calls as an outside agent of LEAD, with the pins of its connection."""
    import httpx
    from acb_auth import AgentScope, UserContext, UserRole, build_access, get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from gateway.routes.projects import router as projects_router

    scope = ({"agent": AgentScope(connection_id=str(uuid.uuid4()), pinned_projects=pinned)}
             if pinned else {})

    async def _caller() -> Any:
        bind_tenant(wld.org)
        return UserContext(
            email=LEAD, role=UserRole.EMPLOYEE, access=build_access(["feature:projects"]),
            organization_id=wld.org, **scope)

    app = FastAPI()
    app.include_router(projects_router)
    app.dependency_overrides[get_current_user] = _caller

    async def read(path: str) -> Any:
        async def go() -> Any:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://pinned.test") as client:
                return await client.get(path)
        r = await d.tw._in_scope(wld, go)
        assert r.status_code == 200, (path, r.text)
        return r
    return read


async def test_r8_a_pin_that_leaves_out_the_root_masks_it(live) -> None:  # noqa: F811
    """An outside agent of LEAD, pinned to the child. LEAD sees the space."""
    space, child = _space(live)
    tid = await _plan(live, LEAD, child)
    for pins, root, hidden in (((), space, False), ((child,), None, True)):
        read = await _pinned_client(live, pins)
        for path in (f"/projects/tasks/{tid}", f"/projects/tasks?project_id={child}",
                     "/projects/assigned-to-me", "/projects/my/inbox",
                     f"/projects/my/tasks/{tid}"):
            r = await read(path)
            rows = _rows(r.json(), tid)
            assert rows, path
            assert {(row["root_project_id"], row["root_hidden"]) for row in rows} == {
                (root, hidden)}, path
            assert (space in r.text) is not hidden, path


async def test_r8_the_edge_gives_a_null_root(live) -> None:  # noqa: F811
    """B8. The MCP ``get_task`` keeps its schema: the root is null."""
    space, child = _space(live)
    tid = (await _make(live, OUTSIDER, child))["id"]
    live.c.setdefault(OUTSIDER, None)
    if live.c[OUTSIDER] is None:
        live.c[OUTSIDER], live.tok[OUTSIDER] = d._connection_of(live.seeder, OUTSIDER)
    for who, root in ((OUTSIDER, None), (LEAD, space)):
        result = await w._result(live, who, "get_task", task_id=tid)
        assert not result.get("isError"), result
        said = json.dumps(result)
        assert result["structuredContent"]["task"]["root_project_id"] == root, said[:600]
        assert (space in said) is (root is not None)
