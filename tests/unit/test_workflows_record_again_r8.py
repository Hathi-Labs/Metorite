"""WS-STU BRAIN-5f-3c (task 6856) — a start that was cut off before its card comes again.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f-3c. The real store, event door,
card, answer, startup sweep and scheduler sweep on the scratch cluster, as a NOBYPASSRLS role.
The fixtures are those of ``test_workflows_record_queue_r8.py``.

``bash scripts/dev_db.sh``, then ``eval "$(bash scripts/dev_db.sh --export)"``, then
``uv run pytest tests/unit/test_workflows_record_again_r8.py -v -rs``. A skip is no pass. The
database comes from ``TENANT_LADDER_DATABASE_URL``.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from gateway.routes.workflows import (
    record_again,
    record_condition,
    record_loss,
    record_queue,
    record_write,
    runs,
    scheduler,
    service,
    triggers,
)
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_studio_workflow_write_r8 as base
from tests.unit import test_workflows_record_condition_r8 as cond
from tests.unit import test_workflows_record_loss_r8 as loss
from tests.unit import test_workflows_record_queue_r8 as queue
from tests.unit._tenant_ladder import triggers_off
from tests.unit.test_studio_workflow_write_r8 import (  # noqa: F401
    _DB_GATE,
    OWNER_A,
    _drain_runs,
    _on_app_role,
    _open,
    _scan,
    _sql,
    c,
    w,
    world,
)
from tests.unit.test_studio_workflow_write_values_r8 import v  # noqa: F401

#: The dedicated database of this file.
DB_SUFFIX = "studiowfa"
VALUE = loss.VALUE
MAX = record_write.OPEN_CARDS_MAX
MARKS = (record_loss.CAME, record_loss.CUTS, record_loss.FIRST)


def test_this_suite_is_in_the_r8_guard_list() -> None:
    assert "tests/unit/test_workflows_record_again_r8.py" in r8_lists.must_run()


async def _dead(*_a: Any, **_k: Any) -> None:
    """A process that stopped here."""


def _cut(v: Any, monkeypatch: Any, where: str = "_execute_run") -> tuple[str, int | None]:  # noqa: F811
    """One match whose process stops: before its first step, or between the pause and the card."""
    with monkeypatch.context() as m:
        m.setattr(service, where, _dead)
        made = loss._match(v)
    service._ACTIVE_BY_WORKFLOW.clear()
    service._ACTIVE_TOTAL = 0
    return made


def _boot(v: Any) -> int:  # noqa: F811
    """The gateway starts. Answers the number of runs that it failed."""
    return _on_app_role(v, service.reconcile_orphaned_runs)


def _two_steps(v: Any, wid: str) -> None:  # noqa: F811
    """start -> gate -> write -> gate2 -> write2."""
    graph = json.loads(json.dumps(base._one(
        v, "SELECT serialized FROM workflow_versions WHERE workflow_id = CAST(:wid AS uuid)",
        wid=wid).serialized))
    graph["blocks"] += [{**b, "id": f"{b['id']}2"} for b in graph["blocks"] if b["id"] != "start"]
    graph["connections"] += [{"source": "write", "target": "gate2"},
                             {"source": "gate2", "target": "write2"}]
    _sql(v, "UPDATE workflow_versions SET serialized = CAST(:g AS jsonb) "
            "WHERE workflow_id = CAST(:wid AS uuid)", g=json.dumps(graph), wid=wid)


def _add_step(v: Any, wid: str, kind: str) -> None:  # noqa: F811
    _sql(v, "UPDATE workflow_versions SET serialized = jsonb_set(serialized, '{blocks}', "
            "serialized -> 'blocks' || CAST(:b AS jsonb)) WHERE workflow_id = CAST(:wid AS uuid)",
         wid=wid, b=json.dumps([{"id": "more", "type": kind}]))


def _by(v: Any, wid: str, status: str) -> list[Any]:  # noqa: F811
    return [r for r in loss._rows(v, wid) if r.status == status]


@_DB_GATE
class TestAStartThatWasCutOffOnARealDatabase:
    @pytest.fixture(autouse=True)
    def _ready(self, v, monkeypatch):  # noqa: F811
        """One card first, and each sweep asks again at once."""
        monkeypatch.setattr(record_condition, "BUDGET_S", 20.0)
        for name, value in (("ASK_MAX_S", 30.0), ("FLOW_MAX_S", 60.0), ("SCAN_MAX_S", 60.0),
                            ("_later", {}), ("_served", {})):
            monkeypatch.setattr(record_queue, name, value)
        monkeypatch.setattr(record_again, "START_MAX_S", 60.0)
        monkeypatch.setattr(record_again, "STUCK_MAX_S", 60.0)
        monkeypatch.setattr(record_loss, "SCAN_EVERY_S", 0.0)
        monkeypatch.setattr(record_loss, "_next", {})
        monkeypatch.setattr(triggers, "CRM_EVENT_RUNS_PER_WINDOW", 200)
        if not hasattr(v, "carded"):
            wid = self._wf(v)
            loss._match(v)
            assert _open(v, wid) == 1
            v.carded = True
        _sql(v, "DELETE FROM workflow_triggers")
        _sql(v, "DELETE FROM workflow_runs")
        _sql(v, "DELETE FROM pm_tasks WHERE source = 'automation'")

    def _wf(self, v: Any) -> str:  # noqa: F811
        return cond._hear(v, cond._config(v.intake[v.org_a], VALUE))

    def _old(self, v: Any, wid: str, minutes: int = 3) -> None:  # noqa: F811
        loss._ago(v, wid, record_loss.SINCE, minutes)

    # ── The full gate ───────────────────────────────────────────────────

    def _full(self, v: Any, monkeypatch: Any, n: int = 1) -> str:  # noqa: F811
        """All places are taken, and *n* more runs passed the door before that."""
        async def not_yet(*_a: Any) -> bool:
            return False

        wid = self._wf(v)
        with monkeypatch.context() as m:
            m.setattr(record_queue, "no_place", not_yet)
            for _ in range(MAX + n):
                loss._match(v)
        return wid

    def test_a_run_at_a_full_gate_waits_again_and_gets_its_card(self, v, monkeypatch):  # noqa: F811
        wid = self._full(v, monkeypatch)
        assert queue._states(v, wid) == {"paused": MAX, "cancelled": 1, "queued": 1}
        [old], [new] = _by(v, wid, "cancelled"), _by(v, wid, "queued")
        assert (old.error, old.delivery_key) == (record_again.FULL, None)
        assert (new.record_id, new.change_id, new.package_id) == (
            old.record_id, old.change_id, old.package_id)
        assert new.delivery_key == f"record:{old.record_id}:{old.change_id}"
        assert new.trigger_payload[record_loss.CUTS] == 0
        assert record_loss.SINCE not in new.trigger_payload
        assert new.started_at == old.started_at
        assert VALUE not in json.dumps([dict(r._mapping) for r in (old, new)], default=str)
        assert loss._told(v) == 0 and loss._tasks(v) == []
        queue._say(v, _by(v, wid, "paused")[0], "no")
        _scan(v)
        assert queue._states(v, wid) == {"paused": MAX, "cancelled": 2}
        assert len(base._decisions_of(v, str(new.id))) == 1

    def test_a_full_line_makes_no_new_row_in_ten_sweeps(self, v, monkeypatch):  # noqa: F811
        wid = self._full(v, monkeypatch, 2)
        before = sorted(str(r.id) for r in loss._rows(v, wid))
        for _ in range(10):
            record_queue._later.clear()
            assert queue._sweep(v) == 0
        assert sorted(str(r.id) for r in loss._rows(v, wid)) == before

    def test_a_pause_at_the_gate_waits_and_is_asked_later(self, v, monkeypatch):  # noqa: F811
        async def yes(*_a: Any) -> bool:
            return True

        wid = self._wf(v)
        with monkeypatch.context() as m:
            m.setattr(record_write, "_paused", yes)
            loss._match(v)
        [old], [new] = _by(v, wid, "cancelled"), _by(v, wid, "queued")
        assert old.error == record_again.PAUSED
        assert str(new.id) in record_queue._later
        assert queue._sweep(v) == 0, "the same check must not run in each pass"
        record_queue._later.clear()
        assert queue._sweep(v) == 1 and _open(v, wid) == 1

    def test_a_refusal_of_the_card_does_not_come_again(self, v, monkeypatch):  # noqa: F811
        async def fault(*_a: Any, **_k: Any) -> Any:
            raise RuntimeError("no card")

        wid = self._wf(v)
        with monkeypatch.context() as m:
            m.setattr(record_write, "_open_cards", fault)
            loss._match(v)
        assert queue._states(v, wid) == {"failed": 1}
        assert loss._told(v) == 1

    # ── The restart ─────────────────────────────────────────────────────

    def test_a_running_start_comes_again_after_a_restart(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        rec, change = _cut(v, monkeypatch)
        assert _boot(v) == 0, "no run is failed"
        [old], [new] = _by(v, wid, "cancelled"), _by(v, wid, "queued")
        assert old.error == record_again.CUT and old.trigger_payload[record_loss.CAME] is True
        assert (str(new.record_id), new.change_id) == (rec, change)
        assert new.trigger_payload[record_loss.CUTS] == 1
        assert queue._sweep(v) == 1 and _open(v, wid) == 1
        [run] = _by(v, wid, "paused")
        assert run.id == new.id and run.trigger_payload[record_loss.CUTS] == 1
        assert loss._told(v) == 0 and loss._tasks(v) == []

    def test_the_engine_gets_no_mark(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch)
        _boot(v)
        seen: list[dict[str, Any]] = []
        real = service._execute_run

        async def execute(**k: Any) -> None:
            seen.append(k["trigger_payload"])
            await real(**k)

        monkeypatch.setattr(service, "_execute_run", execute)
        assert queue._sweep(v) == 1
        assert not record_loss.MARKS & set(seen[0]) and seen[0]["source"] == "studio"
        assert _open(v, wid) == 1

    def test_a_pause_with_no_card_comes_again_after_two_minutes(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch, "_hold_at_gate")
        assert queue._sweep(v) == 0
        [run] = _by(v, wid, "paused")
        assert record_loss.SINCE in run.trigger_payload, "the sweep writes the time itself"
        self._old(v, wid, 1)
        assert queue._sweep(v) == 0 and queue._states(v, wid) == {"paused": 1}
        self._old(v, wid, 3)
        assert queue._sweep(v) == 1
        assert queue._states(v, wid) == {"paused": 1, "cancelled": 1} and _open(v, wid) == 1
        [new] = _by(v, wid, "paused")
        assert record_loss.SINCE not in new.trigger_payload
        assert new.trigger_payload[record_loss.CUTS] == 1

    def test_the_third_cut_is_told_and_does_not_start(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch)
        for cuts in (1, 2):
            assert _boot(v) == 0
            assert _by(v, wid, "queued")[0].trigger_payload[record_loss.CUTS] == cuts
            with monkeypatch.context() as m:
                m.setattr(service, "_execute_run", _dead)
                assert queue._sweep(v) == 1
            service._ACTIVE_BY_WORKFLOW.clear()
        assert _boot(v) == 1
        assert queue._states(v, wid) == {"cancelled": 2, "failed": 1}
        _sql(v, "UPDATE workflow_runs SET finished_at = now() - interval '11 minutes'")
        assert queue._sweep(v) == 0
        assert loss._told(v) == 1 and len(loss._tasks(v)) == 1

    def test_a_full_gate_keeps_the_number_of_cuts(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch)
        _boot(v)
        with monkeypatch.context() as m:
            async def full(*_a: Any, **_k: Any) -> int:
                return MAX

            m.setattr(record_write, "_open_cards", full)
            assert queue._sweep(v) == 1
        [waits] = _by(v, wid, "queued")
        assert waits.trigger_payload[record_loss.CUTS] == 1
        assert queue._states(v, wid) == {"cancelled": 2, "queued": 1}

    def test_the_first_time_of_a_change_stays(self, v, monkeypatch):  # noqa: F811
        """It waited 29 days, it started, and it was cut off. It has one day left."""
        wid = self._wf(v)
        queue.TestTheLineOfRecordChangesOnARealDatabase._wait_one(self, v, monkeypatch)
        _sql(v, "UPDATE workflow_runs SET started_at = now() - interval '29 days'")
        [first] = _by(v, wid, "queued")
        with monkeypatch.context() as m:
            m.setattr(service, "_execute_run", _dead)
            assert queue._sweep(v) == 1
        service._ACTIVE_BY_WORKFLOW.clear()
        [run] = _by(v, wid, "running")
        assert run.started_at > first.started_at
        _boot(v)
        assert _by(v, wid, "queued")[0].started_at == first.started_at
        _sql(v, "UPDATE workflow_runs SET started_at = started_at - interval '2 days' "
                "WHERE status = 'queued'")
        assert queue._sweep(v) == 0 and loss._told(v) == 1
        assert f"- {record_loss.SAID['old']}: 1" in loss._tasks(v)[0].description

    def test_a_second_event_of_the_change_makes_no_row(self, v, monkeypatch):  # noqa: F811
        app, wid = v.intake[v.org_a], self._wf(v)
        rec = cond._write(v, app, "request", {"state": "Open"})[1]
        wrote = cond._write(v, app, "request", {"state": VALUE}, rec)
        with monkeypatch.context() as m:
            m.setattr(service, "_execute_run", _dead)
            cond._emit(v, app, "request", wrote, changed=("state",))
        service._ACTIVE_BY_WORKFLOW.clear()
        _boot(v)
        cond._emit(v, app, "request", wrote, changed=("state",))
        assert queue._states(v, wid) == {"cancelled": 1, "queued": 1}

    # ── The old process goes on ─────────────────────────────────────────

    @pytest.mark.parametrize("where", ["_finish_run", "_hold_at_gate"])
    def test_an_old_process_makes_no_card_and_writes_no_status(self, v, monkeypatch, where):  # noqa: F811
        """It stands before the pause, or between the pause and the card, and the new gateway
        starts the change again. Then it goes on."""
        wid = self._wf(v)
        here, go = asyncio.Event(), asyncio.Event()
        real, calls = getattr(service, where), []

        async def slow(*a: Any, **k: Any) -> Any:
            calls.append(1)
            if len(calls) == 1:
                here.set()
                await asyncio.wait_for(go.wait(), 60)
            return await real(*a, **k)

        rec = cond._write(v, v.intake[v.org_a], "request", {"state": "Open"})[1]
        wrote = cond._write(v, v.intake[v.org_a], "request", {"state": VALUE}, rec)
        monkeypatch.setattr(service, where, slow)
        seen: list[dict[str, int]] = []

        async def both() -> None:
            from acb_common.db import bind_tenant, release_tenant

            token = bind_tenant(v.org_a)
            try:
                await v.emit(cond._WORDS["update"], {
                    "package_id": v.intake[v.org_a][0], "object": "request", "record_id": rec,
                    "op": "update", "actor": OWNER_A, "changed": ["state"]},
                    link=(v.intake[v.org_a][0], rec, wrote[2]))
                await asyncio.wait_for(here.wait(), 60)
            finally:
                release_tenant(token)
            if where == "_finish_run":
                assert await service.reconcile_orphaned_runs() == 0
            else:
                await record_again.stuck(v.org_a)
                self._old(v, wid)
            assert await record_queue.scan(v.org_a) == 1
            for _ in range(600):
                if len(calls) >= 2 and _open(v, wid) == 1:
                    break
                await asyncio.sleep(0.05)
            seen.append(queue._states(v, wid))
            go.set()
            await _drain_runs()

        _on_app_role(v, both)
        assert seen == [{"cancelled": 1, "paused": 1}]
        assert queue._states(v, wid) == seen[0] and _open(v, wid) == 1
        [old] = _by(v, wid, "cancelled")
        assert old.error == record_again.CUT and base._pauses(v, str(old.id)) == 0

    @pytest.mark.parametrize("first", ["card", "again"])
    def test_the_card_and_the_new_start_wait_for_each_other(self, v, monkeypatch, first):  # noqa: F811
        """Both orders. The second one waits on the lock of the workflow."""
        monkeypatch.setattr(record_again, "LOCK_MS", 30000)
        wid = self._wf(v)
        _cut(v, monkeypatch, "_hold_at_gate")
        queue._sweep(v)
        self._old(v, wid)
        [run] = _by(v, wid, "paused")
        graph = base._one(v, "SELECT serialized FROM workflow_versions "
                             "WHERE workflow_id = CAST(:wid AS uuid)", wid=wid).serialized
        held, go = asyncio.Event(), asyncio.Event()
        real_place = record_write._take_place

        async def place(*a: Any, **k: Any) -> None:
            await real_place(*a, **k)
            if first == "card":
                held.set()
                await asyncio.wait_for(go.wait(), 60)

        async def card() -> Any:
            return await service._hold_at_gate(
                run_id=str(run.id), workflow_id=wid, workflow_name=run.workflow_name,
                node_id="gate", serialized=graph, trigger_payload={}, variables={},
                started_by="event:studio", organization_id=v.org_a, trigger_kind="event")

        async def again() -> Any:
            return await record_again._again(
                v.org_a, str(run.id), wid, graph, status="paused", cut=True,
                why=record_again.CUT)

        monkeypatch.setattr(record_write, "_take_place", place)

        async def both() -> tuple[Any, Any]:
            if first == "card":
                one = asyncio.create_task(card())
                await asyncio.wait_for(held.wait(), 60)
                two = asyncio.create_task(again())
            else:
                lock = v.admin_engine.connect()
                lock.execute(text(record_write._LOCK_CARD), {"wid": wid})
                two = asyncio.create_task(again())
                await asyncio.sleep(1.0)
                one = asyncio.create_task(card())
                await asyncio.sleep(1.0)
                lock.rollback()
                lock.close()
            done, _ = await asyncio.wait({one, two}, timeout=1.0)
            if first == "card":
                assert not done, "the new start did not wait"
            go.set()
            return await one, await two

        ended, new = _on_app_role(v, both)
        if first == "card":
            assert ended is None and new is None
            assert queue._states(v, wid) == {"paused": 1} and _open(v, wid) == 1
        else:
            assert new is not None and ended == ("cancelled", record_write.RUN_ENDED)
            assert queue._states(v, wid) == {"cancelled": 1, "queued": 1}
            assert _open(v, wid) == 0

    def test_a_run_whose_pause_was_not_stored_comes_again(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        with monkeypatch.context() as m:
            m.setattr(service, "_finish_run", _dead)
            loss._match(v)
        [new] = _by(v, wid, "queued")
        assert new.trigger_payload[record_loss.CUTS] == 1 and _open(v, wid) == 0
        assert queue._sweep(v) == 1 and _open(v, wid) == 1

    def test_the_third_cut_with_no_stored_pause_is_told(self, v, monkeypatch):  # noqa: F811
        """No restart comes, so the run must not stay ``running`` with no word."""
        wid = self._wf(v)
        with monkeypatch.context() as m:
            m.setattr(service, "_finish_run", _dead)
            m.setattr(record_again, "_TAKE_SQL", record_again._TAKE_SQL.replace(
                "AND (NOT CAST(:cut AS boolean) OR", "AND (NOT CAST(:cut AS boolean) OR false AND"))
            loss._match(v)
        [run] = loss._rows(v, wid)
        assert (run.status, run.error) == ("cancelled", record_write.STILL_RUNNING)
        assert loss._told(v) == 1

    def test_a_person_who_watches_the_run_reads_that_it_waits(self, v, monkeypatch):  # noqa: F811
        said: list[dict[str, Any]] = []
        monkeypatch.setattr(service, "_hub_emit", lambda _run, e: said.append(e))
        self._full(v, monkeypatch)
        assert said[-1]["error"] == record_again.FULL

    # ── A person who knows already ──────────────────────────────────────

    def test_a_run_that_was_told_never_comes_again(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch, "_hold_at_gate")
        loss._told(v)
        self._old(v, wid, 11)
        assert loss._told(v) == 1
        self._old(v, wid, 11)
        assert queue._sweep(v) == 0 and queue._states(v, wid) == {"paused": 1}

    def test_a_run_that_came_again_is_not_told(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch, "_hold_at_gate")
        _on_app_role(v, lambda: record_again.stuck(v.org_a))
        self._old(v, wid, 11)
        assert _on_app_role(v, lambda: record_again.stuck(v.org_a)) == 1
        assert queue._states(v, wid) == {"cancelled": 1, "queued": 1}
        [old], [new] = _by(v, wid, "cancelled"), _by(v, wid, "queued")
        assert record_loss.SINCE in old.trigger_payload
        assert record_loss.MARKS & set(new.trigger_payload) == {
            record_loss.CUTS, record_loss.FIRST}
        assert loss._told(v) == 0 and loss._tasks(v) == []

    # ── Two approvals in one run ────────────────────────────────────────

    def _after_yes(self, v: Any, monkeypatch: Any, where: str) -> tuple[str, str]:  # noqa: F811
        """A run with its first yes, whose process stands at *where*."""
        wid = self._wf(v)
        _two_steps(v, wid)
        loss._match(v)
        [run] = _by(v, wid, "paused")
        queue._say(v, run, "yes")
        if where != "answered":
            with monkeypatch.context() as m:
                m.setattr(service, where, _dead)
                _on_app_role(v, lambda: scheduler.scan_decided_pauses(v.org_a))
            service._ACTIVE_BY_WORKFLOW.clear()
        return wid, str(run.id)

    def test_the_second_card_comes_with_four_other_cards(self, v, monkeypatch):  # noqa: F811
        wid, run = self._after_yes(v, monkeypatch, "answered")
        for _ in range(MAX):  # four get a card, and the fifth finds the place taken
            loss._match(v)
        assert queue._states(v, wid) == {"paused": MAX, "queued": 1}
        _on_app_role(v, lambda: scheduler.scan_decided_pauses(v.org_a))
        assert _open(v, wid) == MAX and len(base._decisions_of(v, run)) == 2

    @pytest.mark.parametrize("where", ["answered", "_execute_run"])
    def test_the_gate_keeps_the_place_of_a_run_after_its_yes(self, v, monkeypatch, where):  # noqa: F811
        """A new match passed the door before the yes. The gate sends it back."""
        async def not_yet(*_a: Any) -> bool:
            return False

        monkeypatch.setattr(record_write, "OPEN_CARDS_MAX", 1)
        wid, run = self._after_yes(v, monkeypatch, where)
        with monkeypatch.context() as m:
            m.setattr(record_queue, "no_place", not_yet)
            loss._match(v)
        assert len(_by(v, wid, "queued")) == 1
        record_queue._later.clear()
        rows = len(loss._rows(v, wid))
        assert queue._sweep(v) == 0 and len(loss._rows(v, wid)) == rows, "the two agree"
        assert base._pauses(v, run) == 1

    def test_an_answer_that_no_pass_settles_frees_its_place(self, v, monkeypatch):  # noqa: F811
        monkeypatch.setattr(record_write, "OPEN_CARDS_MAX", 1)
        wid, _ = self._after_yes(v, monkeypatch, "answered")
        assert _on_app_role(v, lambda: record_queue.no_place(v.org_a, wid))
        # A guard of the table lets nobody move an answer.
        with v.admin_engine.begin() as conn, triggers_off(conn, "pm_decisions"):
            conn.execute(text("UPDATE pm_decisions SET answered_at = now() - interval "
                              "'61 minutes' WHERE answered_at IS NOT NULL"))
        assert not _on_app_role(v, lambda: record_queue.no_place(v.org_a, wid))
        loss._match(v)
        assert _open(v, wid) == 2, "the gate counts the same"

    def test_a_cut_after_the_first_write_does_not_come_again(self, v, monkeypatch):  # noqa: F811
        wid, run = self._after_yes(v, monkeypatch, "_hold_at_gate")
        assert queue._states(v, wid) == {"paused": 1}
        queue._sweep(v)
        self._old(v, wid, 30)
        queue._sweep(v)
        _sql(v, "UPDATE workflow_runs SET status = 'running'")
        _boot(v)
        assert [str(r.id) for r in loss._rows(v, wid)] == [run]

    # ── The runs that behave as before ──────────────────────────────────

    def test_a_workflow_with_another_step_behaves_as_before(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _add_step(v, wid, "http")
        _cut(v, monkeypatch)
        assert _boot(v) == 1 and queue._states(v, wid) == {"failed": 1}
        _sql(v, "UPDATE workflow_runs SET finished_at = now() - interval '11 minutes'")
        assert loss._told(v) == 1

    def test_a_pass_locks_no_workflow_that_may_not_wait(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch, "_hold_at_gate")
        _add_step(v, wid, "http")  # after the run, because the engine refuses a loose step
        _on_app_role(v, lambda: record_again.stuck(v.org_a))
        self._old(v, wid)
        assert queue._states(v, wid) == {"paused": 1}
        with cond._statements() as seen:
            assert _on_app_role(v, lambda: record_again.stuck(v.org_a)) == 0
        assert [s for s in seen if "FROM workflow_versions" in s], "the run was asked"
        assert not [s for s in seen if "FOR NO KEY UPDATE" in s]

    def test_a_workflow_with_another_step_counts_open_cards_only(self, v, monkeypatch):  # noqa: F811
        monkeypatch.setattr(record_write, "OPEN_CARDS_MAX", 1)
        wid, _ = self._after_yes(v, monkeypatch, "answered")
        monkeypatch.setattr(record_queue, "can_wait", lambda *_a: False)
        loss._match(v)
        assert _open(v, wid) == 2

    @pytest.mark.parametrize("sql", [
        "UPDATE workflow_runs SET delivery_key = NULL",
        "UPDATE workflow_runs SET delivery_key = 'record:other'",
        "UPDATE workflow_runs SET trigger_kind = 'schedule'",
        "UPDATE workflow_runs SET started_by = 'event:webhook'",
        "DELETE FROM workflow_versions WHERE workflow_id = CAST(:wid AS uuid)",
        "UPDATE workflow_versions SET serialized = '[]' WHERE workflow_id = CAST(:wid AS uuid)",
    ])
    def test_each_other_run_fails_at_the_start_as_before(self, v, monkeypatch, sql):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch)
        _sql(v, sql, **({"wid": wid} if ":wid" in sql else {}))
        assert _boot(v) == 1 and queue._states(v, wid) == {"failed": 1}

    @pytest.mark.parametrize("kind", ["manual", "webhook", "safe"])
    def test_a_typed_mark_stops_no_end_of_a_run(self, v, monkeypatch, kind):  # noqa: F811
        wid = self._wf(v)
        typed = {record_loss.CAME: True, record_loss.CUTS: 1, "x": 1}

        async def go() -> str:
            run = await service.start_run(
                workflow_id=wid, workflow_name="x", version=1,
                serialized=base.compile_graph({
                    "nodes": [base._node("start", "trigger", config={"kind": "manual"}),
                              base._node("done", "output", config={"value": "end"})],
                    "edges": base._edges(("start", "done"))}),
                trigger_kind="manual" if kind == "safe" else kind, trigger_payload=typed,
                run_mode=service.RUN_MODE_SAFE if kind == "safe" else None, organization_id=v.org_a,
                started_by=OWNER_A)
            await _drain_runs()
            return run

        run = _on_app_role(v, go)
        [row] = [r for r in loss._rows(v, wid) if str(r.id) == run]
        assert (row.status, row.error) == ("succeeded", None) and row.trigger_payload == typed

    def test_run_again_keeps_the_payload_of_a_sender(self, v):  # noqa: F811
        """An event with no record link can hold any key."""
        sent = {"source": "erp", record_loss.FIRST: "x", record_loss.TOLD: "y"}
        wid = self._wf(v)
        loss._match(v)
        _sql(v, "UPDATE workflow_runs SET trigger_payload = CAST(:p AS jsonb), package_id = NULL, "
                "record_id = NULL, started_by = 'event:erp'", p=json.dumps(sent))
        [row] = loss._rows(v, wid)
        assert _on_app_role(v, lambda: runs.input_for(row, cond._user(OWNER_A, v.org_a))) == sent

    def test_run_again_takes_the_marks_out_of_a_record_event(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch)
        _boot(v)
        user = cond._user(OWNER_A, v.org_a)

        async def read() -> list[dict[str, Any]]:
            from acb_common.db import bind_tenant, release_tenant

            token = bind_tenant(v.org_a)
            try:
                return [await runs.input_for(r, user) for r in loss._rows(v, wid)]
            finally:
                release_tenant(token)

        for stored in _on_app_role(v, read):
            assert stored["source"] == "studio" and not record_loss.MARKS & set(stored)

    # ── The start of the gateway ────────────────────────────────────────

    def test_a_lock_at_the_start_does_not_stop_the_gateway(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch)
        monkeypatch.setattr(record_again, "LOCK_MS", 200)
        with v.admin_engine.connect() as conn:
            conn.execute(text(record_write._LOCK_CARD), {"wid": wid})
            assert _boot(v) == 1
            conn.rollback()
        assert queue._states(v, wid) == {"failed": 1}
        _sql(v, "UPDATE workflow_runs SET finished_at = now() - interval '11 minutes'")
        assert loss._told(v) == 1 and len(loss._tasks(v)) == 1

    def test_a_deadline_at_the_start_fails_the_runs_that_are_left(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch)
        monkeypatch.setattr(record_again, "START_MAX_S", 0.0)
        assert _boot(v) == 1 and queue._states(v, wid) == {"failed": 1}

    def test_a_row_that_cannot_be_written_undoes_the_end(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch)
        with monkeypatch.context() as m:
            m.setattr(record_again, "_BACK_SQL", "SELECT 1 / 0")
            assert _on_app_role(v, lambda: record_again.at_start(v.org_a)) == 0
        [row] = loss._rows(v, wid)
        assert row.status == "running" and row.delivery_key
        assert record_loss.CAME not in row.trigger_payload

    # ── The live version, and two sweeps ────────────────────────────────

    def test_a_task_step_in_the_live_version_is_told_at_once(self, v, monkeypatch):  # noqa: F811
        """The event door refuses this version, so the sweep asks the steps first."""
        wid = self._wf(v)
        queue.TestTheLineOfRecordChangesOnARealDatabase._wait_one(self, v, monkeypatch)
        _add_step(v, wid, "pm_task")
        assert queue._sweep(v) == 0
        [row] = loss._rows(v, wid)
        assert (row.status, row.error) == ("cancelled", record_queue.STEPS_REASON)
        assert loss._told(v) == 1

    def test_a_value_that_is_gone_is_no_loss_with_new_steps(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        [(rec, _)] = queue.TestTheLineOfRecordChangesOnARealDatabase._wait_one(
            self, v, monkeypatch)
        _add_step(v, wid, "pm_task")
        cond._write(v, v.intake[v.org_a], "request", {"state": "Open"}, rec)
        assert queue._sweep(v) == 0
        [row] = loss._rows(v, wid)
        assert (row.status, row.error) == ("cancelled", record_queue.NOT_NOW)
        assert loss._told(v) == 0

    def test_a_missing_version_leaves_the_change_in_the_line(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        queue.TestTheLineOfRecordChangesOnARealDatabase._wait_one(self, v, monkeypatch)
        _sql(v, "DELETE FROM workflow_versions WHERE workflow_id = CAST(:wid AS uuid)", wid=wid)
        assert queue._sweep(v) == 0 and queue._states(v, wid) == {"queued": 1}

    def test_two_sweeps_and_one_free_place_give_one_card(self, v, monkeypatch):  # noqa: F811
        """Each sweep read the line before the other one started its change."""
        monkeypatch.setattr(record_write, "OPEN_CARDS_MAX", 1)
        monkeypatch.setattr(service, "MAX_CONCURRENT_RUNS_PER_WORKFLOW", 100)
        wid = self._wf(v)
        queue.TestTheLineOfRecordChangesOnARealDatabase._wait_one(self, v, monkeypatch, 2)
        came: list[str] = []
        both_here = asyncio.Event()
        real = record_queue._start

        async def start(org: str, flow: Any, one: Any, *rest: Any) -> str:
            came.append(one.id)
            if len(came) == 2:
                both_here.set()
            await asyncio.wait_for(both_here.wait(), 30)
            return await real(org, flow, one, *rest)

        monkeypatch.setattr(record_queue, "_start", start)

        async def both() -> None:
            async def sweep() -> None:
                await record_queue.scan(v.org_a)

            first = asyncio.create_task(sweep())
            while not came:
                await asyncio.sleep(0.01)
            await asyncio.gather(first, sweep())  # the second one skips the row of the first
            await _drain_runs()

        _on_app_role(v, both)
        assert len(set(came)) == 2
        assert _open(v, wid) == 1 and len(_by(v, wid, "queued")) == 1

    def test_the_count_of_the_line_comes_after_its_lock(self, v, monkeypatch):  # noqa: F811
        """Another door adds the last change while this one waits for the lock."""
        wid = self._wf(v)
        monkeypatch.setattr(record_queue, "WAITING_MAX", 1)
        row = SimpleNamespace(workflow_id=wid, name="x", latest_version=1)
        link = (v.intake[v.org_a][0], str(uuid.uuid4()), 1)

        async def body() -> str:
            with v.admin_engine.connect() as conn:
                conn.execute(text(record_write._LOCK_CARD), {"wid": wid})
                kept = asyncio.create_task(record_queue.keep(v.org_a, row, {}, link, "no"))
                await asyncio.sleep(1.0)
                conn.execute(text(
                    "INSERT INTO workflow_runs (workflow_id, workflow_name, version, "
                    "trigger_kind, trigger_payload, status, started_by, organization_id) VALUES "
                    "(CAST(:wid AS uuid), 'x', 1, 'event', '{}', 'queued', :by, "
                    "CAST(:o AS uuid))"), {"wid": wid, "by": record_queue.STARTED_BY, "o": v.org_a})
                conn.commit()
                return await kept

        assert _on_app_role(v, body) == record_queue.LINE_REASON
        assert queue._states(v, wid) == {"queued": 1}

    # ── The flag ────────────────────────────────────────────────────────

    def test_off_the_flag_no_statement_of_this_slice_goes_out(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _cut(v, monkeypatch)
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
        with cond._statements() as seen:
            assert _on_app_role(v, lambda: record_again.stuck(v.org_a)) == 0
            assert _on_app_role(v, lambda: record_again.at_start(v.org_a)) == 0
        assert seen == []
        with cond._statements() as seen:
            assert _boot(v) == 1
        assert queue._states(v, wid) == {"failed": 1}
        assert not [s for s in seen if any(mark in s for mark in MARKS)]
