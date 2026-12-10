"""WS-STU I10b-2 — the read and the arm answer the pause, the hermetic half.

Spec: ``project-docs/specs/ai_studio_rows/I10b.md``, "The decisions of I10b-2".
Code: ``crud.get_workflow`` (field ``paused``), ``publish.set_trigger_state``
(fields ``live`` and ``note``) and ``publish.pause_note``. The R8 half is in
``test_workflows_trigger_pause_r8.py``.

**Acceptance.**

a. With the org of the row off ``STUDIO_CONNECTION_GATE_ORGS``, ``paused`` is
   null and the pause SQL does not run.
b. A paused workflow reads ``paused`` = the sentence, and an arm answers
   ``live: false`` with the same sentence.
c. A workflow that is not paused reads null, and an arm answers ``live: true``.
d. A fault of the check does not fail the read. It answers
   ``PAUSE_READ_UNAVAILABLE``, and the arm answers ``live: false`` with it.
e. A draft, a disabled workflow, a workflow with no live version and a
   turn-off run no check.
f. The check runs with no session open (the STU-E3 pool rule).

**The mutations (R7).** Each ran on 2026-12-06, and each named test went red.

* M1: ``get_workflow`` skips ``pause_note``. Red:
  ``test_a_paused_workflow_reads_the_sentence`` and
  ``test_a_fault_does_not_fail_the_read``, and two R8 tests.
* M2: ``set_trigger_state`` skips ``pause_note``. Red:
  ``test_a_paused_arm_answers_not_live_with_the_sentence``.
* M3: ``pause_note`` re-raises a fault. Red:
  ``test_a_fault_does_not_fail_the_read`` and
  ``test_a_fault_of_the_arm_says_not_live``.
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from gateway.connections.labels import provider_label
from gateway.package_host import resolve as package_resolve
from gateway.package_host.resolve import Met
from gateway.routes.workflows import crud, publish, unattended

ORG = str(uuid.uuid4())
PUB = "pub@example.test"
MEMBER_NEED = {"name": "mcp:tally", "as": "member"}
SENTENCE = publish.PAUSED_TEXT.format(label=provider_label("mcp:tally"))


def _graph(connections: Any) -> dict[str, Any]:
    return {"nodes": [{"id": "start", "type": "trigger", "position": {"x": 0, "y": 0},
                       "data": {"label": "start", "config": {"connections": connections}}}],
            "edges": []}


class _World:
    def __init__(self) -> None:
        self.statements: list[str] = []
        self.open = 0
        self.open_at_check = -1
        self.met_member: dict[str, Any] = {}
        self.fault = False
        self.row = SimpleNamespace(
            id="w1", name="W", status="published", latest_version=3, variables={},
            organization_id=ORG, owner_email=PUB, graph=_graph([MEMBER_NEED]),
            hook_token="tok", description="", created_at=None, updated_at=None)
        self.trigger = SimpleNamespace(id="t1", kind="schedule", config={}, enabled=False)

    def pause_sql(self) -> list[str]:
        return [s for s in self.statements if "published_by FROM workflow_versions" in s]


class _Db:
    def __init__(self, w: _World) -> None:
        self.w = w

    async def execute(self, clause: Any, params: dict | None = None) -> Any:
        sql = str(clause)
        self.w.statements.append(sql)
        value: Any = None
        rows: list[Any] = []
        if "published_by FROM workflow_versions" in sql:
            value = SimpleNamespace(graph=self.w.row.graph, published_by=PUB)
        elif "FROM workflow_triggers" in sql and "FOR UPDATE" in sql:
            rows = [self.w.trigger]
        elif "UPDATE workflow_triggers" in sql:
            self.w.trigger.enabled = bool((params or {}).get("on"))
            value = SimpleNamespace(id="t1")

        class _R:
            def fetchone(self) -> Any:
                return value

            def fetchall(self) -> list:
                return rows

        return _R()


@pytest.fixture
def w(monkeypatch: pytest.MonkeyPatch) -> _World:
    world = _World()
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", ORG)
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=ORG))

    @asynccontextmanager
    async def door(org: str | None = None) -> Any:
        world.open += 1
        try:
            yield _Db(world)
        finally:
            world.open -= 1

    async def load(_db: Any, _wid: str) -> Any:
        return world.row

    async def triggers(_db: Any, _wid: str) -> list:
        return []

    async def active(member: str, org: str, *, strict: bool = False) -> bool:
        # The first call of the check, before its own session opens.
        world.open_at_check = world.open
        if world.fault:
            raise RuntimeError("boom")
        return True

    async def met(db: Any, *, viewer: str) -> Met:
        return Met(org={}, member=world.met_member)

    monkeypatch.setattr(crud, "_tenant_session", door)
    monkeypatch.setattr(publish, "_tenant_session", door)
    monkeypatch.setattr(crud, "load_workflow_or_404", load)
    monkeypatch.setattr(crud, "load_triggers", triggers)
    monkeypatch.setattr(publish, "load_workflow_or_404", load)
    monkeypatch.setattr(publish, "is_active_member", active)
    monkeypatch.setattr(package_resolve, "met_connections", met)
    return world


def _read(w: _World) -> dict[str, Any]:
    return asyncio.run(crud.get_workflow("w1", user=SimpleNamespace(email=PUB)))


def _arm(w: _World, enabled: bool = True) -> dict[str, Any]:
    async def go() -> dict[str, Any]:
        return await publish.set_trigger_state(
            "w1", "schedule", publish.TriggerState(enabled=enabled),
            user=SimpleNamespace(email=PUB))

    return asyncio.run(go())


def _connect(w: _World) -> None:
    w.met_member = {"mcp:tally": (frozenset(),)}


def test_a_paused_workflow_reads_the_sentence(w: _World) -> None:
    out = _read(w)
    assert out["paused"] == SENTENCE
    assert w.open_at_check == 0, "the check ran with a session open"
    assert "secret" not in str(out["paused"]).lower()


def test_the_flag_off_read_is_null_and_sends_no_pause_sql(
    w: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    out = _read(w)
    assert out["paused"] is None
    assert w.pause_sql() == []
    assert w.open_at_check == -1


def test_a_workflow_that_is_not_paused_reads_null(w: _World) -> None:
    _connect(w)
    assert _read(w)["paused"] is None
    assert len(w.pause_sql()) == 1


def test_a_fault_does_not_fail_the_read(w: _World) -> None:
    w.fault = True
    out = _read(w)
    assert out["paused"] == publish.PAUSE_READ_UNAVAILABLE
    assert "workflow" in publish.PAUSE_READ_UNAVAILABLE


@pytest.mark.parametrize("status,version", [("draft", 3), ("disabled", 3), ("published", None)])
def test_a_draft_a_disabled_and_an_unpublished_workflow_run_no_check(
    w: _World, status: str, version: Any
) -> None:
    w.row.status, w.row.latest_version = status, version
    assert _read(w)["paused"] is None
    assert w.pause_sql() == []
    assert w.open_at_check == -1


def test_a_paused_arm_answers_not_live_with_the_sentence(w: _World) -> None:
    out = _arm(w)
    assert out["enabled"] is True and w.trigger.enabled is True, "the flag was not written"
    assert out["live"] is False
    assert out["note"] == SENTENCE
    assert w.open_at_check == 0, "the check ran with a session open"
    assert set(out) == {"workflow_id", "trigger_id", "kind", "enabled", "changed",
                        "workflow_status", "live", "note"}


def test_an_arm_that_is_not_paused_answers_live(w: _World) -> None:
    _connect(w)
    out = _arm(w)
    assert out["live"] is True
    assert out["note"] != SENTENCE


def test_a_fault_of_the_arm_says_not_live(w: _World) -> None:
    w.fault = True
    out = _arm(w)
    assert out["live"] is False
    assert out["note"] == publish.PAUSE_READ_UNAVAILABLE
    assert w.trigger.enabled is True


def test_a_turn_off_and_a_draft_arm_run_no_check(w: _World) -> None:
    w.trigger.enabled = True
    off = _arm(w, enabled=False)
    assert off["live"] is False and off["note"] != SENTENCE
    w.row.status = "draft"
    w.trigger.enabled = False
    draft = _arm(w)
    assert draft["live"] is False
    assert w.pause_sql() == []
    assert w.open_at_check == -1


def test_the_flag_off_arm_sends_no_pause_sql(
    w: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    out = _arm(w)
    assert out["live"] is True
    assert w.pause_sql() == []
