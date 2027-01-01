"""FORGE-6a and FORGE-6b (task 5959): an answer makes a new start order (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §4.9 "A wake after an answer",
§4.3 to §4.5, and §14.2 FORGE-6 (6a and 6b).

A person starts an agent at a seat (FORGE-3b). The run and a ``work`` order
commit together. The agent claims the run and asks a question, and the run
moves to ``awaiting``. Then, while ``FORGE_ORGS`` holds the org of the run:

1. FORGE-6b. When the newest order is stored ``ended``, a NEW answer of the
   run's member starts a NEW run (``agent_run_starts.start_answer_run``). The
   new run is ``created`` on the same seat, with the ``client_via`` of the
   seat, one server prompt and one order of kind ``answer`` (``fix`` after a
   fix). The old run goes to ``abandoned``. No answer order goes on it.
2. FORGE-6b. When the Foreman reports ``ended`` and the live answer of the
   member is unread, the report starts the new run in the same way.
3. FORGE-6a. When the newest order is ``refused`` or ``cancelled``, the
   answer writes ONE order of kind ``answer`` on the same run.
4. A replay of the same answer writes nothing.
5. An answer of another person writes no order and no run (the vet of
   CIV-14f).
6. An open order of the run (by the STORED state, the unique index of
   migration 705) means no new order. The answer is still saved, with 201,
   never a 500.
7. A withdraw cancels the answer order that is still ``waiting``. A
   ``taken`` order stays. A replace is a withdraw and a new answer.
8. With ``FORGE_ORGS`` off, an answer writes no order and no run.

The R8 tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds. A sync of the Foreman calls
``agent_run_starts.sync_orders`` in a tenant session of its own.

Run::

    ~/lanes/r8run uv run pytest tests/unit/test_forge_answer_start_r8.py -v -rxs

Without the database every R8 test SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py`` and
``R`` is ``routes/projects/agent_runs.py``.

* K1. ``S`` :func:`after_member_prompt` drops the member vet.
  ``test_an_answer_of_another_person_makes_no_order``.
* K2. ``S`` :func:`after_member_prompt` drops the flag test.
  ``test_with_the_flag_off_an_answer_makes_no_order``.
* K3. ``S`` :data:`_ANSWER_INSERT_SQL` drops ``ON CONFLICT``.
  ``test_an_open_order_means_no_new_order_and_no_500`` (a 500), and
  ``test_the_answer_insert_names_the_index_predicate``.
* K4. ``S`` :data:`_CANCEL_ANSWER_SQL` drops ``state = 'waiting'``.
  ``test_a_withdraw_leaves_a_taken_order``.
* K5. ``R`` ``_write_activity`` calls ``_after_person_prompt`` on a replay too.
  ``test_a_replay_of_the_answer_makes_nothing`` and
  ``test_the_hook_runs_after_the_replay_check``.
* K6. ``S`` the withdraw branch cancels nothing.
  ``test_a_withdraw_cancels_a_waiting_answer_order`` and
  ``test_a_replace_is_a_withdraw_and_a_new_answer``.
* K7. ``S`` the answer order takes kind ``work``, or another seat.
  ``test_a_newest_order_that_did_not_run_gives_an_order_on_the_run``.
* K8. ``S`` :func:`write_order` changes its default kind, or ``_INSERT_SQL``
  hard-codes a kind again. ``test_write_order_keeps_the_kind_work``.
* K9. ``S`` :func:`after_member_prompt` drops the stale cancel
  (:data:`_STALE_WAITING_SQL`).
  ``test_a_stale_waiting_order_does_not_block_the_answer_order``.
* K10. ``S`` :data:`_STALE_WAITING_SQL` drops the test of the derived state.
  ``test_a_fresh_waiting_order_stays_and_blocks``.
* K11. ``S`` :func:`after_member_prompt` reads the flag with no org.
  ``test_the_flag_of_another_org_makes_no_order``.
* K12. ``S`` :data:`_STALE_WAITING_SQL` also cancels an old ``taken``,
  ``running`` or ``stopping`` order. ``test_an_old_started_order_stays_and_blocks``.

FORGE-6b:

* N1. ``S`` :func:`after_member_prompt` writes the 6a order on an ``ended``
  newest order again. ``test_an_answer_after_ended_starts_a_new_run``.
* N2. ``R`` ``hand_run_to_seat`` drops the abandon step, or calls it after
  the insert. ``test_an_answer_after_ended_starts_a_new_run`` (the index
  refuses the run, so no new run).
* N3. ``S`` :func:`_hand_over` writes no server prompt, or adds the text of
  the answer. ``test_an_answer_after_ended_starts_a_new_run``.
* N4. ``S`` :func:`_answer_after_end` drops the test of ``read_at``
  (``_live_unread``). ``test_a_read_answer_makes_no_new_run_at_ended``.
* N5. ``S`` :func:`_answer_after_end` and :func:`start_answer_run` drop the
  member vet.
  ``test_an_answer_of_another_person_makes_no_run_at_ended``.
* N6. ``S`` :func:`_apply_job` and :func:`start_answer_run` drop the flag
  test. ``test_the_flag_of_another_org_makes_no_run_at_ended``.
* N7. ``S`` :func:`start_answer_run` drops the savepoint, or ignores a run
  that the insert did not make (``R`` ``hand_run_to_seat``). ``test_a_conflict_leaves_the_old_run_open``.
* N8. ``R`` ``member_connection_stamp`` drops the test of a revoked seat.
  ``test_a_revoked_seat_makes_no_new_run``.
* N9. ``S`` :func:`_apply_job` updates the order before it locks the run.
  ``test_an_ended_report_and_an_answer_at_once_make_one_run`` (a deadlock).
  The sort of the ``ended`` jobs first in :func:`sync_orders` has no R8
  mutation that turns red: the one-open-order index keeps the cycle out of
  reach. ``test_the_ended_branch_locks_the_run_first`` holds its shape.
* N10. ``S`` :func:`start_answer_run` and :func:`_answer_after_end` drop the
  test of an open run.
  ``test_an_old_run_that_is_not_open_makes_no_new_run``.
* N11. A second writer of a ``prompt`` row with ``content.system``: a dict
  literal, ``x["system"] = True``, a keyword or a JSON text.
  ``test_only_the_hand_over_writes_a_server_prompt`` and
  ``TestTheFenceFindsEachForm``.

The repair round (each turned red first):

* R1. ``S`` :data:`ANSWER_RUN_STATUSES` takes ``stopping`` again.
  ``test_a_stop_of_the_person_is_never_lost``.
* Task 7432. ``S`` :data:`_JOB_OVER_SQL` drops a state, the act of an agent
  or the order of the rows, or an arm of the order that nobody took:
  ``test_a_stop_before_any_machine_took_the_order``, ``test_a_stop_after_the_end_of_the_job_closes_the_run``,
  ``test_a_stop_leaves_the_run_of_another_live_session`` and
  ``test_a_stop_reads_the_newest_order``. ``S`` the ``refused`` branch drops
  the close: ``test_a_refused_report_closes_a_stopping_run``.
* R2. ``S`` :func:`_answer_after_end` drops :data:`_AGENT_AFTER_SQL`.
  ``test_the_unread_test_needs_no_flag[agent_acted]``.
* R4. ``R`` ``_write_activity`` calls the hook on a replay.
  ``test_a_replay_on_an_open_run_makes_nothing``.
* R5. ``R`` ``member_connection_stamp`` drops ``expires_at > now()``.
  ``test_an_expired_seat_makes_no_new_run``.
* N5 and N6 hold one vet each now, in :func:`_answer_run_blocked`.
* G1. ``S`` :data:`_AGENT_AFTER_SQL` drops ``x.actor_via IS NOT NULL``.
  ``test_a_member_row_after_the_answer_is_no_agent_act``.

Known limit (G2): with SW-43 off, any act of the agent after the answer, a
thought or a heartbeat too, counts as a read. Then the report ``ended``
starts no run. ``test_a_thought_after_the_answer_counts_as_a_read`` pins it.
"""

from __future__ import annotations

import asyncio
import inspect
import itertools
import secrets
import uuid
from pathlib import Path
from types import SimpleNamespace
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
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, VIA, _rows, _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ROOT = Path(__file__).resolve().parents[2]

ALICE = "forge6-alice@answer.test"
BOB = "forge6-bob@answer.test"

_numbers = itertools.count(59_590)


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic
# ═══════════════════════════════════════════════════════════════════════════


class _FakeDb:
    """Keeps the binds of one execute, and returns one order row."""

    def __init__(self) -> None:
        self.sql: str = ""
        self.binds: dict[str, Any] = {}

    async def execute(self, sql: Any, binds: dict[str, Any]) -> Any:
        self.sql, self.binds = str(sql), dict(binds)
        row = SimpleNamespace(
            id=uuid.uuid4(), run_id=binds["rid"], task_id=binds["tid"],
            member_email=binds["me"], ordered_by=binds["by"],
            seat_connection_id=binds["seat"], agent=binds["agent"], folder=None,
            kind=binds["kind"], state="waiting", reason=None, result=None,
            commit_sha=None, moved_from=None, made_at=None, taken_at=None,
            running_at=None, ended_at=None)
        return SimpleNamespace(fetchone=lambda: row)


class TestTheShape:

    async def test_write_order_keeps_the_kind_work(self) -> None:
        """K8. A member start still writes ``work``. Only a caller that names
        a kind writes another one."""
        assert inspect.signature(starts.write_order).parameters["kind"].default == "work"
        assert ":kind" in starts._INSERT_SQL and "'work'" not in starts._INSERT_SQL
        db = _FakeDb()
        rid, tid, seat = (str(uuid.uuid4()) for _ in range(3))
        order = await starts.write_order(db, on=True, run_id=rid, task_id=tid, me=ALICE,
                                         seat=seat, agent=None)
        assert db.binds["kind"] == "work" and order is not None and order["kind"] == "work"
        assert await starts.write_order(db, on=False, run_id=rid, task_id=tid, me=ALICE,
                                        seat=seat, agent=None) is None

    def test_the_answer_insert_names_the_index_predicate(self) -> None:
        """K3. The conflict target is the predicate of the unique index, so
        an open order never turns an answer into a 500."""
        index = ("ON pm_agent_run_starts (run_id)\n"
                 "    WHERE state IN ('waiting', 'taken', 'running', 'stopping');")
        migration = (ROOT / "infra/postgres/705_pm_agent_run_starts.sql").read_text(
            encoding="utf-8")
        assert index in migration
        assert ("ON CONFLICT (run_id) WHERE state IN"
                " ('waiting', 'taken', 'running', 'stopping') DO NOTHING"
                in starts._ANSWER_INSERT_SQL)
        assert starts.KIND_ANSWER == "answer"
        # A withdraw cancels only an order that has not started.
        assert "state = 'waiting'" in starts._CANCEL_ANSWER_SQL

    def test_the_hook_runs_after_the_replay_check(self) -> None:
        """K5. ``_write_activity`` returns a replay before the hook."""
        source = inspect.getsource(agent_runs._write_activity)
        marks = ("_existing_activity(db, run_id, key)", "return _Written(found, False, False)",
                 "_after_person_prompt(", "return _Written(made, True, commented, cleared)")
        at = [source.index(m) for m in marks]
        assert at == sorted(at), dict(zip(marks, at, strict=True))
        assert source.count("_after_person_prompt(") == 1
        bridge = inspect.getsource(agent_runs._after_person_prompt)
        assert 'kind != "prompt"' in bridge and "_agent_via(user) is not None" in bridge
        assert "forge.after_member_prompt(" in bridge
        hook = inspect.getsource(starts.after_member_prompt)
        # R5: no request value names the member, the seat or the org.
        assert "payload" not in hook and "_member(user)" in hook
        assert 'getattr(run, "organization_id", None)' in hook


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
        _member_row(c, p.org_a, ALICE, "Alice F6")
        _member_row(c, p.org_a, BOB, "Bob F6")
    ns.seat = _seat(p, p.org_a, ALICE, _connection(p, p.org_a, ALICE, CLIENT_ID, "Seat"))
    ns.work = _connection(p, p.org_a, ALICE, CLIENT_ID, "Claude Code")
    ns.alice = _person(ALICE, p.org_a)
    ns.bob = _person(BOB, p.org_a)
    return ns


@pytest.fixture
def f(world, monkeypatch):
    """The world with the runs flag, the answer change flag and the Forge flag on."""
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
    monkeypatch.setattr(get_settings(), "agent_answer_change_enabled", True)
    monkeypatch.setattr(get_settings(), "forge_orgs", "*")
    return world


def _task(f: Any) -> str:
    """A task that Alice and Bob both see: a grant to each of them."""
    task = _seed_task(f.p, f.org, ALICE, n=next(_numbers), grant=ALICE)
    with f.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_project_grants (organization_id, project_id, subject, created_by)"
            " SELECT t.organization_id, t.project_id, :s, :e FROM pm_tasks t"
            "  WHERE t.id = CAST(:t AS uuid)"), {"s": BOB, "e": ALICE, "t": task})
    return task


def _key() -> str:
    return uuid.uuid4().hex


def _order_set(f: Any, order: str, sets: str) -> None:
    """A write of the Foreman, as the admin: FORGE-4 is not built yet."""
    with f.p.admin_engine.begin() as c:
        c.execute(text(f"UPDATE pm_agent_run_starts SET {sets} WHERE id = CAST(:i AS uuid)"),
                  {"i": order})


def _answer_orders(f: Any, run: str) -> list[Any]:
    return _rows(f.p, "SELECT id, kind, state, member_email, seat_connection_id, agent"
                      " FROM pm_agent_run_starts"
                      " WHERE run_id = CAST(:r AS uuid) AND kind = 'answer'"
                      " ORDER BY made_at, id", r=run)


#: The stored ``work`` order after a process that ended (FORGE-6b).
ENDED = "state = 'ended', result = 'done', ended_at = now(), taken_by_instance = '0123456789abcdef'"
#: A newest order that started no process (FORGE-6a keeps its rule).
REFUSED = "state = 'refused', reason = 'room', ended_at = now()"
CANCELLED = "state = 'cancelled', ended_at = now()"
#: An order that the Foreman took, and that started no process yet.
TAKEN = ("state = 'taken', taken_at = now(), lease_until = now() + interval '2 minutes',"
         " taken_by_instance = '0123456789abcdef'")
#: A live process of the Foreman of the seat.
RUNNING = "state = 'running', running_at = now(), taken_by_instance = '0123456789abcdef'"


def _runs_of(f: Any, run: str) -> list[Any]:
    """Each run of the task of *run*, oldest first."""
    return _rows(f.p, "SELECT r.* FROM pm_agent_runs r WHERE r.task_id ="
                      " (SELECT task_id FROM pm_agent_runs WHERE id = CAST(:r AS uuid))"
                      " ORDER BY r.created_at, r.id", r=run)


def _status(f: Any, run: str) -> str:
    return str(_rows(f.p, "SELECT status FROM pm_agent_runs WHERE id = CAST(:r AS uuid)",
                     r=run)[0].status)


def _new_run(f: Any, run: str) -> Any:
    """The one run of the task beside *run*."""
    (new,) = [r for r in _runs_of(f, run) if str(r.id) != run]
    return new


def _orders_of(f: Any, run: str) -> list[Any]:
    return _rows(f.p, "SELECT * FROM pm_agent_run_starts WHERE run_id = CAST(:r AS uuid)"
                      " ORDER BY made_at, id", r=run)


def _acts(f: Any, run: str, kind: str) -> list[Any]:
    return _rows(f.p, "SELECT * FROM pm_agent_run_activities WHERE run_id = CAST(:r AS uuid)"
                      " AND type = :k ORDER BY seq", r=run, k=kind)


def _project(f: Any, run: str) -> str:
    return str(_rows(f.p, "SELECT t.project_id FROM pm_tasks t JOIN pm_agent_runs r"
                          " ON r.task_id = t.id WHERE r.id = CAST(:r AS uuid)",
                     r=run)[0].project_id)


def _job(order: str, state: str = "ended") -> dict[str, Any]:
    return {"start_id": order, "state": state, "result": "done" if state == "ended" else None,
            "subagents": "{}", "commit_sha": None}


async def _sync(f: Any, *, jobs: list[dict[str, Any]] | None = None,
                folders: list[dict[str, Any]] | None = None,
                org: str | None = None) -> dict[str, Any]:
    """One sync of the Foreman of Alice's seat, in a tenant session of its own
    (a second connection). Call it inside ``_session``."""
    from acb_common.db import tenant_session

    org = str(org or f.org)
    async with tenant_session(org) as db:
        return await starts.sync_orders(
            db, organization_id=org, seat=f.seat, me=ALICE, instance="0123456789abcdef",
            agents=[{"agent": "claude", "signed_in": "yes"}], folders=folders or [],
            jobs=jobs or [])


async def _asked(f: Any, call: Any, *, work: str = ENDED, seat: str | None = None,
                 ask_for: str | None = None) -> tuple[str, str, str]:
    """Alice starts at her seat, the watcher at the seat claims, and the
    agent asks. Then the ``work`` order takes *work*. ``(run, order, question)``."""
    seat = seat or f.seat
    task = _task(f)
    got = await call(f.alice, "POST", f"/projects/tasks/{task}/agent-runs",
                     {"connection_id": seat, "body": "Fix it.", "agent": "claude"})
    assert got.status_code == 201, got.text
    run, order = got.json()["run"]["id"], got.json()["start"]["id"]
    watcher = _in_session(_agent(ALICE, f.org, seat, VIA), secrets.token_urlsafe(16))
    claimed = await call(watcher, "POST", f"/projects/tasks/{task}/claim", {})
    assert claimed.status_code == 200, claimed.text
    question: dict[str, Any] = {"type": "elicitation", "body": "Drop the old table?",
                                "idempotency_key": _key()}
    if ask_for is not None:
        # The addressee of a question must also hold the task (AP-16).
        with f.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by)"
                " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :w, :a)"),
                {"o": f.org, "t": task, "w": ask_for, "a": ALICE})
        question["for"] = ask_for
    asked = await call(watcher, "POST", f"/projects/agent-runs/{run}/activities", question)
    assert asked.status_code == 201, asked.text
    _order_set(f, order, work)
    f.watcher = watcher
    return run, order, asked.json()["activity"]["id"]


async def _answer(call: Any, who: Any, run: str, key: str | None = None,
                  body: str = "Yes, drop it.") -> Any:
    return await call(who, "POST", f"/projects/agent-runs/{run}/activities",
                      {"type": "prompt", "body": body, "idempotency_key": key or _key()})


# ═══════════════════════════════════════════════════════════════════════════
# R8
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
class TestAnAnswerMakesAnOrder:
    """§4.9 items 1 and 2, and the Done when of FORGE-6a."""

    @pytest.mark.parametrize("work", [REFUSED, CANCELLED], ids=["refused", "cancelled"])
    async def test_a_newest_order_that_did_not_run_gives_an_order_on_the_run(
            self, f, work) -> None:
        """K7, and §14.2 FORGE-6b item 5. The newest order started no
        process, so no session holds the run. One order of kind ``answer``
        goes on the SAME run, for the same member, the seat and the CLI of
        the newest order. It waits for a Foreman. No new run."""
        async with _session(f.p) as call:
            run, _, question = await _asked(f, call, work=work)
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert got.json()["activity"]["in_reply_to"] == question
        orders = _answer_orders(f, run)
        assert len(orders) == 1, orders
        made = orders[0]
        assert (made.kind, made.state, made.member_email) == ("answer", "waiting", ALICE)
        assert str(made.seat_connection_id) == f.seat and made.agent == "claude"
        assert [r.id for r in _runs_of(f, run)] == [uuid.UUID(run)]
        assert _status(f, run) == "in_progress"

    @pytest.mark.parametrize("picked", [True, False])
    @pytest.mark.parametrize("work", [REFUSED, ENDED], ids=["same_run", "new_run"])
    async def test_the_new_order_copies_the_mark_of_its_cli(self, f, work, picked) -> None:
        """Task 7487. ``agent_picked`` says that no person named the CLI.
        Mutation: one of the two inserts writes a fixed value."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(
                f, call, work=f"{work}, agent_picked = {str(picked).lower()}")
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        on = run if work == REFUSED else str(_new_run(f, run).id)
        made = _orders_of(f, on)[-1]
        assert (made.kind, made.agent, made.agent_picked) == ("answer", "claude", picked)

    async def test_a_replay_of_the_answer_makes_nothing(self, f) -> None:
        """K5. The first answer starts one new run. A hook on the replay
        would find the old run closed or start a second run. The replay
        writes nothing."""
        key = _key()
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            first = await _answer(call, f.alice, run, key)
            assert first.status_code == 201, first.text
            again = await _answer(call, f.alice, run, key)
        assert again.status_code == 200, again.text
        assert again.json()["activity"]["id"] == first.json()["activity"]["id"]
        assert len(_runs_of(f, run)) == 2
        assert _answer_orders(f, run) == []

    async def test_an_answer_of_another_person_makes_no_order(self, f) -> None:
        """K1. Bob may answer the question, and his answer lands. Only an
        answer of the run's member makes an order or a run (the vet of
        CIV-14f)."""
        async with _session(f.p) as call:
            run, _, question = await _asked(f, call)
            got = await _answer(call, f.bob, run)
        assert got.status_code == 201, got.text
        assert got.json()["activity"]["in_reply_to"] == question
        assert _answer_orders(f, run) == []
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"

    async def test_an_open_order_means_no_new_order_and_no_500(self, f) -> None:
        """K3. The ``work`` order is stored ``running``: a live process, or a
        dead Foreman. The answer lands with 201 and writes no second order."""
        async with _session(f.p) as call:
            run, order, question = await _asked(f, call, work="state = 'running'")
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert got.json()["activity"]["in_reply_to"] == question
        assert _answer_orders(f, run) == []
        stored = _rows(f.p, "SELECT state FROM pm_agent_run_starts WHERE id = CAST(:i AS uuid)",
                       i=order)
        assert stored[0].state == "running"
        saved = _rows(f.p, "SELECT count(*) AS n FROM pm_agent_run_activities"
                           " WHERE run_id = CAST(:r AS uuid) AND in_reply_to = CAST(:q AS uuid)",
                      r=run, q=question)
        assert saved[0].n == 1

    async def test_a_release_after_a_running_order_starts_one_new_run(self, f) -> None:
        """§14.2 FORGE-4 "A dead Foreman". The ``work`` order is stored
        ``running``, so the answer is saved and makes no order. The member
        releases the run and starts again: one NEW run and one new order.
        The stop rule of a sync (``_JOB_STOP_SQL``) then stops the old
        order. The test reads that rule as SQL, not through a full sync."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work="state = 'running'")
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            assert _answer_orders(f, run) == []
            task = str(_rows(f.p, "SELECT task_id FROM pm_agent_runs"
                                  " WHERE id = CAST(:r AS uuid)", r=run)[0].task_id)
            gone = await call(f.alice, "POST", f"/projects/agent-runs/{run}/release", {})
            assert gone.status_code == 200, gone.text
            again = await call(f.alice, "POST", f"/projects/tasks/{task}/agent-runs",
                               {"connection_id": f.seat, "body": "Go on."})
        assert again.status_code == 201, again.text
        fresh = again.json()
        assert fresh["run"]["id"] != run
        assert fresh["start"]["kind"] == "work" and fresh["start"]["state"] == "waiting"
        assert fresh["start"]["id"] != order
        with f.p.admin_engine.connect() as c:
            stop = c.execute(text(starts._JOB_STOP_SQL),
                             {"sid": order, "me": ALICE, "org": str(f.org)}).scalar()
        assert stop is True

    async def test_a_stale_waiting_order_does_not_block_the_answer_order(self, f) -> None:
        """K9. The ``work`` order is stored ``waiting`` and is 25 hours old,
        so a read shows ``cancelled``. The answer stores ``cancelled`` on it
        and makes one new order."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work="made_at = now() - interval '25 hours'")
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert [o.state for o in _answer_orders(f, run)] == ["waiting"]
        stored = _rows(f.p, "SELECT state FROM pm_agent_run_starts WHERE id = CAST(:i AS uuid)",
                       i=order)
        assert stored[0].state == "cancelled"

    @pytest.mark.parametrize("state", ["taken", "running", "stopping"])
    async def test_an_old_started_order_stays_and_blocks(self, f, state) -> None:
        """K12. An order stored ``taken``, ``running`` or ``stopping`` and 25
        hours old keeps its state after an answer. A second order beside it
        could start two agents, so the answer is saved and makes none."""
        async with _session(f.p) as call:
            run, order, question = await _asked(
                f, call, work=f"state = '{state}', made_at = now() - interval '25 hours'")
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert got.json()["activity"]["in_reply_to"] == question
        assert _answer_orders(f, run) == []
        stored = _rows(f.p, "SELECT state FROM pm_agent_run_starts WHERE id = CAST(:i AS uuid)",
                       i=order)
        assert stored[0].state == state

    async def test_a_fresh_waiting_order_stays_and_blocks(self, f, monkeypatch) -> None:
        """K10. A ``waiting`` order that a read still shows as ``waiting``
        stays. The answer makes no order, and a log line says why."""
        said: list[tuple[str, dict[str, Any]]] = []
        monkeypatch.setattr(starts, "_log", SimpleNamespace(
            info=lambda event, **kw: said.append((event, kw))))
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work="state = 'waiting'")
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert _answer_orders(f, run) == []
        stored = _rows(f.p, "SELECT state FROM pm_agent_run_starts WHERE id = CAST(:i AS uuid)",
                       i=order)
        assert stored[0].state == "waiting"
        assert ("forge.answer_order_skipped", {"run_id": run, "reason": "open_order"}) in said

    async def test_the_flag_of_another_org_makes_no_order(self, f, monkeypatch) -> None:
        """K11. ``FORGE_ORGS`` holds org B only. An answer on a run of org A
        makes no order: the flag reads the org of the run."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            monkeypatch.setattr(get_settings(), "forge_orgs", str(f.p.org_b))
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert _answer_orders(f, run) == []
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"

    async def test_with_the_flag_off_an_answer_makes_no_order(self, f, monkeypatch) -> None:
        """K2. ``FORGE_ORGS`` off: no order, and the answer is as before."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            monkeypatch.setattr(get_settings(), "forge_orgs", "")
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert _answer_orders(f, run) == []
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"


@_DB_GATE
class TestAWithdrawAndAReplace:
    """§14.2 FORGE-6: a withdrawn answer cancels an order that did not start.
    The order goes on the same run only after a newest order that did not
    run (FORGE-6b item 5), so each case starts from a ``refused`` order."""

    async def test_a_withdraw_cancels_a_waiting_answer_order(self, f) -> None:
        """K6."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call, work=REFUSED)
            answer = await _answer(call, f.alice, run)
            assert answer.status_code == 201, answer.text
            back = await call(f.alice, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                              {"answer_id": answer.json()["activity"]["id"],
                               "idempotency_key": _key()})
        assert back.status_code == 200, back.text
        assert [o.state for o in _answer_orders(f, run)] == ["cancelled"]

    async def test_a_withdraw_leaves_a_taken_order(self, f) -> None:
        """K4. A Foreman holds the order, so the withdraw does not touch it."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call, work=REFUSED)
            answer = await _answer(call, f.alice, run)
            assert answer.status_code == 201, answer.text
            (made,) = _answer_orders(f, run)
            _order_set(f, str(made.id), "state = 'taken', taken_at = now()")
            back = await call(f.alice, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                              {"answer_id": answer.json()["activity"]["id"],
                               "idempotency_key": _key()})
        assert back.status_code == 200, back.text
        assert [o.state for o in _answer_orders(f, run)] == ["taken"]

    async def test_a_replace_is_a_withdraw_and_a_new_answer(self, f) -> None:
        """K6. The first answer order is cancelled, and the new answer makes
        one new order, in one transaction."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call, work=REFUSED)
            answer = await _answer(call, f.alice, run)
            assert answer.status_code == 201, answer.text
            (first,) = _answer_orders(f, run)
            swap = await call(f.alice, "POST", f"/projects/agent-runs/{run}/answer/replace",
                              {"answer_id": answer.json()["activity"]["id"],
                               "body": "No, keep it.", "idempotency_key": _key()})
        assert swap.status_code == 200, swap.text
        orders = {str(o.id): o.state for o in _answer_orders(f, run)}
        assert orders.pop(str(first.id)) == "cancelled"
        assert list(orders.values()) == ["waiting"]


# ═══════════════════════════════════════════════════════════════════════════
# FORGE-6b: an answer starts a new run
# ═══════════════════════════════════════════════════════════════════════════


def _the_hand_over(f: Any, old: str, *, kind: str = "answer") -> Any:
    """The checks of §14.2 FORGE-6b "Done when" on one hand-over: the new run,
    its order, its server prompt and the old run. The new run."""
    new = _new_run(f, old)
    before = _rows(f.p, "SELECT * FROM pm_agent_runs WHERE id = CAST(:r AS uuid)", r=old)[0]
    assert before.status == "abandoned" and before.session_key is None
    assert (new.status, str(new.connection_id), new.client_via) == (
        "created", f.seat, before.client_via)
    assert (new.member_email, new.started_by, new.task_id) == (ALICE, ALICE, before.task_id)
    assert new.session_key is None and new.last_agent_activity_at is None
    (order,) = _orders_of(f, str(new.id))
    assert (order.kind, order.state, order.member_email) == (kind, "waiting", ALICE)
    assert (str(order.seat_connection_id), order.agent) == (f.seat, "claude")
    # No answer order ever goes on the old run (§4.9 item 2).
    assert _answer_orders(f, old) == []
    # One server prompt: the marker and the OLD run id, and no other text.
    (prompt,) = _acts(f, str(new.id), "prompt")
    assert prompt.content == {"body": f"{starts.HANDOFF_MARKER} {old}", "system": True}
    assert (prompt.actor, prompt.actor_via, prompt.signal) == (ALICE, None, "continue")
    assert len(_rows(f.p, "SELECT 1 FROM pm_agent_run_activities"
                          " WHERE run_id = CAST(:r AS uuid)", r=str(new.id))) == 1
    # The fixed system line on the old run (item 6).
    lines = [a.content for a in _acts(f, old, "response") if a.content.get("system")]
    assert lines == [{"body": starts.ANSWER_MOVED_TEXT, "system": True}]
    return new


@_DB_GATE
class TestAnAnswerStartsANewRun:
    """§4.9 items 2, 3 and 5, and the Done when of FORGE-6b."""

    async def test_an_answer_after_ended_starts_a_new_run(self, f) -> None:
        """N1, N2, N3. The newest order is stored ``ended``. The answer is
        saved on the old run, and one new run with one ``answer`` order
        exists."""
        async with _session(f.p) as call:
            run, _, question = await _asked(f, call)
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert got.json()["activity"]["in_reply_to"] == question
        _the_hand_over(f, run)
        saved = _acts(f, run, "prompt")
        assert [str(a.in_reply_to) for a in saved if a.in_reply_to] == [question]

    async def test_an_answer_while_the_process_lives_waits_for_ended(self, f) -> None:
        """§4.9 item 3. The process lives, so the answer makes nothing at
        once. The report ``ended`` then starts the new run, because nobody
        read the answer."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            assert len(_runs_of(f, run)) == 1 and _orders_of(f, run)[-1].state == "running"
            await _sync(f, jobs=[_job(order)])
        _the_hand_over(f, run)
        assert _orders_of(f, run)[0].state == "ended"

    async def test_a_read_answer_makes_no_new_run_at_ended(self, f) -> None:
        """N4. The agent read the answer (``read_at``), so the report
        ``ended`` makes nothing."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            with f.p.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE pm_agent_run_activities SET content = content ||"
                    " jsonb_build_object('read_at', now()::text) WHERE id = CAST(:a AS uuid)"),
                    {"a": got.json()["activity"]["id"]})
            await _sync(f, jobs=[_job(order)])
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"
        assert _orders_of(f, run)[0].state == "ended"

    async def test_an_answer_of_another_person_makes_no_run_at_ended(self, f) -> None:
        """N5. The question names Bob, so Bob's answer is the live answer of
        the run. The report ``ended`` makes nothing (the vet of CIV-14f)."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING, ask_for=BOB)
            got = await _answer(call, f.bob, run)
            assert got.status_code == 201, got.text
            await _sync(f, jobs=[_job(order)])
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"

    @pytest.mark.parametrize("flag", ["off", "org_b"])
    async def test_the_flag_of_another_org_makes_no_run_at_ended(
            self, f, monkeypatch, flag) -> None:
        """N6. ``FORGE_ORGS`` off, or on for org B only: the report stores
        ``ended`` and makes no run."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            monkeypatch.setattr(get_settings(), "forge_orgs",
                                "" if flag == "off" else str(f.p.org_b))
            await _sync(f, jobs=[_job(order)])
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"
        assert _orders_of(f, run)[0].state == "ended"

    async def test_an_old_run_that_is_not_open_makes_no_new_run(self, f) -> None:
        """N10. Alice released the old run. The report ``ended`` then makes
        nothing, and the answer stays saved."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            gone = await call(f.alice, "POST", f"/projects/agent-runs/{run}/release", {})
            assert gone.status_code == 200, gone.text
            await _sync(f, jobs=[_job(order)])
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "released"

    async def test_a_revoked_seat_makes_no_new_run(self, f, monkeypatch) -> None:
        """N8. A person revoked the seat. The answer is saved, no run is new,
        no order goes on the old run, and one log line says why."""
        said: list[tuple[str, dict[str, Any]]] = []
        monkeypatch.setattr(starts, "_log", SimpleNamespace(
            info=lambda event, **kw: said.append((event, kw))))
        seat = _seat(f.p, f.org, ALICE, _connection(f.p, f.org, ALICE, CLIENT_ID, "Seat 2"))
        async with _session(f.p) as call:
            run, _, question = await _asked(f, call, seat=seat)
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE agent_connection SET revoked_at = now()"
                               " WHERE id = CAST(:c AS uuid)"), {"c": seat})
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert got.json()["activity"]["in_reply_to"] == question
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"
        assert _answer_orders(f, run) == []
        assert ("forge.answer_run_skipped", {"run_id": run, "reason": "seat_gone"}) in said

    async def test_a_conflict_leaves_the_old_run_open(self, f, monkeypatch) -> None:
        """N7. The insert of the new run finds another open run of the task.
        Here the abandon step moves nothing, so the old run itself is that
        run. The savepoint rolls back: the old run stays open with no system
        line, no run is new, and one log line says why."""
        said: list[tuple[str, dict[str, Any]]] = []
        monkeypatch.setattr(starts, "_log", SimpleNamespace(
            info=lambda event, **kw: said.append((event, kw))))
        monkeypatch.setattr(agent_runs, "_ANSWER_ABANDON_SQL",
                            agent_runs._ANSWER_ABANDON_SQL.replace(
                                "SET status = :to,", "SET status = status,"))
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        rows = _runs_of(f, run)
        assert len(rows) == 1 and rows[0].status == "in_progress" and rows[0].ended_at is None
        assert [a for a in _acts(f, run, "response") if a.content.get("system")] == []
        assert _answer_orders(f, run) == []
        assert ("forge.answer_run_skipped", {"run_id": run, "reason": "task_held"}) in said

    async def test_the_old_session_and_another_session_are_refused(self, f) -> None:
        """§4.5 and §14.2 FORGE-6b items 8 and 3. The old session's next
        write gets 409. A sync takes the new order with no change of
        ``_TAKEABLE_SQL``. The FORGE-5 claim with the new order takes the new
        run, and another session then gets ``task_held``."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            old = await call(f.watcher, "POST", f"/projects/agent-runs/{run}/activities",
                             {"type": "thought", "body": "Still here.",
                              "idempotency_key": _key()})
            new = _new_run(f, run)
            task = str(new.task_id)
            took = await _sync(f, folders=[{"label": "repo", "project_id": _project(f, run)}])
            (order,) = _orders_of(f, str(new.id))
            worker = _in_session(_agent(ALICE, f.org, f.work, VIA), secrets.token_urlsafe(16))
            claimed = await call(worker, "POST", f"/projects/tasks/{task}/claim",
                                 {"start_order": str(order.id)})
            other = _in_session(_agent(ALICE, f.org, f.work, VIA), secrets.token_urlsafe(16))
            second = await call(other, "POST", f"/projects/tasks/{task}/claim", {})
        assert old.status_code == 409, old.text
        assert "Stop the work on this task" in old.text
        assert [s["start_id"] for s in took["start"]] == [str(order.id)]
        assert took["start"][0]["run_id"] == str(new.id) and took["start"][0]["kind"] == "answer"
        assert claimed.status_code == 200, claimed.text
        assert claimed.json()["agent_run_id"] == str(new.id)
        assert second.status_code == 409, second.text
        assert second.json()["detail"]["error"] == "task_held"

    async def test_a_live_old_job_gets_a_stop_and_the_new_order_waits(self, f) -> None:
        """§14.2 FORGE-6b item 7. The report names the old job as live. The
        old run is ``abandoned``, so the job gets a stop, and the new order
        waits with the reason ``line``."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            new = _new_run(f, run)
            out = await _sync(f, jobs=[_job(order, "running")],
                              folders=[{"label": "repo", "project_id": _project(f, run)}])
        assert order in [s["start_id"] for s in out["stop"]]
        assert out["start"] == []
        (made,) = _orders_of(f, str(new.id))
        assert (made.state, made.reason) == ("waiting", starts.WAIT_LINE)

    async def test_org_b_cannot_see_the_new_run(self, f) -> None:
        """R5. FORCE RLS keeps the new run and its order in org A."""
        from acb_common.db import tenant_session

        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            new = str(_new_run(f, run).id)
            seen = []
            for org in (f.org, f.p.org_b):
                async with tenant_session(str(org)) as db:
                    seen.append((
                        (await db.execute(text("SELECT count(*) FROM pm_agent_runs"
                                               " WHERE id = CAST(:r AS uuid)"), {"r": new})).scalar(),
                        (await db.execute(text("SELECT count(*) FROM pm_agent_run_starts"
                                               " WHERE run_id = CAST(:r AS uuid)"),
                                          {"r": new})).scalar()))
        assert seen == [(1, 1), (0, 0)]


@_DB_GATE
class TestTheRepairRound:
    """The repair round of 6b: a Stop, the unread test with SW-43 off, the
    withdraw window, a replay and an expired seat."""

    async def test_a_stop_of_the_person_is_never_lost(self, f) -> None:
        """R1. Alice answers while the process runs, then presses Stop. The
        run is ``stopping``. The report ``ended`` makes no new run, and the
        hook does not abandon the run. Task 7430: the report moves it to
        ``stopped``."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            stop = await call(f.alice, "POST", f"/projects/agent-runs/{run}/activities",
                              {"type": "prompt", "signal": "stop", "body": "Stop.",
                               "idempotency_key": _key()})
            assert stop.status_code == 201, stop.text
            assert _status(f, run) == "stopping"
            await _sync(f, jobs=[_job(order, "stopping")])
            await _sync(f, jobs=[_job(order)])
        assert len(_runs_of(f, run)) == 1
        assert _status(f, run) == "stopped"
        assert [a.content["body"] for a in _acts(f, run, "response")
                if a.content.get("system")] == [agent_runs.JOB_STOPPED_BODY]

    async def _stop(self, call: Any, f: Any, run: str) -> str:
        stop = await call(f.alice, "POST", f"/projects/agent-runs/{run}/activities",
                          {"type": "prompt", "signal": "stop", "body": "Stop.",
                           "idempotency_key": _key()})
        assert stop.status_code == 201, stop.text
        return _status(f, run)

    @pytest.mark.parametrize(("work", "end"), [
        (ENDED, "stopped"), (REFUSED, "stopped"), (RUNNING, "stopping"),
        (TAKEN, "stopping"), (CANCELLED, "stopping")],
        ids=["ended", "refused", "running", "taken", "cancelled"])
    async def test_a_stop_after_the_end_of_the_job_closes_the_run(self, f, work, end) -> None:
        """Task 7432. The agent asked, and its job is over. No report follows, so
        the Stop closes the run. A live job reports its end later."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call, work=work)
            assert await self._stop(call, f, run) == end
        assert len(_runs_of(f, run)) == 1
        assert len([a for a in _acts(f, run, "response") if a.content.get("system")]) == (
            1 if end == "stopped" else 0)

    @pytest.mark.parametrize(("state", "held", "end"), [
        ("waiting", None, "stopped"), ("cancelled", None, "stopped"),
        ("refused", None, "stopped"),
        ("taken", None, "stopping"), ("put_back", None, "stopping"),
        ("waiting", "session_key = repeat('k', 22)", "stopping"),
        ("waiting", "last_agent_activity_at = now()", "stopping")],
        ids=["waiting", "cancelled", "refused", "taken", "put_back",
             "a_session_holds_it", "an_agent_acted"])
    async def test_a_stop_before_any_machine_took_the_order(self, f, state, held, end) -> None:
        """Task 7432. The machine is off, so no Foreman reports. A put-back order had
        a Foreman, which may have started a process. A session with a key claimed
        the run, also when it did not act yet. An agent with no key can act too."""
        task = _task(f)
        async with _session(f.p) as call:
            got = await call(f.alice, "POST", f"/projects/tasks/{task}/agent-runs",
                             {"connection_id": f.seat, "body": "Fix it.", "agent": "claude"})
            run, order = got.json()["run"]["id"], got.json()["start"]["id"]
            if state != "waiting":
                _order_set(f, order, {
                    "cancelled": CANCELLED, "taken": TAKEN, "refused": REFUSED,
                    "put_back": "taken_by_instance = '0123456789abcdef'"}[state])
            if held:
                with f.p.admin_engine.begin() as c:
                    c.execute(text(f"UPDATE pm_agent_runs SET {held}"
                                   " WHERE id = CAST(:r AS uuid)"), {"r": run})
            assert await self._stop(call, f, run) == end
            again = await call(f.alice, "POST", f"/projects/tasks/{task}/agent-runs",
                               {"connection_id": f.seat, "body": "Again.", "agent": "claude"})
        # The task is free at once only when the run closed.
        assert (again.status_code == 201 and again.json()["run"]["id"] != run) is (
            end == "stopped"), again.text

    async def test_a_stop_reads_the_newest_order(self, f) -> None:
        """Task 7432. An old order ended, and a newer one runs."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call)
            _order_set(f, order, "made_at = now() - interval '1 day'")
            with f.p.admin_engine.begin() as c:
                c.execute(text(
                    "INSERT INTO pm_agent_run_starts (organization_id, run_id, task_id,"
                    " member_email, ordered_by, seat_connection_id, agent, kind, state,"
                    " running_at, taken_by_instance)"
                    " SELECT organization_id, run_id, task_id, member_email, ordered_by,"
                    " seat_connection_id, agent, 'answer', 'running', now(), taken_by_instance"
                    " FROM pm_agent_run_starts WHERE id = CAST(:i AS uuid)"), {"i": order})
            assert await self._stop(call, f, run) == "stopping"

    async def test_a_stop_leaves_the_run_of_another_live_session(self, f) -> None:
        """Task 7432. An agent acted after the end of the job. It is of another
        session, so it reads the Stop and finishes the run itself."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            said = await call(f.watcher, "POST", f"/projects/agent-runs/{run}/activities",
                              {"type": "thought", "body": "I go on.", "idempotency_key": _key()})
            assert said.status_code == 201, said.text
            assert await self._stop(call, f, run) == "stopping"
            done = await call(f.watcher, "POST", f"/projects/agent-runs/{run}/finish",
                              {"summary": "Stopped.", "idempotency_key": _key()})
            assert done.status_code == 200, done.text
        assert _status(f, run) == "stopped"

    @pytest.mark.parametrize("stop", [True, False])
    async def test_a_refused_report_closes_a_stopping_run(self, f, stop) -> None:
        """Task 7432. The Stop came first, and then the Foreman refused the order."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=TAKEN)
            if stop:
                assert await self._stop(call, f, run) == "stopping"
            await _sync(f, jobs=[{**_job(order, "refused"), "result": "room"}])
        assert _status(f, run) == ("stopped" if stop else "awaiting")
        assert _rows(f.p, "SELECT state FROM pm_agent_run_starts WHERE id = CAST(:o AS uuid)",
                     o=order)[0].state == "refused"

    @pytest.mark.parametrize("acted", [True, False], ids=["agent_acted", "no_act"])
    async def test_the_unread_test_needs_no_flag(self, f, monkeypatch, acted) -> None:
        """R2. SW-43 is off, so no read writes ``read_at``. An act of the
        agent after the answer means that the agent read it: the report
        ``ended`` makes no run. With no act after the answer, it makes one."""
        monkeypatch.setattr(get_settings(), "agent_answer_change_enabled", False)
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            if acted:
                read = await call(f.watcher, "GET", f"/projects/agent-runs/{run}")
                assert read.status_code == 200, read.text
                said = await call(f.watcher, "POST", f"/projects/agent-runs/{run}/activities",
                                  {"type": "thought", "body": "Got it.",
                                   "idempotency_key": _key()})
                assert said.status_code == 201, said.text
            stamped = _rows(f.p, "SELECT content ? 'read_at' AS r FROM pm_agent_run_activities"
                                 " WHERE id = CAST(:a AS uuid)", a=got.json()["activity"]["id"])
            assert stamped[0].r is False
            await _sync(f, jobs=[_job(order)])
        if acted:
            assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"
        else:
            _the_hand_over(f, run)

    async def test_a_member_row_after_the_answer_is_no_agent_act(self, f) -> None:
        """G1. Alice writes a plain prompt after her answer. The row has no
        ``actor_via``, so it is no act of an agent: the report ``ended``
        starts the new run (the ``actor_via IS NOT NULL`` arm of
        ``_AGENT_AFTER_SQL``)."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            more = await call(f.alice, "POST", f"/projects/agent-runs/{run}/activities",
                              {"type": "prompt", "body": "Also check the index.",
                               "idempotency_key": _key()})
            assert more.status_code == 201, more.text
            assert more.json()["activity"]["in_reply_to"] is None
            await _sync(f, jobs=[_job(order)])
        _the_hand_over(f, run)

    async def test_a_thought_after_the_answer_counts_as_a_read(self, f, monkeypatch) -> None:
        """G2, a KNOWN LIMIT. SW-43 is off. The agent posts a thought (or a
        heartbeat) after the answer and reads nothing. Any act of the agent
        after the answer counts as a read, the rule of SW-43
        (``answer_changeable_sql``). So the report ``ended`` starts no run,
        though the agent may not have seen the answer."""
        monkeypatch.setattr(get_settings(), "agent_answer_change_enabled", False)
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            beat = await call(f.watcher, "POST", f"/projects/agent-runs/{run}/activities",
                              {"type": "thought", "body": "Working.",
                               "idempotency_key": _key()})
            assert beat.status_code == 201, beat.text
            await _sync(f, jobs=[_job(order)])
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"

    async def test_a_withdraw_before_ended_makes_no_new_run(self, f) -> None:
        """G3. Alice takes her answer back while the process runs. The live
        answer is gone, so the report ``ended`` makes no new run."""
        async with _session(f.p) as call:
            run, order, _ = await _asked(f, call, work=RUNNING)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            back = await call(f.alice, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                              {"answer_id": got.json()["activity"]["id"],
                               "idempotency_key": _key()})
            assert back.status_code == 200, back.text
            await _sync(f, jobs=[_job(order)])
        assert len(_runs_of(f, run)) == 1 and _status(f, run) != "abandoned"
        assert _orders_of(f, run)[0].state == "ended"

    async def test_a_withdraw_after_the_hand_over_gets_409(self, f) -> None:
        """R3 (§4.9). The hand-over closes the withdraw window: the old run
        is no longer ``in_progress``. The new run and its order stay."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            got = await _answer(call, f.alice, run)
            assert got.status_code == 201, got.text
            back = await call(f.alice, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                              {"answer_id": got.json()["activity"]["id"],
                               "idempotency_key": _key()})
        assert back.status_code == 409, back.text
        assert agent_runs._ANSWER_STALE in back.text
        new = _the_hand_over(f, run)
        assert [o.state for o in _orders_of(f, str(new.id))] == ["waiting"]

    async def test_a_replay_on_an_open_run_makes_nothing(self, f) -> None:
        """R4 (K5 by behaviour). The newest order was refused, so the answer
        puts its order on the same run, and that order then ends. A hook on
        the replay would see an open run and an ``ended`` newest order, and
        start a run. The replay writes nothing."""
        key = _key()
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call, work=REFUSED)
            first = await _answer(call, f.alice, run, key)
            assert first.status_code == 201, first.text
            (made,) = _answer_orders(f, run)
            _order_set(f, str(made.id), ENDED)
            again = await _answer(call, f.alice, run, key)
        assert again.status_code == 200, again.text
        assert again.json()["activity"]["id"] == first.json()["activity"]["id"]
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"
        assert [str(o.id) for o in _answer_orders(f, run)] == [str(made.id)]

    async def test_an_expired_seat_makes_no_new_run(self, f, monkeypatch) -> None:
        """R5. The seat connection expired. The answer is saved, no run is
        new, and one log line says why."""
        said: list[tuple[str, dict[str, Any]]] = []
        monkeypatch.setattr(starts, "_log", SimpleNamespace(
            info=lambda event, **kw: said.append((event, kw))))
        seat = _seat(f.p, f.org, ALICE, _connection(f.p, f.org, ALICE, CLIENT_ID, "Seat 3"))
        async with _session(f.p) as call:
            run, _, question = await _asked(f, call, seat=seat)
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE agent_connection SET expires_at = now() - interval '1 minute'"
                               " WHERE id = CAST(:c AS uuid)"), {"c": seat})
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert got.json()["activity"]["in_reply_to"] == question
        assert len(_runs_of(f, run)) == 1 and _status(f, run) == "in_progress"
        assert _answer_orders(f, run) == []
        assert ("forge.answer_run_skipped", {"run_id": run, "reason": "seat_gone"}) in said


@_DB_GATE
class TestTheLockOrder:
    """§14.2 FORGE-6b, the lock order: real races on two connections."""

    async def test_an_ended_report_and_an_answer_at_once_make_one_run(self, f) -> None:
        """N9. The process ends while Alice answers. Either one comes first,
        and the result is one new run, with no deadlock."""
        for _ in range(4):
            async with _session(f.p) as call:
                run, order, _ = await _asked(f, call, work=RUNNING)
                got = await asyncio.gather(_answer(call, f.alice, run),
                                           _sync(f, jobs=[_job(order)]),
                                           return_exceptions=True)
            bad = [g for g in got if isinstance(g, BaseException)]
            assert bad == [], bad
            assert got[0].status_code == 201, got[0].text
            _the_hand_over(f, run)

    async def test_a_mixed_report_and_a_take_at_once_do_not_deadlock(self, f) -> None:
        """N9. One report holds a live job and an ``ended`` job with an
        unread answer. A claim with the live order runs at the same time."""
        for _ in range(4):
            async with _session(f.p) as call:
                ended_run, ended_order, _ = await _asked(f, call, work=RUNNING)
                got = await _answer(call, f.alice, ended_run)
                assert got.status_code == 201, got.text
                task = _task(f)
                made = await call(f.alice, "POST", f"/projects/tasks/{task}/agent-runs",
                                  {"connection_id": f.seat, "body": "Go.", "agent": "claude"})
                assert made.status_code == 201, made.text
                live_order = made.json()["start"]["id"]
                _order_set(f, live_order, "state = 'taken', taken_at = now(),"
                                          " lease_until = now() + interval '2 minutes',"
                                          " taken_by_instance = '0123456789abcdef'")
                worker = _in_session(_agent(ALICE, f.org, f.work, VIA),
                                     secrets.token_urlsafe(16))
                jobs = [_job(live_order, "running"), _job(ended_order)]
                out = await asyncio.gather(
                    _sync(f, jobs=jobs),
                    call(worker, "POST", f"/projects/tasks/{task}/claim",
                         {"start_order": live_order}),
                    _sync(f, jobs=jobs[::-1]),
                    return_exceptions=True)
            bad = [g for g in out if isinstance(g, BaseException)]
            assert bad == [], bad
            assert out[1].status_code == 200, out[1].text
            _the_hand_over(f, ended_run)


class TestTheServerPrompt:
    """§4.9 "The fence of the prompt"."""

    def test_the_ended_branch_locks_the_run_first(self) -> None:
        """N9, the shape. A plain read, the lock of the run, then the order."""
        source = inspect.getsource(starts._apply_job)
        for writes in (("_JOB_ENDED_SQL", "_answer_after_end("), ("_JOB_REFUSED_SQL",)):
            marks = ("_JOB_RUN_SQL", "_LOCK_TASK_RUN_SQL", *writes)
            at = [source.index(m) for m in marks]
            assert at == sorted(at), dict(zip(marks, at, strict=True))
        assert "FOR" not in starts._JOB_RUN_SQL
        # Task 7432: a refused job locks its run too.
        assert set(starts._CLOSING_STATES) == {"ended", "refused"}
        assert 'job["state"] not in _CLOSING_STATES' in inspect.getsource(starts.sync_orders)
