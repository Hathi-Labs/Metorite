"""WS-STU BRAIN-5f-3b (task 6848) — which record change may wait for a free place. No database.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f-3b. The door, the line and the
starts are in ``test_workflows_record_queue_r8.py``.
"""
from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings
from gateway.routes.workflows import record_loss, record_queue, scheduler

ORG = "11111111-1111-4111-8111-111111111111"
LINK = ("22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333", 7)


@pytest.fixture(autouse=True)
def _on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", ORG)


def _graph(*more: str, gate: bool = True) -> dict[str, Any]:
    """start, a gate and a write, and one more step of each type of *more*."""
    blocks = [{"id": "start", "type": "trigger"}, {"id": "write", "type": "studio_write"}]
    conns = [{"source": "start", "target": "gate" if gate else "write"}]
    if gate:
        blocks.append({"id": "gate", "type": "approval"})
        conns.append({"source": "gate", "target": "write"})
    blocks += [{"id": f"x{n}", "type": kind} for n, kind in enumerate(more)]
    return {"blocks": blocks, "connections": conns}


def test_only_data_steps_and_approved_writes_may_wait() -> None:
    assert record_queue.can_wait(ORG, _graph(), LINK)
    assert record_queue.can_wait(ORG, _graph("condition", "set", "output"), LINK)
    for kind in ("http", "agent", "tool", "module", "wait", "task", "approval", "new_kind", ""):
        assert not record_queue.can_wait(ORG, _graph(kind), LINK), kind
    assert not record_queue.can_wait(ORG, _graph(gate=False), LINK)
    assert not record_queue.can_wait(ORG, {"blocks": [{"id": "a", "type": "trigger"}]}, LINK)
    assert not record_queue.can_wait(ORG, None, LINK)


def test_a_change_without_its_history_row_or_its_flag_never_waits(monkeypatch) -> None:
    assert not record_queue.can_wait(ORG, _graph(), None)
    assert not record_queue.can_wait(ORG, _graph(), (*LINK[:2], None))
    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
    assert not record_queue.can_wait(ORG, _graph(), LINK)


def test_with_the_flag_off_the_sweep_opens_no_session(monkeypatch) -> None:
    def never(*_a: Any) -> Any:
        raise AssertionError("a session")

    monkeypatch.setattr(record_queue, "_tenant_session", never)
    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
    assert asyncio.run(record_queue.scan(ORG)) == 0


def test_the_sweep_never_raises(monkeypatch) -> None:
    def broken(*_a: Any) -> Any:
        raise ConnectionError("lost")

    monkeypatch.setattr(record_queue, "_tenant_session", broken)
    assert asyncio.run(record_queue.scan(ORG)) == 0


def test_the_two_maps_of_the_process_stay_small(monkeypatch) -> None:
    monkeypatch.setattr(record_queue, "_clock", lambda: 5000.0)
    monkeypatch.setattr(record_queue, "_later", {"old": 4999.0, "new": 5001.0})
    monkeypatch.setattr(record_queue, "_served", {"old": 1.0, "new": 4999.0})
    record_queue._forget()
    assert list(record_queue._later) == list(record_queue._served) == ["new"]


def test_the_words_name_the_real_numbers() -> None:
    """The owner decided the two numbers (task 6848)."""
    assert (record_queue.WAITING_MAX, record_queue.WAITING_DAYS) == (100, 30)
    assert str(record_queue.WAITING_MAX) in record_queue.LINE_REASON
    assert str(record_queue.WAITING_DAYS) in record_queue.OLD_REASON
    assert f"{record_queue.WAITING_DAYS} days" in record_loss.SAID[record_loss.OLD]


def test_only_the_org_loop_of_the_scheduler_calls_the_sweep() -> None:
    root = Path(scheduler.__file__).parent
    hits = [(p.name, fn.name) for p in sorted(root.glob("*.py"))
            for fn in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
            if isinstance(fn, ast.AsyncFunctionDef) for n in ast.walk(fn)
            if isinstance(n, ast.Call) and ast.unparse(n.func) == "record_queue.scan"]
    assert hits == [("scheduler.py", "scan_due_waits")]


def test_only_the_line_passes_a_waiting_row_to_a_start() -> None:
    root = Path(scheduler.__file__).parent
    hits = {p.name for p in root.glob("*.py")
            for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
            if isinstance(n, ast.Call) and any(k.arg == "waiting_id" for k in n.keywords)}
    assert hits == {"record_queue.py"}


def test_no_log_holds_the_text_of_an_error() -> None:
    tree = ast.parse(Path(record_queue.__file__).read_text(encoding="utf-8"))
    logged = {k.arg for n in ast.walk(tree) if isinstance(n, ast.Call)
              and isinstance(n.func, ast.Attribute)
              and getattr(n.func.value, "id", "") == "_log" for k in n.keywords}
    assert logged == {"workflow_id", "organization_id", "change_id", "error"}
