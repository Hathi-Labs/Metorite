"""WS-STU BRAIN-5f-3a (task 6855) — the words, the key and the reasons of a lost match.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f-3a. No database. The rows,
the sweeps and the task are in ``test_workflows_record_loss_r8.py``.
"""
from __future__ import annotations

import ast
import asyncio
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from gateway.routes.workflows import (
    record_condition,
    record_loss,
    record_write,
    scheduler,
    triggers,
)

ORG = "0d4b8f5e-0000-4000-8000-0000000005f3"
PKG, REC = "6f0b2d3a-0000-4000-8000-0000000005f3", "7a1c3e5f-0000-4000-8000-0000000005f3"
LINK = (PKG, REC, 7)


def _cfg(field: str = "status") -> dict[str, Any]:
    return {"source": "studio", "event_type": "studio.record.updated", "filter": {
        "package_id": PKG, "object": "claim", "when": {"field": field, "value": "Approved"}}}


def test_the_key_names_the_record_and_the_change() -> None:
    assert record_loss.key(LINK) == f"record:{REC}:7"
    assert record_loss.key(None) is None and record_loss.key((PKG, REC, None)) is None


def test_each_reason_has_one_line_for_the_owner() -> None:
    codes = {*triggers._LOSS_OF.values(), record_loss.START, record_loss.CARD, record_loss.CUT,
             record_loss.OLD, record_loss.NEW_STEPS}
    assert codes == set(record_loss.SAID) and len(set(record_loss.SAID.values())) == len(codes)
    assert record_loss.at_gate(record_write.CAP_REASON) == "full"
    assert record_loss.at_gate(record_write.words(record_write.WORKFLOW_PAUSED)) == "paused"
    for code in (record_write.CARD_FAILED, record_write.OWNER_GONE, record_write.CARD_TOO_LONG):
        assert record_loss.at_gate(record_write.words(code)) == "card"


def test_the_task_counts_each_reason_and_the_name_makes_no_line() -> None:
    title, body = record_loss.report("Pay\n- now", Counter(full=2, cut=3, unheard=1))
    assert title == "6 record changes were not fully processed: Pay - now"
    assert "`Pay - now`" in body and "\n- now" not in body
    assert [x for x in body.splitlines() if x.startswith("- ")] == [
        f"- {record_loss.SAID['cut']}: 3", f"- {record_loss.SAID['full']}: 2",
        f"- {record_loss.SAID['start']}: 1"]
    assert record_loss.report("Pay", Counter(full=1))[0] == (
        "1 record change was not fully processed: Pay")


@pytest.mark.parametrize(("changed", "named"), [
    (["status"], True), (["note", "status"], True), (["note"], False), ([], False),
    (None, False), ("status", False)])
def test_only_a_write_that_names_the_field_can_be_a_lost_match(changed: Any, named: bool) -> None:
    assert record_condition.names_field([_cfg()], changed) is named
    assert record_condition.names_field([_cfg("other"), _cfg()], changed) is named
    assert not record_condition.names_field([], changed)
    # The store fills more fields of a new record, and the event does not name them.
    made = {**_cfg(), "event_type": "studio.record.created"}
    assert record_condition.names_field([made], changed)
    assert not record_condition.names_field([{**made, "filter": {"when": {}}}], changed)


def test_no_sentence_says_more_than_the_platform_knows() -> None:
    """With ``unread`` nobody knows the value. With ``cut`` the workflow can have no
    approval step, or it can have done a part of its work."""
    for why in (Counter(unread=1), Counter(cut=2), Counter(unread=1, cut=1, full=4)):
        title, body = record_loss.report("Pay", why)
        assert "not fully processed" in title
        assert "gave a record that value, or possibly did." in body
        # A trigger that hears only new records never hears a second value of the field.
        assert "only for a new change that its trigger listens for" in body
        assert "If it listens for updated records, give the field another value" in body
        assert "If it listens only for new records, do the work of the workflow by hand." in body
    assert "nobody knows if" in record_loss.SAID["unread"]
    assert "card" not in record_loss.SAID["cut"]


@pytest.mark.parametrize(("lost", "exc", "reason"), [
    (LINK, triggers.RunRejected("full"), triggers.RUSH_REASON),
    (None, triggers.RunRejected("full"), triggers.RUSH_REASON),
    (LINK, triggers.ChannelPostRefused("closed"), triggers.START_REASON),
    (None, triggers.ChannelPostRefused("closed"), triggers.RUSH_REASON),
    (LINK, OSError("x"), triggers.START_REASON),
    (None, OSError("x"), None)])
def test_a_start_that_fails_says_why(monkeypatch, lost, exc, reason) -> None:
    wrote: list[Any] = []

    async def skip(_org: str, _row: Any, _src: str, _type: str, why: str, which: Any) -> None:
        wrote.append((why, which))

    monkeypatch.setattr(triggers, "_record_skip", skip)
    asyncio.run(triggers._start_failed(
        ORG, SimpleNamespace(workflow_id="w"), {},
        {"source": "studio", "event_type": "studio.record.updated"}, lost, exc))
    assert wrote == ([] if reason is None else [(reason, lost)])


def test_with_the_flag_off_the_sweep_opens_no_session(monkeypatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(record_loss, "_next", {})

    def session(org: str) -> Any:
        opened.append(org)
        raise ConnectionError("lost")

    monkeypatch.setattr(record_loss, "_tenant_session", session)
    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "", raising=False)
    assert asyncio.run(record_loss.scan(ORG)) == 0 and opened == []
    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", ORG, raising=False)
    assert asyncio.run(record_loss.scan(ORG)) == 0 and opened == [ORG], "a fault does not raise"


# ── The source fences ───────────────────────────────────────────────────────


def _tree(module: Any) -> ast.AST:
    return ast.parse(Path(module.__file__).read_text(encoding="utf-8"))


def test_the_sweep_starts_no_run_and_its_logs_hold_no_text_of_an_error() -> None:
    tree = _tree(record_loss)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    called = {getattr(n.func, "attr", getattr(n.func, "id", "")) for n in calls}
    assert not {"start_run", "resume_run"} & called
    logged = {k.arg for n in calls if isinstance(n.func, ast.Attribute)
              and getattr(n.func.value, "id", "") == "_log" for k in n.keywords}
    assert logged == {"workflow_id", "organization_id", "count", "error"}


def test_only_the_org_loop_of_the_scheduler_calls_the_sweep() -> None:
    root = Path(scheduler.__file__).parent
    hits = [(p.name, fn.name) for p in sorted(root.glob("*.py"))
            for fn in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
            if isinstance(fn, ast.AsyncFunctionDef) for n in ast.walk(fn)
            if isinstance(n, ast.Call) and ast.unparse(n.func) == "record_loss.scan"]
    assert hits == [("scheduler.py", "scan_due_waits")]
