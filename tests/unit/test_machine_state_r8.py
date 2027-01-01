"""WS-MCP MCAP-6a (task 7136): the state of a machine, on a real database (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.19, MCAP-6.

The real routers run on the promoted catalog as the NON-privileged app role,
so FORCE RLS holds. Two organizations hold one member address, so only the
tenant tells the rows apart. The replay follows the outage of 2026-12-28: many
agents of one machine go quiet inside 20 minutes, with no health report at all.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_machine_state_r8.py -v -rs

Without the database the R8 tests SKIP, and a skip is not a pass.

Mutations (R7). ``S`` is ``gateway/routes/projects/machine_state.py``, ``B`` is
``gateway/routes/box_health.py`` and ``A`` is ``.../projects/agent_summary.py``.

* R1. ``A`` ``_map_machines``: pass each stopped run as seen.
  ``test_a_member_who_sees_one_project_counts_only_those_agents`` and
  ``test_the_map_of_another_project_shows_nothing``.
* R2. ``S`` ``states_on``: give true always. ``test_with_the_flag_off_nothing_changes``.
* R3. ``S`` ``_RUNS_SQL``: read the clock ``last_activity_at``.
  ``test_a_late_event_of_a_server_does_not_revive_the_machine``.
* R4. ``S`` ``_RUNS_SQL``: drop ``shared_at`` of the other members.
  ``test_a_shared_server_stays_alive_for_each_member``.
* R5. ``B`` ``post_in_use``: drop the ``_MANAGE`` check.
  ``test_who_may_set_a_machine_aside``.
* R6. ``B`` ``_in_use_gate``: drop the person check. The same test.
* R7. ``S`` ``list_rows``: give each row to each member.
  ``test_a_member_reads_only_their_own_machines``.
* R8. ``S`` ``_UNMARK_SQL``: drop the member. ``test_who_may_set_a_machine_aside``.
* R9. the migration and ``generated/04``: drop FORCE. ``test_rls_is_enabled_and_forced``.
* R10. ``limit_pause.stopped_by_limit_sql``: give ``false``.
  ``test_agents_at_their_limit_are_no_outage``.
* R11. ``S`` ``_RUNS_SQL``: use the plain clock for a closed run.
  ``test_a_release_from_another_machine_does_not_revive_it``.
* R12. ``S`` ``_RUNS_SQL``: compute ``is_server`` over the name only.
  ``test_the_word_of_another_member_does_not_change_my_computer``.
* R13. ``S`` ``states_if_on``: drop the ``except``. ``test_a_fault_leaves_the_map``.
* R14. ``limit_pause.stopped_by_limit_sql``: read ``reported_at`` for ``limits_at``.
  ``test_an_old_limit_or_the_limit_of_one_lane_hides_no_outage``.
* R15. ``S`` ``_RUNS_SQL``: put the connection in the key of a label.
  ``test_a_release_makes_no_second_agent``.
* R16. ``S`` ``_RUNS_SQL``: compare with ``o.at`` alone.
  ``test_the_release_of_the_last_run_keeps_the_machine_set_aside``.
* R17. ``S`` ``_WAIT_SQL``: read ``r.waiting_until`` for each run.
  ``test_the_close_of_a_run_in_a_declared_wait_is_no_proof``.
* R18. ``S`` ``set_in_use``: drop the check of the name.
  ``test_a_name_that_no_machine_can_have_is_a_404``.
* R19. ``B`` ``post_in_use``: ask for ``_ORG_READ`` before ``_MANAGE``.
  ``test_a_holder_of_the_settings_right_needs_no_right_to_read``.
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from fastapi import FastAPI, Request
from gateway.routes import box_health
from gateway.routes.projects import machine_state
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, VIA, _rows
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"

VJ = "mcap6-vj@machine.test"
ISHAAN = "mcap6-ishaan@machine.test"
ADMIN = "mcap6-admin@machine.test"
VIEWER = "mcap6-viewer@machine.test"

MAP = "/projects/agents/overview?shape=map"
LIST = "/agent-machines"
IN_USE = "/agent-machines/in-use"
HOME = "metorite-home"

#: The last event of the outage.
OUT = datetime(2026, 12, 28, 5, 49, tzinfo=UTC)
MIN = timedelta(minutes=1)


# ── Hermetic ────────────────────────────────────────────────────────────────


def test_the_migration_is_expand_only_and_tenant_scoped() -> None:
    """R5 and R6. The file is found by content (R1)."""
    found = [p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
             if "CREATE TABLE IF NOT EXISTS agent_machine_marks" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, [p.name for p in found]
    sql = "\n".join(line for line in found[0].read_text(encoding="utf-8").splitlines()
                    if not line.lstrip().startswith("--"))
    for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "TRUNCATE", "DELETE FROM", "UPDATE ",
                 "ALTER COLUMN", "GRANT"):
        assert word not in sql.upper(), word
    assert set(re.findall(r"ALTER TABLE\s+(\w+)", sql)) == {"agent_machine_marks"}
    assert "FORCE  ROW LEVEL SECURITY" in sql and "ENABLE ROW LEVEL SECURITY" in sql


def test_the_write_stays_off_the_edge() -> None:
    """A person sets a machine aside, never an agent."""
    assert ("POST", IN_USE) not in agent_oauth.MCP_ROUTES
    assert agent_oauth.door_route(("POST", IN_USE)) is None


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_machine_state_r8.py" in r8_lists.must_run()


# ── R8 ──────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    a, b = promoted.org_a, promoted.org_b
    with promoted.admin_engine.begin() as c:
        for org, email in ((a, VJ), (a, ISHAAN), (a, ADMIN), (a, VIEWER), (b, VJ)):
            _member_row(c, org, email, email.split("@")[0])
    ns = SimpleNamespace(p=promoted, a=a, b=b)
    ns.conn = {(a, VJ): _connection(promoted, a, VJ, CLIENT_ID, "Claude Code"),
               (a, ISHAAN): _connection(promoted, a, ISHAAN, CLIENT_ID, "Claude Code"),
               (b, VJ): _connection(promoted, b, VJ, CLIENT_ID, "Claude Code")}
    ns.vj, ns.ishaan = _person(VJ, a, sees_all=False), _person(ISHAAN, a, sees_all=False)
    ns.viewer = _person(VIEWER, a, sees_all=False)
    ns.reader = _person(ADMIN, a)
    from acb_auth import build_access

    ns.admin = dataclasses.replace(ns.reader, access=build_access(
        ["feature:projects", "data:org:read", "admin:settings:manage"]))
    ns.vj_b = _person(VJ, b)
    ns.agent = _agent(VJ, a, ns.conn[(a, VJ)], VIA)
    # A map shows a member their own runs, and the runs of a project that they
    # lead. VIEWER leads the shared project, and sees nothing of the private one.
    ns.shared = _task_and_project(promoted, a, VJ, 910_001, "org")
    ns.private = _task_and_project(promoted, a, VJ, 910_002, None)
    ns.other = _task_and_project(promoted, a, VJ, 910_003, "org")
    ns.org_b = _task_and_project(promoted, b, VJ, 910_004, "org")
    with promoted.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)"),
                  {"l": VIEWER, "p": ns.shared[1]})
    return ns


def _task_and_project(p: Any, org: str, owner: str, n: int, grant: str | None) -> tuple[str, str]:
    task = _seed_task(p, org, owner, n=n, grant=grant)
    [row] = _rows(p, "SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task)
    return task, str(row.project_id)


@pytest.fixture
def w(world, monkeypatch):
    settings = get_settings()
    for name in ("agents_view_orgs", "agent_map_orgs", "agent_lenses_orgs",
                 "agent_box_health_orgs", "agent_machine_state_orgs"):
        monkeypatch.setattr(settings, name, "*")
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    with world.p.admin_engine.begin() as c:
        for table in ("agent_machine_marks", "agent_box_health", "pm_agent_runs"):
            c.execute(text(f"DELETE FROM {table}"))
    _clock(monkeypatch, OUT + 30 * MIN)
    world.at = lambda when: _clock(monkeypatch, when)
    yield world
    with world.p.admin_engine.begin() as c:
        for table in ("agent_machine_marks", "agent_box_health", "pm_agent_runs"):
            c.execute(text(f"DELETE FROM {table}"))


def _clock(monkeypatch: Any, when: datetime) -> None:
    """The clock of the state. The map keeps the clock of the database, so a
    test of the map seeds its runs near the real now (``_live``)."""
    monkeypatch.setattr(machine_state, "_fixed_now", when)


_numbers = iter(range(911_000, 930_000))


def _task(w: Any, first: str, org: str) -> str:
    """A new task beside *first*. One task holds one open run at most."""
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_tasks (organization_id, project_id, root_project_id, task_number,"
            " status_id, title, created_by) SELECT organization_id, project_id, root_project_id,"
            " :n, status_id, 'Fit a nozzle', created_by FROM pm_tasks"
            " WHERE id = CAST(:t AS uuid) AND organization_id = CAST(:o AS uuid) RETURNING id"),
            {"n": next(_numbers), "t": first, "o": org}).scalar_one())


def _run(w: Any, label: str, at: datetime, *, task: str | None = None, member: str = VJ,
         host: str = HOME, kind: str = "server", status: str = "in_progress",
         org: str | None = None, life: datetime | None = None) -> str:
    """One run of the agent *label* whose last own event is *at*. *life* is
    the clock that a push or a CI event moves."""
    org = org or w.a
    rid = str(uuid.uuid4())
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_agent_runs (id, organization_id, task_id, member_email, client_via,"
            " connection_id, status, started_by, created_at, started_at, last_activity_at,"
            " last_agent_activity_at, agent_label, agent_host, agent_host_kind) VALUES ("
            " CAST(:id AS uuid), CAST(:o AS uuid), CAST(:t AS uuid), :m, :via, CAST(:c AS uuid),"
            " :s, :m, :start, :start, :life, :at, :label, :host, :kind)"),
            {"id": rid, "o": org, "t": _task(w, task or w.shared[0], org), "m": member, "via": VIA,
             "c": w.conn[(org, member)], "s": status, "start": at - timedelta(hours=3),
             "life": life or at, "at": at, "label": label, "host": host, "kind": kind})
    return rid


def _close(w: Any, run: str, at: datetime, *, last: datetime,
           connection: str | None = None, wait: int | None = None,
           said: str = "thought") -> None:
    """What ``release`` and ``finish`` of an agent do to a run: the close moves
    its own clock, clears its session and writes the *connection* of the agent
    that closed it. Its last note came at *last*, and it declared a wait of
    *wait* minutes. *said* is the type of that note. The close clears the wait of the run, as the server does."""
    with w.p.admin_engine.begin() as c:
        for when in (last, at):
            c.execute(text(
                "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id, type,"
                " content, actor, actor_via, created_at) SELECT organization_id, id, task_id,"
                " :type, CAST(:c AS jsonb), member_email, client_via, :at FROM pm_agent_runs"
                " WHERE id = CAST(:r AS uuid)"), {
                    "r": run, "at": when, "type": said if when == last else "thought", "c": json.dumps(
                        {"waiting": {"on": "ci", "until_minutes": wait}}
                        if wait and when == last else {})})
        c.execute(text(
            "UPDATE pm_agent_runs SET status = 'abandoned', ended_at = :at, session_key = NULL,"
            " last_activity_at = :at, last_agent_activity_at = :at,"
            " connection_id = COALESCE(CAST(:c AS uuid), connection_id)"
            " WHERE id = CAST(:r AS uuid)"), {"r": run, "at": at, "c": connection})


def _box(w: Any, at: datetime, *, member: str = VJ, host: str = HOME, quota: str = "ok",
         lanes: list[str] | None = None, limits_at: datetime | None = None) -> None:
    connection = _connection(w.p, w.a, member, CLIENT_ID, f"Box {host}")
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO agent_box_health (organization_id, connection_id, member_email,"
            " reported_at, sessions, sign_in_state, quota_state, host_label, limits, limits_at)"
            " VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :m, :at, 2, 'signed_in', :q, :h,"
            " CAST(:l AS jsonb), :lat)"),
            {"o": w.a, "c": connection, "m": member, "at": at, "q": quota, "h": host,
             "l": json.dumps([{"kind": "subscription", "lanes": lanes}]) if lanes else None,
             "lat": (limits_at or at) if lanes else None})


#: The agents of the outage and the minutes of their last events before OUT.
OUTAGE = {"miq": 155, "forge-pj-members": 19, "forge-forge-steer": 17, "forge-signin": 12,
          "nudge": 8, "gcp-crm": 5, "docs": 3, "metorite-78": 0}


def _outage(w: Any, end: datetime = OUT, **kw: Any) -> None:
    for label, ago in OUTAGE.items():
        _run(w, label, end - ago * MIN, **kw)


@contextlib.asynccontextmanager
async def _client(w: Any):
    """The machines router and the Projects router. The caller is the principal
    that the test names, and the override binds its tenant."""
    from acb_auth import get_current_user
    from gateway.routes import projects as projects_package

    users: dict[str, Any] = {}

    async def _caller(request: Request) -> Any:
        user = users[request.headers["x-test-as"]]
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(box_health.machines_router)
    app.include_router(projects_package.router)
    app.dependency_overrides[get_current_user] = _caller

    async def call(user: Any, method: str, path: str, body: Any = None) -> httpx.Response:
        users[str(id(user))] = user
        headers = {"x-test-as": str(id(user))}
        if getattr(user, "agent", None) is not None:
            headers["X-Actor-Via"] = VIA
        return await client.request(method, path, json=body, headers=headers)

    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                              base_url="http://gateway.test") as client,
        ):
            yield call
    finally:
        release_tenant(scope)


async def _states(w: Any, user: Any = None) -> dict[str, dict[str, Any]]:
    async with _client(w) as call:
        answer = await call(user or w.vj, "GET", LIST)
    assert answer.status_code == 200, answer.text
    return {f"{r['person'].split('@')[0]}:{r['host']}": r for r in answer.json()["states"]}


async def _map(call: Any, user: Any, project: str | None = None, detail: str = "") -> Any:
    query = MAP + (f"&project_id={project}" if project else "") + detail
    answer = await call(user, "GET", query)
    assert answer.status_code == 200, answer.text
    return answer.json()


@_DB_GATE
class TestTheTable:
    def test_the_table_holds_the_mark_and_no_health_value(self, w) -> None:
        got = {r.column_name for r in _rows(
            w.p, "SELECT column_name FROM information_schema.columns"
                 " WHERE table_schema = 'public' AND table_name = 'agent_machine_marks'")}
        assert got == {"organization_id", "member_email", "host_key", "not_in_use_at"}

    def test_rls_is_enabled_and_forced(self, w) -> None:
        [row] = _rows(w.p, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
                           " WHERE oid = to_regclass('agent_machine_marks')")
        assert (row.relrowsecurity, row.relforcerowsecurity) == (True, True)

    @pytest.mark.parametrize(("email", "key"), [
        ("", "mac"), ("A@machine.test", "mac"), (VJ, ""), (VJ, "Mac"), (VJ, " mac"),
        (VJ, "m" * 61), (VJ, "m\tc")])
    def test_the_checks_refuse_a_bad_row(self, w, email: str, key: str) -> None:
        with pytest.raises(DBAPIError), w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO agent_machine_marks (organization_id, member_email, host_key)"
                " VALUES (CAST(:o AS uuid), :m, :k)"), {"o": w.a, "m": email, "k": key})


@_DB_GATE
class TestTheReplay:
    async def test_the_outage_reads_down_inside_thirty_minutes(self, w) -> None:
        """No health report exists. The one agent that stopped 155 minutes
        before the outage is not live work."""
        _outage(w)
        w.at(OUT + 29 * MIN)
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == "active"
        w.at(OUT + 30 * MIN)
        row = (await _states(w))[f"mcap6-vj:{HOME}"]
        assert row == {
            "person": VJ, "host": HOME, "host_kind": "server", "state": "down", "source": "runs",
            "down_since": OUT.isoformat(), "silent_since": OUT.isoformat(), "agents": 7,
            "last_run_at": OUT.isoformat(), "marked": False}

    async def test_the_old_computers_read_not_in_use(self, w) -> None:
        for host in ("VJ PC", "VJ laptop", "PC"):
            for label in ("one", "two"):
                _run(w, label, OUT - timedelta(days=28), host=host, kind="computer")
        states = await _states(w)
        assert {r["state"] for r in states.values()} == {"not_in_use"} and len(states) == 3
        assert {r["agents"] for r in states.values()} == {0}

    async def test_a_closed_laptop_with_no_live_work_rests(self, w) -> None:
        _run(w, "lane", OUT - 3 * MIN, host="Mac", kind="computer", status="completed")
        _box(w, OUT, host="Mac")
        assert (await _states(w))["mcap6-vj:Mac"]["state"] == "resting"

    async def test_a_late_event_of_a_server_does_not_revive_the_machine(self, w) -> None:
        """A CI event moves the life clock of a run while its machine is off."""
        _outage(w)
        _run(w, "ci", OUT - MIN, life=OUT + 29 * MIN)
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["down_since"] == OUT.isoformat()

    async def test_a_report_makes_the_outage_sure_and_sooner(self, w) -> None:
        _run(w, "one", OUT - 2 * MIN)
        _box(w, OUT)
        w.at(OUT + 10 * MIN)
        row = (await _states(w))[f"mcap6-vj:{HOME}"]
        assert (row["state"], row["source"], row["agents"]) == ("down", "report", 1)

    async def test_agents_at_their_limit_are_no_outage(self, w) -> None:
        """While the machine reports, it is active. After it goes silent, the
        agents that the limit stopped are not live work."""
        _run(w, "one", OUT - 2 * MIN)
        _run(w, "two", OUT - 3 * MIN)
        _box(w, OUT, quota="limited", lanes=["One ", "two"])
        w.at(OUT + 5 * MIN)
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == "active"
        w.at(OUT + 40 * MIN)
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == "resting"

    @pytest.mark.parametrize("old", [False, True])
    async def test_an_old_limit_or_the_limit_of_one_lane_hides_no_outage(self, w, old) -> None:
        _outage(w)
        lanes = list(OUTAGE) if old else ["docs"]
        _box(w, OUT, quota="limited", lanes=lanes,
             limits_at=OUT - timedelta(days=9) if old else None)
        row = (await _states(w))[f"mcap6-vj:{HOME}"]
        assert (row["state"], row["agents"]) == ("down", 7 if old else 6)

    @pytest.mark.parametrize("minutes", [0, 31, 90])
    async def test_a_release_from_another_machine_does_not_revive_it(self, w, minutes) -> None:
        """The recovery: an agent on another machine releases one run."""
        _outage(w)
        gone = _run(w, "released", OUT - 4 * MIN)
        close = OUT + timedelta(hours=3)
        _close(w, gone, close, last=OUT - 4 * MIN)
        w.at(close + minutes * MIN)
        row = (await _states(w))[f"mcap6-vj:{HOME}"]
        assert (row["state"], row["agents"], row["down_since"]) == ("down", 7, OUT.isoformat())

    async def test_a_release_makes_no_second_agent(self, w) -> None:
        """One agent with three runs is one agent, also after an agent of
        another connection releases one of them."""
        runs = [_run(w, "nudge", OUT - i * MIN, host="Mac", kind="computer") for i in range(3)]
        w.at(OUT + 50 * MIN)
        assert (await _states(w))["mcap6-vj:Mac"]["state"] == "resting"
        other = _connection(w.p, w.a, VJ, CLIENT_ID, "The PC")
        _close(w, runs[1], OUT + 45 * MIN, last=OUT - MIN, connection=other)
        assert (await _states(w))["mcap6-vj:Mac"]["state"] == "resting"

    @pytest.mark.parametrize(("wait", "state"), [(None, "down"), (120, "resting"), (30, "down")])
    async def test_the_close_of_a_run_in_a_declared_wait_is_no_proof(
        self, w, wait, state,
    ) -> None:
        """One agent went quiet. The other one said that it waits on CI, and
        somebody closed its run later. A wait that ended is no excuse."""
        _run(w, "one", OUT)
        _close(w, _run(w, "waits", OUT), OUT + 40 * MIN, last=OUT, wait=wait)
        w.at(OUT + 60 * MIN)
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == state

    @pytest.mark.parametrize(("said", "state"), [("elicitation", "resting"), ("thought", "down")])
    async def test_the_close_of_a_run_that_asked_a_person_is_no_proof(self, w, said, state) -> None:
        """Mutation: give ``false`` in ``_ASKED_SQL``."""
        _run(w, "one", OUT)
        _close(w, _run(w, "asks", OUT), OUT + 45 * MIN, last=OUT, said=said)
        w.at(OUT + 60 * MIN)
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == state

    @pytest.mark.parametrize(("answered", "state"), [(None, "resting"), (2, "down"), (-45, "resting")])
    async def test_a_note_after_the_question_changes_nothing(self, w, answered, state) -> None:
        """The agent asked, and then it posted "I wait for the answer". An
        answer *answered* minutes before its last note ends the question. An
        answer that comes with the close does not. Mutations: read only the
        newest note in ``_ASKED_SQL``, or drop its margin of the answer."""
        _run(w, "one", OUT)
        run = _run(w, "asks", OUT)
        with w.p.admin_engine.begin() as c:
            asked = None
            for kind, at in (("elicitation", OUT - 5 * MIN),
                             ("prompt", None if answered is None else OUT - answered * MIN)):
                if at is not None:
                    asked = c.execute(text(
                        "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id,"
                        " type, content, actor, actor_via, in_reply_to, created_at)"
                        " SELECT organization_id, id, task_id, :type, '{}'::jsonb, member_email,"
                        " CASE WHEN :type = 'elicitation' THEN client_via END,"
                        " CAST(:q AS uuid), :at FROM pm_agent_runs"
                        " WHERE id = CAST(:r AS uuid) RETURNING id"),
                        {"r": run, "type": kind, "q": asked, "at": at}).scalar_one()
        _close(w, run, OUT + 45 * MIN, last=OUT)
        w.at(OUT + 60 * MIN)
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == state

    async def test_the_release_of_the_newest_runs_keeps_the_outage(self, w) -> None:
        other = _connection(w.p, w.a, VJ, CLIENT_ID, "The PC")
        for label in ("a", "b"):
            runs = [_run(w, label, OUT - i * MIN) for i in range(3)]
            _close(w, runs[0], OUT + 60 * MIN, last=OUT, connection=other)
        w.at(OUT + 61 * MIN)
        row = (await _states(w))[f"mcap6-vj:{HOME}"]
        assert (row["state"], row["agents"]) == ("down", 2)

    async def test_the_release_of_the_last_run_keeps_the_machine_set_aside(self, w) -> None:
        """A person sets the dead machine aside, and an agent cleans it up."""
        runs = [_run(w, label, OUT) for label in ("one", "two")]
        w.at(OUT + timedelta(hours=3))
        async with _client(w) as call:
            await call(w.vj, "POST", IN_USE, {"host": HOME, "in_use": False})
        for i, run in enumerate(runs):
            _close(w, run, OUT + timedelta(hours=3, minutes=i + 1), last=OUT)
        for minutes in (3, 43):
            w.at(OUT + timedelta(hours=3, minutes=minutes))
            row = (await _states(w))[f"mcap6-vj:{HOME}"]
            assert (row["state"], row["marked"], row["last_run_at"]) == (
                "not_in_use", True, OUT.isoformat())

    async def test_an_agent_that_ends_its_work_shows_life_until_the_end(self, w) -> None:
        """A real end: the last note came 3 minutes before it."""
        _run(w, "old", OUT - timedelta(hours=4))
        done = _run(w, "worker", OUT)
        _close(w, done, OUT, last=OUT - 3 * MIN)
        w.at(OUT + 20 * MIN)
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == "active"
        w.at(OUT + 40 * MIN)
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == "resting"

    async def test_the_word_of_another_member_does_not_change_my_computer(self, w) -> None:
        for label in ("one", "two"):
            _run(w, label, OUT, host="VJ Mac", kind="computer")
        _run(w, "theirs", OUT + 29 * MIN, host="vj mac", kind="server", member=ISHAAN)
        assert (await _states(w))["mcap6-vj:VJ Mac"]["state"] == "down"

    async def test_the_time_of_a_colleague_does_not_leave(self, w) -> None:
        """Both work on one server. ISHAAN has no right to read the org."""
        _run(w, "his", OUT - timedelta(days=3), member=ISHAAN)
        _run(w, "secret", OUT, task=w.private[0])
        row = (await _states(w, w.ishaan))[f"mcap6-ishaan:{HOME}"]
        own = (OUT - timedelta(days=3)).isoformat()
        assert (row["state"], row["silent_since"], row["last_run_at"]) == ("resting", own, own)

    async def test_a_shared_server_stays_alive_for_each_member(self, w) -> None:
        """Another member works on the same server, so it is not down. Two
        people may both name a laptop "Mac", so a computer is not shared."""
        for host, kind in ((HOME, "server"), ("Mac", "computer")):
            for label in ("one", "two"):
                _run(w, label, OUT, host=host, kind=kind)
            _run(w, "theirs", OUT + 25 * MIN, host=host, kind=kind, member=ISHAAN)
        states = await _states(w)
        assert states[f"mcap6-vj:{HOME}"]["state"] == "active"
        assert states["mcap6-vj:Mac"]["state"] == "down"


@_DB_GATE
class TestTheReaders:
    async def test_a_member_reads_only_their_own_machines(self, w) -> None:
        _outage(w)
        _run(w, "theirs", OUT, member=ISHAAN, host="Ishaan Mac", kind="computer")
        _run(w, "b", OUT, org=w.b, task=w.org_b[0], host="b-box")
        assert set(await _states(w, w.vj)) == {f"mcap6-vj:{HOME}"}
        assert set(await _states(w, w.ishaan)) == {"mcap6-ishaan:Ishaan Mac"}
        assert set(await _states(w, w.reader)) == {
            f"mcap6-vj:{HOME}", "mcap6-ishaan:Ishaan Mac"}
        assert set(await _states(w, w.vj_b)) == {"mcap6-vj:b-box"}

    async def test_with_the_flag_off_nothing_changes(self, w, monkeypatch) -> None:
        now = _live(w)
        off, on = {}, {}
        for store, value in ((on, "*"), (off, "")):
            monkeypatch.setattr(get_settings(), "agent_machine_state_orgs", value)
            async with _client(w) as call:
                store["list"] = (await call(w.vj, "GET", LIST)).json()
                store["map"] = await _map(call, w.vj)
                store["summary"] = await _map(call, w.vj, detail="&detail=summary")
                store["write"] = await call(
                    w.vj, "POST", IN_USE, {"host": HOME, "in_use": False})
        assert now and off["write"].status_code == 404
        assert "states" in on["list"] and "states" not in off["list"]
        assert set(on["list"]) - {"states"} == set(off["list"])
        for shape in ("map", "summary"):
            assert "machines" in on[shape] and "machines" not in off[shape]
            assert set(on[shape]) - {"machines"} == set(off[shape])


def _live(w: Any) -> datetime:
    """The outage of 40 minutes ago, for the map, which has the real clock.
    Five agents worked in the shared project and two in the private one."""
    now = datetime.now(UTC)
    end = now - 40 * MIN
    for i, label in enumerate(("a", "b", "c", "d", "e")):
        _run(w, label, end - i * MIN)
    for i, label in enumerate(("f", "g")):
        _run(w, label, end - i * MIN, task=w.private[0])
    w.at(now)
    return end


@_DB_GATE
class TestTheMap:
    async def test_each_map_read_names_the_machine_that_is_down(self, w) -> None:
        end = _live(w)
        async with _client(w) as call:
            for detail in ("", "&detail=summary"):
                [row] = (await _map(call, w.reader, detail=detail))["machines"]
                assert (row["state"], row["agents"], row["host"]) == ("down", 7, HOME)
                assert datetime.fromisoformat(row["down_since"]) == end
            [row] = (await _map(call, w.reader, w.shared[1], "&detail=tree"))["machines"]
            assert (row["state"], row["agents"]) == ("down", 5)

    async def test_the_map_of_another_project_shows_nothing(self, w) -> None:
        _live(w)
        async with _client(w) as call:
            for detail in ("", "&detail=summary", "&detail=tree"):
                assert (await _map(call, w.reader, w.other[1], detail))["machines"] == []

    async def test_a_member_who_sees_one_project_counts_only_those_agents(self, w) -> None:
        """D12. The viewer does not see the private project, so the count of
        its agents does not leave."""
        _live(w)
        async with _client(w) as call:
            body = await _map(call, w.viewer)
            [row] = body["machines"]
            assert (row["state"], row["agents"]) == ("down", 5)
            assert (await _map(call, w.viewer, w.shared[1]))["machines"][0]["agents"] == 5

    async def test_the_time_on_the_map_is_of_a_run_that_the_viewer_sees(self, w) -> None:
        end = _live(w)
        _run(w, "secret", end + 5 * MIN, task=w.private[0])
        async with _client(w) as call:
            [row] = (await _map(call, w.viewer))["machines"]
            [full] = (await _map(call, w.reader))["machines"]
        assert datetime.fromisoformat(row["down_since"]) == end
        assert datetime.fromisoformat(full["down_since"]) == end + 5 * MIN
        assert row["last_run_at"] is None and full["last_run_at"] is None

    async def test_a_fault_leaves_the_map(self, w, monkeypatch) -> None:
        """A fault of the state read costs the key only, in its savepoint."""
        _live(w)
        monkeypatch.setattr(machine_state, "_MARKS_SQL", "SELECT 1 / 0")
        async with _client(w) as call:
            body = await _map(call, w.reader, detail="&detail=summary")
            listed = await call(w.vj, "GET", LIST)
        assert body["sessions"] and "machines" not in body
        # Null says that the read failed. With the flag off there is no key.
        assert listed.status_code == 200 and listed.json()["states"] is None

    async def test_a_machine_of_another_organization_never_shows(self, w) -> None:
        _live(w)
        async with _client(w) as call:
            assert (await _map(call, w.vj_b))["machines"] == []

    async def test_a_resting_machine_sends_no_times_on_the_map(self, w) -> None:
        now = datetime.now(UTC)
        _run(w, "one", now - 40 * MIN)
        w.at(now)
        async with _client(w) as call:
            [row] = (await _map(call, w.viewer))["machines"]
        assert (row["state"], row["silent_since"], row["last_run_at"]) == ("resting", None, None)


def _marks(w: Any) -> list[tuple[str, str, str]]:
    return [(str(r.organization_id), r.member_email, r.host_key) for r in _rows(
        w.p, "SELECT organization_id, member_email, host_key FROM agent_machine_marks"
             " ORDER BY member_email, host_key")]


@_DB_GATE
class TestNotInUse:
    async def test_a_person_sets_it_aside_and_a_new_run_brings_it_back(self, w) -> None:
        _outage(w)
        async with _client(w) as call:
            done = await call(w.vj, "POST", IN_USE, {"host": " METORITE-Home ", "in_use": False})
        assert done.status_code == 200, done.text
        assert (done.json()["state"], done.json()["marked"], done.json()["agents"]) == (
            "not_in_use", True, 0)
        assert _marks(w) == [(str(w.a), VJ, HOME)]
        w.at(OUT + timedelta(hours=2))
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == "not_in_use"
        _run(w, "new", OUT + timedelta(minutes=119))
        assert (await _states(w))[f"mcap6-vj:{HOME}"]["state"] == "active"

    async def test_a_name_that_two_folds_change_in_two_ways(self, w) -> None:
        for label in ("one", "two"):
            _run(w, label, OUT, host="\u0130-PC", kind="computer")
        async with _client(w) as call:
            done = await call(w.vj, "POST", IN_USE, {"host": "\u0130-PC", "in_use": False})
        assert done.status_code == 200 and done.json()["marked"] is True, done.text

    async def test_a_person_takes_it_back(self, w) -> None:
        _outage(w)
        async with _client(w) as call:
            for _ in range(2):
                await call(w.vj, "POST", IN_USE, {"host": HOME, "in_use": False})
            back = await call(w.vj, "POST", IN_USE, {"host": HOME, "in_use": True})
        assert back.status_code == 200 and back.json()["state"] == "down"
        assert _marks(w) == []

    async def test_a_machine_that_works_is_a_409(self, w) -> None:
        _outage(w)
        w.at(OUT + MIN)
        async with _client(w) as call:
            answer = await call(w.vj, "POST", IN_USE, {"host": HOME, "in_use": False})
        assert (answer.status_code, answer.json()["detail"]["error"]) == (409, "machine_active")
        assert _marks(w) == []

    async def test_a_name_that_no_machine_can_have_is_a_404(self, w) -> None:
        _outage(w)
        async with _client(w) as call:
            answer = await call(w.vj, "POST", IN_USE, {"host": "home\x00", "in_use": False})
        assert answer.status_code == 404, answer.text
        assert _marks(w) == []

    async def test_a_holder_of_the_settings_right_needs_no_right_to_read(self, w) -> None:
        from acb_auth import build_access

        keeper = dataclasses.replace(w.viewer, access=build_access(
            ["feature:projects", "admin:settings:manage"]))
        _outage(w, member=ISHAAN, host="Ishaan Mac", kind="computer")
        off = {"host": "Ishaan Mac", "in_use": False, "person": ISHAAN}
        async with _client(w) as call:
            answer = await call(keeper, "POST", IN_USE, off)
            missing = await call(keeper, "POST", IN_USE, {**off, "host": "No such"})
        assert (answer.status_code, missing.status_code) == (200, 404), answer.text
        body = answer.json()
        assert body["state"] == "not_in_use"
        # The right to change is no right to read when a colleague worked.
        assert {body[k] for k in ("source", "down_since", "silent_since", "last_run_at")} == {None}
        assert body["agents"] == 0

    async def test_who_may_set_a_machine_aside(self, w) -> None:
        """Each person for their own machine, and an admin for each one."""
        _outage(w)
        _outage(w, member=ISHAAN, host="Ishaan Mac", kind="computer")
        off = {"host": "Ishaan Mac", "in_use": False, "person": ISHAAN}
        async with _client(w) as call:
            blind = await call(w.vj, "POST", IN_USE, off)
            reader = await call(w.reader, "POST", IN_USE, off)
            agent = await call(w.agent, "POST", IN_USE, {"host": HOME, "in_use": False})
            unknown = await call(w.vj, "POST", IN_USE, {"host": "Ishaan Mac", "in_use": False})
            other_org = await call(w.vj_b, "POST", IN_USE, {"host": HOME, "in_use": False})
            extra = await call(w.vj, "POST", IN_USE, {
                "host": HOME, "in_use": False, "organization_id": str(w.b)})
            assert _marks(w) == []
            assert (await call(w.admin, "POST", IN_USE, off)).status_code == 200
            # The mark of one member stays when another takes back the name.
            await call(w.vj, "POST", IN_USE, {"host": HOME, "in_use": False})
            _outage(w, member=ISHAAN)
            await call(w.ishaan, "POST", IN_USE, {"host": HOME, "in_use": True})
        assert [r.status_code for r in (blind, reader, agent, unknown, other_org, extra)] == [
            404, 403, 403, 404, 404, 422]
        assert (reader.json()["detail"]["error"], agent.json()["detail"]["error"]) == (
            "not_your_machine", "member_only")
        assert blind.json() == unknown.json()
        assert _marks(w) == [(str(w.a), ISHAAN, "ishaan mac"), (str(w.a), VJ, HOME)]
