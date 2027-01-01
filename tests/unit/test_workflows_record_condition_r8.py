"""WS-STU BRAIN-5f-1 (task 6821) — a workflow starts when one field of a record gets one value.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f. Each test runs the real
store, the real event door, the real card and the real write on the scratch cluster, as a
NOBYPASSRLS role with two organizations. The fixtures and the apps are those of
``test_studio_workflow_write_values_r8.py``. ``Intake`` belongs to the owner of the workflow,
and ``Slips`` is the installed app of another member. The hermetic part is in
``test_workflows_record_condition.py``.

``bash scripts/dev_db.sh``, then ``eval "$(bash scripts/dev_db.sh --export)"``, then
``uv run pytest tests/unit/test_workflows_record_condition_r8.py -v -rs``. A skip is no pass.
"""
from __future__ import annotations

import contextlib
import itertools
import json
import time
import uuid
from typing import Any

import pytest
from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.workflows import (
    crud,
    record_again,
    record_condition,
    record_loss,
    record_queue,
    record_write,
    triggers,
)
from gateway.routes.workflows.engine.graph import compile_graph
from sqlalchemy import event, text

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_studio_workflow_write_r8 as base
from tests.unit import test_studio_workflow_write_values_r8 as values
from tests.unit.test_studio_workflow_write_r8 import (  # noqa: F401
    _DB_GATE,
    OWNER_A,
    OWNER_B,
    _answer,
    _decisions_of,
    _drain_runs,
    _edges,
    _node,
    _on_app_role,
    _open,
    _run,
    _runs_of,
    _scan,
    _sql,
    c,
    w,
    world,
)
from tests.unit.test_studio_workflow_write_values_r8 import (  # noqa: F401
    PUBLISHER,
    _record,
    _roles,
    _wf,
    _written,
    v,
)

#: The dedicated database of this file.
DB_SUFFIX = "studiowfc"
CREATED, UPDATED = "studio.record.created", "studio.record.updated"
_WORDS = {"create": CREATED, "update": UPDATED}

#: The limit of the reads as it ships. The tests get a longer one.
_SHIPPED_BUDGET_S = record_condition.BUDGET_S


@pytest.fixture(autouse=True)
def _time_for_a_loaded_box(monkeypatch: pytest.MonkeyPatch) -> None:
    """One slow read on a loaded box is no failure. A test of the limit sets its own."""
    monkeypatch.setattr(record_condition, "BUDGET_S", 20.0)


def test_this_suite_is_in_the_r8_guard_list() -> None:
    assert "tests/unit/test_workflows_record_condition_r8.py" in r8_lists.must_run()


# ── The helpers ─────────────────────────────────────────────────────────────


def _config(app: tuple, value: Any = "Shut", field: str = "state", *, obj: str = "request",
            kind: str = UPDATED) -> dict[str, Any]:
    return {"source": "studio", "event_type": kind, "filter": {
        "package_id": app[0], "object": obj, "when": {"field": field, "value": value}}}


def _plain(config: dict[str, Any]) -> dict[str, Any]:
    return {**config, "filter": {k: x for k, x in config["filter"].items() if k != "when"}}


def _hear(v: Any, *configs: dict[str, Any], owner: str = OWNER_A) -> str:  # noqa: F811
    """A published workflow with one trigger for each of *configs*. It adds an order."""
    wid = _wf(v, {"package_id": v.desk[0], "action": "add", "data": {"title": "Order it"}})
    _sql(v, "DELETE FROM workflow_triggers WHERE workflow_id = CAST(:wid AS uuid)", wid=wid)
    for config in configs:
        _sql(v, "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, "
                "organization_id) VALUES (CAST(:wid AS uuid), 'event', CAST(:c AS jsonb), true, "
                "CAST(:o AS uuid))", wid=wid, c=json.dumps(config), o=v.org_a)
    if owner != OWNER_A:
        _sql(v, "UPDATE workflows SET owner_email = :e WHERE id = CAST(:wid AS uuid)",
             e=owner, wid=wid)
    return wid


def _write(v: Any, app: tuple, obj: str, data: dict[str, Any], rec: str | None = None,  # noqa: F811
           *, who: str = OWNER_A) -> tuple[str, str, int | None]:
    """One committed write of the store: its op, its record and its history row."""
    from acb_common.studio_access import Viewer
    from gateway.db import tenant_session
    from gateway.studio import objects_store

    op = "create" if rec is None else "update"

    async def body() -> tuple[str, str, int | None]:
        async with tenant_session(v.org_a) as db:
            with objects_store.collect_change_ids() as ids:
                [done] = await objects_store.apply_writes(
                    db, who, package_id=app[0], viewer=Viewer(who),
                    writes=[objects_store.Write(op, app[1][obj], rec, data)])
            return op, done.id, ids[0]

    return _on_app_role(v, body)


def _emit(v: Any, app: tuple, obj: str, wrote: tuple[str, str, int | None], *,  # noqa: F811
          org: str = "", linked: bool = True, actor: str = OWNER_A,
          changed: tuple[str, ...] = ()) -> None:
    """The event of the write *wrote* of *actor*, as the action door sends it."""
    from acb_common.db import bind_tenant, release_tenant

    op, rec, change_id = wrote

    async def body() -> None:
        token = bind_tenant(org or v.org_a)
        try:
            await v.emit(_WORDS[op], {
                "package_id": app[0], "object": obj, "record_id": rec, "op": op,
                "actor": actor, "changed": list(changed)},
                link=(app[0], rec, change_id) if linked else None)
            await _drain_runs()
        finally:
            release_tenant(token)

    _on_app_role(v, body)


def _save(v: Any, app: tuple, obj: str, data: dict[str, Any], rec: str | None = None,  # noqa: F811
          *, who: str = OWNER_A) -> str:
    """One write and its event. Answers the record."""
    wrote = _write(v, app, obj, data, rec, who=who)
    _emit(v, app, obj, wrote, actor=who)
    return wrote[1]


def _statuses(v: Any, wid: str) -> list[str]:  # noqa: F811
    return [r.status for r in _runs_of(v, wid)]


def _skips(v: Any, wid: str) -> list[Any]:  # noqa: F811
    return base._all(v, "SELECT error, trigger_payload AS payload FROM workflow_runs WHERE "
                        "workflow_id = CAST(:wid AS uuid) AND started_by = 'scheduler' "
                        "ORDER BY started_at", wid=wid)


def _waiting(v: Any, wid: str) -> list[Any]:  # noqa: F811
    """The changes that wait for a free place (BRAIN-5f-3b)."""
    return base._all(v, "SELECT * FROM workflow_runs WHERE workflow_id = CAST(:wid AS uuid) "
                        "AND status = 'queued' ORDER BY change_id", wid=wid)


def _user(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:workflows", "workflows:publish"]))


def _put(v: Any, wid: str, *configs: dict[str, Any], who: str = OWNER_A, **body: Any) -> Any:  # noqa: F811
    """A Save of *who*, with these triggers. The answer, or its status and its words."""
    from acb_common.db import bind_tenant, release_tenant

    async def go() -> Any:
        token = bind_tenant(v.org_a)
        try:
            return await crud.update_workflow(wid, crud.WorkflowUpdate(triggers=[
                crud.TriggerSpec(kind="event", config=x) for x in configs], **body),
                user=_user(who, v.org_a))
        except HTTPException as exc:
            return exc.status_code, exc.detail
        finally:
            release_tenant(token)

    return _on_app_role(v, go)


@contextlib.contextmanager
def _statements() -> Any:
    """Each statement that the app role sends."""
    from sqlalchemy.engine import Engine

    seen: list[str] = []

    def note(_c: Any, _cur: Any, sql: str, *_a: Any) -> None:
        seen.append(" ".join(sql.split()))

    event.listen(Engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", note)


# ══ On a real database ══════════════════════════════════════════════════════


@_DB_GATE
class TestTheConditionOfARecordTriggerOnARealDatabase:
    @pytest.fixture(autouse=True)
    def _a_personal_project(self, v):  # noqa: F811
        """The first card of a person makes the personal project. Two first cards at one
        time race for it, and that race is older than this slice. So one card comes first."""
        if not hasattr(v, "carded"):
            self._carded(v, _hear(v, _config(v.intake[v.org_a])))
            _sql(v, "DELETE FROM workflow_triggers")
            v.carded = True

    # ── Becomes ─────────────────────────────────────────────────────────

    def test_only_the_change_that_gives_the_value_starts_a_run(self, v):  # noqa: F811
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        rec = _save(v, app, "request", {"need": "Bolts", "state": "Open"})
        _save(v, app, "request", {"need": "Nuts"}, rec)
        assert _runs_of(v, wid) == []
        _save(v, app, "request", {"state": "Shut"}, rec)
        assert _statuses(v, wid) == ["paused"]
        _save(v, app, "request", {"need": "More nuts"}, rec)
        _save(v, app, "request", {"state": "Shut"}, rec)  # the same value: no change
        assert _statuses(v, wid) == ["paused"] and _open(v, wid) == 1
        # It goes back, and becomes the value again. That is a new start.
        _save(v, app, "request", {"state": "Open"}, rec)
        assert len(_runs_of(v, wid)) == 1
        _save(v, app, "request", {"state": "Shut"}, rec)
        assert _statuses(v, wid) == ["paused", "paused"]

    @pytest.mark.parametrize("owns", [True, False, None])
    def test_only_the_owner_of_the_app_gets_the_full_payload(self, v, monkeypatch, owns):  # noqa: F811
        """SHARE-1e. The owner question has its real answer in the first case. A viewer and
        a fault still start the run, and the condition still reads the whole event."""
        from gateway.studio import access

        async def answer(*_a: Any, **_k: Any) -> bool | None:
            return owns

        if owns is not True:
            monkeypatch.setattr(access, "member_owns_package", answer)
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        rec = _write(v, app, "request", {"state": "Open"})[1]
        _emit(v, app, "request", _write(v, app, "request", {"state": "Shut"}, rec),
              changed=("state",))
        [run] = base._all(v, "SELECT status, trigger_payload AS payload FROM workflow_runs "
                             "WHERE workflow_id = CAST(:wid AS uuid)", wid=wid)
        assert run.status == "paused" and run.payload["package_id"] == app[0]
        full = {"record_id", "actor", "changed"}
        assert full & set(run.payload) == (full if owns else set())

    def test_two_fast_changes_with_a_late_first_event_start_one_run(self, v):  # noqa: F811
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app), _config(app, kind=CREATED))
        made = _write(v, app, "request", {"need": "Bolts"})
        first = _write(v, app, "request", {"state": "Open"}, made[1])
        second = _write(v, app, "request", {"state": "Shut"}, made[1])
        for late in (second, first, made):
            _emit(v, app, "request", late)
        assert _statuses(v, wid) == ["paused"]

    def test_a_late_event_starts_no_second_run_when_the_value_came_back(self, v):  # noqa: F811
        """The value came, went and came back before the first event was read."""
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        rec = _write(v, app, "request", {"state": "Open"})[1]
        first, back, last = [
            _write(v, app, "request", {"state": x}, rec) for x in ("Shut", "Open", "Shut")]
        _write(v, app, "request", {"need": "Later"}, rec)
        for late in (last, back, first):
            _emit(v, app, "request", late)
        assert _statuses(v, wid) == ["paused"]

    def test_more_later_rows_than_one_page_start_nothing(self, v):  # noqa: F811
        """The value went and came back after a full page of edits of another tested field.
        The page does not show it, so the late event may not say that nothing came later."""
        from acb_common.paging import PAGE_MAX

        app = v.intake[v.org_a]
        wid = _hear(v, _config(app), _config(app, -1, "count"))
        rec = _write(v, app, "request", {"state": "Open"})[1]
        first = _write(v, app, "request", {"state": "Shut"}, rec)
        for n in range(PAGE_MAX):
            _write(v, app, "request", {"count": n}, rec)
        _write(v, app, "request", {"state": "Open"}, rec)
        last = _write(v, app, "request", {"state": "Shut"}, rec)
        _emit(v, app, "request", first)
        assert _runs_of(v, wid) == []
        _emit(v, app, "request", last)
        assert _statuses(v, wid) == ["paused"]

    def test_a_late_event_of_another_edit_never_takes_the_next_change(self, v):  # noqa: F811
        """The history page of the first edit starts at the row of the second one, because
        the first edit did not touch the field. That row has an event of its own."""
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        rec = _write(v, app, "request", {"state": "Open"})[1]
        edit = _write(v, app, "request", {"need": "Nuts"}, rec)
        became = _write(v, app, "request", {"state": "Shut"}, rec)
        _emit(v, app, "request", edit)
        assert _runs_of(v, wid) == []
        _emit(v, app, "request", became)
        assert _statuses(v, wid) == ["paused"]

    def test_a_record_that_is_created_with_the_value_starts_one_run(self, v):  # noqa: F811
        app = v.intake[v.org_a]
        born, changed = _hear(v, _config(app, kind=CREATED)), _hear(v, _config(app))
        _save(v, app, "request", {"need": "Bolts", "state": "Open"})
        assert _runs_of(v, born) == []
        _save(v, app, "request", {"need": "Bolts", "state": "Shut"})
        assert _statuses(v, born) == ["paused"] and _runs_of(v, changed) == []

    def test_each_type_of_a_condition_and_two_triggers(self, v):  # noqa: F811
        app = v.intake[v.org_a]
        each = {"need": "Bolts", "count": 12, "hurry": True, "state": "Shut"}
        wids = {k: _hear(v, _config(app, x, k)) for k, x in each.items()}
        both = _hear(v, _config(app, "Lost"), _config(app, "Shut"), _config(app, 12, "count"))
        rec = _write(v, app, "request", {"need": "x"})[1]
        _save(v, app, "request", each, rec)
        assert {k: _statuses(v, wid) for k, wid in wids.items()} == {k: ["paused"] for k in each}
        assert _statuses(v, both) == ["paused"], "one event starts one run of a workflow"

    def test_a_missing_fact_starts_nothing(self, v):  # noqa: F811
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        rec = _write(v, app, "request", {"state": "Open"})[1]
        op, _rec, change_id = _write(v, app, "request", {"state": "Shut"}, rec)
        assert change_id is not None
        # A write with no history row, a row of before, and an id that is no row.
        for wrong in (None, change_id - 1, change_id + 1000):
            _emit(v, app, "request", (op, rec, wrong))
        assert _runs_of(v, wid) == []
        _emit(v, app, "request", (op, rec, change_id))
        assert _statuses(v, wid) == ["paused"]

    def test_a_signed_webhook_with_the_source_studio_starts_nothing(self, v):  # noqa: F811
        """A webhook gives no link, also when its payload names a real change."""
        from acb_common.db import bind_tenant, release_tenant

        app = v.intake[v.org_a]
        wid, open_ = _hear(v, _config(app)), _hear(v, _plain(_config(app)))
        rec = _write(v, app, "request", {"state": "Open"})[1]
        op, _rec, change_id = _write(v, app, "request", {"state": "Shut"}, rec)

        async def hook() -> None:
            token = bind_tenant(v.org_a)
            try:
                await triggers.dispatch_event("studio", UPDATED, {
                    "package_id": app[0], "object": "request", "record_id": rec, "op": op,
                    "change_id": change_id, "link": [app[0], rec, change_id]})
                await _drain_runs()
            finally:
                release_tenant(token)

        _on_app_role(v, hook)
        assert _runs_of(v, wid) == [] and len(_runs_of(v, open_)) == 1

    # ── The rights ──────────────────────────────────────────────────────

    @pytest.mark.parametrize("key", ["nothing", "pay", "health", "door_pin", "twice"])
    def test_a_field_that_nobody_may_test_starts_nothing(self, v, key):  # noqa: F811
        """The owner of the app wrote each value, and is refused at the door too."""
        app = v.intake[v.org_a]
        data = {"pay": 900, "health": "Marker ill", "door_pin": "Marker key", "count": 4}
        value = {"nothing": "x", "twice": 8, **data}[key]
        wid, fine = _hear(v, _config(app, value, key)), _hear(v, _config(app))
        rec = _write(v, app, "request", {"need": "x"})[1]
        _save(v, app, "request", {**data, "state": "Shut"}, rec)
        [said] = _skips(v, wid)
        assert said.error == record_condition.UNREAD_REASON and len(_runs_of(v, wid)) == 1
        assert "Marker" not in json.dumps(said.payload) and "record_id" not in said.payload
        assert _statuses(v, fine) == ["paused"]

    @pytest.mark.parametrize(("key", "value"), [
        ("nothing", "x"), ("pay", 900), ("health", "ill"), ("door_pin", "x"), ("twice", 8)])
    def test_the_save_refuses_the_same_fields_for_the_app_owner_too(self, v, key, value):  # noqa: F811
        app = v.intake[v.org_a]
        wid = _hear(v)
        code, said = _put(v, wid, _config(app, value, key))
        assert code == 422 and said.startswith(f"A condition may not test the field '{key}'")

    @pytest.mark.parametrize("wrong", ["not-an-id", "7a1c0e55"])
    def test_the_save_refuses_a_bad_app_id_with_a_422(self, v, wrong):  # noqa: F811
        app = (wrong, v.intake[v.org_a][1])
        code, said = _put(v, _hear(v), _config(app))
        assert code == 422 and said.startswith("The owner of the workflow cannot read")

    @pytest.mark.parametrize(("key", "value"), [
        ("state", "Marker"), ("count", "Marker"), ("cost", 5), ("who", OWNER_A), ("days", "2026-12-25")])
    def test_the_save_refuses_a_value_that_does_not_fit(self, v, key, value):  # noqa: F811
        code, said = _put(v, _hear(v), _config(v.intake[v.org_a], value, key))
        assert code == 422 and key in said and "Marker" not in said

    @pytest.mark.parametrize("role", ["clerk", "worker"])
    def test_a_writer_who_may_read_more_than_the_owner_starts_nothing(self, v, role):  # noqa: F811
        """The publisher writes and reads all. The owner of the workflow does not see the
        field (a clerk) or the record (a worker). The door reads as the owner."""
        app = v.slips
        _on_app_role(v, lambda: _roles(v, {role: [OWNER_A]}))
        key, value = ("wage", 100) if role == "clerk" else ("need", "Bolts")
        wid = _hear(v, _config(app, value, key, obj="slip"))
        rec = _write(v, app, "slip", {"who": PUBLISHER, "need": "x"}, who=PUBLISHER)[1]
        _save(v, app, "slip", {key: value}, rec, who=PUBLISHER)
        assert [r.status for r in _runs_of(v, wid) if r.status != "cancelled"] == []
        assert len(_skips(v, wid)) == (1 if role == "clerk" else 0)

    def test_a_writer_who_may_read_less_than_the_owner_starts_the_run(self, v):  # noqa: F811
        """The actor of the event cannot open the app. The owner can, so one run starts,
        and the write after the yes reads as the owner too."""
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        rec = _write(v, app, "request", {"state": "Open"})[1]
        _emit(v, app, "request", _write(v, app, "request", {"state": "Shut"}, rec),
              actor=PUBLISHER)
        [run] = _runs_of(v, wid)
        assert run.status == "paused"
        [made] = _decisions_of(v, run.id)
        got = self._yes(v, run.id, made)
        assert got.status == "succeeded", got.error
        assert _written(v) == [{"title": "Order it"}]

    def test_the_role_of_the_owner_decides_at_the_save_and_at_the_door(self, v):  # noqa: F811
        app = v.slips
        wage = _config(app, 100, "wage", obj="slip")
        need = _config(app, "Bolts", "need", obj="slip")
        _on_app_role(v, lambda: _roles(v, {"clerk": [OWNER_A]}))
        assert _put(v, _hear(v), wage)[0] == 422
        assert _put(v, _hear(v), need)["triggers"][0]["config"] == need
        hidden, seen = _hear(v, wage), _hear(v, need)
        rec = _write(v, app, "slip", {"who": PUBLISHER, "need": "x"}, who=PUBLISHER)[1]
        _save(v, app, "slip", {"wage": 100, "need": "Bolts"}, rec, who=PUBLISHER)
        assert [s.error for s in _skips(v, hidden)] == [record_condition.UNREAD_REASON]
        assert _statuses(v, seen) == ["paused"]
        # A worker reads the own records only. The change that gives the worker the
        # record shows no old value, so it starts nothing. The next one does.
        _on_app_role(v, lambda: _roles(v, {"worker": [OWNER_A]}))
        mine = _hear(v, need)
        rec = _write(v, app, "slip", {"who": PUBLISHER, "need": "x"}, who=PUBLISHER)[1]
        _save(v, app, "slip", {"need": "Bolts"}, rec, who=PUBLISHER)
        _save(v, app, "slip", {"need": "y"}, rec, who=PUBLISHER)
        _save(v, app, "slip", {"need": "Bolts", "who": OWNER_A}, rec, who=PUBLISHER)
        assert _runs_of(v, mine) == []
        _save(v, app, "slip", {"need": "y"}, rec, who=PUBLISHER)
        _save(v, app, "slip", {"need": "Bolts"}, rec, who=PUBLISHER)
        assert _statuses(v, mine) == ["paused"]

    def test_a_paused_workflow_writes_no_row_for_an_unread_condition(self, v, monkeypatch):  # noqa: F811
        from gateway.routes.workflows import publish

        app, wids, asked = v.intake[v.org_a], [], []
        rec = _write(v, app, "request", {"state": "Open"})[1]

        async def paused(org: str, _facts: Any) -> str | None:
            asked.append(org)
            return "A connection is missing."

        for stop in (True, False):
            wids.append(_hear(v, _config(app, "x", "door_pin")))
            with monkeypatch.context() as m:
                if stop:
                    m.setattr(publish, "trigger_pause", paused)
                _save(v, app, "request", {"state": "Shut" if stop else "Open"}, rec)
            assert len(_skips(v, wids[-1])) == (0 if stop else 1)
        assert asked == [v.org_a]

    def test_a_list_of_an_app_that_the_owner_cannot_read_is_refused(self, v):  # noqa: F811
        _on_app_role(v, lambda: _roles(v, {"clerk": [OWNER_A]}))
        for config in (_config(v.slips, "x", "need", obj="quiet"),
                       _config(v.intake[v.org_b]), _config(v.intake[v.org_a], obj="gone")):
            code, said = _put(v, _hear(v), config)
            assert code == 422 and said.startswith("The owner of the workflow cannot read")

    def test_another_organization_reads_and_starts_nothing(self, v):  # noqa: F811
        """A trigger of org A that names the app of org B, and the ids of a real change
        in org B, in a session of org A."""
        from acb_common.studio_access import Viewer
        from gateway.db import tenant_session
        from gateway.studio import objects_store

        app = v.intake[v.org_b]

        async def change() -> tuple[str, int | None]:
            async with tenant_session(v.org_b) as db:
                at = {"package_id": app[0], "viewer": Viewer(OWNER_B)}
                rec = await objects_store.create_record(
                    db, OWNER_B, app[1]["request"], {"state": "Open"}, **at)
                with objects_store.collect_change_ids() as ids:
                    await objects_store.update_record(
                        db, OWNER_B, app[1]["request"], rec.id, {"state": "Shut"}, **at)
                return rec.id, ids[0]

        rec, change_id = _on_app_role(v, change)
        config = _config(app)
        wid = _hear(v, config)
        _emit(v, app, "request", ("update", rec, change_id))
        _emit(v, app, "request", ("update", rec, change_id), org=v.org_b)
        assert _runs_of(v, wid) == []

        def ask(org: str) -> Any:
            return _on_app_role(v, lambda: record_condition.starts(
                org, (app[0], rec, change_id), "request",
                [("a", OWNER_A, [config]), ("b", OWNER_B, [config])]))

        assert ask(v.org_a) == {"a": "unread", "b": "unread"}
        assert ask(v.org_b)["b"] == "yes", "the same ids, in their own organization"

    # ── A fault, the deadline and the cost ──────────────────────────────

    def test_a_lost_connection_does_not_stop_a_second_workflow(self, v, monkeypatch):  # noqa: F811
        app = v.intake[v.org_a]
        first, second, plain = (_hear(v, _config(app)), _hear(v, _config(app)),
                                _hear(v, _plain(_config(app))))
        real, calls = record_condition._read, []

        async def lost(db: Any, **k: Any) -> Any:
            calls.append(1)
            if len(calls) == 1:
                await db.execute(text("SELECT pg_terminate_backend(pg_backend_pid())"))
            return await real(db, **k)

        monkeypatch.setattr(record_condition, "_read", lost)
        rec = _write(v, app, "request", {"state": "Open"})[1]
        _save(v, app, "request", {"state": "Shut"}, rec)
        got = sorted([[r.status for r in _runs_of(v, x)] for x in (first, second)])
        assert got == [["cancelled"], ["paused"]], "one of the two lost its read"
        assert _statuses(v, plain) == ["paused"] and len(calls) == 2

    def test_the_reads_of_one_event_share_one_deadline(self, v, monkeypatch):  # noqa: F811
        app = v.intake[v.org_a]
        slow = [_hear(v, _config(app)) for _ in range(3)]
        plain = _hear(v, _plain(_config(app)))
        real = record_condition._read

        async def sleepy(db: Any, **k: Any) -> Any:
            await db.execute(text("SELECT pg_sleep(20)"))
            return await real(db, **k)

        rec = _write(v, app, "request", {"state": "Open"})[1]
        wrote = _write(v, app, "request", {"state": "Shut"}, rec)
        with monkeypatch.context() as m:
            m.setattr(record_condition, "_read", sleepy)
            m.setattr(record_condition, "BUDGET_S", 0.5)
            at = time.monotonic()
            _emit(v, app, "request", wrote)
            assert time.monotonic() - at < 10
        assert [_statuses(v, x) for x in slow] == [["cancelled"]] * 3
        assert _statuses(v, plain) == ["paused"]
        assert _SHIPPED_BUDGET_S == 1.0

    def test_the_database_stops_the_reads_at_the_deadline_too(self, v, monkeypatch):  # noqa: F811
        """Each session of the reads has a ``statement_timeout`` of the time that is left."""
        app, seen = v.intake[v.org_a], []
        wid = _hear(v, _config(app))
        real = record_condition._read

        async def read(db: Any, **k: Any) -> Any:
            if k["change_id"] is not None and not seen:
                seen.append(int((await db.execute(text(
                    "SELECT setting FROM pg_settings WHERE name = 'statement_timeout'"
                ))).scalar()))
            return await real(db, **k)

        monkeypatch.setattr(record_condition, "_read", read)
        _save(v, app, "request", {"state": "Shut"}, _write(
            v, app, "request", {"state": "Open"})[1])
        assert _statuses(v, wid) == ["paused"]
        assert len(seen) == 1 and 0 < seen[0] <= record_condition.BUDGET_S * 1000

    def test_a_trigger_with_no_condition_costs_no_statement_more(self, v, monkeypatch):  # noqa: F811
        """The event, the card and the write, with the calls of 5f and without them."""
        app = v.intake[v.org_a]
        wid = _hear(v, _plain(_config(app)))
        rec = _write(v, app, "request", {"state": "Open"})[1]

        def count() -> int:
            wrote = _write(v, app, "request", {"need": uuid.uuid4().hex}, rec)
            with _statements() as seen:
                _emit(v, app, "request", wrote)
                run = _runs_of(v, wid)[-1].id
                _answer(v, v.org_a, OWNER_A, str(_decisions_of(v, run)[0].id), "yes")
                assert _scan(v) == 1
            assert _run(v, run).status == "succeeded"
            return len(seen)

        async def none(*_a: Any, **_k: Any) -> None:
            return None

        # The sweep of 5f-3a has its own pace, so only the first count could hold it.
        monkeypatch.setattr(record_loss, "scan", none)
        with_it = count()

        monkeypatch.setattr(record_condition, "asked", lambda *_a: {})
        monkeypatch.setattr(record_condition, "refusal_at_write", none)
        assert count() == with_it and len(_written(v)) == 2

    def test_with_the_flag_off_a_stored_condition_starts_and_reads_nothing(self, v, monkeypatch):  # noqa: F811
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        rec = _write(v, app, "request", {"state": "Open"})[1]
        wrote = _write(v, app, "request", {"state": "Shut"}, rec)
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
        with _statements() as seen:
            _emit(v, app, "request", wrote)
        assert _runs_of(v, wid) == []
        assert [s for s in seen if "studio_" in s] == []

    # ── The places ──────────────────────────────────────────────────────

    def test_each_match_with_no_place_has_a_row_and_each_other_edit_has_none(self, v):  # noqa: F811
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        recs = [_write(v, app, "request", {"state": "Open"})[1] for _ in range(7)]
        for rec in recs[:5]:
            _save(v, app, "request", {"state": "Shut"}, rec)
        assert _statuses(v, wid) == ["paused"] * 5
        for n in range(25):
            _save(v, app, "request", {"count": n}, recs[n % 7])
        assert _statuses(v, wid) == ["paused"] * 5, "an edit takes no place and writes no row"
        lost = []
        for rec in recs[5:]:
            wrote = _write(v, app, "request", {"state": "Shut"}, rec)
            _emit(v, app, "request", wrote)
            lost.append((app[0], rec, wrote[2]))
        assert [(str(r.package_id), str(r.record_id), r.change_id)
                for r in _waiting(v, wid)] == lost
        assert _skips(v, wid) == []

    def test_a_match_that_meets_the_cap_at_the_gate_names_the_change(self, v, monkeypatch):  # noqa: F811
        """Two events at one time can pass the door together. The gate then ends the run,
        and its row holds the three ids and no value. The change waits again (BRAIN-5f-3c)."""
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        recs = [_write(v, app, "request", {"state": "Open"})[1] for _ in range(6)]
        for rec in recs[:5]:
            _save(v, app, "request", {"state": "Shut"}, rec)

        async def not_yet(*_a: Any) -> bool:
            return False

        monkeypatch.setattr(record_queue, "no_place", not_yet)
        wrote = _write(v, app, "request", {"state": "Shut"}, recs[5])
        _emit(v, app, "request", wrote)
        assert _open(v, wid) == 5 and _skips(v, wid) == []
        [row] = base._all(v, "SELECT * FROM workflow_runs WHERE workflow_id = CAST(:wid AS uuid) "
                             "AND status = 'cancelled'", wid=wid)
        assert row.error == record_again.FULL and len(_waiting(v, wid)) == 1
        assert (str(row.package_id), str(row.record_id), row.change_id) == (
            app[0], recs[5], wrote[2])
        assert "Shut" not in json.dumps(dict(row._mapping), default=str)

    def test_a_rush_and_the_limit_write_the_ids_too(self, v, monkeypatch):  # noqa: F811
        from gateway.routes.workflows import service

        app = v.intake[v.org_a]
        for reason, name, value in (
                (triggers.RECORD_WINDOW_REASON, "CRM_EVENT_RUNS_PER_WINDOW", 0),
                (triggers.RUSH_REASON, "", 0)):
            wid = _hear(v, _config(app))
            changes = []
            with monkeypatch.context() as m:
                if name:
                    m.setattr(triggers, name, value)
                else:
                    m.setattr(service, "MAX_CONCURRENT_RUNS_PER_WORKFLOW", 0)
                for _ in range(2):
                    rec = _write(v, app, "request", {"state": "Open"})[1]
                    changes.append(_write(v, app, "request", {"state": "Shut"}, rec))
                    _emit(v, app, "request", changes[-1])
            # BRAIN-5f-3b: a rush waits, and a match over the limit of 5a never does.
            got = [(s.error, s.payload["change_id"]) for s in _skips(v, wid)]
            waits = [r.change_id for r in _waiting(v, wid)]
            ids = [x[2] for x in changes]
            assert (got, waits) == (([(reason, x) for x in ids], []) if name else ([], ids))
            _sql(v, "DELETE FROM workflow_triggers WHERE workflow_id = CAST(:wid AS uuid)", wid=wid)

    # ── The write ───────────────────────────────────────────────────────

    def _carded(self, v: Any, wid: str) -> tuple[str, str, Any]:  # noqa: F811
        app = v.intake[v.org_a]
        rec = _write(v, app, "request", {"state": "Open"})[1]
        _save(v, app, "request", {"state": "Shut"}, rec)
        run = _runs_of(v, wid)[-1].id
        return rec, run, _decisions_of(v, run)[0]

    def _yes(self, v: Any, run: str, made: Any) -> Any:  # noqa: F811
        _answer(v, v.org_a, OWNER_A, str(made.id), "yes")
        assert _scan(v) == 1
        return _run(v, run)

    def test_the_yes_writes_while_the_field_holds_the_value(self, v):  # noqa: F811
        app = v.intake[v.org_a]
        rec, run, made = self._carded(v, _hear(v, _config(app)))
        _write(v, app, "request", {"need": "Later"}, rec)
        got = self._yes(v, run, made)
        assert got.status == "succeeded", got.error
        assert _written(v) == [{"title": "Order it"}]

    @pytest.mark.parametrize("change", ["back", "empty", "deleted", "sensitive"])
    def test_a_value_that_is_gone_before_the_yes_writes_nothing(self, v, change):  # noqa: F811
        app = v.intake[v.org_a]
        rec, run, made = self._carded(v, _hear(v, _config(app)))
        spec = ("UPDATE studio_object_fields SET spec = {} WHERE key = 'state' AND "
                "object_id = CAST(:o AS uuid)")
        obj = app[1]["request"]
        if change == "sensitive":
            _sql(v, spec.format("spec || '{\"sensitivity\": \"personal\"}'"), o=obj)
        else:
            values._edit(v, app, "request", rec, {
                "back": {"state": "Open"}, "empty": {"state": None}, "deleted": None}[change])
        try:
            got = self._yes(v, run, made)
        finally:
            _sql(v, spec.format("spec - 'sensitivity'"), o=obj)
        assert (got.status, got.error) == (
            "cancelled", f"node 'write' failed: {record_write.words(record_condition.GONE)}")
        assert _written(v) == []
        spent = base._one(v, "SELECT snapshot ->> :k AS mark FROM workflow_run_pauses WHERE "
                             "run_id = CAST(:r AS uuid)", k=record_write.WRITTEN, r=run)
        assert spent.mark is None, "the check comes before the claim"

    def test_the_condition_of_another_trigger_never_lets_the_old_card_write(self, v):  # noqa: F811
        """Approved, a card, Rejected, yes: the trigger "Rejected" did not start this run."""
        app = v.intake[v.org_a]
        rec, run, made = self._carded(v, _hear(v, _config(app, "Lost"), _config(app)))
        values._edit(v, app, "request", rec, {"state": "Lost"})
        got = self._yes(v, run, made)
        assert got.status == "cancelled" and f"({record_condition.GONE})" in got.error
        assert _written(v) == []

    @pytest.mark.parametrize("now", ["edited", "added"])
    def test_a_condition_that_changes_while_a_card_waits_ends_the_run(self, v, now):  # noqa: F811
        """A limit that the spec states, and the safe side."""
        app = v.intake[v.org_a]
        config = _config(app)
        wid = _hear(v, config if now == "edited" else _plain(config))
        _rec, run, made = self._carded(v, wid)
        other = _config(app, "Open") if now == "edited" else _config(app, "Bolts", "need")
        _sql(v, "UPDATE workflow_triggers SET config = CAST(:c AS jsonb) WHERE "
                "workflow_id = CAST(:wid AS uuid)", c=json.dumps(other), wid=wid)
        got = self._yes(v, run, made)
        assert got.status == "cancelled" and f"({record_condition.GONE})" in got.error
        assert _written(v) == []

    @pytest.mark.parametrize("person", [False, True])
    def test_a_run_does_not_refuse_its_second_write_for_its_first_one(self, v, person):  # noqa: F811
        """The first write moves the field of the condition on its own record. A person
        who changes the field after that still stops the second write."""
        app = v.desk
        rec = _write(v, app, "order", {"title": "One", "state": "Open"})[1]
        wid = _hear(v, _config(app, obj="order"))
        both = compile_graph({"nodes": [
            _node("start", "trigger", config={"kind": "event"}),
            _node("gate", "approval", "Approve the first"),
            _node("write", "studio_write", config={
                "package_id": app[0], "action": "edit", "record_id": rec,
                "data": {"state": "Open"}}),
            _node("gate2", "approval", "Approve the second"),
            _node("write2", "studio_write", config={
                "package_id": app[0], "action": "add", "data": {"title": "Two"}}),
        ], "edges": _edges(*itertools.pairwise(["start", "gate", "write", "gate2", "write2"]))})
        _sql(v, "UPDATE workflow_versions SET serialized = CAST(:s AS jsonb) WHERE "
                "workflow_id = CAST(:wid AS uuid)", s=json.dumps(both), wid=wid)
        _save(v, app, "order", {"state": "Shut"}, rec)
        [run] = _runs_of(v, wid)
        [first] = _decisions_of(v, run.id)
        assert self._yes(v, run.id, first).status == "paused"
        if person:
            values._edit(v, app, "order", rec, {"state": None})
        got = self._yes(v, run.id, _decisions_of(v, run.id)[1])
        titles = [r["title"] for r in _written(v)]
        if person:
            assert got.status == "cancelled" and f"({record_condition.GONE})" in got.error
            assert titles == ["One"]
        else:
            assert got.status == "succeeded", got.error
            assert sorted(titles) == ["One", "Two"]

    def test_a_record_that_leaves_the_rows_of_the_owner_writes_nothing(self, v):  # noqa: F811
        """The field still holds the value, but the owner may not open the record now."""
        app = v.slips
        _on_app_role(v, lambda: _roles(v, {"worker": [OWNER_A]}))
        wid = _hear(v, _config(app, "Bolts", "need", obj="slip"))
        rec = _write(v, app, "slip", {"who": OWNER_A, "need": "x"}, who=PUBLISHER)[1]
        _save(v, app, "slip", {"need": "Bolts"}, rec, who=PUBLISHER)
        [run] = _runs_of(v, wid)
        [made] = _decisions_of(v, run.id)
        _write(v, app, "slip", {"who": PUBLISHER}, rec, who=PUBLISHER)
        got = self._yes(v, run.id, made)
        assert got.status == "cancelled" and f"({record_condition.GONE})" in got.error
        assert _written(v) == []

    def test_a_fault_of_the_check_writes_nothing_and_names_no_text(self, v, monkeypatch, capfd):  # noqa: F811
        _rec, run, made = self._carded(v, _hear(v, _config(v.intake[v.org_a])))

        async def broken(db: Any, **_k: Any) -> Any:
            await db.execute(text("SELECT 1 / 0 AS zebra42"))

        monkeypatch.setattr(record_condition, "_read", broken)
        got = self._yes(v, run, made)
        assert got.status == "failed" and record_write.words(record_write.WRITE_FAILED) in got.error
        assert _written(v) == [] and "zebra42" not in got.error + "".join(capfd.readouterr())

    def test_a_trigger_that_is_removed_after_the_card_does_not_stop_the_write(self, v):  # noqa: F811
        """A limit that the spec states: the write asks the triggers as they are now."""
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app))
        rec, run, made = self._carded(v, wid)
        values._edit(v, app, "request", rec, {"state": "Open"})
        _sql(v, "DELETE FROM workflow_triggers WHERE workflow_id = CAST(:wid AS uuid)", wid=wid)
        assert self._yes(v, run, made).status == "succeeded" and len(_written(v)) == 1

    # ── The save and the copy ───────────────────────────────────────────

    def test_with_the_flag_off_a_stored_one_saves_and_a_new_one_does_not(self, v, monkeypatch):  # noqa: F811
        app = v.intake[v.org_a]
        config = _config(app)
        wid = _hear(v, config)
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
        kept = _put(v, wid, config, name="New name")
        assert kept["name"] == "New name" and kept["triggers"][0]["config"] == config
        for other in ([_config(app, "Open")], [config, _config(app, kind=CREATED)]):
            assert _put(v, wid, *other) == (422, "Unknown trigger filter key 'when'")
        assert _put(v, wid, _plain(config))["triggers"][0]["config"] == _plain(config)

    def test_a_save_with_no_triggers_keeps_the_stored_condition(self, v):  # noqa: F811
        """The editor sends the triggers only when they changed (5f-2). So an old tab and
        another member save the name and the steps, and the condition stays."""
        from acb_common.db import bind_tenant, release_tenant

        config = _config(v.intake[v.org_a])
        wid = _hear(v, config)
        for who in (OWNER_A, PUBLISHER):
            async def go(who: str = who) -> Any:
                token = bind_tenant(v.org_a)
                try:
                    return await crud.update_workflow(
                        wid, crud.WorkflowUpdate(name=f"Of {who}"), user=_user(who, v.org_a))
                finally:
                    release_tenant(token)

            made = _on_app_role(v, go)
            assert made["name"] == f"Of {who}"
            assert [t["config"] for t in made["triggers"]] == [config]

    def test_another_member_stores_no_condition_and_a_copy_is_checked(self, v):  # noqa: F811
        from acb_common.db import bind_tenant, release_tenant

        app = v.intake[v.org_a]
        config, other = _config(app), _plain(_config(app, kind=CREATED))
        wid = _hear(v, config, other)
        assert _put(v, wid, _config(app, "Open"), other, who=PUBLISHER)[0] == 403

        def copy(who: str) -> list[dict]:
            async def go() -> Any:
                token = bind_tenant(v.org_a)
                try:
                    return await crud.duplicate_workflow(wid, user=_user(who, v.org_a))
                finally:
                    release_tenant(token)

            made = _on_app_role(v, go)
            stored = base._all(v, "SELECT config FROM workflow_triggers WHERE workflow_id = "
                                  "CAST(:wid AS uuid)", wid=made["id"])
            got = sorted(json.dumps(t["config"], sort_keys=True) for t in made["triggers"])
            assert sorted(json.dumps(r.config, sort_keys=True) for r in stored) == got
            return [json.loads(x) for x in got]

        assert len(copy(OWNER_A)) == 2
        hosts = get_settings().package_host_orgs
        try:
            # A publish installs the app for its owner only here, so the other member reads nothing.
            get_settings().package_host_orgs = ""
            assert copy(PUBLISHER) == [other]
        finally:
            get_settings().package_host_orgs = hosts

    # ── No value in another place ───────────────────────────────────────

    def test_the_value_is_in_the_app_and_in_the_trigger_only(self, v, capfd, caplog):  # noqa: F811
        marker = f"zq{uuid.uuid4().hex[:10]}"
        app = v.intake[v.org_a]
        wid = _hear(v, _config(app, marker, "need"))
        rec = _write(v, app, "request", {"need": "x"})[1]
        _save(v, app, "request", {"need": marker}, rec)
        [run] = _runs_of(v, wid)
        [made] = _decisions_of(v, run.id)
        assert self._yes(v, run.id, made).status == "succeeded"
        # A match with no place, a write that finds the value gone, and a refused field.
        _save(v, app, "request", {"need": "x"}, rec)
        _save(v, app, "request", {"need": marker}, rec)
        _save(v, app, "request", {"need": "x"}, rec)
        run = _runs_of(v, wid)[-1]
        assert "condition_gone" in self._yes(v, run.id, _decisions_of(v, run.id)[0]).error
        for n in range(6):
            _save(v, app, "request", {"need": f"{n}"}, rec)
            _save(v, app, "request", {"need": marker}, rec)
        assert _skips(v, wid) == [] and len(_waiting(v, wid)) == 1
        held = values.TestTheValuesOfTheRecordOnARealDatabase()._holds(v, marker)
        assert held and all(t.startswith("studio_") or t == "workflow_triggers" for t in held), held
        assert marker not in "".join(capfd.readouterr()) + caplog.text


