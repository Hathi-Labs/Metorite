"""WS-39 EM-13a: the report section ``milestones`` on a real database (task 7352).

Spec: ``project-docs/specs/projects_reports.md`` §6.9. The pure rules are in
``test_projects_report_milestones.py``.

**R8.** The real ``/projects`` router on a promoted catalog of its own, as a
NON-privileged role, with two organizations. ALICE makes each space. BOB is a
plain member: a node of ALICE only and a closed space hide work from him. EVE
is in the other organization. The dates are relative to the real day, because
the state reads the clock of Python and the period reads the clock of Postgres.
Each move of a date goes through the real ``PATCH``.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<slot> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_report_milestones_r8.py -v -rs

**The mutations (R7).** Commit first, and restore from HEAD. ``A`` is
``analytics_milestones.py``, ``R`` is ``rollup.py``, ``P`` is ``plan_apply.py``.

* M1. ``P`` ``report_milestones``: ``title`` with no ``seen`` ->
  ``test_each_reader_gets_a_report_of_their_own``.
* M2. ``P`` ``report_milestones``: only seen milestones -> the same test.
* M3. ``R`` ``_OPEN_BEHIND_SQL``: ``title`` with no ``seen`` -> the same test.
* M4. ``R`` ``_OPEN_BEHIND_SQL``: each open task of a milestone at risk ->
  ``test_what_holds_it_up_is_what_the_state_counts``.
  M4b. The same clause with ``leaf AND is_after`` ->
  ``test_a_task_with_subtasks_holds_it_up_when_the_state_names_it``.
* M4c. ``R`` ``_OPEN_BEHIND_SQL``: ``cut`` with no ``place`` ->
  ``test_each_milestone_keeps_the_task_that_its_state_names``.
* M5. ``A`` ``_effort``: no ``seen`` -> the first test.
* M6. ``A`` ``stand_in``: always the plan ->
  ``test_a_project_with_no_milestone_keeps_the_report_of_before``.
* M7. ``reports.preview_report``: the default of ``known`` ->
  ``test_with_the_flag_off_each_reply_is_the_one_of_before``.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import analytics_milestones, rollup
from gateway.routes.projects import reports as rep

from tests.unit import test_h3_rls_promotion_rehearsal as h3
from tests.unit import test_milestone_state_r8 as em6
from tests.unit.test_milestone_state_r8 import _make, _put, _status, world  # noqa: F401
from tests.unit.test_projects_plan_apply_r8 import _add, _exec, _node, _place, _session

_DB_GATE = h3._DB_GATE
CLASSIC = ["finished", "outlook", "stuck", "conflicts"]


@pytest.fixture
def w(world, monkeypatch):  # noqa: F811
    settings = get_settings()
    monkeypatch.setattr(settings, "projects_plan_view_orgs", "*")
    monkeypatch.setattr(settings, "epic_contract_orgs", "*")
    monkeypatch.setattr(settings, "projects_goals_orgs", "*")
    monkeypatch.setattr(settings, "project_members_orgs", "")

    async def quiet(kind: str, payload: dict[str, Any]) -> None:
        return None

    monkeypatch.setattr(em6.plan_apply, "emit", quiet)
    return world


def _off(days: int) -> date:
    return datetime.now(UTC).date() + timedelta(days=days)


def _iso(days: int) -> str:
    return _off(days).isoformat()


async def _patch(call: Any, user: Any, task: str, **values: Any) -> None:
    got = await call(user, "PATCH", f"/tasks/{task}", values)
    assert got.status_code == 200, got.text


async def _done(call: Any, w: Any, space: str, *tasks: str) -> None:
    """Finish *tasks* through the real status move."""
    for task in tasks:
        await _patch(call, w.alice, task, status_id=_status(w, space, "done"))


async def _preview(call: Any, user: Any, project: str | None, sections: list[str] | None = None,
                   template: str | None = "project_status", **more: Any) -> Any:
    return await call(user, "POST", "/reports/preview", {
        **({"project_id": project} if project else {}),
        "config": {"sections": sections or ["milestones"], "weeks": 1, "skip_current_week": False,
                   **({"template": template} if template else {}), **more}})


async def _section(call: Any, user: Any, project: str | None, **more: Any) -> dict[str, Any]:
    got = await _preview(call, user, project, **more)
    assert got.status_code == 200, got.text
    assert list(got.json()["sections"]) == ["milestones"]
    return got.json()["sections"]["milestones"]


def _finished(w: Any, task: str, days: int) -> None:
    """Say that *task* was finished *days* before now."""
    _exec(w, "UPDATE pm_tasks SET completed_at = now() - make_interval(days => :d)"
             " WHERE id = CAST(:t AS uuid)", t=task, d=days)


def _only_alice(w: Any, project: str) -> None:
    """Hide *project* from each member but ALICE. A grant above it gives BOB
    the parent, so only a personal node can hide a part of the subtree here.
    (A sealed node hides it from ALICE too.)"""
    _exec(w, "UPDATE pm_projects SET personal_owner = :e WHERE id = CAST(:p AS uuid)",
          p=project, e=w.alice.email)


@_DB_GATE
class TestTheReport:
    async def test_each_reader_gets_a_report_of_their_own(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            dark = await _node(call, w.alice, "Secret part", at.id)
            lease, ids = await _make(call, w, at, "Lease signed", _iso(5), {"Sign": None})
            await _done(call, w, at.space, ids["Sign"], lease)
            _m, ids = await _make(call, w, at, "Design", _iso(-12), {
                "Approve the plan": _iso(-13), "Secret audit": _iso(-200)})
            put = await call(w.alice, "PUT", f"/tasks/{ids['Approve the plan']}/assignees",
                             {"assignees": [w.bob.email]})
            assert put.status_code == 200, put.text
            audit = ids["Secret audit"]
            fit, ids = await _make(call, w, at, "Fit out", _iso(10), {
                "Install the counter": _iso(25), "Order the wood": _iso(12), "Paint": None})
            await _patch(call, w.alice, fit, due_at=_iso(15))
            await _patch(call, w.alice, fit, due_at=_iso(20))
            await _done(call, w, at.space, ids["Paint"])
            opens, _ = await _make(call, w, at, "Opening", _iso(33), {"Invite": None})
            await _patch(call, w.bob, opens, due_at=_iso(40))
            merger, hidden = await _make(call, w, at, "Secret merger", _iso(-301), {
                "Secret deal": None, "Secret memo": None}, project=dark)
            await _patch(call, w.alice, merger, due_at=_iso(-300))
            await _done(call, w, at.space, hidden["Secret memo"])
            loose = await _add(call, w.alice, at.id, "Loose end")
            await _done(call, w, at.space, loose)
            # One task of a milestone that BOB sees is in a space that he cannot open.
            closed = await _place(call, w, closed=True)
            _put(w, audit, project_id=closed.id, root_project_id=closed.space)
            _only_alice(w, dark)

            made = await call(w.alice, "POST", "/reports", {
                "name": "Status", "project_id": at.id,
                "config": {"template": "project_status", "sections": ["milestones"],
                           "weeks": 1, "skip_current_week": False}})
            assert made.status_code == 201, made.text
            path = f"/reports/{made.json()['id']}/render"
            # The raw rows of the database, before Python drops the hidden ones.
            raw: list[tuple[str, Any]] = []

            def spy(module: Any, name: str) -> None:
                real = getattr(module, name)

                async def kept(*args: Any, **kwargs: Any) -> Any:
                    rows = await real(*args, **kwargs)
                    raw.extend((name, r) for r in rows if not r.seen)
                    return rows

                monkeypatch.setattr(module, name, kept)

            spy(analytics_milestones, "report_milestones")
            spy(rollup, "open_behind")
            # One render for each recipient: the same saved report, two readers.
            mine, his = [(await call(u, "GET", path)) for u in (w.alice, w.bob)]
            assert (mine.status_code, his.status_code) == (200, 200), his.text
            alice, bob = (r.json()["sections"]["milestones"] for r in (mine, his))
            # The query itself sends no name, number, date or project.
            assert {n for n, _ in raw} == {"report_milestones", "open_behind"}
            for name, row in raw:
                assert (row.title, row.task_number, row.due_at, row.project_id) == (
                    None, None, None, None), name

            assert alice["answer"] == ("“Secret merger” is 300 days late, and 1 more milestone is"
                                       " late. “Fit out” is at risk.")
            assert bob["answer"] == ("“Design” is 12 days late, and 1 more milestone is late."
                                     " “Fit out” is at risk.")
            assert (alice["total"], alice["met"], alice["hidden"]) == (5, 1, 0)
            assert (bob["total"], bob["met"], bob["hidden"]) == (5, 1, 1)
            assert bob["summary"].startswith(
                "1 of 5 milestones is met. The last one that you can see, “Opening”, moved from ")
            assert bob["summary"].endswith(" The count includes 1 milestone that you cannot see.")
            assert alice["summary"].count("The last one, “Opening”, moved from ") == 1

            # The plan. The ghost is the first date.
            lanes = {m["title"]: m for m in bob["milestones"]}
            assert list(lanes) == ["Design", "Lease signed", "Fit out", "Opening"]
            assert (lanes["Fit out"]["due_on"], lanes["Fit out"]["first_on"]) == (
                _iso(20), _iso(10))
            assert lanes["Design"]["first_on"] is None
            assert lanes["Design"]["state"] == {"code": "late", "word": "Late"}
            assert lanes["Design"]["progress"] == "0 of 1 task done and 1 that you cannot see"
            assert bob["lines"] == ["1 milestone is not shown, because you cannot see it."]

            # What holds it up. The two tasks that BOB cannot see are a number.
            top = bob["holds_up"]["rows"][0]
            assert (top["title"], top["milestone"], top["owner"], top["note"], top["tone"]) == (
                "Approve the plan", "Design", "Bob", "13 days late", "late")
            assert [r["title"] for r in bob["holds_up"]["rows"]] == [
                "Approve the plan", "Install the counter"]
            assert bob["holds_up"]["rows"][1]["tone"] == "after"
            assert (bob["holds_up"]["total"], bob["holds_up"]["hidden"]) == (2, 2)
            assert (alice["holds_up"]["total"], alice["holds_up"]["hidden"]) == (4, 0)

            # What changed: one met, two moved, and the hidden one is a number.
            assert [(c["title"], c["text"]) for c in bob["changed"]["rows"]] == [
                ("Lease signed", "was met"), ("Fit out", "moved 10 days later"),
                ("Opening", "moved 7 days later")]
            assert bob["changed"]["rows"][0]["detail"].endswith(", 5 days early")
            assert bob["changed"]["rows"][1]["detail"].startswith("In 2 steps on ")
            assert (bob["changed"]["hidden"], alice["changed"]["hidden"]) == (1, 0)
            assert len(alice["changed"]["rows"]) == 4

            # Where the effort went.
            assert [(r["kind"], r["title"], r["count"]) for r in bob["effort"]["rows"]] == [
                ("milestone", "Fit out", 1), ("milestone", "Lease signed", 1),
                ("none", "No milestone", 1)]
            assert (bob["effort"]["total"], bob["effort"]["hidden"]) == (3, 1)
            assert (alice["effort"]["total"], alice["effort"]["hidden"]) == (4, 0)
            assert bob["effort"]["line"] == "1 of the 3 finished tasks belongs to no milestone."

            # Nothing of the hidden work is anywhere in his reply.
            whole = his.text
            for secret in ("Secret", merger, dark, audit, closed.id, *hidden.values(),
                           _iso(-300), _iso(-301), _iso(-200)):
                assert secret not in whole, secret
            assert "Secret merger" in mine.text

            # The other organization has no way in.
            assert (await call(w.eve, "GET", path)).status_code == 404
            assert (await _preview(call, w.eve, at.id)).status_code == 404

    async def test_what_holds_it_up_is_what_the_state_counts(self, w):
        """A task before the date of a milestone at risk does not hold it up."""
        async with _session(w) as call:
            at = await _place(call, w)
            _m, ids = await _make(call, w, at, "Late one", _iso(-3), {
                "No day": None, "Later": _iso(9), "Parent": _iso(-1), "Done": "done"})
            await _add(call, w.alice, at.id, "Leaf", parent_task_id=ids["Parent"], due_at=_iso(-2))
            await _make(call, w, at, "Risky", _iso(6), {"Before": _iso(5), "After": _iso(8)})
            await _make(call, w, at, "Fine", _iso(30), {"Quiet": None})
            got = (await _section(call, w.alice, at.id))["holds_up"]
            assert [(r["title"], r["milestone"], r["tone"], r["owner"]) for r in got["rows"]] == [
                ("Leaf", "Late one", "late", "No owner yet"),
                ("Later", "Late one", "after", "No owner yet"),
                ("No day", "Late one", "none", "No owner yet"),
                ("After", "Risky", "after", "No owner yet")]
            assert got["rows"][0]["note"] == "2 days late"
            assert got["rows"][2]["note"] == "No date"

    async def test_a_task_with_subtasks_holds_it_up_when_the_state_names_it(self, w):
        """Task 7426. At risk also counts the date of an open parent. Late does not."""
        async with _session(w) as call:
            at = await _place(call, w)
            risky, ids = await _make(call, w, at, "Risky", _iso(6), {"Parent": _iso(9)})
            leaf = await _add(call, w.alice, at.id, "Leaf", parent_task_id=ids["Parent"],
                              due_at=_iso(4))
            _m, ids_late = await _make(call, w, at, "Late one", _iso(-3), {"Above": _iso(9)})
            await _add(call, w.alice, at.id, "Below", parent_task_id=ids_late["Above"],
                       due_at=_iso(-4))

            async def seen() -> tuple[str, list[tuple[str, str]]]:
                got = await _section(call, w.alice, at.id)
                state = {m["id"]: m["state"]["code"] for m in got["milestones"]}[risky]
                return state, [(r["title"], r["milestone"]) for r in got["holds_up"]["rows"]]

            assert await seen() == ("at_risk", [("Below", "Late one"), ("Parent", "Risky")])
            # The state names the parent, and the report lists the same task.
            plan = (await call(w.alice, "GET", f"/nodes/{at.id}/plan")).json()["milestones"]
            line = next(m["state"]["line"] for m in plan if m["id"] == risky)
            assert line.startswith("Parent is due on ")
            # Both dates are after: the state counts two, and the report lists two.
            await _patch(call, w.alice, leaf, due_at=_iso(8))
            assert await seen() == (
                "at_risk", [("Below", "Late one"), ("Leaf", "Risky"), ("Parent", "Risky")])
            # A closed parent holds nothing up.
            _put(w, ids["Parent"], status_id=_status(w, at.space, "done"))
            assert await seen() == ("at_risk", [("Below", "Late one"), ("Leaf", "Risky")])
            await _patch(call, w.alice, leaf, due_at=_iso(4))
            assert await seen() == ("on_track", [("Below", "Late one")])

    async def test_each_milestone_keeps_the_task_that_its_state_names(self, w):
        """The list stops at 20. The state line names the LAST date."""
        async with _session(w) as call:
            at = await _place(call, w)
            risky, _ = await _make(call, w, at, "Risky", _iso(6), {
                **{f"Early {i:02d}": _iso(8) for i in range(21)}, "The last one": _iso(40)})
            got = (await _section(call, w.alice, at.id))["holds_up"]
            titles = [r["title"] for r in got["rows"]]
            plan = (await call(w.alice, "GET", f"/nodes/{at.id}/plan")).json()["milestones"]
            assert next(m["state"]["line"] for m in plan if m["id"] == risky).startswith(
                "The last one is due on ")
            # The others fill the list, in the order of the display.
            assert titles == [*(f"Early {i:02d}" for i in range(19)), "The last one"]
            assert (got["total"], got["lines"]) == (22, ["And 2 tasks more."])

            # Twenty late tasks do not push the one at risk out of the list.
            await _make(call, w, at, "Late one", _iso(-3), {f"L{i:02d}": None for i in range(20)})
            got = (await _section(call, w.alice, at.id))["holds_up"]
            assert [(r["title"], r["milestone"]) for r in got["rows"]] == [
                *((f"L{i:02d}", "Late one") for i in range(19)), ("The last one", "Risky")]
            assert got["lines"] == ["And 22 tasks more."]

    async def test_more_milestones_than_rows_go_in_the_order_of_the_plan(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            for i in range(21):
                # The date of the task runs against the date of the milestone.
                await _make(call, w, at, f"M{i:02d}", _iso(i - 40), {
                    f"T{i:02d}": _iso(-50 - i), f"U{i:02d}": _iso(-20)})
            await _make(call, w, at, "Risky", _iso(6), {"After": _iso(9)})
            got = (await _section(call, w.alice, at.id))["holds_up"]
            assert sorted(r["milestone"] for r in got["rows"]) == [f"M{i:02d}" for i in range(20)]
            assert {r["title"][0] for r in got["rows"]} == {"T"}
            assert got["lines"] == ["And 23 tasks more."]

    async def test_a_milestone_that_its_tasks_met_is_in_what_changed(self, w):
        """The answer says that it is met, so "What changed" says it too."""
        async with _session(w) as call:
            at = await _place(call, w)
            _m, ids = await _make(call, w, at, "By tasks", _iso(5), {"a": None, "b": None})
            await _done(call, w, at.space, ids["a"])
            first = await _section(call, w.alice, at.id)
            assert (first["changed"]["rows"], first["changed"]["lines"]) == (
                [], ["No milestone was met or moved in this period."])
            await _done(call, w, at.space, ids["b"])
            got = await _section(call, w.alice, at.id)
            assert got["answer"] == "“By tasks” is met."
            assert [(c["title"], c["text"], c["kind"]) for c in got["changed"]["rows"]] == [
                ("By tasks", "was met", "met")]
            assert got["changed"]["rows"][0]["detail"].endswith(", 5 days early")
            assert got["changed"]["lines"] == []

            # The last closed task is hidden from BOB: he reads no date.
            closed = await _place(call, w, closed=True)
            _put(w, ids["b"], project_id=closed.id, root_project_id=closed.space)
            _finished(w, ids["a"], 1)
            his = await _section(call, w.bob, at.id)
            assert his["answer"] == "“By tasks” is met."
            assert [(c["text"], c["detail"]) for c in his["changed"]["rows"]] == [("was met", "")]

            # A milestone that the reader cannot see is only a count.
            dark = await _node(call, w.alice, "Dark", at.id)
            _s, more = await _make(call, w, at, "Secret", _iso(9), {"c": None}, project=dark)
            await _done(call, w, at.space, more["c"])
            _only_alice(w, dark)
            his = await _preview(call, w.bob, at.id)
            assert his.json()["sections"]["milestones"]["changed"]["hidden"] == 1
            assert "Secret" not in his.text

            # Met before the period: no row, and the line says which period.
            for task in (ids["a"], ids["b"], more["c"]):
                _finished(w, task, 30)
            old = await _section(call, w.alice, at.id)
            assert old["answer"] == "All 2 milestones are met."
            assert old["changed"] == {"rows": [], "hidden": 0, "lines": [
                "No milestone was met or moved in this period."]}

    async def test_a_hidden_milestone_gives_no_hint_of_its_date(self, w):
        """The note of the shared fixture: "Due 28 Jan", and never "after"."""
        async with _session(w) as call:
            at = await _place(call, w)
            await _make(call, w, at, "Open one", _iso(30), {"x": None})
            dark = await _node(call, w.alice, "Dark", at.id)
            _m, ids = await _make(call, w, at, "Secret", _iso(5), {"Seen": _iso(9)}, project=dark)
            _put(w, ids["Seen"], project_id=at.id)
            _only_alice(w, dark)
            for user, tail, tone in ((w.alice, ", after the milestone", "after"), (w.bob, "", "none")):
                row = (await _section(call, user, at.id))["holds_up"]["rows"][0]
                assert (row["title"], row["tone"]) == ("Seen", tone)
                assert row["note"] == (
                    f"Due {analytics_milestones.day_words(_off(9), _off(0))}{tail}")

    async def test_a_task_under_a_dropped_milestone_has_no_milestone(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            gone, ids = await _make(call, w, at, "Dropped", _iso(5), {"a": None})
            _k, kept = await _make(call, w, at, "Kept", _iso(5), {"b": None, "c": None})
            await _done(call, w, at.space, ids["a"], kept["b"])
            _put(w, gone, status_id=_status(w, at.space, "cancelled"))
            got = (await _section(call, w.alice, at.id))["effort"]
            assert [(r["kind"], r["title"], r["count"]) for r in got["rows"]] == [
                ("milestone", "Kept", 1), ("none", "No milestone", 1)]
            assert got["line"] == "1 of the 2 finished tasks belongs to no milestone."

    async def test_a_limit_says_so_and_gives_no_wrong_number(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            busy, ids = await _make(call, w, at, "Busy", _iso(5), {"a": None, "b": None, "c": None})
            for day in (6, 7):
                await _patch(call, w.alice, busy, due_at=_iso(day))
            await _done(call, w, at.space, ids["a"], ids["b"])
            # At the limit, each part is whole.
            monkeypatch.setattr(analytics_milestones, "MAX_CHANGES", 2)
            monkeypatch.setattr(analytics_milestones, "MAX_EFFORT", 2)
            got = await _section(call, w.alice, at.id)
            assert got["changed"]["rows"][0]["text"] == "moved 2 days later"
            assert got["milestones"][0]["first_on"] == _iso(5)
            assert [r["count"] for r in got["effort"]["rows"]] == [2]
            # One over it: the total stays exact, and nothing is half counted.
            monkeypatch.setattr(analytics_milestones, "MAX_CHANGES", 1)
            monkeypatch.setattr(analytics_milestones, "MAX_EFFORT", 1)
            got = await _section(call, w.alice, at.id)
            assert got["changed"] == {"rows": [], "hidden": 0, "lines": [
                "The report does not show the moves of a date that changed more than 1 times."]}
            assert got["milestones"][0]["first_on"] is None
            assert (got["effort"]["total"], got["effort"]["rows"]) == (2, [])
            assert got["effort"]["line"] == (
                "2 tasks were finished. That is too many to sort by milestone here."
                " Choose a shorter period.")

            # A hidden milestone over the limit gives no number. BOB reads the
            # line, and never that nothing moved. His total says whose it is.
            dark = await _node(call, w.alice, "Dark", at.id)
            secret, more = await _make(call, w, at, "Secret", _iso(9), {"s": None}, project=dark)
            for day in (10, 11):
                await _patch(call, w.alice, secret, due_at=_iso(day))
            await _done(call, w, at.space, more["s"])
            _only_alice(w, dark)
            monkeypatch.setattr(analytics_milestones, "MAX_CHANGES", 1)
            his = await _section(call, w.bob, at.id)
            assert his["changed"]["lines"] == [
                "1 milestone that you cannot see also changed.",
                "The report does not show the moves of a date that changed more than 1 times."]
            assert his["effort"]["line"].startswith("2 tasks that you can see were finished. ")
            assert his["effort"]["lines"] == [
                "1 more finished task that you cannot see is not in these counts."]

    async def test_the_subtree_setting_of_the_report_binds(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            sub = await _node(call, w.alice, "Part", at.id)
            await _make(call, w, at, "Here", _iso(5), {"a": None})
            await _make(call, w, at, "Below", _iso(3), {"b": None}, project=sub)
            assert [m["title"] for m in (await _section(call, w.alice, at.id))["milestones"]] == [
                "Below", "Here"]
            one = await _section(call, w.alice, at.id, include_subtree=False)
            assert [m["title"] for m in one["milestones"]] == ["Here"]
            assert one["answer"].startswith("The next milestone, “Here”, is on track for ")

    async def test_a_dropped_milestone_is_not_in_the_plan(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            m, _ = await _make(call, w, at, "Dropped", _iso(-5), {"a": None})
            await _make(call, w, at, "Kept", _iso(5), {"b": None})
            _put(w, m, status_id=_status(w, at.space, "cancelled"))
            got = await _section(call, w.alice, at.id)
            assert (got["total"], [x["title"] for x in got["milestones"]]) == (1, ["Kept"])


@_DB_GATE
class TestTheReportOfBefore:
    async def test_a_project_with_no_milestone_keeps_the_report_of_before(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            task = await _add(call, w.alice, at.id, "Plain", due_at=_iso(-2))
            await _done(call, w, at.space, await _add(call, w.alice, at.id, "Done one"))
            assert task
            for project in (at.id, None):
                plan = await _preview(call, w.alice, project)
                before = await _preview(call, w.alice, project, sections=CLASSIC)
                assert plan.status_code == before.status_code == 200, plan.text
                assert list(plan.json()["sections"]) == CLASSIC
                for body in (plan.json(), before.json()):
                    assert body.pop("report")
                assert _still(plan.json()["sections"]) == _still(before.json()["sections"])
            # Another report says why the part is empty.
            one = await _section(call, w.alice, at.id, template=None)
            assert (one["answer"], one["milestones"]) == ("This project has no milestone yet.", [])
            none = await _section(call, w.alice, None, template=None)
            assert none["answer"] == (
                "Milestones belong to one project. Choose a project for this report.")

    async def test_with_the_flag_off_each_reply_is_the_one_of_before(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            await _make(call, w, at, "Late one", _iso(-3), {"a": None})
            config = {"template": "project_status", "sections": ["milestones"], "weeks": 1,
                      "skip_current_week": False}
            saved = await call(w.alice, "POST", "/reports", {
                "name": "Plan", "project_id": at.id, "config": config})
            assert saved.status_code == 201, saved.text
            rid = saved.json()["id"]
            old = await _preview(call, w.alice, at.id, sections=CLASSIC)

            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", str(w.org_b))
            now = await _preview(call, w.alice, at.id, sections=CLASSIC)
            assert _still(now.json()["sections"]) == _still(old.json()["sections"])
            refused = (
                "Unknown report section(s): milestones. Known sections: finished, throughput,"
                " outlook, load, capacity, pulse, stuck, waiting, agent_runs, quality, hygiene,"
                " conflicts, rebalance.")
            for got in (
                await _preview(call, w.alice, at.id),
                await call(w.alice, "POST", "/reports", {
                    "name": "x", "project_id": at.id, "config": config}),
            ):
                assert (got.status_code, got.json()["detail"]) == (422, refused)
            shelf = await call(w.alice, "GET", "/reports/templates")
            # EM-13b, EM-13d, EM-13e. These three wait for the flag. Each other card is as before.
            waits = ("portfolio_health", "retrospective", "stakeholder_update")
            cards = {t["key"]: t for t in shelf.json()["templates"]}
            assert list(cards) == list(rep.TEMPLATES)
            assert [cards.pop(k)["available"] for k in waits] == [False] * 3
            assert cards == {k: v for k, v in rep.TEMPLATES.items() if k not in waits}
            # The report that was saved while the flag was on still opens, and
            # it reads as the status report of before. Its name can change.
            kept = await call(w.alice, "GET", f"/reports/{rid}/render")
            assert kept.status_code == 200, kept.text
            assert _still(kept.json()["sections"]) == _still(old.json()["sections"])
            again = await call(w.alice, "PATCH", f"/reports/{rid}", {"name": "P", "config": config})
            assert again.status_code == 200, again.text
            # The preview of its edit draws the same report. A new one stays refused.
            ask = {"project_id": at.id, "config": config, "report_id": rid}
            edit = await call(w.alice, "POST", "/reports/preview", ask)
            assert edit.status_code == 200, edit.text
            assert _still(edit.json()["sections"]) == _still(old.json()["sections"])
            for bad in ("abc", "urn:uuid:" + rid, rid + "\n"):
                got = await call(w.alice, "POST", "/reports/preview", {**ask, "report_id": bad})
                assert (got.status_code, got.json()["detail"]) == (404, "Report not found"), bad
            for user, code in ((w.bob, 403), (w.eve, 404)):
                got = await call(user, "POST", "/reports/preview", ask)
                assert got.status_code == code, got.text
            # A report with this section only never opens empty.
            bare = {**config}
            del bare["template"]
            again = await call(w.alice, "PATCH", f"/reports/{rid}", {"config": bare})
            assert again.status_code == 200, again.text
            kept = await call(w.alice, "GET", f"/reports/{rid}/render")
            assert list(kept.json()["sections"]) == CLASSIC
            assert rid in [r["id"] for r in (await call(w.alice, "GET", "/reports")).json()["reports"]]

    async def test_a_saved_status_report_never_changes_by_itself(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            await _make(call, w, at, "Late one", _iso(-3), {"a": None})
            saved = await call(w.alice, "POST", "/reports", {
                "name": "Old", "project_id": at.id, "config": {
                    "template": "project_status", "sections": CLASSIC, "weeks": 1,
                    "skip_current_week": False}})
            got = await call(w.alice, "GET", f"/reports/{saved.json()['id']}/render")
            assert list(got.json()["sections"]) == CLASSIC


def _still(sections: dict[str, Any]) -> str:
    """The sections as text. Two renders a moment apart differ in no figure."""
    return json.dumps(sections, sort_keys=True)
