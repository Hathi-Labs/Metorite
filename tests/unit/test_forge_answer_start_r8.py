"""FORGE-6a (task 5959): an answer makes a new start order (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §4.9 "A wake after an answer",
§4.3 to §4.5, and §14.2 FORGE-6 (6a).

A person starts an agent at a seat (FORGE-3b). The run and a ``work`` order
commit together. The agent claims the run and asks a question, and the run
moves to ``awaiting``. Then, while ``FORGE_ORGS`` holds the org of the run:

1. A NEW answer of the run's member writes ONE order of kind ``answer``, for
   the same member and the seat of the newest order, in the transaction of
   the answer (``agent_run_starts.after_member_prompt``).
2. A replay of the same answer writes nothing.
3. An answer of another person writes no order (the vet of CIV-14f).
4. An open order of the run (by the STORED state, the unique index of
   migration 705) means no new order. The answer is still saved, with 201,
   never a 500.
5. A withdraw cancels the answer order that is still ``waiting``. A
   ``taken`` order stays. A replace is a withdraw and a new answer.
6. With ``FORGE_ORGS`` off, an answer writes no order.

The R8 tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds.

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
  ``test_a_replay_of_the_answer_makes_no_order`` and
  ``test_the_hook_runs_after_the_replay_check``.
* K6. ``S`` the withdraw branch cancels nothing.
  ``test_a_withdraw_cancels_a_waiting_answer_order`` and
  ``test_a_replace_is_a_withdraw_and_a_new_answer``.
* K7. ``S`` the answer order takes kind ``work``, or another seat.
  ``test_an_answer_of_the_member_makes_one_answer_order``.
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
"""

from __future__ import annotations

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


async def _asked(f: Any, call: Any, *, work: str = "state = 'ended', result = 'done',"
                                                   " ended_at = now()") -> tuple[str, str, str]:
    """Alice starts at her seat, the watcher at the seat claims, and the
    agent asks. Then the ``work`` order takes *work*. ``(run, order, question)``."""
    task = _task(f)
    got = await call(f.alice, "POST", f"/projects/tasks/{task}/agent-runs",
                     {"connection_id": f.seat, "body": "Fix it.", "agent": "claude"})
    assert got.status_code == 201, got.text
    run, order = got.json()["run"]["id"], got.json()["start"]["id"]
    watcher = _in_session(_agent(ALICE, f.org, f.seat, VIA), secrets.token_urlsafe(16))
    claimed = await call(watcher, "POST", f"/projects/tasks/{task}/claim", {})
    assert claimed.status_code == 200, claimed.text
    asked = await call(watcher, "POST", f"/projects/agent-runs/{run}/activities",
                       {"type": "elicitation", "body": "Drop the old table?",
                        "idempotency_key": _key()})
    assert asked.status_code == 201, asked.text
    _order_set(f, order, work)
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

    async def test_an_answer_of_the_member_makes_one_answer_order(self, f) -> None:
        """K7. One order of kind ``answer``, for the same member, the seat and
        the CLI of the newest order. It waits for a Foreman."""
        async with _session(f.p) as call:
            run, _, question = await _asked(f, call)
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert got.json()["activity"]["in_reply_to"] == question
        orders = _answer_orders(f, run)
        assert len(orders) == 1, orders
        made = orders[0]
        assert (made.kind, made.state, made.member_email) == ("answer", "waiting", ALICE)
        assert str(made.seat_connection_id) == f.seat and made.agent == "claude"

    async def test_a_replay_of_the_answer_makes_no_order(self, f) -> None:
        """K5. The first order ended, so a hook on the replay would write a
        second one. The replay writes nothing."""
        key = _key()
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            first = await _answer(call, f.alice, run, key)
            assert first.status_code == 201, first.text
            (made,) = _answer_orders(f, run)
            _order_set(f, str(made.id), "state = 'ended', result = 'done', ended_at = now()")
            again = await _answer(call, f.alice, run, key)
        assert again.status_code == 200, again.text
        assert again.json()["activity"]["id"] == first.json()["activity"]["id"]
        assert [str(o.id) for o in _answer_orders(f, run)] == [str(made.id)]

    async def test_an_answer_of_another_person_makes_no_order(self, f) -> None:
        """K1. Bob may answer the question, and his answer lands. Only an
        answer of the run's member makes an order (the vet of CIV-14f)."""
        async with _session(f.p) as call:
            run, _, question = await _asked(f, call)
            got = await _answer(call, f.bob, run)
        assert got.status_code == 201, got.text
        assert got.json()["activity"]["in_reply_to"] == question
        assert _answer_orders(f, run) == []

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

    async def test_with_the_flag_off_an_answer_makes_no_order(self, f, monkeypatch) -> None:
        """K2. ``FORGE_ORGS`` off: no order, and the answer is as before."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
            monkeypatch.setattr(get_settings(), "forge_orgs", "")
            got = await _answer(call, f.alice, run)
        assert got.status_code == 201, got.text
        assert _answer_orders(f, run) == []


@_DB_GATE
class TestAWithdrawAndAReplace:
    """§14.2 FORGE-6: a withdrawn answer cancels an order that did not start."""

    async def test_a_withdraw_cancels_a_waiting_answer_order(self, f) -> None:
        """K6."""
        async with _session(f.p) as call:
            run, _, _ = await _asked(f, call)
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
            run, _, _ = await _asked(f, call)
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
            run, _, _ = await _asked(f, call)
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
