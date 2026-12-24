"""WS-MCP AMR-18 — one suggestion of the capacity advisor on the map read (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §5.12, the row AMR-18, and
``software_factory.md`` §6.2 (SF-12).

The summary read and the tree read of a project get ``advice``: the first rule
of ``acb_common.capacity_advice`` that fires, or null. The source is the
listed runs of the answer only: a run whose ``waiting_ref`` is a member with a
target counts as one open wait on that member. Only an admin gets the person
waits (D12), so every other viewer gets ``advice: null``. The plain map and a
read with no ``project_id`` have no ``advice`` key.

This file runs on a REAL Postgres, through the real ``/projects`` router,
under the non-privileged role of the phase-4 rehearsal (R8). It seeds as
``test_agent_run_wait_ref_r8.py`` does.

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_capacity_advice_map_r8.py -v -rs

Mutations (R7). ``M`` is ``gateway/routes/projects/capacity_advice_map.py``.

* A1. ``M`` ``attach_capacity_advice``: drop the admin check.
  ``test_a_member_or_lead_viewer_gets_no_advice``.
* A2. ``M`` ``advice_tone``: give ``warn`` for every kind.
  ``test_the_tone_is_warn_only_for_quota_blocked`` and
  ``test_five_waits_on_one_member_give_one_advice``.
* A3. ``agent_summary._map_shape``: call the attach on the plain map too.
  ``test_the_plain_map_keys_do_not_change``.
"""

from __future__ import annotations

import ast
import dataclasses
import secrets
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from acb_common.capacity_advice import AdviceKind, CapacityAdvice
from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _session
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ALICE = "amr18-alice@advice.test"     # the waiting agent's member, org A
APPROVER = "amr18-approver@advice.test"  # the member that the waits name
ADMIN = "amr18-admin@advice.test"     # a person who reads the whole org
VIEWER = "amr18-viewer@advice.test"   # a member who sees the project by its org grant
LEAD = "amr18-lead@advice.test"       # the lead of the project
OTHER = "amr18-other@advice.test"     # an admin of org B

MAP = "/projects/agents/overview?shape=map"

_MODULE = (Path(__file__).resolve().parents[2] / "apps" / "services" / "gateway" / "gateway"
           / "routes" / "projects" / "capacity_advice_map.py")


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org, org_b = promoted.org_a, promoted.org_b
    ns = SimpleNamespace(p=promoted, org=org, org_b=org_b)
    with promoted.admin_engine.begin() as c:
        for email, name in ((ALICE, "Alice Advice"), (APPROVER, "Ann Approver"),
                            (ADMIN, "Ada Admin"), (VIEWER, "Vic Viewer"), (LEAD, "Lee Lead")):
            _member_row(c, org, email, name)
        _member_row(c, org_b, OTHER, "Other Admin")
    ns.alice = _agent(ALICE, org, _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code"),
                      R8_VIA)
    ns.admin = _person(ADMIN, org)
    ns.viewer = _person(VIEWER, org, sees_all=False)
    ns.lead = _person(LEAD, org, sees_all=False)
    ns.approver = _person(APPROVER, org, sees_all=False)
    ns.other = _person(OTHER, org_b)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The summary and the tree read need ``AGENT_LENSES_ORGS``, after
    ``AGENT_MAP_ORGS`` and ``AGENTS_VIEW_ORGS``."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    monkeypatch.setattr(settings, "agents_view_orgs", "*")
    monkeypatch.setattr(settings, "agent_map_orgs", "*")
    monkeypatch.setattr(settings, "agent_lenses_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(250_000, 270_000))


def _project(w: Any, n_tasks: int, *, lead: str | None = None,
             assignee: str | None = None) -> tuple[str, list[str]]:
    """One project with an org grant and *n_tasks* tasks, each given to
    *assignee* when one is named. Its id and the task ids."""
    first = _seed_task(w.p, w.org, ALICE, n=next(_numbers), grant="org")
    with w.p.admin_engine.begin() as c:
        row = c.execute(text("SELECT project_id, status_id FROM pm_tasks"
                             " WHERE id = CAST(:t AS uuid)"), {"t": first}).one()
        project, status = str(row.project_id), str(row.status_id)
        c.execute(text("UPDATE pm_projects SET name = 'Advice app', lead = :l"
                       " WHERE id = CAST(:p AS uuid)"), {"p": project, "l": lead})
        tasks = [first]
        for _ in range(n_tasks - 1):
            task = str(uuid.uuid4())
            c.execute(text(
                "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
                "task_number, status_id, title, created_by) VALUES (:id, :o, :p, :p, :n, :s, "
                "'Fix the extruder', :e)"),
                {"id": task, "o": w.org, "p": project, "n": next(_numbers), "s": status,
                 "e": ALICE})
            tasks.append(task)
        for task in tasks if assignee else ():
            c.execute(text(
                "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by)"
                " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :a, :e)"),
                {"o": w.org, "t": task, "a": assignee, "e": ALICE})
    return project, tasks


async def _wait_on(call: Any, w: Any, task: str, member: str = APPROVER) -> str:
    """A run of a new session on *task* that waits on *member*. Its id."""
    agent = _in_session(w.alice, secrets.token_urlsafe(16))
    claim = await call(agent, "POST", f"/projects/tasks/{task}/claim", None)
    assert claim.status_code == 200, claim.text
    run = str(claim.json()["agent_run_id"])
    posted = await call(agent, "POST", f"/projects/agent-runs/{run}/activities", {
        "type": "thought", "idempotency_key": uuid.uuid4().hex, "body": "Waiting.",
        "waiting": {"on": "member", "until_minutes": 30, "ref": {"member": member}},
    })
    assert posted.status_code == 201, posted.text
    return run


async def _read(call: Any, user: Any, query: str) -> dict[str, Any]:
    answer = await call(user, "GET", MAP + query)
    assert answer.status_code == 200, answer.text
    return answer.json()


# ── Hermetic ────────────────────────────────────────────────────────────────


def test_the_attach_never_names_the_machine_table() -> None:
    """SW-77: one channel reads the machine record. This module is not it."""
    source = _MODULE.read_text(encoding="utf-8")
    assert "agent_box_health" not in source


def test_the_tone_is_warn_only_for_quota_blocked() -> None:
    from gateway.routes.projects import capacity_advice_map as m

    kinds = AdviceKind.__args__  # type: ignore[attr-defined]
    assert {k: m.advice_tone(k) for k in kinds} == {
        k: ("warn" if k == "quota_blocked" else "neutral") for k in kinds}
    assert frozenset({"quota_blocked"}) == m.ADVICE_WARN_KINDS


def test_the_advice_keys_are_one_list() -> None:
    """``MAP_ADVICE_KEYS`` is the fields of ``CapacityAdvice`` less ``rule``,
    plus ``tone``, and ``advice_out`` gives them in that order. The plain map
    keys do not hold ``advice``."""
    from gateway.routes.projects import agent_summary
    from gateway.routes.projects import capacity_advice_map as m

    fields = [f.name for f in dataclasses.fields(CapacityAdvice) if f.name != "rule"]
    assert (*fields, "tone") == m.MAP_ADVICE_KEYS
    out = m.advice_out(CapacityAdvice(
        rule=3, kind="route_approvals", subject_kind="person", subject="a@b.test",
        subject_label="a@b.test", reason="R.", action="A.", numbers={"held": 5}))
    assert out is not None and tuple(out) == m.MAP_ADVICE_KEYS
    assert m.advice_out(None) is None
    assert "advice" not in agent_summary.MAP_KEYS
    # The attach reads the answer and the viewer only. It imports no SQL text.
    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    calls = {n.func.attr for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "execute" not in calls


# ── R8 ──────────────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheAdviceOnTheMap:

    async def test_five_waits_on_one_member_give_one_advice(self, w):
        project, tasks = _project(w, 5)
        async with _session(w.p) as call:
            for task in tasks:
                await _wait_on(call, w, task)
            body = await _read(call, w.admin, f"&detail=summary&project_id={project}")
        assert body["viewer"] == "admin"
        advice = body["advice"]
        assert advice == {
            "kind": "route_approvals",
            "subject_kind": "person",
            "subject": APPROVER,
            "subject_label": APPROVER,
            "reason": "One person holds 5 of the 5 open approvals of this project.",
            "action": "Route the approvals for this project to a second person.",
            "numbers": {"held": 5, "total": 5, "share": 1.0},
            "tone": "neutral",
        }

    async def test_the_tree_read_gives_the_same_advice(self, w):
        project, tasks = _project(w, 5)
        async with _session(w.p) as call:
            for task in tasks:
                await _wait_on(call, w, task)
            summary = await _read(call, w.admin, f"&detail=summary&project_id={project}")
            tree = await _read(call, w.admin, f"&detail=tree&project_id={project}")
        assert tree["advice"] is not None
        assert tree["advice"] == summary["advice"]

    async def test_a_member_or_lead_viewer_gets_no_advice(self, w):
        """D12. The viewer and the lead see the project and its runs, but a
        count by a member name is for an admin only. The approver is a member
        whom ``_wait_ref_out`` shows each address, because each wait names the
        approver. So only the admin check stops the advice there."""
        project, tasks = _project(w, 5, lead=LEAD, assignee=APPROVER)
        async with _session(w.p) as call:
            for task in tasks:
                await _wait_on(call, w, task)
            admin = await _read(call, w.admin, f"&detail=summary&project_id={project}")
            member = await _read(call, w.viewer, f"&detail=summary&project_id={project}")
            approver = await _read(call, w.approver, f"&detail=summary&project_id={project}")
            lead = await _read(call, w.lead, f"&detail=tree&project_id={project}")
        assert admin["advice"] is not None
        assert member["viewer"] == "member"
        assert approver["viewer"] == "member"
        assert lead["viewer"] == "lead"
        # The approver sees all five addresses, so the source is there.
        assert [r["waiting_ref"] for r in approver["runs"]] == [
            {"kind": "member", "target": APPROVER}] * 5
        for body in (member, approver, lead):
            assert "advice" in body and body["advice"] is None

    async def test_under_the_floor_gives_null(self, w):
        project, tasks = _project(w, 4)
        async with _session(w.p) as call:
            for task in tasks:
                await _wait_on(call, w, task)
            body = await _read(call, w.admin, f"&detail=summary&project_id={project}")
        assert len([r for r in body["runs"] if r["waiting_ref"]]) == 4
        assert "advice" in body and body["advice"] is None

    async def test_no_project_id_gives_no_advice_key(self, w):
        _, tasks = _project(w, 5)
        async with _session(w.p) as call:
            for task in tasks:
                await _wait_on(call, w, task)
            summary = await _read(call, w.admin, "&detail=summary")
            tree = await _read(call, w.admin, "&detail=tree")
        assert "advice" not in summary
        assert "advice" not in tree

    async def test_the_plain_map_keys_do_not_change(self, w):
        from gateway.routes.projects import agent_summary

        project, tasks = _project(w, 5)
        async with _session(w.p) as call:
            for task in tasks:
                await _wait_on(call, w, task)
            plain = await _read(call, w.admin, f"&project_id={project}")
            whole = await _read(call, w.admin, "")
        assert tuple(plain) == agent_summary.MAP_KEYS
        assert tuple(whole) == agent_summary.MAP_KEYS

    async def test_another_tenant_sees_no_advice(self, w):
        """An admin of org B gets the one 404 for the project of org A, and a
        project of org B with no wait gives ``advice: null``."""
        project, tasks = _project(w, 5)
        own = _seed_task(w.p, w.org_b, OTHER, n=next(_numbers), grant="org")
        with w.p.admin_engine.begin() as c:
            own_project = str(c.execute(text(
                "SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
                {"t": own}).scalar())
        async with _session(w.p) as call:
            for task in tasks:
                await _wait_on(call, w, task)
            foreign = await call(w.other, "GET", MAP + f"&detail=summary&project_id={project}")
            mine = await _read(call, w.other, f"&detail=summary&project_id={own_project}")
        assert foreign.status_code == 404
        assert "advice" not in foreign.text
        assert mine["viewer"] == "admin"
        assert mine["runs"] == []
        assert mine["advice"] is None


# ── MCAP-4b (task 5290): the machines and the ready count ─────────────────


def _epic_with_slices(w: Any, project: str, n: int) -> list[str]:
    """An Epic-typed top-level task in *project* with *n* open slices under it,
    none blocked. The slice ids."""
    with w.p.admin_engine.begin() as c:
        status = str(c.execute(text(
            "SELECT status_id FROM pm_tasks WHERE project_id = CAST(:p AS uuid) LIMIT 1"),
            {"p": project}).scalar())
        kind = str(c.execute(text(
            "INSERT INTO pm_task_types (project_id, name, is_epic, organization_id)"
            " VALUES (CAST(:p AS uuid), :n, true, CAST(:o AS uuid)) RETURNING id"),
            {"p": project, "n": f"Epic {uuid.uuid4().hex[:8]}", "o": w.org}).scalar())
        epic = str(uuid.uuid4())
        c.execute(text(
            "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
            "task_number, status_id, title, created_by, type_id) VALUES (:id, :o, :p, :p, :n,"
            " :s, 'Ship the extruder', :e, CAST(:k AS uuid))"),
            {"id": epic, "o": w.org, "p": project, "n": next(_numbers), "s": status,
             "e": ALICE, "k": kind})
        slices = []
        for _ in range(n):
            task = str(uuid.uuid4())
            c.execute(text(
                "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
                "task_number, status_id, title, created_by, parent_task_id) VALUES (:id, :o,"
                " :p, :p, :n, :s, 'Fit a nozzle', :e, CAST(:epic AS uuid))"),
                {"id": task, "o": w.org, "p": project, "n": next(_numbers), "s": status,
                 "e": ALICE, "epic": epic})
            slices.append(task)
    return slices


def _machine(w: Any, label: str, *, sessions: int = 0, quota: str = "ok",
             mem_total: int = 16384, mem_free: int = 8192, cpus: int = 4,
             load: float = 0.0) -> str:
    """One fresh row of the machine record of a new box connection of ALICE.
    Its connection id."""
    connection = _connection(w.p, w.org, ALICE, CLIENT_ID, f"Box {label}")
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO agent_box_health (organization_id, connection_id, member_email,"
            " reported_at, sessions, sign_in_state, quota_state, mem_total_mb, mem_free_mb,"
            " cpu_count, load_1m, host_label) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :m,"
            " now(), :s, 'signed_in', :q, :mt, :mf, :cpu, :load, :label)"),
            {"o": w.org, "c": connection, "m": ALICE, "s": sessions, "q": quota,
             "mt": mem_total, "mf": mem_free, "cpu": cpus, "load": load, "label": label})
    return connection


@pytest.fixture
def boxes(w, monkeypatch):
    """The world of AMR-18 with an empty machine record and
    ``AGENT_BOX_HEALTH_ORGS`` on."""
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", "*")
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM agent_box_health"))
    yield w
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM agent_box_health"))


def test_the_ready_count_matters_only_for_an_idle_or_blocked_machine() -> None:
    """MCAP-4b. The attach reads the ready count only when rule 2 or rule 4
    can read it."""
    from acb_common.capacity_advice import machine_of, ready_count_matters

    def box(**over: Any) -> Any:
        row = {"connection_id": "c", "host_label": "B", "offline": False, "sessions": 0,
               "sign_in_state": "signed_in", "account_state": "ok", "quota_state": "ok"}
        return machine_of({**row, **over})

    assert ready_count_matters([box()]) is True
    assert ready_count_matters([box(sessions=2), box(quota_state="limited")]) is True
    assert ready_count_matters([box(account_state="rate_limited", sessions=1)]) is True
    assert ready_count_matters([box(sessions=2)]) is False
    assert ready_count_matters([box(offline=True)]) is False
    assert ready_count_matters([box(sign_in_state="signed_out")]) is False
    assert ready_count_matters([]) is False


@_DB_GATE
class TestTheMachinesOnTheMap:
    """MCAP-4b (task 5290). Rule 4 names the idle machine with the largest
    room for N, and rule 2 names a machine that the quota blocks.

    Mutations (R7). ``M`` is ``gateway/routes/projects/capacity_advice_map.py``
    and ``P`` is ``gateway/routes/projects/plan_analysis.py``.

    * B1. ``M`` ``_visible_machines``: drop the flag check.
      ``test_flag_off_the_chip_is_as_before``.
    * B2. ``M`` ``attach_capacity_advice``: pass no ``machines``.
      ``test_idle_machines_and_ready_work_name_the_largest_room``.
    * B3. ``P`` ``project_ready_count``: keep the tasks with an open run.
      ``test_a_slice_with_an_open_run_is_not_ready``.
    * B4. ``P`` ``_PROJECT_EPICS_SQL``: drop ``({visible})``.
      ``test_the_ready_count_is_of_this_project_only`` keeps its tenancy, and
      ``test_plan_analysis_r8`` keeps the visibility of the plan.
    """

    async def test_idle_machines_and_ready_work_name_the_largest_room(self, boxes):
        project, _ = _project(boxes, 1)
        _epic_with_slices(boxes, project, 5)
        _machine(boxes, "Alpha")  # room 3
        big = _machine(boxes, "Zulu", mem_total=65536, mem_free=40960, cpus=16, load=1.0)
        _machine(boxes, "Busy", sessions=2, mem_total=65536, mem_free=60000, cpus=32)
        async with _session(boxes.p) as call:
            body = await _read(call, boxes.admin, f"&detail=summary&project_id={project}")
            tree = await _read(call, boxes.admin, f"&detail=tree&project_id={project}")
            member = await _read(call, boxes.viewer, f"&detail=summary&project_id={project}")
        advice = body["advice"]
        assert advice is not None
        assert (advice["kind"], advice["subject_kind"], advice["subject"],
                advice["subject_label"], advice["tone"]) == (
            "start_lane", "machine", big, "Zulu", "neutral")
        assert advice["numbers"] == {"ready": 5, "sessions": 0, "room_for": 11}
        assert tree["advice"] == advice
        # D12 still holds: only an admin gets advice.
        assert member["advice"] is None

    async def test_flag_off_the_chip_is_as_before(self, boxes, monkeypatch):
        project, _ = _project(boxes, 1)
        _epic_with_slices(boxes, project, 5)
        _machine(boxes, "Alpha")
        monkeypatch.setattr(get_settings(), "agent_box_health_orgs", "")
        async with _session(boxes.p) as call:
            body = await _read(call, boxes.admin, f"&detail=summary&project_id={project}")
        assert "advice" in body and body["advice"] is None

    async def test_a_slice_with_an_open_run_is_not_ready(self, boxes):
        """Five slices less two with an open run: 3 ready, under the floor of 5.
        The lone task of the project is in no epic, so it never counts."""
        project, (lone,) = _project(boxes, 1)
        slices = _epic_with_slices(boxes, project, 5)
        _machine(boxes, "Alpha")
        async with _session(boxes.p) as call:
            await _wait_on(call, boxes, slices[0])
            await _wait_on(call, boxes, slices[1])
            body = await _read(call, boxes.admin, f"&detail=summary&project_id={project}")
        assert lone not in slices
        assert "advice" in body and body["advice"] is None

    async def test_a_quota_blocked_machine_gives_a_warn(self, boxes):
        project, _ = _project(boxes, 1)
        _epic_with_slices(boxes, project, 5)
        blocked = _machine(boxes, "Quota", sessions=1, quota="limited")
        async with _session(boxes.p) as call:
            body = await _read(call, boxes.admin, f"&detail=summary&project_id={project}")
        advice = body["advice"]
        assert advice is not None
        assert (advice["kind"], advice["subject"], advice["tone"]) == (
            "quota_blocked", blocked, "warn")
        assert advice["numbers"] == {"ready": 5}

    async def test_a_busy_machine_reads_no_plan(self, boxes, monkeypatch):
        """No machine is idle or blocked, so the attach reads no ready count."""
        from gateway.routes.projects import plan_analysis

        project, _ = _project(boxes, 1)
        _epic_with_slices(boxes, project, 5)
        _machine(boxes, "Busy", sessions=3)
        calls: list[str] = []
        real = plan_analysis.project_ready_count

        async def spy(db: Any, vis: Any, pid: str) -> int:
            calls.append(pid)
            return await real(db, vis, pid)

        monkeypatch.setattr(plan_analysis, "project_ready_count", spy)
        async with _session(boxes.p) as call:
            body = await _read(call, boxes.admin, f"&detail=summary&project_id={project}")
        assert body["advice"] is None
        assert calls == []

    async def test_the_ready_count_is_of_this_project_only(self, boxes):
        """Ready work in another project does not count here."""
        project, _ = _project(boxes, 1)
        other, _ = _project(boxes, 1)
        _epic_with_slices(boxes, other, 5)
        _epic_with_slices(boxes, project, 2)
        _machine(boxes, "Alpha")
        async with _session(boxes.p) as call:
            body = await _read(call, boxes.admin, f"&detail=summary&project_id={project}")
        assert body["advice"] is None
