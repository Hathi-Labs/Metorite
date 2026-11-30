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
* a member of a second organization cannot attach to the bug (404, RLS)
* a second attach of the same item is 422, and the count stays
* a private intake item leaves no title and no ``source_ref`` on the bug
* the undo of a merged item is 422
* the undo keeps a hand-made link after a plain ruling, and after an attach
  that reused it (SF-4 review, P2-3)
* the relations read serves ``report_count``: it counts a report from an item
  that the reader cannot see, while ``links`` leaves that item out. A task
  with no report link reads 1, and each organization reads its own count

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

import httpx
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


EVE = "eve@mcpwrites.test"  # an active member of the second organization
ANN = "ann@mcpwrites.test"  # a member of the first organization with a grant on the team


async def _send_as(live, who: str, method: str, path: str,
                   body: dict[str, Any] | None = None) -> httpx.Response:
    """One request as member *who*, through the internal bearer."""
    import json

    from gateway.main import app as gateway_app

    raw = json.dumps(body).encode() if body is not None else b""
    headers = {"Authorization": f"Bearer {t.INTERNAL}", "X-User-Email": who,
               "Content-Type": "application/json"}

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, headers=headers, content=raw)
    return await t._in_scope(live, go)


def _hand_link(live, item: str, bug: str) -> None:
    live.seeder.one(
        "INSERT INTO pm_task_links (source_task_id, target_task_id, link_type, created_by)"
        " VALUES (CAST(:s AS uuid), CAST(:t AS uuid), 'duplicates', :a) RETURNING id",
        s=item, t=bug, a=w.OWNER)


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
        attached = [r for r in rows if r.body == "Reported again"]
        assert len(attached) == 1
        # P2-1: the source word only. No id and no source_ref of the item.
        assert '"reporter_label": "email"' in attached[0].meta
        assert item not in attached[0].meta
        assert "ann@client.test" not in attached[0].meta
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

    async def test_a_second_organization_cannot_attach_to_the_bug(self, live):
        bug = _bug(live, "sf4 org one bug")
        (org2,) = [r.organization_id for r in _q(
            live, "SELECT organization_id::text AS organization_id FROM app_user"
                  " WHERE email = :e", e=EVE)]
        other = w._Seeder(live.admin, org2)
        other.number = 900_000
        project = other.project(f"SF4 org two {uuid.uuid4().hex[:6]}", in_space=True)
        other.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
                  " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
                  " RETURNING project_id", p=project, s=EVE, a=w.OWNER, o=org2)
        made = await _send_as(live, EVE, "POST", "/projects/intake",
                              {"project_id": project, "title": "sf4 org two item"})
        assert made.status_code == 201, made.text
        item = made.json()["task"]["id"]

        sent = await _send_as(live, EVE, "POST", f"/projects/intake/{item}/duplicate",
                              {"duplicate_of_task_id": bug, "attach": True})

        assert sent.status_code == 404, sent.text
        assert _links_to(live, bug) == []
        seen = await _send_as(live, EVE, "GET", f"/projects/tasks/{bug}")
        assert seen.status_code == 404

    async def test_a_replay_is_422_and_the_count_stays(self, live):
        bug = _bug(live, "sf4 replay")
        item = await _capture(live, "sf4 replay item")
        assert (await _attach(live, item, bug)).json()["report_count"] == 2

        again = await _attach(live, item, bug)

        assert again.status_code == 422, again.text
        assert len(_links_to(live, bug)) == 1
        reported = _q(live, "SELECT id FROM pm_activities WHERE task_id = CAST(:b AS uuid)"
                            " AND body = 'Reported again'", b=bug)
        assert len(reported) == 1

    async def test_a_private_item_leaves_no_title_and_no_ref_on_the_bug(self, live):
        s = live.seeder
        private = s.project(f"SF4 private {uuid.uuid4().hex[:6]}", in_space=True)
        title = f"sf4 private {SECRET}"
        made = await _post(live, "/projects/intake", {
            "project_id": private, "title": title, "description": SECRET,
            "source": "email", "source_ref": "secret-thread-ref-77",
        })
        assert made.status_code == 201, made.text
        item = made.json()["task"]["id"]
        bug = _bug(live, "sf4 private bug")

        assert (await _attach(live, item, bug)).status_code == 200

        for r in _q(live, "SELECT body, meta::text AS meta FROM pm_activities"
                          " WHERE task_id = CAST(:b AS uuid)", b=bug):
            dumped = f"{r.body} {r.meta}"
            assert SECRET not in dumped
            assert "secret-thread-ref-77" not in dumped
            if r.body == "Reported again":
                assert item not in dumped

    async def test_the_undo_of_a_merged_item_is_422(self, live):
        bug = _bug(live, "sf4 merged")
        item = await _capture(live, "sf4 merged item")
        assert (await _attach(live, item, bug)).status_code == 200
        live.seeder.one("UPDATE pm_tasks SET merged_into_task_id = CAST(:b AS uuid)"
                        " WHERE id = CAST(:t AS uuid) RETURNING id", b=bug, t=item)

        sent = await _post(live, f"/projects/intake/{item}/undo-duplicate", {})

        assert sent.status_code == 422, sent.text
        assert len(_links_to(live, bug)) == 1

    async def test_the_undo_after_a_plain_ruling_keeps_a_hand_made_link(self, live):
        bug = _bug(live, "sf4 hand plain")
        item = await _capture(live, "sf4 hand plain item")
        _hand_link(live, item, bug)
        assert (await _attach(live, item, bug, attach=False)).status_code == 200

        sent = await _post(live, f"/projects/intake/{item}/undo-duplicate", {})

        assert sent.status_code == 200, sent.text
        assert sent.json()["link_removed"] is False
        assert len(_links_to(live, bug)) == 1

    async def test_the_undo_after_an_attach_that_reused_a_hand_made_link_keeps_it(self, live):
        bug = _bug(live, "sf4 hand reuse")
        item = await _capture(live, "sf4 hand reuse item")
        _hand_link(live, item, bug)
        assert (await _attach(live, item, bug)).status_code == 200

        sent = await _post(live, f"/projects/intake/{item}/undo-duplicate", {})

        assert sent.status_code == 200, sent.text
        assert sent.json()["link_kept"] is True
        assert len(_links_to(live, bug)) == 1
        (row,) = _q(live, "SELECT i.status FROM pm_intake i"
                          " WHERE i.task_id = CAST(:t AS uuid)", t=item)
        assert row.status == "pending"

    async def test_the_relations_read_counts_every_report_and_lists_only_seen_links(
            self, live):
        """SF-4 rail ruling 2. The rail reads "N reports" from this key."""
        s = live.seeder
        bug = _bug(live, "sf4 rel bug")
        seen_item = await _capture(live, "sf4 rel seen item")
        assert (await _attach(live, seen_item, bug)).status_code == 200
        # A project private to Ann. The member who reads the bug cannot see it.
        private = s.project(f"SF4 ann only {uuid.uuid4().hex[:6]}", in_space=True)
        s.one("DELETE FROM pm_project_grants WHERE project_id IN (CAST(:p AS uuid),"
              " CAST(:r AS uuid)) AND subject = :m RETURNING project_id",
              p=private, r=s.root(private), m=w.MEMBER)
        s.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
              " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
              " RETURNING project_id", p=private, s=ANN, a=w.OWNER, o=live.org)
        made = await _send_as(live, ANN, "POST", "/projects/intake",
                              {"project_id": private, "title": "sf4 rel private item"})
        assert made.status_code == 201, made.text
        hidden_item = made.json()["task"]["id"]
        attached = await _send_as(live, ANN, "POST",
                                  f"/projects/intake/{hidden_item}/duplicate",
                                  {"duplicate_of_task_id": bug, "attach": True})
        assert attached.status_code == 200, attached.text
        assert attached.json()["report_count"] == 3

        read = await t._send(live, "GET", f"/projects/tasks/{bug}/relations", signed=None)

        assert read.status_code == 200, read.text
        body = read.json()
        assert body["report_count"] == 3
        listed = {(link["id"], link["link_type"], link["direction"]) for link in body["links"]}
        assert listed == {(seen_item, "duplicates", "incoming")}
        assert hidden_item not in read.text

        plain = _bug(live, "sf4 rel no reports")
        none = await t._send(live, "GET", f"/projects/tasks/{plain}/relations", signed=None)
        assert none.status_code == 200, none.text
        assert none.json()["report_count"] == 1

    async def test_each_organization_reads_its_own_report_count(self, live):
        (org2,) = [r.organization_id for r in _q(
            live, "SELECT organization_id::text AS organization_id FROM app_user"
                  " WHERE email = :e", e=EVE)]
        other = w._Seeder(live.admin, org2)
        other.number = 950_000
        project = other.project(f"SF4 org two rel {uuid.uuid4().hex[:6]}", in_space=True)
        other.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
                  " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
                  " RETURNING project_id", p=project, s=EVE, a=w.OWNER, o=org2)
        todo = other.status(project, "To do", "todo", 0)
        bug2, repeat2 = (other.task(project, todo, f"sf4 org two {n}") for n in ("bug", "repeat"))
        other.one("INSERT INTO pm_task_links (source_task_id, target_task_id, link_type,"
                  " created_by) VALUES (CAST(:s AS uuid), CAST(:t AS uuid), 'duplicates', :a)"
                  " RETURNING id", s=repeat2, t=bug2, a=w.OWNER)
        # Org one has its own reports, which org two must never count.
        bug1 = _bug(live, "sf4 org one rel")
        item1 = await _capture(live, "sf4 org one rel item")
        assert (await _attach(live, item1, bug1)).status_code == 200

        read = await _send_as(live, EVE, "GET", f"/projects/tasks/{bug2}/relations")

        assert read.status_code == 200, read.text
        assert read.json()["report_count"] == 2
        mine = await t._send(live, "GET", f"/projects/tasks/{bug1}/relations", signed=None)
        assert mine.json()["report_count"] == 2
        assert (await _send_as(live, EVE, "GET",
                               f"/projects/tasks/{bug1}/relations")).status_code == 404
