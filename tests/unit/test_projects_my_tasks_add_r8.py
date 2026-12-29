"""R8 — the add row of My tasks against a real Postgres (WS-64 MW-2, task 3754).

Spec: ``project-docs/specs/one_projects_app.md`` §9d.3 item 2 and §9d.6.
Code: ``routes/projects/personal.py`` ``capture`` and ``_capture_overlay``.

The bodies are the ones that ``addForChip`` of ``app/projects/lib/myTasks.ts``
sends. Each call goes through the real ``/projects`` router as the NOBYPASSRLS
app role.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_my_tasks_add_r8.py -v -rs
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
from typing import Any

import pytest

from tests.unit.test_agent_runs_r8 import _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_projects_guess_r8 import w, world  # noqa: F401

pytestmark = _DB_GATE


def _call(w: Any, method: str, path: str, body: Any = None) -> Any:
    async def go() -> Any:
        async with _session(w.p) as call:
            return await call(w.m, method, f"/projects/{path}", body)
    return asyncio.run(go())


def _listed(w: Any, disposition: str) -> list[str]:
    got = _call(w, "GET", f"my/inbox?disposition={disposition}&page_size=100")
    assert got.status_code == 200, got.text
    return [r["id"] for r in got.json()["rows"]]


def _today(w: Any) -> str:
    return _call(w, "GET", "my/summary").json()["today"]


@pytest.mark.parametrize("disposition", ["NEXT", "WAITING", "SOMEDAY"])
def test_r8_an_add_lands_in_its_list_and_never_in_to_sort(w: Any, disposition: str) -> None:
    made = _call(w, "POST", "my/tasks", {"title": "Order seals", "disposition": disposition})
    assert made.status_code == 201, made.text
    tid = made.json()["id"]
    assert tid in _listed(w, disposition)
    assert tid not in _listed(w, "INBOX")
    # The row that My tasks draws: mine, in that list, and not new.
    rows = _call(w, "GET", "tasks?scope=mine&with_overlay=1&page_size=100").json()["rows"]
    row = next(r for r in rows if r["id"] == tid)
    assert (row["disposition"], row["is_mine"], bool(row["is_new"])) == (disposition, True, False)


def test_r8_an_add_under_today_counts_in_today(w: Any) -> None:
    today = _today(w)
    before = _call(w, "GET", "my/summary").json()["by_disposition"]
    made = _call(w, "POST", "my/tasks", {
        "title": "Call the lab", "disposition": "NEXT", "start_date": today})
    assert made.status_code == 201, made.text
    assert made.json()["start_date"] == today
    after = _call(w, "GET", "my/summary").json()["by_disposition"]
    assert after["today"] == before["today"] + 1
    assert after.get("inbox", 0) == before.get("inbox", 0)


def test_r8_a_capture_with_no_list_still_goes_to_to_sort(w: Any) -> None:
    made = _call(w, "POST", "my/tasks", {"title": "A thought"})
    assert made.json()["id"] in _listed(w, "INBOX")


@pytest.mark.parametrize("bad", [
    {"disposition": "DONE"}, {"disposition": "TRASH"}, {"disposition": "INBOX"},
    {"disposition": ""}, {"disposition": "NEXT", "start_date": "today"},
])
def test_r8_a_wrong_list_or_date_saves_nothing(w: Any, bad: dict) -> None:
    before = _call(w, "GET", "tasks?scope=mine&page_size=100").json()["total"]
    refused = _call(w, "POST", "my/tasks", {"title": "Never saved", **bad})
    assert refused.status_code == 422, refused.text
    refused = _call(w, "POST", "my/tasks/batch", {"items": [
        {"title": "Fine"}, {"title": "Never saved", **bad}]})
    assert refused.status_code == 422, refused.text
    assert _call(w, "GET", "tasks?scope=mine&page_size=100").json()["total"] == before


def test_r8_a_block_stays_next(w: Any) -> None:
    made = _call(w, "POST", "my/tasks", {
        "title": "Deep work", "disposition": "SOMEDAY",
        "scheduled_start": "2027-01-04T08:30:00+05:30", "scheduled_end": "2027-01-04T10:30:00+05:30"})
    assert made.json()["id"] in _listed(w, "NEXT")
