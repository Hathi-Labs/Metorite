"""WS-MCP SW-119 — where the work is, on the map read and on ``get_task`` (R8).

``GET /projects/agents/overview?shape=map`` gives each listed run the SW-71
system stages of its task (``stages``, the current ``stage`` and the flag
``waiting_on_person``), and so does ``GET /projects/tasks/{id}``. ONE pure
function reads the stages
(``work_stage.work_stage``, pinned by ``test_work_stage.py``). This file proves
that the two reads fill the fields from a real database.

**R8**, a real Postgres, through the real ``/projects`` router as the
non-privileged role (FORCE RLS). The world: one task for each state that a
record on main can give, in org A. Org B has a task with a merged pull
request of the same URL, and it never reaches org A.

R7, the mutations:

* **W1** ``agents_overview`` drops ``attach_map_stages`` -> the map test.
* **W2** ``get_task`` drops ``attach_work_stage`` -> the get_task test.
* **W3** ``_REFS_SQL`` drops the org arm and RLS is off -> the org B test
  (RLS alone still holds it, so this mutation needs RLS off to show).
* **W4** ``_RUNS_SQL`` drops the open-ask subselect -> the ``since`` of the
  person wait reads the run's last event, and the person test fails.
* **W5** ``_CHILDREN_SQL`` takes one ``LIMIT`` over the whole read again ->
  the child cap test.

Run it on a private database::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://... \\
      uv run pytest tests/unit/test_work_stage_r8.py -v -rs

Set ``SW119_SAMPLE`` to a file path to write the answers as a JSON sample.
"""

from __future__ import annotations

import json
import os
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ADMIN_A = "sw119-admin@a-stage.test"
OWNER_A = "sw119-owner@a-stage.test"
MEMBER_A = "sw119-member@a-stage.test"
ADMIN_B = "sw119-admin@b-stage.test"
VIA = "mcp:acme:stage-agent"
MAP = "/projects/agents/overview?shape=map"
CI_LINK = "https://github.com/acme/widgets/actions/runs/11"
MQ_LINK = "https://ci.example.test/queue/12"
FAIL_LINK = "https://github.com/acme/widgets/actions/runs/13"
HIDDEN_LINK = "https://github.com/acme/widgets/actions/runs/14"
MEMBER_PR = "https://github.com/acme/widgets/pull/106"
SUMMARY = MAP + "&detail=summary"


def _settings() -> Any:
    from acb_common import get_settings

    return get_settings()


def _child(p: Any, parent: str, *, label: str | None = None, job_kind: str | None = None,
           status: str = "in_progress", link: str | None = None) -> str:
    """One child of *parent*, in the shape of ``agent_runs._INSERT_CHILD_SQL``."""
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_agent_runs (organization_id, task_id, app, kind, parent_run_id,"
            " member_email, client_via, status, started_by, started_at, last_activity_at,"
            " last_agent_activity_at, ended_at, agent_label, job_kind, external_link)"
            " SELECT organization_id, NULL, NULL, 'child', id, member_email, client_via,"
            "        :s, client_via, now() - interval '2 minutes', now(), now(),"
            "        CASE WHEN :s IN ('completed', 'failed') THEN now() END,"
            "        CAST(:l AS text), CAST(:k AS text), CAST(:x AS text)"
            "   FROM pm_agent_runs WHERE id = CAST(:p AS uuid) RETURNING id"),
            {"p": parent, "l": label, "k": job_kind, "s": status, "x": link}).scalar())


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    ns = SimpleNamespace(p=p)
    ns.admin_a = b._principal(ADMIN_A, p.org_a)
    ns.member_a = b._principal(MEMBER_A, p.org_a, unrestricted=False)
    for email in (ADMIN_A, OWNER_A, MEMBER_A):
        b.member(p, p.org_a, email)
    b.member(p, p.org_b, ADMIN_B)
    return ns


def _seed(w: Any) -> None:
    p, org = w.p, w.p.org_a
    b.clear(p)
    proj = b.project(p, org, OWNER_A, grant="org")
    hidden = b.project(p, org, OWNER_A)  # no grant: the member cannot see it
    w.tasks = {}

    def task(name: str, project: dict[str, Any] = proj) -> tuple[str, str]:
        tid = b.task(p, org, OWNER_A, project, title=f"SW-119 {name}")
        rid = b.run(p, org, tid, OWNER_A, "in_progress", via=VIA)
        w.tasks[name] = tid
        return tid, rid

    task("building")
    _, rid = task("verifying")
    _child(p, rid, label="verifier (Sonnet)")
    tid, _ = task("pr_open")
    b.ref(p, org, tid, 101, "open")
    tid, rid = task("ci")
    b.ref(p, org, tid, 102, "open")
    _child(p, rid, job_kind="github_action", link=CI_LINK)
    tid, rid = task("merge_queue")
    b.ref(p, org, tid, 103, "open")
    _child(p, rid, job_kind="github_action", status="completed", link=CI_LINK)
    _child(p, rid, job_kind="merge_queue", link=MQ_LINK)
    tid, _ = task("merged")
    b.ref(p, org, tid, 104, "merged", merged="now() - interval '1 minute'")
    # GitHub checks pass on the pull request: ci passes, with no job.
    tid, _ = task("ci_github")
    b.ref(p, org, tid, 107, "open", checks="passing")
    tid, rid = task("failed")
    b.ref(p, org, tid, 105, "open")
    _child(p, rid, job_kind="ci_local", status="failed", link=FAIL_LINK)
    # The person wait: an awaiting run with an open ask.
    tid = b.task(p, org, OWNER_A, proj, title="SW-119 waiting_on_person")
    rid = b.run(p, org, tid, OWNER_A, "awaiting", via=VIA,
                last_activity="now() - interval '1 hour'")
    b.activity(p, org, rid, tid, "elicitation", "Which way?")
    w.tasks["waiting_on_person"] = tid
    # A task the member cannot see, at the stage ci. The run is the MEMBER's
    # own, so the reach rule passes it, and only the task visibility hides it.
    tid = b.task(p, org, OWNER_A, hidden, title="SW-119 hidden")
    rid = b.run(p, org, tid, MEMBER_A, "in_progress", via=VIA)
    _child(p, rid, job_kind="github_action", link=HIDDEN_LINK)
    w.tasks["hidden"] = tid
    # A visible task with the member's own run, at the stage pr_open.
    tid = b.task(p, org, OWNER_A, proj, title="SW-119 member")
    b.run(p, org, tid, MEMBER_A, "in_progress", via=VIA)
    b.ref(p, org, tid, 106, "open")
    w.tasks["member"] = tid
    # Org B: a merged pull request of the URL of the ci task of org A.
    proj_b = b.project(p, p.org_b, ADMIN_B, grant="org")
    tid_b = b.task(p, p.org_b, ADMIN_B, proj_b)
    b.ref(p, p.org_b, tid_b, 102, "merged", merged="now()")


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(_settings(), "agents_view_orgs", "*")
    monkeypatch.setattr(_settings(), "agent_map_orgs", "*")
    if not getattr(world, "seeded", False):
        _seed(world)
        world.seeded = True
    return world


async def _get(w: Any, user: Any, path: str) -> tuple[int, Any]:
    async with b._session(w.p) as call:
        got = await call(user, "GET", path)
    return got.status_code, got.json()


PR101 = "https://github.com/acme/widgets/pull/101"
PR104 = "https://github.com/acme/widgets/pull/104"
PR107 = "https://github.com/acme/widgets/pull/107"

#: For each seeded task: the current stage, then one stage with its state,
#: its link and its detail.
WANT: dict[str, tuple[str, str, str, str | None, str | None]] = {
    "building": ("build", "build", "pending", None, "run open"),
    "verifying": ("build", "verify", "pending", None, "running"),
    "pr_open": ("verify", "build", "passed", PR101, None),
    "ci": ("verify", "ci", "pending", CI_LINK, "running"),
    "merge_queue": ("verify", "merge", "pending", MQ_LINK, "in queue"),
    "merged": ("release", "merge", "passed", PR104, None),
    "failed": ("verify", "ci", "pending", FAIL_LINK, "claimed failed"),
    "ci_github": ("merge", "ci", "passed", PR107, None),
    "waiting_on_person": ("build", "build", "pending", None, "run open"),
}


def _check(name: str, row: dict[str, Any]) -> None:
    from gateway.routes.projects.work_stage import STAGES

    current, stage, state, link, detail = WANT[name]
    assert [i["stage"] for i in row["stages"]] == list(STAGES), name
    found = {i["stage"]: i for i in row["stages"]}
    assert row["stage"] == current, (name, row["stage"])
    assert (row["stage_since"], row["stage_link"]) == (
        found[current]["since"], found[current]["link"]), name
    got = found[stage]
    assert (got["state"], got["link"], got["detail"]) == (state, link, detail), (name, got)
    assert got["since"], name
    assert row["waiting_on_person"] is (name == "waiting_on_person"), name
    if name in ("merged", "ci_github"):
        # No verifier record behind the furthest passed stage.
        assert (found["verify"]["state"], found["verify"]["detail"]) == (
            "pending", "skipped"), name


_SAMPLE: dict[str, Any] = {}


def _write_sample() -> None:
    path = os.environ.get("SW119_SAMPLE")
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(_SAMPLE, fh, indent=2, sort_keys=True)


@_DB_GATE
class TestWorkStageR8:
    async def test_the_map_gives_each_run_the_stage_of_its_task(self, w) -> None:
        status, body = await _get(w, w.admin_a, MAP)
        assert status == 200, body
        by_task = {r["task_id"]: r for r in body["runs"]}
        for name in WANT:
            _check(name, by_task[w.tasks[name]])
        _SAMPLE["map_admin"] = body
        _write_sample()

    async def test_get_task_gives_the_three_fields(self, w) -> None:
        from gateway.routes.projects.work_stage import STAGE_KEYS

        for name in WANT:
            status, row = await _get(w, w.admin_a, f"/projects/tasks/{w.tasks[name]}")
            assert status == 200, row
            _check(name, row)
            _SAMPLE.setdefault("get_task", {})[name] = {
                k: row[k] for k in ("id", "title", *STAGE_KEYS)}
        _write_sample()

    async def test_the_person_wait_starts_at_the_open_ask(self, w) -> None:
        """W4: ``since`` is the time of the open ask, not the run's last
        event, which is an hour older."""
        with w.p.admin_engine.begin() as c:
            asked = c.execute(text(
                "SELECT max(created_at) FROM pm_agent_run_activities"
                " WHERE task_id = CAST(:t AS uuid) AND type = 'elicitation'"),
                {"t": w.tasks["waiting_on_person"]}).scalar()
        status, row = await _get(w, w.admin_a,
                                 f"/projects/tasks/{w.tasks['waiting_on_person']}")
        assert status == 200
        from datetime import datetime

        assert row["waiting_on_person"] is True
        assert datetime.fromisoformat(row["waiting_since"]) == asked
        assert row["waiting_link"] == f"/projects?task={w.tasks['waiting_on_person']}"

    async def test_another_org_never_moves_a_stage(self, w) -> None:
        """Org B holds a merged pull request with the URL of the ci task of org
        A. Org A still reads ``merge`` as pending."""
        status, row = await _get(w, w.admin_a, f"/projects/tasks/{w.tasks['ci']}")
        assert status == 200
        merge = next(i for i in row["stages"] if i["stage"] == "merge")
        assert (merge["state"], merge["link"]) == ("pending", None)

    async def test_a_member_sees_no_stage_of_a_hidden_task(self, w) -> None:
        """D12: the member reaches a run on a visible task and one on a hidden
        task, both their own. The visible task carries its stage. The hidden
        task, its stage and its job link never leave. ``get_task`` is the one
        404."""
        status, body = await _get(w, w.member_a, MAP)
        assert status == 200
        by_task = {r["task_id"]: r for r in body["runs"]}
        mine = by_task[w.tasks["member"]]
        build = next(i for i in mine["stages"] if i["stage"] == "build")
        assert (build["state"], build["link"]) == ("passed", MEMBER_PR)
        assert mine["stage"] == "verify"
        assert w.tasks["hidden"] not in by_task
        assert HIDDEN_LINK not in json.dumps(body)
        status, _ = await _get(w, w.member_a, f"/projects/tasks/{w.tasks['hidden']}")
        assert status == 404
        _SAMPLE["map_member"] = body
        _write_sample()


@_DB_GATE
class TestTheLensShapesR8:
    """``detail=summary`` and ``session=<node id>`` (AMR-4) take the stage
    through the same one call site."""

    @pytest.fixture(autouse=True)
    def _lenses(self, monkeypatch):
        monkeypatch.setattr(_settings(), "agent_lenses_orgs", "*")

    @staticmethod
    def _check(w: Any, runs: list[dict[str, Any]]) -> int:
        names = {tid: name for name, tid in w.tasks.items()}
        checked = 0
        for row in runs:
            name = names.get(row["task_id"])
            assert set(ws_keys()) <= set(row), row
            if name in WANT:
                _check(name, row)
                checked += 1
        return checked

    async def test_the_summary_gives_the_stage_of_each_lead_run(self, w) -> None:
        status, body = await _get(w, w.admin_a, SUMMARY)
        assert status == 200, body
        assert body["runs"], body
        assert self._check(w, body["runs"]) >= 1
        _SAMPLE["map_summary"] = body
        _write_sample()

    async def test_a_session_gives_the_stage_of_each_run(self, w) -> None:
        status, body = await _get(w, w.admin_a, SUMMARY)
        assert status == 200
        node = body["sessions"][0]["id"]
        status, one = await _get(w, w.admin_a, f"{MAP}&session={node}")
        assert status == 200, one
        assert one["runs"], one
        assert self._check(w, one["runs"]) >= 1
        _SAMPLE["map_session"] = one
        _write_sample()


def ws_keys() -> tuple[str, ...]:
    from gateway.routes.projects.work_stage import STAGE_KEYS

    return STAGE_KEYS


@_DB_GATE
class TestTheChildCapR8:
    async def test_the_cap_holds_per_task(self, w, monkeypatch) -> None:
        """With a cap of ONE child per task, each task keeps its own newest
        child. One cap over the whole read would leave all but one task with
        no child, and they would read a lower stage."""
        from gateway.routes.projects import work_stage as ws

        monkeypatch.setattr(ws, "CHILDREN_PER_TASK", 1)
        status, body = await _get(w, w.admin_a, MAP)
        assert status == 200
        by_task = {r["task_id"]: r for r in body["runs"]}
        for name in ("verifying", "ci", "merge_queue", "failed"):
            _check(name, by_task[w.tasks[name]])
