"""WS-SF SF-4 (task 4310) — the attach, the report count and the undo (R8).

Spec: ``project-docs/specs/software_factory.md`` §3.4. Code:
``gateway/routes/projects/intake.py`` (``duplicate_intake`` with
``attach``, ``report_count``, ``undo_duplicate_intake``).

**R8 (a real database, as a NON-privileged role).** The real gateway app, as
the member, through the internal bearer. It proves on Postgres:

* an attach writes ONE ``duplicates`` row of ``pm_task_links``, with the
  intake item as ``source_task_id`` and the known bug as ``target_task_id``
* the report count is 1 + the links that point AT the bug: 2, then 3
* the activity on the bug names the reporter and holds no intake text
* a known bug that the member cannot see is a 404, and nothing is written
* the undo removes the one link, un-archives the item, and puts it back in
  the queue, and a second report link stays

Run, on a PRIVATE database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_intake_attach_r8.py -v -rs

Without the database every test SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** ``I`` is
``apps/services/gateway/gateway/routes/projects/intake.py``.

* M1. ``I``: ``duplicate_intake`` swaps the two ends of ``insert_task_link``.
  ``test_an_attach_writes_one_link_in_the_one_direction`` goes red.
* M2. ``I``: ``_REPORT_LINKS_SQL`` reads ``source_task_id``.
  ``test_the_count_is_two_then_three`` goes red.
* M3. ``I``: ``duplicate_intake`` drops the load of the original.
  ``test_a_bug_the_member_cannot_see_is_404`` goes red.
* M4. ``I``: ``undo_duplicate_intake`` drops the source in ``_ATTACH_LINK_SQL``.
  ``test_the_undo_removes_one_link_and_restores_the_item`` goes red.
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import test_mcp_edge_task_writes as t
from tests.unit import test_mcp_edge_writes as w
from tests.unit.test_mcp_edge_assignees import world  # noqa: F401  (the fixture)

_DB_GATE = w._DB_GATE
live_app = t.live_app
live = t.live
redis_fake = t.redis_fake

SECRET = "Payroll export shows the salary of each board member"


def _q(live, sql: str, **params: Any) -> list[Any]:
    with live.admin.begin() as c:
        return list(c.execute(text(sql), params))


async def _post(live, path: str, body: dict[str, Any]) -> Any:
    return await t._send(live, "POST", path, body=body, signed=None)


async def _capture(live, title: str, description: str | None = None) -> str:
    sent = await _post(live, "/projects/intake", {
        "project_id": live.team, "title": title, "description": description,
        "source": "email", "source_ref": "ann@client.test",
    })
    assert sent.status_code == 201, sent.text
    return sent.json()["task"]["id"]


def _bug(live, title: str) -> str:
    return live.seeder.task(live.team, live.s.todo, f"{title} {uuid.uuid4().hex[:6]}")


async def _attach(live, item: str, bug: str, attach: bool = True) -> Any:
    return await _post(live, f"/projects/intake/{item}/duplicate",
                       {"duplicate_of_task_id": bug, "attach": attach})


def _links_to(live, bug: str) -> list[Any]:
    return _q(live, "SELECT source_task_id::text AS src, target_task_id::text AS tgt"
                    " FROM pm_task_links WHERE link_type = 'duplicates'"
                    " AND target_task_id = CAST(:b AS uuid)", b=bug)


class TestTheAttachOnARealDatabase:
    pytestmark = _DB_GATE

    async def test_an_attach_writes_one_link_in_the_one_direction(self, live):
        bug = _bug(live, "sf4 known")
        item = await _capture(live, "sf4 one link")

        sent = await _attach(live, item, bug)

        assert sent.status_code == 200, sent.text
        assert [(r.src, r.tgt) for r in _links_to(live, bug)] == [(item, bug)]
        body = sent.json()
        assert body["report_count"] == 2
        assert body["intake"]["status"] == "duplicate"
        assert body["task"]["archived_at"] is not None

    async def test_without_attach_no_link_is_written(self, live):
        bug = _bug(live, "sf4 plain")
        item = await _capture(live, "sf4 plain item")
        sent = await _attach(live, item, bug, attach=False)
        assert sent.status_code == 200, sent.text
        assert "report_count" not in sent.json()
        assert _links_to(live, bug) == []

    async def test_the_count_is_two_then_three(self, live):
        bug = _bug(live, "sf4 count")
        first = await _capture(live, "sf4 count one")
        second = await _capture(live, "sf4 count two")
        assert (await _attach(live, first, bug)).json()["report_count"] == 2
        assert (await _attach(live, second, bug)).json()["report_count"] == 3

    async def test_the_bug_activity_names_the_reporter_and_no_intake_text(self, live):
        bug = _bug(live, "sf4 reporter")
        item = await _capture(live, f"sf4 {SECRET}", description=SECRET)
        assert (await _attach(live, item, bug)).status_code == 200

        rows = _q(live, "SELECT body, meta::text AS meta FROM pm_activities"
                        " WHERE task_id = CAST(:b AS uuid)", b=bug)
        attached = [r for r in rows if '"attached"' in r.meta]
        assert len(attached) == 1
        assert attached[0].body == "Reported again"
        assert '"reporter_label": "email · ann@client.test"' in attached[0].meta
        assert item in attached[0].meta
        for r in rows:
            assert SECRET not in (r.body or "") and SECRET not in r.meta

    async def test_a_bug_the_member_cannot_see_is_404(self, live):
        s = live.seeder
        closed = s.project(f"SF4 closed {uuid.uuid4().hex[:6]}", in_space=True)
        s.one("DELETE FROM pm_project_grants WHERE project_id IN (CAST(:p AS uuid),"
              " CAST(:r AS uuid)) AND subject = :m RETURNING project_id",
              p=closed, r=s.root(closed), m=w.MEMBER)
        hidden = s.task(closed, s.status(closed, "To do", "todo", 0), "sf4 hidden bug")
        item = await _capture(live, "sf4 to a hidden bug")

        sent = await _attach(live, item, hidden)

        assert sent.status_code == 404, sent.text
        assert _links_to(live, hidden) == []
        (wrapper,) = _q(live, "SELECT status FROM pm_intake WHERE task_id = CAST(:t AS uuid)",
                        t=item)
        assert wrapper.status == "pending"

    async def test_the_undo_removes_one_link_and_restores_the_item(self, live):
        bug = _bug(live, "sf4 undo")
        first = await _capture(live, "sf4 undo one")
        second = await _capture(live, "sf4 undo two")
        await _attach(live, first, bug)
        await _attach(live, second, bug)

        sent = await _post(live, f"/projects/intake/{first}/undo-duplicate", {})

        assert sent.status_code == 200, sent.text
        assert sent.json()["link_removed"] is True
        assert [(r.src, r.tgt) for r in _links_to(live, bug)] == [(second, bug)]
        (row,) = _q(live, "SELECT t.archived_at, i.status, i.duplicate_of_task_id"
                          " FROM pm_tasks t JOIN pm_intake i ON i.task_id = t.id"
                          " WHERE t.id = CAST(:t AS uuid)", t=first)
        assert (row.archived_at, row.status, row.duplicate_of_task_id) == (None, "pending", None)
        queue = await t._send(live, "GET", "/projects/intake", query=f"project_id={live.team}",
                              signed=None)
        assert first in [r["id"] for r in queue.json()["rows"]]
        # The count reads the one link that is left.
        third = await _capture(live, "sf4 undo three")
        assert (await _attach(live, third, bug)).json()["report_count"] == 3

    async def test_undo_of_a_pending_item_is_422(self, live):
        item = await _capture(live, "sf4 undo pending")
        sent = await _post(live, f"/projects/intake/{item}/undo-duplicate", {})
        assert sent.status_code == 422, sent.text
