"""FORGE-4c-1 (task 6139): one press gets the job of a silent machine out (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §14.2 FORGE-4c, K1 to K11.

A person answered, and the machine of the agent is silent, so no agent reads
the answer. The person reads the silent jobs and presses one time::

    GET  /projects/agent-seats/silent-jobs
    POST /projects/agent-runs/{run_id}/restart-silent

The tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds. A sync of the Foreman calls
``agent_run_starts.sync_orders``. Each test has two seats of its own.

Without the database every R8 test SKIPS. A skip is not a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py``, and
``B`` is ``routes/box_health.py``.

* K1. ``S`` :func:`start_answer_run` ignores ``to.seat``.
  ``test_one_press_moves_the_job``.
* K2. ``S`` :func:`list_silent_jobs` calls :func:`declare_order_lost`.
  ``test_silence_the_read_and_an_answer_change_nothing``.
* K3. ``B`` ``_SEAT_FACTS_SQL`` reads ``reported_at``, or ``S``
  :func:`_silent_jobs` drops one arm.
  ``test_a_refusal_writes_nothing`` and ``test_a_health_report_hides_nothing``.
* K4. ``S`` :func:`restart_silent_job` drops the test of the member.
  ``test_only_the_person_of_the_run_presses``.
* K5. ``S`` :func:`_silent_target` drops the test of the folder or the silence.
  ``test_a_bad_target_is_refused``.
* K6. ``B`` ``_SEAT_FACTS_SQL`` leaves out a revoked connection.
  ``test_a_revoked_old_seat_can_be_left``.
* K7. ``S`` :func:`restart_silent_job` returns with no raise when no run starts.
  ``test_a_failed_new_run_rolls_lost_back``.
* K8. ``S`` :data:`STOP_RUN_STATUSES` drops ``abandoned``.
  ``test_a_machine_that_comes_back_gets_a_stop``.
* K9. ``S`` :func:`restart_silent_job` drops :data:`_LOCK_LAST_ORDER_SQL`.
  ``test_a_sync_that_reports_the_job_first_refuses_the_press``.
* K10. A second statement stores ``lost``. ``TestOneWriter``.
* K11. A route drops ``_GATES``. ``test_the_flag_off_is_404``.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from gateway.routes.projects import agent_run_starts as starts
from gateway.routes.projects import agent_runs
from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import _connection, _member_row, _person
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _rows, _session
from tests.unit.test_forge_answer_start_r8 import (
    ALICE,
    BOB,
    _acts,
    _answer,
    _key,
    _new_run,
    _order_set,
    _orders_of,
    _project,
    _runs_of,
    _seat,
    _status,
    _sync,
    f,  # noqa: F401 — a fixture
    world,  # noqa: F401 — a fixture
)
from tests.unit.test_forge_recover_r8 import _admin, _job, _report
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

CAROL_B = "forge4c-carol@answer.test"
GATEWAY = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway"
READ = "/projects/agent-seats/silent-jobs"
SECRET = "Yes, drop the blue table."


@pytest.fixture
def g(f, monkeypatch):  # noqa: F811 — a fixture
    """The world of FORGE-6 with two new seats of Alice: ``seat`` holds the
    job, and ``other`` is the machine that she can pick. The read goes over all
    her seats, so the jobs of an earlier test end first."""
    _admin(f, "UPDATE pm_agent_runs SET status = 'released', ended_at = now()"
              " WHERE member_email = :m AND task_id IS NOT NULL AND ended_at IS NULL", m=ALICE)

    def seat(name: str) -> str:
        return _seat(f.p, f.org, ALICE, _connection(f.p, f.org, ALICE, CLIENT_ID, name))
    monkeypatch.setattr(f, "seat", seat("Silent PC"))
    monkeypatch.setattr(f, "other", seat("Live PC"), raising=False)
    return f


def _seen(g: Any, seat: str, ago_s: int) -> None:
    _admin(g, "UPDATE agent_box_health SET foreman_seen_at = now() - make_interval(secs => :s)"
              " WHERE connection_id = CAST(:c AS uuid)", c=seat, s=ago_s)


def _report_of(g: Any, seat: str, *, project: str | None, signed_in: str = "yes",
               cli: str = "claude") -> None:
    """The CLIs and the folders that the Foreman of *seat* reported last."""
    folders = [] if project is None else [{"label": "repo", "project_id": project}]
    _admin(g, "UPDATE agent_box_health SET agents = CAST(:a AS jsonb),"
              " folders = CAST(:f AS jsonb) WHERE connection_id = CAST(:c AS uuid)",
           c=seat, a=json.dumps([{"agent": cli, "signed_in": signed_in}]), f=json.dumps(folders))


def _age_answer(g: Any, run: str, ago_s: int) -> None:
    _admin(g, "UPDATE pm_agent_run_activities SET created_at = now() - make_interval(secs => :s)"
              " WHERE run_id = CAST(:r AS uuid) AND in_reply_to IS NOT NULL", r=run, s=ago_s)


async def _asked(g: Any, call: Any) -> tuple[str, str]:
    """A running job whose agent asked a question. ``(run, order)``."""
    run, order = await _job(g, call, end=False)
    asked = await call(g.worker, "POST", f"/projects/agent-runs/{run}/activities",
                       {"type": "elicitation", "body": "Drop it?", "idempotency_key": _key()})
    assert asked.status_code == 201, asked.text
    return run, order


async def _silent(g: Any, call: Any) -> tuple[str, str]:
    """Then Alice answers, and her machine is silent. The other machine has
    the folder of the project."""
    run, order = await _asked(g, call)
    said = await _answer(call, g.alice, run, body=SECRET)
    assert said.status_code == 201, said.text
    assert _status(g, run) == "in_progress" and _orders_of(g, run)[0].state == "running"
    _age_answer(g, run, 200)
    _seen(g, g.seat, 200)
    _report_of(g, g.other, project=_project(g, run))
    return run, order


async def _press(g: Any, call: Any, run: str, *, who: Any = None, seat: str | None = None) -> Any:
    return await call(who or g.alice, "POST", f"/projects/agent-runs/{run}/restart-silent",
                      {"connection_id": seat or g.other})


async def _listed(g: Any, call: Any, who: Any = None) -> list[dict[str, Any]]:
    got = await call(who or g.alice, "GET", READ)
    assert got.status_code == 200, got.text
    return got.json()["jobs"]


def _snapshot(g: Any, run: str) -> Any:
    """Each order and run of the task, and each line of the run."""
    return ([tuple(o) for r in _runs_of(g, run) for o in _orders_of(g, str(r.id))],
            [tuple(r) for r in _runs_of(g, run)],
            [a.id for a in _acts(g, run, "response")])


async def _refused(g: Any, call: Any, run: str, status: int, code: str | None = None,
                   **press: Any) -> None:
    before = _snapshot(g, run)
    got = await _press(g, call, run, **press)
    assert got.status_code == status, got.text
    if code is not None:
        assert got.json()["detail"]["error"] == code
    assert _snapshot(g, run) == before


def _moved(g: Any, run: str, seat: str) -> Any:
    """The end of each good press. The new order."""
    (old,) = _orders_of(g, run)
    assert (old.state, old.result, old.lease_until, old.reason) == ("ended", "lost", None, None)
    assert old.ended_at is not None and old.moved_from is None
    new = _new_run(g, run)
    assert _status(g, run) == "abandoned"
    assert (new.status, str(new.connection_id), new.member_email) == ("created", seat, ALICE)
    (order,) = _orders_of(g, str(new.id))
    assert (order.state, str(order.seat_connection_id), order.moved_from) == (
        "waiting", seat, None)
    return order


@_DB_GATE
class TestOnePress:

    @pytest.mark.parametrize("state", ["running", "taken"])
    async def test_one_press_moves_the_job(self, g, state) -> None:
        """K1. Also for a ``taken`` order whose lease ended."""
        async with _session(g.p) as call:
            run, order = await _silent(g, call)
            if state == "taken":
                _order_set(g, order, "state = 'taken', lease_until = now() - interval '1 second'")
            (row,) = await _listed(g, call)
            task = (await call(g.alice, "GET", f"/projects/tasks/{row['task_id']}")).json()
            assert set(row) == {"run_id", "task_id", "title", "task_number",
                                "seat_connection_id", "agent", "last_seen_at", "answered_at"}
            assert (row["run_id"], row["seat_connection_id"], row["agent"]) == (
                run, g.seat, "claude")
            assert (row["title"], row["task_number"]) == (task["title"], task["task_number"])
            assert row["last_seen_at"] and row["answered_at"] and SECRET not in json.dumps(row)

            got = await _press(g, call, run)
            assert got.status_code == 201, got.text
            made = _moved(g, run, g.other)
            assert (made.kind, made.agent, made.reason) == ("answer", "claude", None)
            assert (got.json()["id"], got.json()["run_id"], got.json()["state"]) == (
                str(made.id), str(made.run_id), "waiting")
            (prompt,) = _acts(g, str(made.run_id), "prompt")
            assert prompt.content == {"body": f"{starts.HANDOFF_MARKER} {run}", "system": True}
            lines = [a for a in _acts(g, run, "response") if a.content.get("system")]
            assert [(a.content["body"], a.actor) for a in lines] == [
                (starts.DECLARED_LOST_TEXT, ALICE)]
            assert starts.DECLARED_LOST_TEXT.startswith("A person said")
            assert await _listed(g, call) == []
            g.seat = g.other
            took = await _sync(g, folders=[{"label": "repo", "project_id": _project(g, run)}])
        assert [(s["start_id"], s["agent"]) for s in took["start"]] == [(str(made.id), "claude")]

    async def test_a_fix_stays_a_fix(self, g) -> None:
        """K1. Rule B4 of FORGE-12 binds the new run too."""
        async with _session(g.p) as call:
            run, order = await _silent(g, call)
            _order_set(g, order, "kind = 'fix'")
            assert (await _press(g, call, run)).status_code == 201
        assert _moved(g, run, g.other).kind == "fix"

    @pytest.mark.parametrize(("cli", "signed_in", "kept"), [
        ("claude", "unknown", "claude"), ("claude", "no", None), ("codex", "yes", None)])
    async def test_the_target_decides_the_cli(self, g, cli, signed_in, kept) -> None:
        async with _session(g.p) as call:
            run, _ = await _silent(g, call)
            _report_of(g, g.other, project=_project(g, run), cli=cli, signed_in=signed_in)
            assert (await _press(g, call, run)).status_code == 201
        assert _moved(g, run, g.other).agent == kept

    async def test_silence_the_read_and_an_answer_change_nothing(self, g) -> None:
        """K2. At any age: no code acts on silence with no press."""
        async with _session(g.p) as call:
            run, order = await _silent(g, call)
            for days in (0, 30):
                _seen(g, g.seat, 200 + days * 86_400)
                _age_answer(g, run, 200 + days * 86_400)
                _order_set(g, order, f"made_at = now() - interval '{days} days',"
                                     f" running_at = now() - interval '{days} days'")
                before = _snapshot(g, run)
                assert [j["run_id"] for j in await _listed(g, call)] == [run]
                lost = await call(g.alice, "GET", f"/projects/agent-seats/{g.seat}/lost-jobs")
                assert lost.json() == {"jobs": []}
                assert _snapshot(g, run) == before


@_DB_GATE
class TestTheRefusals:

    @pytest.mark.parametrize("case", [
        "seen", "fresh", "acted", "read", "withdrawn", "awaiting", "stopping_run", "completed",
        "waiting", "stopping", "lease", "ended", "older", "closed_task", "archived"])
    async def test_a_refusal_writes_nothing(self, g, case) -> None:
        """K3. 150 seconds and not 179: a slow box must not turn the test."""
        sets = {"waiting": "state = 'waiting'", "stopping": "state = 'stopping'",
                "lease": "state = 'taken', lease_until = now() + interval '2 minutes'",
                "ended": "state = 'ended', result = 'done', ended_at = now()"}
        assert starts.SILENT_ANSWER_AGE_S == agent_oauth.BOX_OFFLINE_AFTER_S == 180
        async with _session(g.p) as call:
            run, order = await _silent(g, call)
            if case in sets:
                _order_set(g, order, sets[case])
            elif case == "seen":
                _seen(g, g.seat, 150)
            elif case == "fresh":
                _age_answer(g, run, 150)
            elif case == "acted":
                said = await call(g.worker, "POST", f"/projects/agent-runs/{run}/activities",
                                  {"type": "thought", "body": "I live.",
                                   "idempotency_key": _key()})
                assert said.status_code == 201, said.text
            elif case == "read":
                read = await call(g.worker, "GET", f"/projects/agent-runs/{run}")
                assert read.status_code == 200, read.text
            elif case == "withdrawn":
                (answer,) = _rows(g.p, "SELECT id FROM pm_agent_run_activities WHERE run_id ="
                                       " CAST(:r AS uuid) AND in_reply_to IS NOT NULL", r=run)
                gone = await call(
                    g.alice, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                    {"answer_id": str(answer.id), "idempotency_key": _key()})
                assert gone.status_code == 200, gone.text
            elif case in ("awaiting", "stopping_run", "completed"):
                _admin(g, "UPDATE pm_agent_runs SET status = :s,"
                          " ended_at = CASE WHEN :s = 'completed' THEN now() END"
                          " WHERE id = CAST(:r AS uuid)", r=run, s=case.removesuffix("_run"))
            elif case == "older":
                _admin(g, "INSERT INTO pm_agent_run_starts (organization_id, run_id, task_id,"
                          " member_email, ordered_by, seat_connection_id, agent, state, reason)"
                          " SELECT organization_id, run_id, task_id, member_email, ordered_by,"
                          " seat_connection_id, agent, 'refused', 'room' FROM pm_agent_run_starts"
                          " WHERE id = CAST(:i AS uuid)", i=order)
            elif case == "closed_task":
                _admin(g, "UPDATE pm_task_statuses s SET category = 'done' FROM pm_tasks t"
                          " JOIN pm_agent_runs r ON r.task_id = t.id"
                          " WHERE s.id = t.status_id AND r.id = CAST(:r AS uuid)", r=run)
            else:
                _admin(g, "UPDATE pm_projects SET archived_at = now()"
                          " WHERE id = CAST(:p AS uuid)", p=_project(g, run))
            assert await _listed(g, call) == []
            await _refused(g, call, run, 409, "not_silent_job")

    async def test_a_health_report_hides_nothing(self, g) -> None:
        """K3. The health runner lives, and the Foreman does not."""
        async with _session(g.p) as call:
            run, _ = await _silent(g, call)
            _admin(g, "UPDATE agent_box_health SET reported_at = now()"
                      " WHERE connection_id = CAST(:c AS uuid)", c=g.seat)
            assert len(await _listed(g, call)) == 1
            assert (await _press(g, call, run)).status_code == 201
        _moved(g, run, g.other)

    async def test_only_the_person_of_the_run_presses(self, g) -> None:
        """K4. No agent, admin, assignee, other member or other organization."""
        with g.p.admin_engine.begin() as c:
            _member_row(c, g.p.org_b, CAROL_B, "Carol")
        bobs = _seat(g.p, g.org, BOB, _connection(g.p, g.org, BOB, CLIENT_ID, "Bob PC"))
        async with _session(g.p) as call:
            run, _ = await _silent(g, call)
            got = await call(g.worker, "GET", READ)
            assert (got.status_code, got.json()["detail"]["error"]) == (403, "member_only")
            await _refused(g, call, run, 403, "member_only", who=g.worker)
            _admin(g, "INSERT INTO pm_task_assignees (organization_id, task_id, assignee,"
                      " assigned_by) SELECT organization_id, task_id, :b, :a FROM pm_agent_runs"
                      " WHERE id = CAST(:r AS uuid)", r=run, b=BOB, a=ALICE)
            for who in (g.bob, _person(BOB, g.org, sees_all=False)):
                assert await _listed(g, call, who) == []
                for seat in (bobs, g.other):
                    await _refused(g, call, run, 403, "not_your_run", who=who, seat=seat)
            for who in (_person(CAROL_B, g.p.org_b), _person(ALICE, g.p.org_b)):
                assert await _listed(g, call, who) == []
                await _refused(g, call, run, 404, who=who)
            for bad in ("nonsense", str(uuid.uuid4())):
                assert (await _press(g, call, bad)).status_code == 404

    async def test_an_order_of_another_member_is_no_job_of_the_caller(self, g) -> None:
        """K4. The order and the run must have the same member."""
        async with _session(g.p) as call:
            run, order = await _silent(g, call)
            _order_set(g, order, f"member_email = '{BOB}'")
            assert await _listed(g, call) == []
            await _refused(g, call, run, 409, "not_silent_job")

    async def test_a_person_who_lost_the_task_gets_404(self, g) -> None:
        async with _session(g.p) as call:
            run, _ = await _silent(g, call)
            who, project = _person(ALICE, g.org, sees_all=False), _project(g, run)
            assert len(await _listed(g, call, who)) == 1
            _admin(g, "DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)",
                   p=project)
            _admin(g, "DELETE FROM pm_task_assignees a USING pm_tasks t WHERE t.id = a.task_id"
                      " AND t.project_id = CAST(:p AS uuid)", p=project)
            assert await _listed(g, call, who) == []
            await _refused(g, call, run, 404, who=who)

    @pytest.mark.parametrize(("case", "status", "code"), [
        ("bobs", 403, "not_your_machine"), ("revoked", 403, "not_your_machine"),
        ("editor", 403, "not_your_machine"), ("no_foreman", 409, "no_foreman"),
        ("silent", 409, "machine_silent"), ("no_folder", 409, "no_folder"),
        ("other_folder", 409, "no_folder")])
    async def test_a_bad_target_is_refused(self, g, case, status, code) -> None:
        """K5. The old order stays ``running``."""
        async with _session(g.p) as call:
            run, _ = await _silent(g, call)
            seat = g.other
            if case == "bobs":
                seat = _seat(g.p, g.org, BOB, _connection(g.p, g.org, BOB, CLIENT_ID, "Bob PC"))
            elif case == "editor":
                seat = g.work
            elif case == "revoked":
                _admin(g, "UPDATE agent_connection SET revoked_at = now()"
                          " WHERE id = CAST(:c AS uuid)", c=seat)
            elif case == "no_foreman":
                _admin(g, "UPDATE agent_box_health SET foreman_seen_at = NULL"
                          " WHERE connection_id = CAST(:c AS uuid)", c=seat)
            elif case == "silent":
                _seen(g, seat, 200)
            else:
                _report_of(g, seat, project=None if case == "no_folder" else str(uuid.uuid4()))
            await _refused(g, call, run, status, code, seat=seat)
            assert _orders_of(g, run)[0].state == "running"

    @pytest.mark.parametrize("sets", [
        "revoked_at = now()", "expires_at = now() - interval '1 minute'",
    ], ids=["revoked", "expired"])
    async def test_a_revoked_old_seat_can_be_left(self, g, sets) -> None:
        """K6. FORGE-8d gives a machine a new token, so the old seat dies."""
        async with _session(g.p) as call:
            run, _ = await _silent(g, call)
            _admin(g, f"UPDATE agent_connection SET {sets} WHERE id = CAST(:c AS uuid)", c=g.seat)
            assert len(await _listed(g, call)) == 1
            await _refused(g, call, run, 403, "not_your_machine", seat=g.seat)
            assert (await _press(g, call, run)).status_code == 201
        _moved(g, run, g.other)

    @pytest.mark.parametrize("body", [
        None, {}, {"connection_id": ""}, {"connection_id": str(uuid.uuid4()), "agent": "codex"},
    ], ids=["none", "empty", "blank", "extra"])
    async def test_a_bad_body_is_422(self, g, body) -> None:
        async with _session(g.p) as call:
            got = await call(g.alice, "POST",
                             f"/projects/agent-runs/{uuid.uuid4()}/restart-silent", body)
        assert got.status_code == 422, got.text

    async def test_the_flag_off_is_404(self, g, monkeypatch) -> None:
        """K11. Also for a bad body, and with the flag on for org B only."""
        async with _session(g.p) as call:
            run, _ = await _silent(g, call)
            before = _snapshot(g, run)
            for orgs in ("", str(g.p.org_b)):
                monkeypatch.setattr(get_settings(), "forge_orgs", orgs)
                assert (await call(g.alice, "GET", READ)).status_code == 404
                for body in ({"connection_id": g.other}, {"nonsense": 1}, None):
                    got = await call(
                        g.alice, "POST", f"/projects/agent-runs/{run}/restart-silent", body)
                    assert got.status_code == 404, got.text
        assert _snapshot(g, run) == before


@_DB_GATE
class TestTheLocks:

    async def test_two_presses_at_once_make_one_run(self, g) -> None:
        """K7. No deadlock, and one new run."""
        for _ in range(3):
            async with _session(g.p) as call:
                run, _ = await _silent(g, call)
                got = await asyncio.gather(*(_press(g, call, run) for _ in range(3)))
            assert sorted(r.status_code for r in got) == [201, 409, 409], [r.text for r in got]
            assert len(_runs_of(g, run)) == 2
            _moved(g, run, g.other)
            _seen(g, g.seat, 0)

    @pytest.mark.parametrize("fault", ["conflict", "error"])
    async def test_a_failed_new_run_rolls_lost_back(self, g, monkeypatch, fault) -> None:
        """K7. No order reads ``lost`` with nothing started."""
        real = agent_runs.hand_run_to_seat

        async def fails(db: Any, run: Any, **kw: Any) -> Any:
            await real(db, run, **kw)
            if fault == "error":
                raise RuntimeError("the insert failed")

        async with _session(g.p) as call:
            run, _ = await _silent(g, call)
            before = _snapshot(g, run)
            monkeypatch.setattr(agent_runs, "hand_run_to_seat", fails)
            if fault == "conflict":
                await _refused(g, call, run, 409, "not_silent_job")
            else:
                with contextlib.suppress(RuntimeError):
                    assert (await _press(g, call, run)).status_code == 500
            assert _snapshot(g, run) == before
            monkeypatch.setattr(agent_runs, "hand_run_to_seat", real)
            assert (await _press(g, call, run)).status_code == 201
        _moved(g, run, g.other)

    async def test_a_sync_that_reports_the_job_first_refuses_the_press(self, g) -> None:
        """K9. The sync holds the order and its machine record committed. The
        press waits for the order, and then it sees that the machine is back."""
        async with _session(g.p) as call:
            run, order = await _silent(g, call)
            before = _snapshot(g, run)
            with g.p.admin_engine.connect() as sync:
                trans = sync.begin()
                sync.execute(text("SELECT id FROM pm_agent_run_starts WHERE id = CAST(:i AS uuid)"
                                  " FOR NO KEY UPDATE"), {"i": order})
                press = asyncio.create_task(_press(g, call, run))
                await asyncio.sleep(1)
                assert not press.done()
                _seen(g, g.seat, 0)
                trans.commit()
            got = await asyncio.wait_for(press, 30)
        assert got.status_code == 409, got.text
        assert _snapshot(g, run) == before

    async def test_a_sync_that_waits_for_the_press_gets_a_stop(self, g, monkeypatch) -> None:
        """K9. The press holds the order, and the sync reports the job."""
        real, inside, go = agent_runs.hand_run_to_seat, asyncio.Event(), asyncio.Event()

        async def slow(db: Any, run: Any, **kw: Any) -> Any:
            inside.set()
            await go.wait()
            return await real(db, run, **kw)

        monkeypatch.setattr(agent_runs, "hand_run_to_seat", slow)
        async with _session(g.p) as call:
            run, order = await _silent(g, call)
            press = asyncio.create_task(_press(g, call, run))
            await asyncio.wait_for(inside.wait(), 30)
            sync = asyncio.create_task(_sync(g, jobs=[_report(order, "running", None)]))
            await asyncio.sleep(1)
            assert not sync.done()
            go.set()
            got, answer = await asyncio.wait_for(asyncio.gather(press, sync), 30)
        assert got.status_code == 201, got.text
        assert answer["stop"] == [{"start_id": order}]
        _moved(g, run, g.other)

    @pytest.mark.parametrize("state", ["running", "ended"])
    async def test_a_sync_and_a_press_at_once_do_not_deadlock(self, g, state) -> None:
        """K9. An ``ended`` report of the same moment makes the new run itself,
        or it finds the run of the press. Never two."""
        for _ in range(4):
            async with _session(g.p) as call:
                run, order = await _silent(g, call)
                job = _report(order, state, "done" if state == "ended" else None)
                got, _ = await asyncio.wait_for(asyncio.gather(
                    _press(g, call, run), _sync(g, jobs=[job])), 60)
                assert got.status_code in (201, 409), got.text
                assert len(_runs_of(g, run)) == (2 if state == "ended" else
                                                 {201: 2, 409: 1}[got.status_code])
                if got.status_code == 201:
                    _moved(g, run, g.other)
                    after = await _sync(g, jobs=[_report(order, "running", None)])
                    assert after["stop"] == [{"start_id": order}]
                # Out of the way of the next round.
                _admin(g, "UPDATE pm_agent_runs SET status = 'released', ended_at = now()"
                          " WHERE status IN ('created', 'in_progress') AND task_id ="
                          " (SELECT task_id FROM pm_agent_runs WHERE id = CAST(:r AS uuid))",
                       r=run)
                _seen(g, g.seat, 0)


@_DB_GATE
class TestTheMachineComesBack:

    async def test_a_machine_that_comes_back_gets_a_stop(self, g) -> None:
        """K8. Also from a new connection of the same machine. ``ended`` then
        changes nothing, and the old agent is fenced out."""
        async with _session(g.p) as call:
            run, order = await _silent(g, call)
            assert (await _press(g, call, run)).status_code == 201
            made, old = _moved(g, run, g.other), g.seat
            g.seat = _seat(g.p, g.org, ALICE,
                           _connection(g.p, g.org, ALICE, CLIENT_ID, "New token"))
            for seat in (g.seat, old):
                g.seat = seat
                back = await _sync(g, jobs=[_report(order, "running", None)])
                assert back == {"start": [], "stop": [{"start_id": order}]}
            said = await call(g.worker, "POST", f"/projects/agent-runs/{run}/activities",
                              {"type": "thought", "body": "I am back.", "idempotency_key": _key()})
            assert said.status_code == 409, said.text
            claim = await call(g.worker, "POST", f"/projects/tasks/{made.task_id}/claim",
                               {"start_order": order})
            assert claim.status_code == 409, claim.text
            assert claim.json()["detail"]["error"] == "start_order_refused"
            before = _snapshot(g, run)
            done = await _sync(g, jobs=[_report(order, result="done")])
        assert done == {"start": [], "stop": []}
        assert _snapshot(g, run) == before and len(_runs_of(g, run)) == 2

    async def test_the_same_seat_waits_for_the_old_job(self, g) -> None:
        """K8. The person picks the silent machine again. It needs no folder
        in its last report, because the order waits there."""
        async with _session(g.p) as call:
            run, order = await _silent(g, call)
            assert (await _press(g, call, run, seat=g.seat)).status_code == 201
            made = _moved(g, run, g.seat)
            folders = [{"label": "repo", "project_id": _project(g, run)}]
            back = await _sync(g, jobs=[_report(order, "running", None)], folders=folders)
            assert back == {"start": [], "stop": [{"start_id": order}]}
            assert _orders_of(g, str(made.run_id))[0].reason == starts.WAIT_LINE
            await _sync(g, jobs=[_report(order, result="stopped")])
            took = await _sync(g, folders=folders)
        assert [s["start_id"] for s in took["start"]] == [str(made.id)]
        (old,) = _orders_of(g, run)
        assert (old.state, old.result) == ("ended", "lost")


class TestOneWriter:
    """K10. One statement of the gateway stores ``lost`` by itself."""

    def test_one_statement_stores_lost(self) -> None:
        writes = {name: sql for name, sql in vars(starts).items()
                  if isinstance(sql, str) and "UPDATE pm_agent_run_starts" in sql}
        assert {n for n, sql in writes.items() if "'lost'" in sql} == {"_DECLARE_LOST_SQL"}
        assert "result = CAST(:result AS text)" in writes["_JOB_ENDED_SQL"]
        assert {n for n, sql in writes.items() if "result = " in sql.split(" WHERE ")[0]} == {
            "_DECLARE_LOST_SQL", "_JOB_ENDED_SQL"}

    def test_no_other_module_writes_an_order(self) -> None:
        writers = [p.name for p in GATEWAY.rglob("*.py")
                   for source in [p.read_text(encoding="utf-8")]
                   if "UPDATE pm_agent_run_starts" in source
                   or "INSERT INTO pm_agent_run_starts" in source]
        assert writers == ["agent_run_starts.py"]

    def test_only_the_press_declares_a_job_lost(self) -> None:
        """The callers, by the syntax tree. FORGE-20 adds its own name here,
        and it calls the same function."""
        users: dict[str, set[str]] = {}
        for path in GATEWAY.rglob("*.py"):
            for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                for node in ast.walk(fn):
                    name = getattr(node, "id", None) or getattr(node, "attr", None)
                    if name in ("_DECLARE_LOST_SQL", "declare_order_lost", "_JOB_ENDED_SQL"):
                        users.setdefault(name, set()).add(fn.name)
        assert users == {"_DECLARE_LOST_SQL": {"declare_order_lost"},
                         "declare_order_lost": {"restart_silent_job"},
                         "_JOB_ENDED_SQL": {"_apply_job"}}
