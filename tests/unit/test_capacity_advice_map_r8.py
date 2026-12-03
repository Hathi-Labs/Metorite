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
