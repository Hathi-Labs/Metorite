"""FORGE-10a (task 5963): one press starts the lost jobs of a machine again (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §14.2 FORGE-10, C1 to C8.

A machine restarts. Its Foreman reads the journal, and it reports each dead
job as ``ended`` with the result ``lost`` (§4.10). The person of the seat then
reads the jobs and presses one time::

    GET  /projects/agent-seats/{connection_id}/lost-jobs
    POST /projects/agent-seats/{connection_id}/lost-jobs

The tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds. A sync of the Foreman calls
``agent_run_starts.sync_orders``. Each test has a seat of its own.

Without the database every R8 test SKIPS. A skip is not a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py``.

* M1. ``S`` :func:`start_answer_run` maps the kind of a lost job to
  ``answer``. ``test_one_press_starts_three_jobs_again``.
* M2. ``S`` :data:`_LOST_SQL` drops the test of ``result``.
  ``test_only_a_lost_newest_order_counts``.
* M3. ``S`` :data:`_LOST_SQL` drops ``NOT EXISTS``.
  ``test_only_a_lost_newest_order_counts[older_lost]``.
* M4. ``S`` :data:`RECOVER_RUN_STATUSES` takes ``awaiting``, or the closed task
  passes. ``test_a_run_that_must_stay_gets_no_order``.
* M5. ``S`` :data:`_LOST_SQL` drops ``last_agent_activity_at``.
  ``test_an_act_after_the_end_keeps_the_run``.
* M6. ``S`` :func:`start_answer_run` drops the test of :data:`_LOST_ONE_SQL`
  under the lock. ``test_an_act_while_the_press_waits_keeps_the_run``.
* M7. ``S`` :func:`_recover_seat` drops the live connection.
  ``test_a_dead_seat_is_refused``.
* M8. ``S`` :func:`start_answer_run` drops the savepoint.
  ``test_one_conflict_keeps_the_others``.
"""

from __future__ import annotations

import asyncio
import secrets
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import agent_run_starts as starts
from gateway.routes.projects import agent_runs
from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, VIA, _session
from tests.unit.test_forge_answer_start_r8 import (
    ALICE,
    _acts,
    _key,
    _new_run,
    _order_set,
    _orders_of,
    _project,
    _runs_of,
    _seat,
    _status,
    _sync,
    _task,
    f,  # noqa: F401 — a fixture
    world,  # noqa: F401 — a fixture
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

CAROL_B = "forge10-carol@answer.test"


@pytest.fixture
def g(f, monkeypatch):  # noqa: F811 — a fixture
    """The world of FORGE-6 with a new seat of Alice, so no test sees the
    lost jobs of another test."""
    monkeypatch.setattr(f, "seat", _seat(
        f.p, f.org, ALICE, _connection(f.p, f.org, ALICE, CLIENT_ID, "Restarted PC")))
    return f


def _path(g: Any, seat: str | None = None) -> str:
    return f"/projects/agent-seats/{seat or g.seat}/lost-jobs"


def _report(order: str, state: str = "ended", result: str | None = "lost") -> dict[str, Any]:
    return {"start_id": order, "state": state, "result": result, "subagents": "{}",
            "commit_sha": None}


async def _job(g: Any, call: Any, *, end: bool = True) -> tuple[str, str]:
    """One job of the seat by the real path: Alice starts it, a sync takes
    the order, and the agent claims with it. With *end*, the machine then
    restarts, and the report says ``ended``, ``lost``. ``(run, order)``."""
    task = _task(g)
    got = await call(g.alice, "POST", f"/projects/tasks/{task}/agent-runs",
                     {"connection_id": g.seat, "body": "Fix it.", "agent": "claude"})
    assert got.status_code == 201, got.text
    run, order = got.json()["run"]["id"], got.json()["start"]["id"]
    took = await _sync(g, folders=[{"label": "repo", "project_id": _project(g, run)}])
    assert [s["start_id"] for s in took["start"]] == [order]
    g.worker = _in_session(_agent(ALICE, g.org, g.work, VIA), secrets.token_urlsafe(16))
    claimed = await call(g.worker, "POST", f"/projects/tasks/{task}/claim",
                         {"start_order": order})
    assert claimed.status_code == 200, claimed.text
    await _sync(g, jobs=[_report(order, "running", None)])
    if end:
        await _sync(g, jobs=[_report(order)])
        (stored,) = _orders_of(g, run)
        assert (stored.state, stored.result) == ("ended", "lost")
    assert _status(g, run) == "in_progress"
    return run, order


async def _press(g: Any, call: Any, *, who: Any = None, seat: str | None = None) -> Any:
    return await call(who or g.alice, "POST", _path(g, seat))


async def _listed(g: Any, call: Any, *, who: Any = None) -> list[str]:
    got = await call(who or g.alice, "GET", _path(g))
    assert got.status_code == 200, got.text
    return [j["run_id"] for j in got.json()["jobs"]]


async def _untouched(g: Any, call: Any, run: str, *, who: Any = None) -> None:
    """The read lists no job, and a press makes nothing."""
    before = _status(g, run)
    assert await _listed(g, call, who=who) == []
    got = await _press(g, call, who=who)
    assert got.status_code == 200 and got.json() == {"starts": [], "left": 0}, got.text
    assert len(_runs_of(g, run)) == 1 and _status(g, run) == before


def _admin(g: Any, sql: str, **binds: Any) -> None:
    with g.p.admin_engine.begin() as c:
        c.execute(text(sql), binds)


@_DB_GATE
class TestOnePress:

    async def test_one_press_starts_three_jobs_again(self, g) -> None:
        """C1 and C7. Each new order has the seat, the CLI and the kind of
        the old one. A sync takes the three, and the take clears the reason."""
        async with _session(g.p) as call:
            jobs = [await _job(g, call) for _ in range(3)]
            kinds = dict(zip([r for r, _ in jobs], ("work", "fix", "verify"), strict=True))
            for run, order in jobs:
                _order_set(g, order, f"kind = '{kinds[run]}'")
            seen = await call(g.alice, "GET", _path(g))
            assert seen.status_code == 200, seen.text
            assert {(j["run_id"], j["start_id"], j["kind"]) for j in seen.json()["jobs"]} == {
                (run, order, kinds[run]) for run, order in jobs}
            assert all(j["ended_at"] and j["agent"] == "claude" for j in seen.json()["jobs"])

            got = await _press(g, call)
            assert got.status_code == 200, got.text
            assert got.json()["left"] == 0 and len(got.json()["starts"]) == 3
            folders, made = [], {}
            for run, _ in jobs:
                new = _new_run(g, run)
                assert _status(g, run) == "abandoned"
                assert (new.status, str(new.connection_id), new.member_email) == (
                    "created", g.seat, ALICE)
                assert new.session_key is None and new.last_agent_activity_at is None
                (order,) = _orders_of(g, str(new.id))
                assert (order.state, order.reason, order.kind) == (
                    "waiting", "restarted", kinds[run])
                assert (str(order.seat_connection_id), order.agent, order.member_email) == (
                    g.seat, "claude", ALICE)
                (prompt,) = _acts(g, str(new.id), "prompt")
                assert prompt.content == {"body": f"{starts.HANDOFF_MARKER} {run}",
                                          "system": True}
                lines = [a.content for a in _acts(g, run, "response") if a.content.get("system")]
                assert lines == [{"body": starts.RESTARTED_TEXT, "system": True}]
                folders.append({"label": "repo", "project_id": _project(g, run)})
                made[str(order.id)] = kinds[run]
            assert {s["id"]: s["kind"] for s in got.json()["starts"]} == made
            assert {s["reason"] for s in got.json()["starts"]} == {"restarted"}
            took = await _sync(g, folders=folders)
        assert {s["start_id"]: s["kind"] for s in took["start"]} == made
        for run, _ in jobs:
            (order,) = _orders_of(g, str(_new_run(g, run).id))
            assert (order.state, order.reason) == ("taken", None)

    async def test_a_second_press_makes_none(self, g) -> None:
        """C2, one after the other. The old session is fenced out (§4.5)."""
        async with _session(g.p) as call:
            run, _ = await _job(g, call)
            assert len((await _press(g, call)).json()["starts"]) == 1
            assert await _listed(g, call) == []
            again = await _press(g, call)
            old = await call(g.worker, "POST", f"/projects/agent-runs/{run}/activities",
                             {"type": "thought", "body": "Still here.",
                              "idempotency_key": _key()})
        assert again.json() == {"starts": [], "left": 0}
        assert len(_runs_of(g, run)) == 2
        assert old.status_code == 409, old.text

    async def test_two_presses_at_once_make_one_set(self, g) -> None:
        """C2, at the same moment. No deadlock, and one new run for each job."""
        for _ in range(3):
            async with _session(g.p) as call:
                runs = [(await _job(g, call))[0] for _ in range(3)]
                got = await asyncio.gather(*(_press(g, call) for _ in range(3)))
            assert [r.status_code for r in got] == [200] * 3, [r.text for r in got]
            assert sum(len(r.json()["starts"]) for r in got) == 3
            assert [len(_runs_of(g, run)) for run in runs] == [2, 2, 2]
            for run in runs:  # out of the way of the next round
                _admin(g, "UPDATE pm_agent_runs SET status = 'released', ended_at = now()"
                          " WHERE id = CAST(:r AS uuid)", r=str(_new_run(g, run).id))

    async def test_a_job_that_is_lost_again_starts_again(self, g) -> None:
        """The machine restarts two times. The new run names the run before it."""
        async with _session(g.p) as call:
            run, _ = await _job(g, call)
            await _press(g, call)
            second = str(_new_run(g, run).id)
            (order,) = _orders_of(g, second)
            await _sync(g, folders=[{"label": "repo", "project_id": _project(g, run)}])
            await _sync(g, jobs=[_report(str(order.id))])
            assert await _listed(g, call) == [second]
            got = await _press(g, call)
        (made,) = got.json()["starts"]
        (prompt,) = _acts(g, made["run_id"], "prompt")
        assert prompt.content["body"].endswith(second) and _status(g, second) == "abandoned"


@_DB_GATE
class TestWhatCounts:

    @pytest.mark.parametrize("case", ["silent", "done", "older_lost"])
    async def test_only_a_lost_newest_order_counts(self, g, case) -> None:
        """C3. A ``running`` order of a silent machine never counts, at any
        age. A job that ended another way does not count. A lost order below
        a newer order does not count."""
        async with _session(g.p) as call:
            run, order = await _job(g, call, end=case == "older_lost")
            if case == "silent":
                _order_set(g, order, "made_at = now() - interval '3 days',"
                                     " running_at = now() - interval '3 days'")
                _admin(g, "UPDATE agent_box_health SET foreman_seen_at = now() - interval '3 days'"
                          " WHERE connection_id = CAST(:c AS uuid)", c=g.seat)
            elif case == "done":
                await _sync(g, jobs=[_report(order, result="done")])
            else:
                _admin(g, "INSERT INTO pm_agent_run_starts (organization_id, run_id, task_id,"
                          " member_email, ordered_by, seat_connection_id, agent, state, reason)"
                          " SELECT organization_id, run_id, task_id, member_email, ordered_by,"
                          " seat_connection_id, agent, 'refused', 'room' FROM pm_agent_run_starts"
                          " WHERE id = CAST(:i AS uuid)", i=order)
            await _untouched(g, call, run)

    @pytest.mark.parametrize("case", ["awaiting", "stopping", "completed", "closed_task"])
    async def test_a_run_that_must_stay_gets_no_order(self, g, case) -> None:
        """C4. The agent asked a question, a person pressed Stop, the run is
        over, or the task is closed. Then the machine restarts."""
        async with _session(g.p) as call:
            run, order = await _job(g, call, end=False)
            if case == "awaiting":
                asked = await call(g.worker, "POST", f"/projects/agent-runs/{run}/activities",
                                   {"type": "elicitation", "body": "Drop it?",
                                    "idempotency_key": _key()})
                assert asked.status_code == 201, asked.text
            elif case == "stopping":
                stop = await call(g.alice, "POST", f"/projects/agent-runs/{run}/activities",
                                  {"type": "prompt", "signal": "stop", "body": "Stop.",
                                   "idempotency_key": _key()})
                assert stop.status_code == 201, stop.text
            elif case == "completed":
                _admin(g, "UPDATE pm_agent_runs SET status = 'completed', ended_at = now()"
                          " WHERE id = CAST(:r AS uuid)", r=run)
            else:
                _admin(g, "UPDATE pm_task_statuses s SET category = 'done' FROM pm_tasks t"
                          " JOIN pm_agent_runs r ON r.task_id = t.id"
                          " WHERE s.id = t.status_id AND r.id = CAST(:r AS uuid)", r=run)
            await _sync(g, jobs=[_report(order)])
            assert _orders_of(g, run)[0].result == "lost"
            await _untouched(g, call, run)

    async def test_an_act_after_the_end_keeps_the_run(self, g) -> None:
        """C4. An agent posts after ``ended_at``, so a session works on it."""
        async with _session(g.p) as call:
            run, _ = await _job(g, call)
            assert await _listed(g, call) == [run]
            said = await call(g.worker, "POST", f"/projects/agent-runs/{run}/activities",
                              {"type": "thought", "body": "I live.", "idempotency_key": _key()})
            assert said.status_code == 201, said.text
            await _untouched(g, call, run)


@_DB_GATE
class TestWho:

    async def test_an_agent_and_another_member_are_refused(self, g) -> None:
        """C5. A person only, and only at an own seat."""
        async with _session(g.p) as call:
            run, _ = await _job(g, call)
            for who, code in ((g.worker, "member_only"), (g.bob, "not_your_machine")):
                for verb in ("GET", "POST"):
                    got = await call(who, verb, _path(g))
                    assert got.status_code == 403, got.text
                    assert got.json()["detail"]["error"] == code
            bad = await _press(g, call, seat="nonsense")
        assert bad.status_code == 404
        assert len(_runs_of(g, run)) == 1

    @pytest.mark.parametrize("sets", [
        "revoked_at = now()", "expires_at = now() - interval '1 minute'",
    ], ids=["revoked", "expired"])
    async def test_a_dead_seat_is_refused(self, g, sets) -> None:
        """C5. No Foreman can take an order at a seat with no live connection."""
        async with _session(g.p) as call:
            run, _ = await _job(g, call)
            _admin(g, f"UPDATE agent_connection SET {sets} WHERE id = CAST(:c AS uuid)", c=g.seat)
            for verb in ("GET", "POST"):
                got = await call(g.alice, verb, _path(g))
                assert got.status_code == 403, got.text
                assert got.json()["detail"]["error"] == "not_your_machine"
        assert len(_runs_of(g, run)) == 1

    async def test_two_organizations_never_meet(self, g) -> None:
        """C5. A member of organization B, also one with the address of Alice,
        gets 403 at the seat of organization A."""
        with g.p.admin_engine.begin() as c:
            _member_row(c, g.p.org_b, CAROL_B, "Carol")
        async with _session(g.p) as call:
            run, _ = await _job(g, call)
            for who in (_person(CAROL_B, g.p.org_b), _person(ALICE, g.p.org_b)):
                for verb in ("GET", "POST"):
                    got = await call(who, verb, _path(g))
                    assert got.status_code == 403, got.text
        assert len(_runs_of(g, run)) == 1

    @pytest.mark.parametrize("case", ["hidden", "archived"])
    async def test_a_closed_door_of_the_project_keeps_the_run(self, g, case) -> None:
        """C5. Alice lost the project, or the project is archived."""
        async with _session(g.p) as call:
            run, _ = await _job(g, call)
            who, project = _person(ALICE, g.org, sees_all=False), _project(g, run)
            assert await _listed(g, call, who=who) == [run]
            if case == "hidden":
                # The claim put Alice on the task, and that is a way in too.
                _admin(g, "DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)",
                       p=project)
                _admin(g, "DELETE FROM pm_task_assignees a USING pm_tasks t WHERE t.id = a.task_id"
                          " AND t.project_id = CAST(:p AS uuid)", p=project)
            else:
                _admin(g, "UPDATE pm_projects SET archived_at = now()"
                          " WHERE id = CAST(:p AS uuid)", p=project)
            await _untouched(g, call, run, who=who)

    async def test_the_flag_off_is_404(self, g, monkeypatch) -> None:
        """C8. Also with the flag on for another organization only."""
        async with _session(g.p) as call:
            run, _ = await _job(g, call)
            for orgs in ("", str(g.p.org_b)):
                monkeypatch.setattr(get_settings(), "forge_orgs", orgs)
                for verb in ("GET", "POST"):
                    assert (await call(g.alice, verb, _path(g))).status_code == 404
        assert len(_runs_of(g, run)) == 1


@_DB_GATE
class TestTheLocks:

    async def test_one_conflict_keeps_the_others(self, g, monkeypatch) -> None:
        """C6. The new run of the second job finds another open run. Its
        savepoint rolls back, so that old run stays open with no line."""
        real = agent_runs.hand_run_to_seat
        async with _session(g.p) as call:
            runs = sorted([(await _job(g, call))[0] for _ in range(3)], key=uuid.UUID)

            async def one_fails(db: Any, run: Any, **kw: Any) -> Any:
                made = await real(db, run, **kw)
                return None if str(run.id) == runs[1] else made

            monkeypatch.setattr(agent_runs, "hand_run_to_seat", one_fails)
            got = await _press(g, call)
        assert got.status_code == 200, got.text
        assert len(got.json()["starts"]) == 2 and got.json()["left"] == 1
        assert [_status(g, r) for r in runs] == ["abandoned", "in_progress", "abandoned"]
        assert [len(_runs_of(g, r)) for r in runs] == [2, 1, 2]
        assert [a for a in _acts(g, runs[1], "response") if a.content.get("system")] == []

    async def test_an_act_while_the_press_waits_keeps_the_run(self, g) -> None:
        """C6. An agent write holds the run while the press waits for it. The
        press tests the job again under the lock, and makes nothing."""
        async with _session(g.p) as call:
            run, _ = await _job(g, call)
            with g.p.admin_engine.connect() as c:
                tx = c.begin()
                c.execute(text("UPDATE pm_agent_runs SET last_agent_activity_at ="
                               " clock_timestamp() WHERE id = CAST(:r AS uuid)"), {"r": run})
                press = asyncio.create_task(_press(g, call))
                await asyncio.sleep(1)
                assert not press.done()
                tx.commit()
            got = await asyncio.wait_for(press, 20)
        assert got.json() == {"starts": [], "left": 0}, got.text
        assert len(_runs_of(g, run)) == 1 and _status(g, run) == "in_progress"
