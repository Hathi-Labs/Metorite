"""R8 — release the runs of an ended session in one act (SW-62 item 4, task 4137).

``agent_coordination.md`` §3.12.10, cause 4: open runs from sessions that ended
days ago fill the "No orchestrator" group of the Agents map. On a session node
of the map, the run's member or an admin releases every open run of that
session: ``POST /projects/agents/sessions/{node_id}/release``.

The rules that this file holds:

* Each run is released by ``agent_runs._release_locked``, the one release
  write of ``POST /projects/agent-runs/{id}/release``. Each run gets the fixed
  handoff note, and its task goes to the right lane (To Do when work started,
  else the lane that the claim left).
* The node resolves through the ONE ``seen`` text of the map (D12). Each run
  takes the end rule (SW-62 item 6). A run that the caller may not end is
  skipped.
* A run that waits on a person, or has a pending wait, needs ``confirm``.
  Without it the route answers 409 with the count, and releases nothing.
* A working run is never released. (The named mutation of SW-62: a release of
  a working run turns ``test_a_working_run_is_never_released`` red.)
* A second call releases nothing. Another org's node, a bad id, a flag off:
  404.

Against a REAL Postgres, through the real router, as the non-privileged role.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_agent_release_lane_r8 import STANDARD, _board, _lane_of, _ref, _task
from tests.unit.test_agent_runs_r8 import (  # noqa: F401
    _DB_GATE,
    _act,
    _count,
    _principal,
    _rows,
    _seed_connection,
    _select,
    _session,
    app_engine,
    promoted,
)

MAP = "/projects/agents/overview?shape=map&show_quiet=true"


def _path(node: str) -> str:
    return f"/projects/agents/sessions/{node}/release"


def _settings() -> Any:
    from acb_common import get_settings

    return get_settings()


# ── Hermetic: the route, the flag and the order of the checks ───────────────


def test_the_route_is_mounted() -> None:
    from gateway.routes.projects import router

    mounted = {(m, r.path) for r in router.routes for m in getattr(r, "methods", set())}
    assert ("POST", "/projects/agents/sessions/{node_id}/release") in mounted


@pytest.mark.parametrize(
    ("raw", "org", "want"),
    [("", "org-1", False), ("org-1", "org-1", True), ("ORG-2, org-1", "org-1", True),
     ("org-2", "org-1", False), ("*", "org-1", True), ("*", "", False)],
)
def test_the_flag_reader(monkeypatch, raw, org, want) -> None:
    from gateway.routes.projects.agent_summary import agent_bulk_release_allowed

    monkeypatch.setattr(_settings(), "agent_bulk_release_orgs", raw)
    assert agent_bulk_release_allowed(org) is want


def test_the_flag_is_empty_by_default() -> None:
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["agent_bulk_release_orgs"].default == ""


@pytest.mark.parametrize(
    ("status", "may_end", "waits", "live", "admin", "want"),
    [
        ("released", True, False, False, False, "closed"),
        ("in_progress", False, False, False, False, "refused"),
        ("in_progress", False, False, False, True, "free"),
        # A question comes before the lease: it keeps three leases.
        ("awaiting", True, True, True, False, "waits"),
        ("awaiting", True, True, False, False, "waits"),
        # A run parked on a pending wait is `in_progress`, so `waits` is
        # false and its live lease makes it working (review P2).
        ("in_progress", True, False, True, False, "working"),
        ("in_progress", True, False, False, False, "free"),
    ],
)
def test_the_class_of_a_run(status, may_end, waits, live, admin, want) -> None:
    from gateway.routes.projects.agent_runs import _session_kind

    row = SimpleNamespace(status=status, may_end=may_end, waits=waits, live=live)
    assert _session_kind(row, admin=admin) == want


def test_the_note_is_the_standard_handoff() -> None:
    from gateway.routes.projects import agent_runs as ar

    assert ar.SESSION_RELEASE_DONE.format(who="Ana", date="2026-11-28") == (
        "Released in bulk by Ana on 2026-11-28: the session ended.")
    assert ar.SESSION_RELEASE_LEFT and ar.SESSION_RELEASE_NEXT
    assert ar.session_release_waiting(2) == (
        "2 of these runs wait on a person. Confirm to release them too.")
    assert ar.session_release_waiting(1) == (
        "1 of these runs waits on a person. Confirm to release it too.")


# ── R8: the world ───────────────────────────────────────────────────────────


OWNER = "owner@bulk-release-r8.test"
VIEWER = "viewer@bulk-release-r8.test"
ADMIN = "admin@bulk-release-r8.test"


def _admin(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(["feature:projects", "data:org:read", "admin:members:manage"]),
        organization_id=org,
    )


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    p = promoted
    conn = _seed_connection(p, p.org_a, OWNER)
    with p.admin_engine.begin() as c:
        for email, org in ((OWNER, p.org_a), (VIEWER, p.org_a), (ADMIN, p.org_a),
                           (VIEWER, p.org_b)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) "
                "ON CONFLICT DO NOTHING"), {"e": email, "o": org})
    return SimpleNamespace(
        p=p, org=p.org_a, email=OWNER, conn=conn,
        agent=_principal(OWNER, p.org_a, agent_connection=conn),
        owner=_principal(OWNER, p.org_a),
        # Sees each run of the org (data:org:read), and may end none of them.
        viewer=_principal(VIEWER, p.org_a),
        admin=_admin(ADMIN, p.org_a),
        outsider=_admin(VIEWER, p.org_b),
    )


@pytest.fixture
def w(world, monkeypatch):
    s = _settings()
    monkeypatch.setattr(s, "agent_runs_enabled", True)
    monkeypatch.setattr(s, "agents_view_orgs", "*")
    monkeypatch.setattr(s, "agent_map_orgs", "*")
    monkeypatch.setattr(s, "agent_lenses_orgs", "*")
    monkeypatch.setattr(s, "agent_bulk_release_orgs", "*")
    monkeypatch.setattr(s, "app_lead_runs_orgs", "")
    return world


def _quiet(w: Any, runs: list[str]) -> None:
    """The session ended three hours ago: past the lease of two hours."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET last_activity_at = now() - interval '3 hours',"
            " last_agent_activity_at = now() - interval '3 hours', last_signal_at = NULL"
            " WHERE id = ANY(CAST(:r AS uuid[]))"), {"r": runs})


async def _stopped_session(
    w: Any, lanes: list[str], *, before: Any = None,
) -> SimpleNamespace:
    """The agent claims one task for each lane of *lanes*, in ONE session (one
    label on one connection), and the session goes quiet. *before* may change
    a task after the claims. Returns the board, the tasks, the runs and the
    node id that the map gives the owner."""
    board = _board(w.p, w.org, w.email, STANDARD)
    tasks = [_task(w.p, board, lane) for lane in lanes]
    label = f"lane-{uuid.uuid4().hex[:8]}"
    key = uuid.uuid4().hex[:22]
    runs: list[str] = []
    async with _session(w.p) as call:
        for task in tasks:
            claimed = await call(w.agent, "POST", f"/projects/tasks/{task}/claim", {})
            assert claimed.status_code == 200, claimed.text
            runs.append(claimed.json()["agent_run_id"])
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET agent_label = :l, session_key = :k,"
            " connection_id = CAST(:c AS uuid) WHERE id = ANY(CAST(:r AS uuid[]))"),
            {"l": label, "k": key, "c": w.conn, "r": runs})
    if before is not None:
        before(board, tasks, runs)
    _quiet(w, runs)
    async with _session(w.p) as call:
        got = await call(w.owner, "GET", MAP)
    assert got.status_code == 200, got.text
    nodes = [s["id"] for s in got.json()["sessions"] if s["name"] == label]
    assert len(nodes) == 1, got.json()["sessions"]
    return SimpleNamespace(board=board, tasks=tasks, runs=runs, node=nodes[0], label=label)


def _open_runs(w: Any, runs: list[str]) -> int:
    return _count(w.p, "SELECT count(*) FROM pm_agent_runs WHERE id = ANY(CAST(:r AS uuid[]))"
                       " AND status IN ('created', 'in_progress', 'awaiting', 'stopping')",
                  r=runs)


def _handoffs(w: Any, runs: list[str]) -> list[Any]:
    return _rows(w.p, "SELECT run_id, content->'handoff' AS handoff"
                      " FROM pm_agent_run_activities WHERE run_id = ANY(CAST(:r AS uuid[]))"
                      " AND content ? 'handoff' ORDER BY run_id", r=runs)


async def _can_release(w: Any, user: Any, node: str) -> Any:
    async with _session(w.p) as call:
        read = await call(user, "GET", f"/projects/agents/overview?shape=map&session={node}")
    assert read.status_code == 200, read.text
    return read.json().get("can_release")


async def _release(w: Any, user: Any, node: str, body: dict | None = None) -> Any:
    async with _session(w.p) as call:
        return await call(user, "POST", _path(node), body or {})


# ── 1. Five runs: no open run, five handoffs, each task in its lane ─────────


@_DB_GATE
async def test_a_stopped_session_with_five_runs_leaves_no_open_run_and_five_handoffs(w) -> None:
    def branch(board: Any, tasks: list[str], runs: list[str]) -> None:
        # Work started on the fourth task: a branch.
        _ref(w.p, board, tasks[3], "branch")

    s = await _stopped_session(w, ["Backlog", "Backlog", "To do", "Backlog", "To do"],
                               before=branch)
    assert _open_runs(w, s.runs) == 5
    got = await _release(w, w.owner, s.node)
    assert got.status_code == 200, got.text
    assert got.json() == {"released": 5, "skipped": 0, "waiting": 0}
    assert _open_runs(w, s.runs) == 0
    statuses = _rows(w.p, "SELECT DISTINCT status FROM pm_agent_runs"
                          " WHERE id = ANY(CAST(:r AS uuid[]))", r=s.runs)
    assert [r[0] for r in statuses] == ["released"]
    notes = _handoffs(w, s.runs)
    assert len(notes) == 5
    for row in notes:
        assert row.handoff["done"].startswith(f"Released in bulk by {OWNER} on ")
        assert row.handoff["done"].endswith(": the session ended.")
        assert row.handoff["left"] == "Whatever the run did not finish."
        assert row.handoff["next"] == "Claim the task again with my_work."
    # The lane rule of task 3648: nothing started goes back to the lane that the
    # claim left. Started work goes to To Do, never to Backlog.
    assert [_lane_of(w.p, t)[0] for t in s.tasks] == [
        "Backlog", "Backlog", "To do", "To do", "To do"]
    # One system line for each run, as the release of one run writes.
    lines = _count(w.p, "SELECT count(*) FROM pm_agent_run_activities"
                        " WHERE run_id = ANY(CAST(:r AS uuid[]))"
                        " AND content->>'body' LIKE 'Released by %'", r=s.runs)
    assert lines == 5


@_DB_GATE
async def test_a_second_call_releases_nothing(w) -> None:
    s = await _stopped_session(w, ["Backlog", "To do"])
    first = await _release(w, w.owner, s.node)
    assert first.json()["released"] == 2
    again = await _release(w, w.owner, s.node)
    assert again.status_code == 200, again.text
    assert again.json() == {"released": 0, "skipped": 0, "waiting": 0}
    assert len(_handoffs(w, s.runs)) == 2


# ── 2. The end rule decides each run (SW-62 item 6) ─────────────────────────


@_DB_GATE
async def test_a_run_that_the_caller_may_not_end_is_skipped(w) -> None:
    s = await _stopped_session(w, ["Backlog", "Backlog", "To do"])
    # The view offers no release to a caller who may end none of the runs.
    assert await _can_release(w, w.viewer, s.node) is False
    assert await _can_release(w, w.owner, s.node) is True
    assert await _can_release(w, w.admin, s.node) is True
    got = await _release(w, w.viewer, s.node)
    assert got.status_code == 200, got.text
    assert got.json() == {"released": 0, "skipped": 3, "waiting": 0}
    assert _open_runs(w, s.runs) == 3
    # An assignee of one task may end that run only.
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by)"
            " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :a, :e)"),
            {"o": w.org, "t": s.tasks[1], "a": VIEWER, "e": OWNER})
    assert await _can_release(w, w.viewer, s.node) is True
    got = await _release(w, w.viewer, s.node)
    assert got.json() == {"released": 1, "skipped": 2, "waiting": 0}
    assert _open_runs(w, s.runs) == 2
    assert _open_runs(w, [s.runs[1]]) == 0


@_DB_GATE
async def test_an_admin_may_release_another_members_session(w) -> None:
    s = await _stopped_session(w, ["Backlog", "To do", "To do"])
    got = await _release(w, w.admin, s.node)
    assert got.status_code == 200, got.text
    assert got.json() == {"released": 3, "skipped": 0, "waiting": 0}
    assert _open_runs(w, s.runs) == 0
    notes = _handoffs(w, s.runs)
    assert all(r.handoff["done"].startswith(f"Released in bulk by {ADMIN} on ") for r in notes)


# ── 3. A run that waits asks first, and a working run stays ─────────────────


@_DB_GATE
async def test_a_run_that_waits_on_a_person_needs_confirm(w) -> None:
    s = await _stopped_session(w, ["Backlog", "Backlog", "To do"])
    # The first run asks its member a question, so it waits on a person.
    async with _session(w.p) as call:
        asked = await _act(call, w.agent, s.runs[0], **_select())
        assert asked.status_code == 201, asked.text
    _quiet(w, s.runs)
    got = await _release(w, w.owner, s.node)
    assert got.status_code == 409, got.text
    assert got.json()["detail"]["waiting"] == 1
    assert got.json()["detail"]["message"] == (
        "1 of these runs waits on a person. Confirm to release it too.")
    assert _open_runs(w, s.runs) == 3, "a 409 releases nothing"
    assert _handoffs(w, s.runs) == []
    got = await _release(w, w.owner, s.node, {"confirm": True})
    assert got.status_code == 200, got.text
    assert got.json() == {"released": 3, "skipped": 0, "waiting": 1}
    assert _open_runs(w, s.runs) == 0


@_DB_GATE
async def test_a_live_run_parked_on_a_wait_is_never_released(w) -> None:
    """Review P2: a live agent parked on CI (task 1045a) is working. It asks
    nothing, and ``confirm`` does not release it."""
    s = await _stopped_session(w, ["Backlog", "Backlog", "To do"])
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET waiting_until = now() + interval '30 minutes',"
            " waiting_on = 'ci', last_activity_at = now() - interval '10 minutes',"
            " last_agent_activity_at = now() - interval '10 minutes'"
            " WHERE id = CAST(:r AS uuid)"), {"r": s.runs[1]})
    got = await _release(w, w.owner, s.node, {"confirm": True})
    assert got.status_code == 200, got.text
    assert got.json() == {"released": 2, "skipped": 1, "waiting": 0}
    assert _open_runs(w, [s.runs[1]]) == 1
    # Without confirm it asks nothing either: the park is no person's wait.
    again = await _release(w, w.owner, s.node)
    assert again.json() == {"released": 0, "skipped": 1, "waiting": 0}


@_DB_GATE
async def test_a_working_run_is_never_released(w) -> None:
    s = await _stopped_session(w, ["Backlog", "Backlog", "To do"])
    # The third run sent a line a minute ago: it is working.
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET last_activity_at = now() - interval '1 minute',"
            " last_agent_activity_at = now() - interval '1 minute'"
            " WHERE id = CAST(:r AS uuid)"), {"r": s.runs[2]})
    got = await _release(w, w.owner, s.node, {"confirm": True})
    assert got.status_code == 200, got.text
    assert got.json() == {"released": 2, "skipped": 1, "waiting": 0}
    assert _open_runs(w, [s.runs[2]]) == 1
    assert _lane_of(w.p, s.tasks[2])[1] == "in_progress"


# ── 4. The doors: another org, a bad id, an agent, the flags ────────────────


@_DB_GATE
async def test_another_orgs_node_and_an_unknown_node_are_404(w) -> None:
    s = await _stopped_session(w, ["Backlog"])
    got = await _release(w, w.outsider, s.node)
    assert got.status_code == 404, got.text
    unknown = await _release(w, w.owner, "0" * 24)
    assert unknown.status_code == 404
    bad = await _release(w, w.owner, "not-a-node")
    assert bad.status_code == 404
    long_project = await _release(w, w.owner, s.node, {"project_id": "x" * 100})
    assert long_project.status_code == 404
    # Another project scope holds no run of this node.
    other = _board(w.p, w.org, w.email, STANDARD)
    scoped = await _release(w, w.owner, s.node, {"project_id": other.project})
    assert scoped.status_code == 404
    assert _open_runs(w, s.runs) == 1
    # The project of the runs keeps them in scope.
    inside = await _release(w, w.owner, s.node, {"project_id": s.board.project})
    assert inside.json() == {"released": 1, "skipped": 0, "waiting": 0}


@_DB_GATE
async def test_a_signed_agent_gets_403(w) -> None:
    s = await _stopped_session(w, ["Backlog"])
    got = await _release(w, w.agent, s.node)
    assert got.status_code == 403, got.text
    assert _open_runs(w, s.runs) == 1


@_DB_GATE
async def test_the_flag_off_is_404_and_the_session_read_says_so(w, monkeypatch) -> None:
    s = await _stopped_session(w, ["Backlog"])
    async with _session(w.p) as call:
        read = await call(w.owner, "GET", f"/projects/agents/overview?shape=map&session={s.node}")
    assert read.status_code == 200, read.text
    assert read.json()["can_release"] is True
    monkeypatch.setattr(_settings(), "agent_bulk_release_orgs", "")
    got = await _release(w, w.owner, s.node)
    assert got.status_code == 404, got.text
    async with _session(w.p) as call:
        read = await call(w.owner, "GET", f"/projects/agents/overview?shape=map&session={s.node}")
    assert read.json()["can_release"] is False
    monkeypatch.setattr(_settings(), "agent_bulk_release_orgs", "*")
    monkeypatch.setattr(_settings(), "agent_map_orgs", "")
    got = await _release(w, w.owner, s.node)
    assert got.status_code == 404, got.text
    assert _open_runs(w, s.runs) == 1
