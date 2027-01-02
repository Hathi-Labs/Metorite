"""WS-39 EM-13d: the report section ``date_moves`` on a real database (task 7355).

Spec: ``project-docs/specs/projects_reports.md`` §6.12. The pure rules are in
``test_projects_report_date_moves.py``.

**R8.** The world of ``test_milestone_state_r8.py``: the real ``/projects`` router
as a NON-privileged role, with two organizations. ALICE makes each space. BOB is a
plain member, and a personal node hides work from him. EVE is in the other
organization.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<slot> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_report_date_moves_r8.py -v -rs

**The mutations (R7).** Commit first, and restore from HEAD. ``D`` is
``analytics_date_moves.py``.

* M1. ``D._moves``: no ``if r.seen`` -> ``test_each_reader_gets_their_own_look_back``.
* M2. ``D._rows``: ``seen`` is each row of the plan -> the same test.
* M3. ``D._AROUND_SQL``: no lower bound of ``created_at`` -> ``test_the_facts_beside_a_move``.
* M4. ``D.date_moves_body``: no ``made[i] <= last`` -> ``test_the_period_binds``.
* M5. ``D._AROUND_SQL``: no ``_HAS_CHILD_SQL`` -> ``test_the_facts_beside_a_move``.
* M6. ``D._AROUND_SQL``: no lower bound of ``completed_at`` -> the same test.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import analytics_date_moves as dm

from tests.unit import test_h3_rls_promotion_rehearsal as h3
from tests.unit.test_milestone_state_r8 import _make, _status, world  # noqa: F401
from tests.unit.test_projects_plan_apply_r8 import (
    _add,
    _exec,
    _node,
    _place,
    _session,
)
from tests.unit.test_projects_report_milestones_r8 import (  # noqa: F401
    _done,
    _iso,
    _only_alice,
    _patch,
    w,
)

_DB_GATE = h3._DB_GATE
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "report_date_moves.json"


async def _preview(call: Any, user: Any, project: str | None, **more: Any) -> Any:
    return await call(user, "POST", "/reports/preview", {
        **({"project_id": project} if project else {}),
        "config": {"sections": ["date_moves"], "weeks": 12, "skip_current_week": False, **more}})


async def _section(call: Any, user: Any, project: str | None, **more: Any) -> dict[str, Any]:
    got = await _preview(call, user, project, **more)
    assert got.status_code == 200, got.text
    assert list(got.json()["sections"]) == ["date_moves"]
    return got.json()["sections"]["date_moves"]


def _born(w: Any, task: str, days: int) -> None:  # noqa: F811
    """Say that *task* was made *days* before now."""
    _exec(w, "UPDATE pm_tasks SET created_at = now() - make_interval(days => :d)"
             " WHERE id = CAST(:t AS uuid)", t=task, d=days)


async def _move(call: Any, w: Any, user: Any, task: str, due: str | None, ago: int) -> None:  # noqa: F811
    """Move the date through the real route, *ago* days before now."""
    await _patch(call, user, task, due_at=due)
    _exec(w, "UPDATE pm_activities SET created_at = now() - make_interval(days => :d)"
             " WHERE id = (SELECT id FROM pm_activities WHERE task_id = CAST(:t AS uuid)"
             " AND type = 'field_change' ORDER BY created_at DESC, id DESC LIMIT 1)",
          t=task, d=ago)


@_DB_GATE
class TestTheLookBack:
    async def test_each_reader_gets_their_own_look_back(self, w):  # noqa: F811
        async with _session(w) as call:
            at = await _place(call, w)
            dark = await _node(call, w.alice, "Dark part", at.id)
            fit, _ = await _make(call, w, at, "Fit out", _iso(10), {"Paint": None})
            still, _ = await _make(call, w, at, "Lease", _iso(3), {"Sign": None})
            secret, _ = await _make(call, w, at, "Secret merger", _iso(-300), {"Call": None},
                                    project=dark)
            for task in (fit, still, secret):
                _born(w, task, 40)
            await _move(call, w, w.alice, secret, _iso(-200), 21)
            await _move(call, w, w.alice, fit, _iso(15), 20)
            await _move(call, w, w.bob, fit, _iso(31), 6)
            _only_alice(w, dark)

            alice, bob = await _section(call, w.alice, at.id), await _section(call, w.bob, at.id)
            his = (await _preview(call, w.bob, at.id)).text

            assert alice["answer"] == "“Secret merger” moved 100 days later, and 1 more milestone moved."
            assert alice["hidden"] == 0
            assert bob["answer"] == "“Fit out” moved 21 days later, and 1 more milestone moved."
            assert bob["summary"] == (
                "2 of 3 milestones moved in this period."
                " The count includes 1 milestone that you cannot see.")
            assert (bob["total"], bob["moved"], bob["hidden"]) == (3, 2, 1)
            assert [(m["title"], m["change"]) for m in bob["milestones"]] == [
                ("Fit out", "Moved 21 days later"), ("Lease", "Did not move")]
            row = bob["milestones"][0]
            assert (row["first_on"], row["due_on"]) == (_iso(10), _iso(31))
            assert [p["due"] for p in row["points"]] == [_iso(10), _iso(15), _iso(31), _iso(31)]
            assert row["points"][0]["on"] == _iso(-40)
            assert [(m["title"], m["text"]) for m in bob["moves"]["rows"]] == [
                ("Fit out", "moved 16 days later"), ("Fit out", "moved 5 days later")]
            assert bob["moves"]["total"] == 2
            for word in ("Secret", "Dark", secret, dark, _iso(-300), _iso(-200), _iso(-21)):
                assert word not in his, word

            # The fixture that the chat, the app and the email print has this form.
            drawn = json.loads(FIXTURE.read_text(encoding="utf-8"))["sections"]["date_moves"]
            assert set(drawn) == set(bob)
            assert {frozenset(m) for m in drawn["milestones"]} == {
                frozenset(m) for m in bob["milestones"]}
            assert {frozenset(m) for m in drawn["moves"]["rows"]} == {
                frozenset(m) for m in bob["moves"]["rows"]}

            # The other organization sees none of it.
            assert (await _preview(call, w.eve, at.id)).status_code == 404

    async def test_the_facts_beside_a_move(self, w):  # noqa: F811
        async with _session(w) as call:
            at = await _place(call, w)
            dark = await _node(call, w.alice, "Dark part", at.id)
            fit, ids = await _make(call, w, at, "Fit out", _iso(10), {
                "Old": None, "Older": None, "Left": None, "New": None, "Whole": None})
            part = await _add(call, w.alice, at.id, "Part", parent_task_id=ids["Whole"])
            unseen = await _add(call, w.alice, dark, "Unseen", parent_task_id=fit)
            for task, days in ((fit, 60), (ids["Old"], 50), (ids["Older"], 50), (ids["Left"], 50),
                               (ids["New"], 8), (ids["Whole"], 8), (part, 8), (unseen, 8)):
                _born(w, task, days)
            await _done(call, w, at.space, ids["Old"], ids["Older"])
            await _patch(call, w.alice, ids["Left"],
                         status_id=_status(w, at.space, "cancelled"))
            for task, days in ((ids["Old"], 7), (ids["Older"], 20), (ids["Left"], 7)):
                _exec(w, "UPDATE pm_tasks SET completed_at = now() - make_interval(days => :d)"
                         " WHERE id = CAST(:t AS uuid)", t=task, d=days)
            await _move(call, w, w.alice, fit, _iso(15), 30)
            await _move(call, w, w.alice, fit, _iso(18), 5)
            await _move(call, w, w.bob, fit, _iso(20), 5)
            _only_alice(w, dark)
            last, first = (await _section(call, w.bob, at.id))["moves"]["rows"]
            # "Whole" has a subtask, so it is not one more task. BOB cannot see
            # "Unseen", and it counts. "Older" was finished before that week, and
            # "Left" was stopped and not finished.
            assert last["around"] == "In the 7 days before: 3 tasks added, 1 finished."
            assert first["around"] == ""
            # Two people moved it on one day, so the row names none of them.
            assert last["text"] == "moved 5 days later"
            assert " by " in first["detail"] and " by " not in last["detail"]

    async def test_the_moves_have_a_limit(self, w, monkeypatch):  # noqa: F811
        monkeypatch.setattr(dm, "MAX_NAMED", 2)
        async with _session(w) as call:
            at = await _place(call, w)
            fit, _ = await _make(call, w, at, "Fit out", _iso(10), {"T": None})
            _born(w, fit, 60)
            for n, ago in enumerate((30, 20, 10)):
                await _move(call, w, w.alice, fit, _iso(15 + n), ago)
            moves = (await _section(call, w.alice, at.id))["moves"]
            assert (moves["total"], len(moves["rows"]), len(moves["lines"])) == (3, 2, 1)
            assert [m["on"] for m in moves["rows"]] == [_iso(-10), _iso(-20)]

    async def test_the_period_binds(self, w):  # noqa: F811
        """Last week alone: a move before it and one after it are not there, and a
        milestone that was made after it is not one that did not move."""
        async with _session(w) as call:
            at = await _place(call, w)
            fit, _ = await _make(call, w, at, "Fit out", _iso(10), {"T": None})
            await _make(call, w, at, "Brand new", _iso(9), {"T": None})
            _born(w, fit, 60)
            await _move(call, w, w.alice, fit, _iso(15), 30)
            await _move(call, w, w.alice, fit, _iso(20), 0)
            whole = await _section(call, w.alice, at.id)
            assert (whole["total"], whole["moves"]["total"]) == (2, 2)
            week = await _section(call, w.alice, at.id, weeks=1, skip_current_week=True)
            assert [(m["title"], m["due_on"]) for m in week["milestones"]] == [
                ("Fit out", _iso(15))]
            assert week["answer"] == "No milestone date moved in this period."
            assert week["moves"] == {"total": 0, "rows": [], "lines": []}

    async def test_no_plan_and_too_many_changes(self, w, monkeypatch):  # noqa: F811
        async with _session(w) as call:
            at = await _place(call, w)
            assert (await _section(call, w.alice, at.id))["answer"] == dm.NO_MILESTONE_LINE
            assert (await _section(call, w.alice, None))["answer"] == dm.NO_PROJECT_LINE
            fit, _ = await _make(call, w, at, "Fit out", _iso(10), {"T": None})
            _born(w, fit, 60)
            await _move(call, w, w.alice, fit, _iso(15), 30)
            await _move(call, w, w.alice, fit, _iso(20), 5)
            monkeypatch.setattr(dm, "MAX_CHANGES", 1)
            got = await _section(call, w.alice, at.id)
            assert got["milestones"] == []
            assert got["answer"] == "The report cannot show the moves of each milestone date."
            assert got["lines"] == [
                "The report does not show a milestone whose date changed more than 1 times."]


@_DB_GATE
class TestTheFlagOff:
    async def test_nothing_new_shows_and_a_saved_report_opens(self, w, monkeypatch):  # noqa: F811
        async with _session(w) as call:
            at = await _place(call, w)
            await _make(call, w, at, "Design", _iso(-5), {"T": None})
            config = {"sections": ["date_moves"], "template": "retrospective",
                      "weeks": 12, "skip_current_week": False}
            body = {"name": "Back", "project_id": at.id, "config": config}
            made = await call(w.alice, "POST", "/reports", body)
            assert made.status_code == 201, made.text
            path = f"/reports/{made.json()['id']}"
            on = await call(w.alice, "GET", f"{path}/render")
            assert list(on.json()["sections"]) == ["date_moves"]

            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
            assert (await _preview(call, w.alice, at.id)).status_code == 422
            assert (await call(w.alice, "POST", "/reports", body)).status_code == 422
            off = await call(w.alice, "GET", f"{path}/render")
            assert off.status_code == 200, off.text
            assert list(off.json()["sections"]) == ["finished", "outlook", "stuck", "conflicts"]
            kept = await call(w.alice, "PATCH", path, {"name": "Renamed"})
            assert kept.status_code == 200, kept.text
