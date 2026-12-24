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
* the relations read serves ``report_count``. A task with no report link
  reads 1, and each organization reads its own count
* SF-4b (task 4415, owner ruling 2026-11-30, "visible only"): SF-2 search,
  the relations read and the attach give ONE count. It holds a plain ruling,
  a hand-made link, an attach (a ruling and a link, counted once) and a
  merge, and only the reports that the reader can open. A reader who cannot
  open the hidden item reads 5, and its owner reads 6. A cycle of links
  ends. Two organizations never meet. A signed agent's pin hides a report,
  and the walk does not go on behind it. "Reported again" stores no number.
* SF-4c (task 4606): the plan of the count reads no set of the org. Each arm
  (merge, link, ruling) and the task of each step look up by the step value,
  on the inner side of a Nested Loop over the walk. The ruling arm reads
  ``idx_pm_intake_duplicate_of`` (migration 565). The old statement and the
  new one give the same counts.

Run, on a PRIVATE database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_intake_attach_r8.py -v -rs

Without the database every test SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** ``I`` is
``apps/services/gateway/gateway/routes/projects/intake.py``.

* M1. ``I``: ``duplicate_intake`` swaps the two ends of ``insert_task_link``.
  ``test_an_attach_writes_one_link_in_the_one_direction`` goes red.
* M2. ``R`` (``relations.py``): ``_REPORT_LINK_EDGES_SQL`` swaps its two
  ends. ``test_the_count_is_two_then_three`` goes red.
* M3. ``I``: ``duplicate_intake`` drops the load of the original.
  ``test_a_bug_the_member_cannot_see_is_404`` goes red.
* M4. ``I``: ``undo_duplicate_intake`` drops the source in ``_ATTACH_LINK_SQL``.
  ``test_the_undo_removes_one_link_and_restores_the_item`` goes red.
* M5. ``R``: ``report_counts_sql`` drops the clause on a step (``c``).
  ``test_search_relations_and_attach_give_one_count`` and
  ``test_a_pin_hides_a_report_and_the_walk_behind_it`` go red.
* M6. ``R``: ``report_counts_sql`` drops the link arm.
  ``test_search_relations_and_attach_give_one_count`` goes red.
* M7. ``R``: the link arm of a step reads the links of the org and not
  ``l.target_task_id = v.id``. ``test_no_step_of_the_count_scans_every_link``
  goes red.
* M8. ``R``: the ruling arm reads the rulings of the org in a CTE (the form
  before SF-4c). ``test_no_step_of_the_count_scans_every_link`` runs this
  mutation itself (``_old_report_counts_sql``) and needs its plan faults.
* M9. Drop the index of migration 565.
  ``test_no_step_of_the_count_scans_every_link`` goes red: ``pm_intake`` is
  not on ``idx_pm_intake_duplicate_of``.
"""
from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import urlencode

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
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


def _bug_ref(live, bug: str, seeder: Any = None) -> str:
    """Give *bug* its own capture reference, so SF-2 finds it by its exact layer."""
    ref = f"sf4b-{uuid.uuid4().hex}"
    (seeder or live.seeder).one(
        "INSERT INTO pm_intake (task_id, status, source, source_ref, created_by)"
        " VALUES (CAST(:t AS uuid), 'accepted', 'email', :r, :a) RETURNING id",
        t=bug, r=ref, a=w.OWNER)
    return ref


def _similar_on(monkeypatch) -> None:
    """SF-2 on for every org, and no vector layer, so no embed call."""
    settings = get_settings()
    monkeypatch.setattr(settings, "similar_tasks_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "task_vectors_orgs", "", raising=False)


async def _search(live, ref: str, *, who: str | None = None,
                  signed: str | None = None) -> dict[str, int]:
    """SF-2 by the exact layer: ``{task_id: reporters}`` of each row."""
    query = urlencode({"q": "zebra quartz", "source": "email", "source_ref": ref})
    if who is not None:
        sent = await _send_as(live, who, "GET", f"/projects/search/similar?{query}")
    else:
        sent = await t._send(live, "GET", "/projects/search/similar", query=query,
                             signed=signed)
    assert sent.status_code == 200, sent.text
    return {row["task_id"]: row["reporters"] for row in sent.json()["rows"]}


async def _relations_count(live, bug: str, *, who: str | None = None,
                           signed: str | None = None) -> int:
    path = f"/projects/tasks/{bug}/relations"
    if who is not None:
        sent = await _send_as(live, who, "GET", path)
    else:
        sent = await t._send(live, "GET", path, signed=signed)
    assert sent.status_code == 200, sent.text
    return sent.json()["report_count"]


def _ann_only(live) -> str:
    """A project that Ann can open and the member cannot."""
    s = live.seeder
    private = s.project(f"SF4b ann only {uuid.uuid4().hex[:6]}", in_space=True)
    s.one("DELETE FROM pm_project_grants WHERE project_id IN (CAST(:p AS uuid),"
          " CAST(:r AS uuid)) AND subject = :m RETURNING project_id",
          p=private, r=s.root(private), m=w.MEMBER)
    s.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
          " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
          " RETURNING project_id", p=private, s=ANN, a=w.OWNER, o=live.org)
    return private


def _merge(live, task: str, into: str) -> None:
    live.seeder.one("UPDATE pm_tasks SET merged_into_task_id = CAST(:b AS uuid),"
                    " archived_at = now() WHERE id = CAST(:t AS uuid) RETURNING id",
                    b=into, t=task)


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
        # SF-4b: no number. Each reader of the bug has their own count.
        assert "report_count" not in attached[0].meta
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

    async def test_the_relations_read_counts_and_lists_only_what_the_reader_opens(
            self, live):
        """SF-4 rail ruling 2. The rail reads "N reports" from this key. SF-4b:
        the count holds only the reports that the reader can open."""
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
        # Ann opens both items, so Ann's attach answers 3.
        assert attached.json()["report_count"] == 3

        read = await t._send(live, "GET", f"/projects/tasks/{bug}/relations", signed=None)

        assert read.status_code == 200, read.text
        body = read.json()
        assert body["report_count"] == 2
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

    # ── SF-4b (task 4415): one count, of the reports the reader can open ──

    async def test_search_relations_and_attach_give_one_count(self, live, monkeypatch):
        """A plain ruling, a hand-made link, a hidden reporter, an attach and
        a merge. The member cannot open the hidden item and reads 5 in all
        three reads. Ann, who opens it, reads 6 in both reads."""
        _similar_on(monkeypatch)
        bug = _bug(live, "sf4b one count")
        ref = _bug_ref(live, bug)
        plain = await _capture(live, "sf4b plain ruling")
        assert (await _attach(live, plain, bug, attach=False)).status_code == 200
        hand = _bug(live, "sf4b hand link")
        _hand_link(live, hand, bug)
        made = await _send_as(live, ANN, "POST", "/projects/intake",
                              {"project_id": _ann_only(live), "title": "sf4b hidden item",
                               "source": "email", "source_ref": "sf4b-hidden"})
        assert made.status_code == 201, made.text
        hidden = made.json()["task"]["id"]
        by_ann = await _send_as(live, ANN, "POST", f"/projects/intake/{hidden}/duplicate",
                                {"duplicate_of_task_id": bug, "attach": True})
        assert by_ann.status_code == 200, by_ann.text
        merged = _bug(live, "sf4b merged")
        _merge(live, merged, bug)
        # Last: the member's attach writes a ruling AND a link. It counts once.
        item = await _capture(live, "sf4b attach")

        sent = await _attach(live, item, bug)

        assert sent.status_code == 200, sent.text
        assert sent.json()["report_count"] == 5
        assert await _relations_count(live, bug) == 5
        assert (await _search(live, ref)).get(bug) == 5
        assert await _relations_count(live, bug, who=ANN) == 6
        assert (await _search(live, ref, who=ANN)).get(bug) == 6
        # "Reported again" stores no number, and keeps the reporter's label.
        reported = _q(live, "SELECT meta::text AS meta FROM pm_activities"
                            " WHERE task_id = CAST(:b AS uuid) AND body = 'Reported again'",
                      b=bug)
        assert len(reported) == 2
        for row in reported:
            assert "report_count" not in row.meta
            assert '"reporter_label": "email"' in row.meta
            assert hidden not in row.meta and "sf4b-hidden" not in row.meta

    async def test_a_cycle_of_links_counts_each_task_once(self, live, monkeypatch):
        """A links to B, B links to A, and C links to B. UNION and the step cap
        end the walk. Each read of A and of B counts A, B and C once."""
        _similar_on(monkeypatch)
        a_task, b_task, c_task = (_bug(live, f"sf4b cycle {n}") for n in "abc")
        ref = _bug_ref(live, a_task)
        _hand_link(live, a_task, b_task)
        _hand_link(live, b_task, a_task)
        _hand_link(live, c_task, b_task)

        assert await _relations_count(live, a_task) == 3
        assert await _relations_count(live, b_task) == 3
        assert (await _search(live, ref)).get(a_task) == 3

    async def test_two_organizations_never_meet_in_the_count(self, live, monkeypatch):
        """The same capture reference in two orgs. Each member's search and
        relations read count only the reports of their own org."""
        _similar_on(monkeypatch)
        (org2,) = [r.organization_id for r in _q(
            live, "SELECT organization_id::text AS organization_id FROM app_user"
                  " WHERE email = :e", e=EVE)]
        other = w._Seeder(live.admin, org2)
        other.number = 960_000
        project = other.project(f"SF4b org two {uuid.uuid4().hex[:6]}", in_space=True)
        other.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
                  " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
                  " RETURNING project_id", p=project, s=EVE, a=w.OWNER, o=org2)
        todo = other.status(project, "To do", "todo", 0)
        bug2, linked2, merged2 = (other.task(project, todo, f"sf4b org two {n}")
                                  for n in ("bug", "linked", "merged"))
        other.one("INSERT INTO pm_task_links (source_task_id, target_task_id, link_type,"
                  " created_by) VALUES (CAST(:s AS uuid), CAST(:t AS uuid), 'duplicates', :a)"
                  " RETURNING id", s=linked2, t=bug2, a=w.OWNER)
        other.one("UPDATE pm_tasks SET merged_into_task_id = CAST(:b AS uuid),"
                  " archived_at = now() WHERE id = CAST(:t AS uuid) RETURNING id",
                  b=bug2, t=merged2)
        ref = _bug_ref(live, bug2, seeder=other)
        bug1 = _bug(live, "sf4b org one")
        live.seeder.one(
            "INSERT INTO pm_intake (task_id, status, source, source_ref, created_by)"
            " VALUES (CAST(:t AS uuid), 'accepted', 'email', :r, :a) RETURNING id",
            t=bug1, r=ref, a=w.OWNER)
        item1 = await _capture(live, "sf4b org one item")
        assert (await _attach(live, item1, bug1)).status_code == 200

        theirs = await _search(live, ref, who=EVE)
        mine = await _search(live, ref)

        assert theirs.get(bug2) == 3 and bug1 not in theirs
        assert mine.get(bug1) == 2 and bug2 not in mine
        assert await _relations_count(live, bug2, who=EVE) == 3
        assert await _relations_count(live, bug1) == 2

    async def test_a_pin_hides_a_report_and_the_walk_behind_it(self, live, monkeypatch):
        """A signed agent pinned to the team project. One report sits in the
        team, one in the other project, and one more in the team links to the
        second. The member and an agent with no pin count 4. The pinned agent
        counts 2: the walk stops at the task that its pin hides."""
        _similar_on(monkeypatch)
        bug = _bug(live, "sf4b pin bug")
        ref = _bug_ref(live, bug)
        near = _bug(live, "sf4b pin near")
        _hand_link(live, near, bug)
        away = live.seeder.task(live.other, live.s.other, "sf4b pin away")
        _hand_link(live, away, bug)
        behind = _bug(live, "sf4b pin behind")
        _hand_link(live, behind, away)
        if "sf4b_pinned" not in live.c:
            live.c["sf4b_pinned"], _token = live.seeder.connection(
                scopes=("projects:read",), pins=(live.team,))

        assert await _relations_count(live, bug) == 4
        assert (await _search(live, ref)).get(bug) == 4
        assert await _relations_count(live, bug, signed="read") == 4
        assert (await _search(live, ref, signed="read")).get(bug) == 4
        assert await _relations_count(live, bug, signed="sf4b_pinned") == 2
        assert (await _search(live, ref, signed="sf4b_pinned")).get(bug) == 2

    async def test_no_step_of_the_count_scans_every_link(self, live):
        """SF-4b fix round (P2-1), and SF-4c (task 4606). The relations read
        runs on each open of a task, so the count must cost by the reports,
        not by the org.

        On fresh tables with no statistics, Postgres guesses one row for each
        org, and the org index looks as cheap as any (the first CI run). So
        this test seeds one org at a real shape: 20,000 tasks, 6,000 merges and
        8,000 links over many targets, and 1,000 rulings. Then ANALYZE. These
        tables are smaller than the ANALYZE sample (30,000 rows), so the
        statistics are exact and the same on each run. At this size a read of
        the whole org, or of all its merges, links or rulings, costs many times
        a lookup by the step value, so the plan does not sit near a tie.
        EXPLAIN runs as the app role with the tenant set, so the plan holds the
        RLS filter too. It plans the statement and runs nothing.

        :func:`_plan_faults` holds the rules. Each arm (m, l, i) and the task
        of the step (c) look up by the step value, in an index condition, on
        the inner side of a Nested Loop over the walk. No set of the org is
        read before the walk.

        The mutation is in the test: the pre-SF-4c statement, with its
        ``rulings`` CTE, must show faults on the same data. So a plan rule that
        cannot fail does not pass here."""
        from gateway.routes.projects.core import Visibility
        from gateway.routes.projects.relations import REPORT_HOPS, report_counts_sql

        s = live.seeder
        project = s.project(f"SF4b plan {uuid.uuid4().hex[:6]}", in_space=True)
        todo = s.status(project, "To do", "todo", 0)
        base = 7_000_000
        s.one("INSERT INTO pm_tasks (title, project_id, root_project_id, status_id,"
              " created_by, organization_id, task_number)"
              " SELECT 'sf4b plan ' || g, CAST(:p AS uuid), CAST(:r AS uuid),"
              " CAST(:s AS uuid), :a, CAST(:o AS uuid), :base + g"
              " FROM generate_series(1, 20000) g RETURNING id",
              p=project, r=s.root(project), s=todo, a=w.OWNER, o=live.org, base=base)
        # 6,000 merges, each into its own target.
        s.one("UPDATE pm_tasks c SET merged_into_task_id = t.id, archived_at = now()"
              " FROM pm_tasks t WHERE c.project_id = CAST(:p AS uuid)"
              " AND t.project_id = CAST(:p AS uuid)"
              " AND c.task_number BETWEEN :base + 1 AND :base + 6000"
              " AND t.task_number = c.task_number + 6000 RETURNING c.id",
              p=project, base=base)
        # 8,000 links over 8,000 targets, half of them `duplicates`.
        s.one("INSERT INTO pm_task_links (source_task_id, target_task_id, link_type,"
              " created_by) SELECT x.id, y.id, CASE WHEN x.task_number % 2 = 0"
              " THEN 'duplicates' ELSE 'relates_to' END, :a"
              " FROM pm_tasks x JOIN pm_tasks y ON y.project_id = x.project_id"
              " AND y.task_number = x.task_number - 8000"
              " WHERE x.project_id = CAST(:p AS uuid)"
              " AND x.task_number BETWEEN :base + 12001 AND :base + 20000 RETURNING id",
              p=project, a=w.OWNER, base=base)
        # 1,000 duplicate rulings, of tasks that no merge moved.
        s.one("INSERT INTO pm_intake (task_id, status, duplicate_of_task_id, created_by)"
              " SELECT x.id, 'duplicate', y.id, :a FROM pm_tasks x JOIN pm_tasks y"
              " ON y.project_id = x.project_id AND y.task_number = x.task_number - 12000"
              " WHERE x.project_id = CAST(:p AS uuid)"
              " AND x.task_number BETWEEN :base + 12001 AND :base + 13000 RETURNING id",
              p=project, a=w.OWNER, base=base)
        s.one("UPDATE pm_tasks SET archived_at = now() WHERE project_id = CAST(:p AS uuid)"
              " AND task_number BETWEEN :base + 12001 AND :base + 13000 RETURNING id",
              p=project, base=base)
        bug = s.one("SELECT id::text FROM pm_tasks WHERE project_id = CAST(:p AS uuid)"
                    " AND task_number = :n", p=project, n=base + 8002)

        vis = Visibility(unrestricted=False, email=w.MEMBER, groups=("org",),
                         organization_id=live.org)
        params = {**vis.params, "report_ids": [bug], "report_hops": REPORT_HOPS}
        try:
            with live.admin.begin() as c:
                for table in ("pm_tasks", "pm_task_links", "pm_intake"):
                    c.execute(text(f"ANALYZE {table}"))
            new = _as_app(live, live.org, "EXPLAIN (FORMAT JSON) " + report_counts_sql(vis),
                          params)[0][0]
            old = _as_app(live, live.org, "EXPLAIN (FORMAT JSON) " + _old_report_counts_sql(vis),
                          params)[0][0]
        finally:
            s.one("DELETE FROM pm_tasks WHERE project_id = CAST(:p AS uuid) RETURNING id",
                  p=project)

        plan, shown = _plan(new)
        assert _plan_faults(plan) == [], shown
        # The mutation (R7): the pre-SF-4c form reads every ruling of the org.
        old_plan, old_shown = _plan(old)
        old_faults = _plan_faults(old_plan)
        assert "a rulings CTE" in old_faults, old_shown
        assert any(f.startswith("pm_intake not on idx_pm_intake_duplicate_of")
                   for f in old_faults), old_shown

    async def test_the_new_count_equals_the_old_count(self, live):
        """SF-4c (task 4606). The ruling arm moved, and the count did not
        change. The old statement (with its ``rulings`` CTE) and the new one
        give the same counts, for each reader, on one graph: plain rulings, an
        attach (a ruling and a link), hand links, a merge, a ruling deeper in
        the walk, a report that the member cannot open, a cycle, and a second
        org with its own ruling, merge and link."""
        from gateway.routes.projects.core import Visibility
        from gateway.routes.projects.relations import REPORT_HOPS, report_counts_sql

        bug = _bug(live, "sf4c eq bug")
        ruled = await _capture(live, "sf4c eq ruled")
        assert (await _attach(live, ruled, bug, attach=False)).status_code == 200
        attached = await _capture(live, "sf4c eq attached")
        assert (await _attach(live, attached, bug)).status_code == 200
        near = _bug(live, "sf4c eq near")
        _hand_link(live, near, bug)
        deep = await _capture(live, "sf4c eq deep")
        assert (await _attach(live, deep, near, attach=False)).status_code == 200
        merged = _bug(live, "sf4c eq merged")
        _merge(live, merged, near)
        private = _ann_only(live)
        hidden = live.seeder.task(private, live.seeder.status(private, "To do", "todo", 0),
                                  "sf4c eq hidden")
        _hand_link(live, hidden, bug)
        loop_a, loop_b = _bug(live, "sf4c eq loop a"), _bug(live, "sf4c eq loop b")
        _hand_link(live, loop_a, loop_b)
        _hand_link(live, loop_b, loop_a)
        _hand_link(live, loop_a, bug)
        mine = [bug, ruled, attached, near, deep, merged, hidden, loop_a, loop_b]

        (org2,) = [r.organization_id for r in _q(
            live, "SELECT organization_id::text AS organization_id FROM app_user"
                  " WHERE email = :e", e=EVE)]
        other = w._Seeder(live.admin, org2)
        other.number = 970_000
        project = other.project(f"SF4c org two {uuid.uuid4().hex[:6]}", in_space=True)
        other.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
                  " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
                  " RETURNING project_id", p=project, s=EVE, a=w.OWNER, o=org2)
        todo = other.status(project, "To do", "todo", 0)
        bug2, ruled2, linked2, merged2 = (other.task(project, todo, f"sf4c org two {n}")
                                          for n in ("bug", "ruled", "linked", "merged"))
        other.one("INSERT INTO pm_intake (task_id, status, duplicate_of_task_id, created_by)"
                  " VALUES (CAST(:t AS uuid), 'duplicate', CAST(:d AS uuid), :a) RETURNING id",
                  t=ruled2, d=bug2, a=w.OWNER)
        other.one("UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)"
                  " RETURNING id", t=ruled2)
        other.one("INSERT INTO pm_task_links (source_task_id, target_task_id, link_type,"
                  " created_by) VALUES (CAST(:s AS uuid), CAST(:t AS uuid), 'duplicates', :a)"
                  " RETURNING id", s=linked2, t=bug2, a=w.OWNER)
        other.one("UPDATE pm_tasks SET merged_into_task_id = CAST(:b AS uuid),"
                  " archived_at = now() WHERE id = CAST(:t AS uuid) RETURNING id",
                  b=bug2, t=merged2)
        theirs = [bug2, ruled2, linked2, merged2]

        def counts(build: Any, org: str, who: str) -> dict[str, int]:
            vis = Visibility(unrestricted=False, email=who, groups=("org",),
                             organization_id=org)
            rows = _as_app(live, org, build(vis), {
                **vis.params, "report_ids": mine + theirs, "report_hops": REPORT_HOPS})
            return {r.report_root: int(r.reports) for r in rows}

        got = {}
        for org, who in ((live.org, w.MEMBER), (live.org, ANN), (org2, EVE)):
            got[who] = counts(report_counts_sql, org, who)
            assert got[who] == counts(_old_report_counts_sql, org, who), (who, got[who])
        # The graph is not trivial. Two rulings, the attach, two links, the
        # deep ruling, the merge and the cycle reach the bug: 8 with itself.
        # The hidden report counts for Ann only. No org sees the other.
        assert got[w.MEMBER][bug] == 8, got
        assert hidden not in got[w.MEMBER]
        assert got[ANN][bug] == 9, got
        assert got[EVE][bug2] == 4, got
        assert not set(got[w.MEMBER]) & set(theirs)
        assert not set(got[EVE]) & set(mine)


def _old_report_counts_sql(vis: Any) -> str:
    """The report count BEFORE SF-4c (task 4606): the rulings of the whole org
    in a MATERIALIZED CTE, which each step of the walk scans. Built from the
    new statement, so the two differ only in the ruling arm. The mutation of
    the plan test and the base of the equality test."""
    from gateway.routes.projects import relations

    new = relations.report_counts_sql(vis)
    head = "WITH RECURSIVE rev (root, id, depth) AS ("
    assert new.count(head) == 1 and new.count(relations._RULING_STEP_SQL) == 1
    return new.replace(
        head, "WITH RECURSIVE rulings (child, parent) AS MATERIALIZED ("
              f"{relations._RULING_EDGES_SQL}), {head[len('WITH RECURSIVE '):]}",
    ).replace(relations._RULING_STEP_SQL,
              "SELECT ru.child FROM rulings ru WHERE ru.parent = v.id")


def _as_app(live, org: str, sql: str, params: dict[str, Any]) -> list[Any]:
    """Run *sql* as the app role with the tenant of *org* set, so RLS holds."""
    from sqlalchemy.engine import make_url

    app_role = make_url(live.app_dsn).username
    with live.admin.begin() as c:
        superuser = c.execute(text(
            "SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar()
        if superuser:
            c.execute(text(f'SET LOCAL ROLE "{app_role}"'))
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        return list(c.execute(text(sql), params))


def _plan(raw: Any) -> tuple[dict[str, Any], str]:
    import json

    plan = (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]
    return plan, json.dumps(plan, indent=1)


#: The step value of each arm, in the Index Cond of its scan (SF-4b, SF-4c).
#: m: a merge. l: a ``duplicates`` link. i: a duplicate ruling. t: the task
#: of the ruling. c: the task of the step.
_STEPS = (("m", "merged_into_task_id = v.id"), ("l", "target_task_id = v.id"),
          ("i", "duplicate_of_task_id = v.id"), ("t", "(id = "), ("c", "(id = "))


def _walk(node: dict[str, Any], path: tuple[dict[str, Any], ...] = ()):
    yield node, path
    for child in node.get("Plans", []):
        yield from _walk(child, (*path, node))


def _subtree(node: dict[str, Any]) -> list[dict[str, Any]]:
    return [n for n, _ in _walk(node)]


def _under_the_walk(node: dict[str, Any], path: tuple[dict[str, Any], ...]) -> bool:
    """*node* sits on the inner side of a Nested Loop whose outer side holds
    the walk (the ``WorkTable Scan`` of ``rev``)."""
    chain = (*path, node)
    return any(
        up.get("Node Type") == "Nested Loop"
        and chain[k + 1].get("Parent Relationship") == "Inner"
        and any(n.get("Node Type") == "WorkTable Scan" for n in _subtree(up["Plans"][0]))
        for k, up in enumerate(path))


def _arm_faults(nodes: list[Any], alias: str, step: str) -> list[str]:
    found = [(n, p) for n, p in nodes
             if str(n.get("Alias", "")).split("_")[0] == alias
             and "Scan" in n.get("Node Type", "")]
    faults = [] if found else [f"no scan of {alias}"]
    for node, path in found:
        if step not in " ".join(n.get("Index Cond", "") for n in _subtree(node)):
            faults.append(f"{alias} not by {step}")
        if step in node.get("Filter", ""):
            faults.append(f"{alias} filters {step}")
        if not _under_the_walk(node, path):
            faults.append(f"{alias} not inner of a Nested Loop over the walk")
    return faults


def _plan_faults(plan: dict[str, Any]) -> list[str]:
    """Each way the plan of the count reads more than the reports.

    * An alias of :data:`_STEPS` with no scan, or a scan of it with no Index
      Cond on the step value, or with the step value in a Filter.
    * A scan of an arm that is not on the inner side of a Nested Loop over
      the walk.
    * A scan of ``pm_intake`` on any index but ``idx_pm_intake_duplicate_of``
      (migration 565), or on no index.
    * A ``rulings`` CTE: a set of the org read before the walk."""
    nodes = list(_walk(plan))
    faults = [f for alias, step in _STEPS for f in _arm_faults(nodes, alias, step)]
    for node, _ in nodes:
        if node.get("Relation Name") == "pm_intake":
            names = {n["Index Name"] for n in _subtree(node) if "Index Name" in n}
            if names != {"idx_pm_intake_duplicate_of"}:
                faults.append(f"pm_intake not on idx_pm_intake_duplicate_of: {sorted(names)}")
        if node.get("CTE Name") == "rulings" or str(
                node.get("Subplan Name", "")).startswith("CTE rulings"):
            faults.append("a rulings CTE")
    return sorted(set(faults))
