"""WS-39 EM-13b: the report section ``all_projects`` on a real database (task 7353).

Spec: ``project-docs/specs/projects_reports.md`` §6.10. The pure rules are in
``test_projects_report_all_projects.py``.

**R8.** The world of ``test_milestone_state_r8.py``: the real ``/projects`` router
as a NON-privileged role, with two organizations. ALICE makes each space. BOB is a
plain member, and a closed space or a personal node hides work from him. EVE is in
the other organization.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<slot> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_report_all_projects_r8.py -v -rs

**The mutations (R7).** Commit first, and restore from HEAD. ``L`` is the
``_LANES_SQL`` of ``analytics_all_projects.py``.

* M1. ``L``: no ``n.seen`` in the last WHERE -> ``test_each_reader_gets_their_own_picture``.
* M2. ``L``: no ``NOT w.off`` -> ``test_a_finished_project_has_no_lane``.
* M3. ``L``: ``AND n.seen`` out of ``loose`` -> ``test_a_visible_part_of_a_hidden_project``.
* M4. ``L``: the lane is always ``w.lane`` -> ``test_the_scope_of_the_report_binds``.
* M5. ``L``: no ``n.personal_owner IS NULL`` -> ``test_a_personal_tree_has_no_lane``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import analytics_all_projects as ap

from tests.unit import test_h3_rls_promotion_rehearsal as h3
from tests.unit.test_milestone_state_r8 import _make, world  # noqa: F401
from tests.unit.test_projects_plan_apply_r8 import _exec, _node, _place, _session
from tests.unit.test_projects_report_milestones_r8 import _done, _iso, _only_alice, w  # noqa: F401

_DB_GATE = h3._DB_GATE
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "report_all_projects.json"


@pytest.fixture(autouse=True)
def _only_this_test(request: Any) -> None:
    """The world serves the whole file, and this report reads a whole organization.
    So the projects of an earlier test go to the archive first."""
    if "w" in request.fixturenames:
        world_ = request.getfixturevalue("w")
        _exec(world_, "UPDATE pm_projects SET archived_at = now() WHERE archived_at IS NULL")


async def _preview(call: Any, user: Any, project: str | None = None, **more: Any) -> Any:
    return await call(user, "POST", "/reports/preview", {
        **({"project_id": project} if project else {}),
        "config": {"sections": ["all_projects"], "weeks": 1, "skip_current_week": False, **more}})


async def _section(call: Any, user: Any, project: str | None = None, **more: Any) -> dict[str, Any]:
    got = await _preview(call, user, project, **more)
    assert got.status_code == 200, got.text
    assert list(got.json()["sections"]) == ["all_projects"]
    return got.json()["sections"]["all_projects"]


def _name(w: Any, project: str, name: str) -> None:  # noqa: F811
    _exec(w, "UPDATE pm_projects SET name = :n WHERE id = CAST(:p AS uuid)", p=project, n=name)


def _set(w: Any, project: str, status: str) -> None:  # noqa: F811
    _exec(w, "UPDATE pm_projects SET status = :s WHERE id = CAST(:p AS uuid)", p=project, s=status)


@_DB_GATE
class TestThePicture:
    async def test_each_reader_gets_their_own_picture(self, w):  # noqa: F811
        async with _session(w) as call:
            shop, web, secret = await _place(call, w), await _place(call, w), await _place(
                call, w, closed=True)
            bare = await _node(call, w.alice, "No plan yet", web.space)
            part = await _node(call, w.alice, "Shop part", shop.id)
            dark = await _node(call, w.alice, "Dark part", shop.id)
            for node, name in ((shop.id, "Shop"), (web.id, "Web"), (secret.id, "Secret deal")):
                _name(w, node, name)
            met, ids = await _make(call, w, shop, "Lease", _iso(3), {"Sign": None})
            await _done(call, w, shop.space, ids["Sign"], met)
            await _make(call, w, shop, "Design", _iso(-12), {"Draw": None}, project=part)
            hidden, _ = await _make(
                call, w, shop, "Secret merger", _iso(-300), {"Call": None}, project=dark)
            await _make(call, w, web, "Launch", _iso(10), {"Copy": _iso(25)})
            far, _ = await _make(call, w, secret, "Secret close", _iso(-50), {"Pay": None})
            _only_alice(w, dark)

            alice, bob = await _section(call, w.alice), await _section(call, w.bob)
            his = (await _preview(call, w.bob)).text

            assert [p["name"] for p in alice["projects"]] == ["Shop", "Secret deal", "Web"]
            assert alice["answer"] == (
                "“Shop” has a milestone that is 300 days late, and 1 more project has a late one."
                " “Web” has a milestone at risk.")
            # BOB: the closed project is not there, and no count names it.
            assert [p["name"] for p in bob["projects"]] == ["Shop", "Web"]
            assert bob["total"] == 2
            assert bob["answer"] == (
                "“Shop” has a milestone that is 12 days late. “Web” has a milestone at risk.")
            lane = bob["projects"][0]
            # The subproject is in the lane. The hidden milestone moves the count.
            assert [m["title"] for m in lane["milestones"]] == ["Design", "Lease"]
            assert (lane["met"], lane["total"]) == (1, 3)
            assert lane["progress"] == "1 of 3 milestones met, with 1 that you cannot see"
            assert bob["summary"].startswith(
                "2 projects have milestones, and 1 of 4 milestones is met."
                " The count includes 1 milestone that you cannot see. 1 project has no")
            for word in ("Secret", "Dark", hidden, far, dark, secret.id, _iso(-300), _iso(-50), bare):
                assert word not in his, word

            # The fixture that the chat, the app and the email print has this form.
            drawn = json.loads(FIXTURE.read_text(encoding="utf-8"))["sections"]["all_projects"]
            assert set(drawn) == set(bob)
            assert {frozenset(p) for p in drawn["projects"]} == {frozenset(lane)}
            assert {frozenset(m) for p in drawn["projects"] for m in p["milestones"]} == {
                frozenset(m) for m in lane["milestones"]}

            # The lane says what the Project status report of the project says.
            status = await call(w.bob, "POST", "/reports/preview", {
                "project_id": shop.id, "config": {"sections": ["milestones"]}})
            assert status.json()["sections"]["milestones"]["answer"] == lane["answer"]

            # The other organization sees none of it.
            eve = await _section(call, w.eve)
            assert (eve["total"], eve["projects"], eve["answer"]) == (0, [], ap.NONE_LINE)
            assert (await _preview(call, w.eve, shop.id)).status_code == 404

    async def test_a_finished_project_has_no_lane(self, w):  # noqa: F811
        async with _session(w) as call:
            at, paused = await _place(call, w), await _place(call, w)
            await _make(call, w, at, "Old", _iso(-9), {"T": None})
            await _make(call, w, paused, "Waits", _iso(-2), {"T": None})
            _set(w, paused.id, "on_hold")
            assert (await _section(call, w.alice))["total"] == 2
            for state in ("done", "stopped"):
                _set(w, at.id, state)
                got = await _section(call, w.alice)
                # A paused project still counts (D-PM-32).
                assert [p["id"] for p in got["projects"]] == [paused.id]
                # A finished project is not one with no milestone either.
                assert "no milestone yet" not in got["summary"]
            _set(w, at.id, "active")
            _exec(w, "UPDATE pm_projects SET archived_at = now() WHERE id = CAST(:p AS uuid)",
                  p=at.space)
            assert [p["id"] for p in (await _section(call, w.alice))["projects"]] == [paused.id]

    async def test_a_visible_part_of_a_hidden_project(self, w):  # noqa: F811
        """BOB has a grant on the subproject only. It is his lane, by its own name."""
        async with _session(w) as call:
            at = await _place(call, w, closed=True)
            part = await _node(call, w.alice, "Part of Bob", at.id)
            await _make(call, w, at, "Secret top", _iso(-5), {"T": None})
            await _make(call, w, at, "His", _iso(-2), {"T": None}, project=part)
            _exec(w, "INSERT INTO pm_project_grants (organization_id, project_id, subject,"
                     " created_by) VALUES (:o, :p, :e, :a)",
                  o=w.bob.organization_id, p=part, e=w.bob.email, a=w.alice.email)
            bob = await _section(call, w.bob)
            assert [(p["name"], p["total"]) for p in bob["projects"]] == [("Part of Bob", 1)]
            alice = await _section(call, w.alice)
            assert [(p["id"], p["total"]) for p in alice["projects"]] == [(at.id, 2)]

    async def test_a_personal_tree_has_no_lane(self, w):  # noqa: F811
        """Also not for its owner: this is the picture of the company."""
        async with _session(w) as call:
            at, own = await _place(call, w), await _place(call, w)
            await _make(call, w, at, "Ours", _iso(5), {"T": None})
            await _make(call, w, own, "Mine", _iso(-5), {"T": None})
            assert (await _section(call, w.alice))["total"] == 2
            _only_alice(w, own.space)
            _only_alice(w, own.id)
            got = await _section(call, w.alice)
            assert [p["id"] for p in got["projects"]] == [at.id]
            assert "no milestone yet" not in got["summary"]

    async def test_the_scope_of_the_report_binds(self, w):  # noqa: F811
        async with _session(w) as call:
            at, other = await _place(call, w), await _place(call, w)
            part = await _node(call, w.alice, "Part", at.id)
            await _make(call, w, at, "Top", _iso(5), {"T": None})
            await _make(call, w, at, "Below", _iso(6), {"T": None}, project=part)
            await _make(call, w, other, "Else", _iso(7), {"T": None})

            async def lanes(node: str | None, **more: Any) -> list[tuple[str, int]]:
                got = await _section(call, w.alice, node, **more)
                return [(p["id"], p["total"]) for p in got["projects"]]

            assert await lanes(None) == [(at.id, 2), (other.id, 1)]
            assert await lanes(at.space) == [(at.id, 2)]
            assert await lanes(at.id) == [(at.id, 2)]
            assert await lanes(part) == [(part, 1)]
            assert await lanes(at.id, include_subtree=False) == [(at.id, 1)]

    async def test_a_limit_gives_no_wrong_number(self, w, monkeypatch):  # noqa: F811
        async with _session(w) as call:
            at, other = await _place(call, w), await _place(call, w)
            await _make(call, w, at, "One", _iso(-5), {"T": None})
            await _make(call, w, other, "Two", _iso(6), {"T": None})
            monkeypatch.setattr(ap, "MAX_LANES", 1)
            got = await _section(call, w.alice)
            assert ([p["id"] for p in got["projects"]], got["total"]) == ([at.id], 2)
            assert got["lines"] == ["And 1 project more."]
            monkeypatch.setattr(ap, "MAX_MILESTONES", 1)
            got = await _section(call, w.alice)
            assert (got["projects"], got["answer"]) == ([], ap.TOO_MANY_LINE)
            # Not a count of milestones, and not 0, which says that there is none.
            assert got["total"] is None


@_DB_GATE
class TestTheFlagOff:
    async def test_nothing_new_shows_and_a_saved_report_opens(self, w, monkeypatch):  # noqa: F811
        async with _session(w) as call:
            at = await _place(call, w)
            await _make(call, w, at, "Design", _iso(-5), {"T": None})
            config = {"sections": ["all_projects"], "template": "portfolio_health",
                      "weeks": 1, "skip_current_week": False}
            made = await call(w.alice, "POST", "/reports", {"name": "All", "config": config})
            assert made.status_code == 201, made.text
            path = f"/reports/{made.json()['id']}"
            on = await call(w.alice, "GET", f"{path}/render")
            assert list(on.json()["sections"]) == ["all_projects"]

            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
            assert (await _preview(call, w.alice)).status_code == 422
            assert (await call(w.alice, "POST", "/reports",
                               {"name": "New", "config": config})).status_code == 422
            off = await call(w.alice, "GET", f"{path}/render")
            assert off.status_code == 200, off.text
            assert list(off.json()["sections"]) == ["finished", "outlook", "stuck", "conflicts"]
            # An edit of the saved report keeps its section, and the list still reads.
            kept = await call(w.alice, "PATCH", path, {"name": "Renamed"})
            assert kept.status_code == 200, kept.text
            assert (await call(w.alice, "GET", "/reports")).status_code == 200
