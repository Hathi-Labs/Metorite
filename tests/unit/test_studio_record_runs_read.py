"""WS-STU D22c-1 — the door read of the workflow runs of one record, with no database.

Spec: ``project-docs/specs/ai_studio_rows/D22.md`` (D22c-1). Code:
``routes/studio/invoke.py`` (``object:<name>.runs``, ``_run_object_runs``),
``studio/objects_store.record_gate`` (the gate of a get) and
``routes/workflows/record_runs.py`` (the one statement).
``test_studio_record_runs_read_r8.py`` runs the SQL on a real Postgres.

The door runs on the fake session of ``test_studio_action_door.py``, with the
gate and the reader patched.

**The mutations (R7).**

* RR1. ``record_gate``: drop ``and not view.owner``.
  ``test_the_gate_reads_a_deleted_record_for_the_owner_only`` goes red.
* RR2. ``_runs_input``: accept a bool limit. The bool case of
  ``test_a_bad_body_is_422_and_reads_nothing`` goes red.
* RR3. ``OPEN_EXECUTORS``: drop the runs. ``test_the_runs_are_class_a_and_they_run``
  goes red.
* RR4. ``_PAGE_SQL``: select ``started_by``. ``test_the_statement_names_no_run_data``
  goes red.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import re
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.studio_access import Viewer
from acb_common.studio_manifest import OBJECT_OP_CLASSES, OBJECT_OPS, parse_uses
from gateway.routes.studio import invoke
from gateway.routes.workflows import record_runs
from gateway.studio import objects_store as store

from tests.unit.test_studio_action_door import (  # noqa: F401
    ANA,
    BEN,
    MANIFEST,
    _call,
    _client,
    _object,
    _package,
    _record,
    world,
)
from tests.unit.test_studio_record_history_read import (
    _DB,
    _HISTORY,
    _STORED,
    AS_E1,
    AS_HR,
    AS_OWNER,
    OID,
    PID,
    RID,
)

NOW = datetime(2026, 12, 4, tzinfo=UTC)
ORG = "0d4b8f5e-0000-4000-8000-0000000022c9"
RUN_1 = "11111111-0000-4000-8000-0000000022c1"
RUN_2 = "11111111-0000-4000-8000-0000000022c2"


# ── The gate ─────────────────────────────────────────────────────────────────


class _GateDb(_DB):
    """The statements of the history, and the time of one change (D22c-1)."""

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> Any:
        if str(stmt) == store._CHANGE_AT_SQL:
            self.calls.append((str(stmt), dict(params or {})))

            class _At:
                def scalar(self) -> Any:
                    return NOW
            return _At()
        return await super().execute(stmt, params)


def _gate(db: _DB, viewer: Viewer, **kw: Any) -> store.RecordGate | None:
    return asyncio.run(store.record_gate(db, OID, RID, package_id=PID, viewer=viewer, **kw))


def _live(**kw: Any) -> _GateDb:
    return _GateDb(record=_STORED, history=_HISTORY, **kw)


def test_the_gate_is_the_gate_of_a_get() -> None:
    assert _gate(_live(), AS_OWNER).live is True
    assert _gate(_live(), AS_E1).live is True
    assert _gate(_live(reads=False), AS_E1) is None
    assert _gate(_live(), Viewer("x@x.test", frozenset({"intern"}))) is None


def test_the_gate_reads_a_deleted_record_for_the_owner_only() -> None:
    assert _gate(_GateDb(record=None, history=[]), AS_OWNER).live is False
    for viewer in (AS_E1, AS_HR):
        assert _gate(_GateDb(record=None, history=[]), viewer) is None


def test_the_owner_and_a_reader_of_all_get_no_cut() -> None:
    """The owner and ``hr`` see each key and no row rule binds them, so no
    run leaves their page."""
    for viewer in (AS_OWNER, AS_HR):
        gate = _gate(_live(), viewer)
        assert (gate.shown, gate.timers, gate.since) == (None, frozenset(), None), viewer


def test_a_viewer_with_a_hidden_key_gets_the_shown_keys_of_the_history() -> None:
    """``bonus`` and the formula ``total`` are hidden from an employee. The
    shown keys are the keys of the history page of that viewer."""
    db = _live()
    gate = _gate(db, AS_E1)
    hist = asyncio.run(store.list_record_changes(_live(), OID, RID, package_id=PID,
                                                 viewer=AS_E1))
    assert gate.shown == {"employee", "amount", "note"}
    assert set().union(*(c.changes for c in hist.changes)) <= gate.shown
    # The scope start of the row rule: the time of the last change of ``employee``.
    assert gate.since == NOW
    [(_, at)] = [(sql, p) for sql, p in db.calls if sql == store._CHANGE_AT_SQL]
    assert at["id"] == 1


def test_only_narrows_the_shown_keys() -> None:
    gate = _gate(_live(), AS_OWNER, only={"amount", "bonus"})
    assert gate.shown == {"amount", "bonus"}


def test_the_gate_refuses_a_bad_id_before_any_statement() -> None:
    db = _GateDb(record=_STORED, history=[])
    with pytest.raises(store.ObjectStoreError):
        asyncio.run(store.record_gate(db, OID, "not-a-uuid", package_id=PID, viewer=AS_OWNER))
    assert db.calls == []


def test_the_gate_takes_viewer_as_a_required_keyword() -> None:
    param = inspect.signature(store.record_gate).parameters["viewer"]
    assert param.kind is inspect.Parameter.KEYWORD_ONLY
    assert param.default is inspect.Parameter.empty


# ── The statement ────────────────────────────────────────────────────────────


def test_the_statement_names_no_run_data() -> None:
    """The answer holds no data of a run and names no member."""
    for sql in (record_runs._PAGE_SQL, record_runs._CURSOR_SQL):
        for word in ("trigger_payload,", "variables", "node_results", "output", "error",
                     "started_by", "delivery_key", "*"):
            assert word not in sql, word
    page = " ".join(record_runs._PAGE_SQL.split())
    assert page.startswith("SELECT id, workflow_name, status, "
                           "trigger_payload->>'event_type' AS event_type, "
                           "started_at, finished_at FROM workflow_runs")


def test_the_statement_filters_the_org_the_package_and_the_record() -> None:
    for sql in (record_runs._PAGE_SQL, record_runs._CURSOR_SQL):
        flat = " ".join(sql.split())
        assert "organization_id = CAST(:org AS uuid)" in flat
        assert "package_id = CAST(:pkg AS uuid)" in flat
        assert "record_id = CAST(:rec AS uuid)" in flat
    page = " ".join(record_runs._PAGE_SQL.split())
    assert page.endswith("ORDER BY started_at, id LIMIT :n")
    assert "(started_at, id) > (CAST(:after_at AS timestamptz), CAST(:after AS uuid))" in page
    assert "DESC" not in page


def test_the_trigger_is_a_closed_set() -> None:
    assert record_runs.TRIGGERS == ("created", "updated", "deleted", "breach", "other")
    assert record_runs._TRIGGER_OF == {
        "studio.record.created": "created", "studio.record.updated": "updated",
        "studio.record.deleted": "deleted", "studio.record.breached": "breach"}


class _RunDb:
    def __init__(self, rows: list[tuple[Any, ...]], cursor: Any = None) -> None:
        self.rows, self.cursor = rows, cursor
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        self.calls.append((str(stmt), dict(params)))
        rows = self.rows if str(stmt) == record_runs._PAGE_SQL else (
            [] if self.cursor is None else [self.cursor])

        class _R:
            def all(self) -> list[Any]:
                return list(rows)

            def first(self) -> Any:
                return rows[0] if rows else None

        return _R()


def _rows(n: int) -> list[tuple[Any, ...]]:
    kinds = ["studio.record.created", "studio.record.breached", "other.kind", None]
    return [(f"11111111-0000-4000-8000-{i:012d}", f"wf {i}", "succeeded", kinds[i % 4], NOW,
             None) for i in range(n)]


def test_a_page_names_the_next_after_and_maps_the_trigger() -> None:
    db = _RunDb(_rows(3))
    page = asyncio.run(record_runs.read_record_runs(
        db, organization_id=ORG, package_id=PID, record_id=RID, limit=2))
    assert [r.trigger for r in page.runs] == ["created", "breach"]
    assert page.next == page.runs[-1].id
    [(_sql, binds)] = db.calls
    assert binds["n"] == 3 and binds["after"] is None
    last = asyncio.run(record_runs.read_record_runs(
        _RunDb(_rows(4)[2:]), organization_id=ORG, package_id=PID, record_id=RID, limit=2))
    assert [r.trigger for r in last.runs] == ["other", "other"] and last.next is None


def test_an_after_that_is_not_a_run_of_this_record_raises() -> None:
    db = _RunDb(_rows(1), cursor=None)
    with pytest.raises(record_runs.UnknownCursor):
        asyncio.run(record_runs.read_record_runs(
            db, organization_id=ORG, package_id=PID, record_id=RID, after=RUN_1))
    assert [s for s, _ in db.calls] == [record_runs._CURSOR_SQL]


@pytest.mark.parametrize("kw", [{"limit": 0}, {"limit": 51}, {"limit": True},
                                {"record_id": "x"}, {"after": "x"}])
def test_the_reader_refuses_a_bad_value_before_any_statement(kw: dict[str, Any]) -> None:
    db = _RunDb(_rows(1))
    args = {"organization_id": ORG, "package_id": PID, "record_id": RID, **kw}
    with pytest.raises(ValueError):
        asyncio.run(record_runs.read_record_runs(db, **args))
    assert db.calls == []


# ── The door ─────────────────────────────────────────────────────────────────

R_MANIFEST: dict[str, Any] = {**MANIFEST, "actions": [
    *MANIFEST["actions"], {"id": "runs", "uses": "object:visit.runs"}]}

_R_OUTCOME = {"action": "runs", "uses": "object:visit.runs", "class": "A"}


def test_the_runs_are_a_verb_of_the_grammar_and_class_a() -> None:
    assert "runs" in OBJECT_OPS and OBJECT_OP_CLASSES["runs"] == "A"
    ref = parse_uses("object:visit.runs")
    assert ref is not None and (ref.source, ref.object, ref.op) == ("object", "visit", "runs")
    assert ("object", "runs") in invoke.OPEN_EXECUTORS
    assert invoke._READS["runs"] is invoke._run_object_runs
    assert ("object", "runs") not in invoke.DIRECT_EXECUTORS


@pytest.fixture
def rw(world: Any, monkeypatch: Any) -> Any:  # noqa: F811
    """The door world, with the gate and the reader patched."""
    world.gate = store.RecordGate(True)
    world.gate_calls = []
    world.run_calls = []
    world.run_page = record_runs.RunPage((record_runs.RecordRun(
        RUN_1, "On a visit", "succeeded", "created", NOW, NOW),), None)
    world.cursor_unknown = False

    async def _gate(db: Any, object_id: str, record_id: str, *, package_id: str,
                    viewer: Any, only: Any = None) -> Any:
        store._uuid(record_id, "record_id")
        world.gate_calls.append({"object_id": object_id, "record_id": record_id,
                                 "package_id": package_id, "viewer": viewer})
        return world.gate

    async def _reader(db: Any, **kw: Any) -> Any:
        world.run_calls.append(kw)
        if world.cursor_unknown:
            raise record_runs.UnknownCursor(kw["after"])
        return world.run_page

    monkeypatch.setattr(store, "record_gate", _gate)
    monkeypatch.setattr(record_runs, "read_record_runs", _reader)
    monkeypatch.setattr(invoke, "current_tenant", lambda: ORG)
    return world


def _rsetup(w: Any) -> tuple[str, str, str]:
    pid = _package(w, manifest=R_MANIFEST)
    oid = _object(w, pid)
    return pid, oid, _record(w, oid)


def test_the_runs_are_class_a_and_they_run(rw: Any) -> None:
    pid, oid, rid = _rsetup(rw)
    r = _call(_client(rw), pid, "runs", {"id": rid, "after": RUN_2.upper(), "limit": 2})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["next"] is None
    [row] = got["runs"]
    assert set(row) == {"id", "workflow_name", "status", "trigger", "started_at", "finished_at"}
    assert (row["id"], row["workflow_name"], row["status"], row["trigger"]) == (
        RUN_1, "On a visit", "succeeded", "created")
    [gate] = rw.gate_calls
    assert gate == {"object_id": oid, "record_id": rid, "package_id": pid, "viewer": Viewer(ANA)}
    [call] = rw.run_calls
    assert call == {"organization_id": ORG, "package_id": pid, "record_id": rid,
                    "after": RUN_2, "limit": 2, "shown": None, "timers": frozenset(),
                    "since": None}
    assert rw.audits[0]["detail"] == {**_R_OUTCOME, "outcome": "ran"}


def test_a_record_that_the_gate_refuses_is_404_and_reads_no_run(rw: Any) -> None:
    pid, _, rid = _rsetup(rw)
    rw.gate = None
    r = _call(_client(rw), pid, "runs", {"id": rid})
    assert r.status_code == 404 and r.json() == {"detail": "Not found"}
    assert rw.run_calls == []
    assert rw.audits[0]["detail"] == {**_R_OUTCOME, "outcome": "not_found"}


def test_a_gone_record_with_no_run_is_404_for_the_owner(rw: Any) -> None:
    pid, _, rid = _rsetup(rw)
    rw.gate = store.RecordGate(False)
    rw.run_page = record_runs.RunPage((), None)
    assert _call(_client(rw), pid, "runs", {"id": rid}).status_code == 404
    rw.run_page = record_runs.RunPage((record_runs.RecordRun(
        RUN_1, "On a visit", "succeeded", "deleted", NOW, NOW),), None)
    r = _call(_client(rw), pid, "runs", {"id": rid})
    assert r.status_code == 200 and r.json()["runs"][0]["trigger"] == "deleted"


def test_no_bound_tenant_is_404_and_reads_no_run(rw: Any, monkeypatch: Any) -> None:
    pid, _, rid = _rsetup(rw)
    monkeypatch.setattr(invoke, "current_tenant", lambda: None)
    assert _call(_client(rw), pid, "runs", {"id": rid}).status_code == 404
    assert rw.run_calls == []


def test_an_after_that_is_not_a_run_of_this_record_is_422(rw: Any) -> None:
    pid, _, rid = _rsetup(rw)
    rw.cursor_unknown = True
    r = _call(_client(rw), pid, "runs", {"id": rid, "after": RUN_2})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "query_value_invalid"
    assert r.json()["detail"]["message"] == invoke.BAD_RUNS_INPUT


@pytest.mark.parametrize("body", [{"id": None}, {"limit": 1}, [], "x", None],
                         ids=["null-id", "no-id", "list", "text", "empty"])
def test_a_body_with_no_record_id_is_422(rw: Any, body: Any) -> None:
    pid, _, _ = _rsetup(rw)
    assert _call(_client(rw), pid, "runs", body).status_code == 422
    assert rw.gate_calls == [] and rw.run_calls == []


@pytest.mark.parametrize("extra", [{"limit": True}, {"limit": 0}, {"limit": 51},
                                   {"limit": 2.0}, {"limit": None}, {"after": 3},
                                   {"after": "x"}, {"after": None}, {"offset": 0},
                                   {"organization_id": ORG}, {"package_id": "x"}],
                         ids=lambda e: "-".join(f"{k}={v!r}" for k, v in e.items()))
def test_a_bad_body_is_422_and_reads_nothing(rw: Any, extra: dict[str, Any]) -> None:
    pid, _, rid = _rsetup(rw)
    r = _call(_client(rw), pid, "runs", {"id": rid, **extra})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "query_value_invalid"
    assert r.json()["detail"]["message"] == invoke.BAD_RUNS_INPUT
    assert rw.gate_calls == [] and rw.run_calls == []
    assert rw.audits[0]["detail"]["reason"] == "query_value_invalid"


def test_a_record_id_that_is_no_uuid_is_422(rw: Any) -> None:
    pid, _, _ = _rsetup(rw)
    r = _call(_client(rw), pid, "runs", {"id": "not-a-uuid"})
    assert r.status_code == 422 and r.json()["detail"] == invoke.BAD_RECORD_ID
    assert rw.run_calls == []


def test_a_package_of_another_member_is_404_and_reads_no_run(rw: Any) -> None:
    pid, _, rid = _rsetup(rw)
    assert _call(_client(rw, email=BEN), pid, "runs", {"id": rid}).status_code == 404
    assert rw.gate_calls == [] and rw.run_calls == []


def test_the_runs_audit_row_holds_no_value(rw: Any) -> None:
    pid, _, rid = _rsetup(rw)
    _call(_client(rw), pid, "runs", {"id": rid})
    text = json.dumps(rw.audits[0]["detail"])
    for word in ("On a visit", RUN_1, rid, "succeeded"):
        assert word not in text, word
    assert re.search(r"\bruns\b", rw.audits[0]["detail"]["uses"])


# ── The cuts of the history in the statement (D22c-1 review P2) ─────────────


def test_the_cursor_and_the_page_share_one_visibility_rule() -> None:
    """An ``after`` that the viewer cannot read finds no cursor row, so it
    answers as a run of another record. The page and the cursor never differ."""
    assert record_runs._VISIBLE in record_runs._CURSOR_SQL
    assert record_runs._VISIBLE in record_runs._PAGE_SQL
    flat = " ".join(record_runs._VISIBLE.split())
    assert "jsonb_typeof(trigger_payload->'changed') = 'array'" in flat
    assert "jsonb_exists_any(trigger_payload->'changed', CAST(:keys AS text[]))" in flat
    assert "trigger_payload->>'rule' = ANY(CAST(:timers AS text[]))" in flat
    assert "started_at >= CAST(:since AS timestamptz)" in flat


def test_the_reader_binds_the_cuts_of_the_gate() -> None:
    db = _RunDb(_rows(1), cursor=(NOW, RUN_1))
    asyncio.run(record_runs.read_record_runs(
        db, organization_id=ORG, package_id=PID, record_id=RID, after=RUN_1,
        shown={"site", "amount"}, timers={"sla"}, since=NOW))
    for _sql, binds in db.calls:
        assert (binds["cut"], binds["keys"], binds["timers"], binds["since"]) == (
            True, ["amount", "site"], ["sla"], NOW)
    asyncio.run(record_runs.read_record_runs(db, organization_id=ORG, package_id=PID,
                                             record_id=RID))
    assert (db.calls[-1][1]["cut"], db.calls[-1][1]["keys"]) == (False, [])
