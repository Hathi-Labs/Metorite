"""WS-39 EM-13e: the client update on a real database (task 7356).

Spec: ``project-docs/specs/projects_reports.md`` §6.13. The pure rules are in
``test_projects_report_client_update.py``.

**R8.** The world of ``test_milestone_state_r8.py``: the real ``/projects`` router
as a NON-privileged role, with two organizations. ALICE makes each space. BOB is a
plain member, and a personal node hides work from him. EVE is in the other
organization.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<slot> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_report_client_update_r8.py -v -rs

**The mutations (R7).** Commit first, and restore from HEAD. ``C`` is
``analytics_client_update.py``, and ``R`` is ``reports.py``.

* M1. ``C.client_update_body``: the plan is each row of ``found`` ->
  ``test_it_holds_only_what_a_client_may_read``.
* M2. ``C.client_update_body``: a row of ``next`` also has ``states[i]["word"]`` ->
  the same test.
* M3. ``R.render_body``: ``CLIENT_UPDATE`` joins ``plan_only`` ->
  ``test_the_classic_parts_never_stand_in``.
* M4. ``R.set_schedule``: no check of the section -> ``test_it_never_goes_on_a_schedule``.
* M5. ``R.update_report``: no check of ``stored.enabled`` -> the same test.
* M6. ``C.client_update_body``: ``answer_of`` gets ``whole=True`` ->
  ``test_it_never_says_all_when_one_is_hidden``.
* M7. ``C.client_update_body``: ``tz`` is UTC -> ``test_the_days_are_the_days_of_the_project``.
* M8. ``analytics_milestones.met_between``: no test of ``start`` ->
  ``test_one_that_a_person_closed_long_ago_is_not_news``.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import analytics_client_update as cu

from tests.unit import test_h3_rls_promotion_rehearsal as h3
from tests.unit.test_milestone_state_r8 import _make, world  # noqa: F401
from tests.unit.test_projects_plan_apply_r8 import _exec, _node, _place, _session
from tests.unit.test_projects_report_milestones_r8 import (  # noqa: F401
    _done,
    _iso,
    _only_alice,
    _patch,
    w,
)

_DB_GATE = h3._DB_GATE
CONFIG = {"sections": ["client_update"], "template": "stakeholder_update",
          "weeks": 2, "skip_current_week": False}


async def _section(call: Any, user: Any, project: str | None, **more: Any) -> dict[str, Any]:
    got = await call(user, "POST", "/reports/preview", {
        **({"project_id": project} if project else {}), "config": {**CONFIG, **more}})
    assert got.status_code == 200, got.text
    assert list(got.json()["sections"]) == ["client_update"]
    return got.json()["sections"]["client_update"]


@_DB_GATE
class TestTheClientUpdate:
    async def test_it_holds_only_what_a_client_may_read(self, w):  # noqa: F811
        async with _session(w) as call:
            at = await _place(call, w)
            dark = await _node(call, w.alice, "Dark part", at.id)
            lease, ids = await _make(call, w, at, "Lease", _iso(3), {"Sign by Zed": None})
            await _done(call, w, at.space, ids["Sign by Zed"], lease)
            permit, ids = await _make(call, w, at, "Permit", _iso(-4), {
                f"Internal step {n}": None for n in range(7)})
            put = await call(w.alice, "PUT", f"/tasks/{ids['Internal step 0']}/assignees",
                             {"assignees": [w.bob.email]})
            assert put.status_code == 200, put.text
            await _patch(call, w.alice, permit, description="The client is slow to pay.")
            opening, _ = await _make(call, w, at, "Opening", _iso(30), {"Fear of delay": _iso(40)})
            await _patch(call, w.alice, opening, due_at=_iso(35))
            await _make(call, w, at, "Someday", None, {"T": None})
            await _make(call, w, at, "Secret merger", _iso(9), {"Call": None}, project=dark)
            _only_alice(w, dark)

            got = await _section(call, w.bob, at.id, client_note="All is well.", client_ask="Pay.")
            client = {k: v for k, v in got.items() if k != "for_you"}
            assert set(client) == set(cu.CLIENT_KEYS)
            assert [r["title"] for r in client["done"]["rows"]] == ["Lease"]
            assert [(r["title"], "not done yet" in r["when"]) for r in client["next"]["rows"]] == [
                ("Permit", True), ("Opening", False)]
            # Each row has a title and a date, and nothing else. So a new key needs a
            # decision here.
            for part in ("done", "next"):
                assert set(client[part]) == {"rows", "lines"}
                assert all(set(r) == {"title", "when"} for r in client[part]["rows"])
            assert client["answer"].startswith("“Lease” is done. “Permit” was planned for ")
            assert "Next is “Opening”, planned for " in client["answer"]
            assert (client["note"], client["ask"]) == ("All is well.", "Pay.")

            out = json.dumps(client, ensure_ascii=False).lower()
            people = [w.alice.email, w.bob.email, *(u.email.split("@")[0] for u in (w.alice, w.bob))]
            for word in (*people, "zed", "internal step", "fear", "slow to pay", "task", "at risk",
                         "late", "moved", "secret", "someday", "cannot see", dark, permit, opening):
                assert str(word).lower() not in out, word
            assert not re.search(r"\b7\b.*(step|open|done)", client["answer"])

            # The author reads what is not there.
            said = "\n".join(got["for_you"])
            assert "The date of “Opening” moved" in said
            assert "“Opening” is at risk." in said
            assert "“Someday” has no date" in said
            assert "1 milestone that you cannot see is not in the update." in said
            assert "Secret" not in said

            # ALICE can see it, so it is in her update.
            hers = await _section(call, w.alice, at.id)
            assert "Secret merger" in [r["title"] for r in hers["next"]["rows"]]
            eve = await call(w.eve, "POST", "/reports/preview", {
                "project_id": at.id, "config": CONFIG})
            assert eve.status_code == 404

    async def test_only_the_period_is_news(self, w):  # noqa: F811
        """One that was closed after the last whole week is not in that week."""
        async with _session(w) as call:
            at = await _place(call, w)
            lease, ids = await _make(call, w, at, "Lease", _iso(3), {"Sign": None})
            await _done(call, w, at.space, ids["Sign"], lease)
            await _make(call, w, at, "Opening", _iso(30), {"T": None})
            assert len((await _section(call, w.alice, at.id))["done"]["rows"]) == 1
            week = await _section(call, w.alice, at.id, weeks=1, skip_current_week=True)
            assert week["done"]["rows"] == []
            assert [r["title"] for r in week["next"]["rows"]] == ["Opening"]
            assert any(line.startswith("“Lease” was done after this period")
                       for line in week["for_you"])

    async def test_one_that_a_person_closed_long_ago_is_not_news(self, w):  # noqa: F811
        async with _session(w) as call:
            at = await _place(call, w)
            lease, _ = await _make(call, w, at, "Lease", _iso(3), {})
            await _done(call, w, at.space, lease)
            await _make(call, w, at, "Opening", _iso(30), {"T": None})
            got = await _section(call, w.alice, at.id)
            assert [r["title"] for r in got["done"]["rows"]] == ["Lease"]
            _exec(w, "UPDATE pm_tasks SET completed_at = now() - interval '60 days'"
                     " WHERE id = CAST(:t AS uuid)", t=lease)
            got = await _section(call, w.alice, at.id)
            assert got["done"]["rows"] == [] and "Lease" not in got["answer"]

    async def test_it_never_says_all_when_one_is_hidden(self, w):  # noqa: F811
        """BOB sees each milestone done, and an open one is hidden from him."""
        async with _session(w) as call:
            at = await _place(call, w)
            for name in ("Lease", "Design"):
                made, ids = await _make(call, w, at, name, _iso(3), {f"{name} step": None})
                await _done(call, w, at.space, ids[f"{name} step"], made)
            assert (await _section(call, w.bob, at.id))["answer"] == "All 2 milestones are done."
            dark = await _node(call, w.alice, "Dark part", at.id)
            await _make(call, w, at, "Secret", _iso(9), {"Call": None}, project=dark)
            _only_alice(w, dark)
            got = await _section(call, w.bob, at.id)
            assert "All" not in got["answer"] and got["answer"].endswith("are done.")
            assert any(line.startswith("Each milestone that you can see") for line in got["for_you"])

    async def test_the_days_are_the_days_of_the_project(self, w, monkeypatch):  # noqa: F811
        """A milestone that closed on a Monday at 01:00 in India closed on a Sunday in
        UTC. The client reads its day and the period beside each other."""
        async with _session(w) as call:
            at = await _place(call, w)
            lease, ids = await _make(call, w, at, "Lease", _iso(3), {"Sign": None})
            await _done(call, w, at.space, ids["Sign"], lease)
            week = await _section(call, w.alice, at.id, weeks=1, skip_current_week=True)
            assert week["done"]["rows"] == []
            _exec(w, "UPDATE pm_projects SET timezone = 'Asia/Kolkata' WHERE id = CAST(:p AS uuid)"
                     " OR id = CAST(:s AS uuid)", p=at.id, s=at.space)
            # 01:00 on the Monday of this week, in India.
            _exec(w, "UPDATE pm_tasks SET completed_at = (date_trunc('week', now() AT TIME ZONE 'UTC')"
                     " + interval '1 hour') AT TIME ZONE 'Asia/Kolkata'"
                     " WHERE completed_at IS NOT NULL AND project_id = CAST(:p AS uuid)", p=at.id)
            week = await _section(call, w.alice, at.id, weeks=1, skip_current_week=True)
            assert week["done"]["rows"] == [], week
            now = await _section(call, w.alice, at.id, weeks=1)
            assert [r["title"] for r in now["done"]["rows"]] == ["Lease"]

    async def test_it_never_goes_on_a_schedule(self, w):  # noqa: F811
        async with _session(w) as call:
            at = await _place(call, w)

            async def save(config: dict[str, Any]) -> str:
                made = await call(w.alice, "POST", "/reports", {
                    "name": "R", "project_id": at.id, "config": config})
                assert made.status_code == 201, made.text
                path = f"/reports/{made.json()['id']}"
                _exec(w, "INSERT INTO pm_report_recipients (report_id, organization_id, recipient,"
                         " created_by) SELECT id, organization_id, :e, :e FROM pm_reports"
                         " WHERE id = CAST(:r AS uuid)", e=w.alice.email, r=made.json()["id"])
                return path

            client = await save(CONFIG)
            no = await call(w.alice, "PATCH", f"{client}/schedule", {"enabled": True})
            assert (no.status_code, no.json()["detail"]) == (422, cu.NO_SCHEDULE_REASON)
            off = await call(w.alice, "PATCH", f"{client}/schedule", {"enabled": False})
            assert off.status_code == 200, off.text

            # A report with a schedule cannot become one.
            plain = await save({"sections": ["finished"]})
            armed = await call(w.alice, "PATCH", f"{plain}/schedule", {"enabled": True})
            assert armed.status_code == 200, armed.text
            turned = await call(w.alice, "PATCH", plain, {"config": CONFIG})
            assert (turned.status_code, turned.json()["detail"]) == (422, cu.NO_SCHEDULE_REASON)

    async def test_the_classic_parts_never_stand_in(self, w, monkeypatch):  # noqa: F811
        """They name people. So a client update with no plan is empty."""
        async with _session(w) as call:
            at = await _place(call, w)
            empty = await _section(call, w.alice, at.id, client_note="Hello")
            assert (empty["answer"], empty["note"]) == ("", "Hello")
            assert empty["for_you"] == [cu.NO_MILESTONE_LINE]
            assert (await _section(call, w.alice, None))["for_you"] == [cu.NO_PROJECT_LINE]
            await _make(call, w, at, "Design", _iso(5), {"T": None})
            made = await call(w.alice, "POST", "/reports", {
                "name": "C", "project_id": at.id, "config": {**CONFIG, "client_note": "Hello"}})
            path = f"/reports/{made.json()['id']}"

            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
            new = await call(w.alice, "POST", "/reports/preview", {
                "project_id": at.id, "config": CONFIG})
            assert new.status_code == 422
            off = await call(w.alice, "GET", f"{path}/render")
            assert off.status_code == 200, off.text
            assert list(off.json()["sections"]) == ["client_update"]
            body = off.json()["sections"]["client_update"]
            assert (body["next"]["rows"], body["note"]) == ([], "Hello")
            assert body["for_you"] == [cu.NOT_ON_LINE]
