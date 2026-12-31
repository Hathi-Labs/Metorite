"""FORGE-5 (task 5958): the claim with a start order, and one starter for each run (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §4.6 "The claim", §4.9 "One
starter" and §14.2 FORGE-5 (Done when).

A person starts an agent at a seat (FORGE-3b). The run opens ``created`` with
the stamp of the seat: the seat connection and no session key. Its order
reads ``waiting``. Then:

1. ``claim_task`` takes ``start_order``. While ``FORGE_ORGS`` holds the org,
   an order of the session member, of this task, and in the DERIVED state
   ``taken`` or ``running`` (``agent_run_starts._STATE_SQL``) lets the agent
   take the run. The run moves to the caller's connection, stamp and session,
   and ``created`` moves to ``in_progress``.
2. An order whose run is ``stopped``, ``abandoned`` or ``released`` is 409
   ``start_order_stopped`` (task 7348), except a released run whose job is ``done``.
   Any other order is 409 ``start_order_refused``: another member, an ended
   order, an order that the read derives as ``cancelled``, another task, an
   unknown id, and an order of another organization (FORCE RLS).
3. The ``needs_agent`` list hides a run only when its order is ``taken``,
   ``running`` or ``stopping`` by the derived state. A ``waiting`` order keeps
   the run on the list, because no Foreman may exist. So the answer watcher
   of task 1731 still starts it.
4. With ``FORGE_ORGS`` off, the claim ignores ``start_order`` and the list
   adds no clause.
5. After the claim, a second session gets ``task_held``, with or without an
   order. The claim never writes the order.

The R8 tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds.

Run::

    ~/lanes/r8run uv run pytest tests/unit/test_forge_claim_r8.py -v -rxs

Without the database every R8 test SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py``,
``R`` is ``routes/projects/agent_runs.py`` and ``T`` is
``routes/projects/tasks.py``.

* K1. ``S`` :data:`HIDE_STATES` adds ``waiting``.
  ``test_a_run_started_at_a_seat_with_no_foreman_stays_on_the_list`` and
  ``test_the_hide_states_leave_out_waiting``. This is the red-first case.
* K2. ``S`` reads the stored ``s.state``, not the derived state.
  ``test_a_stale_order_hides_nothing[taken]`` and
  ``test_a_refused_order_gets_409_and_changes_nothing[cancelled_old]``.
* K3. ``S`` :func:`claim_with_order` drops the member check.
  ``test_a_refused_order_gets_409_and_changes_nothing[other_member]``.
* K4. ``S`` :func:`claim_with_order` drops the task check.
  ``test_a_refused_order_gets_409_and_changes_nothing[other_task]``.
* K5a. ``R`` :func:`take_seat_run` drops only the session half of the guard
  of the seat stamp (``session_key IS NULL``, in Python and in SQL).
  ``test_a_seat_run_that_a_session_holds_is_not_taken``.
* K5b. ``R`` :func:`take_seat_run` drops only the connection half of the
  guard (the run on the seat connection, in Python and in SQL).
  ``test_a_run_on_another_connection_is_not_taken``.
* K6. ``S`` :func:`claim_with_order` drops the flag test.
  ``test_with_the_flag_off_the_claim_and_the_list_are_as_before``.
* K7. ``T`` ``claim_task`` calls the order after ``lock_task``.
  ``test_the_lock_order_is_the_run_then_the_order_then_the_task_row``.
* K8. ``S`` :func:`claim_with_order` drops the test of the closed run.
  ``test_a_claim_after_cancel_opens_no_new_run``. With the test of the state
  first, its cases ``taken`` and ``stopping`` go red.
* K9. ``S`` :func:`claim_with_order` tests the closed run before the member
  and the task. ``test_a_foreign_order_does_not_tell_that_its_run_ended``.
* K11. ``R`` :func:`take_seat_run` drops the call of ``_lease_over``.
  ``test_an_agent_that_comes_back_goes_on_with_its_run``. When ``_lease_over``
  is always true, ``test_after_the_claim_a_second_session_gets_task_held``.
* K13. ``R`` ``_lease_over`` drops the test of the connection.
  ``test_after_the_lease_another_connection_takes_the_task_over``.
* K14. ``S`` :func:`_must_stop` leaves out ``stopping``, or the own session.
  ``test_a_stop_during_the_sleep_opens_no_new_run``. Or a run with no key:
  ``test_a_stopping_run_with_no_key_is_the_callers_own``.
* K15. ``R`` :func:`take_seat_run` calls each answer unread, or a NULL clock.
  ``test_a_run_that_no_agent_worked_on_reads_working``.
* K12. ``R`` :func:`take_seat_run` moves ``last_agent_activity_at`` always.
  ``test_an_answer_during_the_sleep_stays_unread``.
* K10. ``S`` :func:`_released_and_ended` is always false, or it drops one of
  its three conditions. ``test_an_ended_order_of_a_closed_run``.
"""

from __future__ import annotations

import inspect
import itertools
import secrets
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import agent_run_starts as starts
from gateway.routes.projects import agent_runs, tasks
from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, VIA, _rows, _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ALICE = "forge5-alice@claim.test"
BOB = "forge5-bob@claim.test"
CARL = "forge5-carl@claim.test"   # a member of org B

_numbers = itertools.count(59_580)


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic
# ═══════════════════════════════════════════════════════════════════════════


class TestTheShape:

    def test_the_hide_states_leave_out_waiting(self) -> None:
        """§4.9 as agreed: only an order that a Foreman holds hides its run."""
        assert starts.HIDE_STATES == ("taken", "running", "stopping")
        assert starts.CLAIM_STATES == ("taken", "running")
        assert "'waiting')" not in starts.ONE_STARTER_SQL.split("THEN 'cancelled'")[1]
        # The clause reads the derived state, never the stored column alone.
        assert starts._STATE_SQL in starts.ONE_STARTER_SQL

    def test_the_body_takes_the_order_as_an_id(self) -> None:
        field = tasks.ClaimIn.model_fields["start_order"]
        assert field.default is None and not field.is_required()
        assert tasks.CLAIM_START_ORDER_REFUSED == "start_order_refused"
        assert {tasks.CLAIM_START_ORDER_REFUSED,
                tasks.CLAIM_START_ORDER_STOPPED} <= tasks.CLAIM_REFUSALS

    def test_the_lock_order_is_the_run_then_the_order_then_the_task_row(self) -> None:
        source = inspect.getsource(tasks.claim_task)
        marks = ("forge_starts.claim_with_order(", "open_run_for_claim(", "lock_task(db")
        at = [source.index(m) for m in marks]
        assert at == sorted(at), dict(zip(marks, at, strict=True))
        claim = inspect.getsource(starts.claim_with_order)
        marks = ("_ORDER_RUN_SQL", "_lock_run(", "_CLAIM_ORDER_SQL", "take_seat_run(")
        at = [claim.index(m) for m in marks]
        assert at == sorted(at), dict(zip(marks, at, strict=True))
        assert "_member(user)" in claim and "payload" not in claim

    def test_the_claim_never_writes_the_order(self) -> None:
        """One writer of the table (FORGE-3): the claim reads the order only."""
        for sql in (starts._ORDER_RUN_SQL, starts._CLAIM_ORDER_SQL, starts.ONE_STARTER_SQL):
            assert sql.lstrip().startswith(("SELECT", "NOT EXISTS")), sql
        assert "pm_agent_run_starts" not in agent_runs._TAKE_SEAT_RUN_SQL
        take = inspect.getsource(agent_runs.take_seat_run)
        assert "_agent_connection(user)" in take and "_agent_session(user)" in take


# ═══════════════════════════════════════════════════════════════════════════
# R8: the world
# ═══════════════════════════════════════════════════════════════════════════


def _seat(p: Any, org: str, member: str, connection: str) -> str:
    """One machine record (a seat) of *member* on *connection*."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO agent_box_health (organization_id, connection_id, member_email,"
            " foreman_seen_at)"
            " VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :m, now()) ON CONFLICT DO NOTHING"),
            {"o": org, "c": connection, "m": member})
    return connection


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    ns = SimpleNamespace(p=p, org=p.org_a)
    with p.admin_engine.begin() as c:
        _member_row(c, p.org_a, ALICE, "Alice F5")
        _member_row(c, p.org_a, BOB, "Bob F5")
        _member_row(c, p.org_b, CARL, "Carl F5")
    # Alice's seat: a connection with a machine record. Her CLI session signs
    # in through another connection of the same client.
    ns.seat = _seat(p, p.org_a, ALICE, _connection(p, p.org_a, ALICE, CLIENT_ID, "Seat"))
    ns.work = _connection(p, p.org_a, ALICE, CLIENT_ID, "Claude Code")
    ns.seat_carl = _seat(p, p.org_b, CARL, _connection(p, p.org_b, CARL, CLIENT_ID, "Seat"))
    ns.alice = _person(ALICE, p.org_a)
    ns.carl = _person(CARL, p.org_b)
    return ns


@pytest.fixture
def f(world, monkeypatch):
    """The world with the runs flag and the Forge flag on."""
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
    monkeypatch.setattr(get_settings(), "forge_orgs", "*")
    return world


def _session_key() -> str:
    """An MCP session key in the shape of migration 302: 22 characters."""
    return secrets.token_urlsafe(16)


def _watcher(f: Any) -> Any:
    """An agent session at the seat itself: the answer watcher of task 1731."""
    return _in_session(_agent(ALICE, f.org, f.seat, VIA), _session_key())


def _worker(f: Any, connection: str | None = None) -> Any:
    """An agent session of Alice on another connection than the seat."""
    return _in_session(_agent(ALICE, f.org, connection or f.work, VIA), _session_key())


async def _start(f: Any, call: Any, task: str) -> tuple[str, str]:
    """Alice starts an agent at her seat: the run and its order."""
    got = await call(f.alice, "POST", f"/projects/tasks/{task}/agent-runs",
                     {"connection_id": f.seat, "body": "Fix it."})
    assert got.status_code == 201, got.text
    body = got.json()
    assert body["run"]["status"] == "created"
    assert body["start"]["state"] == "waiting"
    return body["run"]["id"], body["start"]["id"]


def _order_set(f: Any, order: str, sets: str) -> None:
    """A write of the Foreman, as the admin: FORGE-4 is not built yet."""
    with f.p.admin_engine.begin() as c:
        c.execute(text(f"UPDATE pm_agent_run_starts SET {sets} WHERE id = CAST(:i AS uuid)"),
                  {"i": order})


def _run(f: Any, run: str) -> Any:
    return _rows(f.p, "SELECT status, connection_id, client_via, session_key, started_at"
                      " FROM pm_agent_runs WHERE id = CAST(:r AS uuid)", r=run)[0]


def _order_row(f: Any, order: str) -> tuple[Any, ...]:
    return tuple(_rows(f.p, "SELECT * FROM pm_agent_run_starts WHERE id = CAST(:i AS uuid)",
                       i=order)[0])


async def _needs_agent(call: Any, who: Any, task: str) -> list[dict[str, Any]]:
    got = await call(who, "GET", f"/projects/agent-runs?needs_agent=true&task_id={task}")
    assert got.status_code == 200, got.text
    return got.json()["rows"]


async def _claim(call: Any, who: Any, task: str, order: str | None = None) -> Any:
    body = {"start_order": order} if order is not None else {}
    return await call(who, "POST", f"/projects/tasks/{task}/claim", body)


def _task(f: Any) -> str:
    return _seed_task(f.p, f.org, ALICE, n=next(_numbers), grant=ALICE)


def _runs(f: Any, task: str) -> list[tuple[str, str]]:
    return [(str(r.id), r.status) for r in _rows(
        f.p, "SELECT id, status FROM pm_agent_runs WHERE task_id = CAST(:t AS uuid)", t=task)]


def _asleep(f: Any, run: str, status: str) -> None:
    """The run in *status*, with no sign of its agent for longer than each lease."""
    with f.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET status = :s, last_activity_at = now() - interval '30 hours',"
            " last_agent_activity_at = now() - interval '30 hours', waiting_on = 'ci',"
            " waiting_until = now() - interval '29 hours'"
            " WHERE id = CAST(:r AS uuid)"), {"s": status, "r": run})


def _held_by_seat(f: Any, run: str) -> None:
    row = _run(f, run)
    assert row.status == "created", row
    assert str(row.connection_id) == f.seat and row.session_key is None, row


def _assigned(f: Any, task: str) -> int:
    return len(_rows(f.p, "SELECT 1 FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid)"
                          " AND assignee = :a", t=task, a=ALICE))


# ═══════════════════════════════════════════════════════════════════════════
# R8
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
class TestOneStarterForEachRun:
    """§4.9 and the agreed read clause."""

    async def test_a_run_started_at_a_seat_with_no_foreman_stays_on_the_list(self, f) -> None:
        """The trap of the first spec text. With the flag on, a member with a
        machine record starts at the seat, and no Foreman runs. The order
        stays ``waiting``. The run must stay on the ``needs_agent`` list with
        the reason ``queued``, or nobody starts it."""
        task = _task(f)
        async with _session(f.p) as call:
            run, _ = await _start(f, call, task)
            rows = await _needs_agent(call, _watcher(f), task)
        assert [(r["id"], r["needs_agent"]) for r in rows] == [(run, "queued")]

    @pytest.mark.parametrize("state", ["taken", "running", "stopping"])
    async def test_an_order_that_a_foreman_holds_hides_the_run(self, f, state) -> None:
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, f"state = '{state}'")
            rows = await _needs_agent(call, _watcher(f), task)
            every = await call(_watcher(f), "GET", f"/projects/agent-runs?task_id={task}")
        assert rows == []
        # The run itself stays readable. Only the needs_agent list leaves it out.
        assert [r["id"] for r in every.json()["rows"]] == [run]
        assert every.json()["rows"][0]["needs_agent"] == "queued"

    @pytest.mark.parametrize("state", ["waiting", "taken"])
    async def test_a_stale_order_hides_nothing(self, f, state) -> None:
        """An order 25 hours old that never ran reads ``cancelled``. So it
        hides nothing, whatever its stored state says."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, f"state = '{state}', made_at = now() - interval '25 hours'")
            rows = await _needs_agent(call, _watcher(f), task)
        assert [r["id"] for r in rows] == [run]


@_DB_GATE
class TestTheClaimWithAStartOrder:
    """§4.6 and the Done when of FORGE-5."""

    async def test_a_watcher_claims_a_run_with_a_waiting_order(self, f) -> None:
        """A session at the seat itself claims with no order, as today."""
        task = _task(f)
        watcher = _watcher(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            before = _order_row(f, order)
            got = await _claim(call, watcher, task)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] == run
        row = _run(f, run)
        assert str(row.connection_id) == f.seat
        assert row.session_key == watcher.agent.session_key
        assert _order_row(f, order) == before

    @pytest.mark.parametrize("state", ["taken", "running"])
    async def test_the_claim_with_a_live_order_takes_the_run(self, f, state) -> None:
        task = _task(f)
        worker = _worker(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, f"state = '{state}'")
            before = _order_row(f, order)
            got = await _claim(call, worker, task, order)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] == run
        row = _run(f, run)
        assert row.status == "in_progress"
        assert str(row.connection_id) == f.work
        assert row.client_via == VIA
        assert row.session_key == worker.agent.session_key
        assert row.started_at is not None
        # The claim only reads the order (one writer, FORGE-3).
        assert _order_row(f, order) == before
        assert _assigned(f, task) == 1

    @pytest.mark.parametrize("case", [
        "other_member", "ended", "waiting", "cancelled_old", "other_task", "unknown",
        "other_org"])
    async def test_a_refused_order_gets_409_and_changes_nothing(self, f, case) -> None:
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            claimed, sent = task, order
            if case == "other_member":
                _order_set(f, order, f"state = 'taken', member_email = '{BOB}'")
            elif case == "ended":
                _order_set(f, order, "state = 'ended', result = 'done', ended_at = now()")
            elif case == "cancelled_old":
                _order_set(f, order, "state = 'taken', made_at = now() - interval '25 hours'")
            elif case == "other_task":
                _order_set(f, order, "state = 'taken'")
                claimed = _task(f)
            elif case == "unknown":
                sent = str(uuid.uuid4())
            elif case == "other_org":
                carl_task = _seed_task(f.p, f.p.org_b, CARL, n=next(_numbers), grant=CARL)
                made = await call(f.carl, "POST", f"/projects/tasks/{carl_task}/agent-runs",
                                  {"connection_id": f.seat_carl, "body": "Fix it."})
                assert made.status_code == 201, made.text
                sent = made.json()["start"]["id"]
                _order_set(f, sent, "state = 'taken'")
            before = _order_row(f, order)
            got = await _claim(call, _worker(f), claimed, sent)
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == "start_order_refused"
        _held_by_seat(f, run)
        assert _order_row(f, order) == before
        # The refusal rolls the assignee key back.
        assert _assigned(f, claimed) == 0

    @pytest.mark.parametrize("state", ["taken", "running", "stopping"])
    async def test_a_claim_after_cancel_opens_no_new_run(self, f, state) -> None:
        """Task 7348, K8. The Foreman holds the order, and the agent did not claim
        yet. The member presses Cancel, and then the agent claims. The next sync
        stops that agent, so its claim must open no run. The code must be the one
        that says stop in each state: the text of ``start_order_refused`` says to
        claim again, and that claim opens the run. ``stopping`` is the state after
        the first sync that follows the Cancel."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'" if state == "stopping"
                       else f"state = '{state}'")
            done = await call(f.alice, "POST", f"/projects/agent-runs/{run}/release",
                              {"expected_status": "created"})
            assert done.status_code == 200, done.text
            if state == "stopping":
                _order_set(f, order, "state = 'stopping'")
            before = _order_row(f, order)
            got = await _claim(call, _worker(f), task, order)
        runs = _rows(f.p, "SELECT id, status FROM pm_agent_runs"
                          " WHERE task_id = CAST(:t AS uuid)", t=task)
        assert [(str(r.id), r.status) for r in runs] == [(run, "released")]
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == "start_order_stopped"
        assert _order_row(f, order) == before
        assert _assigned(f, task) == 0

    @pytest.mark.parametrize("status, state, result, code", [
        ("released", "ended", "done", "start_order_refused"),
        ("released", "ended", "lost", "start_order_stopped"),
        ("released", "ended", "stopped", "start_order_stopped"),
        ("released", "ended", "failed", "start_order_stopped"),
        ("released", "ended", "limit", "start_order_stopped"),
        ("released", "ended", "signed_out", "start_order_stopped"),
        ("released", "ended", None, "start_order_stopped"),
        ("abandoned", "ended", "done", "start_order_stopped"),
        ("released", "stopping", None, "start_order_stopped"),
        ("released", "stopping", "done", "start_order_stopped")])
    async def test_an_ended_order_of_a_closed_run(
            self, f, status, state, result, code) -> None:
        """Task 7348, K10. The agent gave the task back and its job is ``done``,
        but its session is open. A person goes on in it. No sync stops that job,
        so the agent may claim again with no order, and that claim works. Each
        other result reads stop, because that session can be closed later."""
        task = _task(f)
        worker = _worker(f)
        sets = f"state = '{state}', result = " + (f"'{result}'" if result else "NULL")
        if state == "ended":
            sets += ", ended_at = now()"
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, sets)
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET status = :s, ended_at = now()"
                               " WHERE id = CAST(:r AS uuid)"), {"s": status, "r": run})
            got = await _claim(call, worker, task, order)
            assert got.status_code == 409, got.text
            assert got.json()["detail"]["error"] == code
            if code == "start_order_refused":
                again = await _claim(call, worker, task)
                assert again.status_code == 200, again.text
                assert again.json()["agent_run_id"] != run

    @pytest.mark.parametrize("case", ["other_member", "other_task"])
    async def test_a_foreign_order_does_not_tell_that_its_run_ended(self, f, case) -> None:
        """Task 7348, K9. The member and the task come before the state of the run."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            done = await call(f.alice, "POST", f"/projects/agent-runs/{run}/release",
                              {"expected_status": "created"})
            assert done.status_code == 200, done.text
            if case == "other_member":
                _order_set(f, order, f"member_email = '{BOB}'")
            got = await _claim(call, _worker(f),
                               _task(f) if case == "other_task" else task, order)
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == "start_order_refused"

    @pytest.mark.parametrize("status, code", [
        ("stopping", 409), ("stopped", 409), ("abandoned", 409), ("released", 409),
        ("completed", 200), ("failed", 200)])
    async def test_a_running_order_of_a_closed_run(self, f, status, code) -> None:
        """Task 7348. The claim is refused exactly when the next sync stops the
        job (``STOP_RUN_STATUSES``). An agent that finished may claim again."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET status = :s, ended_at ="
                               " CASE WHEN :s = 'stopping' THEN NULL ELSE now() END"
                               " WHERE id = CAST(:r AS uuid)"), {"s": status, "r": run})
            got = await _claim(call, _worker(f), task, order)
        assert got.status_code == code, got.text
        if code == 409:
            assert got.json()["detail"]["error"] == "start_order_stopped"

    @pytest.mark.parametrize("with_order", [True, False])
    async def test_after_the_claim_a_second_session_gets_task_held(
            self, f, with_order) -> None:
        task = _task(f)
        first = _worker(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            got = await _claim(call, first, task, order)
            assert got.status_code == 200, got.text
            second = await _claim(call, _worker(f), task, order if with_order else None)
            at_seat = await _claim(call, _watcher(f), task, order if with_order else None)
        for refused in (second, at_seat):
            assert refused.status_code == 409, refused.text
            assert refused.json()["detail"]["error"] == "task_held"
        row = _run(f, run)
        assert str(row.connection_id) == f.work
        assert row.session_key == first.agent.session_key

    async def test_a_seat_run_that_a_session_holds_is_not_taken(self, f) -> None:
        """K5a. The watcher at the seat claims first, so the run keeps the
        seat connection and takes a session key. A later order does not let
        another session take the run from that session."""
        task = _task(f)
        watcher = _watcher(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            first = await _claim(call, watcher, task)
            assert first.status_code == 200, first.text
            _order_set(f, order, "state = 'taken'")
            got = await _claim(call, _worker(f), task, order)
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == "task_held"
        row = _run(f, run)
        assert str(row.connection_id) == f.seat
        assert row.session_key == watcher.agent.session_key

    async def test_a_run_on_another_connection_is_not_taken(self, f) -> None:
        """K5b. Another connection holds the run, with no session key. A
        live order does not move the run off that connection."""
        task = _task(f)
        other = _connection(f.p, f.org, ALICE, CLIENT_ID, "Claude Code")
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET connection_id = CAST(:c AS uuid)"
                               " WHERE id = CAST(:r AS uuid)"), {"c": other, "r": run})
            _order_set(f, order, "state = 'taken'")
            got = await _claim(call, _worker(f), task, order)
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == "task_held"
        row = _run(f, run)
        assert str(row.connection_id) == other and row.session_key is None
        assert row.status == "created"

    @pytest.mark.parametrize("status", ["in_progress", "awaiting"])
    async def test_an_agent_that_comes_back_goes_on_with_its_run(self, f, status) -> None:
        """Task 7404, K11. The laptop slept longer than the lease, and nobody took
        the task. The client signed in to the MCP server again, so the agent has a
        new session key. Its claim with the order goes on with the same run. A new
        run would lose its agent, because the order names the old one."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            got = await _claim(call, _worker(f), task, order)
            assert got.status_code == 200, got.text
            _asleep(f, run, status)
            before, back = _order_row(f, order), _worker(f)
            got = await _claim(call, back, task, order)
            assert got.status_code == 200, got.text
            assert got.json()["agent_run_id"] == run
            if status == "in_progress":
                read = await call(f.alice, "GET", f"/projects/agent-runs/{run}")
                assert (read.json().get("run") or read.json())["state"] == "working"
            other = await _claim(call, _worker(f), task, order)
        assert _runs(f, task) == [(run, status)]
        assert _run(f, run).session_key == back.agent.session_key
        assert _order_row(f, order) == before
        # The wait of the old session is over, so the run does not read stale.
        [row] = _rows(f.p, "SELECT waiting_on, waiting_until FROM pm_agent_runs"
                           " WHERE id = CAST(:r AS uuid)", r=run)
        assert tuple(row) == (None, None)
        # The claim renewed the lease, so a third session finds a holder.
        assert other.status_code == 409, other.text
        assert other.json()["detail"]["error"] == "task_held"

    async def test_after_the_lease_another_connection_takes_the_task_over(self, f) -> None:
        """Task 7404, K13. Another sign-in is no proof of the same agent, and the
        old session must read that it lost the task. So the old run is abandoned."""
        task = _task(f)
        other = _connection(f.p, f.org, ALICE, CLIENT_ID, "Claude Code")
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            assert (await _claim(call, _worker(f), task, order)).status_code == 200
            _asleep(f, run, "in_progress")
            got = await _claim(call, _worker(f, other), task, order)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] != run
        assert (run, "abandoned") in _runs(f, task)

    async def test_a_run_that_no_agent_worked_on_reads_working(self, f) -> None:
        """Task 7404, K15. A session took the run and did nothing, and its lease
        ended. The next session with the order reads ``working``: no agent asked,
        so no answer waits."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            assert (await _claim(call, _worker(f), task, order)).status_code == 200
            _asleep(f, run, "in_progress")
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET last_agent_activity_at = NULL"
                               " WHERE id = CAST(:r AS uuid)"), {"r": run})
            got = await _claim(call, _worker(f), task, order)
            assert got.json()["agent_run_id"] == run, got.text
            read = await call(f.alice, "GET", f"/projects/agent-runs/{run}")
        assert (read.json().get("run") or read.json())["state"] == "working", read.text

    async def test_a_stopping_run_with_no_key_is_the_callers_own(self, f) -> None:
        """Task 7404, K14. An agent with no MCP session, and a run whose key a
        Resume cleared. The gate gives that run, so the agent can finish it."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            assert (await _claim(call, _worker(f), task, order)).status_code == 200
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET status = 'stopping',"
                               " session_key = NULL WHERE id = CAST(:r AS uuid)"), {"r": run})
            got = await _claim(call, _worker(f), task, order)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] == run
        assert _runs(f, task) == [(run, "stopping")]

    @pytest.mark.parametrize("same", [True, False])
    async def test_a_stop_during_the_sleep_opens_no_new_run(self, f, same) -> None:
        """Task 7404, K14. The member pressed Stop, and then the laptop slept. The
        agent that comes back reads stop. The session of the run itself still gets
        its own run, so it can finish it."""
        task, first = _task(f), _worker(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            assert (await _claim(call, first, task, order)).status_code == 200
            _asleep(f, run, "stopping")
            got = await _claim(call, first if same else _worker(f), task, order)
        assert _runs(f, task) == [(run, "stopping")]
        if same:
            assert got.status_code == 200 and got.json()["agent_run_id"] == run, got.text
        else:
            assert got.status_code == 409, got.text
            assert got.json()["detail"]["error"] == "start_order_stopped"

    async def test_an_answer_during_the_sleep_stays_unread(self, f) -> None:
        """Task 7404, K12. The member answered while the laptop slept. The claim of
        the agent that comes back must not mark that answer as read."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            assert (await _claim(call, _worker(f), task, order)).status_code == 200
            _asleep(f, run, "in_progress")
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET last_activity_at ="
                               " now() - interval '10 hours' WHERE id = CAST(:r AS uuid)"),
                          {"r": run})
            got = await _claim(call, _worker(f), task, order)
            assert got.json()["agent_run_id"] == run, got.text
            read = await call(f.alice, "GET", f"/projects/agent-runs/{run}")
        assert (read.json().get("run") or read.json())["state"] == "answered", read.text

    async def test_a_session_with_no_order_still_takes_the_task_over(self, f) -> None:
        """Task 7404. Only the order proves the agent of the run. A claim with no
        order after the lease is a takeover, as before."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'running'")
            assert (await _claim(call, _worker(f), task, order)).status_code == 200
            _asleep(f, run, "in_progress")
            got = await _claim(call, _worker(f), task)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] != run
        assert sorted(s for _, s in _runs(f, task)) == ["abandoned", "in_progress"]

    async def test_a_dead_connection_gets_the_401(self, f) -> None:
        """Task 4996. A connection that a revoke ended takes nothing."""
        task = _task(f)
        dead = _connection(f.p, f.org, ALICE, CLIENT_ID, "Claude Code")
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'taken'")
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE agent_connection SET revoked_at = now()"
                               " WHERE id = CAST(:i AS uuid)"), {"i": dead})
            got = await _claim(call, _worker(f, dead), task, order)
        assert got.status_code == 401, got.text
        _held_by_seat(f, run)

    async def test_with_the_flag_off_the_claim_and_the_list_are_as_before(
            self, f, monkeypatch) -> None:
        """``FORGE_ORGS`` off. The claim ignores ``start_order``: an unknown id
        is no 409 ``start_order_refused``, and a live order takes no run. The
        list adds no clause, so a ``taken`` order hides nothing."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _start(f, call, task)
            _order_set(f, order, "state = 'taken'")
            monkeypatch.setattr(get_settings(), "forge_orgs", "")
            rows = await _needs_agent(call, _watcher(f), task)
            other = await _claim(call, _worker(f), task, order)
            unknown = await _claim(call, _watcher(f), task, str(uuid.uuid4()))
        assert [r["id"] for r in rows] == [run]
        # The claim of before: the run of the seat holds the task.
        assert other.status_code == 409, other.text
        assert other.json()["detail"]["error"] == "task_held"
        assert unknown.status_code == 200, unknown.text
        assert unknown.json()["agent_run_id"] == run


# ── FORGE-4c-3: the Cancel of a start ──────────────────────────────────────


@_DB_GATE
async def test_cancel_ends_a_free_start_and_never_one_that_an_agent_holds(f) -> None:
    """A claim adopts the run of a member, and the status stays ``created`` until
    the first act of the agent. Mutation: test the status only."""
    cancel = {"expected_status": "created"}
    async with _session(f.p) as call:
        for claimed in (False, True):
            task = _task(f)
            got = await call(f.alice, "POST", f"/projects/tasks/{task}/agent-runs",
                             {"connection_id": f.work, "body": "Fix it."})
            assert got.status_code == 201, got.text
            run = got.json()["run"]["id"]
            path = f"/projects/agent-runs/{run}"
            read = await call(f.alice, "GET", path)
            assert read.json()["run"]["may_end"] is True
            assert read.json()["run"]["agent_has_it"] is False
            if claimed:
                worker = _worker(f)
                assert (await _claim(call, worker, task)).status_code == 200
                assert not {"may_end", "agent_has_it"} & set((await call(worker, "GET", path)).json()["run"])
                # Task 7383: the card says so, and it shows no Cancel.
                assert (await call(f.alice, "GET", path)).json()["run"]["agent_has_it"] is True
                held = _run(f, run)
                assert held.status == "created" and held.session_key is not None
                refused = await call(f.alice, "POST", f"{path}/release", cancel)
                assert refused.status_code == 409, refused.text
                assert _run(f, run) == held
                # Release in the Details of the card still ends it.
                assert (await call(f.alice, "POST", f"{path}/release", {})).status_code == 200
                continue
            for _press in range(2):  # the same press again is no error
                done = await call(f.alice, "POST", f"{path}/release", cancel)
                assert done.status_code == 200, done.text
            assert done.json()["task_status"]["reason"] == "already_released"
            assert _run(f, run).status == "released"
        # An agent that acted holds the start too, also with no session key.
        got = await call(f.alice, "POST", f"/projects/tasks/{_task(f)}/agent-runs",
                         {"connection_id": f.work, "body": "Fix it."})
        run = got.json()["run"]["id"]
        with f.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_agent_runs SET last_agent_activity_at = now()"
                           " WHERE id = CAST(:r AS uuid)"), {"r": run})
        acted = await call(f.alice, "POST", f"/projects/agent-runs/{run}/release", cancel)
        assert acted.status_code == 409, acted.text
