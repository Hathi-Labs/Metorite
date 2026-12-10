"""WS-55 SW-11a — Needs attention: three kinds of stopped work, and two acts.

Spec: ``project-docs/specs/external_agent_access.md`` §12.7 (Metorite task
#342).

Two halves. The hermetic tests need no database: the shape of the route and
of the resume body, and that the list joins the rules that exist. The R8
tests run the real ``/projects`` router on the phase-4-promoted catalog as
the NON-privileged app role, so FORCE RLS holds. A stalled run comes from the
REAL sweep of SW-10a (``agent_run_sweep.run_org``), twice, with the strand
aged one lease between the two ticks.

Run::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/acb_sw11 \\
        uv run pytest tests/unit/test_needs_attention_r8.py -v -rs

**The mutations (R7).** Each one turns the named test red. ``N`` is
``routes/projects/needs_attention.py``, ``F`` is ``filters.py`` and ``R`` is
``agent_runs.py``.

* A1. ``F`` ``open_recovery_sql``: no ``recovered_at IS NOT NULL`` (a
  fingerprint is a stalled row). ``test_k1_near_misses_of_a_stalled_run``.
* A2. ``N`` ``stalled_sql``: no ``NOT task_closed_sql`` (a closed task shows
  twice). ``test_k1_near_misses_of_a_stalled_run``.
* A3. ``N`` ``dangling_sql``: no ``task_closed_sql`` (every open run is
  dangling). ``test_k2_near_misses_of_a_dangling_run``.
* A4. ``N`` ``blocked_sql``: no holder test (an owned blocker is parked).
  ``test_k3_near_misses_of_a_parked_blocker``.
* A5. ``N`` ``blocked_sql``: no ``bs.category = :parked``.
  ``test_k3_near_misses_of_a_parked_blocker``.
* A6. ``N`` ``blocked_sql``: the blocker subquery drops ``blocking_where``
  (a hidden blocker gives a row). ``test_k3_a_hidden_blocker_gives_no_row``.
* A7. ``N`` ``_run_where``: no ``task_visibility_clause``.
  ``test_v1_a_restricted_member_sees_only_what_they_can_open``.
* A8. ``N`` ``needs_attention``: no ``agent_runs_enabled`` check.
  ``test_v5_with_the_runs_flag_off_no_run_kind_reads``.
* A9. ``R`` ``resume_agent_run``: no ``_OPEN_RECOVERY_SQL`` check.
  ``test_r2_resume_refuses_what_it_may_not_take``.
* A10. ``R`` ``resume_agent_run``: no ``may_end_run`` check.
  ``test_r2_resume_refuses_what_it_may_not_take``.
* A11. ``R`` ``resume_agent_run``: write no prompt (only the answer).
  ``test_r1_resume_hands_the_run_back_to_an_agent``.
* A14. ``R`` ``resume_agent_run``: no clear of the session key.
  ``test_r1_resume_hands_the_run_back_to_an_agent``.

The fix round (2026-10-25):

* A15. ``N`` ``_row``: a dead connection keeps both acts.
  ``test_r4_a_dead_connection_offers_close_the_run_only``.
* A16. ``R`` ``resume_agent_run``: no check of the connection.
  ``test_r4_a_dead_connection_offers_close_the_run_only``.
* A17. ``R`` ``resume_agent_run``: the prompt is not ``quiet``.
  ``test_r5_resume_sends_no_bell_and_keeps_the_timeline_row``.
* A18. ``N`` ``blocked_sql``: the owner is the first in name order.
  ``test_k3_the_owner_of_a_blocked_row_is_its_earliest_assignee``.
* A19. ``N`` ``needs_attention``: the read clears the open strands.
  ``test_v8_a_list_read_writes_nothing``.
* A12. ``R`` ``person_may_end_sql``: no assignee arm.
  ``test_v7_can_act_is_the_rule_of_release`` and
  ``test_r3_an_assignee_and_an_admin_may_resume``.

SW-62, the kind ``digest`` (task 5789):

* G1. ``N`` ``digest_sql``: no ``person_may_end_sql`` arm (a reader who may
  not end a run gets the row).
  ``test_d2_a_reader_who_may_end_no_run_gets_no_row``.
* G2. ``N`` ``digest_sql``: no ``_run_where`` (a hidden task is listed).
  ``test_d3_a_restricted_admin_sees_only_the_runs_of_tasks_they_can_open``.
* G3. ``N`` ``quiet_blocking_sql``: no ``NOT in_open_digest_sql`` (a run
  shows twice). ``test_d5_a_run_in_the_digest_is_never_a_second_row``.
* G4. ``F`` ``digest_entry_fits_sql``: no life clock test (a run that a
  session took again stays listed).
  ``test_d4_a_run_that_a_session_takes_again_leaves_the_row_at_once``.
* G5. ``N`` ``digest_row``: no split of the epic holds.
  ``test_d1_one_row_lists_the_runs_and_groups_the_epic_holds``.

WS-MCP SW-44, the kind ``no_lead`` (``agent_coordination.md`` §3.10.1). ``A``
is ``routes/projects/authority.py``:

* L1. ``N`` ``no_lead_kind_sql``: no ``no_lead_sql`` (a led project shows).
  ``test_l2_a_project_with_a_lead_gives_no_row``.
* L2. ``N`` ``no_lead_kind_sql``: no ``open_tasks > 0``.
  ``test_l3_a_project_with_no_open_task_gives_no_row``.
* L3. ``N`` ``no_lead_kind_sql``: any descendant, not a direct child, of a
  root. ``test_l4_a_project_outside_the_app_root_gives_no_row``.
* L4. ``N`` ``_no_lead_hits``: no ``may_write_grant`` filter.
  ``test_l5_only_a_member_who_may_write_a_grant_gets_the_row``.
* L5. ``N`` ``app_roots_of``: ignore the org of a pair.
  ``test_l6_another_org_sees_nothing``.
* L6. ``N`` ``no_lead_kind_sql``: no ``vis.project_clause``.
  ``test_l7_a_hidden_app_project_gives_no_row``. MALLORY leads the root and
  is the assignee of one open task in the hidden app. The task clause lets
  her see that task, so the count stays 1 and only the project clause hides
  the row.
* L7. ``A`` ``no_lead_sql``: ``lead IS NULL`` only (a blank lead hides the
  row). ``test_l2_a_project_with_a_lead_gives_no_row``.
"""
from __future__ import annotations

import inspect
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway import agent_run_sweep as sweep
from gateway.routes.projects import agent_runs, filters, needs_attention
from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit.test_agent_run_sweep_r8 import (
    _age_run,
    _age_strand,
    _insert_run,
    _sweep_org,
)
from tests.unit.test_agent_runs_r8 import _key, _rows
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ALICE = "sw11-alice@attention.test"
CAROL = "sw11-carol@attention.test"
DAVE = "sw11-dave@attention.test"
ERIN = "sw11-erin@attention.test"
MALLORY = "sw11-mallory@attention.test"
BOB = "sw11-bob@attention.test"
LEASE = filters.AGENT_RUN_LEASE_DEFAULT_S


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic: the shape and the reuse
# ═══════════════════════════════════════════════════════════════════════════


class TestTheShape:

    def test_the_route_takes_no_tenant_and_no_person(self) -> None:
        """R5, R11: the caller and the tenant come from the session. No query
        parameter names an organization or a member."""
        names = set(inspect.signature(needs_attention.needs_attention).parameters)
        assert names == {"project_id", "mine", "offset", "limit", "user"}

    def test_resume_takes_the_key_only(self) -> None:
        assert set(agent_runs.ResumeIn.model_fields) == {"idempotency_key"}
        assert agent_runs.ResumeIn.model_config.get("extra") == "forbid"

    def test_the_list_joins_the_rules_that_exist(self) -> None:
        """No second copy: each kind reads the one text of its rule."""
        stalled = needs_attention.stalled_sql("TRUE", _Vis())
        assert filters.open_recovery_sql("s2", "r") in stalled
        assert filters.task_closed_sql("r") in stalled
        assert agent_runs.person_may_end_sql("r") in stalled
        dangling = needs_attention.dangling_sql("TRUE", _Vis())
        assert filters.task_closed_sql("r") in dangling
        blocked = needs_attention.blocked_sql("OPEN", "BLOCKING")
        assert filters.open_block_sql("l", "bs") in blocked
        from gateway.routes.projects.analytics import holder_label_sql

        assert holder_label_sql() in blocked
        assert filters.open_block_sql("l", "s") in filters._BLOCKER_COUNTS_SQL
        assert filters.open_recovery_sql("s", "r") in agent_runs._OPEN_RECOVERY_SQL


def _Vis() -> Any:
    """The smallest stand-in for ``Visibility`` that the clause reads."""
    return SimpleNamespace(unrestricted=True, agent=None, params={})


_TASK = "7f1d0b8a-1c2e-4a4b-9d3e-2f6a1b0c9d8e"
_RUN = "0a3c5e7f-9b1d-4f2a-8c6e-4d2b0a8f6c4e"
_BLOCKER = "5e4d3c2b-1a09-4f8e-b7d6-c5b4a3928170"


def _chat_rows() -> list[dict[str, Any]]:
    """One row of each kind, in the route's shape."""
    base = {"task_id": _TASK, "title": "Ship «it»\nnow", "project_name": "Ops",
            "can_act": True, "yours": False, "owner": "alice@x.io", "owner_name": "Alice"}
    return [
        {**base, "kind": "stalled", "task_number": 7, "run_id": _RUN, "reason": "agent_quiet",
         "client_name": "Claude Code", "age_hours": 5.2, "action": "resume", "yours": True},
        {**base, "kind": "dangling", "task_number": 8, "run_id": _RUN, "reason": "done",
         "run_status": "awaiting", "age_hours": 50, "action": "close_run", "can_act": False},
        {**base, "kind": "blocked", "task_number": 9, "blocker_id": _BLOCKER,
         "blocker_number": 3, "blocker_title": "Design", "age_hours": 0.5,
         "action": "open_blocker", "owner": None, "owner_name": None},
    ]


class TestTheChatRead:
    """The class A read ``needs_attention`` (spec §12.7, "Chat first")."""

    async def test_it_sends_the_scope_and_the_page_and_prints_each_kind(self, monkeypatch):
        import skill_projects

        from tests.unit._projects_agent_fakes import fake_gateway

        payload = {"rows": _chat_rows(), "counts": {"stalled": 1, "dangling": 1, "blocked": 28},
                   "total": 30, "listed": 30, "offset": 0, "limit": 25, "capped": False}
        calls = fake_gateway(monkeypatch, payload)
        out = await skill_projects.needs_attention(project_id=_TASK, mine=True)
        [call] = calls
        assert (call["method"], call["path"]) == ("GET", "/projects/needs-attention")
        assert call["params"] == {"offset": 0, "limit": 25, "project_id": _TASK, "mine": True}
        assert "30 the member's own items (stalled 1, open runs of closed tasks 1," in out
        assert "«Claude Code» sent nothing for 5 h" in out
        assert "the task is done, and the run is awaiting, quiet for 2 d" in out
        assert "blocked by #3 «Design»" in out
        assert out.count(f"full_id: {_TASK}") == 3
        assert f"run_id: {_RUN}" in out and f"blocker_id: {_BLOCKER}" in out
        assert "(only a person with the right to end this run can act on it)" in out
        assert "no owner" in out and "· yours" in out
        # A title is member text: it is fenced, and its newline forges no row.
        assert "\nnow" not in out
        assert "Showing 1-3 of 30. Call again with offset=3 for the rest." in out

    async def test_a_no_lead_row_names_the_project_and_its_open_tasks(self, monkeypatch):
        """SW-44. The row names a project, not a task, and its name is fenced."""
        import skill_projects

        from tests.unit._projects_agent_fakes import fake_gateway

        row = {"kind": "no_lead", "task_id": None, "project_id": _TASK,
               "project_name": "CRM\nnow", "open_tasks": 3, "action": "open_project",
               "can_act": True, "yours": False}
        fake_gateway(monkeypatch, {"rows": [row], "counts": {"no_lead": 1}, "total": 1,
                                   "listed": 1})
        out = await skill_projects.needs_attention()
        assert "app projects with no lead 1)" in out
        assert "an app project has open tasks and no lead · 3 open tasks" in out
        assert f"project_id: {_TASK}" in out and "full_id" not in out
        assert "\nnow" not in out

    async def test_an_empty_list_says_so(self, monkeypatch):
        import skill_projects

        from tests.unit._projects_agent_fakes import fake_gateway

        calls = fake_gateway(monkeypatch, {"rows": [], "counts": {}, "total": 0, "listed": 0})
        out = await skill_projects.needs_attention()
        assert "project_id" not in calls[0]["params"] and "mine" not in calls[0]["params"]
        assert "(nothing needs attention)" in out


# ═══════════════════════════════════════════════════════════════════════════
# R8
# ═══════════════════════════════════════════════════════════════════════════


def _name(c: Any, org: str, email: str, name: str) -> None:
    c.execute(text(
        "INSERT INTO app_user (email, display_name, role, status, organization_id) "
        "VALUES (:e, :n, 'employee', 'active', CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
        {"e": email, "n": name, "o": org})


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    p = promoted
    ns = SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    with p.admin_engine.begin() as c:
        for email, name in ((ALICE, "Alice Archer"), (CAROL, "Carol Chen"),
                            (DAVE, "Dave Doe"), (ERIN, "Erin Evans"),
                            (MALLORY, "Mallory M")):
            _name(c, ns.a, email, name)
        _name(c, ns.b, BOB, "Bob Baker")
    ns.alice = b._principal(ALICE, ns.a)
    ns.alice_agent = b._principal(
        ALICE, ns.a, agent_connection=b._seed_connection(p, ns.a, ALICE))
    ns.dave = b._principal(DAVE, ns.a)
    ns.erin = b._principal(ERIN, ns.a)
    ns.mallory = b._principal(MALLORY, ns.a, unrestricted=False)
    ns.bob = b._principal(BOB, ns.b)
    from acb_auth import UserContext, UserRole, build_access

    # H-409 item 2 (task 748): the admin of a release is the holder of
    # `admin:members:manage` (owner, Q5). A read permission does not give it.
    ns.carol_admin = UserContext(
        email=CAROL, role=UserRole.EMPLOYEE, organization_id=ns.a,
        access=build_access(["feature:projects", "data:org:read", "admin:members:read",
                             "admin:members:manage"]))
    return ns


@pytest.fixture
def w(world, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    monkeypatch.delenv(filters.AGENT_RUN_LEASE_ENV, raising=False)
    sweep._stopping.clear()
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
        # SW-62. A digest names no run, so no run delete cascades to it.
        c.execute(text("DELETE FROM pm_agent_run_strands"))
        c.execute(text("DELETE FROM pm_task_links"))
        c.execute(text("DELETE FROM pm_notifications"))
    return world


def _project(w: Any, *, parent: dict | None = None, grant: str | None = None,
             org: str | None = None, owner: str = ALICE) -> dict[str, Any]:
    """A project with the lanes of every category the kinds read: `todo` and
    `done` from the shared seed, and `backlog`, `in_progress` and `cancelled` here."""
    proj = b.project(w.p, org or w.a, owner, parent=parent, grant=grant)
    if parent is None:
        with w.p.admin_engine.begin() as c:
            for pos, category in ((5, "backlog"), (50, "in_progress"), (90, "cancelled")):
                sid = str(uuid.uuid4())
                c.execute(text(
                    "INSERT INTO pm_task_statuses (id, organization_id, project_id, name,"
                    " category, position) VALUES (:id, :o, :p, :n, :c, :pos)"),
                    {"id": sid, "o": org or w.a, "p": proj["id"], "n": category.title(),
                     "c": category, "pos": pos})
                proj["lanes"][category] = sid
    return proj


def _task(w: Any, proj: dict, *, category: str = "todo", assignee: str | None = None,
          title: str = "Fix the extruder", org: str | None = None) -> str:
    return b.task(w.p, org or w.a, ALICE, proj, category=category, assignee=assignee,
                  title=title)


def _link(w: Any, blocker: str, blocked: str, kind: str = "blocks",
          org: str | None = None) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_task_links (organization_id, source_task_id, target_task_id,"
            " link_type, created_by) VALUES (CAST(:o AS uuid), CAST(:s AS uuid),"
            " CAST(:t AS uuid), :k, :e)"),
            {"o": org or w.a, "s": blocker, "t": blocked, "k": kind, "e": ALICE})


def _move(w: Any, task: str, proj: dict, category: str) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_tasks SET status_id = CAST(:s AS uuid)"
                       " WHERE id = CAST(:t AS uuid)"),
                  {"s": proj["lanes"][category], "t": task})


def _archive(w: Any, task: str) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)"),
                  {"t": task})


async def _stalled(w: Any, task: str, *, member: str = ALICE,
                   connection: str | None = None) -> str:
    """A run of *task* with an open recovery record, made by the REAL sweep:
    the first miss, one lease, then the second miss."""
    rid = _insert_run(w, task, member=member, idle_s=3 * 3600, connection=connection)
    first = await _sweep_org(w)
    assert first.nudged >= 1
    _age_strand(w, rid, LEASE + 60)
    second = await _sweep_org(w)
    assert second.recovered >= 1
    [strand] = _strands(w, rid)
    assert strand.recovered_at is not None and strand.cleared_at is None
    return rid


def _strands(w: Any, run: str) -> list[Any]:
    return _rows(w.p, "SELECT * FROM pm_agent_run_strands WHERE run_id = CAST(:r AS uuid)"
                      " ORDER BY nudged_at", r=run)


def _task_state(w: Any, task: str) -> tuple[Any, ...]:
    [row] = _rows(w.p, "SELECT status_id, archived_at FROM pm_tasks WHERE id = CAST(:t AS uuid)",
                  t=task)
    people = sorted(r.assignee for r in _rows(
        w.p, "SELECT assignee FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid)", t=task))
    return (row.status_id, row.archived_at, tuple(people))


async def _list(w: Any, user: Any, project: dict | None = None, **query: Any) -> dict[str, Any]:
    status, body = await _get(w, user, project, **query)
    assert status == 200, body
    return body


async def _get(w: Any, user: Any, project: dict | None = None,
               **query: Any) -> tuple[int, Any]:
    params = dict(query)
    if project is not None:
        params["project_id"] = project["id"]
    qs = "&".join(f"{k}={str(v).lower() if isinstance(v, bool) else v}"
                  for k, v in params.items())
    async with b._session(w.p) as call:
        got = await call(user, "GET", "/projects/needs-attention" + (f"?{qs}" if qs else ""))
    return got.status_code, got.json()


def _kinds(body: dict[str, Any]) -> list[tuple[str, str]]:
    return [(r["kind"], r["task_id"]) for r in body["rows"]]


async def _post(w: Any, user: Any, path: str, body: dict | None = None) -> Any:
    async with b._session(w.p) as call:
        return await call(user, "POST", path, body if body is not None else {})


@_DB_GATE
class TestTheKinds:

    async def test_k1_a_stalled_run_is_listed_with_its_owner_and_actions(self, w):
        proj = _project(w)
        task = _task(w, proj)
        rid = await _stalled(w, task)
        body = await _list(w, w.alice, proj)
        [row] = body["rows"]
        assert (row["kind"], row["task_id"], row["run_id"]) == ("stalled", task, rid)
        assert (row["owner"], row["owner_name"]) == (ALICE, "Alice Archer")
        assert (row["action"], row["actions"]) == ("resume", ["resume", "close_run"])
        assert row["reason"] == "agent_quiet" and row["client_name"] == "Claude Code"
        assert row["can_act"] is True and row["yours"] is True
        assert row["connection_gone"] is False and row["can_resume"] is True
        assert row["age_hours"] >= 3 and row["run_status"] == "in_progress"
        assert body["counts"] == {"stalled": 1, "dangling": 0, "blocked": 0, "no_lead": 0}
        assert body["total"] == 1 and body["capped"] is False

    async def test_k1_near_misses_of_a_stalled_run(self, w):
        """A fingerprint alone, a recovery record that a new activity ended, a
        released run and a run of a closed task are not stalled. The closed
        task's run shows once, as dangling."""
        proj = _project(w)
        nudged, moved, released, closed, kept = (_task(w, proj) for _ in range(5))
        nudged_run = _insert_run(w, nudged, member=ALICE, idle_s=3 * 3600)
        await _sweep_org(w)  # the first miss only
        assert _strands(w, nudged_run)[0].recovered_at is None
        moved_run = await _stalled(w, moved)
        released_run = await _stalled(w, released)
        closed_run = await _stalled(w, closed)
        kept_run = await _stalled(w, kept)
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_agent_runs SET last_activity_at = now()"
                           " WHERE id = CAST(:r AS uuid)"), {"r": moved_run})
        got = await _post(w, w.alice, f"/projects/agent-runs/{released_run}/release")
        assert got.status_code == 200, got.text
        _move(w, closed, proj, "done")
        body = await _list(w, w.alice, proj)
        assert _kinds(body) == [("stalled", kept), ("dangling", closed)]
        assert body["rows"][0]["run_id"] == kept_run
        assert body["rows"][1]["run_id"] == closed_run

    async def test_k2_a_dangling_run_is_listed_for_each_closed_reason(self, w):
        proj = _project(w)
        done, cancelled, archived = (_task(w, proj) for _ in range(3))
        _move(w, done, proj, "done")
        _move(w, cancelled, proj, "cancelled")
        _archive(w, archived)
        runs = {
            done: b.run(w.p, w.a, done, ALICE, "in_progress",
                        last_activity="now() - interval '3 hours'"),
            cancelled: b.run(w.p, w.a, cancelled, ALICE, "awaiting",
                             last_activity="now() - interval '2 hours'"),
            archived: b.run(w.p, w.a, archived, ALICE, "created",
                            last_activity="now() - interval '1 hour'"),
        }
        body = await _list(w, w.alice, proj)
        assert [(r["kind"], r["task_id"], r["reason"]) for r in body["rows"]] == [
            ("dangling", done, "done"), ("dangling", cancelled, "cancelled"),
            ("dangling", archived, "archived")]
        for row in body["rows"]:
            assert row["run_id"] == runs[row["task_id"]]
            assert (row["action"], row["actions"]) == ("close_run", ["close_run"])
            assert row["owner"] == ALICE and row["can_act"] is True
        assert body["rows"][2]["archived"] is True

    async def test_k2_near_misses_of_a_dangling_run(self, w):
        """A finished run of a done task, a released run of an archived task
        and an open run of an open task are not dangling."""
        proj = _project(w)
        done, archived, open_ = (_task(w, proj) for _ in range(3))
        _move(w, done, proj, "done")
        _archive(w, archived)
        b.run(w.p, w.a, done, ALICE, "completed")
        b.run(w.p, w.a, archived, ALICE, "released")
        b.run(w.p, w.a, open_, ALICE, "in_progress")
        body = await _list(w, w.alice, proj)
        assert body["rows"] == [] and body["total"] == 0

    async def test_k3_a_task_blocked_by_parked_work(self, w):
        proj = _project(w)
        blocked = _task(w, proj, assignee=ERIN, title="Ship the widget")
        blocker = _task(w, proj, category="backlog", title="Design the bracket")
        _link(w, blocker, blocked)
        body = await _list(w, w.alice, proj)
        [row] = body["rows"]
        assert (row["kind"], row["task_id"], row["blocker_id"]) == ("blocked", blocked, blocker)
        assert row["blocker_title"] == "Design the bracket"
        assert row["blocker_number"] is not None
        assert (row["owner"], row["owner_name"]) == (ERIN, "Erin Evans")
        assert (row["action"], row["actions"]) == ("open_blocker", ["open_blocker"])
        assert row["can_act"] is True and row["yours"] is False
        assert row["run_id"] is None and row["category"] == "todo"
        mine = await _list(w, w.erin, proj)
        assert mine["rows"][0]["yours"] is True

    async def test_k3_near_misses_of_a_parked_blocker(self, w):
        """Each blocker below is NOT parked, or the link is not an open
        `blocks` link, or the blocked task is closed. Only the last pair, a
        blocker whose run lost its lease, counts: RA-1's holder rule reads a
        run past its lease as holding nothing."""
        proj = _project(w)

        def pair(**blocker: Any) -> tuple[str, str]:
            blocked = _task(w, proj)
            return _task(w, proj, **blocker), blocked

        owned, b1 = pair(category="backlog", assignee=ERIN)
        live, b2 = pair(category="backlog")
        b.run(w.p, w.a, live, ALICE, "in_progress")
        todo, b3 = pair(category="todo")
        done, b4 = pair(category="done")
        related, b5 = pair(category="backlog")
        parked, b6 = pair(category="backlog")
        archived, b7 = pair(category="backlog")
        old, b8 = pair(category="backlog")
        b.run(w.p, w.a, old, ALICE, "in_progress",
              last_activity="now() - interval '3 hours'",
              last_agent="now() - interval '3 hours'")
        for blocker, blocked in ((owned, b1), (live, b2), (todo, b3), (done, b4),
                                 (parked, b6), (archived, b7), (old, b8)):
            _link(w, blocker, blocked)
        _link(w, related, b5, kind="relates_to")
        _move(w, b6, proj, "done")  # the blocked task itself is closed
        _archive(w, archived)
        body = await _list(w, w.alice, proj)
        assert _kinds(body) == [("blocked", b8)]
        assert body["rows"][0]["blocker_id"] == old

    async def test_k3_a_hidden_blocker_gives_no_row(self, w):
        """§7 rule 1 on the blocker. A blocked row prints the blocker's title,
        so a reader who cannot open the blocker gets no row."""
        mine = _project(w, grant=MALLORY)
        other = _project(w)
        blocked = _task(w, mine)
        blocker = _task(w, other, category="backlog")
        _link(w, blocker, blocked)
        assert _kinds(await _list(w, w.alice, mine)) == [("blocked", blocked)]
        assert (await _list(w, w.mallory, mine))["rows"] == []
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_project_grants (organization_id, project_id, subject,"
                " created_by) VALUES (:o, :p, :s, :e)"),
                {"o": w.a, "p": other["id"], "s": MALLORY, "e": ALICE})
        assert _kinds(await _list(w, w.mallory, mine)) == [("blocked", blocked)]


def _snapshot(w: Any) -> tuple[Any, ...]:
    """What a read must never change: the row counts of the four tables that
    a write of this slice could touch, and the state of each run and strand."""
    tables = ("pm_notifications", "pm_activities", "pm_agent_run_activities",
              "pm_agent_run_strands")
    counts = tuple(_rows(w.p, "SELECT count(*) AS n FROM " + t)[0].n for t in tables)
    runs = tuple((r.id, r.status, r.last_activity_at, r.session_key) for r in _rows(
        w.p, "SELECT id, status, last_activity_at, session_key FROM pm_agent_runs ORDER BY id"))
    strands = tuple((r.id, r.cleared_at, r.recovered_at) for r in _rows(
        w.p, "SELECT id, cleared_at, recovered_at FROM pm_agent_run_strands ORDER BY id"))
    return counts, runs, strands


def _parent(w: Any, child: str, parent: str) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_tasks SET parent_task_id = CAST(:p AS uuid)"
                       " WHERE id = CAST(:c AS uuid)"), {"p": parent, "c": child})


@_DB_GATE
class TestTheBlockedGrouping:
    """Tasks 2545 and 2817: one row for each blocked task, with all its parked
    blockers. A link counts only when the blocked task is active or a sibling
    of the blocker is in progress. A done sibling does not count."""

    def _plan(self, w: Any, proj: dict, *, blockers: int, blocked: int,
              category: str) -> tuple[str, list[str], list[str]]:
        """Each blocked task has a link from every blocker."""
        epic = _task(w, proj, category="backlog", title="Epic")
        parked = []
        for _ in range(blockers):
            blocker = _task(w, proj, category="backlog")
            _parent(w, blocker, epic)
            parked.append(blocker)
        tasks = [_task(w, proj, category=category) for _ in range(blocked)]
        for t in tasks:
            for p_ in parked:
                _link(w, p_, t)
        return epic, parked, tasks

    async def test_g1_a_backlog_plan_raises_nothing_until_a_slice_starts(self, w):
        proj = _project(w)
        epic, parked, tasks = self._plan(w, proj, blockers=4, blocked=5,
                                         category="backlog")
        assert (await _list(w, w.alice, proj))["rows"] == []
        done = _task(w, proj, category="done")
        _parent(w, done, epic)
        body = await _list(w, w.alice, proj)
        assert body["rows"] == [] and body["counts"]["blocked"] == 0
        started = _task(w, proj, category="in_progress")
        _parent(w, started, epic)
        body = await _list(w, w.alice, proj)
        assert len(body["rows"]) == 5
        assert body["counts"]["blocked"] == 5 and body["total"] == 5
        assert {r["task_id"] for r in body["rows"]} == set(tasks)
        for row in body["rows"]:
            assert row["blocker_count"] == 4
            assert {x["id"] for x in row["blockers"]} == set(parked)

    async def test_g2_active_blocked_tasks_group_by_blocked_task(self, w):
        proj = _project(w)
        _, _parked, tasks = self._plan(w, proj, blockers=3, blocked=7, category="todo")
        body = await _list(w, w.alice, proj)
        assert len(body["rows"]) == 7 and body["counts"]["blocked"] == 7
        assert len(body["rows"]) == body["listed"] == body["total"]
        assert {r["task_id"] for r in body["rows"]} == set(tasks)

    async def test_g2b_a_todo_task_with_two_parked_blockers_gives_one_row(self, w):
        proj = _project(w)
        blocked = _task(w, proj, category="todo", assignee=ERIN)
        first = _task(w, proj, category="backlog", title="First")
        second = _task(w, proj, category="backlog", title="Second")
        _link(w, first, blocked)
        _link(w, second, blocked)
        body = await _list(w, w.alice, proj)
        [row] = body["rows"]
        assert row["task_id"] == blocked and row["blocker_count"] == 2
        assert {x["id"] for x in row["blockers"]} == {first, second}
        assert {x["title"] for x in row["blockers"]} == {"First", "Second"}
        assert row["blocker_id"] == row["blockers"][0]["id"]
        assert body["counts"]["blocked"] == body["total"] == len(body["rows"]) == 1

    async def test_g3_a_blocker_a_member_starts_leaves_the_list(self, w):
        proj = _project(w)
        _, parked, _tasks = self._plan(w, proj, blockers=3, blocked=2, category="todo")
        [r0, r1] = (await _list(w, w.alice, proj))["rows"]
        assert r0["blocker_count"] == r1["blocker_count"] == 3
        b.run(w.p, w.a, parked[0], ALICE, "in_progress")
        _move(w, parked[1], proj, "in_progress")
        body = await _list(w, w.alice, proj)
        assert len(body["rows"]) == 2
        for row in body["rows"]:
            assert row["blocker_count"] == 1
            assert [x["id"] for x in row["blockers"]] == [parked[2]]

    async def test_g4_a_blocked_in_progress_task_still_raises_a_row(self, w):
        proj = _project(w)
        blocker = _task(w, proj, category="backlog")
        blocked = _task(w, proj, category="in_progress", assignee=ERIN)
        idle = _task(w, proj, category="backlog")
        _link(w, blocker, idle)
        _link(w, blocker, blocked)
        body = await _list(w, w.alice, proj)
        [row] = body["rows"]
        assert (row["task_id"], row["blocker_id"]) == (blocked, blocker)
        assert row["blocker_count"] == 1 and row["owner"] == ERIN
        assert (await _list(w, w.erin, proj, mine=True))["counts"]["blocked"] == 1
        assert (await _list(w, w.dave, proj, mine=True))["counts"]["blocked"] == 0

    async def test_g5_yours_is_the_assignee_of_the_blocked_task(self, w):
        proj = _project(w)
        mine = _task(w, proj, category="todo", assignee=ERIN)
        other = _task(w, proj, category="todo", assignee=DAVE)
        blocker = _task(w, proj, category="backlog")
        _link(w, blocker, mine)
        _link(w, blocker, other)
        body = await _list(w, w.erin, proj)
        assert {r["task_id"]: r["yours"] for r in body["rows"]} == {mine: True, other: False}
        only = await _list(w, w.erin, proj, mine=True)
        assert [r["task_id"] for r in only["rows"]] == [mine]
        assert only["counts"]["blocked"] == 1 == only["total"]


@_DB_GATE
class TestTheReadWritesNothing:

    async def test_v8_a_list_read_writes_nothing(self, w):
        """Rollout is prospective only (spec §12.7): the list sends no bell and
        writes no row. Each kind is on the list, and three members read it."""
        proj = _project(w)
        await _stalled(w, _task(w, proj, assignee=ERIN))
        done = _task(w, proj, assignee=ERIN)
        _move(w, done, proj, "done")
        b.run(w.p, w.a, done, ALICE, "in_progress")
        _link(w, _task(w, proj, category="backlog"), _task(w, proj, assignee=ERIN))
        before = _snapshot(w)
        for user in (w.alice, w.erin, w.dave):
            body = await _list(w, user, proj)
            assert body["counts"] == {"stalled": 1, "dangling": 1, "blocked": 1, "no_lead": 0}
            await _list(w, user)
        assert _snapshot(w) == before


@_DB_GATE
class TestTheOwner:

    async def test_k3_the_owner_of_a_blocked_row_is_its_earliest_assignee(self, w):
        """Not the first in name order: `zed` was assigned before `abe`."""
        proj = _project(w)
        blocked = _task(w, proj)
        with w.p.admin_engine.begin() as c:
            for who, ago in (("sw11-zed@attention.test", 7200), ("sw11-abe@attention.test", 60)):
                _name(c, w.a, who, who)
                c.execute(text(
                    "INSERT INTO pm_task_assignees (organization_id, task_id, assignee,"
                    " assigned_by, assigned_at) VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :a,"
                    " :e, now() - make_interval(secs => :ago))"),
                    {"o": w.a, "t": blocked, "a": who, "e": ALICE, "ago": ago})
        _link(w, _task(w, proj, category="backlog"), blocked)
        [row] = (await _list(w, w.alice, proj))["rows"]
        assert row["owner"] == "sw11-zed@attention.test"


@_DB_GATE
class TestTheScope:

    async def test_v1_a_restricted_member_sees_only_what_they_can_open(self, w):
        granted = _project(w, grant=MALLORY)
        hidden = _project(w)
        seen_task, hidden_task = _task(w, granted), _task(w, hidden)
        _move(w, seen_task, granted, "done")
        _move(w, hidden_task, hidden, "done")
        b.run(w.p, w.a, seen_task, ALICE, "in_progress")
        b.run(w.p, w.a, hidden_task, ALICE, "in_progress")
        assert _kinds(await _list(w, w.mallory, granted)) == [("dangling", seen_task)]
        status, _ = await _get(w, w.mallory, hidden)
        assert status == 404
        portfolio = await _list(w, w.mallory)
        assert _kinds(portfolio) == [("dangling", seen_task)]
        everything = await _list(w, w.alice)
        assert {t for _, t in _kinds(everything)} == {seen_task, hidden_task}

    async def test_v2_organization_b_sees_nothing_of_a(self, w):
        proj = _project(w)
        task = _task(w, proj)
        _move(w, task, proj, "done")
        b.run(w.p, w.a, task, ALICE, "in_progress")
        assert (await _list(w, w.bob))["rows"] == []
        status, _ = await _get(w, w.bob, proj)
        assert status == 404

    async def test_v3_a_project_reads_its_subprojects_and_no_other(self, w):
        root = _project(w)
        sub = _project(w, parent=root)
        sibling = _project(w)
        in_root, in_sub, elsewhere = _task(w, root), _task(w, sub), _task(w, sibling)
        for task, proj in ((in_root, root), (in_sub, root), (elsewhere, sibling)):
            _move(w, task, proj, "done")
            b.run(w.p, w.a, task, ALICE, "in_progress")
        assert {t for _, t in _kinds(await _list(w, w.alice, root))} == {in_root, in_sub}

    async def test_v4_mine_keeps_the_callers_rows(self, w):
        proj = _project(w)
        hers, his = _task(w, proj), _task(w, proj)
        for task in (hers, his):
            _move(w, task, proj, "done")
        b.run(w.p, w.a, hers, ALICE, "in_progress")
        b.run(w.p, w.a, his, DAVE, "in_progress")
        assert _kinds(await _list(w, w.alice, proj, mine=True)) == [("dangling", hers)]
        body = await _list(w, w.alice, proj, mine=True)
        assert body["counts"]["dangling"] == 1
        assert len((await _list(w, w.alice, proj))["rows"]) == 2

    async def test_v5_with_the_runs_flag_off_no_run_kind_reads(self, w, monkeypatch):
        proj = _project(w)
        done, blocked = _task(w, proj), _task(w, proj)
        _move(w, done, proj, "done")
        b.run(w.p, w.a, done, ALICE, "in_progress")
        _link(w, _task(w, proj, category="backlog"), blocked)
        assert len((await _list(w, w.alice, proj))["rows"]) == 2
        monkeypatch.setattr(get_settings(), "agent_runs_enabled", False)
        body = await _list(w, w.alice, proj)
        assert _kinds(body) == [("blocked", blocked)]
        assert body["counts"] == {"stalled": 0, "dangling": 0, "blocked": 1, "no_lead": 0}

    async def test_v6_the_order_the_counts_and_the_page(self, w):
        proj = _project(w)
        stalled = _task(w, proj)
        await _stalled(w, stalled)
        old, new = _task(w, proj), _task(w, proj)
        for task in (old, new):
            _move(w, task, proj, "done")
        b.run(w.p, w.a, new, ALICE, "in_progress", last_activity="now() - interval '1 hour'")
        b.run(w.p, w.a, old, ALICE, "in_progress", last_activity="now() - interval '2 hours'")
        blocked = _task(w, proj)
        _link(w, _task(w, proj, category="backlog"), blocked)
        body = await _list(w, w.alice, proj)
        assert _kinds(body) == [("stalled", stalled), ("dangling", old), ("dangling", new),
                                ("blocked", blocked)]
        assert body["counts"] == {"stalled": 1, "dangling": 2, "blocked": 1, "no_lead": 0}
        assert (body["total"], body["listed"]) == (4, 4)
        page = await _list(w, w.alice, proj, offset=1, limit=2)
        assert _kinds(page) == [("dangling", old), ("dangling", new)]
        assert (page["total"], page["offset"], page["limit"]) == (4, 1, 2)
        counts_only = await _list(w, w.alice, proj, limit=0)
        assert counts_only["rows"] == [] and counts_only["total"] == 4

    async def test_v7_can_act_is_the_rule_of_release(self, w):
        """The run's member, an assignee of the task and an admin may act. A
        member who only sees the task may not, and the row says so."""
        proj = _project(w)
        task = _task(w, proj, assignee=ERIN)
        _move(w, task, proj, "done")
        b.run(w.p, w.a, task, ALICE, "in_progress")
        for user, want in ((w.alice, True), (w.erin, True), (w.carol_admin, True),
                           (w.dave, False)):
            [row] = (await _list(w, user, proj))["rows"]
            assert row["can_act"] is want, user.email


@_DB_GATE
class TestResume:

    async def test_r1_resume_hands_the_run_back_to_an_agent(self, w):
        proj = _project(w)
        task = _task(w, proj)
        rid = await _stalled(w, task)
        # SW-7: the quiet session's key names nobody, and Resume clears it.
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_agent_runs SET session_key = :k"
                           " WHERE id = CAST(:r AS uuid)"), {"k": "A" * 22, "r": rid})
        before = _task_state(w, task)
        key = _key()
        got = await _post(w, w.alice, f"/projects/agent-runs/{rid}/resume",
                          {"idempotency_key": key})
        assert got.status_code == 200, got.text
        body = got.json()
        assert body["resumed"] is True and body["created"] is True
        assert body["run"]["needs_agent"] == "answered" and body["run"]["state"] == "answered"
        assert body["run"]["status"] == "in_progress" and body["run"]["stranded"] is None
        assert body["activity"]["type"] == "prompt"
        assert body["activity"]["content"]["resume"] is True
        assert body["activity"]["content"]["body"] == agent_runs.RESUME_BODY
        assert body["run"]["session_key"] is None
        # The row leaves the list at once, before any tick.
        assert (await _list(w, w.alice, proj))["rows"] == []
        # The member's next session finds it with needs_agent=true.
        async with b._session(w.p) as call:
            listed = await call(w.alice_agent, "GET", "/projects/agent-runs?needs_agent=true")
        assert [(r["id"], r["needs_agent"]) for r in listed.json()["rows"]] == [
            (rid, "answered")]
        # The task does not change, and the next tick clears the strand with
        # SW-10a's own path.
        assert _task_state(w, task) == before
        await _sweep_org(w)
        [strand] = _strands(w, rid)
        assert strand.cleared_reason == "new_activity"
        # A replay of the key writes nothing.
        again = await _post(w, w.alice, f"/projects/agent-runs/{rid}/resume",
                            {"idempotency_key": key})
        assert again.status_code == 200 and again.json()["created"] is False
        prompts = _rows(w.p, "SELECT id FROM pm_agent_run_activities WHERE run_id ="
                             " CAST(:r AS uuid) AND type = 'prompt'", r=rid)
        assert len(prompts) == 1

    async def test_r2_resume_refuses_what_it_may_not_take(self, w):
        proj = _project(w)
        task = _task(w, proj)
        rid = await _stalled(w, task)
        path = f"/projects/agent-runs/{rid}/resume"
        for user, want in ((w.dave, 403), (w.alice_agent, 403), (w.mallory, 404),
                           (w.bob, 404)):
            got = await _post(w, user, path, {"idempotency_key": _key()})
            assert got.status_code == want, (user.email, got.text)
        # A fingerprint with no recovery record has nothing to resume.
        nudged = _task(w, proj)
        nudged_run = _insert_run(w, nudged, member=ALICE, idle_s=3 * 3600)
        await _sweep_org(w)
        got = await _post(w, w.alice, f"/projects/agent-runs/{nudged_run}/resume",
                          {"idempotency_key": _key()})
        assert got.status_code == 409, got.text
        # A closed task: close the run instead.
        _move(w, task, proj, "done")
        got = await _post(w, w.alice, path, {"idempotency_key": _key()})
        assert got.status_code == 409 and "Close the run" in got.json()["detail"]
        assert _rows(w.p, "SELECT id FROM pm_agent_run_activities WHERE run_id ="
                          " CAST(:r AS uuid) AND type = 'prompt'", r=rid) == []

    async def test_r2_a_key_of_another_activity_is_refused(self, w):
        proj = _project(w)
        task = _task(w, proj)
        rid = await _stalled(w, task)
        key = _key()
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id, type,"
                " content, actor, idempotency_key) VALUES (CAST(:o AS uuid), CAST(:r AS uuid),"
                " CAST(:t AS uuid), 'thought', CAST('{\"body\": \"x\"}' AS jsonb), :m, :k)"),
                {"o": w.a, "r": rid, "t": task, "m": ALICE, "k": key})
        got = await _post(w, w.alice, f"/projects/agent-runs/{rid}/resume",
                          {"idempotency_key": key})
        assert got.status_code == 409, got.text

    async def test_r3_an_assignee_and_an_admin_may_resume(self, w):
        proj = _project(w)
        for user in (w.erin, w.carol_admin):
            task = _task(w, proj, assignee=ERIN)
            rid = await _stalled(w, task)
            got = await _post(w, user, f"/projects/agent-runs/{rid}/resume",
                              {"idempotency_key": _key()})
            assert got.status_code == 200, (user.email, got.text)


@_DB_GATE
class TestResumeAsksTheSameClient:
    """Spec §12.7. Resume asks the SAME agent client to continue. A run whose
    agent connection is revoked or expired takes Close the run only."""

    async def test_r4_a_dead_connection_offers_close_the_run_only(self, w):
        proj = _project(w)
        task = _task(w, proj)
        conn = b._seed_connection(w.p, w.a, ALICE)
        rid = await _stalled(w, task, connection=conn)
        [row] = (await _list(w, w.alice, proj))["rows"]
        assert row["connection_gone"] is False and row["can_resume"] is True
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE agent_connection SET revoked_at = now()"
                           " WHERE id = CAST(:c AS uuid)"), {"c": conn})
        [row] = (await _list(w, w.alice, proj))["rows"]
        assert (row["kind"], row["run_id"]) == ("stalled", rid)
        assert row["connection_gone"] is True and row["can_resume"] is False
        assert (row["action"], row["actions"]) == ("close_run", ["close_run"])
        got = await _post(w, w.alice, f"/projects/agent-runs/{rid}/resume",
                          {"idempotency_key": _key()})
        assert got.status_code == 409, got.text
        assert got.json()["detail"] == agent_runs.RESUME_CONNECTION_GONE
        assert _rows(w.p, "SELECT id FROM pm_agent_run_activities WHERE run_id ="
                          " CAST(:r AS uuid) AND type = 'prompt'", r=rid) == []
        closed = await _post(w, w.alice, f"/projects/agent-runs/{rid}/release")
        assert closed.status_code == 200 and closed.json()["run"]["status"] == "released"

    async def test_r5_resume_sends_no_bell_and_keeps_the_timeline_row(self, w):
        """A note to the agent, not a comment to people (spec §12.7). The task
        has an assignee and the run's member, and neither gets a bell."""
        proj = _project(w)
        task = _task(w, proj, assignee=ERIN)
        rid = await _stalled(w, task)
        bells = len(_rows(w.p, "SELECT id FROM pm_notifications"))
        got = await _post(w, w.alice, f"/projects/agent-runs/{rid}/resume",
                          {"idempotency_key": _key()})
        assert got.status_code == 200, got.text
        assert len(_rows(w.p, "SELECT id FROM pm_notifications")) == bells
        [comment] = _rows(w.p, "SELECT body, created_by FROM pm_activities WHERE task_id ="
                               " CAST(:t AS uuid) AND type = 'comment'", t=task)
        assert comment.body == agent_runs.RESUME_BODY and comment.created_by == ALICE


@_DB_GATE
class TestClose:

    async def test_c1_close_ends_the_run_and_leaves_the_task(self, w):
        proj = _project(w)
        dangling, stalled = _task(w, proj, assignee=ERIN), _task(w, proj)
        stalled_run = await _stalled(w, stalled)
        _move(w, dangling, proj, "done")
        dangling_run = b.run(w.p, w.a, dangling, ALICE, "awaiting")
        before = {t: _task_state(w, t) for t in (dangling, stalled)}
        assert len((await _list(w, w.alice, proj))["rows"]) == 2
        for rid in (dangling_run, stalled_run):
            got = await _post(w, w.alice, f"/projects/agent-runs/{rid}/release")
            assert got.status_code == 200, got.text
            assert got.json()["run"]["status"] == "released"
        assert (await _list(w, w.alice, proj))["rows"] == []
        assert {t: _task_state(w, t) for t in (dangling, stalled)} == before
        lines = _rows(w.p, "SELECT content->>'body' AS body FROM pm_agent_run_activities"
                           " WHERE run_id = CAST(:r AS uuid) AND content->>'system' = 'true'",
                      r=dangling_run)
        assert [r.body for r in lines] == ["Released by Alice Archer/the app"]

    async def test_c2_close_refuses_a_member_without_the_right(self, w):
        proj = _project(w)
        task = _task(w, proj)
        _move(w, task, proj, "done")
        rid = b.run(w.p, w.a, task, ALICE, "in_progress")
        got = await _post(w, w.dave, f"/projects/agent-runs/{rid}/release")
        assert got.status_code == 403, got.text
        [row] = (await _list(w, w.dave, proj))["rows"]
        assert row["can_act"] is False


# ═══════════════════════════════════════════════════════════════════════════
# SW-48: the app lead acts on a teammate's run (agent_coordination.md §3.10.2)
# ═══════════════════════════════════════════════════════════════════════════


def _lead(w: Any, proj: dict, email: str | None) -> None:
    """Name *email* the lead of *proj*, as the RLS-bypassing admin."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_projects SET lead = :e WHERE id = CAST(:p AS uuid)"),
                  {"e": email, "p": proj["id"]})


def _lead_runs(monkeypatch: Any, value: str) -> None:
    """Set ``APP_LEAD_RUNS_ORGS``. The one reader reads it on each call."""
    monkeypatch.setattr(get_settings(), "app_lead_runs_orgs", value)


@_DB_GATE
class TestTheAppLead:
    """SW-48. Dave leads the root, so he leads the subproject too (the walk of
    ``authority.LED_SUBTREE_SQL``). Erin leads another app. Alice is the run's
    member. With ``APP_LEAD_RUNS_ORGS`` on, the lead may Resume and Close, and
    ``can_act`` agrees with the route. Off, nothing changes."""

    def _apps(self, w: Any) -> tuple[dict, dict, dict]:
        root = _project(w)
        sub = _project(w, parent=root)
        other = _project(w)
        _lead(w, root, DAVE)
        _lead(w, other, ERIN)
        return root, sub, other

    async def test_l1_flag_off_the_lead_is_refused_as_today(self, w, monkeypatch):
        _lead_runs(monkeypatch, "")
        root, sub, _ = self._apps(w)
        task = _task(w, sub)
        rid = await _stalled(w, task)
        [row] = (await _list(w, w.dave, root))["rows"]
        assert row["can_act"] is False and row["can_resume"] is False
        got = await _post(w, w.dave, f"/projects/agent-runs/{rid}/resume",
                          {"idempotency_key": _key()})
        assert got.status_code == 403, got.text
        got = await _post(w, w.dave, f"/projects/agent-runs/{rid}/release")
        assert got.status_code == 403, got.text
        # The flag of ANOTHER org does not open org A.
        _lead_runs(monkeypatch, w.b)
        got = await _post(w, w.dave, f"/projects/agent-runs/{rid}/release")
        assert got.status_code == 403, got.text

    async def test_l2_the_lead_of_an_ancestor_resumes_and_closes(self, w, monkeypatch):
        _lead_runs(monkeypatch, w.a)
        root, sub, _ = self._apps(w)
        task = _task(w, sub)
        rid = await _stalled(w, task)
        [row] = (await _list(w, w.dave, root))["rows"]
        assert row["can_act"] is True and row["can_resume"] is True
        got = await _post(w, w.dave, f"/projects/agent-runs/{rid}/resume",
                          {"idempotency_key": _key()})
        assert got.status_code == 200, got.text
        assert got.json()["resumed"] is True
        got = await _post(w, w.dave, f"/projects/agent-runs/{rid}/release")
        assert got.status_code == 200, got.text
        assert got.json()["run"]["status"] == "released"

    async def test_l3_the_lead_of_the_project_itself_closes(self, w, monkeypatch):
        _lead_runs(monkeypatch, "*")
        root, _, _ = self._apps(w)
        task = _task(w, root)
        _move(w, task, root, "done")
        rid = b.run(w.p, w.a, task, ALICE, "in_progress")
        [row] = (await _list(w, w.dave, root))["rows"]
        assert row["can_act"] is True
        got = await _post(w, w.dave, f"/projects/agent-runs/{rid}/release")
        assert got.status_code == 200, got.text

    async def test_l4_a_lead_of_another_app_and_a_plain_member_are_refused(
        self, w, monkeypatch,
    ):
        _lead_runs(monkeypatch, w.a)
        root, sub, _ = self._apps(w)
        task = _task(w, sub)
        rid = await _stalled(w, task)
        # Erin leads another app, and that gives her nothing here.
        [row] = (await _list(w, w.erin, root))["rows"]
        assert row["can_act"] is False
        for path, body in ((f"/projects/agent-runs/{rid}/resume", {"idempotency_key": _key()}),
                           (f"/projects/agent-runs/{rid}/release", None)):
            got = await _post(w, w.erin, path, body)
            assert got.status_code == 403, (path, got.text)
        # A plain member: Dave once the lead of the root is cleared.
        _lead(w, root, None)
        [row] = (await _list(w, w.dave, root))["rows"]
        assert row["can_act"] is False
        got = await _post(w, w.dave, f"/projects/agent-runs/{rid}/release")
        assert got.status_code == 403, got.text
        # The lead of a SUBPROJECT does not lead its parent's tasks.
        _lead(w, sub, None)
        parent_task = _task(w, root)
        _move(w, parent_task, root, "done")
        parent_run = b.run(w.p, w.a, parent_task, ALICE, "in_progress")
        _lead(w, sub, DAVE)
        got = await _post(w, w.dave, f"/projects/agent-runs/{parent_run}/release")
        assert got.status_code == 403, got.text

    async def test_l5_a_lead_in_organization_b_gets_nothing_of_a(self, w, monkeypatch):
        _lead_runs(monkeypatch, "*")
        root, sub, _ = self._apps(w)
        task = _task(w, sub)
        rid = await _stalled(w, task)
        b_app = _project(w, org=w.b, owner=BOB)
        _lead(w, b_app, BOB)
        # Bob's address as the lead of org A's root is not a member of org A,
        # and his session binds org B, so RLS hides the run.
        _lead(w, root, BOB)
        for path, body in ((f"/projects/agent-runs/{rid}/resume", {"idempotency_key": _key()}),
                           (f"/projects/agent-runs/{rid}/release", None)):
            got = await _post(w, w.bob, path, body)
            assert got.status_code == 404, (path, got.text)
        assert (await _list(w, w.bob))["rows"] == []


# ═══════════════════════════════════════════════════════════════════════════
# WS-MCP SW-44 — the kind `no_lead`: an app project with open work and no lead
# ═══════════════════════════════════════════════════════════════════════════


class TestTheAppRootsFlag:
    """``APP_OWNER_ROOT_ORGS``: the one reader, hermetic."""

    ROOT = "11111111-2222-4333-8444-555555555555"
    OTHER = "66666666-7777-4888-9999-aaaaaaaaaaaa"

    def test_empty_names_no_root(self, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "app_owner_root_orgs", "")
        assert needs_attention.app_roots_of("org-a") == ()

    def test_a_pair_names_the_root_of_its_org_only(self, monkeypatch) -> None:
        monkeypatch.setattr(
            get_settings(), "app_owner_root_orgs",
            f" ORG-A = {self.ROOT} ,org-b={self.OTHER},org-a={self.OTHER},org-a={self.ROOT}")
        assert needs_attention.app_roots_of("org-a") == (self.ROOT, self.OTHER)
        assert needs_attention.app_roots_of("org-b") == (self.OTHER,)
        assert needs_attention.app_roots_of("org-c") == ()
        assert needs_attention.app_roots_of(None) == ()

    def test_a_bad_pair_names_nothing(self, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "app_owner_root_orgs",
                            f"org-a,org-a=not-a-uuid,*={self.ROOT},={self.ROOT}")
        assert needs_attention.app_roots_of("org-a") == ()
        assert needs_attention.app_roots_of("*") == (self.ROOT,)

    def test_the_kind_joins_the_rules_that_exist(self) -> None:
        """No second copy: the lead test is ``authority.no_lead_sql`` and the
        open work is Load's open-work predicate."""
        from gateway.routes.projects import authority
        from gateway.routes.projects.analytics import load_open_where

        vis = SimpleNamespace(unrestricted=True, agent=None, params={},
                              project_clause=lambda column="id": f"{column} IN (VISIBLE)")
        sql = needs_attention.no_lead_kind_sql("TRUE", vis)
        assert authority.no_lead_sql("p") in sql
        assert load_open_where("TRUE", vis) in sql
        assert "p.id IN (VISIBLE)" in sql
        assert needs_attention.KINDS[-1] == "no_lead"
        assert needs_attention.ACTIONS["no_lead"] == ("open_project",)


APP_ADMIN = "sw44-admin@attention.test"


def _set(w: Any, proj: dict, **values: Any) -> None:
    """Write columns of one project as the admin role (the fixture's seed)."""
    with w.p.admin_engine.begin() as c:
        for column, value in values.items():
            c.execute(text(f"UPDATE pm_projects SET {column} = :v WHERE id = CAST(:p AS uuid)"),
                      {"v": value, "p": proj["id"]})


@pytest.fixture
def apps(w, monkeypatch):
    """An app root that ALICE leads, with one app project under it that has
    no lead and two open tasks (one in a sub-project). The flag names the
    root for org A."""
    from acb_auth import UserContext, UserRole, build_access

    root = _project(w)
    _set(w, root, name="Metorite Application", lead=ALICE)
    app = _project(w, parent=root)
    _set(w, app, name="CRM")
    sub = _project(w, parent=app)
    _set(w, sub, name="CRM import")
    _task(w, app)
    _task(w, sub)
    _task(w, app, category="done")
    monkeypatch.setattr(get_settings(), "app_owner_root_orgs", f"{w.a}={root['id']}")
    with w.p.admin_engine.begin() as c:
        _name(c, w.a, APP_ADMIN, "Pat Admin")
    admin = UserContext(
        email=APP_ADMIN, role=UserRole.EMPLOYEE, organization_id=w.a,
        access=build_access(["feature:projects", "data:org:read", "projects:settings:write"]))
    return SimpleNamespace(root=root, app=app, sub=sub, admin=admin)


def _no_lead(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in body["rows"] if r["kind"] == "no_lead"]


@_DB_GATE
class TestTheAppProjectWithNoLead:

    async def test_l1_an_app_project_with_open_tasks_and_no_lead_shows_the_row(self, w, apps):
        for scope in (None, apps.root, apps.app):
            body = await _list(w, w.alice, scope)
            [row] = _no_lead(body)
            assert (row["project_id"], row["project_name"], row["title"]) == (
                apps.app["id"], "CRM", "CRM")
            assert row["open_tasks"] == 2
            assert row["task_id"] is None and row["run_id"] is None
            assert (row["action"], row["actions"]) == ("open_project", ["open_project"])
            assert row["can_act"] is True and row["yours"] is False
            assert body["counts"]["no_lead"] == 1
            assert body["total"] == sum(body["counts"].values())
        # The row is no member's own work, so `mine` never lists it.
        mine = await _list(w, w.alice, apps.root, mine=True)
        assert _no_lead(mine) == [] and mine["counts"]["no_lead"] == 0

    async def test_l2_a_project_with_a_lead_gives_no_row(self, w, apps):
        _set(w, apps.app, lead=DAVE)
        assert _no_lead(await _list(w, w.alice, apps.root)) == []
        # A blank lead names nobody, as `authority.py` reads it.
        _set(w, apps.app, lead="   ")
        assert len(_no_lead(await _list(w, w.alice, apps.root))) == 1

    async def test_l3_a_project_with_no_open_task_gives_no_row(self, w, apps):
        empty = _project(w, parent=apps.root)
        closed = _project(w, parent=apps.root)
        _task(w, closed, category="done")
        archived = _task(w, closed)
        _archive(w, archived)
        rows = _no_lead(await _list(w, w.alice, apps.root))
        assert [r["project_id"] for r in rows] == [apps.app["id"]]
        assert _no_lead(await _list(w, w.alice, empty)) == []

    async def test_l4_a_project_outside_the_app_root_gives_no_row(self, w, apps):
        """The sub-project of an app is not an app, and a project beside the
        root is not one either. An archived app project is out too."""
        beside = _project(w)
        _task(w, beside)
        gone = _project(w, parent=apps.root)
        _task(w, gone)
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_projects SET archived_at = now()"
                           " WHERE id = CAST(:p AS uuid)"), {"p": gone["id"]})
        body = await _list(w, w.alice)
        assert [r["project_id"] for r in _no_lead(body)] == [apps.app["id"]]
        assert _no_lead(await _list(w, w.alice, beside)) == []

    async def test_l5_only_a_member_who_may_write_a_grant_gets_the_row(self, w, apps):
        """ALICE leads the root and a Projects admin holds the setting, so both
        may set the lead. DAVE sees every project and may not."""
        assert len(_no_lead(await _list(w, w.alice, apps.root))) == 1
        assert len(_no_lead(await _list(w, apps.admin, apps.root))) == 1
        for user in (w.dave, w.erin):
            body = await _list(w, user, apps.root)
            assert _no_lead(body) == [] and body["counts"]["no_lead"] == 0
        # A lead of the app project's own sub-project leads below it, not above.
        _set(w, apps.sub, lead=ERIN)
        assert _no_lead(await _list(w, w.erin, apps.root)) == []

    async def test_l6_another_org_sees_nothing(self, w, apps, monkeypatch):
        assert (await _list(w, w.bob))["rows"] == []
        status, _ = await _get(w, w.bob, apps.root)
        assert status == 404
        # A pair of org B that names org A's root reads nothing for B.
        monkeypatch.setattr(get_settings(), "app_owner_root_orgs", f"{w.b}={apps.root['id']}")
        assert _no_lead(await _list(w, w.bob)) == []
        # And then org A has no root of its own.
        assert _no_lead(await _list(w, w.alice)) == []

    async def test_l7_a_hidden_app_project_gives_no_row(self, w, apps):
        """MALLORY leads the root, so she may write a grant on the app, but no
        grant lets her see it. The row stays hidden (D12).

        MALLORY is also the assignee of one open task in the app. The task
        clause lets an assignee see her task, so only the project clause
        keeps the hidden project's name out of her row."""
        _set(w, apps.root, lead=MALLORY)
        _task(w, apps.app, assignee=MALLORY, title="Fix the hidden import")
        assert _no_lead(await _list(w, w.mallory)) == []
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_project_grants (organization_id, project_id, subject,"
                " created_by) VALUES (:o, :p, :s, :e)"),
                {"o": w.a, "p": apps.root["id"], "s": MALLORY, "e": ALICE})
        [row] = _no_lead(await _list(w, w.mallory))
        assert row["project_id"] == apps.app["id"]

    async def test_l8_an_empty_or_bad_setting_gives_no_row(self, w, apps, monkeypatch):
        for value in ("", f"{w.a}", f"{w.a}=not-a-uuid", f"*={apps.root['id']}"):
            monkeypatch.setattr(get_settings(), "app_owner_root_orgs", value)
            body = await _list(w, w.alice, apps.root)
            assert _no_lead(body) == [] and body["counts"]["no_lead"] == 0, value

    async def test_l9_the_read_writes_nothing(self, w, apps):
        before = _snapshot(w)
        leads = _rows(w.p, "SELECT id, lead FROM pm_projects ORDER BY id")
        for user in (w.alice, apps.admin, w.dave):
            await _list(w, user, apps.root)
        assert _snapshot(w) == before
        assert _rows(w.p, "SELECT id, lead FROM pm_projects ORDER BY id") == leads


# ═══════════════════════════════════════════════════════════════════════════
# EOS-5 (task 5465, agent_coordination.md §3.3): an early quiet blocking run
# ═══════════════════════════════════════════════════════════════════════════

QUIET_35 = 35 * 60


class TestTheQuietBlockingShape:
    """Hermetic. The list reads the one rule that the sweep reads."""

    def test_the_stalled_kind_reads_the_one_rule(self) -> None:
        quiet = needs_attention.quiet_blocking_sql("TRUE", _Vis(), skip_paused=False)
        rule = filters.quiet_blocking_clause(
            skip_paused=False, task_status="s",
            blocked_where=needs_attention.task_visibility_clause(_Vis(), "bt"),
            only_in_lease=False)
        assert rule in quiet
        # The list keeps a run after its lease. The bell of the sweep does not.
        assert filters.holder_free_sql("r") not in quiet
        assert filters.holder_free_sql("r") in filters.quiet_blocking_clause(skip_paused=False)
        assert filters.open_recovery_sql("s3", "r") in quiet
        whole = needs_attention.stalled_kind_sql("TRUE", _Vis(), blocks=True, skip_paused=False)
        assert quiet in whole and "k.blocks_open DESC" in whole
        # The sort comes before the cap.
        assert whole.index("k.blocks_open DESC") < whole.index("LIMIT :cap")
        off = needs_attention.stalled_kind_sql("TRUE", _Vis(), blocks=False, skip_paused=False)
        assert off == needs_attention._capped(needs_attention.stalled_sql("TRUE", _Vis()))
        assert "blocks_open" not in off

    async def test_the_chat_read_names_a_quiet_blocking_row(self, monkeypatch):
        import skill_projects

        from tests.unit._projects_agent_fakes import fake_gateway

        row = {**_chat_rows()[0], "reason": "quiet_blocking", "blocks_open": 2,
               "action": "close_run"}
        fake_gateway(monkeypatch, {"rows": [row], "counts": {"stalled": 1}, "total": 1,
                                   "listed": 1})
        out = await skill_projects.needs_attention()
        assert "it blocks 2 open tasks, and no recovery record exists yet" in out
        assert "next: Close the run" in out


def _nudge_on(w: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(get_settings(), "agent_blocker_nudge_orgs", w.a)


@_DB_GATE
class TestTheQuietBlockingRow:
    """R8. The mutations: Q1 no union of the quiet rows, Q2 no sort by
    ``blocks_open`` (or the sort after the cap), Q3 no visibility on the
    counted tasks, Q4 a quiet row offers Resume, Q5 no flag check, Q6 the
    list keeps ``only_in_lease`` (a gap after the lease or a revoke), Q7 no
    ``NOT EXISTS`` of the recovery record (two rows), Q8 ``needs_attention``
    passes ``skip_paused=False``."""

    async def test_q1_flag_on_lists_the_quiet_run_sorted_by_what_it_blocks(
            self, w, monkeypatch):
        proj = _project(w)
        old_task = _task(w, proj)
        old_run = await _stalled(w, old_task)  # quiet for 3 hours, blocks nothing
        quiet_task = _task(w, proj)
        for _ in range(2):
            _link(w, quiet_task, _task(w, proj))
        quiet_run = _insert_run(w, quiet_task, idle_s=QUIET_35, member=ALICE)
        # Flag off: the list and the wire are as before.
        off = await _list(w, w.alice, proj)
        assert [(r["kind"], r["run_id"]) for r in off["rows"] if r["kind"] == "stalled"] == [
            ("stalled", old_run)]
        assert all("blocks_open" not in r for r in off["rows"])
        _nudge_on(w, monkeypatch)
        body = await _list(w, w.alice, proj)
        stalled = [r for r in body["rows"] if r["kind"] == "stalled"]
        assert [r["run_id"] for r in stalled] == [quiet_run, old_run]
        first, second = stalled
        assert (first["reason"], first["blocks_open"]) == ("quiet_blocking", 2)
        assert (first["action"], first["actions"]) == ("close_run", ["close_run"])
        assert first["can_resume"] is False and first["can_act"] is True
        assert first["yours"] is True and first["owner"] == ALICE
        assert (second["reason"], second["blocks_open"]) == ("agent_quiet", 0)
        assert second["actions"] == ["resume", "close_run"]
        assert body["counts"]["stalled"] == 2
        assert all("blocks_open" in r for r in body["rows"])

    async def test_q2_the_sort_comes_before_the_cap(self, w, monkeypatch):
        proj = _project(w)
        await _stalled(w, _task(w, proj))
        quiet_task = _task(w, proj)
        _link(w, quiet_task, _task(w, proj))
        quiet_run = _insert_run(w, quiet_task, idle_s=QUIET_35, member=ALICE)
        _nudge_on(w, monkeypatch)
        monkeypatch.setattr(needs_attention, "MAX_PER_KIND", 1)
        body = await _list(w, w.alice, proj)
        stalled = [r for r in body["rows"] if r["kind"] == "stalled"]
        assert [r["run_id"] for r in stalled] == [quiet_run]
        assert body["counts"]["stalled"] == 2 and body["capped"] is True

    async def test_q3_the_count_holds_only_tasks_the_reader_can_open(self, w, monkeypatch):
        granted = _project(w, grant=MALLORY)
        hidden = _project(w)
        quiet_task = _task(w, granted)
        _link(w, quiet_task, _task(w, granted))
        _link(w, quiet_task, _task(w, hidden))
        _insert_run(w, quiet_task, idle_s=QUIET_35, member=ALICE)
        only_hidden = _task(w, granted)
        _link(w, only_hidden, _task(w, hidden))
        _insert_run(w, only_hidden, idle_s=QUIET_35, member=ALICE)
        _nudge_on(w, monkeypatch)
        hers = [r for r in (await _list(w, w.mallory, granted))["rows"]
                if r["kind"] == "stalled"]
        assert [(r["task_id"], r["blocks_open"]) for r in hers] == [(quiet_task, 1)]
        alice = {r["task_id"]: r["blocks_open"]
                 for r in (await _list(w, w.alice))["rows"] if r["kind"] == "stalled"}
        assert alice == {quiet_task: 2, only_hidden: 1}

    async def test_q4_the_offered_act_works_and_resume_is_not_offered(self, w, monkeypatch):
        """Resume refuses a run with no recovery record, so the row does not
        offer it. Close the run takes the row, and the row leaves the list."""
        proj = _project(w)
        quiet_task = _task(w, proj)
        _link(w, quiet_task, _task(w, proj))
        rid = _insert_run(w, quiet_task, idle_s=QUIET_35, member=ALICE)
        _nudge_on(w, monkeypatch)
        [row] = [r for r in (await _list(w, w.alice, proj))["rows"] if r["kind"] == "stalled"]
        assert "resume" not in row["actions"]
        refused = await _post(w, w.alice, f"/projects/agent-runs/{rid}/resume",
                              {"idempotency_key": _key()})
        assert refused.status_code == 409, refused.text
        closed = await _post(w, w.alice, f"/projects/agent-runs/{rid}/release")
        assert closed.status_code == 200, closed.text
        assert [r for r in (await _list(w, w.alice, proj))["rows"]
                if r["kind"] == "stalled"] == []

    async def test_q5_the_read_writes_nothing_and_a_waiting_run_gives_no_row(
            self, w, monkeypatch):
        proj = _project(w)
        quiet_task, waiting_task = _task(w, proj), _task(w, proj)
        _link(w, quiet_task, _task(w, proj))
        _link(w, waiting_task, _task(w, proj))
        _insert_run(w, quiet_task, idle_s=QUIET_35, member=ALICE)
        waiting = _insert_run(w, waiting_task, idle_s=QUIET_35, member=ALICE)
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_agent_runs SET waiting_on = 'ci',"
                           " waiting_until = now() + interval '1 hour'"
                           " WHERE id = CAST(:r AS uuid)"), {"r": waiting})
        _nudge_on(w, monkeypatch)
        before = _snapshot(w)
        for user in (w.alice, w.erin, w.dave):
            body = await _list(w, user, proj)
            assert [r["task_id"] for r in body["rows"] if r["kind"] == "stalled"] == [
                quiet_task]
        assert _snapshot(w) == before

    async def test_q6_no_gap_from_the_lease_end_to_the_recovery_record(
            self, w, monkeypatch):
        """The clock moves: 35 quiet minutes, the lease end, the first miss,
        then the second miss. One stalled row of the run at each step."""
        proj = _project(w)
        quiet_task = _task(w, proj)
        _link(w, quiet_task, _task(w, proj))
        rid = _insert_run(w, quiet_task, idle_s=QUIET_35, member=ALICE)
        _nudge_on(w, monkeypatch)

        async def rows() -> list[tuple[str, str, list[str]]]:
            body = await _list(w, w.alice, proj)
            got = [(r["run_id"], r["reason"], r["actions"])
                   for r in body["rows"] if r["kind"] == "stalled"]
            assert body["counts"]["stalled"] == len(got)
            return got

        quiet = [(rid, "quiet_blocking", ["close_run"])]
        assert await rows() == quiet
        _age_run(w, rid, LEASE + 300)
        assert await rows() == quiet  # past the lease, before any tick
        assert (await _sweep_org(w)).nudged == 1
        assert await rows() == quiet  # the first miss: no recovery record yet
        _age_strand(w, rid, LEASE + 60)
        assert (await _sweep_org(w)).recovered == 1
        assert await rows() == [(rid, "agent_quiet", ["resume", "close_run"])]

    async def test_q6_a_revoked_connection_keeps_the_row_and_close_takes_it(
            self, w, monkeypatch):
        proj = _project(w)
        quiet_task = _task(w, proj)
        _link(w, quiet_task, _task(w, proj))
        conn = b._seed_connection(w.p, w.a, ALICE)
        rid = _insert_run(w, quiet_task, idle_s=QUIET_35, member=ALICE, connection=conn)
        _nudge_on(w, monkeypatch)
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE agent_connection SET revoked_at = now()"
                           " WHERE id = CAST(:i AS uuid)"), {"i": conn})
        for ticked in (False, True):
            if ticked:
                assert (await _sweep_org(w)).nudged == 1  # the first miss
            [row] = [r for r in (await _list(w, w.alice, proj))["rows"]
                     if r["kind"] == "stalled"]
            assert (row["run_id"], row["reason"]) == (rid, "quiet_blocking")
            assert row["connection_gone"] is True and row["can_resume"] is False
            assert row["actions"] == ["close_run"]
        closed = await _post(w, w.alice, f"/projects/agent-runs/{rid}/release")
        assert closed.status_code == 200, closed.text
        assert [r for r in (await _list(w, w.alice, proj))["rows"]
                if r["kind"] == "stalled"] == []

    async def test_q7_a_run_past_its_lease_takes_close_the_run(self, w, monkeypatch):
        proj = _project(w)
        quiet_task = _task(w, proj)
        _link(w, quiet_task, _task(w, proj))
        rid = _insert_run(w, quiet_task, idle_s=LEASE + 300, member=ALICE)
        _nudge_on(w, monkeypatch)
        [row] = [r for r in (await _list(w, w.alice, proj))["rows"] if r["kind"] == "stalled"]
        assert row["actions"] == ["close_run"]
        closed = await _post(w, w.alice, f"/projects/agent-runs/{rid}/release")
        assert closed.status_code == 200, closed.text
        assert [r for r in (await _list(w, w.alice, proj))["rows"]
                if r["kind"] == "stalled"] == []

    async def test_q8_a_paused_run_is_not_listed(self, w, monkeypatch):
        """LIMIT-1b on for the org: a run whose machine reported a limit is
        not listed. The flag off is the positive control."""
        proj = _project(w)
        quiet_task = _task(w, proj)
        _link(w, quiet_task, _task(w, proj))
        conn = b._seed_connection(w.p, w.a, ALICE)
        rid = _insert_run(w, quiet_task, idle_s=QUIET_35, member=ALICE, connection=conn)
        limit = {"kind": "subscription", "since": None, "resets_at": None,
                 "account_masked": None, "lanes": ["Lane-1"]}
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_agent_runs SET agent_host = 'VJ PC',"
                           " agent_label = 'lane-1' WHERE id = CAST(:r AS uuid)"), {"r": rid})
            c.execute(text("DELETE FROM agent_box_health"))
            c.execute(text(
                "INSERT INTO agent_box_health (organization_id, connection_id, member_email,"
                " host_label, limits, limits_at) VALUES (CAST(:o AS uuid), CAST(:c AS uuid),"
                " :m, 'vj pc', CAST(:l AS jsonb), now())"),
                {"o": w.a, "c": conn, "m": ALICE, "l": json.dumps([limit])})
        _nudge_on(w, monkeypatch)

        async def listed() -> list[str]:
            return [r["run_id"] for r in (await _list(w, w.alice, proj))["rows"]
                    if r["kind"] == "stalled"]

        try:
            monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", w.a)
            assert await listed() == []
            monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "")
            assert await listed() == [rid]
        finally:
            with w.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM agent_box_health"))


# ═══════════════════════════════════════════════════════════════════════════
# SW-62 items 1 to 3: the digest row (task 5789)
# ═══════════════════════════════════════════════════════════════════════════


class TestTheDigestShape:

    def test_the_row_folds_the_runs_and_groups_the_epic_holds(self) -> None:
        from datetime import UTC, datetime

        clock = datetime(2026, 12, 10, 12, tzinfo=UTC)
        opened = datetime(2026, 12, 10, 10, tzinfo=UTC)

        def hit(n: int, *, epic: bool, yours: bool = False) -> Any:
            return SimpleNamespace(
                digest_id=_RUN, opened_at=opened, rolled_up_at=None,
                task_id=_TASK, task_number=n, title=f"T{n}", project_id=_TASK,
                parent_task_id=None, archived_at=None, project_name="Ops",
                category="todo", run_id=_RUN, run_status="in_progress",
                client_via=None, owner="a@x.io", owner_name=None, reason="agent_quiet",
                since=opened, epic_hold=epic, yours=yours)

        assert needs_attention.digest_row([], clock) is None
        row = needs_attention.digest_row(
            [hit(1, epic=False), hit(2, epic=True, yours=True), hit(3, epic=False)], clock)
        assert row is not None
        assert (row["kind"], row["title"], row["run_count"]) == (
            "digest", "3 runs have no live session", 3)
        assert [r["task_number"] for r in row["runs"]] == [1, 3]
        assert [r["task_number"] for r in row["epic_holds"]] == [2]
        assert row["task_id"] is None and row["can_act"] is True and row["yours"] is True
        assert row["age_hours"] == 2.0 and row["rolled_up"] is False
        assert needs_attention.digest_title(1) == "1 run has no live session"
        assert needs_attention.KINDS[0] == "digest"

    async def test_the_chat_read_prints_one_digest_row(self, monkeypatch):
        import skill_projects

        from tests.unit._projects_agent_fakes import fake_gateway

        run = {"run_id": _RUN, "task_id": _TASK, "task_number": 4, "title": "Ship\nnow"}
        row = {"kind": "digest", "task_id": None, "run_count": 2, "runs": [run],
               "epic_holds": [{**run, "task_number": 5}], "action": "close_run",
               "can_act": True, "yours": False}
        fake_gateway(monkeypatch, {"rows": [row], "counts": {"digest": 1}, "total": 1,
                                   "listed": 1})
        out = await skill_projects.needs_attention()
        assert "- 2 agent runs that no live session holds" in out
        assert "#4 «Ship" in out and "#5" in out and "holds an epic" in out
        assert f"run_id: {_RUN}" in out and "\nnow" not in out
        assert "One row lists agent runs that no live session holds." in out


def _digest_of(w: Any, runs: list[str]) -> None:
    """The open digest of org A, as the REAL sweep writes it."""
    with w.p.admin_engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM pm_agent_run_strands"
                              " WHERE reason = 'digest' AND cleared_at IS NULL")).scalar() == 1
        held = c.execute(text("SELECT evidence FROM pm_agent_run_strands"
                              " WHERE reason = 'digest' AND cleared_at IS NULL")).scalar()
    assert sorted(e["run_id"] for e in held["runs"]) == sorted(runs)


async def _backlog(w: Any, tasks: list[str], member: str = ALICE) -> list[str]:
    runs = [_insert_run(w, t, member=member, idle_s=3 * 3600) for t in tasks]
    result = await _sweep_org(w)
    assert result.digested == len(runs) and result.nudged == 0
    _digest_of(w, runs)
    return runs


def _digest_rows(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in body["rows"] if r["kind"] == "digest"]


def _restricted_admin(email: str, org: str) -> Any:
    """An admin of Release who sees only what a grant shows them."""
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:projects", "admin:members:manage"]))


@_DB_GATE
class TestTheDigestRow:

    async def test_d1_one_row_lists_the_runs_and_groups_the_epic_holds(self, w):
        proj = _project(w)
        tasks = [_task(w, proj, title=f"Slice {i} {uuid.uuid4().hex[:6]}") for i in range(7)]
        child = _task(w, proj)
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_tasks SET parent_task_id = CAST(:p AS uuid)"
                           " WHERE id = CAST(:c AS uuid)"), {"p": tasks[0], "c": child})
        runs = await _backlog(w, tasks)
        body = await _list(w, w.alice)
        [row] = _digest_rows(body)
        assert body["rows"][0] is not None and body["rows"][0]["kind"] == "digest"
        assert row["title"] == "7 runs have no live session" and row["run_count"] == 7
        assert [r["run_id"] for r in row["epic_holds"]] == [runs[0]]
        assert sorted(r["run_id"] for r in row["runs"]) == sorted(runs[1:])
        assert row["can_act"] is True and row["yours"] is True
        assert row["runs"][0]["owner_name"] == "Alice Archer"
        assert body["counts"]["digest"] == 1 and body["counts"]["stalled"] == 0
        # One lease later the digest rolls up, and it is still one row.
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_agent_run_strands SET nudged_at = nudged_at"
                           " - make_interval(secs => :s) WHERE reason = 'digest'"),
                      {"s": LEASE + 60})
        assert (await _sweep_org(w)).rolled_up == 1
        later = await _list(w, w.alice)
        [rolled] = _digest_rows(later)
        assert rolled["rolled_up"] is True and rolled["run_count"] == 7
        assert [r for r in later["rows"] if r["kind"] == "stalled"] == []

    async def test_d2_a_reader_who_may_end_no_run_gets_no_row(self, w):
        """DAVE sees every task, and he is neither the member, an assignee
        nor an admin of Release. ERIN is an assignee of one task, so her row
        holds that one run. The admin gets all of them."""
        proj = _project(w)
        tasks = [_task(w, proj) for _ in range(5)]
        tasks.append(_task(w, proj, assignee=ERIN))
        runs = await _backlog(w, tasks)
        assert _digest_rows(await _list(w, w.dave)) == []
        [erin] = _digest_rows(await _list(w, w.erin))
        assert erin["run_count"] == 1 and erin["runs"][0]["run_id"] == runs[-1]
        assert erin["yours"] is False and erin["title"] == "1 run has no live session"
        [admin] = _digest_rows(await _list(w, w.carol_admin))
        assert admin["run_count"] == 6 and admin["yours"] is False
        # `mine` keeps the caller's own runs only: the admin owns none.
        assert _digest_rows(await _list(w, w.carol_admin, mine=True)) == []
        [own] = _digest_rows(await _list(w, w.alice, mine=True))
        assert own["run_count"] == 6

    async def test_d3_a_restricted_admin_sees_only_the_runs_of_tasks_they_can_open(self, w):
        rita = f"sw62-rita-{uuid.uuid4().hex[:8]}@attention.test"
        with w.p.admin_engine.begin() as c:
            _name(c, w.a, rita, "Rita Reader")
        granted = _project(w, grant=rita)
        hidden = _project(w)
        seen = [_task(w, granted) for _ in range(3)]
        unseen = [_task(w, hidden) for _ in range(4)]
        runs = await _backlog(w, seen + unseen)
        admin = _restricted_admin(rita, w.a)
        [row] = _digest_rows(await _list(w, admin))
        listed = sorted(r["run_id"] for r in row["runs"] + row["epic_holds"])
        assert listed == sorted(runs[:3]) and row["run_count"] == 3
        assert all(r["project_id"] == granted["id"] for r in row["runs"])
        # A project scope keeps the runs inside it.
        [scoped] = _digest_rows(await _list(w, w.alice, granted))
        assert scoped["run_count"] == 3
        # Org B sees nothing of A's digest.
        assert _digest_rows(await _list(w, w.bob)) == []

    async def test_d4_a_run_that_a_session_takes_again_leaves_the_row_at_once(self, w):
        proj = _project(w)
        tasks = [_task(w, proj) for _ in range(6)]
        runs = await _backlog(w, tasks)
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_agent_runs SET last_activity_at = now(),"
                           " last_agent_activity_at = now() WHERE id = CAST(:r AS uuid)"),
                      {"r": runs[0]})
            c.execute(text("UPDATE pm_agent_runs SET status = 'released', ended_at = now()"
                           " WHERE id = CAST(:r AS uuid)"), {"r": runs[1]})
        _move(w, tasks[2], proj, "done")
        # Before any tick: the read applies the fit itself.
        [row] = _digest_rows(await _list(w, w.alice))
        assert sorted(r["run_id"] for r in row["runs"]) == sorted(runs[3:])
        assert row["run_count"] == 3

    async def test_d5_a_run_in_the_digest_is_never_a_second_row(self, w, monkeypatch):
        """EOS-5 on: a quiet run that blocks open work and that the digest
        holds shows in the digest row only."""
        _nudge_on(w, monkeypatch)
        proj = _project(w)
        tasks = [_task(w, proj) for _ in range(6)]
        blocked = _task(w, proj)
        _link(w, tasks[0], blocked)
        runs = await _backlog(w, tasks)
        body = await _list(w, w.alice)
        assert [r for r in body["rows"] if r["kind"] == "stalled"] == []
        [row] = _digest_rows(body)
        assert runs[0] in [r["run_id"] for r in row["runs"]]

    async def test_d6_the_read_writes_nothing(self, w):
        proj = _project(w)
        await _backlog(w, [_task(w, proj) for _ in range(6)])
        before = _rows(w.p, "SELECT * FROM pm_agent_run_strands ORDER BY id")
        await _list(w, w.alice)
        await _list(w, w.carol_admin)
        assert _rows(w.p, "SELECT * FROM pm_agent_run_strands ORDER BY id") == before
