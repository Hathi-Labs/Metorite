"""R8 — the filing of a capture line against a real Postgres (WS-64 PF-3, task 6578).

Spec: ``project-docs/specs/one_projects_app.md`` §9f.6 items 6 to 8, D274.
Code: ``routes/projects/personal.py`` ``capture`` and ``organize_my_task``.

The body is the one that ``filingBody`` of ``app/tasks/lib/captureLine.ts``
sends, and ``captureLine.test.ts`` pins its shape. Each call goes through the
real ``/projects`` router as the NOBYPASSRLS app role.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_plain_capture_r8.py -v -rs
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
from typing import Any

import structlog

from tests.unit.test_agent_runs_r8 import _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_projects_guess_r8 import X, w, world  # noqa: F401

pytestmark = _DB_GATE

TITLE = "Fix the pump seal"
DUE = "2027-01-04T12:00:00.000Z"


def _call(w: Any, method: str, path: str, body: Any = None) -> Any:
    async def go() -> Any:
        async with _session(w.p) as call:
            return await call(w.m, method, f"/projects/{path}", body)
    return asyncio.run(go())


def _capture(w: Any, **over: Any) -> str:
    made = _call(w, "POST", "my/tasks", {"title": TITLE, "due_at": DUE, **over})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def _listed(w: Any, disposition: str) -> list[str]:
    got = _call(w, "GET", f"my/inbox?disposition={disposition}&page_size=100")
    assert got.status_code == 200, got.text
    return [r["id"] for r in got.json()["rows"]]


def _board(w: Any, node: dict) -> list[str]:
    got = _call(w, "GET", f"tasks?project_id={node['id']}&page_size=100")
    assert got.status_code == 200, got.text
    return [r["id"] for r in got.json()["rows"]]


def _file(w: Any, tid: str, node: dict, **over: Any) -> Any:
    return _call(w, "POST", f"my/tasks/{tid}/organize", {
        "kind": "next", "next_action": TITLE, "project_id": node["id"],
        "due_at": DUE, "filed": "kept", **over})


def test_r8_enter_on_a_project_makes_the_task_planned(w: Any) -> None:
    """D274: it is Next for me, it is on the board, and it is not in To sort."""
    tid = _capture(w)
    assert tid in _listed(w, "INBOX") and tid not in _board(w, w.pumps)
    answer = _file(w, tid, w.pumps)
    assert answer.status_code == 200, answer.text
    assert answer.json()["project_id"] == w.pumps["id"]
    assert tid not in _listed(w, "INBOX")
    assert tid in _listed(w, "NEXT")
    assert tid in _board(w, w.pumps)


def test_r8_a_task_for_another_person_waits_on_them(w: Any) -> None:
    tid = _capture(w)
    answer = _file(w, tid, w.pumps, kind="delegate", assignee={"name": "Other", "email": X})
    assert answer.status_code == 200, answer.text
    assert tid not in _listed(w, "INBOX")
    assert tid in _listed(w, "WAITING")
    assert X in str(_call(w, "GET", f"tasks/{tid}").json()["assignees"])


def test_r8_a_refused_filing_leaves_the_task_in_to_sort(w: Any) -> None:
    """One transaction: a space holds no task, so nothing of the filing stays."""
    tid = _capture(w)
    answer = _file(w, tid, w.space)
    assert answer.status_code in (400, 409, 422), answer.text
    assert tid in _listed(w, "INBOX")
    assert tid not in _listed(w, "NEXT")
    row = _call(w, "GET", f"tasks/{tid}").json()
    assert row["project_id"] not in (w.space["id"], w.pumps["id"])


def test_r8_one_log_line_for_each_filing_and_it_holds_no_text(w: Any) -> None:
    with structlog.testing.capture_logs() as lines:
        filed = _capture(w)
        assert _file(w, filed, w.pumps).status_code == 200
        _capture(w, filed="changed")
        refused = _file(w, _capture(w), w.pumps, filed="fix the pump")
    assert refused.status_code == 422
    mine = [line for line in lines if line["event"] == "projects.filing"]
    assert mine == [
        {"event": "projects.filing", "log_level": "info", "guess": word}
        for word in ("kept", "changed")]


def test_r8_pasted_lines_save_together_in_order_and_each_one_logs(w: Any) -> None:
    """PF-3b: one transaction, the day of each line, and one log word for a line that stays."""
    with structlog.testing.capture_logs() as lines:
        made = _call(w, "POST", "my/tasks/batch", {"items": [
            {"title": "Paste one", "due_at": DUE}, {"title": "Paste two", "filed": "changed"},
            {"title": "Paste three", "filed": "none"}]})
    assert made.status_code == 201, made.text
    rows = made.json()["rows"]
    assert [r["title"] for r in rows] == ["Paste one", "Paste two", "Paste three"]
    assert rows[0]["due_at"] and not rows[1]["due_at"]
    assert {r["id"] for r in rows} <= set(_listed(w, "INBOX"))
    assert [line["guess"] for line in lines if line["event"] == "projects.filing"] == ["changed", "none"]
    before = len(_listed(w, "INBOX"))
    assert _call(w, "POST", "my/tasks/batch", {"items": [
        {"title": "Paste four"}, {"title": "Paste five", "filed": "fix the pump"}]}).status_code == 422
    assert len(_listed(w, "INBOX")) == before
