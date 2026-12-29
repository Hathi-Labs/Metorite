"""WS-STU BRAIN-5f-3a (task 6855) — each match that ends with no card is stored and told.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f-3a. The real store, event
door, card, sweeps and task on the scratch cluster, as a NOBYPASSRLS role with two
organizations. The fixtures are those of ``test_workflows_record_condition_r8.py``. The
hermetic part is in ``test_workflows_record_loss.py``.

``bash scripts/dev_db.sh``, then ``eval "$(bash scripts/dev_db.sh --export)"``, then
``uv run pytest tests/unit/test_workflows_record_loss_r8.py -v -rs``. A skip is no pass.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest
from acb_common import get_settings
from gateway.routes.studio import invoke
from gateway.routes.workflows import (
    park,
    publish,
    record_condition,
    record_loss,
    record_queue,
    record_write,
    scheduler,
    service,
    triggers,
)
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_studio_workflow_write_r8 as base
from tests.unit import test_studio_workflow_write_values_r8 as values
from tests.unit import test_workflows_record_condition_r8 as cond
from tests.unit.test_studio_workflow_write_r8 import (  # noqa: F401
    _DB_GATE,
    OWNER_A,
    OWNER_B,
    _drain_runs,
    _on_app_role,
    _open,
    _runs_of,
    _scan,
    _sql,
    c,
    w,
    world,
)
from tests.unit.test_studio_workflow_write_values_r8 import v  # noqa: F401

#: The dedicated database of this file.
DB_SUFFIX = "studiowfl"
UPDATED = cond.UPDATED
VALUE = "Shut"
#: Each way to lose a match at the door, with the reason of its row.
DOOR = {"full": record_write.CAP_REASON, "limit": triggers.RECORD_WINDOW_REASON,
        "rush": triggers.RUSH_REASON, "paused": triggers.PAUSED_REASON,
        "start": triggers.START_REASON, "unread": record_condition.FAULT_REASON}


def test_this_suite_is_in_the_r8_guard_list() -> None:
    assert "tests/unit/test_workflows_record_loss_r8.py" in r8_lists.must_run()


# ── The helpers ─────────────────────────────────────────────────────────────


def _broken(m: Any, how: str, wid: str = "") -> None:
    """The one fact that loses each match of *wid*, or of each workflow."""

    async def cap(_org: str, one: str, *_a: Any) -> str:
        return record_write.CAP_REASON if wid in ("", one) else ""

    async def paused(*_a: Any) -> str:
        return "A connection is missing."

    async def fault(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("lost")

    real = service.start_run

    async def start(**k: Any) -> str:
        if wid in ("", k["workflow_id"]):
            raise RuntimeError("no start")
        return await real(**k)

    {"full": lambda: m.setattr(triggers, "cap_reason", cap),
     "limit": lambda: m.setattr(triggers, "CRM_EVENT_RUNS_PER_WINDOW", 0),
     "rush": lambda: m.setattr(service, "MAX_CONCURRENT_RUNS_PER_WORKFLOW", 0),
     "paused": lambda: m.setattr(publish, "trigger_pause", paused),
     "start": lambda: m.setattr(triggers, "start_run", start),
     "unread": lambda: m.setattr(record_condition, "_read", fault)}[how]()


def _match(v: Any, **over: Any) -> tuple[str, int | None]:  # noqa: F811
    """One record that gets the value, and its event. Answers its record and its change."""
    app = v.intake[v.org_a]
    rec = cond._write(v, app, "request", {"state": "Open"})[1]
    wrote = cond._write(v, app, "request", {"state": VALUE}, rec)
    cond._emit(v, app, "request", wrote, **{"changed": ("state",), **over})
    return rec, wrote[2]


def _lose(v: Any, monkeypatch: Any, how: str, times: int = 1) -> list[tuple[str, int | None]]:  # noqa: F811
    with monkeypatch.context() as m:
        _broken(m, how)
        return [_match(v) for _ in range(times)]


def _rows(v: Any, wid: str) -> list[Any]:  # noqa: F811
    return base._all(v, "SELECT * FROM workflow_runs WHERE workflow_id = CAST(:wid AS uuid) "
                        "ORDER BY started_at", wid=wid)


def _tasks(v: Any, owner: str = OWNER_A) -> list[Any]:  # noqa: F811
    """The reports, with no card. A card is a task of the same source."""
    return base._all(v, "SELECT title, description FROM pm_tasks WHERE source = 'automation' "
                        "AND created_by = :o AND title LIKE '%not fully processed%' "
                        "ORDER BY created_at", o=owner)


def _ids(v: Any, lost: tuple[str, int | None], why: str) -> dict[str, Any]:  # noqa: F811
    return {"source": "studio", "event_type": UPDATED, "package_id": v.intake[v.org_a][0],
            "record_id": lost[0], "change_id": lost[1], record_loss.WHY: why}


def _payload(row: Any) -> dict[str, Any]:
    return {k: x for k, x in row.trigger_payload.items() if k != record_loss.TOLD}


def _ago(v: Any, wid: str, key: str, minutes: int) -> None:  # noqa: F811
    _sql(v, "UPDATE workflow_runs SET trigger_payload = trigger_payload || jsonb_build_object("
            "CAST(:k AS text), now() - make_interval(mins => :m)) "
            "WHERE workflow_id = CAST(:wid AS uuid) AND trigger_payload ? :k",
         k=key, m=minutes, wid=wid)


def _told(v: Any, org: str = "") -> int:  # noqa: F811
    return _on_app_role(v, lambda: record_loss.scan(org or v.org_a))


def _board() -> dict[str, Any]:
    """An app whose store fills the first state of a new record."""
    return values._manifest("Board", [{"name": "job", "label": "Job", "fields": [
        {"key": "title", "type": "text", "label": "Title"},
        {"key": "status", "type": "select", "label": "Status", "options": ["New", "Done"]},
    ], "rules": [{"name": "flow", "kind": "state_machine", "field": "status", "initial": "New",
                  "moves": [{"from": "New", "to": "Done"}]}]}], [
        {"id": "add", "uses": "object:job.create"}, {"id": "edit", "uses": "object:job.update"}])


async def _press(v: Any, pid: str, action: str, body: dict[str, Any]) -> tuple[int, Any]:  # noqa: F811
    """A direct call of the owner, through the real handler of the action door."""
    from acb_auth import UserContext, UserRole, build_access
    from acb_common.db import bind_tenant, release_tenant

    from tests.unit.test_studio_record_runs_read_r8 import _Request

    user = UserContext(email=OWNER_A, role=UserRole.EMPLOYEE, organization_id=v.org_a,
                       access=build_access(["feature:studio"]))
    token = bind_tenant(v.org_a)
    try:
        return 200, await invoke.invoke_action(pid, action, request=_Request(body), user=user)
    finally:
        release_tenant(token)


def _no_access(m: Any, where: str) -> None:
    """One fault of the reads that say if the owner may hear a change."""
    from acb_auth import access
    from gateway.studio import packages_store

    async def lost(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("lost")

    async def bad(db: Any, *_a: Any) -> Any:
        await db.execute(text("SELECT 1 / 0"))

    {"feature": lambda: m.setattr(access, "resolve_access_in_org", lost),
     "package": lambda: m.setattr(packages_store, "get_package", bad),
     "session": lambda: m.setattr(triggers, "_event_match", lost)}[where]()


@_DB_GATE
class TestTheLostMatchesOnARealDatabase:
    #: Each statement of this slice holds one of these.
    MARKS = (record_loss.WHY, record_loss.TOLD, record_loss.SINCE, "'record:")

    @pytest.fixture(autouse=True)
    def _ready(self, v, monkeypatch):  # noqa: F811
        """One card first, and each sweep of these tests runs at once. No change of these tests
        may wait for a place (BRAIN-5f-3b), as in a workflow with one more kind of step."""
        monkeypatch.setattr(record_queue, "can_wait", lambda *_a: False)
        monkeypatch.setattr(record_loss, "SCAN_EVERY_S", 0.0)
        monkeypatch.setattr(record_loss, "_next", {})
        if not hasattr(v, "carded"):
            wid = cond._hear(v, cond._config(v.intake[v.org_a]))
            _match(v)
            assert _open(v, wid) == 1
            _sql(v, "DELETE FROM workflow_triggers")
            v.carded = True
        _sql(v, "DELETE FROM workflow_runs")
        _sql(v, "DELETE FROM pm_tasks WHERE source = 'automation'")

    def _wf(self, v: Any, **over: Any) -> str:  # noqa: F811
        return cond._hear(v, cond._config(v.intake[v.org_a], **over))

    # ── Each loss has one row and one task ──────────────────────────────

    @pytest.mark.parametrize("how", list(DOOR))
    def test_a_loss_at_the_door_has_one_row_and_one_task(self, v, monkeypatch, how):  # noqa: F811
        wid = self._wf(v)
        lost = _lose(v, monkeypatch, how, 2)
        rows = _rows(v, wid)
        assert [(r.status, r.error) for r in rows] == [("cancelled", DOOR[how])] * 2
        assert [_payload(r) for r in rows] == [_ids(v, x, how) for x in lost]
        assert VALUE not in json.dumps([dict(r._mapping) for r in rows], default=str)
        assert _scan(v) == 0
        [task] = _tasks(v)
        assert task.title.startswith("2 record changes were not fully processed: ")
        assert f"- {record_loss.SAID[how]}: 2" in task.description
        assert VALUE not in task.description and lost[0][0] not in task.description
        # A second pass, and a second event of the same change, add nothing.
        assert _told(v) == 0
        assert len(_tasks(v)) == 1 and len(_rows(v, wid)) == 2

    def test_the_same_change_two_times_has_one_row(self, v, monkeypatch):  # noqa: F811
        """Two events of one change at one time, through two real sessions."""
        from acb_common.db import bind_tenant, release_tenant

        app, wid = v.intake[v.org_a], self._wf(v)
        rec = cond._write(v, app, "request", {"state": "Open"})[1]
        wrote = cond._write(v, app, "request", {"state": VALUE}, rec)
        _broken(monkeypatch, "full")

        async def both() -> None:
            token = bind_tenant(v.org_a)
            try:
                await asyncio.gather(*(v.emit(UPDATED, {
                    "package_id": app[0], "object": "request", "record_id": rec, "op": "update",
                    "actor": OWNER_A, "changed": ["state"]}, link=(app[0], rec, wrote[2]))
                    for _ in range(2)))
            finally:
                release_tenant(token)

        _on_app_role(v, both)
        assert len(_rows(v, wid)) == 1

    def test_a_loss_at_the_gate_keeps_its_run_row(self, v, monkeypatch):  # noqa: F811
        """A full gate, a fault of the card, and a workflow that is paused at the gate."""
        async def not_yet(*_a: Any) -> str:
            return ""

        async def fault(*_a: Any, **_k: Any) -> Any:
            raise RuntimeError("no card")

        async def yes(*_a: Any) -> bool:
            return True

        for how, name, instead in (("full", "OPEN_CARDS_MAX", 0), ("card", "_open_cards", fault),
                                   ("paused", "_paused", yes)):
            wid = self._wf(v)
            with monkeypatch.context() as m:
                m.setattr(triggers, "cap_reason", not_yet)
                m.setattr(record_write, name, instead)
                rec, change = _match(v)
            [row] = _rows(v, wid)
            assert row.status == ("failed" if how == "card" else "cancelled")
            assert (str(row.package_id), str(row.record_id), row.change_id) == (
                v.intake[v.org_a][0], rec, change)
            assert row.trigger_payload[record_loss.WHY] == how
            assert VALUE not in json.dumps(dict(row._mapping), default=str)
            assert _told(v) == 1 and _told(v) == 0
            assert f"- {record_loss.SAID[how]}: 1" in _tasks(v)[-1].description
            _sql(v, "DELETE FROM workflow_triggers")
        assert len(_tasks(v)) == 3

    def test_a_process_that_stops_during_a_start_is_told_after_the_grace(self, v, monkeypatch):  # noqa: F811
        async def dead(**_k: Any) -> None:
            return None

        wid = self._wf(v)
        with monkeypatch.context() as m:
            m.setattr(service, "_execute_run", dead)
            rec, change = _match(v)
        service._ACTIVE_BY_WORKFLOW.pop(wid, None)
        assert _told(v) == 0, "the run is live as far as the rows say"
        assert _on_app_role(v, service.reconcile_orphaned_runs) == 1
        assert _told(v) == 0, "an old process can still make the card"
        for minutes, told in ((9, 0), (11, 1), (11, 0)):
            _sql(v, "UPDATE workflow_runs SET finished_at = now() - make_interval(mins => :m)",
                 m=minutes)
            assert _told(v) == told
        [row] = _rows(v, wid)
        assert (str(row.record_id), row.change_id) == (rec, change)
        assert row.trigger_payload[record_loss.WHY] == "cut" and len(_tasks(v)) == 1

    def test_a_cut_after_the_card_is_no_loss(self, v):  # noqa: F811
        """The process stopped after the yes and the write. The match had its card."""
        wid = self._wf(v)
        _match(v)
        _sql(v, "UPDATE workflow_run_pauses SET status = 'resolved', resolved_at = now()")
        _sql(v, "UPDATE workflow_runs SET status = 'failed', finished_at = now() - interval "
                "'1 hour', error = 'interrupted by a platform restart'")
        assert _told(v) == 0 and _tasks(v) == [] and len(_rows(v, wid)) == 1

    # ── A run that waits with no card ───────────────────────────────────

    def _stuck(self, v: Any, monkeypatch: Any) -> str:  # noqa: F811
        """The process stopped after the run became ``paused`` and before its card."""
        async def dead(**_k: Any) -> None:
            return None

        wid = self._wf(v)
        with monkeypatch.context() as m:
            m.setattr(service, "_hold_at_gate", dead)
            _match(v)
        # A run with a long first step: it started an hour ago, and it is paused now.
        _sql(v, "UPDATE workflow_runs SET started_at = now() - interval '1 hour'")
        assert cond._statuses(v, wid) == ["paused"]
        return wid

    def test_a_run_with_no_pause_counts_after_ten_minutes(self, v, monkeypatch):  # noqa: F811
        wid = self._stuck(v, monkeypatch)
        assert _told(v) == 0 and _told(v) == 0
        _ago(v, wid, record_loss.SINCE, 9)
        assert _told(v) == 0 and _tasks(v) == []
        _ago(v, wid, record_loss.SINCE, 11)
        assert _told(v) == 1 and _told(v) == 0
        [row] = _rows(v, wid)
        assert row.status == "paused" and row.trigger_payload[record_loss.WHY] == "cut"
        assert f"- {record_loss.SAID['cut']}: 1" in _tasks(v)[0].description

    def test_a_run_that_gets_its_card_in_the_ten_minutes_is_no_loss(self, v, monkeypatch):  # noqa: F811
        """Also when a later pause of the same run is slow: its ten minutes start again."""
        wid = self._stuck(v, monkeypatch)
        assert _told(v) == 0
        _ago(v, wid, record_loss.SINCE, 11)
        run = _runs_of(v, wid)[0].id
        _sql(v, "INSERT INTO workflow_run_pauses (run_id, node_id, reason, status, "
                "organization_id) VALUES (CAST(:r AS uuid), 'gate', 'approval', 'pending', "
                "CAST(:o AS uuid))", r=run, o=v.org_a)
        assert _told(v) == 0
        _sql(v, "UPDATE workflow_run_pauses SET status = 'resolved', "
                "resolved_at = now() - interval '1 minute'")
        assert _told(v) == 0 and _tasks(v) == []
        # The old time is gone, so the sweep can count this pause too.
        assert base._one(v, "SELECT CAST(trigger_payload ->> :k AS timestamptz) > "
                            "now() - interval '1 minute' AS fresh FROM workflow_runs",
                         k=record_loss.SINCE).fresh
        _sql(v, "UPDATE workflow_run_pauses SET resolved_at = now() - interval '20 minutes'")
        _ago(v, wid, record_loss.SINCE, 11)
        assert _told(v) == 1

    def test_a_pause_that_ends_between_the_stamp_and_the_mark_is_no_loss(self, v, monkeypatch):  # noqa: F811
        """The race: the pass found the run, and then its card came and got an answer. The
        old time must not count, so the mark is asked here with no stamp before it."""
        wid = self._stuck(v, monkeypatch)
        assert _told(v) == 0
        _ago(v, wid, record_loss.SINCE, 11)
        _sql(v, "INSERT INTO workflow_run_pauses (run_id, node_id, reason, status, resolved_at, "
                "organization_id) VALUES (CAST(:r AS uuid), 'gate', 'approval', 'resolved', "
                "now() - interval '1 minute', CAST(:o AS uuid))",
             r=_runs_of(v, wid)[0].id, o=v.org_a)
        assert _on_app_role(v, lambda: record_loss._tell(v.org_a, wid)) == 0
        assert _tasks(v) == []
        _sql(v, "UPDATE workflow_run_pauses SET resolved_at = now() - interval '20 minutes'")
        assert _on_app_role(v, lambda: record_loss._tell(v.org_a, wid)) == 1

    def test_a_run_with_its_card_is_never_told(self, v):  # noqa: F811
        wid = self._wf(v)
        _match(v)
        _sql(v, "UPDATE workflow_runs SET started_at = now() - interval '2 hours'")
        assert _told(v) == 0 and _open(v, wid) == 1
        assert record_loss.SINCE not in _rows(v, wid)[0].trigger_payload

    # ── One task ────────────────────────────────────────────────────────

    def test_one_workflow_gets_one_task_in_a_day_with_the_number_of_each_reason(
            self, v, monkeypatch):  # noqa: F811
        wid, other = self._wf(v), self._wf(v)
        for how, times in (("rush", 1), ("start", 3), ("paused", 1)):
            _lose(v, monkeypatch, how, times)
        assert _told(v) == 10
        tasks = _tasks(v)
        assert len(tasks) == 2
        for task in tasks:
            lines = [x for x in task.description.splitlines() if x.startswith("- ")]
            assert lines == [f"- {record_loss.SAID['start']}: 3",
                             f"- {record_loss.SAID['paused']}: 1",
                             f"- {record_loss.SAID['rush']}: 1"]
        _sql(v, "DELETE FROM workflow_triggers WHERE workflow_id = CAST(:wid AS uuid)", wid=other)
        _lose(v, monkeypatch, "rush", 2)
        assert _told(v) == 0 and len(_tasks(v)) == 2, "the day is not over"
        _ago(v, wid, record_loss.TOLD, 60 * 24 - 5)
        assert _told(v) == 0
        _ago(v, wid, record_loss.TOLD, 60 * 24 + 5)
        assert _told(v) == 2
        assert len(_tasks(v)) == 3 and _tasks(v)[-1].title.startswith("2 record changes")

    def test_two_sweeps_at_one_time_file_one_task(self, v, monkeypatch):  # noqa: F811
        """Both real sessions find the workflow. One of them holds its row for the task."""
        self._wf(v)
        _lose(v, monkeypatch, "full", 2)
        real, gate = record_loss._tell, asyncio.Barrier(2)

        async def together(org: str, wid: str) -> int:
            await asyncio.wait_for(gate.wait(), 30)
            return await real(org, wid)

        monkeypatch.setattr(record_loss, "_tell", together)

        async def both() -> list[int]:
            return await asyncio.gather(record_loss.scan(v.org_a), record_loss.scan(v.org_a))

        assert sorted(_on_app_role(v, both)) == [0, 2]
        assert len(_tasks(v)) == 1

    def test_a_sweep_that_comes_late_files_no_second_task(self, v, monkeypatch):  # noqa: F811
        """It read its list before the first one committed. A new loss came in between."""
        wid = self._wf(v)
        _lose(v, monkeypatch, "full")
        assert _on_app_role(v, lambda: record_loss._tell(v.org_a, wid)) == 1
        _lose(v, monkeypatch, "full")
        assert _on_app_role(v, lambda: record_loss._tell(v.org_a, wid)) == 0
        assert len(_tasks(v)) == 1

    def test_a_loss_that_comes_during_a_task_makes_no_second_one(self, v, monkeypatch):  # noqa: F811
        """The second session starts before the first one commits, and it finds a new row."""
        wid = self._wf(v)
        _lose(v, monkeypatch, "full")
        real, second = park.file_owner_report, []

        async def slow(db: Any, **k: Any) -> str:
            made = await real(db, **k)
            if not second:
                _sql(v, "INSERT INTO workflow_runs (workflow_id, version, trigger_kind, status, "
                        "trigger_payload, delivery_key, organization_id) SELECT workflow_id, "
                        "version, trigger_kind, status, trigger_payload, 'record:new:1', "
                        "organization_id FROM workflow_runs")
                second.append(asyncio.create_task(record_loss._tell(v.org_a, wid)))
                await asyncio.sleep(1)
            return made

        monkeypatch.setattr(park, "file_owner_report", slow)

        async def both() -> list[int]:
            first = await record_loss._tell(v.org_a, wid)
            return [first, await second[0]]

        assert _on_app_role(v, both) == [1, 0]
        assert len(_tasks(v)) == 1 and len(_rows(v, wid)) == 2

    def test_the_mark_and_the_task_commit_together(self, v, monkeypatch):  # noqa: F811
        first, second = self._wf(v), self._wf(v)
        _lose(v, monkeypatch, "full")
        real, calls = park.file_owner_report, []

        async def breaks(db: Any, **k: Any) -> str:
            made = await real(db, **k)
            calls.append(made)
            if len(calls) == 1:
                raise RuntimeError("after the task and before the commit")
            return made

        monkeypatch.setattr(park, "file_owner_report", breaks)
        assert _told(v) == 1, "a fault of one workflow does not stop the other one"
        assert len(_tasks(v)) == 1
        assert sorted(record_loss.TOLD in _rows(v, x)[0].trigger_payload
                      for x in (first, second)) == [False, True]
        assert _told(v) == 1 and len(_tasks(v)) == 2

    def test_an_owner_who_is_not_active_gets_nothing(self, v, monkeypatch):  # noqa: F811
        """This person has a personal project already, so only the check of the owner
        stops the task."""
        wid = self._wf(v)
        _lose(v, monkeypatch, "full")
        status = "UPDATE app_user SET status = :s WHERE email = :e"
        _sql(v, status, s="suspended", e=OWNER_A)
        try:
            assert _told(v) == 0 and _tasks(v) == []
            assert record_loss.TOLD not in _rows(v, wid)[0].trigger_payload
        finally:
            _sql(v, status, s="active", e=OWNER_A)
        assert _told(v) == 1

    def test_an_owner_who_left_gets_nothing_and_the_next_owner_does(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _lose(v, monkeypatch, "full")
        _sql(v, "UPDATE workflows SET owner_email = :e WHERE id = CAST(:wid AS uuid)",
             e=OWNER_B, wid=wid)
        assert _told(v) == 0 and _tasks(v, OWNER_B) == []
        gone = "gone@nobody.test"
        _sql(v, "UPDATE workflows SET owner_email = :e WHERE id = CAST(:wid AS uuid)",
             e=gone, wid=wid)
        assert _told(v) == 0 and _tasks(v, gone) == []
        _sql(v, "UPDATE workflows SET owner_email = :e WHERE id = CAST(:wid AS uuid)",
             e=OWNER_A, wid=wid)
        assert _told(v) == 1
        _lose(v, monkeypatch, "full")
        _ago(v, wid, record_loss.TOLD, 60 * 25)
        _sql(v, "DELETE FROM workflows WHERE id = CAST(:wid AS uuid)", wid=wid)
        assert _told(v) == 0 and len(_tasks(v)) == 1, "the workflow is deleted"

    # ── The other workflows ─────────────────────────────────────────────

    def test_a_fault_at_the_start_of_one_workflow_does_not_stop_the_others(self, v, monkeypatch):  # noqa: F811
        app = v.intake[v.org_a]
        met = [self._wf(v) for _ in range(3)]
        plain = [cond._hear(v, cond._plain(cond._config(app))) for _ in range(2)]
        for bad in (met[0], met[2], plain[0]):
            _sql(v, "DELETE FROM workflow_runs")
            with monkeypatch.context() as m:
                _broken(m, "start", bad)
                _match(v)
            got = {x: cond._statuses(v, x) for x in met + plain}
            lost = ["cancelled"] if bad in met else []
            assert got == {x: (lost if x == bad else ["paused"]) for x in met + plain}

    # ── What is no loss ─────────────────────────────────────────────────

    def test_a_closed_field_and_a_value_that_is_not_reached_are_no_loss(self, v, monkeypatch):  # noqa: F811
        app = v.intake[v.org_a]
        closed = cond._hear(v, cond._config(app, "x", "door_pin"))
        other = self._wf(v, value="Lost")
        _match(v, changed=("state", "door_pin"))
        [said] = _rows(v, closed)
        assert said.error == record_condition.UNREAD_REASON and said.delivery_key is None
        assert record_loss.WHY not in said.trigger_payload and _rows(v, other) == []
        assert _told(v) == 0 and _tasks(v) == []

    def test_a_fault_during_an_edit_of_another_field_is_no_loss(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        with monkeypatch.context() as m:
            _broken(m, "unread")
            for changed in (("need",), (), ("need",)):
                _match(v, changed=changed)
        [said] = _rows(v, wid)
        assert said.error == record_condition.UNREAD_REASON
        assert "record_id" not in said.trigger_payload and _told(v) == 0

    @pytest.mark.parametrize("op", ["create", "update"])
    def test_a_fault_after_a_real_write_of_the_action_door_is_told(self, v, monkeypatch, op):  # noqa: F811
        """The door makes the event. A create does not name the first state, because the
        store fills it. An edit of another field through the door has no lost row."""
        app = _on_app_role(v, lambda: values._app(v.org_a, OWNER_A, _board()))
        value, kind = ("New", cond.CREATED) if op == "create" else ("Done", UPDATED)
        wid = cond._hear(v, cond._config(app, value, "status", obj="job", kind=kind))
        monkeypatch.setattr(invoke, "_is_direct", lambda *_a: True)
        monkeypatch.setattr(invoke, "emit_record_event", v.emit)

        def door(action: str, **body: Any) -> str:
            _status, got = _on_app_role(v, lambda: _press(v, app[0], action, body))
            return str(got["record"]["id"])

        with monkeypatch.context() as m:
            if op == "create":
                _broken(m, "unread")
            rec = door("add", data={"title": "One"})
            if op == "update":
                _broken(m, "unread")
                door("edit", id=rec, data={"title": "Two"})
                assert [x.delivery_key for x in _rows(v, wid)] == [None]
                door("edit", id=rec, data={"status": value})
        row = _rows(v, wid)[-1]
        change = base._one(v, "SELECT max(id) AS id FROM studio_record_changes WHERE "
                              "record_id = CAST(:r AS uuid)", r=rec).id
        assert _payload(row) == {
            "source": "studio", "event_type": kind, "package_id": app[0], "record_id": rec,
            "change_id": change, record_loss.WHY: "unread"}
        assert _told(v) == 1
        assert f"- {record_loss.SAID['unread']}: 1" in _tasks(v)[0].description

    # ── A fault before the condition ────────────────────────────────────

    @pytest.mark.parametrize("where", ["feature", "package", "session"])
    def test_a_fault_of_the_access_of_the_owner_is_a_loss(self, v, monkeypatch, where):  # noqa: F811
        """Nobody knows then if the owner may hear the change. A trigger with no condition
        starts nothing and writes nothing, as before."""
        wid, plain = self._wf(v), cond._hear(v, cond._plain(cond._config(v.intake[v.org_a])))
        with monkeypatch.context() as m:
            _no_access(m, where)
            _match(v, changed=("need",))
            assert _rows(v, wid) == [], "the write did not name the field"
            _match(v, linked=False)
            assert _rows(v, wid) == [], "a webhook has no link"
            lost = _match(v)
        [row] = _rows(v, wid)
        assert (row.status, row.error) == ("cancelled", record_condition.FAULT_REASON)
        assert _payload(row) == _ids(v, lost, "unread") and _rows(v, plain) == []
        assert _told(v) == 1 and len(_tasks(v)) == 1

    @pytest.mark.parametrize("why", ["feature", "package", "version"])
    def test_a_real_no_of_the_access_stays_silent(self, v, why):  # noqa: F811
        app = v.intake[v.org_a]
        wid = self._wf(v)
        if why == "version":
            _sql(v, "DELETE FROM workflow_versions WHERE workflow_id = CAST(:wid AS uuid)", wid=wid)
        elif why == "package":
            _sql(v, "UPDATE workflows SET owner_email = :e WHERE id = CAST(:wid AS uuid)",
                 e=values.PUBLISHER, wid=wid)
        hosts = get_settings().package_host_orgs
        rec = cond._write(v, app, "request", {"state": "Open"})[1]
        wrote = cond._write(v, app, "request", {"state": VALUE}, rec)
        try:
            get_settings().package_host_orgs = ""
            if why == "feature":
                _sql(v, "UPDATE user_permission_override SET effect = 'deny'")
            cond._emit(v, app, "request", wrote, changed=("state",))
        finally:
            get_settings().package_host_orgs = hosts
            _sql(v, "UPDATE user_permission_override SET effect = 'allow'")
        assert _rows(v, wid) == []

    @pytest.mark.parametrize("studio", [True, False])
    def test_a_no_that_the_door_has_stays_a_no_when_the_session_breaks(self, v, monkeypatch, studio):  # noqa: F811
        """The answer about Studio comes before the session. Only an owner with Studio has
        no answer when the session does not open."""
        wid, app = self._wf(v), v.intake[v.org_a]
        rec = cond._write(v, app, "request", {"state": "Open"})[1]
        wrote = cond._write(v, app, "request", {"state": VALUE}, rec)
        real, opened = triggers._tenant_session, []

        def second_breaks(org: str) -> Any:
            opened.append(org)
            if len(opened) == 2:
                raise ConnectionError("no session")
            return real(org)

        monkeypatch.setattr(triggers, "_tenant_session", second_breaks)
        try:
            if not studio:
                _sql(v, "UPDATE user_permission_override SET effect = 'deny'")
            cond._emit(v, app, "request", wrote, changed=("state",))
        finally:
            _sql(v, "UPDATE user_permission_override SET effect = 'allow'")
        assert len(opened) == 2 and len(_rows(v, wid)) == int(studio)

    # ── The rights of the present owner at the task ─────────────────────

    def _give(self, v: Any, wid: str, owner: str) -> None:  # noqa: F811
        _sql(v, "UPDATE workflows SET owner_email = :e WHERE id = CAST(:wid AS uuid)",
             e=owner, wid=wid)

    def _is_plain(self, row: Any) -> bool:
        return row.delivery_key is None and not {
            record_loss.WHY, record_loss.SINCE, record_loss.TOLD} & set(row.trigger_payload)

    @pytest.mark.parametrize("where", ["feature", "package", "installs", "version", "second"])
    def test_an_owner_who_lost_the_app_is_not_told_after_a_fault_at_the_door(
            self, v, monkeypatch, where):  # noqa: F811
        """The door could not ask, and the sweep can. The plain row starts no 24 hours.
        With a fault about Studio only, the door still finds that the app is closed."""
        from gateway.package_host import viewer

        wid, real = self._wf(v), triggers._tenant_session
        self._give(v, wid, values.PUBLISHER)
        opened: list[str] = []

        def second_breaks(org: str) -> Any:
            opened.append(org)
            if len(opened) == 2:
                raise ConnectionError("no session")
            return real(org)

        async def lost(*_a: Any, **_k: Any) -> Any:
            raise ConnectionError("lost")

        app = v.intake[v.org_a]
        rec = cond._write(v, app, "request", {"state": "Open"})[1]
        wrote = cond._write(v, app, "request", {"state": VALUE}, rec)
        with monkeypatch.context() as m:
            if where == "installs":
                m.setattr(viewer, "installed_app", lost)
            elif where == "second":
                m.setattr(triggers, "_tenant_session", second_breaks)
            elif where == "version":
                # The version of another workflow breaks before this one is asked.
                first = cond._hear(v, cond._config(app))
                asked = record_condition.asked
                m.setattr(record_condition, "asked", lambda *a: dict(sorted(
                    asked(*a).items(), key=lambda item: item[0] != first)))
                m.setattr(triggers, "_event_match", lost)
            else:
                _no_access(m, where)
            cond._emit(v, app, "request", wrote, changed=("state",))
        if where == "version":
            assert _rows(v, first)[0].trigger_payload[record_loss.WHY] == "unread"
            _sql(v, "DELETE FROM workflows WHERE id = CAST(:wid AS uuid)", wid=first)
        if where == "feature":
            assert _rows(v, wid) == []
            return
        assert _rows(v, wid)[0].trigger_payload[record_loss.WHY] == "unread"
        assert _told(v) == 0 and _tasks(v, values.PUBLISHER) == []
        assert self._is_plain(_rows(v, wid)[0])
        self._give(v, wid, OWNER_A)
        assert _told(v) == 0, "no later pass finds it"
        _lose(v, monkeypatch, "full")
        assert _told(v) == 1 and _tasks(v)[0].title.startswith("1 record change was")

    @pytest.mark.parametrize("how", ["full", "cut"])
    def test_a_new_owner_without_the_app_hears_nothing_of_it(self, v, monkeypatch, how):  # noqa: F811
        if how == "cut":
            wid = self._stuck(v, monkeypatch)
            assert _told(v) == 0
            _ago(v, wid, record_loss.SINCE, 11)
        else:
            wid = self._wf(v)
            _lose(v, monkeypatch, how)
        [before] = _rows(v, wid)
        self._give(v, wid, values.PUBLISHER)
        assert _told(v) == 0 and _tasks(v, values.PUBLISHER) == [] and _tasks(v) == []
        [row] = _rows(v, wid)
        assert self._is_plain(row) and (row.status, row.error) == (before.status, before.error)
        self._give(v, wid, OWNER_A)
        assert _told(v) == 0 and _tasks(v) == []

    def test_a_yes_a_no_and_a_fault_of_one_workflow_go_three_ways(self, v, monkeypatch):  # noqa: F811
        """Three apps of one workflow. The fault breaks a statement, as a real one does."""
        from gateway.studio import packages_store

        wid = self._wf(v)
        _lose(v, monkeypatch, "full")
        mine, shut, bad = v.intake[v.org_a][0], v.intake[v.org_b][0], v.desk[0]
        for app in (shut, bad):
            _sql(v, "INSERT INTO workflow_runs (workflow_id, version, trigger_kind, status, "
                    "trigger_payload, delivery_key, organization_id) SELECT workflow_id, "
                    "version, trigger_kind, status, trigger_payload || jsonb_build_object("
                    "'package_id', CAST(:app AS text)), 'record:x:' || CAST(:app AS text), "
                    "organization_id FROM workflow_runs WHERE trigger_payload ->> 'package_id' "
                    "= :mine", app=app, mine=mine)
        real = packages_store.get_package

        async def breaks(db: Any, member: str, pid: str, **k: Any) -> Any:
            if pid == bad:
                await db.execute(text("SELECT 1 / 0"))
            return await real(db, member, pid, **k)

        def row(app: str) -> Any:
            return next(r for r in _rows(v, wid) if r.trigger_payload["package_id"] == app)

        with monkeypatch.context() as m:
            m.setattr(packages_store, "get_package", breaks)
            assert _told(v) == 1
        assert [t.title.split(" record")[0] for t in _tasks(v)] == ["1"]
        assert record_loss.TOLD in row(mine).trigger_payload and self._is_plain(row(shut))
        assert row(bad).trigger_payload[record_loss.WHY] == "full" and row(bad).delivery_key
        assert record_loss.TOLD not in row(bad).trigger_payload
        assert _told(v) == 0, "the day is not over"
        _ago(v, wid, record_loss.TOLD, 60 * 25)
        assert _told(v) == 1 and len(_tasks(v)) == 2

    def test_a_fault_about_studio_leaves_each_row_for_a_later_pass(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _lose(v, monkeypatch, "full")
        with monkeypatch.context() as m:
            _no_access(m, "feature")
            assert _told(v) == 0 and _tasks(v) == []
        assert _rows(v, wid)[0].trigger_payload[record_loss.WHY] == "full"
        assert _told(v) == 1

    def test_a_no_with_the_package_host_off_is_not_known(self, v, monkeypatch):  # noqa: F811
        """The owner reads the app through an install. The host goes off for one pass, and
        the loss must not go with it. The door keeps its answer."""
        wid = self._wf(v)
        _lose(v, monkeypatch, "full")
        app = v.slips[0]
        _sql(v, "UPDATE workflow_runs SET trigger_payload = trigger_payload || "
                "jsonb_build_object('package_id', CAST(:app AS text))", app=app)
        with monkeypatch.context() as m:
            m.setattr(get_settings(), "package_host_orgs", "")
            assert _told(v) == 0 and _tasks(v) == []
        row = _rows(v, wid)[0]
        assert row.trigger_payload[record_loss.WHY] == "full" and row.delivery_key
        assert _told(v) == 1 and len(_tasks(v)) == 1

    def test_a_workflow_that_hangs_leaves_time_for_the_others(self, v, monkeypatch):  # noqa: F811
        slow, other = self._wf(v), self._wf(v)
        _lose(v, monkeypatch, "full")
        _sql(v, "UPDATE workflow_runs SET started_at = started_at - interval '1 hour' "
                "WHERE workflow_id = CAST(:wid AS uuid)", wid=slow)
        real = record_loss._tell

        async def hangs(org: str, wid: str) -> int:
            if wid == slow:
                await asyncio.sleep(60)
            return await real(org, wid)

        monkeypatch.setattr(record_loss, "_tell", hangs)
        monkeypatch.setattr(record_loss, "TELL_MAX_S", 2.0)
        monkeypatch.setattr(record_loss, "SCAN_MAX_S", 15.0)
        assert _told(v) == 1 and len(_tasks(v)) == 1
        assert record_loss.TOLD in _rows(v, other)[0].trigger_payload

    @pytest.mark.parametrize("statistics", ["fresh", "old"])
    def test_no_statement_reads_the_rows_once_for_each_row(self, v, monkeypatch, statistics):  # noqa: F811
        """The work of each statement grows with the rows and not with their square. The
        plan says how many rows each step read, so the speed of the box is no part of it.
        A burst of losses comes before the autovacuum, so old statistics must do too."""
        wid, many = self._wf(v), 1000
        _lose(v, monkeypatch, "full")
        analyze = "ANALYZE workflow_runs, workflow_run_pauses, workflows"
        tables = ("workflow_runs", "workflow_run_pauses")
        asks = {"wid": wid, "org": v.org_a, "apps": [v.intake[v.org_a][0]]}

        def loops(node: dict[str, Any]) -> float:
            return max([float(node["Actual Loops"]), *map(loops, node.get("Plans", []))])

        def reads(node: dict[str, Any]) -> float:
            seen = sum(float(node.get(k, 0)) for k in (
                "Actual Rows", "Rows Removed by Filter", "Rows Removed by Join Filter"))
            return max([seen * float(node["Actual Loops"]), *map(reads, node.get("Plans", []))])

        again: dict[str, float] = {}

        async def plans() -> dict[str, float]:
            out: dict[str, float] = {}
            for name in ("_STAMP_SQL", "_DUE_SQL", "_APPS_SQL", "_TELL_SQL", "_CLOSE_SQL"):
                async with record_loss._tenant_session(v.org_a) as db:
                    got = (await db.execute(text(
                        "EXPLAIN (ANALYZE, FORMAT JSON) " + getattr(record_loss, name)),
                        asks)).scalar()
                    out[name] = reads(got[0]["Plan"])
                    # A scan or an index: a step for each lost row is wrong in both. With
                    # few workflows it reads too much, and with many it hides behind the index.
                    again[name] = loops(got[0]["Plan"])
                    await db.rollback()
            return out

        # From here, a fault anywhere must turn the autovacuum of the tables on again.
        try:
            for table in tables:
                _sql(v, f"ALTER TABLE {table} SET (autovacuum_enabled = false)")
            _sql(v, analyze)
            _sql(v, "INSERT INTO workflow_runs (workflow_id, version, trigger_kind, status, "
                    "trigger_payload, delivery_key, organization_id) SELECT r.workflow_id, "
                    "r.version, r.trigger_kind, CASE WHEN i % 2 = 0 THEN 'paused' ELSE r.status END, "
                    "CASE WHEN i % 4 = 0 THEN r.trigger_payload - 'not_started' || "
                    "jsonb_build_object('no_card_since', now() - interval '1 hour') "
                    "WHEN i % 4 = 2 THEN r.trigger_payload - 'not_started' ELSE r.trigger_payload "
                    "END, 'record:many:' || i, r.organization_id "
                    "FROM workflow_runs r, generate_series(1, :n) i", n=many)
            _sql(v, "INSERT INTO workflow_run_pauses (run_id, node_id, reason, status, resolved_at, "
                    "organization_id) SELECT id, 'wait', 'approval', 'resolved', "
                    "now() - interval '1 day', organization_id FROM workflow_runs "
                    "WHERE delivery_key LIKE 'record:many:%'")
            if statistics == "fresh":
                _sql(v, analyze)
            got = _on_app_role(v, plans)
            assert all(n <= 10 * many for n in got.values()), got
            assert min(got.values()) > 0
            assert max(again.values()) <= 10, again
        finally:
            _sql(v, "DELETE FROM workflow_runs")
            for table in tables:
                _sql(v, f"ALTER TABLE {table} RESET (autovacuum_enabled)")
            _sql(v, analyze)

    def test_a_new_owner_during_the_questions_gets_the_next_pass(self, v, monkeypatch):  # noqa: F811
        """The rights are asked with no session open and before the lock. An owner who
        comes in between has other rights, so this pass tells and closes nothing."""
        from gateway.studio import access

        wid = self._wf(v)
        _lose(v, monkeypatch, "full")
        session, state, reads = (
            record_loss._tenant_session, access.members_studio_state, access.member_reads_state)
        live: list[int] = []
        noted: list[bool] = []

        class Counted:
            def __init__(self, org: str) -> None:
                self.inner = session(org)

            async def __aenter__(self) -> Any:
                live.append(1)
                return await self.inner.__aenter__()

            async def __aexit__(self, *exc: Any) -> Any:
                live.pop()
                return await self.inner.__aexit__(*exc)

        async def asked(members: Any, org: str) -> Any:
            noted.append(live == [])
            got = await state(members, org)
            self._give(v, wid, values.PUBLISHER)
            return got

        with cond._statements() as seen, monkeypatch.context() as m:
            async def before_the_lock(*a: Any, **k: Any) -> Any:
                noted.append(not any("SKIP LOCKED" in s for s in seen))
                return await reads(*a, **k)

            m.setattr(record_loss, "_tenant_session", Counted)
            m.setattr(access, "members_studio_state", asked)
            m.setattr(access, "member_reads_state", before_the_lock)
            assert _told(v) == 0
        assert noted == [True, True] and _tasks(v) == [] and _tasks(v, values.PUBLISHER) == []
        assert _rows(v, wid)[0].trigger_payload[record_loss.WHY] == "full"
        self._give(v, wid, OWNER_A)
        assert _told(v) == 1

    # ── The clock of the sweep ──────────────────────────────────────────

    def test_one_organization_has_one_pass_in_ten_minutes(self, v, monkeypatch):  # noqa: F811
        at = [5.0]
        monkeypatch.setattr(record_loss, "SCAN_EVERY_S", 600.0)
        monkeypatch.setattr(record_loss, "_clock", lambda: at[0])
        self._wf(v)
        _lose(v, monkeypatch, "full")
        assert _told(v) == 1, "the first pass runs at once"
        self._lost_in_b(v)
        for now, sends in ((5.0, False), (604.0, False), (605.0, True), (606.0, False)):
            at[0] = now
            with cond._statements() as seen:
                _told(v)
            assert bool(seen) is sends, now
        assert _told(v, v.org_b) == 1, "each organization has its own time"
        at[0] = 1000.0
        _told(v, v.org_b)
        for now, sends in ((1204.0, False), (1205.0, True)):
            at[0] = now
            with cond._statements() as seen:
                _told(v)
            assert bool(seen) is sends, "a pass of B does not move the time of A"

    # ── The flag, the cost and a trigger with no condition ──────────────

    @pytest.mark.parametrize("how", ["full", "limit", "rush", "paused", "start"])
    def test_a_trigger_with_no_condition_keeps_its_old_rows(self, v, monkeypatch, how):  # noqa: F811
        wid = cond._hear(v, cond._plain(cond._config(v.intake[v.org_a])))
        _lose(v, monkeypatch, how, 2)
        rows = _rows(v, wid)
        assert len(rows) == (0 if how in ("paused", "start") else 1)
        assert all(r.delivery_key is None and set(r.trigger_payload) == {"source", "event_type"}
                   for r in rows)
        assert _told(v) == 0 and _tasks(v) == []

    def test_a_run_of_a_trigger_with_no_condition_is_never_a_loss(self, v, monkeypatch):  # noqa: F811
        """A full gate and a run with no pause, for a run that has the same three ids."""
        async def not_yet(*_a: Any) -> str:
            return ""

        async def dead(**_k: Any) -> None:
            return None

        wid = cond._hear(v, cond._plain(cond._config(v.intake[v.org_a])))
        with monkeypatch.context() as m:
            m.setattr(triggers, "cap_reason", not_yet)
            m.setattr(record_write, "OPEN_CARDS_MAX", 0)
            _match(v)
            m.setattr(service, "_hold_at_gate", dead)
            _match(v)
        assert cond._statuses(v, wid) == ["cancelled", "paused"] and _told(v) == 0
        assert all(r.delivery_key is None and r.change_id is not None
                   and not {record_loss.WHY, record_loss.SINCE} & set(r.trigger_payload)
                   for r in _rows(v, wid))

    def test_with_the_flag_off_no_statement_goes_out(self, v, monkeypatch):  # noqa: F811
        wid = self._wf(v)
        _lose(v, monkeypatch, "full")
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
        with cond._statements() as seen:
            assert _told(v) == 0
        assert seen == []
        with cond._statements() as seen:
            _scan(v)
        assert seen and [s for s in seen if any(k in s for k in self.MARKS)] == []
        assert record_loss.TOLD not in _rows(v, wid)[0].trigger_payload and _tasks(v) == []

    @pytest.mark.parametrize("plain", [True, False])
    def test_a_normal_start_sends_no_statement_more(self, v, monkeypatch, plain):  # noqa: F811
        """The event and the card, with the key of the match and without it."""
        config = cond._config(v.intake[v.org_a])
        wid = cond._hear(v, cond._plain(config) if plain else config)
        app = v.intake[v.org_a]

        def count() -> int:
            rec = cond._write(v, app, "request", {"state": "Open"})[1]
            wrote = cond._write(v, app, "request", {"state": VALUE}, rec)
            with cond._statements() as seen:
                cond._emit(v, app, "request", wrote, changed=("state",))
            assert set(cond._statuses(v, wid)) == {"paused"}
            assert [x for x in seen if any(k in x for k in self.MARKS)] == []
            return len(seen)

        with_it = count()
        monkeypatch.setattr(record_loss, "key", lambda _link: None)
        assert count() == with_it

    # ── The organizations ───────────────────────────────────────────────

    def _lost_in_b(self, v: Any) -> str:  # noqa: F811
        """A lost row of org B with the same shape."""
        wid = str(uuid.uuid4())
        _sql(v, "INSERT INTO workflows (id, name, owner_email, status, latest_version, "
                "organization_id) VALUES (CAST(:wid AS uuid), 'Zebra flow', :e, 'published', 1, "
                "CAST(:o AS uuid))", wid=wid, e=OWNER_B, o=v.org_b)
        _sql(v, "INSERT INTO workflow_runs (workflow_id, workflow_name, version, trigger_kind, "
                "trigger_payload, status, delivery_key, organization_id) VALUES "
                "(CAST(:wid AS uuid), 'Zebra flow', 1, 'event', CAST(:p AS jsonb), 'cancelled', "
                "'record:x:1', CAST(:o AS uuid))",
             wid=wid, o=v.org_b, p=json.dumps({
                 record_loss.WHY: "full", "package_id": v.intake[v.org_b][0]}))
        return wid

    def test_the_filter_alone_keeps_the_other_organization_out(self, v, monkeypatch):  # noqa: F811
        """The admin role reads past the row security, so only the SQL keeps B out."""
        mine, theirs = self._wf(v), self._lost_in_b(v)
        _lose(v, monkeypatch, "full")
        due, tell = text(record_loss._DUE_SQL), text(record_loss._TELL_SQL)
        with v.admin_engine.connect() as conn:
            def found(org: str) -> list[str]:
                return [r.workflow_id for r in conn.execute(due, {"org": org})]

            def told(org: str, wid: str) -> int:
                apps = [app[0] for app in v.intake.values()]
                return len(conn.execute(
                    tell, {"org": org, "wid": wid, "apps": apps}).fetchall())

            assert found(v.org_a) == [mine] and found(v.org_b) == [theirs]
            assert told(v.org_a, theirs) == 0 and told(v.org_b, mine) == 0
            assert told(v.org_a, mine) == 1 and told(v.org_b, theirs) == 1
            conn.rollback()

    def test_the_sweep_of_one_organization_leaves_the_other_one_alone(self, v, monkeypatch):  # noqa: F811
        mine, theirs = self._wf(v), self._lost_in_b(v)
        _lose(v, monkeypatch, "full")
        before = _rows(v, theirs)
        assert _told(v) == 1
        assert _rows(v, theirs) == before and _tasks(v, OWNER_B) == []
        assert _on_app_role(v, lambda: record_loss._tell(v.org_a, theirs)) == 0
        assert _told(v, v.org_b) == 1
        assert len(_tasks(v)) == 1 and len(_tasks(v, OWNER_B)) == 1
        assert "Zebra" not in _tasks(v)[0].description and len(_rows(v, mine)) == 1

    @pytest.mark.parametrize("fault", ["lost", "slow"])
    def test_a_fault_in_one_organization_stops_no_other_one(self, v, monkeypatch, fault):  # noqa: F811
        """And the steps after the sweep still run for the organization with the fault."""
        self._wf(v)
        _lose(v, monkeypatch, "full")
        self._lost_in_b(v)
        real, waits = record_loss._tenant_session, []

        def session(org: str) -> Any:
            if org != v.org_a:
                return real(org)
            if fault == "lost":
                raise ConnectionError("lost")
            return _Slow(real(org))

        after = scheduler._tenant_session

        def seen(org: str) -> Any:
            waits.append(org)
            return after(org)

        monkeypatch.setattr(record_loss, "_tenant_session", session)
        monkeypatch.setattr(record_loss, "SCAN_MAX_S", 1.0)
        monkeypatch.setattr(scheduler, "_tenant_session", seen)
        assert _scan(v) == 0
        assert _tasks(v) == [] and len(_tasks(v, OWNER_B)) == 1
        assert {v.org_a, v.org_b} <= set(waits)

    # ── No value ────────────────────────────────────────────────────────

    def test_no_row_no_task_and_no_log_holds_the_value(self, v, monkeypatch, capfd, caplog):  # noqa: F811
        marker, app = f"zq{uuid.uuid4().hex[:10]}", v.intake[v.org_a]
        wid = self._wf(v, value=marker, field="need")
        for how in DOOR:
            rec = cond._write(v, app, "request", {"need": "x"})[1]
            wrote = cond._write(v, app, "request", {"need": marker}, rec)
            with monkeypatch.context() as m:
                _broken(m, how)
                cond._emit(v, app, "request", wrote, changed=("need",))
        assert _told(v) == len(DOOR)
        stored = json.dumps([dict(r._mapping) for r in _rows(v, wid) + _tasks(v)], default=str)
        assert marker not in stored + "".join(capfd.readouterr()) + caplog.text


class _Slow:
    """A session whose statements wait longer than one pass may take."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def __aenter__(self) -> Any:
        db = await self.inner.__aenter__()
        await db.execute(text("SELECT pg_sleep(5)"))
        return db

    async def __aexit__(self, *exc: Any) -> Any:
        return await self.inner.__aexit__(*exc)
