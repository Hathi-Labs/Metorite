"""WS-STU BRAIN-5f-3b (task 6848) — a match with no free place waits, and it starts later.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f-3b. The real store, event
door, card, answer and sweeps on the scratch cluster, as a NOBYPASSRLS role with two
organizations. The fixtures are those of ``test_workflows_record_loss_r8.py``. The hermetic
part is in ``test_workflows_record_queue.py``.

``bash scripts/dev_db.sh``, then ``eval "$(bash scripts/dev_db.sh --export)"``, then
``uv run pytest tests/unit/test_workflows_record_queue_r8.py -v -rs``. A skip is no pass. The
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
    crud,
    publish,
    record_condition,
    record_loss,
    record_queue,
    record_write,
    runs,
    service,
    triggers,
)
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_studio_workflow_write_r8 as base
from tests.unit import test_workflows_record_condition_r8 as cond
from tests.unit import test_workflows_record_loss_r8 as loss
from tests.unit.test_studio_workflow_write_r8 import (  # noqa: F401
    _DB_GATE,
    OWNER_A,
    OWNER_B,
    _answer,
    _decisions_of,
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
DB_SUFFIX = "studiowfq"
VALUE = loss.VALUE
MAX = record_write.OPEN_CARDS_MAX


def test_this_suite_is_in_the_r8_guard_list() -> None:
    assert "tests/unit/test_workflows_record_queue_r8.py" in r8_lists.must_run()


def _states(v: Any, wid: str) -> dict[str, int]:  # noqa: F811
    out: dict[str, int] = {}
    for row in loss._rows(v, wid):
        out[row.status] = out.get(row.status, 0) + 1
    return out


def _line(v: Any, wid: str) -> list[Any]:  # noqa: F811
    return [r for r in sorted(loss._rows(v, wid), key=lambda r: r.change_id or 0)
            if r.status == "queued"]


def _sweep(v: Any, org: str = "") -> int:  # noqa: F811
    async def body() -> int:
        try:
            return await record_queue.scan(org or v.org_a)
        finally:
            await _drain_runs()

    return _on_app_role(v, body)


def _say(v: Any, run: Any, key: str) -> None:  # noqa: F811
    """The owner answers the card of *run*."""
    [made] = _decisions_of(v, str(run.id))
    _answer(v, v.org_a, OWNER_A, str(made.id), key)


def _paused(m: Any) -> None:
    async def paused(*_a: Any) -> str:
        return "A connection is missing."

    m.setattr(publish, "trigger_pause", paused)


@_DB_GATE
class TestTheLineOfRecordChangesOnARealDatabase:
    @pytest.fixture(autouse=True)
    def _ready(self, v, monkeypatch):  # noqa: F811
        """One card first, and each sweep asks again at once."""
        monkeypatch.setattr(record_condition, "BUDGET_S", 20.0)
        monkeypatch.setattr(record_queue, "ASK_MAX_S", 30.0)
        monkeypatch.setattr(record_queue, "FLOW_MAX_S", 60.0)
        monkeypatch.setattr(record_queue, "SCAN_MAX_S", 60.0)
        monkeypatch.setattr(record_queue, "_later", {})
        monkeypatch.setattr(record_queue, "_served", {})
        monkeypatch.setattr(record_loss, "SCAN_EVERY_S", 0.0)
        monkeypatch.setattr(record_loss, "_next", {})
        if not hasattr(v, "carded"):
            wid = self._wf(v)
            loss._match(v)
            assert _open(v, wid) == 1
            v.carded = True
        _sql(v, "DELETE FROM workflow_triggers")
        _sql(v, "DELETE FROM workflow_runs")
        _sql(v, "DELETE FROM pm_tasks WHERE source = 'automation'")

    def _wf(self, v: Any, **over: Any) -> str:  # noqa: F811
        return cond._hear(v, cond._config(v.intake[v.org_a], **over))

    def _wait_one(self, v: Any, monkeypatch: Any, times: int = 1) -> list[Any]:  # noqa: F811
        """Changes that wait, because the workflow was paused. Then it is repaired."""
        with monkeypatch.context() as m:
            _paused(m)
            return [loss._match(v) for _ in range(times)]

    # ── The door ────────────────────────────────────────────────────────

    def test_the_sixth_match_waits_with_its_ids_and_no_value(self, v):  # noqa: F811
        wid = self._wf(v)
        made = [loss._match(v) for _ in range(MAX + 2)]
        assert _states(v, wid) == {"paused": MAX, "queued": 2}
        rows = _line(v, wid)
        assert [(str(r.package_id), str(r.record_id), r.change_id) for r in rows] == [
            (v.intake[v.org_a][0], *one) for one in made[MAX:]]
        for row in rows:
            assert (row.started_by, row.error) == (record_queue.STARTED_BY, record_queue.WAITS)
            assert row.delivery_key == f"record:{row.record_id}:{row.change_id}"
            assert VALUE not in json.dumps(dict(row._mapping), default=str)
        assert loss._told(v) == 0 and loss._tasks(v) == []

    @pytest.mark.parametrize("how", ["rush", "paused"])
    def test_a_rush_and_a_pause_wait_and_start_after_it(self, v, monkeypatch, how):  # noqa: F811
        wid = self._wf(v)
        with monkeypatch.context() as m:
            loss._broken(m, how)
            loss._match(v)
            assert _states(v, wid) == {"queued": 1}
            assert _sweep(v) == 0 and _states(v, wid) == {"queued": 1}
        assert _sweep(v) == 1
        assert _states(v, wid) == {"paused": 1} and _open(v, wid) == 1

    def test_a_new_match_never_jumps_the_line(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        [first] = self._wait_one(v, monkeypatch)
        second = loss._match(v)
        assert [r.change_id for r in _line(v, wid)] == [first[1], second[1]]
        order: list[int] = []
        real = record_queue._start

        async def start(org: str, flow: Any, one: Any, *rest: Any) -> str:
            order.append(one.change_id)
            return await real(org, flow, one, *rest)

        monkeypatch.setattr(record_queue, "_start", start)
        assert _sweep(v) == 2 and order == [first[1], second[1]]

    def test_the_same_change_two_times_has_one_row(self, v, monkeypatch):  # noqa: F811
        app, wid = v.intake[v.org_a], self._wf(v)
        rec = cond._write(v, app, "request", {"state": "Open"})[1]
        wrote = cond._write(v, app, "request", {"state": VALUE}, rec)
        with monkeypatch.context() as m:
            _paused(m)
            for _ in range(2):
                cond._emit(v, app, "request", wrote, changed=("state",))
        cond._emit(v, app, "request", wrote, changed=("state",))
        assert _states(v, wid) == {"queued": 1}
        assert _sweep(v) == 1
        cond._emit(v, app, "request", wrote, changed=("state",))
        assert _states(v, wid) == {"paused": 1}

    def test_a_match_over_the_stop_limit_never_waits(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        monkeypatch.setattr(triggers, "CRM_EVENT_RUNS_PER_WINDOW", 1)
        loss._match(v)
        loss._match(v)
        assert _states(v, wid) == {"paused": 1, "cancelled": 1}
        assert loss._rows(v, wid)[-1].error == triggers.RECORD_WINDOW_REASON

    def test_a_full_gate_comes_before_the_stop_limit(self, v, monkeypatch):  # noqa: F811
        """Many real approvals at one time wait. They are no storm."""
        wid = self._wf(v)
        monkeypatch.setattr(triggers, "CRM_EVENT_RUNS_PER_WINDOW", MAX)
        for _ in range(MAX + 1):
            loss._match(v)
        assert _states(v, wid) == {"paused": MAX, "queued": 1}

    def test_a_workflow_with_another_step_keeps_the_lost_row(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _sql(v, "UPDATE workflow_versions SET serialized = jsonb_set(serialized, '{blocks}', "
                "serialized -> 'blocks' || '[{\"id\": \"web\", \"type\": \"http\"}]') "
                "WHERE workflow_id = CAST(:wid AS uuid)", wid=wid)
        with monkeypatch.context() as m:
            loss._broken(m, "paused")
            loss._match(v)
        [row] = loss._rows(v, wid)
        assert (row.status, row.error) == ("cancelled", triggers.PAUSED_REASON)

    def test_the_line_holds_a_hundred_and_the_next_one_is_told(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        monkeypatch.setattr(record_queue, "WAITING_MAX", 2)
        with monkeypatch.context() as m:
            _paused(m)
            for _ in range(3):
                loss._match(v)
        assert _states(v, wid) == {"queued": 2, "cancelled": 1}
        [lost] = [r for r in loss._rows(v, wid) if r.status == "cancelled"]
        assert lost.trigger_payload[record_loss.WHY] == record_loss.LINE
        assert loss._told(v) == 1
        assert f"- {record_loss.SAID['line']}: 1" in loss._tasks(v)[0].description

    def test_two_doors_wait_for_each_other_so_the_bound_is_exact(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        (rec, change), row = self._wait_one(v, monkeypatch)[0], SimpleNamespace(
            workflow_id=wid, name="x", latest_version=1)

        async def body() -> bool:
            link = (v.intake[v.org_a][0], rec, change + 1000)
            with v.admin_engine.connect() as conn:  # another door holds the row
                conn.execute(text(record_write._LOCK_CARD), {"wid": wid})
                kept = asyncio.create_task(record_queue.keep(v.org_a, row, {}, link, "no"))
                done, _ = await asyncio.wait({kept}, timeout=1.0)
                conn.rollback()
            return not done and await kept == ""

        assert _on_app_role(v, body) and _states(v, wid) == {"queued": 2}

    def test_a_line_that_cannot_be_written_is_a_lost_match(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        with monkeypatch.context() as m:
            _paused(m)
            m.setattr(record_queue, "_KEEP_SQL", "SELECT 1 / 0")
            loss._match(v)
        [row] = loss._rows(v, wid)
        assert (row.status, row.error) == ("cancelled", triggers.PAUSED_REASON)

    # ── The start ───────────────────────────────────────────────────────

    def test_an_answer_frees_one_place_and_the_oldest_change_starts(self, v):  # noqa: F811
        wid = self._wf(v)
        for _ in range(MAX + 2):
            loss._match(v)
        first, second = _line(v, wid)
        assert _sweep(v) == 0, "no place is free"
        _say(v, next(r for r in loss._rows(v, wid) if r.status == "paused"), "no")

        async def both() -> None:
            from gateway.routes.workflows import scheduler

            await scheduler.scan_due_waits(None)
            await _drain_runs()

        _on_app_role(v, both)
        assert [r.id for r in _line(v, wid)] == [second.id]
        started = next(r for r in loss._rows(v, wid) if r.id == first.id)
        assert (started.status, started.started_by, started.error) == (
            "paused", "event:studio", None)
        assert started.started_at > first.started_at
        assert (started.record_id, started.change_id) == (first.record_id, first.change_id)
        assert _open(v, wid) == MAX and len(_decisions_of(v, str(first.id))) == 1

    def test_the_yes_of_a_change_that_waited_writes_once(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        self._wait_one(v, monkeypatch)
        assert _sweep(v) == 1
        [run] = loss._rows(v, wid)
        orders = base._records(v, v.desk[1]["order"])
        _say(v, run, "yes")
        assert _scan(v) == 1 and _scan(v) == 0
        assert _states(v, wid) == {"succeeded": 1}
        assert base._records(v, v.desk[1]["order"]) == orders + 1

    def test_two_sweeps_at_one_time_start_it_once(self, v, monkeypatch):  # noqa: F811
        """Both read the line before one of them takes the row."""
        wid = self._wf(v)
        self._wait_one(v, monkeypatch)
        gate, came = asyncio.Event(), []
        real = record_queue._start

        async def start(*a: Any) -> str:
            came.append(1)
            if len(came) == 2:
                gate.set()
            await asyncio.wait_for(gate.wait(), 20)
            return await real(*a)

        monkeypatch.setattr(record_queue, "_start", start)

        async def both() -> list[int]:
            async def one() -> int:
                record_queue._later.clear()
                return await record_queue.scan(v.org_a)

            first = asyncio.create_task(one())
            while not came:
                await asyncio.sleep(0.01)
            got = [await one(), await first]
            await _drain_runs()
            return got

        assert sorted(_on_app_role(v, both)) == [0, 1]
        assert len(came) == 2 and _states(v, wid) == {"paused": 1} and _open(v, wid) == 1

    def test_only_the_free_places_are_used(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        self._wait_one(v, monkeypatch, MAX + 1)
        monkeypatch.setattr(service, "MAX_CONCURRENT_RUNS_PER_WORKFLOW", 100)
        assert _sweep(v) == MAX
        assert _states(v, wid) == {"paused": MAX, "queued": 1}
        assert _sweep(v) == 0

    def test_a_live_run_with_no_card_holds_a_place(self, v, monkeypatch):  # noqa: F811
        async def dead(**_k: Any) -> None:
            return None

        wid = self._wf(v)
        self._wait_one(v, monkeypatch, 2)
        monkeypatch.setattr(record_write, "OPEN_CARDS_MAX", 1)
        with monkeypatch.context() as m:
            m.setattr(service, "_execute_run", dead)
            assert _sweep(v) == 1
        service._ACTIVE_BY_WORKFLOW.pop(wid, None)
        assert _sweep(v) == 0 and _states(v, wid) == {"running": 1, "queued": 1}
        _sql(v, "UPDATE workflow_runs SET started_at = now() - interval '61 minutes' "
                "WHERE status = 'running'")
        assert _sweep(v) == 1

    @pytest.mark.parametrize("status", ["running", "paused"])
    def test_a_run_that_can_still_make_a_card_holds_a_place(self, v, monkeypatch, status):  # noqa: F811
        """A run that started two hours ago got its yes now and goes on to its second approval
        (``running``), or its card is not written yet (``paused`` with no pending pause)."""
        wid = self._wf(v)
        loss._match(v)
        self._wait_one(v, monkeypatch)
        monkeypatch.setattr(record_write, "OPEN_CARDS_MAX", 1)
        answered = ("UPDATE workflow_run_pauses SET status = 'resolved', "
                    "resolved_at = now() - make_interval(mins => :m)")
        _sql(v, answered, m=1)
        _sql(v, "UPDATE workflow_runs SET status = :s, started_at = now() - interval '2 hours' "
                "WHERE status = 'paused'", s=status)
        assert _on_app_role(v, lambda: record_queue.no_place(v.org_a, wid))
        assert _sweep(v) == 0 and _states(v, wid) == {status: 1, "queued": 1}
        _sql(v, answered, m=61)
        assert _sweep(v) == 1

    def test_a_row_that_another_sweep_took_keeps_its_place(self, v, monkeypatch):  # noqa: F811
        """The places and the line come from one statement."""
        wid = self._wf(v)
        self._wait_one(v, monkeypatch)
        with cond._statements() as seen:
            assert _sweep(v) == 1
        assert _states(v, wid) == {"paused": 1}
        [line] = [s for s in seen if "ORDER BY r.change_id" in s]
        assert "AS taken" in line and "d.answered_at IS NULL" in line

    def test_a_started_change_counts_for_the_stop_limit(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        self._wait_one(v, monkeypatch, 3)
        monkeypatch.setattr(triggers, "CRM_EVENT_RUNS_PER_WINDOW", 2)
        assert _sweep(v) == 2, "a waiting row is no start, and each started one is"
        assert _states(v, wid) == {"paused": 2, "queued": 1}
        assert _sweep(v) == 0
        _sql(v, "UPDATE workflow_runs SET started_at = now() - interval '2 minutes' "
                "WHERE status = 'paused'")
        assert _sweep(v) == 1

    def test_the_live_version_runs(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        self._wait_one(v, monkeypatch)
        _sql(v, "INSERT INTO workflow_versions (workflow_id, version, serialized, published_by, "
                "organization_id) SELECT workflow_id, 2, serialized, published_by, "
                "organization_id FROM workflow_versions WHERE workflow_id = CAST(:wid AS uuid)",
             wid=wid)
        _sql(v, "UPDATE workflows SET latest_version = 2 WHERE id = CAST(:wid AS uuid)", wid=wid)
        assert _sweep(v) == 1
        assert [(r.status, r.version) for r in loss._rows(v, wid)] == [("paused", 2)]

    # ── The question comes again ────────────────────────────────────────

    @pytest.mark.parametrize("step", ["http", "output"])
    def test_a_new_version_without_a_yes_never_runs_from_the_line(self, v, monkeypatch, step):  # noqa: F811
        """The live version is another one now: a step that acts, or no write at all."""
        wid = self._wf(v)
        self._wait_one(v, monkeypatch, 2)
        more = "" if step == "output" else "serialized -> 'blocks' || "
        _sql(v, "UPDATE workflow_versions SET serialized = jsonb_set(serialized, '{blocks}', "
                f"{more}CAST(:b AS jsonb)) WHERE workflow_id = CAST(:wid AS uuid)",
             wid=wid, b=json.dumps([{"id": "web", "type": step}]))
        _sql(v, "UPDATE workflow_runs SET started_at = now() - interval '29 days'")
        assert _sweep(v) == 0 and _states(v, wid) == {"cancelled": 2}
        # The sweep of the losses reads 30 days, so the end counts and not the wait.
        assert base._one(v, "SELECT min(started_at) > now() - interval '1 hour' AS new "
                            "FROM workflow_runs").new
        assert {r.error for r in loss._rows(v, wid)} == {record_queue.STEPS_REASON}
        assert loss._told(v) == 2
        assert f"- {record_loss.SAID['new_steps']}: 2" in loss._tasks(v)[0].description

    def test_a_trigger_that_lost_its_condition_starts_the_change(self, v, monkeypatch):  # noqa: F811
        """The workflow hears each update now. The change still counts, as at the door."""
        app, wid = v.intake[v.org_a], self._wf(v)
        [(rec, _)] = self._wait_one(v, monkeypatch)
        cond._write(v, app, "request", {"state": "Open"}, rec)
        _sql(v, "UPDATE workflow_triggers SET config = CAST(:c AS jsonb) "
                "WHERE workflow_id = CAST(:wid AS uuid)",
             c=json.dumps(cond._plain(cond._config(app))), wid=wid)
        assert _sweep(v) == 1 and _states(v, wid) == {"paused": 1}

    def test_a_question_that_hangs_ends(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        self._wait_one(v, monkeypatch)

        async def hang(*_a: Any) -> bool:
            await asyncio.sleep(60)
            return False

        monkeypatch.setattr(record_queue, "ASK_MAX_S", 2.0)
        monkeypatch.setattr(triggers, "_event_paused", hang)
        assert _sweep(v) == 0 and _states(v, wid) == {"queued": 1}

    @pytest.mark.parametrize("how", ["changed", "again", "gone"])
    def test_a_value_that_is_gone_ends_the_wait_with_no_task(self, v, monkeypatch, how):  # noqa: F811
        app, wid = v.intake[v.org_a], self._wf(v)
        [(rec, _)] = self._wait_one(v, monkeypatch)
        if how == "gone":
            _sql(v, "DELETE FROM studio_records WHERE id = CAST(:r AS uuid)", r=rec)
        else:
            cond._write(v, app, "request", {"state": "Open"}, rec)
        if how == "again":  # the later change has an event of its own
            cond._write(v, app, "request", {"state": VALUE}, rec)
        assert _sweep(v) == 0
        [row] = loss._rows(v, wid)
        assert (row.status, row.error) == ("cancelled", record_queue.NOT_NOW)
        assert loss._told(v) == 0 and loss._tasks(v) == []

    def test_a_fault_keeps_the_change_and_stops_no_other_one(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        (bad, _), (_, good) = self._wait_one(v, monkeypatch, 2)
        real = record_condition._read

        async def read(db: Any, **k: Any) -> Any:
            if k["record_id"] == bad:
                raise ConnectionError("lost")
            return await real(db, **k)

        monkeypatch.setattr(record_condition, "_read", read)
        assert _sweep(v) == 1
        assert {(r.change_id == good, r.status) for r in loss._rows(v, wid)} == {
            (True, "paused"), (False, "queued")}
        monkeypatch.setattr(record_condition, "_read", real)
        assert _sweep(v) == 0, "it is asked again after some minutes"
        record_queue._later.clear()
        assert _sweep(v) == 1

    def test_the_present_owner_reads_and_gets_the_card(self, v, monkeypatch):  # noqa: F811
        """The person who published the workflow is another one."""
        wid = self._wf(v)
        self._wait_one(v, monkeypatch)
        _sql(v, "UPDATE workflows SET owner_email = :e WHERE id = CAST(:wid AS uuid)",
             e=cond.PUBLISHER, wid=wid)
        assert _sweep(v) == 0, "this person may not read the app"
        assert _states(v, wid) == {"queued": 1}
        _sql(v, "UPDATE workflows SET owner_email = :e WHERE id = CAST(:wid AS uuid)",
             e=OWNER_A, wid=wid)
        record_queue._later.clear()
        assert _sweep(v) == 1

    @pytest.mark.parametrize(("sql", "left"), [
        ("UPDATE workflows SET status = 'disabled' WHERE id = CAST(:wid AS uuid)", "queued"),
        ("UPDATE workflow_triggers SET enabled = false "
         "WHERE workflow_id = CAST(:wid AS uuid)", "queued"),
        ("DELETE FROM workflow_triggers WHERE workflow_id = CAST(:wid AS uuid)", "cancelled"),
        ("DELETE FROM workflows WHERE id = CAST(:wid AS uuid)", "cancelled"),
    ])
    def test_a_workflow_that_is_off_waits_and_one_that_is_gone_ends(
            self, v, monkeypatch, sql, left):  # noqa: F811
        wid = self._wf(v)
        self._wait_one(v, monkeypatch)
        _sql(v, sql, wid=wid)
        assert _sweep(v) == 0 and _states(v, wid) == {left: 1}
        assert loss._told(v) == 0 and loss._tasks(v) == []

    def test_a_change_that_waited_thirty_days_is_told(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        self._wait_one(v, monkeypatch, 2)
        _sql(v, "UPDATE workflow_runs SET started_at = now() - interval '31 days' "
                "WHERE change_id = (SELECT min(change_id) FROM workflow_runs)")
        assert _sweep(v) == 1
        assert _states(v, wid) == {"cancelled": 1, "paused": 1}
        assert loss._told(v) == 1
        assert f"- {record_loss.SAID['old']}: 1" in loss._tasks(v)[0].description

    # ── The history, the flag and the organizations ─────────────────────

    def test_the_line_hides_no_card_in_the_history(self, v, monkeypatch):  # noqa: F811
        from acb_common.db import bind_tenant, release_tenant

        wid = self._wf(v)
        loss._match(v)
        waiting = [x[1] for x in self._wait_one(v, monkeypatch, 3)]

        async def read() -> tuple[Any, Any]:
            token = bind_tenant(v.org_a)
            try:
                user = cond._user(OWNER_A, v.org_a)
                return (await runs.list_runs(wid, limit=2, user=user),
                        await crud.list_workflows(user=user))
            finally:
                release_tenant(token)

        rows, flows = _on_app_role(v, read)
        assert [r["status"] for r in rows] == ["paused", "queued", "queued"]
        by_id = {str(r.id): r.change_id for r in loss._rows(v, wid)}
        assert [by_id[r["id"]] for r in rows[1:]] == waiting[:2]
        assert next(f for f in flows if f["id"] == wid)["last_run_status"] == "paused"

    def test_with_the_flag_off_the_line_stays_and_no_statement_goes_out(
            self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        self._wait_one(v, monkeypatch)
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
        with cond._statements() as seen:
            assert _sweep(v) == 0
        assert seen == [] and _states(v, wid) == {"queued": 1}

    def test_a_flag_that_goes_off_in_a_pass_ends_no_row(self, v, monkeypatch):  # noqa: F811
        """Each trigger is then silent. That is no reason to end a change that waits."""
        wid = self._wf(v)
        self._wait_one(v, monkeypatch, 2)
        real = record_queue._ask

        async def ask(*a: Any) -> Any:
            monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
            return await real(*a)

        monkeypatch.setattr(record_queue, "_ask", ask)
        assert _sweep(v) == 0 and _states(v, wid) == {"queued": 2}

    @pytest.mark.parametrize("plain", [True, False])
    def test_a_start_with_a_free_place_sends_no_statement_more(self, v, monkeypatch, plain):  # noqa: F811
        config = cond._config(v.intake[v.org_a])
        cond._hear(v, cond._plain(config) if plain else config)
        app = v.intake[v.org_a]

        def count() -> int:
            rec = cond._write(v, app, "request", {"state": "Open"})[1]
            wrote = cond._write(v, app, "request", {"state": VALUE}, rec)
            with cond._statements() as seen:
                cond._emit(v, app, "request", wrote, changed=("state",))
            return len(seen)

        with_it = count()
        monkeypatch.setattr(record_queue, "can_wait", lambda *_a: False)
        assert count() == with_it

    def test_the_sweep_of_one_organization_leaves_the_other_one_alone(self, v, monkeypatch):  # noqa: F811
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", f"{v.org_a},{v.org_b}")
        self._wf(v)
        self._wait_one(v, monkeypatch)
        other = str(uuid.uuid4())
        _sql(v, "INSERT INTO workflow_runs (workflow_id, workflow_name, version, trigger_kind, "
                "trigger_payload, status, started_by, organization_id, change_id) VALUES "
                "(CAST(:wid AS uuid), 'Zebra', 1, 'event', '{}', 'queued', :by, "
                "CAST(:o AS uuid), 1)", wid=other, by=record_queue.STARTED_BY, o=v.org_b)
        assert _sweep(v) == 1 and _states(v, other) == {"queued": 1}
        assert _sweep(v, v.org_b) == 0 and _states(v, other) == {"cancelled": 1}

    def test_a_fault_of_one_workflow_stops_no_other_one(self, v, monkeypatch):  # noqa: F811
        bad, good = self._wf(v), self._wf(v)
        self._wait_one(v, monkeypatch)
        real = record_queue._advance

        async def advance(org: str, wid: str, end: float) -> int:
            if wid == bad:
                raise RuntimeError("broken")
            return await real(org, wid, end)

        monkeypatch.setattr(record_queue, "_advance", advance)
        assert _sweep(v) == 1
        assert _states(v, good) == {"paused": 1} and _states(v, bad) == {"queued": 1}
